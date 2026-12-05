"""Protect an OpenPGP secret key with a passphrase for export.

Sequoia (pysequoia) can read password-protected keys but cannot put a
passphrase on one. The keys in the key ring are stored without an OpenPGP
passphrase (the key ring itself encrypts them), so for an export the secret
key packets are re-written here:

* v4 keys (RFC 4880, what Thunderbird, GnuPG and most programs read):
  S2K usage 254 – AES-256 in CFB mode, iterated and salted S2K with SHA-256,
  SHA-1 check value over the secret material (RFC 4880 §5.5.3).
* v6 keys (RFC 9580, the post-quantum expert option): S2K usage 253 –
  AEAD (OCB) with a key from Argon2id and HKDF (RFC 9580 §5.5.3, §3.7.1.4).

Only the secret key packets change; public parts, user IDs and signatures stay
byte for byte, so the fingerprint is the same. Every result is checked by
opening it again with Sequoia and the passphrase (see ``protect``).
"""

from __future__ import annotations

import hashlib
import os
import secrets
import struct

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
from cryptography.hazmat.primitives.ciphers.aead import AESOCB3
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .pgp import PgpError, packets

try:                                  # OpenPGP's CFB lives among the "decrepit" modes since cryptography 47
    from cryptography.hazmat.decrepit.ciphers.modes import CFB
except ImportError:                   # pragma: no cover – older cryptography
    from cryptography.hazmat.primitives.ciphers.modes import CFB

SECRET_TAGS = (5, 7)                 # secret key, secret subkey
AES256 = 9
SHA256 = 8
OCB = 2
S2K_ITERATED = 3
S2K_ARGON2 = 4
COUNT_OCTET = 0xFF                   # 65 011 712 octets hashed (GnuPG's default strength)
ARGON2_T, ARGON2_P, ARGON2_LOG_M = 3, 4, 16      # RFC 9580 §3.7.1.4, second recommended set (64 MiB)
MIN_PASSPHRASE = 12
SUGGEST_GROUPS, SUGGEST_GROUP_LEN = 5, 4
_SUGGEST_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"   # as the emergency code: no 0/o, 1/l/i

# length of the public key material for algorithms with fixed-size fields
_FIXED = {25: 32, 26: 56, 27: 32, 28: 57}


class ProtectError(PgpError):
    """The key cannot be protected for export (message for the user)."""


# ------------------------------------------------------------------ packet framing
def _header(tag: int, length: int) -> bytes:
    if length < 192:
        ln = bytes([length])
    elif length < 8384:
        length2 = length - 192
        ln = bytes([(length2 >> 8) + 192, length2 & 0xFF])
    else:
        ln = b"\xff" + struct.pack(">I", length)
    return bytes([0xC0 | tag]) + ln


def _skip_mpi(b: bytes, pos: int) -> int:
    if pos + 2 > len(b):
        raise ProtectError("truncated MPI")
    bits = struct.unpack(">H", b[pos:pos + 2])[0]
    end = pos + 2 + (bits + 7) // 8
    if end > len(b):
        raise ProtectError("truncated MPI")
    return end


def _public_end(body: bytes) -> int:
    """Where the public part of a v4/v6 key packet body ends."""
    version, algo = body[0], body[5]
    if version == 6:
        return 10 + struct.unpack(">I", body[6:10])[0]
    if version != 4:
        raise ProtectError(f"key version {version}")
    pos = 6
    if algo in (1, 2, 3):                       # RSA: n, e
        for _ in range(2):
            pos = _skip_mpi(body, pos)
    elif algo == 17:                            # DSA: p, q, g, y
        for _ in range(4):
            pos = _skip_mpi(body, pos)
    elif algo == 16:                            # Elgamal: p, g, y
        for _ in range(3):
            pos = _skip_mpi(body, pos)
    elif algo in (18, 19, 22):                  # ECDH, ECDSA, EdDSA (legacy): OID, point
        pos += 1 + body[pos]
        pos = _skip_mpi(body, pos)
        if algo == 18:                          # KDF parameters
            pos += 1 + body[pos]
    elif algo in _FIXED:
        pos += _FIXED[algo]
    else:
        raise ProtectError(f"public key algorithm {algo}")
    if pos > len(body):
        raise ProtectError("truncated key")
    return pos


def suggest_passphrase() -> str:
    """A random passphrase for an export: 20 characters out of 31 (about 99 bits) in groups
    of four. The v4 format allows only the iterated SHA-256 S2K, which graphics cards test
    quickly – a passphrase like this is what protects the file."""
    raw = "".join(secrets.choice(_SUGGEST_ALPHABET) for _ in range(SUGGEST_GROUPS * SUGGEST_GROUP_LEN))
    return "-".join(raw[i:i + SUGGEST_GROUP_LEN] for i in range(0, len(raw), SUGGEST_GROUP_LEN))


# ------------------------------------------------------------------ v4: CFB, iterated+salted S2K
def _s2k_iterated(passphrase: bytes, salt: bytes, count_octet: int) -> bytes:
    """RFC 4880 §3.7.1.3: salt + passphrase hashed over and over until ``count`` octets."""
    count = (16 + (count_octet & 15)) << ((count_octet >> 4) + 6)
    data = salt + passphrase
    count = max(count, len(data))
    full, rest = divmod(count, len(data))
    h = hashlib.sha256()
    block = data * 1024
    blocks, left = divmod(full, 1024)
    for _ in range(blocks):
        h.update(block)
    h.update(data * left)
    h.update(data[:rest])
    return h.digest()                    # 32 octets: the AES-256 key


def _protect_v4(body: bytes, public_end: int, passphrase: bytes) -> bytes:
    usage = body[public_end]
    if usage != 0:
        raise ProtectError("already protected")
    secret, checksum = body[public_end + 1:-2], body[-2:]
    if (sum(secret) & 0xFFFF) != struct.unpack(">H", checksum)[0]:
        raise ProtectError("checksum")
    salt, iv = os.urandom(8), os.urandom(16)
    key = _s2k_iterated(passphrase, salt, COUNT_OCTET)
    enc = Cipher(algorithms.AES(key), CFB(iv)).encryptor()
    sealed = enc.update(secret + hashlib.sha1(secret).digest()) + enc.finalize()
    s2k = bytes([S2K_ITERATED, SHA256]) + salt + bytes([COUNT_OCTET])
    return body[:public_end] + bytes([254, AES256]) + s2k + iv + sealed


# ------------------------------------------------------------------ v6: AEAD (OCB), Argon2id
def _protect_v6(tag: int, body: bytes, public_end: int, passphrase: bytes) -> bytes:
    usage = body[public_end]
    if usage != 0:
        raise ProtectError("already protected")
    secret = body[public_end + 1:]
    salt, nonce = os.urandom(16), os.urandom(15)
    ikm = Argon2id(salt=salt, length=32, iterations=ARGON2_T, lanes=ARGON2_P,
                   memory_cost=1 << ARGON2_LOG_M).derive(passphrase)
    info = bytes([0xC0 | tag, body[0], AES256, OCB])
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(ikm)
    # associated data: the packet type in OpenPGP format, then the public key packet fields
    sealed = AESOCB3(key).encrypt(nonce, secret, bytes([0xC0 | tag]) + body[:public_end])
    s2k = bytes([S2K_ARGON2]) + salt + bytes([ARGON2_T, ARGON2_P, ARGON2_LOG_M])
    fields = bytes([AES256, OCB, len(s2k)]) + s2k + nonce
    return body[:public_end] + bytes([253, len(fields)]) + fields + sealed


# ------------------------------------------------------------------ the whole key
def protect_packets(tsk: bytes, passphrase: str) -> bytes:
    """The binary key with every secret key packet protected by the passphrase."""
    pw = passphrase.encode()
    out = bytearray()
    found = 0
    for p in packets(tsk):
        body = p.body
        if p.tag in SECRET_TAGS:
            end = _public_end(body)
            body = (_protect_v6(p.tag, body, end, pw) if body[0] == 6 else _protect_v4(body, end, pw))
            found += 1
        out += _header(p.tag, len(body)) + body
    if not found:
        raise ProtectError("no secret key")
    return bytes(out)


def protect(tsk: bytes, passphrase: str) -> str:
    """ASCII-armored secret key, protected with the passphrase – checked by opening
    it again: it must sign and decrypt with the passphrase, and not without."""
    from . import pgpcrypt
    if len(passphrase) < MIN_PASSPHRASE:
        raise ProtectError("Die Passphrase ist zu kurz (mindestens 12 Zeichen).")
    try:
        protected = protect_packets(tsk, passphrase)
    except ProtectError:
        raise
    except Exception as exc:             # noqa: BLE001 – malformed packets
        raise ProtectError(f"cannot protect: {exc}") from exc
    if not pgpcrypt.opens_with(protected, passphrase) or pgpcrypt.opens_with(protected, None):
        raise ProtectError("check failed")
    return pgpcrypt.armor_secret(protected)
