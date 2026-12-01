"""AI providers (Settings → AI & MCP) and the assistant page ("Ask your mail")."""

from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from .. import secretbox
from ..appconfig import key_for
from ..assistant import KINDS, AssistantError, ask, list_models
from ..db import session_scope
from ..mcptools import LEVELS, Tools
from ..models import AiProvider, McpCall, Message, utcnow
from ..settings import effective_ui
from . import authweb

router = APIRouter()
LEVEL_NAMES = {"meta": "nur Metadaten und Prüfergebnisse", "headers": "zusätzlich alle Header",
               "body": "zusätzlich der Mailtext", "full": "vollständige Mails mit Quelltext"}


def _purpose(pid: int) -> str:
    return f"ai:{pid}"


def _gate(request: Request):
    return authweb.require_fresh(request, "security", "/settings/ai")


def active_provider(s) -> AiProvider | None:
    return s.scalar(select(AiProvider).where(AiProvider.active.is_(True)).limit(1))


def _plain_key(request: Request, p: AiProvider) -> str | None:
    if not p.api_key:
        return None
    return secretbox.decrypt(key_for(request.app.state.config), p.api_key, _purpose(p.id))


# ------------------------------------------------------------- providers
@router.post("/settings/ai/providers")
async def provider_save(request: Request):
    gate = _gate(request)
    if gate is not None:
        return gate
    form = await request.form()
    kind = str(form.get("kind") or "")
    if kind not in KINDS:
        raise HTTPException(400, "unbekannter Anbieter")
    level = str(form.get("level") or "meta")
    if level not in LEVELS:
        raise HTTPException(400, "unbekannte Stufe")
    model = str(form.get("model") or "").strip()[:128] or KINDS[kind][2]
    if not model:
        return RedirectResponse("/settings/ai?error=Bitte+ein+Modell+w%C3%A4hlen", status_code=303)
    base = str(form.get("base_url") or "").strip()[:512] or KINDS[kind][1]
    if base and not base.startswith(("https://", "http://")):
        return RedirectResponse("/settings/ai?error=Adresse+muss+mit+http+beginnen", status_code=303)
    key = str(form.get("api_key") or "").strip()
    pid = int(form.get("id") or 0) or None
    with session_scope(request.app.state.factory) as s:
        p = s.get(AiProvider, pid) if pid else None
        if p is None:
            p = AiProvider(kind=kind, created_at=utcnow(), active=active_provider(s) is None)
            s.add(p)
        p.kind, p.model, p.base_url, p.level = kind, model, base or None, level
        p.name = " ".join(str(form.get("name") or "").split())[:64] or KINDS[kind][0]
        s.flush()
        if key:
            p.api_key = secretbox.encrypt(key_for(request.app.state.config), key, _purpose(p.id))
        elif form.get("clear_key") == "on":
            p.api_key = None
    return RedirectResponse("/settings/ai?saved=1#assistant", status_code=303)


@router.post("/settings/ai/providers/test")
async def provider_test(request: Request):
    """Connection test: lists the models – with a new key or the stored one."""
    gate = _gate(request)
    if gate is not None:
        return JSONResponse({"ok": False, "error": "Bitte erneut anmelden"}, status_code=401)
    form = await request.form()
    kind = str(form.get("kind") or "")
    if kind not in KINDS:
        return JSONResponse({"ok": False, "error": "unbekannter Anbieter"}, status_code=400)
    cfg = {"kind": kind, "base_url": str(form.get("base_url") or "").strip() or KINDS[kind][1],
           "api_key": str(form.get("api_key") or "").strip() or None}
    pid = int(form.get("id") or 0) or None
    if not cfg["api_key"] and pid:
        with request.app.state.factory() as s:
            p = s.get(AiProvider, pid)
            cfg["api_key"] = _plain_key(request, p) if p else None
    try:
        models = await run_in_threadpool(list_models, cfg)
    except AssistantError as exc:
        return JSONResponse({"ok": False, "error": str(exc)})
    return {"ok": True, "models": models[:300]}


@router.post("/settings/ai/providers/{pid:int}/activate")
def provider_activate(request: Request, pid: int):
    gate = _gate(request)
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        for p in s.scalars(select(AiProvider)):
            p.active = p.id == pid
    return RedirectResponse("/settings/ai?saved=1#assistant", status_code=303)


@router.post("/settings/ai/providers/{pid:int}/delete")
def provider_delete(request: Request, pid: int):
    gate = _gate(request)
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        p = s.get(AiProvider, pid)
        if p is not None:
            s.delete(p)
    return RedirectResponse("/settings/ai?saved=1#assistant", status_code=303)


# ------------------------------------------------------------- assistant
def _page(request: Request, **extra):
    from . import app as webapp
    with request.app.state.factory() as s:
        p = active_provider(s)
        ui = effective_ui(s, request.app.state.config)
        provider = {"name": p.name, "model": p.model, "level": p.level, "local": p.kind in ("ollama",)} if p else None
    return webapp.templates.TemplateResponse(request, "assistant.html", {"ui": ui, "provider": provider,
                                                                         "level_names": LEVEL_NAMES, **extra})


@router.get("/assistant", response_class=HTMLResponse)
def assistant_page(request: Request):
    return _page(request, question="", answer=None, error="", messages=[])


@router.post("/assistant", response_class=HTMLResponse)
async def assistant_ask(request: Request):
    form = await request.form()
    question = str(form.get("question") or "").strip()[:4000]
    factory = request.app.state.factory
    with factory() as s:
        p = active_provider(s)
        if p is None:
            return _page(request, question=question, answer=None, error="Noch kein KI-Anbieter eingerichtet.",
                         messages=[])
        cfg = {"kind": p.kind, "base_url": p.base_url, "model": p.model, "api_key": _plain_key(request, p)}
        level, caller = p.level, f"Assistent · {p.name}"[:64]
    tools = Tools(factory, request.app.state.config, request.app.state.store, level,
                  str(request.base_url).rstrip("/"))

    def log_call(tool, args, status, count, started, error):
        with session_scope(factory) as s:
            s.add(McpCall(at=utcnow(), caller=caller, tool=tool, arguments={k: (v[:200] if isinstance(v, str) else v)
                                                                            for k, v in args.items()},
                          status=status, result_count=count, duration_ms=int((time.monotonic() - started) * 1000),
                          error=(error or "")[:500] or None))

    try:
        answer = await run_in_threadpool(ask, cfg, question, tools, log_call)
    except AssistantError as exc:
        return _page(request, question=question, answer=None, error=str(exc), messages=[])
    with factory() as s:
        msgs = [m for m in (s.get(Message, i) for i in answer.message_ids[:30]) if m is not None]
        for m in msgs:
            s.expunge(m)
    return _page(request, question=question, answer=answer, error="", messages=msgs)
