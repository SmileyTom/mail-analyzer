"""OpenPGP – read packets, describe messages, check signatures (RFC 9580).

Read only: nothing here decrypts or signs. It covers what the analysis needs
without a key of the user:

* ASCII armor, packet framing (old and new format, partial lengths);
* who an encrypted message is for (PKESK v3/v6: key ID and algorithm), how it
  is protected (SEIPD v1 with MDC, SEIPD v2 with AEAD, or the old SED packet
  without integrity protection);
* public keys (v4 and v6) with their user IDs and subkeys, the self-signatures
  that bind them and revocations;
* signatures (v4 and v6) made with RSA, ECDSA (P-256/384/521), EdDSA (legacy
  and Ed25519) over binary or canonical text.

Every count and length is bounded, so a crafted message costs linear time.
Algorithms the code cannot check (e.g. post-quantum ML-DSA) are named, the
signature is then "not checkable" – never "valid".
"""

from __future__ import annotations

import base64
import binascii
import bz2
import hashlib
import re
import struct
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timezone

MAX_PACKETS = 500
MAX_INPUT = 4 * 1024 * 1024

PUBKEY_ALGOS = {1: "RSA", 2: "RSA", 3: "RSA", 16: "Elgamal", 17: "DSA", 18: "ECDH", 19: "ECDSA",
                20: "Elgamal", 22: "EdDSA", 25: "X25519", 26: "X448", 27: "Ed25519", 28: "Ed448",
                # post-quantum composites (RFC 9980)
                30: "ML-DSA-65+Ed25519", 31: "ML-DSA-87+Ed448", 35: "ML-KEM-768+X25519",
                36: "ML-KEM-1024+X448"}
POST_QUANTUM = {30, 31, 35, 36}
HASH_ALGOS = {1: "MD5", 2: "SHA-1", 3: "RIPEMD-160", 8: "SHA-256", 9: "SHA-384", 10: "SHA-512",
              11: "SHA-224", 12: "SHA3-256", 14: "SHA3-512"}
_HASHLIB = {1: "md5", 2: "sha1", 8: "sha256", 9: "sha384", 10: "sha512", 11: "sha224",
            12: "sha3_256", 14: "sha3_512"}
WEAK_HASHES = {1, 2, 3}
SYM_ALGOS = {1: "IDEA", 2: "3DES", 3: "CAST5", 4: "Blowfish", 7: "AES-128", 8: "AES-192", 9: "AES-256",
             10: "Twofish", 11: "Camellia-128", 12: "Camellia-192", 13: "Camellia-256"}
WEAK_SYM = {1, 2, 3, 4}
AEAD_ALGOS = {1: "EAX", 2: "OCB", 3: "GCM"}
CURVES = {
    bytes.fromhex("2a8648ce3d030107"): "P-256",
    bytes.fromhex("2b81040022"): "P-384",
    bytes.fromhex("2b81040023"): "P-521",
    bytes.fromhex("2b06010401da470f01"): "Ed25519",
    bytes.fromhex("2b060104019755010501"): "Curve25519",
    bytes.fromhex("2b2403030208010107"): "brainpoolP256r1",
    bytes.fromhex("2b240303020801010b"): "brainpoolP384r1",
    bytes.fromhex("2b240303020801010d"): "brainpoolP512r1",
}
SIG_TYPES = {0x00: "binary", 0x01: "text", 0x10: "uid", 0x11: "uid", 0x12: "uid", 0x13: "uid",
             0x18: "subkey", 0x19: "primary-binding", 0x1F: "direct", 0x20: "key-revocation",
             0x28: "subkey-revocation", 0x30: "uid-revocation"}


class PgpError(ValueError):
    pass


# ------------------------------------------------------------------ armor
_BEGIN = re.compile(rb"-----BEGIN PGP ([A-Z ,0-9/]{1,40})-----\r?\n")
MAX_BLOCKS = 20


def armor_blocks(data: bytes, limit: int = MAX_BLOCKS):
    """(kind, start, body start, body end) of armored blocks – plain ``find``
    instead of a lazy regex, and at most ``limit`` attempts, so a mail full of
    BEGIN lines without END costs linear time."""
    data = data[:MAX_INPUT]
    pos, tries = 0, 0
    while tries < limit:
        tries += 1
        m = _BEGIN.search(data, pos)
        if not m:
            return
        end = data.find(b"-----END PGP " + m.group(1) + b"-----", m.end())
        if end < 0:
            pos = m.end()
            continue
        yield m.group(1).decode(), m.start(), m.end(), end
        pos = end


def dearmor(data: bytes) -> list[tuple[str, bytes]]:
    """All armored blocks in ``data``: [(kind, binary)]. The CRC line is ignored
    (RFC 9580 no longer requires it); a broken block is skipped."""
    out = []
    for kind, _start, b0, b1 in armor_blocks(data):
        if kind == "SIGNED MESSAGE":
            continue
        body = data[b0:b1]
        lines = body.replace(b"\r", b"").split(b"\n")
        # armor headers end at the first empty line (if there are any)
        if any(b":" in ln for ln in lines[:1]) or b"" in lines:
            try:
                i = lines.index(b"")
                if all(b":" in ln for ln in lines[:i]):
                    lines = lines[i + 1:]
            except ValueError:
                pass
        b64 = b"".join(ln.strip() for ln in lines if ln.strip() and not ln.startswith(b"="))
        try:
            out.append((kind, base64.b64decode(b64, validate=False)))
        except (binascii.Error, ValueError):
            continue
        if len(out) >= 20:
            break
    return out


# ---------------------------------------------------------------- packets
@dataclass
class Packet:
    tag: int
    body: bytes


def packets(data: bytes) -> list[Packet]:
    """Split binary OpenPGP data into packets (stops at the first broken one)."""
    out: list[Packet] = []
    i, n = 0, min(len(data), MAX_INPUT)
    while i < n and len(out) < MAX_PACKETS:
        hdr = data[i]
        if not hdr & 0x80:
            break
        if hdr & 0x40:                            # new format
            tag = hdr & 0x3F
            i += 1
            body = bytearray()
            while True:
                if i >= n:
                    raise PgpError("truncated packet")
                l0 = data[i]
                if l0 < 192:
                    ln, i = l0, i + 1
                    partial = False
                elif l0 < 224:
                    if i + 1 >= n:
                        raise PgpError("truncated length")
                    ln, i = ((l0 - 192) << 8) + data[i + 1] + 192, i + 2
                    partial = False
                elif l0 == 255:
                    if i + 4 >= n:
                        raise PgpError("truncated length")
                    ln, i = struct.unpack(">I", data[i + 1:i + 5])[0], i + 5
                    partial = False
                else:                              # partial body length
                    ln, i = 1 << (l0 & 0x1F), i + 1
                    partial = True
                body += data[i:i + ln]
                i += ln
                if not partial:
                    break
                if len(body) > MAX_INPUT:
                    raise PgpError("packet too large")
        else:                                     # old format
            tag = (hdr >> 2) & 0x0F
            lt = hdr & 3
            i += 1
            if lt == 3:                           # indeterminate: to the end
                ln = n - i
            else:
                size = (1, 2, 4)[lt]
                if i + size > n:
                    raise PgpError("truncated length")
                ln = int.from_bytes(data[i:i + size], "big")
                i += size
            body = data[i:i + ln]
            i += ln
        if i > n:
            raise PgpError("truncated packet")
        out.append(Packet(tag, bytes(body)))
    return out


def _mpi(b: bytes, pos: int) -> tuple[int, int, int]:
    """(value, bit length, new position)."""
    if pos + 2 > len(b):
        raise PgpError("truncated MPI")
    bits = struct.unpack(">H", b[pos:pos + 2])[0]
    ln = (bits + 7) // 8
    if pos + 2 + ln > len(b):
        raise PgpError("truncated MPI")
    return int.from_bytes(b[pos + 2:pos + 2 + ln], "big"), bits, pos + 2 + ln


# ------------------------------------------------------------------ keys
@dataclass
class PublicKey:
    version: int
    created: int
    algo: int
    body: bytes                     # the whole packet body (for hashing)
    material: dict
    fingerprint: str = ""
    key_id: str = ""
    bits: int | None = None
    curve: str | None = None

    @property
    def algo_name(self) -> str:
        name = PUBKEY_ALGOS.get(self.algo, f"Algorithmus {self.algo}")
        if name == "RSA" and self.bits:
            return f"RSA-{self.bits}"
        if self.curve and name in ("ECDSA", "ECDH", "EdDSA"):
            return f"{name} {self.curve}"
        return name


def parse_key(body: bytes) -> PublicKey:
    if len(body) < 6:
        raise PgpError("key packet too short")
    version = body[0]
    if version not in (4, 6):
        raise PgpError(f"key version {version} not supported")
    created = struct.unpack(">I", body[1:5])[0]
    algo = body[5]
    pos = 6
    if version == 6:
        pos += 4                                     # length of the key material
    mat: dict = {}
    bits = curve = None
    if algo in (1, 2, 3):
        n, bits, pos = _mpi(body, pos)
        e, _, pos = _mpi(body, pos)
        mat = {"n": n, "e": e}
    elif algo in (18, 19, 22):
        oid_len = body[pos]
        oid = body[pos + 1:pos + 1 + oid_len]
        curve = CURVES.get(oid, "unbekannte Kurve")
        pos += 1 + oid_len
        q, _, pos = _mpi(body, pos)
        mat = {"oid": oid, "q": q}
    elif algo == 27:
        mat = {"raw": body[pos:pos + 32]}
    elif algo == 17:
        p, bits, pos = _mpi(body, pos)
    key = PublicKey(version, created, algo, body, mat, bits=bits, curve=curve)
    if version == 4:
        fp = hashlib.sha1(b"\x99" + struct.pack(">H", len(body)) + body).hexdigest()
        key.fingerprint, key.key_id = fp.upper(), fp[-16:].upper()
    else:
        fp = hashlib.sha256(b"\x9b" + struct.pack(">I", len(body)) + body).hexdigest()
        key.fingerprint, key.key_id = fp.upper(), fp[:16].upper()
    return key


# ------------------------------------------------------------ signatures
@dataclass
class Signature:
    version: int
    sig_type: int
    algo: int
    hash_algo: int
    hashed: bytes                    # what goes into the hash after the data (without trailer)
    salt: bytes
    left16: bytes
    values: list[int]
    raw_sig: bytes                   # Ed25519 v6: 64 bytes
    created: int | None = None
    issuer_ids: list[str] = field(default_factory=list)
    issuer_fps: list[str] = field(default_factory=list)
    key_expires: int | None = None   # seconds after key creation
    sig_expires: int | None = None
    signers_uid: str | None = None
    embedded: list[bytes] = field(default_factory=list)

    @property
    def hash_name(self) -> str:
        return HASH_ALGOS.get(self.hash_algo, f"Hash {self.hash_algo}")


def _subpackets(data: bytes, sig: Signature, hashed: bool) -> None:
    i = 0
    count = 0
    while i < len(data) and count < 200:
        count += 1
        l0 = data[i]
        if l0 < 192:
            ln, i = l0, i + 1
        elif l0 < 255:
            if i + 1 >= len(data):
                return
            ln, i = ((l0 - 192) << 8) + data[i + 1] + 192, i + 2
        else:
            if i + 4 >= len(data):
                return
            ln, i = struct.unpack(">I", data[i + 1:i + 5])[0], i + 5
        if ln == 0 or i + ln > len(data):
            return
        st, body = data[i] & 0x7F, data[i + 1:i + ln]
        i += ln
        if st == 16 and len(body) == 8:
            sig.issuer_ids.append(body.hex().upper())
        elif st == 33 and len(body) > 1:
            sig.issuer_fps.append(body[1:].hex().upper())
        elif not hashed:
            continue                     # anything else only counts when it is signed
        elif st == 2 and len(body) == 4:
            sig.created = struct.unpack(">I", body)[0]
        elif st == 9 and len(body) == 4:
            sig.key_expires = struct.unpack(">I", body)[0]
        elif st == 3 and len(body) == 4:
            sig.sig_expires = struct.unpack(">I", body)[0]
        elif st == 28:
            sig.signers_uid = body.decode("utf-8", "replace")[:200]
        elif st == 32:
            sig.embedded.append(body)


def parse_signature(body: bytes) -> Signature:
    if not body:
        raise PgpError("empty signature")
    version = body[0]
    if version == 3:
        raise PgpError("v3 signatures are not supported")
    if version not in (4, 6):
        raise PgpError(f"signature version {version} not supported")
    if len(body) < 10:
        raise PgpError("signature too short")
    sig_type, algo, hash_algo = body[1], body[2], body[3]
    if version == 4:
        hl = struct.unpack(">H", body[4:6])[0]
        hstart = 6
    else:
        hl = struct.unpack(">I", body[4:8])[0]
        hstart = 8
    hashed_sub = body[hstart:hstart + hl]
    pos = hstart + hl
    hashed = body[:pos]
    if version == 4:
        ul = struct.unpack(">H", body[pos:pos + 2])[0]
        unhashed, pos = body[pos + 2:pos + 2 + ul], pos + 2 + ul
    else:
        ul = struct.unpack(">I", body[pos:pos + 4])[0]
        unhashed, pos = body[pos + 4:pos + 4 + ul], pos + 4 + ul
    left16 = body[pos:pos + 2]
    pos += 2
    salt = b""
    if version == 6:
        sl = body[pos]
        salt, pos = body[pos + 1:pos + 1 + sl], pos + 1 + sl
    values: list[int] = []
    raw_sig = b""
    if algo in (1, 2, 3):
        v, _, pos = _mpi(body, pos)
        values = [v]
    elif algo in (17, 19, 22):
        r, _, pos = _mpi(body, pos)
        s, _, pos = _mpi(body, pos)
        values = [r, s]
    elif algo == 27:
        raw_sig = body[pos:pos + 64]
    sig = Signature(version, sig_type, algo, hash_algo, hashed, salt, left16, values, raw_sig)
    _subpackets(hashed_sub, sig, True)
    _subpackets(unhashed, sig, False)
    return sig


def _trailer(sig: Signature) -> bytes:
    if sig.version == 4:
        return sig.hashed + b"\x04\xff" + struct.pack(">I", len(sig.hashed))
    return sig.hashed + b"\x06\xff" + struct.pack(">I", len(sig.hashed))


class Unsupported(PgpError):
    """The algorithm cannot be checked here (not: the signature is wrong)."""


def _digest(sig: Signature, data: bytes) -> bytes:
    name = _HASHLIB.get(sig.hash_algo)
    if name is None or sig.hash_algo == 1:
        raise Unsupported(f"Hash {sig.hash_name}")
    h = hashlib.new(name)
    if sig.version == 6:
        h.update(sig.salt)
    h.update(data)
    h.update(_trailer(sig))
    return h.digest()


def _crypto_hash(algo: int):
    from cryptography.hazmat.primitives import hashes
    return {2: hashes.SHA1, 8: hashes.SHA256, 9: hashes.SHA384, 10: hashes.SHA512, 11: hashes.SHA224,
            12: hashes.SHA3_256, 14: hashes.SHA3_512}[algo]()


def check(key: PublicKey, sig: Signature, data: bytes) -> bool:
    """True if ``sig`` over ``data`` (already framed for the signature type)
    was made by ``key``. Raises Unsupported for algorithms it cannot check."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa, utils
    digest = _digest(sig, data)
    if digest[:2] != sig.left16:
        return False
    try:
        if sig.algo in (1, 3) and key.algo in (1, 3):
            pub = rsa.RSAPublicNumbers(key.material["e"], key.material["n"]).public_key()
            s = sig.values[0].to_bytes((pub.key_size + 7) // 8, "big")
            pub.verify(s, digest, padding.PKCS1v15(), utils.Prehashed(_crypto_hash(sig.hash_algo)))
            return True
        if sig.algo == 19 and key.algo == 19:
            curve = {"P-256": ec.SECP256R1, "P-384": ec.SECP384R1, "P-521": ec.SECP521R1}.get(key.curve or "")
            if curve is None:
                raise Unsupported(f"ECDSA {key.curve}")
            q = key.material["q"]
            point = q.to_bytes((q.bit_length() + 7) // 8, "big")
            pub = ec.EllipticCurvePublicKey.from_encoded_point(curve(), point)
            der = utils.encode_dss_signature(sig.values[0], sig.values[1])
            pub.verify(der, digest, ec.ECDSA(utils.Prehashed(_crypto_hash(sig.hash_algo))))
            return True
        if sig.algo == 22 and key.algo == 22:
            if key.curve != "Ed25519":
                raise Unsupported(f"EdDSA {key.curve}")
            q = key.material["q"].to_bytes(33, "big")
            if q[0] != 0x40:
                return False
            pub = ed25519.Ed25519PublicKey.from_public_bytes(q[1:])
            pub.verify(sig.values[0].to_bytes(32, "big") + sig.values[1].to_bytes(32, "big"), digest)
            return True
        if sig.algo == 27 and key.algo == 27:
            pub = ed25519.Ed25519PublicKey.from_public_bytes(key.material["raw"])
            pub.verify(sig.raw_sig, digest)
            return True
    except InvalidSignature:
        return False
    except (ValueError, OverflowError, KeyError, IndexError):
        return False
    if sig.algo != key.algo and not ({sig.algo, key.algo} <= {1, 3}):
        return False
    raise Unsupported(PUBKEY_ALGOS.get(sig.algo, f"Algorithmus {sig.algo}"))


def _key_frame(key: PublicKey) -> bytes:
    if key.version == 4:
        return b"\x99" + struct.pack(">H", len(key.body)) + key.body
    return b"\x9b" + struct.pack(">I", len(key.body)) + key.body


def _uid_frame(sig: Signature, uid: bytes) -> bytes:
    return b"\xb4" + struct.pack(">I", len(uid)) + uid


# ----------------------------------------------------------- certificates
@dataclass
class Cert:
    primary: PublicKey
    subkeys: list[PublicKey]           # bound by a valid binding signature
    uids: list[str]                    # with a valid self-certification
    revoked: bool = False
    expires: int | None = None         # unix time

    @property
    def emails(self) -> set[str]:
        out = set()
        for u in self.uids:
            m = re.search(r"<([^<>\s]+@[^<>\s]+)>", u) or re.fullmatch(r"\s*([^<>\s]+@[^<>\s]+)\s*", u)
            if m:
                out.add(m.group(1).lower())
        return out

    def keys(self) -> list[PublicKey]:
        return [self.primary, *self.subkeys]

    def find(self, sig: Signature) -> PublicKey | None:
        for k in self.keys():
            if k.fingerprint in sig.issuer_fps or k.key_id in sig.issuer_ids:
                return k
        if not sig.issuer_fps and not sig.issuer_ids and len(self.keys()) == 1:
            return self.primary
        return None


def _safe_check(key, sig, data) -> bool:
    try:
        return check(key, sig, data)
    except PgpError:
        return False


def parse_cert(data: bytes) -> Cert | None:
    """The first transferable public key in ``data`` (binary). Only user IDs and
    subkeys whose self-signature checks out are kept."""
    try:
        pkts = packets(data)
    except PgpError:
        return None
    if not pkts or pkts[0].tag not in (6, 5):
        return None
    try:
        primary = parse_key(pkts[0].body)
    except PgpError:
        return None
    cert = Cert(primary, [], [])
    frame = _key_frame(primary)
    current_uid: bytes | None = None
    current_sub: PublicKey | None = None
    for p in pkts[1:]:
        if p.tag in (6, 5):
            break                                       # the next key
        if p.tag == 13:
            current_uid, current_sub = p.body[:2048], None
        elif p.tag in (14, 7):
            try:
                current_sub, current_uid = parse_key(p.body), None
            except PgpError:
                current_sub = current_uid = None
        elif p.tag == 2:
            try:
                sig = parse_signature(p.body)
            except PgpError:
                continue
            if sig.sig_type == 0x20 and _safe_check(primary, sig, frame):
                cert.revoked = True
            elif sig.sig_type == 0x1F and _safe_check(primary, sig, frame):
                if sig.key_expires:
                    cert.expires = primary.created + sig.key_expires
            elif sig.sig_type in (0x10, 0x11, 0x12, 0x13) and current_uid is not None:
                if _safe_check(primary, sig, frame + _uid_frame(sig, current_uid)):
                    uid = current_uid.decode("utf-8", "replace")
                    if uid not in cert.uids:
                        cert.uids.append(uid)
                    if sig.key_expires:
                        cert.expires = primary.created + sig.key_expires
            elif sig.sig_type == 0x18 and current_sub is not None:
                if _safe_check(primary, sig, frame + _key_frame(current_sub)) and current_sub not in cert.subkeys:
                    cert.subkeys.append(current_sub)
            elif sig.sig_type == 0x28 and current_sub is not None:
                if _safe_check(primary, sig, frame + _key_frame(current_sub)) and current_sub in cert.subkeys:
                    cert.subkeys.remove(current_sub)
    return cert


def cert_from_text(data: bytes) -> Cert | None:
    """A key from armored or binary data."""
    blocks = dearmor(data) if b"-----BEGIN PGP" in data[:200_000] else [("PUBLIC KEY BLOCK", data)]
    for kind, binary in blocks:
        if "KEY" in kind:
            cert = parse_cert(binary)
            if cert is not None:
                return cert
    return None


# --------------------------------------------------------------- messages
@dataclass
class Recipient:
    key_id: str            # "" = anonymous (wildcard)
    algo: str
    version: int
    bits: int | None = None


@dataclass
class MessageInfo:
    recipients: list[Recipient] = field(default_factory=list)
    passwords: int = 0                     # SKESK packets
    protection: str | None = None          # seipd1 | seipd2 | sed | aead-ocb
    cipher: str | None = None
    aead: str | None = None
    signatures: list[Signature] = field(default_factory=list)
    compressed: bool = False               # a compressed packet that could not be unpacked
    literal: bytes | None = None
    one_pass: int = 0


def decompress(body: bytes) -> bytes | None:
    """Content of a Compressed Data packet (RFC 9580 section 5.6) – at most
    MAX_INPUT bytes, so that a compression bomb stays a broken packet."""
    if not body:
        return None
    algo, data = body[0], body[1:]
    try:
        if algo == 0:
            out = data
        elif algo in (1, 2):                  # ZIP is raw deflate, ZLIB has a header
            out = zlib.decompressobj(-15 if algo == 1 else 15).decompress(data, MAX_INPUT + 1)
        elif algo == 3:
            out = bz2.BZ2Decompressor().decompress(data, max_length=MAX_INPUT + 1)
        else:
            return None
    except (zlib.error, OSError, ValueError, EOFError):
        return None
    return out if len(out) <= MAX_INPUT else None


def _round_bits(bits: int) -> int:
    for size in (1024, 2048, 3072, 4096, 8192):
        if bits <= size and size - bits <= 32:
            return size
    return bits


def describe_message(data: bytes, _depth: int = 0) -> MessageInfo:
    """Recipients and protection of an OpenPGP message (binary). A compressed
    packet is unpacked and read as part of the message: ``gpg --sign`` writes a
    signed message that way (K43)."""
    info = MessageInfo()
    for p in packets(data):
        b = p.body
        if p.tag == 1 and b:
            if b[0] == 3 and len(b) >= 10:
                kid = b[1:9].hex().upper()
                algo = b[9]
                bits = None
                if algo in (1, 2) and len(b) >= 12:
                    bits = _round_bits(struct.unpack(">H", b[10:12])[0])
                info.recipients.append(Recipient("" if kid == "0" * 16 else kid, PUBKEY_ALGOS.get(algo, str(algo)),
                                                 3, bits))
            elif b[0] == 6 and len(b) >= 3:
                ln = b[1]
                fp = b[2:2 + ln]
                algo = b[2 + ln] if len(b) > 2 + ln else 0
                kid = fp[1:].hex().upper() if fp else ""
                if fp and fp[0] == 4:
                    kid = kid[-16:]
                elif fp:
                    kid = kid[:16]
                info.recipients.append(Recipient(kid, PUBKEY_ALGOS.get(algo, str(algo)), 6))
        elif p.tag == 3:
            info.passwords += 1
        elif p.tag == 18 and b:
            if b[0] == 1:
                info.protection = "seipd1"
            elif b[0] == 2 and len(b) >= 4:
                info.protection = "seipd2"
                info.cipher = SYM_ALGOS.get(b[1], str(b[1]))
                info.aead = AEAD_ALGOS.get(b[2], str(b[2]))
        elif p.tag == 9:
            info.protection = "sed"
        elif p.tag == 20:
            info.protection = "aead-ocb"            # LibrePGP's own AEAD packet
        elif p.tag == 2:
            try:
                info.signatures.append(parse_signature(b))
            except PgpError:
                pass
        elif p.tag == 4:
            info.one_pass += 1
        elif p.tag == 8:
            inner = decompress(b) if _depth < 2 else None
            try:
                sub = describe_message(inner, _depth + 1) if inner is not None else None
            except PgpError:
                sub = None
            if sub is None:
                info.compressed = True
                continue
            info.recipients += sub.recipients
            info.passwords += sub.passwords
            info.protection = info.protection or sub.protection
            info.cipher, info.aead = info.cipher or sub.cipher, info.aead or sub.aead
            info.signatures += sub.signatures
            info.one_pass += sub.one_pass
            info.compressed = info.compressed or sub.compressed
            if info.literal is None:
                info.literal = sub.literal
        elif p.tag == 11 and len(b) >= 6:
            fl = b[1]
            info.literal = b[2 + fl + 4:]
    return info


def literal_data(msg: MessageInfo) -> bytes | None:
    return msg.literal


# --------------------------------------------------------- cleartext (inline)


def cleartext_parts(text: bytes) -> tuple[bytes, bytes] | None:
    """(signed text as hashed, binary signature) of the first cleartext-signed
    block (RFC 9580 section 7): armor headers removed, dash-escapes undone,
    trailing whitespace dropped, lines joined with CRLF."""
    text = text[:MAX_INPUT]
    head = b"-----BEGIN PGP SIGNED MESSAGE-----"
    start = text.find(head)
    if start < 0:
        return None
    body_start = text.find(b"\n", start) + 1
    sig_start = text.find(b"\n-----BEGIN PGP SIGNATURE-----", body_start)
    if body_start <= 0 or sig_start < 0:
        return None
    inner = text[body_start:sig_start]
    if inner.endswith(b"\r"):
        inner = inner[:-1]
    raw_lines = inner.replace(b"\r\n", b"\n").split(b"\n")
    # armor headers ("Hash: SHA256") end at the first empty line
    try:
        i = raw_lines.index(b"")
    except ValueError:
        i = -1
    if i >= 0 and all(b":" in ln for ln in raw_lines[:i]):
        raw_lines = raw_lines[i + 1:]
    lines = []
    for ln in raw_lines:
        if ln.startswith(b"- "):
            ln = ln[2:]
        lines.append(ln.rstrip(b" \t"))
    signed = b"\r\n".join(lines)
    blocks = dearmor(text[sig_start + 1:sig_start + 200_000])
    if not blocks:
        return None
    return signed, blocks[0][1]


def text_for_signature(sig: Signature, data: bytes) -> bytes:
    """Canonical text (type 0x01): CRLF line endings."""
    if sig.sig_type == 0x01:
        return re.sub(rb"\r?\n", b"\r\n", data)
    return data


# ---------------------------------------------------------- verification
@dataclass
class Verification:
    status: str                    # valid | invalid | unknown_key | unsupported | error
    key_id: str | None = None
    fingerprint: str | None = None
    algo: str | None = None
    hash: str | None = None
    created: str | None = None
    uid_match: bool | None = None  # the From address is a certified user ID of the key
    detail: str = ""


def verify(sig_data: bytes, data: bytes, certs: list[Cert], from_addr: str | None,
           now: datetime | None = None) -> Verification:
    """Check the first usable signature in ``sig_data`` (binary packets) over
    ``data`` with one of ``certs``."""
    try:
        pk = [p for p in packets(sig_data) if p.tag == 2]
    except PgpError as exc:
        return Verification("error", detail=str(exc))
    if not pk:
        return Verification("error", detail="keine Signatur")
    try:
        sig = parse_signature(pk[0].body)
    except PgpError as exc:
        return Verification("error", detail=str(exc))
    return verify_sig(sig, data, certs, from_addr, now)


def verify_sig(sig: Signature, data: bytes, certs: list[Cert], from_addr: str | None,
               now: datetime | None = None) -> Verification:
    created = (datetime.fromtimestamp(sig.created, timezone.utc).isoformat(timespec="seconds")
               if sig.created else None)
    kid = (sig.issuer_fps[0][-16:] if sig.issuer_fps and len(sig.issuer_fps[0]) == 40 else
           sig.issuer_fps[0][:16] if sig.issuer_fps else sig.issuer_ids[0] if sig.issuer_ids else None)
    v = Verification("unknown_key", key_id=kid, algo=PUBKEY_ALGOS.get(sig.algo, str(sig.algo)),
                     hash=sig.hash_name, created=created)
    if sig.sig_type not in (0x00, 0x01):
        v.status, v.detail = "error", "keine Dokument-Signatur"
        return v
    framed = text_for_signature(sig, data)
    for cert in certs:
        key = cert.find(sig)
        if key is None:
            continue
        v.fingerprint, v.algo = key.fingerprint, key.algo_name
        try:
            ok = check(key, sig, framed)
        except Unsupported as exc:
            v.status, v.detail = "unsupported", str(exc)
            return v
        if not ok:
            v.status = "invalid"
            return v
        v.status = "valid"
        if cert.revoked:
            v.status, v.detail = "invalid", "Schlüssel widerrufen"
        elif cert.expires and sig.created and sig.created > cert.expires:
            v.status, v.detail = "invalid", "Schlüssel war abgelaufen"
        if from_addr:
            v.uid_match = from_addr.lower() in cert.emails
        return v
    if sig.algo in POST_QUANTUM:
        v.detail = "Post-Quanten-Signatur"
    return v
