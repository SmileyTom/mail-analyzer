"""Sending with OpenPGP (stage 3): find the recipients' keys, encrypt or sign
a built mail, add the Autocrypt header.

Keys of recipients, best first:

* ``app``       – another user of this app (internal key directory),
* ``autocrypt`` – learned from the newest mail of that address the user
  received *with a passing DKIM or DMARC check* (Autocrypt header; a header
  in an unauthenticated mail could be planted by anyone),
* ``wkd``       – the Web Key Directory of the domain (peer_key, fetched by
  the domain checks).

Format: PGP/MIME (RFC 3156). The inner entity carries the protected header
fields (RFC 9788, ``hp="cipher"`` and the older ``protected-headers="v1"``);
outside, the subject becomes "..." when the admin keeps subjects protected.
Every encrypted mail is also encrypted to the sender's own key so the copy in
"Sent" stays readable. Bcc recipients are never written into the protected
headers.
"""

from __future__ import annotations

import base64
import logging
import secrets
from dataclasses import dataclass, field

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import keystore, pgpcrypt
from .models import Message, PeerKey

log = logging.getLogger("mailanalyzer.keys")

HIDDEN_SUBJECT = "..."
PROTECTED = ("from", "to", "cc", "reply-to", "subject", "date", "message-id", "in-reply-to", "references")
CONTENT = ("content-type", "content-transfer-encoding", "mime-version")
MAX_LEARN = 5                 # newest mails of an address checked for an Autocrypt header
MODES = ("auto", "encrypt", "sign", "smime", "off")   # smime: signed with the own S/MIME certificate


class CryptoError(ValueError):
    """Shown to the writer; the mail is not sent."""


@dataclass
class RecipientKey:
    address: str
    data: bytes
    fingerprint: str
    source: str               # app | autocrypt | wkd
    prefer_encrypt: bool = False


@dataclass
class Plan:
    """What happens with a mail: ``action`` is encrypt | sign | plain."""
    action: str
    possible: bool                                  # every recipient has a key and the sender too
    missing: list[str] = field(default_factory=list)
    keys: dict[str, RecipientKey] = field(default_factory=dict)
    reason: str = ""                                # why not (German, translated in the UI)
    locked: bool = False


# ------------------------------------------------------------------ keys of recipients
def _usable(data: bytes) -> str | None:
    """Fingerprint of a certificate one can encrypt to (not revoked, has an encryption key)."""
    try:
        info = pgpcrypt.info(data)
        if info.revoked:
            return None
        pgpcrypt.encrypt(b"x", [data], armor=False)
        return info.fingerprint
    except pgpcrypt.PgpError:
        return None


def _learned(s: Session, store, address: str) -> RecipientKey | None:
    from .analysis.e2e import parse_autocrypt
    from .parsing import raw_headers
    rows = s.scalars(select(Message).where(Message.from_addr == address,
                                           or_(Message.auth_dmarc == "pass", Message.auth_dkim == "pass"))
                     .order_by(Message.date.desc().nulls_last(), Message.id.desc()).limit(MAX_LEARN))
    for msg in rows:
        try:
            raw = store.get(msg.sha256)
        except (FileNotFoundError, OSError):
            continue
        for name, value in raw_headers(raw):
            if name.lower() != "autocrypt":
                continue
            ac = parse_autocrypt(value)
            if ac is None or ac["addr"] != address:
                continue
            fpr = _usable(ac["keydata"])
            if fpr:
                return RecipientKey(address, ac["keydata"], fpr, "autocrypt", ac["prefer_encrypt"])
        # the newest authenticated mail without a header ends the search (Autocrypt: key no longer offered)
        return None
    return None


def find_keys(s: Session, store, addresses: list[str]) -> dict[str, RecipientKey | None]:
    out: dict[str, RecipientKey | None] = {}
    wanted = [keystore.norm_address(a) for a in addresses if a]
    directory = keystore.directory_lookup(s, wanted)
    for addr in wanted:
        if addr in out:
            continue
        found = None
        for row in directory.get(addr, []):
            if _usable(row.public_data):
                found = RecipientKey(addr, row.public_data, row.fingerprint, "app", True)
                break
        if found is None:
            found = _learned(s, store, addr)
        if found is None:
            for data in s.scalars(select(PeerKey.key_data).where(PeerKey.address == addr,
                                                                  PeerKey.status == "ok").limit(3)):
                fpr = _usable(data) if data else None
                if fpr:
                    found = RecipientKey(addr, data, fpr, "wkd", False)
                    break
        out[addr] = found
    return out


def plan(s: Session, store, policy: keystore.EncryptionPolicy, mode: str, sender: str,
         rcpts: list[str], has_bcc: bool, own_key: bool, unlocked: bool, own_smime: bool = False) -> Plan:
    """What the send button will do (also shown while writing)."""
    mode = mode if mode in MODES else "auto"
    if not policy.enabled or mode == "off":
        return Plan("plain", False, reason="" if policy.enabled else "Verschlüsselung ist nicht eingeschaltet.")
    if mode == "smime":
        return Plan("smime", own_smime, locked=not unlocked,
                    reason="" if own_smime else "Für deine Absenderadresse gibt es kein gültiges S/MIME-Zertifikat.")
    if not own_key:
        return Plan("plain", False, reason="Für deine Absenderadresse gibt es noch keinen Schlüssel.")
    if mode == "sign":
        return Plan("sign", True, locked=not unlocked)
    keys = find_keys(s, store, rcpts)
    missing = [a for a, k in keys.items() if k is None]
    good = {a: k for a, k in keys.items() if k is not None}
    possible = not missing and bool(good)
    if mode == "encrypt":
        return Plan("encrypt", possible, missing, good,
                    "" if possible else "Für diese Empfänger fehlt ein Schlüssel.", locked=not unlocked)
    # auto: encrypt when every recipient has a key – but not when Bcc recipients would be
    # revealed (their key ids are visible in the encrypted mail)
    if possible and policy.auto_encrypt and not has_bcc:
        return Plan("encrypt", True, [], good, locked=not unlocked)
    reason = ("Mit Blindkopie wird nicht automatisch verschlüsselt." if possible and has_bcc else
              "Nicht alle Empfänger haben einen Schlüssel." if missing else "")
    return Plan("plain", possible, missing, good, reason)


# ------------------------------------------------------------------ building
def _split(data: bytes) -> tuple[list[bytes], bytes]:
    end = data.find(b"\r\n\r\n")
    head, body = data[:end], data[end + 4:]
    fields: list[bytes] = []
    for line in head.split(b"\r\n"):
        if line[:1] in (b" ", b"\t") and fields:
            fields[-1] += b"\r\n" + line
        else:
            fields.append(line)
    return fields, body


def _name(field_: bytes) -> str:
    return field_.split(b":", 1)[0].strip().lower().decode("latin-1", "replace")


def _with_params(content_type: bytes, params: str) -> bytes:
    return content_type.rstrip() + b";\r\n " + params.encode()


def _inner(fields: list[bytes], body: bytes, hp: str) -> bytes:
    """The cryptographic payload: content header fields plus protected copies (RFC 9788)."""
    content = [f for f in fields if _name(f) in ("content-type", "content-transfer-encoding")]
    content = [(_with_params(f, f'hp="{hp}"; protected-headers="v1"') if _name(f) == "content-type" else f)
               for f in content]
    protected = [f for f in fields if _name(f) in PROTECTED]
    return b"\r\n".join(content + protected) + b"\r\n\r\n" + body


def autocrypt_header(address: str, public: bytes, mutual: bool) -> bytes:
    data = base64.b64encode(public).decode()
    lines = [data[i:i + 72] for i in range(0, len(data), 72)]
    value = f"addr={address}; " + ("prefer-encrypt=mutual; " if mutual else "") + "keydata="
    return ("Autocrypt: " + value + "\r\n " + "\r\n ".join(lines)).encode()


def add_header(data: bytes, header: bytes) -> bytes:
    end = data.find(b"\r\n\r\n")
    return data[:end] + b"\r\n" + header + data[end:]


def _outer(fields: list[bytes], protect_subject: bool) -> list[bytes]:
    out = []
    for f in fields:
        name = _name(f)
        if name in CONTENT:
            continue
        if name == "subject" and protect_subject:
            out.append(b"Subject: " + HIDDEN_SUBJECT.encode())
            continue
        out.append(f)
    return out


def encrypt_mail(data: bytes, recipients: list[bytes], own_public: bytes, own_secret: bytes,
                 protect_subject: bool) -> bytes:
    """PGP/MIME encrypted and signed mail from a built (unencrypted) one."""
    fields, body = _split(data)
    inner = _inner(fields, body, "cipher")
    armored = pgpcrypt.encrypt(inner, recipients + [own_public], signer=own_secret, armor=True)
    boundary = "=_ma_enc_" + secrets.token_hex(12)
    head = _outer(fields, protect_subject) + [
        b"MIME-Version: 1.0",
        f'Content-Type: multipart/encrypted;\r\n protocol="application/pgp-encrypted";\r\n boundary="{boundary}"'
        .encode()]
    parts = (f"This is an OpenPGP/MIME encrypted message (RFC 4880 and 3156)\r\n"
             f"--{boundary}\r\nContent-Type: application/pgp-encrypted\r\n"
             f"Content-Description: PGP/MIME version identification\r\n\r\nVersion: 1\r\n\r\n"
             f"--{boundary}\r\nContent-Type: application/octet-stream; name=\"encrypted.asc\"\r\n"
             f"Content-Description: OpenPGP encrypted message\r\n"
             f"Content-Disposition: inline; filename=\"encrypted.asc\"\r\n\r\n").encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    return b"\r\n".join(head) + b"\r\n\r\n" + parts + armored.rstrip(b"\r\n").replace(b"\r\n", b"\n") \
        .replace(b"\n", b"\r\n") + tail


def sign_mail(data: bytes, own_secret: bytes) -> bytes:
    """PGP/MIME signed (not encrypted) mail; the subject stays readable."""
    fields, body = _split(data)
    signed = _inner(fields, body, "clear")
    sig = pgpcrypt.sign_detached(signed, own_secret, armor=True).replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    boundary = "=_ma_sig_" + secrets.token_hex(12)
    head = _outer(fields, False) + [
        b"MIME-Version: 1.0",
        (f'Content-Type: multipart/signed; micalg=pgp-sha512;\r\n protocol="application/pgp-signature";'
         f'\r\n boundary="{boundary}"').encode()]
    return (b"\r\n".join(head) + b"\r\n\r\n" + f"--{boundary}\r\n".encode() + signed +
            f"\r\n--{boundary}\r\nContent-Type: application/pgp-signature; name=\"signature.asc\"\r\n"
            f"Content-Disposition: attachment; filename=\"signature.asc\"\r\n\r\n".encode() +
            sig.rstrip(b"\r\n") + f"\r\n--{boundary}--\r\n".encode())


def smime_sign_mail(data: bytes, public: bytes, secret: bytes) -> bytes:
    """S/MIME signed (multipart/signed, RFC 8551) with the user's own certificate."""
    from . import smimecrypt
    fields, body = _split(data)
    return smimecrypt.signed_mail(_outer(fields, False), _inner(fields, body, "clear"), public, secret)


def own_smime(s: Session, uid: int, address: str):
    """The user's valid S/MIME certificate for an address (newest first)."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    for k in keystore.active_keys(s, uid, address, kind="smime"):
        exp = k.expires_at
        if exp is not None and exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp is None or exp > now:
            return k
    return None


def own_key(s: Session, uid: int, address: str):
    keys = keystore.active_keys(s, uid, address)
    return keys[0] if keys else None
