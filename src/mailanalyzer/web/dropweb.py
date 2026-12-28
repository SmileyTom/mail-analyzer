"""Shuttle: files users hand each other – putting a transfer together piece by
piece, fetching files (with byte ranges), and the admin's settings.

While Shuttle is switched off, or the installation is not one with users and
mailboxes, none of these addresses exist (404).
"""

from __future__ import annotations

import re
import time

from fastapi import APIRouter, Body, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from pydantic import ValidationError

from .. import appconfig, avatars, drop, dropblock, dropstore, tenancy
from ..db import session_scope
from ..i18n import t as translate
from ..settings import effective_ui
from . import authweb
from .sanitize import content_disposition

router = APIRouter()
PAGE = "/settings/shuttle"
_RANGE = re.compile(r"bytes=(\d*)-(\d*)")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{16,32}")


def _lang(request: Request) -> str:
    from .app import request_language
    return request_language(request)


def _missing(request: Request) -> JSONResponse:
    return JSONResponse({"ok": False, "error": translate("Nicht gefunden", _lang(request))}, status_code=404)


def _closed(request: Request) -> JSONResponse | None:
    """404 while there is no Shuttle here."""
    if drop.why_not(request.app.state.config, getattr(request.state, "auth_mode", "none")) is not None:
        return _missing(request)
    return None


def _fail(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, drop.NotFound):
        return _missing(request)
    return JSONResponse({"ok": False, "error": drop.message(exc, _lang(request))}, status_code=400)


def _iso(d) -> str | None:
    return drop._aware(d).isoformat() if d is not None else None


def _show(row, receipts: dict | None = None) -> dict:
    summary = dict(row.summary or {})
    if receipts is not None:
        total = sum(1 for f in summary.get("files", []) if not f.get("blocked"))
        to = []
        for p in summary.get("to", []):
            at, n = receipts.get(p.get("id")) or (None, 0)
            # every file fetched, or (lines of the record gone) fetched without knowing which
            to.append({**p, "loaded_at": _iso(at), "loaded": n, "files": total,
                       "loaded_all": at is not None and (n >= total or n == 0)})
        summary["to"] = to
    return {"token": row.token, "role": row.role, "from": summary.get("from", ""), "to": summary.get("to", []),
            "note": summary.get("note", ""), "files": summary.get("files", []),
            "expires_at": _iso(row.expires_at), "created_at": _iso(row.created_at),
            "first_loaded_at": _iso(row.first_loaded_at)}


# -------------------------------------------------------------------- state
@router.get("/drop/api/state")
def state(request: Request):
    closed = _closed(request)
    if closed is not None:
        return closed
    config = request.app.state.config
    with session_scope(request.app.state.factory) as s:
        why = drop.store_state(s, drop.store_for(config))
        return {"ok": True, "me": getattr(request.state, "user_id", None),
                "limits": drop.limits(s, config), "peers": [{"id": p["id"], "name": p["name"]} for p in drop.peers(s)],
                "store": why, "store_reason": translate(drop.STORE_REASONS.get(why or "", ""), _lang(request))}


@router.get("/drop/api/items")
def items(request: Request, role: str = ""):
    closed = _closed(request)
    if closed is not None:
        return closed
    with session_scope(request.app.state.factory) as s:
        rows = drop.items(s, role or None)
        return {"ok": True, "items": [_show(r, drop.receipts(s, r) if r.role == "sender" else None) for r in rows]}


# ------------------------------------------------------ building a transfer
@router.post("/drop/api/transfers")
def create(request: Request, body: dict = Body(default_factory=dict)):
    closed = _closed(request)
    if closed is not None:
        return closed
    ids: list[str] = []
    try:
        with session_scope(request.app.state.factory) as s:
            if body.get("open"):
                # the page's own transfer: files go up while the form is still being filled in
                row = drop.open_form(s, request.app.state.config)
                for f in [f for f in row.files if f.state != "ready"]:
                    ids += drop.drop_file(s, f)
                s.flush()
                out = {"ok": True, "token": row.token, "days": row.days,
                       "files": [{"token": f.token, "name": f.name, "size": f.size} for f in row.files]}
            else:
                row = drop.create(s, request.app.state.config, body.get("recipients") or [], body.get("note") or "",
                                  body.get("days"))
                out = {"ok": True, "token": row.token, "days": row.days}
    except drop.DropError as exc:
        return _fail(request, exc)
    _forget(request, ids)
    return out


@router.post("/drop/api/transfers/{token}/files")
def add_file(request: Request, token: str, body: dict = Body(default_factory=dict)):
    closed = _closed(request)
    if closed is not None:
        return closed
    config = request.app.state.config
    try:
        with session_scope(request.app.state.factory) as s:
            f = drop.add_file(s, config, drop.store_for(config), drop.building(s, token), body.get("name") or "",
                              body.get("size"))
            return {"ok": True, "token": f.token, "name": f.name, "chunk": f.chunk_size, "chunks": f.chunks}
    except drop.DropError as exc:
        return _fail(request, exc)


@router.get("/drop/api/files/{token}")
def file_state(request: Request, token: str):
    """Where an upload stands – a browser that lost the connection goes on from here."""
    closed = _closed(request)
    if closed is not None:
        return closed
    try:
        with session_scope(request.app.state.factory) as s:
            f = drop.my_file(s, token, uploading=False)
            return {"ok": True, "received": f.received, "chunks": f.chunks, "chunk": f.chunk_size, "state": f.state}
    except drop.DropError as exc:
        return _fail(request, exc)


@router.put("/drop/api/files/{token}/chunks/{index:int}")
async def put_chunk(request: Request, token: str, index: int):
    closed = _closed(request)
    if closed is not None:
        return closed
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > dropstore.CHUNK:
        return JSONResponse({"ok": False, "error": translate("Das Stück hat nicht die erwartete Größe.", _lang(request))},
                            status_code=413)
    data = await request.body()
    config = request.app.state.config
    digest = request.headers.get("x-chunk-sha256")

    def work():
        with session_scope(request.app.state.factory) as s:
            return drop.put_chunk(s, config, drop.store_for(config), drop.my_file(s, token), index, data, digest)

    try:
        return {"ok": True, "received": await run_in_threadpool(work)}
    except drop.DropError as exc:
        return _fail(request, exc)


@router.post("/drop/api/files/{token}/finish")
def finish(request: Request, token: str):
    closed = _closed(request)
    if closed is not None:
        return closed
    try:
        with session_scope(request.app.state.factory) as s:
            config = request.app.state.config
            drop.finish_file(s, drop.my_file(s, token), config, drop.store_for(config))
            return {"ok": True}
    except drop.DropError as exc:
        return _fail(request, exc)


@router.post("/drop/api/files/{token}/remove")
def remove_file(request: Request, token: str):
    closed = _closed(request)
    if closed is not None:
        return closed
    try:
        with session_scope(request.app.state.factory) as s:
            ids = drop.drop_file(s, drop.my_file(s, token, uploading=False))
    except drop.DropError as exc:
        return _fail(request, exc)
    _forget(request, ids)
    return {"ok": True}


@router.post("/drop/api/transfers/{token}/send")
def send(request: Request, token: str, body: dict = Body(default_factory=dict)):
    """The transfer is complete. With ``mail``, the app also writes the receivers a mail
    with a link to it – from the sender's own mailbox, like any mail they send."""
    closed = _closed(request)
    if closed is not None:
        return closed
    with_mail = bool(body.get("mail")) and _can_mail(request)
    if with_mail and authweb.require_fresh(request, "send", "/shuttle") is not None:
        return JSONResponse({"ok": False, "reauth": "/login?reauth=send&next=/shuttle"}, status_code=401)
    try:
        with session_scope(request.app.state.factory) as s:
            row = drop.building(s, token)
            if "recipients" in body:        # named only now: the files went up while the form was filled in
                drop.address(s, request.app.state.config, row, body.get("recipients"), body.get("note") or "",
                             body.get("days"))
            shown = _show(drop.send(s, request.app.state.config, row))
    except drop.DropError as exc:
        return _fail(request, exc)
    out = {"ok": True, "item": shown, "mail": False}
    if with_mail:
        out["mail"], out["mail_error"] = _mail(request, token)
    return out


def _can_mail(request: Request) -> bool:
    from . import composeweb
    return bool(composeweb.identities(request.app.state.config))


def link_base(request: Request, s) -> str:
    """The address links in mails start with: the one an admin last used the app under,
    else that of this request."""
    from .. import notify
    return (notify.policy(s).link_base or str(request.base_url)).rstrip("/")


def _mail(request: Request, token: str) -> tuple[bool, str]:
    """Writes the mail about a transfer and hands it to the outbox – the same way as a mail
    from the editor (limits, encryption between users, the copy in "Sent")."""
    import json

    from ..models import Draft, Outgoing
    from . import composeweb
    from .app import fmt_size
    config = request.app.state.config
    lang = _lang(request)
    with session_scope(request.app.state.factory) as s:
        mine = drop.item(s, token)
        summary = mine.summary or {}
        to = [a for a in (drop.address_of(config, p.get("id")) for p in summary.get("to", [])) if a]
        if not to:
            return False, ""
        ident = composeweb._default_identity(config, None, None)
        files = summary.get("files", [])
        subject, text = drop.mail_text(lang, summary.get("from", ""), files, summary.get("note", ""),
                                       mine.expires_at, f"{link_base(request, s)}/shuttle/t/{token}",
                                       fmt_size, request.app.state.config.site.name)
        draft = Draft(account_id=ident["account"], identity=ident["identity"].address, to_addrs=", ".join(to),
                      subject=subject, body=text, mode="new")
        s.add(draft)
        s.flush()
        draft_id = draft.id
    result = composeweb._send(request, draft_id, {"confirm": True})
    if isinstance(result, Response):
        try:
            error = str(json.loads(bytes(result.body)).get("error") or "")
        except (ValueError, AttributeError):
            error = ""
        with session_scope(request.app.state.factory) as s:
            row = s.get(Draft, draft_id)
            if row is not None and row.state == "editing":
                s.delete(row)
        return False, error or translate("Die Mail konnte nicht gesendet werden.", lang)
    with session_scope(request.app.state.factory) as s:
        row = s.get(Outgoing, result["outgoing_id"])
        if row is not None:
            drop.set_mail(s, token, row.header_message_id)
    return True, ""


# -------------------------------------------------- changing and removing
def _forget(request: Request, ids: list[str]) -> None:
    """After the commit: the pieces of files no row points to any more."""
    store = drop.store_for(request.app.state.config)
    for store_id in ids:
        store.remove(store_id)


@router.post("/drop/api/transfers/{token}/remove")
def remove(request: Request, token: str):
    """The sender: gone for everybody. (A receiver puts it away with …/hide.)"""
    closed = _closed(request)
    if closed is not None:
        return closed
    try:
        with session_scope(request.app.state.factory) as s:
            ids = drop.remove(s, token)
    except drop.DropError as exc:
        return _fail(request, exc)
    _forget(request, ids)
    return {"ok": True}


@router.post("/drop/api/transfers/{token}/hide")
def hide(request: Request, token: str):
    closed = _closed(request)
    if closed is not None:
        return closed
    try:
        with session_scope(request.app.state.factory) as s:
            drop.hide(s, token)
            return {"ok": True}
    except drop.DropError as exc:
        return _fail(request, exc)


@router.post("/drop/api/transfers/{token}/extend")
def extend(request: Request, token: str, body: dict = Body(default_factory=dict)):
    closed = _closed(request)
    if closed is not None:
        return closed
    try:
        with session_scope(request.app.state.factory) as s:
            until = drop.extend(s, request.app.state.config, token, body.get("days"))
            return {"ok": True, "expires_at": _iso(until)}
    except drop.DropError as exc:
        return _fail(request, exc)


@router.post("/drop/api/mute")
def mute(request: Request, body: dict = Body(default_factory=dict)):
    """Transfers of this sender arrive without a notification (or with one again)."""
    closed = _closed(request)
    if closed is not None:
        return closed
    try:
        with session_scope(request.app.state.factory) as s:
            return {"ok": True, "muted": drop.mute(s, int(body.get("peer") or 0), bool(body.get("on", True)))}
    except (drop.DropError, TypeError, ValueError) as exc:
        return _fail(request, exc if isinstance(exc, drop.DropError) else drop.NotFound())


@router.api_route("/shuttle/share", methods=["GET", "POST"])
def share(request: Request):
    """Files from the share menu of a device are taken by the service worker, in the device.
    A request that gets here found none at work: its body is not read, the page says so."""
    return RedirectResponse("/shuttle?shared=0" if request.method == "POST" else "/shuttle", status_code=303)


@router.post("/drop/api/prefs")
async def prefs(request: Request):
    """How the files of my mails travel, and what the mail says about them (saved at once)."""
    closed = _closed(request)
    if closed is not None:
        return closed
    form = await request.form()
    try:
        with session_scope(request.app.state.factory) as s:
            if form.get("part") == "remind":       # its own small form: nothing else changes
                return {"ok": True, **drop.set_prefs(s, remind=form.get("remind") == "on",
                                                     remind_days=form.get("remind_days") or drop.REMIND_DAYS)}
            return {"ok": True, **drop.set_prefs(s, mode=str(form.get("mode") or "always"),
                                                 names=form.get("names") == "on")}
    except drop.DropError as exc:
        return _fail(request, exc)


# ------------------------------------------------------------------ the page
def _faces(people: list[dict], static_url):
    """Who looks how: the profile picture of a user, or their initials – also for somebody who
    is no user any more and only left a name in an old transfer."""
    known = {p["id"]: avatars.view(p["id"], p["name"], p.get("avatar"), static_url) for p in people}

    def face(uid, name: str = "") -> dict:
        return known.get(uid) or avatars.view(uid, name, None)
    return face


def _page(request: Request, focus: str = "", c: str = ""):
    """The Shuttle page: my conversations, and one of them open – the one a link names
    (``focus``: at this transfer), the one asked for (``c``), else the one with the newest
    transfer."""
    from . import app as webapp
    config = request.app.state.config
    why = drop.why_not(config, getattr(request.state, "auth_mode", "none"))
    if why is not None:
        return Response(status_code=404)
    lang = _lang(request)
    with session_scope(request.app.state.factory) as s:
        ui = effective_ui(s, config)
        now = drop.utcnow()
        store = drop.store_state(s, drop.store_for(config))
        rows = drop.items(s)
        receipts = {r.id: drop.receipts(s, r) for r in rows if r.role == "sender"}
        found = not focus or any(r.token == focus for r in rows)
        people = drop.peers(s)
        face = _faces(people, webapp.static_url)
        convs = drop.conversations(s, rows)

        def view(r):
            d = _show(r, receipts.get(r.id))
            left = drop._aware(r.expires_at) - now
            d.update(peer_id=r.peer_id, face=face(r.peer_id, d["from"]) if r.role == "recipient" else None,
                     expires=r.expires_at, created=r.created_at,
                     days_left=drop.time_left(left)[0], hours_left=drop.time_left(left)[1],
                     size=sum(int(f.get("size") or 0) for f in d["files"]))
            return d

        def line(r) -> str:        # the newest transfer of a conversation, in a few words
            files = (r.summary or {}).get("files", [])
            what = files[0]["name"] if len(files) == 1 else translate("{n} Dateien", lang, n=len(files))
            return (translate("Du", lang) + ": " if r.role == "sender" else "") + what

        chosen, asked = None, False
        if focus and found:
            chosen = next((x for x in convs if any(r.token == focus for r in x["rows"])), None)
            asked = chosen is not None
        if chosen is None and c:
            ids = drop.conv_ids(c)
            chosen = next((x for x in convs if x["ids"] == ids), None)
            if chosen is None and ids and all(i in {p["id"] for p in people} for i in ids):
                # nothing between these people yet: the conversation exists once something is sent
                names = {p["id"]: p["name"] for p in people}
                chosen = {"key": drop.conv_key(ids), "ids": ids, "names": [names[i] for i in ids], "group": len(ids) > 1,
                          "rows": [], "last": None, "new": 0, "open": True}
            asked = chosen is not None
        if chosen is None and convs:
            chosen = convs[0]
        mine = drop.form_transfer(s)
        ctx = {
            "open_form": {"token": mine.token, "files": [{"token": f.token, "name": f.name, "size": f.size}
                                                         for f in mine.files if f.state == "ready"]} if mine else None,
            "ui": ui,
            "convs": [{"key": x["key"], "names": x["names"], "group": x["group"], "new": x["new"],
                       "faces": [face(i, n) for i, n in zip(x["ids"], x["names"])],
                       "line": line(x["last"]) if x["last"] else "", "at": x["last"].created_at if x["last"] else None,
                       "active": chosen is not None and x["key"] == chosen["key"]} for x in convs],
            "conv": {"key": chosen["key"], "ids": list(chosen["ids"]), "names": chosen["names"], "group": chosen["group"],
                     "open": chosen["open"], "live": bool(chosen["rows"]),
                     "faces": [face(i, n) for i, n in zip(chosen["ids"], chosen["names"])],
                     "items": [view(r) for r in chosen["rows"]]} if chosen else None,
            "asked": asked,
            "unfinished": [{"token": t.token, "files": [{"name": f.name, "size": f.size, "state": f.state} for f in t.files],
                            "ready": bool(t.files) and all(f.state == "ready" for f in t.files), "created": t.created_at}
                           for t in drop.unfinished(s)],
            "limits": drop.limits(s, config), "peers": [{**p, "face": face(p["id"])} for p in people],
            "muted": drop.muted(s),
            "store": store, "store_reason": drop.STORE_REASONS.get(store or "", ""),
            "history": drop.history(s), "can_mail": _can_mail(request), "focus": focus, "found": found,
            "log_labels": LOG_LABELS, "build_hours": drop.BUILD_HOURS, "prefs": drop.prefs(s), "preview": config.drop.preview,
        }
    return webapp.templates.TemplateResponse(request, "shuttle.html", ctx, status_code=200 if found else 404)


LOG_LABELS = {"sent": "Gesendet", "received": "Erhalten", "loaded": "Geladen", "fetched": "Vom Empfänger geladen",
              "removed": "Entfernt", "withdrawn": "Vom Absender zurückgezogen", "expired": "Abgelaufen", "lost": "Nach einer Wiederherstellung nicht mehr vorhanden",
              "blocked": "Gesperrt (als Schadsoftware bekannt)"}


@router.get("/shuttle", response_class=HTMLResponse)
def page(request: Request, c: str = ""):
    return _page(request, c=c[:200])


@router.post("/drop/api/groups/forget")
def forget_group(request: Request, body: dict = Body(default_factory=dict)):
    """A group leaves my list of conversations."""
    closed = _closed(request)
    if closed is not None:
        return closed
    try:
        with session_scope(request.app.state.factory) as s:
            drop.forget_group(s, str(body.get("key") or ""))
            return {"ok": True}
    except drop.DropError as exc:
        return _fail(request, exc)


@router.get("/shuttle/t/{token}", response_class=HTMLResponse)
def page_for(request: Request, token: str):
    """Where the link in the mail leads: the page, at this transfer."""
    return _page(request, token if _TOKEN.fullmatch(token) else "-")


# ----------------------------------------------------------------- fetching
def _range(header: str | None, size: int) -> tuple[int, int] | None | bool:
    """(start, end) of a byte range, None for the whole file, False when it cannot be met."""
    if not header:
        return None
    m = _RANGE.fullmatch(header.strip())
    if m is None or (not m.group(1) and not m.group(2)):
        return None                                   # several ranges, other units: the whole file
    if not m.group(1):                                # the last n bytes
        n = int(m.group(2))
        return (max(size - n, 0), size - 1) if n > 0 else False
    start = int(m.group(1))
    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
    return (start, end) if start <= end and start < size else False


PICTURE_HEADERS = {"Content-Security-Policy": "default-src 'none'; sandbox", "X-Content-Type-Options": "nosniff",
                   "Cross-Origin-Resource-Policy": "same-origin", "Cache-Control": "private, max-age=3600"}


@router.get("/drop/t/{token}/f/{file_token}")
def fetch(request: Request, token: str, file_token: str):
    """A file of a transfer, always as a download. Byte ranges: a download that broke off
    goes on, and a player can jump within a film."""
    return _serve(request, token, file_token, shown=False)


@router.get("/drop/t/{token}/f/{file_token}/view")
def view(request: Request, token: str, file_token: str):
    """A file as the app shows it – only kinds the app found by the content of the file: a
    picture or a film as it is, a picture the browser cannot read as the JPEG made of it, a
    PDF for the viewer of the app (opened by itself it is a download)."""
    return _serve(request, token, file_token, shown=True)


@router.get("/drop/t/{token}/f/{file_token}/thumb")
def thumb(request: Request, token: str, file_token: str):
    if _closed(request) is not None or not _TOKEN.fullmatch(token) or not _TOKEN.fullmatch(file_token):
        return Response(status_code=404)
    try:
        with session_scope(request.app.state.factory) as s:
            data = drop.picture(s, request.app.state.config, drop.store_for(request.app.state.config), token, file_token, "thumb")
    except drop.DropError:
        return Response(status_code=404)
    return Response(data, media_type="image/jpeg", headers=PICTURE_HEADERS)


@router.get("/drop/t/{token}/f/{file_token}/jpg")
def as_jpeg(request: Request, token: str, file_token: str):
    """A HEIC photo as a JPEG in its full size, made while it is fetched – for devices that do
    not read HEIC. The file itself stays what it is."""
    from .. import dropview
    if _closed(request) is not None or not _TOKEN.fullmatch(token) or not _TOKEN.fullmatch(file_token):
        return Response(status_code=404)
    config = request.app.state.config
    store = drop.store_for(config)
    try:
        with session_scope(request.app.state.factory) as s:
            opened = drop.open_file(s, config, token, file_token)
            if not config.drop.preview or opened.mime != dropview.HEIC or opened.size > dropview.MAX_PICTURE:
                return Response(status_code=404)
            drop.loaded(s, token, opened)
        data = dropview.to_jpeg(b"".join(drop.read(config, store, opened)))
    except drop.Blocked as exc:
        return _blocked(request, exc)
    except drop.DropError:
        return Response(status_code=404)
    except dropstore.StoreError:
        return Response(translate(drop.REMOTE_DOWN, _lang(request)), status_code=503,
                        media_type="text/plain; charset=utf-8", headers={"Retry-After": "300"})
    if data is None:
        return Response(status_code=415)
    return Response(data, media_type="application/octet-stream", headers={
        "Content-Disposition": content_disposition(dropview.jpeg_name(opened.name)), "X-Content-Type-Options": "nosniff"})


def _blocked(request: Request, exc: Exception) -> Response:
    return Response(drop.message(exc, _lang(request)), status_code=403, media_type="text/plain; charset=utf-8",
                    headers={"X-Content-Type-Options": "nosniff"})


def _serve(request: Request, token: str, file_token: str, shown: bool):
    if _closed(request) is not None or not _TOKEN.fullmatch(token) or not _TOKEN.fullmatch(file_token):
        return Response(status_code=404)
    from .. import dropview
    config = request.app.state.config
    store = drop.store_for(config)
    kind = ""
    try:
        with session_scope(request.app.state.factory) as s:
            opened = drop.open_file(s, config, token, file_token)
            if shown:
                if not config.drop.preview:
                    return Response(status_code=404)
                if opened.mime == dropview.HEIC:        # not the file: the picture the app made of it
                    data = drop.picture(s, config, store, token, file_token, "view")
                    drop.loaded(s, token, opened)
                    return Response(data, media_type="image/jpeg", headers=PICTURE_HEADERS)
                kind = dropview.view_kind(opened.mime, opened.size)
                if not kind:
                    return Response(status_code=415)
            if drop.store_state(s, store) is not None:
                return Response(translate(drop.STORE_REASONS["gone"], _lang(request)), status_code=503,
                                media_type="text/plain; charset=utf-8", headers={"Retry-After": "600"})
            rng = _range(request.headers.get("range"), opened.size)
            if rng is False:
                return Response(status_code=416, headers={"Content-Range": f"bytes */{opened.size}"})
            start, end = rng or (0, opened.size - 1)
            if start == 0:
                drop.loaded(s, token, opened)
    except drop.Blocked as exc:
        return _blocked(request, exc)
    except drop.DropError:
        return Response(status_code=404)
    parts = drop.read(config, store, opened, start, end)
    try:
        first = next(parts)        # read before the answer starts: a damaged file is an error, not half a file
    except StopIteration:
        first = b""
    except dropstore.StoreError:
        if opened.place == "local":
            return Response(status_code=500)
        return Response(translate(drop.REMOTE_DOWN, _lang(request)), status_code=503,
                        media_type="text/plain; charset=utf-8", headers={"Retry-After": "300"})

    def body():
        yield first
        yield from parts

    headers = {"Content-Disposition": content_disposition(opened.name), "Accept-Ranges": "bytes",
               "Content-Length": str(end - start + 1), "X-Content-Type-Options": "nosniff"}
    media = "application/octet-stream"
    if kind in ("image", "video"):
        # shown as what its content is, in a page that can do nothing
        media = opened.mime
        headers.update({"Content-Disposition": "inline", "Content-Security-Policy": "default-src 'none'; sandbox",
                        "Cross-Origin-Resource-Policy": "same-origin"})
    if rng:
        headers["Content-Range"] = f"bytes {start}-{end}/{opened.size}"
    return StreamingResponse(body(), status_code=206 if rng else 200, media_type=media, headers=headers)


class _Sink:
    """What an archive is written into while it is sent: it only ever goes forward."""

    def __init__(self):
        self.buffer, self.at = bytearray(), 0

    def write(self, data) -> int:
        self.buffer += data
        self.at += len(data)
        return len(data)

    def tell(self) -> int:
        return self.at

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        data = bytes(self.buffer)
        self.buffer.clear()
        return data


@router.get("/drop/t/{token}/zip")
def archive(request: Request, token: str, jpg: int = 0):
    """Every file of a transfer as one archive – made while it is sent, nothing of it is
    kept anywhere. The files are stored in it as they are (no compression). ``jpg``: HEIC
    photos go into it as JPEG, for devices that do not read HEIC."""
    import zipfile

    from .. import dropview
    if _closed(request) is not None or not _TOKEN.fullmatch(token):
        return Response(status_code=404)
    config = request.app.state.config
    store = drop.store_for(config)
    try:
        with session_scope(request.app.state.factory) as s:
            files = drop.files_of(s, config, token)
            if not files:
                return Response(status_code=404)
            if drop.store_state(s, store) is not None:
                return Response(translate(drop.STORE_REASONS["gone"], _lang(request)), status_code=503,
                                media_type="text/plain; charset=utf-8", headers={"Retry-After": "600"})
    except drop.DropError:
        return Response(status_code=404)
    # Read the beginning of every file before the answer starts: a store that does not answer is
    # an error then, not an empty archive that counts as fetched (SR8b G8-06)
    for f in files:
        if f.place == "local":
            continue
        try:
            next(iter(drop.read(config, store, f, 0, 0)), b"")
        except dropstore.StoreError:
            if f.place == "local":
                return Response(status_code=500)
            return Response(translate(drop.REMOTE_DOWN, _lang(request)), status_code=503,
                            media_type="text/plain; charset=utf-8", headers={"Retry-After": "300"})
    try:
        with session_scope(request.app.state.factory) as s:
            for f in files:
                drop.loaded(s, token, f)
    except drop.DropError:
        return Response(status_code=404)
    as_jpeg = bool(jpg) and config.drop.preview
    names: set[str] = set()

    def name_of(name: str) -> str:
        stem, dot, ext = name.rpartition(".")
        n, out = 1, name
        while out.lower() in names:         # the same name twice: the second gets a number
            n += 1
            out = f"{stem} ({n}).{ext}" if dot and stem else f"{name} ({n})"
        names.add(out.lower())
        return out

    def body():
        sink = _Sink()
        with zipfile.ZipFile(sink, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
            for f in files:
                made = None
                if as_jpeg and f.mime == dropview.HEIC and f.size <= dropview.MAX_PICTURE:
                    made = dropview.to_jpeg(b"".join(drop.read(config, store, f)))      # None: then the file as it is
                info = zipfile.ZipInfo(name_of(dropview.jpeg_name(f.name) if made else f.name),
                                       date_time=time.localtime()[:6])
                with z.open(info, "w", force_zip64=True) as out:
                    for part in ([made] if made else drop.read(config, store, f)):
                        out.write(part)
                        yield sink.take()
                yield sink.take()
        yield sink.take()

    return StreamingResponse(body(), media_type="application/zip", headers={
        "Content-Disposition": content_disposition(f"Shuttle-{token[:6]}.zip"), "X-Content-Type-Options": "nosniff"})


# ---------------------------------------------------- the admin's settings
GB = 1024


def _gb(mb: int) -> str:
    return f"{mb / GB:g}"


def _mb(value) -> int:
    try:
        number = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError("Bitte eine Zahl eingeben.") from None
    return int(round(number * GB))


@router.get(PAGE, response_class=HTMLResponse)
def settings_page(request: Request, saved: int = 0, error: str = "", checked: str = "", ranges: int = 1,
                  check_error: str = ""):
    refused = authweb.require_fresh(request, "settings", PAGE) or authweb.require_admin(request)
    if refused is not None:
        return refused
    from . import app as webapp
    config = request.app.state.config
    with session_scope(request.app.state.factory) as s:
        ui = effective_ui(s, config)
        over = drop.overview(s, config, drop.store_for(config))
        from .. import notify
        base = notify.policy(s).link_base
    d = config.drop
    why = drop.why_not(config, getattr(request.state, "auth_mode", "none"))
    return webapp.templates.TemplateResponse(request, "settings_shuttle.html", {
        "ui": ui, "saved": saved, "error": translate(error, ui.language) if error else "",
        "check_error": check_error, "d": d, "over": over,
        "why": why if why != "off" else None, "reason": drop.REASONS.get(why or "", ""),
        "gb": {k: _gb(getattr(d, k)) for k in ("max_file_mb", "max_user_mb", "max_total_mb", "min_free_mb")},
        "own": {uid: _gb(mb) for uid, mb in d.user_mb.items()},
        "base": base, "here": str(request.base_url).rstrip("/"),
        "cache_gb": _gb(d.cache_mb), "password_set": bool(d.webdav_password()),
        "scan_key_set": bool(d.scan_key()), "block_defaults": dropblock.DEFAULTS,
        "password_unreadable": "drop" in appconfig.UNREADABLE,
        "checked": checked if checked in ("ok", "trash") else "", "ranges": bool(ranges),
    })


@router.post(PAGE + "/check")
def settings_check(request: Request):
    """Tries the WebDAV store with a small object: writing, reading a part, listing, deleting –
    and whether what was deleted turns up in a trash folder (then that folder is noted)."""
    from urllib.parse import urlencode
    refused = authweb.require_fresh(request, "settings", PAGE) or authweb.require_admin(request)
    if refused is not None:
        return refused
    lang = _lang(request)
    config = request.app.state.config
    remote = drop.remote_for(config)
    if remote is None:
        return RedirectResponse(PAGE + "?" + urlencode({"check_error": translate(
            "Für den WebDAV-Speicher fehlen noch Adresse, Benutzername, Passwort oder Ordner.", lang)}) + "#webdav",
            status_code=303)
    try:
        found = remote.check()
    except drop.RemoteError as exc:
        return RedirectResponse(PAGE + "?" + urlencode({"check_error": translate("Der WebDAV-Speicher antwortet nicht wie erwartet:", lang)
                                                        + " " + translate(str(exc), lang)}) + "#webdav", status_code=303)
    with tenancy.system(), session_scope(request.app.state.factory) as s:
        drop._status(s, ok=True, error="")      # the worker takes this as the sign to go on
    if found["trash"] and found["trash"] != config.drop.webdav_trash:
        with tenancy.system(), session_scope(request.app.state.factory) as s:
            appconfig.save_sections(s, request.app.state.live.file_cfg, {"drop": {"webdav_trash": found["trash"]}})
        from . import app as webapp
        webapp.reload_config(request, force=True)
    return RedirectResponse(PAGE + "?" + urlencode({"checked": "trash" if found["trash"] else "ok",
                                                    "ranges": int(found["ranges"])}) + "#webdav", status_code=303)


@router.post(PAGE + "/address")
def settings_address(request: Request):
    """Links in mails about a transfer start with the address the admin uses the app under
    right now."""
    refused = authweb.require_fresh(request, "settings", PAGE) or authweb.require_admin(request)
    if refused is not None:
        return refused
    from .. import notify
    with tenancy.system(), session_scope(request.app.state.factory) as s:
        notify.remember_base(s, str(request.base_url))
    return RedirectResponse(PAGE + "?saved=1", status_code=303)


@router.post(PAGE)
async def settings_save(request: Request):
    """Saved at once, field by field (the form sends everything it shows)."""
    as_json = "application/json" in request.headers.get("accept", "")
    refused = authweb.require_fresh(request, "settings", PAGE) or authweb.require_admin(request)
    if refused is not None:
        return refused if not as_json else JSONResponse({"ok": False}, status_code=403)
    form = await request.form()
    lang = _lang(request)
    try:
        values = {
            "enabled": form.get("enabled") == "on",
            "max_file_mb": _mb(form.get("max_file_gb")),
            "max_user_mb": _mb(form.get("max_user_gb")),
            "max_total_mb": _mb(form.get("max_total_gb")),
            "min_free_mb": _mb(form.get("min_free_gb")),
            "default_days": int(form.get("default_days") or 0),
            "max_days": int(form.get("max_days") or 0),
            "preview": form.get("preview") == "on",
            "block": form.get("block") == "on",
            "block_extra": str(form.get("block_extra") or ""), "block_allow": str(form.get("block_allow") or ""),
            "scan_enabled": form.get("scan_enabled") == "on", "scan_min": int(form.get("scan_min") or request.app.state.config.drop.scan_min),
            "user_mb": {int(k[5:]): _mb(v) for k, v in form.items()
                        if k.startswith("user_") and k[5:].isdigit() and str(v).strip()},
            "webdav_enabled": form.get("webdav_enabled") == "on",
            "webdav_url": str(form.get("webdav_url") or ""), "webdav_user": str(form.get("webdav_user") or "").strip(),
            "webdav_folder": str(form.get("webdav_folder") or ""), "webdav_trash": str(form.get("webdav_trash") or ""),
            "cache_mb": _mb(form.get("cache_gb")),
        }
        scan_key = str(form.get("scan_key") or "").strip()
        password = str(form.get("webdav_password") or "")
        config = request.app.state.config
        if values["webdav_enabled"] and not (values["webdav_url"] and values["webdav_user"] and values["webdav_folder"]
                                             and (password or config.drop.webdav_password())):
            raise ValueError("Für den WebDAV-Speicher fehlen noch Adresse, Benutzername, Passwort oder Ordner.")
        # the stored password belongs to the address and name it was typed for (SR8b G8-05)
        moved = (values["webdav_url"].strip().rstrip("/") != (config.drop.webdav_url or "").strip().rstrip("/")
                 or values["webdav_user"] != (config.drop.webdav_user or ""))
        if moved and not password and config.drop._webdav_password and values["webdav_url"]:
            raise ValueError("Adresse oder Benutzername des WebDAV-Speichers sind geändert: Bitte gib auch das Passwort neu ein.")
        with tenancy.system(), session_scope(request.app.state.factory) as s:
            if password:
                appconfig.save_drop_password(s, appconfig.key_for(config), password)
            if scan_key:
                appconfig.save_drop_scan_key(s, appconfig.key_for(config), scan_key)
            appconfig.save_sections(s, request.app.state.live.file_cfg, {"drop": values})
    except ValidationError as exc:
        message = "; ".join(translate(str(e.get("msg", "")).removeprefix("Value error, "), lang) for e in exc.errors())
        return _refuse(as_json, message or translate("Diese Werte passen nicht zusammen.", lang))
    except ValueError as exc:
        return _refuse(as_json, translate(str(exc), lang))
    from . import app as webapp
    webapp.reload_config(request, force=True)       # at once: "off" must not wait for the next look
    return {"ok": True} if as_json else RedirectResponse(PAGE + "?saved=1", status_code=303)


def _refuse(as_json: bool, message: str):
    if as_json:
        return JSONResponse({"ok": False, "error": message}, status_code=400)
    from urllib.parse import urlencode
    return RedirectResponse(PAGE + "?" + urlencode({"error": message}), status_code=303)
