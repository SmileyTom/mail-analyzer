"""Address book: bring in the cards of a file, and take an import back.

One way for every format: the file becomes cards (``vcard``, ``contactcsv``),
``plan`` says what each card would do – a new contact, more for one that is
there, nothing – and ``apply`` does exactly that. The preview shows the plan
before anything is written.

An import never overwrites: it fills fields that are empty and adds numbers,
addresses and web pages that are not there yet. What it did is written down
with it (``ContactImport.undo``), so the whole import can be taken back.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from . import contactfields as cf
from . import contactphoto
from . import contacts as cs
from . import tags as tagging
from .models import (Contact, ContactAddress, ContactImport, ContactPhone, ContactPostal, ContactTag, ContactUrl,
                     Message, Tag, utcnow)
from .vcard import Card

MAX_NEW_ADDRESSES = 10_000   # per import
MAX_CARD_ADDRESSES = 100     # per contact
MAX_PHOTOS = 1_000           # photos one import draws (each costs time and memory)
MAX_TAGS = 200               # new tags one import may create from categories
BATCH = 200
FIELDS = (*cf.NAME_PARTS, "birthday")
_CARD_FIELD = {"given_name": "given", "family_name": "family"}      # where a card calls a field differently


def _of(card: Card, key: str) -> str:
    return getattr(card, _CARD_FIELD.get(key, key)) or ""


@dataclass
class Step:
    """What one card does. ``target`` is the id of a contact that is there, or
    ("new", n) for the contact an earlier card of the same file makes."""
    card: Card
    action: str                       # new | add | same | skip
    target: int | tuple | None = None
    name: str = ""                    # of the contact it goes to
    card_name: str = ""               # of the card, where that is another name
    why: str = ""                     # for skip: group | empty
    fields: dict = field(default_factory=dict)
    emails: list = field(default_factory=list)        # [(address, label)]
    phones: list = field(default_factory=list)        # [(number, norm, label)]
    postals: list = field(default_factory=list)       # [dict]
    urls: list = field(default_factory=list)          # [(url, label)]
    notes: str = ""
    photo: bool = False
    taken_elsewhere: list = field(default_factory=list)   # addresses that belong to another contact
    over: int = 0                     # addresses left out because a limit was reached
    by: str = ""                      # how the contact was recognised: uid | address | name

    def adds(self) -> list[str]:
        """In words, for the preview: what comes to the contact."""
        out = [a for a, _ in self.emails] + [n for n, _, _ in self.phones]
        out += [", ".join(x for x in (p.get("street"), p.get("city")) if x) for p in self.postals]
        out += [u for u, _ in self.urls] + sorted(self.fields)
        return out + (["notes"] if self.notes else []) + (["photo"] if self.photo else [])


@dataclass
class Plan:
    steps: list[Step]
    counts: dict

    def of(self, action: str) -> list[Step]:
        return [x for x in self.steps if x.action == action]


def _tail(norm: str) -> str:
    """The end of a number, the same with and without a country code."""
    return norm.lstrip("+0")[-7:]


def _words(name: str) -> list[str]:
    return ["".join(ch for ch in w if ch.isalnum()) for w in name.casefold().replace(",", " ").split()]


def same_name(a: str, b: str) -> bool:
    """Whether two names can be one person: every word of the shorter name is in the longer
    one, written out or as an initial ("A. Berg" and "Anna Berg", "Berg, Anna" and "Anna Berg").
    "Anna Berg" and "Bernd Berg" are two people, whatever address they share."""
    one, two = sorted(([w for w in _words(a) if w], [w for w in _words(b) if w]), key=len)
    if not one:
        return True
    left = list(two)
    for w in one:
        hit = next((x for x in left if x == w or (len(w) == 1 and x.startswith(w)) or (len(x) == 1 and w.startswith(x))), None)
        if hit is None:
            return False
        left.remove(hit)
    return True


class _Known:
    """A contact as far as the plan needs it – one that is there or one the plan makes."""

    def __init__(self, key, name="", uid=""):
        self.key, self.name, self.uid = key, name, uid
        self.fields: dict[str, str] = {}
        self.addresses: set[str] = set()
        self.numbers: list[str] = []
        self.postals: set[tuple] = set()
        self.urls: set[str] = set()
        self.notes = False
        self.photo = False
        self.locked = False              # shared with the user for reading: an import adds nothing to it

    def has_number(self, norm: str) -> bool:
        return any(cf.same_number(norm, n) for n in self.numbers)

    def fits(self, name: str) -> bool:
        """Can a card with this name be about this contact? A contact that has only an
        address or a number for a name fits everybody."""
        mine = self.name
        if not name or not mine or mine in self.addresses or "@" in mine or cf.phone(mine):
            return True
        return same_name(name, mine)


def _postal_key(p: dict) -> tuple:
    return tuple((p.get(k) or "").casefold() for k in ("street", "postal_code", "city"))


class _Book:
    """The address book in memory, with the contacts the plan adds."""

    def __init__(self, s: Session):
        self.by_uid: dict[str, _Known] = {}
        self.by_addr: dict[str, _Known] = {}
        self.by_number: dict[tuple[str, str], list[_Known]] = {}      # (name, end of number) -> contacts
        rows = s.scalars(select(Contact).options(
            selectinload(Contact.addresses), selectinload(Contact.phones), selectinload(Contact.postals),
            selectinload(Contact.urls)))
        for c in rows:
            k = _Known(c.id, c.name, c.uid)
            k.fields = {f: getattr(c, f) or "" for f in FIELDS}
            k.addresses = {a.address for a in c.addresses}
            k.postals = {_postal_key({x: getattr(p, x) for x in ("street", "postal_code", "city")}) for p in c.postals}
            k.urls = {u.url for u in c.urls}
            k.notes, k.photo = bool(c.notes), bool(c.photo_sha)
            k.locked = c.shared_level == "read"
            self.by_uid[c.uid] = k
            for a in k.addresses:
                self.by_addr[a] = k
            for p in c.phones:
                self.number(k, p.number_norm)

    def number(self, k: _Known, norm: str) -> None:
        k.numbers.append(norm)
        self.by_number.setdefault((" ".join(_words(k.name)), _tail(norm)), []).append(k)

    def find(self, uid: str, name: str, emails: list, phones: list) -> tuple[_Known | None, str]:
        """Whose card is it? By its UID or an address – if the name can be the same person –
        or by the same name together with a same number."""
        known = self.by_uid.get(uid) if uid else None
        if known is not None and known.fits(name):
            return known, "uid"
        for a, _ in emails:
            known = self.by_addr.get(a)
            if known is not None and known.fits(name):
                return known, "address"
        key = " ".join(_words(name))
        for _, norm, _ in phones if key else ():
            for known in self.by_number.get((key, _tail(norm)), ()):
                if known.has_number(norm):
                    return known, "name"
        return None, ""


def _clean_label(label, tr) -> str | None:
    text = cf.clean(label or "", 64)
    return tr(text)[:64] if text else None


def plan(s: Session, cards: list[Card], photos: bool = True, tr=lambda text: text) -> Plan:
    """What an import of these cards would do, card by card, without writing. ``tr``
    translates the labels the readers give ("privat", "Arbeit") for the user."""
    book = _Book(s)
    steps: list[Step] = []
    fresh = new_addresses = with_photo = 0
    for card in cards:
        name = (cf.clean(card.shown, 256) or "")
        if card.group:
            steps.append(Step(card, "skip", name=name, why="group"))
            continue
        emails, seen = [], set()
        for raw, label in card.emails[:MAX_CARD_ADDRESSES * 2]:
            a = cs.norm_address(raw)
            if a and len(a) <= 254 and a.isprintable() and a not in seen:
                seen.add(a)
                emails.append((a, _clean_label(label, tr)))
        phones, norms = [], []
        for raw, label in card.phones[:cf.MAX_PHONES * 2]:
            found = cf.phone(raw)
            if found and not any(cf.same_number(found[1], n) for n in norms):
                norms.append(found[1])
                phones.append((found[0], found[1], _clean_label(label, tr)))
        urls = []
        for raw, label in card.urls[:cf.MAX_URLS * 2]:
            u = cf.url(raw)
            if u and u not in {x for x, _ in urls}:
                urls.append((u, _clean_label(label, tr)))
        if not (name or emails or phones):
            steps.append(Step(card, "skip", name=name, why="empty"))
            continue
        known, by = book.find(card.uid, name, emails, phones)
        if known is None:
            fresh += 1
            uid = card.uid if card.uid and len(card.uid) <= 64 and card.uid not in book.by_uid else ""
            known = _Known(("new", fresh), name or (emails[0][0] if emails else phones[0][0]), uid)
            step = Step(card, "new", known.key, known.name)
            if uid:
                book.by_uid[uid] = known
        elif known.locked:
            steps.append(Step(card, "same", known.key, known.name, by=by))
            continue
        else:
            step = Step(card, "add", known.key, known.name, by=by,
                        card_name=name if name and name.casefold() != known.name.casefold() else "")
        # ---- what is not there yet ----
        for f in FIELDS:
            value = cf.clean(_of(card, f), cf.NAME_PARTS.get(f, 10)) if f != "birthday" else card.birthday
            if value and not known.fields.get(f):
                step.fields[f] = known.fields[f] = value
        for a, label in emails:
            if a in book.by_addr:
                if book.by_addr[a] is not known:
                    step.taken_elsewhere.append(a)
                continue
            if len(known.addresses) >= MAX_CARD_ADDRESSES or new_addresses >= MAX_NEW_ADDRESSES:
                step.over += 1          # addresses, not cards, make pages long (SR5 D5-03)
                continue
            book.by_addr[a] = known
            known.addresses.add(a)
            new_addresses += 1
            step.emails.append((a, label))
        for number, norm, label in phones:
            if not known.has_number(norm) and len(known.numbers) < cf.MAX_PHONES:
                book.number(known, norm)
                step.phones.append((number, norm, label))
        for p in card.postals[:cf.MAX_POSTALS * 2]:
            key = _postal_key(p)
            if key not in known.postals and len(known.postals) < cf.MAX_POSTALS:
                known.postals.add(key)
                step.postals.append({**{k: cf.clean(p.get(k) or "", n) for k, n in cf.POSTAL_PARTS.items()},
                                     "label": _clean_label(p.get("label"), tr)})
        for u, label in urls:
            if u not in known.urls and len(known.urls) < cf.MAX_URLS:
                known.urls.add(u)
                step.urls.append((u, label))
        notes = card.notes.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").strip()
        if notes and not known.notes:
            step.notes, known.notes = notes[:20_000], True
        if (photos and card.photo and not known.photo and with_photo < MAX_PHOTOS
                and contactphoto.plausible(card.photo[1])):      # a broken one is not promised in the preview
            step.photo = known.photo = True
            with_photo += 1
        if step.action == "add" and not step.adds():
            step.action = "same"
        steps.append(step)
    counts = {a: sum(1 for x in steps if x.action == a) for a in ("new", "add", "same", "skip")}
    counts["groups"] = sum(1 for x in steps if x.why == "group")
    counts["over"] = sum(x.over for x in steps)
    return Plan(steps, counts)


def _stamp(c: Contact) -> str:
    """When the contact was last changed, the same whether the database gives the time
    with a zone or without."""
    at = c.updated_at
    if at is None:
        return ""
    if at.tzinfo is not None:
        at = at.astimezone(timezone.utc).replace(tzinfo=None)
    return at.isoformat()


def apply(s: Session, cards: list[Card], *, filename: str = "", tag: str = "", categories: bool = False,
          photos: bool = True, tr=lambda text: text) -> ContactImport:
    """Does what ``plan`` says and writes down how to take it back. Commits in between:
    the contacts first, then learning from mail that is there, in batches."""
    todo = plan(s, cards, photos, tr)
    made: dict[tuple, Contact] = {}
    created: list[Contact] = []
    undo = {"created": [], "added": []}
    new_tags: set[str] = set()
    have_tags = {n.casefold() for n in s.scalars(select(Tag.name))} if (tag or categories) else set()
    bad_photos = tagged = 0
    touched: list[str] = []
    for i, step in enumerate(todo.steps):
        card = step.card
        names = ([tag] if tag else []) + (list(card.categories) if categories else [])
        names = [n for n in dict.fromkeys(tagging.clean_name(x) for x in names) if n]
        if step.action == "skip" or (step.action == "same" and not names):
            continue
        if step.action == "new":
            c = Contact(name=step.name, source="import")
            if card.uid and len(card.uid) <= 64 and s.scalar(select(Contact.id).where(Contact.uid == card.uid)) is None \
                    and not any(x.uid == card.uid for x in created):
                c.uid = card.uid
            c.extra = card.extra or None
            s.add(c)
            s.flush()
            made[step.target] = c
            created.append(c)
            note = None
        else:
            c = made.get(step.target) if isinstance(step.target, tuple) else s.get(Contact, step.target)
            if c is None:
                continue
            note = None
            if c not in created:
                note = {"contact": c.id, "uid": c.uid, "fields": {}, "addresses": [], "phones": [], "postals": [],
                        "urls": [], "notes": None, "photo": None, "tags": []}
                undo["added"].append(note)
        for f, value in step.fields.items():
            setattr(c, f, value)
            if note:
                note["fields"][f] = value
        if step.notes:
            c.notes = step.notes
            if note:
                note["notes"] = step.notes
        for a, label in step.emails:
            c.addresses.append(ContactAddress(address=a, label=label, expect_mode="learn", deviation_count=0))
            touched.append(a)
            if note:
                note["addresses"].append(a)
        for number, norm, label in step.phones:
            c.phones.append(ContactPhone(number=number, number_norm=norm, label=label, position=len(c.phones)))
            if note:
                note["phones"].append(norm)
        for p in step.postals:
            c.postals.append(ContactPostal(position=len(c.postals), **p))
            if note:
                note["postals"].append(list(_postal_key(p)))
        for u, label in step.urls:
            c.urls.append(ContactUrl(url=u, label=label))
            if note:
                note["urls"].append(u)
        if step.photo and card.photo:
            try:
                row = contactphoto.put(s, c, card.photo[1])
                if note:
                    note["photo"] = row.sha256
            except contactphoto.PhotoError:
                bad_photos += 1
        allowed = []
        for n in names:
            if n.casefold() not in have_tags:
                if len(new_tags) >= MAX_TAGS:
                    continue
                new_tags.add(n.casefold())
                have_tags.add(n.casefold())
            allowed.append(n)
        if allowed:
            before = {t.tag_id for t in c.tags}
            cs.set_tags(s, c, [t.tag.name for t in c.tags] + allowed[:max(0, cs.MAX_TAGS - len(c.tags))])
            tagged += 1
            if note:
                note["tags"] = [t.tag_id for t in c.tags if t.tag_id not in before]
        c.updated_at = utcnow()
        if (i + 1) % BATCH == 0:
            s.flush()
    s.flush()
    # a contact the import made goes with an undo only while it is as the import left it
    undo["created"] = [{"id": c.id, "uid": c.uid, "at": _stamp(c)} for c in created]
    for note in undo["added"]:
        if not (note["fields"] or note["addresses"] or note["phones"] or note["postals"] or note["urls"]
                or note["notes"] or note["photo"] or note["tags"]):
            note["contact"] = None
    undo["added"] = [n for n in undo["added"] if n["contact"]]
    stats = {**todo.counts, "addresses": len(touched), "bad_photos": bad_photos, "tagged": tagged}
    record = ContactImport(filename=filename[:255], stats=stats, undo=undo)
    s.add(record)
    s.commit()        # the new entries first; then the checks in batches (each releases the lock)
    with_mail: set[str] = set()
    sender = func.lower(Message.from_addr)
    for i in range(0, len(touched), 500):
        with_mail |= set(s.scalars(select(sender).where(sender.in_(touched[i:i + 500])).distinct()))
    for i, a in enumerate(sorted(with_mail), 1):
        ca = s.scalar(select(ContactAddress).where(ContactAddress.address == a))
        if ca is not None:
            cs.set_expectation(s, ca, "learn")      # learns from mail already there
            cs.recheck_address(s, a)
        if i % BATCH == 0:
            s.commit()
    s.commit()
    return record


def undo(s: Session, record: ContactImport) -> dict:
    """Takes an import back. A contact it made goes – unless it was changed since (edited,
    merged with another one): that one stays. What the import added to other contacts
    goes where it is still as the import wrote it; fields and notes it filled are emptied
    again where nobody changed them. Returns {"removed", "restored", "kept"}."""
    data = record.undo or {}
    out = {"removed": 0, "restored": 0, "kept": 0}
    if record.undone_at is not None:
        return out
    gone_tags: set[int] = set()
    cleared: list[str] = []
    for item in data.get("created", []):
        c = s.get(Contact, item.get("id")) if isinstance(item, dict) else None
        if c is None or c.uid != item.get("uid"):
            continue                    # gone already (the number may belong to another contact by now)
        if _stamp(c) != item.get("at"):
            out["kept"] += 1
            continue
        cleared += [a.address for a in c.addresses]
        gone_tags |= cs.tag_ids_of(c)
        s.delete(c)
        out["removed"] += 1
    s.flush()
    for note in data.get("added", []):
        c = s.get(Contact, note.get("contact"))
        if c is None or c.uid != note.get("uid"):
            continue
        for f, value in (note.get("fields") or {}).items():
            if f in FIELDS and getattr(c, f) == value:
                setattr(c, f, None)
        if note.get("notes") and c.notes == note["notes"]:
            c.notes = None
        for row in [a for a in c.addresses if a.address in set(note.get("addresses") or ())]:
            cleared.append(row.address)
            gone_tags |= {t.tag_id for t in row.tags}
            c.addresses.remove(row)
        for row in [p for p in c.phones if p.number_norm in set(note.get("phones") or ())]:
            c.phones.remove(row)
        keys = {tuple(k) for k in note.get("postals") or ()}
        for row in [p for p in c.postals
                    if _postal_key({k: getattr(p, k) for k in ("street", "postal_code", "city")}) in keys]:
            c.postals.remove(row)
        for row in [u for u in c.urls if u.url in set(note.get("urls") or ())]:
            c.urls.remove(row)
        if note.get("photo") and c.photo_sha == note["photo"]:
            contactphoto.remove(s, c)
        for row in [t for t in c.tags if t.tag_id in set(note.get("tags") or ())]:
            c.tags.remove(row)
            gone_tags.add(row.tag_id)
        c.updated_at = utcnow()
        out["restored"] += 1
    s.flush()
    for a in cleared:
        cs.clear_address(s, a)
    cs.drop_unused(s, gone_tags)
    record.undone_at = utcnow()
    return out


def recent(s: Session, limit: int = 5) -> list[ContactImport]:
    return list(s.scalars(select(ContactImport).order_by(ContactImport.id.desc()).limit(limit)))


def as_card(c: Contact, photo: tuple[str, bytes] | None = None) -> Card:
    """A contact as a card, for export and for devices."""
    return Card(
        uid=c.uid, name=c.name, given=c.given_name or "", family=c.family_name or "", prefix=c.prefix or "",
        suffix=c.suffix or "", nickname=c.nickname or "", organization=c.organization or "",
        job_title=c.job_title or "", birthday=c.birthday or "", notes=c.notes or "",
        emails=[(a.address, a.label) for a in c.addresses], phones=[(p.number, p.label) for p in c.phones],
        postals=[{"label": p.label, **{k: getattr(p, k) for k in cf.POSTAL_PARTS}} for p in c.postals],
        urls=[(u.url, u.label) for u in c.urls], photo=photo, extra=list(c.extra or ()))


def duplicates(s: Session) -> list[dict]:
    """Contacts that may be the same person: the same name, or a number in common.
    [{"why": name | number, "what": text, "ids": [...]}] – nothing is merged by itself."""
    rows = list(s.scalars(select(Contact).options(selectinload(Contact.phones))
                          .where(Contact.shared_from.is_(None)).order_by(Contact.id)))
    groups: dict[frozenset, dict] = {}
    by_name: dict[str, list[Contact]] = {}
    for c in rows:
        key = " ".join(c.name.casefold().split())
        if key and "@" not in key:
            by_name.setdefault(key, []).append(c)
    for key, same in by_name.items():
        if len(same) > 1:
            groups[frozenset(c.id for c in same)] = {"why": "name", "what": same[0].name, "ids": [c.id for c in same]}
    by_tail: dict[str, list[list]] = {}          # end of number -> clusters [[norm, number, {ids}]]
    for c in rows:
        for p in c.phones:
            if len(p.number_norm) < 7:
                continue
            clusters = by_tail.setdefault(_tail(p.number_norm), [])
            hit = next((x for x in clusters if cf.same_number(x[0], p.number_norm)), None)
            if hit is None:
                clusters.append([p.number_norm, p.number, {c.id}])
            else:
                hit[2].add(c.id)
    for clusters in by_tail.values():
        for _, number, ids in clusters:
            if len(ids) > 1:
                groups.setdefault(frozenset(ids), {"why": "number", "what": number, "ids": sorted(ids)})
    return sorted(groups.values(), key=lambda g: (g["why"] != "name", g["what"].casefold()))


def name_suggestions(s: Session) -> list[tuple[Contact, str, str]]:
    """Contacts without stored name parts whose name looks like "given family":
    two or three words, letters only. (contact, given, family) – offered, never applied by itself."""
    out = []
    for c in s.scalars(select(Contact).where(Contact.given_name.is_(None), Contact.family_name.is_(None),
                                             Contact.organization.is_(None), Contact.shared_from.is_(None))
                       .order_by(func.lower(Contact.name))):
        words = c.name.split()
        if 2 <= len(words) <= 3 and all(w.replace("-", "").replace("'", "").replace(".", "").isalpha() for w in words) \
                and not any(w.isupper() and len(w) > 3 for w in words):
            out.append((c, " ".join(words[:-1]), words[-1]))
    return out
