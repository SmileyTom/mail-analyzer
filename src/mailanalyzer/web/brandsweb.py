"""Admin page "Marken-Erkennung": the admin's additions to the built-in brand lists (K57).

The built-in lists stay as they are; the admin adds domains, switches
built-in entries off, adds own brands, system addresses of mailbox providers
and sender domains without brand detection. Changes apply at once for every
user (no new analysis). Each change is recorded as an event (time, admin,
what changed); the page shows the last one.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select

from .. import brands, tenancy
from ..db import session_scope
from ..models import AppUser, Event
from .authweb import require_admin, require_fresh

router = APIRouter()


def _webapp():
    from . import app as webapp
    return webapp


def _gate(request: Request) -> Response | None:
    return require_fresh(request, "settings", "/settings/brands") or require_admin(request)


def _page(request: Request, form: dict | None = None, errors: list[str] | None = None, saved: bool = False):
    webapp = _webapp()
    with tenancy.system(), request.app.state.factory() as s:
        overlay = brands.stored(s)
        ui = webapp.effective_ui(s, request.app.state.config)
        ev = s.scalars(select(Event).where(Event.type == "brand_lists").order_by(Event.id.desc()).limit(1)).first()
        last = {"at": ev.created_at, "by": (ev.details or {}).get("by") or "?"} if ev else None
    tables = brands.build(overlay)
    rows = []
    for name in list(brands.BUILTIN) + list(tables.custom):
        rows.append({"name": name, "custom": name in tables.custom, "off": name in tables.disabled,
                     "domains": tables.brands.get(name, brands.BUILTIN.get(name, ())),
                     "added": set(tables.added.get(name, ())), "gone": tables.off.get(name, ())})
    return webapp.templates.TemplateResponse(request, "brands.html", {
        "ui": ui, "rows": rows, "form": form or brands.form_text(overlay), "errors": errors or [],
        "saved": saved, "last": last, "builtin_system": sorted(brands.BUILTIN_SYSTEM),
        "user_domains": sorted(brands.USER_DOMAINS), "patterns": sorted(brands.PATTERNS),
    }, status_code=400 if errors else 200)


@router.get("/settings/brands", response_class=HTMLResponse)
def brands_page(request: Request, saved: int = 0):
    gate = _gate(request)
    if gate is not None:
        return gate
    return _page(request, saved=bool(saved))


@router.post("/settings/brands", response_class=HTMLResponse)
async def brands_save(request: Request):
    gate = _gate(request)
    if gate is not None:
        return gate
    data = await request.form()
    form = {k: str(data.get(k, ""))[:20_000] for k in ("add", "off", "custom", "disabled", "system", "exempt")}
    overlay, errors = brands.parse_form(form)
    if errors:
        return _page(request, form=form, errors=errors)
    uid = getattr(request.state, "user_id", None)
    with tenancy.system(), session_scope(request.app.state.factory) as s:
        user = s.get(AppUser, uid) if uid else None
        brands.save(s, overlay, by=user.label if user else "admin")
    _webapp().reload_config(request, force=True)
    return RedirectResponse("/settings/brands?saved=1", status_code=303)
