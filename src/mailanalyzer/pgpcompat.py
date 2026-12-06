"""OpenPGP keys that older mail programs can write to (Review 7, B3).

The app's v4 keys come from Sequoia (profile RFC 4880). Their self-signatures
announce "Features: SEIPDv1 + SEIPDv2", so every sender that knows SEIPDv2
(RFC 9580, e.g. Sequoia-based programs) encrypts to them with AEAD (OCB); all
others use SEIPDv1, which the app reads. The risk is reading: after a key
export, programs without SEIPDv2 (Thunderbird, GnuPG 2.2/2.4) cannot read
such mail (Thunderbird shows it empty). GnuPG 2.5 writes LibrePGP's own OCB
packet (tag 20) to keys that announce it, not SEIPDv2. A *compatible* key announces SEIPDv1 only: the app issues the two
self-signatures again – the direct-key signature and the user id binding –
with ``Features 0x01``. Key material and fingerprint stay the same; the newer
self-signature takes the place of the older one in every program.

Only the app's own generated keys are touched (Ed25519 primary key, v4,
secret part not protected by a passphrase – sealed by the key ring instead).
"""

from __future__ import annotations

import hashlib
import os
import struct
import time

from . import pgp
from .pgpprotect import _header, _public_end

SEIPD1 = 0x01
SEIPD2 = 0x08
_SELF_TYPES = {0x10, 0x11, 0x12, 0x13, 0x1F}
_ED25519_OID = bytes.fromhex("2b06010401da470f01")
_SALT_NOTATION = b"salt@notations.sequoia-pgp.org"
_HASH = 10                                  # SHA-512, as Sequoia
_SUB_CREATED, _SUB_ISSUER, _SUB_NOTATION, _SUB_FEATURES, _SUB_AEAD_PREFS = 2, 16, 20, 30, 39


class CompatError(pgp.PgpError):
    pass


# ------------------------------------------------------------------ encoding
def _subpackets(data: bytes) -> list[tuple[int, bytes]]:
    """Signature subpackets as (type octet with its critical bit, body)."""
    out, i = [], 0
    while i < len(data):
        l0 = data[i]
        if l0 < 192:
            ln, i = l0, i + 1
        elif l0 < 255:
            ln, i = ((l0 - 192) << 8) + data[i + 1] + 192, i + 2
        else:
            ln, i = struct.unpack(">I", data[i + 1:i + 5])[0], i + 5
        if ln == 0 or i + ln > len(data):
            raise CompatError("broken signature subpacket")
        out.append((data[i], data[i + 1:i + ln]))
        i += ln
    return out


def _encode_subpackets(items: list[tuple[int, bytes]]) -> bytes:
    out = b""
    for kind, body in items:
        n = len(body) + 1
        if n < 192:
            ln = bytes([n])
        elif n < 8384:
            n2 = n - 192
            ln = bytes([(n2 >> 8) + 192, n2 & 0xFF])
        else:
            ln = b"\xff" + struct.pack(">I", n)
        out += ln + bytes([kind]) + body
    return out


def _mpi(value: bytes) -> bytes:
    value = value.lstrip(b"\x00")
    bits = int.from_bytes(value, "big").bit_length()
    return struct.pack(">H", bits) + value


def _sig_parts(body: bytes) -> tuple[list[tuple[int, bytes]], list[tuple[int, bytes]]]:
    """Hashed and unhashed subpackets of a v4 signature."""
    if len(body) < 10 or body[0] != 4:
        raise CompatError("not a v4 signature")
    hl = struct.unpack(">H", body[4:6])[0]
    hashed = body[6:6 + hl]
    ul = struct.unpack(">H", body[6 + hl:8 + hl])[0]
    unhashed = body[8 + hl:8 + hl + ul]
    return _subpackets(hashed), _subpackets(unhashed)


# ------------------------------------------------------------------ reading
def _features_of(sig_body: bytes) -> int | None:
    try:
        hashed, _ = _sig_parts(sig_body)
    except (CompatError, IndexError, struct.error):
        return None
    for kind, body in hashed:
        if kind & 0x7F == _SUB_FEATURES and body:
            return body[0]
    return None


def _self_signatures(pkts: list[pgp.Packet]) -> list[tuple[int, int, pgp.Signature]]:
    """(packet index, index of the user id it binds or -1, signature) for the
    primary key's own direct-key and user id signatures (before the first subkey)."""
    if not pkts or pkts[0].tag not in (5, 6):
        return []
    primary = pgp.parse_key(pkts[0].body[:_public_end(pkts[0].body)])
    out, uid_at = [], -1
    for i, p in enumerate(pkts[1:], 1):
        if p.tag in (7, 14):
            break
        if p.tag == 13:
            uid_at = i
        elif p.tag == 17:
            uid_at = -2                      # user attribute: left alone
        elif p.tag == 2:
            try:
                sig = pgp.parse_signature(p.body)
            except pgp.PgpError:
                continue
            mine = primary.fingerprint in sig.issuer_fps or primary.key_id in sig.issuer_ids
            if not mine or sig.sig_type not in _SELF_TYPES or uid_at == -2:
                continue
            if (sig.sig_type == 0x1F) != (uid_at == -1):
                continue
            out.append((i, uid_at, sig))
    return out


def features(data: bytes) -> int | None:
    """The Features a key announces: those of its newest self-signature (user id
    binding or direct key). ``data``: a certificate or secret key, binary or armored."""
    pkts = _packets(data)
    sigs = _self_signatures(pkts)
    if not sigs:
        return None
    newest = max(sigs, key=lambda t: t[2].created or 0)
    return _features_of(pkts[newest[0]].body)


def announces_seipd2(data: bytes) -> bool:
    try:
        f = features(data)
    except (pgp.PgpError, IndexError, struct.error):
        return False
    return bool(f is not None and f & SEIPD2)


def _packets(data: bytes) -> list[pgp.Packet]:
    if data.lstrip()[:5] == b"-----":
        blocks = pgp.dearmor(data)
        data = blocks[0][1] if blocks else b""
    return pgp.packets(data)


# ------------------------------------------------------------------ writing
def _ed25519_secret(body: bytes):
    """The private key of an unprotected v4 EdDSA (legacy) Ed25519 secret key packet."""
    from cryptography.hazmat.primitives.asymmetric import ed25519
    if body[0] != 4 or body[5] != 22:
        raise CompatError("Nur Ed25519-Schlüssel (v4) werden umgestellt.")
    if body[7:7 + body[6]] != _ED25519_OID:
        raise CompatError("Nur Ed25519-Schlüssel (v4) werden umgestellt.")
    pe = _public_end(body)
    if pe >= len(body) or body[pe] != 0:
        raise CompatError("Der geheime Schlüssel ist mit einer Passphrase geschützt.")
    bits = struct.unpack(">H", body[pe + 1:pe + 3])[0]
    raw = body[pe + 3:pe + 3 + (bits + 7) // 8]
    if len(raw) > 32:
        raise CompatError("Unerwartete Länge des geheimen Schlüssels.")
    sk = ed25519.Ed25519PrivateKey.from_private_bytes(raw.rjust(32, b"\x00"))
    from cryptography.hazmat.primitives import serialization
    point = sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    q = pgp.parse_key(body[:pe]).material["q"].to_bytes(33, "big")
    if q != b"\x40" + point:
        raise CompatError("Geheimer und öffentlicher Schlüssel passen nicht zusammen.")
    return sk, body[:pe]


def _resign(old: bytes, frame: bytes, sk, created: int, features_value: int) -> bytes:
    """A copy of the self-signature ``old`` with new Features, creation time and salt."""
    hashed, unhashed = _sig_parts(old)
    new_hashed: list[tuple[int, bytes]] = []
    for kind, body in hashed:
        t = kind & 0x7F
        if t == _SUB_CREATED:
            body = struct.pack(">I", created)
        elif t == _SUB_FEATURES:
            body = bytes([features_value]) + body[1:]
        elif t == _SUB_AEAD_PREFS:
            continue                         # no AEAD ciphersuites without SEIPDv2
        elif t == _SUB_NOTATION and _SALT_NOTATION in body:
            body = body[:-32] + os.urandom(32) if len(body) >= 32 + 8 + len(_SALT_NOTATION) else body
        new_hashed.append((kind, body))
    if not any(k & 0x7F == _SUB_FEATURES for k, _ in new_hashed):
        new_hashed.append((_SUB_FEATURES, bytes([features_value])))
    sub = _encode_subpackets(new_hashed)
    head = bytes([4, old[1], 22, _HASH]) + struct.pack(">H", len(sub)) + sub
    trailer = head + b"\x04\xff" + struct.pack(">I", len(head))
    digest = hashlib.sha512(frame + trailer).digest()
    raw = sk.sign(digest)
    tail = _encode_subpackets([(k, b) for k, b in unhashed if k & 0x7F == _SUB_ISSUER])
    return head + struct.pack(">H", len(tail)) + tail + digest[:2] + _mpi(raw[:32]) + _mpi(raw[32:])


def compatible(tsk: bytes, now: int | None = None) -> bytes:
    """The secret key (binary) with self-signatures that announce SEIPDv1 only.
    Older self-signatures of the same kind are dropped (the new ones replace them)."""
    pkts = _packets(tsk)
    if not pkts or pkts[0].tag != 5:
        raise CompatError("Kein geheimer Schlüssel.")
    sk, public_body = _ed25519_secret(pkts[0].body)
    key_frame = b"\x99" + struct.pack(">H", len(public_body)) + public_body
    sigs = _self_signatures(pkts)
    if not sigs:
        raise CompatError("Keine Selbstsignatur gefunden.")
    newest_time = max(s.created or 0 for _, _, s in sigs)
    created = max(int(now if now is not None else time.time()), newest_time + 1)
    # the newest signature per user id (and of the direct key) is issued again
    newest: dict[int, tuple[int, pgp.Signature]] = {}
    for idx, uid_at, sig in sigs:
        if uid_at not in newest or (sig.created or 0) >= (newest[uid_at][1].created or 0):
            newest[uid_at] = (idx, sig)
    replace: dict[int, bytes] = {}
    drop = {idx for idx, _, _ in sigs}
    for uid_at, (idx, sig) in newest.items():
        if sig.sig_type == 0x1F:
            frame = key_frame
        else:
            uid = pkts[uid_at].body
            frame = key_frame + b"\xb4" + struct.pack(">I", len(uid)) + uid
        replace[idx] = _resign(pkts[idx].body, frame, sk, created, SEIPD1)
    out = b""
    for i, p in enumerate(pkts):
        if i in replace:
            out += _header(2, len(replace[i])) + replace[i]
        elif i in drop:
            continue
        else:
            out += _header(p.tag, len(p.body)) + p.body
    return out
