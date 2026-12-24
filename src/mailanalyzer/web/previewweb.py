"""Previews of attachments: pictures as they are, PDF files in a frame of their own.

The frame that reads a PDF has no origin (sandbox without allow-same-origin): no
cookies, no access to the app. Its policy forbids every connection. The page of
the mail hands it the library and the bytes of the file as messages and gets back
nothing but numbers. The PDF is drawn as a picture: links, scripts and forms in it
do nothing.
"""

from __future__ import annotations

import base64
import hashlib
from functools import lru_cache

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from .. import preview
from ..analysis import PIPELINE_VERSION
from ..parsing import mime_parts
from . import e2eview
from .assets import STATIC

router = APIRouter()
IMAGE_CSP = "default-src 'none'; sandbox"


@lru_cache(maxsize=1)
def _frame() -> tuple[str, str]:
    script = (STATIC / "preview-frame.js").read_text(encoding="utf-8")
    style = "html,body{margin:0;background:transparent}canvas{display:block;width:100%;height:auto}"
    sha = {k: base64.b64encode(hashlib.sha256(v.encode()).digest()).decode() for k, v in (("js", script), ("css", style))}
    page = (f"<!doctype html><html><head><meta charset=utf-8><title>PDF</title><style>{style}</style></head>"
            f"<body><canvas></canvas><script>{script}</script></body></html>")
    # blob: = the library and its worker, handed over by the page of the mail
    return page, (f"default-src 'none'; script-src 'sha256-{sha['js']}' blob: 'wasm-unsafe-eval'; worker-src blob:; "
                  f"style-src 'sha256-{sha['css']}'; font-src data: blob:; img-src data: blob:; connect-src 'none'; "
                  "base-uri 'none'; form-action 'none'; frame-ancestors 'self'; sandbox allow-scripts")


@router.get("/preview/frame", response_class=HTMLResponse)
def preview_frame():
    page, csp = _frame()
    return HTMLResponse(page, headers={"Content-Security-Policy": csp, "Referrer-Policy": "no-referrer"})


@router.get("/messages/{message_id}/preview/{path}")
def message_preview(request: Request, message_id: int, path: str):
    from . import app as webapp
    with webapp._session(request) as s:
        msg = webapp._message_or_404(s, message_id)
        ui = webapp.effective_ui(s, request.app.state.config)
        light, data = webapp.light_of(s, msg, ui)
        if light.level == "red":
            raise HTTPException(403, "Bei dieser Mail zeigt die App keine Vorschau")
        try:
            raw = request.app.state.store.get(msg.sha256)
        except FileNotFoundError:
            raise HTTPException(404, "Mail nicht gefunden") from None
        decrypted = path.startswith("e")
        if decrypted:                    # a part of the decrypted mail
            raw, opened = e2eview.display_raw(s, request, msg, raw)
            if not opened.is_open:
                raise HTTPException(404, "part not found")
            path = path[1:]
    risky = risks(raw, msg, data, decrypted)
    part = next((p for p in mime_parts(raw) if p.path == path), None)
    if part is None:
        raise HTTPException(404, "part not found")
    if is_risky(risky, part):
        raise HTTPException(403, "Bei diesem Anhang zeigt die App keine Vorschau")
    body = part.payload()
    kind = preview.kind_of(body)
    if kind is None:
        raise HTTPException(415, "Diesen Anhang kann die App nicht anzeigen")
    headers = {"Content-Security-Policy": IMAGE_CSP, "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
               "Cross-Origin-Resource-Policy": "same-origin"}
    if kind == preview.PDF:             # for the script of the app only: opened directly it is a download
        return Response(body, media_type="application/octet-stream",
                        headers={**headers, "Content-Disposition": 'attachment; filename="preview.bin"'})
    return Response(body, media_type=kind, headers=headers)


def risks(raw: bytes, msg, data: dict, decrypted: bool) -> dict[str, str]:
    """Suspicious attachments: from the stored check, or checked now if that is still to come
    or only saw the encrypted mail."""
    from . import app as webapp
    if decrypted or not data or msg.analysis_version < PIPELINE_VERSION:
        return webapp._decrypted_risks(raw)
    return webapp._risky_attachments(data.get("attachments") or [])


def is_risky(risky: dict[str, str], part) -> bool:
    return f"path:{part.path}" in risky or f"name:{part.filename}" in risky


def previews(parts, risky: dict[str, str]) -> dict[str, str]:
    """{path: "image" | "pdf"} – which attachments of the open mail can be shown."""
    out = {}
    for p in parts[:50]:
        kind = None if is_risky(risky, p) else preview.kind_of(p.payload())
        if kind:
            out[p.path] = "pdf" if kind == preview.PDF else "image"
    return out
