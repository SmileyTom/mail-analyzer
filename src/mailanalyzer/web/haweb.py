"""Web side of the login through Home Assistant (see halogin.py): the
endpoint the browser is sent to, and the admin settings (Settings → Security).
"""

from __future__ import annotations

import time
from urllib.parse import urlencode

from fastapi import Request
from fastapi.responses import RedirectResponse, Response
from fastapi.routing import APIRouter

from .. import auth, halogin, loginlog, loginrisk, loginwatch
from ..db import session_scope
from .. import users
from ..models import utcnow
from . import authweb

router = APIRouter()


def _webapp():
    from . import app as webapp
    return webapp


def _refuse(request: Request, reason: str, uid: int = 0, rating=None) -> Response:
    """Every refusal looks the same – also one for a suspicious place (``rating``)."""
    webapp = _webapp()
    ip = webapp.client_ip(request)
    webapp._record_failure(ip, time.monotonic())
    request.state.login_failed = True          # the middleware waits, as after a wrong password
    webapp.auth_log.warning("home assistant login refused (%s) from %s", reason, ip)
    agent, data_dir = request.headers.get("user-agent", ""), request.app.state.config.data_dir
    if rating is not None and uid:
        loginrisk.refused(request.app.state.factory, data_dir, uid, "denied", auth.HA_FACTOR, ip, agent, rating,
                          via="ha")
    else:
        loginlog.safely(request.app.state.factory, data_dir, owner_id=None, outcome="failed",
                        factor=auth.HA_FACTOR, ip=ip, user_agent=agent, via="ha")
    return RedirectResponse("/login?" + urlencode({"error": "ha"}), status_code=303)


@router.get("/login/ha")
def login_ha(request: Request, token: str = "", next: str = ""):
    """One-time token from the Home Assistant app → a session (or the next own factor)."""
    webapp = _webapp()
    factory = request.app.state.factory
    ip = webapp.client_ip(request)
    if webapp._blocked(ip, time.monotonic(), webapp.LOGIN_MAX_PER_IP):
        return RedirectResponse("/login?" + urlencode({"error": "failed"}), status_code=303)
    with factory() as s:
        if auth.mode(s) != "session":
            return Response("Not found", status_code=404)
        settings = halogin.active(s)
    if settings is None:
        return Response("Not found", status_code=404)
    try:
        claims = halogin.verify_token(token, settings)
    except halogin.HaTokenError as exc:
        return _refuse(request, exc.reason)
    # the nonce in its own transaction, committed before anything else: every worker sees it
    with session_scope(factory) as s:
        halogin.cleanup_nonces(s)
    with session_scope(factory) as s:
        fresh = halogin.use_nonce(s, claims)
    if not fresh:
        return _refuse(request, "nonce used before")
    target = authweb.safe_next(next)
    notice_waiting = False
    refused = None                  # (user, rating) of a refusal for an unusual sign-in
    with session_scope(factory) as s:
        user = halogin.linked_user(s, claims.sub)
        if user is None:
            # the id is signed by the Home Assistant app: shown so the admin can link it
            webapp.auth_log.warning("home assistant user id %r is not linked or the user is disabled", claims.sub)
            return _refuse(request, "no linked user")
        auth_settings = auth.load_settings(s)
        fully = halogin.counts_fully(settings, auth.multi_user(s))
        # how usual is this sign-in? Level 2 asks for the own passkey or code (loginrisk)
        rating = authweb.rate(s, request, user.id, ip)
        flow = {"done": [auth.HA_FACTOR], "user": user.id, "purpose": "login", "started": utcnow().isoformat(),
                "risk": rating.as_flow()}
        if rating.level >= 2:
            paths = [[auth.HA_FACTOR]] if fully else auth.login_paths(s, auth_settings)
            how, extra = loginrisk.plan_step_up(s, user.id, paths, [auth.HA_FACTOR])
            if how == "stepup":
                flow["stepup"], fully = extra, False
            elif how == "none" and loginlog.load_protection(s).without_factor != "allow":
                refused = (user.id, rating)
                s.rollback()                # nothing of this attempt stays (not even "link last used")
        if refused is not None:
            pass
        elif fully:
            new_token = auth.login_directly(s, ip, request.headers.get("user-agent", ""), owner_id=user.id,
                                            via=auth.HA_FACTOR)
            user.last_login_at = utcnow()
            users.finish_invite(s, user)
            location = target
            webapp.auth_log.info("login ok (home assistant) from %s", ip)
            notice_waiting = authweb.signed_in(s, request, user.id, new_token, ip, auth.HA_FACTOR, via="ha",
                                               risk=flow["risk"], done=[auth.HA_FACTOR])
        else:
            new_token, row = auth.new_session(s, ip, request.headers.get("user-agent", ""))
            row.flow = flow
            location = "/login?" + urlencode({"next": target})
            webapp.auth_log.info("home assistant confirmed from %s, own factor next", ip)
        if refused is None:
            old = auth.get_session(s, request.cookies.get(auth.COOKIE))
            if old is not None and old.id != auth._hash_token(new_token):   # this browser starts over
                old.revoked_at = utcnow()
    if refused is not None:
        return _refuse(request, "unusual sign-in", uid=refused[0], rating=refused[1])
    authweb.send_alert(request)
    resp = RedirectResponse(location, status_code=303)
    authweb.set_cookie(request, resp, new_token, auth_settings)
    if notice_waiting:
        resp.set_cookie(loginwatch.NOTICE_COOKIE, "1", path="/", httponly=True, samesite="lax",
                        secure=request.url.scheme == "https")
    return resp


# ------------------------------------------------------------- settings
def page_context(s) -> dict:
    """For Settings → Security (admins)."""
    settings = halogin.load(s)
    return {
        "settings": settings, "switch": halogin.env_switch(), "usable": halogin.usable(settings),
        "fingerprint": halogin.key_fingerprint(settings.public_key),
        "default_audience": halogin.default_audience(), "max_age_limit": halogin.MAX_AGE_LIMIT,
        "links": halogin.links(s),
        "users": {u.id: u for u in users.all_users(s)},
        "several_users": auth.multi_user(s),
    }


def _gate(request: Request) -> Response | None:
    return authweb.require_unlock(request) or authweb.require_admin(request)


def _back(**params) -> RedirectResponse:
    query = urlencode({k: v for k, v in params.items() if v})
    return RedirectResponse("/settings/security" + ("?" + query if query else "") + "#ha", status_code=303)


@router.post("/settings/security/ha")
async def save_ha(request: Request):
    gate = _gate(request)
    if gate is not None:
        return gate
    form = await request.form()
    with session_scope(request.app.state.factory) as s:
        current = halogin.load(s)
        key = str(form.get("public_key") or "").strip()
        try:
            audience = halogin.norm_audience(str(form.get("audience") or ""))
            max_age = int(str(form.get("max_age") or "").strip() or halogin.MAX_AGE_LIMIT)
            new = halogin.HaSettings(
                enabled=form.get("enabled") == "on",
                public_key=halogin.normalize_public_key(key) if key else current.public_key,
                audience=audience, max_age=min(max(max_age, 5), halogin.MAX_AGE_LIMIT),
                counts_as="full" if form.get("counts_as") == "full" else "factor",
                full_with_several_users=form.get("full_with_several_users") == "on")
        except (ValueError, TypeError) as exc:
            msg = str(exc).splitlines()[0][:200] if isinstance(exc, halogin.InputError) else "Ungültige Eingabe."
            return _back(error=msg)
        if new.enabled and not (new.public_key and new.audience):
            return _back(error="Für die Anmeldung über Home Assistant fehlen Schlüssel oder Adresse.")
        if form.get("remove_key") == "on":
            new.public_key, new.enabled = "", False
        halogin.save(s, new)
    _webapp().auth_log.info("home assistant login settings saved (on: %s, counts as: %s)", new.enabled, new.counts_as)
    return _back(saved="1")


@router.post("/settings/security/ha/links")
async def add_link(request: Request):
    gate = _gate(request)
    if gate is not None:
        return gate
    form = await request.form()
    try:
        user_id = int(str(form.get("user_id") or "0"))
        with session_scope(request.app.state.factory) as s:
            halogin.add_link(s, str(form.get("ha_user_id") or ""), user_id, str(form.get("note") or ""))
    except halogin.InputError as exc:
        return _back(error=str(exc)[:200])
    except ValueError:
        return _back(error="Ungültige Eingabe.")
    return _back(saved="1")


@router.post("/settings/security/ha/links/{link_id}/delete")
def delete_link(request: Request, link_id: int):
    gate = _gate(request)
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        halogin.remove_link(s, link_id)
    return _back(saved="1")
