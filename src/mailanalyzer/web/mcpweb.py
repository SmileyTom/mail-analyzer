"""MCP over HTTP (POST /mcp) and the "AI & MCP" settings page."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
import time
from datetime import timedelta, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from .. import auth
from ..db import session_scope
from ..mcpserver import MAX_BATCH, McpServer, _error
from ..mcptools import LEVELS, save_settings as save_mcp, settings as mcp_settings
from ..assistant import KINDS
from .assistantweb import active_provider, is_own
from ..models import AiProvider, ApiToken, AppUser, McpCall, utcnow
from ..settings import effective_ui
from . import authweb

router = APIRouter()

RATE_PER_MINUTE = 120
_PARSE_ERROR = object()
_calls: dict[int, list[float]] = {}
_calls_lock = threading.Lock()
LEVEL_LABELS = {
    "meta": "Nur Metadaten und Prüfergebnisse (Absender, Betreff, Datum, Ampel, DKIM/SPF/DMARC, Auffälligkeiten)",
    "headers": "Zusätzlich alle Header",
    "body": "Zusätzlich der Text der Mails",
    "full": "Vollständige Mails inklusive Header und Quelltext (.eml)",
}


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _rate_ok(token_id: int, cost: int = 1) -> bool:
    """``cost``: messages in the request – every entry of a batch counts."""
    now = time.monotonic()
    with _calls_lock:
        recent = [t for t in _calls.get(token_id, []) if now - t < 60]
        if len(recent) + cost > RATE_PER_MINUTE:
            _calls[token_id] = recent
            return False
        recent.extend([now] * cost)
        _calls[token_id] = recent
        return True


def _aware(d):
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)   # SQLite drops the zone


def _token_for(request: Request) -> tuple[ApiToken | None, str]:
    """The access key of the request, or None and why: missing, unknown,
    revoked, expired, disabled."""
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer ") or not header[7:].strip():
        return None, "missing"
    digest = _hash(header[7:].strip())
    with session_scope(request.app.state.factory) as s:
        tok = s.scalar(select(ApiToken).where(ApiToken.token_hash == digest, ApiToken.scope == "mcp"))
        if tok is None:
            return None, "unknown"
        if tok.revoked_at is not None:
            return None, "revoked"
        if tok.expires_at and _aware(tok.expires_at) < utcnow():
            return None, "expired"
        owner = s.get(AppUser, tok.owner_id)
        if owner is None or owner.disabled_at is not None:
            return None, "disabled"
        if not tok.last_used_at or utcnow() - _aware(tok.last_used_at) > timedelta(minutes=1):
            tok.last_used_at = utcnow()
            s.flush()
        s.expunge(tok)
        return tok, ""


REFUSED = {"missing": "missing access key", "unknown": "invalid access key",
           "revoked": "access key revoked", "expired": "access key expired",
           "disabled": "access key's user is disabled"}


# ---------------------------------------------------------------- endpoint
@router.post("/mcp")
async def mcp_endpoint(request: Request):
    from . import app as webapp
    # own counter: a client with an old key must not lock the browser login out
    key = "mcp:" + webapp.client_ip(request)
    now = time.monotonic()
    tok, why = await run_in_threadpool(_token_for, request)
    if tok is None:
        # a valid key always works – wrong keys from the same address (another client,
        # or somebody guessing 256-bit keys) cannot lock it out
        if webapp._blocked(key, now):
            return Response("Too many failed attempts", status_code=429, headers={"Retry-After": "900"})
        if why == "unknown":    # only guessing counts – a revoked or expired key is no attack
            webapp._record_failure(key, now)
        return JSONResponse({"error": REFUSED[why]}, status_code=401,
                            headers={"WWW-Authenticate": 'Bearer realm="mail-analyzer"'})
    try:
        msg = json.loads(await request.body())
    except (json.JSONDecodeError, UnicodeDecodeError):
        msg = _PARSE_ERROR
    cost = min(len(msg), MAX_BATCH) if isinstance(msg, list) and msg else 1
    if not _rate_ok(tok.id, cost):
        return JSONResponse({"error": "rate limit"}, status_code=429, headers={"Retry-After": "60"})
    if msg is _PARSE_ERROR:
        return JSONResponse(_error(None, -32700, "Parse error"), status_code=400)
    server = McpServer(request.app.state.factory, lambda: request.app.state.config, request.app.state.store,
                       base_url=str(request.base_url).rstrip("/"), caller=tok.name, token_id=tok.id,
                       owner_id=tok.owner_id)
    reply = await run_in_threadpool(server.handle, msg)
    if reply is None:            # notifications and responses: accepted, nothing to say
        return Response(status_code=202)
    return JSONResponse(reply)


@router.get("/mcp")
@router.delete("/mcp")
def mcp_other():
    # no server-initiated stream and no sessions: plain request/response only
    return Response(status_code=405, headers={"Allow": "POST"})


# ----------------------------------------------------------- settings page
def _page(request: Request, new_token: str | None = None, saved: int = 0, error: str = ""):
    from . import app as webapp
    with session_scope(request.app.state.factory) as s:
        st = mcp_settings(s)
        tokens = list(s.scalars(select(ApiToken).where(ApiToken.revoked_at.is_(None), ApiToken.scope == "mcp")
                                .order_by(ApiToken.id)))
        calls = list(s.scalars(select(McpCall).order_by(McpCall.id.desc()).limit(50)))
        providers = list(s.scalars(select(AiProvider).order_by(AiProvider.id)))
        active = active_provider(s)
        mine = {pr.id for pr in providers if is_own(pr)}
        ui = effective_ui(s, request.app.state.config)
        for x in tokens + calls + providers:
            s.expunge(x)
    service = "app" if os.environ.get("MA_ROLE", "all") == "all" else "web"
    return webapp.templates.TemplateResponse(request, "settings_ai.html", {
        "ui": ui, "st": st, "levels": LEVELS, "level_labels": LEVEL_LABELS, "tokens": tokens, "calls": calls,
        "new_token": new_token, "saved": saved, "error": error,
        "endpoint": str(request.base_url).rstrip("/") + "/mcp", "service": service,
        "providers": providers, "active_id": active.id if active else None, "mine": mine,
        "kinds": KINDS, **_usage_ctx(request),
    })


def _usage_ctx(request: Request) -> dict:
    from sqlalchemy import func

    from ..models import AiUsage
    from .assistantweb import call_limits, per_day, shared_per_day, shared_usage_by_user, usage_today
    with request.app.state.factory() as s:
        rows = s.execute(select(AiUsage.day, func.sum(AiUsage.requests), func.sum(AiUsage.chars_in),
                                func.sum(AiUsage.chars_out)).group_by(AiUsage.day)
                         .order_by(AiUsage.day.desc()).limit(7)).all()
        admin = authweb.is_admin(request)
        return {"per_day": per_day(s), "used_today": usage_today(s), "usage_days": rows,
                "shared_per_day": shared_per_day(s), "shared_used_today": usage_today(s, shared_only=True),
                "shared_usage": shared_usage_by_user(s) if admin else [],
                "call_limits": call_limits(s)}


def _gate(request: Request):
    return authweb.require_fresh(request, "security", "/settings/ai")


@router.get("/settings/ai", response_class=HTMLResponse)
def ai_settings(request: Request, saved: int = 0, error: str = ""):
    gate = _gate(request)
    if gate is not None:
        return gate
    return _page(request, saved=saved, error=error)


@router.post("/settings/ai")
async def ai_settings_save(request: Request):
    gate = _gate(request)
    if gate is not None:
        return gate
    form = await request.form()
    level = str(form.get("level") or "meta")
    if level not in LEVELS:
        raise HTTPException(400, "unknown level")
    enabled = form.get("enabled") == "on"
    with session_scope(request.app.state.factory) as s:
        system = None
        if authweb.admin_here(request):
            # one user: one switch; several: the admin also decides for the installation
            system = (form.get("system") == "on") if auth.multi_user(s) else (enabled or mcp_settings(s)["system"])
        save_mcp(s, enabled, level, form.get("allow_tags") == "on", system)
    if "application/json" in request.headers.get("accept", ""):
        return {"ok": True}
    return RedirectResponse("/settings/ai?saved=1", status_code=303)


@router.post("/settings/ai/tokens", response_class=HTMLResponse)
async def ai_token_create(request: Request):
    gate = _gate(request)
    if gate is not None:
        return gate
    form = await request.form()
    name = " ".join(str(form.get("name") or "").split())[:64] or "KI-Programm"
    token = "ma_" + secrets.token_urlsafe(32)
    with session_scope(request.app.state.factory) as s:
        s.add(ApiToken(name=name, token_hash=_hash(token), prefix=token[:10], scope="mcp", created_at=utcnow()))
        from .. import notify, tenancy
        notify.account_event(s, getattr(request.state, "user_id", None) or tenancy.owner_default(), "token",
                             getattr(request.state, "auth_session", None) or "")
    return _page(request, new_token=token)   # shown once, never stored in clear


@router.post("/settings/ai/tokens/{token_id:int}/revoke")
def ai_token_revoke(request: Request, token_id: int):
    gate = _gate(request)
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        tok = s.get(ApiToken, token_id)
        if tok is not None and tok.revoked_at is None and tok.scope == "mcp":
            tok.revoked_at = utcnow()
    return RedirectResponse("/settings/ai?saved=1", status_code=303)


@router.post("/settings/ai/log/clear")
def ai_log_clear(request: Request):
    gate = _gate(request)
    if gate is not None:
        return gate
    from sqlalchemy import delete
    with session_scope(request.app.state.factory) as s:
        s.execute(delete(McpCall))
    return RedirectResponse("/settings/ai?saved=1", status_code=303)
