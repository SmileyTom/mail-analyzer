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
"""

from __future__ import annotations

import re
from email.utils import getaddresses

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import tenancy
from .models import Contact, ContactAddress, Message, MessageUserState, owners_of, set_state, utcnow

MODES = ("learn", "learned", "manual", "off")
_ADDR = re.compile(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+")


def norm_address(addr: str | None) -> str | None:
    a = (addr or "").strip().strip("<>").lower()
    return a if _ADDR.fullmatch(a) else None


def contact_addresses(s: Session) -> dict[str, int]:
    """{address: contact id} – small, loaded once per page."""
    return dict(s.execute(select(ContactAddress.address, ContactAddress.contact_id)).all())


def find_address(s: Session, addr: str | None) -> ContactAddress | None:
    a = norm_address(addr)
    return s.scalar(select(ContactAddress).where(ContactAddress.address == a)) if a else None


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


def check_message(s: Session, m: Message, learn: bool = True) -> str | None:
    """After the analysis: learn (if wanted), compare, store the result for
    each user who has the mail – against that user's own address book."""
    uid = tenancy.user_id()
    result = None
    # a mail nobody was given access to (single-user data from before) is checked as the admin's
    for owner in ([uid] if uid is not None else owners_of(s, m.id) or [None]):
        with tenancy.as_user(owner):
            result = _check_for_user(s, m, learn)
        set_state(s, tenancy.ADMIN_ID if owner is None else owner, m.id, contact_check=result)
    return result


def _check_for_user(s: Session, m: Message, learn: bool) -> str | None:
    ca = find_address(s, m.from_addr)
    if ca is None:
        return None
    if learn and ca.expect_mode == "learn":
        learn_from(s, ca, m)
    result = compare(s, ca, m)
    if result and _timely(m):
        ca.last_seen_at = utcnow()
        ca.last_result = result
        if result != "ok":
            ca.deviation_count = (ca.deviation_count or 0) + 1
    return result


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
