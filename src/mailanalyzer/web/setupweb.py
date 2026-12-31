"""Setup wizard (/setup): guides through the first configuration.

Shown on the first start of a fresh install (no accounts, no login, no mails,
no config.yaml). Existing installs are marked as set up automatically.
``MA_SETUP=off`` disables the automatic start (installs managed by file).

First-run takeover protection: as long as the setup is not finished, requests
that do not come via ``localhost`` need the setup token from the log
(``/setup?token=…``). This also blocks DNS-rebinding attacks on a fresh
instance (their Host header is a foreign domain).
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import os
import secrets
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select

from .. import appconfig, auth, secretbox
from ..config import AppConfig
from ..db import session_scope
from ..models import Message, Setting, utcnow
from ..settings import effective_ui, save_ui, save_upload_retention, upload_retention
from . import authweb, proxy

log = logging.getLogger("mailanalyzer.setup")
router = APIRouter()

KEY = "setup"
TOKEN_COOKIE = "ma_setup"
PROFILES = {
    "upload": ("Nur analysieren", "Einzelne Mails hochladen und prüfen – ganz ohne Postfach."),
    "read": ("Postfächer lesen", "Wie oben, dazu eigene Postfächer nur lesend verbinden – andere Mailprogramme und das Handy bleiben unberührt."),
    "client": ("Mailprogramm", "Postfächer lesen, aufräumen (Archiv, Spam, Papierkorb) und Mails schreiben."),
}
STEPS = {  # profile → steps
    "upload": ["welcome", "profile", "protection", "display", "done"],
    "read": ["welcome", "profile", "protection", "accounts", "backup", "display", "done"],
    "client": ["welcome", "profile", "protection", "accounts", "backup", "display", "done"],
}
STEP_LABELS = {"welcome": "Willkommen", "profile": "Nutzung", "protection": "Schutz",
               "accounts": "Postfächer", "backup": "Backup", "display": "Darstellung", "done": "Fertig",
               "restore": "Wiederherstellen"}      # not one of the steps: a way of its own from "welcome"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}
ROUTE_FILE = "/proc/net/route"
PW_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no l/1/O/0


# -------------------------------------------------------------------- state
def _state(s) -> dict:
    row = s.get(Setting, KEY)
    return dict(row.value) if row and isinstance(row.value, dict) else {}


def _save(s, **values) -> dict:
    row = s.get(Setting, KEY) or Setting(key=KEY)
    row.value = {**(dict(row.value) if isinstance(row.value, dict) else {}), **values}
    row.updated_at = utcnow()
    s.add(row)
    return row.value


def disabled() -> bool:
    return os.environ.get("MA_SETUP", "").lower() in ("off", "0", "false", "no")


def existing_install(s, config: AppConfig) -> bool:
    cfg_file = Path(os.environ.get("MA_CONFIG", "/config/config.yaml"))
    return bool(config.accounts or auth.load_settings(s) is not None or os.environ.get("MA_AUTH_PASSWORD")
                or s.scalar(select(Message.id).limit(1)) or cfg_file.is_file())


def init(app) -> None:
    """At startup: decide whether the wizard is pending; print the token."""
    app.state.setup_pending = False
    if disabled():
        return
    with session_scope(app.state.factory) as s:
        st = _state(s)
        if st.get("done") or existing_install(s, app.state.config):
            # a second factor started but not finished is dropped at every start: it must
            # not unlock anything later (restart before "Done", installs from 1.4) (SR5 A5-03)
            if st.get("second") or st.get("totp_pending"):
                _drop_pending_totp(s)
                _save(s, second=None, totp_pending=None)
            if not st.get("done"):
                _save(s, done=True, auto=True)
            announce = True
        else:
            announce = False
        if announce:
            from . import restoreweb
            if restoreweb.empty_install(app):       # put up anew with the old files: say where a backup goes in
                log.warning("Leere Installation – ein Vollbackup lässt sich auf diesem Rechner unter "
                            "http://localhost:8080/setup?step=restore zurückspielen.")
            return
        token = os.environ.get("MA_SETUP_TOKEN") or secrets.token_urlsafe(18)
        _save(s, token_hash=_hash(token))
    app.state.setup_pending = True
    log.warning("Erstes Starten – Einrichtung unter http://localhost:8080/setup . Aufruf nicht über "
                "localhost (z. B. andere Adresse oder anderer Rechner): /setup?token=%s", token)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _host(request: Request) -> str:
    """The Host header's name without port (IPv6 with brackets)."""
    host = request.headers.get("host", "").strip().lower()
    if host.startswith("["):
        return host.split("]")[0] + "]"
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


ALLOWED_HOSTS_ENV = "MA_ALLOWED_HOSTS"


def allowed_host(request: Request) -> bool:
    """Names the app answers to while it has no login (setup pending or level
    "none"): localhost names and those in MA_ALLOWED_HOSTS. A web page from
    elsewhere could otherwise reach it via DNS rebinding – its own name
    pointed to this machine – and read or change everything."""
    host = _host(request).rstrip(".")
    if host in LOCAL_HOSTS or host.endswith(".localhost"):
        return True
    extra = {h.strip().lower().rstrip(".") for h in os.environ.get(ALLOWED_HOSTS_ENV, "").split(",") if h.strip()}
    return host in extra or (host.strip("[]") in {h.strip("[]") for h in extra})


def host_refused() -> Response:
    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><title>mail-analyzer</title>"
        "<body style='font-family:system-ui;max-width:560px;margin:60px auto;line-height:1.5'>"
        "<h1>Unknown address</h1><p>Without a login this installation only answers to "
        "<code>localhost</code>. To open it under another name or IP address, add that name to "
        f"<code>{ALLOWED_HOSTS_ENV}</code> (comma-separated) – or set up a login first.</p></body>",
        status_code=400)


@lru_cache(maxsize=1)
def _gateways() -> frozenset[str]:
    """Default gateways of this machine (in a Docker container: the host side of
    the network, where the browser on the host arrives from)."""
    out = set()
    try:
        with open(ROUTE_FILE) as fh:
            for line in fh.readlines()[1:]:
                f = line.split()
                if len(f) > 2 and f[1] == "00000000" and f[2] != "00000000":
                    out.add(str(ipaddress.IPv4Address(int(f[2], 16).to_bytes(4, "little"))))
    except (OSError, ValueError):
        pass
    return frozenset(out)


def is_local(request: Request) -> bool:
    """Opened on the machine it runs on: a localhost name (not a foreign name
    via DNS rebinding), a loopback peer or – with Docker – the network's
    gateway, and no reverse proxy in between. The Host header alone can be set
    by anybody, a proxy without ProxyPreserveHost sends "localhost" for every
    internet client, and other machines of a private network are not local
    (SR4 D4-10)."""
    host = _host(request)
    if not (host in LOCAL_HOSTS or host.endswith(".localhost")):
        return False
    if proxy.via_proxy(request.scope):
        return False
    peer = (request.client.host if request.client else "").split("%")[0]
    try:
        ip = ipaddress.ip_address(peer)
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback or str(ip) in _gateways()


def guard(request: Request) -> Response | None:
    """Middleware helper while the setup is pending: non-local requests need
    the token (query once, then the cookie)."""
    path = request.url.path
    if path == "/healthz" or path.startswith("/static/") or is_local(request):
        return None
    given = request.query_params.get("token") or request.cookies.get(TOKEN_COOKIE) or ""
    with request.app.state.factory() as s:
        expected = _state(s).get("token_hash")
    if expected and given and secrets.compare_digest(_hash(given), expected):
        if request.query_params.get("token"):
            resp = RedirectResponse(path, status_code=303)
            resp.set_cookie(TOKEN_COOKIE, given, httponly=True, samesite="lax", path="/",
                            secure=request.url.scheme == "https")
            return resp
        return None
    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><title>mail-analyzer</title>"
        "<body style='font-family:system-ui;max-width:560px;margin:60px auto;line-height:1.5'>"
        "<h1>Einrichtung geschützt</h1><p>Diese neue Installation ist noch nicht eingerichtet. "
        "Öffne sie auf dem Rechner, auf dem sie läuft, unter <code>http://localhost:8080</code> – "
        "oder hänge das Einrichtungs-Token aus dem Container-Log an: <code>/setup?token=…</code></p>"
        "<p lang=en><i>This new installation is not set up yet. Open it via localhost on the "
        "computer it runs on, or use the setup token from the container log.</i></p></body>",
        status_code=403)


# ----------------------------------------------------------------- helpers
def _webapp():
    from . import app as webapp
    return webapp


def wizard_language(request: Request) -> str:
    """The language of pages of the wizard that have no template context: what was chosen
    on its first page, else the browser's."""
    try:
        with request.app.state.factory() as s:
            if _state(s).get("language_chosen"):
                return effective_ui(s, request.app.state.config).language or "de"
    except Exception:
        log.debug("reading the language of the wizard failed", exc_info=True)
    return _webapp().browser_language(request)


def _ctx(request: Request, s, st: dict, step: str, **extra) -> dict:
    config: AppConfig = request.app.state.config
    steps = STEPS.get(st.get("profile") or "read")
    ui = effective_ui(s, config)
    if not st.get("language_chosen") and step in ("welcome", "restore"):
        # nobody chose a language yet: the browser's, as on the sign-in page
        ui = ui.model_copy(update={"language": _webapp().browser_language(request)})
    return {"ui": ui, "step": step, "st": st, "steps": steps,
            "step_labels": STEP_LABELS, "profiles": PROFILES, "config": config, **extra}


def _next(st: dict, step: str) -> str:
    steps = STEPS.get(st.get("profile") or "read")
    i = steps.index(step) if step in steps else 0
    return steps[min(i + 1, len(steps) - 1)]


def _go(step: str, error: str = "") -> RedirectResponse:
    q = {"step": step, **({"error": error} if error else {})}
    return RedirectResponse("/setup?" + urlencode(q), status_code=303)


def _require_open(request: Request) -> Response | None:
    """Re-running the wizard on a set-up install needs a fresh login like the settings."""
    if getattr(request.app.state, "setup_pending", False):
        return None
    return authweb.require_fresh(request, "settings", "/setup") or authweb.require_admin(request)


# ------------------------------------------------------------------- routes
@router.get("/setup", response_class=HTMLResponse)
def setup_page(request: Request, step: str = "", error: str = "", choose: int = 0):
    gate = _require_open(request)
    if gate is not None:
        return gate
    webapp = _webapp()
    with session_scope(request.app.state.factory) as s:
        st = _state(s)
        steps = STEPS.get(st.get("profile") or "read")
        step = step if step in steps or step in STEP_LABELS else st.get("step") or "welcome"
        extra: dict = {"error": error, "choose": bool(choose)}
        # a full backup is read in only into a new installation: while the first setup is open
        from . import restoreweb
        first = restoreweb.open_for(request)        # … or the installation is still empty (SR8b J8-01)
        extra["restore_offered"] = first
        if step == "restore":
            if not first:
                return _go("welcome")
            from . import restoreweb
            extra["restore"] = restoreweb.view(request)
        elif step == "protection":
            settings = auth.load_settings(s)
            extra["auth_level"] = settings.level if settings else None
            extra["has_password"] = "password" in auth.configured_factors(s)
            extra["local"] = is_local(request)
            totp_id = st.get("totp_pending")
            if totp_id:
                from ..models import AuthCredential
                cred = s.get(AuthCredential, totp_id)
                if cred is not None and cred.pending:
                    uri = auth.otpauth_uri(cred.data["secret"], "mail-analyzer")
                    extra["totp"] = {"id": cred.id, "qr": auth.qr_svg(uri), "uri": uri, "secret": cred.data["secret"]}
            extra["password_min"] = auth.PASSWORD_MIN
            extra["second"] = st.get("second") or ("totp" if extra.get("totp") else None)
            extra["passkey_count"] = len(auth.passkeys(s))
            extra["locked"] = not getattr(request.app.state, "setup_pending", False) \
                and bool(settings and settings.level != "none")
            # the page reloads after registering a passkey: keep the unlock – but never from the
            # stored state alone; re-running the wizard needs a fresh sign-in for that (SR4 A4-01)
            # – and only while the first setup runs (SR5 A5-03)
            if st.get("second") == "passkey" and getattr(request.app.state, "setup_pending", False):
                authweb.grant_unlock(getattr(request.state, "auth_session", None))
        elif step == "accounts":
            from .accountsweb import list_accounts
            extra["account_rows"] = list_accounts(request)
        elif step == "backup":
            extra["backup"] = request.app.state.config.backup
            pending = st.get("backup_pw")
            if pending:
                try:
                    extra["backup_pw"] = secretbox.decrypt(appconfig.key_for(request.app.state.live.file_cfg),
                                                           pending, "setup-backup")
                except secretbox.SecretError:
                    extra["backup_pw"] = None
        elif step == "display":
            extra["retention"] = upload_retention(s, request.app.state.config)
            ui_now = effective_ui(s, request.app.state.config)
            # first time: simple view preselected for the mail client profile (laypeople)
            extra["view_default"] = ui_now.view if st.get("view_chosen") else (
                "simple" if st.get("profile") == "client" else "expert")
        elif step == "done":
            settings = auth.load_settings(s)
            extra["auth_level"] = settings.level if settings else "none"
            extra["level_label"] = auth.LEVEL_LABELS.get(extra["auth_level"], extra["auth_level"])
        if step != "restore":           # where the wizard goes on next time; this is no step of it
            _save(s, step=step)
        ctx = _ctx(request, s, st, step, **extra)
    return webapp.templates.TemplateResponse(request, "setup.html", ctx)


@router.post("/setup")
async def setup_post(request: Request):
    gate = _require_open(request)
    if gate is not None:
        return gate
    form = await request.form()
    step = str(form.get("step") or "")
    webapp = _webapp()
    config: AppConfig = request.app.state.config
    file_cfg = request.app.state.live.file_cfg
    resp: Response | None = None
    with session_scope(request.app.state.factory) as s:
        st = _state(s)
        if step == "welcome":
            lang = "en" if form.get("language") == "en" else "de"
            save_ui(s, config, {**effective_ui(s, config).model_dump(), "language": lang})
            _save(s, language_chosen=True)
        elif step == "profile":
            profile = str(form.get("profile") or "")
            if profile not in PROFILES:
                return _go("profile")
            st = _save(s, profile=profile)
            appconfig.save_sections(s, file_cfg, {"upload": {"enabled": True},
                                                  "compose": {"enabled": profile == "client"}})
        elif step == "protection":
            if not getattr(request.app.state, "setup_pending", False):
                gate = authweb.require_fresh(request, "security", "/setup?step=protection")
                if gate is not None:
                    return gate
            resp = _protection(request, s, st, form)
            if resp is not None:
                return resp
        elif step == "backup":
            resp = _backup(request, s, st, form, file_cfg)
            if resp is not None:
                return resp
        elif step == "display":
            ui = effective_ui(s, config).model_dump()
            ui.update(block_remote_content=form.get("block_remote_content") == "on",
                      layout="preview_below" if form.get("layout") == "preview_below" else "three_column",
                      view="simple" if form.get("view") == "simple" else "expert")
            save_ui(s, config, ui)
            _save(s, view_chosen=True)
            if form.get("retention_days") is not None:
                try:
                    save_upload_retention(s, form.get("retention_days"))
                except ValueError as exc:
                    return _go("display", str(exc))
        elif step == "done":
            if not st.get("profile"):
                return _go("profile")
            if auth.load_settings(s) is None:      # the protection step is not optional
                return _go("protection", "Bitte zuerst den Schutz der App festlegen.")
            if st.get("second"):                   # a second factor was chosen but not finished (SR4 A4-02)
                return _go("protection", "Der zweite Faktor ist noch nicht fertig eingerichtet – "
                                         "abschließen oder eine andere Schutzstufe wählen.")
            _drop_pending_totp(s)
            _save(s, done=True, step="done", backup_pw=None, token_hash=None, second=None, totp_pending=None)
            request.app.state.setup_pending = False
            target = "/mail?view=uploads" if st.get("profile") == "upload" else "/status"
            resp = RedirectResponse(target, status_code=303)
            resp.delete_cookie(TOKEN_COOKIE, path="/")
            return resp
        nxt = _next(st, step)
    webapp.reload_config(request, force=True)
    return _go(nxt)


def _drop_pending_totp(s) -> None:
    from sqlalchemy import delete as _delete
    from ..models import AuthCredential
    s.execute(_delete(AuthCredential).where(AuthCredential.kind == "totp", AuthCredential.pending.is_(True)))


def _finish_second_factor(request: Request, s, st: dict) -> Response:
    """Second factor set up: level "password + passkey or one-time code", recovery codes."""
    settings = auth.load_settings(s) or auth.AuthSettings(level="password")
    settings.level = "password_passkey_or_totp"
    auth.save_settings(s, settings)
    codes = auth.new_recovery_codes(s)
    _save(s, totp_pending=None, second=None)
    ctx = _ctx(request, s, st, "protection", recovery_codes=codes, error="", local=is_local(request))
    return _webapp().templates.TemplateResponse(request, "setup.html", ctx)


def _protection(request: Request, s, st: dict, form) -> Response | None:
    choice = str(form.get("choice") or "")
    action = str(form.get("action") or "")
    ip, ua = _webapp().client_ip(request), request.headers.get("user-agent", "")
    if action == "keep":
        return None
    current = auth.load_settings(s)
    rerun = not getattr(request.app.state, "setup_pending", False)
    second_in_progress = not rerun and st.get("second") and action in (
        "totp_confirm", "passkey_done", "switch_totp", "switch_passkey", "change")
    if rerun and current is not None and current.level != "none" and not second_in_progress:
        # an existing login is changed under Settings → Security (old password, all users in mind)
        return _go("protection", "Die bestehende Anmeldung wird unter Einstellungen → Sicherheit geändert.")
    if action == "change":   # back to the choice of protection (e.g. passkey instead of TOTP)
        _drop_pending_totp(s)
        _save(s, totp_pending=None, second=None)
        return RedirectResponse("/setup?step=protection&choose=1", status_code=303)
    if action == "switch_totp":
        cred = auth.start_totp(s, "Authenticator")
        _save(s, totp_pending=cred.id, second="totp")
        return _go("protection")
    if action == "switch_passkey":
        _drop_pending_totp(s)
        _save(s, totp_pending=None, second="passkey")
        authweb.grant_unlock(getattr(request.state, "auth_session", None))
        return _go("protection")
    if action == "passkey_done":
        if not auth.passkeys(s):
            return _go("protection", "Noch kein Passkey eingerichtet.")
        return _finish_second_factor(request, s, st)
    if action == "totp_confirm":
        cred_id = int(st.get("totp_pending") or 0)
        if not auth.confirm_totp(s, cred_id, str(form.get("code") or "")):
            return _go("protection", "Code ungültig – Uhrzeit des Handys prüfen und erneut versuchen.")
        return _finish_second_factor(request, s, st)
    if choice == "none":
        if auth.multi_user(s):
            return _go("protection", "Mit mehreren Benutzern braucht die App Passwort und zweiten Faktor.")
        if st.get("profile") != "upload" or not is_local(request):
            return _go("protection", "Ohne Schutz geht es nur bei „Nur analysieren“ und Aufruf über localhost.")
        _drop_pending_totp(s)
        auth.save_settings(s, auth.AuthSettings(level="none"))
        _save(s, totp_pending=None, second=None)
        return None
    if choice not in ("password", "2fa", "passkey"):
        return _go("protection")
    pw, pw2 = str(form.get("password") or ""), str(form.get("password2") or "")
    keep_password = not pw and not pw2 and "password" in auth.configured_factors(s)
    if not keep_password:
        if pw != pw2:
            return _go("protection", "Die Passwörter stimmen nicht überein.")
        try:
            auth.set_password(s, pw)
        except ValueError as exc:
            return _go("protection", str(exc))
    settings = auth.load_settings(s) or auth.AuthSettings(level="password")
    settings.level = "password"
    auth.save_settings(s, settings)
    session_id = getattr(request.state, "auth_session", None)
    token = None
    if session_id is None:                       # not logged in yet: stay logged in
        token = auth.login_directly(s, ip, ua)
        session_id = auth._hash_token(token)
    _drop_pending_totp(s)
    if choice == "2fa":
        cred = auth.start_totp(s, "Authenticator")
        _save(s, totp_pending=cred.id, second="totp")
        resp: Response = _go("protection")
    elif choice == "passkey":
        _save(s, totp_pending=None, second="passkey")
        authweb.grant_unlock(session_id)          # the passkey is registered via the security endpoints
        resp = _go("protection")
    else:
        _save(s, totp_pending=None, second=None)
        resp = _go(_next(st, "protection"))
    if token:
        authweb.set_cookie(request, resp, token, settings)
    return resp


def _backup(request: Request, s, st: dict, form, file_cfg) -> Response | None:
    action = str(form.get("action") or "")
    key = appconfig.key_for(file_cfg)
    if action == "skip":
        appconfig.save_sections(s, file_cfg, {"backup": {"enabled": False}})
        _save(s, backup_pw=None)
        return None
    if action == "generate":
        pw = "-".join("".join(secrets.choice(PW_ALPHABET) for _ in range(5)) for _ in range(5))
        _save(s, backup_pw=secretbox.encrypt(key, pw, "setup-backup"))
        return _go("backup")
    if action == "confirm":
        try:
            pw = secretbox.decrypt(key, st.get("backup_pw") or "", "setup-backup")
        except secretbox.SecretError:
            return _go("backup")
        if str(form.get("last4") or "").strip() != pw[-4:] or form.get("stored") != "on":
            return _go("backup", "Bitte bestätigen und die letzten 4 Zeichen des Passworts eintippen.")
        appconfig.save_sections(s, file_cfg, {"backup": {
            "enabled": True, "run_at": str(form.get("run_at") or "03:00"),
            "target_dir": str(form.get("target_dir") or "/backup")}})
        appconfig.save_backup_password(s, key, pw)
        _save(s, backup_pw=None)
        return None
    return _go("backup")


@router.post("/setup/restart")
async def setup_restart(request: Request):
    gate = authweb.require_fresh(request, "settings", "/settings") or authweb.require_admin(request)
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        _save(s, step="welcome")
    return _go("welcome")
