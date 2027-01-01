"""Protected subjects for the mail list, fetched in the background.

The mail list marks rows of encrypted mail whose subject is still a placeholder ("...") and
whose protected subject is not kept yet (e2eview.list_subjects). The page then asks here for a
few of them at a time: each mail is decrypted once, its subject sealed with the user's ring key
and returned. Only for users who switched this on (Settings → Encryption), and only while
their key ring is open.
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from .. import keystore
from ..models import Message
from . import e2eview

router = APIRouter()

MAX_ASKED = 200         # ids taken from one request
MAX_OPENED = 10         # mails decrypted per request; the rest is named as "later"
BUDGET_SECONDS = 5.0


def _answer(subjects: dict[int, str], later: list[int]) -> JSONResponse:
    return JSONResponse({"subjects": {str(k): v for k, v in subjects.items()}, "later": later},
                        headers={"Cache-Control": "no-store"})


@router.post("/mail/subjects")
def subjects(request: Request, payload: dict = Body(...)):
    from . import app as webapp
    from . import keysweb
    asked = payload.get("ids") if isinstance(payload, dict) else None
    ids: list[int] = []
    for value in (asked if isinstance(asked, list) else [])[:MAX_ASKED]:
        if isinstance(value, int) and not isinstance(value, bool) and value > 0 and value not in ids:
            ids.append(value)
    out: dict[int, str] = {}
    later: list[int] = []
    uid = keysweb._uid(request)
    with webapp._session(request) as s:
        if not ids or not keystore.list_subjects_on(s, uid):
            return _answer({}, [])
        key = keysweb.try_ring_key(s, request, uid)
        if key is None:
            return _answer({}, [])
        out, known = keystore.sealed_subjects(s, uid, key, ids)     # another tab may have been faster
        deadline = time.monotonic() + BUDGET_SECONDS
        opened = 0
        for mid in ids:
            if mid in known:
                continue
            if opened >= MAX_OPENED or time.monotonic() > deadline:
                later.append(mid)
                continue
            msg = s.get(Message, mid)
            if msg is None:                         # not the user's mail, or gone
                continue
            opened += 1
            subject = e2eview.open_subject(s, request, uid, key, msg)
            if subject:
                out[mid] = subject
    return _answer(out, later)
