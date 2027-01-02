"""Web UI (FastAPI + server-rendered Jinja templates)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import ipaddress
import os
import html
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode

from fastapi import Body, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import (HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse,
                               Response)
from starlette.concurrency import run_in_threadpool
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context
from markupsafe import Markup, escape
from sqlalchemy import String, and_, case, cast, delete, exists, func, literal, or_, select, true
from sqlalchemy.orm import Session, aliased

from .. import __version__, appconfig, avatars, health, importing, search, secretbox, tenancy
from . import proxy
from .. import backup as backup_mod
from .. import drop as drop_mod
from .. import transfer
from .. import help as helpdocs
from .. import auth as auth_mod
from ..actions import ActionError, ActionService, ImapPool
from ..analysis import PIPELINE_VERSION, AnalysisRunner, latest_results
from ..colors import PALETTE, TAG_AUTO, account_colors, norm_color
from ..bimilogo import logos_for
from ..contactphoto import faces_for
from . import cryptoweb, e2eview, searchweb
from .. import tags as tagging
from ..contacts import contact_addresses, trusted
from ..config import ALL_TABS, APP_NAME, SIDEBAR_ITEMS, AppConfig, get_config
from ..folderroles import folder_roles, sort_key as folder_sort_key
from ..appconfig import Live
from ..db import init_db, make_engine, make_session_factory, session_scope
from ..models import AppUser, add_message, grant, state_of
from ..outbox import not_unsent
from ..models import (Account, Action, BackupState, Contact, ContactAddress, ContactDomain, ContactTag, Event, Folder, Location, Message, MessageTag, MessageUserState, Outgoing, SavedSearch,
                      Setting, SyncRun, Tag, utcnow)
from ..worker_control import RETRY_PREFIX
from ..backup import REQUEST_KEY as BACKUP_REQUEST, STATUS_KEY as BACKUP_STATUS, VERIFY_KEY as BACKUP_VERIFY
from .. import fullbackup as fullbackup_mod
from .. import backupstate
from ..settings import (compose_limits, effective_ui, reset_compose_limits, reset_ui,
                        reset_upload_retention, save_compose_limits, save_ui, save_upload_retention,
                        upload_retention)
from ..parsing import (body_text, decode_header_value, extract_body, mime_parts, mime_tree,
                       parsed_header_text, raw_headers, summarize)
from ..storage import RawStore
from ..verdict import known_orgs as verdict_known_orgs, level_for_list, lookalike_ids, verdict as verdict_of, \
    _plain as verdict_plain
from ..threads import key_from_raw
from ..restore import RESTORE_ERRORS
from ..trash import TRASH_ERRORS
from .assets import STATIC, Assets, static_url
from .sanitize import content_disposition, frame_csp, render_frame, render_plain, sanitize_html
from ..i18n import t as translate

HERE = Path(__file__).parent
auth_log = logging.getLogger("mailanalyzer.auth")


class HideTokens(logging.Filter):
    """The invitation link is a right to set up an account until it is used, the token of a
    sign-in through Home Assistant until it is used or expires, the key in the address of a
    calendar subscription for as long as the subscription lives: keep them out of the access
    log (docker logs, log collectors)."""
    _WELCOME = re.compile(r"(/(?:welcome|cal)/)[^/?\s\"]+")
    _TOKEN = re.compile(r"([?&]token=)[^&\s\"]+")

    def _hide(self, text: str) -> str:
        return self._TOKEN.sub(r"\1***", self._WELCOME.sub(r"\1***", text))

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(self._hide(a) if isinstance(a, str) else a for a in record.args)
        elif isinstance(record.msg, str):
            record.msg = self._hide(record.msg)
        return True


logging.getLogger("uvicorn.access").addFilter(HideTokens())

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


def _statement_seconds() -> int:
    try:
        return max(0, int(os.environ.get("MA_STATEMENT_SECONDS", "60")))
    except ValueError:
        return 60


# PostgreSQL ends a statement of the web process after this time (0 = never): a search or a
# list that runs for minutes keeps a connection and a processor from everybody else (C8-01).
STATEMENT_SECONDS = _statement_seconds()


@asynccontextmanager
async def lifespan(app: FastAPI):
    file_config: AppConfig = getattr(app.state, "config", None) or get_config()
    # only the file part – app accounts are added by Live (tests reuse app.state)
    file_config = file_config.model_copy(update={"all_accounts": [a for a in file_config.all_accounts
                                                              if a.source == "file"]})
    engine = make_engine(statement_seconds=STATEMENT_SECONDS)
    init_db(engine)
    app.state.factory = make_session_factory(engine)
    app.state.live = Live(file_config, app.state.factory)
    config = app.state.config = app.state.live.get()
    app.state.store = RawStore(config.raw_dir)
    app.state.runner = AnalysisRunner(config, app.state.factory, app.state.store)
    app.state.dialect = engine.dialect.name
    if not hasattr(app.state, "actions"):  # tests may inject a service with a fake IMAP
        from ..worker import connect
        app.state.actions = ActionService(config, app.state.factory, ImapPool(connect), app.state.store)
    setupweb.init(app)
    yield
    engine.dispose()


app = FastAPI(title="mail-analyzer", lifespan=lifespan, docs_url=None, redoc_url=None,
              openapi_url=None)
app.mount("/static", Assets(directory=STATIC), name="static")
templates = Jinja2Templates(directory=HERE / "templates")


# What a failed request answers with. A browser that asked for a page gets a page of the
# app, with the menu and a way back; a script gets JSON as before. Texts are German
# sources and translated for the user (F8-06, E8-12).
ERROR_TITLES = {400: "Ungültige Eingabe", 403: "Das ist hier nicht erlaubt", 404: "Nicht gefunden",
                405: "So lässt sich diese Adresse nicht aufrufen", 409: "Das geht gerade nicht",
                413: "Anfrage zu groß", 415: "Dieses Format kann die App nicht anzeigen", 422: "Ungültige Eingabe"}
# details written in English in the code, and those of the framework
ERROR_DETAILS = {
    "Not Found": "Nicht gefunden", "not found": "Nicht gefunden", "Method Not Allowed": ERROR_TITLES[405],
    "message not found": "Mail nicht gefunden", "folder not found": "Ordner nicht gefunden",
    "part not found": "Diesen Teil der Mail gibt es nicht", "unknown account": "Postfach nicht gefunden",
    "upload disabled": "Das Hochladen ist abgeschaltet", "backup disabled": "Das Backup ist abgeschaltet",
    "unknown job": "Nicht gefunden", "unknown action": "Nicht gefunden", "unknown request": "Ungültige Eingabe",
    "unknown mode": "Ungültige Eingabe", "unknown level": "Ungültige Eingabe",
    "unknown sidebar entry": "Ungültige Eingabe",
}
_NO_PAGE = ("/api", "/dav", "/mcp", "/.well-known", "/static")


def _wants_page(request: Request) -> bool:
    accept = request.headers.get("accept", "")
    return ("text/html" in accept and "application/json" not in accept
            and not request.url.path.startswith(_NO_PAGE))


def _bare_page(text: str, lang: str, status: int, headers: dict | None = None) -> Response:
    """Without the menu: nobody is signed in, or the database is the problem."""
    page = (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{html.escape(text)}</title>'
            f'<link rel="stylesheet" href="{static_url("app.css")}"></head>'
            f'<body><main class="page"><p class="notice bad">{html.escape(text)}</p>'
            f'<p><a href="/">{html.escape(translate("Zur Startseite", lang))}</a></p></main></body></html>')
    return HTMLResponse(page, status_code=status, headers=headers)


def _error_page(request: Request, status: int, text: str, headers: dict | None = None,
                bare: bool = False) -> Response:
    """``text``: German source. The page of the app if somebody is signed in."""
    from . import authweb
    if not bare:
        try:
            if authweb.current_user(request) is not None or request.state.auth_mode != "session":
                with request.app.state.factory() as s:
                    ui = effective_ui(s, request.app.state.config)
                return templates.TemplateResponse(request, "error.html", {"ui": ui, "text": text, "status": status},
                                                  status_code=status, headers=headers)
        except Exception:       # noqa: BLE001 – an answer matters more than its frame
            logging.getLogger("mailanalyzer.web").info("error page without frame on %s", request.url.path)
    lang = request_language(request) if not bare else browser_language(request)
    return _bare_page(translate(text, lang), lang, status, headers)


def _error_json(request: Request, status: int, text: str, key: str = "error", headers: dict | None = None,
                **more) -> Response:
    return JSONResponse({**more, key: translate(text, request_language(request))}, status_code=status,
                        headers=headers)


async def _http_error(request: Request, exc: Exception) -> Response:
    """404, 405 and the refusals of the pages (HTTPException)."""
    from fastapi.exception_handlers import http_exception_handler
    status, detail = exc.status_code, exc.detail
    if status < 400 or status == 401 or not isinstance(detail, str):
        return await http_exception_handler(request, exc)
    text = ERROR_DETAILS.get(detail, detail) or ERROR_TITLES.get(status, "Ungültige Eingabe")
    if _wants_page(request):
        return _error_page(request, status, text, headers=exc.headers)
    if detail in ("Not Found", "Method Not Allowed"):
        # the framework's own answer stays word for word: routes that are switched off answer
        # with the same bytes, so that nobody can tell them from an address that does not exist
        return await http_exception_handler(request, exc)
    return _error_json(request, status, text, key="detail", headers=exc.headers)


async def _invalid_request(request: Request, exc: Exception) -> Response:
    """A parameter of the wrong kind (422): a page for a browser, the details for a script."""
    from fastapi.exception_handlers import request_validation_exception_handler
    if _wants_page(request):
        return _error_page(request, 422, ERROR_TITLES[422])
    return await request_validation_exception_handler(request, exc)


def _bad_input(request: Request, exc: Exception) -> Response:
    """Input the database or the parser cannot take – an id beyond 64 bits, a NUL
    character, JSON nested a thousand levels deep: 400 instead of a server error."""
    logging.getLogger("mailanalyzer.web").info("bad input on %s: %s", request.url.path, type(exc).__name__)
    if "application/json" in request.headers.get("accept", "") or request.url.path.startswith("/api"):
        return JSONResponse({"error": "Ungültige Eingabe"}, status_code=400)
    if _wants_page(request):
        return _error_page(request, 400, "Ungültige Eingabe")
    return Response("Ungültige Eingabe", status_code=400, media_type="text/plain; charset=utf-8")


def _statement_error(request: Request, exc: Exception) -> Response:
    from sqlalchemy.exc import DataError
    orig = getattr(exc, "orig", None)
    if isinstance(exc, DataError) or isinstance(orig, (OverflowError, ValueError)):
        return _bad_input(request, exc)
    raise exc


def _raw_missing(request: Request, exc: Exception) -> Response:
    """A message whose original file is gone: 404 with a notice, not 500 (SR4 E4-06)."""
    logging.getLogger("mailanalyzer.web").warning("original missing on %s: %s", request.url.path, exc)
    text = "Die Originaldaten dieser Mail fehlen im Datenordner."
    if "application/json" in request.headers.get("accept", ""):
        return _error_json(request, 404, text)
    # a page in the user's language, not bare German text (SR5 E5-05)
    return _error_page(request, 404, text)


def _shared_read_only(request: Request, exc: Exception) -> Response:
    """Some code tried to change a contact another user shares for reading only. The model
    layer refused; nothing was written. The pages do not offer this."""
    text = "Diesen Kontakt teilt jemand mit dir nur zum Lesen. Ändern kann ihn, wem er gehört."
    if _wants_page(request):
        return _error_page(request, 409, text)
    lang = request_language(request)
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse({"ok": False, "error": translate(text, lang)}, status_code=409)
    return Response(translate(text, lang), status_code=409, media_type="text/plain; charset=utf-8")


def _busy(request: Request, exc: Exception) -> Response:
    """No database connection free in time: say so and ask to come back, not a bare 500."""
    logging.getLogger("mailanalyzer.web").warning("no database connection free on %s", request.url.path)
    text = "Gerade ist viel los – bitte gleich noch einmal versuchen."
    lang = request_language(request)
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse({"error": translate(text, lang)}, status_code=503, headers={"Retry-After": "5"})
    if _wants_page(request):
        return _bare_page(translate(text, lang), lang, 503, {"Retry-After": "5"})
    return Response(translate(text, lang), status_code=503, media_type="text/plain; charset=utf-8",
                    headers={"Retry-After": "5"})


def _too_long(request: Request, exc: Exception) -> Response:
    """PostgreSQL ended a statement after STATEMENT_SECONDS: an answer, not a bare 500."""
    if getattr(getattr(exc, "orig", None), "sqlstate", None) != "57014":      # query_canceled
        raise exc
    logging.getLogger("mailanalyzer.web").warning("statement ended after %s s on %s", STATEMENT_SECONDS,
                                                  request.url.path)
    text = "Das hat zu lange gedauert und wurde abgebrochen."
    if "application/json" in request.headers.get("accept", ""):
        return _error_json(request, 503, text)
    if _wants_page(request):
        return _error_page(request, 503, text)
    return Response(translate(text, request_language(request)), status_code=503,
                    media_type="text/plain; charset=utf-8")


def _server_error(request: Request, exc: Exception) -> Response:
    """An error nobody expected. This answer passes no middleware, so it carries the
    security headers itself (A8-05); the traceback is logged by the server."""
    from sqlalchemy.exc import TimeoutError as PoolTimeout
    if isinstance(exc, PoolTimeout):        # raised in a middleware, outside the handlers below
        return _with_security_headers(_busy(request, exc))
    return _with_security_headers(Response("Internal Server Error", status_code=500,
                                           media_type="text/plain; charset=utf-8"))


def _register_input_errors(application: FastAPI) -> None:
    from sqlalchemy.exc import StatementError
    from sqlalchemy.exc import TimeoutError as PoolTimeout
    from sqlalchemy.exc import OperationalError
    application.add_exception_handler(PoolTimeout, _busy)
    application.add_exception_handler(OperationalError, _too_long)
    application.add_exception_handler(Exception, _server_error)
    application.add_exception_handler(FileNotFoundError, _raw_missing)
    for cls in (RecursionError, OverflowError):
        application.add_exception_handler(cls, _bad_input)
    application.add_exception_handler(StatementError, _statement_error)
    from ..models import SharedReadOnly
    application.add_exception_handler(SharedReadOnly, _shared_read_only)
    from fastapi.exceptions import RequestValidationError
    from starlette.exceptions import HTTPException as AnyHTTPException
    application.add_exception_handler(AnyHTTPException, _http_error)
    application.add_exception_handler(RequestValidationError, _invalid_request)


_register_input_errors(app)

# /go is shown inside the sandboxed message frame: no scripts, no remote content
GO_CSP = ("default-src 'none'; style-src 'self'; img-src 'self'; form-action 'none'; base-uri 'none'; "
          "frame-ancestors 'self'")
APP_CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "frame-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'self'"
)


# Reachable without login: health check and the icons (so the tab shows the
# icon even while the browser's login prompt is open). Nothing sensitive.
PUBLIC_PATHS = {"/healthz", "/favicon.ico", "/static/favicon.svg", "/static/favicon-32.png",
                "/static/apple-touch-icon.png", "/static/icon-192.png", "/static/icon-512.png",
                "/static/icon-maskable-512.png",
                # the service worker (shows notifications, nothing else) and the app description:
                # browsers fetch them without the session
                "/sw.js", "/manifest.webmanifest",
                # the result of reading a full backup in, for the browser that started it (restoreweb)
                "/setup/restore"}
LOGIN_MAX_FAILURES = 10    # per user name at one address, per user, per access key


def _max_per_ip() -> int:
    """All names together: several users can share one address (router loopback, mobile
    carrier NAT, Docker Desktop). MA_LOGIN_MAX_PER_IP changes it (5–1000)."""
    try:
        return min(1000, max(5, int(os.environ.get("MA_LOGIN_MAX_PER_IP", "50"))))
    except ValueError:
        return 50


LOGIN_MAX_PER_IP = _max_per_ip()
LOGIN_WINDOW = 15 * 60  # seconds
LOCKOUT_MEMORY = 24 * 3600   # a lock-out within a day of the last one lasts twice as long …
LOCKOUT_MAX = 24 * 3600      # … up to a day
LOGIN_FAIL_DELAY = 1.0  # slows down guessing
_failures: dict[str, list[float]] = {}
_lockouts: dict[str, tuple[int, float]] = {}   # key → (lock-outs in a row, start of the last one)
_failures_lock = threading.Lock()


def client_ip(request: Request) -> str:
    """The client's address – from X-Forwarded-For only if a trusted proxy
    sent it (proxy.ProxyHeaders has already put it into ``request.client``)."""
    return request.client.host if request.client else "unknown"


def _net(key: str) -> str:
    """The counter an address counts on: an IPv6 address stands for its /64 network. A
    connection usually has a whole /64 (often more) to itself, so counting every single
    address left a guesser as many tries as addresses (A8-08). Other keys stay as they are."""
    if ":" not in key:
        return key
    try:
        addr = ipaddress.ip_address(key)
    except ValueError:
        return key
    if addr.version != 6 or addr.ipv4_mapped is not None:
        return key
    return str(ipaddress.ip_network((int(addr) >> 64 << 64, 64)))


def _lock_seconds(count: int) -> float:
    return min(LOGIN_WINDOW * 2 ** max(0, count - 1), LOCKOUT_MAX)


def _blocked(ip: str, now: float, limit: int = LOGIN_MAX_FAILURES) -> bool:
    """Too many failures for this key (address, name at an address, user, access key).
    The first lock-out ends when the failures leave the 15-minute window; each further
    one within a day lasts twice as long as the one before (30 min, 1 h, … up to a day)."""
    ip = _net(ip)
    with _failures_lock:
        recent = [t for t in _failures.get(ip, []) if now - t < LOGIN_WINDOW]
        if recent:
            _failures[ip] = recent
        else:
            _failures.pop(ip, None)
        count, since = _lockouts.get(ip, (0, 0.0))
        if count and now - since > _lock_seconds(count) + LOCKOUT_MEMORY:
            _lockouts.pop(ip, None)
            count, since = 0, 0.0
        if count >= 2 and now - since < _lock_seconds(count):
            return True
        if len(recent) >= limit:
            if not count or now - since >= _lock_seconds(count):     # a new lock-out, not the same one
                _lockouts[ip] = (count + 1, now)
            return True
        return False


def ip_user_key(ip: str, username: str) -> str | None:
    """Counter of one user name at one address: ten wrong guesses for any name
    must not lock out every other user behind the same address (SR4 A4-06)."""
    name = username.strip().lower()[:64]
    return f"ipuser:{_net(ip)}|{name}" if name else None


USER_FREE_FAILURES = 3      # wrong passwords per user name before waiting starts
USER_MAX_WAIT = 30          # seconds; doubles per further failure up to this


def user_wait(key: str, now: float) -> float:
    """Seconds until the next password for this user name may be tried. A
    growing wait instead of a lock: whoever knows a user name cannot lock the
    real user out for long."""
    with _failures_lock:
        recent = [t for t in _failures.get(key, []) if now - t < LOGIN_WINDOW]
    extra = len(recent) - USER_FREE_FAILURES
    if extra < 0:
        return 0.0
    return max(0.0, recent[-1] + min(2 ** extra, USER_MAX_WAIT) - now)


FAILURE_KEYS = 10_000       # bound memory under a distributed attack

# A browser that signed in as a user before is "known" for that user name: the
# wait per user name (which anyone who knows the name can start from anywhere)
# does not keep it out (SR5 A5-02). Limits per address and per address + name stay.
KNOWN_COOKIE = "ma_known"
KNOWN_DAYS = 180
KNOWN_MAX = 5


def _user_stamp(app_, name: str, s=None) -> str:
    """What makes a known browser valid besides the name: the user row and the
    time its password was set. A reset, a new password or a user created anew
    under the same name ends it (SR6 A6-01)."""
    from ..models import AuthCredential
    def read(s):
        user = auth_mod.find_user(s, name)
        if user is None:
            return ""
        with tenancy.system():      # the factors of the user who logs in (read only)
            at = s.scalar(select(AuthCredential.created_at).where(
                AuthCredential.owner_id == user.id, AuthCredential.kind == "password").limit(1))
        return f"{user.id}:{at.isoformat() if at else '-'}"
    try:
        if s is not None:           # the caller's open session: no second connection (A8-01)
            return read(s)
        with app_.state.factory() as own:
            return read(own)
    except Exception:
        return ""


def _known_sig(app_, name: str, ts: int, stamp: str | None = None) -> str:
    import hashlib
    import hmac
    stamp = _user_stamp(app_, name) if stamp is None else stamp
    return hmac.new(_error_key(app_), f"known:{name}:{stamp}:{ts}".encode(), hashlib.sha256).hexdigest()[:32]


def _known_entries(request: Request) -> list[tuple[int, str]]:
    out = []
    for part in (request.cookies.get(KNOWN_COOKIE) or "").split("~")[:KNOWN_MAX]:
        ts, _, sig = part.partition(".")
        if ts.isdigit() and len(sig) == 32:
            out.append((int(ts), sig))
    return out


def known_device(request: Request, username: str, s=None) -> bool:
    import hmac
    import time as _t
    name = username.strip().lower()[:64]
    now = int(_t.time())
    entries = [(ts, sig) for ts, sig in _known_entries(request) if now - ts < KNOWN_DAYS * 86400]
    if not name or not entries:
        return False
    stamp = _user_stamp(request.app, name, s)
    return bool(stamp) and any(hmac.compare_digest(sig, _known_sig(request.app, name, ts, stamp))
                               for ts, sig in entries)


def remember_device(request: Request, response, username: str) -> None:
    """Marks this browser as known for ``username`` (after a complete login)."""
    import time as _t
    name = username.strip().lower()[:64]
    if not name:
        return
    now = int(_t.time())
    stamp = _user_stamp(request.app, name)
    if not stamp:
        return
    keep = [(ts, sig) for ts, sig in _known_entries(request)      # other users of this browser
            if now - ts < KNOWN_DAYS * 86400 and sig != _known_sig(request.app, name, ts, stamp)]
    keep = [(now, _known_sig(request.app, name, now, stamp))] + keep
    value = "~".join(f"{ts}.{sig}" for ts, sig in keep[:KNOWN_MAX])
    response.set_cookie(KNOWN_COOKIE, value, max_age=KNOWN_DAYS * 86400, path="/login", httponly=True,
                        samesite="lax", secure=request.url.scheme == "https")


def _record_failure(ip: str, now: float) -> None:
    ip = _net(ip)
    with _failures_lock:
        _failures.setdefault(ip, []).append(now)
        if len(_failures) > FAILURE_KEYS:
            _evict(now)


def _take_back(key: str, at: float) -> None:
    """Drop the failure counted in advance at ``at`` – the factor turned out right."""
    key = _net(key)
    with _failures_lock:
        times = _failures.get(key)
        if times and at in times:
            times.remove(at)
            if not times:
                del _failures[key]


def _evict(now: float) -> None:
    """Make room: expired entries first, then the keys with the fewest recent
    failures – so flooding the table with throw-away names cannot wash out the
    counter of an address or user under attack. Called with the lock held."""
    for k in list(_failures):
        recent = [t for t in _failures[k] if now - t < LOGIN_WINDOW]
        if recent:
            _failures[k] = recent
        else:
            del _failures[k]
    for k, (count, since) in list(_lockouts.items()):
        if now - since > _lock_seconds(count) + LOCKOUT_MEMORY:
            del _lockouts[k]
    if len(_failures) <= FAILURE_KEYS * 9 // 10:
        return
    by_weight = sorted((k for k in _failures if not k.startswith("uid:")),
                       key=lambda k: (len(_failures[k]), _failures[k][-1]))
    for k in by_weight[:len(_failures) - FAILURE_KEYS // 2]:
        del _failures[k]


def forgive(ip: str, *own_keys: str, also: tuple[str, ...] = ()) -> None:
    """After a successful login: drop the user's own counters and take as many
    failures off the address as were this user's. Failures against other
    accounts from the same address stay counted (a successful login of one's
    own must not reset guessing at someone else's). ``also``: further own keys
    that count the same failures again (dropped, not subtracted twice)."""
    now = time.monotonic()
    ip = _net(ip)
    with _failures_lock:
        for k in also:
            _failures.pop(k, None)
            _lockouts.pop(k, None)
        own = 0
        for k in own_keys:
            own += sum(1 for t in _failures.pop(k, []) if now - t < LOGIN_WINDOW)
            _lockouts.pop(k, None)
        mine = _failures.get(ip)
        if mine and own:
            del mine[-own:]
            if not mine:
                del _failures[ip]


def _same_origin(request: Request) -> bool:
    """CSRF protection for state-changing requests.

    Modern browsers send ``Sec-Fetch-Site`` (cannot be set by page scripts).
    With our ``Referrer-Policy: no-referrer`` Chrome sends ``Origin: null`` on
    plain form posts, so the header is checked first; Origin/Referer is the
    fallback for clients without fetch metadata."""
    site = request.headers.get("sec-fetch-site")
    if site:
        return site in ("same-origin", "none")
    origin = request.headers.get("origin") or request.headers.get("referer") or ""
    host = request.headers.get("host", "")
    return bool(origin) and origin != "null" and origin.split("://", 1)[-1].split("/", 1)[0] == host


def apply_config(app_: FastAPI, config: AppConfig) -> None:
    """Switch the running web app to a new effective configuration."""
    app_.state.config = config
    app_.state.runner.config = config
    actions = getattr(app_.state, "actions", None)
    if actions is not None:
        actions.config = config
        actions.pool.forget_all()
    outbox = getattr(app_.state, "outbox", None)
    if outbox is not None:      # undo period, limits, accounts of the next mail (SR4 C-02)
        outbox.config = config


def reload_config(request: Request, force: bool = False) -> None:
    live = getattr(request.app.state, "live", None)
    if live is not None and live.refresh(force=force):
        apply_config(request.app, live.get())


SMALL_BODY = 10 * 1024 * 1024          # forms, JSON, drafts


def body_limit(path: str, config: AppConfig, attach_mb: float | None = None) -> int:
    """Largest request body a path takes – checked before it is read (and spooled to disk).
    ``attach_mb``: the limit for attachments an admin set in the app, where it is known."""
    mb = 1024 * 1024
    if path == "/upload" or path == "/settings/import":
        return 4 * config.upload.max_size_mb * mb + mb          # several files, like an unpacked zip
    if path.startswith("/compose/") and path.endswith("/attachments"):
        return int((attach_mb or config.compose.limits.max_attachment_mb) * mb * 1.4) + mb   # multipart overhead
    if path == "/contacts/import":
        return 26 * mb          # vCards with photos (contactsio.MAX_FILE)
    if path == "/shuttle/in/files":
        from . import dropin
        return dropin.max_body(config) + mb                     # one file, cut and sealed while it arrives
    if path == "/shuttle/share":
        return 1 << 62          # never read: the answer is a redirect (the service worker takes the files)
    if path == "/dav" or path.startswith("/dav/"):
        return mb + 64 * 1024   # one card with its photo (dav.MAX_CARD)
    return SMALL_BODY


class BodyLimit:
    """413 for oversized request bodies – by Content-Length and, for chunked
    requests without it, while the body arrives."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.inner(scope, receive, send)
        limit = body_limit(scope["path"], scope["app"].state.config, getattr(scope["app"].state, "attach_mb", None))
        if scope["path"] == restoreweb.PATH and restoreweb.pending(scope["app"]):
            limit = restoreweb.MAX_UPLOAD + 1024 * 1024       # a full backup, only while the first setup is open
        length = dict(scope["headers"]).get(b"content-length")
        if length is not None and length.isdigit() and int(length) > limit:
            response = Response("Anfrage zu groß", status_code=413)
            return await response(scope, receive, send)
        seen = 0

        async def counted():
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > limit:
                raise HTTPException(413, "Anfrage zu groß")
            return message
        return await self.inner(scope, counted, send)


app.add_middleware(BodyLimit)


UNKNOWN_ERROR = "Aktion nicht möglich"


_FALLBACK_KEY = secrets.token_bytes(32)    # only for this process: nothing to guess (SR6 A6-03)


def _error_key(app_) -> bytes:
    from ..appconfig import key_for
    try:
        return key_for(app_.state.config)
    except Exception:
        return _FALLBACK_KEY


ERROR_TTL = 15 * 60     # a signed error text is shown for this long after the redirect


def _error_sig(app_, text: str, path: str, stamp: int) -> str:
    """Bound to the user, the page the redirect goes to and the time: a signed
    text cannot be passed on to somebody else or kept as a link (SR5 A5-04, E5-03)."""
    import hashlib
    import hmac
    msg = f"error:{tenancy.user_id()}:{path}:{stamp}:{text}"
    return hmac.new(_error_key(app_), msg.encode(), hashlib.sha256).hexdigest()[:20]


class SignedErrors:
    """``?error=`` shows text the app put there itself: the app's own redirects
    get a signature (``es=``); a link from elsewhere with its own text ("send
    your password to …") shows a fixed message instead (SR4 A4-09). Short keys
    (``error=password``) are looked up by the page and stay as they are."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        app_ = scope["app"]
        if scope["method"] in ("GET", "HEAD") and b"error=" in scope.get("query_string", b""):
            scope = {**scope, "query_string": self._checked(app_, scope["query_string"], scope.get("path", ""))}

        async def sending(message):
            if message["type"] == "http.response.start" and 300 <= message["status"] < 400:
                message = {**message, "headers": [(k, self._signed(app_, v) if k.lower() == b"location" else v)
                                                  for k, v in message["headers"]]}
            await send(message)
        return await self.inner(scope, receive, sending)

    @staticmethod
    def _checked(app_, query: bytes, path: str) -> bytes:
        import hmac
        from urllib.parse import parse_qsl, urlencode
        pairs = parse_qsl(query.decode("latin-1"), keep_blank_values=True)
        stamp, _, sig = next((v for k, v in pairs if k == "es"), "").partition(".")
        try:
            ts = int(stamp, 16)
        except ValueError:
            ts = 0
        fresh = 0 <= time.time() - ts <= ERROR_TTL
        out = []
        for k, v in pairs:
            if k == "error" and v and not re.fullmatch(r"[a-z_]{1,20}", v) and \
                    not (fresh and hmac.compare_digest(sig, _error_sig(app_, v, path, ts))):
                v = UNKNOWN_ERROR
            out.append((k, v))
        return urlencode(out).encode("latin-1")

    @staticmethod
    def _signed(app_, location: bytes) -> bytes:
        from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
        try:
            url = urlsplit(location.decode("latin-1"))
        except ValueError:
            return location
        if url.netloc or "error=" not in url.query:
            return location
        pairs = [(k, v) for k, v in parse_qsl(url.query, keep_blank_values=True) if k != "es"]
        error = next((v for k, v in pairs if k == "error"), "")
        if error:
            ts = int(time.time())
            pairs.append(("es", f"{ts:x}." + _error_sig(app_, error, url.path, ts)))
        return urlunsplit(url._replace(query=urlencode(pairs))).encode("latin-1")


app.add_middleware(SignedErrors)
UPLOAD_SLOTS = asyncio.Semaphore(2)    # uploads unpacked at the same time (each can hold 4 × max size in memory)


@app.middleware("http")
async def security(request: Request, call_next):
    from . import authweb, birthdaysweb, davweb, dropin
    path = request.url.path
    if restoreweb.busy(request.app) and path != "/healthz" and not path.startswith("/static/"):
        # a full backup is being read in: the database is locked until it is through
        return _with_security_headers(restoreweb.waiting_page(request))
    if path != "/healthz":
        await run_in_threadpool(reload_config, request)
    if b"%00" in request.scope.get("query_string", b"") or "\x00" in path:
        return _with_security_headers(Response("Ungültige Eingabe", status_code=400))   # NUL: never valid here
    pending = getattr(request.app.state, "setup_pending", False)
    mode = await run_in_threadpool(authweb.current_mode, request)
    # without a login a page from elsewhere could reach the app via DNS rebinding; while the
    # setup is pending setupweb.guard already wants a localhost name or the setup token
    if mode == "none" and not pending and path != "/healthz" and not setupweb.allowed_host(request):
        return _with_security_headers(setupweb.host_refused())
    if pending:
        blocked = await run_in_threadpool(setupweb.guard, request)
        if blocked is not None:
            return _with_security_headers(blocked)
    if davweb.is_dav_path(path) and await run_in_threadpool(davweb.reachable, request, mode):
        # Devices sign in with their own password (davweb). While the address book for devices is
        # not there – switched off, no such user, no HTTPS – the request goes on like any other.
        origin = request.headers.get("origin")
        if origin and origin.split("://", 1)[-1].split("/", 1)[0] != request.headers.get("host", ""):
            return _with_security_headers(Response("Cross-origin request blocked", status_code=403))
        request.state.dav_ok = True      # davweb answers only with this; without it its routes are not there
        return _with_security_headers(await call_next(request))
    if dropin.is_path(path) and await run_in_threadpool(dropin.reachable, request, mode):
        # A shortcut on a device hands files to Shuttle with a device password of its own (dropin).
        # While that is not there – switched off, nobody has such a password, no HTTPS – the
        # request goes on like any other.
        origin = request.headers.get("origin")
        if origin and origin.split("://", 1)[-1].split("/", 1)[0] != request.headers.get("host", ""):
            return _with_security_headers(Response("Cross-origin request blocked", status_code=403))
        request.state.dropin_ok = True
        return _with_security_headers(await call_next(request))
    if birthdaysweb.is_cal_path(path) and request.method in ("GET", "HEAD") \
            and await run_in_threadpool(birthdaysweb.reachable, request, mode):
        # Calendar programs fetch a subscription without signing in: the key is in the address.
        # Read only; while there is nothing to subscribe to, the request goes on like any other.
        request.state.cal_ok = True
        return _with_security_headers(await call_next(request))
    if path == "/mcp":
        # AI clients authenticate with their own access key (mcpweb). Browsers
        # send Origin: a page from elsewhere (or DNS rebinding) is refused.
        origin = request.headers.get("origin")
        if origin and origin.split("://", 1)[-1].split("/", 1)[0] != request.headers.get("host", ""):
            return _with_security_headers(Response("Cross-origin request blocked", status_code=403))
        return _with_security_headers(await call_next(request))
    request.state.auth_mode = mode
    if mode == "session" and path not in PUBLIC_PATHS and not path.startswith(authweb.OPEN_PREFIXES):
        denied = await run_in_threadpool(authweb.check_session, request)
        if denied is not None:
            return _with_security_headers(denied)
    user = os.environ.get("MA_AUTH_USER", "admin")
    password = os.environ.get("MA_AUTH_PASSWORD")
    if mode == "basic" and password and path not in PUBLIC_PATHS:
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
            _failures.pop(_net(ip), None)
            _lockouts.pop(ip, None)
    if request.method not in ("GET", "HEAD", "OPTIONS") and not _same_origin(request):
        return _with_security_headers(Response("Cross-origin request blocked", status_code=403))
    if path.startswith(authweb.NETWORK_PREFIXES) and path not in authweb.NETWORK_EXEMPT:
        refused = authweb.network_refused(request)          # MA_ADMIN_NETWORKS (off by default)
        if refused is not None:
            return _with_security_headers(refused)
    # From here on every database query only sees this user's data (tenancy.py).
    # Without login protection there is only one user: the admin.
    if mode == "session":
        uid = getattr(request.state, "user_id", None)   # None on the login pages
    else:
        uid = tenancy.ADMIN_ID
    request.state.user_id = uid
    health.maybe_web_checks(request.app)        # worker alive, proxy, HTTPS – background, once a minute
    token = tenancy.set_user(uid)
    try:
        response = await call_next(request)
    finally:
        tenancy._current.reset(token)
    if getattr(request.state, "login_failed", False):
        # slows down guessing – here, outside the thread pool, so waiting
        # attempts do not block the threads every other request needs
        await asyncio.sleep(LOGIN_FAIL_DELAY)
    return _with_security_headers(response)


def _with_security_headers(response: Response) -> Response:
    response.headers.setdefault("Content-Security-Policy", APP_CSP)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Cache-Control", "no-store")
    return response


# ------------------------------------------------------------------ helpers
def _session(request: Request) -> Session:
    return request.app.state.factory()


def fmt_dt(dt: datetime | None, short: bool = False, with_time: bool = False) -> str:
    """short: like a mail list (time today, otherwise the date); with_time:
    the short date plus the time (conversations with several mails a day)."""
    if dt is None:
        return ""
    if dt.tzinfo is None:  # SQLite drops the zone; values are stored as UTC
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        local = dt.astimezone()
    except (OverflowError, ValueError, OSError):   # a date at the edge of what can be shown (SR8 B8-11)
        local = dt
    if short:
        now = datetime.now().astimezone()
        if local.date() == now.date():
            return local.strftime("%H:%M")
        day = local.strftime("%d.%m." if local.year == now.year else "%d.%m.%y")
        return f"{day} {local:%H:%M}" if with_time else day
    return local.strftime("%d.%m.%Y %H:%M:%S %Z")


def fmt_num(n: int, lang: str = "de") -> str:
    """5836 as 5.836 (German) or 5,836 (English)."""
    return f"{n:,}".replace(",", "." if lang == "de" else ",")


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

# attachment findings of results from before they carried a level
_HIGH_ATTACHMENT = ("Ausführbarer Dateityp", "Doppelte Endung", "Windows-Programm", "Unsichtbare Richtungszeichen",
                    "Archiv enthält ausführbare")


def _decrypted_subjects(s: Session, ids: list[int]) -> dict[int, str]:
    """Protected subjects of encrypted mail the user opened (only with the admin
    setting "store decrypted text for search")."""
    from .. import keystore
    try:
        return keystore.decrypted_subjects(s, tenancy.user_id(), ids)
    except Exception:                       # noqa: BLE001 – the list never fails on this
        return {}


def _decrypted_risks(raw: bytes) -> dict[str, str]:
    """Risky attachments of a decrypted mail (the stored analysis only saw the ciphertext)."""
    from ..analysis.indicators import check_attachment
    out: dict[str, str] = {}
    for part in mime_parts(raw):
        if not part.is_attachment:
            continue
        payload = part.payload() if part.size <= 25_000_000 else None
        found = check_attachment(part.filename, part.content_type, payload)
        level = "high" if any(f.level == "high" for f in found) else "warn" if any(
            f.level == "warn" for f in found) else None
        if level:
            out[f"path:{part.path}"] = level
    return out


def light_of(s: Session, msg: Message, ui, known_senders: bool = True):
    """(the traffic light of the open mail, the stored findings it is based on)"""
    ind = latest_results(s, msg.id).get("indicators")
    data = ind.result if ind is not None and isinstance(ind.result, dict) else {}
    return verdict_of(s, msg, data.get("findings") or [], pending=msg.analysis_version < PIPELINE_VERSION,
                      strict=ui.simple_strict, known_senders=known_senders), data


def _risky_attachments(items: list) -> dict[str, str]:
    """"path:<part>" (or "name:<file>" for older results) → "high" | "warn": the
    wording follows the level, and a harmless attachment with the same name as
    a risky one is not flagged (SR5 B5-10)."""
    out: dict[str, str] = {}
    for a in items:
        if not isinstance(a, dict) or not a.get("findings"):
            continue
        level = a.get("level") or ("high" if any(str(t).startswith(_HIGH_ATTACHMENT) for t in a["findings"])
                                   else "warn")
        if level not in ("high", "warn"):
            continue
        out[f"path:{a['path']}" if a.get("path") else f"name:{a.get('name')}"] = level
    return out


def browser_language(request: Request | None) -> str:
    """For pages without a signed-in user (invitation, errors): the browser's
    first choice of German or English (SR4 E4-12)."""
    header = request.headers.get("accept-language", "") if request is not None else ""
    for part in header.split(","):
        tag = part.split(";")[0].strip().lower()
        if tag.startswith("de"):
            return "de"
        if tag.startswith("en"):
            return "en"
    return "de"


def request_language(request: Request) -> str:
    """The signed-in user's interface language, else the browser's."""
    from . import authweb
    try:
        if authweb.current_user(request) is None:
            return browser_language(request)
        with request.app.state.factory() as s:
            return effective_ui(s, request.app.state.config).language
    except Exception:
        return browser_language(request)


@pass_context
def _gettext(ctx, text, **kwargs) -> str:
    """Jinja ``_()``: translate into the language of the current UI settings."""
    ui = ctx.get("ui")
    if ui is None and isinstance(ctx.get("p"), dict):
        ui = ctx["p"].get("ui")
    lang = getattr(ui, "language", None) or browser_language(ctx.get("request"))
    return translate(text or "", lang, **kwargs)


templates.env.globals["_"] = _gettext


def app_name() -> str:
    """What the installation calls itself (Settings → Features)."""
    config = getattr(app.state, "config", None)
    return config.site.shown if config is not None else APP_NAME


def _own_title(title: str) -> Markup:
    """Page titles end with "– mail-analyzer"; an installation with a name of its own shows
    that. The title comes from the template's own block, already escaped."""
    title = str(title).strip()
    return Markup(title.removesuffix(APP_NAME)) + app_name() if title.endswith(APP_NAME) else Markup(title)


templates.env.globals["app_name"] = app_name
templates.env.filters["own_title"] = _own_title


@pass_context
def _analysis_text(ctx, text) -> str:
    """``|at``: a stored analysis text (summary, explanation, finding detail) in the UI language."""
    from ..i18n import analysis
    ui = ctx.get("ui")
    if ui is None and isinstance(ctx.get("p"), dict):
        ui = ctx["p"].get("ui")
    return analysis(text, getattr(ui, "language", "de"))


templates.env.filters["at"] = _analysis_text


@pass_context
def _reason_params(ctx, params) -> dict:
    """``|tp``: the values of a traffic-light reason in the UI language (K24)."""
    from ..i18n import reason_params
    ui = ctx.get("ui")
    if ui is None and isinstance(ctx.get("p"), dict):
        ui = ctx["p"].get("ui")
    return reason_params(params, getattr(ui, "language", "de"))


templates.env.filters["tp"] = _reason_params


def _brand_exempt(m) -> bool:
    """The admin switched brand detection off for this confirmed sender's domain (K57)."""
    from .. import brands
    from ..verdict import _domain, dmarc_ok
    return (m is not None and brands.exempt(_domain(m.from_addr))
            and dmarc_ok(m.auth_dmarc, m.auth_dmarc_delivery, getattr(m, "dmarc_via", None)))


templates.env.globals["brand_exempt"] = _brand_exempt


@pass_context
def _describe_contact(ctx, ca) -> str:
    """Expected authentication of a contact address, in the UI language."""
    from ..contacts import describe
    return describe(ca, lambda text: _gettext(ctx, text))


templates.env.globals["describe_contact"] = _describe_contact
templates.env.filters["dt"] = fmt_dt


def _iso_dt(value) -> str:
    """A time stored as ISO text (signature times): local, as every other time (SR7 D1)."""
    if not value:
        return ""
    try:
        return fmt_dt(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        return str(value)


templates.env.filters["isodt"] = _iso_dt


def ha_app(request) -> bool:
    """Running inside the Home Assistant companion app ("Home Assistant/…" in the user
    agent, iPhone, iPad, Android, Mac): passkeys do not work there – Apple allows them
    in an app's web view only for the app's own domains (SR7 C7)."""
    return "Home Assistant/" in (request.headers.get("user-agent") or "")


templates.env.globals["ha_app"] = ha_app


def _highlight(text: str | None, words: list[search.Term], inside: bool = False) -> Markup:
    """Escape text and wrap search words in <mark>; ``inside``: also inside of words."""
    text = text or ""
    pat = search.highlight_pattern(words, inside)
    if pat is None:
        return Markup.escape(text)
    out, pos = [], 0
    for m in pat.finditer(text):
        out.append(Markup.escape(text[pos:m.start()]))
        out.append(Markup("<mark>") + Markup.escape(m.group(0)) + Markup("</mark>"))
        pos = m.end()
    out.append(Markup.escape(text[pos:]))
    return Markup("").join(out)


def _excerpt(msg, words: list[search.Term], width: int = 70) -> Markup:
    """Snippet for the list; while searching, the passage of the body that
    contains a search word when the normal snippet does not."""
    snippet = msg.snippet or ""
    pat = search.highlight_pattern(words)
    if pat is not None and not pat.search(snippet) and msg.body_text:
        body = " ".join(msg.body_text.split())
        hit = pat.search(body)
        if hit:
            start = max(0, hit.start() - width)
            snippet = ("… " if start else "") + body[start:hit.start() + width * 2] + " …"
    return _highlight(snippet, words)


def _duration(seconds) -> str:
    if seconds is None:
        return "–"
    s = float(seconds)
    if s < 120:
        return f"{s:.0f} s"
    if s < 7200:
        return f"{s / 60:.0f} min"
    return f"{s / 3600:.1f} h"


templates.env.filters["duration"] = _duration
templates.env.filters["hl"] = _highlight
@pass_context
def _light_filter(ctx, m, strict=True):
    # look-alike senders of the page's list come from the view (lookalike_ids) – red
    # in every list, as in the reading pane (SR5 B5-06)
    return level_for_list(m, strict, m.id in (ctx.get("lookalike_ids") or ()), ctx.get("known_orgs"))


templates.env.filters["light"] = _light_filter
templates.env.filters["excerpt"] = _excerpt


def _from_hit(m, words: list[search.Term]) -> str:
    """Sender for the list of a search; with the address when only that contains a search word."""
    pat, name, addr = search.highlight_pattern(words, True), m.from_name or "", m.from_addr or ""
    return f"{name} <{addr}>" if name and addr and pat and pat.search(addr) and not pat.search(name) else name or addr


def _file_hits(m, words: list[search.Term], q: str = "") -> list[str]:
    """Names of attachments that contain a search word or what "filename:" asks for."""
    names = (m.attachment_names or "").split("\n")
    wanted = [search.fold(p.value) for p in search.parse(q).parts if p.key == "filename" and not p.negated]
    pat = search.highlight_pattern(words)
    return [n for n in names if n and (pat and pat.search(n) or any(w in search.fold(n) for w in wanted))][:3]


templates.env.filters["file_hits"] = _file_hits
templates.env.filters["from_hit"] = _from_hit
templates.env.filters["tag_query"] = search.tag_query
templates.env.filters["size"] = fmt_size
def _list_subjects(s: Session, request: Request, messages: list) -> dict:
    """Subjects the list shows instead of a placeholder: those kept with the decrypted text,
    those kept sealed for the list, and the rows the page asks for afterwards."""
    dec = _decrypted_subjects(s, [m.id for m in messages])
    ask: set[int] = set()
    hidden = [m.id for m in messages if m.id not in dec and _hidden_subject(m.subject)]
    if hidden:
        try:
            sealed, ask = e2eview.list_subjects(s, request, hidden)
            dec = {**dec, **sealed}
        except Exception:                   # noqa: BLE001 – the list never fails on this
            logging.getLogger("mailanalyzer.keys").exception("sealed subjects not read")
            ask = set()
    return {"dec_subjects": dec, "ask_subjects": ask}


templates.env.filters["num"] = fmt_num
templates.env.globals["event_label"] = lambda t: EVENT_LABELS.get(t, t)
templates.env.globals["version"] = __version__
templates.env.globals["static_url"] = static_url


def _hidden_subject(subject) -> bool:
    """The placeholder of a mail with a protected subject ("...", "[...]") – lists
    show "Encrypted subject" instead (SR7 D2)."""
    from ..analysis.e2e import HIDDEN_SUBJECTS
    return bool(subject) and subject.strip().lower() in HIDDEN_SUBJECTS


templates.env.tests["hidden_subject"] = _hidden_subject


FOLD_COOKIE = "ma_fold"


def _folded(request: Request) -> set[str]:
    """Account ids the user collapsed in the sidebar (cookie set by app.js)."""
    # app.js writes the value with encodeURIComponent ("a%2Cb"); Starlette
    # does not percent-decode cookies.
    raw = unquote(request.cookies.get(FOLD_COOKIE, ""))
    return {p for p in raw.split(",") if p and len(p) <= 64}


def _sidebar(s: Session, config: AppConfig, folded: set[str] | None = None,
             current_folder: "Folder | None" = None) -> list[dict]:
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
    colors = account_colors(s, config)
    folded = folded or set()
    out = []
    # Accounts removed from config.yaml stay in the archive (search, "Alle
    # Nachrichten") but no longer clutter the sidebar.
    for acc in sorted((a for a in s.scalars(select(Account)) if a.id in order),
                      key=lambda a: order[a.id]):
        folders = list(s.scalars(
            select(Folder).where(Folder.account_id == acc.id, Folder.removed_at.is_(None))
        ))
        roles = folder_roles(s, acc.id, folders, config.account(acc.id))
        folders.sort(key=lambda f: folder_sort_key(f, roles.get(f.id)))
        items = []
        for f in folders:
            role = roles.get(f.id)
            depth = 0 if role else (f.name.count(f.delimiter) if f.delimiter else 0)
            label = f.name.split(f.delimiter)[-1] if f.delimiter else f.name
            items.append({"folder": f, "depth": depth, "label": label, "role": role,
                          "count": counts.get(f.id, 0), "unseen": unseen.get(f.id, 0)})
        inbox_unseen = sum(i["unseen"] for i in items if i["folder"].special_use == "INBOX")
        has_current = bool(current_folder and current_folder.account_id == acc.id)
        out.append({"account": acc, "folders": items, "inbox_unseen": inbox_unseen,
                    "folded": acc.id in folded and not has_current, "color": colors.get(acc.id),
                    "writable": bool(config.account(acc.id) and config.account(acc.id).mode == "read_write"),
                    "can_empty": bool(config.account(acc.id) and config.account(acc.id).mode == "read_write"
                                      and config.account(acc.id).empty_trash)})
    return out


def _row_accounts(s: Session, ids: list[int], order: dict[str, int]) -> dict[int, str]:
    """Mailbox of list rows without a location ("All messages", search) – for the colour
    stripe: of the mailboxes the message lives in, the first set up one in sidebar order
    (``order``), not one taken out of the app that still keeps its mails."""
    if not ids:
        return {}
    best: dict[int, str] = {}
    rank = lambda aid: (order.get(aid, len(order)), aid)   # noqa: E731
    for mid, aid in s.execute(
            select(Location.message_id, Folder.account_id).distinct()
            .join(Folder, Location.folder_id == Folder.id)
            .where(Location.message_id.in_(ids), Location.removed_at.is_(None))).all():
        if mid not in best or rank(aid) < rank(best[mid]):
            best[mid] = aid
    return best


ROLE_LABELS = {"inbox": "Posteingang", "drafts": "Entwürfe", "sent": "Gesendet", "archive": "Archiv",
               "junk": "Spam", "trash": "Papierkorb"}


def _tag_contacts(s: Session) -> dict[int, str]:
    """{tag: names of the contacts that have it at any level} – for the question before deleting it"""
    of_domain, of_address = aliased(ContactDomain), aliased(ContactAddress)
    names: dict[int, set[str]] = {}
    for tid, name in s.execute(
            select(ContactTag.tag_id, Contact.name)
            .outerjoin(of_domain, of_domain.id == ContactTag.domain_id)
            .outerjoin(of_address, of_address.id == ContactTag.address_id)
            .join(Contact, Contact.id == func.coalesce(ContactTag.contact_id, of_domain.contact_id,
                                                       of_address.contact_id))):
        names.setdefault(tid, set()).add(name)
    return {tid: ", ".join(sorted(n, key=str.lower)[:5]) + (" …" if len(n) > 5 else "") for tid, n in names.items()}


def _sidebar_extras(s: Session) -> dict:
    tag_counts = dict(s.execute(select(MessageTag.tag_id, func.count()).group_by(MessageTag.tag_id)).all())
    return {"role_labels": ROLE_LABELS,
            "saved_searches": list(s.scalars(select(SavedSearch).order_by(SavedSearch.position,
                                                                          SavedSearch.name))),
            "tag_contacts": _tag_contacts(s),
            "tag_list": [(t, tag_counts.get(t.id, 0)) for t in s.scalars(select(Tag).order_by(Tag.name))]}


SIDEBAR_LABELS = {"inbox": "Alle Posteingänge", "contacts": "Kontakte", "newsletters": "Newsletter", "shuttle": "Shuttle",
                  "all": "Alle Nachrichten",
                  "deleted": "Auf Server gelöscht", "uploads": "Hochgeladen", "drafts": "Entwürfe",
                  "outbox": "Postausgang", "searches": "Gespeicherte Suchen", "tags": "Tags"}


def sidebar_offered(config: AppConfig) -> list[str]:
    """Sidebar entries this installation can show at all – the ones the settings offer
    to hide. In upload-only mode "Hochgeladen" is the main view and stays."""
    only = upload_only(config)
    on = {"inbox": not only, "contacts": not only, "newsletters": not only, "all": not only, "deleted": not only,
          "shuttle": config.drop.enabled and not only,
          "uploads": config.upload.enabled and not only,
          "drafts": bool(config.sending_accounts), "outbox": bool(config.sending_accounts)}
    return [k for k in SIDEBAR_ITEMS if on.get(k, True)]


def sidebar_hidden(ui, config: AppConfig) -> set[str]:
    """The user's hidden sidebar entries that apply here."""
    return set(ui.sidebar_hidden) & set(sidebar_offered(config))


# Tags in the sidebar: the most used first; with many, only the first TAG_TOP until
# "show all"; a filter field from TAG_FILTER_FROM on. Order and "show all" per browser.
TAG_TOP, TAG_LIMIT_FROM, TAG_FILTER_FROM = 8, 11, 12
TAG_ORDER_COOKIE = "ma_tagsort"


def tag_sort_key(name: str) -> str:
    """Lower case without accents – the same key app.js compares and filters with."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", name.lower()) if not unicodedata.combining(c))


def view_tag_counts(s: Session, stmt) -> dict[int, int]:
    """{tag: number of mails with it} for what a view shows (``_list_base``)."""
    ids = stmt.with_only_columns(Message.id)
    # "IS TRUE": looked up in a hash, as in TagFilter.condition; as a join Postgres compared every pair
    return dict(s.execute(select(MessageTag.tag_id, func.count()).where(MessageTag.message_id.in_(ids).is_(True))
                          .group_by(MessageTag.tag_id)).all())


def side_tags(tag_list: list, order: str, folded: set[str], in_view: bool = False) -> dict:
    """The tag group of the sidebar: used tags by count (or name), unused ones last.
    ``in_view``: the numbers are those of the open view, a click filters it."""
    rows = [(t, n, tag_sort_key(t.name)) for t, n in tag_list]
    used = sorted((r for r in rows if r[1]), key=(lambda r: (-r[1], r[2])) if order == "count" else (lambda r: r[2]))
    unused = sorted((r for r in rows if not r[1]), key=lambda r: r[2])
    return {"rows": used + unused, "order": order, "top": TAG_TOP, "limited": len(rows) >= TAG_LIMIT_FROM,
            "show_all": ":tags-all" in folded, "filter": len(rows) >= TAG_FILTER_FROM,
            "folded": ":tags" in folded, "in_view": in_view}


def _contacts_unseen(s: Session, accounts: list[str]) -> int | None:
    """Unread mail from contacts in the inboxes of the set-up mailboxes – None when the
    address book is empty."""
    if s.scalar(select(ContactAddress.id).limit(1)) is None:
        return None
    return s.scalar(
        select(func.count(Location.id)).join(Folder, Location.folder_id == Folder.id)
        .join(Message, Message.id == Location.message_id)
        .where(Folder.special_use == "INBOX", Folder.account_id.in_(accounts),
               Location.removed_at.is_(None), ~Location.flags.contains("\\Seen"),
               func.lower(Message.from_addr).in_(select(ContactAddress.address)))) or 0


def _url(**params) -> str:
    return "/mail?" + urlencode({k: v for k, v in params.items() if v not in (None, "", 0)})


def _list_base(s: Session, view: str, folder: Folder | None, q: str, dialect: str,
               accounts: list[str] | None = None):
    """What a view (or folder) with a search shows, before tag filter, order and pages:
    statement, sort column, with location?, parsed search.
    ``accounts``: the set-up mailboxes – "All inboxes" and "Contacts" show only theirs. A mailbox
    taken out of the app keeps its mails in "All messages" and the search, but its inbox would
    show every mail a second time once the same mailbox is set up again."""
    loc_date = func.coalesce(Location.internaldate, Message.date)
    with_loc = folder is not None or view in ("inbox", "contacts")
    from_contact = func.lower(Message.from_addr).in_(select(ContactAddress.address))
    if with_loc:
        stmt = (select(Message, Location)
                .join(Location, Location.message_id == Message.id)
                .where(Location.removed_at.is_(None)))
        if folder is not None:
            stmt = stmt.where(Location.folder_id == folder.id)
        else:
            stmt = stmt.join(Folder, Location.folder_id == Folder.id).where(
                Folder.special_use == "INBOX", Folder.removed_at.is_(None))
            if accounts is not None:
                stmt = stmt.where(Folder.account_id.in_(accounts))
            if view == "contacts":   # mail from contacts in all inboxes
                stmt = stmt.where(from_contact)
        sort = loc_date
    elif view == "contacts_all":     # mail from contacts in every folder but junk and trash
        stmt = select(Message).where(from_contact, exists(
            select(Location.id).join(Folder, Location.folder_id == Folder.id)
            .where(Location.message_id == Message.id, Location.removed_at.is_(None),
                   func.coalesce(Folder.special_use, "").not_in(["\\Junk", "\\Trash"]))))
        sort = Message.date
    elif view == "deleted":
        stmt = select(Message).join(MessageUserState, and_(
            MessageUserState.message_id == Message.id, MessageUserState.owner_id == tenancy.owner_default())
        ).where(MessageUserState.deleted_on_server_at.is_not(None))
        sort = MessageUserState.deleted_on_server_at
    elif view == "uploads":
        stmt = select(Message).join(MessageUserState, and_(
            MessageUserState.message_id == Message.id, MessageUserState.owner_id == tenancy.owner_default())
        ).where(MessageUserState.uploaded_at.is_not(None))
        sort = MessageUserState.uploaded_at
    else:  # all
        stmt = select(Message).where(not_unsent())     # mail not sent (yet) is in the outbox only
        sort = Message.date
    pq = None
    if q:
        from .. import keystore
        policy = keystore.load_policy(s)
        stmt, pq = search.apply(stmt, q, search.backend(s), decrypted_for=tenancy.user_id()
                                if policy.enabled and policy.keep_plaintext else None)
    return stmt, sort, with_loc, pq


def _message_list(s: Session, view: str, folder: Folder | None, q: str, page: int, size: int,
                  dialect: str = "postgresql", threads: bool = False, order: str = "relevance",
                  accounts: list[str] | None = None, tags: search.TagFilter | None = None):
    """Rows (message, location or None, number of messages in the conversation), whether there
    are more, errors of the search and – with a search or a tag filter – the number of mails."""
    stmt, sort, with_loc, pq = _list_base(s, view, folder, q, dialect, accounts)
    if tags:
        stmt = stmt.where(tags.condition())
    errors = pq.errors if pq else []
    score = search.rank(pq) if pq and order == "relevance" else None

    if not threads:
        if score is not None:
            stmt = stmt.order_by(score.desc(), sort.desc().nulls_last(), Message.id.desc())
        else:
            stmt = stmt.order_by(sort.desc().nulls_last(), Message.id.desc())
        rows = s.execute(stmt.offset(page * size).limit(size + 1)).all()
        total = None
        if q or tags:
            total = len(rows) if not page and len(rows) <= size else s.scalar(
                select(func.count()).select_from(stmt.order_by(None).with_only_columns(Message.id).subquery()))
        return ([(r[0], r[1] if with_loc else None, 1) for r in rows[:size]], len(rows) > size, errors, total)

    # Conversations: one row per thread – its newest message in this view –
    # plus the number of the thread's messages in this view.
    key = case((func.coalesce(Message.thread_key, "") == "", "m" + cast(Message.id, String)),
               else_=Message.thread_key)
    within = (sort.desc().nulls_last(), Message.id.desc())
    sub = stmt.with_only_columns(
        Message.id.label("mid"),
        (Location.id if with_loc else literal(None)).label("lid"),
        sort.label("sortdate"),
        func.row_number().over(partition_by=key, order_by=within).label("rn"),
        func.count().over(partition_by=key).label("n"),
        # a conversation ranks by its best-matching message
        (func.max(score).over(partition_by=key) if score is not None else literal(0)).label("score"),
        (func.count().over() if q or tags else literal(None)).label("total"),
    ).subquery()
    top = s.execute(select(sub.c.mid, sub.c.lid, sub.c.n, sub.c.total).where(sub.c.rn == 1)
                    .order_by(sub.c.score.desc(), sub.c.sortdate.desc().nulls_last(), sub.c.mid.desc())
                    .offset(page * size).limit(size + 1)).all()
    msgs = {m.id: m for m in s.scalars(select(Message).where(Message.id.in_([t.mid for t in top])))}
    locs = ({l.id: l for l in s.scalars(select(Location).where(Location.id.in_([t.lid for t in top])))}
            if with_loc else {})
    out = [(msgs[t.mid], locs.get(t.lid), t.n) for t in top[:size] if t.mid in msgs]
    total = (top[0].total if top else 0) if q or tags else None
    return out, len(top) > size, errors, total


def _thread_of(s: Session, msg: Message, limit: int = 200) -> list[dict]:
    """All archived messages of the conversation, oldest first (for the pane)."""
    if not msg.thread_key:
        return []
    rows = list(s.scalars(select(Message).where(Message.thread_key == msg.thread_key,
                                               or_(Message.id == msg.id, not_unsent()))
                          .order_by(Message.date.asc().nulls_last(), Message.id).limit(limit)))
    return [{"m": m, "current": m.id == msg.id} for m in rows] if len(rows) > 1 else []


def _message_or_404(s: Session, message_id: int) -> Message:
    msg = s.get(Message, message_id)
    if msg is None:
        raise HTTPException(404, "message not found")
    return msg


def _location_for(s: Session, msg: Message, loc_id: int | None) -> Location | None:
    """The location the user is looking at: the given one, else INBOX first."""
    if loc_id:
        loc = s.get(Location, loc_id)
        if loc is not None and loc.message_id == msg.id and loc.removed_at is None:
            return loc
    locs = list(s.scalars(select(Location).where(Location.message_id == msg.id,
                                                 Location.removed_at.is_(None))))
    locs.sort(key=lambda l: (l.folder.special_use != "INBOX", l.id))
    return locs[0] if locs else None


def _tags_of(s: Session, message_ids: list[int]) -> dict[int, list[Tag]]:
    out: dict[int, list[Tag]] = {}
    if not message_ids:
        return out
    for mid, tag in s.execute(select(MessageTag.message_id, Tag).join(Tag, Tag.id == MessageTag.tag_id)
                              .where(MessageTag.message_id.in_(message_ids)).order_by(Tag.name)):
        out.setdefault(mid, []).append(tag)
    return out


def _stand_in(msg: Message) -> bytes:
    """A mail from the stored details, for a message whose original file is
    missing (a restore of the database only, say) – SR4 E4-06."""
    from ..compose import one_line
    rows = [("From", f"{msg.from_name or ''} <{msg.from_addr or ''}>".strip()), ("To", msg.to_addrs),
            ("Subject", msg.subject), ("Date", msg.date.strftime("%a, %d %b %Y %H:%M:%S +0000") if msg.date else None),
            ("Message-ID", msg.message_id)]
    head = "".join(f"{k}: {one_line(v)}\r\n" for k, v in rows if v)
    return (head + "Content-Type: text/plain; charset=utf-8\r\n\r\n" + (msg.snippet or "")).encode("utf-8")


def _remote_count(request: Request, message_id: int | None, tab: str) -> int | None:
    """Remote content of a mail's HTML, counted before the pane's database
    session opens: cleaning a big mail never holds a connection (SR6 phase 1)."""
    if not message_id or tab != "message":
        return None
    with _session(request) as s:
        msg = s.get(Message, message_id)
        sha = msg.sha256 if msg is not None else None
    if sha is None:
        return None
    try:
        raw = request.app.state.store.get(sha)
    except FileNotFoundError:
        return None
    body = extract_body(raw)
    return sanitize_html(body.html, body.inline_images)[1] if body.html else 0


def _pane_context(request: Request, s: Session, msg: Message, tab: str, loc_id: int | None = None,
                  remote: int | None = None) -> dict:
    try:
        raw, raw_missing = request.app.state.store.get(msg.sha256), False
    except FileNotFoundError:
        raw, raw_missing = _stand_in(msg), True
    config: AppConfig = request.app.state.config
    ui = effective_ui(s, config)
    if tab not in ui.visible_tabs:
        tab = "message"
    loc = _location_for(s, msg, loc_id)
    account = config.account(loc.folder.account_id) if loc else None
    writable = bool(loc and request.app.state.actions.writable(loc.folder.account_id))
    flags = set(loc.flags.split()) if loc else set()
    ctx: dict = {"msg": msg, "tab": tab, "loc": loc, "writable": writable, "ui": ui, "raw_missing": raw_missing,
                 "drop": drop_mod.card(s, config, msg) if tab == "message" else None,
                 "seen": "\\Seen" in flags, "flagged": "\\Flagged" in flags,
                 "mark_read": bool(writable and account and account.mark_read_on_open
                                   and "\\Seen" not in flags),
                 "tags": _tags_of(s, [msg.id]).get(msg.id, []),
                 "thread": _thread_of(s, msg),
                 "all_tags": list(s.scalars(select(Tag).order_by(Tag.name))),
                 "compose": bool(config.sending_accounts),
                 "tabs": [(k, label) for k, label in TABS if k in ui.visible_tabs], "tab_hints": TAB_HINTS}
    if msg.deleted_on_server_at is not None:
        ctx["restore"] = request.app.state.actions.restorer.plan(s, msg.id)
    if loc is not None:     # "Liegt in: <mailbox> · Posteingang" instead of the internal names
        folders = list(s.scalars(select(Folder).where(Folder.account_id == loc.folder.account_id,
                                                      Folder.removed_at.is_(None))))
        role = folder_roles(s, loc.folder.account_id, folders, account).get(loc.folder.id)
        f = loc.folder
        ctx["where"] = {"account": (f.account.name if f.account else None) or f.account_id, "role": role,
                        "folder": ROLE_LABELS[role] if role else (f.name.split(f.delimiter)[-1] if f.delimiter else f.name)}
    simple = ui.view == "simple"
    ctx["simple"] = simple
    if simple and ui.simple_hide_tabs and tab == "message":
        ctx["tabs_hidden"] = True
    found: list = []

    def light():            # the traffic light and its findings, worked out once and only if needed
        if not found:
            found.append(light_of(s, msg, ui, known_senders=simple and ui.simple_known_senders))
        return found[0]
    if (simple and (ui.simple_traffic_light or ui.simple_explanations)) or ui.light_in_expert:
        ctx["verdict"], data = light()
        ctx["risky_attachments"] = _risky_attachments(data.get("attachments") or [])
    # what the explanations say follows the effective state, not the own check
    # alone (SR5 B5-08): own DMARC pass that the provider contradicts, green without
    # a confirmed sender
    from ..verdict import delivered_only, dmarc_conflict, dmarc_ok, late_fail
    ctx["dmarc_help"] = ("conflict" if dmarc_conflict(msg.auth_dmarc, msg.auth_dmarc_delivery)
                         else "delivered" if delivered_only(msg.auth_dmarc, msg.auth_dmarc_delivery)
                         else "guess" if msg.auth_dmarc == "pass" and not dmarc_ok(
                             msg.auth_dmarc, msg.auth_dmarc_delivery, msg.dmarc_via)
                         else "late" if late_fail(msg)
                         else "provider-fail" if msg.auth_dmarc_delivery == "fail" and msg.auth_dmarc != "fail"
                         else msg.auth_dmarc)
    ctx["light_help"] = (lambda level: "green-unconfirmed" if level == "green" and not dmarc_ok(
        msg.auth_dmarc, msg.auth_dmarc_delivery, msg.dmarc_via) else level)
    ctx["links"] = _links_usable(ui)
    from .. import brands
    from ..contacts import find_address, find_domain
    from ..models import AiOpinion
    ctx["contact"] = find_address(s, msg.from_addr)
    if ctx["contact"] is None:
        from ..compose import own_addresses
        from ..verdict import first_contact, org_domain
        ctx["first_contact"] = first_contact(s, msg, own_addresses(config))
        ctx["contact_domain"] = find_domain(s, msg.from_addr)
        ctx["whole_domain"] = ctx["contact_domain"] is None and dmarc_ok(
            msg.auth_dmarc, msg.auth_dmarc_delivery, msg.dmarc_via) and (
            "verdict" not in ctx or ctx["verdict"].level != "red")
        ctx["sender_freemail"] = brands.freemail((msg.from_addr or "").rpartition("@")[2])
        ctx["sender_org"] = org_domain((msg.from_addr or "").rpartition("@")[2])
    ctx["ai_opinion"] = s.scalar(select(AiOpinion).where(AiOpinion.message_id == msg.id)
                                 .order_by(AiOpinion.id.desc()).limit(1))
    red = None if "verdict" not in ctx else {msg.id} if ctx["verdict"].lookalike else set()
    ctx["bimi"] = logos_for(s, [msg], ui.bimi_logos, ui.simple_strict, red=red).get(msg.id)
    ctx["face"] = faces_for(s, [msg], ui.simple_strict, red=red).get(msg.id) if ui.contact_photos else None
    from .. import keystore
    uid = tenancy.user_id()
    sure = (keystore.user_prefs(s, uid)["confirmed"].get(keystore.norm_address(msg.from_addr or ""))
            if uid and msg.from_addr else None)
    ctx["e2e"] = cryptoweb.e2e_of(s, msg.id, sure)     # lock / seal next to the subject
    headers = raw_headers(raw)
    by_name: dict[str, list[str]] = {}
    for name, value in headers:
        by_name.setdefault(name.lower(), []).append(value)
    ctx["key_headers"] = [
        (name, [decode_header_value(v) for v in by_name[name]]) for name in KEY_HEADERS if name in by_name
    ]
    ctx["received_count"] = len(by_name.get("received", []))
    ctx["attached_count"] = importing.count_attached(raw) if config.upload.enabled else 0
    ctx["dkim_count"] = len(by_name.get("dkim-signature", []))
    if not raw_missing and ("list-unsubscribe" in by_name or "list-id" in by_name):
        from .. import unsubscribe
        if "verdict" in ctx and ctx["verdict"].level in ("red", "grey"):
            ctx["newsletter"] = None        # the light says enough, or the check is still to come
        else:
            v = light()[0]
            offer = unsubscribe.offer(s, msg, raw, config, v, loc.folder.account_id if loc else None)
            if v.level not in ("red", "grey") and offer.info.is_list and (
                    offer.methods or offer.reason in (unsubscribe.UNKNOWN, unsubscribe.UNSURE) and (
                        offer.info.page or offer.info.mailto)):
                ctx["newsletter"] = offer
                ctx["unsubscribed"] = unsubscribe.status_of(s, offer.account_id, offer.info.key)
    if tab == "message":
        shown, opened = (raw, e2eview.Opened("plain")) if raw_missing else e2eview.display_raw(s, request, msg, raw, True)
        ctx["opened"] = opened
        # Apple Mail reads S/MIME itself – the hint is about OpenPGP only, and only where the app can
        # read the mail: not for someone else's key, a refused or failed decryption (K42)
        ctx["app_only_hint"] = (opened.state in ("open", "locked") and opened.kind == "pgp"
                                and _crypto_hint_state(s) == {"app_only": True})
        body = extract_body(shown)
        if remote is None or opened.is_open:
            remote = sanitize_html(body.html, body.inline_images)[1] if body.html else 0
        ctx["remote_count"] = remote
        ctx["attachments"] = body.attachments
        if body.attachments and not raw_missing:
            from .previewweb import previews, risks
            v, data = light()
            if v.level != "red":
                ctx["previews"] = previews(body.attachments, risks(shown, msg, data, opened.is_open))
                ctx["preview_auto"] = (ui.contact_preview and msg.analysis_version >= PIPELINE_VERSION
                                       and trusted(s, msg))
        # confirmed contacts (authenticated as expected) may load images right away
        ctx["block_remote"] = ui.block_remote_content and not (
            ui.contact_remote_content and trusted(s, msg))
        if opened.is_open:
            # decrypted: never load anything from outside (EFAIL), parts come from the decrypted mail
            ctx["block_remote"], ctx["no_remote"], ctx["part_prefix"] = True, True, "e"
            ctx["risky_attachments"] = _decrypted_risks(shown)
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
    elif tab in ("auth", "route", "indicators", "crypto"):
        results = latest_results(s, msg.id)
        ctx["results"] = {k: v for k, v in results.items()}
        ctx["pending"] = msg.analysis_version < PIPELINE_VERSION
        ctx["trust_boundary"] = request.app.state.runner.trust_for(s, msg)
        if tab == "auth":
            from ..models import BimiLogo
            dom = (msg.from_addr or "").rpartition("@")[2].strip(">").lower()
            ctx["bimi_row"] = s.get(BimiLogo, dom) if dom else None
        if tab == "crypto":
            cryptoweb.crypto_tab(s, msg, ctx, config, request.app.state.store)
    elif tab == "history":
        ctx["events"] = list(s.scalars(select(Event).where(Event.message_id == msg.id)
                                       .order_by(Event.created_at, Event.id)))
        ctx["locations"] = list(s.scalars(select(Location).where(Location.message_id == msg.id)
                                          .order_by(Location.first_seen_at)))
    return ctx


TABS = [("message", "Nachricht"), ("indicators", "Auffälligkeiten"), ("auth", "Authentifizierung"),
        ("route", "Route"), ("crypto", "Verschlüsselung"),
        ("headers", "Header"), ("mime", "Struktur"), ("raw", "Rohdaten"), ("history", "Verlauf")]
TAB_HINTS = {   # shown when hovering a tab (the names stay the technical terms, see help "views")
    "message": "Die Mail selbst mit Anhängen und Tags",
    "indicators": "Links, Anhänge und Absender auf Auffälligkeiten geprüft",
    "auth": "DKIM, SPF, DMARC, ARC und BIMI – ist der Absender bestätigt?",
    "route": "Über welche Server die Mail kam, Station für Station, mit Verschlüsselung je Abschnitt",
    "crypto": "Ende-zu-Ende-Verschlüsselung und Signaturen (OpenPGP, S/MIME), Transport-Sicherheit der Domain",
    "headers": "Alle Kopfzeilen der Mail, wie sie angekommen sind",
    "mime": "Wie die Mail aus Teilen besteht (MIME): Text, HTML, Bilder, Anhänge",
    "raw": "Der vollständige Quelltext der Mail",
    "history": "Was mit der Mail in der App geschah: abgerufen, verschoben, getaggt, geprüft",
}


# ------------------------------------------------------------------- routes
@app.api_route("/healthz", methods=["GET", "HEAD"], response_class=PlainTextResponse)
def healthz() -> str:
    return "ok"


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    # Browsers ask for /favicon.ico on their own; PNG content is accepted everywhere.
    return Response((HERE / "static" / "favicon-32.png").read_bytes(), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=604800"})


def upload_only(config: AppConfig) -> bool:
    """No mailboxes configured: the app is a pure analysis tool."""
    return config.upload.enabled and not config.accounts


@app.get("/")
def index(request: Request) -> RedirectResponse:
    if getattr(request.app.state, "setup_pending", False):
        return RedirectResponse("/setup")
    keep = "&notme=1" if request.query_params.get("notme") else ""    # "that was not me" (see base.html)
    if upload_only(request.app.state.config):
        return RedirectResponse("/mail?view=uploads" + keep)
    return RedirectResponse("/mail?view=inbox" + keep)


@app.get("/mail", response_class=HTMLResponse)
def mail(
    request: Request,
    view: str = "inbox",
    folder: int | None = None,
    q: str = "",
    page: int = Query(0, ge=0),
    msg: int | None = None,
    tab: str = "message",
    loc: int | None = None,
    scope: str = "",
    order: str = "relevance",
    out: int | None = None,
    draft: int | None = None,
    saved: str = "",
    error: str = "",
    tags: str = "",
    match: str = "",
):
    config: AppConfig = request.app.state.config
    tag_filter = search.TagFilter.parse(tags, match)
    special = view if view in ("drafts", "outbox") and not q.strip() and not folder else None
    if special and not config.sending_accounts:
        special, view = None, "inbox"
    remote = _remote_count(request, msg, tab)
    with _session(request) as s:
        ui = effective_ui(s, config)
        current_folder = s.get(Folder, folder) if folder else None
        if folder and current_folder is None:
            raise HTTPException(404, "folder not found")
        # Like Apple Mail: a search covers all messages (every account, deleted
        # and uploaded ones) unless the user narrows it to the current folder/view.
        scopable = bool(q.strip()) and (current_folder is not None or view != "all")
        # With a tag filter it starts in the view that is being filtered.
        default_scope = "here" if tag_filter else "all"
        search_all = scopable and (scope if scope in ("here", "all") else default_scope) == "all"
        if special:      # drafts and outbox: their own list in the same layout
            messages, has_more, search_errors, total = [], False, [], None
            extra = (composeweb.drafts_context(s, config, draft) if special == "drafts"
                     else composeweb.outbox_context(s, config, out))
        else:
            if view in ("drafts", "outbox"):
                view = "all"
            extra = {}
            messages, has_more, search_errors, total = _message_list(
                s, "all" if search_all else view, None if search_all else current_folder,
                q.strip(), page, ui.page_size, request.app.state.dialect, threads=ui.threads,
                order="date" if order == "date" else "relevance", accounts=[a.id for a in config.accounts],
                tags=tag_filter)
        parsed = search.parse(q.strip())
        hl_terms = search.terms(parsed)
        acc_names = {a.id.lower(): a.name for a in config.accounts}

        def count_hits(query: str, everywhere: bool, with_tags: bool) -> int:
            wide = search_all or everywhere
            hits = _list_base(s, "all" if wide else view, None if wide else current_folder, query,
                              request.app.state.dialect, [a.id for a in config.accounts])[0]
            if tag_filter and with_tags:
                hits = hits.where(tag_filter.condition())
            return s.scalar(select(func.count()).select_from(
                hits.with_only_columns(Message.id).limit(searchweb.COUNT_MAX + 1).subquery())) or 0
        ways_out = (searchweb.ways_out(q.strip(), acc_names, count_hits, scopable and not search_all, bool(tag_filter))
                    if q.strip() and not messages and not page and not special else [])
        selected = s.get(Message, msg) if msg else None
        pane = _pane_context(request, s, selected, tab, loc, remote) if selected else None
        if current_folder:
            title = f"{current_folder.account.name} · {current_folder.name}"
        else:
            title = {"inbox": "Alle Posteingänge", "deleted": "Auf Server gelöscht",
                     "all": "Alle Nachrichten", "uploads": "Hochgeladen", "contacts": "Kontakte",
                     "contacts_all": "Kontakte", "drafts": "Entwürfe", "outbox": "Postausgang"}.get(view, view)
        list_scope = ("all" if search_all else "here") if scopable else None
        base = {"view": None if current_folder else view, "folder": folder, "q": q, **tag_filter.params,
                "scope": list_scope if list_scope != default_scope else None,
                "order": "date" if (hl_terms and order == "date") else None}
        side_hidden = sidebar_hidden(ui, config)
        folded = _folded(request)
        extras = _sidebar_extras(s)
        tag_rows, tags_in_view = extras["tag_list"], ui.sidebar_tags_view
        if tags_in_view and "tags" not in side_hidden and tag_rows:
            shown_view = "all" if search_all else view
            if special:                  # drafts and outbox carry no tags
                tag_rows = []
            elif shown_view != "all" or (current_folder and not search_all) or q.strip():
                stmt, _, _, _ = _list_base(s, shown_view, None if search_all else current_folder, q.strip(),
                                           request.app.state.dialect, [a.id for a in config.accounts])
                here = view_tag_counts(s, stmt)
                # a tag being filtered by stays, even when nothing here has it
                tag_rows = [(t, here.get(t.id, 0)) for t, _ in tag_rows if t.id in here or t.id in tag_filter.ids]
        red = lookalike_ids(s, [m for m, _, _ in messages])
        known = verdict_known_orgs(s)       # one for the page: it loads the address book once
        return templates.TemplateResponse(request, "mail.html", {
            "ui": ui,
            "side_hidden": side_hidden,
            "folded": folded,
            "sidebar": _sidebar(s, config, folded, current_folder),
            **extras,
            "tag_side": side_tags(tag_rows, "name" if request.cookies.get(TAG_ORDER_COOKIE) == "name"
                                  else "count", folded, tags_in_view),
            "tag_filter": tag_filter,
            "tag_chips": _tag_chips(extras["tag_list"], tag_filter),
            "list_scope": list_scope,
            # folders and views keep the filter if the user wants that (Settings → Display)
            "side_filter": "&" + urlencode({k: v for k, v in tag_filter.params.items() if v})
            if tag_filter and ui.tag_filter == "keep" else "",
            "list_tags": _tags_of(s, [m.id for m, _, _ in messages]),
            **_list_subjects(s, request, [m for m, _, _ in messages]),
            "palette": PALETTE,
            "contact_addrs": contact_addresses(s),
            "bimi": logos_for(s, [m for m, _, _ in messages], ui.bimi_logos, ui.simple_strict, red=red, known=known)
            if ui.bimi_in_list else {},
            # in the list a row names who sent the mail: no picture of whom one's own mail went to
            "faces": faces_for(s, [m for m, _, _ in messages], ui.simple_strict, red=red, known=known, sent=False)
            if ui.contact_photos and ui.contact_photos_in_list else {},
            "acc_colors": (acc_colors := account_colors(s, config)),
            "row_acc": _row_accounts(s, [m.id for m, loc, _ in messages if loc is None],
                                     {a.id: i for i, a in enumerate(config.accounts)}) if acc_colors else {},
            "any_writable": any(a.mode == "read_write" for a in config.accounts),
            "writable_ids": {a.id for a in config.accounts if a.mode == "read_write"},
            "messages": messages,
            "lookalike_ids": red,
            "known_orgs": known,
            "has_more": has_more,
            "page": page,
            "title": title,
            "view": view,
            "current_folder": current_folder,
            "trash_job": request.app.state.actions.trash.job(current_folder.id) if current_folder else None,
            "q": q,
            "scopable": scopable,
            "hl_terms": hl_terms,
            # sidebar highlight follows what the list shows: a search "everywhere"
            # marks "All messages" (or the saved search), not the folder it came from
            "active_view": "all" if search_all else (None if current_folder else view),
            "active_folder_id": None if search_all or not current_folder else current_folder.id,
            "search_all": search_all,
            "base": base,
            "url": _url,
            "pane": pane,
            "selected_id": selected.id if selected else None,
            "deleted_count": s.scalar(select(func.count(Message.id)).where(search.deleted_for_me())),
            "upload_count": s.scalar(select(func.count(Message.id)).where(search.uploaded_by_me())),
            "shuttle_new": (drop_mod.waiting(s) if config.drop.enabled and "shuttle" not in side_hidden
                            and drop_mod.why_not(config, getattr(request.state, "auth_mode", "none")) is None else None),
            "contacts_unseen": (None if "contacts" in side_hidden
                                else _contacts_unseen(s, [a.id for a in config.accounts])),
            "birthday_hint": birthdaysweb.hint_for(s, ui.language),
            # "Hochgeladen" hidden: no upload button and no dropping files on the window either
            "upload_enabled": config.upload.enabled and "uploads" not in side_hidden,
            "upload_only": upload_only(config),
            "light": (ui.view == "simple" and ui.simple_traffic_light) or ui.light_in_expert,
            "upload_retention": upload_retention(s, config),
            "compose_counts": composeweb.counts(s) if config.sending_accounts else None,
            "search_errors": search_errors,
            "search_hints": [] if special else parsed.hints,
            "search_chips": [] if special else searchweb.chips(q.strip(), acc_names),
            "search_words": searchweb.words(q.strip()),
            "ways_out": ways_out, "count_max": searchweb.COUNT_MAX,
            "total": total,
            "special": special, "saved": saved, "error": error, **extra,
        })


def _tag_chips(tag_list: list, flt: search.TagFilter) -> list[dict]:
    """The active filter, one entry per tag. A tag deleted meanwhile stays visible as
    such: dropping it silently would suddenly show the whole folder."""
    known = {t.id: t for t, _ in tag_list}
    chips = [{"name": known[i].name if i in known else None, "color": known[i].color if i in known else None,
              "untagged": False, "rest": flt.without(i).params} for i in flt.ids]
    if flt.untagged:
        chips.append({"name": None, "color": None, "untagged": True, "rest": flt.without("none").params})
    return chips


@app.get("/mail/tags", response_class=HTMLResponse)
def mail_tags(request: Request, view: str = "inbox", folder: int | None = None, q: str = "",
              scope: str = "", tags: str = "", match: str = ""):
    """The list behind "Tags ▾": every tag with its number of mails in this view (before
    the filter). Asked for when it is opened, so the mail page does not pay for it."""
    config: AppConfig = request.app.state.config
    flt = search.TagFilter.parse(tags, match)
    with _session(request) as s:
        current = s.get(Folder, folder) if folder else None
        if folder and current is None:
            raise HTTPException(404, "folder not found")
        if q.strip() and scope == "all":
            view, current = "all", None
        stmt, _, _, _ = _list_base(s, view, current, q.strip(), request.app.state.dialect,
                                   [a.id for a in config.accounts])
        ids = stmt.with_only_columns(Message.id).distinct().subquery()
        counts = view_tag_counts(s, stmt)
        tagged = select(MessageTag.message_id).join(Tag, Tag.id == MessageTag.tag_id)
        untagged = s.scalar(select(func.count()).select_from(ids).where(ids.c.id.not_in(tagged))) or 0
        rows = side_tags([(t, counts.get(t.id, 0)) for t in s.scalars(select(Tag))], "count", set())["rows"]
        return templates.TemplateResponse(request, "_tagfilter.html", {
            "ui": effective_ui(s, config), "rows": rows, "untagged": untagged, "flt": flt, "search_from": TAG_TOP})


@app.get("/mail/suggest")
def mail_suggest(request: Request, t: str = "", longer: str = ""):
    """Suggestions for the word being typed into the search."""
    config: AppConfig = request.app.state.config
    with _session(request) as s:
        ui = effective_ui(s, config)
        rows = searchweb.suggest(s, t, longer[:100].strip(), ui.view != "simple",
                                 {a.id.lower(): a.name for a in config.accounts}, datetime.now().date())
        for r in rows:       # names and addresses are not translated
            if not r.pop("plain", False):
                r["detail"] = translate(r["detail"], ui.language)
        return {"suggestions": rows}


@app.get("/mail/filter", response_class=HTMLResponse)
def mail_filter(request: Request, q: str = ""):
    """The form behind the filter button, filled with what the search already says."""
    config: AppConfig = request.app.state.config
    with _session(request) as s:
        ui = effective_ui(s, config)
        return templates.TemplateResponse(request, "_searchfilter.html", {
            "ui": ui, "v": searchweb.form_values(q), "accounts": config.accounts,
            "tags": s.scalars(select(Tag.name).order_by(func.lower(Tag.name))).all(), "results": searchweb.RESULTS})


@app.get("/mail/query")
def mail_query(request: Request, q: str = "") -> dict:
    """The search with the fields of the filter form written into it."""
    return {"q": searchweb.form_query(q, dict(request.query_params))}


@app.get("/mail/stamp")
def mail_stamp(request: Request) -> dict:
    """Cheap change marker for the open mail page: new messages, finished
    syncs (moves, flags, deletions) and actions. The page polls it and only
    reloads the list when it changed."""
    with _session(request) as s:
        parts = (s.scalar(select(func.max(Message.id))), s.scalar(select(func.max(Location.id))),
                 s.scalar(select(func.max(SyncRun.id))), s.scalar(select(func.max(SyncRun.finished_at))),
                 s.scalar(select(func.max(Action.id))),
                 # tags changed elsewhere (e.g. by an AI program over MCP)
                 s.scalar(select(func.count()).select_from(MessageTag)),
                 s.scalar(select(func.max(MessageTag.created_at))))
        # the outbox: every change of a state has its time
        box = f"{s.scalar(select(func.max(Outgoing.id)))}|{s.scalar(select(func.max(Outgoing.updated_at)))}"
    return {"stamp": "|".join(str(x) for x in parts) + "|" + box, "outbox": box}


BIMI_CSP = "default-src 'none'; style-src 'unsafe-inline'; sandbox"


@app.get("/bimi/{digest}.svg")
def bimi_svg(request: Request, digest: str):
    """A cleaned BIMI logo, addressed by its hash (see bimilogo.py)."""
    from ..models import BimiLogo
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise HTTPException(404)
    with _session(request) as s:
        svg = s.scalar(select(BimiLogo.svg).where(BimiLogo.sha256 == digest, BimiLogo.status == "ok").limit(1))
    if not svg:
        raise HTTPException(404)
    return Response(svg.encode("utf-8"), media_type="image/svg+xml", headers={
        "Content-Security-Policy": BIMI_CSP, "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=604800, immutable",
        "Content-Disposition": "inline; filename=logo.svg"})


@app.get("/messages/{message_id}/pane", response_class=HTMLResponse)
def message_pane(request: Request, message_id: int, tab: str = "message", loc: int | None = None):
    if tab not in dict(TABS):
        tab = "message"
    remote = _remote_count(request, message_id, tab if tab in dict(TABS) else "message")
    with _session(request) as s:
        msg = _message_or_404(s, message_id)
        p = _pane_context(request, s, msg, tab, loc, remote)
        return templates.TemplateResponse(request, "_pane.html", {"p": p, "ui": p["ui"]})


def _links_usable(ui) -> bool:
    return ui.view == "simple" or not ui.expert_links_off


def _link_problems(data: dict, u: str) -> tuple[list[tuple[str, dict]], str | None]:
    """(what is suspicious about this link, its host in xn-- form if it has special characters),
    from the stored check of the mail's links."""
    from ..analysis.indicators import shown_domain
    from ..textnorm import browser_host, u_label
    host = browser_host(u)[0] or ""   # what the browser will open, not what Python's parser reads
    same = [l for l in data.get("links") or [] if l.get("href") == u[:500]]
    # the same address may be linked twice, once under a misleading text
    link = next((l for l in same if l.get("findings")), same[0] if same else {})
    findings = link.get("findings") or []
    levels = link.get("levels") or ["high"] * len(findings)     # stored before 1.9: no levels
    problems = [(verdict_plain(f, lv), {}) for f, lv in zip(findings, levels)]
    # behind a gateway's link protection the browser ends up at the original target (K38)
    target = (browser_host(link["original"])[0] or host) if link.get("original") else host
    if link.get("text") and link["text"].strip() and target:
        shown = shown_domain(link["text"])
        if shown and shown.lower() != target and not target.endswith("." + shown.lower()):
            problems.insert(0, ("Der Link zeigt „{shown}“ an, führt aber zu {host}.",
                                {"shown": shown, "host": u_label(target)}))
    if link.get("original"):
        problems.append(("Der Link läuft über den Link-Schutz eines Mail-Gateways und führt dann zu {target}.",
                         {"target": u_label(target)}))
    return problems, host if "xn--" in host else None


def _direct_links(request: Request, s: Session, msg: Message, ui, encrypted: bool):
    """Which links open without the question: a function address → yes/no (Settings → Links in mails)."""
    from ..textnorm import browser_host

    def usable(u: str) -> bool:
        host, scheme = browser_host(u)
        return scheme == "mailto" or (scheme in ("http", "https") and bool(host))

    def never(_u: str) -> bool:
        return False
    if ui.link_confirm == "off":
        return usable
    if ui.link_confirm == "all" and not (ui.link_contacts_direct and trusted(s, msg)):
        return never
    # only what was checked and found harmless: not in decrypted mails (their links are not
    # analysed), not before the analysis is done, never in a mail with a red traffic light
    ind = latest_results(s, msg.id).get("indicators")
    data = ind.result if ind is not None and isinstance(ind.result, dict) else {}
    if encrypted or msg.analysis_version < PIPELINE_VERSION or not data:
        return never
    findings = data.get("findings") or []
    links = data.get("links") or []
    if verdict_of(s, msg, findings, pending=False, strict=ui.simple_strict, known_senders=False).level == "red":
        return never
    # a finding about links that belongs to none of them (text put in by CSS): any could be meant
    known = {f for l in links for f in l.get("findings") or []}
    if any(f.get("area") == "link" and f.get("level") != "info" and f.get("title") not in known for f in findings):
        return never
    checked = {l.get("href") for l in links}
    own = (request.url.hostname or "").lower()

    def harmless(u: str) -> bool:
        if len(u) >= 500 or u not in checked or not usable(u) or browser_host(u)[0] == own:
            return False
        problems, special = _link_problems(data, u)
        return not problems and not special
    return harmless


@app.get("/messages/{message_id}/body", response_class=HTMLResponse)
def message_body(request: Request, message_id: int, remote: int = 0):
    """The message body for the sandboxed iframe. Links first show where they really lead
    (/go) or open directly, as set; in the expert view they may do nothing at all."""
    with _session(request) as s:
        msg = _message_or_404(s, message_id)
        raw = request.app.state.store.get(msg.sha256)
        raw, opened = e2eview.display_raw(s, request, msg, raw)
        ui = effective_ui(s, request.app.state.config)
        links = _links_usable(ui)
        rule = {"direct": _direct_links(request, s, msg, ui, opened.state != "plain")} if links else {}
    if opened.is_open:
        remote = 0                       # decrypted content never loads anything (EFAIL)
    body = extract_body(raw)
    go = f"/go?m={message_id}&r={int(bool(remote))}&u=" if links else None
    if body.html:
        clean, _ = sanitize_html(body.html, body.inline_images, go_prefix=go, **rule)
        page = render_frame(clean, same_frame=bool(go))
    else:
        page = render_plain(body.text or "", go_prefix=go, theme=ui.theme, **rule)
    return HTMLResponse(page, headers={"Content-Security-Policy": frame_csp(bool(remote), links)})


@app.get("/go")       # no response_class: the JSON answer is never a page
def go_link(request: Request, m: int, u: str, r: int = 0):
    """Where a link of the mail really leads. As JSON for the app's dialog; as a page inside
    the message frame where the app cannot catch the click (WebKit) or without scripts."""
    from ..textnorm import browser_host
    with _session(request) as s:
        msg = _message_or_404(s, m)
        raw = request.app.state.store.get(msg.sha256)
        raw, _opened = e2eview.display_raw(s, request, msg, raw)
        ind = latest_results(s, m).get("indicators")
        ui = effective_ui(s, request.app.state.config)
    data = ind.result if ind is not None and isinstance(ind.result, dict) else {}
    body = extract_body(raw)
    import html as _html
    in_mail = u in _html.unescape(body.html or "") or u in (body.text or "")
    host, scheme = browser_host(u)
    host = host or ""
    try:
        shown_host = host.encode("ascii").decode("idna") if "xn--" in host else host
    except UnicodeError:
        shown_host = host
    problems, special = _link_problems(data, u)
    openable = in_mail and scheme in ("http", "https", "mailto")
    if _wants_json(request):
        def tr(text: str, **params) -> str:
            return translate(text, ui.language, **params)
        warnings = [tr(text, **params) for text, params in problems]
        if special:
            warnings.insert(0, tr("Achtung: Die Adresse enthält Sonderzeichen, die bekannten Buchstaben zum "
                                  "Verwechseln ähnlich sehen.") + " " + special)
        if not in_mail:
            warnings.append(tr("Dieser Link steht nicht in der Mail – er wird nicht geöffnet."))
        return JSONResponse({"url": u, "host": u[7:].split("?")[0] if scheme == "mailto" else shown_host or u,
                             "mail": scheme == "mailto", "problems": warnings, "openable": openable})
    return templates.TemplateResponse(request, "go.html", {
        "ui": ui, "url": u, "host": shown_host, "punycode": special,
        "scheme": scheme, "problems": problems, "openable": openable, "in_mail": in_mail,
        "back": f"/messages/{m}/body" + ("?remote=1" if r else ""),
    }, headers={"Content-Security-Policy": GO_CSP})


def _mail_back(value) -> str:
    """Back to the mail page a form came from: only its parameters are taken over."""
    path, _, query = str(value or "").partition("?")
    args = parse_qsl(query, keep_blank_values=True) if path == "/mail" else []
    return "/mail?" + urlencode(args) if args else "/mail"


@app.post("/settings/view")
async def toggle_view(request: Request):
    """Quick switch: simple ↔ expert view."""
    form = await request.form()
    back = _mail_back(form.get("back"))
    config: AppConfig = request.app.state.config
    with session_scope(request.app.state.factory) as s:
        ui = effective_ui(s, config)
        save_ui(s, config, {**ui.model_dump(), "view": "expert" if ui.view == "simple" else "simple"})
    return RedirectResponse(back, status_code=303)


REPORT_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"


@app.get("/messages/{message_id}/report", response_class=HTMLResponse)
def message_report(request: Request, message_id: int, download: int = 0):
    """Self-contained analysis report (one HTML file, prints nicely as PDF) –
    to pass on or report. Never contains the message body."""
    import hashlib
    with _session(request) as s:
        msg = _message_or_404(s, message_id)
        raw = request.app.state.store.get(msg.sha256)
        ui = effective_ui(s, request.app.state.config)
        results = latest_results(s, msg.id)
        ind = results.get("indicators")
        data = ind.result if ind is not None and isinstance(ind.result, dict) else {}
        v = verdict_of(s, msg, data.get("findings") or [], pending=msg.analysis_version < PIPELINE_VERSION,
                       strict=ui.simple_strict, known_senders=False)
        headers = raw_headers(raw)
        by_name: dict[str, list[str]] = {}
        for name, value in headers:
            by_name.setdefault(name.lower(), []).append(decode_header_value(value))
        attachments = [{"name": p_.filename or p_.content_type, "type": p_.content_type, "size": p_.size,
                        "sha256": hashlib.sha256(p_.payload()).hexdigest() if p_.size <= 50_000_000 else None}
                       for p_ in mime_parts(raw) if p_.is_attachment]
        page = templates.get_template("report.html").render({
            "request": request, "ui": ui, "m": msg, "v": v, "R": results, "data": data,
            "key_headers": [(n, by_name[n]) for n in KEY_HEADERS if n in by_name],
            "raw_header_text": parsed_header_text(raw),
            "attachments": attachments, "version": __version__, "now": utcnow(),
        })
    headers_out = {"Content-Security-Policy": REPORT_CSP}
    if download:
        stamp = (msg.date or msg.first_seen_at or utcnow()).strftime("%Y-%m-%d")
        headers_out["Content-Disposition"] = content_disposition(f"mail-analyse-{stamp}-{msg.id}.html")
    return HTMLResponse(page, headers=headers_out)


@app.get("/messages/{message_id}/raw")
def message_raw(request: Request, message_id: int, download: int = 0):
    with _session(request) as s:
        msg = _message_or_404(s, message_id)
        raw = request.app.state.store.get(msg.sha256)
    if download:
        return Response(raw, media_type="message/rfc822", headers={
            "Content-Disposition": content_disposition(f"{msg.sha256[:16]}.eml")})
    return Response(raw, media_type="text/plain; charset=utf-8")


@app.get("/messages/{message_id}/parts/{path}")
def message_part(request: Request, message_id: int, path: str):
    with _session(request) as s:
        msg = _message_or_404(s, message_id)
        raw = request.app.state.store.get(msg.sha256)
        if path.startswith("e"):         # a part of the decrypted mail
            raw, opened = e2eview.display_raw(s, request, msg, raw)
            if not opened.is_open:
                raise HTTPException(404, "part not found")
            path = path[1:]
    part = next((p for p in mime_parts(raw) if p.path == path), None)
    if part is None:
        raise HTTPException(404, "part not found")
    # Always a download, never rendered inline by the browser.
    return Response(part.payload(), media_type="application/octet-stream",
                    headers={"Content-Disposition": content_disposition(part.filename or f"part-{path}.bin")})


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
        configured = {a.id for a in config.accounts}
        orphans = []
        for acc in s.scalars(select(Account).order_by(Account.id)):
            if acc.id in configured:
                continue
            n = s.scalar(select(func.count(func.distinct(Location.message_id)))
                         .join(Folder, Location.folder_id == Folder.id)
                         .where(Folder.account_id == acc.id)) or 0
            archives = s.scalar(select(func.count()).select_from(BackupState)
                                .where(BackupState.account_id == acc.id)) or 0
            orphans.append({"db": acc, "messages": n, "archives": archives})
        retry_pending = {k[len(RETRY_PREFIX):] for k in s.scalars(
            select(Setting.key).where(Setting.key.like(RETRY_PREFIX + "%")))}
        return templates.TemplateResponse(request, "status.html", {
            "ui": effective_ui(s, config), "accounts": accounts, "runs": runs,
            "orphans": orphans, "retry_pending": retry_pending,
            "backup_can_purge": bool(orphans) and accountsweb.backup_can_purge(request, s),
            "total_messages": s.scalar(select(func.count()).select_from(Message)),
            "analysis_pending": s.scalar(select(func.count()).select_from(Message).where(
                Message.analysis_version < PIPELINE_VERSION)),
            "analysis_enabled": config.analysis.enabled,
            **_backup_part(request, s),
            "compose_counts": composeweb.counts(s) if config.sending_accounts else None,
            "auth": authweb.status_info(request),
            # stored passwords exist but the key does not fit: say so instead of "none" (SR5 E5-14)
            "secrets_unreadable": sorted(appconfig.UNREADABLE) if authweb.is_admin(request) else [],
        })


def _backup_part(request: Request, s: Session) -> dict:
    """What the backup section of the status page shows (also when it is fetched on its own)."""
    config: AppConfig = request.app.state.config
    admin = authweb.is_admin(request)
    return {"backup_enabled": config.backup.enabled, "backup": _backup_overview(s, config),
            "bstate": backup_state(request, fresh=True) if admin else None,
            "stand": datetime.now().astimezone().strftime("%H:%M:%S")}


@app.get("/status/backup", response_class=HTMLResponse)
def status_backup(request: Request):
    """The backup section alone: the status page fetches it again by itself (app.js)."""
    config: AppConfig = request.app.state.config
    with _session(request) as s:
        return templates.TemplateResponse(request, "_status_backup.html", {
            "ui": effective_ui(s, config), **_backup_part(request, s)}, headers={"Cache-Control": "no-store"})


BACKUP_STATE_SECONDS = 60.0


def backup_state(request: Request, fresh: bool = False) -> dict | None:
    """The state of all backups for the dot at the Status icon (backupstate.summary) – admins
    only, worked out at most once a minute for all of them."""
    if not authweb.is_admin(request):
        return None
    app_, factory = request.app, request.app.state.factory
    cached = getattr(app_.state, "backup_state_cache", None)
    if not fresh and cached and cached[1] is factory and time.monotonic() - cached[0] < BACKUP_STATE_SECONDS:
        return cached[2]
    try:
        with tenancy.system(), factory() as s:
            data = backupstate.summary(s, app_.state.config)
    except Exception:           # a dot in the menu never breaks a page
        logging.getLogger("mailanalyzer.web").exception("working out the state of the backups failed")
        return None
    app_.state.backup_state_cache = (time.monotonic(), factory, data)
    return data


templates.env.globals["backup_state"] = backup_state


def shuttle_nav(request: Request) -> int | None:
    """For the Shuttle link in the top bar: how many transfers wait for me – None where the
    installation offers no Shuttle (no link then)."""
    config = getattr(request.app.state, "config", None)
    if config is None or drop_mod.why_not(config, getattr(request.state, "auth_mode", "none")) is not None:
        return None
    uid = getattr(request.state, "user_id", None)
    try:
        with request.app.state.factory() as s:
            if uid:
                with tenancy.as_user(uid):
                    return drop_mod.waiting(s)
            return drop_mod.waiting(s)
    except Exception:           # a number in the menu never breaks a page
        logging.getLogger("mailanalyzer.web").exception("counting the waiting transfers failed")
        return 0


templates.env.globals["shuttle_nav"] = shuttle_nav


def _parse_ts(value) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _backup_overview(s: Session, config: AppConfig) -> dict:
    """Backup section of the status page: per-account summary, the service's
    heartbeat/last run, the last verification and warnings."""
    rows = list(s.scalars(select(BackupState).order_by(BackupState.account_id, BackupState.period)))
    per_acc: dict[str, dict] = {}
    for b in rows:
        a = per_acc.setdefault(b.account_id, {"account": b.account_id, "archives": 0, "messages": 0,
                                              "size": 0, "written_at": None, "rows": []})
        a["archives"] += 1
        a["messages"] += b.message_count
        a["size"] += b.archive_size or 0
        written = _parse_ts(b.written_at.isoformat()) if b.written_at else None
        if written and (a["written_at"] is None or written > a["written_at"]):
            a["written_at"] = written
        a["rows"].append(b)
    names = {a.id: a.display_name for a in config.accounts}
    for a in per_acc.values():
        a["name"] = names.get(a["account"], a["account"])

    def setting(key):
        row = s.get(Setting, key)
        return dict(row.value) if row and row.value else {}

    status, verify = setting(BACKUP_STATUS), setting(BACKUP_VERIFY)
    for k in ("heartbeat_at", "started_at", "finished_at", "last_success_at", "next_run_at"):
        status[k] = _parse_ts(status.get(k))
    verify["at"] = _parse_ts(verify.get("at"))
    request_row = s.get(Setting, BACKUP_REQUEST)
    host_dir = os.environ.get("MA_BACKUP_DIR", "")
    now = utcnow()
    warnings: list[str | tuple[str, str]] = []      # a pair: (mailbox, what went wrong with it)
    if config.backup.enabled:
        beat = status.get("heartbeat_at")
        if status.get("not_started"):
            warnings.append("Backup-Dienst nicht gestartet: " + str(status["not_started"]))
        elif beat is None or now - beat > timedelta(minutes=10):
            warnings.append("Der Backup-Dienst meldet sich nicht. Läuft der Container? "
                            "(COMPOSE_PROFILES=backup in .env, dann docker compose up -d)")
        if "\\" in host_dir:
            warnings.append("MA_BACKUP_DIR enthält einen Backslash. Docker legt dann einen Ordner mit "
                            "Backslash im Namen an statt den gemeinten. Pfad in .env in Anführungszeichen "
                            "und ohne \\ schreiben.")
        failed = dict((status.get("stats") or {}).get("failed") or {})
        full_failed = failed.pop(fullbackup_mod.DIR, None)
        if full_failed:
            warnings.append(("Vollbackup der Installation", str(full_failed)))
        if status.get("ok") is False and failed:      # the other mailboxes were saved: one line each
            warnings.append("Beim letzten Backup-Lauf wurden nicht alle Postfächer gesichert:")
            warnings += [(names.get(a, a), str(e)) for a, e in sorted(failed.items())]
        elif full_failed:
            pass
        elif status.get("ok") is False:
            warnings.append("Letzter Backup-Lauf fehlgeschlagen: " + str(status.get("error") or ""))
        last_ok = status.get("last_success_at")
        if rows and last_ok and now - last_ok > timedelta(hours=26):
            warnings.append("Das letzte erfolgreiche Backup ist älter als einen Tag.")
        if verify.get("ok") is False:
            warnings.append("Die letzte Backup-Prüfung hat Fehler gefunden (Details unten).")
    refill = setting(backup_mod.REFILL_KEY)
    for k in ("at", "finished_at"):
        refill[k] = _parse_ts(refill.get(k))
    from ..sync import REFETCH_KEY
    again = setting(REFETCH_KEY)
    done = [v for v in (again.get("done") or {}).values() if isinstance(v, dict)]
    refill["server"] = {"waiting": len(again.get("accounts") or []), "mailboxes": len(done),
                        "fetched": sum(int(v.get("fetched") or 0) for v in done),
                        "differs": sum(int(v.get("differs") or 0) for v in done),
                        "gone": sum(int(v.get("gone") or 0) for v in done)}
    full = setting(fullbackup_mod.STATUS_KEY)
    last = dict(full.get("last") or {})
    last["at"] = _parse_ts(last.get("at"))
    check = dict(full.get("check") or {})
    check["at"] = _parse_ts(check.get("at"))
    full_on = bool(config.backup.enabled and config.backup.full)
    if full_on and not config.backup.full_password() and not full_failed:
        warnings.append(("Vollbackup der Installation", fullbackup_mod.NO_PASSWORD))
    if full_on and last.get("at") and now - last["at"] > timedelta(hours=50):
        warnings.append("Das letzte Vollbackup der Installation ist älter als 2 Tage.")
    return {
        "auto_check": bool(config.backup.check_after_run),
        "auto_test": bool(config.backup.restore_test_after_run),
        "contacts": list((setting(backup_mod.VERIFY_KEY) or {}).get("contacts") or []),
        "full": {"on": full_on, "last": last, "check": check, "count": int(full.get("count") or 0),
                 "test": {**dict(full.get("restore_test") or {}),
                          "at": _parse_ts((full.get("restore_test") or {}).get("at"))}},
        "refill": refill,
        "verified": {k: _parse_ts((v or {}).get("at")) for k, v in setting(backup_mod.VERIFIED_KEY).items()},
        "accounts": list(per_acc.values()),
        "total": {"archives": len(rows), "messages": sum(a["messages"] for a in per_acc.values()),
                  "size": sum(a["size"] for a in per_acc.values())},
        "status": status, "verify": verify,
        "pending": (request_row.value or {}).get("kind") if request_row else None,
        "host_dir": host_dir,
        "in_cloud": in_cloud_folder(host_dir),
        "warnings": warnings,
    }


# path parts of folders that a sync client keeps in the cloud (macOS, Windows, Linux)
CLOUD_FOLDER_PARTS = ("mobile documents/com~apple~clouddocs", "library/cloudstorage/", "onedrive", "dropbox",
                      "google drive", "googledrive", "nextcloud", "owncloud", "pcloud", "megasync", "seadrive")


def in_cloud_folder(host_dir: str) -> bool:
    """Whether the backup folder on the host lies in a synchronised cloud folder."""
    path = (host_dir or "").replace("\\", "/").lower()
    return any(part in path for part in CLOUD_FOLDER_PARTS)


@app.post("/settings/threads")
async def toggle_threads(request: Request):
    """Quick switch in the list header: conversations on/off."""
    form = await request.form()
    back = _mail_back(form.get("back"))
    config: AppConfig = request.app.state.config
    with session_scope(request.app.state.factory) as s:
        ui = effective_ui(s, config)
        save_ui(s, config, {**ui.model_dump(), "threads": not ui.threads})
    return RedirectResponse(back, status_code=303)


@app.post("/settings/sidebar")
async def sidebar_hide(request: Request) -> dict:
    """Context menu of a sidebar entry: hide it (shown again under Settings → Display)."""
    try:
        data = await request.json()
    except ValueError:              # no JSON at all: a bad request, not an error of the app
        data = None
    item = data.get("item") if isinstance(data, dict) else None
    config: AppConfig = request.app.state.config
    if item not in sidebar_offered(config):
        raise HTTPException(400, "unknown sidebar entry")
    with session_scope(request.app.state.factory) as s:
        ui = effective_ui(s, config)
        save_ui(s, config, {**ui.model_dump(), "sidebar_hidden": [*ui.sidebar_hidden, item]})
    return {"ok": True}


@app.post("/backup/request")
async def backup_request(request: Request):
    """Ask the backup service for a run now or a restore test (see backup.serve)."""
    gate = authweb.require_admin(request)
    if gate is not None:
        return gate
    form = await request.form()
    kind = form.get("kind")
    if kind not in ("run", "verify", "refill", "restoretest"):
        raise HTTPException(400, "unknown request")
    if not request.app.state.config.backup.enabled:
        raise HTTPException(400, "backup disabled")
    with session_scope(request.app.state.factory) as s:
        row = s.get(Setting, BACKUP_REQUEST) or Setting(key=BACKUP_REQUEST)
        row.value = {"kind": kind, "requested_at": utcnow().isoformat()}
        row.updated_at = utcnow()
        s.add(row)
    return RedirectResponse("/status#backup", status_code=303)


def _backup_offloaded(s: Session, config: AppConfig, request: Request) -> int:
    """Number of archives that lie only in the cloud, for the hint in the settings: admins only, and
    only until one of them has said "understood"."""
    if not config.backup.enabled or not authweb.is_admin(request):
        return 0
    seen = s.get(Setting, backup_mod.CLOUD_HINT_KEY)
    if seen is not None and (seen.value or {}).get("seen"):
        return 0
    status = s.get(Setting, BACKUP_STATUS)
    try:
        return max(0, int((status.value or {}).get("offloaded") or 0)) if status else 0
    except (TypeError, ValueError):
        return 0


@app.post("/backup/cloud-hint")
async def backup_cloud_hint(request: Request):
    """"Understood": the hint about archives that lie only in the cloud is not shown again."""
    gate = authweb.require_admin(request)
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        row = s.get(Setting, backup_mod.CLOUD_HINT_KEY) or Setting(key=backup_mod.CLOUD_HINT_KEY)
        row.value = {"seen": True, "at": utcnow().isoformat()}
        row.updated_at = utcnow()
        s.add(row)
    return RedirectResponse("/settings?tab=backup", status_code=303)


# ------------------------------------------------------------------- stats
@app.get("/stats", response_class=HTMLResponse)
async def stats_page(request: Request, days: int = 90, account: str = "", group: str = "org",
                     min: int = Query(3, ge=1, le=1000), sort: str = "count"):
    from .. import dashboard
    from .. import stats as stats_mod
    config: AppConfig = request.app.state.config
    if days not in (7, 30, 90, 365, 0):
        days = 90
    group = group if group in ("org", "domain") else "org"
    sort = sort if sort in ("count", "fail", "none", "risk") else "count"
    dash = await run_in_threadpool(dashboard.cached, request.app.state.factory, days, account)
    with _session(request) as s:
        report = stats_mod.build(s, days, account, group, min, sort)
        months = report.months
        peak = max((sum(c.values()) for _, c in months), default=0)
        return templates.TemplateResponse(request, "stats.html", {
            "ui": effective_ui(s, config), "r": report, "peak": peak, "d": dash, **dashboard.rows(dash),
            "f": {"days": days, "account": account, "group": group, "min": min, "sort": sort},
            "accounts": config.accounts, "buckets": stats_mod.DMARC_BUCKETS,
            "account_names": {a.id: a.display_name for a in config.accounts},
        })


# ----------------------------------------------------------------- compare
def _compare_side(request: Request, s: Session, msg: Message) -> dict:
    raw = request.app.state.store.get(msg.sha256)
    headers = raw_headers(raw)
    results = latest_results(s, msg.id)
    prov = {}
    if "auth_results" in results and results["auth_results"].result:
        prov = results["auth_results"].result.get("provider", {}) or {}
    dkim = results["dkim"].result.get("signatures", []) if "dkim" in results and results["dkim"].result else []
    hops = results["received"].result.get("hops", []) if "received" in results and results["received"].result else []
    keyed: dict[tuple[str, int], str] = {}
    order: list[tuple[str, int]] = []
    seen: dict[str, int] = {}
    for name, value in headers:
        low = name.lower()
        n = seen.get(low, 0)
        seen[low] = n + 1
        keyed[(low, n)] = decode_header_value(value)
        order.append((low, n))
    return {"msg": msg, "keyed": keyed, "order": order, "names": [n for n, _ in headers],
            "own": {m: (results[m].status if m in results else None)
                    for m in ("dkim", "spf", "dmarc", "arc", "bimi", "indicators")},
            "prov": prov, "dkim": dkim, "hops": hops,
            "parts": [(p.content_type, p.filename) for p in mime_parts(raw)]}


@app.get("/compare", response_class=HTMLResponse)
def compare(request: Request, a: int, b: int):
    config: AppConfig = request.app.state.config
    with _session(request) as s:
        A = _compare_side(request, s, _message_or_404(s, a))
        B = _compare_side(request, s, _message_or_404(s, b))
        rows = []
        keys = A["order"] + [k for k in B["order"] if k not in A["keyed"]]
        for key in keys:
            va, vb = A["keyed"].get(key), B["keyed"].get(key)
            state = ("same" if va == vb else "only-a" if vb is None else "only-b" if va is None
                     else "diff")
            rows.append({"name": key[0], "n": key[1], "a": va, "b": vb, "state": state})
        names_a, names_b = set(A["keyed"]), set(B["keyed"])
        return templates.TemplateResponse(request, "compare.html", {
            "ui": effective_ui(s, config), "A": A, "B": B, "rows": rows,
            "stats": {"same": sum(r["state"] == "same" for r in rows),
                      "diff": sum(r["state"] == "diff" for r in rows),
                      "only": sum(r["state"] in ("only-a", "only-b") for r in rows)},
            "same_order": A["names"] == B["names"],
            "shared_names": len({k[0] for k in names_a} & {k[0] for k in names_b}),
        })


@app.post("/accounts/{account_id}/retry")
def retry_account(request: Request, account_id: str):
    """Ask the worker to try a paused account again (see worker.account_loop)."""
    config: AppConfig = request.app.state.config
    if config.account(account_id) is None:
        raise HTTPException(404, "unknown account")
    with session_scope(request.app.state.factory) as s:
        key = RETRY_PREFIX + account_id
        row = s.get(Setting, key) or Setting(key=key)
        row.value = {"requested_at": utcnow().isoformat()}
        row.updated_at = utcnow()
        s.add(row)
    return RedirectResponse("/status", status_code=303)


# ------------------------------------------------------------ upload/analyze
def _store_upload(request: Request, raw: bytes, filename: str | None) -> int:
    """Store one uploaded mail. The same mail uploaded twice at the same time:
    one insert wins, the other one runs again and finds it."""
    from sqlalchemy.exc import IntegrityError, OperationalError
    for attempt in range(3):
        try:
            return _store_upload_once(request, raw, filename)
        except (IntegrityError, OperationalError):
            if attempt == 2:
                raise
            time.sleep(0.2 * (attempt + 1))
    raise AssertionError("unreachable")


def _store_upload_once(request: Request, raw: bytes, filename: str | None) -> int:
    store: RawStore = request.app.state.store
    sha = store.put(raw)
    now = utcnow()
    with session_scope(request.app.state.factory) as s:
        msg = s.scalar(select(Message).where(Message.sha256 == sha).execution_options(all_users=True))
        if msg is None:
            sm = summarize(raw)
            msg = Message(sha256=sha, size=len(raw), source="upload",
                          message_id=sm.message_id or None, subject=sm.subject or None,
                          from_name=sm.from_name or None, from_addr=sm.from_addr or None,
                          to_addrs=sm.to_addrs or None, date=sm.date,
                          has_attachments=sm.has_attachments, attachment_names=sm.attachment_names,
                          snippet=sm.snippet or None,
                          body_text=body_text(raw), thread_key=key_from_raw(raw),
                          first_seen_at=now)
            add_message(s, msg, tenancy.owner_default())
        else:
            grant(s, tenancy.owner_default(), msg.id)
        st = state_of(s, tenancy.owner_default(), msg.id)    # the upload is this user's, the content shared
        st.uploaded_at, st.upload_name = now, (filename or "")[:500] or None
        s.add(Event(message_id=msg.id, type="uploaded", details={"filename": filename},
                    owner_id=tenancy.owner_default(), created_at=now))
        return msg.id


SYNC_ANALYZE = 10   # analyse at most this many uploads right away, the rest in the background


def _analyze(request: Request, message_id: int, full: bool = False) -> None:
    """Analyse a mail the user has (checked by the caller). The results are
    stored once for everybody who has it, so this is system work – as in the
    worker; the contact check then runs for each of its owners (SR5 A5-05)."""
    with tenancy.system():
        request.app.state.runner.analyze_message(message_id, full)


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def _import_file(request: Request, name: str, source, limit: int) -> tuple[list[int], list[str]]:
    """Store and analyse the mails of one uploaded file as they come out of
    it – a zip is read member by member, not unpacked into memory at once."""
    ids, errors = [], []
    for x in importing.iter_upload(name, source, limit * 4, max_member=limit):
        if isinstance(x, str):
            errors.append(x)
            continue
        mid = _store_upload(request, x.raw, x.name)
        if len(ids) < SYNC_ANALYZE:
            _analyze(request, mid)
        ids.append(mid)
    return ids, errors


async def _import(request: Request, items) -> list[int]:
    ids = []
    for item in items:
        mid = await run_in_threadpool(_store_upload, request, item.raw, item.name)
        if len(ids) < SYNC_ANALYZE:
            await run_in_threadpool(_analyze, request, mid)
        ids.append(mid)
    return ids


@app.post("/upload")
async def upload(request: Request, files: list[UploadFile] = File(...)):
    config: AppConfig = request.app.state.config
    if not config.upload.enabled:
        raise HTTPException(404, "upload disabled")
    limit = config.upload.max_size_mb * 1024 * 1024
    ids: list[int] = []
    errors: list[str] = []
    too_large = False
    for f in files:
        size = f.size if f.size is not None else len(await f.read(limit + 1))
        await f.seek(0)
        if size > limit:
            errors.append(f"{f.filename}: größer als {config.upload.max_size_mb} MB")
            too_large = True
            continue
        if size < 4096 and not (await f.read()).strip():   # empty or only blank lines
            continue
        await f.seek(0)
        async with UPLOAD_SLOTS:
            # from the spool file: a zip is not held in memory as a whole
            got, errs = await run_in_threadpool(_import_file, request, f.filename or "", f.file, limit)
            ids.extend(got)
            errors.extend(errs)
    if ids:
        url = f"/mail?view=uploads&msg={ids[0]}&tab=auth"
    else:
        url = "/mail?view=uploads"
    status = 200 if ids or not errors else (413 if too_large else 422)
    if _wants_json(request):
        return JSONResponse({"url": url, "count": len(ids), "errors": errors}, status_code=status)
    if status != 200:
        raise HTTPException(status, "; ".join(errors))
    return RedirectResponse(url, status_code=303)


@app.post("/messages/{message_id}/attached")
async def import_attached(request: Request, message_id: int):
    """Analyse the mails attached to this one (e.g. a forwarded phishing mail)."""
    with _session(request) as s:
        msg = _message_or_404(s, message_id)
        raw = request.app.state.store.get(msg.sha256)
        subject = msg.subject or ""
    found = await run_in_threadpool(importing.attached_messages, raw)
    # each one is stored and analysed: a mail with thousands of attached mails is cut off
    items = [importing.Item(f"Anhang von „{subject[:80]}“: {name}", data)
             for name, data in found[:importing.MAX_ATTACHED]]
    ids = await _import(request, items)
    if not ids:
        raise HTTPException(404, "keine angehängte Mail gefunden")
    return RedirectResponse(f"/mail?view=uploads&msg={ids[0]}&tab=auth", status_code=303)


@app.post("/uploads/delete")
async def delete_uploads(request: Request):
    gate = authweb.require_fresh(request, "settings", "/settings")
    if gate is not None:
        return gate
    n = await run_in_threadpool(request.app.state.runner.cleanup_uploads, True)
    return RedirectResponse("/settings?" + urlencode({"saved": 1, "deleted": n}), status_code=303)


@app.post("/messages/{message_id}/analyze")
async def analyze(request: Request, message_id: int):
    with _session(request) as s:
        _message_or_404(s, message_id)
    await run_in_threadpool(_analyze, request, message_id, True)
    return RedirectResponse(f"/messages/{message_id}/pane?tab=auth", status_code=303)


# -------------------------------------------------------------------- actions
@app.post("/actions")
async def actions(request: Request, payload: dict = Body(...)):
    gate = authweb.require_fresh(request, "actions")
    if gate is not None:
        return gate
    purpose = str(payload.get("purpose", ""))
    with _session(request) as s:
        items = _selected_items(s, payload)
    target = payload.get("target")
    if target is not None and not isinstance(target, (str, int)):
        raise HTTPException(400, "ungültiges Ziel")
    try:
        result = await run_in_threadpool(request.app.state.actions.perform, purpose, items, target)
    except ActionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return _localized(request, result.as_dict())


def _selected_items(s, payload: dict) -> list:
    """(message, location or None) of the rows picked in the list, conversation rows in full."""
    raw_items = payload.get("items")
    try:
        items = [(int(i["message_id"]), int(i["location_id"]) if i.get("location_id") else None)
                 for i in (raw_items if isinstance(raw_items, list) else [])[:500]]
    except (TypeError, ValueError, KeyError, AttributeError):
        raise HTTPException(400, "ungültige Auswahl") from None
    if not items:
        raise HTTPException(400, "keine Mails ausgewählt")
    threads = {i for i, raw in enumerate(raw_items[:500]) if isinstance(raw, dict) and raw.get("thread")}
    if threads:
        items = _whole_threads(s, items, threads, search.TagFilter.parse(payload.get("tags"), payload.get("match")))
    return items


def _whole_threads(s, items: list, threads: set[int], flt: search.TagFilter | None = None) -> list:
    """A conversation row in the list stands for every mail of the conversation
    in the same folder, not only its newest (SR4 C-08). Under a tag filter it stands
    for the mails that match: the others are not shown and must not move unseen."""
    out: list = []
    for n, (mid, lid) in enumerate(items):
        found = []
        if n in threads and lid:
            loc, msg = s.get(Location, lid), s.get(Message, mid)
            if loc is not None and msg is not None and msg.thread_key:
                found = s.execute(select(Location.message_id, Location.id)
                                  .join(Message, Message.id == Location.message_id)
                                  .where(Location.folder_id == loc.folder_id, Location.removed_at.is_(None),
                                         Message.thread_key == msg.thread_key,
                                         # the row's own mail always counts (its tag may just be gone)
                                         or_(flt.condition(), Message.id == mid) if flt else true())
                                  .order_by(Location.id).limit(500)).all()
        for item in [tuple(r) for r in found] or [(mid, lid)]:
            if item not in out:
                out.append(item)
    return out[:500]


def _localized(request: Request, data: dict) -> dict:
    with _session(request) as s:
        lang = effective_ui(s, request.app.state.config).language
    if "label" in data:
        data["label"] = translate(data["label"], lang)
    return data


@app.post("/actions/{batch_id}/undo")
async def undo(request: Request, batch_id: str):
    gate = authweb.require_fresh(request, "actions")
    if gate is not None:
        return gate
    try:
        result = await run_in_threadpool(request.app.state.actions.undo, batch_id)
    except ActionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return _localized(request, result.as_dict())


@app.post("/accounts/{account_id}/special-folders")
async def create_special_folder(request: Request, account_id: str, payload: dict = Body(...)):
    """Create the missing archive/junk/trash folder after the user confirmed it."""
    gate = authweb.require_fresh(request, "actions")      # writes on the mail server, like the actions
    if gate is not None:
        return gate
    if request.app.state.config.account(account_id) is None:
        raise HTTPException(404, "unknown account")
    reply = await run_in_threadpool(_folder_reply, request.app.state.actions.create_special_folder, account_id,
                                    str(payload.get("purpose", "")), str(payload.get("name", "")),
                                    bool(payload.get("existing")))
    if isinstance(reply, dict):
        return {"account": account_id, "name": reply["result"]}
    body = json.loads(reply.body)
    return JSONResponse({"error": body.get("error")}, status_code=reply.status_code)


def _folder_reply(fn, *args):
    from sqlalchemy.exc import SQLAlchemyError

    from ..actions import FolderNotEmpty
    try:
        return {"ok": True, "result": fn(*args)}
    except (SQLAlchemyError, OverflowError):
        raise                    # not the mail server: the input handlers answer (SR5 C5-08)
    except FolderNotEmpty as exc:
        return JSONResponse({"ok": False, "error": str(exc), "code": "not_empty", "count": exc.count,
                             "gmail": exc.gmail}, status_code=409)
    except ActionError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
    except Exception as exc:  # IMAP or network error: tell the user what the server said
        logging.getLogger("mailanalyzer.actions").warning("folder operation failed: %s", exc)
        first = exc.args[0] if exc.args else None
        text = (first.decode("utf-8", "replace") if isinstance(first, bytes)
                else first if isinstance(first, str) else str(exc))
        return JSONResponse({"ok": False, "error": f"Mailserver: {text or type(exc).__name__}"[:300]},
                            status_code=502)


@app.post("/accounts/{account_id}/folders/new")
async def folder_create(request: Request, account_id: str, payload: dict = Body(...)):
    gate = authweb.require_fresh(request, "actions")
    if gate is not None:
        return gate
    if request.app.state.config.account(account_id) is None:
        raise HTTPException(404, "unknown account")
    raw_parent = payload.get("parent_id")
    if raw_parent in (None, "", 0):
        parent = None
    elif isinstance(raw_parent, int) and not isinstance(raw_parent, bool) or \
            isinstance(raw_parent, str) and raw_parent.isdigit() and raw_parent.isascii():
        parent = int(raw_parent)
        if not 0 < parent < 2 ** 31:
            raise HTTPException(400, "Ungültiger Ordner")
    else:
        raise HTTPException(400, "Ungültiger Ordner")
    return await run_in_threadpool(_folder_reply, request.app.state.actions.create_folder, account_id,
                                   _folder_name(payload), parent)


def _folder_name(payload: dict) -> str:
    name = payload.get("name", "")
    if not isinstance(name, str):
        raise HTTPException(400, "Ordnername fehlt")
    return name


@app.post("/folders/{folder_id}/rename")
async def folder_rename(request: Request, folder_id: int, payload: dict = Body(...)):
    gate = authweb.require_fresh(request, "actions")
    if gate is not None:
        return gate
    return await run_in_threadpool(_folder_reply, request.app.state.actions.rename_folder, folder_id,
                                   _folder_name(payload))


@app.post("/folders/{folder_id}/delete")
async def folder_delete(request: Request, folder_id: int, payload: dict = Body(default={})):
    gate = authweb.require_fresh(request, "actions")
    if gate is not None:
        return gate
    mode = str(payload.get("mode") or "")
    if mode not in ("", "trash", "keep"):
        raise HTTPException(400, "unknown mode")
    return await run_in_threadpool(_folder_reply, request.app.state.actions.delete_folder, folder_id, mode)


@app.get("/folders/{folder_id}/empty")
def trash_info(request: Request, folder_id: int):
    """What emptying this trash folder would delete, and how a run is going."""
    trash = request.app.state.actions.trash
    try:
        info = trash.info(folder_id)
    except ActionError as exc:
        return JSONResponse({"ok": False, "error": _t(request, _fixed(exc, TRASH_ERRORS))}, status_code=400)
    job = trash.job(folder_id)
    return {"ok": True, **info, "job": job.as_dict() if job else None}


@app.post("/folders/{folder_id}/empty")
async def trash_empty(request: Request, folder_id: int, payload: dict = Body(default={})):
    gate = authweb.require_fresh(request, "actions")
    if gate is not None:
        return gate
    try:
        job = await run_in_threadpool(request.app.state.actions.trash.start, folder_id, payload.get("up_to"))
    except ActionError as exc:
        return JSONResponse({"ok": False, "error": _t(request, _fixed(exc, TRASH_ERRORS))}, status_code=400)
    return {"ok": True, "job": job.as_dict()}


def _fixed(exc: ActionError, texts: tuple[str, ...]) -> str:
    """The one of the known texts this error stands for; nothing else of it reaches the page."""
    return next((t for t in texts if t == str(exc)), "Mailserver-Aktion fehlgeschlagen")


def _t(request: Request, text: str) -> str:
    with _session(request) as s:
        return translate(text, effective_ui(s, request.app.state.config).language)


@app.post("/restore/plan")
def restore_plan(request: Request, payload: dict = Body(...)):
    """What can be put back on the mail server, and where to (for the question)."""
    restorer = request.app.state.actions.restorer
    config: AppConfig = request.app.state.config
    with _session(request) as s:
        plans = [restorer.plan(s, mid) for mid in _deleted_ids(s, payload)]
        good = [p for p in plans if not p.reason]
        accounts = {p.account_id for p in good}
        blocked: dict[str, int] = {}
        for p in plans:
            if p.reason:
                blocked[p.reason] = blocked.get(p.reason, 0) + 1
        one = next(iter(accounts)) if len(accounts) == 1 else None
        lang = effective_ui(s, config).language
        same = {p.folder_id for p in good}
        return {"count": len(good), "ids": [p.message_id for p in good],
                "accounts": sorted(config.account(a).name or a for a in accounts),
                "folder_id": next(iter(same)) if len(same) == 1 else None,
                "folders": [{"id": t["id"], "label": translate(ROLE_LABELS[t["role"]], lang) if t["role"] else t["name"]}
                            for t in restorer.targets(s, one)] if one else [],
                "blocked": [{"reason": translate(r, lang), "count": n} for r, n in blocked.items()]}


@app.post("/restore")
async def restore(request: Request, payload: dict = Body(...)):
    gate = authweb.require_fresh(request, "actions")
    if gate is not None:
        return gate
    folder = payload.get("folder")
    if folder is not None and (not isinstance(folder, int) or isinstance(folder, bool) or not 0 < folder < 2 ** 31):
        raise HTTPException(400, "ungültiges Ziel")
    with _session(request) as s:
        ids = _deleted_ids(s, payload)
    try:
        job = request.app.state.actions.restorer.start(ids, folder)
    except ActionError as exc:
        return JSONResponse({"error": _t(request, _fixed(exc, RESTORE_ERRORS))}, status_code=400)
    return _restore_state(request, job)


@app.get("/restore/{job_id}")
def restore_state(request: Request, job_id: str):
    job = request.app.state.actions.restorer.job(job_id)
    if job is None:
        raise HTTPException(404, "unknown job")
    return _restore_state(request, job)


def _restore_state(request: Request, job) -> dict:
    out = {"id": job.id, "running": job.running, "total": job.total, "done": list(job.done)}
    if not job.running:
        config: AppConfig = request.app.state.config
        with _session(request) as s:
            lang = effective_ui(s, config).language
            out["failed"] = [{"reason": translate(r, lang), "count": n} for r, n in job.failed.items()]
            out["folders"] = []
            for (account_id, folder_id), n in job.folders.items():
                folders = list(s.scalars(select(Folder).where(Folder.account_id == account_id,
                                                              Folder.removed_at.is_(None))))
                acc = config.account(account_id)
                role = folder_roles(s, account_id, folders, acc).get(folder_id)
                name = next((f.name for f in folders if f.id == folder_id), "")
                out["folders"].append({"id": folder_id, "count": n, "label":
                                       f"{(acc.name if acc else None) or account_id} · "
                                       f"{translate(ROLE_LABELS[role], lang) if role else name}"})
    return out


def _deleted_ids(s, payload: dict) -> list[int]:
    """Message ids of the rows picked under "Auf Server gelöscht". A conversation row stands for
    every deleted mail of the conversation (that matches the tag filter), not only its newest."""
    out: list[int] = []
    raw = payload.get("items")
    raw = raw[:500] if isinstance(raw, list) else []
    picked = [mid for mid, _ in _selected_items(s, {"items": [
        {"message_id": i.get("message_id")} if isinstance(i, dict) else i for i in raw]})]
    flt = search.TagFilter.parse(payload.get("tags"), payload.get("match"))
    for i, mid in zip(raw, picked):
        msg = s.get(Message, mid) if i.get("thread") else None
        if msg is not None and msg.thread_key:
            out += s.scalars(select(Message.id).where(
                Message.thread_key == msg.thread_key, search.deleted_for_me(),
                or_(flt.condition(), Message.id == mid) if flt else true()).order_by(Message.id).limit(500))
        else:
            out.append(mid)
    return list(dict.fromkeys(out))[:500]


@app.get("/accounts/{account_id}/folders")
def account_folders(request: Request, account_id: str):
    with _session(request) as s:
        folders = list(s.scalars(select(Folder).where(Folder.account_id == account_id,
                                                      Folder.removed_at.is_(None))))
        roles = folder_roles(s, account_id, folders, request.app.state.config.account(account_id))
        folders = sorted((f for f in folders if f.selectable),
                         key=lambda f: folder_sort_key(f, roles.get(f.id)))
        return {"account": account_id, "folders": [f.name for f in folders],
                "roles": {f.name: roles[f.id] for f in folders if f.id in roles},
                "writable": request.app.state.actions.writable(account_id)}


# ----------------------------------------------------------------------- tags
TAG_COLORS = TAG_AUTO


def _named_tag(s: Session, raw_name, color=None) -> Tag:
    tag = tagging.named(s, raw_name, color)
    if tag is None:
        raise HTTPException(400, "Tag-Name fehlt")
    return tag


def _tag_targets(s: Session, payload: dict) -> list[int]:
    """The picked mails the user can see (tags are local: read-only mailboxes and uploads too)."""
    ids = {mid for mid, _ in _selected_items(s, payload)}
    found = sorted(s.scalars(select(Message.id).where(Message.id.in_(ids))))
    if not found:
        raise HTTPException(404, "message not found")
    return found


@app.post("/mail/tags/choice")
def tag_choice(request: Request, payload: dict = Body(...)) -> dict:
    """The list behind "Tag …": every tag and how many of the picked mails have it."""
    with _session(request) as s:
        ids = _tag_targets(s, payload)
        used = dict(s.execute(select(MessageTag.tag_id, func.count()).group_by(MessageTag.tag_id)).all())
        here = dict(s.execute(select(MessageTag.tag_id, func.count()).where(MessageTag.message_id.in_(ids))
                              .group_by(MessageTag.tag_id)).all())
        rows = side_tags([(t, used.get(t.id, 0)) for t in s.scalars(select(Tag))], "count", set())["rows"]
        page = templates.TemplateResponse(request, "_tagassign.html", {
            "ui": effective_ui(s, request.app.state.config), "total": len(ids),
            "rows": [(t, here.get(t.id, 0), key) for t, _, key in rows]})
        # the mails are fixed now: under a filter, the first new tag would change what a
        # conversation row stands for
        return {"html": page.body.decode(), "ids": ids}


@app.post("/mail/tags/set")
def tag_set(request: Request, payload: dict = Body(...)) -> dict:
    """One tag on (``on``) or off all picked mails. ``changed`` lists the mails it really
    changed, so that undo leaves alone those that had the tag before."""
    with session_scope(request.app.state.factory) as s:
        ids = _tag_targets(s, payload)
        on = payload.get("on") is not False
        if isinstance(payload.get("tag_id"), int):
            tag = s.get(Tag, payload["tag_id"])
            if tag is None:
                raise HTTPException(404, "Tag unbekannt")
        else:
            tag = _named_tag(s, payload.get("name"), payload.get("color"))
        have = set(s.scalars(select(MessageTag.message_id).where(MessageTag.tag_id == tag.id,
                                                                 MessageTag.message_id.in_(ids))))
        out = {"id": tag.id, "name": tag.name, "color": tag.color, "on": on,
               "changed": [i for i in ids if (i in have) != on]}
        if on:
            s.add_all(MessageTag(message_id=i, tag_id=tag.id) for i in out["changed"])
        else:
            s.execute(delete(MessageTag).where(MessageTag.tag_id == tag.id, MessageTag.message_id.in_(ids)))
            tagging.drop_if_unused(s, tag)
        return out


@app.post("/messages/{message_id}/tags")
def add_tag(request: Request, message_id: int, payload: dict = Body(...)):
    with session_scope(request.app.state.factory) as s:
        _message_or_404(s, message_id)
        tag = _named_tag(s, payload.get("name"))
        if s.get(MessageTag, (message_id, tag.id)) is None:
            s.add(MessageTag(message_id=message_id, tag_id=tag.id))
        return {"id": tag.id, "name": tag.name, "color": tag.color}


@app.post("/messages/{message_id}/tags/{tag_id}/remove")
def remove_tag(request: Request, message_id: int, tag_id: int):
    with session_scope(request.app.state.factory) as s:
        link = s.get(MessageTag, (message_id, tag_id))
        if link is not None:
            s.delete(link)
            tagging.drop_if_unused(s, s.get(Tag, tag_id))
    return {"ok": True}


@app.post("/tags/{tag_id}")
async def update_tag(request: Request, tag_id: int):
    """Colour or name of a tag (sidebar popover, Settings → Display).
    Colour "auto" goes back to the automatic one."""
    if "application/json" in request.headers.get("content-type", ""):
        data = await request.json()
    else:
        data = dict(await request.form())
    with session_scope(request.app.state.factory) as s:
        tag = s.get(Tag, tag_id)
        if tag is None:
            raise HTTPException(404, "Tag unbekannt")
        if "color" in data:
            choice = str(data.get("color") or "")
            if choice == "custom":
                choice = str(data.get("custom") or "")
            if choice == "auto":
                tag.color = TAG_AUTO[(tag.id - 1) % len(TAG_AUTO)]
            else:
                try:
                    tag.color = norm_color(choice) or TAG_AUTO[(tag.id - 1) % len(TAG_AUTO)]
                except ValueError as exc:
                    return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        if "name" in data:
            name = " ".join(str(data.get("name") or "").split())[:64]
            if not name:
                return JSONResponse({"ok": False, "error": "Tag-Name fehlt"}, status_code=400)
            clash = s.scalar(select(Tag).where(func.lower(Tag.name) == name.lower(), Tag.id != tag.id))
            if clash is not None:
                return JSONResponse({"ok": False, "error": "Diesen Tag gibt es schon"}, status_code=400)
            tag.name = name
        return {"ok": True, "id": tag.id, "name": tag.name, "color": tag.color}


@app.post("/tags/{tag_id}/delete")
def delete_tag(request: Request, tag_id: int):
    """Removes the tag from all mails (local only, nothing on the server)."""
    with session_scope(request.app.state.factory) as s:
        tag = s.get(Tag, tag_id)
        if tag is not None:
            s.execute(delete(MessageTag).where(MessageTag.tag_id == tag_id))
            s.execute(delete(ContactTag).where(ContactTag.tag_id == tag_id))
            s.delete(tag)
    if "application/json" in request.headers.get("accept", ""):
        return {"ok": True}
    return RedirectResponse("/settings?tab=display#tags", status_code=303)


# ------------------------------------------------------------- saved searches
@app.post("/searches")
def save_search(request: Request, payload: dict = Body(...)):
    name = " ".join(str(payload.get("name", "")).split())[:128]
    query = str(payload.get("query", "")).strip()[:1024]
    if not name or not query:
        raise HTTPException(400, "Name und Suche erforderlich")
    with session_scope(request.app.state.factory) as s:
        pos = (s.scalar(select(func.max(SavedSearch.position))) or 0) + 1
        s.add(SavedSearch(name=name, query=query, position=pos))
    return {"ok": True}


@app.post("/searches/{search_id}/delete")
def delete_search(request: Request, search_id: int):
    with session_scope(request.app.state.factory) as s:
        row = s.get(SavedSearch, search_id)
        if row is not None:
            s.delete(row)
    return {"ok": True}


# ------------------------------------------------------------------- settings
TAB_LABELS = dict(TABS)


from ..themes import PALETTES as THEME_PALETTES  # noqa: E402

SETTINGS_TABS = [("accounts", "Postfächer", "mail"), ("display", "Darstellung", "display"),
                 ("features", "Funktionen", "features"), ("backup", "Backup", "backup"),
                 ("transfer", "Export & Import", "transfer")]
ADMIN_TABS = {"features"}   # settings of the whole installation (backup: users only see their own part)
GROUP_TAB = {"display": "display", "view": "display", "writing": "display", "features": "features",
             "backup": "backup", "backup_user": "backup", "backup_password": "backup",
             "backup_full": "backup", "backup_full_generate": "backup", "backup_full_confirm": "backup",
             "backup_full_discard": "backup", "backup_full_password": "backup", "backup_full_purge": "backup"}


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, saved: int = 0, error: str = "", deleted: int | None = None,
                  tab: str = "accounts", imported: str = ""):
    gate = authweb.require_fresh(request, "settings", "/settings")
    if gate is not None:
        return gate
    config: AppConfig = request.app.state.config
    if tab not in {k for k, _, _ in SETTINGS_TABS} or (tab in ADMIN_TABS and not authweb.is_admin(request)):
        tab = "accounts"
    with _session(request) as s:
        return templates.TemplateResponse(request, "settings.html", {
            "ui": effective_ui(s, config), "defaults": config.ui, "all_tabs": ALL_TABS,
            "sidebar_items": [(k, SIDEBAR_LABELS[k]) for k in sidebar_offered(config)],
            "tab_labels": TAB_LABELS, "saved": saved, "error": error, "tab": tab, "tabs": SETTINGS_TABS,
            "accounts": config.accounts, "compose_enabled": config.compose.enabled,
            "limits": compose_limits(s, config), "limit_defaults": config.compose.limits,
            "upload_enabled": config.upload.enabled, "upload_retention": upload_retention(s, config),
            "upload_count": s.scalar(select(func.count(Message.id)).where(search.uploaded_by_me())),
            "deleted": deleted,
            "account_rows": accountsweb.list_accounts(request),
            "acc_colors": account_colors(s, config), "palette": PALETTE, **_sidebar_extras(s),
            "undo_seconds": config.compose.undo_seconds,
            "file_config": request.app.state.live.file_cfg,
            "backup": config.backup, "backup_password_set": _backup_password_set(config),
            "backup_password_unreadable": "backup" in appconfig.UNREADABLE,
            "backup_own_password": backup_mod.has_user_password(s, tenancy.owner_default()),
            "backup_folder": _backup_folder(s), "backup_offloaded": _backup_offloaded(s, config, request),
            "backup_full": _backup_full_state(s, config, request, authweb.is_admin(request)),
            "imported": _imported(imported),
            "site": config.site, "checks": config.checks, "crypto_hint": _crypto_hint_state(s),
        })


def _crypto_hint_state(s) -> dict | None:
    """Settings → Display → Notices: the line "only readable in the app" on encrypted mail."""
    from .. import keystore
    uid = tenancy.user_id()
    if not uid or not keystore.load_policy(s).enabled:
        return None
    return {"app_only": not keystore.user_prefs(s, uid)["hide_app_only"]}


VIEW_FLAGS = ("simple_traffic_light", "simple_explanations", "simple_known_senders",
              "simple_hide_tabs", "simple_strict", "light_in_expert", "link_contacts_direct", "expert_links_off")


def _display_values(form) -> dict:
    values = {
        "layout": form.get("layout"), "theme": form.get("theme"), "density": form.get("density"),
        "page_size": form.get("page_size"),
        "block_remote_content": form.get("block_remote_content") == "on",
        "contact_remote_content": form.get("contact_remote_content") == "on",
        "contact_preview": form.get("contact_preview") == "on",
        "bimi_logos": form.get("bimi_logos") or "vmc",
        "bimi_in_list": form.get("bimi_in_list") == "on",
        "contact_photos": form.get("contact_photos") == "on",
        "contact_photos_in_list": form.get("contact_photos_in_list") == "on",
        "list_badges": form.get("list_badges") == "on",
        "threads": form.get("threads") == "on",
        "visible_tabs": form.getlist("visible_tabs"),
        "pale": form.get("pale") == "on",
        "font_size": form.get("font_size") or "normal",
        "explain_simple": form.get("explain_simple") == "on",
        "explain_expert": form.get("explain_expert") == "on",
        "help_marks": form.get("help_marks") == "on",
        "shortcuts": form.get("shortcuts") == "on",
        "color_icons": form.get("color_icons") == "on",
    }
    if form.get("tag_filter"):
        values["tag_filter"] = str(form.get("tag_filter"))
    if form.get("palette"):
        values["palette"] = str(form.get("palette"))
    if form.get("language"):
        values["language"] = form.get("language")
    return values


def _sidebar_values(form, current: dict, config: AppConfig) -> dict:
    """Settings → Display → Sidebar: ticked entries are shown. Entries this installation
    does not offer keep their state; a form without the section changes nothing."""
    if not form.get("sidebar_form"):
        return {}
    offered, shown = sidebar_offered(config), set(form.getlist("sidebar_show"))
    keep = [k for k in current.get("sidebar_hidden") or [] if k not in offered]
    return {"sidebar_hidden": keep + [k for k in offered if k not in shown],
            "sidebar_tags_view": form.get("sidebar_tags_view") == "on"}


def _view_values(form) -> dict:
    values = {"view": form.get("view") or "expert", **{k: form.get(k) == "on" for k in VIEW_FLAGS}}
    if form.get("link_confirm"):
        values["link_confirm"] = str(form.get("link_confirm"))
    return values


def _short_error(exc: Exception) -> str:
    from pydantic import ValidationError
    if isinstance(exc, ValidationError):
        return "; ".join(f"{'.'.join(str(x) for x in e.get('loc', ()))}: {e.get('msg', '')}"
                         .removeprefix(": ").replace("Value error, ", "") for e in exc.errors())[:300]
    return str(exc)[:300]


@app.post("/settings")
async def settings_save(request: Request):
    """Saves one group of settings (the page saves automatically on every change)
    or – without ``group`` – the whole form at once."""
    gate = authweb.require_fresh(request, "settings", "/settings")
    if gate is not None:
        return gate
    form = await request.form()
    config: AppConfig = request.app.state.config
    group = str(form.get("group") or "")
    json_reply = _wants_json(request)
    tab = GROUP_TAB.get(group, "display")
    admin = authweb.is_admin(request)
    if group not in ("display", "view", "writing", "backup_user"):
        if group or form.get("sections") or form.get("max_attachment_mb") is not None \
                or form.get("upload_retention_days") is not None:
            gate = authweb.require_admin(request)          # also MA_ADMIN_NETWORKS for admins
            if gate is not None:
                return gate
    if form.get("reset"):
        with session_scope(request.app.state.factory) as s:
            reset_ui(s)
            if admin:
                reset_compose_limits(s)
                reset_upload_retention(s)
                appconfig.reset_sections(s)
        reload_config(request, force=True)
        return RedirectResponse("/settings?tab=display&saved=1", status_code=303)
    file_cfg = request.app.state.live.file_cfg
    try:
        with session_scope(request.app.state.factory) as s:
            current = effective_ui(s, config).model_dump()
            if group == "display":
                save_ui(s, config, {**current, **_display_values(form), **_sidebar_values(form, current, config)})
            elif group == "view":
                save_ui(s, config, {**current, **_view_values(form)})
            elif group == "writing":
                save_ui(s, config, {**current, "compose_format": form.get("compose_format") or "plain",
                                    "compose_prose": form.get("compose_prose") == "on",
                                    "reply_format": form.get("reply_format") or "original"})
            elif group == "features":
                appconfig.save_sections(s, file_cfg, {
                    "compose": {"enabled": form.get("compose_enabled") == "on",
                                "undo_seconds": form.get("undo_seconds") or config.compose.undo_seconds},
                    "upload": {"enabled": form.get("upload_enabled") == "on"},
                    **({"site": {"name": str(form.get("app_name"))}} if form.get("app_name") is not None else {}),
                    **cryptoweb.checks_values(form)})
                if config.compose.enabled and form.get("max_attachment_mb") is not None:
                    save_compose_limits(s, config, {
                        "max_attachment_mb": str(form.get("max_attachment_mb") or "").replace(",", "."),
                        "max_attachments": form.get("max_attachments")})
                if form.get("upload_retention_days") is not None:
                    save_upload_retention(s, form.get("upload_retention_days"))
            elif group == "backup_user":
                if form.get("backup_own_clear") == "on":
                    backup_mod.save_user_password(s, appconfig.key_for(file_cfg), tenancy.owner_default(), None)
                elif form.get("backup_own_password"):
                    backup_mod.save_user_password(s, appconfig.key_for(file_cfg), tenancy.owner_default(),
                                                  _repeated(form, "backup_own_password"))
            elif group == "backup":
                appconfig.save_sections(s, file_cfg, {"backup": {
                    "enabled": form.get("backup_enabled") == "on",
                    "run_at": form.get("backup_run_at") or config.backup.run_at,
                    "target_dir": form.get("backup_target_dir") or config.backup.target_dir,
                    **({"check_after_run": form.get("backup_check") == "on",
                        "restore_test_after_run": form.get("backup_restore_test") == "on"}
                       if form.get("backup_checks_shown") else {})}})
            elif group == "backup_full":
                def keep(name, default):
                    return form.get(name) if str(form.get(name) or "").strip() else default
                appconfig.save_sections(s, file_cfg, {"backup": {
                    "full": form.get("backup_full") == "on",
                    "full_keep_days": keep("full_keep_days", config.backup.full_keep_days),
                    "full_keep_weeks": keep("full_keep_weeks", config.backup.full_keep_weeks),
                    "full_keep_months": keep("full_keep_months", config.backup.full_keep_months)}})
            elif group == "backup_full_generate":     # shown once, becomes the password when confirmed
                appconfig.propose_full_backup_password(s, appconfig.key_for(file_cfg))
            elif group == "backup_full_discard":
                appconfig.drop_pending_full_backup_password(s)
            elif group == "backup_full_confirm":
                appconfig.confirm_full_backup_password(s, appconfig.key_for(file_cfg), str(form.get("last4") or ""),
                                                       form.get("stored") == "on")
            elif group == "backup_full_password":     # an own one, typed twice
                appconfig.save_full_backup_password(s, appconfig.key_for(file_cfg),
                                                    _repeated(form, "backup_full_password"))
                appconfig.drop_pending_full_backup_password(s)
            elif group == "backup_full_purge":        # only while it is off; the backup service does it
                if not config.backup.full:
                    row = s.get(Setting, fullbackup_mod.PURGE_KEY) or Setting(key=fullbackup_mod.PURGE_KEY)
                    row.value, row.updated_at = {"at": utcnow().isoformat()}, utcnow()
                    s.add(row)
            elif group == "backup_password":     # own form with repetition, never autosaved
                appconfig.save_backup_password(s, appconfig.key_for(file_cfg), _repeated(form, "backup_password"))
            else:   # whole form (older clients, tests)
                values = {**_display_values(form), **_sidebar_values(form, current, config)}
                if form.get("view"):
                    values.update(_view_values(form))
                save_ui(s, config, {**current, **values})
                if config.compose.enabled and form.get("max_attachment_mb") is not None:
                    save_compose_limits(s, config, {
                        "max_attachment_mb": str(form.get("max_attachment_mb") or "").replace(",", "."),
                        "max_attachments": form.get("max_attachments")})
                if config.upload.enabled and form.get("upload_retention_days") is not None:
                    save_upload_retention(s, form.get("upload_retention_days"))
                if form.get("sections"):
                    appconfig.save_sections(s, file_cfg, {
                        "compose": {"enabled": form.get("compose_enabled") == "on",
                                    "undo_seconds": form.get("undo_seconds") or config.compose.undo_seconds},
                        "upload": {"enabled": form.get("upload_enabled") == "on"},
                        "backup": {"enabled": form.get("backup_enabled") == "on",
                                   "run_at": form.get("backup_run_at") or config.backup.run_at,
                                   "target_dir": form.get("backup_target_dir") or config.backup.target_dir},
                    })
                    if form.get("backup_password"):
                        appconfig.save_backup_password(s, appconfig.key_for(file_cfg),
                                                       _repeated(form, "backup_password"))
    except ValueError as exc:
        if json_reply:
            return JSONResponse({"ok": False, "error": _short_error(exc)}, status_code=422)
        return RedirectResponse("/settings?" + urlencode({"tab": tab, "error": _short_error(exc)}), status_code=303)
    reload_config(request, force=True)
    if json_reply:
        return JSONResponse({"ok": True})
    return RedirectResponse(f"/settings?tab={tab}&saved=1", status_code=303)


def _repeated(form, name: str) -> str:
    """A new password typed twice (a typo would lock every archive)."""
    pw = str(form.get(name) or "")
    if not pw:
        raise ValueError("Bitte ein Passwort eingeben.")
    if pw != str(form.get(name + "2") or ""):
        raise ValueError("Die Passwörter stimmen nicht überein.")
    return pw


def _imported(value: str) -> dict | None:
    try:
        data = json.loads(value) if value else None
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


@app.get("/settings/export.json")
def settings_export(request: Request):
    gate = authweb.require_fresh(request, "settings", "/settings?tab=transfer")
    if gate is not None:
        return gate
    with _session(request) as s:
        data = transfer.export_data(s)
    name = f"mail-analyzer-export-{utcnow():%Y-%m-%d}.json"
    return Response(json.dumps(data, ensure_ascii=False, indent=1), media_type="application/json",
                    headers={"Content-Disposition": content_disposition(name)})


@app.post("/settings/import")
async def settings_import(request: Request, file: UploadFile = File(...)):
    gate = authweb.require_fresh(request, "settings", "/settings?tab=transfer")
    if gate is not None:
        return gate
    raw = await file.read(20_000_001)
    form = await request.form()
    back = lambda **q: RedirectResponse("/settings?" + urlencode({"tab": "transfer", **q}), status_code=303)  # noqa: E731
    if len(raw) > 20_000_000:
        return back(error="Datei zu groß (höchstens 20 MB)")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except ValueError:
        return back(error="Das ist keine Exportdatei von mail-analyzer.")

    def run():
        with session_scope(request.app.state.factory) as s:
            return transfer.import_data(s, data, display=form.get("display") == "on")
    try:
        stats = await run_in_threadpool(run)
    except transfer.TransferError as exc:
        return back(error=str(exc))
    return back(imported=json.dumps(stats))


def _backup_folder(s: Session) -> str:
    """Where the current user's mailboxes land, relative to the backup folder."""
    uid = tenancy.owner_default()
    if uid == tenancy.ADMIN_ID:
        return "./"
    user = s.get(AppUser, uid)
    return f"{backup_mod.USERS_DIR}/{user.username if user else uid}/"


def _backup_full_state(s: Session, config: AppConfig, request: Request, admin: bool) -> dict:
    """The full backup of the installation for the settings: what every user may know (on or
    off) and, for admins, the password's state, one waiting to be confirmed, and the last run."""
    out = {"on": bool(config.backup.enabled and config.backup.full)}
    if not admin:
        return out
    row = s.get(Setting, fullbackup_mod.STATUS_KEY)
    status = dict(row.value) if row is not None and isinstance(row.value, dict) else {}
    pending = None
    try:
        pending = appconfig.pending_full_backup_password(s, appconfig.key_for(request.app.state.live.file_cfg))
    except secretbox.SecretError:
        pass
    out.update(password_set=appconfig.has_full_backup_password(s),
               unreadable="backup_full" in appconfig.UNREADABLE, pending=pending,
               count=int(status.get("count") or 0), purge_asked=s.get(Setting, fullbackup_mod.PURGE_KEY) is not None,
               length=appconfig.FULL_PASSWORD_LENGTH)
    return out


def _backup_password_set(config: AppConfig) -> bool:
    try:
        return bool(config.backup.password())
    except Exception:
        return False


# --------------------------------------------------------------- login routes
from . import aboutweb, accountsweb, assistantweb, authweb, birthdaysweb, composeweb, contactsio, contactsweb, davweb, devicesweb, dropweb, listsweb, mcpweb, previewweb, setupweb, sharingweb  # noqa: E402  (need templates & helpers defined above)
from . import restoreweb  # noqa: E402
from . import brandsweb, usersweb  # noqa: E402
from . import avatarweb, helpweb, keysweb, subjectsweb, themeweb  # noqa: E402

app.include_router(setupweb.router)
app.include_router(restoreweb.router)
app.include_router(aboutweb.router)
app.include_router(authweb.router)
app.include_router(composeweb.router)
app.include_router(accountsweb.router)
app.include_router(davweb.router)
app.include_router(sharingweb.router)
app.include_router(birthdaysweb.router)
app.include_router(devicesweb.router)
app.include_router(contactsio.router)       # before contactsweb: its fixed paths win over /contacts/{id}
app.include_router(contactsweb.router)
app.include_router(listsweb.router)
app.include_router(previewweb.router)
app.include_router(subjectsweb.router)
app.include_router(dropweb.router)
from . import dropin  # noqa: E402
app.include_router(dropin.router)
app.include_router(mcpweb.router)
app.include_router(assistantweb.router)
app.include_router(usersweb.router)
app.include_router(brandsweb.router)
app.include_router(themeweb.router)
app.include_router(avatarweb.router)
app.include_router(helpweb.router)
app.include_router(keysweb.router)
# user name offered to password managers next to password fields (overridden
# per page where the user is known; matches the old HTTP Basic user)
templates.env.globals["login_user"] = os.environ.get("MA_AUTH_USER") or "admin"
templates.env.filters["aware"] = lambda d: d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


def _user_context(request: Request) -> dict:
    """Every page: who is logged in, admin or not, several users or one."""
    user = authweb.current_user(request) if getattr(request.state, "user_id", None) else None
    out = {"me": user, "is_admin": user is None or user.is_admin}
    if user is not None:
        out["login_user"] = user.username
        out["me_avatar"] = avatars.view_of(user, static_url)
        with tenancy.system(), request.app.state.factory() as s:
            out["multi_user"] = auth_mod.multi_user(s)
    return out


templates.context_processors.append(_user_context)
templates.env.globals["login_notice"] = authweb.login_notice
templates.env.globals["settings_tabs"] = SETTINGS_TABS
templates.env.globals["palettes"] = THEME_PALETTES


def icon(name: str, cls: str = "") -> Markup:
    """An icon of the sprite in _icons.html, in the current text colour."""
    safe = "".join(c for c in name if c.isalnum() or c == "-")
    extra = f" {cls}" if cls and cls.replace("-", "").replace(" ", "").isalnum() else ""
    return Markup(f'<svg class="ic{extra}" aria-hidden="true"><use href="#i-{safe}"/></svg>')


templates.env.globals["icon"] = icon


def avatar(v: dict | None, cls: str = "", moving: bool = False) -> Markup:
    """Somebody's profile picture, or their initials on their colour (avatars.view). Lists and
    the menu show the still picture; ``moving`` lets a picture move where it is the subject –
    unless the device asks for less motion."""
    if not v:
        return Markup("")
    extra = "".join(f" {c}" for c in cls.split() if c.replace("-", "").isalnum())
    if v["kind"] == "initials":
        return Markup('<span class="av av-t{}{}" aria-hidden="true">{}</span>').format(int(v["tone"]), Markup(extra), v["initials"])
    if moving and v["src"] != v["still"]:
        return Markup('<picture class="av{}"><source media="(prefers-reduced-motion: reduce)" srcset="{}">'
                      '<img src="{}" alt="" width="256" height="256"></picture>').format(Markup(extra), v["still"], v["src"])
    return Markup('<img class="av{}" src="{}" alt="" width="96" height="96">').format(
        Markup(extra), v["still"] if moving else v["thumb"])


templates.env.globals["avatar"] = avatar
# who looks how, for pages that list users: by the stored value, or of a user row
templates.env.globals["face"] = lambda uid, name, stored: avatars.view(uid, name, stored, static_url)
templates.env.globals["face_of"] = lambda user: avatars.view_of(user, static_url)


def nav_on(active: bool) -> Markup:
    """Marks the page the user is on in the top navigation."""
    return Markup(' class="on" aria-current="page"') if active else Markup("")


templates.env.globals["nav_on"] = nav_on


def _ui_of(ctx):
    ui = ctx.get("ui")
    if ui is None and isinstance(ctx.get("p"), dict):
        ui = ctx["p"].get("ui")
    return ui


@pass_context
def hx(ctx, key: str, text=None, result=None) -> Markup:
    """A technical term that explains itself on hover – only when explanations are on;
    otherwise plain text, so pages without explanations carry nothing extra."""
    label = escape(key.upper() if text is None else text)
    ui = _ui_of(ctx)
    if not (ui and ui.explain) or key not in helpdocs.terms("de"):
        return Markup(label)
    r = f' data-help-r="{escape(str(result).lower())}"' if result else ""
    return Markup(f'<span class="hx" data-help="{escape(key)}"{r} tabindex="0">{label}</span>')


@pass_context
def help_link(ctx, key: str, result=None) -> Markup:
    """A small "?" leading into the help (with the overlay when explanations are on)."""
    ui = _ui_of(ctx)
    more = helpdocs.term_link(key)
    if not more or not ui or not getattr(ui, "help_marks", True):     # markers switched off
        return Markup("")
    extra = f' data-help="{escape(key)}"' if ui.explain else ""
    if result and ui.explain:
        extra += f' data-help-r="{escape(str(result).lower())}"'
    title = escape(translate("Erklärung in der Hilfe", getattr(ui, "language", "de")))
    return Markup(f'<a class="help-link" href="{escape(more)}"{extra} title="{title}" aria-label="{title}">?</a>')


@pass_context
def hx_attrs(ctx, key: str, result=None) -> Markup:
    """The attributes that make an existing element explain itself (or nothing)."""
    ui = _ui_of(ctx)
    if not (ui and ui.explain) or key not in helpdocs.terms("de"):
        return Markup("")
    r = f' data-help-r="{escape(str(result).lower())}"' if result else ""
    return Markup(f' data-help="{escape(key)}"{r} tabindex="0"')


templates.env.globals["hx"] = hx
templates.env.globals["hx_attrs"] = hx_attrs
templates.env.globals["help_link"] = help_link
templates.env.globals["term_for"] = helpdocs.term_for


def html_look(ui) -> Markup:
    """Brightness, colour theme, pale and font size as attributes of <html> –
    set by the server, so nothing flickers."""
    classes = [f"theme-{getattr(ui, 'theme', 'system')}"]
    if getattr(ui, "pale", False):
        classes.append("pale")
    if getattr(ui, "font_size", "normal") == "large":
        classes.append("font-l")
    if getattr(ui, "explain", False):
        classes.append("explain")
    if not getattr(ui, "help_marks", True):
        classes.append("no-help-marks")
    if not getattr(ui, "shortcuts", True):
        classes.append("no-keys")
    if not getattr(ui, "color_icons", True):
        classes.append("mono-icons")
    palette = getattr(ui, "palette", "standard") or "standard"
    return Markup(' class="{}" data-palette="{}"').format(" ".join(classes), palette)


def theme_link(ui, login_page: bool = False) -> Markup:
    """The stylesheet of an own colour theme. The login pages have their own address for it:
    the ordinary one needs a finished sign-in."""
    palette = getattr(ui, "palette", "") or ""
    if not palette.startswith("custom:"):
        return Markup("")
    # the URL carries a hash of the stylesheet itself: when the checks change the
    # colours behind an id, the browser fetches the new ones at once (SR6 E6-03)
    import hashlib

    from .. import themes
    body = "".join(themes.css(t) for t in (getattr(ui, "custom_themes", None) or []) if t["id"] == palette[7:])
    return Markup('\n  <link rel="stylesheet" href="{}?v={}">').format(
        "/login/theme.css" if login_page else "/theme.css", hashlib.sha256(body.encode()).hexdigest()[:12])


templates.env.globals["html_look"] = html_look
templates.env.globals["theme_link"] = theme_link
templates.env.globals["has_accounts"] = lambda: bool(
    getattr(app.state, "config", None) is not None and app.state.config.accounts)
templates.env.globals["upload_only_mode"] = lambda: bool(
    getattr(app.state, "config", None) is not None and upload_only(app.state.config))
templates.env.globals["compose_on"] = lambda: bool(
    getattr(app.state, "config", None) is not None and composeweb.enabled(app.state.config))
templates.env.globals["compose_t"] = composeweb.compose_token


def _assistant_on() -> bool:
    """A provider for the in-app assistant is set up (nav link)."""
    factory = getattr(app.state, "factory", None)
    if factory is None:
        return False
    from ..models import AiProvider
    try:
        with factory() as s:
            return s.scalar(select(AiProvider.id).where(AiProvider.active.is_(True)).limit(1)) is not None
    except Exception:
        return False


templates.env.globals["assistant_on"] = _assistant_on


# outermost: client address and scheme from a trusted reverse proxy, before anything uses them
app.add_middleware(proxy.ProxyHeaders)

# login through Home Assistant (off by default)
from . import haweb  # noqa: E402
app.include_router(haweb.router)

# sign-in protection: statistics of sign-ins, the admin's rules
from . import loginweb
from .. import loginrisk, secalerts  # noqa: E402
app.include_router(loginweb.router)

# notifications: web push, the users' rules, the service worker
from . import notifyweb
app.include_router(notifyweb.router)
templates.env.globals["country_name"] = loginweb.country_name
templates.env.globals["login_questions"] = loginweb.login_questions
templates.env.globals["security_alerts"] = loginweb.security_alerts
templates.env.globals["alert_title"] = lambda kind: secalerts.KIND_TITLES.get(kind, kind)
templates.env.globals["reason_label"] = lambda code: loginrisk.REASON_LABELS.get(code, code)
