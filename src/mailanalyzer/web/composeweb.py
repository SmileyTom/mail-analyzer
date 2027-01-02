"""Web side of writing and sending: editor, drafts, attachments, outbox."""

from __future__ import annotations

import logging
from datetime import timedelta, timezone

from fastapi import APIRouter, Body, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import delete, exists, func, or_, select
from starlette.concurrency import run_in_threadpool

from .. import compose, drop
from ..config import AppConfig
from ..cryptosend import CryptoError
from ..db import session_scope
from ..i18n import t as translate
from ..models import Draft, DraftAttachment, Message, Outgoing, utcnow
from ..outbox import Outbox, SendRejected
from ..settings import compose_limits
from . import authweb

log = logging.getLogger("mailanalyzer.compose")
router = APIRouter()

OPEN_STATES = ("queued", "sending", "failed", "uncertain")


def _webapp():
    from . import app as webapp
    return webapp


def _config(request: Request) -> AppConfig:
    return request.app.state.config


def enabled(config: AppConfig) -> bool:
    return bool(config.sending_accounts)


def _require(request: Request) -> AppConfig:
    config = _config(request)
    if not enabled(config):
        raise HTTPException(404, "Senden ist nicht eingerichtet")
    return config


def outbox(request: Request) -> Outbox:
    box = getattr(request.app.state, "outbox", None)
    if box is None:
        state = request.app.state
        box = Outbox(state.config, state.factory, state.store, state.actions.pool)
        state.outbox = box
    return box


def _lang(request: Request, s) -> str:
    return _webapp().effective_ui(s, _config(request)).language


def identities(config: AppConfig) -> list[dict]:
    out = []
    for acc in config.sending_accounts:
        for ident in acc.identities:
            label = f"{ident.name} <{ident.address}>" if ident.name else ident.address
            out.append({"value": f"{acc.id}|{ident.address}", "label": label, "account": acc.id,
                        "account_name": acc.display_name, "identity": ident})
    return out


def _resolve_identity(config: AppConfig, value: str):
    account_id, _, address = (value or "").partition("|")
    acc = config.account(account_id)
    if acc is None or acc not in config.sending_accounts:
        return None, None
    ident = acc.identity(address)
    return (acc, ident) if ident else (None, None)


def _default_identity(config: AppConfig, hint: str | None, account_id: str | None) -> dict:
    ids = identities(config)
    if hint:
        hit = next((i for i in ids if i["identity"].address.lower() == hint.lower()), None)
        if hit:
            return hit
    if account_id:
        hit = next((i for i in ids if i["account"] == account_id), None)
        if hit:
            return hit
    return ids[0]


def _draft_or_404(s, draft_id: int) -> Draft:
    d = s.get(Draft, draft_id)
    if d is None:
        raise HTTPException(404, "Entwurf nicht gefunden")
    return d


# ---------------------------------------------------------------- new draft
def compose_token(request: Request) -> str:
    """Goes with the app's own links to /compose: a link or image elsewhere – on
    another website or inside a mail – does not know it and cannot create
    drafts (bound to the login session and the installation's key)."""
    import hashlib
    import hmac

    from .. import auth
    from ..appconfig import key_for
    try:
        key = key_for(request.app.state.config)
    except Exception:
        key = b"mail-analyzer-compose"
    cookie = request.cookies.get(auth.COOKIE, "")
    return hmac.new(key, f"compose:{cookie}".encode(), hashlib.sha256).hexdigest()[:20]


@router.get("/compose")
def compose_new(request: Request, reply: int | None = None, reply_all: int | None = None,
                forward: int | None = None, mode: str = "forward", account: str = "", to: str = "",
                t: str = ""):
    import hmac
    from urllib.parse import urlencode
    config = _require(request)
    store = request.app.state.store
    token = compose_token(request)
    fetch_site = request.headers.get("sec-fetch-site")
    if not hmac.compare_digest(t, token) or (fetch_site and fetch_site not in ("same-origin", "none")):
        # not from one of the app's own buttons: ask first
        with request.app.state.factory() as s:
            ui = _webapp().effective_ui(s, config)
        query = [(k, v) for k, v in request.query_params.multi_items() if k != "t"] + [("t", token)]
        return _webapp().templates.TemplateResponse(request, "confirm_get.html", {
            "ui": ui, "title": "Neue Mail schreiben?", "url": request.url.path + "?" + urlencode(query)})
    with session_scope(request.app.state.factory) as s:
        lang = _lang(request, s)
        ref_id = reply or reply_all or forward
        ref = s.get(Message, ref_id) if ref_id else None
        if ref_id and ref is None:
            raise HTTPException(404, "Mail nicht gefunden")
        kind = "reply" if reply else "reply_all" if reply_all else (
            mode if mode in compose.FORWARD_MODES else "forward") if forward else "new"
        pre = compose.Prefill(to=to[:2000])
        ref_account = None
        crypto = "auto"
        if ref is not None:
            raw = store.get(ref.sha256)
            from . import e2eview
            raw, opened = e2eview.display_raw(s, request, ref, raw)   # quote the decrypted text
            if opened.is_open:
                crypto = "encrypt"      # an answer to an encrypted mail stays encrypted
            pre = (compose.reply_prefill(raw, kind, compose.own_addresses(config), lang)
                   if kind in compose.REPLY_MODES else compose.forward_prefill(raw, kind, lang))
            loc = next((l for l in ref.locations if l.removed_at is None), None)
            ref_account = loc.folder.account_id if loc else None
        ident = _default_identity(config, pre.identity_hint, account or ref_account)
        sig = ident["identity"].signature.strip("\n")
        body = pre.body
        if sig:
            body = "\n\n" + sig + "\n" + (pre.body if pre.body.strip() else "")
        plan = _initial_plan(s, config, ref, raw if ref is not None else None, kind)
        ref_id = ref.id if ref else None
        account_id, identity = ident["account"], ident["identity"].address
    # the quote is cleaned outside any database session: a big original never
    # holds a connection while it is cleaned (SR6 phase 1)
    body_html = _build_initial_html(plan, raw if ref_id else None, kind, lang, sig)
    with session_scope(request.app.state.factory) as s:
        d = Draft(account_id=account_id, identity=identity, to_addrs=pre.to,
                  cc_addrs=pre.cc, bcc_addrs="", subject=pre.subject, body=body, mode=kind,
                  body_html=body_html,
                  ref_message_id=ref_id, in_reply_to=pre.in_reply_to,
                  references=pre.references, state="editing", crypto=crypto)
        s.add(d)
        s.flush()
        for name, ctype, data in pre.attachments:
            s.add(DraftAttachment(draft_id=d.id, filename=name[:255], content_type=ctype[:128],
                                  size=len(data), data=data))
        draft_id = d.id
    return RedirectResponse(f"/compose/{draft_id}", status_code=303)


def _initial_plan(s, config: AppConfig, ref: Message | None, raw: bytes | None, kind: str) -> bool | None:
    """What the database decides for the start of a draft: None = plain text
    (the user's setting, Display → Writing), else whether the original is
    rated red (then quoted as text only)."""
    from .. import composehtml
    ui = _webapp().effective_ui(s, config)
    if raw is None or kind == "forward_attachment":
        fmt = ui.compose_format
    else:
        fmt = ui.reply_format
    if fmt == "original":
        fmt = "html" if raw is not None and composehtml.original_html(raw) is not None else "plain"
    if fmt != "html":
        return None
    return ref is not None and _is_red(s, ref, ui)


def _build_initial_html(red: bool | None, raw: bytes | None, kind: str, lang: str, sig: str) -> str | None:
    """The formatted start itself – no database needed. An original too long
    for the editor is quoted as shortened text."""
    from .. import composehtml
    if red is None:
        return None
    top = "<p><br></p>" + (composehtml.from_text(sig) if sig else "")
    if raw is None or kind not in compose.REPLY_MODES + ("forward", "forward_attachments"):
        return composehtml.clean(top)
    block = composehtml.quote if kind in compose.REPLY_MODES else composehtml.forward_block
    # as HTML, as text, then as text shortened until it fits
    tries = [(red, None)] + ([] if red else [(True, None)]) + [
        (True, n) for n in (composehtml.MAX_HTML // 2, composehtml.MAX_HTML // 4, composehtml.MAX_HTML // 8)]
    for text_only, cut in tries:
        try:
            return composehtml.clean(top + block(raw, lang, text_only=text_only, cut=cut))
        except composehtml.HtmlTooLarge:
            continue
    return composehtml.clean(top)


def _is_red(s, ref: Message, ui) -> bool:
    """Red as in the message view (with the look-alike sender check), not only
    as in the list – such mail is quoted as text (SR4 B4-05)."""
    from ..analysis import PIPELINE_VERSION, latest_results
    from ..verdict import level_for_list, verdict
    if level_for_list(ref, ui.simple_strict) == "red":
        return True
    ind = latest_results(s, ref.id).get("indicators")
    data = ind.result if ind is not None and isinstance(ind.result, dict) else {}
    return verdict(s, ref, data.get("findings") or [], pending=ref.analysis_version < PIPELINE_VERSION,
                   strict=ui.simple_strict, known_senders=True).level == "red"


def draft_version(d: Draft) -> str:
    """Changes with every save; an editor that loaded an older state cannot
    overwrite a newer one (SR4 E4-09)."""
    dt = d.updated_at
    if dt is None:
        return "0"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return str(int(dt.timestamp() * 1_000_000))


def _limits(request: Request, s, config: AppConfig):
    """The limits for attachments as an admin set them – also remembered for the check of the
    size of a request, which runs before any database is asked."""
    lim = compose_limits(s, config)
    request.app.state.attach_mb = lim.max_attachment_mb
    return lim


def _attachment_list(s, draft_id: int) -> list[dict]:
    rows = s.execute(select(DraftAttachment.id, DraftAttachment.filename, DraftAttachment.content_type,
                            DraftAttachment.size).where(DraftAttachment.draft_id == draft_id)
                     .order_by(DraftAttachment.id)).all()
    return [{"id": r.id, "filename": r.filename, "content_type": r.content_type, "size": r.size,
             "size_label": _webapp().fmt_size(r.size)} for r in rows]


SHUTTLE_ONLY_USERS = ("Per Shuttle gehen Dateien nur, wenn alle Empfänger Benutzer dieser Installation sind. "
                      "Sende die Dateien in einer eigenen Mail nur an die Benutzer hier.")
# In Shuttle every receiver sees who else got the transfer – a hidden recipient would show there
# (SR8b G8-11). With one in Bcc the files travel in the mail.
SHUTTLE_NOT_WITH_BCC = ("Mit einem Empfänger in Bcc reisen Dateien als Anhang: In Shuttle sähen die anderen "
                        "Empfänger, wer die Sendung noch bekommen hat.")
TOO_LARGE_WITH_BCC = "Die Dateien sind zusammen zu groß für eine Mail. " + SHUTTLE_NOT_WITH_BCC
TOO_LARGE_FOR_MAIL = "Die Dateien sind zusammen zu groß für eine Mail. Sende sie per Shuttle oder entferne Dateien."
TOO_LARGE_OUTSIDE = "Die Dateien sind zusammen zu groß für eine Mail. " + SHUTTLE_ONLY_USERS


def _shuttle_on(request: Request, config: AppConfig) -> bool:
    return drop.why_not(config, getattr(request.state, "auth_mode", "none")) is None


def _addresses(*texts: str) -> list[str] | None:
    """The addresses of the recipients typed so far. None while one of them is no address."""
    out: list[str] = []
    for text in texts:
        good, bad = compose.parse_addresses(text or "")
        if bad:
            return None
        out += [a for _, a in good]
    return out


def _hidden(to: str, cc: str, bcc: str) -> bool:
    """Is somebody in Bcc who is not also in To or Cc (as the mail will be sent)?"""
    shown = {a.lower() for a in _addresses(to, cc) or []}
    return any(a.lower() not in shown for a in _addresses(bcc) or [])


def _via(s, d: Draft, allowed: bool, large: bool) -> str:
    """How the files of this mail travel: what was chosen for it, else what the user's
    setting says. Never by Shuttle where that is not possible."""
    if not allowed:
        return "attach"
    if d.via in ("attach", "shuttle"):
        return d.via
    mode = drop.prefs(s)["mode"]
    return "shuttle" if mode == "always" or (mode == "large" and large) else "attach"


def _shuttle_files(transfer) -> list[dict]:
    fmt = _webapp().fmt_size
    return [{"token": f.token, "filename": f.name, "size": f.size, "size_label": fmt(f.size),
             "ready": f.state == "ready", "received": f.received, "chunks": f.chunks}
            for f in (transfer.files if transfer is not None else [])]


def _shuttle_state(request: Request, s, config: AppConfig, d: Draft, addresses: list[str] | None,
                   hidden: bool = False) -> dict | None:
    """What the editor needs to know about Shuttle for this draft. None: no Shuttle here."""
    if not _shuttle_on(request, config):
        return None
    lang = _lang(request, s)
    transfer = drop.for_draft(s, config, d.drop_token)
    users = drop.users_for(config, addresses) if addresses and not hidden else None
    lim = drop.limits(s, config)
    return {"allowed": users is not None, "recipients": bool(addresses),
            "why": "" if users is not None or not addresses else translate(
                SHUTTLE_NOT_WITH_BCC if hidden else SHUTTLE_ONLY_USERS, lang),
            "via": _via(s, d, users is not None, transfer is not None and bool(transfer.files)),
            "mode": drop.prefs(s)["mode"], "days": lim["days"],
            "day": d.drop_days if d.drop_days in lim["days"] else lim["default_days"],
            "token": transfer.token if transfer is not None else None, "files": _shuttle_files(transfer),
            "attachments": _attachment_list(s, d.id), "max_file": lim["max_file"], "blocked": lim["blocked"]}


@router.post("/compose/{draft_id}/shuttle")
def compose_shuttle(request: Request, draft_id: int, payload: dict = Body(default_factory=dict)):
    """Shuttle for this draft: whether the files can travel that way to the recipients typed
    so far, and how they will. ``via`` and ``days`` choose it for this mail; ``open`` makes
    the transfer the files are uploaded into. None of it counts as an edit of the draft."""
    config = _require(request)
    try:
        with session_scope(request.app.state.factory) as s:
            d = _draft_or_404(s, draft_id)
            if not _shuttle_on(request, config):
                return {"shuttle": None}
            if d.state == "editing":
                if payload.get("via") in ("attach", "shuttle"):
                    d.via = payload["via"]
                if "days" in payload:
                    try:
                        d.drop_days = drop._days(config, payload.get("days"))
                    except drop.DropError:
                        d.drop_days = None
                if payload.get("open"):
                    d.drop_token = drop.for_draft(s, config, d.drop_token, make=True).token
            given = [str(payload.get(k) or "")[:20_000] for k in ("to", "cc", "bcc")] if "to" in payload \
                else [d.to_addrs, d.cc_addrs, d.bcc_addrs]
            return {"shuttle": _shuttle_state(request, s, config, d, _addresses(*given), _hidden(*given))}
    except drop.DropError as exc:
        return JSONResponse({"error": drop.message(exc, _lang_plain(request))}, status_code=400)


def _lang_plain(request: Request) -> str:
    return _webapp().request_language(request)


def _forget_after_commit(request: Request, s, ids: list[str]) -> None:
    """Pieces of files no row points to any more leave the store once that is committed."""
    if not ids:
        return
    from sqlalchemy import event
    store = drop.store_for(_config(request))

    def gone(_session):
        for store_id in ids:
            store.remove(store_id)
    event.listen(s, "after_commit", gone, once=True)


def _drop_transfer(request: Request, s, d: Draft) -> None:
    """The draft goes: so do the files that waited in Shuttle for it."""
    if not d.drop_token:
        return
    try:
        row = drop.for_draft(s, _config(request), d.drop_token)
        if row is not None:
            _forget_after_commit(request, s, drop.remove(s, row.token))
    except drop.DropError:
        pass
    d.drop_token = None


@router.get("/compose/{draft_id}", response_class=HTMLResponse)
def compose_page(request: Request, draft_id: int):
    from .. import composehtml
    config = _require(request)
    webapp = _webapp()
    with session_scope(request.app.state.factory) as s:
        d = _draft_or_404(s, draft_id)
        ref = s.get(Message, d.ref_message_id) if d.ref_message_id else None
        pending = s.scalar(select(Outgoing).where(Outgoing.draft_id == d.id, Outgoing.state == "queued")
                           .order_by(Outgoing.id.desc()))
        try:
            body_html = composehtml.clean(d.body_html) if d.body_html else None
        except composehtml.HtmlTooLarge:     # older drafts: open as text instead of failing (SR4 C-05)
            body_html = None
        left = 0
        if pending is not None:       # reloaded within the undo period: the rest of it
            due = pending.send_after.replace(tzinfo=pending.send_after.tzinfo or timezone.utc)
            left = max(0, round((due - utcnow()).total_seconds()))
        return webapp.templates.TemplateResponse(request, "compose.html", {
            "ui": webapp.effective_ui(s, config), "d": d, "ref": ref, "version": draft_version(d),
            "identities": identities(config), "current_identity": f"{d.account_id}|{d.identity}",
            "body_html": body_html,
            "attachments": _attachment_list(s, d.id), "limits": _limits(request, s, config),
            "shuttle": _shuttle_state(request, s, config, d, _addresses(d.to_addrs, d.cc_addrs, d.bcc_addrs),
                                      _hidden(d.to_addrs, d.cc_addrs, d.bcc_addrs)),
            "undo_seconds": config.compose.undo_seconds, "autosave": config.compose.draft_autosave_seconds,
            "pending": pending, "pending_left": left, "crypto_on": _crypto_on(s), "smime_on": _smime_on(s),
            "may_plain": _may_plain(s),
        })


STALE_DRAFT = ("Dieser Entwurf wurde inzwischen anderswo gespeichert (anderes Fenster oder vor dem Neuladen). "
               "Bitte die Seite neu laden.")
TRUNCATED_FORWARD = ("Von dieser Mail ist nur der Kopf gespeichert (sie war zu groß) – weiterleiten mit "
                     "Anhängen geht nicht. Bitte im Mailprogramm weiterleiten.")
BAD_IDENTITY = "Absender nicht erlaubt – nur Adressen der eingerichteten Postfächer"


def _preclean(payload: dict) -> dict:
    """The payload with its formatted text already cleaned – done before a database
    session is opened, so slow cleaning never holds a pooled connection (SR6 C6-01).
    Raises HtmlTooLarge (a ValueError)."""
    if "body_html" not in payload:
        return payload
    from .. import composehtml
    value = payload.get("body_html")
    return {**payload, "body_html": composehtml.clean(str(value)) if value else None, "_cleaned": True}


def _apply(d: Draft, payload: dict, config: AppConfig) -> None:
    """Raises ValueError for a sender identity that is not one of the user's own."""
    if "identity" in payload:
        value = str(payload.get("identity") or "")
        acc, ident = _resolve_identity(config, value)
        if ident is None:
            raise ValueError(BAD_IDENTITY)
        d.account_id, d.identity = acc.id, ident.address
    for key, attr, limit in (("to", "to_addrs", 20_000), ("cc", "cc_addrs", 20_000),
                             ("bcc", "bcc_addrs", 20_000), ("subject", "subject", 2_000),
                             ("body", "body", 2_000_000)):
        if key in payload:
            setattr(d, attr, str(payload.get(key) or "")[:limit])
    if "body_html" in payload:   # formatted text from the editor; empty = plain text
        from .. import composehtml
        value = payload.get("body_html")
        if payload.get("_cleaned"):
            d.body_html = value
        else:
            d.body_html = composehtml.clean(str(value)) if value else None   # HtmlTooLarge is a ValueError
    if "crypto" in payload:
        from ..cryptosend import MODES
        value = str(payload.get("crypto") or "auto")
        d.crypto = value if value in MODES else "auto"
    if d.body_html and ("body" in payload or "body_html" in payload):
        from .. import composehtml   # the text part always matches the formatted one (SR4 C-10)
        d.body = composehtml.to_text(d.body_html)[:2_000_000]
    d.updated_at = utcnow()


@router.post("/compose/{draft_id}/save")
def compose_save(request: Request, draft_id: int, payload: dict = Body(...)):
    _require(request)
    try:
        payload = _preclean(payload)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    with session_scope(request.app.state.factory) as s:
        d = _draft_or_404(s, draft_id)
        if d.state != "editing":
            return JSONResponse({"error": translate("Mail wird gerade gesendet", _lang(request, s))}, status_code=409)
        if payload.get("version") and str(payload["version"]) != draft_version(d):
            return JSONResponse({"error": translate(STALE_DRAFT, _lang(request, s)), "stale": True}, status_code=409)
        try:
            _apply(d, payload, _config(request))
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return {"saved_at": d.updated_at.astimezone().strftime("%H:%M:%S"), "version": draft_version(d)}


@router.post("/compose/{draft_id}/attachments")
async def compose_attach(request: Request, draft_id: int, files: list[UploadFile] = File(...)):
    config = _require(request)
    with session_scope(request.app.state.factory) as s:
        lim = _limits(request, s, config)
        budget = int(lim.max_attachment_mb * 1024 * 1024)
        d = _draft_or_404(s, draft_id)
        if d.state != "editing":
            return JSONResponse({"error": "Mail wird gerade gesendet"}, status_code=409)
        used = s.scalar(select(func.coalesce(func.sum(DraftAttachment.size), 0))
                        .where(DraftAttachment.draft_id == draft_id)) or 0
        count = s.scalar(select(func.count()).select_from(DraftAttachment)
                         .where(DraftAttachment.draft_id == draft_id)) or 0
        for f in files:
            if count >= lim.max_attachments:
                return JSONResponse({"error": f"Höchstens {lim.max_attachments} Anhänge"}, status_code=413)
            data = await f.read(budget - used + 1)
            if used + len(data) > budget:
                return JSONResponse({"error": f"Anhänge zusammen größer als {lim.max_attachment_mb:g} MB"},
                                    status_code=413)
            name = (f.filename or "anhang").replace("/", "_").replace("\\", "_")[:255]
            s.add(DraftAttachment(draft_id=draft_id, filename=name,
                                  content_type=(f.content_type or "application/octet-stream")[:128],
                                  size=len(data), data=data))
            used += len(data)
            count += 1
        s.flush()
        return {"attachments": _attachment_list(s, draft_id)}


@router.post("/compose/{draft_id}/attachments/{att_id}/delete")
def compose_detach(request: Request, draft_id: int, att_id: int):
    _require(request)
    with session_scope(request.app.state.factory) as s:
        d = _draft_or_404(s, draft_id)
        if d.state != "editing":
            return JSONResponse({"error": "Mail wird gerade gesendet"}, status_code=409)
        s.execute(delete(DraftAttachment).where(DraftAttachment.id == att_id,
                                                DraftAttachment.draft_id == draft_id))
        return {"attachments": _attachment_list(s, draft_id)}


@router.post("/compose/{draft_id}/delete")
def compose_delete(request: Request, draft_id: int):
    _require(request)
    form = "application/json" not in request.headers.get("accept", "")    # the form in the drafts view
    with session_scope(request.app.state.factory) as s:
        d = s.get(Draft, draft_id)
        problem = ("Entwurf nicht gefunden", 404) if d is None else \
            ("Mail wird gerade gesendet", 409) if d.state != "editing" else None
        if problem is None:
            _drop_transfer(request, s, d)
            s.execute(delete(DraftAttachment).where(DraftAttachment.draft_id == draft_id))
            s.delete(d)
    if form:      # a page, not raw JSON – also for a draft gone in another tab (SR5 C5-06)
        return RedirectResponse("/mail?" + _q(view="drafts", error=problem[0] if problem else ""),
                                status_code=303)
    if problem:
        return JSONResponse({"error": problem[0]}, status_code=problem[1])
    return {"ok": True}


@router.get("/compose-contacts")
def compose_contacts(request: Request, q: str = ""):
    _require(request)
    with request.app.state.factory() as s:
        return {"suggestions": compose.suggestions(s, q[:100])}


@router.post("/compose-check")
def compose_check(request: Request, payload: dict = Body(...)):
    """The recipients entered so far: which are unusable, which look like a known one?"""
    config = _require(request)
    given = payload.get("addresses")
    tokens = [str(a)[:1000] for a in given[:200]] if isinstance(given, list) else []
    with request.app.state.factory() as s:
        lang = _lang(request, s)
        rows = compose.check_addresses(s, config.compose, tokens)
        from .. import contactphoto
        photos = contactphoto.by_address(s, [(r["address"] or "").lower() for r in rows])
    return {"addresses": [{
        "photo": photos.get((r["address"] or "").lower(), ""),       # the picture of the contact, for the card
        "text": r["text"], "problem": translate(r["problem"], lang) if r["problem"] else "",
        "warning": f"{translate(r['warning']['text'], lang)}: {r['warning']['detail']}" if r["warning"] else ""}
        for r in rows]}


# --------------------------------------------------------------------- send
def _send(request: Request, draft_id: int, payload: dict):
    config = _config(request)
    store = request.app.state.store
    box = outbox(request)
    try:
        payload = _preclean(payload)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    with session_scope(request.app.state.factory) as s:
        lang = _lang(request, s)

        applied = False      # what was typed is stored: the editor needs the new version to go on

        def err(text: str, status: int = 400, **extra):
            if applied:
                extra["version"] = draft_version(d)
            return JSONResponse({"error": translate(text, lang), **extra}, status_code=status)

        d = _draft_or_404(s, draft_id)
        if d.state != "editing":
            return err("Mail wird gerade gesendet", 409)
        # an editor that shows an older state never sends it (SR5 C5-04)
        if payload.get("version") and str(payload["version"]) != draft_version(d):
            return err(STALE_DRAFT, 409, stale=True)
        try:
            _apply(d, payload, config)
        except ValueError as exc:
            return err(str(exc))
        applied = True
        acc, ident = _resolve_identity(config, f"{d.account_id}|{d.identity}")
        if ident is None:
            return err(BAD_IDENTITY)
        to, e1 = compose.parse_addresses(d.to_addrs)
        cc, e2 = compose.parse_addresses(d.cc_addrs)
        bcc, e3 = compose.parse_addresses(d.bcc_addrs)
        bad = e1 + e2 + e3
        if bad:
            return err("Ungültige Adresse: " + ", ".join(bad[:5]))
        rcpts = [a for _, a in to + cc + bcc]
        if not rcpts:
            return err("Kein Empfänger angegeben")
        if len({r.lower() for r in rcpts}) != len(rcpts):
            seen, uniq_cc, uniq_bcc = {a.lower() for _, a in to}, [], []
            for n, a in cc:
                if a.lower() not in seen:
                    seen.add(a.lower())
                    uniq_cc.append((n, a))
            for n, a in bcc:
                if a.lower() not in seen:
                    seen.add(a.lower())
                    uniq_bcc.append((n, a))
            cc, bcc = uniq_cc, uniq_bcc
            rcpts = [a for _, a in to + cc + bcc]
        atts = list(s.scalars(select(DraftAttachment).where(DraftAttachment.draft_id == d.id)
                              .order_by(DraftAttachment.id)))
        ref = s.get(Message, d.ref_message_id) if d.ref_message_id else None
        ref_raw = store.get(ref.sha256) if ref is not None else None
        if ref is not None and ref.truncated and d.mode in ("forward_attachment", "forward_attachments"):
            # only the header section is stored (too large): the recipient would get a stub
            return err(TRUNCATED_FORWARD)
        # Files that wait in Shuttle for this draft, and how all files of the mail travel
        transfer = drop.for_draft(s, config, d.drop_token) if d.drop_token and _shuttle_on(request, config) else None
        held = list(transfer.files) if transfer is not None else []
        users = drop.users_for(config, rcpts) if (atts or held) and not bcc and _shuttle_on(request, config) else None
        by_shuttle = bool(atts or held) and _via(s, d, users is not None, bool(held)) == "shuttle"
        if held and any(f.state != "ready" for f in held):
            return err("Noch sind nicht alle Dateien vollständig hochgeladen.")
        if held and not by_shuttle:
            lim = compose_limits(s, config)
            if (sum(a.size for a in atts) + sum(f.size for f in held) > lim.max_attachment_mb * 1024 * 1024
                    or len(atts) + len(held) > lim.max_attachments):
                return err(TOO_LARGE_WITH_BCC if bcc else TOO_LARGE_OUTSIDE if users is None else TOO_LARGE_FOR_MAIL)
        if not payload.get("confirm"):
            warns = compose.warnings(s, config.compose, rcpts=rcpts, to_cc_count=len(to) + len(cc),
                                     subject=d.subject, body=d.body, has_attachments=bool(atts or held),
                                     mode=d.mode, ref=ref, ref_raw=ref_raw)
            if warns:
                for w in warns:
                    w["text"] = translate(w["text"], lang)
                return JSONResponse({"warnings": warns, "version": draft_version(d)}, status_code=409)
        body, html, days = d.body, d.body_html or None, None
        if held and not by_shuttle:
            # back into the mail: they fit (checked above)
            try:
                store = drop.store_for(config)
                for f in held:
                    s.add(DraftAttachment(draft_id=d.id, filename=f.name[:255], content_type=f.mime or "application/octet-stream",
                                          size=f.size, data=drop.content(config, store, f)))
                _forget_after_commit(request, s, drop.remove(s, transfer.token))
            except drop.DropError as exc:
                s.rollback()
                applied = False
                return err(drop.message(exc, lang))
            d.drop_token = None
            s.flush()
            atts = list(s.scalars(select(DraftAttachment).where(DraftAttachment.draft_id == d.id)
                                  .order_by(DraftAttachment.id)))
        elif by_shuttle:
            # the mail carries a note about the files and a link, not the files
            from . import dropweb
            try:
                if transfer is None:
                    transfer = drop.for_draft(s, config, None, make=True)
                    d.drop_token = transfer.token
                days = drop._days(config, d.drop_days)
            except drop.DropError as exc:
                return err(drop.message(exc, lang))
            listed = ([{"name": f.name, "size": f.size} for f in held]
                      + [{"name": drop.clean_name(a.filename), "size": a.size} for a in atts])
            note, note_html = drop.mail_block(
                lang, listed, utcnow() + timedelta(days=days),
                f"{dropweb.link_base(request, s)}/shuttle/t/{transfer.token}", _webapp().fmt_size,
                config.site.name, names=drop.prefs(s)["names"])
            body = (body or "").rstrip("\n") + "\n" + note
            html = (html + note_html) if html else None
        try:
            box.check_limits(s, acc.id, rcpts, [] if by_shuttle else [a.size for a in atts])
            built = compose.build(
                ident, to, cc, bcc, d.subject, body, in_reply_to=d.in_reply_to, references=d.references,
                attachments=[] if by_shuttle else [(a.filename, a.content_type, a.data) for a in atts],
                forward_raw=ref_raw if d.mode == "forward_attachment" else None,
                x_mailer=config.compose.x_mailer, html=html)
        except (SendRejected, compose.ComposeError) as exc:
            return err(str(exc))
        try:
            built = _protect(request, s, d, ident, built, bool(bcc))
        except CryptoError as exc:
            kind = exc.args[1] if len(exc.args) > 1 else ""
            text = translate(exc.args[0], lang) + (": " + exc.args[2] if len(exc.args) > 2 else "")
            return JSONResponse({"error": text, "version": draft_version(d), **({"unlock": "/settings/encryption#unlock"} if kind == "locked" else {})},
                                status_code=409 if kind == "locked" else 400)
        flag = ("answered" if d.mode in compose.REPLY_MODES else
                "forwarded" if d.mode in compose.FORWARD_MODES else None)
        if by_shuttle:
            # only now, with the mail ready to go: the attachments become files of the transfer,
            # and the transfer goes to the users among the recipients
            try:
                store = drop.store_for(config)
                for a in atts:
                    drop.take(s, config, store, transfer, a.filename, a.data)
                s.execute(delete(DraftAttachment).where(DraftAttachment.draft_id == d.id))
                drop.release(s, config, transfer, users, days)
            except drop.DropError as exc:
                s.rollback()
                applied = False
                return err(drop.message(exc, lang))
        try:
            row = box.enqueue(s, acc.id, built, draft_id=d.id, ref_message_id=d.ref_message_id, ref_flag=flag)
        except SendRejected as exc:          # the same draft is already on its way (SR5 C5-02)
            s.rollback()
            applied = False
            return err(str(exc), 409)
        s.flush()
        if by_shuttle:
            drop.set_mail(s, transfer.token, row.header_message_id)
        wait = (row.send_after.replace(tzinfo=row.send_after.tzinfo or timezone.utc) - box.clock()).total_seconds()
        return {"outgoing_id": row.id, "version": draft_version(d), "undo_seconds": max(0, round(wait)),     # what was stored
                "send_after": row.send_after.astimezone(timezone.utc).isoformat()}


def _crypto_on(s) -> bool:
    from .. import keystore
    return keystore.load_policy(s).enabled


def _may_plain(s) -> bool:
    """The admin lets users send a mail without encryption ("off" and "sign only" offered)."""
    from .. import keystore
    return keystore.load_policy(s).allow_plain_per_mail


def _smime_on(s) -> bool:
    """The writer has an S/MIME certificate (then "sign with S/MIME" is offered)."""
    from .. import keystore, tenancy
    uid = tenancy.user_id()
    return bool(uid and keystore.active_keys(s, uid, kind="smime"))


def _crypto_plan(request: Request, s, d: Draft, ident_address: str, rcpts: list[str], has_bcc: bool):
    from .. import cryptosend, keystore, tenancy
    from . import keysweb
    policy = keystore.load_policy(s)
    uid = tenancy.user_id()
    own = cryptosend.own_key(s, uid, ident_address) if policy.enabled and uid else None
    smime = (cryptosend.own_smime(s, uid, ident_address)
             if policy.enabled and uid and d.crypto == "smime" else None)
    key = keysweb.try_ring_key(s, request, uid) if own is not None or smime is not None else None
    confirmed = keystore.user_prefs(s, uid)["confirmed"] if policy.enabled and uid else {}
    p = cryptosend.plan(s, request.app.state.store, policy, d.crypto or "auto", ident_address, rcpts, has_bcc,
                        own is not None, key is not None, smime is not None,
                        auto_off=keystore.auto_off(s, uid, ident_address, policy), confirmed=confirmed)
    return p, policy, uid, (smime if p.action == "smime" else own), key


def _protect(request: Request, s, d: Draft, ident, built, has_bcc: bool):
    """Encrypt or sign the built mail as planned; add the Autocrypt header."""
    import dataclasses

    from .. import cryptosend, keystore
    p, policy, uid, own, key = _crypto_plan(request, s, d, ident.address, built.rcpts, has_bcc)
    data = built.data
    if policy.enabled and policy.autocrypt and own is not None and own.kind == "pgp":
        data = cryptosend.add_header(data, cryptosend.autocrypt_header(ident.address, own.public_data,
                                                                       policy.auto_encrypt))
    if p.action in ("encrypt", "sign", "smime"):
        if p.action == "encrypt" and not p.possible:
            raise CryptoError("Verschlüsselt senden geht nicht – für diese Empfänger fehlt ein Schlüssel",
                              "missing", ", ".join(p.missing[:10]))
        if p.action == "smime" and not p.possible:
            raise CryptoError(p.reason)
        if key is None:
            raise CryptoError("Deine Schlüssel sind gesperrt – bitte unter Einstellungen → Verschlüsselung "
                              "entsperren.", "locked")
        try:
            secret = keystore.secret_of(s, uid, key, own)
            if p.action == "encrypt":
                # with the keys of other programs the recipients – and the sender – marked "also mine" (B1)
                to = [k.data for k in p.keys.values()] + [e for k in p.keys.values() for e in k.extra]
                to += keystore.own_extras(s, uid, ident.address)
                data = cryptosend.encrypt_mail(data, to, own.public_data, secret, policy.protect_subject)
                if policy.protect_subject:
                    # the outbox keeps what the mail shows outside, not the protected subject (SR7 C3)
                    return dataclasses.replace(built, data=data, subject=cryptosend.HIDDEN_SUBJECT)
            elif p.action == "smime":
                data = cryptosend.smime_sign_mail(data, own.public_data, secret)
            else:
                data = cryptosend.sign_mail(data, secret)
        except (keystore.KeystoreError, cryptosend.pgpcrypt.PgpError, ValueError) as exc:
            log.warning("mail not encrypted: %s", exc)
            raise CryptoError("Verschlüsseln fehlgeschlagen – die Mail wurde nicht gesendet.") from exc
    return dataclasses.replace(built, data=data)


@router.post("/compose/{draft_id}/crypto")
def compose_crypto(request: Request, draft_id: int, payload: dict = Body(...)):
    """While writing: will the mail be encrypted, and for whom is a key missing?"""
    config = _require(request)
    with session_scope(request.app.state.factory) as s:
        lang = _lang(request, s)
        d = _draft_or_404(s, draft_id)
        if "crypto" in payload:
            from ..cryptosend import MODES
            value = str(payload.get("crypto") or "auto")
            d.crypto = value if value in MODES else "auto"
        acc, ident = _resolve_identity(config, str(payload.get("identity") or f"{d.account_id}|{d.identity}"))
        if ident is None:
            return JSONResponse({"error": translate(BAD_IDENTITY, lang)}, status_code=400)
        addrs = []
        for key in ("to", "cc", "bcc"):
            items, _bad = compose.parse_addresses(str(payload.get(key, getattr(d, key + "_addrs")) or "")[:20_000])
            addrs += [a for _, a in items]
        has_bcc = bool(compose.parse_addresses(str(payload.get("bcc", d.bcc_addrs) or ""))[0])
        p, policy, uid, *_ = _crypto_plan(request, s, d, ident.address, addrs[:100], has_bcc)
        later: list[str] = []
        # only when the mail may be encrypted: "do not encrypt" asks no one for keys.
        # First the recipient's own domain (Web Key Directory, R7-B4), then keys.openpgp.org.
        wants = policy.enabled and uid and d.crypto in ("auto", "encrypt")
        if wants and p.missing and config.checks.wkd:
            from .. import cryptosend
            looked = cryptosend.wkd_lookup(s, uid, p.missing[:20])
            if any(v == "ok" for v in looked.values()):
                p, policy, uid, *_ = _crypto_plan(request, s, d, ident.address, addrs[:100], has_bcc)
            later = [a for a, v in looked.items() if v == "later" and a in p.missing]
        if wants and policy.keyserver and p.missing:
            from .. import cryptosend
            looked = cryptosend.keyserver_lookup(s, uid, p.missing[:20])
            later = list(dict.fromkeys(later + [a for a, v in looked.items() if v == "later"]))
            if any(v == "ok" for v in looked.values()):
                p, policy, uid, *_ = _crypto_plan(request, s, d, ident.address, addrs[:100], has_bcc)
        return {"enabled": policy.enabled, "mode": d.crypto, "action": p.action, "possible": p.possible,
                "missing": p.missing[:20], "locked": p.locked, "enforced": p.enforced,
                "may_plain": policy.allow_plain_per_mail, "bcc": has_bcc,
                "sources": {a: k.source for a, k in p.keys.items()},
                "trust": {a: k.trust for a, k in p.keys.items()},
                "later": later[:20],
                "reason": translate(p.reason, lang) if p.reason else ""}


@router.post("/compose/{draft_id}/send")
async def compose_send(request: Request, draft_id: int, payload: dict = Body(...)):
    _require(request)
    gate = authweb.require_fresh(request, "send", f"/compose/{draft_id}")
    if gate is not None:
        # keep what was typed before sending the user to the login
        await run_in_threadpool(_save_only, request, draft_id, payload)
        return gate
    return await run_in_threadpool(_send, request, draft_id, payload)


def _save_only(request: Request, draft_id: int, payload: dict) -> None:
    try:
        payload = _preclean(payload)
    except ValueError:
        return
    with session_scope(request.app.state.factory) as s:
        d = s.get(Draft, draft_id)
        if d is not None and d.state == "editing":
            try:
                _apply(d, payload, _config(request))
            except ValueError:
                pass


@router.post("/compose/testmail")
async def compose_testmail(request: Request):
    """Send a short test mail to the identity itself – to check DKIM/SPF/DMARC
    of one's own outgoing mail once it arrives."""
    config = _require(request)
    form = await request.form()
    gate = authweb.require_fresh(request, "send", "/settings")
    if gate is not None:
        return gate
    acc, ident = _resolve_identity(config, str(form.get("identity") or ""))
    if ident is None:
        raise HTTPException(400, "unbekannte Identität")
    box = outbox(request)
    now = utcnow().astimezone()
    try:
        with session_scope(request.app.state.factory) as s:
            box.check_limits(s, acc.id, [ident.address], [])
            built = compose.build(
                ident, [("", ident.address)], [], [], f"mail-analyzer Testmail {now:%Y-%m-%d %H:%M}",
                "Testmail von mail-analyzer.\n\nSobald sie im Posteingang ist, zeigen die Tabs "
                "„Authentifizierung“ und „Route“, wie der Provider die eigene Mail signiert "
                "(DKIM, SPF, DMARC-Alignment).\n", x_mailer=config.compose.x_mailer)
            box.enqueue(s, acc.id, built, kind="test", delay=0)
    except SendRejected as exc:
        return RedirectResponse("/outbox?" + _q(error=str(exc)), status_code=303)
    return RedirectResponse("/outbox?" + _q(saved="test"), status_code=303)


def _q(**params) -> str:
    from urllib.parse import urlencode
    return urlencode({k: v for k, v in params.items() if v})


# ------------------------------------------------------------------- outbox
@router.get("/outbox/{outgoing_id}")
def outbox_state(request: Request, outgoing_id: int):
    with request.app.state.factory() as s:
        row = s.get(Outgoing, outgoing_id)
        if row is None:
            raise HTTPException(404, "not found")
        return {"id": row.id, "state": row.state, "error": row.last_error, "append": row.append_state}


@router.post("/outbox/{outgoing_id}/{action}")
def outbox_action(request: Request, outgoing_id: int, action: str):
    _require(request)
    box = outbox(request)
    wants_json = "application/json" in request.headers.get("accept", "")
    if action == "cancel":
        draft = box.cancel(outgoing_id)
        if draft is not None and draft > 0:       # files that went by Shuttle wait for the draft again
            with session_scope(request.app.state.factory) as s:
                d = s.get(Draft, draft)
                if d is not None and d.drop_token:
                    drop.recall(s, d.drop_token)
        if not wants_json:
            return _back_to_outbox(outgoing_id, "" if draft is not None else "Zu spät – die Mail ist schon unterwegs")
        if draft is None:
            return JSONResponse({"error": "Zu spät – die Mail ist schon unterwegs"}, status_code=409)
        return {"ok": True, "draft_id": draft if draft and draft > 0 else None}
    if action in ("retry", "mark-sent"):
        gate = authweb.require_fresh(request, "send", f"/mail?view=outbox&out={outgoing_id}")
        if gate is not None:
            return gate
    fn = {"retry": box.retry, "mark-sent": box.mark_sent, "discard": box.discard}.get(action)
    if action == "append":
        state = box.append_sent(outgoing_id)
        if state == "missing":
            raise HTTPException(404, "not found")
        ok = state == "done"
    elif fn is None:
        raise HTTPException(404, "unknown action")
    else:
        try:
            ok = fn(outgoing_id)
        except SendRejected as exc:      # retry: a limit is reached
            if wants_json:
                return JSONResponse({"ok": False, "error": str(exc)}, status_code=429)
            return _back_to_outbox(outgoing_id, str(exc))
    if wants_json:
        return {"ok": ok}
    return _back_to_outbox(outgoing_id, "" if ok else "Aktion nicht möglich")


def _back_to_outbox(outgoing_id: int, error: str = "") -> RedirectResponse:
    """The outbox view with the entry still selected (SR5 C5-09)."""
    return RedirectResponse("/mail?" + _q(view="outbox", out=outgoing_id, error=error), status_code=303)


OUT_STATES = {"queued": "wartet", "sending": "wird gesendet", "sent": "gesendet", "failed": "fehlgeschlagen",
              "cancelled": "abgebrochen", "uncertain": "unklar"}
APPEND_STATES = {"done": "abgelegt", "failed": "fehlgeschlagen", "skipped": "nicht abgelegt", "pending": "ausstehend"}


def outbox_context(s, config, selected: int | None = None) -> dict:
    """The outbox as a list in the middle column of the mail view, the chosen
    entry with its actions on the right."""
    rows = list(s.scalars(select(Outgoing).where(Outgoing.state != "discarded")
                          .order_by(Outgoing.id.desc()).limit(200)))
    # test mails: did the copy arrive (same Message-ID, not the local copy)?
    arrived = {}
    for r in rows:
        if r.kind == "test" and r.state == "sent" and r.header_message_id:
            hit = s.scalar(select(Message).where(Message.message_id == r.header_message_id,
                                                 Message.source == "imap", Message.id != r.message_id)
                           .order_by(Message.id.desc()))
            if hit is not None and hit.sha256 != s.get(Message, r.message_id).sha256:
                arrived[r.id] = hit
    return {"out_rows": rows, "arrived": arrived, "out_states": OUT_STATES, "append_states": APPEND_STATES,
            "out_selected": next((r for r in rows if r.id == selected), None),
            "send_enabled": enabled(config), "names": {a.id: a.display_name for a in config.accounts}}


def drafts_context(s, config, selected: int | None = None) -> dict:
    # a draft being sent is shown in the outbox only
    waiting = exists(select(Outgoing.id).where(Outgoing.draft_id == Draft.id, Outgoing.state.in_(OPEN_STATES)))
    rows = list(s.scalars(select(Draft).where(or_(Draft.state == "editing", ~waiting))
                          .order_by(Draft.updated_at.desc()).limit(500)))
    return {"draft_rows": rows, "draft_selected": next((d for d in rows if d.id == selected), None),
            "send_enabled": enabled(config)}


@router.get("/outbox", response_class=HTMLResponse)
def outbox_page(request: Request, saved: str = "", error: str = ""):
    """Old address: the outbox is a view of the mail page now."""
    return RedirectResponse("/mail?" + _q(view="outbox", **({"saved": saved} if saved else {}),
                                           **({"error": error} if error else {})), status_code=303)


@router.get("/drafts", response_class=HTMLResponse)
def drafts_page(request: Request):
    return RedirectResponse("/mail?view=drafts", status_code=303)


def counts(s) -> dict:
    return {"drafts": s.scalar(select(func.count()).select_from(Draft).where(Draft.state == "editing")) or 0,
            "outbox": s.scalar(select(func.count()).select_from(Outgoing)
                               .where(Outgoing.state.in_(OPEN_STATES))) or 0,
            "outbox_problems": s.scalar(select(func.count()).select_from(Outgoing)
                                        .where(Outgoing.state.in_(("failed", "uncertain")))) or 0}
