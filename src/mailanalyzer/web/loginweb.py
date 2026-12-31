"""Sign-in protection in the web app: statistics of sign-ins, "was it you?",
the user's own switch for the notice about fended-off attempts, the admins'
warnings (banner, status page, Home Assistant webhook) and their settings.

See loginlog.py (history), loginrisk.py (levels), secalerts.py (warnings),
geoip.py (countries and networks, looked up locally).
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from jinja2 import pass_context
from sqlalchemy import select

from .. import countries, geoip, loginai, loginlog, loginrisk, secalerts, tenancy
from ..db import session_scope
from ..models import SecurityAlert
from . import authweb

log = logging.getLogger(__name__)
router = APIRouter()

NET_LABELS = {"home": "Heimnetz", "tailnet": "Privates Netz (VPN)", "isp": "Anbieter (DSL, Kabel, Mobilfunk)",
              "hosting": "Rechenzentrum, Cloud oder VPN", "relay": "Privacy-Relay-Dienst",
              "tor": "Tor", "unknown": "unbekannt"}
OUTCOME_LABELS = {"ok": "angemeldet", "failed": "abgewehrt", "stepup": "mit Zusatzfaktor angemeldet",
                  "stepup_failed": "Zusatzfaktor nicht bestanden", "denied": "abgelehnt (Risiko)",
                  "allowed_risky": "zugelassen, auffällig"}
FACTOR_NAMES = {"password": "Passwort", "totp": "Code (App)", "recovery": "Notfall-Code", "passkey": "Passkey",
                "ha": "Home Assistant"}
PERIODS = (7, 30, 90, 365)
TRAVEL_DAYS = 14                    # "allow the country for 14 days" from a warning


def _notifyweb():
    from . import notifyweb
    return notifyweb


def _webapp():
    from . import app as webapp
    return webapp


@pass_context
def country_name(ctx, code: str | None) -> str:
    """Template helper: the country's name in the language of the page."""
    ui = ctx.get("ui")
    return countries.name(code or "", getattr(ui, "language", "de") or "de") if code else ""


def _place(ev, lang: str, expert: bool) -> str:
    parts = [countries.name(ev.country, lang)] if ev.country else []
    if expert and ev.asn_org:
        parts.append(ev.asn_org)
    elif not ev.country:
        from ..i18n import t as translate
        parts.append(translate(NET_LABELS.get(ev.net, ev.net), lang))
    if ev.device:
        parts.append(ev.device)
    return ", ".join(parts)


def login_questions(request: Request) -> list[dict]:
    """Template helper: "was it you?" – only in a session that began with a usual sign-in."""
    uid = getattr(request.state, "user_id", None)
    sid = getattr(request.state, "auth_session", None)
    if not uid or not sid or getattr(request.state, "auth_mode", "") != "session":
        return []
    try:
        with request.app.state.factory() as s, tenancy.as_user(uid):
            keep = loginlog.load_protection(s).retention_days
            rows = loginrisk.questions(s, uid, keep)
            rows = [e for e in rows if loginrisk.may_ask(s, sid, e)]
            if not rows:
                return []
            ui = _webapp().effective_ui(s, request.app.state.config)
            return [{"id": e.id, "at": e.at, "outcome": e.outcome, "place": _place(e, ui.language, ui.view == "expert")}
                    for e in rows]
    except Exception:                                   # noqa: BLE001 – a page must never fail over this
        log.exception("sign-in questions")
        return []


def security_alerts(request: Request, banner: bool = True) -> list[SecurityAlert]:
    """Template helper: the admins' open warnings (banner at the top, status page)."""
    if not authweb.is_admin(request):
        return []
    try:
        with request.app.state.factory() as s:
            p = loginlog.load_protection(s)
            if not (p.alert_banner if banner else p.alert_status):
                return []
            rows = secalerts.open_alerts(s, banner=banner, limit=secalerts.BANNER_MAX if banner else 20)
            for r in rows:
                s.expunge(r)
            return rows
    except Exception:                                   # noqa: BLE001
        log.exception("security alerts")
        return []


def _weeks(per_day):
    """365 days as 53 weekly bars."""
    out, bucket, start = [], None, None
    for day, c in per_day:
        if bucket is None or (day - start).days >= 7:
            if bucket is not None:
                out.append((start, bucket))
            bucket, start = {"ok": 0, "failed": 0, "blocked": 0}, day
        for k in bucket:
            bucket[k] += c[k]
    if bucket is not None:
        out.append((start, bucket))
    return out


# ------------------------------------------------------------------ statistics
@router.get("/stats/logins", response_class=HTMLResponse)
def logins_page(request: Request, days: int = 30, mine: int = 0):
    webapp = _webapp()
    days = days if days in PERIODS else 30
    admin = authweb.admin_here(request)       # from elsewhere: the own sign-ins only
    everyone = admin and not mine
    with session_scope(request.app.state.factory) as s:
        stats = loginlog.build(s, days, everyone=everyone)
        bars = _weeks(stats.per_day) if days > 90 else stats.per_day
        peak = max((sum(c.values()) for _, c in bars), default=0)
        protection = loginlog.load_protection(s)
        return webapp.templates.TemplateResponse(request, "stats_logins.html", {
            "ui": webapp.effective_ui(s, request.app.state.config), "st": stats, "bars": bars, "peak": peak,
            "days": days, "periods": PERIODS, "admin": admin, "everyone": everyone,
            "net_labels": NET_LABELS, "outcome_labels": OUTCOME_LABELS, "factor_names": FACTOR_NAMES,
            "users": {u["id"]: u["name"] for u in stats.users}, "geo_on": protection.geo,
            "week": days > 90, "timedelta": timedelta, "reason_labels": loginrisk.REASON_LABELS,
            "alerts": secalerts.open_alerts(s) if admin else [], "kind_titles": secalerts.KIND_TITLES,
        })


# ------------------------------------------------------------------ settings
def page_context(s, request: Request) -> dict:
    """For Settings → Security: the own switch, for admins the installation's rules."""
    ctx = {"login_prefs": loginlog.prefs(s), "protection": None}
    if authweb.is_admin(request):
        from .. import users
        data_dir = request.app.state.config.data_dir
        p = loginlog.load_protection(s)
        lang = getattr(_webapp().effective_ui(s, request.app.state.config), "language", "de")
        today = datetime.now(timezone.utc).date().isoformat()
        ctx.update(protection=p, geo_status=geoip.status(request.app.state.factory),
                   geo_files=geoip.installed(data_dir), country_options=countries.options(lang),
                   learned_countries=sorted(loginrisk.allowed_countries(s, loginlog.Protection(), 0)),
                   people={u.id: (u.label or u.username) for u in users.all_users(s)},
                   trips=[dict(t, index=i, over=t["until"] < today) for i, t in enumerate(p.travel)],
                   webhook_shown=secalerts.webhook_host(secalerts.webhook_url(data_dir, p.webhook)),
                   alert_events=[(k, secalerts.KIND_TITLES[k]) for k in loginlog.ALERT_EVENTS],
                   ai_choices=_ai_choices(s), **_notifyweb().security_context(s, request),
                   ai_example="{\n" + ",\n".join(f'  "{k}": {json.dumps(v, ensure_ascii=False)}'
                                                     for k, v in loginai.EXAMPLE.items()) + "\n}")
    return ctx


def _ai_choices(s) -> list[tuple[int, str, bool]]:
    """The AI providers this admin may use: (id, name, local?) – for the second opinion."""
    from ..models import AiProvider
    try:
        rows = list(s.scalars(select(AiProvider).order_by(AiProvider.id)))
        return [(r.id, r.name, r.kind == "ollama") for r in rows]
    except Exception:                                   # noqa: BLE001
        return []


def _back(**params) -> RedirectResponse:
    from urllib.parse import urlencode
    query = urlencode({k: v for k, v in params.items() if v})
    return RedirectResponse("/settings/security" + ("?" + query if query else "") + "#protection",
                            status_code=303)


@router.post("/settings/security/loginwatch")
async def save_own(request: Request) -> Response:
    gate = authweb._guard(request)
    if gate is not None:
        return gate
    form = await request.form()
    with session_scope(request.app.state.factory) as s:
        loginlog.save_prefs(s, form.get("notify_failed") == "on")
    return _back(saved="1")


@router.post("/settings/security/protection")
async def save_protection(request: Request) -> Response:
    gate = authweb._guard(request) or authweb.require_admin(request)
    if gate is not None:
        return gate
    form = await request.form()
    data_dir = request.app.state.config.data_dir
    with session_scope(request.app.state.factory) as s:
        p = loginlog.load_protection(s)
        was_geo = p.geo
        p.geo = form.get("geo") == "on"
        try:
            p.retention_days = int(str(form.get("retention_days") or p.retention_days))
        except ValueError:
            return _back(error="Ungültige Eingabe.")
        if "risk_form" in form:             # the rules (the short form only has geo and retention)
            p.risk = form.get("risk") == "on"
            codes = [c.strip().upper() for c in str(form.get("countries") or "").replace(";", ",").split(",")]
            wrong = [c for c in codes if c and not countries.valid(c)]
            if wrong:
                return _back(error="Unbekannter Ländercode – bitte zweistellige Codes wie DE oder AT verwenden.")
            p.countries = [c for c in codes if c]
            p.without_factor = "allow" if form.get("without_factor") == "allow" else "deny"
            p.alert_banner = form.get("alert_banner") == "on"
            p.alert_status = form.get("alert_status") == "on"
            p.webhook_events = [k for k in loginlog.ALERT_EVENTS if form.get("event_" + k) == "on"]
            choices = {pid: local for pid, _name, local in _ai_choices(s)}
            raw = str(form.get("ai_provider") or "").strip()
            p.ai_provider = int(raw) if raw.isdigit() and int(raw) in choices else None
            p.ai_cloud_ok = form.get("ai_cloud_ok") == "on"
            if p.ai_provider is not None and not choices[p.ai_provider] and not p.ai_cloud_ok:
                return _back(error="Ein Cloud-Anbieter wird erst gefragt, wenn du dem Senden der Merkmale zustimmst.")
            url = str(form.get("webhook") or "").strip()
            if form.get("webhook_clear") == "on":
                p.webhook = ""
            elif url:
                try:
                    p.webhook = secalerts.store_webhook(data_dir, url)
                except secalerts.WebhookError as exc:
                    return _back(error=str(exc))
                p.link_base = str(request.base_url)
                p.lang = getattr(_webapp().effective_ui(s, request.app.state.config), "language", "de")
        loginlog.save_protection(s, p)
        if p.geo and not was_geo:
            geoip.request_refresh(s)
    if was_geo and not p.geo:
        geoip.remove(data_dir)
    _webapp().auth_log.info("sign-in protection changed: risk=%s geo=%s countries=%s without_factor=%s "
                            "retention=%s webhook=%s ai=%s", p.risk, p.geo, ",".join(p.countries), p.without_factor,
                            p.retention_days, "set" if p.webhook else "none", p.ai_provider or "off")
    return _back(saved="1")


@router.post("/settings/security/travel")
async def add_travel(request: Request) -> Response:
    gate = authweb._guard(request) or authweb.require_admin(request)
    if gate is not None:
        return gate
    form = await request.form()
    code = str(form.get("country") or "").strip().upper()
    try:
        until = date.fromisoformat(str(form.get("until") or ""))
        who = int(str(form.get("user") or "0"))
    except ValueError:
        return _back(error="Ungültige Eingabe.")
    if not countries.valid(code) or until < datetime.now(timezone.utc).date():
        return _back(error="Bitte ein Land und ein Datum ab heute wählen.")
    with session_scope(request.app.state.factory) as s:
        p = loginlog.load_protection(s)
        p.travel = [t for t in p.travel if not (t["user"] == who and t["country"] == code)]
        p.travel.append({"user": who, "country": code, "until": until.isoformat()})
        loginlog.save_protection(s, p)
    _webapp().auth_log.info("travel allowed: user=%s country=%s until=%s", who, code, until)
    return _back(saved="1")


@router.post("/settings/security/travel/remove")
async def remove_travel(request: Request) -> Response:
    gate = authweb._guard(request) or authweb.require_admin(request)
    if gate is not None:
        return gate
    form = await request.form()
    try:
        index = int(str(form.get("index") or "-1"))
    except ValueError:
        index = -1
    with session_scope(request.app.state.factory) as s:
        p = loginlog.load_protection(s)
        if 0 <= index < len(p.travel):
            p.travel.pop(index)
            loginlog.save_protection(s, p)
    return _back(saved="1")


@router.post("/settings/security/webhook/test")
def test_webhook(request: Request) -> Response:
    gate = authweb._guard(request) or authweb.require_admin(request)
    if gate is not None:
        return gate
    data_dir = request.app.state.config.data_dir
    with session_scope(request.app.state.factory) as s:
        p = loginlog.load_protection(s)
        url = secalerts.webhook_url(data_dir, p.webhook)
    if not url:
        return _back(error="Zuerst eine Webhook-Adresse speichern.")
    body = {"title": "mail-analyzer: Test", "message": "Testmeldung – der Webhook funktioniert.",
            "url": (p.link_base or str(request.base_url).rstrip("/")) + "/settings/security#protection",
            "kind": "test", "severity": "info", "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    try:
        status = secalerts.post_json(url, body)
    except Exception as exc:                            # noqa: BLE001 – shown to the admin
        return _back(error=f"Test fehlgeschlagen: {str(exc)[:160] or type(exc).__name__}")
    if status >= 300:
        return _back(error=f"Test fehlgeschlagen: HTTP {status}")
    return _back(saved="webhook")


# ------------------------------------------------------------------ "was it you?"
@router.post("/signin-question/{event_id}")
async def answer_question(request: Request, event_id: int) -> Response:
    uid = getattr(request.state, "user_id", None)
    sid = getattr(request.state, "auth_session", None)
    if not uid or not sid:
        return Response("Not found", status_code=404)
    form = await request.form()
    yes = form.get("answer") == "yes"
    with session_scope(request.app.state.factory) as s:
        result = loginrisk.answer(s, uid, event_id, yes, sid, end_others=form.get("end_others") == "on")
    if result is None:
        return RedirectResponse("/", status_code=303)
    if result.get("alert"):
        secalerts.notify(request.app.state.factory, request.app.state.config.data_dir, result["alert"])
    _webapp().auth_log.info("sign-in question answered: %s (%s events)", "yes" if yes else "no", result["count"])
    if yes:
        back = str(form.get("back") or "/")
        return RedirectResponse(authweb.safe_next(back), status_code=303)
    return RedirectResponse("/?notme=1", status_code=303)


# ------------------------------------------------------------------ the admins' warnings
def _alert_gate(request: Request) -> Response | None:
    return authweb.require_admin(request)


def _back_of(form) -> str:
    back = str(form.get("back") or "")
    return authweb.safe_next(back) if back else ""


def _from_alert(request: Request, form) -> RedirectResponse:
    return RedirectResponse(_back_of(form) or "/status#alerts", status_code=303)


ALERT_ACTIONS = ("travel", "end")


def _offers(alert: SecurityAlert, action: str) -> bool:
    """Whether a warning offers this action (the same rules as the buttons in the banner)."""
    d = alert.data or {}
    if action == "travel":
        return (alert.kind in ("risky", "denied") and bool(d.get("country")) and bool(d.get("uid"))
                and "country_foreign" in (d.get("reasons") or []))
    return (alert.kind in ("risky", "stepup") and bool(alert.event_id)
            and d.get("outcome") in ("allowed_risky", "stepup"))


def _action_gate(request: Request, alert_id: int, action: str, back: str) -> Response | None:
    """Admin plus a fresh security factor. Leaving the settings ends the step-up, so a click in
    the banner usually meets the unlock page first – afterwards the admin lands on a page that
    still knows the action (not on the security settings, where it would be lost)."""
    gate = authweb.require_admin(request)
    if gate is None:
        target = f"/settings/security/alerts/{alert_id}/{action}"
        if back:
            target += "?" + urlencode({"back": back})
        gate = authweb.require_unlock(request, back=target)
    return gate


@router.get("/settings/security/alerts/{alert_id}/{action}", response_class=HTMLResponse)
def alert_action_page(request: Request, alert_id: int, action: str, back: str = "") -> Response:
    """Confirm an action picked in a warning, after the security factor."""
    back = authweb.safe_next(back) if back else ""
    if action not in ALERT_ACTIONS:
        return RedirectResponse(back or "/status#alerts", status_code=303)
    gate = _action_gate(request, alert_id, action, back)
    if gate is not None:
        return gate
    webapp = _webapp()
    with session_scope(request.app.state.factory) as s:
        alert = s.get(SecurityAlert, alert_id)
        if alert is None or alert.resolved_at is not None or not _offers(alert, action):
            return RedirectResponse(back or "/status#alerts", status_code=303)
        return webapp.templates.TemplateResponse(request, "alert_action.html", {
            "ui": webapp.effective_ui(s, request.app.state.config), "alert": alert, "d": alert.data or {},
            "action": action, "back": back, "days": TRAVEL_DAYS})


@router.post("/settings/security/alerts/{alert_id}/seen")
async def alert_seen(request: Request, alert_id: int) -> Response:
    gate = _alert_gate(request)
    if gate is not None:
        return gate
    form = await request.form()
    with session_scope(request.app.state.factory) as s:
        secalerts.mark_seen(s, alert_id)
    return _from_alert(request, form)


@router.post("/settings/security/alerts/{alert_id}/resolve")
async def alert_resolve(request: Request, alert_id: int) -> Response:
    gate = _alert_gate(request)
    if gate is not None:
        return gate
    form = await request.form()
    with session_scope(request.app.state.factory) as s:
        if s.get(SecurityAlert, alert_id) is not None:
            secalerts.resolve(s, alert_id=alert_id)
    return _from_alert(request, form)


@router.post("/settings/security/alerts/{alert_id}/travel")
async def alert_travel(request: Request, alert_id: int) -> Response:
    """"Allow the country for this user for 14 days" – straight from a warning."""
    form = await request.form()
    gate = _action_gate(request, alert_id, "travel", _back_of(form))
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        alert = s.get(SecurityAlert, alert_id)
        data = (alert.data or {}) if alert is not None else {}
        code, who = str(data.get("country") or ""), int(data.get("uid") or 0)
        if alert is None or not countries.valid(code) or not who or not _offers(alert, "travel"):
            return _from_alert(request, form)
        p = loginlog.load_protection(s)
        until = (datetime.now(timezone.utc).date() + timedelta(days=TRAVEL_DAYS)).isoformat()
        p.travel = [t for t in p.travel if not (t["user"] == who and t["country"] == code)]
        p.travel.append({"user": who, "country": code, "until": until})
        loginlog.save_protection(s, p)
        secalerts.resolve(s, alert_id=alert_id)
    _webapp().auth_log.info("travel allowed from a warning: user=%s country=%s until=%s", who, code, until)
    return _from_alert(request, form)


@router.post("/settings/security/alerts/{alert_id}/end")
async def alert_end_session(request: Request, alert_id: int) -> Response:
    """End the sessions the sign-in of this warning started."""
    form = await request.form()
    gate = _action_gate(request, alert_id, "end", _back_of(form))
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        alert = s.get(SecurityAlert, alert_id)
        if alert is not None and alert.event_id:
            n = loginrisk.end_event_sessions(s, alert.event_id)
            _webapp().auth_log.info("sessions of a warned sign-in ended by an admin: %s", n)
            secalerts.mark_seen(s, alert_id)
    return _from_alert(request, form)


@router.post("/settings/security/geoip/refresh")
def refresh_geo(request: Request) -> Response:
    gate = authweb._guard(request) or authweb.require_admin(request)
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        geoip.request_refresh(s)
    return _back(saved="geo")
