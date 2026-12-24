"""Newsletters: the overview, and unsubscribing from the open mail (see ..unsubscribe)."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from .. import unsubscribe as un
from ..db import session_scope
from ..models import Draft, Message

router = APIRouter()


def _webapp():
    from . import app as webapp
    return webapp


def _offer(request: Request, s, message_id: int, account: str | None) -> tuple[Message, un.Offer, bytes]:
    m = _webapp()._message_or_404(s, message_id)
    config = request.app.state.config
    try:
        raw = request.app.state.store.get(m.sha256)
    except FileNotFoundError:
        raise HTTPException(404, "Mail nicht gefunden") from None
    v, _ = _webapp().light_of(s, m, _webapp().effective_ui(s, config))
    return m, un.offer(s, m, raw, config, v, account), raw


def _way(method: str, info: un.ListInfo) -> dict:
    """Where this way leads, as the question shows it."""
    from ..textnorm import browser_host, u_label
    if method == "mail":
        return {"method": method, "host": un.mail_target(info.mailto)[0]}
    url = info.https if method == "one_click" else info.page
    host = browser_host(url)[0] or ""
    return {"method": method, "host": u_label(host), "punycode": host if "xn--" in host else "",
            **({"url": url} if method == "web" else {})}


@router.get("/messages/{message_id}/unsubscribe")
def unsubscribe_ways(request: Request, message_id: int, account: str = ""):
    webapp = _webapp()
    with request.app.state.factory() as s:
        m, offer, _ = _offer(request, s, message_id, account or None)
        lang = webapp.effective_ui(s, request.app.state.config).language
        return {"name": m.from_name or m.from_addr or "", "address": m.from_addr or "", "account": offer.account_id,
                "ways": [_way(x, offer.info) for x in offer.methods],
                "reason": webapp.translate(offer.reason or ("" if offer.methods else un.NO_WAY), lang)}


@router.post("/messages/{message_id}/unsubscribe")
def unsubscribe_do(request: Request, message_id: int, payload: dict = Body(...)):
    """Only ever after a click of the user, who saw where the request goes."""
    method = payload.get("method")
    account = payload.get("account")
    factory = request.app.state.factory
    with factory() as s:
        _, offer, raw = _offer(request, s, message_id, account if isinstance(account, str) else None)
    if method not in offer.methods:
        raise HTTPException(400, "Dieser Weg zum Abmelden steht hier nicht zur Verfügung")
    info, aid = offer.info, offer.account_id
    way = _way(method, info)
    if method == "one_click":
        error = un.post(info.https)     # no database session open meanwhile
        if error:
            with factory() as s:
                lang = _webapp().effective_ui(s, request.app.state.config).language
            return JSONResponse({"ok": False, "error": _webapp().translate(error, lang)}, status_code=502)
    draft_id = None
    with session_scope(factory) as s:
        if method == "mail":
            address, subject, text = un.mail_target(info.mailto)
            sender = un.sender_for(request.app.state.config, raw, aid)
            d = Draft(account_id=sender[0], identity=sender[1], to_addrs=address, subject=subject, body=text,
                      mode="new", state="editing", crypto="off")
            s.add(d)
            s.flush()
            draft_id = d.id
        un.record(s, aid, info.key, method, way["host"], draft_id)
    return {"ok": True, **({"draft": f"/compose/{draft_id}"} if draft_id else {})}


@router.get("/newsletters", response_class=HTMLResponse)
def newsletters_page(request: Request, sort: str = "count", q: str = "", n: int = un.PAGE):
    webapp = _webapp()
    config = request.app.state.config
    sort = "last" if sort == "last" else "count"
    n = min(max(n, un.PAGE), un.MAX_ROWS)
    q = q.replace("\x00", "").strip()[:200]

    def link(**change) -> str:
        """This page with another order or more rows; what is the default stays out of the address."""
        now = {"q": q, "sort": sort, "n": n, **change}
        args = {k: v for k, v in now.items() if v and v != {"sort": "count", "n": un.PAGE}.get(k)}
        return "/newsletters" + ("?" + urlencode(args) if args else "")
    with request.app.state.factory() as s:
        rows, total = un.overview(s, config, n, sort, q)
        names = {a.id: a.display_name for a in config.accounts}
        return webapp.templates.TemplateResponse(request, "newsletters.html", {
            "ui": webapp.effective_ui(s, config), "rows": rows, "total": total, "names": names, "sort": sort, "q": q,
            "link": link, "more": link(n=n + un.PAGE) if total > n and n < un.MAX_ROWS else "", "shown": n,
            "mails": lambda r: "/mail?" + urlencode({"view": "all", "q": un.search_query(r.key, r.account_id)}),
            "many": len(config.accounts) > 1})
