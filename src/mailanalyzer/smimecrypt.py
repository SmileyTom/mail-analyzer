"""S/MIME with the user's own certificate (expert view): import a PKCS#12
file, decrypt enveloped mail, sign outgoing mail (RFC 8551).

The certificate comes from a certificate authority (or the user's company);
the app does not issue any. The private key is kept like an OpenPGP key:
encrypted with the user's key-ring key (keystore.py). ``smime.py`` next to
this module only *reads* S/MIME structures for the analysis.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import pkcs7, pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

MAX_P12 = 64 * 1024
MAX_CMS = 25 * 1024 * 1024
P12_ROUNDS = 600_000                 # PBKDF2-HMAC-SHA256 for an exported .p12 (OWASP 2023)


class SmimeError(ValueError):
    pass


@dataclass(frozen=True)
class Identity:
    fingerprint: str              # SHA-256 of the certificate (lower-case hex)
    public: bytes                 # PEM: certificate, then the chain
    secret: bytes                 # PKCS#8 DER, unencrypted (sealed by the key ring)
    addresses: tuple[str, ...]
    algorithm: str
    subject: str
    issuer: str
    not_after: datetime


def _algorithm(key) -> str:
    if isinstance(key, rsa.RSAPrivateKey):
        return f"RSA-{key.key_size}"
    if isinstance(key, ec.EllipticCurvePrivateKey):
        return f"EC-{key.curve.name}"
    raise SmimeError("Nur RSA- und EC-Schlüssel werden unterstützt.")


def addresses_of(cert: x509.Certificate) -> tuple[str, ...]:
    out: list[str] = []
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        out += [a.strip().lower() for a in san.get_values_for_type(x509.RFC822Name)]
    except x509.ExtensionNotFound:
        pass
    out += [str(a.value).strip().lower() for a in cert.subject.get_attributes_for_oid(NameOID.EMAIL_ADDRESS)]
    return tuple(dict.fromkeys(a for a in out if "@" in a))


def _usable_for_mail(cert: x509.Certificate) -> bool:
    try:
        eku = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    except x509.ExtensionNotFound:
        return True
    return ExtendedKeyUsageOID.EMAIL_PROTECTION in eku or ExtendedKeyUsageOID.ANY_EXTENDED_KEY_USAGE in eku


def load_p12(data: bytes, password: str | None) -> Identity:
    """Read a .p12/.pfx file as exported from a browser, Outlook or Apple Mail."""
    if len(data) > MAX_P12:
        raise SmimeError("Die Datei ist zu groß für ein Zertifikat.")
    try:
        key, cert, chain = pkcs12.load_key_and_certificates(data, (password or "").encode() or None)
    except ValueError as exc:
        raise SmimeError("Die Datei lässt sich nicht öffnen – falsches Passwort oder keine .p12-Datei.") from exc
    if key is None or cert is None:
        raise SmimeError("In der Datei fehlt der private Schlüssel oder das Zertifikat.")
    if not _usable_for_mail(cert):
        raise SmimeError("Das Zertifikat ist nicht für E-Mail (S/MIME) ausgestellt.")
    addresses = addresses_of(cert)
    if not addresses:
        raise SmimeError("Das Zertifikat enthält keine E-Mail-Adresse.")
    public = cert.public_bytes(serialization.Encoding.PEM) + b"".join(
        c.public_bytes(serialization.Encoding.PEM) for c in chain or [])
    secret = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                               serialization.NoEncryption())
    return Identity(hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest(), public, secret,
                    addresses, _algorithm(key), cert.subject.rfc4514_string(), cert.issuer.rfc4514_string(),
                    cert.not_valid_after_utc)


def certificates(public: bytes) -> list[x509.Certificate]:
    return x509.load_pem_x509_certificates(public)


def _key(secret: bytes):
    return serialization.load_der_private_key(secret, None)


def _as_der(data: bytes) -> bytes:
    """Thunderbird (NSS) writes BER with indefinite lengths, the decryption of
    ``cryptography`` reads DER only (SR7 B6)."""
    from asn1crypto import cms
    try:
        return cms.ContentInfo.load(data).dump(force=True)
    except Exception as exc:          # noqa: BLE001 – asn1crypto raises ValueError, TypeError, …
        raise SmimeError("CMS structure not readable") from exc


def recipient_serials(der: bytes) -> set[str]:
    """Serial numbers (hex, upper case) the mail is encrypted to."""
    from . import smime
    try:
        return {r.serial for r in smime.describe_envelope(der).recipients if r.serial}
    except smime.SmimeError:
        return set()


def serial_of(public: bytes) -> str:
    return format(certificates(public)[0].serial_number, "X")


def decrypt(der: bytes, public: bytes, secret: bytes) -> bytes:
    """The MIME entity inside an enveloped mail (RSA key transport)."""
    if len(der) > MAX_CMS:
        raise SmimeError("too large")
    der = _as_der(der)
    try:
        return pkcs7.pkcs7_decrypt_der(der, certificates(public)[0], _key(secret), [])
    except (ValueError, TypeError, NotImplementedError) as exc:
        raise SmimeError(f"decryption failed: {exc}") from exc
    except Exception as exc:          # noqa: BLE001 – e.g. UnsupportedAlgorithm (AES-GCM, EC recipients)
        raise SmimeError(f"decryption failed: {exc}") from exc


def sign_entity(entity: bytes, public: bytes, secret: bytes) -> bytes:
    """Detached CMS signature (DER) over a canonical (CRLF) MIME entity."""
    certs = certificates(public)
    builder = pkcs7.PKCS7SignatureBuilder().set_data(entity).add_signer(certs[0], _key(secret), hashes.SHA256())
    for c in certs[1:]:
        builder = builder.add_certificate(c)
    return builder.sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature,
                                                     pkcs7.PKCS7Options.Binary])


def signed_mail(head: list[bytes], entity: bytes, public: bytes, secret: bytes) -> bytes:
    """multipart/signed (application/pkcs7-signature) with the given outer header fields."""
    sig = base64.encodebytes(sign_entity(entity, public, secret)).replace(b"\n", b"\r\n")
    boundary = "=_ma_smime_" + secrets.token_hex(12)
    head = head + [b"MIME-Version: 1.0",
                   (f'Content-Type: multipart/signed; protocol="application/pkcs7-signature"; micalg=sha-256;'
                    f'\r\n boundary="{boundary}"').encode()]
    return (b"\r\n".join(head) + b"\r\n\r\nThis is a cryptographically signed message in MIME format.\r\n\r\n"
            + f"--{boundary}\r\n".encode() + entity
            + f"\r\n--{boundary}\r\nContent-Type: application/pkcs7-signature; name=\"smime.p7s\"\r\n"
              f"Content-Transfer-Encoding: base64\r\n"
              f"Content-Disposition: attachment; filename=\"smime.p7s\"\r\n\r\n".encode()
            + sig + f"--{boundary}--\r\n".encode())


def export_p12(public: bytes, secret: bytes, password: str, name: str = "") -> bytes:
    """The certificate with its private key as a .p12 file, protected with the password:
    PBES2 with AES-256-CBC and PBKDF2-HMAC-SHA256, P12_ROUNDS rounds (cryptography's default is
    20 000). The MAC over the file keeps 2048 rounds – cryptography has no setting for it, so the
    password itself must be strong (the export form suggests one)."""
    certs = certificates(public)
    enc = (serialization.PrivateFormat.PKCS12.encryption_builder()
           .kdf_rounds(P12_ROUNDS)
           .key_cert_algorithm(pkcs12.PBES.PBESv2SHA256AndAES256CBC)
           .hmac_hash(hashes.SHA256())
           .build(password.encode()))
    return pkcs12.serialize_key_and_certificates(
        name.encode()[:64] or None, _key(secret), certs[0], certs[1:] or None, enc)


def describe(public: bytes) -> dict:
    cert = certificates(public)[0]
    return {"subject": cert.subject.rfc4514_string(), "issuer": cert.issuer.rfc4514_string(),
            "not_after": cert.not_valid_after_utc, "self_signed": cert.subject == cert.issuer}
