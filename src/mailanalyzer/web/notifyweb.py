"""Notifications in the web UI (notify.py, webpush.py).

* Settings → Benachrichtigungen: every user's own rule for new mail, the
  browsers that receive web push, a test message.
* ``/sw.js`` and ``/manifest.webmanifest``: the service worker that shows a
  push message (it stores nothing and answers no page requests) and the
  description that lets a browser install the app.
* For admins: which changes to an account are sent to its user
  (Settings → Sicherheit) and each user's Home Assistant webhook
  (Settings → Benutzer). The webhook points into the internal network, so
  only an admin sets it.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Body, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy import select

from .. import notify, secalerts, tenancy, webpush
from ..db import session_scope
from ..models import Account, AppUser
from . import authweb

router = APIRouter()
STATIC = Path(__file__).parent / "static"
PAGE = "/settings/notifications"

CIRCLE_LABELS = (
    ("contacts", "Nur Kontakte aus dem Adressbuch", "Absender, die du im Adressbuch hast."),
    ("known", "Kontakte und alle, denen ich schon geschrieben habe",
     "Das Adressbuch und jede Adresse, an die du aus dieser App eine Mail gesendet hast."),
    ("all", "Alle – der komplette Posteingang", "Jede neue Mail im Posteingang, die zur Ampel-Auswahl passt."),
    ("off", "Niemand – keine Meldung bei neuer Mail", "Meldungen zur Sicherheit deines Kontos kommen weiterhin."),
)
LIGHT_LABELS = (("green", "Grün"), ("yellow", "Gelb"), ("grey", "Grau (nicht geprüft)"), ("red", "Rot (Warnung)"))
CONTENT_LABELS = (("full", "Absender und Betreff"), ("sender", "Nur der Absender"), ("none", "Nur „Neue Mail“"))


def _webapp():
    from . import app as webapp
    return webapp


def _uid(request: Request) -> int:
    return getattr(request.state, "user_id", None) or tenancy.owner_default()


def _session(request: Request) -> str:
    return (getattr(request.state, "auth_session", None) or "")[:16]


def _back(**params) -> RedirectResponse:
    from urllib.parse import urlencode
    return RedirectResponse(PAGE + ("?" + urlencode(params) if params else ""), status_code=303)


# ------------------------------------------------------------------ service worker, manifest
@router.get("/sw.js")
def service_worker() -> Response:
    return Response((STATIC / "sw.js").read_bytes(), media_type="text/javascript",
                    headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@router.get("/manifest.webmanifest")
def manifest(request: Request) -> Response:
    name = request.app.state.config.site.shown
    data = {
        "name": name, "short_name": name, "id": "/", "start_url": "/mail", "scope": "/",
        "display": "standalone", "background_color": "#14142b", "theme_color": "#26264a",
        "icons": [
            {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "/static/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    if request.app.state.config.drop.enabled:
        # the installed app stands in the share menu of the device, for files only; the service
        # worker takes them (see sw.js), the Shuttle page sends them like files chosen there
        data["share_target"] = {"action": "/shuttle/share", "method": "POST", "enctype": "multipart/form-data",
                                "params": {"files": [{"name": "files", "accept": ["*/*"]}]}}
    return Response(json.dumps(data), media_type="application/manifest+json",
                    headers={"Cache-Control": "public, max-age=3600"})


# ------------------------------------------------------------------ the user's page
@router.get(PAGE, response_class=HTMLResponse)
def page(request: Request, saved: str = "", error: str = ""):
    gate = authweb.require_fresh(request, "settings", PAGE)
    if gate is not None:
        return gate
    webapp = _webapp()
    uid = _uid(request)
    data_dir = request.app.state.config.data_dir
    with request.app.state.factory() as s:
        ui = webapp.effective_ui(s, request.app.state.config)
        p = notify.prefs(s)
        order = {a.id: i for i, a in enumerate(request.app.state.config.accounts)}     # as in the sidebar
        accounts = sorted(((a.id, a.name) for a in s.scalars(select(Account).order_by(Account.name))),
                          key=lambda x: order.get(x[0], len(order)))
        devs = notify.devices(s, uid)
        ha = bool(notify.ha_url(s, data_dir, uid))
        events = notify.policy(s).user_events           # an installation value, readable by everybody
    return webapp.templates.TemplateResponse(request, "notifications.html", {
        "ui": ui, "p": p, "accounts": accounts, "devices": devs, "ha": ha, "saved": saved, "error": error,
        "circles": CIRCLE_LABELS, "lights": LIGHT_LABELS, "contents": CONTENT_LABELS,
        "account_events": [(k, notify.EVENT_TITLES[k]) for k in events],      # what the admin switched on
    })


@router.post(PAGE)
async def save(request: Request) -> Response:
    gate = authweb.require_fresh(request, "settings", PAGE)
    if gate is not None:
        return gate
    form = await request.form()
    with session_scope(request.app.state.factory) as s:
        p = notify.prefs(s)
        own = set(s.scalars(select(Account.id)))
        p.circle = str(form.get("circle") or p.circle)
        p.lights = [k for k, _ in LIGHT_LABELS if form.get("light_" + k) == "on"]
        if "accounts_form" in form:
            chosen = sorted(a for a in own if form.get("account_" + a) == "on")
            p.accounts = None if len(chosen) == len(own) else chosen
        p.content = str(form.get("content") or p.content)
        p.ha_content = str(form.get("ha_content") or p.ha_content)
        p.push, p.ha = form.get("push") == "on", form.get("ha") == "on"
        p.quiet_from, p.quiet_to = str(form.get("quiet_from") or ""), str(form.get("quiet_to") or "")
        p.logout_keeps = form.get("logout") == "keep"
        notify.save_prefs(s, p)
        _remember_base(s, request)
    return _back(saved="1")


def _remember_base(s, request: Request) -> None:
    """The app's address goes into every user's Home Assistant messages: only an admin's
    request names it (the Host header of anybody else's could point elsewhere)."""
    if authweb.is_admin(request):
        with tenancy.system():
            notify.remember_base(s, str(request.base_url))


@router.post(PAGE + "/devices/{sub_id:int}/remove")
def remove_device(request: Request, sub_id: int) -> Response:
    with session_scope(request.app.state.factory) as s:
        notify.unsubscribe(s, _uid(request), sub_id=sub_id)
    return _back(saved="device")


@router.post(PAGE + "/test")
async def send_test(request: Request) -> Response:
    form = await request.form()
    channel = str(form.get("channel") or "")
    if not (channel in ("", "ha") or (channel.startswith("push:") and channel[5:].isdigit())):
        channel = ""
    with session_scope(request.app.state.factory) as s:
        if not notify.has_channel(s, _uid(request)):
            return _back(error="Es ist noch kein Weg für Benachrichtigungen eingerichtet.")
        notify.test_message(s, _uid(request), channel)
    return _back(saved="test")


# ------------------------------------------------------------------ the browser's side of web push
@router.get("/push/key")
def push_key(request: Request) -> Response:
    with session_scope(request.app.state.factory) as s:
        key = notify.vapid(s, request.app.state.config.data_dir)
    return JSONResponse({"key": webpush.public_key_b64(key)}, headers={"Cache-Control": "no-store"})


@router.post("/push/subscribe")
def push_subscribe(request: Request, payload: dict = Body(...)) -> Response:
    keys = payload.get("keys") if isinstance(payload.get("keys"), dict) else {}
    lang = "de"
    try:
        with session_scope(request.app.state.factory) as s:
            lang = getattr(_webapp().effective_ui(s, request.app.state.config), "language", "de")
            _remember_base(s, request)
            sub = notify.subscribe(s, request.app.state.config.data_dir, _uid(request),
                                   str(payload.get("endpoint") or ""), str(keys.get("p256dh") or ""),
                                   str(keys.get("auth") or ""), str(payload.get("label") or ""), _session(request))
            sub_id = sub.id
    except notify.NotifyError as exc:
        from ..i18n import t
        return JSONResponse({"error": t(notify.SUBSCRIBE_ERRORS[exc.key], lang)}, status_code=400)
    _webapp().auth_log.info("web push: device %s registered for user %s", sub_id, _uid(request))
    return JSONResponse({"ok": True, "id": sub_id})


@router.post("/push/unsubscribe")
def push_unsubscribe(request: Request, payload: dict = Body(...)) -> Response:
    with session_scope(request.app.state.factory) as s:
        n = notify.unsubscribe(s, _uid(request), endpoint=str(payload.get("endpoint") or ""))
    return JSONResponse({"ok": True, "removed": n})


@router.post("/push/logout")
def push_logout(request: Request, payload: dict = Body(...)) -> Response:
    """Asked by the page right before it signs out: remove this browser's web push – unless the
    user chose to keep it. The answer tells the page whether to drop its subscription too."""
    with session_scope(request.app.state.factory) as s:
        if notify.prefs(s).logout_keeps:
            return JSONResponse({"remove": False})
        notify.unsubscribe(s, _uid(request), endpoint=str(payload.get("endpoint") or ""))
    return JSONResponse({"remove": True})


# ------------------------------------------------------------------ admin: what users are told, their webhooks
def _admin(request: Request) -> Response | None:
    return authweb._guard(request) or authweb.require_admin(request)


def security_context(s, request: Request) -> dict:
    """For Settings → Sicherheit (admins)."""
    with tenancy.system():
        pol = notify.policy(s)
    return {"notify_policy": pol, "notify_events": [(k, notify.EVENT_TITLES[k]) for k in notify.USER_EVENTS],
            "push_hosts": webpush.PUSH_HOSTS}


@router.post("/settings/security/usernotify")
async def save_policy(request: Request) -> Response:
    gate = _admin(request)
    if gate is not None:
        return gate
    form = await request.form()
    raw = [h for h in str(form.get("hosts") or "").replace(",", "\n").split()]
    hosts = webpush.clean_hosts(raw)
    if len(hosts) != len({h.strip().lower().lstrip(".") for h in raw if h.strip()}):
        return authweb._security_redirect(error="Bitte nur Hostnamen eintragen, zum Beispiel push.example.org.")
    with tenancy.system(), session_scope(request.app.state.factory) as s:
        pol = notify.policy(s)
        pol.user_events = [k for k in notify.USER_EVENTS if form.get("uevent_" + k) == "on"]
        pol.known_events = list(notify.USER_EVENTS)         # all of them were offered: none is "new" any more
        pol.hosts = hosts
        pol.link_base = str(request.base_url)
        notify.save_policy(s, pol)
    _webapp().auth_log.info("notifications to users changed: events=%s hosts=%s", ",".join(pol.user_events) or "none",
                            ",".join(pol.hosts) or "none")
    return RedirectResponse("/settings/security?saved=1#usernotify", status_code=303)


def _users_back(**params) -> RedirectResponse:
    from urllib.parse import urlencode
    return RedirectResponse("/settings/users" + ("?" + urlencode(params) if params else ""), status_code=303)


def _users_gate(request: Request) -> Response | None:
    return authweb.require_fresh(request, "settings", "/settings/users") or authweb.require_admin(request)


@router.post("/settings/users/{user_id:int}/webhook")
async def user_webhook(request: Request, user_id: int) -> Response:
    gate = _users_gate(request)
    if gate is not None:
        return gate
    form = await request.form()
    url = "" if form.get("clear") == "on" else str(form.get("webhook") or "").strip()
    if not url and form.get("clear") != "on":
        return _users_back(error="Bitte eine Webhook-Adresse eintragen.")
    try:
        with tenancy.system(), session_scope(request.app.state.factory) as s:
            if s.get(AppUser, user_id) is None:
                return _users_back(error="Benutzer nicht gefunden")
            notify.set_ha(s, request.app.state.config.data_dir, user_id, url)
            notify.remember_base(s, str(request.base_url))
    except secalerts.WebhookError as exc:
        return _users_back(error=str(exc))
    _webapp().auth_log.info("notification webhook of user %s %s", user_id, "set" if url else "removed")
    return _users_back(saved="1")


@router.post("/settings/users/{user_id:int}/webhook/test")
def user_webhook_test(request: Request, user_id: int) -> Response:
    gate = _users_gate(request)
    if gate is not None:
        return gate
    with tenancy.system(), session_scope(request.app.state.factory) as s:
        if not notify.ha_url(s, request.app.state.config.data_dir, user_id):
            return _users_back(error="Zuerst eine Webhook-Adresse speichern.")
        notify.test_message(s, user_id, "ha")
    return _users_back(saved="test")
