"""S/MIME (CMS, RFC 5652/8551) – describe and check signatures without OpenSSL.

``asn1crypto`` reads the CMS structure; ``cryptography`` checks the signature
and the certificate chain (``x509.verification``). Nothing is decrypted.

The chain is checked against the system's root certificates plus optional own
roots (a PEM file in the settings). Those system roots are made for web
servers; many certificate authorities for mail are among them, some are not –
an unknown root makes the chain "not confirmed", never the signature "wrong".
"""

from __future__ import annotations

import hashlib
import logging
import os
import ssl
import threading
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timezone

log = logging.getLogger(__name__)

MAX_DER = 8 * 1024 * 1024
WEAK_CIPHERS = {"des", "tripledes_3key", "rc2", "rc4"}
AEAD_CIPHERS = {"aes128_gcm", "aes192_gcm", "aes256_gcm", "aes128_ccm", "aes256_ccm", "chacha20_poly1305"}
CIPHER_NAMES = {"aes128_cbc": "AES-128-CBC", "aes192_cbc": "AES-192-CBC", "aes256_cbc": "AES-256-CBC",
                "tripledes_3key": "3DES", "des": "DES", "rc2": "RC2", "aes128_gcm": "AES-128-GCM",
                "aes192_gcm": "AES-192-GCM", "aes256_gcm": "AES-256-GCM", "aes128_ccm": "AES-128-CCM",
                "aes256_ccm": "AES-256-CCM", "chacha20_poly1305": "ChaCha20-Poly1305"}
_HASHES = {"md5": "MD5", "sha1": "SHA-1", "sha224": "SHA-224", "sha256": "SHA-256", "sha384": "SHA-384",
           "sha512": "SHA-512", "sha3_256": "SHA3-256", "sha3_512": "SHA3-512"}
EMAIL_PROTECTION = "1.3.6.1.5.5.7.3.4"
ANY_EKU = "2.5.29.37.0"


class SmimeError(ValueError):
    pass


_KNOWN_ATTRS = ("content_type", "signing_time", "message_digest")
_registered = False


def _register_oids() -> None:
    """Attributes asn1crypto does not know. Thunderbird (NSS) and Outlook add
    Microsoft's encryptionKeyPreference (an IssuerAndSerialNumber) to every
    signature; parsed as "any" it fails on the Name inside (SR7 B5)."""
    global _registered
    if _registered:
        return
    from asn1crypto import cms, core

    class SetOfIssuerAndSerialNumber(core.SetOf):
        _child_spec = cms.IssuerAndSerialNumber

    cms.CMSAttributeType._map.setdefault("1.3.6.1.4.1.311.16.4", "microsoft_encryption_key_preference")
    cms.CMSAttribute._oid_specs.setdefault("microsoft_encryption_key_preference", SetOfIssuerAndSerialNumber)
    _registered = True


def _parse_signed(sd) -> None:
    """Parse what checking a signature needs. Signed attributes the app does not
    use may stay unread: they are covered by the signature as raw bytes."""
    for part in ("version", "digest_algorithms", "encap_content_info", "certificates"):
        sd[part].native  # noqa: B018
    for si in sd["signer_infos"]:
        for part in ("version", "sid", "digest_algorithm", "signature_algorithm", "signature"):
            si[part].native  # noqa: B018
        for a in si["signed_attrs"] or []:
            if a["type"].native in _KNOWN_ATTRS:
                a["values"].native  # noqa: B018


def _load(der: bytes):
    from asn1crypto import cms
    if len(der) > MAX_DER:
        raise SmimeError("zu groß")
    _register_oids()
    try:
        ci = cms.ContentInfo.load(der)
        kind = ci["content_type"].native
        content = ci["content"]
    except Exception as exc:
        raise SmimeError("CMS-Struktur nicht lesbar") from exc
    try:
        content.native  # noqa: B018 – parse everything now, errors here and not later
    except Exception as exc:
        if kind != "signed_data":
            raise SmimeError("CMS-Struktur nicht lesbar") from exc
        try:
            _parse_signed(content)
        except Exception as exc2:
            raise SmimeError("CMS-Struktur nicht lesbar") from exc2
        log.info("S/MIME: unbekanntes Attribut übersprungen (%s)", type(exc).__name__)
    return kind, content


# ---------------------------------------------------------------- encrypted
@dataclass
class Recipient:
    kind: str                  # key_transport | key_agreement | kek | password | other
    algo: str                  # e.g. RSA-OAEP, ECDH
    serial: str | None = None
    issuer: str | None = None
    bits: int | None = None


@dataclass
class EnvelopeInfo:
    kind: str                  # enveloped | auth_enveloped
    cipher: str
    cipher_id: str
    recipients: list[Recipient] = field(default_factory=list)
    weak: bool = False
    authenticated: bool = False


def _round(bits: int) -> int:
    for size in (1024, 2048, 3072, 4096, 8192):
        if bits <= size and size - bits <= 32:
            return size
    return bits


def describe_envelope(der: bytes) -> EnvelopeInfo:
    kind, content = _load(der)
    if kind not in ("enveloped_data", "authenticated_enveloped_data"):
        raise SmimeError(f"kein verschlüsselter Inhalt ({kind})")
    eci = content["auth_encrypted_content_info" if kind == "authenticated_enveloped_data"
                  else "encrypted_content_info"]
    alg = eci["content_encryption_algorithm"]["algorithm"].native
    info = EnvelopeInfo("auth_enveloped" if kind == "authenticated_enveloped_data" else "enveloped",
                        CIPHER_NAMES.get(alg, alg), alg)
    info.weak = alg in WEAK_CIPHERS
    info.authenticated = kind == "authenticated_enveloped_data" or alg in AEAD_CIPHERS
    for ri in list(content["recipient_infos"])[:200]:
        name, ri = ri.name, ri.chosen
        if name == "ktri":
            rid = ri["rid"]
            serial = issuer = None
            if rid.name == "issuer_and_serial_number":
                serial = format(rid.chosen["serial_number"].native, "X")
                issuer = rid.chosen["issuer"].human_friendly[:200]
            ka = ri["key_encryption_algorithm"]["algorithm"].native
            bits = _round(len(ri["encrypted_key"].native) * 8)
            info.recipients.append(Recipient("key_transport",
                                             "RSA-OAEP" if ka == "rsaes_oaep" else "RSA" if "rsa" in ka else ka,
                                             serial, issuer, bits))
        elif name == "kari":
            for rek in list(ri["recipient_encrypted_keys"])[:200]:
                rid = rek["rid"]
                serial = issuer = None
                if rid.name == "issuer_and_serial_number":
                    serial = format(rid.chosen["serial_number"].native, "X")
                    issuer = rid.chosen["issuer"].human_friendly[:200]
                info.recipients.append(Recipient("key_agreement", "ECDH", serial, issuer))
        elif name == "kekri":
            info.recipients.append(Recipient("kek", "KEK"))
        elif name == "pwri":
            info.recipients.append(Recipient("password", "Passwort"))
        else:
            info.recipients.append(Recipient("other", name))
    return info


# ------------------------------------------------------------------ signed
@dataclass
class SignerResult:
    status: str                          # valid | invalid | unsupported | error
    chain: str = "unknown"               # trusted | untrusted | unknown
    chain_error: str | None = None
    subject: str | None = None
    issuer: str | None = None
    serial: str | None = None
    emails: list[str] = field(default_factory=list)
    from_match: bool | None = None
    eku_ok: bool | None = None
    hash: str | None = None
    algo: str | None = None
    bits: int | None = None
    signing_time: str | None = None
    not_after: str | None = None
    detail: str = ""


@dataclass
class SignedInfo:
    signers: list[SignerResult]
    content: bytes | None = None        # encapsulated content (opaque signing)
    certificates: int = 0


def _signed_attr(attrs, name: str):
    for a in attrs or []:
        if a["type"].native == name:
            vals = a["values"]
            return vals[0] if len(vals) else None
    return None


def _key_desc(pub) -> tuple[str, int | None]:
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519, ed448, rsa
    if isinstance(pub, rsa.RSAPublicKey):
        return "RSA", pub.key_size
    if isinstance(pub, ec.EllipticCurvePublicKey):
        return f"ECDSA {pub.curve.name}", pub.key_size
    if isinstance(pub, ed25519.Ed25519PublicKey):
        return "Ed25519", 256
    if isinstance(pub, ed448.Ed448PublicKey):
        return "Ed448", 448
    return type(pub).__name__, None


def _hash_obj(name: str):
    from cryptography.hazmat.primitives import hashes
    return {"sha1": hashes.SHA1, "sha224": hashes.SHA224, "sha256": hashes.SHA256, "sha384": hashes.SHA384,
            "sha512": hashes.SHA512, "sha3_256": hashes.SHA3_256, "sha3_512": hashes.SHA3_512}[name]()


def _check_signature(cert, si, data: bytes, digest_name: str) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
    pub = cert.public_key()
    sig = si["signature"].native
    alg = si["signature_algorithm"]
    algo_name = alg["algorithm"].native
    try:
        if isinstance(pub, rsa.RSAPublicKey):
            if algo_name == "rsassa_pss":
                params = alg["parameters"]
                h = _hash_obj(params["hash_algorithm"]["algorithm"].native)
                pad = padding.PSS(mgf=padding.MGF1(_hash_obj(params["mask_gen_algorithm"]["parameters"]
                                                             ["algorithm"].native)),
                                  salt_length=params["salt_length"].native)
                pub.verify(sig, data, pad, h)
            else:
                pub.verify(sig, data, padding.PKCS1v15(), _hash_obj(digest_name))
            return True
        if isinstance(pub, ec.EllipticCurvePublicKey):
            pub.verify(sig, data, ec.ECDSA(_hash_obj(digest_name)))
            return True
        if isinstance(pub, ed25519.Ed25519PublicKey):
            pub.verify(sig, data)
            return True
    except InvalidSignature:
        return False
    except (KeyError, ValueError, TypeError):
        return False
    raise SmimeError(f"Verfahren {algo_name} nicht prüfbar")


# ------------------------------------------------------------------- roots
_ROOTS: dict[str, list] = {}
_ROOTS_LOCK = threading.Lock()
SYSTEM_BUNDLES = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/cert.pem")


def _read_pem(path: str) -> list:
    from cryptography import x509
    try:
        with open(path, "rb") as fh:
            data = fh.read(16 * 1024 * 1024)
        with warnings.catch_warnings():       # old roots with a zero serial number
            warnings.simplefilter("ignore")
            return x509.load_pem_x509_certificates(data)
    except (OSError, ValueError):
        return []


def system_roots() -> list:
    with _ROOTS_LOCK:
        if "system" not in _ROOTS:
            paths = [ssl.get_default_verify_paths().cafile, *SYSTEM_BUNDLES]
            certs: list = []
            for p in paths:
                if p and os.path.isfile(p):
                    certs = _read_pem(p)
                    if certs:
                        break
            if not certs:
                try:
                    import certifi
                    certs = _read_pem(certifi.where())
                except ImportError:
                    pass
            _ROOTS["system"] = certs
        return _ROOTS["system"]


def own_roots(path: str | None) -> list:
    if not path:
        return []
    with _ROOTS_LOCK:
        key = f"own:{path}"
        if key not in _ROOTS:
            _ROOTS[key] = _read_pem(path)
        return _ROOTS[key]


def _chain(leaf, pool: list, roots: list, at: datetime) -> tuple[str, str | None]:
    from cryptography.x509 import verification as xv
    if not roots:
        return "unknown", "keine Wurzelzertifikate"
    try:
        store = xv.Store(roots)
        verifier = (xv.PolicyBuilder().store(store).time(at)
                    .extension_policies(ca_policy=xv.ExtensionPolicy.webpki_defaults_ca(),
                                        ee_policy=xv.ExtensionPolicy.permit_all())
                    .build_client_verifier())
        verifier.verify(leaf, pool)
        return "trusted", None
    except xv.VerificationError as exc:
        return "untrusted", str(exc).split(" (encountered")[0][:200]
    except (ValueError, TypeError) as exc:
        return "unknown", str(exc)[:200]


def _emails(cert) -> list[str]:
    from cryptography import x509
    from cryptography.x509.oid import ExtensionOID, NameOID
    out: list[str] = []
    try:
        san = cert.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value
        out += [str(e) for e in san.get_values_for_type(x509.RFC822Name)]
    except x509.ExtensionNotFound:
        pass
    out += [str(a.value) for a in cert.subject.get_attributes_for_oid(NameOID.EMAIL_ADDRESS)]
    return list(dict.fromkeys(e.strip().lower() for e in out))[:20]


def _eku_ok(cert) -> bool:
    from cryptography import x509
    from cryptography.x509.oid import ExtensionOID
    try:
        eku = cert.extensions.get_extension_for_oid(ExtensionOID.EXTENDED_KEY_USAGE).value
    except x509.ExtensionNotFound:
        eku = None
    if eku is not None:
        oids = {o.dotted_string for o in eku}
        if EMAIL_PROTECTION not in oids and ANY_EKU not in oids:
            return False
    try:
        ku = cert.extensions.get_extension_for_oid(ExtensionOID.KEY_USAGE).value
        if not (ku.digital_signature or ku.content_commitment):
            return False
    except x509.ExtensionNotFound:
        pass
    return True


def verify_signed(der: bytes, content: bytes | None, from_addr: str | None, at: datetime | None = None,
                  roots: list | None = None) -> SignedInfo:
    """Check every signer of a CMS signed-data. ``content``: the signed MIME
    part for a detached signature (multipart/signed), None for opaque signing.
    ``at``: the time the chain must have been valid (delivery)."""
    from cryptography import x509
    kind, sd = _load(der)
    if kind != "signed_data":
        raise SmimeError(f"keine Signatur ({kind})")
    at = at or datetime.now(timezone.utc)
    roots = system_roots() if roots is None else roots
    certs = []
    for c in list(sd["certificates"] or [])[:50]:
        if c.name != "certificate":
            continue
        try:
            certs.append((c.chosen, x509.load_der_x509_certificate(c.chosen.dump())))
        except ValueError:
            continue
    encap = sd["encap_content_info"]
    inner = encap["content"].native if encap["content"] else None
    if content is None:
        content = inner
    info = SignedInfo([], inner, len(certs))
    from_low = (from_addr or "").lower()
    for si in list(sd["signer_infos"])[:20]:
        res = SignerResult("error")
        info.signers.append(res)
        sid = si["sid"]
        found = None
        for a1, c in certs:
            if sid.name == "issuer_and_serial_number":
                if (a1.serial_number == sid.chosen["serial_number"].native
                        and a1.issuer == sid.chosen["issuer"]):
                    found = c
                    break
            elif sid.name == "subject_key_identifier":
                if a1.key_identifier == sid.chosen.native:
                    found = c
                    break
        digest_name = si["digest_algorithm"]["algorithm"].native
        res.hash = _HASHES.get(digest_name, digest_name)
        attrs = si["signed_attrs"]
        st = _signed_attr(attrs, "signing_time")
        if st is not None:
            try:
                res.signing_time = st.native.astimezone(timezone.utc).isoformat(timespec="seconds")
            except (AttributeError, ValueError):
                pass
        if found is None:
            res.status, res.detail = "error", "Zertifikat des Unterzeichners fehlt"
            continue
        res.subject = found.subject.rfc4514_string()[:200]
        res.issuer = found.issuer.rfc4514_string()[:200]
        res.serial = format(found.serial_number, "X")
        res.not_after = found.not_valid_after_utc.isoformat(timespec="seconds")
        res.algo, res.bits = _key_desc(found.public_key())
        res.emails = _emails(found)
        res.from_match = bool(from_low) and from_low in res.emails
        res.eku_ok = _eku_ok(found)
        if content is None:
            res.status, res.detail = "error", "signierter Inhalt fehlt"
            continue
        if digest_name not in _HASHES or digest_name == "md5":
            res.status, res.detail = "unsupported", f"Hash {digest_name}"
            continue
        if attrs is not None and len(attrs):
            md = _signed_attr(attrs, "message_digest")
            if md is None or md.native != hashlib.new(digest_name, content).digest():
                res.status, res.detail = "invalid", "Inhalt verändert"
                continue
            data = b"\x31" + attrs.dump()[1:]
        else:
            data = content
        try:
            ok = _check_signature(found, si, data, digest_name)
        except SmimeError as exc:
            res.status, res.detail = "unsupported", str(exc)
            continue
        if not ok:
            res.status = "invalid"
            continue
        res.status = "valid"
        pool = [c for _, c in certs if c is not found]
        res.chain, res.chain_error = _chain(found, pool, roots, at)
    return info


def parse_any(der: bytes) -> str:
    """The CMS content type (signed_data, enveloped_data, …) or '' if unreadable."""
    try:
        return _load(der)[0]
    except SmimeError:
        return ""
