"""The help center: overview, pages, search index and the overlay texts."""
from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from .. import __version__
from .. import help as helpdocs
from ..settings import effective_ui

router = APIRouter()
_CACHE = {"Cache-Control": "private, max-age=86400"}   # URLs carry the version


def _lang(request: Request) -> tuple[str, object]:
    with request.app.state.factory() as s:
        ui = effective_ui(s, request.app.state.config)
    return ("en" if ui.language == "en" else "de"), ui


def _page(request: Request, page_id: str | None):
    from . import app as webapp
    lang, ui = _lang(request)
    pages = helpdocs.pages(lang)
    nav = helpdocs.nav(lang)
    page = pages.get(page_id) if page_id else None
    if page_id and page is None:
        raise HTTPException(404)
    prev = nxt = None
    if page:
        flat = [p for _, _, items in nav for p in items]
        i = flat.index(page)
        prev = flat[i - 1] if i > 0 else None
        nxt = flat[i + 1] if i + 1 < len(flat) else None
    return webapp.templates.TemplateResponse(request, "help.html", {
        "ui": ui, "nav": nav, "page": page, "prev": prev, "next": nxt,
        "section_label": dict(helpdocs.SECTIONS).get(page.section, "") if page else "",
        "help_v": __version__,
    })


@router.get("/help", response_class=HTMLResponse)
def help_home(request: Request):
    return _page(request, None)


@router.get("/help/index.json")
def help_index(request: Request, l: str = "") -> Response:  # noqa: E741
    # the language named in the (cached) address, so address and content always agree (SR6 D6-07)
    lang = l if l in ("de", "en") else _lang(request)[0]
    return Response(helpdocs.index_json(lang), media_type="application/json", headers=_CACHE)


@router.get("/help/terms.json")
def help_terms(request: Request, l: str = "") -> Response:  # noqa: E741
    # the language named in the (cached) address, so address and content always agree (SR6 D6-07)
    lang = l if l in ("de", "en") else _lang(request)[0]
    return Response(helpdocs.terms_json(lang), media_type="application/json", headers=_CACHE)


@router.get("/help/shots/{name}")
def help_shot(name: str):
    m = re.fullmatch(r"([a-z0-9][a-z0-9-]{0,60})(?:\.(de|en))?\.webp", name)
    path = helpdocs.shot_file(m.group(1), m.group(2) or "") if m else None
    if path is None or path.name != name:
        raise HTTPException(404)
    return FileResponse(path, media_type="image/webp", headers=_CACHE)


@router.get("/help/{page_id}", response_class=HTMLResponse)
def help_page(request: Request, page_id: str):
    m = re.fullmatch(r"([a-z0-9][a-z0-9-]{0,60})\.md", page_id)
    if m:
        return RedirectResponse(f"/help/{m.group(1)}", status_code=301)
    return _page(request, page_id)
