"""Settings → Devices: switch the address book for devices on (admin), and the
passwords of the user's own devices."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from .. import appconfig, devices, drop, tenancy
from ..db import session_scope
from ..i18n import t as translate
from ..settings import effective_ui
from . import authweb

router = APIRouter()
PAGE = "/settings/devices"
SHORTCUTS = Path(__file__).resolve().parent / "static" / "shortcut"


def _gate(request: Request):
    return authweb.require_fresh(request, "security", PAGE)


def _off(request: Request) -> bool:
    """Nothing is offered to devices here (the page shows no form then): nothing is made either."""
    return devices.why_not(request.app.state.config, getattr(request.state, "auth_mode", "none")) is not None


def _from(row, ui) -> str:
    """Where a device password was last used from, in the words of the sign-in log."""
    if not (row.last_country or row.last_net):
        return ""
    from types import SimpleNamespace
    from .loginweb import _place
    return _place(SimpleNamespace(country=row.last_country or "", asn_org=row.last_org or "",
                                  net=row.last_net or "unknown", device=""), ui.language, ui.view == "expert")


def _page(request: Request, new_secret: str | None = None, new_name: str = "", saved: int = 0, error: str = "",
          new_feed: str | None = None, new_drop: str | None = None):
    from . import app as webapp
    config = request.app.state.config
    mode = getattr(request.state, "auth_mode", "none")
    with session_scope(request.app.state.factory) as s:
        ui = effective_ui(s, config)
        rows, feeds = devices.active(s, devices.CARDDAV), devices.active(s, devices.ICAL)
        shuttles = devices.active(s, devices.DROP)
        new_on = devices.new_contacts_on(s)
        places = {}
        for row in (*rows, *feeds, *shuttles):
            s.expunge(row)
            places[row.id] = _from(row, ui)
    why = devices.why_not(config, mode)
    https = request.url.scheme == "https"
    return webapp.templates.TemplateResponse(request, "settings_devices.html", {
        "ui": ui, "places": places, "rows": rows, "feeds": feeds, "shuttles": shuttles, "new_drop": new_drop,
        "drop_on": drop.why_not(config, mode) is None,
        "drop_address": f"https://{request.headers.get('host', '')}/shuttle/in/", "drop_code": new_drop and f"https://{request.headers.get('host', '')}#{new_drop}",
        "new_secret": new_secret, "new_name": new_name, "saved": saved,
        "new_feed": new_feed and f"https://{request.headers.get('host', '')}/cal/{new_feed}/geburtstage.ics",
        "error": translate(error, ui.language) if error else "",
        "enabled": config.devices.enabled, "new_on": new_on, "why": why, "reason": devices.REASONS.get(why or "", ""),
        "https": https, "server": request.headers.get("host", ""),
        "address": f"https://{request.headers.get('host', '')}/dav/", "max": devices.MAX_PER_USER,
    })


@router.get(PAGE, response_class=HTMLResponse)
def devices_page(request: Request, saved: int = 0, error: str = ""):
    gate = _gate(request)
    if gate is not None:
        return gate
    return _page(request, saved=saved, error=error)


@router.post(PAGE + "/switch")
async def devices_switch(request: Request):
    """The admin switches the address book for devices on or off; saved at once."""
    as_json = "application/json" in request.headers.get("accept", "")
    refused = authweb.require_admin(request)       # admins, and from the admin networks where those are set
    if refused is not None:
        return refused if not as_json else JSONResponse({"ok": False}, status_code=403)
    if _gate(request) is not None:
        url = "/login?reauth=security&next=" + PAGE
        return JSONResponse({"ok": False, "reauth": url}, status_code=401) if as_json else RedirectResponse(url, status_code=303)
    form = await request.form()
    on = form.get("enabled") == "on"
    with tenancy.system(), session_scope(request.app.state.factory) as s:
        appconfig.save_sections(s, request.app.state.live.file_cfg, {"devices": {"enabled": on}})
    from . import app as webapp
    webapp.reload_config(request, force=True)       # at once: "off" must not wait for the next look
    return {"ok": True, "enabled": on} if as_json else RedirectResponse(PAGE + "?saved=1", status_code=303)


@router.post(PAGE + "/new-contacts")
async def devices_new_contacts(request: Request):
    """Whether contacts the user makes in the app go to their devices by themselves; saved at once."""
    as_json = "application/json" in request.headers.get("accept", "")
    if _gate(request) is not None:
        url = "/login?reauth=security&next=" + PAGE
        return JSONResponse({"ok": False, "reauth": url}, status_code=401) if as_json else RedirectResponse(url, status_code=303)
    if _off(request):
        return JSONResponse({"ok": False}, status_code=404) if as_json else RedirectResponse(PAGE, status_code=303)
    form = await request.form()
    on = form.get("new_contacts") == "on"
    with session_scope(request.app.state.factory) as s:
        devices.set_new_contacts_on(s, on)
    return {"ok": True, "new_contacts": on} if as_json else RedirectResponse(PAGE + "?saved=1", status_code=303)


@router.post(PAGE, response_class=HTMLResponse)
async def device_add(request: Request):
    gate = _gate(request)
    if gate is not None:
        return gate
    if _off(request):
        return RedirectResponse(PAGE, status_code=303)
    form = await request.form()
    try:
        with session_scope(request.app.state.factory) as s:
            row, secret = devices.create(s, str(form.get("name") or ""), devices.CARDDAV)
            name = row.name
            from .. import notify
            notify.account_event(s, getattr(request.state, "user_id", None) or tenancy.owner_default(), "token",
                                 getattr(request.state, "auth_session", None) or "")
    except ValueError as exc:
        return RedirectResponse(PAGE + "?" + _query(error=str(exc)), status_code=303)
    return _page(request, new_secret=secret, new_name=name)      # shown once, never stored in clear


@router.post(PAGE + "/calendar", response_class=HTMLResponse)
async def calendar_add(request: Request):
    """A new address for the birthday calendar; the address is shown once."""
    gate = _gate(request)
    if gate is not None:
        return gate
    if _off(request):
        return RedirectResponse(PAGE, status_code=303)
    form = await request.form()
    try:
        with session_scope(request.app.state.factory) as s:
            row, secret = devices.create(s, str(form.get("name") or ""), devices.ICAL)
            name = row.name
            from .. import notify
            notify.account_event(s, getattr(request.state, "user_id", None) or tenancy.owner_default(), "token",
                                 getattr(request.state, "auth_session", None) or "")
    except ValueError as exc:
        return RedirectResponse(PAGE + "?" + _query(error=str(exc)) + "#kalender", status_code=303)
    return _page(request, new_feed=secret, new_name=name)


@router.post(PAGE + "/shuttle", response_class=HTMLResponse)
async def shuttle_add(request: Request):
    """A password for a shortcut that hands files to Shuttle; shown once."""
    gate = _gate(request)
    if gate is not None:
        return gate
    if _off(request) or drop.why_not(request.app.state.config, getattr(request.state, "auth_mode", "none")) is not None:
        return RedirectResponse(PAGE, status_code=303)
    form = await request.form()
    try:
        with session_scope(request.app.state.factory) as s:
            row, secret = devices.create(s, str(form.get("name") or ""), devices.DROP)
            name = row.name
            from .. import notify
            notify.account_event(s, getattr(request.state, "user_id", None) or tenancy.owner_default(), "token",
                                 getattr(request.state, "auth_session", None) or "")
    except ValueError as exc:
        return RedirectResponse(PAGE + "?" + _query(error=str(exc)) + "#shuttle", status_code=303)
    return _page(request, new_drop=secret, new_name=name)


@router.get(PAGE + "/Shuttle.shortcut")
def shuttle_shortcut(request: Request):
    """The ready-made shortcut, in the user's language. It holds no address and no password: whoever adds
    it is asked once for the set-up code. Built and signed by tools/make_shortcut.py."""
    config = request.app.state.config
    if _off(request) or drop.why_not(config, getattr(request.state, "auth_mode", "none")) is not None:
        raise HTTPException(404)
    with session_scope(request.app.state.factory) as s:
        lang = effective_ui(s, config).language
    path = SHORTCUTS / f"shuttle-{'en' if lang == 'en' else 'de'}.shortcut"
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="application/octet-stream", filename="Shuttle.shortcut",
                        headers={"Cache-Control": "no-store"})


@router.post(PAGE + "/{token_id:int}/remove")
def device_remove(request: Request, token_id: int):
    gate = _gate(request)
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        devices.revoke(s, token_id)
    return RedirectResponse(PAGE + "?saved=1", status_code=303)


def _query(**values) -> str:
    from urllib.parse import urlencode
    return urlencode(values)
