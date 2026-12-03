"""About page: version, storage, diagnostics export, optional update check."""

from __future__ import annotations

import io
import json
import logging
import os
import platform
import re
import sys
import urllib.error
import urllib.request
import zipfile
from datetime import timedelta

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import func, select, text
from starlette.concurrency import run_in_threadpool

from .. import __version__, auth
from ..config import AppConfig
from ..db import session_scope
from ..models import Account, AccountRecord, Message, MessageUserState, Outgoing, Setting, SyncRun, utcnow
from ..settings import effective_ui
from . import authweb

log = logging.getLogger("mailanalyzer.about")
router = APIRouter()

UPDATE_KEY = "update_check"
REPO = os.environ.get("MA_UPDATE_REPO", "SmileyTom/mail-analyzer")
AUTHOR = "SmileyTom"
AUTHOR_URL = "https://github.com/SmileyTom"
# "Buy me a coffee" link; empty = the link is not shown
SUPPORT_URL = "https://buymeacoffee.com/smileytom"
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def _webapp():
    from . import app as webapp
    return webapp


def redact(value):
    """Remove e-mail addresses from everything that goes into a diagnostics file."""
    if isinstance(value, str):
        return _EMAIL.sub("<email>", value)
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def _version_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def _update_state(s) -> dict:
    row = s.get(Setting, UPDATE_KEY)
    return dict(row.value) if row and isinstance(row.value, dict) else {}


def fetch_latest(timeout: float = 5.0) -> str | None:
    """Tag of the newest release on GitHub. Only called when the user switched
    the update check on; sends nothing but a generic User-Agent."""
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                 headers={"User-Agent": f"mail-analyzer/{__version__}",
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:   # noqa: S310 (fixed https URL)
        return json.load(resp).get("tag_name")


def _facts(request: Request, s) -> dict:
    config: AppConfig = request.app.state.config
    secret_source = ("MA_SECRET_KEY" if os.environ.get("MA_SECRET_KEY")
                     else "data/secret.key" if os.path.exists(os.path.join(config.data_dir, "secret.key"))
                     else "–")
    try:
        migration = s.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:
        migration = None
    settings = auth.load_settings(s)
    return {
        "version": __version__,
        "python": sys.version.split()[0],
        "platform": f"{platform.system()} {platform.machine()}",
        "database": request.app.state.dialect,
        "migration": migration,
        "messages": s.scalar(select(func.count()).select_from(Message)) or 0,
        "uploads": s.scalar(select(func.count()).select_from(MessageUserState)
                            .where(MessageUserState.uploaded_at.is_not(None))) or 0,   # own uploads
        "storage_bytes": s.scalar(select(func.sum(Message.size))) or 0,
        "accounts_file": sum(1 for a in config.accounts if a.source == "file"),
        "accounts_app": sum(1 for a in config.accounts if a.source == "app"),
        "app_records": s.scalar(select(func.count()).select_from(AccountRecord)) or 0,
        "auth_level": settings.level if settings else ("basic" if os.environ.get("MA_AUTH_PASSWORD") else "none"),
        "secret_key": secret_source,
        "data_dir": config.data_dir,
        "features": {"upload": config.upload.enabled, "compose": config.compose.enabled,
                     "backup": config.backup.enabled, "analysis": config.analysis.enabled},
    }


@router.get("/about", response_class=HTMLResponse)
async def about(request: Request, checked: int = 0):
    webapp = _webapp()
    with session_scope(request.app.state.factory) as s:
        facts = _facts(request, s)
        ui = effective_ui(s, request.app.state.config)
        upd = _update_state(s)
    if upd.get("enabled"):
        # once a day; after a failed check (offline, GitHub down) again after an hour
        wait = timedelta(hours=1) if upd.get("error") else timedelta(days=1)
        stale = not upd.get("checked_at") or upd["checked_at"] < (utcnow() - wait).isoformat()
        # "check now" only from the app's own pages (a link elsewhere must not trigger requests)
        if stale or (checked and (webapp._same_origin(request) or not request.headers.get("sec-fetch-site"))):
            try:
                latest = await run_in_threadpool(fetch_latest)
                upd.update(latest=latest, error=None)
            except urllib.error.HTTPError as exc:
                if exc.code == 404:   # no release published yet – not an error
                    upd.update(latest=None, error=None)
                else:
                    upd.update(error=f"GitHub antwortet mit {exc.code}")
            except Exception as exc:
                upd.update(error=str(exc)[:200])
            upd["checked_at"] = utcnow().isoformat()
            with session_scope(request.app.state.factory) as s:
                row = s.get(Setting, UPDATE_KEY) or Setting(key=UPDATE_KEY)
                row.value, row.updated_at = upd, utcnow()
                s.add(row)
    newer = bool(upd.get("latest") and _version_tuple(upd["latest"]) > _version_tuple(__version__))
    return webapp.templates.TemplateResponse(request, "about.html", {
        "ui": ui, "f": facts, "upd": upd, "newer": newer, "repo": REPO,
        "author": AUTHOR, "author_url": AUTHOR_URL, "support_url": SUPPORT_URL,
    })


@router.post("/about/update-check")
async def update_check(request: Request):
    gate = authweb.require_fresh(request, "settings", "/about") or authweb.require_admin(request)
    if gate is not None:
        return gate
    form = await request.form()
    with session_scope(request.app.state.factory) as s:
        row = s.get(Setting, UPDATE_KEY) or Setting(key=UPDATE_KEY)
        row.value = {**(row.value or {}), "enabled": form.get("enabled") == "on", "checked_at": None}
        row.updated_at = utcnow()
        s.add(row)
    if "application/json" in request.headers.get("accept", ""):
        from fastapi.responses import JSONResponse
        return JSONResponse({"ok": True})
    return RedirectResponse("/about", status_code=303)


@router.get("/about/diagnostics")
def diagnostics(request: Request):
    """Zip for support requests: versions, settings and recent errors –
    without passwords, and with all e-mail addresses removed."""
    gate = authweb.require_fresh(request, "settings", "/about") or authweb.require_admin(request)
    if gate is not None:
        return gate
    config: AppConfig = request.app.state.config
    with session_scope(request.app.state.factory) as s:
        facts = _facts(request, s)
        facts.pop("data_dir", None)
        ui = effective_ui(s, config).model_dump()
        accounts = [{"id": "account-%d" % i, "source": a.source, "preset": a.preset, "host": a.host,
                     "port": a.port, "tls": a.tls, "mode": a.mode, "enabled": a.enabled,
                     "send": a.send.enabled, "folders": a.folders.model_dump(), "sync_interval": a.sync_interval}
                    for i, a in enumerate(config.accounts, 1)]
        ids = {a.id: "account-%d" % i for i, a in enumerate(config.accounts, 1)}
        runs = [{"account": ids.get(r.account_id, "other"), "started_at": r.started_at.isoformat(),
                 "status": r.status, "error": (r.error or "")[:500]}
                for r in s.scalars(select(SyncRun).order_by(SyncRun.id.desc()).limit(50))]
        errors = [{"account": ids.get(a.id, "other"), "error": a.last_error}
                  for a in s.scalars(select(Account).where(Account.last_error.is_not(None)))]
        outbox = dict(s.execute(select(Outgoing.state, func.count()).group_by(Outgoing.state)).all())
        backup = s.get(Setting, "backup:status")
        backup_status = {k: v for k, v in (backup.value or {}).items() if k not in ("target", "path")} if backup else {}
    payload = redact({
        "generated_at": utcnow().isoformat(), "facts": facts, "ui": ui, "accounts": accounts,
        "analysis": config.analysis.model_dump(), "compose": {"enabled": config.compose.enabled,
                                                              "undo_seconds": config.compose.undo_seconds},
        "backup": {"enabled": config.backup.enabled, "run_at": config.backup.run_at, "status": backup_status},
        "sync_runs": runs, "account_errors": errors, "outbox_states": outbox,
    })
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("diagnostics.json", json.dumps(payload, indent=2, ensure_ascii=False, default=str))
        zf.writestr("README.txt", "mail-analyzer diagnostics – no passwords, no message content, e-mail "
                                  "addresses replaced by <email>, account names replaced by account-N.\n"
                                  "Container logs are not included: docker compose logs --since 24h > logs.txt\n")
    stamp = utcnow().strftime("%Y%m%d-%H%M")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="mail-analyzer-diagnose-{stamp}.zip"'})
