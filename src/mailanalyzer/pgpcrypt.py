"""OpenPGP operations with private keys – a thin wrapper around pysequoia.

``pgp.py`` parses OpenPGP packets and checks signatures without any private
key (analysis). This module generates keys, encrypts, decrypts and signs. It
only sees key material handed to it by ``keystore.py`` and keeps nothing.

pysequoia (Sequoia PGP) marks its Python API as unstable: everything the app
needs goes through the few functions here, so a new version only touches
this file. Errors become :class:`PgpError`.

Keys:

* default: v4 key (RFC 4880 profile) with Ed25519 for signatures and
  Cv25519 for encryption – readable by GnuPG, Thunderbird and most others;
* ``pq=True``: v6 key (RFC 9580) with ML-DSA-65 + Ed25519 and ML-KEM-768 +
  X25519 (RFC 9980) – only for recipients whose programs know it.

The user id is the bare address (``<name@example.org>``): no real name in a
key that is handed out with every mail.
"""

from __future__ import annotations

from dataclasses import dataclass

ALGORITHMS = {"cv25519": "Ed25519/Cv25519 (v4)", "pq": "ML-DSA-65+Ed25519 / ML-KEM-768+X25519 (v6)"}
MAX_KEY_BYTES = 256 * 1024          # a certificate or key handed in by a user


class PgpError(Exception):
    pass


def _sq():
    try:
        import pysequoia
    except ImportError as exc:     # pragma: no cover – part of the dependencies
        raise PgpError("pysequoia is not installed") from exc
    return pysequoia


@dataclass(frozen=True)
class NewKey:
    fingerprint: str        # lower-case hex
    public: bytes           # binary certificate (no secrets)
    secret: bytes           # binary transferable secret key
    algorithm: str          # cv25519 | pq


@dataclass(frozen=True)
class CertInfo:
    fingerprint: str
    user_ids: tuple[str, ...]
    expires_at: object | None
    revoked: bool
    has_secret: bool


@dataclass(frozen=True)
class Decrypted:
    data: bytes
    signers: tuple[str, ...]      # fingerprints of certificates with a valid signature


def generate(address: str, pq: bool = False) -> NewKey:
    sq = _sq()
    try:
        if pq:
            tsk = sq.Tsk.generate(f"<{address}>", profile=sq.Profile.RFC9580,
                                  cipher_suite=sq.CipherSuite.MLDSA65_Ed25519)
        else:
            tsk = sq.Tsk.generate(f"<{address}>", profile=sq.Profile.RFC4880,
                                  cipher_suite=sq.CipherSuite.Cv25519)
        cert = tsk.extract_certificate()
        return NewKey(cert.fingerprint.lower(), bytes(cert), bytes(tsk), "pq" if pq else "cv25519")
    except Exception as exc:       # noqa: BLE001 – pysequoia raises plain exceptions
        raise PgpError(f"key generation failed: {exc}") from exc


def info(data: bytes) -> CertInfo:
    """Facts of a certificate or secret key (binary or armored)."""
    sq = _sq()
    if len(data) > MAX_KEY_BYTES:
        raise PgpError("key too large")
    try:
        cert = sq.Cert.from_bytes(data)
        return CertInfo(cert.fingerprint.lower(), tuple(str(u) for u in cert.user_ids), cert.expiration,
                        bool(cert.is_revoked), _has_secret(data))
    except Exception as exc:       # noqa: BLE001
        raise PgpError(f"not an OpenPGP key: {exc}") from exc


def _has_secret(data: bytes) -> bool:
    sq = _sq()
    try:
        tsk = sq.Tsk.from_bytes(data)       # also accepts a certificate without secrets
        return bytes(tsk) != bytes(tsk.extract_certificate())
    except Exception:              # noqa: BLE001
        return False


def public_part(data: bytes) -> bytes:
    """The certificate without secret material, binary."""
    sq = _sq()
    try:
        cert = sq.Tsk.from_bytes(data).extract_certificate() if _has_secret(data) else sq.Cert.from_bytes(data)
        return bytes(cert)
    except Exception as exc:       # noqa: BLE001
        raise PgpError(f"not an OpenPGP key: {exc}") from exc


def armor_public(public: bytes) -> str:
    sq = _sq()
    try:
        return str(sq.Cert.from_bytes(public))
    except Exception as exc:       # noqa: BLE001
        raise PgpError(str(exc)) from exc


def encrypt(data: bytes, recipients: list[bytes], signer: bytes | None = None, armor: bool = True) -> bytes:
    """Encrypt (and sign) for the given certificates. Sequoia chooses SEIPD v2
    only if every recipient's key announces it, otherwise v1 (with MDC)."""
    sq = _sq()
    if not recipients:
        raise PgpError("no recipients")
    try:
        certs = [sq.Cert.from_bytes(r) for r in recipients]
        tsk = sq.Tsk.from_bytes(signer) if signer else None
        out = sq.encrypt(data, recipients=certs, signer=tsk.signer() if tsk else None, armor=armor)
        return out.encode() if isinstance(out, str) else bytes(out)
    except Exception as exc:       # noqa: BLE001
        raise PgpError(f"encryption failed: {exc}") from exc


def decrypt(data: bytes, secret: bytes, verify_with: list[bytes] | None = None) -> Decrypted:
    """Decrypt with one secret key. Signatures are checked against
    ``verify_with`` (certificates); unknown signers are simply not listed."""
    sq = _sq()
    certs = []
    for raw in verify_with or []:
        try:
            certs.append(sq.Cert.from_bytes(raw))
        except Exception:          # noqa: BLE001 – a broken stored key never blocks reading
            continue

    def store(_ids):
        return certs

    try:
        tsk = sq.Tsk.from_bytes(secret)
    except Exception as exc:       # noqa: BLE001
        raise PgpError(f"not a secret key: {exc}") from exc
    out = None
    if certs:
        try:
            out = sq.decrypt(data, decryptor=tsk.decryptor(), store=store)
        except Exception:          # noqa: BLE001 – also "no valid signature": read it unverified below
            out = None
    if out is None:
        try:
            out = sq.decrypt(data, decryptor=tsk.decryptor())
        except Exception as exc:   # noqa: BLE001
            raise PgpError(f"decryption failed: {exc}") from exc
    signers = tuple(sorted({str(getattr(v, "certificate", "")).lower() for v in (out.valid_sigs or [])} - {""}))
    return Decrypted(bytes(out.bytes or b""), signers)


def sign_detached(data: bytes, secret: bytes, armor: bool = True) -> bytes:
    sq = _sq()
    try:
        tsk = sq.Tsk.from_bytes(secret)
        out = sq.sign(tsk.signer(), data, mode=sq.SignatureMode.DETACHED, armor=armor)
        return out.encode() if isinstance(out, str) else bytes(out)
    except Exception as exc:       # noqa: BLE001
        raise PgpError(f"signing failed: {exc}") from exc


def verify_detached(data: bytes, signature: bytes, certs: list[bytes]) -> tuple[str, ...]:
    """Fingerprints of the certificates whose signature is valid (empty if none)."""
    sq = _sq()
    try:
        parsed = [sq.Cert.from_bytes(c) for c in certs]
        out = sq.verify(bytes=data, store=lambda _ids: parsed, signature=sq.Sig.from_bytes(signature))
    except Exception:              # noqa: BLE001 – "no valid signature" is an exception there
        return ()
    return tuple(sorted({str(getattr(v, "certificate", "")).lower() for v in (out.valid_sigs or [])} - {""}))
