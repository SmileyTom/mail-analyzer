"""Address book with expected authentication.

A contact's address remembers how its mail is normally authenticated
(DMARC pass, the DKIM domains that signed in alignment, the SPF domain).
Every new mail from the address is compared with that:

* ``ok``       – authenticated as usual,
* ``changed``  – still confirmed (DMARC pass), but signed by another domain,
* ``mismatch`` – it used to be confirmed and is not any more: someone may
  be pretending to be the contact. The traffic light turns red.

Mails checked long after they arrived (see verdict.LATE_DAYS) and uploaded
files are never compared or learned from: an old "fail" is no evidence.

A contact can also have domains, and contact, domain and address can carry
tags. New mail that is authenticated as usual gets them, once: a tag is
therefore a small sign that the mail is genuine, and one the user takes off
stays off. Mail from before the tag was set is left alone.
"""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import getaddresses
from types import SimpleNamespace

from sqlalchemy import case, delete, func, insert, not_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import tenancy
from .models import (Contact, ContactAddress, ContactDomain, ContactTag, Folder, Location, Message, MessageTag,
                     MessageUserState, Tag, owners_of, set_state, utcnow)

MODES = ("learn", "learned", "manual", "off")
MAX_AUTO = 250      # addresses per domain that join by themselves
MAX_TAGS = 20       # per contact, domain or address
MAX_DOMAINS = 50    # per contact


def norm_address(addr: str | None) -> str | None:
    a = (addr or "").strip().strip("<>").lower()
    local, at, domain = a.partition("@")
    # by hand, not with a pattern: that took long for very long input that is not an address
    ok = local and at and "." in domain[1:-1] and not any(ch in "@<>" or ch.isspace() for ch in local + domain)
    return a if ok else None


def contact_addresses(s: Session) -> dict[str, int]:
    """{address: contact id} – small, loaded once per page."""
    return dict(s.execute(select(ContactAddress.address, ContactAddress.contact_id)).all())


def unconfirmed_shared(s: Session) -> set[str]:
    """Addresses of contacts somebody shares with this user who has not yet said "I know this
    contact": in the address book, but put there by somebody else. They do not vouch for a sender."""
    return set(s.scalars(select(ContactAddress.address).join(Contact, Contact.id == ContactAddress.contact_id)
                         .where(Contact.shared_from.is_not(None), Contact.share_confirmed_at.is_(None))))


def vouching_addresses(s: Session) -> set[str]:
    """The addresses of the address book without those of ``unconfirmed_shared`` – in one query."""
    return set(s.scalars(select(ContactAddress.address).join(Contact, Contact.id == ContactAddress.contact_id)
                         .where(or_(Contact.shared_from.is_(None), Contact.share_confirmed_at.is_not(None)))))


def find_address(s: Session, addr: str | None) -> ContactAddress | None:
    a = norm_address(addr)
    return s.scalar(select(ContactAddress).where(ContactAddress.address == a)) if a else None


# --------------------------------------------------------------------- domains
def norm_domain(text: str | None) -> str | None:
    """"@Example.org", "*.example.org" or an IDN → the domain as it stands in addresses."""
    from .brands import _DOMAIN
    d = (text or "").strip().lower().removeprefix("*.").removeprefix("@").rstrip(".")
    if not d.isascii():
        try:
            d = d.encode("idna").decode("ascii")
        except UnicodeError:
            return None
    return d if _DOMAIN.fullmatch(d) else None


def public_suffix(domain: str) -> bool:
    """"de", "co.uk": anybody can register below it, it belongs to nobody."""
    from .analysis.dmarccheck import _PSL
    return _PSL.privatesuffix(domain) is None


def find_domain(s: Session, addr: str | None) -> ContactDomain | None:
    """The domain in the address book the address belongs to; the more exact one wins."""
    a = norm_address(addr)
    if a is None:
        return None
    host = a.rpartition("@")[2]
    labels = host.split(".")
    names = [".".join(labels[i:]) for i in range(len(labels) - 1)][-20:]
    fits = [d for d in s.scalars(select(ContactDomain).where(ContactDomain.domain.in_(names)))
            if d.include_sub or d.domain == host]
    return max(fits, key=lambda d: len(d.domain), default=None)


def add_domain(s: Session, c: Contact, domain: str) -> ContactDomain:
    """ValueError when the domain is no domain or belongs to another contact."""
    from .brands import freemail
    d = norm_domain(domain)
    if d is None:
        raise ValueError("Das ist keine gültige Domain")
    if public_suffix(d):
        raise ValueError("Das ist eine öffentliche Endung, unter der sich jeder eine Domain holen kann")
    row = s.scalar(select(ContactDomain).where(ContactDomain.domain == d))
    if row is not None:
        if row.contact_id != c.id:
            raise ValueError(f"Domain gehört schon zu einem anderen Kontakt: {d}")
        return row
    if len(c.domains) >= MAX_DOMAINS:
        raise ValueError("Zu viele Domains an diesem Kontakt")
    # anybody can have an address at a mailbox provider: strangers do not become contacts unasked
    row = ContactDomain(domain=d, include_sub=True, auto_add=not freemail(d))
    c.domains.append(row)
    s.flush()
    return row


def auto_added(s: Session, dom: ContactDomain) -> int:
    from .verdict import from_domain
    return s.scalar(select(func.count(ContactAddress.id)).where(
        ContactAddress.auto_added.is_(True),
        from_domain(dom.domain, dom.include_sub, ContactAddress.address))) or 0


def _may_join(s: Session, dom: ContactDomain, m: Message, config) -> bool:
    """A new address of the domain may join the address book because of this mail: only
    confirmed mail, checked in time, that is not in the junk folder and has no red
    light – a forgery must not get an address into the address book."""
    from .verdict import dmarc_ok, known_orgs, level_for_list, lookalike_sender
    addr = norm_address(m.from_addr)
    if (tenancy.user_id() is None or addr is None or len(addr) > 254 or m.source != "imap" or m.own_sent
            or not dmarc_ok(m.auth_dmarc, m.auth_dmarc_delivery, m.dmarc_via) or not _timely(m)
            or addr in (dom.skipped or ()) or not _in_normal_folder(s, m, config)):
        return False
    # what the light says without per-user results: this may run while ``m`` holds another user's
    seen = SimpleNamespace(**{k: getattr(m, k) for k in (
        "from_name", "from_addr", "auth_dmarc", "auth_dmarc_delivery", "dmarc_via", "content_risk", "own_sent",
        "analysis_version", "source", "delivered_at", "first_seen_at", "auth_checked_at", "analyzed_at")},
        contact_check=None, ai_verdict=None)
    return (level_for_list(seen, True, lookalike_sender(s, m) is not None, known_orgs(s)) != "red"
            and auto_added(s, dom) < MAX_AUTO)


def _in_normal_folder(s: Session, m: Message, config) -> bool:
    """In one of the user's folders other than junk, trash, sent and drafts."""
    from .folderroles import folder_roles
    for f in s.scalars(select(Folder).join(Location, Location.folder_id == Folder.id)
                       .where(Location.message_id == m.id, Location.removed_at.is_(None))):
        acc = config.account(f.account_id) if config is not None else None
        roles = folder_roles(s, f.account_id, list(s.scalars(select(Folder).where(
            Folder.account_id == f.account_id, Folder.removed_at.is_(None)))), acc)
        if roles.get(f.id) not in ("junk", "trash", "sent", "drafts"):
            return True
    return False


def _join(s: Session, dom: ContactDomain, m: Message) -> ContactAddress | None:
    addr = norm_address(m.from_addr)
    ca = ContactAddress(contact_id=dom.contact_id, address=addr, label=(m.from_name or "").strip()[:64] or None,
                        expect_mode="learn", deviation_count=0, auto_added=True, created_at=m.first_seen_at)
    try:
        with s.begin_nested():
            s.add(ca)
            s.flush()
    except IntegrityError:      # another mail from the address was analysed at the same moment
        return find_address(s, addr)
    s.expire(dom.contact, ["addresses"])
    return ca


# ------------------------------------------------------------------------ tags
def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def rule_tags(ca: ContactAddress | None, dom: ContactDomain | None, at: datetime | None = None) -> list[ContactTag]:
    """The tags mail of this address gets, from all levels together. An address belongs
    to one contact: the domain adds its tags only if it is the same contact's. ``at``:
    only what was set up when the mail came in."""
    def then(row) -> bool:
        return at is None or row.created_at is None or _aware(row.created_at) <= _aware(at)
    if ca is None and dom is None or not then(ca if ca is not None else dom):
        return []
    contact = ca.contact if ca is not None else dom.contact
    rows: list[ContactTag] = []
    if ca is None or ca.inherit_tags:
        rows += contact.tags
        if dom is not None and dom.contact_id == contact.id and then(dom):
            rows += dom.tags
    if ca is not None:
        rows += ca.tags
    return list({r.tag_id: r for r in rows if then(r)}.values())


def _give_tags(s: Session, m: Message, ca: ContactAddress | None, dom: ContactDomain | None,
               result: str | None) -> None:
    """Decided once per user and mail, by the first check that says something."""
    from .verdict import dmarc_ok
    uid = tenancy.user_id()
    if uid is None or m.own_sent or not _timely(m):
        return
    if ca is not None:
        if result is None:
            return
        good = result == "ok"
    else:
        good = dmarc_ok(m.auth_dmarc, m.auth_dmarc_delivery, m.dmarc_via)
        if not good and m.auth_dmarc not in ("pass", "fail"):
            return
    state = s.get(MessageUserState, (uid, m.id))
    if state is not None and state.tags_done:
        return
    wanted = rule_tags(ca, dom, at=m.first_seen_at)
    if not wanted:
        return
    set_state(s, uid, m.id, tags_done=True)
    s.flush()
    for row in wanted if good else ():
        if s.get(MessageTag, (m.id, row.tag_id)) is None:
            try:
                with s.begin_nested():
                    s.add(MessageTag(message_id=m.id, tag_id=row.tag_id))
                    s.flush()
            except IntegrityError:      # the user tagged it, or deleted the tag, at the same moment
                pass


def set_tags(s: Session, owner: Contact | ContactDomain | ContactAddress, names: list[str]) -> set[int]:
    """The tags of one level as the form shows them; returns those taken away."""
    from . import tags
    wanted: dict[int, Tag] = {}
    for name in names[:MAX_TAGS]:
        t = tags.named(s, name)
        if t is not None:
            wanted[t.id] = t
    gone = {row.tag_id for row in owner.tags} - set(wanted)
    for row in list(owner.tags):
        if row.tag_id in gone:
            owner.tags.remove(row)
    have = {row.tag_id for row in owner.tags}
    for tid, t in wanted.items():
        if tid not in have:
            owner.tags.append(ContactTag(tag_id=tid, tag=t))
    s.flush()
    return gone


def drop_unused(s: Session, tag_ids) -> None:
    from . import tags
    for tid in tag_ids:
        tags.drop_if_unused(s, s.get(Tag, tid))


def tag_ids_of(c: Contact) -> set[int]:
    return {t.tag_id for owner in (c, *c.domains, *c.addresses) for t in owner.tags}


def unknown_senders(s: Session, dom: ContactDomain):
    """WHERE: mail from the domain, from addresses that are in nobody's entry."""
    from .verdict import from_domain
    low = func.lower(Message.from_addr)
    conds = [from_domain(dom.domain, dom.include_sub), low.not_in(select(ContactAddress.address))]
    for other in s.scalars(select(ContactDomain.domain).where(ContactDomain.domain.like("%." + dom.domain))):
        conds.append(not_(from_domain(other)))      # a more exact entry has its own rules
    return conds


def _missing(s: Session, c: Contact) -> dict[int, set[int]]:
    """{tag: confirmed mail already there that would get it}"""
    from .verdict import dmarc_ok_sql
    groups: dict[tuple[int, ...], list[str]] = {}
    since: dict[int, datetime] = {}
    for ca in c.addresses:
        rows = rule_tags(ca, find_domain(s, ca.address))
        ids = tuple(sorted(r.tag_id for r in rows))
        since.update((r.tag_id, _aware(r.created_at)) for r in rows)
        if ids:
            groups.setdefault(ids, []).append(ca.address)
    low = func.lower(Message.from_addr)
    parts = [(ids, [low.in_(addrs)]) for ids, addrs in groups.items()]
    for dom in c.domains:
        rows = rule_tags(None, dom)
        ids = tuple(r.tag_id for r in rows)
        since.update((r.tag_id, _aware(r.created_at)) for r in rows)
        if ids:
            parts.append((ids, unknown_senders(s, dom)))
    out: dict[int, set[int]] = {}
    for ids, conds in parts:
        done = select(MessageUserState.message_id).where(MessageUserState.owner_id == tenancy.owner_default(),
                                                         MessageUserState.tags_done.is_(True))
        found = dict(s.execute(select(Message.id, case((Message.id.in_(done), Message.first_seen_at))).where(
            *conds, Message.source == "imap", Message.own_sent.is_(False), dmarc_ok_sql(),
            or_(Message.contact_check.is_(None), Message.contact_check == "ok"))).all())
        for tid in ids:
            have = set(s.scalars(select(MessageTag.message_id).where(MessageTag.tag_id == tid)))
            out.setdefault(tid, set()).update(
                # decided already and not tagged now: the user took the tag off
                i for i, at in found.items() if i not in have and (at is None or _aware(at) < since[tid]))
    return {t: m for t, m in out.items() if m}


def untagged_mail(s: Session, c: Contact) -> int:
    return len(set().union(*_missing(s, c).values()))


def tag_existing(s: Session, c: Contact) -> tuple[int, str]:
    """The tags for mail that is already there – only when the user asks for it.
    Returns the number of mails and the mark that takes exactly these back."""
    missing, at = _missing(s, c), utcnow()
    rows = [{"message_id": mid, "tag_id": tid, "created_at": at} for tid, mids in missing.items() for mid in sorted(mids)]
    for i in range(0, len(rows), 1000):
        s.execute(insert(MessageTag), rows[i:i + 1000])
    return len({r["message_id"] for r in rows}), at.isoformat()


def untag_existing(s: Session, c: Contact, mark: str) -> int:
    at = datetime.fromisoformat(mark)
    done = s.execute(delete(MessageTag).where(MessageTag.tag_id.in_(tag_ids_of(c)), MessageTag.created_at == at))
    return done.rowcount


def skip_address(s: Session, address: str) -> None:
    """Removed by the user: its domain must not bring it back."""
    dom = find_domain(s, address)
    if dom is not None and address not in (dom.skipped or ()):
        dom.skipped = [*(dom.skipped or []), address][-1000:]


def new_addresses(s: Session) -> int:
    return s.scalar(select(func.count(ContactAddress.id)).where(
        ContactAddress.auto_added.is_(True), ContactAddress.reviewed_at.is_(None))) or 0


# ------------------------------------------------------------------ expectation
def _timely(m: Message) -> bool:
    from .verdict import checked_late
    return m.source != "upload" and not checked_late(m)


def _dmarc_data(s: Session, m: Message) -> dict:
    from .analysis import latest_results
    r = latest_results(s, m.id).get("dmarc")
    return (r.result or {}) if r is not None else {}


def observed(s: Session, m: Message) -> dict:
    """What authenticated this mail: DMARC result, aligned DKIM domains, aligned SPF domain."""
    data = _dmarc_data(s, m)
    return {"dmarc": m.auth_dmarc,
            "dkim": sorted(set(data.get("dkim_aligned_domains") or [])),
            "spf": data.get("spf_domain") if data.get("spf_aligned") else None}


def learn_from(s: Session, ca: ContactAddress, m: Message) -> bool:
    """Take the expectation from this mail – only if it is authenticated and checked in time."""
    from .verdict import dmarc_ok
    if not dmarc_ok(m.auth_dmarc, m.auth_dmarc_delivery, m.dmarc_via) or not _timely(m):
        return False
    obs = observed(s, m)
    ca.expect_mode = "learned"
    ca.expect_dmarc = "pass"
    ca.expect_dkim = obs["dkim"] or None
    ca.expect_spf = obs["spf"]
    ca.learned_from_message_id = m.id
    ca.learned_at = utcnow()
    return True


def compare(s: Session, ca: ContactAddress, m: Message) -> str | None:
    """ok | changed | mismatch, or None when there is nothing to compare."""
    if ca.expect_mode in ("learn", "off") or ca.expect_dmarc != "pass":
        return None
    if m.analysis_version == 0 or not _timely(m):
        return None
    if m.truncated and m.auth_dmarc != "pass":
        return None     # headers only: DKIM could not be checked, that is no deviation
    if m.auth_dmarc != "pass":
        # confirmed by the provider at delivery, or no verdict today (no record, DNS error):
        # nothing that contradicts the contact – the traffic light says the rest (K08)
        if m.auth_dmarc_delivery == "pass" or m.auth_dmarc in ("none", "temperror"):
            return None
        return "mismatch"
    if m.auth_dmarc_delivery == "fail":
        return "changed"    # provider contradicts our own check (SR4 B4-01)
    if m.dmarc_via == "spf_guess" and m.auth_dmarc_delivery != "pass":
        return None     # SPF on a guessed connecting IP: nothing to compare with (K08)
    if ca.expect_mode == "manual" or not (ca.expect_dkim or ca.expect_spf):
        return "ok"
    obs = observed(s, m)
    if ca.expect_dkim:
        # learned from a signed mail: the same signature is the expectation – a mail that
        # only passes SPF (any server of that domain's mail provider) is "different" (SR6 B6-03)
        return "ok" if set(obs["dkim"]) & set(ca.expect_dkim) else "changed"
    return "ok" if obs["spf"] == ca.expect_spf else "changed"


def check_message(s: Session, m: Message, learn: bool = True, config=None) -> str | None:
    """After the analysis: learn (if wanted), compare, store the result for
    each user who has the mail – against that user's own address book."""
    uid = tenancy.user_id()
    result = None
    # a mail nobody was given access to (single-user data from before) is checked as the admin's
    for owner in ([uid] if uid is not None else owners_of(s, m.id) or [None]):
        with tenancy.as_user(owner):
            result = _check_for_user(s, m, learn, config)
        set_state(s, tenancy.ADMIN_ID if owner is None else owner, m.id, contact_check=result)
    return result


def _check_for_user(s: Session, m: Message, learn: bool, config=None) -> str | None:
    ca, dom = find_address(s, m.from_addr), find_domain(s, m.from_addr)
    # (a contact somebody shares takes its addresses from its owner, not from the mail that comes in)
    if ca is None and dom is not None and dom.auto_add and dom.contact.shared_from is None \
            and _may_join(s, dom, m, config):
        ca = _join(s, dom, m)
    if ca is None:
        if dom is not None:
            _give_tags(s, m, None, dom, None)
        return None
    if learn and ca.expect_mode == "learn":
        learn_from(s, ca, m)
    result = compare(s, ca, m)
    if result and _timely(m):
        ca.last_seen_at = utcnow()
        ca.last_result = result
        if result != "ok":
            ca.deviation_count = (ca.deviation_count or 0) + 1
    _give_tags(s, m, ca, dom, result)
    return result


def trusted(s: Session, m: Message) -> bool:
    """The privileges of contacts (external content, links, previews) apply to this
    mail: the sender is in the address book, the mail is authenticated as usual, and
    the user has looked at the address if it joined by itself."""
    if m.contact_check != "ok":
        return False
    ca = find_address(s, m.from_addr)
    return ca is not None and not ca.is_new


def recheck_address(s: Session, address: str) -> None:
    """Expectation changed (or contact added/removed): update the stored results."""
    ca = s.scalar(select(ContactAddress).where(ContactAddress.address == address))
    msgs = s.scalars(select(Message).where(func.lower(Message.from_addr) == address))
    for m in msgs:
        m.contact_check = compare(s, ca, m) if ca is not None else None


def clear_address(s: Session, address: str) -> None:
    s.execute(update(MessageUserState)
              .where(MessageUserState.owner_id == tenancy.owner_default(),
                     MessageUserState.message_id.in_(
                         select(Message.id).where(func.lower(Message.from_addr) == address)))
              .values(contact_check=None))


# ------------------------------------------------------------------- editing
def add_from_message(s: Session, m: Message, name: str | None = None,
                     contact_id: int | None = None) -> ContactAddress:
    """"+ Add to contacts" in the reading pane. Takes the expectation from the
    mail if it is authenticated and timely, otherwise learns from the next one."""
    addr = norm_address(m.from_addr)
    if addr is None:
        raise ValueError("Die Mail hat keine gültige Absenderadresse")
    existing = find_address(s, addr)
    if existing is not None:
        return existing
    contact = s.get(Contact, contact_id) if contact_id else None
    if contact is None:
        contact = Contact(name=(name or m.from_name or "").strip()[:256] or addr, source="mail")
        s.add(contact)
    ca = ContactAddress(address=addr, expect_mode="learn", deviation_count=0)
    contact.addresses.append(ca)
    contact.updated_at = utcnow()
    s.flush()
    learn_from(s, ca, m)
    recheck_address(s, addr)
    return ca


def set_expectation(s: Session, ca: ContactAddress, mode: str) -> None:
    """Manual choice in the address book."""
    if mode not in ("learn", "manual", "off", "learned"):
        raise ValueError("unbekannte Erwartung")
    if mode == "learned":           # keep what was learned
        if ca.expect_mode != "learned":
            raise ValueError("Noch nichts gelernt")
        return
    ca.expect_mode = mode
    ca.expect_dmarc = "pass" if mode == "manual" else None
    ca.expect_dkim = None
    ca.expect_spf = None
    ca.learned_from_message_id = None
    ca.learned_at = None
    if mode == "learn":             # take the latest confirmed mail at once, if there is one
        from .verdict import dmarc_ok_sql
        latest = s.scalars(select(Message).where(func.lower(Message.from_addr) == ca.address,
                                                 dmarc_ok_sql())
                           .order_by(Message.date.desc()).limit(10))
        for m in latest:
            if learn_from(s, ca, m):
                break


def parse_addresses(text: str) -> list[str]:
    out = []
    for _, a in getaddresses([text.replace(";", ",").replace("\n", ",")]):
        n = norm_address(a)
        if n and n not in out:
            out.append(n)
    return out


def describe(ca: ContactAddress, tr=lambda text: text) -> str:
    """The expectation in words; ``tr`` translates (the template passes ``_``)."""
    if ca.expect_mode == "off":
        return tr("Keine Erwartung")
    if ca.expect_mode == "learn":
        return tr("Wird bei der nächsten bestätigten Mail gelernt")
    if ca.expect_mode == "manual":
        return tr("DMARC muss bestehen")
    parts = [tr("DMARC bestanden")]
    if ca.expect_dkim:
        parts.append(tr("signiert von") + " " + ", ".join(ca.expect_dkim))
    elif ca.expect_spf:
        parts.append("SPF " + ca.expect_spf)
    return " · ".join(parts)
