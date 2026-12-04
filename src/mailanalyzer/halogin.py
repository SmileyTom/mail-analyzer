"""Login through Home Assistant: a signed one-time token handed over by the browser.

A small Home Assistant app (an "add-on" with Ingress) knows which Home
Assistant user clicked it. It signs a short-lived token with its Ed25519
private key and sends the browser to ``/login/ha?token=…``. This module checks
the token with the app's public key and finds the linked user. Off by default.

Token format (JWS compact serialisation, the same as a JWT with ``alg: EdDSA``)::

    BASE64URL(header) "." BASE64URL(payload) "." BASE64URL(signature)

* base64url without padding (RFC 7515), the whole token at most 4096 characters;
* header: JSON object with ``"alg": "EdDSA"`` (``typ``/``kid`` allowed, nothing else);
* payload: JSON object with
  - ``sub``: the Home Assistant user id (string, 1–128 characters, compared as is),
  - ``aud``: the address of this app as set in the settings (string, exact match),
  - ``iat``: when the token was made (integer, Unix seconds),
  - ``jti``: a random nonce (16–128 characters ``A–Z a–z 0–9 - _``; 16 random bytes in
    base64url are enough),
  - optional ``exp`` (integer, Unix seconds) – never later than ``iat`` + the allowed age;
  - optional ``iss`` (string, ignored);
* signature: Ed25519 (RFC 8032) over the ASCII bytes ``BASE64URL(header) "." BASE64URL(payload)``.

The token is accepted once, at most ``max_age`` seconds (≤ 60) after ``iat``
(5 seconds of clock difference are tolerated), only for the configured
``aud`` and only for a ``sub`` an admin linked to a user. The nonce of every
accepted token is kept in the database until the token would have expired
anyway, so a second use fails – also on another web worker.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import AppUser, HaLink, HaLoginNonce, Setting, utcnow

SETTING_KEY = "ha_login"
MAX_AGE_LIMIT = 60          # seconds; also how long a nonce is kept
CLOCK_SKEW = 5              # seconds a token may come "from the future"
TOKEN_MAX = 4096
HA_ID_MAX = 128
_JTI_RE = re.compile(r"[A-Za-z0-9_-]{16,128}")
_HEADER_KEYS = {"alg", "typ", "kid"}


class HaTokenError(ValueError):
    """The token is not accepted; ``reason`` is for the log only (never shown)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class InputError(ValueError):
    """A wrong value in the settings form (message for the user, German, translated in i18n)."""


class HaSettings(BaseModel):
    enabled: bool = False
    public_key: str = ""                    # Ed25519 public key, 32 bytes base64url
    audience: str = ""                      # "aud" a token must carry: the app's address
    max_age: int = Field(MAX_AGE_LIMIT, ge=5, le=MAX_AGE_LIMIT)
    # "factor": Home Assistant replaces the password, the user's own second factor
    # is still asked; "full": Home Assistant alone logs in
    counts_as: Literal["factor", "full"] = "factor"
    # with several users "full" applies only after this explicit choice
    full_with_several_users: bool = False


# ------------------------------------------------------------------ settings
def env_switch() -> str | None:
    """``MA_HA_LOGIN``: "off" switches the login off whatever the settings say,
    "on" switches it on until the settings were saved in the app."""
    raw = os.environ.get("MA_HA_LOGIN", "").strip().lower()
    if raw in ("1", "on", "true", "yes"):
        return "on"
    if raw in ("0", "off", "false", "no"):
        return "off"
    return None


def _env_defaults() -> HaSettings:
    values: dict = {"enabled": env_switch() == "on"}
    key = os.environ.get("MA_HA_PUBLIC_KEY", "").strip()
    if key:
        try:
            values["public_key"] = normalize_public_key(key)
        except ValueError:
            pass                          # shown as "no key" in the settings
    try:
        values["audience"] = norm_audience(os.environ.get("MA_HA_AUDIENCE", "")) or default_audience()
    except InputError:
        pass                              # shown as "no address" in the settings
    try:
        age = int(os.environ.get("MA_HA_MAX_AGE", "") or MAX_AGE_LIMIT)
        values["max_age"] = min(max(age, 5), MAX_AGE_LIMIT)
    except ValueError:
        pass
    if os.environ.get("MA_HA_COUNTS_AS", "").strip().lower() == "full":
        values["counts_as"] = "full"
    return HaSettings(**values)


def default_audience() -> str:
    """The origin of ``MA_PUBLIC_URL`` (scheme://host[:port]), if set."""
    public = os.environ.get("MA_PUBLIC_URL", "").strip()
    if not public:
        return ""
    parts = urlsplit(public)
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""


def norm_audience(text: str) -> str:
    """The address a token must name: scheme://host[:port], nothing else (empty allowed)."""
    value = " ".join((text or "").split()).rstrip("/")
    if not value:
        return ""
    parts = urlsplit(value)
    if parts.scheme not in ("https", "http") or not parts.hostname or parts.path or parts.query \
            or parts.fragment or parts.username or parts.password or len(value) > 256:
        raise InputError("Die Adresse muss die Form https://name[:port] haben.")
    return value


def load(s: Session) -> HaSettings:
    row = s.get(Setting, SETTING_KEY)
    if row is not None and isinstance(row.value, dict):
        try:
            return HaSettings.model_validate(row.value)
        except ValueError:
            return HaSettings()               # a broken value never switches it on
    return _env_defaults()


def save(s: Session, settings: HaSettings) -> None:
    row = s.get(Setting, SETTING_KEY) or Setting(key=SETTING_KEY)
    row.value, row.updated_at = settings.model_dump(), utcnow()
    s.add(row)


def usable(settings: HaSettings) -> bool:
    return bool(settings.enabled and settings.public_key and settings.audience and env_switch() != "off")


def active(s: Session) -> HaSettings | None:
    """The settings if a login through Home Assistant is possible now."""
    settings = load(s)
    return settings if usable(settings) else None


def counts_fully(settings: HaSettings, several_users: bool) -> bool:
    """Does Home Assistant alone log in? With several users only after the explicit choice."""
    return settings.counts_as == "full" and (not several_users or settings.full_with_several_users)


# ---------------------------------------------------------------- key, token
def _b64decode(text: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_-]*", text):
        raise ValueError("not base64url")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def normalize_public_key(text: str) -> str:
    """An Ed25519 public key as PEM, or 32 raw bytes / DER in base64 or base64url
    → 32 bytes base64url. Raises ValueError for anything else."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    text = (text or "").strip()
    if not text or len(text) > 1000:
        raise InputError("Öffentlicher Schlüssel fehlt oder ist zu lang.")
    try:
        if text.startswith("-----BEGIN"):
            key = serialization.load_pem_public_key(text.encode())
        else:
            compact = "".join(text.split())
            raw = _b64decode(compact.replace("+", "-").replace("/", "_").rstrip("="))
            key = (Ed25519PublicKey.from_public_bytes(raw) if len(raw) == 32
                   else serialization.load_der_public_key(raw))
    except (ValueError, TypeError, binascii.Error) as exc:
        raise InputError("Kein gültiger Ed25519-Schlüssel.") from exc
    if not isinstance(key, Ed25519PublicKey):
        raise InputError("Kein gültiger Ed25519-Schlüssel.")
    raw = key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return _b64encode(raw)


def key_fingerprint(public_key: str) -> str:
    """Short SHA-256 fingerprint for the settings page."""
    import hashlib
    if not public_key:
        return ""
    digest = hashlib.sha256(_b64decode(public_key)).hexdigest()
    return ":".join(digest[i:i + 4] for i in range(0, 16, 4))


def _json_part(text: str) -> dict:
    try:
        value = json.loads(_b64decode(text))
    except (ValueError, UnicodeDecodeError) as exc:
        raise HaTokenError("bad encoding") from exc
    if not isinstance(value, dict):
        raise HaTokenError("not an object")
    return value


def _int(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise HaTokenError("time is not an integer")
    return value


class Claims(BaseModel):
    sub: str
    jti: str
    iat: int


def verify_token(token: str, settings: HaSettings, now: float | None = None) -> Claims:
    """Signature, audience and age of a token (not yet the nonce, not the link)."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if not usable(settings):
        raise HaTokenError("switched off")
    if not isinstance(token, str) or not token or len(token) > TOKEN_MAX or token.count(".") != 2:
        raise HaTokenError("malformed")
    head_b64, body_b64, sig_b64 = token.split(".")
    header = _json_part(head_b64)
    if header.get("alg") != "EdDSA" or set(header) - _HEADER_KEYS:
        raise HaTokenError("unsupported header")
    try:
        signature = _b64decode(sig_b64)
        key = Ed25519PublicKey.from_public_bytes(_b64decode(settings.public_key))
        key.verify(signature, f"{head_b64}.{body_b64}".encode("ascii"))
    except (InvalidSignature, ValueError, binascii.Error) as exc:
        raise HaTokenError("bad signature") from exc
    claims = _json_part(body_b64)
    sub, jti, aud = claims.get("sub"), claims.get("jti"), claims.get("aud")
    if not isinstance(aud, str) or aud != settings.audience:
        raise HaTokenError("wrong audience")
    if not isinstance(sub, str) or not 0 < len(sub) <= HA_ID_MAX or not sub.isprintable():
        raise HaTokenError("bad subject")
    if not isinstance(jti, str) or not _JTI_RE.fullmatch(jti):
        raise HaTokenError("bad nonce")
    iat = _int(claims.get("iat"))
    now = datetime.now(timezone.utc).timestamp() if now is None else now
    if iat > now + CLOCK_SKEW:
        raise HaTokenError("issued in the future")
    if now - iat > settings.max_age:
        raise HaTokenError("expired")
    if "exp" in claims:
        exp = _int(claims["exp"])
        if exp < now or exp > iat + settings.max_age:
            raise HaTokenError("bad expiry")
    return Claims(sub=sub, jti=jti, iat=iat)


# ------------------------------------------------------------------- nonces
def use_nonce(s: Session, claims: Claims) -> bool:
    """Remember the nonce; False if it was used before (the session is rolled
    back then). Use a session of its own and commit right away, so a second
    web worker sees the nonce; the primary key decides between two at once."""
    issued = datetime.fromtimestamp(claims.iat, timezone.utc)
    s.add(HaLoginNonce(nonce=claims.jti, used_at=utcnow(),
                       expires_at=issued + timedelta(seconds=MAX_AGE_LIMIT + CLOCK_SKEW)))
    try:
        s.flush()
    except IntegrityError:
        s.rollback()
        return False
    return True


def cleanup_nonces(s: Session, now: datetime | None = None) -> int:
    """Forget nonces of tokens that would be expired anyway."""
    return s.execute(delete(HaLoginNonce).where(HaLoginNonce.expires_at < (now or utcnow()))).rowcount or 0


# -------------------------------------------------------------------- links
def linked_user(s: Session, ha_user_id: str) -> AppUser | None:
    """The user linked to this Home Assistant user, if any and not disabled."""
    link = s.scalar(select(HaLink).where(HaLink.ha_user_id == ha_user_id))
    if link is None:
        return None
    user = s.get(AppUser, link.user_id)
    if user is None or user.disabled_at is not None:
        return None
    link.last_used_at = utcnow()
    return user


def links(s: Session) -> list[HaLink]:
    return list(s.scalars(select(HaLink).order_by(HaLink.id)))


def norm_ha_id(text: str) -> str:
    value = (text or "").strip()
    if not 0 < len(value) <= HA_ID_MAX or not value.isprintable():
        raise InputError("Home-Assistant-Benutzer-ID fehlt oder ist ungültig.")
    return value


def add_link(s: Session, ha_user_id: str, user_id: int, note: str = "") -> HaLink:
    """Link a Home Assistant user to an existing user (admins only – checked by the caller)."""
    from .users import all_users        # every user, also outside the admin's own row
    ha_user_id = norm_ha_id(ha_user_id)
    user = next((u for u in all_users(s) if u.id == user_id), None)
    if user is None:
        raise InputError("Benutzer nicht gefunden.")
    if s.scalar(select(HaLink.id).where(HaLink.ha_user_id == ha_user_id)) is not None:
        raise InputError("Diese Home-Assistant-Benutzer-ID ist schon verknüpft.")
    link = HaLink(ha_user_id=ha_user_id, user_id=user.id, note=" ".join((note or "").split())[:64],
                  created_at=utcnow())
    s.add(link)
    s.flush()
    return link


def remove_link(s: Session, link_id: int) -> bool:
    link = s.get(HaLink, link_id)
    if link is None:
        return False
    s.delete(link)
    return True
