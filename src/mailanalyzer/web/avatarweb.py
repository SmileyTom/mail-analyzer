"""Profile pictures: handing out the users' own ones.

The pictures that come with the app are static files. An own picture has its content in its
address, so a browser may keep it for good; every signed-in user may fetch it (it is shown
next to the name wherever users see each other). Nobody else gets one: the address is not
among the open ones.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from .. import avatars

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
