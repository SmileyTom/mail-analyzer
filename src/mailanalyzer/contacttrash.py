"""Address book: deleted contacts wait 30 days before they are gone.

A deleted contact leaves the tables of the address book at once and lies here
with everything it had – addresses with what the app learned about them, tags,
domains, numbers, postal addresses, photo. So nothing that reads contacts has
to know about the trash, and a contact that comes back is as it was.
"""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import contactedit as ce
from . import contactphoto
from . import contacts as cs
from . import tenancy
from .models import (Contact, ContactAddress, ContactDomain, ContactPhone, ContactPostal, ContactTrash, ContactUrl,
                     Message, utcnow)

log = logging.getLogger(__name__)

KEEP_DAYS = 30
MAX_ROWS = 20_000            # contacts in one user's trash; beyond that the oldest go first
PURGE_SECONDS = 3600


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def days_left(row: ContactTrash, now: datetime | None = None) -> int:
    gone = _aware(row.deleted_at) + timedelta(days=KEEP_DAYS)
    left = gone - (now or utcnow())
    return max(0, left.days + (1 if left.seconds or left.microseconds else 0))


def dump(s: Session, c: Contact) -> dict:
    """Everything of a contact, to put it back as it was."""
    photo = contactphoto.get(s, c)
    return {
        "contact": ce._dump(c), "tags": ce._dump_tags(c),
        "addresses": [{"row": ce._dump(a), "tags": ce._dump_tags(a)} for a in c.addresses],
        "domains": [{"row": ce._dump(d), "tags": ce._dump_tags(d)} for d in c.domains],
        "phones": [ce._dump(p) for p in c.phones], "postals": [ce._dump(p) for p in c.postals],
        "urls": [ce._dump(u) for u in c.urls],
        "photo": contactphoto.dump(c.id, photo) if photo is not None else None,
    }


class TrashFull(Exception):
    """The trash holds as much as it may, and what asks is not allowed to push anything out."""


def put(s: Session, c: Contact, source: str = "app", tidy: bool = True) -> ContactTrash | None:
    """Deletes the contact; it waits in the trash. The mail stays, without its contact.
    ``tidy=False`` for many in a row: the caller calls ``tidy`` once at the end.
    A device (``source="device"``) never pushes older entries out of a full trash: its
    delete is refused instead (TrashFull) – else deleting much junk could empty the trash."""
    if c.shared_from:
        # Somebody else's contact: the copy just leaves this address book. What that means for the
        # owner (nothing, or – with write access – their contact goes to their trash) is sharing's.
        addresses, gone = [a.address for a in c.addresses], cs.tag_ids_of(c)
        s.delete(c)
        s.flush()
        for a in addresses:
            cs.clear_address(s, a)
        cs.drop_unused(s, gone)
        return None
    if source == "device" and (s.scalar(select(func.count()).select_from(ContactTrash)
                                        .where(ContactTrash.owner_id == c.owner_id)) or 0) >= MAX_ROWS:
        raise TrashFull()
    parts = [x for x in ((c.addresses[0].address if c.addresses else ""), (c.phones[0].number if c.phones else ""),
                         c.organization if c.organization != c.name else "") if x]
    row = ContactTrash(owner_id=c.owner_id, uid=c.uid, name=c.name, summary=" · ".join(parts)[:512] or None,
                       source=source, data=dump(s, c), deleted_at=utcnow())
    s.add(row)
    addresses, gone = [a.address for a in c.addresses], cs.tag_ids_of(c)
    s.delete(c)
    s.flush()
    for a in addresses:
        cs.clear_address(s, a)
    cs.drop_unused(s, gone)
    if tidy:
        globals()["tidy"](s, row.owner_id)
    return row


def tidy(s: Session, owner_id: int | None = None) -> None:
    """After deleting: the last step that could be taken back is forgotten (it may concern
    a contact that is gone), and a trash that grew over its size loses its oldest entries."""
    owner_id = tenancy.owner_default() if owner_id is None else owner_id
    ce.forget(s)
    over = (s.scalar(select(func.count()).select_from(ContactTrash).where(ContactTrash.owner_id == owner_id)) or 0) - MAX_ROWS
    if over > 0:
        old = list(s.scalars(select(ContactTrash.id).where(ContactTrash.owner_id == owner_id)
                             .order_by(ContactTrash.deleted_at, ContactTrash.id).limit(over)))
        for i in range(0, len(old), 500):
            s.execute(delete(ContactTrash).where(ContactTrash.id.in_(old[i:i + 500])))


def restore(s: Session, row: ContactTrash) -> tuple[Contact, list[str]]:
    """Puts a contact back as it was. An address or domain that belongs to another
    contact by now stays there; returns the contact and what could not come back."""
    data = row.data
    left: list[str] = []
    c = ce._load(Contact, {k: v for k, v in data["contact"].items() if k not in ("id", "photo_sha")})
    c.owner_id = row.owner_id
    if s.scalar(select(Contact.id).where(Contact.uid == c.uid)) is not None:
        c.uid = str(uuid.uuid4())          # taken by now: a new one
        c.dav_name = None
    if c.dav_name and s.scalar(select(Contact.id).where(Contact.dav_name == c.dav_name)) is not None:
        c.dav_name = None                  # the name of its card as well (set anew when it is saved)
    s.add(c)
    s.flush()
    ce._put_tags(s, c, data.get("tags") or [])
    for item in data.get("addresses") or []:
        old = item["row"]
        if cs.find_address(s, old["address"]) is not None:
            left.append(old["address"])
            continue
        a = ce._load(ContactAddress, {k: v for k, v in old.items() if k not in ("id", "contact_id")})
        if a.learned_from_message_id and s.get(Message, a.learned_from_message_id) is None:
            a.learned_from_message_id = None
        c.addresses.append(a)
        s.flush()
        ce._put_tags(s, a, item.get("tags") or [])
    for item in data.get("domains") or []:
        old = item["row"]
        if s.scalar(select(ContactDomain.id).where(ContactDomain.domain == old["domain"])) is not None:
            left.append("@" + old["domain"])
            continue
        d = ce._load(ContactDomain, {k: v for k, v in old.items() if k not in ("id", "contact_id")})
        c.domains.append(d)
        s.flush()
        ce._put_tags(s, d, item.get("tags") or [])
    for model, key, rows in ((ContactPhone, "phones", c.phones), (ContactPostal, "postals", c.postals),
                             (ContactUrl, "urls", c.urls)):
        for old in data.get(key) or []:
            rows.append(ce._load(model, {k: v for k, v in old.items() if k not in ("id", "contact_id")}))
    s.flush()
    if data.get("photo"):
        contactphoto.restore(s, c, data["photo"])
    c.updated_at = utcnow()
    s.delete(row)
    s.flush()
    for a in c.addresses:
        cs.recheck_address(s, a.address)
    return c, left


def rows(s: Session) -> list[ContactTrash]:
    """The user's trash, what was deleted last first; what is over its time goes before."""
    purge(s, tenancy.owner_default())
    return list(s.scalars(select(ContactTrash).order_by(ContactTrash.deleted_at.desc(), ContactTrash.id.desc())))


def count(s: Session) -> int:
    limit = utcnow() - timedelta(days=KEEP_DAYS)
    return s.scalar(select(func.count()).select_from(ContactTrash).where(ContactTrash.deleted_at > limit)) or 0


def purge(s: Session, owner_id: int | None = None, now: datetime | None = None) -> int:
    """Removes for good what has waited 30 days – of one user, or of everybody (system context)."""
    limit = (now or utcnow()) - timedelta(days=KEEP_DAYS)
    stmt = delete(ContactTrash).where(ContactTrash.deleted_at <= limit)
    if owner_id is not None:
        stmt = stmt.where(ContactTrash.owner_id == owner_id)
    return s.execute(stmt).rowcount or 0


def loop(factory, stop: threading.Event) -> None:
    """Worker: empties what is over its time once an hour, whether or not anybody looks."""
    from .db import session_scope
    while not stop.is_set():
        try:
            with tenancy.system(), session_scope(factory) as s:
                n = purge(s)
                from . import dav
                dav.prune_changes(s)
            if n:
                log.info("address book trash: %d contacts removed for good", n)
        except Exception:
            log.exception("emptying the address book trash failed")
        stop.wait(PURGE_SECONDS)
