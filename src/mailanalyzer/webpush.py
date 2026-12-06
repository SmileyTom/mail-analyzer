"""Web push: encrypt a message for one browser and hand it to its push service.

* RFC 8291 – message encryption (``aes128gcm``, RFC 8188): only the browser
  that created the subscription can read the text; the push service in between
  sees when a message comes and how large it is.
* RFC 8292 – VAPID: the installation signs each request with its own key, so
  the push service accepts messages for a subscription only from here.

Built on ``cryptography`` (ECDH P-256, HKDF, AES-GCM, ECDSA) – no further
dependency. The address of the push service comes from the browser, that is
from outside: only https, only the known push services (plus the admin's
additions), only public addresses, no redirects.
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import socket
import ssl
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import netguard

# Push services of the browser makers (host or parent domain). Admins can add more.
PUSH_HOSTS = ("fcm.googleapis.com", "push.services.mozilla.com", "push.apple.com", "notify.windows.com")
RECORD_SIZE = 4096
MAX_PAYLOAD = 3000          # bytes of JSON; leaves room below the 4096 bytes every push service takes
TIMEOUT = 10
VAPID_HOURS = 12


class WebPushError(Exception):
    pass


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64u(text: str) -> bytes:
    text = (text or "").strip()
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError) as exc:
        raise WebPushError("not base64url") from exc


# ------------------------------------------------------------------ keys of the installation
def new_private_key() -> str:
    """A fresh VAPID key (P-256) as PEM text."""
    key = ec.generate_private_key(ec.SECP256R1())
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode("ascii")


def load_private_key(pem: str) -> ec.EllipticCurvePrivateKey:
    key = serialization.load_pem_private_key(pem.encode("ascii"), password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise WebPushError("the stored key is not a P-256 key")
    return key


def public_key_b64(key: ec.EllipticCurvePrivateKey) -> str:
    """The public key as browsers want it (``applicationServerKey``): uncompressed point, base64url."""
    return b64u(key.public_key().public_bytes(serialization.Encoding.X962,
                                              serialization.PublicFormat.UncompressedPoint))


# ------------------------------------------------------------------ RFC 8291
def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def check_keys(p256dh: str, auth: str) -> None:
    """The browser's keys have the right form (raises WebPushError)."""
    point, secret = unb64u(p256dh), unb64u(auth)
    if len(secret) != 16 or len(point) != 65 or point[0] != 4:
        raise WebPushError("unexpected subscription keys")
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
    except ValueError as exc:
        raise WebPushError("unexpected subscription keys") from exc


def encrypt(plaintext: bytes, p256dh: str, auth: str, *, salt: bytes | None = None,
            sender_key: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """The request body for one subscription. ``salt`` and ``sender_key`` are fresh
    for every message; they are parameters only for the test vector of the RFC."""
    check_keys(p256dh, auth)
    if len(plaintext) > RECORD_SIZE - 16 - 1 - 86:
        raise WebPushError("message too long")
    ua_point, auth_secret = unb64u(p256dh), unb64u(auth)
    ua_public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_point)
    sender_key = sender_key or ec.generate_private_key(ec.SECP256R1())
    as_point = sender_key.public_key().public_bytes(serialization.Encoding.X962,
                                                    serialization.PublicFormat.UncompressedPoint)
    salt = salt or os.urandom(16)
    shared = sender_key.exchange(ec.ECDH(), ua_public)
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_point + as_point, 32)
    key = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    # one record: the text, then the delimiter of the last record (RFC 8188)
    body = AESGCM(key).encrypt(nonce, plaintext + b"\x02", None)
    return salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(as_point)]) + as_point + body


def decrypt(body: bytes, receiver_key: ec.EllipticCurvePrivateKey, auth: str) -> bytes:
    """What a browser does with the body – for tests."""
    salt, idlen = body[:16], body[20]
    as_point, data = body[21:21 + idlen], body[21 + idlen:]
    ua_point = receiver_key.public_key().public_bytes(serialization.Encoding.X962,
                                                      serialization.PublicFormat.UncompressedPoint)
    shared = receiver_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_point))
    ikm = _hkdf(unb64u(auth), shared, b"WebPush: info\x00" + ua_point + as_point, 32)
    key = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    return AESGCM(key).decrypt(nonce, data, None).rstrip(b"\x00")[:-1]


# ------------------------------------------------------------------ RFC 8292
def vapid_header(key: ec.EllipticCurvePrivateKey, endpoint: str, subject: str, now: float | None = None) -> str:
    """``Authorization`` for one push service: a signed token naming that service and us."""
    u = urlsplit(endpoint)
    claims = {"aud": f"{u.scheme}://{u.netloc}", "exp": int((now or time.time()) + VAPID_HOURS * 3600),
              "sub": subject}
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    token = head + "." + b64u(json.dumps(claims, separators=(",", ":")).encode())
    r, s = decode_dss_signature(key.sign(token.encode("ascii"), ec.ECDSA(hashes.SHA256())))
    signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return f"vapid t={token}.{b64u(signature)}, k={public_key_b64(key)}"


# ------------------------------------------------------------------ the address from the browser
def clean_hosts(values) -> list[str]:
    """The admin's additional push services: host names only."""
    out = []
    for v in values or []:
        h = str(v).strip().lower().lstrip(".")
        if h and len(h) <= 253 and all(p and p.replace("-", "").isalnum() for p in h.split(".")) and "." in h \
                and h not in out:
            out.append(h)
    return out[:20]


def check_endpoint(endpoint: str, extra_hosts=()) -> str:
    """The host of a subscription's address, if it is one we send to (raises WebPushError)."""
    try:
        u = urlsplit(endpoint or "")
        port = u.port
    except ValueError as exc:
        raise WebPushError("not an address") from exc
    host = (u.hostname or "").lower().rstrip(".")
    if u.scheme != "https" or not host or port not in (None, 443) or u.username or u.password \
            or len(endpoint) > 2000:
        raise WebPushError("only https addresses of a push service")
    allowed = tuple(PUSH_HOSTS) + tuple(clean_hosts(extra_hosts))
    if not any(host == a or host.endswith("." + a) for a in allowed):
        raise WebPushError(f"unknown push service: {host}")
    return host


class _Pinned(http.client.HTTPSConnection):
    """Connects to the address that was checked; TLS still checks the certificate for the name."""

    def __init__(self, host: str, ip: str, context: ssl.SSLContext, timeout: float):
        super().__init__(host, 443, timeout=timeout, context=context)
        self._ip, self._ctx = ip, context

    def connect(self) -> None:
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._ctx.wrap_socket(sock, server_hostname=self.host)


def post(endpoint: str, body: bytes, headers: dict[str, str], extra_hosts=(), timeout: float = TIMEOUT) -> int:
    """Hand one encrypted message to the push service; returns its status. No redirects."""
    host = check_endpoint(endpoint, extra_hosts)
    try:
        ip = netguard.public_ip(host, 443)
    except netguard.PrivateTarget as exc:
        raise WebPushError(str(exc)) from exc
    u = urlsplit(endpoint)
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    conn = _Pinned(host, ip, ctx, timeout)
    try:
        conn.request("POST", u.path + (("?" + u.query) if u.query else ""), body=body, headers=headers)
        r = conn.getresponse()
        r.read(2048)
        return r.status
    except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
        raise WebPushError(str(exc)[:160] or type(exc).__name__) from exc
    finally:
        conn.close()


def send(endpoint: str, p256dh: str, auth: str, message: dict, key: ec.EllipticCurvePrivateKey, subject: str,
         *, ttl: int = 43200, urgent: bool = False, topic: str = "", extra_hosts=()) -> int:
    """Encrypt ``message`` (JSON) for the subscription and send it. Returns the HTTP status:
    201 accepted, 404/410 the subscription is gone, anything else is a failure."""
    data = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) > MAX_PAYLOAD:
        raise WebPushError("message too long")
    headers = {"Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": str(int(ttl)),
               "Urgency": "high" if urgent else "normal", "Authorization": vapid_header(key, endpoint, subject)}
    if topic:
        headers["Topic"] = topic[:32]
    return post(endpoint, encrypt(data, p256dh, auth), headers, extra_hosts)
