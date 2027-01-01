"""Address book: import with a preview, export, photos, possible duplicates and
suggestions for name parts."""

from __future__ import annotations

import os
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from .. import contactcsv, contactedit as ce, contactimport as ci, contactphoto as photos, contacts as cs, tenancy, vcard
from .. import contacttidy as tidying
from ..db import session_scope
from ..i18n import t as translate
from ..models import Contact, ContactAddress, ContactDomain, ContactImport, ContactPhoto, Tag, utcnow
from ..settings import effective_ui
from .contactsweb import _back, _templates

router = APIRouter()

MAX_FILE = 25_000_000           # bytes of an import file (photos make vCards large)
KEEP_SECONDS = 2 * 3600         # a file waits this long for its preview to be confirmed
KEEP_FILES = 3                  # per user
SHOWN = 300                     # rows of each kind the preview lists
TOKEN = re.compile(r"[0-9a-f]{32}")


# ------------------------------------------------------------------ the file
def _folder(request: Request) -> Path:
    uid = tenancy.owner_default()
    return Path(request.app.state.config.data_dir) / "imports" / str(uid)


def _stash(request: Request, raw: bytes, name: str) -> str:
    """Keeps the file until the preview is confirmed; older ones go."""
    folder = _folder(request)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    tidy(folder, keep=KEEP_FILES - 1)
    token = secrets.token_hex(16)
    for path, data in ((folder / token, raw), (folder / f"{token}.name", name[:255].encode("utf-8", "replace"))):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
    return token


def tidy(folder: Path, keep: int = 10 ** 6) -> None:
    """Files whose preview nobody confirmed go after two hours, and only the newest few wait at all."""
    try:
        files = [(p.stat().st_mtime, p) for p in folder.iterdir() if TOKEN.fullmatch(p.name)]
    except OSError:
        return
    now = time.time()
    for n, (at, path) in enumerate(sorted(files, reverse=True)):
        if now - at > KEEP_SECONDS or n >= keep:
            for p in (path, path.parent / f"{path.name}.name"):
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass


def forget_user(data_dir: str, uid: int) -> None:
    """A user is removed: nothing of their uploads stays."""
    import shutil
    shutil.rmtree(Path(data_dir) / "imports" / str(int(uid)), ignore_errors=True)


def _stashed(request: Request, token: str) -> tuple[bytes, str] | None:
    if not TOKEN.fullmatch(token):
        return None
    path = _folder(request) / token
    try:
        if time.time() - path.stat().st_mtime > KEEP_SECONDS:
            return None
        return path.read_bytes(), (path.parent / f"{token}.name").read_text("utf-8", "replace")
    except OSError:
        return None


def _forget(request: Request, token: str) -> None:
    if TOKEN.fullmatch(token):
        for path in (_folder(request) / token, _folder(request) / f"{token}.name"):
            path.unlink(missing_ok=True)


def read(raw: bytes) -> tuple[list[vcard.Card], list[str]]:
    """The cards of a vCard or CSV file, and the CSV columns that were not taken."""
    text = vcard.decode(raw)
    if "BEGIN:VCARD" in text[:200_000].upper():
        return vcard.parse(text), []
    try:
        return contactcsv.parse(text)
    except ValueError as exc:      # the reader of last resort: its message would blame a CSV file for a broken vCard
        raise ValueError("Die Datei ist weder eine vCard- noch eine CSV-Datei mit Kontakten") from exc


def _again(error: str) -> RedirectResponse:
    """Back to the page with the file chooser, with what was wrong with the file."""
    return RedirectResponse("/contacts/io?" + urlencode({"error": error}), status_code=303)


# -------------------------------------------------------------------- import
@router.post("/contacts/import")
async def contacts_import(request: Request, file: UploadFile = File(...)):
    raw = await file.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        return _again("Datei zu groß (höchstens 25 MB)")
    try:
        cards, _ = await run_in_threadpool(read, raw)
    except ValueError as exc:
        return _again(str(exc))
    if not cards:
        return _again("In der Datei stehen keine Kontakte")
    token = await run_in_threadpool(_stash, request, raw, file.filename or "")
    return RedirectResponse(f"/contacts/import/{token}", status_code=303)


@router.get("/contacts/import/{token}")
def import_preview(request: Request, token: str):
    found = _stashed(request, token)
    if found is None:
        return _again("Die Datei liegt nicht mehr vor. Bitte noch einmal auswählen.")
    raw, name = found
    try:
        cards, left = read(raw)
    except ValueError as exc:
        return _again(str(exc))
    with request.app.state.factory() as s:
        lang = effective_ui(s, request.app.state.config).language
        plan = ci.plan(s, cards, tr=lambda text: translate(text, lang))
        categories = sorted({c for step in plan.steps if step.action != "skip" for c in step.card.categories},
                            key=str.casefold)
        return _templates().TemplateResponse(request, "contacts_import.html", {
            "token": token, "filename": name, "plan": plan, "left": left, "shown": SHOWN, "categories": categories,
            "photos": sum(1 for x in plan.steps if x.photo),       # only what the app can read (see ci.plan)
            "elsewhere": sum(len(x.taken_elsewhere) for x in plan.steps),
            "many_photos": sum(1 for x in plan.steps if x.card.photo) > ci.MAX_PHOTOS,
            "all_tags": list(s.scalars(select(Tag).order_by(func.lower(Tag.name)))),
            "ui": effective_ui(s, request.app.state.config)})


@router.post("/contacts/import/{token}")
async def import_apply(request: Request, token: str):
    form = await request.form()
    if form.get("action") == "cancel":
        _forget(request, token)
        return _back(None)
    found = _stashed(request, token)
    if found is None:
        return _again("Die Datei liegt nicht mehr vor. Bitte noch einmal auswählen.")
    raw, name = found
    tag = " ".join(str(form.get("tag") or "").split())[:64]
    categories = form.get("categories") == "on"

    def work() -> tuple[int, dict]:
        cards, _ = read(raw)
        with session_scope(request.app.state.factory) as s:
            lang = effective_ui(s, request.app.state.config).language
            record = ci.apply(s, cards, filename=name, tag=tag, categories=categories,
                              tr=lambda text: translate(text, lang))
            return record.id, dict(record.stats or {})
    try:
        rid, stats = await run_in_threadpool(work)
    except ValueError as exc:
        return _again(str(exc))
    _forget(request, token)
    return RedirectResponse("/contacts?" + urlencode({"imported": stats.get("new", 0), "added": stats.get("add", 0),
                                                      "imp": rid}), status_code=303)


@router.post("/contacts/imports/{import_id:int}/undo")
def import_undo(request: Request, import_id: int):
    with session_scope(request.app.state.factory) as s:
        record = s.get(ContactImport, import_id)
        if record is None or record.undone_at is not None:
            return _back(None, error="Dieser Import lässt sich nicht mehr rückgängig machen")
        out = ci.undo(s, record)
    return _back(None, undone=1, kept=out["kept"])


# -------------------------------------------------------------------- export
@router.get("/contacts/export.vcf")
def contacts_export(request: Request, tag: str = "", photos: int = 1):
    return export_response(request, None, tag, bool(photos))


def export_response(request: Request, ids: list[int] | None, tag: str = "", photos: bool = True) -> Response:
    """A vCard file with all contacts, those of one tag or the chosen ones."""
    with request.app.state.factory() as s:
        stmt = select(Contact).options(
            selectinload(Contact.addresses), selectinload(Contact.phones), selectinload(Contact.postals),
            selectinload(Contact.urls), selectinload(Contact.tags),
            selectinload(Contact.addresses).selectinload(ContactAddress.tags),
            selectinload(Contact.domains).selectinload(ContactDomain.tags)).order_by(func.lower(Contact.name))
        if ids is not None:
            stmt = stmt.where(Contact.id.in_(ids))
        rows = list(s.scalars(stmt))
        if tag.isdigit() and len(tag) < 10:       # as the list filters: tags of the contact, its addresses and domains
            rows = [c for c in rows if int(tag) in cs.tag_ids_of(c)]
        pictures = {}
        with_photo = [c.id for c in rows if c.photo_sha] if photos else []
        for i in range(0, len(with_photo), 500):
            pictures.update(s.execute(select(ContactPhoto.contact_id, ContactPhoto.data)
                                      .where(ContactPhoto.contact_id.in_(with_photo[i:i + 500]))).all())
        for c in rows:
            c.extra        # noqa: B018  (deferred: loaded while the session is open)
        body = vcard.dump([ci.as_card(c, ("image/jpeg", pictures[c.id]) if c.id in pictures else None) for c in rows])
    return Response(body, media_type="text/vcard; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="mail-analyzer-kontakte.vcf"'})


# --------------------------------------------------------------------- photo
@router.get("/contacts/photo/{sha}")
def contact_photo(request: Request, sha: str, s: str = "thumb"):
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise HTTPException(404)
    with request.app.state.factory() as db:
        row = db.scalar(select(ContactPhoto).where(ContactPhoto.sha256 == sha).limit(1))
        if row is None:
            raise HTTPException(404)
        # "large": the picture of the contact's card; a photo from before it was kept has the one of 512
        data = (row.large or row.data) if s == "large" else row.data if s == "full" else row.thumb
    # the address changes with the picture: the browser may keep it for good, but only this user's browser
    return Response(data, media_type="image/jpeg", headers={
        "Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'"})


PHOTO_SLOTS = threading.BoundedSemaphore(2)


@router.post("/contacts/{contact_id:int}/photo")
def contact_photo_put(request: Request, contact_id: int, file: UploadFile = File(...)):
    """A photo for the contact, from a file. Drawn anew by the app (which also drops what a
    camera wrote into the file, like the place); not a coroutine: the drawing takes a moment."""
    raw = file.file.read(photos.MAX_BYTES + 1)
    with session_scope(request.app.state.factory) as s:
        c = s.get(Contact, contact_id)
        if c is None:
            raise HTTPException(404)
        if c.shared_level == "read":
            return RedirectResponse(f"/contacts/{contact_id}?" + urlencode({"error": ce.ERRORS["shared_ro"]}), status_code=303)
        try:
            with PHOTO_SLOTS:               # drawing a large picture takes memory
                photos.put(s, c, raw)
        except photos.PhotoError:
            s.rollback()
            return RedirectResponse(f"/contacts/{contact_id}?photo=bad", status_code=303)
    return RedirectResponse(f"/contacts/{contact_id}?saved=1", status_code=303)


@router.post("/contacts/{contact_id:int}/photo/remove")
def contact_photo_remove(request: Request, contact_id: int):
    with session_scope(request.app.state.factory) as s:
        c = s.get(Contact, contact_id)
        if c is None:
            raise HTTPException(404)
        if c.shared_level == "read":
            return RedirectResponse(f"/contacts/{contact_id}?" + urlencode({"error": ce.ERRORS["shared_ro"]}), status_code=303)
        photos.remove(s, c)
    return RedirectResponse(f"/contacts/{contact_id}?saved=1", status_code=303)


# ---------------------------------------------------------------- duplicates
@router.get("/contacts/duplicates")
def duplicates_page(request: Request):
    with request.app.state.factory() as s:
        still, left = tidying.suggestions(s)
        groups = [{**g, "mark": mark} for mark, g in still["duplicates"]]
        names = dict(s.execute(select(Contact.id, Contact.name)).all())
        return _templates().TemplateResponse(request, "contacts_duplicates.html", {
            "groups": groups, "names": names, "last": ce.last_merge(s), "left": left["duplicates"],
            "ui": effective_ui(s, request.app.state.config)})


# ------------------------------------------------------------------ tidying
TIDY_PAGES = {"domains": "/contacts/merge", "duplicates": "/contacts/duplicates", "names": "/contacts/names"}


@router.get("/contacts/tidy")
def tidy_page(request: Request):
    """What the app suggests for the address book, in one place – and what was left as it is."""
    with request.app.state.factory() as s:
        still, left = tidying.suggestions(s)
        return _templates().TemplateResponse(request, "contacts_tidy.html", {
            "open": {k: len(v) for k, v in still.items()}, "left": left, "last": ce.last_merge(s),
            "ui": effective_ui(s, request.app.state.config)})


@router.post("/contacts/tidy/leave")
async def tidy_leave(request: Request):
    form = await request.form(max_fields=5000)
    kind = str(form.get("kind") or "")
    if kind not in tidying.KINDS:
        return _back(None, error="Ungültige Angabe")
    with session_scope(request.app.state.factory) as s:
        tidying.leave(s, kind, [str(m)[:32] for m in form.getlist("mark")])
    return RedirectResponse(TIDY_PAGES[kind], status_code=303)


@router.post("/contacts/tidy/again")
async def tidy_again(request: Request):
    form = await request.form()
    kind = str(form.get("kind") or "")
    if kind not in tidying.KINDS:
        return _back(None, error="Ungültige Angabe")
    with session_scope(request.app.state.factory) as s:
        tidying.suggest_again(s, kind)
    return RedirectResponse(TIDY_PAGES[kind], status_code=303)


# -------------------------------------------------------- import and export
@router.get("/contacts/io")
def io_page(request: Request, tag: str = "", error: str = ""):
    with request.app.state.factory() as s:
        chosen = s.get(Tag, int(tag)) if tag.isdigit() and len(tag) < 10 else None
        return _templates().TemplateResponse(request, "contacts_io.html", {
            "imports": ci.recent(s), "tag": chosen, "error": error[:300], "ui": effective_ui(s, request.app.state.config)})


# --------------------------------------------------------------- name parts
@router.get("/contacts/names")
def names_page(request: Request, saved: int = 0):
    with request.app.state.factory() as s:
        still, left = tidying.suggestions(s)
        return _templates().TemplateResponse(request, "contacts_names.html", {
            "rows": [row for _, row in still["names"]][:1000], "saved": saved, "left": left["names"],
            "ui": effective_ui(s, request.app.state.config)})


@router.post("/contacts/names")
async def names_save(request: Request):
    form = await request.form(max_fields=5000)
    ids = {int(x) for x in form.getlist("id") if str(x).isdigit() and len(str(x)) < 12}
    done = 0
    with session_scope(request.app.state.factory) as s:
        if form.get("action") == "leave":       # these names are meant as they are: not suggested again
            tidying.leave(s, "names", [tidying.name_mark(c) for c, _, _ in ci.name_suggestions(s) if c.id in ids])
            return RedirectResponse("/contacts/names", status_code=303)
        for c, given, family in ci.name_suggestions(s):
            if c.id in ids:
                c.given_name, c.family_name, c.updated_at = given[:128], family[:128], utcnow()
                done += 1
    return RedirectResponse("/contacts/names?" + urlencode({"saved": done}), status_code=303)

