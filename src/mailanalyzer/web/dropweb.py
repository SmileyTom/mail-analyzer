"""Shuttle: files users hand each other – putting a transfer together piece by
piece, fetching files (with byte ranges), and the admin's settings.

While Shuttle is switched off, or the installation is not one with users and
mailboxes, none of these addresses exist (404).
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Body, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from pydantic import ValidationError

from .. import appconfig, drop, dropstore, tenancy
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
    return JSONResponse({"ok": False, "error": translate(str(exc), _lang(request))}, status_code=400)


def _iso(d) -> str | None:
    return drop._aware(d).isoformat() if d is not None else None


def _show(row, receipts: dict | None = None) -> dict:
    summary = dict(row.summary or {})
    if receipts is not None:
        summary["to"] = [{**p, "loaded_at": _iso(receipts.get(p.get("id")))} for p in summary.get("to", [])]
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
        return {"ok": True, "limits": drop.limits(s, config), "peers": drop.peers(s),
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
    try:
        with session_scope(request.app.state.factory) as s:
            row = drop.create(s, request.app.state.config, body.get("recipients") or [], body.get("note") or "",
                              body.get("days"))
            return {"ok": True, "token": row.token, "days": row.days}
    except drop.DropError as exc:
        return _fail(request, exc)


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
            drop.finish_file(s, drop.my_file(s, token))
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
def send(request: Request, token: str):
    closed = _closed(request)
    if closed is not None:
        return closed
    try:
        with session_scope(request.app.state.factory) as s:
            mine = drop.send(s, request.app.state.config, drop.building(s, token))
            return {"ok": True, "item": _show(mine)}
    except drop.DropError as exc:
        return _fail(request, exc)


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


@router.get("/drop/t/{token}/f/{file_token}")
def fetch(request: Request, token: str, file_token: str):
    """A file of a transfer, always as a download. Byte ranges: a download that broke off
    goes on, and a player can jump within a film."""
    if _closed(request) is not None or not _TOKEN.fullmatch(token) or not _TOKEN.fullmatch(file_token):
        return Response(status_code=404)
    config = request.app.state.config
    store = drop.store_for(config)
    try:
        with session_scope(request.app.state.factory) as s:
            opened = drop.open_file(s, config, token, file_token)
            if drop.store_state(s, store) is not None:
                return Response(translate(drop.STORE_REASONS["gone"], _lang(request)), status_code=503,
                                media_type="text/plain; charset=utf-8", headers={"Retry-After": "600"})
            rng = _range(request.headers.get("range"), opened.size)
            if rng is False:
                return Response(status_code=416, headers={"Content-Range": f"bytes */{opened.size}"})
            start, end = rng or (0, opened.size - 1)
            if start == 0:
                drop.loaded(s, token, opened)
    except drop.DropError:
        return Response(status_code=404)
    parts = dropstore.read(store, opened.key, opened.token, opened.store_id, opened.size, opened.chunk_size,
                           opened.chunks, start, end)
    try:
        first = next(parts)        # read before the answer starts: a damaged file is an error, not half a file
    except StopIteration:
        first = b""
    except dropstore.StoreError:
        return Response(status_code=500)

    def body():
        yield first
        yield from parts

    headers = {"Content-Disposition": content_disposition(opened.name), "Accept-Ranges": "bytes",
               "Content-Length": str(end - start + 1), "X-Content-Type-Options": "nosniff"}
    if rng:
        headers["Content-Range"] = f"bytes {start}-{end}/{opened.size}"
    return StreamingResponse(body(), status_code=206 if rng else 200, media_type="application/octet-stream",
                             headers=headers)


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
def settings_page(request: Request, saved: int = 0, error: str = ""):
    refused = authweb.require_admin(request)
    if refused is not None:
        return refused
    from . import app as webapp
    config = request.app.state.config
    with session_scope(request.app.state.factory) as s:
        ui = effective_ui(s, config)
        over = drop.overview(s, config, drop.store_for(config))
    d = config.drop
    why = drop.why_not(config, getattr(request.state, "auth_mode", "none"))
    return webapp.templates.TemplateResponse(request, "settings_shuttle.html", {
        "ui": ui, "saved": saved, "error": translate(error, ui.language) if error else "", "d": d, "over": over,
        "why": why if why != "off" else None, "reason": drop.REASONS.get(why or "", ""),
        "gb": {k: _gb(getattr(d, k)) for k in ("max_file_mb", "max_user_mb", "max_total_mb", "min_free_mb")},
        "own": {uid: _gb(mb) for uid, mb in d.user_mb.items()},
    })


@router.post(PAGE)
async def settings_save(request: Request):
    """Saved at once, field by field (the form sends everything it shows)."""
    as_json = "application/json" in request.headers.get("accept", "")
    refused = authweb.require_admin(request)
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
            "user_mb": {int(k[5:]): _mb(v) for k, v in form.items()
                        if k.startswith("user_") and k[5:].isdigit() and str(v).strip()},
        }
        with tenancy.system(), session_scope(request.app.state.factory) as s:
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
