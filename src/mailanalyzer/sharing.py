"""Address book: users of one installation share contacts with each other.

Two users first agree to share at all (``ShareLink``: one asks, the other
accepts – once, for both directions). After that either of them shares single
contacts or the whole address book, for reading or for writing.

A shared contact stays one user's contact. The receiver gets a copy in their
own address book that the app keeps in step: what the owner changes reaches
the copy, and what a receiver with write access changes reaches the owner's
contact (and from there the other copies). So everything that reads an
address book – lists, the rating of mail, suggestions, devices – works for
shared contacts as for own ones, and the separation of the users' data stays
as it is: nobody ever reads another user's rows.

Shared are the details of the contact (names, organisation, birthday, e-mail
addresses, numbers, postal addresses, web pages, photo); on request also its
tags and what the app expects of its addresses. Notes are never shared.

``propagate`` runs once per commit (models._share_on_commit) in system
context and writes each user's rows as that user.
"""

from __future__ import annotations

import logging

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from . import contactfields as cf
from . import contactphoto
from . import contacts as cs
from . import tenancy
from .models import (AppUser, Contact, ContactAddress, ContactPhone, ContactPostal, ContactShare, ContactUrl,
                     ShareLink, ShareSkip, utcnow)

log = logging.getLogger(__name__)

LEVELS = ("read", "write")
FIELDS = ("name", *cf.NAME_PARTS, "birthday")
EXPECT = ("expect_mode", "expect_dmarc", "expect_dkim", "expect_spf", "learned_at")


class ShareError(ValueError):
    pass


# ------------------------------------------------------------- the connection
def _link(s: Session, owner: int, peer: int) -> ShareLink | None:
    with tenancy.system():
        return s.scalar(select(ShareLink).where(ShareLink.owner_id == owner, ShareLink.peer_id == peer))


def _set(s: Session, owner: int, peer: int, state: str) -> None:
    row = _link(s, owner, peer)
    with tenancy.system():
        if row is None:
            s.add(ShareLink(owner_id=owner, peer_id=peer, state=state))
        else:
            row.state, row.updated_at = state, utcnow()
        s.flush()


def _me() -> int:
    return tenancy.owner_default()


def _peer(s: Session, peer_id: int) -> AppUser:
    with tenancy.system():
        user = s.get(AppUser, peer_id)
    if user is None or user.disabled_at is not None or user.id == _me():
        raise ShareError("Benutzer nicht gefunden")
    return user


def _tell(s: Session, peer_id: int, what: str) -> None:
    """A notification for the other user: somebody asks, or said yes. (A no is told to nobody.)
    One per pair, kind and week – asking, taking it back and asking again rings once."""
    from . import notify
    me = _me()
    try:
        with tenancy.system():
            user = s.get(AppUser, me)
        notify.enqueue(s, peer_id, "share", f"share:{what}:{me}:{peer_id}",
                       {"what": what, "name": (user.label if user is not None else "")[:120]})
    except Exception:       # noqa: BLE001 – the agreement matters, the notification is a courtesy
        log.exception("notification about sharing")


def state(s: Session, peer_id: int) -> str:
    row = _link(s, _me(), peer_id)
    return row.state if row is not None else ""


def connected(s: Session, a: int, b: int) -> bool:
    one, two = _link(s, a, b), _link(s, b, a)
    return one is not None and two is not None and one.state == two.state == "accepted"


def ask(s: Session, peer_id: int) -> None:
    """Ask another user once whether to share contacts. Who was told no, or was left,
    cannot ask again: only the other one can connect then."""
    _peer(s, peer_id)
    mine = state(s, peer_id)
    if mine in ("accepted", "asked"):
        return
    if mine in ("refused", "left"):
        raise ShareError("Diese Anfrage kannst du nicht noch einmal stellen")
    if mine in ("invited", "declined"):                  # they asked, or I said no before: now I say yes
        accept(s, peer_id)
        return
    # also after ending it oneself: the other one is asked again, nobody is connected unasked (SR8b H8-02)
    _set(s, _me(), peer_id, "asked")
    _set(s, peer_id, _me(), "invited")
    _tell(s, peer_id, "asked")


def accept(s: Session, peer_id: int) -> None:
    """Yes to a request – also later, after a no."""
    _peer(s, peer_id)
    if state(s, peer_id) not in ("invited", "declined"):
        raise ShareError("Dazu liegt keine Anfrage vor")
    _set(s, _me(), peer_id, "accepted")
    _set(s, peer_id, _me(), "accepted")
    _tell(s, peer_id, "accepted")


def decline(s: Session, peer_id: int) -> None:
    if state(s, peer_id) != "invited":
        raise ShareError("Dazu liegt keine Anfrage vor")
    _set(s, _me(), peer_id, "declined")
    _set(s, peer_id, _me(), "refused")


def withdraw(s: Session, peer_id: int) -> None:
    """Take an own request back that was not answered yet."""
    if state(s, peer_id) != "asked":
        raise ShareError("Dazu liegt keine Anfrage vor")
    with tenancy.system():
        s.execute(delete(ShareLink).where(or_(
            (ShareLink.owner_id == _me()) & (ShareLink.peer_id == peer_id),
            (ShareLink.owner_id == peer_id) & (ShareLink.peer_id == _me()))))


def end(s: Session, peer_id: int, keep: bool = False) -> None:
    """End sharing with a user, in both directions. ``keep``: what they shared with me
    stays in my address book as contacts of my own."""
    me = _me()
    if state(s, peer_id) != "accepted":
        raise ShareError("Mit diesem Benutzer teilst du nichts")
    _unshare_all(s, peer_id, me, keep_for=me if keep else None)      # what they shared with me
    _unshare_all(s, me, peer_id, keep_for=None)                      # what I shared with them
    _set(s, me, peer_id, "ended")
    _set(s, peer_id, me, "left")


def peers(s: Session) -> list[dict]:
    """The other users of the installation and how sharing with each stands."""
    me = _me()
    with tenancy.system():
        users = list(s.scalars(select(AppUser).where(AppUser.id != me)
                               .order_by(func.lower(AppUser.display_name), AppUser.username)))
        links = {r.peer_id: r for r in s.scalars(select(ShareLink).where(ShareLink.owner_id == me))}
        states = {k: r.state for k, r in links.items()}
        # a user who was switched off stays in the list while sharing with them is on: it can be ended
        users = [u for u in users if u.disabled_at is None or states.get(u.id) == "accepted"]
        given = {g: (level, wt, we) for g, level, wt, we in s.execute(
            select(ContactShare.grantee_id, ContactShare.level, ContactShare.with_tags, ContactShare.with_expectation)
            .where(ContactShare.owner_id == me, ContactShare.contact_id.is_(None)))}
        single = dict(s.execute(select(ContactShare.grantee_id, func.count()).where(
            ContactShare.owner_id == me, ContactShare.contact_id.is_not(None)).group_by(ContactShare.grantee_id)).all())
        got = dict(s.execute(select(Contact.shared_owner, func.count()).where(
            Contact.owner_id == me, Contact.shared_from.is_not(None)).group_by(Contact.shared_owner)).all())
    return [{"id": u.id, "name": u.label, "avatar": u.avatar, "state": states.get(u.id, ""), "book": given.get(u.id),
             "single": single.get(u.id, 0), "received": got.get(u.id, 0), "disabled": u.disabled_at is not None,
             "take_tags": links[u.id].take_tags if u.id in links else True} for u in users]


def set_take_tags(s: Session, peer_id: int, on: bool) -> None:
    """Whether tags this user gives along with a contact become tags of mine. What arrived
    before stays: those are tags of mine by now."""
    row = _link(s, _me(), peer_id)
    if row is None or row.state != "accepted":
        raise ShareError("Mit diesem Benutzer teilst du nichts")
    with tenancy.system():
        row.take_tags = bool(on)
        s.flush()


def requests(s: Session) -> list[dict]:
    """Users who asked me and wait for an answer."""
    return [p for p in peers(s) if p["state"] == "invited"]


# ---------------------------------------------------------------- the shares
def share(s: Session, peer_id: int, contact: Contact | None, level: str | None, with_tags: bool = False,
          with_expectation: bool = True) -> None:
    """Share a contact (or, with ``contact`` None, the whole address book) with a connected
    user; ``level`` None takes the share back."""
    me = _me()
    if level is not None:               # taking a share back also works when the other one was switched off
        _peer(s, peer_id)
    if not connected(s, me, peer_id):
        raise ShareError("Mit diesem Benutzer teilst du noch nichts – frag zuerst an")
    if contact is not None and (contact.owner_id != me or contact.shared_from):
        raise ShareError("Diesen Kontakt teilt jemand mit dir – weitergeben kann ihn nur, wem er gehört")
    if level is not None and level not in LEVELS:
        raise ShareError("Ungültige Angabe")
    stmt = select(ContactShare).where(ContactShare.owner_id == me, ContactShare.grantee_id == peer_id)
    stmt = stmt.where(ContactShare.contact_id == contact.id) if contact is not None else \
        stmt.where(ContactShare.contact_id.is_(None))
    rows = list(s.scalars(stmt.order_by(ContactShare.id)))
    row = rows[0] if rows else None
    for extra in rows[1:]:              # never two rules for the same thing
        s.delete(extra)
    if level is None:
        if row is not None:
            s.delete(row)
    elif row is None:
        s.add(ContactShare(grantee_id=peer_id, contact_id=contact.id if contact is not None else None, level=level,
                           with_tags=bool(with_tags), with_expectation=bool(with_expectation)))
    else:
        row.level, row.with_tags, row.with_expectation = level, bool(with_tags), bool(with_expectation)
    s.flush()
    resync(s, me, peer_id, only=contact.id if contact is not None else None)


def shares_of(s: Session, contact: Contact) -> dict[int, ContactShare]:
    """grantee id -> the share of exactly this contact."""
    return {r.grantee_id: r for r in s.scalars(select(ContactShare).where(ContactShare.contact_id == contact.id))}


def owner_name(s: Session, c: Contact) -> str:
    """Who shares this contact with the current user."""
    if not c.shared_owner:
        return ""
    with tenancy.system():
        user = s.get(AppUser, c.shared_owner)
    return user.label if user is not None else ""


def unhide_all(s: Session, peer_id: int) -> int:
    """Shared contacts of a user that were hidden come back."""
    me = _me()
    with tenancy.system():
        theirs = set(s.scalars(select(Contact.id).where(Contact.owner_id == peer_id)))
    rows = [r for r in s.scalars(select(ShareSkip)) if r.source_id in theirs]
    for row in rows:
        s.delete(row)
    s.flush()
    n = len(rows)
    if n:
        resync(s, peer_id, me)
    return n


# ----------------------------------------------------------- keeping in step
def _effective(s: Session, owner: int, grantee: int) -> dict[int | None, ContactShare]:
    """contact id (None: the whole book) -> share, of what ``owner`` shares with ``grantee``."""
    with tenancy.system():
        return {r.contact_id: r for r in s.scalars(select(ContactShare).where(
            ContactShare.owner_id == owner, ContactShare.grantee_id == grantee))}


def _busy(s: Session):
    class _Guard:
        def __enter__(self_inner):
            self_inner.was = s.info.get("sharing_busy")
            s.info["sharing_busy"] = True

        def __exit__(self_inner, *exc):
            s.info["sharing_busy"] = self_inner.was
    return _Guard()


def resync(s: Session, owner: int, grantee: int, only: int | None = None) -> None:
    """Bring the grantee's copies of everything ``owner`` shares with them up to date:
    new copies, changed ones, and copies of what is no longer shared go. ``only``: just this
    contact of the owner (its share changed, nothing else did).

    Runs without a user of its own, like propagate(): every row is written inside
    ``as_user(<whose row it is>)`` and flushed there – with row-level security the database
    takes a row only from its owner, so nothing may be left for a later flush as somebody else."""
    with _busy(s), tenancy.system():
        s.flush()
        linked = connected(s, owner, grantee)
        shares = _effective(s, owner, grantee) if linked else {}
        with tenancy.system():
            mine = [Contact.owner_id == owner, Contact.shared_from.is_(None)]
            theirs = [Contact.owner_id == grantee, Contact.shared_owner == owner, Contact.shared_from.is_not(None)]
            if only is not None:
                mine.append(Contact.id == only)
                theirs.append(Contact.shared_from == only)
            sources = {c.id: c for c in s.scalars(select(Contact).where(*mine))} if shares else {}
            skipped = set(s.scalars(select(ShareSkip.source_id).where(ShareSkip.owner_id == grantee)))
            copies = {c.shared_from: c for c in s.scalars(select(Contact).where(*theirs))}
        wanted = {}
        for cid, source in sources.items():
            rule = shares.get(cid) or shares.get(None)
            if rule is not None and cid not in skipped:
                wanted[cid] = rule
        for cid, copy in copies.items():
            if cid not in wanted:
                with tenancy.as_user(grantee):
                    _drop_copy(s, copy)
        for cid, rule in wanted.items():
            _write_copy(s, sources[cid], copies.get(cid), grantee, rule)
        s.flush()


def _drop_copy(s: Session, copy: Contact) -> None:
    addresses, tags = [a.address for a in copy.addresses], cs.tag_ids_of(copy)
    with _busy(s):
        s.delete(copy)
        s.flush()
    for a in addresses:
        cs.clear_address(s, a)
    cs.drop_unused(s, tags)
    s.flush()                   # as the copy's user: nothing of theirs is left for a later flush


def _unshare_all(s: Session, owner: int, grantee: int, keep_for: int | None) -> None:
    with tenancy.system():
        s.execute(delete(ContactShare).where(ContactShare.owner_id == owner, ContactShare.grantee_id == grantee))
        copies = list(s.scalars(select(Contact).where(Contact.owner_id == grantee, Contact.shared_owner == owner,
                                                      Contact.shared_from.is_not(None))))
        theirs = set(s.scalars(select(Contact.id).where(Contact.owner_id == owner)))
    with tenancy.as_user(grantee), _busy(s):
        for copy in copies:
            if keep_for == grantee:
                copy.shared_from = copy.shared_owner = copy.shared_level = copy.shared_rev = None   # their own now
                _moved(s, copy)
            else:
                _drop_copy(s, copy)
        for row in [r for r in s.scalars(select(ShareSkip)) if r.source_id in theirs]:
            s.delete(row)
        s.flush()


def _moved(s: Session, copy: Contact) -> None:
    """A copy changed its place among the address books a device sees (shared for reading:
    the one devices cannot change): devices are told, although nothing of the card changed."""
    from .models import ContactChange
    copy.rev = (copy.rev or 1) + 1
    s.add(ContactChange(owner_id=copy.owner_id, dav_name=copy.dav_name, deleted=False))


def _snapshot(s: Session, c: Contact) -> dict:
    """What of a contact is shared, read completely as the contact's own user – so that
    nothing of it is loaded later, in the context of another user (where it would be empty)."""
    with tenancy.as_user(c.owner_id):
        return {
            "id": c.id, "owner": c.owner_id, "rev": c.rev,
            "fields": {k: getattr(c, k) for k in FIELDS},
            "emails": [(a.address, a.label) for a in c.addresses if not a.is_new],
            "all_addresses": [a.address for a in c.addresses],
            "expect": {a.address: {k: getattr(a, k) for k in EXPECT} for a in c.addresses},
            "address_tags": {a.address: [t.tag.name for t in a.tags] for a in c.addresses},
            "tags": [t.tag.name for t in c.tags],
            "phones": [(p.number, p.number_norm, p.label) for p in c.phones],
            "postals": [tuple(getattr(p, k) for k in (*cf.POSTAL_PARTS, "label")) for p in c.postals],
            "urls": [(u.url, u.label) for u in c.urls],
            "photo_sha": c.photo_sha,
            "photo": contactphoto.get(s, c) if c.photo_sha else None,
        }


def _apply(s: Session, target: Contact, want: dict, was: set | None = None, mode: str = "off",
           keep: bool = False, back: list | None = None) -> list[str]:
    """Make ``target`` hold the shared details in ``want`` (a snapshot). Runs as the target's
    user. ``was``: the e-mail addresses that may be taken away from the target when the other
    side no longer has them (None: all of the target's). ``mode``: what the app expects of an
    address that is new at the target. ``keep``: the target is the owner's contact – what the
    app knew about an address taken away is kept for when it comes back (those are added to
    ``back``). Returns the addresses that are new there."""
    back = back if back is not None else []
    for k in FIELDS:
        if getattr(target, k) != want["fields"][k]:
            setattr(target, k, want["fields"][k])
    # e-mail addresses: each belongs to one contact per address book
    from . import contactedit as ce
    have = {a.address: a for a in target.addresses}
    common = set(was) if was is not None else set(have)
    fresh: list[str] = []
    # What the app knew about an address that is taken away stays with the contact: taking an
    # address away and entering it again must not reset how its mail is checked – whoever does it.
    stash = dict(target.dropped or {})
    named = {x for x, _ in want["emails"]}
    for row in [a for a in target.addresses if a.address in common and a.address not in named]:
        address = row.address
        if keep:
            stash[address] = {"row": ce._dump(row), "tags": ce._dump_tags(row)}
        target.addresses.remove(row)
        s.flush()
        cs.clear_address(s, address)
    for address, label in want["emails"]:
        row = have.get(address)
        if row is not None:
            if row.label != label:
                row.label = label
        elif cs.find_address(s, address) is None and len(target.addresses) < 100:
            old = stash.pop(address, None) if keep else None
            if old is not None:
                row = ce._load(ContactAddress, {k: v for k, v in old["row"].items() if k not in ("id", "contact_id")})
                row.label = label
                target.addresses.append(row)
                s.flush()
                ce._put_tags(s, row, old.get("tags") or [])
                back.append(address)
                continue
            target.addresses.append(ContactAddress(address=address, label=label, expect_mode=mode, deviation_count=0))
            fresh.append(address)
    if keep:
        while len(stash) > 50:
            stash.pop(next(iter(stash)))
        if stash != (target.dropped or {}):
            target.dropped = stash or None
    if [(p.number, p.number_norm, p.label) for p in target.phones] != want["phones"]:
        target.phones.clear()
        s.flush()
        for i, (number, norm, label) in enumerate(want["phones"]):
            target.phones.append(ContactPhone(number=number, number_norm=norm, label=label, position=i))
    if [tuple(getattr(p, k) for k in (*cf.POSTAL_PARTS, "label")) for p in target.postals] != want["postals"]:
        target.postals.clear()
        s.flush()
        for i, values in enumerate(want["postals"]):
            target.postals.append(ContactPostal(position=i, **dict(zip((*cf.POSTAL_PARTS, "label"), values))))
    if [(u.url, u.label) for u in target.urls] != want["urls"]:
        target.urls.clear()
        s.flush()
        for url, label in want["urls"]:
            target.urls.append(ContactUrl(url=url, label=label))
    if target.photo_sha != want["photo_sha"]:
        if want["photo"] is None:
            contactphoto.remove(s, target)
        else:
            contactphoto.put_made(s, target, want["photo"])
    s.flush()
    return fresh


def _write_copy(s: Session, source: Contact, copy: Contact | None, grantee: int, rule: ContactShare) -> None:
    want = _snapshot(s, source)
    level, with_tags, with_expectation = rule.level, rule.with_tags, rule.with_expectation
    if with_tags:                       # the receiver has the last word on tags of somebody else (SR8b H8-07)
        mine = _link(s, grantee, source.owner_id)
        with_tags = mine is None or mine.take_tags
    with tenancy.as_user(grantee):
        if copy is None:
            copy = Contact(name=want["fields"]["name"], source="shared", owner_id=grantee, shared_from=want["id"],
                           shared_owner=want["owner"], shared_level=level)
            s.add(copy)
            s.flush()
        elif copy.shared_level != level:
            copy.shared_level = level       # the model layer tells devices: the card changes its address book
        had = {row.address for row in copy.addresses}
        _apply(s, copy, want)
        if copy.share_confirmed_at is not None and {row.address for row in copy.addresses} - had:
            copy.share_confirmed_at = None  # an address the receiver never saw: to be confirmed anew (SR8b H8-02)
        touched = []
        for row in copy.addresses:
            origin = want["expect"].get(row.address)
            if origin is None:
                continue
            if with_expectation:
                # how mail from the address is authenticated does not depend on who receives it
                if any(getattr(row, k) != origin[k] for k in EXPECT):
                    for k in EXPECT:
                        setattr(row, k, origin[k])
                    row.learned_from_message_id = None
                    touched.append(row.address)
            elif row.expect_mode != "off" and level == "read":
                cs.set_expectation(s, row, "off")
                touched.append(row.address)
            if with_tags:
                names = want["address_tags"].get(row.address) or []
                if names and not set(names) <= {t.tag.name for t in row.tags}:
                    cs.set_tags(s, row, [t.tag.name for t in row.tags] + names)
        if with_tags:
            names = want["tags"]
            if names and not set(names) <= {t.tag.name for t in copy.tags}:
                cs.set_tags(s, copy, [t.tag.name for t in copy.tags] + names)
        s.flush()
        for address in touched:
            cs.recheck_address(s, address)
        if copy.shared_rev != source.rev:
            copy.shared_rev = source.rev        # this copy holds this state of the owner's contact
        s.flush()               # as the grantee: results for their mail are theirs to write


def _may_write(s: Session, copy_owner: int, source: Contact) -> ContactShare | None:
    """The rule by which ``copy_owner`` may change ``source`` – as it is now, whatever the copy says."""
    rule = _effective(s, source.owner_id, copy_owner)
    rule = rule.get(source.id) or rule.get(None)
    if rule is None or rule.level != "write" or not connected(s, source.owner_id, copy_owner):
        return None
    return rule


def _write_back(s: Session, copy: Contact, removed: set[str], full: bool) -> Contact | None:
    """A receiver with write access changed their copy: the owner's contact follows.
    ``removed``: the addresses the receiver took out of the copy in this very commit – only
    those leave the owner's contact. ``full``: shared details changed; otherwise only what
    the app expects of the addresses."""
    with tenancy.system():
        source = s.get(Contact, copy.shared_from)
    if source is None or source.owner_id != copy.shared_owner:
        return None
    rule = _may_write(s, copy.owner_id, source)
    if rule is None:
        return None
    with_expectation = rule.with_expectation
    want, mine = _snapshot(s, copy), _snapshot(s, source)
    if full and copy.shared_rev is not None and copy.shared_rev != mine["rev"]:
        # The copy was not made from what the owner has now (two people saved at the same moment):
        # writing it back would undo the owner's change. The owner's state wins; the copy follows.
        return source
    # An address the copy does not have may never have got there (the receiver has it at a contact
    # of their own, or it was not looked at yet): it stays. Only one taken away just now goes.
    held = set(want["all_addresses"])
    common = {a for a in removed if a not in held}
    with tenancy.as_user(source.owner_id):
        back: list[str] = []
        fresh = _apply(s, source, want, was=common, mode="learn", keep=True, back=back) if full else []
        for address in fresh:
            row = cs.find_address(s, address)
            if row is not None:
                cs.set_expectation(s, row, "learn")
                s.flush()
                cs.recheck_address(s, address)
        for address in back:
            cs.recheck_address(s, address)
        if with_expectation:
            for row in source.addresses:
                changed = want["expect"].get(row.address)
                if row.address in back:
                    continue                # came back as the owner had it: that stands
                if changed is not None and changed["expect_mode"] in ("manual", "learn", "off") \
                        and changed["expect_mode"] != row.expect_mode \
                        and changed["expect_mode"] != mine["expect"].get(row.address, {}).get("expect_mode"):
                    cs.set_expectation(s, row, changed["expect_mode"])
                    s.flush()
                    cs.recheck_address(s, row.address)
        if s.is_modified(source) or full:
            source.updated_at = utcnow()
        s.flush()
    return source


def _any_sharing(s: Session) -> bool:
    with tenancy.system():
        return s.scalar(select(ContactShare.id).limit(1)) is not None or \
            s.scalar(select(Contact.id).where(Contact.shared_from.is_not(None)).limit(1)) is not None


def propagate(s: Session, work: set) -> None:
    """Carry on what a commit changed: owners' changes to the copies, changes of copies with
    write access to their owners, deletions. Called by the model layer with ``sharing_busy`` set."""
    if not _any_sharing(s):
        return
    with tenancy.system():
        s.flush()
        sources: dict[int, Contact] = {}
        removed: dict[int, set[str]] = {}
        for item in work:
            if item[0] == "unaddr":
                removed.setdefault(item[1], set()).add(item[2])
        whole = {item[1].id if item[0] == "contact" else item[1] for item in work if item[0] in ("contact", "contact_id")}
        seen: set[int] = set()
        for item in work:
            if item[0] == "unaddr":
                continue
            if item[0] == "gone":
                _, cid, owner, shared_from, shared_owner, level = item
                if shared_from is None:                     # an owner's contact is gone: so are its copies
                    for copy in list(s.scalars(select(Contact).where(Contact.shared_from == cid))):
                        with tenancy.as_user(copy.owner_id):
                            _drop_copy(s, copy)
                    s.execute(delete(ShareSkip).where(ShareSkip.source_id == cid))
                elif level == "write":                      # a receiver with write access deleted it for everybody
                    source = s.get(Contact, shared_from)
                    if source is not None and source.owner_id == shared_owner and _may_write(s, owner, source) is not None:
                        from . import contacttrash
                        with tenancy.as_user(source.owner_id):
                            contacttrash.put(s, source, source="share", tidy=False)
                        for copy in list(s.scalars(select(Contact).where(Contact.shared_from == shared_from))):
                            with tenancy.as_user(copy.owner_id):
                                _drop_copy(s, copy)
                        s.execute(delete(ShareSkip).where(ShareSkip.source_id == shared_from))
                else:                                       # read only: it leaves this address book and stays away
                    with tenancy.as_user(owner):
                        if s.scalar(select(ShareSkip.id).where(ShareSkip.source_id == shared_from)) is None:
                            s.add(ShareSkip(owner_id=owner, source_id=shared_from))
                        s.flush()
                continue
            contact = item[1] if item[0] in ("contact", "expect", "tags") else s.get(Contact, item[1])
            if contact is None or contact not in s or sa_deleted(s, contact) or contact.id in seen:
                continue
            seen.add(contact.id)
            if contact.shared_from and item[0] == "tags" and contact.id not in whole \
                    and ("expect", contact) not in work:
                continue                    # the receiver's tags are their own
            if contact.shared_from:
                if contact.shared_level == "write":
                    source = _write_back(s, contact, removed.get(contact.id, set()), full=contact.id in whole)
                    if source is not None:
                        sources[source.id] = source
            else:
                sources[contact.id] = contact
        s.flush()
        for source in sources.values():
            if sa_deleted(s, source):
                continue
            rules = list(s.scalars(select(ContactShare).where(
                ContactShare.owner_id == source.owner_id,
                or_(ContactShare.contact_id == source.id, ContactShare.contact_id.is_(None)))))
            by_grantee: dict[int, ContactShare] = {}
            for rule in rules:
                if rule.contact_id is not None or rule.grantee_id not in by_grantee:
                    by_grantee[rule.grantee_id] = rule
            copies = {c.owner_id: c for c in s.scalars(select(Contact).where(Contact.shared_from == source.id))}
            for grantee, rule in by_grantee.items():
                if not connected(s, source.owner_id, grantee):
                    continue
                if s.scalar(select(ShareSkip.id).where(ShareSkip.owner_id == grantee,
                                                       ShareSkip.source_id == source.id)) is not None:
                    continue
                _write_copy(s, source, copies.get(grantee), grantee, rule)
        s.flush()


def sa_deleted(s: Session, obj) -> bool:
    from sqlalchemy import inspect
    state = inspect(obj)
    return state.deleted or state.detached or obj in s.deleted


def forget_user(s: Session, uid: int) -> None:
    """A user is removed: what they shared stays with the receivers as contacts of their own;
    what was shared with them goes with their address book."""
    with tenancy.system():
        for copy in s.scalars(select(Contact).where(Contact.shared_owner == uid, Contact.owner_id != uid)):
            copy.shared_from = copy.shared_owner = copy.shared_level = copy.shared_rev = None
            _moved(s, copy)
        s.flush()
        s.execute(delete(ShareSkip).where(ShareSkip.source_id.in_(select(Contact.id).where(Contact.owner_id == uid))))
        for model in (ContactShare, ShareSkip, ShareLink):
            s.execute(delete(model).where(model.owner_id == uid))
        s.execute(delete(ContactShare).where(ContactShare.grantee_id == uid))
        s.execute(delete(ShareLink).where(ShareLink.peer_id == uid))
