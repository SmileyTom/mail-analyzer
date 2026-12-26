"""Address book: change one field at a time, put contacts together, and take the last
removal or merge back.

The contact page saves every change on its own (``apply``), so two open windows never
overwrite each other's fields. What the user can take back lies in one UserSetting per
user (``contact_undo``): only the last step, and a merge only while nothing it touched
was changed afterwards.
"""

from __future__ import annotations

import secrets
from datetime import datetime

from sqlalchemy import DateTime, inspect, select
from sqlalchemy.orm import Session, selectinload

from . import contactfields as cf
from . import contacts as cs
from . import tags, tenancy
from .models import (Contact, ContactAddress, ContactDomain, ContactPhone, ContactPostal, ContactTag, ContactUrl,
                     Message, UserSetting, utcnow)

UNDO_KEY = "contact_undo"
MAX_NOTES = 20_000
MAX_MERGE = 200         # contacts at once

GONE = "Den Eintrag gibt es nicht mehr. Bitte die Seite neu laden."
ERRORS = {
    "gone": GONE,
    "bad": "Ungültige Angabe",
    "name": "Der Name darf nicht leer sein",
    "tag": "Tag-Name fehlt",
    "tags": "Mehr als 20 Tags sind hier nicht möglich",
    "address": "Das ist keine gültige E-Mail-Adresse",
    "address_domain": "Das ist eine Domain. Ganze Domains trägst du weiter unten ein.",
    "address_taken": "Diese Adresse steht schon bei einem anderen Kontakt",
    "address_here": "Diese Adresse steht schon hier",
    "domain": "Das ist keine gültige Domain",
    "suffix": "Das ist eine öffentliche Endung, unter der sich jeder eine Domain holen kann",
    "domain_taken": "Diese Domain steht schon bei einem anderen Kontakt",
    "domain_here": "Diese Domain steht schon hier",
    "domains": "Mehr als 50 Domains sind an einem Kontakt nicht möglich",
    "last": "Das ist der letzte Eintrag dieses Kontakts",
    "few": "Bitte mindestens zwei Kontakte auswählen",
    "many": "Bitte höchstens 200 Kontakte auf einmal auswählen",
    "notes": "Die Notizen sind zusammen zu lang",
    "undo": "Das lässt sich nicht mehr rückgängig machen, weil danach etwas geändert wurde",
    "phone": "Das ist keine gültige Telefonnummer",
    "phone_here": "Diese Nummer steht schon hier",
    "phones": "Mehr als 30 Nummern sind an einem Kontakt nicht möglich",
    "postal": "Bitte mindestens Straße oder Ort angeben",
    "postals": "Mehr als 10 Anschriften sind an einem Kontakt nicht möglich",
    "url": "Das ist keine gültige Webadresse",
    "url_here": "Diese Webadresse steht schon hier",
    "urls": "Mehr als 10 Webadressen sind an einem Kontakt nicht möglich",
    "birthday": "Bitte als Datum angeben, zum Beispiel 17.05.1980 oder 17.05.",
    "new": "Bitte einen Namen, eine E-Mail-Adresse, eine Domain oder eine Telefonnummer angeben",
    "shared_ro": "Diesen Kontakt teilt jemand mit dir nur zum Lesen. Ändern kann ihn, wem er gehört.",
    "shared_merge": "Kontakte, die jemand mit dir teilt, lassen sich nicht zusammenfassen",
}


class EditError(Exception):
    """``key`` names the text in ERRORS."""

    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


# ------------------------------------------------------------------ one field
def _one(rows, ident):
    row = next((r for r in rows if r.id == ident), None)
    if row is None:
        raise EditError("gone")
    return row


def _owner(c: Contact, level, ident):
    if level == "c":
        return c
    if level not in ("a", "d"):
        raise EditError("bad")
    return _one(c.addresses if level == "a" else c.domains, ident)


def _flag(value) -> bool:
    if not isinstance(value, bool):
        raise EditError("bad")
    return value


# what the receiver of a contact shared for reading may still do: their own notes and tags
# and whether the birthday is in their own calendar
READ_ONLY_OPS = {"notes", "tag_add", "tag_remove", "inherit", "birthday_shown", "on_devices"}


def entries(c: Contact) -> int:
    """What makes a contact worth keeping besides its name: the last of these cannot
    be removed, the page offers to delete the contact instead."""
    return len(c.addresses) + len(c.domains) + len(c.phones) + len(c.postals)


def _line(value, limit: int) -> str | None:
    if value is not None and not isinstance(value, str):
        raise EditError("bad")
    return cf.clean(value or "", limit)


def set_part(c: Contact, field: str, value) -> None:
    """A part of the name, the organisation or the job title. The shown name follows
    as long as nobody chose another one."""
    if not isinstance(field, str) or field not in cf.NAME_PARTS:
        raise EditError("bad")
    before = cf.composed(c.given_name, c.family_name, c.organization)
    setattr(c, field, _line(value, cf.NAME_PARTS[field]))
    after = cf.composed(c.given_name, c.family_name, c.organization)
    # a name the app put there itself – an address, a domain or a number – is nobody's choice either
    stand_in = {a.address for a in c.addresses} | {d.domain for d in c.domains} | {p.number for p in c.phones}
    if after and (c.name in ("", before) or c.name in stand_in):
        c.name = after[:256]


def add_phone(c: Contact, number, label=None) -> ContactPhone:
    found = cf.phone(number)
    if found is None:
        raise EditError("phone")
    if any(p.number_norm == found[1] for p in c.phones):
        raise EditError("phone_here")
    if len(c.phones) >= cf.MAX_PHONES:
        raise EditError("phones")
    row = ContactPhone(number=found[0], number_norm=found[1], label=_line(label, 64),
                       position=max((p.position for p in c.phones), default=-1) + 1)
    c.phones.append(row)
    return row


def add_postal(c: Contact, values) -> ContactPostal:
    if not isinstance(values, dict):
        raise EditError("bad")
    parts = {k: _line(values.get(k), n) for k, n in cf.POSTAL_PARTS.items()}
    if not (parts["street"] or parts["city"]):
        raise EditError("postal")
    if len(c.postals) >= cf.MAX_POSTALS:
        raise EditError("postals")
    row = ContactPostal(label=_line(values.get("label"), 64),
                        position=max((p.position for p in c.postals), default=-1) + 1, **parts)
    c.postals.append(row)
    return row


def add_url(c: Contact, value, label=None) -> ContactUrl:
    address = cf.url(value) if isinstance(value, str) else None
    if address is None:
        raise EditError("url")
    if any(u.url == address for u in c.urls):
        raise EditError("url_here")
    if len(c.urls) >= cf.MAX_URLS:
        raise EditError("urls")
    row = ContactUrl(url=address, label=_line(label, 64))
    c.urls.append(row)
    return row


def _more(s: Session, c: Contact, op: str, ident, value, data: dict) -> str | None:
    """The fields besides name, notes, e-mail addresses and domains. Returns the mark for undo."""
    if op == "part":
        set_part(c, data.get("field"), value)
    elif op == "birthday_shown":
        c.birthday_in_calendar = value is True or value == "on"
    elif op == "on_devices":
        c.on_devices = value is True or value == "on"
    elif op == "birthday":
        when = cf.birthday(value)
        if when is None:
            raise EditError("birthday")
        c.birthday = when or None
    elif op == "add_phone":
        number, label = (value.get("number"), value.get("label")) if isinstance(value, dict) else (value, None)
        add_phone(c, number, label)
    elif op == "phone":
        row, found = _one(c.phones, ident), cf.phone(value)
        if found is None:
            raise EditError("phone")
        if any(p.number_norm == found[1] and p is not row for p in c.phones):
            raise EditError("phone_here")
        row.number, row.number_norm = found
    elif op == "phone_label":
        _one(c.phones, ident).label = _line(value, 64)
    elif op == "add_postal":
        add_postal(c, value)
    elif op == "postal":
        row, field = _one(c.postals, ident), data.get("field")
        if field == "label":
            row.label = _line(value, 64)
        elif isinstance(field, str) and field in cf.POSTAL_PARTS:
            setattr(row, field, _line(value, cf.POSTAL_PARTS[field]))
        else:
            raise EditError("bad")
    elif op == "add_url":
        add_url(c, value)
    elif op in ("drop_phone", "drop_postal", "drop_url"):
        kind = op[5:]
        rows = {"phone": c.phones, "postal": c.postals, "url": c.urls}[kind]
        row = _one(rows, ident)
        if kind != "url" and entries(c) == 1:
            raise EditError("last")
        shown = row.number if kind == "phone" else row.url if kind == "url" else ", ".join(cf.postal_lines(row))
        dumped = _dump(row)
        rows.remove(row)
        s.flush()
        return _remember(s, kind, c.id, shown, {"row": dumped})
    else:
        raise EditError("bad")
    return None


def apply(s: Session, c: Contact, data: dict) -> str | None:
    """One change of the contact page. Returns the mark for "undo", if there is one."""
    op, ident, value = data.get("op"), data.get("id"), data.get("value")
    text = value if isinstance(value, str) else ""
    mark = None
    if c.shared_level == "read" and op not in READ_ONLY_OPS:
        raise EditError("shared_ro")
    if op == "name":
        name = " ".join(text.split())[:256]
        if not name:
            raise EditError("name")
        c.name = name
    elif op == "notes":
        c.notes = text.replace("\x00", "").strip()[:MAX_NOTES] or None
    elif op == "label":
        _one(c.addresses, ident).label = " ".join(text.replace("\x00", "").split())[:64] or None
    elif op == "mode":
        ca = _one(c.addresses, ident)
        if text not in ("learn", "manual", "off", "learned") or text == "learned" != ca.expect_mode:
            raise EditError("bad")
        cs.set_expectation(s, ca, text)
        s.flush()
        cs.recheck_address(s, ca.address)
    elif op == "inherit":
        _one(c.addresses, ident).inherit_tags = _flag(value)
    elif op == "sub":
        _one(c.domains, ident).include_sub = _flag(value)
    elif op == "auto":
        _one(c.domains, ident).auto_add = _flag(value)
    elif op == "tag_add":
        owner = _owner(c, data.get("level"), ident)
        tag = tags.named(s, text)
        if tag is None:
            raise EditError("tag")
        if tag.id not in {t.tag_id for t in owner.tags}:
            if len(owner.tags) >= cs.MAX_TAGS:
                raise EditError("tags")
            owner.tags.append(ContactTag(tag_id=tag.id, tag=tag))
    elif op == "tag_remove":
        owner = _owner(c, data.get("level"), ident)
        row = next((t for t in owner.tags if t.tag.name.lower() == text.strip().lower()), None)
        if row is not None:         # gone already: that is what was wanted
            owner.tags.remove(row)
            s.flush()
            cs.drop_unused(s, {row.tag_id})
    elif op == "add_address":
        _add_addresses(s, c, text)
    elif op == "found":
        for a in (value if isinstance(value, list) else [])[:200]:
            n = cs.norm_address(a) if isinstance(a, str) else None
            if n and len(n) <= 254 and cs.find_address(s, n) is None:
                _new_address(s, c, n)
    elif op == "add_domain":
        _add_domain(s, c, text)
    elif op == "again":
        d = _one(c.domains, ident)
        d.skipped = [a for a in d.skipped or [] if a != text] or None
    elif op in ("drop_address", "drop_domain"):
        row = _one(c.addresses if op == "drop_address" else c.domains, ident)
        if entries(c) == 1:
            raise EditError("last")
        mark = _drop_address(s, c, row) if op == "drop_address" else _drop_domain(s, c, row)
    else:
        mark = _more(s, c, op, ident, value, data)
    c.updated_at = utcnow()
    s.flush()
    return mark


def _add_addresses(s: Session, c: Contact, text: str) -> None:
    found = [a for a in cs.parse_addresses(text[:4000]) if len(a) <= 254]
    if not found:
        raise EditError("address_domain" if cs.norm_domain(text) else "address")
    for a in found:
        other = cs.find_address(s, a)
        if other is not None:
            raise EditError("address_here" if other.contact_id == c.id else "address_taken")
    for a in found:
        _new_address(s, c, a)


def _new_address(s: Session, c: Contact, address: str) -> None:
    ca = ContactAddress(address=address, expect_mode="learn", deviation_count=0)
    c.addresses.append(ca)
    dom = cs.find_domain(s, address)
    if dom is not None and address in (dom.skipped or ()):      # wanted again, by hand
        dom.skipped = [a for a in dom.skipped if a != address] or None
    s.flush()
    cs.set_expectation(s, ca, "learn")
    s.flush()
    cs.recheck_address(s, address)


def _add_domain(s: Session, c: Contact, text: str) -> ContactDomain:
    d = cs.norm_domain(text)
    if d is None:
        raise EditError("domain")
    if cs.public_suffix(d):
        raise EditError("suffix")
    row = s.scalar(select(ContactDomain).where(ContactDomain.domain == d))
    if row is not None:
        raise EditError("domain_here" if row.contact_id == c.id else "domain_taken")
    if len(c.domains) >= cs.MAX_DOMAINS:
        raise EditError("domains")
    return cs.add_domain(s, c, d)


# ----------------------------------------------------------------------- undo
def _dump(row) -> dict:
    out = {}
    for col in inspect(type(row)).columns:
        v = getattr(row, col.key)
        out[col.key] = v.isoformat() if isinstance(v, datetime) else v
    return out


def _load(model, data: dict):
    values = {}
    for col in inspect(model).columns:
        if col.key in data:
            v = data[col.key]
            values[col.key] = datetime.fromisoformat(v) if v and isinstance(col.type, DateTime) else v
    if model is Contact and not isinstance(values.get("on_devices"), bool):
        values["on_devices"] = True     # kept from before contacts could be taken off the devices: it was on them
    return model(**values)


def _dump_tags(owner) -> list[dict]:
    return [{"id": t.tag_id, "name": t.tag.name, "color": t.tag.color,
             "at": t.created_at.isoformat() if t.created_at else None} for t in owner.tags]


def _put_tags(s: Session, owner, wanted: list[dict]) -> None:
    """Exactly these tags, with the dates they had: older mail is judged by them."""
    keep = {}
    for w in wanted:
        tag = tags.named(s, w["name"], w.get("color"))
        if tag is not None:
            keep[tag.id] = (tag, w.get("at"))
    for row in list(owner.tags):
        if row.tag_id not in keep:
            owner.tags.remove(row)
    have = {row.tag_id: row for row in owner.tags}
    for tid, (tag, at) in keep.items():
        when = datetime.fromisoformat(at) if at else None
        if tid not in have:
            owner.tags.append(ContactTag(tag_id=tid, tag=tag, **({"created_at": when} if when else {})))
        elif when:
            have[tid].created_at = when
    s.flush()


def _remember(s: Session, kind: str, contact_id: int, name: str, data: dict) -> str:
    uid, mark = tenancy.owner_default(), secrets.token_hex(8)
    row = s.get(UserSetting, (uid, UNDO_KEY))
    if row is None:
        row = UserSetting(owner_id=uid, key=UNDO_KEY)
        s.add(row)
    row.value = {"mark": mark, "kind": kind, "contact": contact_id, "name": name, "data": data}
    row.updated_at = utcnow()
    return mark


def forget(s: Session) -> None:
    """A contact was deleted: nothing of it stays behind."""
    row = s.get(UserSetting, (tenancy.owner_default(), UNDO_KEY))
    if row is not None:
        s.delete(row)


def _drop_address(s: Session, c: Contact, ca: ContactAddress) -> str:
    dom = cs.find_domain(s, ca.address)
    listed = dom is not None and ca.address in (dom.skipped or ())
    data = {"row": _dump(ca), "tags": _dump_tags(ca), "skipped": dom is not None and not listed}
    gone, address = {t.tag_id for t in ca.tags}, ca.address
    cs.skip_address(s, address)
    c.addresses.remove(ca)
    s.flush()
    cs.clear_address(s, address)
    cs.drop_unused(s, gone)
    return _remember(s, "address", c.id, address, data)


def _drop_domain(s: Session, c: Contact, d: ContactDomain) -> str:
    data = {"row": _dump(d), "tags": _dump_tags(d)}
    gone, name = {t.tag_id for t in d.tags}, d.domain
    c.domains.remove(d)
    s.flush()
    cs.drop_unused(s, gone)
    return _remember(s, "domain", c.id, name, data)


def undo(s: Session, mark: str) -> int:
    """Takes the last removal or merge back; returns the contact to show."""
    row = s.get(UserSetting, (tenancy.owner_default(), UNDO_KEY))
    todo = row.value if row is not None else None
    if not todo or not secrets.compare_digest(str(todo["mark"]).encode(), mark.encode()):
        raise EditError("undo")
    c = s.get(Contact, todo["contact"])
    if c is None:
        raise EditError("undo")
    if todo["kind"] in _ROWS:
        _undo_row(c, todo["kind"], todo["data"])
    else:
        {"address": _undo_address, "domain": _undo_domain, "merge": _undo_merge}[todo["kind"]](s, c, todo["data"])
    c.updated_at = utcnow()
    s.delete(row)
    s.flush()
    return c.id


def _undo_address(s: Session, c: Contact, data: dict) -> None:
    address = data["row"]["address"]
    if cs.find_address(s, address) is not None:
        raise EditError("undo")
    ca = _load(ContactAddress, {k: v for k, v in data["row"].items() if k != "id"})
    if ca.learned_from_message_id and s.get(Message, ca.learned_from_message_id) is None:
        ca.learned_from_message_id = None
    c.addresses.append(ca)
    s.flush()
    _put_tags(s, ca, data["tags"])
    dom = cs.find_domain(s, address)
    if data["skipped"] and dom is not None:
        dom.skipped = [a for a in dom.skipped or [] if a != address] or None
    cs.recheck_address(s, address)


def _undo_domain(s: Session, c: Contact, data: dict) -> None:
    if s.scalar(select(ContactDomain.id).where(ContactDomain.domain == data["row"]["domain"])) is not None:
        raise EditError("undo")
    d = _load(ContactDomain, {k: v for k, v in data["row"].items() if k != "id"})
    c.domains.append(d)
    s.flush()
    _put_tags(s, d, data["tags"])


_ROWS = {"phone": (ContactPhone, "phones"), "postal": (ContactPostal, "postals"), "url": (ContactUrl, "urls")}


def _undo_row(c: Contact, kind: str, data: dict) -> None:
    model, attr = _ROWS[kind]
    rows = getattr(c, attr)
    row = _load(model, {k: v for k, v in data["row"].items() if k not in ("id", "contact_id")})
    if kind == "phone" and any(p.number_norm == row.number_norm for p in rows):
        raise EditError("undo")
    if kind == "url" and any(u.url == row.url for u in rows):
        raise EditError("undo")
    if len(rows) >= {"phone": cf.MAX_PHONES, "postal": cf.MAX_POSTALS, "url": cf.MAX_URLS}[kind]:
        raise EditError("undo")
    rows.append(row)


# ---------------------------------------------------------------------- merge
def _everything():
    return [selectinload(Contact.addresses).selectinload(ContactAddress.tags), selectinload(Contact.tags),
            selectinload(Contact.domains).selectinload(ContactDomain.tags),
            selectinload(Contact.phones), selectinload(Contact.postals), selectinload(Contact.urls)]


_PERSON = (*cf.NAME_PARTS, "birthday")


def _more_shape(c: Contact) -> dict:
    return {"person": [getattr(c, k) for k in _PERSON],
            "phones": sorted([p.number_norm, p.label or ""] for p in c.phones),
            "postals": sorted([p.label or "", *((getattr(p, k) or "") for k in cf.POSTAL_PARTS)] for p in c.postals),
            "urls": sorted(u.url for u in c.urls)}


def same_domain(s: Session) -> list[dict]:
    """Domains with more than one contact, subdomains counted to the domain they belong
    to. Mailbox providers come last: their customers have nothing to do with each other."""
    from .brands import freemail
    from .verdict import org_domain
    groups: dict[str, set[int]] = {}
    own = select(Contact.id).where(Contact.shared_from.is_(None))       # what others share is not to be merged
    for cid, host in [*((cid, a.rpartition("@")[2]) for cid, a in
                        s.execute(select(ContactAddress.contact_id, ContactAddress.address)
                                  .where(ContactAddress.contact_id.in_(own)))),
                      *s.execute(select(ContactDomain.contact_id, ContactDomain.domain))]:
        groups.setdefault(org_domain(host) or host, set()).add(cid)
    out = [{"domain": d, "ids": ids, "freemail": bool(freemail(d))} for d, ids in groups.items() if len(ids) > 1]
    return sorted(out, key=lambda g: (g["freemail"], -len(g["ids"]), g["domain"]))


def load(s: Session, ids) -> list[Contact]:
    """The contacts to put together; first the one that stays: with the domain, else with most addresses."""
    rows = list(s.scalars(select(Contact).options(*_everything()).where(Contact.id.in_(ids))))
    return sorted(rows, key=lambda c: (not c.domains, -len(c.addresses), c.id))


def _min(a: datetime | None, b: datetime | None) -> datetime | None:
    return min(a, b, key=cs._aware) if a and b else a or b


def _shape(c: Contact, known: set[int]) -> dict:
    """What a merge touched, to see whether it was changed since. New addresses that
    joined by themselves do not count."""
    def ids(owner):
        return sorted(t.tag_id for t in owner.tags)
    return {"name": c.name, "notes": c.notes, "tags": ids(c), **_more_shape(c),
            "addresses": sorted([a.id, a.label, a.inherit_tags, ids(a)] for a in c.addresses
                                if a.id in known or not a.is_new),
            "domains": sorted([d.id, d.include_sub, d.auto_add, ids(d)] for d in c.domains)}


def merge(s: Session, ids: list[int], name: str = "", whole: str = "", person: bool = False) -> tuple[int, str]:
    """Several contacts become one. Every address and domain keeps the tags it gave to
    mail before, no more and no less; names, labels and notes stay readable. ``whole``:
    also take in this whole domain. ``person``: the contacts are one and the same person –
    name parts, birthday and photo that the one who stays lacks come from the others, and
    nothing is labelled with a former name. Returns the contact and the mark for undo."""
    if len(set(ids)) > MAX_MERGE:
        raise EditError("many")
    rows = load(s, set(ids))
    if len(rows) < 2:
        raise EditError("few")
    if any(c.shared_from for c in rows):
        raise EditError("shared_merge")
    target, others = rows[0], rows[1:]
    on_devices = any(c.on_devices for c in rows)     # what was on the devices stays there
    if sum(len(c.domains) for c in rows) > cs.MAX_DOMAINS:
        raise EditError("domains")
    name = " ".join(name.replace("\x00", "").split())[:256] or target.name
    notes = "\n\n".join((f"{c.name}:\n" if c.name != name else "") + c.notes for c in rows if c.notes)
    if len(notes) > MAX_NOTES:
        raise EditError("notes")
    # nothing is left behind: what does not fit is said before anything is put together
    numbers: list[str] = []
    for c in rows:
        numbers += [p.number_norm for p in c.phones if not any(cf.same_number(p.number_norm, n) for n in numbers)]
    if len(numbers) > cf.MAX_PHONES:
        raise EditError("phones")
    if sum(len(c.postals) for c in rows) > cf.MAX_POSTALS:
        raise EditError("postals")
    if len({u.url for c in rows for u in c.urls}) > cf.MAX_URLS:
        raise EditError("urls")
    before = {"contacts": [{"row": _dump(c), "tags": _dump_tags(c)} for c in rows],
              "addresses": [{**{k: getattr(a, k) for k in ("id", "contact_id", "label", "inherit_tags")},
                             "tags": _dump_tags(a)} for c in rows for a in c.addresses],
              "domains": [{"id": d.id, "contact_id": d.contact_id, "tags": _dump_tags(d)} for c in rows for d in c.domains],
              "more": {kind: [_dump(r) for c in rows for r in getattr(c, attr)] for kind, (_, attr) in _ROWS.items()},
              "photos": _dump_photos(s, rows)}

    def given(*tag_rows) -> dict[int, ContactTag]:
        return {t.tag_id: t for t in tag_rows}
    old_dom = {d.id: given(*c.tags, *d.tags) for c in rows for d in c.domains}
    old_addr = {a.id: given(*cs.rule_tags(a, cs.find_domain(s, a.address))) for c in rows for a in c.addresses}
    info = {tid: (t.tag, t.created_at) for m in (*old_dom.values(), *old_addr.values()) for tid, t in m.items()}
    common = set.intersection(*({t.tag_id for t in c.tags} for c in rows))
    since = {tid: None for tid in common}
    for c in rows:
        for t in c.tags:
            if t.tag_id in common:
                since[t.tag_id] = _min(since[t.tag_id], t.created_at)
    wanted_tags = [{"name": t["name"], "color": t["color"], "at": since[t["id"]].isoformat() if since[t["id"]] else None}
                   for t in before["contacts"][0]["tags"] if t["id"] in common]
    dates = {(k, i, tid): t.created_at for k, m in (("d", old_dom), ("a", old_addr)) for i, x in m.items() for tid, t in x.items()}
    for c in rows if not person else ():
        for a in c.addresses:       # who this was stays readable
            if c.name != name and c.name.lower() != a.address and c.name != (a.label or ""):
                a.label = (f"{c.name} · {a.label}" if a.label else c.name)[:64]
    for row in (*target.phones, *target.postals) if not person else ():   # the one that stays: the same
        row.label = _whose(target.name, name, row.label)
    if person:
        for key in _PERSON:
            if not getattr(target, key):
                setattr(target, key, next((getattr(o, key) for o in others if getattr(o, key)), None))
        donor = next((o for o in others if o.photo_sha), None) if not target.photo_sha else None
        if donor is not None:
            from . import contactphoto
            contactphoto.put_made(s, target, contactphoto.get(s, donor))
    for o in others:
        for a in list(o.addresses):
            target.addresses.append(a)
        for d in list(o.domains):
            target.domains.append(d)
        # numbers, postal addresses and web pages come along, each one once; whose they were stays readable
        for p in list(o.phones):
            if not any(cf.same_number(p.number_norm, x.number_norm) for x in target.phones):
                target.phones.append(ContactPhone(number=p.number, number_norm=p.number_norm, position=len(target.phones),
                                                  label=p.label if person else _whose(o.name, name, p.label)))
        for p in list(o.postals):
            if not cf.postal_empty({k: getattr(p, k) for k in cf.POSTAL_PARTS}):
                target.postals.append(ContactPostal(label=p.label if person else _whose(o.name, name, p.label),
                                                    position=len(target.postals),
                                                    **{k: getattr(p, k) for k in cf.POSTAL_PARTS}))
        for u in list(o.urls):
            if u.url not in {x.url for x in target.urls}:
                target.urls.append(ContactUrl(url=u.url, label=u.label))
    s.flush()
    for o in others:
        s.expire(o)
        s.delete(o)
    s.flush()
    _put_tags(s, target, wanted_tags)

    def own(kind, owner, old: dict) -> None:
        for tid in old:
            if tid not in {t.tag_id for t in owner.tags}:
                owner.tags.append(ContactTag(tag_id=tid, tag=info[tid][0], created_at=dates[kind, owner.id, tid] or utcnow()))
    for d in target.domains:
        own("d", d, {t: 1 for t in old_dom[d.id] if t not in common})
    s.flush()
    for a in target.addresses:
        old, now = old_addr[a.id], {t.tag_id for t in cs.rule_tags(a, cs.find_domain(s, a.address))}
        if now - set(old):          # the new contact would add something: this address keeps its own
            a.inherit_tags = False
            own("a", a, old)
        else:
            own("a", a, {t: 1 for t in old if t not in now})
    target.name, target.notes, target.updated_at = name, notes or None, utcnow()
    target.on_devices = on_devices
    if whole and cs.norm_domain(whole) not in {d.domain for d in target.domains}:
        _add_domain(s, target, whole)
    s.flush()
    known = {a["id"] for a in before["addresses"]}
    before["after"] = _shape(target, known)
    return target.id, _remember(s, "merge", target.id, name, before)


def _dump_photos(s: Session, rows: list[Contact]) -> list[dict]:
    from . import contactphoto
    return [contactphoto.dump(c.id, p) for c in rows if c.photo_sha for p in [contactphoto.get(s, c)] if p is not None]


def _whose(was: str, name: str, label: str | None) -> str | None:
    if was == name:
        return label
    return (f"{was} · {label}" if label else was)[:64]


def _undo_merge(s: Session, c: Contact, data: dict) -> None:
    known = {a["id"] for a in data["addresses"]}
    if _shape(c, known) != data["after"]:
        raise EditError("undo")
    contacts = {c.id: c}
    for x in data["contacts"]:
        if x["row"]["id"] != c.id:
            if s.get(Contact, x["row"]["id"]) is not None:
                raise EditError("undo")
            contacts[x["row"]["id"]] = _load(Contact, x["row"])
            s.add(contacts[x["row"]["id"]])
        else:
            c.name, c.notes = x["row"]["name"], x["row"]["notes"]
            if isinstance(x["row"].get("on_devices"), bool):
                c.on_devices = x["row"]["on_devices"]
            for key in _PERSON:
                if key in x["row"]:
                    setattr(c, key, x["row"][key])
    s.flush()
    if "photos" in data:        # each contact its own photo again
        from . import contactphoto
        for cid, row in contacts.items():
            contactphoto.remove(s, row)
        s.flush()
        for old in data["photos"]:
            contactphoto.restore(s, contacts[old["contact_id"]], old)
    for kind, (model, attr) in _ROWS.items():       # as they were, each at its contact again
        if kind not in data.get("more", {}):
            continue
        getattr(c, attr).clear()
        s.flush()
        for old in data["more"][kind]:
            row = _load(model, {k: v for k, v in old.items() if k not in ("id", "contact_id")})
            getattr(contacts[old["contact_id"]], attr).append(row)
    addresses, domains = {a.id: a for a in c.addresses}, {d.id: d for d in c.domains}
    for old in data["addresses"]:
        a = addresses[old["id"]]
        a.label, a.inherit_tags = old["label"], old["inherit_tags"]
        _put_tags(s, a, old["tags"])
        if old["contact_id"] != c.id:
            contacts[old["contact_id"]].addresses.append(a)
    for old in data["domains"]:
        d = domains.pop(old["id"])
        _put_tags(s, d, old["tags"])
        if old["contact_id"] != c.id:
            contacts[old["contact_id"]].domains.append(d)
    for d in domains.values():      # the whole domain the merge took in
        c.domains.remove(d)
    s.flush()
    for x in data["contacts"]:
        _put_tags(s, contacts[x["row"]["id"]], x["tags"])


def last_merge(s: Session) -> dict | None:
    """The merge that can still be taken back: {"mark", "name", "contact"}."""
    row = s.get(UserSetting, (tenancy.owner_default(), UNDO_KEY))
    v = row.value if row is not None else None
    if not v or v["kind"] != "merge":
        return None
    c = s.get(Contact, v["contact"])
    if c is None or _shape(c, {a["id"] for a in v["data"]["addresses"]}) != v["data"]["after"]:
        return None
    return {k: v[k] for k in ("mark", "name", "contact")}
