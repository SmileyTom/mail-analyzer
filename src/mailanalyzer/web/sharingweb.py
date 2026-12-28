"""Address book: the page where users agree to share contacts, and the shares themselves."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .. import sharing
from ..db import session_scope
from ..i18n import t as translate
from ..models import Contact
from ..settings import effective_ui
from .contactsweb import _lang, _templates, _tr, _unknown

router = APIRouter()
PAGE = "/contacts/sharing"


def _back(**q) -> RedirectResponse:
    q = {k: v for k, v in q.items() if v not in (None, "")}
    return RedirectResponse(PAGE + ("?" + urlencode(q) if q else ""), status_code=303)


@router.get(PAGE)
def sharing_page(request: Request, saved: int = 0, error: str = ""):
    with request.app.state.factory() as s:
        ui = effective_ui(s, request.app.state.config)
        return _templates().TemplateResponse(request, "contacts_sharing.html", {
            "peers": sharing.peers(s), "saved": saved, "error": _tr(error, ui.language), "ui": ui})


@router.post(PAGE + "/link")
async def sharing_link(request: Request):
    """Ask, take a request back, say yes or no, end it."""
    form = await request.form()
    action, peer = str(form.get("action") or ""), str(form.get("peer") or "")
    if not peer.isdigit() or len(peer) > 9:
        return _back(error="Benutzer nicht gefunden")
    peer_id = int(peer)
    with session_scope(request.app.state.factory) as s:
        try:
            if action == "ask":
                sharing.ask(s, peer_id)
            elif action == "withdraw":
                sharing.withdraw(s, peer_id)
            elif action == "accept":
                sharing.accept(s, peer_id)
            elif action == "decline":
                sharing.decline(s, peer_id)
            elif action == "end":
                sharing.end(s, peer_id, keep=form.get("keep") == "on")
            elif action == "unhide":
                sharing.unhide_all(s, peer_id)
            else:
                raise sharing.ShareError("Ungültige Angabe")
        except sharing.ShareError as exc:
            s.rollback()
            return _back(error=str(exc))
    return _back(saved=1)


def _rule(data) -> tuple[str | None, bool, bool]:
    level = data.get("level") or None
    if level is not None and level not in sharing.LEVELS:
        raise sharing.ShareError("Ungültige Angabe")
    return level, data.get("with_tags") in (True, "on"), data.get("with_expectation") in (True, "on")


@router.post(PAGE + "/tags")
async def sharing_tags(request: Request):
    """Whether tags a connected user gives along become tags of mine; saved at once."""
    form = await request.form()
    as_json = "application/json" in request.headers.get("accept", "")
    peer = str(form.get("peer") or "")
    with session_scope(request.app.state.factory) as s:
        lang = _lang(request, s)
        try:
            if not peer.isdigit() or len(peer) > 9:
                raise sharing.ShareError("Benutzer nicht gefunden")
            sharing.set_take_tags(s, int(peer), form.get("take_tags") == "on")
        except sharing.ShareError as exc:
            s.rollback()
            if as_json:
                return JSONResponse({"ok": False, "error": translate(str(exc), lang)}, status_code=400)
            return _back(error=str(exc))
    return {"ok": True} if as_json else _back(saved=1)


@router.post(PAGE + "/book")
async def sharing_book(request: Request):
    """Share the whole address book with a connected user (or stop); saved at once."""
    form = await request.form()
    as_json = "application/json" in request.headers.get("accept", "")
    peer = str(form.get("peer") or "")
    with session_scope(request.app.state.factory) as s:
        lang = _lang(request, s)
        try:
            if not peer.isdigit() or len(peer) > 9:
                raise sharing.ShareError("Benutzer nicht gefunden")
            sharing.share(s, int(peer), None, *_rule(form))
        except sharing.ShareError as exc:
            s.rollback()
            if as_json:
                return JSONResponse({"ok": False, "error": translate(str(exc), lang)}, status_code=400)
            return _back(error=str(exc))
    return {"ok": True} if as_json else _back(saved=1)


@router.post("/contacts/{contact_id:int}/share")
def contact_share(request: Request, contact_id: int, payload: dict = Body(...)):
    """Share one contact with a connected user (or stop); saved at once from the contact page."""
    with session_scope(request.app.state.factory) as s:
        lang = _lang(request, s)
        c = s.get(Contact, contact_id)
        if c is None:
            raise _unknown(request, s)
        peer = payload.get("peer")
        try:
            if not isinstance(peer, int):
                raise sharing.ShareError("Benutzer nicht gefunden")
            sharing.share(s, peer, c, *_rule(payload))
        except sharing.ShareError as exc:
            s.rollback()
            return JSONResponse({"ok": False, "error": translate(str(exc), lang)}, status_code=400)
    return {"ok": True}
