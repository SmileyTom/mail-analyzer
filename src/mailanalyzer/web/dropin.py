"""Shuttle's way in for devices: a shortcut on a phone or tablet hands over files
from the share menu and sends them, without the web pages.

    GET  /shuttle/in/people            whom I can send to (users, and my groups)
    POST /shuttle/in/open?to=<key>     a new transfer for them → its token
    POST /shuttle/in/files?t=<token>&name=<file name>   one file, the request body is the file
    POST /shuttle/in/send?t=<token>    the transfer is complete: send it

A device signs in with a device password of its own kind (``Authorization: Bearer …``, or
HTTP Basic with the user name). That password uploads, reads the names above and sends –
it reads no transfer and fetches no file, and the web pages do not accept it. The session
of the web pages plays no part here. The security middleware lets a request through to
this module only while ``reachable`` says so; otherwise these addresses are like any other
the app does not have.

A file arrives as one request. It is cut into pieces and sealed while it comes in; the
whole file never lies anywhere unsealed.
"""

from __future__ import annotations

import asyncio
import base64
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .. import devices, drop, dropstore, dropview, geoip, tenancy
from ..db import session_scope
from ..i18n import t as translate
from ..models import utcnow
from ..settings import effective_ui

router = APIRouter()
PREFIX = "/shuttle/in"
MAX_BODY = 2 * 1024 ** 3        # one request, one file: larger ones go through the page, in pieces
WRONG = object()
FAIL_DELAY = 0.5
_noted: dict[str, float] = {}
EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif", "image/webp": "webp", "image/heic": "heic",
              "application/pdf": "pdf", "video/mp4": "mp4", "video/quicktime": "mov", "video/webm": "webm",
              "application/zip": "zip"}


def is_path(path: str) -> bool:
    return path == PREFIX or path.startswith(PREFIX + "/")


def reachable(request: Request, mode: str) -> bool:
    """Do these addresses exist for this request? Asked by the security middleware before
    anything else looks at it; "no" must look exactly like an address the app does not have."""
    config = request.app.state.config
    if devices.why_not(config, mode) is not None or drop.why_not(config, mode) is not None \
            or request.url.scheme != "https":
        return False
    with request.app.state.factory() as s:
        return devices.anybody(s, devices.DROP)


def max_body(config) -> int:
    return min(MAX_BODY, config.drop.max_file_mb * 1024 * 1024)


# -------------------------------------------------------------------- sign-in
def _secret(request: Request) -> tuple[str | None, str] | None:
    header = request.headers.get("authorization", "").strip()
    if header.lower().startswith("bearer "):
        return None, header[7:].strip()
    if header.lower().startswith("basic "):
        try:
            user, sep, secret = base64.b64decode(header[6:].strip(), validate=True).decode("utf-8").partition(":")
        except Exception:       # noqa: BLE001 – whatever is wrong with it, it is no sign-in
            return None
        return (user.strip().lower(), secret) if sep and user and secret else None
    return None


def _denied() -> JSONResponse:
    return JSONResponse({"ok": False, "error": "Authentication required"}, status_code=401,
                        headers={"WWW-Authenticate": 'Bearer realm="mail-analyzer Shuttle"'})


def _sign_in(request: Request):
    """The user id, or WRONG. Nothing is locked (a device password has about 100 bits, see
    davweb); wrong tries are slowed down and written to the log, once a minute per address."""
    from . import app as webapp
    cred = _secret(request)
    if cred is None or not cred[1]:
        return WRONG
    name, secret = cred
    ip, now = webapp.client_ip(request), time.monotonic()
    with session_scope(request.app.state.factory) as s:
        found = devices.find(s, secret, devices.DROP, name,
                             place=lambda: geoip.lookup(request.app.state.config.data_dir, ip))
        if found is None:
            if now - _noted.get(ip, -1e9) > 60:
                if len(_noted) > 10_000:
                    _noted.clear()
                _noted[ip] = now
                webapp.auth_log.warning("shuttle for devices: failed sign-in from %s", ip)
            return WRONG
        row, user, first = found
        if first:          # a device used its password for the first time: the user hears of it
            from .. import notify
            notify.account_event(s, user.id, "token")
            webapp.auth_log.info("shuttle for devices: first use of %r by user %r from %s", row.name, user.username, ip)
        return user.id


async def _user(request: Request):
    """The user of the request, or the response that ends it."""
    if not getattr(request.state, "dropin_ok", False):
        # Only the security middleware opens this door (reachable). Whoever comes another way –
        # with a browser session, while it is switched off, without HTTPS – finds no such address.
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    signed = await run_in_threadpool(_sign_in, request)
    if signed is WRONG:
        await asyncio.sleep(FAIL_DELAY)
        return _denied()
    return signed


def _lang(request: Request, uid: int) -> str:
    with tenancy.as_user(uid), request.app.state.factory() as s:
        return getattr(effective_ui(s, request.app.state.config), "language", "de")


def _fail(request: Request, uid: int, exc: Exception, status: int = 400) -> JSONResponse:
    if isinstance(exc, drop.NotFound):
        return JSONResponse({"ok": False, "error": translate("Diese Sendung gibt es nicht (mehr).", _lang(request, uid))},
                            status_code=404)
    return JSONResponse({"ok": False, "error": drop.message(exc, _lang(request, uid))}, status_code=status)


# ---------------------------------------------------------------------- whom
@router.get(PREFIX + "/people")
async def people(request: Request):
    uid = await _user(request)
    if isinstance(uid, JSONResponse):
        return uid

    def work():
        with tenancy.as_user(uid), session_scope(request.app.state.factory) as s:
            return [{"to": c["key"], "name": ", ".join(c["names"])} for c in drop.conversations(s) if c["open"]]

    found = await run_in_threadpool(work)
    choose: dict[str, str] = {}
    for p in found:         # a list to choose from on the device: the name shown, the key to send back
        name, n = p["name"], 2
        while name in choose:
            name, n = f"{p['name']} ({n})", n + 1
        choose[name] = p["to"]
    return {"ok": True, "people": found, "choose": choose, "days": request.app.state.config.drop.default_days,
            "max_bytes": max_body(request.app.state.config)}


# ---------------------------------------------------------------------- open
@router.post(PREFIX + "/open")
async def open_transfer(request: Request, to: str = "", note: str = "", days: str = ""):
    uid = await _user(request)
    if isinstance(uid, JSONResponse):
        return uid
    config = request.app.state.config

    def work():
        with tenancy.as_user(uid), session_scope(request.app.state.factory) as s:
            ids = drop.conv_ids(to)
            if not ids:
                raise drop.DropError("Empfänger nicht gefunden")
            row = drop.create(s, config, list(ids), note, days or None)
            return {"ok": True, "t": row.token, "days": row.days}

    try:
        return await run_in_threadpool(work)
    except drop.DropError as exc:
        return _fail(request, uid, exc)


# ---------------------------------------------------------------------- a file
def _name(name: str, head: bytes) -> str:
    """The name the device gave, or one made from what the file is. A device may send a name without
    an ending ("IMG_1234."): the ending then comes from what the file is."""
    name = " ".join((name or "").split()).strip(". ")
    ext = EXTENSIONS.get(dropview.sniff(head[:4096]), "")
    if not name:
        return f"Datei {utcnow().astimezone():%Y-%m-%d %H.%M.%S}.{ext or 'bin'}"
    if "." not in name and ext:
        return f"{name}.{ext}"
    return name


@router.post(PREFIX + "/files")
async def add_file(request: Request, t: str = "", name: str = ""):
    uid = await _user(request)
    if isinstance(uid, JSONResponse):
        return uid
    config, factory = request.app.state.config, request.app.state.factory
    store = drop.store_for(config)
    length = request.headers.get("content-length", "")
    if not length.isdigit():
        return _fail(request, uid, drop.DropError("Die Größe der Datei fehlt."), 411)
    size = int(length)
    if size > max_body(config):
        return _fail(request, uid, drop.DropError("Die Datei ist größer, als hier für eine Datei erlaubt ist."), 413)
    made: dict = {}

    def start(head: bytes):
        with tenancy.as_user(uid), session_scope(factory) as s:
            f = drop.add_file(s, config, store, drop.building(s, t), _name(name, head), size)
            made.update(token=f.token, name=f.name)

    def piece(index: int, data: bytes):
        with tenancy.as_user(uid), session_scope(factory) as s:
            drop.put_chunk(s, config, store, drop.my_file(s, made["token"]), index, data)

    def finish():
        with tenancy.as_user(uid), session_scope(factory) as s:
            drop.finish_file(s, drop.my_file(s, made["token"]), config, store)

    def discard():
        if not made:
            return
        try:
            with tenancy.as_user(uid), session_scope(factory) as s:
                ids = drop.drop_file(s, drop.my_file(s, made["token"], uploading=False))
            for store_id in ids:
                store.remove(store_id)
        except Exception:       # noqa: BLE001 – the app discards what was never finished after a day
            pass

    buf, index, seen = bytearray(), 0, 0
    try:
        async for part in request.stream():
            buf += part
            seen += len(part)
            if seen > size:
                raise drop.DropError("Das Stück hat nicht die erwartete Größe.")
            while len(buf) >= dropstore.CHUNK:
                if not made:
                    await run_in_threadpool(start, bytes(buf[:4096]))
                await run_in_threadpool(piece, index, bytes(buf[:dropstore.CHUNK]))
                del buf[:dropstore.CHUNK]
                index += 1
        if seen != size:
            raise drop.DropError("Die Datei ist noch nicht vollständig angekommen.")
        if not made:
            await run_in_threadpool(start, bytes(buf[:4096]))
        if buf:
            await run_in_threadpool(piece, index, bytes(buf))
        await run_in_threadpool(finish)
    except drop.DropError as exc:
        await run_in_threadpool(discard)
        return _fail(request, uid, exc)
    except ClientDisconnect:
        await run_in_threadpool(discard)
        return JSONResponse({"ok": False}, status_code=400)
    return {"ok": True, "t": t, "name": made["name"], "size": size}


# ---------------------------------------------------------------------- send
@router.post(PREFIX + "/send")
async def send(request: Request, t: str = ""):
    uid = await _user(request)
    if isinstance(uid, JSONResponse):
        return uid
    config = request.app.state.config

    def work():
        with tenancy.as_user(uid), session_scope(request.app.state.factory) as s:
            lang = getattr(effective_ui(s, config), "language", "de")
            row = drop.building(s, t)
            mine = drop.send(s, config, row)
            summary = mine.summary or {}
            names = ", ".join(p.get("name", "") for p in summary.get("to", []))
            n = len(summary.get("files", []))
            text = translate("Eine Datei an {names} gesendet.", lang, names=names) if n == 1 \
                else translate("{n} Dateien an {names} gesendet.", lang, n=n, names=names)
            return {"ok": True, "files": n, "to": names, "until": mine.expires_at.isoformat(timespec="minutes"),
                    "text": text}

    try:
        return await run_in_threadpool(work)
    except drop.DropError as exc:
        return _fail(request, uid, exc)
