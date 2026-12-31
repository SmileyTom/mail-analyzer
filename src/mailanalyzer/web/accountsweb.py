"""Mailboxes set up in the app (Settings → Accounts), with connection test."""

from __future__ import annotations

import logging
import smtplib
from datetime import timedelta, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from .. import appconfig, netguard, tenancy, users
from ..colors import ACCOUNT_COLORS, PALETTE, norm_color
from ..config import PROVIDER_PRESETS, SMTP_PRESETS, AccountConfig, AppConfig, ConfigError
from ..db import session_scope
from ..models import Account, AccountRecord, Setting, utcnow
from . import authweb

log = logging.getLogger("mailanalyzer.accounts")
router = APIRouter()

PROVIDERS = [  # (preset, label, hint shown in the form)
    # alphabetical – no provider is preferred
    ("gmail", "Gmail", "App-Passwort nötig (Google-Konto → Sicherheit → Bestätigung in zwei Schritten → App-Passwörter)."),
    ("gmx", "GMX", "IMAP-Zugriff vorher im Webmail unter Einstellungen → POP3/IMAP Abruf erlauben."),
    ("icloud", "iCloud", "App-spezifisches Passwort von account.apple.com nötig."),
    ("ionos", "IONOS", "Das Passwort des Postfachs."),
    ("mailcom", "mail.com", "Die vollständige Adresse als Benutzername; IMAP ggf. in den Einstellungen freischalten."),
    ("webde", "WEB.DE", "IMAP-Zugriff vorher im Webmail unter Einstellungen → POP3/IMAP Abruf erlauben."),
    ("", "Anderer Anbieter", "Server, Port und Verschlüsselung beim Anbieter nachsehen."),
]
SEND_PRESETS = list(SMTP_PRESETS)


def _webapp():
    from . import app as webapp
    return webapp


def _live(request: Request):
    return request.app.state.live


def _gate(request: Request, next_url: str = "/settings#accounts"):
    return authweb.require_fresh(request, "settings", next_url)


def _record(request: Request, account_id: str) -> AccountRecord | None:
    with request.app.state.factory() as s:
        rec = s.get(AccountRecord, account_id)
        if rec is not None:
            s.expunge(rec)
        return rec


def _lines(text: str) -> list[str]:
    return [x.strip() for x in (text or "").replace(",", "\n").splitlines() if x.strip()]


def form_to_data(form, existing: dict | None, account_id: str) -> dict:
    """Account settings from the form, on top of what is stored (keeps
    fields the form does not show, e.g. special folders)."""
    data = dict(existing or {})
    preset = str(form.get("preset") or "")
    if preset not in PROVIDER_PRESETS:
        preset = ""
    if preset != (data.get("preset") or ""):
        data.pop("trust_boundary", None)      # comes from the new preset
    data["id"] = account_id
    data["preset"] = preset or None
    data["name"] = str(form.get("name") or "").strip() or None
    data["username"] = str(form.get("username") or "").strip()
    if preset:
        data.pop("host", None)
        data.pop("port", None)
        data["tls"] = "implicit"
    else:
        data["host"] = str(form.get("host") or "").strip() or None
        data["port"] = int(form.get("port") or 993)
        tls = str(form.get("tls") or "implicit")
        # unencrypted only where it was set before (config.yaml): the form offers no such option
        data["tls"] = tls if tls in ("implicit", "starttls") or tls == (existing or {}).get("tls") else "implicit"
    data["mode"] = "read_write" if form.get("mode") == "read_write" else "read_only"
    data["mark_read_on_open"] = form.get("mark_read_on_open") == "on"
    data["empty_trash"] = form.get("empty_trash") == "on"
    data["enabled"] = form.get("enabled") == "on"
    data["include_in_backup"] = form.get("include_in_backup") == "on"
    folders = dict(data.get("folders") or {})
    folders["exclude"] = _lines(str(form.get("exclude") or ""))
    data["folders"] = folders
    send = dict(data.get("send") or {})
    send["enabled"] = form.get("send") == "on"
    send.pop("experimental", None)
    if not send["enabled"]:
        send.pop("smtp", None)
    elif not preset:   # own server: SMTP details from the form
        send["smtp"] = {"host": str(form.get("smtp_host") or "").strip(),
                        "port": int(form.get("smtp_port") or 587),
                        "security": "tls" if form.get("smtp_security") == "tls" else "starttls"}
    elif (existing or {}).get("preset") != preset:
        send.pop("smtp", None)   # comes from the new preset
    data["send"] = send
    address = data["username"] if "@" in data["username"] else None
    identities = list(data.get("identities") or [])
    if address:
        from ..compose import one_line   # no line breaks in the From header (SR4 C-04)
        first = {"address": address, "name": one_line(str(form.get("sender_name") or ""))[:200],
                 "signature": str(form.get("signature") or "").replace("\r\n", "\n")}
        rest = [i for i in identities[1:] if i.get("address", "").lower() != address.lower()]
        data["identities"] = [first] + rest
    return data


NEW_PASSWORD = "Server oder Benutzername geändert – bitte das Passwort erneut eingeben."
ALREADY_SET_UP = "Dieses Postfach ist schon eingerichtet – du findest es in der Liste deiner Postfächer."


def _check(data: dict) -> AccountConfig:
    """Raises the validation error of a mailbox form (ValidationError)."""
    return AccountConfig.model_validate({"id": "x", **{k: v for k, v in data.items() if k not in appconfig.NOT_STORED},
                                         "source": "app"})


def _targets(data: dict) -> tuple | None:
    """Where the passwords go: (IMAP server and user, SMTP server or None) – presets resolved."""
    try:
        cfg = AccountConfig.model_validate({"id": "x", **{k: v for k, v in data.items() if k not in appconfig.NOT_STORED},
                                            "source": "app"})
    except (ValidationError, ValueError):
        return None
    smtp = cfg.send.smtp if cfg.send.enabled else None
    return ((cfg.host, cfg.port, cfg.tls, cfg.username.lower()),
            (smtp.host, smtp.port, smtp.security) if smtp else None)


def server_changed(old: dict | None, new: dict, password: str, smtp_password: str = "",
                   smtp_stored: bool = False) -> bool:
    """The stored password may only go to the server it was entered for: a
    changed server (or user name) needs it typed again – otherwise a stolen
    session could send it to any host. IMAP and SMTP are checked separately:
    a new SMTP server needs the password SMTP will use – the own SMTP password
    if one is stored, otherwise the IMAP password – typed now."""
    if old is None:
        return False
    before, after = _targets(old), _targets(new)
    if before is None or after is None:
        return not password            # cannot compare: only with a typed password
    if not password and before[0] != after[0]:
        return True
    if after[1] is not None and after[1] != before[1]:
        return not (smtp_password if smtp_stored else (password or smtp_password))
    return False


def target_error(request: Request, data: dict) -> str | None:
    """Own mail servers of users without admin rights: public addresses and
    mail ports only (presets point to the providers' servers)."""
    if authweb.is_admin(request) or netguard.private_allowed() or data.get("preset"):
        return None
    targets = [(data.get("host") or "", int(data.get("port") or 993))]
    smtp = (data.get("send") or {}).get("smtp") if (data.get("send") or {}).get("enabled") else None
    if smtp:
        targets.append((smtp.get("host") or "", int(smtp.get("port") or 587)))
    for host, port in targets:
        if not host:
            continue                    # the form check reports the missing server
        try:
            netguard.check_mail_server(host, port)
        except netguard.PrivateTarget as exc:
            return f"{exc} (interne Server nur für Admins)"
    return None


NO_SERVER = "Für diese Adresse kennt die App keinen Anbieter. Wähle „Anderer Anbieter“ und trage den IMAP-Server ein."
NO_SMTP = "Für das Senden fehlt der SMTP-Server."


def _error_text(exc: Exception) -> str:
    text = ("; ".join(e.get("msg", "").removeprefix("Value error, ") for e in exc.errors())
            if isinstance(exc, ValidationError) else str(exc))
    # the two that anybody meets who has a provider the app does not know (D8-01)
    if "either 'host' or 'preset' is required" in text:
        return NO_SERVER
    if "send.smtp (host/port) is required" in text:
        return NO_SMTP
    return text


@router.get("/settings/accounts/detect")
async def account_detect(request: Request, address: str = ""):
    """Provider/server for an e-mail address (DNS only)."""
    from ..detect import detect
    return JSONResponse(await run_in_threadpool(detect, address) or {})


@router.get("/settings/accounts/new", response_class=HTMLResponse)
def account_new(request: Request, setup: int = 0):
    gate = _gate(request, "/settings/accounts/new")
    if gate is not None:
        return gate
    return _form(request, None, {}, "", setup=bool(setup))


@router.get("/settings/accounts/{account_id}", response_class=HTMLResponse)
def account_edit(request: Request, account_id: str, error: str = "", setup: int = 0):
    gate = _gate(request, f"/settings/accounts/{account_id}")
    if gate is not None:
        return gate
    rec = _record(request, account_id)
    if rec is None:
        raise HTTPException(404, "Postfach nicht in der App angelegt")
    return _form(request, account_id, rec.data, error, has_password=bool(rec.imap_secret), setup=bool(setup))


def _form(request: Request, account_id: str | None, data: dict, error: str, has_password: bool = False,
          status_code: int = 200, setup: bool = False):
    webapp = _webapp()
    config: AppConfig = request.app.state.config
    with request.app.state.factory() as s:
        ui = webapp.effective_ui(s, config)
    ident = (data.get("identities") or [{}])[0]
    shadowed = account_id is not None and any(a.id == account_id and a.source == "file"
                                              for a in request.app.state.live.file_cfg.accounts)
    return webapp.templates.TemplateResponse(request, "account.html", {
        "ui": ui, "account_id": account_id, "data": data, "error": error,
        "has_password": has_password, "providers": PROVIDERS, "send_presets": SEND_PRESETS,
        "presets": PROVIDER_PRESETS, "ident": ident, "compose_enabled": config.compose.enabled,
        "exclude": "\n".join((data.get("folders") or {}).get("exclude") or []),
        "shadowed": shadowed,
        # new mailbox: nothing preselected – the provider is detected from the address
        "selected": (data.get("preset") or "") if (account_id or data.get("username")) else None,
        "setup": setup,
    }, status_code=status_code)


@router.post("/settings/accounts/save")
async def account_save(request: Request):
    gate = _gate(request)
    if gate is not None:
        return gate
    form = await request.form()
    account_id = str(form.get("account_id") or "")
    live = _live(request)
    password = str(form.get("password") or "")
    smtp_password = form.get("smtp_password")
    existing = _record(request, account_id) if account_id else None
    if account_id and existing is None:
        raise HTTPException(404, "Postfach nicht gefunden")
    try:
        blocked = await run_in_threadpool(target_error, request,
                                          form_to_data(form, existing.data if existing else None, account_id or "neu"))
        if blocked:
            raise ValueError(blocked)
        with session_scope(request.app.state.factory) as s:
            if not account_id:
                config = request.app.state.config
                probe = form_to_data(form, None, "neu")
                twin = appconfig.set_up_twin(s, config, probe)
                if twin is not None:
                    if _just_created(twin):   # the same form sent twice: the first one saved it
                        return _after_save(form)
                    raise ValueError(ALREADY_SET_UP)
                account_id = (appconfig.leftover_account_id(s, config, probe)
                              or appconfig.new_account_id(s, config, str(form.get("username") or "")))
            data = form_to_data(form, existing.data if existing else None, account_id)
            _check(data)      # the real problem first, not "type the password again" (SR4 C-09)
            if server_changed(existing.data if existing else None, data, password, str(smtp_password or ""),
                              smtp_stored=bool(existing and existing.smtp_secret)):
                raise ValueError(NEW_PASSWORD)
            appconfig.save_account(s, appconfig.key_for(live.file_cfg), data, password or None,
                                   None if smtp_password is None else str(smtp_password) or None)
    except (ValueError, ValidationError, ConfigError) as exc:
        data = form_to_data(form, existing.data if existing else None, account_id or "neu")
        return _form(request, account_id if existing else None, data, _error_text(exc),
                     has_password=bool(existing and existing.imap_secret), status_code=422,
                     setup=bool(form.get("setup")))
    _webapp().reload_config(request, force=True)
    return _after_save(form)


def _after_save(form) -> RedirectResponse:
    if form.get("setup"):
        return RedirectResponse("/setup?step=accounts", status_code=303)
    return RedirectResponse("/settings?" + urlencode({"saved": 1}) + "#accounts", status_code=303)


DOUBLE_SUBMIT = timedelta(minutes=2)


def _just_created(twin) -> bool:
    """Was this mailbox saved in the app a moment ago (a double click on "Save")?"""
    created = getattr(twin, "created_at", None)
    if created is None:
        return False
    if created.tzinfo is None:          # SQLite keeps no time zone
        created = created.replace(tzinfo=timezone.utc)
    return utcnow() - created < DOUBLE_SUBMIT


@router.post("/settings/accounts/{account_id}/delete")
async def account_delete(request: Request, account_id: str):
    gate = _gate(request)
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        if not appconfig.delete_account(s, account_id):
            raise HTTPException(404, "Postfach nicht gefunden")
    _webapp().reload_config(request, force=True)
    if not _set_up(request, account_id):      # config.yaml may still have a mailbox with this id
        with session_scope(request.app.state.factory) as s:
            users.tidy_removed_account(s, account_id)
    return RedirectResponse("/settings?saved=1#accounts", status_code=303)


def _set_up(request: Request, account_id: str) -> bool:
    return any(a.id == account_id for a in request.app.state.config.all_accounts)


def backup_can_purge(request: Request, s) -> bool:
    """Only the backup service has the backup folder: archives can go when it is running."""
    from ..backup import HEARTBEAT_SECONDS, STATUS_KEY
    if not request.app.state.config.backup.enabled:
        return False
    row = s.get(Setting, STATUS_KEY)      # an installation value, readable by everybody
    beat = _webapp()._parse_ts((row.value or {}).get("heartbeat_at")) if row is not None else None
    return beat is not None and utcnow() - beat < timedelta(seconds=10 * HEARTBEAT_SECONDS)


@router.post("/settings/accounts/{account_id}/purge")
async def account_purge(request: Request, account_id: str):
    """Remove a mailbox that is no longer set up for good: its rows, the mails that came only
    through it and – if asked for – its backup archives (see users.purge_account)."""
    gate = _gate(request, "/status")
    if gate is not None:
        return gate
    form = await request.form()
    if _set_up(request, account_id):
        # somebody else's mailbox answers like one that does not exist (C8-03)
        me = tenancy.user_id() or tenancy.ADMIN_ID
        if not any(a.id == account_id and (a.owner_id or tenancy.ADMIN_ID) == me
                   for a in request.app.state.config.all_accounts):
            raise HTTPException(404, "Postfach nicht gefunden")
        raise HTTPException(409, "Postfach ist noch eingerichtet")

    def work() -> int | None:
        from ..backup import PURGE_PREFIX
        with session_scope(request.app.state.factory) as s:
            acc = s.scalar(select(Account).where(Account.id == account_id))    # the user's own only
            if acc is None:
                return None
            owner = acc.owner_id
            archives = bool(form.get("archives")) and backup_can_purge(request, s)
            gone = users.purge_account(s, account_id)
            if archives:
                with tenancy.system():
                    s.merge(Setting(key=PURGE_PREFIX + account_id, value={"owner_id": owner}, updated_at=utcnow()))
            return gone

    gone = await run_in_threadpool(work)
    if gone is None:
        raise HTTPException(404, "Postfach nicht gefunden")
    from .usersweb import purge_later
    log.info("mailbox %r removed for good (%s messages)", account_id, gone)
    return RedirectResponse("/status", status_code=303, background=purge_later(request))


@router.post("/settings/accounts/{account_id}/import")
async def account_import(request: Request, account_id: str):
    """Copy an account from config.yaml (with its password) into the app."""
    gate = _gate(request)
    if gate is not None:
        return gate
    live = _live(request)
    acc = next((a for a in live.file_cfg.accounts if a.id == account_id), None)
    if acc is None:
        raise HTTPException(404, "Postfach nicht in config.yaml")
    try:
        with session_scope(request.app.state.factory) as s:
            appconfig.import_file_account(s, appconfig.key_for(live.file_cfg), acc)
    except (ValueError, ConfigError) as exc:
        return RedirectResponse("/settings?" + urlencode({"error": str(exc)}) + "#accounts", status_code=303)
    _webapp().reload_config(request, force=True)
    return RedirectResponse("/settings?" + urlencode({"saved": 1}) + "#accounts", status_code=303)


# ------------------------------------------------------------ connection test
def test_imap(cfg: AccountConfig) -> str:
    from ..worker import connect
    client = connect(cfg)
    try:
        folders = client.list_folders()
        info = client.select_folder("INBOX", readonly=True)
        return f"Anmeldung ok · {len(folders)} Ordner · {info.get(b'EXISTS', 0)} Mails im Posteingang"
    finally:
        try:
            client.logout()
        except Exception:
            pass


def test_smtp(cfg: AccountConfig) -> str:
    from ..smtp import connect
    conn = connect(cfg)
    try:
        return f"Anmeldung ok · {cfg.send.smtp.host}:{cfg.send.smtp.port}"
    finally:
        try:
            conn.quit()
        except smtplib.SMTPException:
            pass


def _short(exc: Exception) -> str:
    text = str(exc) or type(exc).__name__
    if isinstance(exc, bytes):
        text = exc.decode("utf-8", "replace")
    return text[:300]


TEST_LOGIN = "Benutzername oder Passwort stimmt nicht."
TEST_NAME = "Diesen Servernamen gibt es nicht."
TEST_TLS = "Der Server spricht auf diesem Port kein TLS. Passt die Verschlüsselung zum Port?"
TEST_CERT = "Das Zertifikat des Servers ist nicht gültig."
TEST_REACH = "Der Server ist unter diesem Namen und Port nicht erreichbar."
TEST_OTHER = "Die Anmeldung hat nicht geklappt."


def test_failure(exc: Exception) -> tuple[str, str]:
    """(one of the sentences above, what the server or the system said) – D8-02."""
    import socket
    import ssl
    raw = exc.args[0] if exc.args and isinstance(exc.args[0], bytes) else None
    said = raw.decode("utf-8", "replace") if raw is not None else (str(exc) or type(exc).__name__)
    if said.startswith(("b'", 'b"')) and said[-1] in "'\"":       # the repr of bytes inside a message
        said = said[2:-1]
    low = said.lower()
    if isinstance(exc, smtplib.SMTPAuthenticationError) or type(exc).__name__ == "LoginError" or any(
            w in low for w in ("login failed", "authenticationfailed", "authentication failed", "invalid credentials",
                               "invalid login", "bad username or password", "username and password not accepted")):
        text = TEST_LOGIN
    elif isinstance(exc, socket.gaierror):
        text = TEST_NAME
    elif isinstance(exc, ssl.SSLCertVerificationError):
        text = TEST_CERT
    elif isinstance(exc, ssl.SSLError):
        text = TEST_TLS
    elif isinstance(exc, (TimeoutError, ConnectionError, socket.timeout, smtplib.SMTPConnectError,
                          smtplib.SMTPServerDisconnected)):
        text = TEST_REACH
    elif isinstance(exc, OSError) and not isinstance(exc, smtplib.SMTPException):
        text = TEST_REACH
    else:
        text = TEST_OTHER
    return text, said[:300]


def _test_error(request: Request, exc: Exception) -> str:
    webapp = _webapp()
    text, said = test_failure(exc)
    return f"{webapp.translate(text, webapp.request_language(request))} ({said})"


@router.post("/settings/accounts/test")
async def account_test(request: Request):
    """Log in to IMAP (and SMTP) with the values in the form – nothing is saved."""
    gate = _gate(request)
    if gate is not None:
        return gate
    form = await request.form()
    account_id = str(form.get("account_id") or "")
    existing = _record(request, account_id) if account_id else None
    data = form_to_data(form, existing.data if existing else None, account_id or "test")
    password = str(form.get("password") or "")
    if server_changed(existing.data if existing else None, data, password):
        return JSONResponse({"ok": False, "imap": NEW_PASSWORD})
    blocked = await run_in_threadpool(target_error, request, data)
    if blocked:
        return JSONResponse({"ok": False, "imap": blocked})
    if not password and existing is not None:
        stored = appconfig.account_from_record(existing, appconfig.key_for(_live(request).file_cfg))
        password = stored._imap_password or ""
    if not password:
        return JSONResponse({"ok": False, "imap": "Bitte das Passwort eingeben."})
    try:
        cfg = AccountConfig.model_validate({**data, "source": "app"}).set_secrets(password)
    except ValidationError as exc:
        return JSONResponse({"ok": False, "imap": _error_text(exc)})
    cfg.timeout = 20
    cfg._public_only = not authweb.is_admin(request)   # connect to the address just checked
    result: dict = {"ok": True}
    try:
        result["imap"] = await run_in_threadpool(test_imap, cfg)
    except Exception as exc:
        result["ok"], result["imap"] = False, _test_error(request, exc)
    if cfg.send.enabled and cfg.send.smtp:
        cfg.send.smtp.timeout = 20
        try:
            result["smtp"] = await run_in_threadpool(test_smtp, cfg)
        except Exception as exc:
            result["ok"], result["smtp"] = False, _test_error(request, exc)
    return JSONResponse(result)


def _color_reply(request: Request, ok: bool, error: str = "", tab: str = "accounts"):
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse({"ok": ok, "error": error}, status_code=200 if ok else 400)
    q = {"tab": tab, **({"saved": 1} if ok else {"error": error})}
    return RedirectResponse("/settings?" + urlencode(q), status_code=303)


def _save_colors(request: Request, change) -> None:
    from ..settings import set_user_value, user_value
    with session_scope(request.app.state.factory) as s:
        value = user_value(s, ACCOUNT_COLORS)
        change(value)
        set_user_value(s, ACCOUNT_COLORS, value)


@router.post("/settings/accounts/{account_id}/color")
async def account_color(request: Request, account_id: str):
    """Colour of one mailbox (stripe in the list, dot in the sidebar)."""
    gate = _gate(request)
    if gate is not None:
        return gate
    if request.app.state.config.account(account_id) is None:
        raise HTTPException(404, "unknown account")
    form = await request.form()
    choice = str(form.get("color") or "")
    if choice == "custom":
        choice = str(form.get("custom") or "")
    try:
        color = norm_color(choice)
    except ValueError as exc:
        return _color_reply(request, False, str(exc))
    _save_colors(request, lambda v: v.__setitem__(account_id, color or ""))
    return _color_reply(request, True)


@router.post("/settings/account-colors")
async def account_colors_all(request: Request):
    """All mailboxes at once: spread the palette or remove every colour."""
    gate = _gate(request, "/settings?tab=display")
    if gate is not None:
        return gate
    form = await request.form()
    ids = [a.id for a in request.app.state.config.accounts]
    if form.get("action") == "auto":
        def change(v):
            for i, aid in enumerate(ids):
                v[aid] = PALETTE[i % len(PALETTE)]
    else:
        def change(v):
            for aid in ids:
                v[aid] = ""
    _save_colors(request, change)
    return _color_reply(request, True, tab="display")


@router.post("/settings/accounts/order")
async def account_order(request: Request):
    """The user's own order of the mailboxes: one a place up or down, or all by name."""
    gate = _gate(request)
    if gate is not None:
        return gate
    form = await request.form()
    config: AppConfig = request.app.state.config
    step, account_id = (-1, form.get("up")) if form.get("up") else (1, form.get("down"))
    if form.get("sort") != "name" and config.account(str(account_id or "")) is None:
        raise HTTPException(404, "unknown account")
    with session_scope(request.app.state.factory) as s:
        if form.get("sort") == "name":
            appconfig.sort_accounts_by_name(s, config)
        else:
            appconfig.move_account(s, config, str(account_id), step)
    _webapp().reload_config(request, force=True)
    return _color_reply(request, True)


def list_accounts(request: Request) -> list[dict]:
    """Rows for the settings page: effective accounts plus shadowed app copies."""
    config: AppConfig = request.app.state.config
    with request.app.state.factory() as s:
        app_ids = set(s.scalars(select(AccountRecord.id)))
    rows = []
    for a in config.accounts:
        rows.append({"acc": a, "source": a.source, "app_copy": a.source == "file" and a.id in app_ids})
    return rows
