"""Sign-in protection in the web app: statistics of sign-ins, the user's own
switch for the notice about fended-off attempts, and the admin's settings
(geo data, retention, later the rules for unusual sign-ins and the alerts).

See loginlog.py (history), geoip.py (countries and networks, looked up locally).
"""

from __future__ import annotations

import logging
from datetime import timedelta

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from jinja2 import pass_context

from .. import countries, geoip, loginlog
from ..db import session_scope
from . import authweb

log = logging.getLogger(__name__)
router = APIRouter()

NET_LABELS = {"home": "Heimnetz", "tailnet": "Tailscale / privates Netz", "isp": "Anbieter (DSL, Kabel, Mobilfunk)",
              "hosting": "Rechenzentrum, Cloud oder VPN", "relay": "Privacy Relay (z. B. iCloud)",
              "tor": "Tor", "unknown": "unbekannt"}
OUTCOME_LABELS = {"ok": "angemeldet", "failed": "abgewehrt", "stepup": "mit Zusatzfaktor angemeldet",
                  "stepup_failed": "Zusatzfaktor nicht bestanden", "denied": "abgelehnt (Risiko)",
                  "allowed_risky": "zugelassen, auffällig"}
FACTOR_NAMES = {"password": "Passwort", "totp": "Code (App)", "recovery": "Notfall-Code", "passkey": "Passkey",
                "ha": "Home Assistant"}
PERIODS = (7, 30, 90, 365)


def _webapp():
    from . import app as webapp
    return webapp


@pass_context
def country_name(ctx, code: str | None) -> str:
    """Template helper: the country's name in the language of the page."""
    ui = ctx.get("ui")
    return countries.name(code or "", getattr(ui, "language", "de") or "de") if code else ""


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
    admin = authweb.is_admin(request)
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
            "week": days > 90, "timedelta": timedelta,
        })


# ------------------------------------------------------------------ settings
def page_context(s, request: Request) -> dict:
    """For Settings → Security: the own switch, for admins the installation's rules."""
    ctx = {"login_prefs": loginlog.prefs(s), "protection": None}
    if authweb.is_admin(request):
        data_dir = request.app.state.config.data_dir
        ctx.update(protection=loginlog.load_protection(s), geo_status=geoip.status(request.app.state.factory),
                   geo_files=geoip.installed(data_dir))
    return ctx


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
    with session_scope(request.app.state.factory) as s:
        p = loginlog.load_protection(s)
        was_geo = p.geo
        p.geo = form.get("geo") == "on"
        try:
            p.retention_days = int(str(form.get("retention_days") or p.retention_days))
        except ValueError:
            return _back(error="Ungültige Eingabe.")
        loginlog.save_protection(s, p)
        if p.geo and not was_geo:
            geoip.request_refresh(s)
    if was_geo and not p.geo:
        geoip.remove(request.app.state.config.data_dir)
    _webapp().auth_log.info("sign-in protection changed: geo=%s retention=%s", p.geo, p.retention_days)
    return _back(saved="1")


@router.post("/settings/security/geoip/refresh")
def refresh_geo(request: Request) -> Response:
    gate = authweb._guard(request) or authweb.require_admin(request)
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        geoip.request_refresh(s)
    return _back(saved="geo")
