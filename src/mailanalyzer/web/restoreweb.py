"""Setup wizard: read a full backup into a new, empty installation (fullrestore.py).

Only while the first setup is pending – the wizard's own protection applies (localhost or the
setup token). The steps:

1. ``POST /setup/restore`` takes the archive and its password. The file is written into the
   data folder; the password stays in this process's memory and is never stored.
2. The wizard shows what the archive is (``view``): when it was written, by which version, how
   many users, mailboxes and mails.
3. ``POST /setup/restore/run`` reads it in, in a thread. Meanwhile the database is locked, so
   every page answers with a small page of its own that reloads itself (``waiting_page``).
4. ``GET /setup/restore`` then shows the result – to the browser that started it, without a
   sign-in (the sessions of the old installation are gone, the user signs in afresh).
"""

from __future__ import annotations

import html
import logging
import os
import secrets
import shutil
import threading
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from .. import fullbackup, fullrestore, i18n, secretbox, tenancy
from ..db import plain_engine, session_scope
from ..models import utcnow

log = logging.getLogger("mailanalyzer.setup")
router = APIRouter()

UPLOAD_DIR = "restore-upload"       # in the data folder; emptied before and after
MAX_UPLOAD = 16 * 2 ** 30
COOKIE = "ma_restore"
RESULT_KEPT = 3600.0                # seconds the result page can be opened
PATH = "/setup/restore"
STEPS = {
    "check": "Das Archiv wird geprüft …",
    "schema": "Die Datenbank wird vorbereitet …",
    "tables": "Die Daten werden eingelesen …",
    "migrate": "Die Datenbank wird auf den Stand dieser Version gebracht …",
    "finish": "Die Wiederherstellung wird abgeschlossen …",
}
UNEXPECTED = "Die Wiederherstellung ist fehlgeschlagen. An der Installation wurde nichts verändert. Einzelheiten stehen im Log."
TOO_LARGE = "Die Datei ist zu groß."
NO_FILE = "Bitte ein Vollbackup auswählen und sein Passwort eingeben."


def _state(app) -> dict | None:
    return getattr(app.state, "restore", None)


def busy(app) -> bool:
    st = _state(app)
    return bool(st and st.get("state") == "running")


def pending(app) -> bool:
    return bool(getattr(app.state, "setup_pending", False))


def empty_install(app) -> bool:
    """Set up by files (a config.yaml, so the wizard never opens), but nothing in it yet: no
    login, no mails, mailboxes, contacts or drafts. That is what an installation looks like
    that was put up anew after a failure, with the old files – the one case a full backup is
    for (SR8b J8-01)."""
    from . import setupweb
    from .. import auth
    if pending(app) or setupweb.disabled() or os.environ.get("MA_AUTH_PASSWORD"):
        return False
    try:
        with app.state.factory() as s:
            if auth.load_settings(s) is not None or setupweb._state(s).get("restored_at"):
                return False        # … and never a second time after a backup was read in
        return not fullrestore.in_use(app.state.factory.kw["bind"])
    except Exception:
        log.exception("could not tell whether the installation is empty")
        return False


def open_for(request: Request) -> bool:
    """May this request read a full backup in? While the first setup is open (the middleware has
    asked for localhost or the setup token) – or into an empty installation, from the machine it
    runs on only."""
    from . import setupweb
    app = request.app
    return pending(app) or (empty_install(app) and setupweb.is_local(request))


def _mine(request: Request) -> dict | None:
    """The restore this browser started (its cookie), if there is one."""
    st = _state(request.app)
    given = request.cookies.get(COOKIE) or ""
    if st and given and secrets.compare_digest(given, st["token"]):
        return st
    return None


def _forget(app) -> None:
    st = _state(app)
    if st:
        st["password"] = None
        _remove_upload(app)
    app.state.restore = None


def _folder(app) -> Path:
    return Path(app.state.config.data_dir) / UPLOAD_DIR


def _remove_upload(app) -> None:
    folder = _folder(app)
    if folder.is_dir() and not folder.is_symlink():
        for f in folder.iterdir():
            if f.is_file() and not f.is_symlink():
                f.unlink(missing_ok=True)
        try:
            folder.rmdir()
        except OSError:
            pass


def view(request: Request) -> dict:
    """For the wizard's page: nothing yet, an archive that was found, or why it did not work."""
    st = _mine(request)
    if st is None or st.get("state") not in ("found", "failed"):
        return {"state": None, "max_gb": MAX_UPLOAD // 2 ** 30}
    header = st.get("header") or {}
    return {"state": st["state"], "error": st.get("error"), "name": st.get("name"), "size": st.get("size"),
            "created_at": header.get("created_at"), "app_version": header.get("app_version"),
            "counts": header.get("counts") or {}, "max_gb": MAX_UPLOAD // 2 ** 30,
            "has_config": fullbackup.CONFIG_FILE in (header.get("extras") or [])}


# ----------------------------------------------------------------- pages of their own
def _page(lang: str, title: str, body: str, refresh: int | None = None, status: int = 200) -> HTMLResponse:
    """A page that needs neither the database nor a signed-in user."""
    meta = f'<meta http-equiv="refresh" content="{refresh}">' if refresh else ""
    return HTMLResponse(
        f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">{meta}'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="referrer" content="no-referrer">'
        f'<title>{html.escape(title)} – mail-analyzer</title><link rel="stylesheet" href="/static/app.css"></head>'
        f'<body><main class="page setup"><h1>{html.escape(title)}</h1>{body}</main></body></html>',
        status_code=status, headers={"Cache-Control": "no-store"})


def waiting_page(request: Request) -> HTMLResponse:
    st = _state(request.app) or {}
    lang = st.get("lang", "de")
    t = lambda text, **kw: html.escape(i18n.t(text, lang, **kw))  # noqa: E731
    step = STEPS.get(st.get("phase") or "check", STEPS["check"])
    extra = ""
    if st.get("phase") == "tables" and st.get("of"):
        extra = f" {int(100 * st.get('done', 0) / st['of'])} %"
    body = (f"<p>{t(step)}{extra}</p>"
            f"<p class=\"muted\">{t('Das dauert je nach Größe einige Minuten. Diese Seite lädt sich selbst neu. Bitte die App so lange nicht neu starten.')}</p>")
    return _page(lang, i18n.t("Wiederherstellung läuft", lang), body, refresh=4)


def _result_page(st: dict) -> HTMLResponse:
    lang = st.get("lang", "de")
    t = lambda text, **kw: html.escape(i18n.t(text, lang, **kw))  # noqa: E731
    res, counts = st.get("result") or {}, (st.get("result") or {}).get("counts") or {}
    facts = [t("Stand vom {when}, geschrieben von Version {version}.", when=str(res.get("created_at") or "?")[:16].replace("T", " "),
               version=res.get("app_version") or "?"),
             t("{users} Benutzer, {mailboxes} Postfächer, {messages} Mails.", users=counts.get("users", 0),
               mailboxes=counts.get("mailboxes", 0), messages=counts.get("messages", 0))]
    settled = []
    if res.get("sends_cancelled"):
        settled.append(t("{n} Mails, die beim Schreiben des Backups auf den Versand warteten, wurden nicht gesendet. Ihre Entwürfe sind wieder offen.", n=res["sends_cancelled"]))
    if res.get("sends_uncertain"):
        settled.append(t("{n} Mails waren gerade im Versand. Ob sie angekommen sind, ist ungewiss – sie stehen im Postausgang.", n=res["sends_uncertain"]))
    if st.get("shuttle"):
        settled.append(t("{n} Übertragungen von Shuttle wurden entfernt: Ihre Dateien sind nicht Teil des Backups.", n=st["shuttle"]))
    steps = [
        t("Starte die App einmal neu (docker compose restart), damit alle Dienste mit dem wiederhergestellten Stand arbeiten."),
        t("Melde dich mit den Anmeldedaten der alten Installation an. Passkeys funktionieren nur, wenn die App wieder unter derselben Adresse läuft; Passwort, Einmalcode und Wiederherstellungscodes gehen immer."),
        t("Die App kennt wieder alle Mails. Ihre Originale – für Anhänge, Quelltext und erneute Analyse – stehen in den Archiven der Postfächer. Hole sie zurück: Status → Backup → „Originale zurückholen“. Der Backup-Ordner muss dafür eingebunden sein und vollständig auf diesem Rechner liegen."),
        t("Mails, die seit dem Backup auf dem Mailserver gelöscht wurden, erscheinen nach dem nächsten Abgleich unter „Auf Server gelöscht“."),
    ]
    if (st.get("extras") or {}).get("config"):       # before the restart: without it its mailboxes and settings are missing
        steps.insert(0, t("Die alte Installation hatte eine Konfigurationsdatei (config.yaml, unten zum Aufklappen). Lege sie vor dem Neustart wieder an ihren Platz: Postfächer und Einstellungen, die in ihr stehen, fehlen sonst."))
    env_old = (st.get("extras") or {}).get("environment") or {}
    rows = ""
    for key in sorted(env_old):
        now = os.environ.get(key)
        mark = "" if now == env_old[key] else ' class="warn-text"'
        shown = html.escape(now) if now is not None else "–"
        rows += f"<tr{mark}><td class=\"mono\">{html.escape(key)}</td><td class=\"mono\">{html.escape(env_old[key])}</td><td class=\"mono\">{shown}</td></tr>"
    body = "".join(f"<p>{f}</p>" for f in facts)
    if settled:
        body += "<ul>" + "".join(f"<li>{x}</li>" for x in settled) + "</ul>"
    body += f"<h2>{t('So geht es weiter')}</h2><ol>" + "".join(f"<li>{x}</li>" for x in steps) + "</ol>"
    if rows:
        body += (f"<h2>{t('Einstellungen der alten Umgebung')}</h2>"
                 f"<p class=\"muted\">{t('Diese Werte standen in der Umgebung der alten Installation (.env). Die App kann sie nicht selbst setzen. Abweichende Zeilen sind hervorgehoben.')}</p>"
                 f"<table class=\"grid\"><tr><th>{t('Einstellung')}</th><th>{t('alte Installation')}</th><th>{t('jetzt')}</th></tr>{rows}</table>")
    config = (st.get("extras") or {}).get("config")
    if config:
        body += (f"<details><summary>{t('config.yaml der alten Installation')}</summary>"
                 f"<pre>{html.escape(config)}</pre></details>")
    body += f"<p><a class=\"btn primary\" href=\"/login\">{t('Zur Anmeldung')}</a></p>"
    return _page(lang, i18n.t("Wiederherstellung abgeschlossen", lang), body)


# ------------------------------------------------------------------------ routes
def _back(error: str = "") -> RedirectResponse:
    from urllib.parse import urlencode
    q = {"step": "restore", **({"error": error} if error else {})}
    return RedirectResponse("/setup?" + urlencode(q), status_code=303)


@router.get(PATH, response_class=HTMLResponse)
def restore_page(request: Request):
    """The result, for the browser that started the restore; everything before is in the wizard."""
    st = _mine(request)
    if st is not None and st.get("state") == "done":
        if time.monotonic() - st.get("finished", 0) > RESULT_KEPT:
            request.app.state.restore = None
            return RedirectResponse("/", status_code=303)
        return _result_page(st)
    return RedirectResponse("/setup?step=restore" if open_for(request) else "/", status_code=303)


@router.post(PATH)
async def restore_upload(request: Request):
    app = request.app
    if not open_for(request):
        return Response(status_code=404)
    if busy(app):
        return waiting_page(request)
    form = await request.form(max_files=1, max_fields=4)
    upload, password = form.get("archive"), str(form.get("password") or "")
    if not password or not hasattr(upload, "file") or not getattr(upload, "filename", ""):
        return _back(NO_FILE)
    _forget(app)
    folder = _folder(app)
    target = folder / (secrets.token_hex(8) + ".7z")

    def save() -> int:
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o700)
        with open(target, "wb") as fh:
            shutil.copyfileobj(upload.file, fh, 1 << 20)
        os.chmod(target, 0o600)
        return target.stat().st_size

    def look() -> dict:
        engine = plain_engine(app.state.factory.kw["bind"].url)
        try:
            header = fullrestore.preview(engine, target, password)
            if fullrestore.in_use(engine):
                raise fullrestore.RestoreError(fullrestore.NOT_EMPTY)
            return header
        finally:
            engine.dispose()

    try:
        size = await run_in_threadpool(save)
        header = await run_in_threadpool(look)
    except fullbackup.FullBackupError as exc:
        _remove_upload(app)
        return _back(str(exc))
    except Exception:
        log.exception("reading the uploaded full backup failed")
        _remove_upload(app)
        return _back(UNEXPECTED)
    finally:
        await upload.close()
    from . import setupweb
    lang = setupweb.wizard_language(request)
    token = secrets.token_urlsafe(24)
    app.state.restore = {"token": token, "lang": lang, "file": target, "name": str(upload.filename)[:120],
                         "size": size, "password": password, "header": header, "state": "found"}
    resp = _back()
    resp.set_cookie(COOKIE, token, httponly=True, samesite="lax", path="/setup", max_age=int(RESULT_KEPT) * 2,
                    secure=request.url.scheme == "https")
    return resp


@router.post(PATH + "/cancel")
async def restore_cancel(request: Request):
    if not open_for(request):
        return Response(status_code=404)
    if _mine(request) is not None and not busy(request.app):
        _forget(request.app)
    resp = RedirectResponse("/setup?step=welcome", status_code=303)
    resp.delete_cookie(COOKIE, path="/setup")
    return resp


@router.post(PATH + "/run")
async def restore_run(request: Request):
    app = request.app
    if not open_for(request):
        return Response(status_code=404)
    st = _mine(request)
    if st is None or st.get("state") != "found" or not st.get("password"):
        return _back()
    st.update(state="running", phase="check", done=0, of=0, error=None)
    threading.Thread(target=_run, args=(app, st), name="restore-full", daemon=True).start()
    return RedirectResponse(PATH, status_code=303)


def _run(app, st: dict) -> None:
    def tell(step: str, done: int, of: int) -> None:
        st.update(phase=step, done=done, of=of)

    try:
        extras = fullrestore.extras(st["file"], st["password"], st["header"])
        engine = plain_engine(app.state.factory.kw["bind"].url)
        try:
            result = fullrestore.restore(engine, st["file"], st["password"], app.state.config.data_dir, utcnow(),
                                         progress=tell)
        finally:
            engine.dispose()
    except fullbackup.FullBackupError as exc:
        st.update(state="failed", error=str(exc))
        return
    except Exception:
        log.exception("reading the full backup in failed")
        st.update(state="failed", error=UNEXPECTED)
        return
    finally:
        st["password"] = None
        _remove_upload(app)
    # the installation is another one now: connections, key and configuration are taken anew
    shuttle = 0
    try:
        app.state.factory.kw["bind"].dispose()
        secretbox.clear_cache()
        live = getattr(app.state, "live", None)
        if live is not None:
            from . import app as webapp
            live.refresh(force=True)
            webapp.apply_config(app, live.get())
        from .. import drop
        store = drop.store_for(app.state.config)
        with tenancy.system(), session_scope(app.state.factory) as s:
            shuttle = drop.after_restore(s, store)
    except Exception:
        log.exception("taking over the restored installation: a restart settles the rest")
    app.state.setup_pending = False
    st.update(state="done", result=result, extras=extras, shuttle=shuttle, finished=time.monotonic())
