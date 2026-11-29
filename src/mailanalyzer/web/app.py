"""Web UI (FastAPI + server-rendered Jinja templates)."""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import secrets
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import __version__, search
from ..analysis import PIPELINE_VERSION, AnalysisRunner, latest_results
from ..config import AppConfig, get_config
from ..db import init_db, make_engine, make_session_factory, session_scope
from ..models import Account, BackupState, Event, Folder, Location, Message, SyncRun, utcnow
from ..parsing import (body_text, decode_header_value, extract_body, mime_parts, mime_tree,
                       raw_headers, summarize)
from ..storage import RawStore
from .sanitize import frame_csp, render_frame, render_plain, sanitize_html

HERE = Path(__file__).parent
auth_log = logging.getLogger("mailanalyzer.auth")

# Headers worth highlighting in the analysis view (lower-case).
KEY_HEADERS = [
    "from", "sender", "reply-to", "return-path", "to", "cc", "date", "message-id",
    "authentication-results", "arc-authentication-results", "received-spf",
    "dkim-signature", "list-unsubscribe", "list-unsubscribe-post", "x-originating-ip",
]
AUTH_HEADERS = {
    "authentication-results", "arc-authentication-results", "arc-seal",
    "arc-message-signature", "dkim-signature", "received-spf", "x-google-dkim-signature",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    config: AppConfig = getattr(app.state, "config", None) or get_config()
    engine = make_engine()
    init_db(engine)
    app.state.config = config
    app.state.factory = make_session_factory(engine)
    app.state.store = RawStore(config.raw_dir)
    app.state.runner = AnalysisRunner(config, app.state.factory, app.state.store)
    app.state.dialect = engine.dialect.name
    yield
    engine.dispose()


app = FastAPI(title="mail-analyzer", lifespan=lifespan, docs_url=None, redoc_url=None,
              openapi_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")

APP_CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "frame-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'self'"
)


# Reachable without login: health check and the icons (so the tab shows the
# icon even while the browser's login prompt is open). Nothing sensitive.
PUBLIC_PATHS = {"/healthz", "/favicon.ico", "/static/favicon.svg", "/static/favicon-32.png",
                "/static/apple-touch-icon.png", "/static/icon-192.png"}
LOGIN_MAX_FAILURES = 10
LOGIN_WINDOW = 15 * 60  # seconds
LOGIN_FAIL_DELAY = 1.0  # slows down guessing
_failures: dict[str, list[float]] = {}
_failures_lock = threading.Lock()


def client_ip(request: Request) -> str:
    """The address the reverse proxy saw. Proxies append the real client to
    X-Forwarded-For, so the right-most entry cannot be forged by the client."""
    xff = request.headers.get("x-forwarded-for", "")
    if xff.strip():
        return xff.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def _blocked(ip: str, now: float) -> bool:
    with _failures_lock:
        recent = [t for t in _failures.get(ip, []) if now - t < LOGIN_WINDOW]
        _failures[ip] = recent
        return len(recent) >= LOGIN_MAX_FAILURES


def _record_failure(ip: str, now: float) -> None:
    with _failures_lock:
        _failures.setdefault(ip, []).append(now)
        if len(_failures) > 10_000:  # bound memory under a distributed attack
            for k in list(_failures)[:5_000]:
                _failures.pop(k, None)


@app.middleware("http")
async def security(request: Request, call_next):
    user = os.environ.get("MA_AUTH_USER", "admin")
    password = os.environ.get("MA_AUTH_PASSWORD")
    if password and request.url.path not in PUBLIC_PATHS:
        ip = client_ip(request)
        now = time.monotonic()
        if _blocked(ip, now):
            return Response("Zu viele fehlgeschlagene Anmeldungen – bitte später erneut versuchen.",
                            status_code=429, headers={"Retry-After": str(LOGIN_WINDOW)})
        ok = False
        u = ""
        header = request.headers.get("authorization", "")
        if header.lower().startswith("basic "):
            try:
                u, _, p = base64.b64decode(header[6:]).decode("utf-8").partition(":")
                ok = (secrets.compare_digest(u.encode(), user.encode())
                      & secrets.compare_digest(p.encode(), password.encode()))
            except Exception:
                ok = False
            if not ok and secrets.compare_digest(u.encode(), user.encode()):
                # Only wrong passwords for the *real* user name count. Behind
                # Docker Desktop all clients share one IP; counting scanners
                # that try admin/root would lock the owner out.
                _record_failure(ip, now)
            if not ok:
                auth_log.warning("failed login from %s (user %r)", ip, u[:40])
                await asyncio.sleep(LOGIN_FAIL_DELAY)
        if not ok:
            return Response("Authentication required", status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="mail-analyzer"'})
        with _failures_lock:
            _failures.pop(ip, None)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        # CSRF protection: browsers send Origin on POST; it must be this host.
        origin = request.headers.get("origin") or request.headers.get("referer") or ""
        host = request.headers.get("host", "")
        if not origin or origin.split("://", 1)[-1].split("/", 1)[0] != host:
            return Response("Cross-origin request blocked", status_code=403)
    response = await call_next(request)
    response.headers.setdefault("Content-Security-Policy", APP_CSP)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Cache-Control", "no-store")
    return response


# ------------------------------------------------------------------ helpers
def _session(request: Request) -> Session:
    return request.app.state.factory()


def fmt_dt(dt: datetime | None, short: bool = False) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:  # SQLite drops the zone; values are stored as UTC
        dt = dt.replace(tzinfo=timezone.utc)
    local = dt.astimezone()
    if short:
        now = datetime.now().astimezone()
        if local.date() == now.date():
            return local.strftime("%H:%M")
        if local.year == now.year:
            return local.strftime("%d.%m.")
        return local.strftime("%d.%m.%y")
    return local.strftime("%d.%m.%Y %H:%M:%S %Z")


def fmt_size(n: int | None) -> str:
    n = n or 0
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


EVENT_LABELS = {
    "discovered": "Entdeckt",
    "added_to_folder": "In Ordner aufgetaucht",
    "moved": "Verschoben",
    "removed_from_folder": "Aus Ordner entfernt",
    "deleted_on_server": "Auf Server gelöscht",
    "restored": "Wiederhergestellt",
    "uploaded": "Hochgeladen",
    "folder_reset": "Ordner neu indiziert",
}

templates.env.filters["dt"] = fmt_dt
templates.env.filters["size"] = fmt_size
templates.env.globals["event_label"] = lambda t: EVENT_LABELS.get(t, t)
templates.env.globals["version"] = __version__


def _sidebar(s: Session, config: AppConfig) -> list[dict]:
    counts = dict(
        s.execute(
            select(Location.folder_id, func.count())
            .where(Location.removed_at.is_(None))
            .group_by(Location.folder_id)
        ).all()
    )
    unseen = dict(
        s.execute(
            select(Location.folder_id, func.count())
            .where(Location.removed_at.is_(None), ~Location.flags.contains("\\Seen"))
            .group_by(Location.folder_id)
        ).all()
    )
    order = {a.id: i for i, a in enumerate(config.accounts)}
    out = []
    for acc in sorted(s.scalars(select(Account)), key=lambda a: order.get(a.id, 999)):
        folders = list(s.scalars(
            select(Folder).where(Folder.account_id == acc.id, Folder.removed_at.is_(None))
        ))
        folders.sort(key=lambda f: (f.special_use != "INBOX", f.name.lower()))
        items = []
        for f in folders:
            depth = f.name.count(f.delimiter) if f.delimiter else 0
            label = f.name.split(f.delimiter)[-1] if f.delimiter else f.name
            items.append({"folder": f, "depth": depth, "label": label,
                          "count": counts.get(f.id, 0), "unseen": unseen.get(f.id, 0)})
        out.append({"account": acc, "folders": items})
    return out


def _url(**params) -> str:
    return "/mail?" + urlencode({k: v for k, v in params.items() if v not in (None, "", 0)})


def _message_list(s: Session, view: str, folder: Folder | None, q: str, page: int, size: int,
                  dialect: str = "postgresql"):
    loc_date = func.coalesce(Location.internaldate, Message.date)
    if folder is not None or view == "inbox":
        stmt = (select(Message, Location)
                .join(Location, Location.message_id == Message.id)
                .where(Location.removed_at.is_(None)))
        if folder is not None:
            stmt = stmt.where(Location.folder_id == folder.id)
        else:
            stmt = stmt.join(Folder, Location.folder_id == Folder.id).where(
                Folder.special_use == "INBOX", Folder.removed_at.is_(None))
        stmt = stmt.order_by(loc_date.desc().nulls_last(), Message.id.desc())
    elif view == "deleted":
        stmt = (select(Message).where(Message.deleted_on_server_at.is_not(None))
                .order_by(Message.deleted_on_server_at.desc(), Message.id.desc()))
    elif view == "uploads":
        stmt = (select(Message).where(Message.source == "upload")
                .order_by(Message.first_seen_at.desc(), Message.id.desc()))
    else:  # all
        stmt = select(Message).order_by(Message.date.desc().nulls_last(), Message.id.desc())
    pq = None
    if q:
        stmt, pq = search.apply(stmt, q, dialect)
    rows = s.execute(stmt.offset(page * size).limit(size + 1)).all()
    return ([(r[0], r[1] if len(r) > 1 else None) for r in rows[:size]], len(rows) > size,
            pq.errors if pq else [])


def _message_or_404(s: Session, message_id: int) -> Message:
    msg = s.get(Message, message_id)
    if msg is None:
        raise HTTPException(404, "message not found")
    return msg


def _pane_context(request: Request, s: Session, msg: Message, tab: str) -> dict:
    raw = request.app.state.store.get(msg.sha256)
    ctx: dict = {"msg": msg, "tab": tab}
    headers = raw_headers(raw)
    by_name: dict[str, list[str]] = {}
    for name, value in headers:
        by_name.setdefault(name.lower(), []).append(value)
    ctx["key_headers"] = [
        (name, [decode_header_value(v) for v in by_name[name]]) for name in KEY_HEADERS if name in by_name
    ]
    ctx["received_count"] = len(by_name.get("received", []))
    ctx["dkim_count"] = len(by_name.get("dkim-signature", []))
    if tab == "message":
        body = extract_body(raw)
        remote = 0
        if body.html:
            _, remote = sanitize_html(body.html, body.inline_images)
        ctx["remote_count"] = remote
        ctx["attachments"] = body.attachments
        ctx["block_remote"] = request.app.state.config.ui.block_remote_content
    elif tab == "headers":
        rows = []
        for i, (name, value) in enumerate(headers, 1):
            decoded = decode_header_value(value)
            rows.append({"n": i, "name": name, "value": value,
                         "decoded": decoded if decoded != value else None,
                         "auth": name.lower() in AUTH_HEADERS})
        ctx["header_rows"] = rows
    elif tab == "mime":
        ctx["tree"] = mime_tree(raw)
    elif tab == "raw":
        limit = 2_000_000
        ctx["raw_text"] = raw[:limit].decode("utf-8", errors="replace")
        ctx["raw_truncated"] = len(raw) > limit
    elif tab in ("auth", "route"):
        results = latest_results(s, msg.id)
        ctx["results"] = {k: v for k, v in results.items()}
        ctx["pending"] = msg.analysis_version < PIPELINE_VERSION
        ctx["trust_boundary"] = request.app.state.runner.trust_for(s, msg)
    elif tab == "history":
        ctx["events"] = list(s.scalars(select(Event).where(Event.message_id == msg.id)
                                       .order_by(Event.created_at, Event.id)))
        ctx["locations"] = list(s.scalars(select(Location).where(Location.message_id == msg.id)
                                          .order_by(Location.first_seen_at)))
    return ctx


TABS = [("message", "Nachricht"), ("auth", "Authentifizierung"), ("route", "Route"),
        ("headers", "Header"), ("mime", "Struktur"), ("raw", "Rohdaten"), ("history", "Verlauf")]
templates.env.globals["tabs"] = TABS


# ------------------------------------------------------------------- routes
@app.get("/healthz", response_class=PlainTextResponse)
def healthz() -> str:
    return "ok"


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    # Browsers ask for /favicon.ico on their own; PNG content is accepted everywhere.
    return Response((HERE / "static" / "favicon-32.png").read_bytes(), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=604800"})


@app.get("/")
def index() -> RedirectResponse:
    return RedirectResponse("/mail?view=inbox")


@app.get("/mail", response_class=HTMLResponse)
def mail(
    request: Request,
    view: str = "inbox",
    folder: int | None = None,
    q: str = "",
    page: int = Query(0, ge=0),
    msg: int | None = None,
    tab: str = "message",
):
    config: AppConfig = request.app.state.config
    with _session(request) as s:
        current_folder = s.get(Folder, folder) if folder else None
        if folder and current_folder is None:
            raise HTTPException(404, "folder not found")
        messages, has_more, search_errors = _message_list(
            s, view, current_folder, q.strip(), page, config.ui.page_size, request.app.state.dialect)
        selected = s.get(Message, msg) if msg else None
        pane = _pane_context(request, s, selected, tab) if selected else None
        if current_folder:
            title = f"{current_folder.account.name} · {current_folder.name}"
        else:
            title = {"inbox": "Alle Posteingänge", "deleted": "Auf Server gelöscht",
                     "all": "Alle Nachrichten", "uploads": "Hochgeladen"}.get(view, view)
        base = {"view": None if current_folder else view, "folder": folder, "q": q}
        return templates.TemplateResponse(request, "mail.html", {
            "ui": config.ui,
            "sidebar": _sidebar(s, config),
            "messages": messages,
            "has_more": has_more,
            "page": page,
            "title": title,
            "view": view,
            "current_folder": current_folder,
            "q": q,
            "base": base,
            "url": _url,
            "pane": pane,
            "selected_id": selected.id if selected else None,
            "deleted_count": s.scalar(select(func.count()).where(
                Message.deleted_on_server_at.is_not(None))),
            "upload_count": s.scalar(select(func.count()).where(Message.source == "upload")),
            "upload_enabled": config.upload.enabled,
            "search_errors": search_errors,
            "search_help": search.HELP,
        })


@app.get("/messages/{message_id}/pane", response_class=HTMLResponse)
def message_pane(request: Request, message_id: int, tab: str = "message"):
    if tab not in dict(TABS):
        tab = "message"
    with _session(request) as s:
        msg = _message_or_404(s, message_id)
        return templates.TemplateResponse(request, "_pane.html",
                                          {"p": _pane_context(request, s, msg, tab)})


@app.get("/messages/{message_id}/body", response_class=HTMLResponse)
def message_body(request: Request, message_id: int, remote: int = 0):
    with _session(request) as s:
        msg = _message_or_404(s, message_id)
        raw = request.app.state.store.get(msg.sha256)
    body = extract_body(raw)
    if body.html:
        clean, _ = sanitize_html(body.html, body.inline_images)
        page = render_frame(clean)
    else:
        page = render_plain(body.text or "")
    return HTMLResponse(page, headers={"Content-Security-Policy": frame_csp(bool(remote))})


@app.get("/messages/{message_id}/raw")
def message_raw(request: Request, message_id: int, download: int = 0):
    with _session(request) as s:
        msg = _message_or_404(s, message_id)
        raw = request.app.state.store.get(msg.sha256)
    if download:
        return Response(raw, media_type="message/rfc822", headers={
            "Content-Disposition": f'attachment; filename="{msg.sha256[:16]}.eml"'})
    return Response(raw, media_type="text/plain; charset=utf-8")


@app.get("/messages/{message_id}/parts/{path}")
def message_part(request: Request, message_id: int, path: str):
    with _session(request) as s:
        msg = _message_or_404(s, message_id)
        raw = request.app.state.store.get(msg.sha256)
    part = next((p for p in mime_parts(raw) if p.path == path), None)
    if part is None:
        raise HTTPException(404, "part not found")
    name = (part.filename or f"part-{path}.bin").replace('"', "").replace("\n", " ")
    # Always a download, never rendered inline by the browser.
    return Response(part.payload(), media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/status", response_class=HTMLResponse)
def status(request: Request):
    config: AppConfig = request.app.state.config
    with _session(request) as s:
        accounts = []
        for a in config.accounts:
            acc = s.get(Account, a.id)
            folders = s.scalar(select(func.count()).select_from(Folder).where(
                Folder.account_id == a.id, Folder.removed_at.is_(None))) or 0
            msgs = s.scalar(select(func.count(func.distinct(Location.message_id)))
                            .join(Folder, Location.folder_id == Folder.id)
                            .where(Folder.account_id == a.id, Location.removed_at.is_(None))) or 0
            accounts.append({"cfg": a, "db": acc, "folders": folders, "messages": msgs})
        runs = list(s.scalars(select(SyncRun).order_by(SyncRun.id.desc()).limit(30)))
        return templates.TemplateResponse(request, "status.html", {
            "ui": config.ui, "accounts": accounts, "runs": runs,
            "total_messages": s.scalar(select(func.count()).select_from(Message)),
            "analysis_pending": s.scalar(select(func.count()).select_from(Message).where(
                Message.analysis_version < PIPELINE_VERSION)),
            "analysis_enabled": config.analysis.enabled,
            "backup_enabled": config.backup.enabled,
            "backups": list(s.scalars(select(BackupState).order_by(BackupState.account_id,
                                                                    BackupState.period))),
            "auth_enabled": bool(os.environ.get("MA_AUTH_PASSWORD")),
        })


# ------------------------------------------------------------ upload/analyze
def _store_upload(request: Request, raw: bytes, filename: str | None) -> int:
    store: RawStore = request.app.state.store
    sha = store.put(raw)
    now = utcnow()
    with session_scope(request.app.state.factory) as s:
        msg = s.scalar(select(Message).where(Message.sha256 == sha))
        if msg is None:
            sm = summarize(raw)
            msg = Message(sha256=sha, size=len(raw), source="upload",
                          upload_name=(filename or "")[:500] or None,
                          message_id=sm.message_id or None, subject=sm.subject or None,
                          from_name=sm.from_name or None, from_addr=sm.from_addr or None,
                          to_addrs=sm.to_addrs or None, date=sm.date,
                          has_attachments=sm.has_attachments, snippet=sm.snippet or None,
                          body_text=body_text(raw), first_seen_at=now)
            s.add(msg)
            s.flush()
        s.add(Event(message_id=msg.id, type="uploaded", details={"filename": filename},
                    created_at=now))
        return msg.id


@app.post("/upload")
async def upload(request: Request, files: list[UploadFile] = File(...)):
    config: AppConfig = request.app.state.config
    if not config.upload.enabled:
        raise HTTPException(404, "upload disabled")
    limit = config.upload.max_size_mb * 1024 * 1024
    ids = []
    for f in files:
        raw = await f.read(limit + 1)
        if len(raw) > limit:
            raise HTTPException(413, f"{f.filename}: größer als {config.upload.max_size_mb} MB")
        if not raw.strip():
            continue
        mid = await run_in_threadpool(_store_upload, request, raw, f.filename)
        await run_in_threadpool(request.app.state.runner.analyze_message, mid)
        ids.append(mid)
    if not ids:
        return RedirectResponse("/mail?view=uploads", status_code=303)
    return RedirectResponse(f"/mail?view=uploads&msg={ids[-1]}&tab=auth", status_code=303)


@app.post("/messages/{message_id}/analyze")
async def analyze(request: Request, message_id: int):
    with _session(request) as s:
        _message_or_404(s, message_id)
    await run_in_threadpool(request.app.state.runner.analyze_message, message_id)
    return RedirectResponse(f"/messages/{message_id}/pane?tab=auth", status_code=303)
