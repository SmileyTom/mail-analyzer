"""Sample mails for the S/MIME and OpenPGP tests, made on the fly.

OpenPGP keys and signatures are built here packet by packet (v4, Ed25519);
the parser itself is checked against the test vectors of RFC 9580 in
test_e2e.py. S/MIME uses the builders of ``cryptography``.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import struct

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

NOW = dt.datetime(2026, 11, 20, 12, 0, tzinfo=dt.timezone.utc)
SENDER = "alice@example.org"

# --------------------------------------------------------------- OpenPGP
ED_OID = bytes.fromhex("2b06010401da470f01")


def packet(tag: int, body: bytes) -> bytes:
    n = len(body)
    if n < 192:
        ln = bytes([n])
    elif n < 8384:
        n2 = n - 192
        ln = bytes([(n2 >> 8) + 192, n2 & 0xFF])
    else:
        ln = b"\xff" + struct.pack(">I", n)
    return bytes([0xC0 | tag]) + ln + body


def mpi(value: int) -> bytes:
    return struct.pack(">H", value.bit_length()) + value.to_bytes((value.bit_length() + 7) // 8, "big")


def armor(kind: str, data: bytes) -> bytes:
    b64 = base64.b64encode(data).decode()
    lines = "\n".join(b64[i:i + 64] for i in range(0, len(b64), 64))
    return f"-----BEGIN PGP {kind}-----\n\n{lines}\n-----END PGP {kind}-----\n".encode()


class PgpKey:
    def __init__(self, uid: str = f"Alice <{SENDER}>", created: int = 1_700_000_000):
        self.sk = ed25519.Ed25519PrivateKey.generate()
        pub = self.sk.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.body = (b"\x04" + struct.pack(">I", created) + b"\x16" + bytes([len(ED_OID)]) + ED_OID
                     + mpi(int.from_bytes(b"\x40" + pub, "big")))
        self.fpr = hashlib.sha1(b"\x99" + struct.pack(">H", len(self.body)) + self.body).digest()
        self.uid = uid.encode()

    def _sign(self, sig_type: int, data: bytes, created: int = 1_750_000_000) -> bytes:
        sub = (bytes([5, 2]) + struct.pack(">I", created)
               + bytes([22, 33, 4]) + self.fpr)
        hashed = bytes([4, sig_type, 22, 8]) + struct.pack(">H", len(sub)) + sub
        digest = hashlib.sha256(data + hashed + b"\x04\xff" + struct.pack(">I", len(hashed))).digest()
        sig = self.sk.sign(digest)
        unhashed = bytes([9, 16]) + self.fpr[-8:]
        return packet(2, hashed + struct.pack(">H", len(unhashed)) + unhashed + digest[:2]
                      + mpi(int.from_bytes(sig[:32], "big")) + mpi(int.from_bytes(sig[32:], "big")))

    def public(self) -> bytes:
        frame = b"\x99" + struct.pack(">H", len(self.body)) + self.body
        uid_sig = self._sign(0x13, frame + b"\xb4" + struct.pack(">I", len(self.uid)) + self.uid)
        return packet(6, self.body) + packet(13, self.uid) + uid_sig

    def sign(self, data: bytes, text: bool = False) -> bytes:
        if text:
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        return self._sign(0x01 if text else 0x00, data)


def autocrypt_header(key: PgpKey, addr: str = SENDER) -> str:
    kd = base64.b64encode(key.public()).decode()
    return f"addr={addr}; prefer-encrypt=mutual; keydata={kd}"


def mail(headers: dict[str, str], body: bytes) -> bytes:
    head = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
    return head.encode() + b"\r\n" + body


BASE = {"From": f"Alice <{SENDER}>", "To": "bob@example.net", "Subject": "Hallo",
        "Date": "Thu, 20 Nov 2026 12:00:00 +0000", "Message-ID": "<m1@example.org>", "MIME-Version": "1.0"}


def pgp_mime_signed(key: PgpKey, text: bytes = b"Hallo Bob,\r\nbis morgen.\r\n", tamper: bool = False,
                    autocrypt: bool = True, inner_headers: str = "", **extra) -> bytes:
    part = (b"Content-Type: text/plain; charset=utf-8" + inner_headers.encode()
            + b"\r\nContent-Transfer-Encoding: 7bit\r\n\r\n" + text)
    sig = armor("SIGNATURE", key.sign(part))
    if tamper:
        part = part.replace(b"morgen", b"heute!")
    body = (b"--b1\r\n" + part + b"\r\n--b1\r\nContent-Type: application/pgp-signature; name=\"signature.asc\"\r\n\r\n"
            + sig + b"\r\n--b1--\r\n")
    h = {**BASE, "Content-Type": 'multipart/signed; micalg=pgp-sha256; protocol="application/pgp-signature"; '
                                 'boundary="b1"', **extra}
    if autocrypt:
        h["Autocrypt"] = autocrypt_header(key)
    return mail(h, body)


def pgp_mime_signed_with_key(key: PgpKey, attach: bytes | None = None) -> bytes:
    """As Proton sends it: PGP/MIME signed, the public key attached inside the signed
    part, no Autocrypt header."""
    attach = key.public() if attach is None else attach
    part = (b'Content-Type: multipart/mixed; boundary="m1"\r\n\r\n--m1\r\n'
            b"Content-Type: text/plain; charset=utf-8\r\n\r\nHallo Bob\r\n--m1\r\n"
            b'Content-Type: application/pgp-keys; name="publickey.asc"\r\n'
            b'Content-Disposition: attachment; filename="publickey.asc"\r\n\r\n'
            + armor("PUBLIC KEY BLOCK", attach) + b"\r\n--m1--")
    sig = armor("SIGNATURE", key.sign(part))
    body = (b"--b1\r\n" + part + b"\r\n--b1\r\nContent-Type: application/pgp-signature; name=\"signature.asc\"\r\n\r\n"
            + sig + b"\r\n--b1--\r\n")
    return mail({**BASE, "Content-Type": 'multipart/signed; micalg=pgp-sha256; protocol="application/pgp-signature"; '
                                         'boundary="b1"'}, body)


def inline_signed(key: PgpKey, text: str = "Treffen um 10 Uhr.\n- Alice") -> bytes:
    lines = text.split("\n")
    signed = "\r\n".join(lines).encode()
    sig = armor("SIGNATURE", key.sign(signed, text=True))
    escaped = "\n".join(("- " + ln) if ln.startswith("-") else ln for ln in lines)
    block = b"-----BEGIN PGP SIGNED MESSAGE-----\nHash: SHA256\n\n" + escaped.encode() + b"\n" + sig
    body = base64.encodebytes(block.replace(b"\n", b"\r\n"))
    return mail({**BASE, "Content-Type": "text/plain; charset=utf-8", "Content-Transfer-Encoding": "base64",
                 "Autocrypt": autocrypt_header(key)}, body.replace(b"\n", b"\r\n"))


def pgp_message(recipients: list[tuple[bytes, int, int]], protection: str = "seipd1") -> bytes:
    """PKESK v3 packets ((key id, algo, bits)) and a dummy encrypted body."""
    out = b""
    for kid, algo, bits in recipients:
        out += packet(1, b"\x03" + kid + bytes([algo]) + mpi((1 << (bits - 1)) | 12345))
    if protection == "seipd1":
        out += packet(18, b"\x01" + bytes(40))
    elif protection == "sed":
        out += packet(9, bytes(40))
    return out


def pgp_mime_encrypted(message: bytes, subject: str = "Hallo", html_around: bool = False) -> bytes:
    enc = (b"--e1\r\nContent-Type: application/pgp-encrypted\r\n\r\nVersion: 1\r\n\r\n--e1\r\n"
           b"Content-Type: application/octet-stream; name=\"encrypted.asc\"\r\n\r\n"
           + armor("MESSAGE", message) + b"\r\n--e1--\r\n")
    h = {**BASE, "Subject": subject,
         "Content-Type": 'multipart/encrypted; protocol="application/pgp-encrypted"; boundary="e1"'}
    if not html_around:
        return mail(h, enc)
    html = b"Content-Type: text/html\r\n\r\n<img src=\"http://attacker.example/"
    body = (b"--m1\r\n" + html + b"\r\n--m1\r\nContent-Type: multipart/encrypted; "
            b"protocol=\"application/pgp-encrypted\"; boundary=\"e1\"\r\n\r\n" + enc
            + b"\r\n--m1\r\nContent-Type: text/html\r\n\r\n\">\r\n--m1--\r\n")
    return mail({**h, "Content-Type": 'multipart/mixed; boundary="m1"'}, body)


# ----------------------------------------------------------------- S/MIME
def ca_and_cert(email: str = SENDER, key_type: str = "rsa", eku=ExtendedKeyUsageOID.EMAIL_PROTECTION):
    ck = ec.generate_private_key(ec.SECP256R1())
    cn = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test Mail CA")])
    ca = (x509.CertificateBuilder().subject_name(cn).issuer_name(cn).public_key(ck.public_key()).serial_number(1)
          .not_valid_before(NOW - dt.timedelta(days=30)).not_valid_after(NOW + dt.timedelta(days=365))
          .add_extension(x509.BasicConstraints(True, None), True)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ck.public_key()), False)
          .sign(ck, hashes.SHA256()))
    ek = rsa.generate_private_key(65537, 2048) if key_type == "rsa" else ec.generate_private_key(ec.SECP256R1())
    ee = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Alice")]))
          .issuer_name(cn).public_key(ek.public_key()).serial_number(0x1234)
          .not_valid_before(NOW - dt.timedelta(days=10)).not_valid_after(NOW + dt.timedelta(days=200))
          .add_extension(x509.SubjectAlternativeName([x509.RFC822Name(email)]), False)
          .add_extension(x509.ExtendedKeyUsage([eku]), False)
          .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ck.public_key()), False)
          .sign(ck, hashes.SHA256()))
    return ca, ee, ek


def smime_clear_signed(ee, ek, text: bytes = b"Hallo Bob\r\n", tamper: bool = False, **extra) -> bytes:
    part = b"Content-Type: text/plain; charset=utf-8\r\n\r\n" + text
    der = pkcs7.PKCS7SignatureBuilder().set_data(part).add_signer(ee, ek, hashes.SHA256()).sign(
        serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature])
    if tamper:
        part = part.replace(b"Bob", b"Eve")
    b64 = base64.encodebytes(der).replace(b"\n", b"\r\n")
    body = (b"--s1\r\n" + part + b"\r\n--s1\r\nContent-Type: application/pkcs7-signature; name=smime.p7s\r\n"
            b"Content-Transfer-Encoding: base64\r\n\r\n" + b64 + b"\r\n--s1--\r\n")
    return mail({**BASE, "Content-Type": 'multipart/signed; protocol="application/pkcs7-signature"; '
                                         'micalg=sha-256; boundary="s1"', **extra}, body)


def _ber_outer(der: bytes) -> bytes:
    """ContentInfo with indefinite lengths for the outer SEQUENCE and [0], as NSS
    (Thunderbird) writes it."""
    def body(b: bytes) -> tuple[bytes, bytes]:      # (tag, contents) of a definite-length TLV
        n = b[1]
        if n < 0x80:
            return b[:1], b[2:2 + n]
        k = n & 0x7F
        size = int.from_bytes(b[2:2 + k], "big")
        return b[:1], b[2 + k:2 + k + size]
    _, ci = body(der)
    oid_len = 2 + ci[1]
    _, inner = body(ci[oid_len:])
    return b"\x30\x80" + ci[:oid_len] + b"\xa0\x80" + inner + b"\x00" * 4


def smime_nss_signed(ee, ek, text: bytes = b"Hallo Bob\r\n", tamper: bool = False,
                     pref_oid: str = "1.3.6.1.4.1.311.16.4") -> bytes:
    """Detached signature like Thunderbird/Outlook make it: Microsoft's
    encryptionKeyPreference (1.3.6.1.4.1.311.16.4) among the signed attributes,
    BER with indefinite lengths outside."""
    from asn1crypto import algos, cms, core
    from asn1crypto import x509 as ax509
    from cryptography.hazmat.primitives.asymmetric import padding
    part = b"Content-Type: text/plain; charset=utf-8\r\n\r\n" + text
    cert = ax509.Certificate.load(ee.public_bytes(serialization.Encoding.DER))
    isn = cms.IssuerAndSerialNumber({"issuer": cert.issuer, "serial_number": cert.serial_number})
    # raw bytes: the attribute must not depend on what asn1crypto knows
    ms_pref = cms.CMSAttribute.load(_tlv(0x30, core.ObjectIdentifier(pref_oid).dump()
                                         + _tlv(0x31, isn.dump())))
    attrs = cms.CMSAttributes([
        cms.CMSAttribute({"type": "content_type", "values": ["data"]}),
        cms.CMSAttribute({"type": "signing_time", "values": [cms.Time(name="utc_time", value=NOW)]}),
        cms.CMSAttribute({"type": "message_digest", "values": [hashlib.sha256(part).digest()]}),
        ms_pref,
    ])
    si = cms.SignerInfo({
        "version": "v1",
        "sid": cms.SignerIdentifier(name="issuer_and_serial_number", value=isn),
        "digest_algorithm": algos.DigestAlgorithm({"algorithm": "sha256"}),
        "signed_attrs": attrs,
        "signature_algorithm": algos.SignedDigestAlgorithm({"algorithm": "rsassa_pkcs1v15"}),
        "signature": b"",
    })
    to_sign = b"\x31" + si["signed_attrs"].dump()[1:]
    si["signature"] = ek.sign(to_sign, padding.PKCS1v15(), hashes.SHA256())
    sd = cms.SignedData({
        "version": "v1",
        "digest_algorithms": [algos.DigestAlgorithm({"algorithm": "sha256"})],
        "encap_content_info": {"content_type": "data"},
        "certificates": [cert],
        "signer_infos": [si],
    })
    der = _ber_outer(cms.ContentInfo({"content_type": "signed_data", "content": sd}).dump())
    if tamper:
        part = part.replace(b"Bob", b"Eve")
    b64 = base64.encodebytes(der).replace(b"\n", b"\r\n")
    body = (b"--s1\r\n" + part + b"\r\n--s1\r\nContent-Type: application/pkcs7-signature; name=smime.p7s\r\n"
            b"Content-Transfer-Encoding: base64\r\n\r\n" + b64 + b"\r\n--s1--\r\n")
    return mail({**BASE, "Content-Type": 'multipart/signed; protocol="application/pkcs7-signature"; '
                                         'micalg=sha-256; boundary="s1"'}, body)


def _tlv(tag: int, contents: bytes) -> bytes:
    n = len(contents)
    if n < 0x80:
        return bytes([tag, n]) + contents
    size = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([tag, 0x80 | len(size)]) + size + contents


def smime_opaque_signed(ee, ek, inner: bytes = b"Content-Type: text/plain\r\n\r\nGeheim? Nein.\r\n") -> bytes:
    der = pkcs7.PKCS7SignatureBuilder().set_data(inner).add_signer(ee, ek, hashes.SHA256()).sign(
        serialization.Encoding.DER, [])
    b64 = base64.encodebytes(der).replace(b"\n", b"\r\n")
    return mail({**BASE, "Content-Type": 'application/pkcs7-mime; smime-type=signed-data; name=smime.p7m',
                 "Content-Transfer-Encoding": "base64"}, b64)


def smime_enveloped(recipient_cert) -> bytes:
    der = pkcs7.PKCS7EnvelopeBuilder().set_data(b"Content-Type: text/plain\r\n\r\nx\r\n").add_recipient(
        recipient_cert).encrypt(serialization.Encoding.DER, [])
    b64 = base64.encodebytes(der).replace(b"\n", b"\r\n")
    return mail({**BASE, "Subject": "...", "Content-Type": 'application/pkcs7-mime; smime-type=enveloped-data; '
                                                           'name=smime.p7m',
                 "Content-Transfer-Encoding": "base64"}, b64)


def smime_auth_enveloped(recipient_cert) -> bytes:
    """AuthEnvelopedData (RFC 5083) with AES-256-GCM – the key and content are dummies."""
    from asn1crypto import algos, cms, core
    from asn1crypto import x509 as ax509
    cert = ax509.Certificate.load(recipient_cert.public_bytes(serialization.Encoding.DER))
    ri = cms.RecipientInfo(name="ktri", value=cms.KeyTransRecipientInfo({
        "version": "v0",
        "rid": cms.RecipientIdentifier(name="issuer_and_serial_number", value=cms.IssuerAndSerialNumber({
            "issuer": cert.issuer, "serial_number": cert.serial_number})),
        "key_encryption_algorithm": cms.KeyEncryptionAlgorithm({"algorithm": "rsaes_oaep"}),
        "encrypted_key": bytes(256)}))
    # GCMParameters ::= SEQUENCE { aes-nonce OCTET STRING, aes-ICVlen INTEGER DEFAULT 12 }
    params = core.Any.load(bytes.fromhex("3011040c") + bytes(12) + bytes.fromhex("020110"))
    gcm = algos.EncryptionAlgorithm({"algorithm": "aes256_gcm", "parameters": params})
    aed = cms.AuthEnvelopedData({
        "version": "v0", "recipient_infos": [ri],
        "auth_encrypted_content_info": cms.EncryptedContentInfo({
            "content_type": "data", "content_encryption_algorithm": gcm, "encrypted_content": bytes(32)}),
        "mac": core.OctetString(bytes(16))})
    der = cms.ContentInfo({"content_type": "authenticated_enveloped_data", "content": aed}).dump()
    b64 = base64.encodebytes(der).replace(b"\n", b"\r\n")
    return mail({**BASE, "Content-Type": 'application/pkcs7-mime; smime-type=authEnveloped-data; name=smime.p7m',
                 "Content-Transfer-Encoding": "base64"}, b64)
