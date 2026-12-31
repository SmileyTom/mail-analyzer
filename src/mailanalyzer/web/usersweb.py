"""Admin area "Benutzer" and the invitation page for new users.

The admin creates a user and passes on the one-time link. Whoever opens it
(no login yet) sets a password and the second factor the protection level
asks for, gets recovery codes and is logged in.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Body, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from .. import auth, tenancy, users
from ..db import session_scope
from ..models import AppUser, AuthCredential, utcnow
from ..settings import set_user_value, user_value
from .authweb import FACTOR_LABELS, PASSKEY_FAILED, REG_CHALLENGE, origin_and_rp, require_admin, require_fresh, set_cookie

router = APIRouter()

log = logging.getLogger("mailanalyzer.auth")


def _webapp():
    from . import app as webapp
    return webapp


def _factory(request: Request):
    return request.app.state.factory


def _gate(request: Request) -> Response | None:
    return require_fresh(request, "security", "/settings/users") or require_admin(request)


def _back(**q) -> RedirectResponse:
    return RedirectResponse("/settings/users" + ("?" + urlencode(q) if q else ""), status_code=303)


def _invite_url(request: Request, token: str) -> str:
    origin, _ = origin_and_rp(request)
    return f"{origin}/welcome/{token}"


# ----------------------------------------------------------------- admin page
def _page(request: Request, invite: dict | None = None, saved: str = "", error: str = ""):
    webapp = _webapp()
    with tenancy.system(), _factory(request)() as s:
        rows = users.all_users(s)
        numbers = users.usage(s)
        logins = {u.id: users.has_login(s, u) for u in rows}
        why_not = users.can_add_users(s)
        from .. import notify
        channels = notify.channels_by_user(s, request.app.state.config.data_dir)
    with _factory(request)() as s:
        ui = webapp.effective_ui(s, request.app.state.config)
    return webapp.templates.TemplateResponse(request, "users.html", {
        "ui": ui, "rows": rows, "numbers": numbers, "logins": logins, "why_not": why_not,
        "one_person_db": getattr(request.app.state, "dialect", "") == "sqlite",
        "invite": invite, "saved": saved, "error": error, "now": utcnow(), "me_id": request.state.user_id,
        "channels": channels,
    })


@router.get("/settings/users", response_class=HTMLResponse)
def users_page(request: Request, saved: str = "", error: str = ""):
    gate = _gate(request)
    if gate is not None:
        return gate
    return _page(request, saved=saved, error=error)


@router.post("/settings/users", response_class=HTMLResponse)
async def users_create(request: Request):
    gate = _gate(request)
    if gate is not None:
        return gate
    form = await request.form()
    try:
        with session_scope(_factory(request)) as s:
            user, token = users.create_user(s, str(form.get("username") or ""),
                                            str(form.get("display_name") or ""),
                                            "admin" if form.get("role") == "admin" else "user",
                                            view="expert" if form.get("view") == "expert" else "simple")
            name = user.label
    except users.UserError as exc:
        return _back(error=str(exc))
    _webapp().auth_log.info("user %r created", name)
    return _page(request, invite={"name": name, "url": _invite_url(request, token), "days": users.INVITE_DAYS})


def _with_user(request: Request, user_id: int, fn):
    with tenancy.system(), session_scope(_factory(request)) as s:
        user = s.get(AppUser, user_id)
        if user is None:
            raise users.UserError("Benutzer nicht gefunden")
        return fn(s, user)


@router.post("/settings/users/{user_id:int}/invite", response_class=HTMLResponse)
def users_invite(request: Request, user_id: int):
    gate = _gate(request)
    if gate is not None:
        return gate
    try:
        name, token = _with_user(request, user_id, lambda s, u: (u.label, users.new_invite(s, u)))
    except users.UserError as exc:
        return _back(error=str(exc))
    return _page(request, invite={"name": name, "url": _invite_url(request, token), "days": users.INVITE_DAYS})


@router.post("/settings/users/{user_id:int}/reset", response_class=HTMLResponse)
def users_reset(request: Request, user_id: int):
    gate = _gate(request)
    if gate is not None:
        return gate
    try:
        me = _with_user(request, getattr(request.state, "user_id", None) or tenancy.ADMIN_ID,
                        lambda s, u: u.label)
        name, token = _with_user(request, user_id, lambda s, u: (u.label, users.reset_login(s, u, by=me)))
    except users.UserError as exc:
        return _back(error=str(exc))
    _webapp().auth_log.info("login of user %r reset", name)
    return _page(request, invite={"name": name, "url": _invite_url(request, token), "days": users.INVITE_DAYS,
                                  "reset": True})


@router.post("/settings/users/{user_id:int}/disable")
async def users_disable(request: Request, user_id: int):
    gate = _gate(request)
    if gate is not None:
        return gate
    form = await request.form()
    disable = form.get("disabled") != "0"
    try:
        _with_user(request, user_id, lambda s, u: users.set_disabled(s, u, disable))
    except users.UserError as exc:
        return _back(error=str(exc))
    return _back(saved="1")


@router.post("/settings/users/{user_id:int}/edit")
async def users_edit(request: Request, user_id: int):
    gate = _gate(request)
    if gate is not None:
        return gate
    form = await request.form()

    def edit(s, u: AppUser):
        u.display_name = str(form.get("display_name") or "").strip()[:128]
        role = "admin" if form.get("role") == "admin" else "user"
        if u.id == tenancy.ADMIN_ID and role != "admin":
            raise users.UserError("Der erste Admin bleibt Admin")
        if u.id == request.state.user_id and role != "admin":
            raise users.UserError("Die eigenen Admin-Rechte lassen sich nicht selbst entziehen")
        if u.role != role:
            u.role = role
            from ..appconfig import bump
            bump(s)     # the role decides which servers the user's mailboxes may reach: reload everywhere
    try:
        _with_user(request, user_id, edit)
    except users.UserError as exc:
        return _back(error=str(exc))
    _webapp().reload_config(request, force=True)
    return _back(saved="1")


@router.post("/settings/users/{user_id:int}/delete")
async def users_delete(request: Request, user_id: int):
    gate = _gate(request)
    if gate is not None:
        return gate
    form = await request.form()

    def delete(s, u: AppUser):
        if str(form.get("confirm") or "").strip().lower() != u.username:
            raise users.UserError("Zum Löschen den Benutzernamen eintippen")
        if u.id == request.state.user_id:
            raise users.UserError("Das eigene Konto lässt sich nicht löschen")
        name, uid = u.label, u.id
        pieces.extend(users.delete_user(s, u))
        from . import contactsio
        contactsio.forget_user(request.app.state.config.data_dir, uid)      # files waiting for an import preview
        return name
    pieces: list[str] = []
    try:
        name = await run_in_threadpool(_with_user, request, user_id, delete)
    except users.UserError as exc:
        return _back(error=str(exc))
    from .. import drop
    store = drop.store_for(request.app.state.config)
    for store_id in pieces:             # after the commit: their Shuttle files leave the disk now (SR8b G8-08)
        try:
            store.remove(store_id)
        except Exception:
            log.exception("removing Shuttle pieces of a deleted user failed")
    _webapp().auth_log.info("user %r deleted", name)
    response = _back(saved="deleted")
    response.background = purge_later(request)
    return response


def purge_later(request: Request) -> BackgroundTask:
    """Mail content nobody has any more goes after the answer: the user or mailbox is already
    gone by then, and tens of thousands of mails take longer than a page should."""
    factory, store = _factory(request), request.app.state.store

    def work() -> None:
        try:
            n = users.purge_orphans(factory, store)
            if n:
                log.info("%s messages nobody has any more removed", n)
        except Exception:       # the next removal of a user or mailbox takes the rest along
            log.exception("removing the mail content nobody has any more failed")
    return BackgroundTask(work)


# ---------------------------------------------------------- invitation page
def _invited(request: Request, token: str) -> AppUser | None:
    webapp = _webapp()
    # own counter: links opened by anybody (even another website) must not lock the login out
    key = "welcome:" + webapp.client_ip(request)
    if webapp._blocked(key, time.monotonic()):
        return None
    with _factory(request)() as s:
        user = users.invited_user(s, token)
        if user is None:
            webapp._record_failure(key, time.monotonic())
            return None
        s.expunge(user)
        return user


# The link sets up a login – in the browser that chose the password. Without this, whoever
# got hold of the link later (chat, mail, a proxy log) could add their own factor or use the
# last step to sign in as the new user until the link expires (F8-03).
WELCOME_COOKIE = "ma_welcome"
WELCOME_FLOW = "welcome_flow"          # user setting: hash of token + this browser's secret
WELCOME_ELSEWHERE = ("Die Einrichtung geht nur in dem Browser weiter, in dem das Passwort festgelegt wurde. "
                     "Ist sie dort fertig, melde dich einfach an – sonst kann der Admin die Anmeldung "
                     "zurücksetzen.")


def _flow_hash(token: str, secret: str) -> str:
    return hashlib.sha256(f"{token}\0{secret}".encode()).hexdigest()


def _in_flow(request: Request, token: str, user: AppUser) -> bool:
    secret = request.cookies.get(WELCOME_COOKIE) or ""
    if not secret or len(secret) > 100:
        return False
    with tenancy.as_user(user.id), _factory(request)() as s:
        want = str((user_value(s, WELCOME_FLOW) or {}).get("hash") or "")
    return bool(want) and hmac.compare_digest(want, _flow_hash(token, secret))


def _flow_gate(request: Request, token: str) -> tuple[AppUser | None, Response | None]:
    """The invited user, if the link is valid and this browser started the set-up."""
    user = _invited(request, token)
    if user is None:
        return None, _expired(request)
    if not _in_flow(request, token, user):
        return None, _to_welcome(token, error=WELCOME_ELSEWHERE)
    return user, None


def _missing(s, settings: auth.AuthSettings | None) -> list[str]:
    if settings is None:
        return ["password"]
    return auth.missing_factors(s, settings)


def _welcome_page(request: Request, token: str, user: AppUser, error: str = "", totp: int = 0):
    webapp = _webapp()
    with tenancy.as_user(user.id), _factory(request)() as s:
        settings = auth.load_settings(s)
        missing = _missing(s, settings)
        have = auth.configured_factors(s)
        pending = s.get(AuthCredential, totp) if totp else None
        pending_view = None
        if pending is not None and pending.kind == "totp" and pending.pending:
            uri = auth.otpauth_uri(pending.data["secret"], f"mail-analyzer ({user.username})")
            pending_view = {"id": pending.id, "secret": pending.data["secret"], "qr": auth.qr_svg(uri), "uri": uri}
        ui = webapp.effective_ui(s, request.app.state.config)
        # a new user has no language of their own yet: the browser's, as on the page for an
        # invalid link (SR5 E5-16)
        from ..settings import KEY as UI_KEY, user_value
        if "language" not in user_value(s, UI_KEY):
            ui = ui.model_copy(update={"language": webapp.browser_language(request)})
        reset = users.login_reset_info(s)
    if "password" not in have:
        step = "password"
    elif not _in_flow(request, token, user):
        step, error = "elsewhere", error or WELCOME_ELSEWHERE
    elif missing:
        step = "factor"
    else:
        step = "done"
    return webapp.templates.TemplateResponse(request, "welcome.html", {
        "ui": ui, "token": token, "user": user, "step": step, "missing": missing, "error": error,
        "pending_totp": pending_view, "password_min": auth.PASSWORD_MIN, "factor_labels": FACTOR_LABELS,
        "either": settings is not None and settings.level in auth.EITHER_LEVELS,
        "login_user": user.username, "login_reset": reset,
    })


def _expired(request: Request):
    webapp = _webapp()
    from ..config import UIConfig
    ui = UIConfig(language=webapp.browser_language(request))       # nobody signed in (SR4 E4-12)
    return webapp.templates.TemplateResponse(request, "welcome.html", {"ui": ui, "step": "expired",
                                                                       "token": "", "user": None}, status_code=404)


@router.get("/welcome/{token}", response_class=HTMLResponse)
def welcome(request: Request, token: str, error: str = "", totp: int = 0):
    user = _invited(request, token)
    if user is None:
        return _expired(request)
    return _welcome_page(request, token, user, error, totp)


def _to_welcome(token: str, **q) -> RedirectResponse:
    return RedirectResponse(f"/welcome/{token}" + ("?" + urlencode(q) if q else ""), status_code=303)


@router.post("/welcome/{token}/password")
async def welcome_password(request: Request, token: str):
    user = await run_in_threadpool(_invited, request, token)
    if user is None:
        return _expired(request)
    form = await request.form()
    pw, pw2 = str(form.get("password") or ""), str(form.get("password2") or "")
    if pw != pw2:
        return _to_welcome(token, error="Die Passwörter stimmen nicht überein.")

    secret = secrets.token_urlsafe(24)

    def save():
        with tenancy.as_user(user.id), session_scope(_factory(request)) as s:
            if auth.has_password(s):    # the link sets up a login, it never replaces one
                raise ValueError("Für diesen Benutzer ist schon ein Passwort festgelegt.")
            auth.set_password(s, pw)
            set_user_value(s, WELCOME_FLOW, {"hash": _flow_hash(token, secret)})
    try:
        await run_in_threadpool(save)
    except ValueError as exc:
        return _to_welcome(token, error=str(exc))
    resp = _to_welcome(token)
    resp.set_cookie(WELCOME_COOKIE, secret, max_age=users.INVITE_DAYS * 86400, path="/welcome/", httponly=True,
                    samesite="strict", secure=request.url.scheme == "https")
    return resp


@router.post("/welcome/{token}/totp/start")
def welcome_totp_start(request: Request, token: str):
    user, gate = _flow_gate(request, token)
    if gate is not None:
        return gate
    with tenancy.as_user(user.id), session_scope(_factory(request)) as s:
        cred_id = auth.start_totp(s, "Authenticator").id
    return _to_welcome(token, totp=cred_id)


@router.post("/welcome/{token}/totp/confirm")
async def welcome_totp_confirm(request: Request, token: str):
    user, gate = await run_in_threadpool(_flow_gate, request, token)
    if gate is not None:
        return gate
    form = await request.form()
    cred_id = int(form.get("id") or 0)
    with tenancy.as_user(user.id), session_scope(_factory(request)) as s:
        ok = auth.confirm_totp(s, cred_id, str(form.get("code") or ""))
    if not ok:
        return _to_welcome(token, totp=cred_id, error="Code ungültig – Uhrzeit des Geräts prüfen und erneut versuchen.")
    return _to_welcome(token)


@router.post("/welcome/{token}/passkey/options")
def welcome_passkey_options(request: Request, token: str):
    user = _invited(request, token)
    if user is None:
        return JSONResponse({"error": "Einladung ungültig oder abgelaufen"}, status_code=404)
    if not _in_flow(request, token, user):
        return JSONResponse({"error": WELCOME_ELSEWHERE}, status_code=403)
    origin, rp_id = origin_and_rp(request)
    with tenancy.as_user(user.id), session_scope(_factory(request)) as s:
        options, challenge = auth.registration_options(s, rp_id, user.username)
        set_user_value(s, REG_CHALLENGE, {"challenge": auth._b64(challenge), "at": utcnow().isoformat()})
    return Response(options, media_type="application/json")


@router.post("/welcome/{token}/passkey")
def welcome_passkey(request: Request, token: str, payload: dict = Body(...)):
    user = _invited(request, token)
    if user is None:
        return JSONResponse({"error": "Einladung ungültig oder abgelaufen"}, status_code=404)
    if not _in_flow(request, token, user):
        return JSONResponse({"error": WELCOME_ELSEWHERE}, status_code=403)
    origin, rp_id = origin_and_rp(request)
    with tenancy.as_user(user.id), session_scope(_factory(request)) as s:
        value = user_value(s, REG_CHALLENGE)
        set_user_value(s, REG_CHALLENGE, None)
        if not value.get("challenge") or utcnow() - datetime.fromisoformat(value["at"]) > timedelta(minutes=5):
            return JSONResponse({"error": "Vorgang abgelaufen – bitte erneut starten"}, status_code=400)
        try:
            auth.register_passkey(s, payload.get("credential") or {}, auth._unb64(value["challenge"]), rp_id, origin,
                                  str(payload.get("name") or "Passkey"))
        except Exception:                 # noqa: BLE001 – the library's text stays in the log
            log.warning("passkey not registered", exc_info=True)
            return JSONResponse({"error": PASSKEY_FAILED}, status_code=400)
    return JSONResponse({"ok": True})


@router.post("/welcome/{token}/done", response_class=HTMLResponse)
def welcome_done(request: Request, token: str):
    """All factors there: recovery codes, log in, the link is used up."""
    webapp = _webapp()
    user, gate = _flow_gate(request, token)
    if gate is not None:
        return gate
    with tenancy.as_user(user.id), session_scope(_factory(request)) as s:
        settings = auth.load_settings(s)
        if _missing(s, settings) or "password" not in auth.configured_factors(s):
            return _to_welcome(token, error="Es fehlt noch ein Anmeldefaktor.")
        codes = auth.new_recovery_codes(s)
        row = s.get(AppUser, user.id)
        users.finish_invite(s, row)
        set_user_value(s, WELCOME_FLOW, None)
        row.last_login_at = utcnow()
        session_token = auth.login_directly(s, webapp.client_ip(request), request.headers.get("user-agent", ""),
                                            owner_id=user.id)
        ui = webapp.effective_ui(s, request.app.state.config)
    webapp.auth_log.info("user %r finished the invitation", user.username)
    resp = webapp.templates.TemplateResponse(request, "recovery.html", {
        "ui": ui, "codes": codes, "next_url": "/settings?tab=accounts",
        "next_label": "Weiter: eigenes Postfach einrichten"})
    set_cookie(request, resp, session_token, settings)
    resp.delete_cookie(WELCOME_COOKIE, path="/welcome/")
    return resp
