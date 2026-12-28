"""Address book: the page of the birthdays, its settings, and the calendar that other
programs subscribe to (an address with a secret key in it – calendar programs fetch
subscriptions without signing in)."""

from __future__ import annotations

import asyncio
import threading
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, RedirectResponse, Response

from .. import birthdays as bd
from .. import devices, geoip, tenancy
from ..db import session_scope
from ..models import Contact
from ..settings import effective_ui
from .contactsweb import _templates

router = APIRouter()
PAGE = "/contacts/birthdays"
FETCHES = 120                   # fetches of one subscription in ten minutes
WINDOW = 600.0
MISS_PAUSE = 0.5                # seconds before "no such address" for a key that is not known
_fetches: dict[int, list[float]] = {}
_lock = threading.Lock()


def hint_for(s, lang: str) -> list[dict]:
    """The lines of the hint in the app (empty unless the user switched it on)."""
    today = bd.local_today()
    return [{"id": e.contact_id, "name": e.name, "age": e.age, "when": bd.when_text(e.days, e.when, lang),
             "today": e.days == 0} for e in bd.hint(s, today)]


@router.get(PAGE)
def birthdays_page(request: Request, saved: int = 0):
    config = request.app.state.config
    with request.app.state.factory() as s:
        ui = effective_ui(s, config)
        today = bd.local_today()
        rows = [{"e": e, "when": bd.when_text(e.days, e.when, ui.language),
                 "date": bd.date_text(e.when, ui.language, year=True)} for e in bd.entries(s, today, hidden=True)]
        why = devices.why_not(config, getattr(request.state, "auth_mode", "none"))
        return _templates().TemplateResponse(request, "contacts_birthdays.html", {
            "rows": rows, "p": bd.prefs(s), "saved": saved, "ui": ui, "max_days": bd.MAX_DAYS,
            "choices": (1, 2, 3, 7, 14, 30), "feeds": len(devices.active(s, devices.ICAL)) if why is None else None,
            "has_channel": _has_channel(s, request)})


def _has_channel(s, request: Request) -> bool:
    from .. import notify
    uid = getattr(request.state, "user_id", None) or tenancy.owner_default()
    return notify.has_channel(s, uid)


@router.post(PAGE + "/settings")
async def birthdays_settings(request: Request):
    """Hint, notification and the form of the calendar's titles; saved at once."""
    form = await request.form()
    as_json = "application/json" in request.headers.get("accept", "")
    with session_scope(request.app.state.factory) as s:
        p = bd.prefs(s)
        for key in ("hint", "notify", "notify_time", "title"):
            if key in form:
                setattr(p, key, str(form.get(key) or ""))
        bd.save_prefs(s, p)
    return {"ok": True} if as_json else RedirectResponse(PAGE + "?saved=1", status_code=303)


@router.post(PAGE + "/shown")
async def birthday_shown(request: Request):
    """The switch of one contact, from the list (the form works without scripts, too)."""
    form = await request.form()
    as_json = "application/json" in request.headers.get("accept", "")
    ident = str(form.get("id") or "")
    with session_scope(request.app.state.factory) as s:
        c = s.get(Contact, int(ident)) if ident.isdigit() and len(ident) < 12 else None
        if c is None:
            raise HTTPException(404)
        c.birthday_in_calendar = form.get("shown") == "on"
    return {"ok": True} if as_json else RedirectResponse(PAGE + "?saved=1", status_code=303)


# ------------------------------------------------------------- the subscription
def is_cal_path(path: str) -> bool:
    return path.startswith("/cal/")


def reachable(request: Request, mode: str) -> bool:
    """Is there a calendar to subscribe to at all? The same conditions as for the address book
    for devices: switched on, user accounts, a mailbox, HTTPS – and somebody has a subscription.
    With "no" the request goes on like one for any address the app does not have."""
    config = request.app.state.config
    if devices.why_not(config, mode) is not None or request.url.scheme != "https":
        return False
    with request.app.state.factory() as s:
        return devices.anybody(s, devices.ICAL)


def _allowed(token_id: int) -> bool:
    now = time.monotonic()
    with _lock:
        recent = [x for x in _fetches.get(token_id, ()) if now - x < WINDOW]
        ok = len(recent) < FETCHES
        if ok:
            recent.append(now)
        _fetches[token_id] = recent
        if len(_fetches) > 5000:        # keys that are gone
            for key in [k for k, v in _fetches.items() if not v or now - v[-1] > WINDOW]:
                del _fetches[key]
        return ok


def _feed(request: Request, key: str):
    from . import app as webapp
    config = request.app.state.config
    with session_scope(request.app.state.factory) as s:
        found = devices.find(s, key, devices.ICAL, place=lambda: geoip.lookup(
            config.data_dir, webapp.client_ip(request)))
        if found is None:
            return None
        token, user, _first = found
        token_id, uid = token.id, user.id
    if not _allowed(token_id):
        return Response("Too many requests", status_code=429, headers={"Retry-After": "600"})
    with tenancy.as_user(uid), request.app.state.factory() as s:
        text = bd.calendar(s, bd.local_today(), effective_ui(s, config).language)
    return Response(text, media_type="text/calendar; charset=utf-8", headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
        "Content-Disposition": 'inline; filename="geburtstage.ics"'})


@router.api_route("/cal/{key}/{name}.ics", methods=["GET", "HEAD"])
async def birthday_calendar(request: Request, key: str, name: str):
    if not getattr(request.state, "cal_ok", False):     # switched off, no HTTPS: the address is not there
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    answer = await run_in_threadpool(_feed, request, key) if 10 <= len(key) <= 64 else None
    if answer is None:
        await asyncio.sleep(MISS_PAUSE)
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return answer
