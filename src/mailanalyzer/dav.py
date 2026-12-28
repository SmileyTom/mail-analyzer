"""The address book as devices see it (CardDAV): cards out, cards in, and what
changed since a device last asked.

A card for a device is the contact as a vCard 3.0. Devices never see what only
the app knows – how mail from an address is authenticated, tags, domains,
addresses that joined by themselves and nobody looked at yet. What a device
writes replaces what it was given; everything it was not given stays.

Runs in the context of the user (``tenancy``): every query here is the user's.
"""

from __future__ import annotations

import hashlib
import re
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from . import contactedit as ce
from . import contactfields as cf
from . import contactimport as ci
from . import contactphoto
from . import contacts as cs
from . import contacttrash as trash
from . import tenancy, vcard
from .models import (Contact, ContactAddress, ContactChange, ContactPhone, ContactPhoto, ContactPostal, ContactUrl,
                     DavResource, utcnow)

BOOK = "kontakte"                 # the address book of a user: own contacts and those shared for writing
READ_BOOK = "nur-lesen"           # contacts other users share for reading only: devices cannot change them
BOOKS = (BOOK, READ_BOOK)
MAX_CARD = 1_000_000              # bytes of a card a device sends (a photo is most of it)
MAX_EMAILS = 20                   # addresses of a contact a device is given
MAX_GROUP = 64_000                # bytes of a card that is not a contact (a group)
MAX_GROUPS = 500                  # such cards per user
MAX_CONTACTS = 20_000             # contacts in an address book that devices may still add to
MAX_DROPPED = 20                  # taken-away addresses remembered per contact
KEEP_CHANGES_DAYS = 90
NAME = re.compile(r"[A-Za-z0-9._@-]{1,250}\.vcf")
TOKEN = "https://mail-analyzer.invalid/ns/sync/"      # a name, never fetched: sync tokens are URIs


class DavError(Exception):
    def __init__(self, status: int, text: str = ""):
        super().__init__(text)
        self.status, self.text = status, text


# ------------------------------------------------------------------ cards out
def shown_addresses(c: Contact) -> list[ContactAddress]:
    """The addresses a device is given: not the ones that joined by themselves and wait for a look."""
    return [a for a in c.addresses if not a.is_new][:MAX_EMAILS]


def etag(c: Contact) -> str:
    return f'"c{c.id}-{c.rev or 1}"'


_MISSING = object()


def read_only_note(s: Session, c: Contact) -> str:
    """The line devices show at a contact they cannot change."""
    from . import sharing
    return f"Nur lesen / read only · {sharing.owner_name(s, c)}".rstrip(" ·")


def card_text(s: Session, c: Contact, photo=_MISSING) -> str:
    """The card of a contact. ``photo``: its picture where the caller fetched it already."""
    if photo is _MISSING:
        row = contactphoto.get(s, c)
        photo = row.data if row is not None else None
    card = ci.as_card(c, ("image/jpeg", photo) if photo else None)
    if c.shared_level == "read":      # said where every device shows it; only in what devices get
        card.notes = read_only_note(s, c) + ("\n" + card.notes if card.notes else "")
    card.emails = [(a.address, a.label) for a in shown_addresses(c)]
    # categories a device gave the card travel in the kept lines (the app has no field for them)
    kept = []
    for line in card.extra:
        if line.upper().startswith("CATEGORIES:"):
            card.categories += [x.replace("\\,", ",") for x in re.split(r"(?<!\\),", line[11:]) if x]
        else:
            kept.append(line)
    card.extra = kept
    return vcard.dump([card])


def _loaded():
    return [selectinload(Contact.addresses), selectinload(Contact.phones), selectinload(Contact.postals),
            selectinload(Contact.urls)]


def _in_book(book: str):
    """Which contacts an address book holds: those the user gives to devices – what
    somebody shares for reading in the one, everything else in the other."""
    return Contact.on_devices.is_(True) & (Contact.shared_level == "read" if book == READ_BOOK else
                                           ((Contact.shared_level.is_(None)) | (Contact.shared_level != "read")))


def has_read_book(s: Session) -> bool:
    return s.scalar(select(Contact.id).where(_in_book(READ_BOOK)).limit(1)) is not None


def contact_named(s: Session, name: str, book: str = BOOK) -> Contact | None:
    return s.scalar(select(Contact).options(*_loaded()).where(Contact.dav_name == name, _in_book(book)))


def resource_named(s: Session, name: str) -> DavResource | None:
    return s.scalar(select(DavResource).where(DavResource.name == name))


def members(s: Session, book: str = BOOK) -> list[tuple[str, str]]:
    """(name, etag) of every card of an address book."""
    out = [(name, f'"c{cid}-{rev or 1}"') for cid, name, rev in
           s.execute(select(Contact.id, Contact.dav_name, Contact.rev).where(_in_book(book)).order_by(Contact.id))]
    if book == READ_BOOK:
        return out
    return out + [(name, f'"{tag}"') for name, tag in
                  s.execute(select(DavResource.name, DavResource.etag).order_by(DavResource.id))]


def fetch(s: Session, names: list[str], book: str = BOOK) -> dict[str, tuple[str, str]]:
    """name -> (etag, card) for the cards that exist in an address book."""
    out: dict[str, tuple[str, str]] = {}
    for i in range(0, len(names), 200):
        part = names[i:i + 200]
        rows = list(s.scalars(select(Contact).options(*_loaded()).where(Contact.dav_name.in_(part), _in_book(book))))
        photos = photos_of(s, [c.id for c in rows if c.photo_sha])
        for c in rows:
            c.extra        # noqa: B018  (deferred)
            out[c.dav_name] = (etag(c), card_text(s, c, photos.get(c.id)))
        for r in s.scalars(select(DavResource).where(DavResource.name.in_(part))) if book == BOOK else ():
            out[r.name] = (f'"{r.etag}"', r.data)
    return out


# -------------------------------------------------------------------- changes
def sync_token(s: Session) -> str:
    """Stands for the state of the address book: changes with every change."""
    last = s.scalar(select(func.max(ContactChange.id))) or 0
    return f"{TOKEN}{last}"


def changes_since(s: Session, token: str, book: str = BOOK) -> tuple[list[str], list[str]] | None:
    """(names changed or new, names gone) since a token – or None for a token the app
    cannot answer from (too old, not one of its own): the device then reads everything anew."""
    if not token.startswith(TOKEN) or not re.fullmatch(r"[0-9]{1,18}", token[len(TOKEN):]):
        return None                     # "²" is a digit to isdigit(), not to int() (SR8b H8-01)
    since = int(token[len(TOKEN):])
    last = s.scalar(select(func.max(ContactChange.id))) or 0
    first = s.scalar(select(func.min(ContactChange.id)))
    if since > last or (first is not None and since and since < first - 1):
        return None
    names = dict.fromkeys(s.scalars(select(ContactChange.dav_name).where(ContactChange.id > since)
                                    .order_by(ContactChange.id)))
    have = {n for n, _ in members(s, book)}
    return [n for n in names if n in have], [n for n in names if n not in have]


def note_resource(s: Session, name: str, deleted: bool = False) -> None:
    s.add(ContactChange(dav_name=name, deleted=deleted))


def prune_changes(s: Session) -> int:
    """Worker: the change log keeps 90 days (a device that was away longer reads everything anew)."""
    from sqlalchemy import delete
    limit = utcnow() - timedelta(days=KEEP_CHANGES_DAYS)
    with tenancy.system():
        return s.execute(delete(ContactChange).where(ContactChange.at < limit)).rowcount or 0


# ------------------------------------------------------------------- cards in
def _one_card(text: str) -> vcard.Card:
    try:
        cards = vcard.parse(text)
    except ValueError as exc:
        raise DavError(400, str(exc)) from exc
    if len(cards) != 1:
        raise DavError(400, "exactly one vCard expected")
    return cards[0]


def put(s: Session, name: str, text: str, if_match: str | None, if_none_match: str | None) -> tuple[bool, str | None]:
    """A device stores a card. Returns (created, etag or None). The etag is None for a
    contact: the app keeps it in its own form, so the device reads it again."""
    if not NAME.fullmatch(name):
        raise DavError(403, "not a name for a card")
    if len(text.encode("utf-8", "replace")) > MAX_CARD:
        raise DavError(413, "card too large")
    if "\x00" in text:
        raise DavError(400, "not a card")
    c, res = contact_named(s, name), resource_named(s, name)
    if c is None and res is None:
        other = s.execute(select(Contact.shared_level, Contact.on_devices).where(Contact.dav_name == name)).first()
        if other is not None and other[0] == "read" and other[1]:
            raise DavError(403, "read only")      # the name of a contact shared for reading
        if other is not None:
            # The user took the contact off the devices, and this one still has its card and
            # stores it. What the app holds stands – the device's state is older than the user's
            # choice, and a device password must not reach what the address book does not hold.
            # No second contact either; the device hears with its next look that the card is gone.
            raise DavError(412 if if_match is not None or if_none_match is not None else 403, "not in this address book")
    current = etag(c) if c is not None else f'"{res.etag}"' if res is not None else None
    if if_none_match == "*" and current is not None:
        raise DavError(412)
    if if_match is not None and if_match != "*" and if_match != current:
        raise DavError(412)
    if if_match is not None and current is None:
        raise DavError(412)
    card = _one_card(text)
    if card.group:
        if c is not None:
            raise DavError(409, "a contact cannot become a group")
        if len(text.encode("utf-8", "replace")) > MAX_GROUP:
            raise DavError(413, "group too large")
        tag = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:32]
        if res is None:
            if (s.scalar(select(func.count()).select_from(DavResource)) or 0) >= MAX_GROUPS:
                raise DavError(507, "too many groups")
            res = DavResource(name=name, etag=tag, data=text)
            s.add(res)
        else:
            res.etag, res.data, res.updated_at = tag, text, utcnow()
        note_resource(s, name)
        return current is None, f'"{tag}"'
    if res is not None:
        raise DavError(409, "a group cannot become a contact")
    created = c is None
    if created:
        if (s.scalar(select(func.count()).select_from(Contact)) or 0) >= MAX_CONTACTS:
            raise DavError(507, "address book full")
        uid = card.uid if card.uid and len(card.uid) <= 64 and \
            s.scalar(select(Contact.id).where(Contact.uid == card.uid)) is None else None
        # made on a device: it is there, whatever the user chose for new contacts
        c = Contact(name="", source="device", dav_name=name, on_devices=True, **({"uid": uid} if uid else {}))
        s.add(c)
    _apply(s, c, card, created)
    s.flush()
    return created, None


def _apply(s: Session, c: Contact, card: vcard.Card, created: bool) -> None:
    """What the device says the contact is now. It replaces what the device was given;
    addresses it never saw, and everything only the app knows, stay."""
    name = cf.clean(card.shown, 256)
    if not name and not card.emails and not card.phones:
        raise DavError(400, "a card needs a name, an address or a number")
    c.given_name, c.family_name = cf.clean(card.given, 128), cf.clean(card.family, 128)
    c.prefix, c.suffix = cf.clean(card.prefix, 64), cf.clean(card.suffix, 64)
    c.nickname, c.organization = cf.clean(card.nickname, 128), cf.clean(card.organization, 256)
    c.job_title, c.birthday = cf.clean(card.job_title, 128), card.birthday or None
    c.notes = card.notes.replace("\x00", "").strip()[:ce.MAX_NOTES] or None
    extra = list(card.extra)
    if card.categories:              # no field in the app: kept for the devices, as a line of the card
        extra.append("CATEGORIES:" + ",".join(x.replace(",", "\\,") for x in card.categories[:50]))
    c.extra = extra or None
    # ---- e-mail addresses: the ones it was given and no longer names go; new ones join and learn ----
    wanted: dict[str, str | None] = {}
    for raw, label in card.emails:
        a = cs.norm_address(raw)
        if a and len(a) <= 254 and a.isprintable() and a not in wanted:
            wanted[a] = cf.clean(label or "", 64)
    given = [] if created else shown_addresses(c)
    fresh: list[str] = []
    back: list[str] = []
    dropped = dict(c.dropped or {}) if not created else {}
    for row in given:
        if row.address in wanted:
            row.label = wanted[row.address]
        else:
            # What the app knew about the address is kept with the contact: a device that takes an
            # address away and enters it again must not thereby reset how its mail is checked.
            address = row.address
            dropped[address] = {"row": ce._dump(row), "tags": ce._dump_tags(row)}
            cs.skip_address(s, address)
            c.addresses.remove(row)
            s.flush()
            cs.clear_address(s, address)
    have = {a.address for a in c.addresses}
    for a, label in wanted.items():
        if a in have or len(c.addresses) >= ci.MAX_CARD_ADDRESSES:
            continue
        if cs.find_address(s, a) is not None:
            continue                         # belongs to another contact: it stays there
        old = dropped.pop(a, None)
        if old is not None:
            row = ce._load(ContactAddress, {k: v for k, v in old["row"].items() if k not in ("id", "contact_id")})
            row.label = label
            c.addresses.append(row)
            s.flush()
            ce._put_tags(s, row, old.get("tags") or [])
            back.append(a)
            continue
        c.addresses.append(ContactAddress(address=a, label=label, expect_mode="learn", deviation_count=0))
        fresh.append(a)
    while len(dropped) > MAX_DROPPED:
        dropped.pop(next(iter(dropped)))
    if dropped != (c.dropped or {}):
        c.dropped = dropped or None
    # ---- numbers, postal addresses, web pages: as the device has them ----
    numbers, norms = [], []
    for raw, label in card.phones:
        found = cf.phone(raw)
        if found and found[1] not in norms and len(numbers) < cf.MAX_PHONES:
            norms.append(found[1])
            numbers.append((found[0], found[1], cf.clean(label or "", 64)))
    old = {p.number_norm: p for p in c.phones}
    for p in list(c.phones):
        if p.number_norm not in norms:
            c.phones.remove(p)
    for position, (number, norm, label) in enumerate(numbers):
        row = old.get(norm)
        if row is None:
            c.phones.append(ContactPhone(number=number, number_norm=norm, label=label, position=position))
        else:
            row.number, row.label, row.position = number, label, position
    postals = []
    for p in card.postals[:cf.MAX_POSTALS]:
        found = {k: cf.clean(p.get(k) or "", n) for k, n in cf.POSTAL_PARTS.items()}
        if not cf.postal_empty({k: v or "" for k, v in found.items()}):
            postals.append({**found, "label": cf.clean(p.get("label") or "", 64)})
    same = len(postals) == len(c.postals) and all(
        all(getattr(row, k) == p[k] for k in (*cf.POSTAL_PARTS, "label")) for row, p in zip(c.postals, postals))
    if not same:
        c.postals.clear()
        s.flush()
        for position, p in enumerate(postals):
            c.postals.append(ContactPostal(position=position, **p))
    urls = []
    for raw, label in card.urls:
        u = cf.url(raw)
        if u and u not in {x for x, _ in urls} and len(urls) < cf.MAX_URLS:
            urls.append((u, cf.clean(label or "", 64)))
    if [(u.url, u.label) for u in c.urls] != urls:
        c.urls.clear()
        s.flush()
        for u, label in urls:
            c.urls.append(ContactUrl(url=u, label=label))
    c.name = name or (next(iter(wanted), "") or (numbers[0][0] if numbers else ""))
    c.updated_at = utcnow()
    s.flush()
    # ---- photo: the device's, drawn anew; none in the card means it took the photo away ----
    if card.photo is not None:
        try:
            contactphoto.put(s, c, card.photo[1])
        except contactphoto.PhotoError:
            pass                             # a picture the app cannot read: the contact keeps what it had
    elif c.photo_sha and not card.photo_named:      # a PHOTO the app does not read is no "taken away" (SR8b H8-05)
        contactphoto.remove(s, c)
    s.flush()
    for a in fresh:
        row = cs.find_address(s, a)
        if row is not None:
            cs.set_expectation(s, row, "learn")
            cs.recheck_address(s, a)
    for a in back:
        cs.recheck_address(s, a)


def delete(s: Session, name: str, if_match: str | None) -> None:
    """A device deletes a card: a contact goes to the trash, as if deleted in the app."""
    c, res = contact_named(s, name), resource_named(s, name)
    current = etag(c) if c is not None else f'"{res.etag}"' if res is not None else None
    if current is None:
        raise DavError(404)
    if if_match is not None and if_match != "*" and if_match != current:
        raise DavError(412)
    if c is not None:
        # A contact somebody shares for editing: a device that deletes it – a sync gone wrong, an
        # account removed from a phone – must not delete it for its owner. It leaves this address
        # book and stays away, as one shared for reading does (SR8b H8-03). Deleting it for
        # everybody is done in the app, on the page of the contact.
        s.info["share_hide_only"] = True
        try:
            trash.put(s, c, source="device")
            s.flush()
        except trash.TrashFull as exc:
            raise DavError(507, "trash full") from exc
        finally:
            s.info.pop("share_hide_only", None)
    else:
        s.delete(res)
        note_resource(s, name, deleted=True)
    s.flush()


def photos_of(s: Session, ids: list[int]) -> dict[int, bytes]:
    return dict(s.execute(select(ContactPhoto.contact_id, ContactPhoto.data).where(ContactPhoto.contact_id.in_(ids))).all())
