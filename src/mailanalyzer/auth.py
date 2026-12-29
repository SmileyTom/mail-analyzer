"""App login: protection levels, password, TOTP, passkeys, recovery codes, sessions.

One user per installation. The protection level is chosen in the app
(Settings → Security) and stored in ``setting["auth"]``. Each level is a list
of *paths*; a path is an ordered list of factors. A login is complete when the
factors done so far equal one of the paths.

Until a level was saved in the app the old behaviour applies: HTTP Basic auth
with ``MA_AUTH_PASSWORD`` (mode "basic"), or no protection when it is unset.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import quote

from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import tenancy
from .models import AppUser, AuthCredential, AuthSession, Setting, utcnow

SETTING_KEY = "auth"
USER_HANDLE_KEY = "auth_user_handle"
COOKIE = "ma_session"
FACTORS = ("password", "totp", "passkey")
HA_FACTOR = "ha"          # login through Home Assistant (halogin.py); never set up per user

LEVELS: dict[str, list[list[str]]] = {
    "none": [],
    "password": [["password"]],
    "password_totp": [["password", "totp"]],
    # second factor: either one – passkey offered first, one-time code as alternative
    "password_passkey_or_totp": [["password", "passkey"], ["password", "totp"]],
    "password_totp_passkey": [["password", "totp", "passkey"]],
    "password_passkey_totp": [["password", "passkey", "totp"]],
    "password_passkey": [["password", "passkey"]],
    "passkey": [["passkey"]],
}
LEVEL_LABELS = {
    "none": "Kein Schutz",
    "password": "Nur Passwort",
    "password_totp": "Passwort + Einmalcode",
    "password_passkey_or_totp": "Passwort + Passkey oder Einmalcode",
    "password_totp_passkey": "Passwort + Einmalcode + Passkey",
    "password_passkey_totp": "Passwort + Passkey + Einmalcode",
    "password_passkey": "Passwort + Passkey",
    "passkey": "Nur Passkey",
}
REAUTH_CONTEXTS = ("send", "settings", "security", "actions")
PENDING_TTL = timedelta(minutes=10)   # unfinished login / re-auth flows
TOUCH_EVERY = timedelta(seconds=60)    # how often last_seen_at is written


class AuthSettings(BaseModel):
    level: Literal["none", "password", "password_totp", "password_passkey_or_totp", "password_totp_passkey",
                   "password_passkey_totp", "password_passkey", "passkey"] = "none"
    passkey_fallback: bool = True       # "passkey" level: password + TOTP as fallback
    idle_hours: float = Field(12, gt=0, le=24 * 90)
    max_days: float = Field(30, gt=0, le=365)
    # minutes since the last full authentication; 0 = no extra prompt
    reauth_send: int = Field(120, ge=0, le=60 * 24 * 90)
    reauth_settings: int = Field(0, ge=0, le=60 * 24 * 90)
    reauth_security: int = Field(15, ge=0, le=60 * 24 * 90)
    reauth_actions: int = Field(0, ge=0, le=60 * 24 * 90)

    def paths(self) -> list[list[str]]:
        out = [list(p) for p in LEVELS[self.level]]
        if self.level == "passkey" and self.passkey_fallback:
            out.append(["password", "totp"])
        return out

    def required_factors(self) -> set[str]:
        return {f for p in self.paths() for f in p}

    def reauth_minutes(self, context: str) -> int:
        return int(getattr(self, f"reauth_{context}", 0))


# ------------------------------------------------------------------ settings
def load_settings(s: Session) -> AuthSettings | None:
    row = s.get(Setting, SETTING_KEY)
    if row is None or not isinstance(row.value, dict):
        return None
    try:
        return AuthSettings.model_validate(row.value)
    except ValueError:
        # never fall back to "no protection" because of a broken value
        return AuthSettings(level="password")


def save_settings(s: Session, settings: AuthSettings) -> None:
    row = s.get(Setting, SETTING_KEY) or Setting(key=SETTING_KEY)
    row.value, row.updated_at = settings.model_dump(), utcnow()
    s.add(row)


def mode(s: Session) -> Literal["none", "basic", "session"]:
    settings = load_settings(s)
    if settings is not None:
        return "none" if settings.level == "none" else "session"
    return "basic" if os.environ.get("MA_AUTH_PASSWORD") else "none"


# ------------------------------------------------------------------ users
# With several users everyone logs in with user name, password and a second
# factor (decided 2026-12): these levels qualify.
MULTI_USER_LEVELS = ("password_totp", "password_passkey_or_totp", "password_totp_passkey",
                     "password_passkey_totp", "password_passkey")
USERNAME_RE = r"[a-z0-9][a-z0-9._-]{1,31}"


def multi_user(s: Session) -> bool:
    with tenancy.system():
        return (s.scalar(select(func.count(AppUser.id))) or 0) > 1


def find_user(s: Session, username: str) -> AppUser | None:
    name = (username or "").strip().lower()
    if not name:
        return None
    with tenancy.system():
        return s.scalar(select(AppUser).where(AppUser.username == name))


# levels whose paths are alternatives: one usable path is enough
EITHER_LEVELS = {"password_passkey_or_totp"}


def ha_paths(paths: list[list[str]]) -> list[list[str]]:
    """Paths with Home Assistant counted as one factor: it takes the place of
    the password where a second factor follows, otherwise it comes in front –
    one of the user's own factors is always still asked."""
    out: list[list[str]] = []
    for p in paths:
        alt = [HA_FACTOR] + (p[1:] if p[0] == "password" and len(p) > 1 else p)
        if alt not in out:
            out.append(alt)
    return out


def login_paths(s: Session, settings: AuthSettings) -> list[list[str]]:
    """Paths of a new login: the level's own paths plus, when the login through
    Home Assistant is on, the same with "ha" (see ha_paths). Re-logins before
    sensitive actions use ``settings.paths()`` only – always the own factors.
    Home Assistant alone (counted as the whole login) is decided in /login/ha."""
    from . import halogin
    own = settings.paths()
    if not own or halogin.active(s) is None:
        return own
    return own + [p for p in ha_paths(own) if p not in own]


def missing_factors(s: Session, settings: AuthSettings, have: set[str] | None = None) -> list[str]:
    """Factors a level needs that are not set up yet. Normally every path must
    be usable (e.g. the fallback of "passkey only"); for "either" levels one."""
    have = configured_factors(s) if have is None else have
    per_path = [sorted({f for f in p if f not in have}) for p in settings.paths()]
    if settings.level in EITHER_LEVELS:
        if any(not m for m in per_path):
            return []
        return sorted({f for m in per_path for f in m if f != "password"} | (
            {"password"} if "password" not in have else set()))
    return sorted({f for m in per_path for f in m})


def _mine():
    """Login factors of the current user – explicitly, also without a user
    context (command line tools run as the first admin, never "anybody")."""
    return AuthCredential.owner_id == tenancy.owner_default()


def configured_factors(s: Session) -> set[str]:
    kinds = set(s.scalars(select(AuthCredential.kind).where(_mine(), AuthCredential.pending.is_(False))))
    return kinds & set(FACTORS)


# ------------------------------------------------------------------ password
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                        maxmem=64 * 1024 * 1024, dklen=32)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, dk = stored.split("$")
        if algo != "scrypt":
            return False
        calc = hashlib.scrypt(password.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p),
                              maxmem=64 * 1024 * 1024, dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calc, _unb64(dk))


PASSWORD_MIN = 12


def set_password(s: Session, password: str) -> None:
    if len(password) < PASSWORD_MIN:
        raise ValueError(f"Passwort muss mindestens {PASSWORD_MIN} Zeichen lang sein")
    row = s.scalar(select(AuthCredential).where(_mine(), AuthCredential.kind == "password"))
    if row is None:
        row = AuthCredential(kind="password", name="Passwort")
        s.add(row)
    row.data = {"hash": hash_password(password)}
    row.pending = False
    row.created_at = utcnow()


def has_password(s: Session) -> bool:
    return s.scalar(select(AuthCredential.id).where(_mine(), AuthCredential.kind == "password").limit(1)) is not None


def password_hash(s: Session) -> str | None:
    """The stored hash of the user's sign-in password (None without one) – to refuse it as the
    passphrase of an exported key; compare with ``verify_password`` outside the event loop."""
    row = s.scalar(select(AuthCredential).where(_mine(), AuthCredential.kind == "password"))
    return ((row.data or {}).get("hash") or None) if row is not None else None


def check_password(s: Session, password: str) -> bool:
    row = s.scalar(select(AuthCredential).where(_mine(), AuthCredential.kind == "password"))
    if row is None:
        hash_password(password)  # same cost, no timing hint
        return False
    ok = verify_password(password, (row.data or {}).get("hash", ""))
    if ok:
        row.last_used_at = utcnow()
    return ok


# ---------------------------------------------------------------------- TOTP
TOTP_STEP = 30
TOTP_DIGITS = 6


def new_totp_secret() -> str:
    return base64.b32encode(os.urandom(20)).decode().rstrip("=")


def totp_code(secret: str, counter: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10 ** TOTP_DIGITS).zfill(TOTP_DIGITS)


def totp_match(secret: str, code: str, now: float | None = None, last_counter: int = -1) -> int | None:
    """Counter of the matching time step (±1 step), or None. Codes at or
    before ``last_counter`` are rejected (no replay)."""
    code = "".join(ch for ch in str(code) if ch.isdigit())
    if len(code) != TOTP_DIGITS:
        return None
    current = int((time.time() if now is None else now) // TOTP_STEP)
    for counter in (current - 1, current, current + 1):
        if counter > last_counter and hmac.compare_digest(totp_code(secret, counter), code):
            return counter
    return None


def otpauth_uri(secret: str, label: str, issuer: str = "mail-analyzer") -> str:
    return (f"otpauth://totp/{quote(issuer)}:{quote(label)}?secret={secret}&issuer={quote(issuer)}"
            f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_STEP}")


def qr_svg(data: str) -> str:
    import segno
    return segno.make(data, error="m").svg_inline(scale=4, dark="#000", light="#fff")


def start_totp(s: Session, name: str) -> AuthCredential:
    """A pending TOTP entry; becomes active once a code was confirmed."""
    s.execute(delete(AuthCredential).where(_mine(), AuthCredential.kind == "totp", AuthCredential.pending.is_(True)))
    row = AuthCredential(kind="totp", name=(name.strip() or "Authenticator")[:64],
                         data={"secret": new_totp_secret(), "last_counter": -1}, pending=True)
    s.add(row)
    s.flush()
    return row


def confirm_totp(s: Session, cred_id: int, code: str, now: float | None = None) -> bool:
    row = s.get(AuthCredential, cred_id)
    if row is None or row.owner_id != tenancy.owner_default() or row.kind != "totp" or not row.pending:
        return False
    counter = totp_match(row.data["secret"], code, now)
    if counter is None:
        return False
    row.data = {**row.data, "last_counter": counter}
    row.pending = False
    row.created_at = utcnow()
    return True


def check_totp(s: Session, code: str, now: float | None = None) -> bool:
    for row in s.scalars(select(AuthCredential).where(_mine(), AuthCredential.kind == "totp",
                                                      AuthCredential.pending.is_(False))):
        counter = totp_match(row.data["secret"], code, now, int(row.data.get("last_counter", -1)))
        if counter is not None:
            row.data = {**row.data, "last_counter": counter}
            row.last_used_at = utcnow()
            return True
    return False


# ------------------------------------------------------------ recovery codes
RECOVERY_COUNT = 10
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def _norm_code(code: str) -> str:
    return "".join(ch for ch in code.lower() if ch.isalnum())


def new_recovery_codes(s: Session) -> list[str]:
    codes = ["".join(secrets.choice(_ALPHABET) for _ in range(10)) for _ in range(RECOVERY_COUNT)]
    codes = [c[:5] + "-" + c[5:] for c in codes]
    s.execute(delete(AuthCredential).where(_mine(), AuthCredential.kind == "recovery"))
    s.add(AuthCredential(kind="recovery", name="Wiederherstellungscodes",
                         data={"hashes": [hashlib.sha256(_norm_code(c).encode()).hexdigest() for c in codes]}))
    return codes


def recovery_left(s: Session) -> int:
    row = s.scalar(select(AuthCredential).where(_mine(), AuthCredential.kind == "recovery"))
    return len((row.data or {}).get("hashes", [])) if row else 0


def use_recovery_code(s: Session, code: str) -> bool:
    row = s.scalar(select(AuthCredential).where(_mine(), AuthCredential.kind == "recovery"))
    if row is None:
        return False
    digest = hashlib.sha256(_norm_code(code).encode()).hexdigest()
    hashes = list((row.data or {}).get("hashes", []))
    hit = next((h for h in hashes if hmac.compare_digest(h, digest)), None)
    if hit is None:
        return False
    hashes.remove(hit)
    row.data = {"hashes": hashes}
    row.last_used_at = utcnow()
    return True


# ------------------------------------------------------------------ passkeys
def user_handle(s: Session) -> bytes:
    from .settings import set_user_value, user_value
    value = user_value(s, USER_HANDLE_KEY)
    if not value.get("id"):
        value = {"id": _b64(os.urandom(32))}
        set_user_value(s, USER_HANDLE_KEY, value)
    return _unb64(value["id"])


def passkeys(s: Session) -> list[AuthCredential]:
    return list(s.scalars(select(AuthCredential).where(_mine(), AuthCredential.kind == "passkey",
                                                       AuthCredential.pending.is_(False))
                          .order_by(AuthCredential.id)))


def registration_options(s: Session, rp_id: str, user_name: str) -> tuple[str, bytes]:
    from webauthn import generate_registration_options, options_to_json
    from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
                                          ResidentKeyRequirement, UserVerificationRequirement)
    opts = generate_registration_options(
        rp_id=rp_id, rp_name="mail-analyzer", user_id=user_handle(s), user_name=user_name,
        user_display_name=user_name,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.PREFERRED),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=_unb64(p.data["credential_id"]))
                             for p in passkeys(s) if p.data.get("rp_id") == rp_id])
    return options_to_json(opts), opts.challenge


def register_passkey(s: Session, credential: dict, challenge: bytes, rp_id: str, origin: str,
                     name: str) -> AuthCredential:
    from webauthn import verify_registration_response
    v = verify_registration_response(credential=credential, expected_challenge=challenge,
                                     expected_rp_id=rp_id, expected_origin=origin)
    transports = (credential.get("response") or {}).get("transports") or []
    row = AuthCredential(kind="passkey", name=(name.strip() or "Passkey")[:64], data={
        "credential_id": _b64(v.credential_id), "public_key": _b64(v.credential_public_key),
        "sign_count": v.sign_count, "rp_id": rp_id,
        "transports": [t for t in transports if isinstance(t, str)][:8],
        "backed_up": bool(getattr(v, "credential_backed_up", False))})
    s.add(row)
    s.flush()
    return row


def authentication_options(s: Session, rp_id: str, require_uv: bool) -> tuple[str, bytes]:
    from webauthn import generate_authentication_options, options_to_json
    from webauthn.helpers.structs import PublicKeyCredentialDescriptor, UserVerificationRequirement
    opts = generate_authentication_options(
        rp_id=rp_id,
        allow_credentials=[PublicKeyCredentialDescriptor(id=_unb64(p.data["credential_id"]))
                           for p in passkeys(s) if p.data.get("rp_id") == rp_id],
        user_verification=(UserVerificationRequirement.REQUIRED if require_uv
                           else UserVerificationRequirement.PREFERRED))
    return options_to_json(opts), opts.challenge


def verify_passkey(s: Session, credential: dict, challenge: bytes, rp_id: str, origin: str,
                   require_uv: bool) -> AuthCredential | None:
    from webauthn import verify_authentication_response
    raw_id = str(credential.get("rawId") or credential.get("id") or "")
    row = next((p for p in passkeys(s)
                if p.data.get("credential_id") == raw_id.rstrip("=") and p.data.get("rp_id") == rp_id), None)
    if row is None:
        return None
    try:
        v = verify_authentication_response(
            credential=credential, expected_challenge=challenge, expected_rp_id=rp_id,
            expected_origin=origin, credential_public_key=_unb64(row.data["public_key"]),
            credential_current_sign_count=int(row.data.get("sign_count", 0)),
            require_user_verification=require_uv)
    except Exception:
        return None
    row.data = {**row.data, "sign_count": v.new_sign_count}
    row.last_used_at = utcnow()
    return row


# ------------------------------------------------------------------ sessions
def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:  # SQLite drops the zone
        return dt.replace(tzinfo=timezone.utc)
    return dt


def new_session(s: Session, ip: str, user_agent: str) -> tuple[str, AuthSession]:
    token = secrets.token_urlsafe(32)
    now = utcnow()
    row = AuthSession(id=_hash_token(token), created_at=now, last_seen_at=now, ip=ip[:64],
                      user_agent=(user_agent or "")[:255], flow={"done": [], "purpose": "login"})
    s.add(row)
    return token, row


def get_session(s: Session, token: str | None) -> AuthSession | None:
    if not token or len(token) > 200:
        return None
    row = s.get(AuthSession, _hash_token(token))
    if row is None or row.revoked_at is not None:
        return None
    return row


def is_active(row: AuthSession | None, settings: AuthSettings, now: datetime | None = None) -> bool:
    if row is None or row.auth_at is None or row.revoked_at is not None:
        return False
    now = now or utcnow()
    if now - _aware(row.last_seen_at) > timedelta(hours=settings.idle_hours):
        return False
    return now - _aware(row.created_at) <= timedelta(days=settings.max_days)


def is_fresh(row: AuthSession | None, settings: AuthSettings, context: str,
             now: datetime | None = None) -> bool:
    minutes = settings.reauth_minutes(context)
    if minutes <= 0:
        return True
    if row is None or row.auth_at is None:
        return False
    if row.via == HA_FACTOR:
        return False        # logged in through Home Assistant: sensitive actions need the own factors
    return (now or utcnow()) - _aware(row.auth_at) <= timedelta(minutes=minutes)


def touch(row: AuthSession, now: datetime | None = None) -> bool:
    now = now or utcnow()
    if now - _aware(row.last_seen_at) >= TOUCH_EVERY:
        row.last_seen_at = now
        return True
    return False


def flow_of(row: AuthSession, now: datetime | None = None) -> dict:
    """The running login/re-auth flow; restarts when it is too old."""
    now = now or utcnow()
    # deep copy: mutating the stored JSON in place would hide the change from SQLAlchemy
    flow = {k: (list(v) if isinstance(v, list) else v) for k, v in (row.flow or {}).items()}
    started = flow.get("started")
    if not started or now - datetime.fromisoformat(started) > PENDING_TTL:
        flow = {"done": [], "purpose": "reauth" if row.auth_at else "login", "started": now.isoformat()}
    flow.setdefault("done", [])
    return flow


def next_factors(paths: list[list[str]], done: list[str]) -> list[str]:
    """Factors that may come next, in the order of the paths (first = preferred)."""
    out: list[str] = []
    for p in paths:
        if p[:len(done)] == done and len(p) > len(done) and p[len(done)] not in out:
            out.append(p[len(done)])
    return out


def is_complete(paths: list[list[str]], done: list[str]) -> bool:
    return any(p == done for p in paths)


def finish(s: Session, row: AuthSession, owner_id: int = tenancy.ADMIN_ID, done: list[str] | None = None) -> str | None:
    """Mark the flow complete. Login: issue a new token (no session fixation)
    and return it; re-auth: refresh auth_at on the same session."""
    now = utcnow()
    if row.auth_at is None:
        token = secrets.token_urlsafe(32)
        via = HA_FACTOR if HA_FACTOR in (done or []) else None
        new = AuthSession(id=_hash_token(token), created_at=now, last_seen_at=now, auth_at=now,
                          ip=row.ip, user_agent=row.user_agent, flow=None, owner_id=owner_id, via=via)
        s.add(new)
        s.delete(row)
        return token
    # a re-login always uses the own factors: from now on the session counts as fresh
    row.auth_at, row.last_seen_at, row.flow, row.via = now, now, None, None
    return None


def login_directly(s: Session, ip: str, user_agent: str, owner_id: int | None = None,
                   via: str | None = None) -> str:
    """A fully authenticated session (used when protection is switched on from
    inside the app, so the user is not locked out by their own change)."""
    token = secrets.token_urlsafe(32)
    now = utcnow()
    s.add(AuthSession(id=_hash_token(token), created_at=now, last_seen_at=now, auth_at=now,
                      ip=ip[:64], user_agent=(user_agent or "")[:255],
                      owner_id=owner_id or tenancy.owner_default(), via=via))
    return token


def cleanup(s: Session, settings: AuthSettings | None) -> None:
    now = utcnow()
    s.execute(delete(AuthSession).where(AuthSession.auth_at.is_(None),
                                        AuthSession.created_at < now - timedelta(days=1)))
    if settings is not None:
        s.execute(delete(AuthSession).where(
            AuthSession.created_at < now - timedelta(days=settings.max_days + 1)))


def active_sessions(s: Session, settings: AuthSettings) -> list[AuthSession]:
    rows = s.scalars(select(AuthSession).where(AuthSession.auth_at.is_not(None),
                                               AuthSession.revoked_at.is_(None))
                     .order_by(AuthSession.last_seen_at.desc()))
    return [r for r in rows if is_active(r, settings)]


def revoke_all(s: Session, except_id: str | None = None) -> int:
    """End every session (in user context: the user's) but one. The web push of the
    browsers switched on in them ends too (notify.forget_sessions); a user who keeps one
    sign-in keeps only the browsers switched on in it (notify.forget_other_devices)."""
    ended = []
    for row in s.scalars(select(AuthSession).where(AuthSession.revoked_at.is_(None))):
        if row.id != except_id:
            row.revoked_at = utcnow()
            ended.append(row.id)
    from . import notify
    if ended:
        notify.forget_sessions(s, ended)
    if except_id and tenancy.user_id() is not None:
        # the user keeps one sign-in and ends the rest: browsers kept after a sign-out go too
        notify.forget_other_devices(s, tenancy.user_id(), except_id)
    return len(ended)
