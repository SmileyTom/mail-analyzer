"""Web side of the users' OpenPGP keys (keystore.py): Settings → Encryption,
and the hooks that open a key ring at sign-in.

Simple mode: an admin switches encryption on – from then on every user gets
a key ring and a key for each of their addresses at sign-in, without doing
anything. The page shows one sentence and a green tick. Experts see the
keys, fingerprints, the protection level and the emergency code; admins the
settings of the installation and the emergency access per user.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone

from fastapi import Body, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.routing import APIRouter
from starlette.concurrency import run_in_threadpool
from urllib.parse import urlencode

from .. import auth, keystore, pgpcrypt, tenancy
from ..db import session_scope
from ..models import AppUser, AuthCredential, AuthSession
from ..settings import set_user_value, user_value
from . import authweb

router = APIRouter()
log = logging.getLogger("mailanalyzer.keys")
PAGE = "/settings/encryption"
PRF_CHALLENGE = "encryption_passkey_challenge"


def _webapp():
    from . import app as webapp
    return webapp


def _data_dir(request: Request):
    return request.app.state.config.data_dir


def _uid(request: Request) -> int:
    return getattr(request.state, "user_id", None) or tenancy.owner_default()


def _token(request: Request) -> str | None:
    return request.cookies.get(auth.COOKIE)


def _session_row(s, request: Request) -> AuthSession | None:
    return auth.get_session(s, _token(request))


def _back(anchor: str = "", **params) -> RedirectResponse:
    query = urlencode({k: v for k, v in params.items() if v})
    return RedirectResponse(PAGE + ("?" + query if query else "") + (f"#{anchor}" if anchor else ""), status_code=303)


def session_mode(request: Request) -> bool:
    return getattr(request.state, "auth_mode", "none") == "session"


# ------------------------------------------------------------------ the ring key of a request
def ring_key(s, request: Request, uid: int | None = None) -> bytes:
    """The ring key of the current user – raises keystore.Locked / KeystoreError."""
    uid = uid or _uid(request)
    return keystore.ring_key(s, uid, _data_dir(request), _session_row(s, request), _token(request))


def try_ring_key(s, request: Request, uid: int | None = None) -> bytes | None:
    try:
        return ring_key(s, request, uid)
    except keystore.KeystoreError:
        return None


# ------------------------------------------------------------------ sign-in hooks (authweb)
def _seal(s, row: AuthSession | None, token: str | None, uid: int, key: bytes) -> None:
    """Keep the ring key in the browser session. During the sign-in the session
    row has no owner yet, so it is written in the system context."""
    if row is None or not token:
        return
    with tenancy.system():
        keystore.seal_for_session(row, token, uid, key)
        s.flush()


def on_password(s, uid: int, row: AuthSession, token: str | None, password: str, config) -> None:
    """A correct password at sign-in: open (or make) the ring and keep its key in the session."""
    try:
        policy = keystore.load_policy(s)
        ring = keystore.get_ring(s, uid)
        with tenancy.as_user(uid):
            if ring is None:
                if not (policy.enabled and policy.auto_keys):
                    return
                ring, key = keystore.create_ring(s, uid, config.data_dir)
                keystore.wrap_with_password(ring, key, password)
                if policy.default_mode == "strict" and policy.allow_strict and token:
                    keystore.to_strict(s, ring, key, None)
            elif ring.mode == "strict":
                key = keystore.unwrap_with_password(ring, password)
                if key is None:
                    return                      # e.g. password reset by an admin: stays locked
            else:
                key = keystore.ring_key(s, uid, config.data_dir)
                if not keystore.has_wrap(ring, "password"):
                    keystore.wrap_with_password(ring, key, password)   # ready for strict later
            s.flush()
        _seal(s, row, token, uid, key)
    except Exception:                           # noqa: BLE001 – keys never block a sign-in
        log.exception("key ring not opened at sign-in")


def _prf_output(credential: dict) -> bytes | None:
    try:
        first = ((credential.get("clientExtensionResults") or {}).get("prf") or {}).get("results", {}).get("first")
        return keystore._unb64(first) if isinstance(first, str) and first else None
    except (ValueError, AttributeError):
        return None


def on_passkey(s, uid: int, row: AuthSession, token: str | None, credential: dict, config) -> None:
    """A correct passkey at sign-in: with PRF it opens a strict ring – or is
    added as a way to open it once the ring is open anyway."""
    prf = _prf_output(credential)
    cred_id = str(credential.get("rawId") or credential.get("id") or "").rstrip("=")
    if not prf or not cred_id:
        return
    try:
        ring = keystore.get_ring(s, uid)
        if ring is None:
            return
        with tenancy.as_user(uid):
            key = keystore.unwrap_with_passkey(ring, cred_id, prf)
            if key is None:
                key = (keystore.open_from_session(row, token, uid) if ring.mode == "strict"
                       else keystore.ring_key(s, uid, config.data_dir))
                if key is None:
                    return
                keystore.wrap_with_passkey(ring, key, cred_id, prf)
            s.flush()
        _seal(s, row, token, uid, key)
    except Exception:                           # noqa: BLE001
        log.exception("key ring not opened with the passkey")


def on_login_done(s, uid: int, old_box: str | None, old_token: str | None, new_row: AuthSession | None,
                  new_token: str | None, config) -> None:
    """Sign-in complete: move the ring key to the new session, finish pending
    escrow, make missing keys (simple mode: nothing to do by hand)."""
    try:
        if new_row is not None and new_token:
            with tenancy.system():
                keystore.carry_over(old_box, old_token, new_row, new_token, uid)
                s.flush()
        policy = keystore.load_policy(s)
        if not policy.enabled:
            return
        ring = keystore.get_ring(s, uid)
        if ring is None:
            return
        if ring.mode == "strict":
            key = keystore.open_from_session(new_row, new_token, uid) if new_row is not None else None
        else:
            key = keystore.ring_key(s, uid, config.data_dir)
        if key is None:
            return
        prepare_open_ring(s, uid, key, config, policy)
    except Exception:                           # noqa: BLE001
        log.exception("keys not prepared after sign-in")


def prepare_open_ring(s, uid: int, key: bytes, config, policy=None) -> None:
    policy = policy or keystore.load_policy(s)
    keystore.after_unlock(s, uid, key)
    keystore.make_compatible(s, uid, key)
    with tenancy.system():
        user = s.get(AppUser, uid)
    if user is not None and user.is_admin and policy.allow_escrow:
        ring = keystore.get_ring(s, uid)
        with tenancy.as_user(uid):
            keystore.ensure_admin_escrow(s, ring, key)
            s.flush()
    if policy.auto_keys:
        keystore.ensure_keys(s, uid, key, keystore.proven_addresses(s, config, uid))


def on_password_changed(s, request: Request, uid: int, old_password: str, new_password: str) -> None:
    """Settings → Security: the new password opens the ring from now on."""
    try:
        ring = keystore.get_ring(s, uid)
        if ring is None:
            return
        key = try_ring_key(s, request, uid) or (keystore.unwrap_with_password(ring, old_password)
                                                if old_password else None)
        with tenancy.as_user(uid):
            if key is None:
                # not open and the old password does not open it: the old wrap is useless now
                ring.wraps = [w for w in (ring.wraps or []) if w.get("kind") != "password"]
            else:
                keystore.wrap_with_password(ring, key, new_password)
            s.flush()
    except Exception:                           # noqa: BLE001
        log.exception("key ring not re-wrapped after a password change")


def on_passkey_removed(s, uid: int, cred: AuthCredential) -> None:
    ring = keystore.get_ring(s, uid)
    cid = str((cred.data or {}).get("credential_id") or "")
    if ring is not None and cid:
        with tenancy.as_user(uid):
            keystore.drop_passkey(ring, cid)
            s.flush()


def with_prf(options_json: str, s, uid: int) -> str:
    """Passkey sign-in options plus the PRF extension (salt of the user's ring)."""
    ring = keystore.get_ring(s, uid)
    if ring is None or not ring.prf_salt:
        return options_json
    data = json.loads(options_json)
    data.setdefault("extensions", {})["prf"] = {"eval": {"first": ring.prf_salt}}
    return json.dumps(data)


def with_prf_create(options_json: str) -> str:
    """New passkeys are asked to support PRF (needed by some authenticators at creation)."""
    data = json.loads(options_json)
    data.setdefault("extensions", {})["prf"] = {}
    return json.dumps(data)


# ------------------------------------------------------------------ page
def _addresses(request: Request, uid: int) -> list[str]:
    return keystore.user_addresses(request.app.state.config, uid)


def _state(s, request: Request, uid: int, policy) -> dict:
    ring = keystore.get_ring(s, uid)
    key = try_ring_key(s, request, uid) if ring is not None else None
    state = ("off" if not policy.enabled else "nosetup" if ring is None
             else "locked" if key is None else "open")
    keys = keystore.all_keys(s, uid, kind=None)
    addresses = _addresses(request, uid)
    by_address: dict[str, list] = {a: [] for a in addresses}
    for k in keys:                              # keys of addresses no longer set up stay listed
        by_address.setdefault(k.address, []).append(k)
    prefs = keystore.user_prefs(s, uid)
    exported = {}
    for fpr_, when in prefs["exported"].items():
        try:
            exported[fpr_] = datetime.fromisoformat(when)
        except (TypeError, ValueError):
            continue
    extras: dict[str, list] = {}
    for row in keystore.extra_keys(s, uid):
        extras.setdefault(row.address, []).append(row)
    return {"ring": keystore.describe(ring), "state": state, "by_address": by_address,
            "own_addresses": addresses, "prefs": prefs, "exported": exported,
            "extras": extras, "other_keys": _other_keys(s, request, by_address, extras, prefs),
            "missing": [a for a in addresses
                        if not any(k.revoked_at is None and k.kind == "pgp" for k in by_address.get(a, []))],
            "wkd": {a: _wkd(a) for a in by_address}}


def _other_keys(s, request: Request, by_address: dict, extras: dict, prefs: dict) -> dict[str, list]:
    """Per own address with an app key: keys of another program seen in authenticated
    mails from that address (R7-B1) – not the app's, not marked yet, not put away."""
    from .. import cryptosend
    out: dict[str, list] = {}
    for address, keys in by_address.items():
        if not any(k.kind == "pgp" and k.revoked_at is None for k in keys):
            continue
        # every key the app knows for the address – also another user's app key of a shared mailbox
        directory = {r.fingerprint for r in keystore.directory_lookup(s, [address]).get(address, [])}
        known = {k.fingerprint for k in keys} | directory | set(prefs["not_mine"])
        found = cryptosend.other_own_keys(s, request.app.state.store, address, known)
        if found:
            out[address] = [{"fingerprint": k.fingerprint, "source": k.source, "message": m} for k, m in found]
    return out


def _wkd(address: str) -> dict | None:
    """Where another program looks for the key (Web Key Directory) – for experts
    who run the web server of their domain (not for addresses of the large
    mail providers: nobody can put a file there)."""
    from ..analysis.indicators import FREEMAIL
    from ..netchecks import wkd_urls
    if address.rpartition("@")[2].lower() in FREEMAIL:
        return None
    advanced, direct = wkd_urls(address)
    return {"advanced": advanced.split("?")[0], "direct": direct.split("?")[0],
            "file": direct.split("?")[0].rsplit("/", 1)[1]}


def _admin_context(s, policy) -> dict:
    from .. import users
    rows = []
    escrow = keystore.escrow_keys(s)
    for u in users.all_users(s):
        ring = keystore.get_ring(s, u.id)
        rows.append({"user": u, "ring": keystore.describe(ring),
                     "key_count": len(keystore.active_keys(s, u.id))})
    return {"user_rings": rows, "escrow_admins": escrow}


@router.get(PAGE, response_class=HTMLResponse)
def encryption_page(request: Request, saved: str = "", error: str = "", code: str = ""):
    from .. import pgpprotect
    gate = authweb.require_fresh(request, "settings", PAGE)
    if gate is not None:
        return gate
    webapp = _webapp()
    uid = _uid(request)
    admin = authweb.is_admin(request)
    with session_scope(request.app.state.factory) as s:
        policy = keystore.load_policy(s)
        ctx = _state(s, request, uid, policy)
        if ctx["state"] == "open" and ctx["missing"] and policy.auto_keys:
            # simple mode: a mailbox added since the last sign-in gets its key here
            prepare_open_ring(s, uid, ring_key(s, request, uid), request.app.state.config, policy)
            ctx = _state(s, request, uid, policy)
        with tenancy.as_user(uid):
            has_password = auth.has_password(s)
            passkeys = auth.passkeys(s)
        ui = webapp.effective_ui(s, request.app.state.config)
        return webapp.templates.TemplateResponse(request, "encryption.html", {
            "ui": ui, "policy": policy, "switch": keystore.env_switch(), "saved": saved, "error": error,
            "session_mode": session_mode(request), "has_password": has_password, "passkeys": passkeys,
            "simple": ui.view == "simple", "algorithms": pgpcrypt.ALGORITHMS,
            "fpr": keystore.fingerprint_groups, "admin": _admin_context(s, policy) if admin else None,
            "suggest_passphrase": pgpprotect.suggest_passphrase,
            "form_policy": _pending_form(request) if admin else None,
            **ctx,
        })


def _guard(request: Request) -> Response | None:
    return authweb.require_fresh(request, "settings", PAGE)


def _sensitive(request: Request) -> Response | None:
    """Protection level, emergency code, escrow: the security factor once more."""
    return _guard(request) or authweb.require_unlock(request, PAGE)


# ------------------------------------------------------------------ admin settings
POLICY_FLAGS = ("enabled", "allow_strict", "allow_escrow", "auto_keys", "allow_pq", "auto_encrypt", "autocrypt",
                "protect_subject", "keep_plaintext", "ai_may_read", "allow_plain_per_mail",
                "allow_plain_per_mailbox", "allow_secret_export", "keyserver", "allow_list_subjects")
PENDING_SECONDS = 600
_pending: dict[str, tuple[float, keystore.EncryptionPolicy]] = {}


def _policy_from(form) -> keystore.EncryptionPolicy:
    policy = keystore.EncryptionPolicy(default_mode="strict" if form.get("default_mode") == "strict" else "standard",
                                       **{f: form.get(f) == "on" for f in POLICY_FLAGS})
    if policy.default_mode == "strict" and not policy.allow_strict:
        policy.default_mode = "standard"
    return policy


def _remember_form(request: Request, policy: keystore.EncryptionPolicy) -> None:
    sid = getattr(request.state, "auth_session", None)
    if not sid:
        return
    now = time.monotonic()
    for k in [k for k, (at, _) in _pending.items() if now - at > PENDING_SECONDS]:
        _pending.pop(k, None)
    _pending[sid] = (now, policy)


def _pending_form(request: Request) -> keystore.EncryptionPolicy | None:
    sid = getattr(request.state, "auth_session", None)
    item = _pending.pop(sid, None) if sid else None
    if item is None or time.monotonic() - item[0] > PENDING_SECONDS:
        return None
    return item[1]

@router.post(PAGE + "/policy")
async def save_policy(request: Request):
    gate = authweb.require_admin(request) or _guard(request)
    if gate is not None:
        return gate
    form = await request.form()
    policy = _policy_from(form)
    gate = authweb.require_unlock(request, PAGE)
    if gate is not None:
        # the factor is confirmed on another page: the choice is shown again when coming back
        _remember_form(request, policy)
        return gate
    with session_scope(request.app.state.factory) as s:
        keystore.save_policy(s, policy)
    log.info("encryption settings saved (on: %s, default: %s)", policy.enabled, policy.default_mode)
    return _back("admin", saved="1")


# ------------------------------------------------------------------ own choices
def _saved(request: Request, anchor: str) -> Response:
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse({"ok": True})
    return _back(anchor, saved="1")


def _not_saved(request: Request, anchor: str, error: str) -> Response:
    if "application/json" in request.headers.get("accept", ""):
        from ..i18n import t as translate
        with session_scope(request.app.state.factory) as s:
            lang = _webapp().effective_ui(s, request.app.state.config).language
        return JSONResponse({"ok": False, "error": translate(error, lang)}, status_code=400)
    return _back(anchor, error=error)


@router.post(PAGE + "/auto")
async def save_auto(request: Request):
    """Automatic encryption per own sender address (switches on the page)."""
    gate = _guard(request)
    if gate is not None:
        return gate
    form = await request.form()
    uid = _uid(request)
    own = set(_addresses(request, uid))
    listed = {keystore.norm_address(str(a)) for a in form.getlist("address")} & own
    on = {keystore.norm_address(str(a)) for a in form.getlist("auto")} & own
    with session_scope(request.app.state.factory) as s:
        policy = keystore.load_policy(s)
        prefs = keystore.user_prefs(s, uid)
        wanted = (set(prefs["no_auto"]) - listed) | (listed - on)
        if wanted - set(prefs["no_auto"]) and not policy.allow_plain_per_mailbox:
            return _not_saved(request, "auto", "Ausnahmen je Absenderadresse erlaubt der Admin nicht.")
        keystore.save_user_prefs(s, uid, no_auto=sorted(wanted))
    return _saved(request, "auto")


@router.post(PAGE + "/list-subjects")
async def save_list_subjects(request: Request):
    """Protected subjects in the mail list: the user's own switch. Off removes what was kept."""
    gate = _guard(request)
    if gate is not None:
        return gate
    form = await request.form()
    on = form.get("list_subjects") == "on"
    uid = _uid(request)
    with session_scope(request.app.state.factory) as s:
        policy = keystore.load_policy(s)
        if on and not (policy.enabled and policy.allow_list_subjects):
            return _not_saved(request, "list", "Das erlaubt der Admin zurzeit nicht.")
        keystore.save_user_prefs(s, uid, list_subjects=on)
        if not on:
            keystore.forget_subjects(s, uid)
    return _saved(request, "list")


@router.post(PAGE + "/hint")
async def save_hint(request: Request):
    """The line "only readable in the app" on encrypted mail: put away from the mail
    ("hide": JSON) or switched on and off under Settings → Display → Notices (form)."""
    uid = _uid(request)
    if "application/json" in request.headers.get("content-type", ""):
        try:
            data = await request.json()
        except ValueError:
            data = {}
        hide = bool(isinstance(data, dict) and data.get("hide"))
    else:
        form = await request.form()
        hide = form.get("app_only") != "on"
    with session_scope(request.app.state.factory) as s:
        keystore.save_user_prefs(s, uid, hide_app_only=hide)
    return JSONResponse({"ok": True})


# ------------------------------------------------------------------ keys of others (A4)
PEER = PAGE + "/peer"
SOURCE_TEXT = {
    "app": "Schlüssel eines Benutzers dieser App – automatisch bestätigt.",
    "wkd": "Von der Domain der Adresse veröffentlicht (Web Key Directory) – gilt als bestätigt.",
    "autocrypt": "Aus einer Mail dieser Adresse übernommen (Autocrypt) – unbestätigt.",
    "attached": "An eine Mail dieser Adresse angehängt – unbestätigt.",
    "keyserver": "Bei keys.openpgp.org gefunden – unbestätigt.",
}


def _peer_url(address: str, **extra) -> str:
    return PEER + "?" + urlencode({"address": address, **{k: v for k, v in extra.items() if v}})


@router.get(PEER, response_class=HTMLResponse)
def peer_page(request: Request, address: str = "", saved: str = "", error: str = ""):
    """Compare the fingerprint of a correspondent's key over a second channel and confirm it."""
    from .. import auth as authmod
    from .. import cryptosend
    gate = authweb.require_fresh(request, "settings", _peer_url(address))
    if gate is not None:
        return gate
    webapp = _webapp()
    uid = _uid(request)
    addr = keystore.norm_address(address)[:320]
    if "@" not in addr:
        return RedirectResponse(PAGE, status_code=303)
    with session_scope(request.app.state.factory) as s:
        policy = keystore.load_policy(s)
        ui = webapp.effective_ui(s, request.app.state.config)
        confirmed = keystore.user_prefs(s, uid)["confirmed"]
        key = None
        if policy.enabled:
            key = cryptosend.find_keys(s, request.app.state.store, [addr], confirmed)[addr]
            if key is None and policy.keyserver:
                if cryptosend.keyserver_lookup(s, uid, [addr]).get(addr) == "ok":
                    key = cryptosend.find_keys(s, request.app.state.store, [addr], confirmed)[addr]
        fpr = key.fingerprint.upper() if key else ""
        return webapp.templates.TemplateResponse(request, "peerkey.html", {
            "ui": ui, "policy": policy, "address": addr, "key": key, "saved": saved, "error": error,
            "source_text": SOURCE_TEXT.get(key.source, "") if key else "",
            "groups": keystore.fingerprint_groups(fpr), "qr": authmod.qr_svg("OPENPGP4FPR:" + fpr) if fpr else "",
            "confirmed": confirmed.get(addr, ""), "old_groups": keystore.fingerprint_groups(confirmed.get(addr, "")),
            "simple": ui.view == "simple",
        })


@router.post(PEER)
async def peer_confirm(request: Request):
    """"Matches": remember this fingerprint for the address; "forget": drop the confirmation."""
    from .. import cryptosend
    form = await request.form()
    addr = keystore.norm_address(str(form.get("address") or ""))[:320]
    gate = authweb.require_fresh(request, "settings", _peer_url(addr))
    if gate is not None:
        return gate
    if "@" not in addr:
        return RedirectResponse(PAGE, status_code=303)
    uid = _uid(request)
    fingerprint = str(form.get("fingerprint") or "").strip().lower()
    with session_scope(request.app.state.factory) as s:
        prefs = keystore.user_prefs(s, uid)
        confirmed = dict(prefs["confirmed"])
        if form.get("forget"):
            confirmed.pop(addr, None)
        else:
            # only the key the app would use right now can be confirmed – never a typed-in fingerprint
            key = cryptosend.find_keys(s, request.app.state.store, [addr], prefs["confirmed"])[addr]
            if key is None or key.fingerprint.lower() != fingerprint:
                return RedirectResponse(_peer_url(addr, error="Der Schlüssel hat sich inzwischen geändert – bitte noch einmal vergleichen."), status_code=303)
            confirmed.pop(addr, None)                 # newest last (the list keeps the latest 500)
            confirmed[addr] = fingerprint
        keystore.save_user_prefs(s, uid, confirmed=confirmed)
    return RedirectResponse(_peer_url(addr, saved="1"), status_code=303)


# ------------------------------------------------------------------ the own ring
@router.post(PAGE + "/setup")
async def setup(request: Request):
    """Make the ring now (otherwise it is made at the next sign-in with password)."""
    gate = _guard(request)
    if gate is not None:
        return gate
    uid = _uid(request)
    config = request.app.state.config
    with session_scope(request.app.state.factory) as s:
        policy = keystore.load_policy(s)
        if not policy.enabled:
            return _back(error="Die Verschlüsselung ist nicht eingeschaltet.")
        if keystore.get_ring(s, uid) is None:
            _, key = keystore.create_ring(s, uid, config.data_dir)
            await run_in_threadpool(prepare_open_ring, s, uid, key, config, policy)
    return _back(saved="1")


@router.post(PAGE + "/unlock")
async def unlock(request: Request):
    """Open a strict ring in this session with the password or the emergency code."""
    gate = _guard(request)
    if gate is not None:
        return gate
    form = await request.form()
    secret = str(form.get("secret") or "")
    uid = _uid(request)
    webapp = _webapp()
    ip = webapp.client_ip(request)
    import time as _t
    key_ = f"keyring:{uid}"
    if webapp._blocked(key_, _t.monotonic()):
        return _back("ring", error="Zu viele Fehlversuche – bitte später erneut versuchen.")
    with session_scope(request.app.state.factory) as s:
        ring = keystore.get_ring(s, uid)
        row = _session_row(s, request)
        if ring is None or row is None:
            return _back("ring")
        key = await run_in_threadpool(keystore.unwrap_with_password, ring, secret) \
            or await run_in_threadpool(keystore.unwrap_with_emergency, ring, secret)
        if key is None:
            webapp._record_failure(key_, _t.monotonic())
            webapp._record_failure(ip, _t.monotonic())
            request.state.login_failed = True
            return _back("ring", error="Passwort oder Notfall-Code passt nicht.")
        with tenancy.as_user(uid):
            keystore.seal_for_session(row, _token(request), uid, key)
            s.flush()
        await run_in_threadpool(prepare_open_ring, s, uid, key, request.app.state.config)
    return _back("ring", saved="1")


@router.post(PAGE + "/mode")
async def set_mode(request: Request):
    gate = _sensitive(request)
    if gate is not None:
        return gate
    form = await request.form()
    want = "strict" if form.get("mode") == "strict" else "standard"
    password = str(form.get("password") or "")
    uid = _uid(request)
    config = request.app.state.config
    with session_scope(request.app.state.factory) as s:
        policy = keystore.load_policy(s)
        ring = keystore.get_ring(s, uid)
        row = _session_row(s, request)
        if ring is None:
            return _back("ring")
        try:
            key = ring_key(s, request, uid)
        except keystore.KeystoreError as exc:
            return _back("ring", error=str(exc))
        with tenancy.as_user(uid):
            if want == "strict":
                if not (policy.allow_strict and session_mode(request) and row is not None):
                    return _back("ring", error="Strenger Schutz ist hier nicht möglich (nur mit Anmeldung).")
                if password and not await run_in_threadpool(auth.check_password, s, password):
                    return _back("ring", error="Passwort falsch.")
                try:
                    await run_in_threadpool(keystore.to_strict, s, ring, key, password or None)
                except keystore.KeystoreError as exc:
                    return _back("ring", error=str(exc))
                keystore.seal_for_session(row, _token(request), uid, key)
            else:
                keystore.to_standard(ring, key, config.data_dir)
            s.flush()
    log.info("key ring of user %s now %s", uid, want)
    return _back("ring", saved="1")


@router.post(PAGE + "/emergency", response_class=HTMLResponse)
def emergency(request: Request):
    """A new emergency code – shown once, on this page only."""
    gate = _sensitive(request)
    if gate is not None:
        return gate
    uid = _uid(request)
    webapp = _webapp()
    with session_scope(request.app.state.factory) as s:
        ring = keystore.get_ring(s, uid)
        if ring is None:
            return _back("ring")
        try:
            key = ring_key(s, request, uid)
        except keystore.KeystoreError as exc:
            return _back("ring", error=str(exc))
        with tenancy.as_user(uid):
            code = keystore.new_emergency_code(ring, key)
            s.flush()
        return webapp.templates.TemplateResponse(request, "emergency_code.html", {
            "ui": webapp.effective_ui(s, request.app.state.config), "code": code})


@router.post(PAGE + "/keys")
async def new_key(request: Request):
    gate = _guard(request)
    if gate is not None:
        return gate
    form = await request.form()
    address = keystore.norm_address(str(form.get("address") or ""))
    kind = str(form.get("kind") or ("pq" if form.get("pq") == "on" else "compat"))
    if kind not in pgpcrypt.KINDS:
        kind = "compat"
    uid = _uid(request)
    with session_scope(request.app.state.factory) as s:
        policy = keystore.load_policy(s)
        if not policy.enabled:
            return _back(error="Die Verschlüsselung ist nicht eingeschaltet.")
        if address not in _addresses(request, uid):
            return _back("keys", error="Nur für eigene Absenderadressen.")
        if address not in keystore.proven_addresses(s, request.app.state.config, uid):
            return _back("keys", error=keystore.NOT_SIGNED_IN)
        if kind == "pq" and not policy.allow_pq:
            return _back("keys", error="Post-Quanten-Schlüssel sind abgeschaltet.")
        if keystore.active_keys(s, uid, address):
            # a further key replaces the one others write to: the security factor first (SR7 C5)
            gate = authweb.require_unlock(request, PAGE)
            if gate is not None:
                return gate
        try:
            key = ring_key(s, request, uid)
            await run_in_threadpool(keystore.create_key, s, uid, key, address, kind)
        except (keystore.KeystoreError, pgpcrypt.PgpError) as exc:
            return _back("keys", error=str(exc))
    return _back("keys", saved="1")


async def _upload(form, name: str, limit: int) -> bytes:
    f = form.get(name)
    if f is None or isinstance(f, str):
        text = str(form.get(name + "_text") or "")
        return text.encode()[:limit + 1]
    return await f.read(limit + 1)


@router.post(PAGE + "/import")
async def import_key(request: Request):
    """Expert view: an existing OpenPGP key (Thunderbird, GnuPG …) or an S/MIME
    certificate (.p12) of one of the user's own addresses. It is handed out to the
    other users and by WKD: the security factor first, as for revoking (SR7 C5)."""
    gate = _sensitive(request)
    if gate is not None:
        return gate
    from .. import smimecrypt
    form = await request.form()
    kind = "smime" if form.get("kind") == "smime" else "pgp"
    limit = smimecrypt.MAX_P12 if kind == "smime" else pgpcrypt.MAX_KEY_BYTES
    data = await _upload(form, "file", limit)
    password = str(form.get("password") or "")[:1000] or None
    anchor = "import"
    if not data.strip():
        return _back(anchor, error="Bitte eine Datei auswählen.")
    if len(data) > limit:
        return _back(anchor, error="Die Datei ist zu groß.")
    uid = _uid(request)
    with session_scope(request.app.state.factory) as s:
        if not keystore.load_policy(s).enabled:
            return _back(error="Die Verschlüsselung ist nicht eingeschaltet.")
        try:
            key = ring_key(s, request, uid)
            if kind == "smime":
                await run_in_threadpool(keystore.import_smime, s, uid, key, data, password, _addresses(request, uid))
            else:
                await run_in_threadpool(keystore.import_pgp_key, s, uid, key, data, password,
                                        keystore.proven_addresses(s, request.app.state.config, uid))
        except (keystore.KeystoreError, pgpcrypt.PgpError, smimecrypt.SmimeError) as exc:
            return _back(anchor, error=str(exc))
    log.info("user %s imported a %s key", uid, kind)
    return _back("keys", saved="1")


# ------------------------------------------------------------------ further own keys (B1)
@router.post(PAGE + "/extra")
async def add_extra(request: Request):
    """"This key is mine too": mail to the address is also encrypted to the key the
    user's other program offered. It changes who can read mail to the address – the
    security factor first, as for importing (SR7 C5); the fingerprint compared."""
    gate = _sensitive(request)
    if gate is not None:
        return gate
    from .. import cryptosend
    form = await request.form()
    address = keystore.norm_address(str(form.get("address") or ""))
    fingerprint = str(form.get("fingerprint") or "").strip().lower()[:64]
    uid = _uid(request)
    if form.get("compared") != "on":
        return _back("keys", error="Bitte zuerst den Fingerabdruck im anderen Programm vergleichen.")
    if address not in _addresses(request, uid):
        return _back("keys", error="Nur für eigene Absenderadressen.")
    with session_scope(request.app.state.factory) as s:
        if not keystore.load_policy(s).enabled:
            return _back(error="Die Verschlüsselung ist nicht eingeschaltet.")
        # the key itself comes from the user's own authenticated mail, never from the form
        found = [k for k, _m in cryptosend.other_own_keys(s, request.app.state.store, address, set())
                 if k.fingerprint.lower() == fingerprint]
        if not found:
            return _back("keys", error="Diesen Schlüssel gibt es in keiner Mail dieser Adresse (mehr).")
        try:
            keystore.add_extra_key(s, uid, address, found[0].data)
        except keystore.KeystoreError as exc:
            return _back("keys", error=str(exc))
    log.info("user %s added a further own key", uid)
    return _back("keys", saved="1")


@router.post(PAGE + "/extra/{row_id}/remove")
def remove_extra(request: Request, row_id: int):
    gate = _guard(request)
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        try:
            keystore.remove_extra_key(s, _uid(request), row_id)
        except keystore.KeystoreError as exc:
            return _back("keys", error=str(exc))
    return _back("keys", saved="1")


@router.post(PAGE + "/extra/not-mine")
async def not_mine(request: Request):
    gate = _guard(request)
    if gate is not None:
        return gate
    form = await request.form()
    fingerprint = str(form.get("fingerprint") or "").strip().lower()[:64]
    if not fingerprint:
        return _back("keys")
    uid = _uid(request)
    with session_scope(request.app.state.factory) as s:
        prefs = keystore.user_prefs(s, uid)
        keystore.save_user_prefs(s, uid, not_mine=list(dict.fromkeys(prefs["not_mine"] + [fingerprint])))
    return _back("keys", saved="1")


@router.post(PAGE + "/keys/{key_id}/revoke")
def revoke(request: Request, key_id: int):
    gate = _sensitive(request)
    if gate is not None:
        return gate
    with session_scope(request.app.state.factory) as s:
        try:
            keystore.revoke_key(s, _uid(request), key_id)
        except keystore.KeystoreError as exc:
            return _back("keys", error=str(exc))
    return _back("keys", saved="1")


@router.get(PAGE + "/keys/{key_id}.pem")    # S/MIME certificates (SR7 D4)
@router.get(PAGE + "/keys/{key_id}.asc")    # OpenPGP – and S/MIME links of version 1.6
def download_public(request: Request, key_id: int):
    gate = _guard(request)
    if gate is not None:
        return gate
    uid = _uid(request)
    with request.app.state.factory() as s:
        key = next((k for k in keystore.all_keys(s, uid, kind=None) if k.id == key_id), None)
        if key is None:
            return Response("not found", status_code=404)
        name = key.address.replace("@", "_at_")
        if key.kind == "smime":            # the certificate (and chain) as PEM
            return Response(key.public_data, media_type="application/x-pem-file",
                            headers={"Content-Disposition": f'attachment; filename="{name}.pem"'})
        armored = pgpcrypt.armor_public(key.public_data)
    return Response(armored, media_type="application/pgp-keys",
                    headers={"Content-Disposition": f'attachment; filename="{name}-{key.fingerprint[-16:]}.asc"'})


async def _passphrase_problem(s, uid: int, passphrase: str, again: str) -> str | None:
    """Why a passphrase for an exported key is refused: too short, typed differently twice, or the
    sign-in password (a file protected with it would also give away the account)."""
    from .. import pgpprotect
    if len(passphrase) < pgpprotect.MIN_PASSPHRASE:
        return "Die Passphrase ist zu kurz (mindestens 12 Zeichen)."
    if passphrase != again:
        return "Die beiden Passphrasen stimmen nicht überein."
    with tenancy.as_user(uid):
        stored = auth.password_hash(s)
    if stored and await run_in_threadpool(auth.verify_password, passphrase, stored):
        return "Bitte nicht dein Anmelde-Passwort verwenden – nimm den Vorschlag oder eine eigene Passphrase."
    return None


@router.post(PAGE + "/keys/{key_id}/export")
async def export_secret(request: Request, key_id: int):
    """The own private key for another program (Thunderbird) or as a backup: protected
    with a passphrase the user chooses here; only after confirming the security factor."""
    from .. import pgpprotect, smimecrypt
    from .sanitize import content_disposition
    gate = _guard(request)
    if gate is not None:
        return gate
    form = await request.form()
    gate = authweb.require_unlock(request, PAGE + "#keys")
    if gate is not None:
        return gate
    passphrase, again = str(form.get("passphrase") or ""), str(form.get("again") or "")
    uid = _uid(request)
    with session_scope(request.app.state.factory) as s:
        policy = keystore.load_policy(s)
        if not policy.enabled or not policy.allow_secret_export:
            return _back("keys", error="Exportieren privater Schlüssel erlaubt der Admin nicht.")
        key = next((k for k in keystore.all_keys(s, uid, kind=None) if k.id == key_id), None)
        if key is None:
            return Response("not found", status_code=404)
        ring = try_ring_key(s, request, uid)
        if ring is None:
            return _back("unlock", error="Deine Schlüssel sind gesperrt – bitte zuerst entsperren.")
        secret = keystore.secret_of(s, uid, ring, key)
        name = key.address.replace("@", "_at_")
        if key.kind == "pgp":
            tsk, own_pw = pgpcrypt.unpack_secret(secret)
            if own_pw is None:                   # the usual case: protect it with the chosen passphrase
                problem = await _passphrase_problem(s, uid, passphrase, again)
                if problem:
                    return _back("keys", error=problem)
                try:
                    data = (await run_in_threadpool(pgpprotect.protect, tsk, passphrase)).encode()
                except pgpprotect.ProtectError as exc:
                    log.warning("secret key %s not exported: %s", key.fingerprint[-16:], exc)
                    return _back("keys", error="Dieser Schlüssel lässt sich nicht exportieren.")
            else:                                # imported with its own passphrase: it keeps that one
                data = pgpcrypt.armor_secret(tsk).encode()
            filename, media = f"{name}-{key.fingerprint[-16:]}-private.asc", "application/pgp-keys"
        else:
            problem = await _passphrase_problem(s, uid, passphrase, again)
            if problem:
                return _back("keys", error=problem)
            data = await run_in_threadpool(smimecrypt.export_p12, key.public_data, secret, passphrase, key.address)
            filename, media = f"{name}.p12", "application/x-pkcs12"
        exported = {**keystore.user_prefs(s, uid)["exported"],
                    key.fingerprint: datetime.now(timezone.utc).isoformat(timespec="seconds")}
        keystore.save_user_prefs(s, uid, exported=exported)
    _webapp().auth_log.info("private key %s exported by user %s from %s", key.fingerprint[-16:], uid,
                            _webapp().client_ip(request))
    return Response(data, media_type=media, headers={"Content-Disposition": content_disposition(filename),
                                                     "Cache-Control": "no-store"})


@router.get(PAGE + "/keys/{key_id}/wkd")
def download_wkd(request: Request, key_id: int):
    """The key as the Web Key Directory serves it: binary, named by the hash of the local part."""
    gate = _guard(request)
    if gate is not None:
        return gate
    uid = _uid(request)
    with request.app.state.factory() as s:
        key = next((k for k in keystore.all_keys(s, uid) if k.id == key_id and k.revoked_at is None), None)
        if key is None:
            return Response("not found", status_code=404)
        wkd = _wkd(key.address)
        if wkd is None:
            return Response("not found", status_code=404)
        name = wkd["file"]
        return Response(key.public_data, media_type="application/octet-stream",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ------------------------------------------------------------------ passkey (PRF) on this page
@router.post(PAGE + "/passkey/options")
def passkey_options(request: Request):
    gate = _guard(request)
    if gate is not None:
        return gate
    origin, rp_id = authweb.origin_and_rp(request)
    uid = _uid(request)
    with session_scope(request.app.state.factory) as s:
        if keystore.get_ring(s, uid) is None:
            return JSONResponse({"error": "Noch kein Schlüsselbund."}, status_code=400)
        with tenancy.as_user(uid):
            options, challenge = auth.authentication_options(s, rp_id, True)
            set_user_value(s, PRF_CHALLENGE, {"challenge": auth._b64(challenge)})
            options = with_prf(options, s, uid)
    return Response(options, media_type="application/json")


@router.post(PAGE + "/passkey")
def passkey_use(request: Request, payload: dict = Body(...)):
    """Confirm a passkey here: opens a strict ring, or adds the passkey as a way to open it."""
    gate = _guard(request)
    if gate is not None:
        return gate
    origin, rp_id = authweb.origin_and_rp(request)
    uid = _uid(request)
    credential = payload.get("credential") or {}
    with session_scope(request.app.state.factory) as s:
        with tenancy.as_user(uid):
            value = user_value(s, PRF_CHALLENGE)
            set_user_value(s, PRF_CHALLENGE, None)
            if not value.get("challenge") or auth.verify_passkey(
                    s, credential, auth._unb64(value["challenge"]), rp_id, origin, True) is None:
                return JSONResponse({"error": "Passkey nicht bestätigt."}, status_code=400)
        if _prf_output(credential) is None:
            return JSONResponse({"error": "Dieser Passkey kann keinen Schlüssel liefern (PRF) – bitte Passwort "
                                          "oder Notfall-Code verwenden."}, status_code=400)
        row = _session_row(s, request)
        on_passkey(s, uid, row, _token(request), credential, request.app.state.config)
        if try_ring_key(s, request, uid) is None:
            return JSONResponse({"error": "Mit diesem Passkey lässt sich der Schlüsselbund nicht öffnen."},
                                status_code=400)
        prepare_open_ring(s, uid, ring_key(s, request, uid), request.app.state.config)
    return {"ok": True, "next": PAGE + "?saved=1#ring"}


# ------------------------------------------------------------------ admin: emergency access per user
@router.post(PAGE + "/escrow/{user_id}")
async def escrow(request: Request, user_id: int):
    gate = _sensitive(request) or authweb.require_admin(request)
    if gate is not None:
        return gate
    form = await request.form()
    admin_id = _uid(request)
    with session_scope(request.app.state.factory) as s:
        policy = keystore.load_policy(s)
        ring = keystore.get_ring(s, user_id)
        if ring is None:
            return _back("admin", error="Dieser Benutzer hat noch keinen Schlüsselbund.")
        with tenancy.as_user(user_id):
            if form.get("on") == "on":
                if not policy.allow_escrow:
                    return _back("admin", error="Der Notfallzugang ist abgeschaltet.")
                if not keystore.escrow_keys(s).get(str(admin_id)):
                    return _back("admin", error="Dein eigener Schlüsselbund ist noch nicht bereit – "
                                                "bitte zuerst hier entsperren.")
                keystore.request_escrow(ring, admin_id)
            else:
                keystore.cancel_escrow(ring)
            s.flush()
    log.info("emergency access for user %s %s by admin %s", user_id, "requested" if form.get("on") == "on"
             else "removed", admin_id)
    return _back("admin", saved="1")


@router.post(PAGE + "/escrow/{user_id}/restore")
def escrow_restore(request: Request, user_id: int):
    """Emergency: open a user's strict ring with the admin's escrow key and
    put it back to standard protection (the user can switch to strict again)."""
    gate = _sensitive(request) or authweb.require_admin(request)
    if gate is not None:
        return gate
    admin_id = _uid(request)
    with session_scope(request.app.state.factory) as s:
        user_ring = keystore.get_ring(s, user_id)
        admin_ring = keystore.get_ring(s, admin_id)
        if user_ring is None or admin_ring is None:
            return _back("admin", error="Kein Schlüsselbund.")
        try:
            admin_key = ring_key(s, request, admin_id)
            user_key = keystore.open_by_escrow(user_ring, admin_ring, admin_key)
        except keystore.KeystoreError as exc:
            return _back("admin", error=str(exc))
        with tenancy.as_user(user_id):
            keystore.to_standard(user_ring, user_key, request.app.state.config.data_dir)
            s.flush()
    log.warning("admin %s restored the key ring of user %s with the emergency access", admin_id, user_id)
    return _back("admin", saved="1")
