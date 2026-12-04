"""Custom colour themes: the stylesheet of the chosen theme, and themes made
by the AI from a description (only checked colour values are kept)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from .. import themes
from ..db import session_scope
from ..settings import effective_ui, save_ui
from . import authweb

router = APIRouter()


def _ui(request: Request, s):
    return effective_ui(s, request.app.state.config)


@router.get("/theme.css")
def theme_css(request: Request) -> Response:
    with request.app.state.factory() as s:
        ui = _ui(request, s)
    pid = ui.palette[7:] if ui.palette.startswith("custom:") else ""
    body = "".join(themes.css(t) for t in ui.custom_themes if t["id"] == pid)
    return Response(body, media_type="text/css; charset=utf-8",
                    headers={"Cache-Control": "private, max-age=86400"})   # the URL carries a hash of this body


def _error(request: Request, text: str, status: int = 200) -> JSONResponse:
    from ..i18n import t as translate
    from .app import request_language
    return JSONResponse({"ok": False, "error": translate(text, request_language(request))}, status_code=status)


@router.post("/settings/theme/ai")
async def theme_from_description(request: Request):
    """Asks the AI for a theme; nothing is saved yet – the page shows a preview."""
    from ..assistant import AssistantError, complete
    from .assistantweb import active_provider, provider_cfg
    try:
        data = await request.json()
    except ValueError:
        data = None
    text = " ".join(str((data or {}).get("description") or "").split())[:300] if isinstance(data, dict) else ""
    if not text:
        return _error(request, "Bitte beschreibe das Thema in ein paar Worten.", 400)
    with request.app.state.factory() as s:
        p = active_provider(s)
        if p is None:
            return _error(request, "Noch kein KI-Anbieter eingerichtet.")
        cfg, lang = provider_cfg(request, p), _ui(request, s).language
    system = themes.AI_SYSTEM.replace("{lang}", "German" if lang == "de" else "English")
    try:     # only the description goes to the AI – no mail data
        answer = await run_in_threadpool(complete, cfg, system, f"<description>{text}</description>", 800)
        theme = themes.parse_ai(answer)
    except AssistantError as exc:
        return _error(request, str(exc))
    except (ValueError, TypeError):
        return _error(request, "Die KI hat kein brauchbares Thema geliefert – bitte anders beschreiben.")
    return {"ok": True, "theme": theme, "css": themes.css(theme)}


@router.post("/settings/theme/custom")
async def theme_save(request: Request):
    """Saves a previewed theme (checked again here) and switches to it."""
    gate = authweb.require_fresh(request, "settings", "/settings?tab=display")
    if gate is not None:
        return gate
    try:
        data = await request.json()
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("theme"), dict):
        return _error(request, "Ungültige Eingabe", 400)
    t = data["theme"]
    theme = themes.make(t.get("name", ""), t.get("light") or {}, t.get("dark") or {})
    config = request.app.state.config
    with session_scope(request.app.state.factory) as s:
        ui = _ui(request, s)
        rest = [x for x in ui.custom_themes if x["id"] != theme["id"]]
        if len(rest) >= themes.MAX_CUSTOM:
            return _error(request, "Höchstens fünf eigene Themen – bitte erst eines löschen.")
        save_ui(s, config, {**ui.model_dump(), "custom_themes": rest + [theme],
                            "palette": "custom:" + theme["id"]})
    return {"ok": True, "id": theme["id"]}


@router.post("/settings/theme/custom/{theme_id}/delete")
def theme_delete(request: Request, theme_id: str):
    gate = authweb.require_fresh(request, "settings", "/settings?tab=display")
    if gate is not None:
        return gate
    config = request.app.state.config
    with session_scope(request.app.state.factory) as s:
        ui = _ui(request, s)
        rest = [x for x in ui.custom_themes if x["id"] != theme_id]
        if len(rest) == len(ui.custom_themes):
            raise HTTPException(404)
        palette = "standard" if ui.palette == "custom:" + theme_id else ui.palette
        save_ui(s, config, {**ui.model_dump(), "custom_themes": rest, "palette": palette})
    return RedirectResponse("/settings?tab=display&saved=1", status_code=303)
