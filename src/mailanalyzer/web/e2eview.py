"""Reading encrypted mail: decrypt when a mail is opened (stage 2).

Only the web process decrypts, and only for the signed-in user with an open
key ring – never the worker, and nothing decrypted is stored (unless the
admin switches on "store decrypted text for search", see textstore.py).

What is shown is a stand-in message: the outer header lines (without the
MIME ones) followed by the decrypted entity. Only the encrypted part is
shown – never unencrypted parts around it (EFAIL: a decrypted part must not
end up in an HTML context the attacker wrote). Messages without integrity
protection (SED without MDC) and inline PGP inside HTML are not decrypted.
Remote content is never loaded for a decrypted mail.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import keystore, pgpcrypt, tenancy
from ..analysis import e2e as e2emod
from ..models import AnalysisResult, Message

log = logging.getLogger("mailanalyzer.keys")

MAX_CIPHERTEXT = 25 * 1024 * 1024
UNSAFE_HINTS = {"no_mdc", "inline_html", "efail_mixed"}   # see the module text
MIME_HEADERS = {"content-type", "content-transfer-encoding", "mime-version", "content-disposition",
                "content-id", "content-description"}
PROTECTED = ("Subject", "From", "To", "Cc", "Date", "Reply-To")


@dataclass
class Opened:
    """state: plain (not encrypted) | open | locked | nokeys | notmine | off | unsafe | smime | error"""
    state: str
    raw: bytes | None = None
    subject: str | None = None              # protected subject (RFC 9788), if any
    signature: dict | None = None           # {"status", "fingerprint", "source", "from_match"}
    reason: str = ""
    inner_headers: dict = field(default_factory=dict)
    stored: bool = False                    # kept for the user's search (admin setting)
    kind: str = "pgp"                       # pgp | smime

    @property
    def is_open(self) -> bool:
        return self.state == "open" and self.raw is not None


def _e2e_result(s: Session, message_id: int) -> dict | None:
    row = s.scalar(select(AnalysisResult).where(AnalysisResult.message_id == message_id,
                                                AnalysisResult.module == "e2e")
                   .order_by(AnalysisResult.id.desc()).limit(1))
    return row.result if row is not None and isinstance(row.result, dict) else None


def _find(node: e2emod.Node, path: str) -> e2emod.Node | None:
    for n in e2emod.iter_nodes(node):
        if n.path == path:
            return n
    return None


def _ciphertext(raw: bytes, item: dict) -> tuple[bytes | None, str]:
    """The OpenPGP message of an encrypted item and its form (pgp-mime | inline)."""
    root = e2emod.walk(raw if b"\r\n" in raw[:4096] else raw.replace(b"\n", b"\r\n"))
    node = _find(root, item.get("path") or "")
    if node is None:
        return None, ""
    form = item.get("form")
    if form == "pgp-mime" and node.ctype == "multipart/encrypted" and len(node.children) >= 2:
        data = node.children[1].decoded(MAX_CIPHERTEXT)
        blocks = e2emod.pgp.dearmor(data)
        return (blocks[0][1] if blocks else data), "pgp-mime"
    if form == "inline" and node.ctype == "text/plain":
        data = node.decoded(MAX_CIPHERTEXT).strip()
        # only a body that is nothing but the PGP message – no text around it to mix in
        if data.startswith(b"-----BEGIN PGP MESSAGE-----") and data.endswith(b"-----END PGP MESSAGE-----"):
            blocks = e2emod.pgp.dearmor(data)
            if blocks and blocks[0][0] == "MESSAGE":
                return blocks[0][1], "inline"
    return None, ""


def _outer_headers(raw: bytes, drop: tuple[str, ...] = ()) -> bytes:
    """The header section without the MIME lines (they belong to the ciphertext)."""
    end = raw.find(b"\r\n\r\n")
    sep = b"\r\n"
    if end < 0:
        end, sep = raw.find(b"\n\n"), b"\n"
    head = raw[:end] if end >= 0 else raw
    lines, keep = [], False
    for line in head.split(sep):
        if not line:
            continue
        if line[:1] in (b" ", b"\t"):
            if keep:
                lines.append(line)
            continue
        name = line.split(b":", 1)[0].strip().lower().decode("latin-1", "replace")
        keep = name not in MIME_HEADERS and name not in drop
        if keep:
            lines.append(line)
    return b"\r\n".join(lines) + b"\r\n"


def _sender_certs(s: Session, msg: Message, raw: bytes, store=None) -> list[tuple[bytes, str]]:
    """Certificates that may have signed the mail: the key whose fingerprint the user
    compared with the sender (confirmed by the user, K45), app users (internal
    directory, confirmed), Web Key Directory (confirmed) and the mail's Autocrypt key (not)."""
    from ..analysis import sender_keys
    addr = (msg.from_addr or "").strip().lower()
    out: list[tuple[bytes, str]] = []
    uid = tenancy.user_id()
    sure = keystore.user_prefs(s, uid)["confirmed"].get(keystore.norm_address(addr)) if addr and uid else None
    if sure and store is not None:
        from .. import cryptosend
        try:
            key = cryptosend.find_keys(s, store, [addr], {keystore.norm_address(addr): sure}).get(
                keystore.norm_address(addr))
        except Exception:                           # noqa: BLE001 – a key look-up never breaks reading
            log.exception("confirmed key of the sender")
            key = None
        if key is not None and key.trust == "confirmed":
            out.append((key.data, "confirmed"))
    if addr:
        for row in keystore.directory_lookup(s, [addr]).get(addr, [])[:5]:
            out.append((row.public_data, "app"))
        for data in sender_keys(s, addr):          # PeerKey is shared, public data
            out.append((data, "wkd"))
    from ..parsing import raw_headers
    for name, value in raw_headers(raw):
        if name.lower() == "autocrypt":
            ac = e2emod.parse_autocrypt(value)
            if ac and ac["addr"] == addr:
                out.append((ac["keydata"], "mail"))
                break
    return out


def _signature(signers: tuple[str, ...], certs: list[tuple[bytes, str]],
               bad: tuple[str, ...] = (), unknown: tuple[str, ...] = ()) -> dict | None:
    if not signers and bad:
        # a known sender's signature that does not match the content (SR7 C6)
        source = next((src for data, src in certs if _fpr(data) == bad[0]), None)
        return {"status": "invalid", "fingerprint": bad[0], "source": source, "confirmed": False,
                "from_match": True}
    if not signers and unknown:
        # signed, but by a key that is not known here (K44)
        return {"status": "unknown_key", "fingerprint": unknown[0], "source": None, "confirmed": False,
                "from_match": False}
    if not signers:
        return None
    for data, source in certs:
        try:
            fpr = pgpcrypt.info(data).fingerprint.lower()
        except pgpcrypt.PgpError:
            continue
        if fpr in signers:
            return {"status": "valid", "fingerprint": fpr, "source": source,
                    "confirmed": source in ("confirmed", "app", "wkd"), "from_match": True}
    return {"status": "valid", "fingerprint": signers[0], "source": None, "confirmed": False, "from_match": False}


def _fpr(data: bytes) -> str | None:
    try:
        return pgpcrypt.info(data).fingerprint.lower()
    except pgpcrypt.PgpError:
        return None


def _inner_view(outer: bytes, decrypted: bytes, form: str) -> tuple[bytes, dict]:
    """Stand-in message and protected header values (RFC 9788)."""
    if form == "inline":
        text = decrypted.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        return outer + b"Content-Type: text/plain; charset=utf-8\r\nMIME-Version: 1.0\r\n\r\n" + text, {}
    entity = decrypted if b"\r\n" in decrypted[:4096] else decrypted.replace(b"\n", b"\r\n")
    node = e2emod.walk(entity)
    inner: dict = {}
    hp = node.param("hp") or ("clear" if node.param("protected-headers") else "")
    if hp:
        from ..parsing import decode_header_value
        inner = {k: decode_header_value(str(node.headers.get(k))) for k in PROTECTED if node.headers.get(k)}
    if inner.get("Subject"):
        # the protected subject replaces the "..." or "[...]" of the way (RFC 9788) – in the view, in
        # answers and forwards; the addresses stay those the outer checks (DMARC) were about
        outer = _outer_headers(outer + b"\r\n", ("subject",))
    return outer + b"MIME-Version: 1.0\r\n" + entity, inner


def open_for_view(s: Session, request: Request, msg: Message, raw: bytes, remember: bool = False) -> Opened:
    """Decrypt a mail for the signed-in user, if it is encrypted and the user can."""
    data = _e2e_result(s, msg.id)
    if not data or not data.get("encrypted"):
        return Opened("plain")
    items = [i for i in data.get("items") or [] if isinstance(i, dict) and i.get("what") == "encrypted"]
    pgp_items = [i for i in items if i.get("kind") == "pgp"]
    policy = keystore.load_policy(s)
    if not policy.enabled:
        return Opened("off", kind="pgp") if pgp_items else Opened("smime", kind="smime")
    if {h.get("code") for h in data.get("hints") or [] if isinstance(h, dict)} & UNSAFE_HINTS:
        return Opened("unsafe", reason="Ohne Integritätsschutz, in HTML eingebettet oder zwischen fremde "
                                       "HTML-Teile gesetzt (EFAIL-Muster).", kind="pgp" if pgp_items else "smime")
    if not pgp_items:
        return _open_smime(s, request, msg, raw, [i for i in items if i.get("kind") == "smime"], policy, remember)
    item = pgp_items[0]
    ciphertext, form = _ciphertext(raw, item)
    if not ciphertext:
        return Opened("unsafe", reason="Der verschlüsselte Teil steht nicht allein, sondern mit anderem Text vermischt.")
    uid = tenancy.user_id()
    if uid is None or keystore.get_ring(s, uid) is None:
        return Opened("nokeys")
    from . import keysweb
    key = keysweb.try_ring_key(s, request, uid)
    if key is None:
        return Opened("locked")
    certs = _sender_certs(s, msg, raw, request.app.state.store)
    for k in keystore.all_keys(s, uid)[:20]:
        try:
            secret = keystore.secret_of(s, uid, key, k)
            out = pgpcrypt.decrypt(ciphertext, secret, [c for c, _ in certs])
        except (keystore.KeystoreError, pgpcrypt.PgpError):
            continue
        view, inner = _inner_view(_outer_headers(raw), out.data, form)
        sig = _signature(out.signers, certs, out.bad_signers, out.unknown_signers)
        if sig is None:
            sig = _inner_signature(view, msg, certs)
        stored = bool(remember and policy.keep_plaintext
                      and _remember(s, request, uid, msg, view, inner.get("Subject")))
        return Opened("open", view, inner.get("Subject"), sig, inner_headers=inner, stored=stored)
    return Opened("notmine")


def _open_smime(s: Session, request: Request, msg: Message, raw: bytes, items: list[dict], policy,
                remember: bool) -> Opened:
    """An S/MIME enveloped mail, with the user's imported certificate. Only a mail
    that is nothing but the encrypted entity is opened (no parts around it)."""
    from .. import smimecrypt
    uid = tenancy.user_id()
    keys = keystore.all_keys(s, uid, kind="smime") if uid is not None else []
    if not items or not keys:
        return Opened("smime", kind="smime")
    root = e2emod.walk(raw if b"\r\n" in raw[:4096] else raw.replace(b"\n", b"\r\n"))
    if root.ctype not in ("application/pkcs7-mime", "application/x-pkcs7-mime") or items[0].get("path") != root.path:
        return Opened("unsafe", reason="Der verschlüsselte Teil steht nicht allein, sondern mit anderem Text vermischt.",
                      kind="smime")
    from . import keysweb
    key = keysweb.try_ring_key(s, request, uid)
    if key is None:
        return Opened("locked", kind="smime")
    der = root.decoded(smimecrypt.MAX_CMS)
    serials = smimecrypt.recipient_serials(der)
    failed = False
    for k in keys[:20]:
        try:
            entity = smimecrypt.decrypt(der, k.public_data, keystore.secret_of(s, uid, key, k))
        except (keystore.KeystoreError, smimecrypt.SmimeError) as exc:
            try:
                mine = smimecrypt.serial_of(k.public_data) in serials
            except ValueError:
                mine = False
            if mine:
                failed = True
                log.info("S/MIME message %s: own certificate listed, decryption failed: %s", msg.id, exc)
            continue
        view, inner = _inner_view(_outer_headers(raw), entity, "mime")
        sig = _inner_signature(view, msg, _sender_certs(s, msg, raw, request.app.state.store),
                               _smime_roots(request))
        stored = bool(remember and policy.keep_plaintext
                      and _remember(s, request, uid, msg, view, inner.get("Subject")))
        return Opened("open", view, inner.get("Subject"), sig, inner_headers=inner, stored=stored, kind="smime")
    if failed:
        # the mail names the user's certificate – not "someone else's key" (SR7 B6)
        return Opened("error", reason="Die Mail ist an dein Zertifikat verschlüsselt, das Verfahren wird hier "
                                      "aber nicht unterstützt (z. B. AES-GCM oder ein EC-Schlüssel).", kind="smime")
    return Opened("notmine", kind="smime")


def _smime_roots(request: Request) -> str | None:
    config = getattr(request.app.state, "config", None)
    return getattr(getattr(config, "checks", None), "smime_roots", None) or None


def _remember(s: Session, request: Request, uid: int, msg: Message, view: bytes, subject: str | None) -> bool:
    """Admin setting "store decrypted text for search" – never under strict protection.
    Written in a short transaction of its own (the page's session only reads)."""
    ring = keystore.get_ring(s, uid)
    if ring is None or ring.mode != "standard":
        return False
    from ..db import session_scope
    from ..parsing import body_text
    with session_scope(request.app.state.factory) as w:
        keystore.store_decrypted(w, uid, msg.id, subject or msg.subject, body_text(view))
    return True


def _inner_signature(view: bytes, msg: Message, certs: list[tuple[bytes, str]],
                     smime_roots: str | None = None) -> dict | None:
    """A PGP/MIME signature inside the encrypted part (multipart/signed): checked
    as in the analysis, with the app users' and WKD keys as confirmed keys."""
    from datetime import datetime, timezone

    from ..analysis.base import AnalysisContext
    from ..parsing import raw_headers
    ctx = AnalysisContext(raw=view, headers=raw_headers(view), dns=None, now=datetime.now(timezone.utc),
                          peer_keys=[c for c, src in certs if src in ("confirmed", "app", "wkd")],
                          smime_roots=smime_roots)
    try:
        res = e2emod.E2eModule().run(ctx)
    except Exception:                               # noqa: BLE001 – the display never fails on this
        log.exception("inner signature of message %s not checked", msg.id)
        return None
    sig = (res.data or {}).get("signature")
    if not isinstance(sig, dict) or not sig.get("status"):
        return None
    return {"status": sig["status"], "fingerprint": None, "source": "inner",
            "confirmed": bool(sig.get("confirmed")), "from_match": sig.get("from_match") is not False}


def display_raw(s: Session, request: Request, msg: Message, raw: bytes,
                remember: bool = False) -> tuple[bytes, Opened]:
    """What the message frame, attachments and link checks work on."""
    try:
        opened = open_for_view(s, request, msg, raw, remember)
    except Exception:                               # noqa: BLE001 – never break reading a mail
        log.exception("message %s not decrypted", msg.id)
        opened = Opened("error")
    if remember and opened.is_open:
        _note_subject(s, request, msg, opened)
    return (opened.raw if opened.is_open else raw), opened


# ------------------------------------------------------------------ subjects for the mail list
# A user may have the protected subject of encrypted mail shown in the mail list (Settings →
# Encryption). Only mails whose visible subject is a placeholder ("...") are opened for it, in
# the background after the list is shown (subjectsweb.py) and when the mail itself is opened.
# The subject is kept sealed with the ring key (keystore.seal_subject), never as plain text.
SUBJECT_MAX_SIZE = 5 * 1024 * 1024      # larger mails show their subject after they were opened once
# what a try leaves behind; locked, nokeys and off leave nothing: they can change at any time
_SUBJECT_STATE = {"open": "ok", "plain": "none", "notmine": "notmine", "smime": "notmine",
                  "unsafe": "unsafe", "error": "error"}


def hidden_subject(subject: str | None) -> bool:
    """The placeholder a protected subject leaves on the way ("...", "[...]")."""
    return bool(subject) and subject.strip().lower() in e2emod.HIDDEN_SUBJECTS


def _keep_subject(request: Request, uid: int, key: bytes, message_id: int, subject: str | None, state: str) -> None:
    """Written in a short transaction of its own (the page's session only reads)."""
    from ..db import session_scope
    with session_scope(request.app.state.factory) as w:
        keystore.seal_subject(w, uid, key, message_id, subject, state)


def _inner_subject(opened: Opened) -> str | None:
    subject = (opened.subject or "").strip()
    return None if not subject or hidden_subject(subject) else subject


def _note_subject(s: Session, request: Request, msg: Message, opened: Opened) -> None:
    """A mail was opened: its subject is there for the list from now on."""
    try:
        uid = tenancy.user_id()
        if uid is None or not hidden_subject(msg.subject) or not keystore.list_subjects_on(s, uid):
            return
        from . import keysweb
        key = keysweb.try_ring_key(s, request, uid)
        if key is not None:
            _keep_subject(request, uid, key, msg.id, _inner_subject(opened), "ok")
    except Exception:                               # noqa: BLE001 – never break reading a mail
        log.exception("subject of message %s not kept", msg.id)


def list_subjects(s: Session, request: Request, message_ids: list[int]) -> tuple[dict[int, str], set[int]]:
    """For a page of the mail list: the kept subjects of these mails (all with a placeholder
    as subject), and the mails to ask for in the background."""
    uid = tenancy.user_id()
    if not message_ids or uid is None or not keystore.list_subjects_on(s, uid):
        return {}, set()
    from . import keysweb
    key = keysweb.try_ring_key(s, request, uid)
    if key is None:                                 # strict protection, not unlocked: as without the switch
        return {}, set()
    subjects, known = keystore.sealed_subjects(s, uid, key, message_ids)
    return subjects, set(message_ids) - known


def open_subject(s: Session, request: Request, uid: int, key: bytes, msg: Message) -> str | None:
    """Decrypt one mail for its subject and keep the result (or why there is none)."""
    if not hidden_subject(msg.subject):
        state, subject = "none", None
    elif (msg.size or 0) > SUBJECT_MAX_SIZE:
        state, subject = "large", None
    else:
        try:
            raw = request.app.state.store.get(msg.sha256)
        except FileNotFoundError:                   # the original may come back: nothing is noted
            return None
        # noted first: the library sets no limit to what a prepared mail unpacks to, and a mail
        # that ends the process here must not do so again on every view of the list
        _keep_subject(request, uid, key, msg.id, None, "tried")
        try:
            opened = open_for_view(s, request, msg, raw)
        except Exception:                           # noqa: BLE001
            log.exception("message %s not decrypted for the list", msg.id)
            opened = Opened("error")
        state = _SUBJECT_STATE.get(opened.state)
        if state is None:
            return None
        subject = _inner_subject(opened) if opened.is_open else None
    _keep_subject(request, uid, key, msg.id, subject, state)
    return subject
