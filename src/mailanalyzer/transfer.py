"""Take your own data along: tags, saved searches, contacts with their
expectations, the display settings and the profile picture as one JSON file.

Meant for moving to another installation (or another user on the same one):
the mails themselves come again from the mail server; tags are put back on
them by their Message-ID. Import only adds – nothing that already exists is
overwritten or deleted. Always works on the current user's data.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from . import __version__
from . import avatars, tenancy
from . import contactfields as cf
from . import contacts as cs
from . import tags as tagging
from .models import (AppUser, Contact, ContactAddress, ContactDomain, ContactPhone, ContactPostal, ContactUrl, Message,
                     MessageTag, SavedSearch, Tag)
from pydantic import ValidationError

from .colors import norm_color
from .config import UIConfig
from .settings import KEY as UI_KEY, KNOWN_TABS, set_user_value, user_value

FORMAT = "mail-analyzer-export"
VERSION = 2        # 2: contacts with telephone numbers, postal addresses, web pages and more
MODES = ("learn", "learned", "manual", "off")
MAX_ITEMS = 20_000
MAX_ADDRESSES = 5_000    # new contact addresses per import (each one checks the mail already there)
MAX_NEW_TAGS = 1_000     # new tags per import, written in batches (SR4 D4-11)
BATCH = 200              # commit after this many checked addresses: SQLite stays usable meanwhile
COLOR = "#0a84ff"


class TransferError(ValueError):
    pass


def export_data(s: Session) -> dict:
    tags = []
    for t in s.scalars(select(Tag).order_by(func.lower(Tag.name))):
        ids = s.scalars(select(Message.message_id).join(MessageTag, MessageTag.message_id == Message.id)
                        .where(MessageTag.tag_id == t.id, Message.message_id.is_not(None))
                        .order_by(Message.id))
        tags.append({"name": t.name, "color": t.color, "messages": sorted(set(ids))})
    searches = [{"name": x.name, "query": x.query}
                for x in s.scalars(select(SavedSearch).order_by(SavedSearch.position, SavedSearch.id))]
    people = []
    for c in s.scalars(select(Contact).options(selectinload(Contact.addresses)).order_by(func.lower(Contact.name))):
        people.append({"name": c.name, "notes": c.notes, "tags": _names(c), "uid": c.uid, "on_devices": c.on_devices,
                       **{k: getattr(c, k) for k in (*cf.NAME_PARTS, "birthday") if getattr(c, k)},
                       "phones": [{"number": p.number, "label": p.label} for p in c.phones],
                       "postals": [{"label": p.label, **{k: getattr(p, k) for k in cf.POSTAL_PARTS if getattr(p, k)}}
                                   for p in c.postals],
                       "urls": [{"url": u.url, "label": u.label} for u in c.urls], "domains": [
            {"domain": d.domain, "include_sub": d.include_sub, "auto_add": d.auto_add, "tags": _names(d),
             "skipped": d.skipped or []} for d in c.domains], "addresses": [
            {"address": a.address, "label": a.label, "expect_mode": a.expect_mode, "expect_dmarc": a.expect_dmarc,
             "expect_dkim": a.expect_dkim, "expect_spf": a.expect_spf,
             "tags": _names(a), "inherit_tags": a.inherit_tags, "new": a.is_new} for a in c.addresses]})
    out = {"format": FORMAT, "version": VERSION, "app_version": __version__,
           "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "tags": tags, "searches": searches, "contacts": people, "display": user_value(s, UI_KEY)}
    me = s.get(AppUser, tenancy.owner_default())
    picture = avatars.dump(s, me) if me is not None else None
    if picture:
        out["profile"] = picture
    return out


def _names(owner) -> list[str]:
    return [t.tag.name for t in owner.tags]


def _list(data: dict, key: str) -> list[dict]:
    value = data.get(key) or []
    if not isinstance(value, list) or len(value) > MAX_ITEMS:
        raise TransferError(f"Ungültige Exportdatei ({key})")
    return [v for v in value if isinstance(v, dict)]


def _seq(value) -> list:
    """A list from the file, or nothing – a number or text in its place is ignored."""
    return value if isinstance(value, list) else []


def _text(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def check(data) -> dict:
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise TransferError("Das ist keine Exportdatei von mail-analyzer.")
    if not isinstance(data.get("version"), int) or data["version"] > VERSION:
        raise TransferError("Die Exportdatei stammt aus einer neueren Version – bitte zuerst aktualisieren.")
    return data


def import_data(s: Session, data: dict, display: bool = False) -> dict:
    """Adds what is missing; returns counts for the confirmation."""
    data = check(data)
    stats = {"tags": 0, "tagged": 0, "searches": 0, "contacts": 0, "addresses": 0, "skipped": 0, "display": False,
             "picture": False}

    existing = {t.name.lower(): t for t in s.scalars(select(Tag))}
    for item in _list(data, "tags"):
        name = _text(item.get("name"), 64)
        if not name:
            continue
        tag = existing.get(name.lower())
        if tag is None and stats["tags"] >= MAX_NEW_TAGS:
            stats["skipped"] += 1
            continue
        if tag is None:
            try:
                color = norm_color(item["color"]) if isinstance(item.get("color"), str) else COLOR
                color = color or COLOR
            except ValueError:
                color = COLOR
            tag = Tag(name=name, color=color)
            s.add(tag)
            s.flush()
            existing[name.lower()] = tag
            stats["tags"] += 1
            if stats["tags"] % BATCH == 0:
                s.commit()       # releases the write lock (SQLite) for the other users now and then
        ids = [str(m)[:998] for m in _seq(item.get("messages")) if isinstance(m, (str, int)) and m][:MAX_ITEMS]
        if not ids:
            continue
        have = set(s.scalars(select(MessageTag.message_id).where(MessageTag.tag_id == tag.id)))
        for mid in s.scalars(select(Message.id).where(Message.message_id.in_(ids))):
            if mid not in have:
                s.add(MessageTag(message_id=mid, tag_id=tag.id))
                have.add(mid)
                stats["tagged"] += 1

    names = {x.name.lower() for x in s.scalars(select(SavedSearch))}
    pos = s.scalar(select(func.max(SavedSearch.position))) or 0
    for item in _list(data, "searches"):
        name, query = _text(item.get("name"), 128), str(item.get("query") or "")[:1024]
        if not name or not query.strip() or name.lower() in names:
            stats["skipped"] += bool(name)
            continue
        pos += 1
        s.add(SavedSearch(name=name, query=query, position=pos))
        names.add(name.lower())
        stats["searches"] += 1

    known = set(s.scalars(select(ContactAddress.address)))
    known_domains = set(s.scalars(select(ContactDomain.domain)))
    known_uids = set(s.scalars(select(Contact.uid)))
    touched: list[str] = []
    for item in _list(data, "contacts"):
        fresh = []
        for a in _seq(item.get("addresses")):
            addr = cs.norm_address(a.get("address")) if isinstance(a, dict) and isinstance(a.get("address"), str) \
                else None
            if addr is None:
                continue
            if addr in known or len(touched) + len(fresh) >= MAX_ADDRESSES:
                stats["skipped"] += 1
                continue
            known.add(addr)
            fresh.append((addr, a))
        domains = []
        for d in _seq(item.get("domains"))[:cs.MAX_DOMAINS]:
            name = cs.norm_domain(d["domain"]) if isinstance(d, dict) and isinstance(d.get("domain"), str) else None
            if name is None or cs.public_suffix(name):
                continue
            if name in known_domains:
                stats["skipped"] += 1
                continue
            known_domains.add(name)
            domains.append((name, d))
        uid = _text(item.get("uid"), 64)
        phones = [p for p in _seq(item.get("phones")) if isinstance(p, dict) and cf.phone(p.get("number"))]
        postals = [p for p in _seq(item.get("postals")) if isinstance(p, dict) and not cf.postal_empty(p)]
        name = _text(item.get("name"), 256)
        if not fresh and not domains:
            # a contact without e-mail address: taken once, known again by its UID. One whose
            # addresses are all here already is in the address book: not a second time
            listed = _seq(item.get("addresses")) or _seq(item.get("domains"))
            if listed or not (name and (phones or postals)) or not uid or uid in known_uids:
                continue
        notes = item.get("notes")
        c = Contact(name=name or (fresh or domains)[0][0],
                    notes=str(notes)[:10_000] if isinstance(notes, (str, int, float)) and notes else None,
                    source="import")
        if uid and uid not in known_uids:
            c.uid = uid
            known_uids.add(uid)
        for key, size in cf.NAME_PARTS.items():
            setattr(c, key, cf.clean(item.get(key), size))
        c.birthday = cf.birthday(item["birthday"]) or None if isinstance(item.get("birthday"), str) else None
        if isinstance(item.get("on_devices"), bool):      # as it was; a file without it: as the user chose for new ones
            c.on_devices = item["on_devices"]
        s.add(c)
        s.flush()
        for p in phones[:cf.MAX_PHONES]:
            number, norm = cf.phone(p["number"])
            if norm not in {x.number_norm for x in c.phones}:
                c.phones.append(ContactPhone(number=number, number_norm=norm, label=cf.clean(p.get("label"), 64),
                                             position=len(c.phones)))
        for p in postals[:cf.MAX_POSTALS]:
            c.postals.append(ContactPostal(label=cf.clean(p.get("label"), 64), position=len(c.postals),
                                           **{k: cf.clean(p.get(k), n) for k, n in cf.POSTAL_PARTS.items()}))
        for u in _seq(item.get("urls"))[:cf.MAX_URLS]:
            address = cf.url(u.get("url")) if isinstance(u, dict) and isinstance(u.get("url"), str) else None
            if address and address not in {x.url for x in c.urls}:
                c.urls.append(ContactUrl(url=address, label=cf.clean(u.get("label"), 64)))
        levels = [(c, item)]
        for name, d in domains:
            row = ContactDomain(domain=name, include_sub=d.get("include_sub") is not False,
                                auto_add=d.get("auto_add") is True,
                                skipped=[x for x in (cs.norm_address(a) for a in _seq(d.get("skipped"))
                                                     if isinstance(a, str)) if x][:1000] or None)
            c.domains.append(row)
            levels.append((row, d))
        for addr, a in fresh:
            mode = a.get("expect_mode") if isinstance(a.get("expect_mode"), str) and a["expect_mode"] in MODES \
                else "learn"
            dkim = a.get("expect_dkim")
            dkim = [str(d)[:255] for d in dkim if isinstance(d, str)][:20] if isinstance(dkim, list) else None
            ca = ContactAddress(
                address=addr, label=_text(a.get("label"), 64) or None, expect_mode=mode,
                expect_dmarc="pass" if a.get("expect_dmarc") == "pass" else None, expect_dkim=dkim,
                expect_spf=_text(a.get("expect_spf"), 255) or None, deviation_count=0,
                inherit_tags=a.get("inherit_tags") is not False, auto_added=a.get("new") is True)
            c.addresses.append(ca)
            levels.append((ca, a))
            touched.append(addr)
            stats["addresses"] += 1
        s.flush()
        for owner, src in levels:
            names = [n for n in _seq(src.get("tags")) if isinstance(n, str) and tagging.clean_name(n)][:cs.MAX_TAGS]
            fresh_names = {tagging.clean_name(n).lower() for n in names} - set(existing)
            if stats["tags"] + len(fresh_names) > MAX_NEW_TAGS:
                stats["skipped"] += 1
                continue
            if names:
                cs.set_tags(s, owner, names)
                existing.update({r.tag.name.lower(): r.tag for r in owner.tags})
                stats["tags"] += len(fresh_names)
        stats["contacts"] += 1
    s.commit()       # the new entries first; then the checks in batches (each releases the lock)
    for i, addr in enumerate(touched, 1):
        ca = s.scalar(select(ContactAddress).where(ContactAddress.address == addr))
        if ca.expect_mode == "learn":
            cs.set_expectation(s, ca, "learn")      # learns from mail already there
        cs.recheck_address(s, addr)
        if i % BATCH == 0:
            s.commit()

    if display and isinstance(data.get("display"), dict) and data["display"]:
        # only known settings with valid values: a broken file must not break every page
        known = {k: v for k, v in data["display"].items() if k in UIConfig.model_fields}
        try:
            ui = UIConfig.model_validate({**UIConfig().model_dump(), **known})
        except ValidationError:
            ui = None
        if ui is not None:
            dumped = ui.model_dump()
            values = {k: dumped[k] for k in known}
            tabs = data["display"].get(KNOWN_TABS)      # which tabs the exporting version knew
            if isinstance(tabs, list) and all(isinstance(x, str) for x in tabs):
                values[KNOWN_TABS] = tabs
            set_user_value(s, UI_KEY, values)
            stats["display"] = True
    me = s.get(AppUser, tenancy.owner_default())
    if me is not None and "profile" in data:
        stats["picture"] = avatars.take_over(s, me, data["profile"])
    return stats
