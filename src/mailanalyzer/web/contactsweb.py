"""Address book: list, edit, add from a mail, vCard import/export."""

from __future__ import annotations

import logging
from urllib.parse import urlencode

from fastapi import APIRouter, Body, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import joinedload, selectinload
from starlette.concurrency import run_in_threadpool

from .. import contactedit as ce
from .. import contactfields as cf
from .. import contactimport as ci
from .. import contacts as cs
from .. import contactfilter as flt
from .. import contacttrash as trash
from .. import sharing
from ..db import session_scope
from ..models import (Contact, ContactAddress, ContactDomain, ContactPhone, ContactPostal, Message, SharedReadOnly,
                      Tag, utcnow)
from ..search import ESC, contains_pattern
from ..i18n import EN, t as translate
from ..settings import effective_ui, set_user_value, user_value

router = APIRouter()
log = logging.getLogger(__name__)

EXPECT_CHOICES = [  # (mode, label) – "learned" only shows when something was learned
    ("learn", "Automatisch lernen"),
    ("manual", "DMARC muss bestehen"),
    ("off", "Keine Erwartung"),
]


def _templates():
    from . import app as webapp
    return webapp.templates


def _lang(request: Request, s) -> str:
    return effective_ui(s, request.app.state.config).language


def _tr(text: str, lang: str) -> str:
    """An error text in the user's language. "Text: value" is translated before the colon,
    so the texts with an address or domain in them need no entry of their own."""
    if lang == "de" or text in EN:
        return translate(text, lang)
    head, sep, tail = text.partition(": ")
    return translate(head, lang) + sep + tail if sep and head in EN else text


def _unknown(request: Request, s) -> HTTPException:
    return HTTPException(404, _tr("Kontakt unbekannt", _lang(request, s)))


def _birthday_hint(s, lang: str) -> list[dict]:
    from .birthdaysweb import hint_for
    return hint_for(s, lang)


def _has_birthdays(s) -> bool:
    return s.scalar(select(Contact.id).where(Contact.birthday.is_not(None)).limit(1)) is not None


VIEW_KEY = "contacts_view"      # UserSetting: {"sort": given|family, "show": given|family}


def view_of(s) -> dict:
    v = user_value(s, VIEW_KEY)
    return {"sort": "family" if v.get("sort") == "family" else "given",
            "show": "family" if v.get("show") == "family" else "given",
            "layout": "cards" if v.get("layout") == "cards" else "list"}


def _shown(c: Contact, view: dict) -> str:
    return cf.family_first(c.name, c.given_name, c.family_name) if view["show"] == "family" else c.name


def _sorted_by(c: Contact, view: dict) -> str:
    return cf.sort_name(c.name, c.given_name, c.family_name, c.organization, view["sort"])


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def _base(name: str | None) -> str:
    """"Ärmel" → "armel", "Émile" → "emile": letters without accents, for sorting
    and the letter headings (SR4 E4-11)."""
    import unicodedata
    text = unicodedata.normalize("NFKD", (name or "").strip())
    return "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()


def _letter(name: str | None) -> str:
    first = _base(name)[:1].upper()
    return first if first.isalpha() else "#"


BAR_FROM = 12       # contacts: fewer fit on the screen anyway


def _letter_bar(have: set[str]) -> list[tuple[str, bool]]:
    """"#", A to Z and what else there is, each with whether contacts begin with it."""
    latin = [chr(c) for c in range(ord("A"), ord("Z") + 1)]
    return [(x, x in have) for x in ["#", *latin, *sorted(have - {"#", *latin})]]


def _sort_key(name: str | None) -> tuple:
    return (_letter(name) != "#", _base(name), (name or "").casefold())


def _with_all():
    """Contacts with their addresses, domains and tags, in a handful of queries."""
    return [selectinload(Contact.addresses).selectinload(ContactAddress.tags), selectinload(Contact.tags),
            selectinload(Contact.domains).selectinload(ContactDomain.tags),
            selectinload(Contact.phones), selectinload(Contact.postals), selectinload(Contact.urls)]


def _mail_counts(s, addresses: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    low = func.lower(Message.from_addr)
    for i in range(0, len(addresses), 5000):
        out.update(s.execute(select(low, func.count()).where(low.in_(addresses[i:i + 5000])).group_by(low)).all())
    return out


def _devices_on(request: Request) -> bool:
    """Whether the installation gives the address book to devices – only then the pages speak of it."""
    from .. import devices
    return devices.why_not(request.app.state.config, getattr(request.state, "auth_mode", "none")) is None


@router.get("/contacts")
def contacts_page(request: Request, q: str = "", saved: int = 0, error: str = "", imported: int | None = None,
                  tag: str = "", new: int = 0, added: int = 0, imp: int = 0, undone: int = 0, kept: int = 0,
                  deleted: int = 0, trashed: int = 0, shared: int | None = None, skipped: int = 0, dev: str = "",
                  f: str = "", untagged: int | None = None):
    with request.app.state.factory() as s:
        fresh = cs.new_addresses(s)
        from . import contactsio
        contactsio.tidy(contactsio._folder(request))
        ui = effective_ui(s, request.app.state.config)
        view = view_of(s)
        base = {"q": q, "saved": saved, "error": _tr(error, ui.language), "imported": imported,
                "choices": EXPECT_CHOICES, "fresh": fresh, "ui": ui, "view": view}
        if new:
            rows = list(s.scalars(select(ContactAddress).options(
                joinedload(ContactAddress.contact).selectinload(Contact.tags), selectinload(ContactAddress.tags))
                .where(ContactAddress.auto_added.is_(True), ContactAddress.reviewed_at.is_(None))
                .order_by(ContactAddress.id.desc()).limit(REVIEW_PAGE)))
            return _templates().TemplateResponse(request, "contacts.html", {
                **base, "review": rows, "rows": [], "counts": _mail_counts(s, [a.address for a in rows]),
                "inherited": {a.id: [t for t in cs.rule_tags(a, cs.find_domain(s, a.address)) if t not in a.tags]
                              for a in rows},
                "contact_names": list(s.scalars(select(Contact.name).order_by(func.lower(Contact.name)).limit(1000))),
                "all_tags": list(s.scalars(select(Tag).order_by(func.lower(Tag.name))))})
        stmt = select(Contact).options(*_with_all()).order_by(func.lower(Contact.name))
        if q.strip():
            like = contains_pattern(q.strip().lower())
            digits = cf.phone_norm(q) if sum(ch.isdigit() for ch in q) >= 3 else ""
            texts = [func.lower(col).like(like, escape=ESC) for col in (
                Contact.name, Contact.given_name, Contact.family_name, Contact.nickname, Contact.organization)]
            places = or_(*(func.lower(col).like(like, escape=ESC) for col in (
                ContactPostal.street, ContactPostal.city, ContactPostal.postal_code)))
            numbers = [ContactPhone.number.like(like, escape=ESC)]
            if len(digits.lstrip("+0")) >= 3:      # "089 1234" finds "+49 89 1234": the national number without its zero
                numbers.append(ContactPhone.number_norm.like(contains_pattern(digits.lstrip("+0")), escape=ESC))
            stmt = stmt.where(or_(*texts,
                                  Contact.id.in_(select(ContactPhone.contact_id).where(or_(*numbers))),
                                  Contact.id.in_(select(ContactPostal.contact_id).where(places)),
                                  Contact.id.in_(select(ContactDomain.contact_id)
                                                 .where(ContactDomain.domain.like(like, escape=ESC))),
                                  Contact.id.in_(select(ContactAddress.contact_id)
                                                 .where(ContactAddress.address.like(like, escape=ESC)))))
        rows = sorted(s.scalars(stmt), key=lambda c: _sort_key(_sorted_by(c, view)))
        devices_on = _devices_on(request)
        peers = sharing.peers(s)
        linked = [p for p in peers if p["state"] == "accepted"]
        shares = _my_shares(s, {p["id"] for p in linked})
        tags_of = {c.id: cs.tag_ids_of(c) for c in rows}
        found = {c.id: flt.facts(c, shares, tags_of[c.id]) for c in rows}
        sel = flt.parse(f, tag, dev)
        if not devices_on:
            sel.pop("dev", None)
        used = {tid for ids in tags_of.values() for tid in ids} | {
            int(k[4:]) for k in sel if k.startswith("tag:")}
        all_tags = list(s.scalars(select(Tag).order_by(func.lower(Tag.name))))
        faces = _faces(request, peers)
        offered = [(f"tag:{t.id}", t.name, {"color": t.color, "first": True}) for t in all_tags if t.id in used]
        offered += [(k, flt.LABELS[k], {}) for k in ("dev", "phone") if k != "dev" or devices_on]
        if peers or any("in" in x for x in found.values()):
            offered += [(k, flt.LABELS[k], {}) for k in ("out", "in")]
            given_to = [p for p in linked if p["id"] in shares.book or any(p["id"] in v for v in shares.single.values())]
            if len(given_to) > 1 or any(k.startswith("to:") for k in sel):
                offered += [(f"to:{p['id']}", p["name"], {"face": faces(p["id"]), "first": False}) for p in linked
                            if p in given_to or f"to:{p['id']}" in sel]
        offered += [(k, flt.LABELS[k], {}) for k in ("mail", "post", "bday", "photo")]
        total = len(rows)
        chip_list = flt.chips(offered, list(found.values()), sel, q)
        rows = [c for c in rows if flt.keep(found[c.id], sel)]
        # the one tag and the device choice the older links and the export know
        with_tags = [int(k[4:]) for k, v in sel.items() if k.startswith("tag:") and v]
        chosen = with_tags[0] if len(with_tags) == 1 else None
        dev = {True: "on", False: "off"}.get(sel.get("dev"), "")
        from .. import contacttidy as tidying
        return _templates().TemplateResponse(request, "contacts.html", {
            **base, "rows": rows, "counts": _mail_counts(s, [a.address for c in rows for a in c.addresses]),
            "letters": {c.id: _letter(_sorted_by(c, view)) for c in rows}, "tag": chosen,
            "shown": {c.id: _shown(c, view) for c in rows},
            "bar": _letter_bar({_letter(_sorted_by(c, view)) for c in rows}) if len(rows) >= BAR_FROM else [],
            "tidy": tidying.count(s), "added": added, "imp": imp, "undone": undone, "kept": kept,
            "deleted": deleted, "trashed": trashed, "in_trash": trash.count(s),
            "share_requests": sum(p["state"] == "invited" for p in peers), "has_peers": bool(peers),
            "share_with": [p for p in peers if p["state"] == "accepted"], "shared": shared, "skipped": skipped, "untagged": untagged,
            "birthday_hint": _birthday_hint(s, ui.language), "has_birthdays": _has_birthdays(s),
            "devices_on": devices_on, "dev": dev,
            "owners": {c.id: sharing.owner_name(s, c) for c in rows if c.shared_from},
            "all_tags": all_tags,
            "chips": chip_list, "filters_on": bool(sel), "total": total, "f": flt.encode(sel),
            "reset_link": flt.link({}, q),
            "share_faces": _share_faces(rows, shares, linked, faces),
            "book_shared": [{"face": faces(p["id"]), "name": p["name"], "level": shares.book[p["id"]]}
                            for p in linked if p["id"] in shares.book],
            "from_faces": {c.id: faces(c.shared_owner) for c in rows if c.shared_from},
        })


def _my_shares(s, linked: set[int]) -> "flt.Shares":
    """What the current user shares with users the sharing is agreed with (one query for the list)."""
    from ..models import ContactShare
    book: dict[int, str] = {}
    single: dict[int, dict[int, str]] = {}
    for cid, uid, level in s.execute(select(ContactShare.contact_id, ContactShare.grantee_id, ContactShare.level)):
        if uid not in linked:
            continue
        if cid is None:
            book[uid] = level
        else:
            single.setdefault(cid, {})[uid] = level
    return flt.Shares(book=book, single=single)


def _faces(request: Request, peers: list[dict]):
    """user id -> what to draw for them: the profile picture, or the initials."""
    from .. import avatars
    from . import app as webapp
    known = {p["id"]: avatars.view(p["id"], p["name"], p.get("avatar"), webapp.static_url) for p in peers}
    return lambda uid: known.get(uid) or avatars.view(uid, "", None)


def _share_faces(rows, shares: "flt.Shares", linked: list[dict], faces) -> dict[int, list[dict]]:
    """Per contact: whom it is shared with and how – only what the line about the whole address
    book above the list does not say already (another person, or another right)."""
    names = {p["id"]: p["name"] for p in linked}
    out: dict[int, list[dict]] = {}
    for c in rows:
        if c.shared_from:
            continue
        people = [{"face": faces(uid), "name": names.get(uid, ""), "level": level}
                  for uid, level in sorted(shares.single.get(c.id, {}).items(), key=lambda x: names.get(x[0], "").lower())
                  if shares.book.get(uid) != level]
        if people:
            out[c.id] = people
    return out


def _card(s, c: Contact, counts: dict[str, int], lang: str, shares: dict | None = None, peers: list | None = None) -> dict:
    """What the card of a contact (_vcard.html) shows besides the contact itself."""
    addresses = list(c.addresses)
    one = len(addresses) == 1 and not c.domains
    linked = [p for p in peers or () if p["state"] == "accepted" and not p["disabled"]]
    names = {p["id"]: p["name"] for p in linked}
    levels = {p["id"]: p["book"][0] for p in linked if p.get("book")}       # the whole address book …
    levels.update({uid: sh.level for uid, sh in (shares or {}).items() if uid in names})   # … or this contact
    return {
        "total": sum(counts.values()),
        "mail_q": "from:" + addresses[0].address if one else 'contact:"' + c.name.replace('"', "") + '"',
        "birthday": cf.birthday_text(c.birthday, lang), "postal_lines": cf.postal_lines,
        "shared_by": sharing.owner_name(s, c) if c.shared_from else "",
        "shared_with": sorted(({"name": names[uid], "level": level} for uid, level in levels.items()),
                              key=lambda x: x["name"].lower()) if not c.shared_from else [],
        "can_photo": c.shared_level != "read",
    }


@router.get("/contacts/{contact_id:int}/card")
def contact_card(request: Request, contact_id: int):
    """The card of a contact alone: shown when the pointer rests on a contact in the list."""
    with request.app.state.factory() as s:
        c = s.scalar(select(Contact).options(*_with_all()).where(Contact.id == contact_id))
        if c is None:
            raise _unknown(request, s)
        ui = effective_ui(s, request.app.state.config)
        peers = sharing.peers(s) if not c.shared_from else []
        vc = _card(s, c, _mail_counts(s, [a.address for a in c.addresses]), ui.language,
                   sharing.shares_of(s, c) if peers else {}, peers)
        return _templates().TemplateResponse(request, "_vcard_one.html", {"c": c, "vc": vc, "ui": ui}, headers={
            "Cache-Control": "private, no-store"})


REVIEW_PAGE = 300       # new addresses shown at once
FOUND_MAX = 100         # addresses offered for a domain


@router.get("/contacts/{contact_id:int}")
def contact_edit(request: Request, contact_id: int, saved: int = 0, error: str = "", applied: int | None = None,
                 mark: str = "", undone: int = 0, merged: int = 0):
    from ..brands import freemail
    from ..verdict import org_domain, similar_domain
    with request.app.state.factory() as s:
        c = s.scalar(select(Contact).options(*_with_all()).where(Contact.id == contact_id))
        if c is None:
            raise _unknown(request, s)
        ui = effective_ui(s, request.app.state.config)
        from .. import contacttidy as tidying
        addrs = [a.address for a in c.addresses]
        covered = {a: cs.find_domain(s, a) for a in addrs}
        orgs = {org_domain(a.rpartition("@")[2]) for a in addrs}
        taken = set(s.scalars(select(ContactDomain.domain).where(ContactDomain.domain.in_(orgs))))
        orgs |= {org_domain(d.domain) for d in c.domains}
        counts = _mail_counts(s, addrs)
        peers = sharing.peers(s)
        shares = sharing.shares_of(s, c) if not c.shared_from else {}
        return _templates().TemplateResponse(request, "contact.html", {
            # the hint on other contacts of the domain: not for what the user left as it is
            "same": [g for g in tidying.open_domains(s) if c.id in g["ids"] and not g["freemail"]],
            "merged": ce.last_merge(s) if merged else None, "total": sum(counts.values()), "max_notes": ce.MAX_NOTES,
            "c": c, "addresses": list(c.addresses), "counts": counts, "saved": saved, "error": _tr(error, ui.language),
            "birthday": cf.birthday_text(c.birthday, ui.language), "phone_labels": cf.PHONE_LABELS,
            "postal_labels": cf.POSTAL_LABELS, "postal_lines": cf.postal_lines,
            "key_trust": _key_trust(request, s, addrs),
            "choices": EXPECT_CHOICES,
            "domains": [{"d": d, "freemail": freemail(d.domain), "similar": similar_domain(s, d.domain),
                         "auto": cs.auto_added(s, d), "found": _found(s, d)} for d in c.domains],
            "max_auto": cs.MAX_AUTO, "suggest": sorted(d for d in orgs - taken
                                                       if not freemail(d) and not cs.public_suffix(d)),
            "own_domain": {a: d for a, d in covered.items() if d is not None and d.contact_id == c.id},
            "all_tags": list(s.scalars(select(Tag).order_by(func.lower(Tag.name)))),
            "untagged": cs.untagged_mail(s, c), "applied": applied, "mark": mark, "undone": undone,
            "ui": ui, "ro": c.shared_level == "read", "shared_by": sharing.owner_name(s, c),
            "devices_on": _devices_on(request),
            "photo": request.query_params.get("photo", ""),
            "share_peers": [p for p in peers if p["state"] == "accepted" and not p["disabled"]] if not c.shared_from else [],
            "share_offer": bool(peers) and not c.shared_from,      # other users exist: say where sharing starts
            "shares": shares,
            "vc": _card(s, c, counts, ui.language, shares, peers),
        })


def _found(s, dom: ContactDomain) -> list[tuple[str, str, int]]:
    """Senders of confirmed mail from the domain that are not in the address book yet."""
    from ..verdict import dmarc_ok_sql
    low = func.lower(Message.from_addr)
    skipped = set(dom.skipped or ())
    rows = s.execute(select(low, func.max(Message.from_name), func.count())
                     .where(*cs.unknown_senders(s, dom), Message.source == "imap", Message.own_sent.is_(False),
                            dmarc_ok_sql())
                     .group_by(low).order_by(func.count().desc(), low).limit(FOUND_MAX + len(skipped)))
    return [(a, n or "", k) for a, n, k in rows if a not in skipped and cs.norm_address(a)][:FOUND_MAX]


@router.post("/contacts/{contact_id:int}/tag-existing")
async def contact_tag_existing(request: Request, contact_id: int):
    """The tags for confirmed mail that is already there; ``undo`` takes exactly those back."""
    form = await request.form()
    undo = str(form.get("undo") or "")

    def work() -> dict:
        with session_scope(request.app.state.factory) as s:
            c = s.get(Contact, contact_id)
            if c is None:
                raise _unknown(request, s)
            if undo:
                try:
                    cs.untag_existing(s, c, undo)
                except ValueError:
                    raise HTTPException(400, _tr("Ungültige Angabe", _lang(request, s))) from None
                return {"contact_id": c.id, "undone": 1}
            n, mark = cs.tag_existing(s, c)
            return {"contact_id": c.id, "applied": n, "mark": mark}
    return _back(**await run_in_threadpool(work))


@router.post("/contacts/review")
async def contacts_review(request: Request):
    """New addresses that joined by themselves: keep, tag, give to another contact or remove."""
    form = await request.form()
    ids = {int(x) for x in form.getlist("id") if str(x).isdigit() and len(str(x)) < 12}
    action = str(form.get("action") or "")
    if action not in ("keep", "remove", "move", "tag"):
        with request.app.state.factory() as s:
            raise HTTPException(400, _tr("Ungültige Angabe", _lang(request, s)))
    names = [str(v) for v in form.getlist("tags") if str(v).strip()]
    target = " ".join(str(form.get("target") or "").split())[:256]
    error = ("Bitte zuerst Adressen auswählen" if not ids else "Tag-Name fehlt" if action == "tag" and not names
             else "Bitte den Namen des Kontakts angeben" if action == "move" and not target else "")
    if error:
        return RedirectResponse("/contacts?" + urlencode({"new": 1, "error": error}), status_code=303)
    with session_scope(request.app.state.factory) as s:
        rows = list(s.scalars(select(ContactAddress).where(
            ContactAddress.id.in_(ids), ContactAddress.auto_added.is_(True), ContactAddress.reviewed_at.is_(None))))
        other = None
        if action == "move" and rows:
            other = s.scalar(select(Contact).where(func.lower(Contact.name) == target.lower()).order_by(Contact.id).limit(1))
            if other is None:
                other = Contact(name=target, source="manual")
                s.add(other)
        for ca in rows:
            if action == "remove":
                gone = {t.tag_id for t in ca.tags}
                cs.skip_address(s, ca.address)
                ca.contact.addresses.remove(ca)
                s.flush()
                cs.clear_address(s, ca.address)
                cs.drop_unused(s, gone)
                continue
            if action == "move" and other is not ca.contact:
                other.addresses.append(ca)
            if action == "tag":
                cs.set_tags(s, ca, [t.tag.name for t in ca.tags] + names)
            ca.reviewed_at = utcnow()
        left = cs.new_addresses(s)
    return RedirectResponse("/contacts?" + urlencode({"new": 1, "saved": 1} if left else {"saved": 1}), status_code=303)


def _key_trust(request: Request, s, addresses: list[str]) -> dict[str, str]:
    """address → trust of the OpenPGP key the app would use for it (only with encryption on)."""
    from .. import cryptosend, keystore, tenancy
    uid = tenancy.user_id()
    if not uid or not addresses or not keystore.load_policy(s).enabled:
        return {}
    keys = cryptosend.find_keys(s, request.app.state.store, addresses[:20], keystore.user_prefs(s, uid)["confirmed"])
    return {a: k.trust for a, k in keys.items() if k is not None}


def _back(contact_id: int | None, **q) -> RedirectResponse:
    path = f"/contacts/{contact_id}" if contact_id else "/contacts"
    q = {k: v for k, v in q.items() if v not in (None, "")}
    return RedirectResponse(path + ("?" + urlencode(q) if q else ""), status_code=303)


@router.post("/contacts")
async def contact_save(request: Request):
    """Create (no id) or update a contact: name, notes, addresses with label
    and expectation. Addresses that are left out are removed."""
    form = await request.form(max_fields=MAX_FORM)
    raw_id = str(form.get("id") or "0")
    if not raw_id.isdigit() or len(raw_id) > 12:
        with request.app.state.factory() as s:
            raise HTTPException(400, _tr("Kontakt unbekannt", _lang(request, s)))
    cid = int(raw_id) or None
    name = " ".join(str(form.get("name") or "").split())[:256]
    modes = [str(form.get("new_mode") or "learn")] + [str(v) for k, v in form.multi_items() if k.startswith("mode_")]
    if any(m not in EXPECT_MODES for m in modes):
        return _back(cid, error="Unbekannte Erwartung")
    try:
        return _save_contact(request, form, cid, name)
    except _Refused as exc:      # nothing of this form was saved (SR4 A4-04)
        return _back(cid, error=str(exc))


MAX_FORM = 50_000        # a contact can have several hundred addresses with half a dozen fields each
EXPECT_MODES = ("learn", "manual", "off", "learned")


class _Refused(Exception):
    pass


def _plain_fields(c: Contact, form) -> None:
    """The page without scripts: the fields of the form that it sends as a whole."""
    if "devices_field" in form:           # sent only where the page shows the switch
        c.on_devices = form.get("on_devices") == "on"
    try:
        for field in cf.NAME_PARTS:
            if field in form:
                ce.set_part(c, field, str(form.get(field) or ""))
        if "birthday" in form:
            when = cf.birthday(str(form.get("birthday") or ""))
            if when is None:
                raise ce.EditError("birthday")
            c.birthday = when or None
            c.birthday_in_calendar = form.get("birthday_shown") == "on"
        for row in c.phones:
            if f"phone_{row.id}" in form:
                found = cf.phone(str(form.get(f"phone_{row.id}") or ""))
                if found is None:
                    raise ce.EditError("phone")
                row.number, row.number_norm = found
                row.label = cf.clean(str(form.get(f"phone_label_{row.id}") or ""), 64)
        dropped = {int(x) for x in form.getlist("drop_phone") if str(x).isdigit()}
        for row in [p for p in c.phones if p.id in dropped]:
            c.phones.remove(row)
        if str(form.get("new_phone") or "").strip():
            ce.add_phone(c, str(form.get("new_phone")), str(form.get("new_phone_label") or ""))
        for row in c.postals:
            for field, size in {**cf.POSTAL_PARTS, "label": 64}.items():
                if f"postal_{field}_{row.id}" in form:
                    setattr(row, field, cf.clean(str(form.get(f"postal_{field}_{row.id}") or ""), size))
        dropped = {int(x) for x in form.getlist("drop_postal") if str(x).isdigit()}
        for row in [p for p in c.postals if p.id in dropped]:
            c.postals.remove(row)
        new = {k: str(form.get(f"new_postal_{k}") or "") for k in (*cf.POSTAL_PARTS, "label")}
        if not cf.postal_empty(new):
            ce.add_postal(c, new)
        dropped = {int(x) for x in form.getlist("drop_url") if str(x).isdigit()}
        for row in [u for u in c.urls if u.id in dropped]:
            c.urls.remove(row)
        if str(form.get("new_url") or "").strip():
            ce.add_url(c, str(form.get("new_url")))
    except ce.EditError as exc:
        raise _Refused(ce.ERRORS[exc.key]) from None


def _save_contact(request: Request, form, cid: int | None, name: str):
    with session_scope(request.app.state.factory) as s:
        c = s.get(Contact, cid) if cid else None
        if cid and c is None:
            raise _unknown(request, s)
        new_addrs = cs.parse_addresses(str(form.get("new_address") or ""))
        new_domains = [str(d) for d in form.getlist("new_domain") if str(d).strip()][:cs.MAX_DOMAINS]
        if c is None:
            # one field for both: "anna@example.org" or a whole domain, "example.org"
            new_domains += [w for w in str(form.get("new_address") or "").replace(",", " ").replace(";", " ").split()
                            if cs.norm_domain(w)]
            typed, number = str(form.get("new_address") or "").strip(), str(form.get("new_phone") or "").strip()
            if typed and not new_addrs and not new_domains:
                raise _Refused("Das ist keine gültige E-Mail-Adresse oder Domain")
            if number and cf.phone(number) is None:
                raise _Refused(ce.ERRORS["phone"])
            first = (new_addrs or [cs.norm_domain(d) or d for d in new_domains] or [number])[0]
            if not (name or first):
                raise _Refused(ce.ERRORS["new"])
            c = Contact(name=name or first, source="manual")
            s.add(c)
            s.flush()
            if number:
                ce.add_phone(c, number)
        else:
            if c.shared_level == "read":       # the form without scripts sends everything: nothing of it is taken
                raise _Refused(ce.ERRORS["shared_ro"])
            c.name = name or c.name
            _plain_fields(c, form)
        had = ce.entries(c)
        c.notes = str(form.get("notes") or "").strip()[:ce.MAX_NOTES] or None
        c.updated_at = utcnow()
        touched: set[str] = set()
        old_tags = cs.tag_ids_of(c)
        tagged = form.get("with_tags") == "1"      # the form shows tags and domains

        def names(field: str) -> list[str]:
            return [str(v) for v in form.getlist(field) if str(v).strip()]
        dropped = {int(x) for x in form.getlist("drop_domain") if str(x).isdigit()}
        for d in list(c.domains) if tagged else ():
            if d.id in dropped:
                c.domains.remove(d)
            elif form.get(f"domain_{d.id}") == "1":     # shown in this form (another tab may have added one)
                d.include_sub = form.get(f"sub_{d.id}") == "on"
                d.auto_add = form.get(f"auto_{d.id}") == "on"
                again = {str(a) for a in form.getlist(f"again_{d.id}")}
                d.skipped = [a for a in d.skipped or [] if a not in again] or None
                cs.set_tags(s, d, names(f"tag_d{d.id}"))
        if tagged:
            cs.set_tags(s, c, names("tag_c"))
        s.flush()
        for d in new_domains:
            try:
                cs.add_domain(s, c, d)
            except ValueError as exc:
                raise _Refused(str(exc)) from None
        keep = ({int(x) for x in form.getlist("addr_id") if str(x).isdigit()}
                - {int(x) for x in form.getlist("drop") if str(x).isdigit()})
        for ca in list(c.addresses):
            if ca.id not in keep:
                touched.add(ca.address)
                cs.skip_address(s, ca.address)
                c.addresses.remove(ca)
                continue
            if tagged:
                ca.inherit_tags = form.get(f"inherit_{ca.id}") == "on"
                cs.set_tags(s, ca, names(f"tag_a{ca.id}"))
            ca.label = str(form.get(f"label_{ca.id}") or "").strip()[:64] or None
            mode = str(form.get(f"mode_{ca.id}") or ca.expect_mode)
            if mode != ca.expect_mode or (mode == "learn" and ca.expect_mode == "learn"):
                try:
                    cs.set_expectation(s, ca, mode)
                except ValueError as exc:
                    raise _Refused(str(exc)) from None
                touched.add(ca.address)
        found = [n for n in (cs.norm_address(str(a)) for a in form.getlist("found")) if n]
        for a in dict.fromkeys([*new_addrs, *found]):
            other = s.scalar(select(ContactAddress).where(ContactAddress.address == a))
            if other is not None:
                if other.contact_id != c.id and a not in new_addrs:
                    continue
                if other.contact_id != c.id:
                    raise _Refused(f"Adresse gehört schon zu einem anderen Kontakt: {a}")
                continue
            ca = ContactAddress(address=a, expect_mode="learn", deviation_count=0)
            c.addresses.append(ca)
            s.flush()
            try:
                cs.set_expectation(s, ca, str(form.get("new_mode") or "learn"))
            except ValueError as exc:
                raise _Refused(str(exc)) from None
            touched.add(a)
        s.flush()
        if cid and had and not ce.entries(c):
            # the form took the last entry away: nothing of it is saved. A contact is deleted
            # with its own button, and then it waits in the trash
            raise _Refused(ce.ERRORS["last"])
        for a in touched:
            cs.recheck_address(s, a)
        cs.drop_unused(s, old_tags - cs.tag_ids_of(c))
        cid = c.id
    return _back(cid, saved=1)


@router.post("/contacts/{contact_id:int}/share-confirm")
def contact_share_confirm(request: Request, contact_id: int):
    """"I know this contact": from now on its addresses count as those of an own contact."""
    with session_scope(request.app.state.factory) as s:
        c = s.get(Contact, contact_id)
        if c is not None and c.shared_from and c.share_confirmed_at is None:
            c.share_confirmed_at = utcnow()
            s.flush()
            for row in c.addresses:
                cs.recheck_address(s, row.address)
    return _back(contact_id, saved=1)


@router.post("/contacts/{contact_id:int}/delete")
def contact_delete(request: Request, contact_id: int):
    with session_scope(request.app.state.factory) as s:
        c = s.get(Contact, contact_id)
        if c is None:
            return _back(None, saved=1)
        row = trash.put(s, c)
        s.flush()
        if row is None:                 # somebody else's contact: it left this address book, no trash
            return _back(None, saved=1)
        return _back(None, deleted=1, trashed=row.id)


MAX_BULK = 5_000         # contacts in one go
MAX_BULK_FIELDS = 30_000  # more boxes than that is no selection of this page
TOO_MANY = "Bitte höchstens 5 000 Kontakte auf einmal auswählen"


@router.post("/contacts/bulk")
async def contacts_bulk(request: Request):
    """Several contacts of the list at once: into the trash, a tag for all, or as a vCard file."""
    form = await request.form(max_fields=MAX_BULK_FIELDS)
    ids = list(dict.fromkeys(int(x) for x in form.getlist("id") if str(x).isdigit() and len(str(x)) < 12))
    action = str(form.get("action") or "")
    if not ids:
        return _back(None, error="Bitte zuerst Kontakte auswählen")
    if len(ids) > MAX_BULK:
        return _back(None, error=TOO_MANY)
    if action == "export":
        from . import contactsio
        return contactsio.export_response(request, ids)
    with session_scope(request.app.state.factory) as s:
        rows = list(s.scalars(select(Contact).options(*_with_all()).where(Contact.id.in_(ids))))
        if action == "delete":
            # What somebody shares for editing would be deleted for everybody: that is asked for
            # one contact at a time, on its page – never as part of a selection.
            kept = [c for c in rows if c.shared_level == "write"]
            mine = [c for c in rows if c.shared_level != "write"]
            for c in mine:
                trash.put(s, c, tidy=False)
            trash.tidy(s)
            if kept:
                return _back(None, deleted=len(mine), error="Kontakte, die jemand zum Bearbeiten mit dir teilt, "
                                                            "löschst du einzeln auf ihrer Seite – sie sind noch da.")
            return _back(None, deleted=len(mine))
        if action == "share":
            # the same as on the page of each contact: for reading, for editing, or not any more
            peer, level = str(form.get("peer") or ""), str(form.get("level") or "") or None
            mine = [c for c in rows if not c.shared_from]
            try:
                if not peer.isdigit() or len(peer) > 9 or (level is not None and level not in sharing.LEVELS):
                    raise sharing.ShareError("Ungültige Angabe")
                for c in mine:
                    had = sharing.shares_of(s, c).get(int(peer))     # what was chosen to pass along stays
                    sharing.share(s, int(peer), c, level, had.with_tags if had else False,
                                  had.with_expectation if had else True)
            except sharing.ShareError as exc:
                s.rollback()
                return _back(None, error=str(exc))
            return _back(None, shared=len(mine), skipped=(len(rows) - len(mine)) or None)
        if action in ("devices_on", "devices_off"):
            # each user's own, also for what somebody shares: nothing of it reaches anybody else
            for c in rows:
                c.on_devices = action == "devices_on"
            return _back(None, saved=1)
        if action == "tag":
            names = [str(v) for v in form.getlist("tags") if str(v).strip()]
            if not names:
                return _back(None, error="Tag-Name fehlt")
            full = 0
            for c in rows:
                have = [t.tag.name for t in c.tags]
                full += len(set(have) | set(names)) > cs.MAX_TAGS
                cs.set_tags(s, c, have + names)
                c.updated_at = utcnow()
            if full:
                return _back(None, error="Mehr als 20 Tags sind hier nicht möglich")
            return _back(None, saved=1)
        if action == "untag":
            # Taken away wherever it hangs: at the contact, at its domains and at its addresses.
            # Tags are each user's own, so this also holds for contacts somebody shares.
            from .. import tags as tagnames
            names = {n.lower() for n in (tagnames.clean_name(v) for v in form.getlist("tags")) if n}
            if not names:
                return _back(None, error="Tag-Name fehlt")
            gone: set[int] = set()
            changed = 0
            for c in rows:
                hit = False
                for owner in (c, *c.domains, *c.addresses):
                    for row in [t for t in owner.tags if t.tag.name.lower() in names]:
                        gone.add(row.tag_id)
                        owner.tags.remove(row)
                        hit = True
                if hit:
                    changed += 1
                    c.updated_at = utcnow()
            s.flush()
            cs.drop_unused(s, gone)
            return _back(None, untagged=changed)
    return _back(None, error="Ungültige Angabe")


@router.get("/contacts/trash")
def trash_page(request: Request, restored: int = 0, left: str = "", error: str = "", emptied: int = 0):
    with session_scope(request.app.state.factory) as s:
        rows = trash.rows(s)
        ui = effective_ui(s, request.app.state.config)
        return _templates().TemplateResponse(request, "contacts_trash.html", {
            "rows": rows, "days": {r.id: trash.days_left(r) for r in rows}, "keep": trash.KEEP_DAYS,
            "restored": restored, "left": left, "error": _tr(error, ui.language), "emptied": emptied, "ui": ui})


@router.post("/contacts/trash")
async def trash_action(request: Request):
    """Back into the address book, or gone for good – one, the selected ones or all."""
    from ..models import ContactTrash
    from sqlalchemy import delete
    form = await request.form(max_fields=MAX_BULK_FIELDS)
    action = str(form.get("action") or "")
    ids = {int(x) for x in form.getlist("id") if str(x).isdigit() and len(str(x)) < 12}
    with session_scope(request.app.state.factory) as s:
        stmt = select(ContactTrash).order_by(ContactTrash.id)
        if action in ("restore", "delete"):
            if not ids:
                return RedirectResponse("/contacts/trash?" + urlencode({"error": "Bitte zuerst Kontakte auswählen"}), status_code=303)
            stmt = stmt.where(ContactTrash.id.in_(ids))
        elif action not in ("restore_all", "empty"):
            return RedirectResponse("/contacts/trash?" + urlencode({"error": "Ungültige Angabe"}), status_code=303)
        if action == "empty":          # all of it, however much
            n = s.execute(delete(ContactTrash)).rowcount or 0
            return RedirectResponse("/contacts/trash?" + urlencode({"emptied": n}), status_code=303)
        if (action == "restore" and len(ids) > MAX_BULK) or action == "restore_all" and trash.count(s) > MAX_BULK:
            return RedirectResponse("/contacts/trash?" + urlencode({"error": TOO_MANY}), status_code=303)
        rows = list(s.scalars(stmt))
        if action == "delete":
            for row in rows:
                s.delete(row)
            return RedirectResponse("/contacts/trash?" + urlencode({"emptied": len(rows)}), status_code=303)
        left: list[str] = []
        last = None
        for row in rows:
            last, missing = trash.restore(s, row)
            left += missing
        if len(rows) == 1 and last is not None and form.get("back") == "contact":
            return _back(last.id, saved=1)
        return RedirectResponse("/contacts/trash?" + urlencode({"restored": len(rows), "left": ", ".join(left[:20])[:900]}),
                                status_code=303)


def _refusal(request: Request, s, key: str) -> JSONResponse:
    text = translate(ce.ERRORS.get(key, ce.ERRORS["bad"]), _lang(request, s))
    return JSONResponse({"ok": False, "error": text, "last": key == "last"}, status_code=400)


@router.post("/contacts/{contact_id:int}/edit")
def contact_field(request: Request, contact_id: int, payload: dict = Body(...)):
    """One change of the contact page, saved at once."""
    with session_scope(request.app.state.factory) as s:
        c = s.get(Contact, contact_id)
        if c is None:
            raise _unknown(request, s)
        try:
            return {"ok": True, "undo": ce.apply(s, c, payload)}
        except ce.EditError as exc:
            s.rollback()
            return _refusal(request, s, exc.key)
        except SharedReadOnly:
            s.rollback()
            return _refusal(request, s, "shared_ro")


@router.post("/contacts/view")
def contacts_view(request: Request, payload: dict = Body(...)):
    """How the address book sorts and shows names; saved at once, per user."""
    with session_scope(request.app.state.factory) as s:
        view = view_of(s)
        for key in ("sort", "show"):
            if payload.get(key) in ("given", "family"):
                view[key] = payload[key]
        if payload.get("layout") in ("list", "cards"):
            view["layout"] = payload["layout"]
        set_user_value(s, VIEW_KEY, view)
    return {"ok": True, **view}


@router.post("/contacts/undo")
async def contact_undo(request: Request):
    """Back: the last address or domain removed, or the last contacts put together."""
    as_json = "json" in request.headers.get("content-type", "")
    data = await request.json() if as_json else await request.form()
    mark = str(data.get("mark") or "") if hasattr(data, "get") else ""
    with session_scope(request.app.state.factory) as s:
        try:
            cid = ce.undo(s, mark)
        except ce.EditError as exc:
            s.rollback()
            return _refusal(request, s, exc.key) if as_json else _back(None, error=ce.ERRORS["undo"])
    return {"ok": True, "contact": cid} if as_json else _back(None, saved=1)


@router.get("/contacts/merge")
def merge_page(request: Request, domain: str = "", error: str = "", ids: str = ""):
    """Contacts of one domain become one: first the domains, then what belongs to the chosen one.
    With ``ids``: contacts that are the same person (from the page of possible duplicates)."""
    with request.app.state.factory() as s:
        from .. import contacttidy as tidying
        every = ce.same_domain(s)
        still, left = tidying.suggestions(s)
        groups = [{**g, "mark": mark} for mark, g in still["domains"]]      # the list: without what was left as it is
        group = next((g for g in every if g["domain"] == domain), None)
        chosen = [int(x) for x in ids.split(",") if x.isdigit() and len(x) < 10][:ce.MAX_MERGE]
        rows = ce.load(s, group["ids"]) if group else []
        if chosen and not group:
            rows = ce.load(s, chosen)
            if len(rows) > 1:
                group = {"domain": "", "ids": {c.id for c in rows}, "freemail": False, "person": True}
            else:
                rows = []
        return _templates().TemplateResponse(request, "contacts_merge.html", {
            "groups": groups, "group": group, "rows": rows, "error": _tr(error, _lang(request, s)), "last": ce.last_merge(s),
            "left": left["domains"],
            "has_domain": group is not None and s.scalar(select(ContactDomain.id).where(
                ContactDomain.domain == group["domain"])) is not None,
            "counts": _mail_counts(s, [a.address for c in rows for a in c.addresses]),
            "ui": effective_ui(s, request.app.state.config)})


@router.post("/contacts/merge")
async def merge_save(request: Request):
    form = await request.form()
    ids = [int(x) for x in form.getlist("id") if str(x).isdigit() and len(str(x)) < 10]
    domain = str(form.get("domain") or "")[:255]
    person = form.get("person") == "1"
    with session_scope(request.app.state.factory) as s:
        try:
            cid, _ = ce.merge(s, ids, str(form.get("name") or ""), domain if form.get("whole") else "", person=person)
        except ce.EditError as exc:
            s.rollback()
            back = {"ids": ",".join(map(str, ids))} if person else {"domain": domain}
            return RedirectResponse("/contacts/merge?" + urlencode({**back, "error": ce.ERRORS[exc.key]}), status_code=303)
    return _back(cid, merged=1)


@router.post("/messages/{message_id}/contact")
def contact_from_message(request: Request, message_id: int, payload: dict = Body(default={})):
    """"+ Add to contacts" in the reading pane."""
    with session_scope(request.app.state.factory) as s:
        lang = _lang(request, s)
        m = s.get(Message, message_id)
        if m is None:
            raise HTTPException(404, _tr("Mail unbekannt", lang))
        target = payload.get("contact_id")
        if target and not (isinstance(target, int) or str(target).isdigit()):
            return JSONResponse({"ok": False, "error": _tr("Kontakt unbekannt", lang)}, status_code=400)
        name = payload.get("name")
        # A new contact made from a mail that shows its sender's logo takes the logo as its photo.
        # Looked up before the contact exists: the logo the user sees at this mail.
        logo = None
        if not target and cs.find_address(s, cs.norm_address(m.from_addr) or "") is None:
            try:
                from .. import bimilogo
                ui = effective_ui(s, request.app.state.config)
                logo = bimilogo.logos_for(s, [m], ui.bimi_logos, ui.simple_strict).get(m.id)
            except Exception:           # noqa: BLE001 – the picture is an extra, the contact is what was asked for
                log.info("logo for the contact from message %s not looked up", message_id, exc_info=True)
        try:
            ca = cs.add_from_message(s, m, name if isinstance(name, str) else None,
                                     int(target) if target else None)
            if logo is not None and logo.svg and ca.contact.photo_sha is None:
                from .. import contactphoto
                contactphoto.put_logo(s, ca.contact, logo.svg)
            if payload.get("domain") is True:       # "whole domain": everybody who writes from there
                from ..verdict import org_domain
                cs.add_domain(s, ca.contact, org_domain(ca.address.rpartition("@")[2]))
        except ValueError as exc:
            s.rollback()
            return JSONResponse({"ok": False, "error": _tr(str(exc), lang)}, status_code=400)
        return {"ok": True, "contact_id": ca.contact_id, "mode": ca.expect_mode,
                "expectation": cs.describe(ca, lambda text: translate(text, lang))}


@router.get("/contacts.json")
def contacts_json(request: Request, q: str = "", limit: int = 50):
    """For the address picker in the compose window."""
    like = contains_pattern(q.strip().lower())
    with request.app.state.factory() as s:
        rows = s.execute(
            select(Contact.name, ContactAddress.address, ContactAddress.label, Contact.photo_sha)
            .join(ContactAddress, ContactAddress.contact_id == Contact.id)
            .where(or_(func.lower(Contact.name).like(like, escape=ESC), ContactAddress.address.like(like, escape=ESC)))
            .order_by(func.lower(Contact.name), ContactAddress.address).limit(max(1, min(limit, 500)))).all()
    return [{"name": n, "address": a, "label": lab, "photo": photo or ""} for n, a, lab, photo in rows]
