"""Profile pictures: handing out the users' own ones, and the page where a user chooses.

The pictures that come with the app are static files. An own picture has its content in its
address, so a browser may keep it for good; every signed-in user may fetch it (it is shown
next to the name wherever users see each other). Nobody else gets one: the address is not
among the open ones.
"""
from __future__ import annotations

import threading
from urllib.parse import urlencode

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from .. import avatars
from ..db import session_scope
from ..models import AppUser, UserAvatar
from ..settings import effective_ui
from . import authweb

router = APIRouter()

_PARTS = {"full": "data", "still": "still", "thumb": "thumb"}


@router.get("/avatar/u/{sha}")
def own_picture(request: Request, sha: str, s: str = "thumb"):
    if getattr(request.state, "user_id", None) is None:      # only for somebody who is signed in
        raise HTTPException(404)
    with request.app.state.factory() as db:
        row = avatars.find(db, sha)
        if row is None:
            raise HTTPException(404)
        data = getattr(row, _PARTS.get(s, "thumb"))
    # the address changes with the picture: the browser may keep it for good, but only this user's browser
    return Response(data, media_type="image/webp", headers={
        "Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'"})


# ------------------------------------------------------------ the profile page
PAGE = "/settings/profile"


def _me(request: Request) -> int:
    """Profiles belong to people who sign in: without sign-in protection there is nowhere a
    picture would be shown, and the page is not there."""
    uid = getattr(request.state, "user_id", None)
    if getattr(request.state, "auth_mode", "none") != "session" or not uid:
        raise HTTPException(404)
    return uid


def _back(**q) -> RedirectResponse:
    return RedirectResponse(PAGE + ("?" + urlencode(q) if q else ""), status_code=303)


@router.get(PAGE, response_class=HTMLResponse)
def profile_page(request: Request, saved: int = 0, error: str = ""):
    from . import app as webapp
    uid = _me(request)
    with request.app.state.factory() as s:
        ui = effective_ui(s, request.app.state.config)
        user = s.get(AppUser, uid)
        if user is None:
            raise HTTPException(404)
        mine = avatars.view_of(user, webapp.static_url)
        own = s.get(UserAvatar, uid) if mine["kind"] == "upload" else None
        mine["animated"] = bool(own.animated) if own is not None else mine["animated"]
        return webapp.templates.TemplateResponse(request, "settings_profile.html", {
            "ui": ui, "saved": saved, "error": avatars.ERRORS.get(error, ""), "mine": mine,
            "gallery": avatars.gallery(webapp.static_url), "username": user.username,
            "display_name": user.display_name, "heic": avatars.reads_heic(),
            "max_mb": avatars.MAX_BYTES // 1_000_000,
        })


PICTURE_SLOTS = threading.BoundedSemaphore(2)


@router.post(PAGE + "/avatar")
def profile_avatar(request: Request, choice: str = Form(""), file: UploadFile | None = File(None)):
    """One of the pictures that come along (``choice`` = its key), the initials (``choice`` = "none"),
    or an own picture from a file. Not a coroutine: drawing a picture takes a moment."""
    uid = _me(request)
    gate = authweb.require_fresh(request, "settings", PAGE)
    if gate is not None:
        return gate
    raw = file.file.read(avatars.MAX_BYTES + 1) if file is not None and file.filename else None
    with session_scope(request.app.state.factory) as s:
        user = s.get(AppUser, uid)
        if user is None:
            raise HTTPException(404)
        try:
            if raw is not None:
                with PICTURE_SLOTS:             # drawing a large picture takes memory
                    avatars.set_upload(s, user, raw)
            elif choice == "none":
                avatars.clear(s, user)
            else:
                avatars.set_builtin(s, user, choice)
        except avatars.AvatarError as exc:
            s.rollback()
            return _back(error=exc.code)
    return _back(saved=1)


@router.post(PAGE + "/name")
def profile_name(request: Request, display_name: str = Form("")):
    """The name others see. Empty: the user name."""
    uid = _me(request)
    gate = authweb.require_fresh(request, "settings", PAGE)
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        user = s.get(AppUser, uid)
        if user is None:
            raise HTTPException(404)
        user.display_name = " ".join(display_name.split())[:128]
    return _back(saved=1)
