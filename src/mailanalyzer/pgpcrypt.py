"""OpenPGP operations with private keys – a thin wrapper around pysequoia.

``pgp.py`` parses OpenPGP packets and checks signatures without any private
key (analysis). This module generates keys, encrypts, decrypts and signs. It
only sees key material handed to it by ``keystore.py`` and keeps nothing.

pysequoia (Sequoia PGP) marks its Python API as unstable: everything the app
needs goes through the few functions here, so a new version only touches
this file. Errors become :class:`PgpError`.

Keys:

* ``compat`` (default): v4 key (RFC 4880 profile) with Ed25519 for signatures
  and Cv25519 for encryption that announces SEIPDv1 only (``pgpcompat.py``) –
  Thunderbird, GnuPG 2.2/2.4 and every other program can read mail to it;
* ``v4``: the same key as Sequoia makes it, announcing SEIPDv2 too – senders
  that know it encrypt with AEAD (OCB), which Thunderbird cannot read;
* ``pq``: v6 key (RFC 9580) with ML-DSA-65 + Ed25519 and ML-KEM-768 + X25519
  (RFC 9980) – only for recipients whose programs know it.

The user id is the bare address (``<name@example.org>``): no real name in a
key that is handed out with every mail.
"""

from __future__ import annotations

from dataclasses import dataclass

ALGORITHMS = {"cv25519": "Ed25519/Cv25519 (v4, kompatibel)", "cv25519-v2": "Ed25519/Cv25519 (v4 mit SEIPDv2)",
              "pq": "ML-DSA-65+Ed25519 / ML-KEM-768+X25519 (v6)", "imported": "importiert", "smime": "S/MIME"}
KINDS = ("compat", "v4", "pq")              # what a user can choose for a new key (Review 7, B3)
_ALGORITHM_OF = {"compat": "cv25519", "v4": "cv25519-v2", "pq": "pq"}
_PW_MAGIC = b"MA-PW1\x00"           # an imported key that keeps its own passphrase (see pack_secret)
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
    algorithm: str          # cv25519 (compatible) | cv25519-v2 | pq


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
    bad_signers: tuple[str, ...] = ()   # known certificates whose signature did not verify (SR7 C6)
    unknown_signers: tuple[str, ...] = ()   # issuers of signatures no given certificate belongs to (K44)


def generate(address: str, kind: str = "compat") -> NewKey:
    """``kind``: compat | v4 | pq (see above)."""
    if kind not in KINDS:
        raise PgpError(f"unknown key kind {kind}")
    sq = _sq()
    try:
        if kind == "pq":
            tsk = sq.Tsk.generate(f"<{address}>", profile=sq.Profile.RFC9580,
                                  cipher_suite=sq.CipherSuite.MLDSA65_Ed25519)
        else:
            tsk = sq.Tsk.generate(f"<{address}>", profile=sq.Profile.RFC4880,
                                  cipher_suite=sq.CipherSuite.Cv25519)
        cert = tsk.extract_certificate()
        fingerprint, secret = cert.fingerprint.lower(), bytes(tsk)
    except Exception as exc:       # noqa: BLE001 – pysequoia raises plain exceptions
        raise PgpError(f"key generation failed: {exc}") from exc
    if kind == "compat":
        from . import pgpcompat
        secret = pgpcompat.compatible(secret)
        return NewKey(fingerprint, public_part(secret), secret, _ALGORITHM_OF[kind])
    return NewKey(fingerprint, bytes(cert), secret, _ALGORITHM_OF[kind])


def pack_secret(tsk: bytes, password: str | None) -> bytes:
    """A secret key as stored in the key ring. Sequoia cannot take the passphrase
    off an imported key, so it is kept with the key (both inside the encrypted
    key ring – the ring key protects them like a generated key)."""
    if not password:
        return tsk
    pw = password.encode()
    return _PW_MAGIC + len(pw).to_bytes(2, "big") + pw + tsk


def unpack_secret(secret: bytes) -> tuple[bytes, str | None]:
    """(binary key, its own passphrase) – the passphrase only for an imported key that kept it."""
    if secret.startswith(_PW_MAGIC):
        n = int.from_bytes(secret[len(_PW_MAGIC):len(_PW_MAGIC) + 2], "big")
        start = len(_PW_MAGIC) + 2
        return secret[start + n:], secret[start:start + n].decode()
    return secret, None


def _tsk(secret: bytes):
    sq = _sq()
    password = None
    if secret.startswith(_PW_MAGIC):
        n = int.from_bytes(secret[len(_PW_MAGIC):len(_PW_MAGIC) + 2], "big")
        start = len(_PW_MAGIC) + 2
        password, secret = secret[start:start + n].decode(), secret[start + n:]
    return sq.Tsk.from_bytes(secret), password


@dataclass(frozen=True)
class Imported:
    fingerprint: str
    public: bytes
    secret: bytes            # packed (pack_secret)
    user_ids: tuple[str, ...]
    revoked: bool


def read_secret_key(data: bytes, password: str | None = None) -> Imported:
    """A secret key handed in by its owner (armored or binary). It must be able
    to sign and to decrypt – with the passphrase, if it has one."""
    if len(data) > MAX_KEY_BYTES:
        raise PgpError("Die Datei ist zu groß für einen Schlüssel.")
    if not _has_secret(data):
        raise PgpError("Das ist kein privater OpenPGP-Schlüssel (nur ein öffentlicher oder etwas anderes).")
    sq = _sq()
    try:
        tsk = sq.Tsk.from_bytes(data)
        cert = tsk.extract_certificate()
    except Exception as exc:       # noqa: BLE001
        raise PgpError("Das ist kein privater OpenPGP-Schlüssel.") from exc
    packed = bytes(tsk)
    try:
        sign_detached(b"check", packed, armor=False)        # not protected: a typed passphrase is not needed
    except PgpError:
        packed = pack_secret(bytes(tsk), password)
    try:
        sign_detached(b"check", packed, armor=False)
    except PgpError as exc:
        raise PgpError("Mit dieser Passphrase lässt sich der Schlüssel nicht öffnen (oder er kann nicht signieren).") \
            from exc
    try:
        probe = encrypt(b"check", [bytes(cert)], armor=False)
        if decrypt(probe, packed).data != b"check":
            raise PgpError("probe")
    except PgpError as exc:
        raise PgpError("Mit diesem Schlüssel lässt sich nicht entschlüsseln (kein Verschlüsselungs-Unterschlüssel "
                       "oder falsche Passphrase).") from exc
    return Imported(cert.fingerprint.lower(), bytes(cert), packed, tuple(str(u) for u in cert.user_ids),
                    bool(cert.is_revoked))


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


def armor_secret(tsk: bytes) -> str:
    sq = _sq()
    try:
        return sq.armor(tsk, sq.ArmorKind.SecretKey)
    except Exception as exc:       # noqa: BLE001
        raise PgpError(str(exc)) from exc


def opens_with(tsk: bytes, password: str | None) -> bool:
    """The secret key signs and decrypts with this passphrase (None: without one)."""
    sq = _sq()
    try:
        key = sq.Tsk.from_bytes(tsk)
        cert = key.extract_certificate()
        signed = sq.sign(key.signer(password), b"check", armor=False)
        probe = sq.encrypt(b"check", recipients=[cert], armor=False)
        plain = sq.decrypt(bytes(probe) if not isinstance(probe, str) else probe.encode(),
                           decryptor=key.decryptor(password))
        return bool(signed) and bytes(plain.bytes) == b"check"
    except Exception:              # noqa: BLE001 – wrong or missing passphrase
        return False


def encrypt(data: bytes, recipients: list[bytes], signer: bytes | None = None, armor: bool = True) -> bytes:
    """Encrypt (and sign) for the given certificates. Sequoia chooses SEIPD v2
    only if every recipient's key announces it, otherwise v1 (with MDC)."""
    sq = _sq()
    if not recipients:
        raise PgpError("no recipients")
    try:
        certs = [sq.Cert.from_bytes(r) for r in recipients]
        tsk, pw = _tsk(signer) if signer else (None, None)
        out = sq.encrypt(data, recipients=certs, signer=tsk.signer(pw) if tsk else None, armor=armor)
        return out.encode() if isinstance(out, str) else bytes(out)
    except Exception as exc:       # noqa: BLE001
        raise PgpError(f"encryption failed: {exc}") from exc


def decrypt(data: bytes, secret: bytes, verify_with: list[bytes] | None = None) -> Decrypted:
    """Decrypt with one secret key. Signatures are checked against
    ``verify_with`` (certificates); the issuers of signatures by other keys are
    listed apart – the mail is signed, only not by a key we know (K44)."""
    sq = _sq()
    certs = []
    for raw in verify_with or []:
        try:
            certs.append(sq.Cert.from_bytes(raw))
        except Exception:          # noqa: BLE001 – a broken stored key never blocks reading
            continue

    asked: list[str] = []

    def store(ids):
        asked.extend(str(i).lower() for i in ids)
        return certs

    try:
        tsk, pw = _tsk(secret)
    except Exception as exc:       # noqa: BLE001
        raise PgpError(f"not a secret key: {exc}") from exc
    out = None
    unverified = False
    try:                           # with the store even without certificates: it names the issuers
        out = sq.decrypt(data, decryptor=tsk.decryptor(pw), store=store)
    except Exception:              # noqa: BLE001 – also "no valid signature": read it unverified below
        out, unverified = None, True
    if out is None:
        try:
            out = sq.decrypt(data, decryptor=tsk.decryptor(pw))
        except Exception as exc:   # noqa: BLE001
            raise PgpError(f"decryption failed: {exc}") from exc
    signers = tuple(sorted({str(getattr(v, "certificate", "")).lower() for v in (out.valid_sigs or [])} - {""}))
    bad: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()
    if unverified and asked:
        # the signature names a key we have, and still did not verify: changed, not just unknown
        known = _key_index(verify_with or [])
        bad = tuple(sorted({known[i] for i in asked if i in known}))
        unknown = tuple(sorted({i for i in asked if i not in known}))[:5]
    return Decrypted(bytes(out.bytes or b""), signers, bad, unknown)


def _key_index(certs: list[bytes]) -> dict[str, str]:
    """Fingerprint and key id of every key (primary and subkeys) → primary fingerprint."""
    from . import pgp
    out: dict[str, str] = {}
    for raw in certs:
        try:
            cert = pgp.cert_from_text(raw)
        except pgp.PgpError:
            cert = None
        if cert is None:
            continue
        primary = cert.primary.fingerprint.lower()
        for k in cert.keys():
            out[k.fingerprint.lower()] = primary
            out[k.key_id.lower()] = primary
    return out


def sign_detached(data: bytes, secret: bytes, armor: bool = True) -> bytes:
    sq = _sq()
    try:
        tsk, pw = _tsk(secret)
        out = sq.sign(tsk.signer(pw), data, mode=sq.SignatureMode.DETACHED, armor=armor)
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
