"""Web side of the app login: gate (middleware helper), login / re-auth flow,
security settings (protection level, password, TOTP, passkeys, recovery
codes, sessions).

Templates and the login rate limiter live in ``app.py``; they are imported
lazily inside the handlers because ``app.py`` includes this router at its end.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from datetime import timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy import delete, select
from starlette.concurrency import run_in_threadpool

from .. import auth, avatars, geoip, loginai, loginlog, loginrisk, loginwatch, secalerts
from ..db import session_scope
from .. import tenancy
from ..models import AppUser, AuthCredential, AuthSession, UserAvatar, utcnow
from ..settings import set_user_value, user_value
from .assets import static_url

router = APIRouter()

OPEN_PREFIXES = ("/login", "/static/", "/welcome/")
REG_CHALLENGE = "auth_reg_challenge"   # UserSetting
FACTOR_LABELS = {"password": "Passwort", "totp": "Einmalcode", "passkey": "Passkey", "ha": "Home Assistant"}


# --------------------------------------------------------------------- helpers
def _webapp():
    from . import app as webapp
    return webapp


log = logging.getLogger("mailanalyzer.auth")
PASSKEY_FAILED = "Passkey nicht registriert – bitte erneut versuchen."

def safe_next(value: str | None) -> str:
    """Only local paths – never an open redirect. Browsers drop tabs and line breaks from
    an address, so "/<tab>/evil.example" would become "//evil.example" where the target
    reaches a script or a link instead of a Location header (passkey sign-in, "Cancel"):
    no control characters at all."""
    value = (value or "").strip()
    if (not value.startswith("/") or value.startswith("//") or "\\" in value
            or any(ord(c) < 0x20 or ord(c) == 0x7F for c in value)):
        return "/mail?view=inbox"
    if value.startswith("/login"):
        return "/mail?view=inbox"
    if "error=" in value or "es=" in value:
        # the redirect after the login would sign a text somebody else wrote (SR5 A5-04)
        path, _, query = value.partition("?")
        kept = [(k, v) for k, v in parse_qsl(query, keep_blank_values=True) if k not in ("error", "es")]
        value = path + ("?" + urlencode(kept) if kept else "")
    return value


def is_navigation(request: Request) -> bool:
    mode = request.headers.get("sec-fetch-mode")
    if mode:
        return mode == "navigate"
    return request.method == "GET" and "text/html" in request.headers.get("accept", "")


def origin_and_rp(request: Request) -> tuple[str, str]:
    public = os.environ.get("MA_PUBLIC_URL", "").strip().rstrip("/")
    if public:
        parts = urlsplit(public)
        return f"{parts.scheme}://{parts.netloc}", parts.hostname or ""
    host = request.headers.get("host", "localhost")
    origin = f"{request.url.scheme}://{host}"
    return origin, urlsplit(origin).hostname or "localhost"


def set_cookie(request: Request, response: Response, token: str, settings: auth.AuthSettings | None) -> None:
    days = settings.max_days if settings else 30
    response.set_cookie(auth.COOKIE, token, max_age=int(days * 86400), path="/", httponly=True,
                        samesite="lax", secure=request.url.scheme == "https")


def _factory(request: Request):
    return request.app.state.factory


# ------------------------------------------------------------------------ gate
def current_mode(request: Request) -> str:
    with _factory(request)() as s:
        return auth.mode(s)


def check_session(request: Request) -> Response | None:
    """Middleware helper for mode "session": None = let the request through."""
    with session_scope(_factory(request)) as s:
        settings = auth.load_settings(s) or auth.AuthSettings(level="password")
        row = auth.get_session(s, request.cookies.get(auth.COOKIE))
        if auth.is_active(row, settings):
            user = s.get(AppUser, row.owner_id or tenancy.ADMIN_ID)
            if user is None or user.disabled_at is not None:
                row.revoked_at = utcnow()
                return _deny_login(request)
            request.state.user_id = user.id
            # background polling (live list updates) must not keep an idle session alive
            if not request.headers.get("x-background"):
                auth.touch(row)
            request.state.auth_session = row.id
            request.state.auth_at = row.auth_at
            # leaving the protected pages ends the step-up; the encryption page is one of them
            # (after confirming the factor the user is sent back there to save)
            if is_navigation(request) and not request.url.path.startswith(UNLOCK_AREAS):
                drop_unlock(row.id)
            return None
    return _deny_login(request)


def _deny_login(request: Request) -> Response:
    target = request.url.path + (("?" + request.url.query) if request.url.query else "")
    login = "/login?" + urlencode({"next": target})
    if is_navigation(request):
        return RedirectResponse(login, status_code=303)
    return JSONResponse({"error": "Anmeldung erforderlich", "login": login}, status_code=401)


def current_user(request: Request) -> AppUser | None:
    """The logged-in user (cached per request; detached)."""
    if "user" in request.state._state:
        return request.state.user
    uid = getattr(request.state, "user_id", None)
    user = None
    if uid:
        with tenancy.system(), _factory(request)() as s:
            user = s.get(AppUser, uid)
            if user is not None:
                s.expunge(user)
    request.state.user = user
    return user


def is_admin(request: Request) -> bool:
    user = current_user(request)
    return bool(user is not None and user.is_admin)


# ----------------------------------------------------------------- admin networks (Review 7, F3)
ADMIN_NETWORKS_ENV = "MA_ADMIN_NETWORKS"
# the security area and the user administration; admin actions elsewhere go through require_admin
NETWORK_PREFIXES = ("/settings/security", "/settings/users", "/setup/restart")
NETWORK_EXEMPT = ("/settings/security/notice",)


def _admin_networks():
    """None = no restriction (default). Otherwise the networks the admin and security
    area may be used from (same syntax as MA_TRUSTED_PROXIES: addresses or networks)."""
    from .proxy import Trusted
    spec = os.environ.get(ADMIN_NETWORKS_ENV, "").strip()
    if not spec:
        return None
    try:
        return _parsed_networks(spec, Trusted)
    except ValueError as exc:
        log.error("%s ignored: %s", ADMIN_NETWORKS_ENV, exc)
        return Trusted("")              # a broken value locks the area rather than opening it


_net_cache: dict[str, object] = {}


def _parsed_networks(spec: str, cls):
    if spec not in _net_cache:
        _net_cache.clear()
        _net_cache[spec] = cls(spec.replace("*", ""))      # "*" would mean everybody: not here
    return _net_cache[spec]


def network_refused(request: Request) -> Response | None:
    """The admin and security area only from the networks in MA_ADMIN_NETWORKS."""
    nets = _admin_networks()
    if nets is None or getattr(request.state, "auth_mode", "none") == "none":
        return None
    ip = _webapp().client_ip(request)
    if ip in nets:
        return None
    _webapp().auth_log.warning("admin/security area refused for %s (%s)", ip, request.url.path)
    from ..i18n import t as translate
    from .app import request_language
    lang = request_language(request)
    text = translate("Dieser Bereich ist nur aus den festgelegten Netzen erreichbar (zum Beispiel aus dem "
                     "Heimnetz). Deine Adresse:", lang) + " " + ip
    if not is_navigation(request):
        return JSONResponse({"error": text}, status_code=403)
    import html as _html
    back = translate("Zurück zur App", lang)
    return HTMLResponse(f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
                        f'<meta name="viewport" content="width=device-width, initial-scale=1">'
                        f'<title>{_html.escape(text[:60])}</title><link rel="stylesheet" href="{static_url("app.css")}">'
                        f'</head><body><main class="page"><p class="warn">{_html.escape(text)}</p>'
                        f'<p><a href="/">{_html.escape(back)}</a></p></main></body></html>', status_code=403)


def admin_here(request: Request) -> bool:
    """An admin reaching the app from the networks in MA_ADMIN_NETWORKS (no such setting: any
    admin). For the admin parts of pages every user has: from elsewhere an admin's session
    changes there what any user's does and no more – a stolen one must not set a provider for
    everybody or read everybody's sign-ins (A8-10)."""
    if not is_admin(request):
        return False
    nets = _admin_networks()
    return nets is None or getattr(request.state, "auth_mode", "none") == "none" \
        or _webapp().client_ip(request) in nets


def require_admin(request: Request) -> Response | None:
    """System settings, users, backup, protection level: admins only."""
    if is_admin(request):
        return network_refused(request)
    if is_navigation(request):
        return RedirectResponse("/settings?tab=accounts", status_code=303)
    from ..i18n import t as translate
    from .app import request_language
    return JSONResponse({"error": translate("Nur für Admins", request_language(request))}, status_code=403)


def require_fresh(request: Request, context: str, next_url: str | None = None) -> Response | None:
    """Ask for a new authentication when the last one is older than allowed
    for ``context`` (send, settings, security, actions). None = fresh enough."""
    if getattr(request.state, "auth_mode", "none") != "session":
        return None
    with _factory(request)() as s:
        settings = auth.load_settings(s)
        row = s.get(AuthSession, getattr(request.state, "auth_session", "") or "")
        if settings is None or auth.is_fresh(row, settings, context):
            return None
    nxt = next_url or request.headers.get("referer") or "/"
    nxt = safe_next(urlsplit(nxt).path + (("?" + urlsplit(nxt).query) if urlsplit(nxt).query else ""))
    url = "/login?" + urlencode({"reauth": context, "next": nxt})
    if is_navigation(request):
        return RedirectResponse(url, status_code=303)
    return JSONResponse({"error": "Bitte erneut anmelden", "reauth": url}, status_code=401)


# ----------------------------------------------------------------- login flow
def _flow_row(s, request: Request) -> tuple[AuthSession, str | None]:
    """Session row carrying the flow; creates a pending one (→ new cookie token)."""
    row = auth.get_session(s, request.cookies.get(auth.COOKIE))
    if row is not None:
        return row, None
    token, row = auth.new_session(s, _webapp().client_ip(request), request.headers.get("user-agent", ""))
    s.flush()
    return row, token


def flow_paths(s, settings: auth.AuthSettings | None, row: AuthSession | None,
               flow: dict | None = None) -> list[list[str]]:
    """A new login may go through Home Assistant; a re-login only with the own factors.
    A very suspicious sign-in (level 2) has its own, longer paths: the factors so far
    plus a passkey or code (set by the server in ``flow["stepup"]``, never by the browser)."""
    if settings is None:
        return []
    if row is not None and row.auth_at is not None:
        return settings.paths()
    extra = (flow or {}).get("stepup") if row is not None else None
    if extra:
        return [list(p) for p in extra if isinstance(p, list) and all(isinstance(f, str) for f in p)]
    return auth.login_paths(s, settings)


def _state(s, request: Request) -> dict:
    settings = auth.load_settings(s)
    row = auth.get_session(s, request.cookies.get(auth.COOKIE))
    active = bool(settings and auth.is_active(row, settings))
    flow = auth.flow_of(row) if row is not None else {"done": []}
    paths = flow_paths(s, settings, row, flow)
    return {"settings": settings, "row": row, "active": active, "flow": flow, "paths": paths,
            "next": auth.next_factors(paths, flow["done"])}


def _flow_user(s, row: AuthSession | None, flow: dict) -> int | None:
    """Whose login this is: known after the password (several users), from
    the session on re-auth, and always the admin while there is only one user."""
    if row is not None and row.auth_at is not None:
        return row.owner_id or tenancy.ADMIN_ID
    if flow.get("user"):
        return int(flow["user"])
    return None if auth.multi_user(s) else tenancy.ADMIN_ID


def _proven_user(s, st: dict) -> int | None:
    """Whose picture the login pages may show: the user of this sign-in once a factor was right,
    or the user who is signed in (a re-login before something sensitive). Before that nobody –
    also where there is only one user: a picture is not for everybody who reaches the page.
    A sign-in refused for its risk leaves no factor behind, so it shows nothing either."""
    if not (st["flow"]["done"] or st["active"]):
        return None
    return _flow_user(s, st["row"], st["flow"])


def _login_picture(s, uid: int) -> dict | None:
    """The user's name and picture for the login page. An own picture comes from /login/avatar:
    the ordinary address needs a finished sign-in."""
    user = s.get(AppUser, uid)          # the login pages run without a user: nothing is filtered here
    if user is None or user.disabled_at is not None:
        return None
    v = avatars.view_of(user, static_url)
    if v["kind"] == "upload":
        mark = (user.avatar or "")[2:14]
        v.update(src=f"/login/avatar?s=full&v={mark}", still=f"/login/avatar?s=still&v={mark}",
                 thumb=f"/login/avatar?s=thumb&v={mark}")
    return v


def _login_page(request: Request, nxt: str, reauth: str, error: str = "", status: int = 200):
    webapp = _webapp()
    with _factory(request)() as s:
        st = _state(s, request)
        if auth.mode(s) != "session":
            return RedirectResponse(safe_next(nxt), status_code=303)
        if st["active"] and not reauth:
            return RedirectResponse(safe_next(nxt), status_code=303)
        uid = _flow_user(s, st["row"], st["flow"])
        with tenancy.as_user(uid or 0):
            ui = webapp.effective_ui(s, request.app.state.config)
            has_recovery = auth.recovery_left(s) > 0
        if uid is None:     # nobody known yet: the browser's language, as on the invitation page (E8-13)
            ui = ui.model_copy(update={"language": webapp.browser_language(request)})
        user = s.get(AppUser, uid) if uid else None
        proven = _proven_user(s, st)
        who = _login_picture(s, proven) if proven else None
        alternatives = []
        for p in st["paths"]:
            if p[:len(st["flow"]["done"])] == st["flow"]["done"]:
                alternatives.append(p)
        return webapp.templates.TemplateResponse(request, "login.html", {
            "ui": ui, "next": safe_next(nxt), "reauth": reauth if reauth in auth.REAUTH_CONTEXTS else "",
            # "ha" only comes from /login/ha, there is nothing to type for it here
            "error": error, "factors": [f for f in st["next"] if f != auth.HA_FACTOR], "done": st["flow"]["done"],
            "paths": alternatives, "factor_labels": FACTOR_LABELS,
            "recovery_possible": has_recovery and "password" in st["flow"]["done"]
                                 and any(f in ("totp", "passkey") for f in st["next"]),
            "require_uv": _require_uv(st["settings"]),
            "ask_user": uid is None, "login_user": user.username if user else "",
            "step_up": bool(st["flow"].get("stepup")), "who": who, "login_page": True,
        }, status_code=status)


@router.get("/login/avatar")
def login_avatar(request: Request, s: str = "thumb"):
    """The own picture of the user who is signing in – for nobody before a factor was right,
    and never another user's: the address names no user."""
    with _factory(request)() as db:
        st = _state(db, request)
        uid = _proven_user(db, st) if auth.mode(db) == "session" else None
        row = db.get(UserAvatar, uid) if uid else None
        if row is None:
            raise HTTPException(404)
        data = {"full": row.data, "still": row.still}.get(s, row.thumb)
    return Response(data, media_type="image/webp", headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'"})


@router.get("/login/theme.css")
def login_theme(request: Request):
    """The own colour theme on the login page, for the user the page is shown for (the ordinary
    address of the stylesheet needs a finished sign-in)."""
    from .. import themes
    with _factory(request)() as db:
        st = _state(db, request)
        uid = _flow_user(db, st["row"], st["flow"]) if auth.mode(db) == "session" else None
        with tenancy.as_user(uid or 0):
            ui = _webapp().effective_ui(db, request.app.state.config)
    pid = ui.palette[7:] if ui.palette.startswith("custom:") else ""
    body = "".join(themes.css(t) for t in ui.custom_themes if t["id"] == pid)
    return Response(body, media_type="text/css; charset=utf-8", headers={"Cache-Control": "private, no-store"})


def _require_uv(settings: auth.AuthSettings | None) -> bool:
    return bool(settings and settings.level == "passkey")


_last_cleanup = [0.0]


LOGIN_ERRORS = {"password": "Passwort falsch.", "credentials": "Benutzername oder Passwort falsch.",
                "totp": "Code ungültig.", "recovery": "Code ungültig.",
                "passkey": "Passkey wurde nicht akzeptiert.", "failed": "Fehlgeschlagen.",
                "ha": "Anmeldung über Home Assistant nicht möglich."}


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "", reauth: str = "", error: str = ""):
    error = LOGIN_ERRORS.get(error, "")
    import time as _t
    if _t.monotonic() - _last_cleanup[0] > 600:  # drop abandoned login attempts and old sessions
        _last_cleanup[0] = _t.monotonic()
        with session_scope(_factory(request)) as s:
            auth.cleanup(s, auth.load_settings(s))
    return _login_page(request, next, reauth, error)


FLOW_MAX_FAILURES = 5   # wrong factors in one login attempt before it starts over


def signed_in(s, request: Request, uid: int, new_token: str, ip: str, factor: str, via: str = "",
              risk: dict | None = None, done: list | None = None, flow_sid: str = "") -> bool:
    """After a complete sign-in (own factors or Home Assistant): remember address and
    device, store the event with its level (loginrisk), tell the admin about an unusual
    one, and decide whether the notice about fended-off attempts is shown – only to
    experts who want it; for everybody else it is dropped. Returns True when the
    notice is waiting."""
    session_id = auth._hash_token(new_token)
    agent = request.headers.get("user-agent", "")
    data_dir = request.app.state.config.data_dir
    rating = loginrisk.Assessment.from_flow(risk)
    alert_id = None
    try:
        outcome = loginrisk.outcome_of(rating.level, done or [factor])
        ev = loginlog.record(s, data_dir, owner_id=uid, outcome=outcome, factor=factor, ip=ip, user_agent=agent,
                             via=via, session=session_id, risk=rating.level, reasons=rating.reasons,
                             ai=rating.ai, ask=rating.level >= 1)
        if ev is not None and rating.level >= 1:
            alert_id = loginrisk.alert_for(s, ev)
        loginrisk.settle_flow(s, uid, flow_sid)
    except Exception:                           # noqa: BLE001 – the sign-in itself must not fail
        log.exception("recording a sign-in")
    waiting = loginwatch.on_login(s, uid, session_id, ip, agent, remember=rating.level == 0)
    if waiting and not loginlog.wants_failure_notice(s, uid, request.app.state.config):
        loginwatch.dismiss(s, uid)
        waiting = False
    if alert_id:
        request.state.alert_id = alert_id       # sent once the sign-in is committed
    return waiting


def rate(s, request: Request, uid: int, ip: str):
    """Level of a sign-in whose first factor was right (loginrisk); never raises."""
    try:
        protection = loginlog.load_protection(s)
        rating = loginrisk.assess(s, request.app.state.config.data_dir, uid, ip, request.headers.get("user-agent", ""),
                                  protection=protection)
        return loginai.second_opinion(s, request, uid, rating, protection)     # level 1 only, may raise to 2
    except Exception:                           # noqa: BLE001
        log.exception("rating a sign-in")
        return loginrisk.Assessment()


def send_alert(request: Request) -> None:
    """After the transaction: the warning of this request on to the webhook (background)."""
    alert_id = getattr(request.state, "alert_id", None)
    if alert_id:
        request.state.alert_id = None
        secalerts.notify(request.app.state.factory, request.app.state.config.data_dir, alert_id)


# Factors checked at the same time, by sign-in and by unlocking together. Each check holds a
# database connection and a password check about 32 MB: a burst of sign-ins must neither empty
# the pool for everybody else nor take the memory of a small server (A8-01, A8-02, C8-05).
CHECKS_AT_ONCE = 4
CHECK_WAIT = 3.0            # seconds a step waits for its turn
_checks = threading.BoundedSemaphore(CHECKS_AT_ONCE)
BUSY = "Gerade melden sich viele an – bitte gleich noch einmal versuchen."


class _Refused(Exception):
    """A login step ends with this message: raised inside the database session, answered after
    it is closed – the login page opens a session of its own (A8-01)."""


def _turn(request: Request) -> bool:
    """Wait for a free check. False: none came free – counted against the address, so whoever
    floods the sign-in is locked out like after wrong passwords."""
    if _checks.acquire(timeout=CHECK_WAIT):
        return True
    webapp = _webapp()
    webapp._record_failure(webapp.client_ip(request), time.monotonic())
    return False


def _advance(request: Request, factor: str, verify, nxt: str, reauth: str, json_reply: bool = False,
             username: str = "", unlock=None):
    """Run one login step. ``verify(s)`` returns True when the factor is valid;
    it runs as the user who logs in (their factors only). ``unlock(s, uid, row,
    token)`` runs after a valid factor and may open the user's key ring
    (keysweb). Returns a redirect (or JSON for passkeys)."""
    def refuse(msg: str, status: int = 429):
        return JSONResponse({"error": msg}, status_code=status) if json_reply else \
            _login_page(request, nxt, reauth, msg, status=status)
    if not _turn(request):
        return refuse(BUSY, 503)
    try:
        return _advance_step(request, factor, verify, nxt, reauth, json_reply, username, unlock)
    except _Refused as exc:
        return refuse(str(exc))
    finally:
        _checks.release()


def _advance_step(request: Request, factor: str, verify, nxt: str, reauth: str, json_reply: bool,
                  username: str, unlock):
    webapp = _webapp()
    ip = webapp.client_ip(request)
    name_key = "user:" + username.strip().lower()[:64] if username.strip() else None
    import time as _t
    # a browser that signed in as this user before is not kept out by limits that anyone
    # sharing the address could start (router loopback, mobile carrier NAT) – SR5 A5-02, R7 F4
    known = bool(name_key) and factor == "password" and webapp.known_device(request, username)
    wait = webapp.user_wait(name_key, _t.monotonic()) if name_key and factor == "password" and not known else 0
    ipuser_key = webapp.ip_user_key(ip, username) if factor == "password" else None
    if wait or (not known and (webapp._blocked(ip, _t.monotonic(), webapp.LOGIN_MAX_PER_IP)
                               or (ipuser_key and webapp._blocked(ipuser_key, _t.monotonic())))):
        msg = (f"Zu viele falsche Passwörter – bitte {int(wait) + 1} Sekunden warten." if wait else
               "Zu viele fehlgeschlagene Anmeldungen – bitte später erneut versuchen.")
        raise _Refused(msg)
    token = None
    known_as = ""
    fail_uid = 0
    several = False
    notice_waiting = False
    denied = None
    flow_sid, done_before, risk_before = "", [], None
    counted: list[tuple[str, float]] = []       # failures counted before the check (A8-02)
    with session_scope(_factory(request)) as s:
        settings = auth.load_settings(s)
        if settings is None or settings.level == "none":
            return (JSONResponse({"ok": True, "next": safe_next(nxt)}) if json_reply
                    else RedirectResponse(safe_next(nxt), status_code=303))
        row, token = _flow_row(s, request)
        flow = auth.flow_of(row)
        if row.auth_at is not None and not auth.is_active(row, settings):
            # expired session: start over as a fresh login
            s.delete(row)
            s.flush()
            token, row = auth.new_session(s, ip, request.headers.get("user-agent", ""))
            s.flush()
            flow = auth.flow_of(row)
        paths = flow_paths(s, settings, row, flow)
        allowed = [f for f in auth.next_factors(paths, flow["done"]) if f != auth.HA_FACTOR]
        flow_sid = (row.id or "")[:16]              # this sign-in attempt (before the new session)
        done_before, risk_before = list(flow["done"]), flow.get("risk")
        # several users and a fresh sign-in: the answer names user name and password together
        several = row.auth_at is None and auth.multi_user(s)
        uid = _flow_user(s, row, flow)
        if uid is None and factor == "password":
            user = auth.find_user(s, username)
            # unknown or disabled: verify against nobody (same cost, no hint)
            uid = user.id if user is not None and user.disabled_at is None else 0
        elif uid is not None:
            user = s.get(AppUser, uid)
            if user is None or user.disabled_at is not None:
                uid = 0
        if factor == "password" and uid:
            # the user the password is checked for – also without a typed name (single
            # user, re-auth): counted and slowed down like a typed name (SR6 A6-02)
            real = (user.username or "").strip().lower()[:64]
            if real and "user:" + real != name_key:
                name_key = "user:" + real
                ipuser_key = webapp.ip_user_key(ip, real)
                known_real = webapp.known_device(request, real, s)
                wait = 0 if known_real else webapp.user_wait(name_key, _t.monotonic())
                if wait or (not known_real and webapp._blocked(ipuser_key, _t.monotonic())):
                    raise _Refused(
                        f"Zu viele falsche Passwörter – bitte {int(wait) + 1} Sekunden warten." if wait else
                        "Zu viele fehlgeschlagene Anmeldungen – bitte später erneut versuchen.")
        ok = False
        factor_key = f"uid:{uid}" if uid and factor != "password" else None
        if factor_key and webapp._blocked(factor_key, _t.monotonic()):
            # second factor guessed too often for this user (needs the password, so no lock-out risk)
            raise _Refused("Zu viele falsche Codes – bitte später erneut versuchen.")
        # counted before the check, taken back when the factor is right: requests arriving
        # together each see the ones before them and do not slip past the limits (A8-02)
        for key in ((name_key, ipuser_key) if factor == "password" else (factor_key,)):
            if key:
                at = _t.monotonic()
                webapp._record_failure(key, at)
                counted.append((key, at))
        with tenancy.as_user(uid or 0):
            if uid is None:
                pass   # several users: the password (with user name) comes first
            elif factor == "recovery":
                # a recovery code replaces the second factor, never the password: at the level
                # "passkey only" it is no way in by itself
                target = next((f for f in allowed if f in ("totp", "passkey")), None)
                if target and "password" in flow["done"] and verify(s):
                    flow["done"].append(target)
                    ok = True
            elif factor in allowed and verify(s):
                flow["done"].append(factor)
                ok = True
        if ok and uid and row.auth_at is None and len(flow["done"]) == 1 and "risk" not in flow:
            # the first factor was right: how usual is this sign-in? (loginrisk)
            rating = rate(s, request, uid, ip)
            flow["risk"] = rating.as_flow()
            if rating.level >= 2:
                how, extra = loginrisk.plan_step_up(s, uid, paths, flow["done"])
                if how == "stepup":                 # the own passkey or code in addition
                    flow["stepup"] = paths = extra
                elif how == "none" and loginlog.load_protection(s).without_factor != "allow":
                    # refused – answered exactly like a wrong password (text, status, waiting, brakes)
                    flow["done"].pop()
                    flow.pop("risk", None)
                    ok, denied = False, rating
        if ok:
            for key, at in counted:
                webapp._take_back(key, at)
        if ok and uid:
            flow["user"] = uid
            if unlock is not None:
                unlock(s, uid, row, token or request.cookies.get(auth.COOKIE))
        flow.pop("challenge", None)
        if not ok:
            flow["fails"] = int(flow.get("fails") or 0) + 1
            if flow["fails"] >= FLOW_MAX_FAILURES:
                # this login attempt is used up: start again with the first factor
                flow = {"done": [], "purpose": flow.get("purpose", "login"), "started": flow.get("started")}
            row.flow = flow
            failure = True
            fail_uid = uid or 0
        else:
            failure = False
            if auth.is_complete(paths, flow["done"]):
                old_box, old_token = row.key_box, token or request.cookies.get(auth.COOKIE)
                new_token = auth.finish(s, row, uid, flow["done"])
                s.flush()
                _keysweb().on_login_done(
                    s, uid, old_box, old_token,
                    s.get(AuthSession, auth._hash_token(new_token)) if new_token else row,
                    new_token or old_token, request.app.state.config)
                who = s.get(AppUser, uid)
                who.last_login_at = utcnow()
                if who.invite_hash:        # the account is in use: the invitation link is done (F8-03)
                    who.invite_hash = who.invite_expires_at = None
                if new_token:              # a sign-in (not a re-authentication): what the user should know
                    notice_waiting = signed_in(s, request, uid, new_token, ip, factor,
                                               via="ha" if auth.HA_FACTOR in flow["done"] else "",
                                               risk=flow.get("risk"), done=flow["done"], flow_sid=flow_sid)
                token = new_token or token
                webapp.auth_log.info("login %s from %s", "re-auth" if new_token is None else "ok", ip)
                webapp.forgive(ip, f"uid:{uid}", "user:" + (who.username or "").lower()[:64],
                               also=(webapp.ip_user_key(ip, who.username or "") or "",))
                done = True
                known_as = who.username or ""
            else:
                row.flow = flow
                done = False
    send_alert(request)
    if failure:
        webapp._record_failure(ip, _t.monotonic())
        have = {key for key, _at in counted}    # the others were counted before the check
        for key in (name_key if factor == "password" else None, ipuser_key, factor_key):
            if key and key not in have:
                webapp._record_failure(key, _t.monotonic())
        request.state.login_failed = True       # the middleware waits (same pace as Basic auth)
        webapp.auth_log.warning("failed %s from %s", factor, ip)
        agent = request.headers.get("user-agent", "")
        data_dir = request.app.state.config.data_dir
        if denied is not None:                  # the password was right: "was it you?" later, admin warned
            loginrisk.refused(_factory(request), data_dir, fail_uid, "denied", factor, ip, agent, denied,
                              session=flow_sid)
        elif fail_uid and factor != "password" and {"password", auth.HA_FACTOR} & set(done_before):
            # password (or Home Assistant) right, further factor wrong: somebody may know the password
            loginrisk.refused(_factory(request), data_dir, fail_uid, "stepup_failed", factor, ip, agent,
                              loginrisk.Assessment.from_flow(risk_before), session=flow_sid)
        else:
            if fail_uid and factor == "password":   # shown (to experts who want it) after the next sign-in
                try:
                    with session_scope(_factory(request)) as s:
                        loginwatch.record_failure(s, fail_uid, ip, factor)
                except Exception:               # noqa: BLE001 – the login answer must not fail
                    log.exception("recording a failed sign-in")
            loginlog.safely(_factory(request), data_dir, owner_id=fail_uid or None, outcome="failed", factor=factor,
                            ip=ip, user_agent=agent)
        key = "credentials" if factor == "password" and several else (factor if factor in LOGIN_ERRORS else "failed")
        if json_reply:
            resp = JSONResponse({"error": LOGIN_ERRORS[key]}, status_code=400)
        else:   # only the key goes into the address: a link cannot put its own text on the login page
            resp = RedirectResponse("/login?" + urlencode({"next": nxt, "reauth": reauth, "error": key}),
                                    status_code=303)
    else:
        target = safe_next(nxt) if done else "/login?" + urlencode({"next": nxt, "reauth": reauth})
        resp = (JSONResponse({"ok": True, "next": target}) if json_reply
                else RedirectResponse(target, status_code=303))
    if token:
        with _factory(request)() as s:
            set_cookie(request, resp, token, auth.load_settings(s))
    if not failure and done and known_as:
        webapp.remember_device(request, resp, known_as)
    if notice_waiting:
        resp.set_cookie(loginwatch.NOTICE_COOKIE, "1", path="/", httponly=True, samesite="lax",
                        secure=request.url.scheme == "https")
    return resp


@router.post("/login/password")
async def login_password(request: Request):
    form = await request.form()
    pw = str(form.get("password") or "")
    config = request.app.state.config
    return await run_in_threadpool(_advance, request, "password", lambda s: auth.check_password(s, pw),
                                   str(form.get("next") or ""), str(form.get("reauth") or ""), False,
                                   str(form.get("username") or ""),
                                   lambda s, uid, row, tok: _keysweb().on_password(s, uid, row, tok, pw, config))


@router.post("/login/totp")
async def login_totp(request: Request):
    form = await request.form()
    code = str(form.get("code") or "")
    return await run_in_threadpool(_advance, request, "totp", lambda s: auth.check_totp(s, code),
                                   str(form.get("next") or ""), str(form.get("reauth") or ""))


@router.post("/login/recovery")
async def login_recovery(request: Request):
    form = await request.form()
    code = str(form.get("code") or "")
    return await run_in_threadpool(_advance, request, "recovery", lambda s: auth.use_recovery_code(s, code),
                                   str(form.get("next") or ""), str(form.get("reauth") or ""))


@router.post("/login/restart")
async def login_restart(request: Request):
    form = await request.form()
    with session_scope(_factory(request)) as s:
        row = auth.get_session(s, request.cookies.get(auth.COOKIE))
        if row is not None:
            row.flow = None
    return RedirectResponse("/login?" + urlencode({"next": str(form.get("next") or ""),
                                                   "reauth": str(form.get("reauth") or "")}), status_code=303)


@router.post("/login/passkey/options")
def login_passkey_options(request: Request):
    origin, rp_id = origin_and_rp(request)
    token = None
    with session_scope(_factory(request)) as s:
        settings = auth.load_settings(s)
        if settings is None:
            raise HTTPException(400, "keine Anmeldung eingerichtet")
        row, token = _flow_row(s, request)
        flow = auth.flow_of(row)
        if "passkey" not in auth.next_factors(flow_paths(s, settings, row, flow), flow["done"]):
            raise HTTPException(400, "Passkey ist jetzt nicht dran")
        uid = _flow_user(s, row, flow)
        if uid is None:
            raise HTTPException(400, "Bitte zuerst Benutzername und Passwort eingeben")
        with tenancy.as_user(uid):
            options, challenge = auth.authentication_options(s, rp_id, _require_uv(settings))
            options = _keysweb().with_prf(options, s, uid)
        flow["challenge"] = auth._b64(challenge)
        row.flow = flow
    resp = Response(options, media_type="application/json")
    if token:
        with _factory(request)() as s:
            set_cookie(request, resp, token, auth.load_settings(s))
    return resp


@router.post("/login/passkey")
async def login_passkey(request: Request, payload: dict = Body(...)):
    origin, rp_id = origin_and_rp(request)
    credential = payload.get("credential") or {}

    def verify(s):
        row = auth.get_session(s, request.cookies.get(auth.COOKIE))
        challenge = (row.flow or {}).get("challenge") if row else None
        if not challenge:
            return False
        settings = auth.load_settings(s)
        return auth.verify_passkey(s, credential, auth._unb64(challenge), rp_id, origin,
                                   _require_uv(settings)) is not None

    config = request.app.state.config
    return await run_in_threadpool(_advance, request, "passkey", verify, str(payload.get("next") or ""),
                                   str(payload.get("reauth") or ""), True, "",
                                   lambda s, uid, row, tok: _keysweb().on_passkey(s, uid, row, tok, credential, config))


@router.post("/logout")
def logout(request: Request):
    with session_scope(_factory(request)) as s:
        row = auth.get_session(s, request.cookies.get(auth.COOKIE))
        if row is not None:
            row.revoked_at = utcnow()
            # the page removes its own web push before it signs out (push.js); a browser
            # registered in this very session goes in any case, unless the user keeps it
            with tenancy.as_user(row.owner_id):
                keeps = _notify().prefs(s).logout_keeps
            if not keeps:
                from ..models import PushSubscription
                with tenancy.system():
                    s.execute(delete(PushSubscription).where(PushSubscription.owner_id == row.owner_id,
                                                             PushSubscription.created_session == row.id[:16]))
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(auth.COOKIE, path="/")
    resp.delete_cookie(_webapp().KNOWN_COOKIE, path="/login")    # signing out forgets the browser (SR6 A6-01)
    return resp


# ------------------------------------------------- security area: step-up
# Entering the security page always asks for one security factor (passkey or
# one-time code; the password only if neither is set up). The unlock holds while
# the user stays on the security pages (max. SEC_GRANT_SECONDS) and is dropped as
# soon as another page is opened. Kept in memory: a restart simply asks again.
SEC_GRANT_SECONDS = 600
UNLOCK_AREAS = ("/settings/security", "/settings/encryption", "/setup")   # the step-up stays valid here
UNLOCK_URL = "/settings/security/unlock"
_sec_grants: dict[str, float] = {}
_sec_challenges: dict[str, bytes] = {}
_sec_lock = threading.Lock()


def sec_factors(s) -> list[str]:
    have = auth.configured_factors(s)
    strong = [f for f in ("passkey", "totp") if f in have]
    return strong or (["password"] if "password" in have else [])


def _sid(request: Request) -> str | None:
    return getattr(request.state, "auth_session", None)


def has_unlock(request: Request) -> bool:
    sid = _sid(request)
    with _sec_lock:
        until = _sec_grants.get(sid or "")
    return bool(sid and until and until > time.monotonic())


def _grant(request: Request) -> None:
    sid = _sid(request)
    if sid:
        with _sec_lock:
            _sec_grants[sid] = time.monotonic() + SEC_GRANT_SECONDS


def grant_unlock(session_id: str | None) -> None:
    """Unlock the security area for a session (used right after the user set
    up protection themself, e.g. in the setup wizard)."""
    if session_id:
        with _sec_lock:
            _sec_grants[session_id] = time.monotonic() + SEC_GRANT_SECONDS


def drop_unlock(session_id: str | None) -> None:
    if session_id:
        with _sec_lock:
            _sec_grants.pop(session_id, None)
            _sec_challenges.pop(session_id, None)


def unlock_next(value: str | None) -> str:
    """Where to go after the security factor: only back into the settings."""
    value = str(value or "")
    if (value.startswith("/settings/") and "//" not in value and "\\" not in value and ".." not in value
            and not value.startswith(UNLOCK_URL) and len(value) < 200):
        return value
    return "/settings/security"


def require_unlock(request: Request, back: str | None = None) -> Response | None:
    if getattr(request.state, "auth_mode", "none") != "session" or has_unlock(request):
        return None
    with _factory(request)() as s:
        if not sec_factors(s):
            return None
    url = UNLOCK_URL
    target = unlock_next(back or (request.url.path if request.method == "GET" else ""))
    if target != "/settings/security":
        url += "?" + urlencode({"next": target})
    if is_navigation(request):
        return RedirectResponse(url, status_code=303)
    return JSONResponse({"error": "Bitte Sicherheitsfaktor bestätigen", "reauth": url}, status_code=401)


@router.get(UNLOCK_URL, response_class=HTMLResponse)
def unlock_page(request: Request, error: str = "", next: str = ""):
    webapp = _webapp()
    target = unlock_next(next)
    if getattr(request.state, "auth_mode", "none") != "session" or has_unlock(request):
        return RedirectResponse(target, status_code=303)
    with _factory(request)() as s:
        factors = sec_factors(s)
        return webapp.templates.TemplateResponse(request, "unlock.html", {
            "ui": webapp.effective_ui(s, request.app.state.config), "factors": factors, "error": error,
            "factor_labels": FACTOR_LABELS, "next": target,
            "recovery_possible": auth.recovery_left(s) > 0 and any(f in ("totp", "passkey") for f in factors),
        })


def _unlock_step(request: Request, factor: str, verify, json_reply: bool = False, next: str = "",
                 after=None) -> Response:
    webapp = _webapp()
    target = unlock_next(next)
    again = UNLOCK_URL + ("?" + urlencode({"next": target}) + "&" if target != "/settings/security" else "?")
    ip = webapp.client_ip(request)
    if getattr(request.state, "auth_mode", "none") != "session" or not _sid(request):
        raise HTTPException(400, "keine Anmeldung aktiv")
    user_key = f"uid:{tenancy.user_id()}"
    if webapp._blocked(ip, time.monotonic(), webapp.LOGIN_MAX_PER_IP) or webapp._blocked(user_key, time.monotonic()):
        msg = "Zu viele fehlgeschlagene Anmeldungen – bitte später erneut versuchen."
        return (JSONResponse({"error": msg}, status_code=429) if json_reply
                else RedirectResponse(again + urlencode({"error": msg}), status_code=303))
    if not _turn(request):
        return (JSONResponse({"error": BUSY}, status_code=503) if json_reply
                else RedirectResponse(again + urlencode({"error": BUSY}), status_code=303))
    try:
        with session_scope(_factory(request)) as s:
            allowed = sec_factors(s)
            ok = (factor in allowed or (factor == "recovery" and any(f in ("totp", "passkey") for f in allowed))) \
                and verify(s)
            if ok and after is not None:
                after(s)
    finally:
        _checks.release()
    if not ok:
        webapp._record_failure(ip, time.monotonic())
        webapp._record_failure(user_key, time.monotonic())
        request.state.login_failed = True
        webapp.auth_log.warning("security unlock failed (%s) from %s", factor, ip)
        msg = {"password": "Passwort falsch.", "passkey": "Passkey wurde nicht akzeptiert."}.get(factor, "Code ungültig.")
        return (JSONResponse({"error": msg}, status_code=400) if json_reply
                else RedirectResponse(again + urlencode({"error": msg}), status_code=303))
    _grant(request)
    webapp.auth_log.info("security area unlocked (%s) from %s", factor, ip)
    return (JSONResponse({"ok": True, "next": target}) if json_reply
            else RedirectResponse(target, status_code=303))


@router.post(UNLOCK_URL + "/password")
async def unlock_password(request: Request):
    form = await request.form()
    pw = str(form.get("password") or "")
    token = request.cookies.get(auth.COOKIE)
    uid = tenancy.user_id()

    def open_keys(s):                           # the password also opens strictly protected keys
        _keysweb().on_password(s, uid, auth.get_session(s, token), token, pw, request.app.state.config)

    return await run_in_threadpool(_unlock_step, request, "password", lambda s: auth.check_password(s, pw),
                                   False, str(form.get("next") or ""), open_keys)


@router.post(UNLOCK_URL + "/totp")
async def unlock_totp(request: Request):
    form = await request.form()
    code = str(form.get("code") or "")
    return await run_in_threadpool(_unlock_step, request, "totp", lambda s: auth.check_totp(s, code),
                                   False, str(form.get("next") or ""))


@router.post(UNLOCK_URL + "/recovery")
async def unlock_recovery(request: Request):
    form = await request.form()
    code = str(form.get("code") or "")
    return await run_in_threadpool(_unlock_step, request, "recovery", lambda s: auth.use_recovery_code(s, code),
                                   False, str(form.get("next") or ""))


@router.post(UNLOCK_URL + "/passkey/options")
def unlock_passkey_options(request: Request):
    sid = _sid(request)
    if getattr(request.state, "auth_mode", "none") != "session" or not sid:
        raise HTTPException(400, "keine Anmeldung aktiv")
    _, rp_id = origin_and_rp(request)
    with session_scope(_factory(request)) as s:
        options, challenge = auth.authentication_options(s, rp_id, True)
    with _sec_lock:
        _sec_challenges[sid] = challenge
    return Response(options, media_type="application/json")


@router.post(UNLOCK_URL + "/passkey")
async def unlock_passkey(request: Request, payload: dict = Body(...)):
    origin, rp_id = origin_and_rp(request)
    credential = payload.get("credential") or {}
    with _sec_lock:
        challenge = _sec_challenges.pop(_sid(request) or "", None)

    def verify(s):
        return bool(challenge) and auth.verify_passkey(s, credential, challenge, rp_id, origin, True) is not None

    return await run_in_threadpool(_unlock_step, request, "passkey", verify, True, str(payload.get("next") or ""))


# ------------------------------------------------------------ security page
def _security_redirect(**params) -> RedirectResponse:
    return RedirectResponse("/settings/security?" + urlencode({k: v for k, v in params.items() if v}),
                            status_code=303)


@router.get("/settings/security", response_class=HTMLResponse)
def security_page(request: Request, saved: str = "", error: str = "", totp: int = 0):
    gate = require_unlock(request)
    if gate is not None:
        return gate
    webapp = _webapp()
    with session_scope(_factory(request)) as s:
        device_passwords = False
        if saved == "password":         # they stay valid: the notice says so and where to remove them
            from .. import devices
            device_passwords = any(devices.active(s, scope) for scope in devices.SCOPES)
        settings = auth.load_settings(s)
        effective = settings or auth.AuthSettings(level="none")
        pending = s.get(AuthCredential, totp) if totp else None
        if pending is not None and not (pending.kind == "totp" and pending.pending):
            pending = None
        pending_view = None
        if pending is not None:
            uri = auth.otpauth_uri(pending.data["secret"], "mail-analyzer")
            pending_view = {"id": pending.id, "name": pending.name, "secret": pending.data["secret"],
                            "qr": auth.qr_svg(uri), "uri": uri}
        current = getattr(request.state, "auth_session", None)
        sessions = auth.active_sessions(s, effective) if settings else []
        creds = list(s.scalars(select(AuthCredential).where(AuthCredential.pending.is_(False))
                               .order_by(AuthCredential.kind, AuthCredential.id)))
        return webapp.templates.TemplateResponse(request, "security.html", {
            "ui": webapp.effective_ui(s, request.app.state.config),
            "settings": effective, "configured": settings is not None, "mode": auth.mode(s),
            "levels": auth.LEVEL_LABELS, "factor_labels": FACTOR_LABELS,
            "has_password": any(c.kind == "password" for c in creds),
            "totps": [c for c in creds if c.kind == "totp"],
            "passkeys": [c for c in creds if c.kind == "passkey"],
            "recovery_left": auth.recovery_left(s), "pending_totp": pending_view,
            "sessions": sessions, "current_session": current,
            "session_marks": loginwatch.session_marks(s, tenancy.owner_default()), "ip_kind": loginwatch.ip_kind,
            "login_notice": (loginwatch.notice(s, tenancy.owner_default())
                             if loginlog.wants_failure_notice(s, tenancy.owner_default(), request.app.state.config)
                             else None),
            "saved": saved, "error": error, "device_passwords": device_passwords, "legacy_basic": bool(os.environ.get("MA_AUTH_PASSWORD")),
            "codes": None, "password_min": auth.PASSWORD_MIN, "login_reset": _users().login_reset_info(s),
            "ha": _haweb().page_context(s) if is_admin(request) else None,
            **_loginweb().page_context(s, request),
        })


@router.post("/settings/security/notice")
async def dismiss_login_notice(request: Request):
    """"OK" on the notice about fended-off sign-in attempts – or "don't report them any more"."""
    uid = getattr(request.state, "user_id", None) or tenancy.owner_default()
    form = await request.form()
    with session_scope(_factory(request)) as s:
        loginwatch.dismiss(s, uid)
        if form.get("off") == "1":
            with tenancy.as_user(uid):
                loginlog.save_prefs(s, False)
    back = safe_next(urlsplit(request.headers.get("referer") or "/").path or "/")
    resp = (JSONResponse({"ok": True}) if "application/json" in request.headers.get("accept", "")
            else RedirectResponse(back, status_code=303))
    resp.delete_cookie(loginwatch.NOTICE_COOKIE, path="/")
    return resp


def login_notice(request: Request) -> dict | None:
    """For every page while the notice cookie is set (template global)."""
    if not request.cookies.get(loginwatch.NOTICE_COOKIE) or getattr(request.state, "auth_mode", "") != "session":
        return None
    uid = getattr(request.state, "user_id", None)
    if not uid:
        return None
    with _factory(request)() as s:
        if not loginlog.wants_failure_notice(s, uid, request.app.state.config):
            return None
        value = loginwatch.notice(s, uid)
    if value and value.get("last_ip"):
        place = geoip.lookup(request.app.state.config.data_dir, value["last_ip"])
        value["country"] = place.country
    return value


def _notify():
    from .. import notify
    return notify


def _keysweb():
    from . import keysweb
    return keysweb


def _loginweb():
    from . import loginweb
    return loginweb


def _haweb():
    from . import haweb
    return haweb


def _users():
    from .. import users
    return users


def _guard(request: Request) -> Response | None:
    return require_unlock(request)


def _num(form, key, default):
    raw = str(form.get(key) or "").strip().replace(",", ".")
    return default if raw == "" else float(raw)


@router.post("/settings/security/level")
async def security_level(request: Request):
    gate = _guard(request) or require_admin(request)
    if gate is not None:
        return gate
    form = await request.form()
    try:
        new = auth.AuthSettings(
            level=str(form.get("level") or "none"),
            passkey_fallback=form.get("passkey_fallback") == "on",
            idle_hours=_num(form, "idle_hours", 12), max_days=_num(form, "max_days", 30),
            reauth_send=int(_num(form, "reauth_send", 120)),
            reauth_settings=int(_num(form, "reauth_settings", 0)),
            reauth_security=int(_num(form, "reauth_security", 15)),
            reauth_actions=int(_num(form, "reauth_actions", 0)))
    except (ValueError, TypeError) as exc:
        return _security_redirect(error=str(exc)[:300])
    token = None
    with session_scope(_factory(request)) as s:
        missing = auth.missing_factors(s, new)
        if missing:
            labels = ", ".join(FACTOR_LABELS[m] for m in missing)
            return _security_redirect(error=f"Zuerst einrichten: {labels}")
        if auth.multi_user(s):
            if new.level not in auth.MULTI_USER_LEVELS:
                return _security_redirect(error="Mit mehreren Benutzern gilt: Passwort und zweiter Faktor.")
            from .. import users as users_mod
            for u in users_mod.all_users(s):
                if u.id == request.state.user_id or u.disabled_at or not users_mod.has_login(s, u):
                    continue
                with tenancy.as_user(u.id):
                    lacking = auth.missing_factors(s, new)
                if lacking:
                    labels = ", ".join(FACTOR_LABELS[m] for m in lacking)
                    return _security_redirect(error=f"Zuerst einrichten: {labels} ({u.label})")
        before = auth.mode(s)
        auth.save_settings(s, new)
        if new.level != "none":
            row = s.get(AuthSession, getattr(request.state, "auth_session", "") or "")
            if before != "session" or row is None:
                # switching protection on: keep the current user logged in
                token = auth.login_directly(s, _webapp().client_ip(request), request.headers.get("user-agent", ""))
    if token:   # the user just set up protection here – stay in the security area
        with _sec_lock:
            _sec_grants[auth._hash_token(token)] = time.monotonic() + SEC_GRANT_SECONDS
    _webapp().auth_log.info("protection level set to %s", new.level)
    resp = _security_redirect(saved="1")
    if token:
        set_cookie(request, resp, token, new)
    return resp


@router.post("/settings/security/password")
async def security_password(request: Request):
    gate = _guard(request)
    if gate is not None:
        return gate
    form = await request.form()
    pw, pw2 = str(form.get("password") or ""), str(form.get("password2") or "")
    old = str(form.get("old_password") or "")
    if pw != pw2:
        return _security_redirect(error="Die Passwörter stimmen nicht überein.")
    try:
        with session_scope(_factory(request)) as s:
            # an unlocked security area alone (e.g. by a second factor) must not be
            # enough to take the account over: the current password is asked too
            if auth.has_password(s) and not await run_in_threadpool(auth.check_password, s, old):
                _webapp()._record_failure(_webapp().client_ip(request), time.monotonic())
                request.state.login_failed = True
                return _security_redirect(error="Bisheriges Passwort falsch.")
            await run_in_threadpool(auth.set_password, s, pw)
            await run_in_threadpool(_keysweb().on_password_changed, s, request,
                                    getattr(request.state, "user_id", None) or tenancy.owner_default(), old, pw)
            # every other login of this user ends (this one stays)
            ended = auth.revoke_all(s, except_id=_sid(request))
            _notify().account_event(s, getattr(request.state, "user_id", None) or tenancy.owner_default(), "password", _sid(request) or "")
    except ValueError as exc:
        return _security_redirect(error=str(exc))
    _webapp().auth_log.info("password changed, %s other session(s) ended", ended)
    return _security_redirect(saved="password")


@router.post("/settings/security/totp/start")
async def security_totp_start(request: Request):
    gate = _guard(request)
    if gate is not None:
        return gate
    form = await request.form()
    with session_scope(_factory(request)) as s:
        row = auth.start_totp(s, str(form.get("name") or ""))
        cred_id = row.id
    return RedirectResponse(f"/settings/security?totp={cred_id}#totp", status_code=303)


@router.post("/settings/security/totp/confirm")
async def security_totp_confirm(request: Request):
    gate = _guard(request)
    if gate is not None:
        return gate
    form = await request.form()
    cred_id = int(form.get("id") or 0)
    with session_scope(_factory(request)) as s:
        ok = auth.confirm_totp(s, cred_id, str(form.get("code") or ""))
        if ok:
            _notify().account_event(s, getattr(request.state, "user_id", None) or tenancy.owner_default(), "factor_added", _sid(request) or "")
    if not ok:
        return RedirectResponse(f"/settings/security?totp={cred_id}&" + urlencode(
            {"error": "Code ungültig – Uhrzeit des Geräts prüfen und erneut versuchen."}) + "#totp",
            status_code=303)
    return _security_redirect(saved="1")


def _can_remove(s, cred: AuthCredential) -> str | None:
    settings = auth.load_settings(s)
    if settings is None or settings.level == "none":
        return None
    if cred.kind not in settings.required_factors():
        return None
    others = s.scalar(select(AuthCredential.id).where(AuthCredential.kind == cred.kind,
                                                      AuthCredential.pending.is_(False),
                                                      AuthCredential.id != cred.id).limit(1))
    if others is None and auth.missing_factors(s, settings, auth.configured_factors(s) - {cred.kind}):
        return f"Die gewählte Schutzstufe braucht diesen {FACTOR_LABELS[cred.kind]} – zuerst Schutzstufe ändern."
    return None


@router.post("/settings/security/credentials/{cred_id}/delete")
def security_delete_credential(request: Request, cred_id: int):
    gate = _guard(request)
    if gate is not None:
        return gate
    with session_scope(_factory(request)) as s:
        cred = s.get(AuthCredential, cred_id)
        if cred is None or cred.kind not in ("totp", "passkey"):
            raise HTTPException(404, "not found")
        problem = _can_remove(s, cred)
        if problem:
            return _security_redirect(error=problem)
        if cred.kind == "passkey":
            _keysweb().on_passkey_removed(s, cred.owner_id, cred)
        s.delete(cred)
        _notify().account_event(s, getattr(request.state, "user_id", None) or tenancy.owner_default(), "factor_removed", _sid(request) or "")
    return _security_redirect(saved="1")


@router.post("/settings/security/credentials/{cred_id}/rename")
async def security_rename_credential(request: Request, cred_id: int):
    gate = _guard(request)
    if gate is not None:
        return gate
    form = await request.form()
    name = " ".join(str(form.get("name") or "").split())[:64]
    with session_scope(_factory(request)) as s:
        cred = s.get(AuthCredential, cred_id)
        if cred is None or cred.kind not in ("totp", "passkey"):
            raise HTTPException(404, "not found")
        if name:
            cred.name = name
    return _security_redirect(saved="1")


@router.post("/settings/security/passkey/options")
def security_passkey_options(request: Request):
    gate = _guard(request)
    if gate is not None:
        return gate
    origin, rp_id = origin_and_rp(request)
    with session_scope(_factory(request)) as s:
        options, challenge = auth.registration_options(s, rp_id, "mail-analyzer")
        options = _keysweb().with_prf_create(options)
        set_user_value(s, REG_CHALLENGE, {"challenge": auth._b64(challenge), "at": utcnow().isoformat()})
    return Response(options, media_type="application/json")


@router.post("/settings/security/passkey")
def security_passkey_register(request: Request, payload: dict = Body(...)):
    gate = _guard(request)
    if gate is not None:
        return gate
    origin, rp_id = origin_and_rp(request)
    with session_scope(_factory(request)) as s:
        value = user_value(s, REG_CHALLENGE)
        set_user_value(s, REG_CHALLENGE, None)
        if not value.get("challenge"):
            return JSONResponse({"error": "Vorgang abgelaufen – bitte erneut starten"}, status_code=400)
        from datetime import datetime
        if utcnow() - datetime.fromisoformat(value["at"]) > timedelta(minutes=5):
            return JSONResponse({"error": "Vorgang abgelaufen – bitte erneut starten"}, status_code=400)
        try:
            auth.register_passkey(s, payload.get("credential") or {}, auth._unb64(value["challenge"]),
                                  rp_id, origin, str(payload.get("name") or ""))
        except Exception:                 # noqa: BLE001 – the library's text stays in the log
            log.warning("passkey not registered", exc_info=True)
            return JSONResponse({"error": PASSKEY_FAILED}, status_code=400)
        _notify().account_event(s, getattr(request.state, "user_id", None) or tenancy.owner_default(), "factor_added", _sid(request) or "")
    return {"ok": True}


@router.post("/settings/security/recovery", response_class=HTMLResponse)
def security_recovery(request: Request):
    gate = _guard(request)
    if gate is not None:
        return gate
    with session_scope(_factory(request)) as s:
        codes = auth.new_recovery_codes(s)
    webapp = _webapp()
    with _factory(request)() as s:
        return webapp.templates.TemplateResponse(request, "recovery.html", {
            "ui": webapp.effective_ui(s, request.app.state.config), "codes": codes})


@router.post("/settings/security/sessions/{session_id}/revoke")
def security_revoke(request: Request, session_id: str):
    gate = _guard(request)
    if gate is not None:
        return gate
    with session_scope(_factory(request)) as s:
        row = s.get(AuthSession, session_id)
        if row is not None and row.id != getattr(request.state, "auth_session", None):
            row.revoked_at = utcnow()
            _notify().forget_sessions(s, [row.id])      # and the web push switched on in it
    return _security_redirect(saved="1")


@router.post("/settings/security/sessions/revoke-others")
def security_revoke_others(request: Request):
    gate = _guard(request)
    if gate is not None:
        return gate
    with session_scope(_factory(request)) as s:
        auth.revoke_all(s, except_id=getattr(request.state, "auth_session", None))
    return _security_redirect(saved="1")


def status_info(request: Request) -> dict:
    """For the status page: which protection is active."""
    with _factory(request)() as s:
        settings = auth.load_settings(s)
        m = auth.mode(s)
        return {"mode": m, "level": settings.level if settings else ("basic" if m == "basic" else "none"),
                "label": auth.LEVEL_LABELS.get(settings.level, "") if settings else ""}


