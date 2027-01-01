"""The users' OpenPGP keys and how they are protected on the server.

Every user has a **key ring**: 32 random bytes (the *ring key*) that encrypt
the private parts of the user's OpenPGP keys (AES-256-GCM, bound to owner and
fingerprint). The ring key itself is stored wrapped:

* **standard** – with the app key (``secret.key``), like the stored mailbox
  passwords. Nothing to remember, nothing to lose; whoever has the database
  *and* ``secret.key`` can decrypt.
* **strict** – only with the user's own secrets, never with the app key:

  - the password (scrypt), entered at sign-in,
  - each passkey that supports the WebAuthn PRF extension (the browser
    returns a secret only this passkey can produce for our salt),
  - an **emergency code** to print (scrypt), and
  - optionally an admin's **escrow key** (X25519), if the admin switched it
    on for this user – the user sees that.

  At sign-in the ring key is unwrapped and kept only in the session: sealed
  with a key derived from the session's cookie token (``AuthSession.key_box``).
  The database stores just the token's hash, so the server cannot open a
  ring at rest – only while the user's browser sends its cookie.

The public keys of all users' addresses go into ``key_directory`` (readable
by every user), so users of this app can write to each other encrypted.

Admin settings (``Setting "encryption"``) decide whether the feature is on,
the default protection, whether strict protection and escrow are offered,
post-quantum keys and the defaults for sending and reading.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import secrets as _secrets
from typing import Iterable, Literal

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import pgpcrypt, secretbox, tenancy
from .models import AuthSession, DecryptedText, KeyDirectory, Keyring, Setting, SubjectBox, UserKey, utcnow

SETTING_KEY = "encryption"
ESCROW_SETTING = "encryption_escrow_keys"     # {admin id: X25519 public key} – public data
RING_KEY_BYTES = 32
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1
EMERGENCY_GROUPS, EMERGENCY_GROUP_LEN = 6, 5
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"     # no 0/o, 1/l/i
MODES = ("standard", "strict")


class KeystoreError(Exception):
    """A message for the user (German, translated in the template)."""


class Locked(KeystoreError):
    """The ring is in strict mode and this session has not unlocked it."""


# ------------------------------------------------------------------ admin settings
class EncryptionPolicy(BaseModel):
    enabled: bool = False                 # the whole feature (keys, decrypting, sending)
    default_mode: Literal["standard", "strict"] = "standard"
    allow_strict: bool = True             # users may choose strict protection
    allow_escrow: bool = True             # admins may keep an emergency access per user
    auto_keys: bool = True                # a key for every own address, made automatically
    allow_pq: bool = True                 # users may make post-quantum keys
    auto_encrypt: bool = True             # encrypt when every recipient has a key
    allow_plain_per_mail: bool = True     # users may send one mail unencrypted although keys are known
    allow_plain_per_mailbox: bool = True  # users may switch automatic encryption off for an own address
    allow_secret_export: bool = True      # users may download their own private keys (protected)
    keyserver: bool = False               # look up missing keys at keys.openpgp.org
    autocrypt: bool = True                # send the own key along (Autocrypt header)
    protect_subject: bool = True          # RFC 9788: subject only inside the encrypted part
    keep_plaintext: bool = False          # store the decrypted text for search
    ai_may_read: bool = False             # AI assistant and MCP may see decrypted content
    allow_list_subjects: bool = True      # users may have protected subjects shown in the mail list


def env_switch() -> str:
    """``MA_ENCRYPTION=off`` always wins (e.g. to rule it out on an installation)."""
    return os.environ.get("MA_ENCRYPTION", "").strip().lower()


def load_policy(s: Session) -> EncryptionPolicy:
    with tenancy.system():
        row = s.get(Setting, SETTING_KEY)
    if row is not None and isinstance(row.value, dict):
        try:
            policy = EncryptionPolicy.model_validate(row.value)
        except ValueError:
            policy = EncryptionPolicy()
    else:
        policy = EncryptionPolicy()
    if env_switch() == "off":
        policy = policy.model_copy(update={"enabled": False})
    return policy


def save_policy(s: Session, policy: EncryptionPolicy) -> None:
    with tenancy.system():
        row = s.get(Setting, SETTING_KEY) or Setting(key=SETTING_KEY)
        row.value, row.updated_at = policy.model_dump(), utcnow()
        s.add(row)
        if not policy.enabled or not policy.keep_plaintext:     # switched off: stored plain text goes
            s.execute(delete(DecryptedText).execution_options(all_users=True))
        if not policy.enabled or not policy.allow_list_subjects:    # not offered any more: the sealed subjects go
            s.execute(delete(SubjectBox).execution_options(all_users=True))
        s.flush()          # flushed here: as the system, not as a later user context


def enabled(s: Session) -> bool:
    return load_policy(s).enabled


# ------------------------------------------------------------------ the user's own choices
PREFS_KEY = "crypto"
MAX_PREF_ITEMS = 500


def user_prefs(s: Session, uid: int) -> dict:
    """``no_auto``: own addresses without automatic encryption; ``hide_app_only``: the
    notice "only readable in the app" was put away; ``confirmed``: address → fingerprint
    the user compared with the owner of the key (second channel); ``not_mine``: keys
    from mails of the own addresses the user put away (no further hint); ``list_subjects``:
    show protected subjects in the mail list (see "subjects for the mail list" below)."""
    from .settings import user_value
    with tenancy.as_user(uid):
        value = user_value(s, PREFS_KEY)
    no_auto = value.get("no_auto")
    exported = value.get("exported")
    confirmed = value.get("confirmed")
    not_mine = value.get("not_mine")
    return {"no_auto": sorted({norm_address(a) for a in no_auto if isinstance(a, str)})[:MAX_PREF_ITEMS]
            if isinstance(no_auto, list) else [],
            "hide_app_only": value.get("hide_app_only") is True,
            "list_subjects": value.get("list_subjects") is True,
            # fingerprint → when the private key was last exported (shown at the key)
            "exported": {str(k)[:64]: str(v)[:40] for k, v in list(exported.items())[:MAX_PREF_ITEMS]}
            if isinstance(exported, dict) else {},
            "confirmed": {norm_address(str(k))[:320]: str(v).lower()[:64]
                          for k, v in list(confirmed.items())[:MAX_PREF_ITEMS] if v}
            if isinstance(confirmed, dict) else {},
            # fingerprints of keys from mails of the own addresses the user put away (B1)
            "not_mine": [str(f).lower()[:64] for f in not_mine[-MAX_PREF_ITEMS:] if isinstance(f, str)]
            if isinstance(not_mine, list) else []}


def save_user_prefs(s: Session, uid: int, **changes) -> dict:
    from .settings import set_user_value
    prefs = {**user_prefs(s, uid), **changes}
    prefs["no_auto"] = sorted({norm_address(a) for a in prefs["no_auto"]})[:MAX_PREF_ITEMS]
    if len(prefs["confirmed"]) > MAX_PREF_ITEMS:
        prefs["confirmed"] = dict(list(prefs["confirmed"].items())[-MAX_PREF_ITEMS:])
    with tenancy.as_user(uid):
        set_user_value(s, PREFS_KEY, prefs)
        s.flush()
    return prefs


def auto_off(s: Session, uid: int | None, address: str, policy: EncryptionPolicy) -> bool:
    """Automatic encryption is switched off for this own address – only while the admin allows it."""
    if not uid or not policy.allow_plain_per_mailbox:
        return False
    return norm_address(address) in user_prefs(s, uid)["no_auto"]


# ------------------------------------------------------------------ small crypto helpers
def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _seal(key: bytes, data: bytes, aad: str) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, aad.encode())


def _open(key: bytes, box: bytes, aad: str) -> bytes:
    try:
        return AESGCM(key).decrypt(box[:12], box[12:], aad.encode())
    except Exception as exc:       # noqa: BLE001 – wrong key or tampered
        raise KeystoreError("Der Schlüsselbund lässt sich damit nicht öffnen.") from exc


def _scrypt(secret: str, salt: bytes) -> bytes:
    return hashlib.scrypt(secret.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                          maxmem=64 * 1024 * 1024, dklen=32)


def _hkdf(material: bytes, info: str, salt: bytes | None = None) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info.encode()).derive(material)


# ------------------------------------------------------------------ the ring
def _app_key(data_dir) -> bytes:
    return secretbox.load_key(data_dir)


def _std_purpose(uid: int) -> str:
    return f"keyring:{uid}"


def get_ring(s: Session, uid: int) -> Keyring | None:
    with tenancy.as_user(uid):
        return s.get(Keyring, uid)


def create_ring(s: Session, uid: int, data_dir) -> tuple[Keyring, bytes]:
    """A new ring in standard mode (strict needs the user's secrets first)."""
    ring_key = os.urandom(RING_KEY_BYTES)
    with tenancy.as_user(uid):
        ring = Keyring(owner_id=uid, mode="standard", wraps=[], prf_salt=_b64(os.urandom(32)),
                       std_box=secretbox.encrypt(_app_key(data_dir), _b64(ring_key), _std_purpose(uid)))
        s.add(ring)
        s.flush()
    return ring, ring_key


def _wraps(ring: Keyring) -> list[dict]:
    return [dict(w) for w in (ring.wraps or []) if isinstance(w, dict)]


def _set_wraps(ring: Keyring, wraps: list[dict]) -> None:
    ring.wraps = wraps
    ring.updated_at = utcnow()


def _wrap_aad(uid: int, kind: str, ident: str = "") -> str:
    return f"keyring-wrap:{uid}:{kind}:{ident}"


def has_wrap(ring: Keyring, kind: str, ident: str = "") -> bool:
    return any(w.get("kind") == kind and str(w.get("id", "")) == ident and not w.get("pending")
               for w in _wraps(ring))


def _put_wrap(ring: Keyring, wrap: dict) -> None:
    rest = [w for w in _wraps(ring) if not (w.get("kind") == wrap["kind"] and str(w.get("id", "")) == str(wrap.get("id", "")))]
    _set_wraps(ring, rest + [wrap])


def wrap_with_password(ring: Keyring, ring_key: bytes, password: str) -> None:
    salt = os.urandom(16)
    kek = _scrypt(password, salt)
    _put_wrap(ring, {"kind": "password", "id": "", "salt": _b64(salt),
                     "box": _b64(_seal(kek, ring_key, _wrap_aad(ring.owner_id, "password")))})


def unwrap_with_password(ring: Keyring, password: str) -> bytes | None:
    for w in _wraps(ring):
        if w.get("kind") == "password" and not w.get("pending"):
            kek = _scrypt(password, _unb64(w["salt"]))
            try:
                return _open(kek, _unb64(w["box"]), _wrap_aad(ring.owner_id, "password"))
            except KeystoreError:
                return None
    return None


def _prf_kek(ring: Keyring, prf_output: bytes) -> bytes:
    return _hkdf(prf_output, f"mail-analyzer keyring passkey {ring.owner_id}")


def wrap_with_passkey(ring: Keyring, ring_key: bytes, credential_id: str, prf_output: bytes) -> None:
    if len(prf_output) < 32:
        raise KeystoreError("Der Passkey liefert keinen Schlüssel (PRF).")
    _put_wrap(ring, {"kind": "passkey", "id": credential_id,
                     "box": _b64(_seal(_prf_kek(ring, prf_output), ring_key,
                                       _wrap_aad(ring.owner_id, "passkey", credential_id)))})


def unwrap_with_passkey(ring: Keyring, credential_id: str, prf_output: bytes) -> bytes | None:
    for w in _wraps(ring):
        if w.get("kind") == "passkey" and w.get("id") == credential_id:
            try:
                return _open(_prf_kek(ring, prf_output), _unb64(w["box"]),
                             _wrap_aad(ring.owner_id, "passkey", credential_id))
            except KeystoreError:
                return None
    return None


def drop_passkey(ring: Keyring, credential_id: str) -> None:
    _set_wraps(ring, [w for w in _wraps(ring) if not (w.get("kind") == "passkey" and w.get("id") == credential_id)])


def _norm_code(code: str) -> str:
    return "".join(ch for ch in (code or "").lower() if ch in _ALPHABET)


def new_emergency_code(ring: Keyring, ring_key: bytes) -> str:
    """A new emergency code (the old one stops working). Shown once."""
    raw = "".join(_secrets.choice(_ALPHABET) for _ in range(EMERGENCY_GROUPS * EMERGENCY_GROUP_LEN))
    salt = os.urandom(16)
    _put_wrap(ring, {"kind": "emergency", "id": "", "salt": _b64(salt),
                     "box": _b64(_seal(_scrypt(raw, salt), ring_key, _wrap_aad(ring.owner_id, "emergency")))})
    ring.recovery_at = utcnow()
    return "-".join(raw[i:i + EMERGENCY_GROUP_LEN] for i in range(0, len(raw), EMERGENCY_GROUP_LEN))


def unwrap_with_emergency(ring: Keyring, code: str) -> bytes | None:
    norm = _norm_code(code)
    if len(norm) != EMERGENCY_GROUPS * EMERGENCY_GROUP_LEN:
        return None
    for w in _wraps(ring):
        if w.get("kind") == "emergency":
            try:
                return _open(_scrypt(norm, _unb64(w["salt"])), _unb64(w["box"]), _wrap_aad(ring.owner_id, "emergency"))
            except KeystoreError:
                return None
    return None


# ------------------------------------------------------------------ escrow (admin emergency access)
def escrow_keys(s: Session) -> dict[str, str]:
    with tenancy.system():
        row = s.get(Setting, ESCROW_SETTING)
    return dict(row.value) if row is not None and isinstance(row.value, dict) else {}


def ensure_admin_escrow(s: Session, admin_ring: Keyring, admin_ring_key: bytes) -> str:
    """The admin's X25519 key pair for emergency access; the private part is
    encrypted with the admin's own ring key."""
    if admin_ring.escrow_pub and admin_ring.escrow_box:
        return admin_ring.escrow_pub
    priv = X25519PrivateKey.generate()
    raw_priv = priv.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                  serialization.NoEncryption())
    pub = _b64(priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))
    admin_ring.escrow_pub = pub
    admin_ring.escrow_box = _b64(_seal(admin_ring_key, raw_priv, f"escrow-private:{admin_ring.owner_id}"))
    with tenancy.system():
        row = s.get(Setting, ESCROW_SETTING) or Setting(key=ESCROW_SETTING, value={})
        row.value = {**(row.value or {}), str(admin_ring.owner_id): pub}
        row.updated_at = utcnow()
        s.add(row)
        s.flush()
    return pub


def request_escrow(ring: Keyring, admin_id: int) -> None:
    """Admin switched emergency access on: completed the next time the user's ring is open."""
    if not has_wrap(ring, "escrow", str(admin_id)):
        _put_wrap(ring, {"kind": "escrow", "id": str(admin_id), "pending": True})


def cancel_escrow(ring: Keyring) -> None:
    _set_wraps(ring, [w for w in _wraps(ring) if w.get("kind") != "escrow"])


def escrow_state(ring: Keyring | None) -> str:
    """off | pending | on"""
    for w in _wraps(ring) if ring else []:
        if w.get("kind") == "escrow":
            return "pending" if w.get("pending") else "on"
    return "off"


def _complete_escrow(s: Session, ring: Keyring, ring_key: bytes) -> None:
    keys = None
    for w in _wraps(ring):
        if w.get("kind") == "escrow" and w.get("pending"):
            keys = keys if keys is not None else escrow_keys(s)
            pub = keys.get(str(w.get("id")))
            if not pub:
                continue
            eph = X25519PrivateKey.generate()
            shared = eph.exchange(X25519PublicKey.from_public_bytes(_unb64(pub)))
            epk = eph.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            kek = _hkdf(shared, f"mail-analyzer escrow {ring.owner_id}", salt=epk)
            _put_wrap(ring, {"kind": "escrow", "id": str(w.get("id")), "epk": _b64(epk), "pub": pub,
                             "box": _b64(_seal(kek, ring_key, _wrap_aad(ring.owner_id, "escrow", str(w.get("id")))))})


def open_by_escrow(user_ring: Keyring, admin_ring: Keyring, admin_ring_key: bytes) -> bytes:
    """The admin opens a user's ring with the emergency access."""
    w = next((w for w in _wraps(user_ring) if w.get("kind") == "escrow" and not w.get("pending")
              and w.get("id") == str(admin_ring.owner_id)), None)
    if w is None or not admin_ring.escrow_box:
        raise KeystoreError("Für diesen Benutzer gibt es keinen Notfallzugang von dir.")
    raw_priv = _open(admin_ring_key, _unb64(admin_ring.escrow_box), f"escrow-private:{admin_ring.owner_id}")
    priv = X25519PrivateKey.from_private_bytes(raw_priv)
    epk = _unb64(w["epk"])
    shared = priv.exchange(X25519PublicKey.from_public_bytes(epk))
    kek = _hkdf(shared, f"mail-analyzer escrow {user_ring.owner_id}", salt=epk)
    return _open(kek, _unb64(w["box"]), _wrap_aad(user_ring.owner_id, "escrow", str(admin_ring.owner_id)))


# ------------------------------------------------------------------ modes
# ------------------------------------------------------------------ decrypted text for search
MAX_STORED_TEXT = 200_000


def store_decrypted(s: Session, uid: int, message_id: int, subject: str | None, text: str | None) -> None:
    """Keep the decrypted subject and text for the user's search (only called
    when the admin allows it and the ring is not under strict protection)."""
    with tenancy.as_user(uid):
        row = s.get(DecryptedText, (uid, message_id)) or DecryptedText(owner_id=uid, message_id=message_id)
        row.subject = (subject or "")[:1000] or None
        row.body_text = (text or "")[:MAX_STORED_TEXT] or None
        s.add(row)
        s.flush()


def forget_decrypted(s: Session, uid: int) -> None:
    with tenancy.as_user(uid):
        s.execute(delete(DecryptedText).where(DecryptedText.owner_id == uid))
        s.flush()


def decrypted_subjects(s: Session, uid: int | None, message_ids: list[int]) -> dict[int, str]:
    if not uid or not message_ids:
        return {}
    with tenancy.as_user(uid):
        rows = s.execute(select(DecryptedText.message_id, DecryptedText.subject).where(
            DecryptedText.owner_id == uid, DecryptedText.message_id.in_(message_ids))).all()
    return {mid: subj for mid, subj in rows if subj}


# ------------------------------------------------------------------ subjects for the mail list
# A user may have the protected subject (RFC 9788) of encrypted mail shown in the mail list.
# The subject is kept sealed with the ring key: nothing of it is readable at rest, under
# either protection, and the list opens the boxes of a page with the ring key of the request.
# "tried": noted before a mail is decrypted for the list and replaced by the result – a mail that
# takes the process down while it is decrypted is not tried again on the next view
SUBJECT_STATES = ("ok", "none", "notmine", "unsafe", "error", "large", "tried")
SUBJECT_RETRY = ("notmine", "error")          # may work with another key: forgotten when a key is added
MAX_SUBJECT = 1000


def _subject_aad(uid: int, message_id: int) -> str:
    return f"subject:{uid}:{message_id}"


def list_subjects_on(s: Session, uid: int | None, policy: EncryptionPolicy | None = None) -> bool:
    """The user switched it on and the admin allows it."""
    if not uid:
        return False
    policy = policy or load_policy(s)
    return bool(policy.enabled and policy.allow_list_subjects and user_prefs(s, uid)["list_subjects"])


def seal_subject(s: Session, uid: int, ring_key_: bytes, message_id: int, subject: str | None,
                 state: str = "ok") -> None:
    """Keep the subject of one mail, or the reason why there is none."""
    text = (subject or "").strip()[:MAX_SUBJECT]
    if state == "ok" and not text:
        state = "none"
    if state not in SUBJECT_STATES:
        raise KeystoreError("Unbekannter Zustand.")
    with tenancy.as_user(uid):
        row = s.get(SubjectBox, (uid, message_id)) or SubjectBox(owner_id=uid, message_id=message_id)
        row.box = _seal(ring_key_, text.encode(), _subject_aad(uid, message_id)) if state == "ok" else None
        row.state, row.created_at = state, utcnow()
        s.add(row)
        s.flush()


def sealed_subjects(s: Session, uid: int | None, ring_key_: bytes | None,
                    message_ids: list[int]) -> tuple[dict[int, str], set[int]]:
    """Subjects of these mails, and the mails that need no further try (a subject or a
    reason is known). A box this ring key does not open counts as missing."""
    if not uid or not ring_key_ or not message_ids:
        return {}, set()
    with tenancy.as_user(uid):
        rows = s.execute(select(SubjectBox.message_id, SubjectBox.box, SubjectBox.state).where(
            SubjectBox.owner_id == uid, SubjectBox.message_id.in_(message_ids))).all()
    subjects: dict[int, str] = {}
    known: set[int] = set()
    for mid, box, state in rows:
        if state != "ok":
            known.add(mid)
            continue
        try:
            subjects[mid] = _open(ring_key_, bytes(box or b""), _subject_aad(uid, mid)).decode("utf-8", "replace")
            known.add(mid)
        except (KeystoreError, ValueError):
            continue
    return subjects, known


def forget_subjects(s: Session, uid: int, states: tuple[str, ...] | None = None) -> None:
    """Remove the user's sealed subjects – all of them, or only the tries with these results."""
    with tenancy.as_user(uid):
        q = delete(SubjectBox).where(SubjectBox.owner_id == uid)
        if states:
            q = q.where(SubjectBox.state.in_(states))
        s.execute(q)
        s.flush()


def to_strict(s: Session, ring: Keyring, ring_key: bytes, password: str | None = None) -> None:
    """Switch to strict protection. Needs the password or a passkey wrap
    already present. The emergency code is made separately (and shown once);
    until it exists the page keeps asking for it."""
    if password:
        wrap_with_password(ring, ring_key, password)
    if not (has_wrap(ring, "password") or has_wrap_kind(ring, "passkey")):
        raise KeystoreError("Für den strengen Schutz braucht es dein Passwort oder einen Passkey mit "
                            "Schlüssel-Unterstützung (PRF).")
    ring.mode, ring.std_box = "strict", None
    s.execute(delete(DecryptedText).where(DecryptedText.owner_id == ring.owner_id))   # strict: nothing readable at rest
    ring.updated_at = utcnow()


def to_standard(ring: Keyring, ring_key: bytes, data_dir) -> None:
    ring.std_box = secretbox.encrypt(_app_key(data_dir), _b64(ring_key), _std_purpose(ring.owner_id))
    ring.mode = "standard"
    # the user's own wraps stay: switching back to strict needs no new emergency code then
    ring.updated_at = utcnow()


def has_wrap_kind(ring: Keyring, kind: str) -> bool:
    return any(w.get("kind") == kind and not w.get("pending") for w in _wraps(ring))


# ------------------------------------------------------------------ the ring key of a session
def _session_kek(token: str, uid: int) -> bytes:
    return _hkdf(token.encode(), f"mail-analyzer session keyring {uid}")


def seal_for_session(row: AuthSession, token: str, uid: int, ring_key: bytes) -> None:
    row.key_box = _b64(_seal(_session_kek(token, uid), ring_key, f"session-keyring:{uid}"))


def open_from_session(row: AuthSession | None, token: str | None, uid: int) -> bytes | None:
    if row is None or not token or not row.key_box:
        return None
    try:
        return _open(_session_kek(token, uid), _unb64(row.key_box), f"session-keyring:{uid}")
    except (KeystoreError, ValueError):
        return None


def carry_over(old_box: str | None, old_token: str | None, new_row: AuthSession, new_token: str, uid: int) -> None:
    """Login finished with a new session token: move the unlocked ring key along."""
    if not old_box or not old_token:
        return
    tmp = AuthSession(key_box=old_box)
    key = open_from_session(tmp, old_token, uid)
    if key is not None:
        seal_for_session(new_row, new_token, uid, key)


def ring_key(s: Session, uid: int, data_dir, session_row: AuthSession | None = None,
             token: str | None = None) -> bytes:
    """The user's ring key: from the app key (standard) or the session (strict)."""
    ring = get_ring(s, uid)
    if ring is None:
        raise KeystoreError("Noch kein Schlüsselbund.")
    if ring.mode == "standard":
        if not ring.std_box:
            raise KeystoreError("Schlüsselbund beschädigt.")
        try:
            return _unb64(secretbox.decrypt(_app_key(data_dir), ring.std_box, _std_purpose(uid)))
        except secretbox.SecretError as exc:
            raise KeystoreError("Der Schlüsselbund passt nicht zum App-Schlüssel (secret.key).") from exc
    key = open_from_session(session_row, token, uid)
    if key is None:
        raise Locked("Schlüsselbund gesperrt – bitte mit Passwort, Passkey oder Notfall-Code entsperren.")
    return key


def after_unlock(s: Session, uid: int, ring_key_: bytes) -> None:
    """Things that need the open ring: pending escrow, an admin's own escrow key."""
    ring = get_ring(s, uid)
    if ring is None:
        return
    with tenancy.as_user(uid):
        _complete_escrow(s, ring, ring_key_)
        s.flush()


# ------------------------------------------------------------------ keys
def _key_aad(uid: int, fingerprint: str) -> str:
    return f"user-key:{uid}:{fingerprint}"


def norm_address(address: str) -> str:
    return (address or "").strip().lower()


def user_addresses(config, uid: int) -> list[str]:
    """The sender addresses of a user's mailboxes (the identities)."""
    out: list[str] = []
    for acc in config.all_accounts:
        if acc.owner_id != uid:
            continue
        for ident in acc.identities:
            addr = norm_address(ident.address)
            if "@" in addr and addr not in out:
                out.append(addr)
    return out


TAKEN = "Die Adresse gehört in der App einem anderen Benutzer."
NOT_SIGNED_IN = ("Dieses Postfach hat sich noch nicht angemeldet. Sobald der erste Abruf geklappt hat, kannst du "
                 "den Schlüssel anlegen.")


def proven_addresses(s: Session, config, uid: int) -> list[str]:
    """The sender addresses of those mailboxes of the user that have signed in at their server
    at least once. Only for these a key goes into the directory all users encrypt to – typing
    somebody else's address into the form of a mailbox is not enough (review 8, C8-06)."""
    from .models import Account
    out: list[str] = []
    with tenancy.as_user(uid):
        synced = set(s.scalars(select(Account.id).where(Account.owner_id == uid, Account.last_sync_at.is_not(None))))
    for acc in config.all_accounts:
        if acc.owner_id != uid or acc.id not in synced:
            continue
        for ident in acc.identities:
            addr = norm_address(ident.address)
            if "@" in addr and addr not in out:
                out.append(addr)
    return out


def held_by_another(s: Session, uid: int, address: str) -> bool:
    """Has another user of this installation a key for the address in the directory?"""
    with tenancy.system():
        return s.scalar(select(KeyDirectory.id).where(KeyDirectory.address == norm_address(address),
                                                      KeyDirectory.owner_id != uid)
                        .limit(1).execution_options(all_users=True)) is not None


def active_keys(s: Session, uid: int, address: str | None = None, kind: str = "pgp") -> list[UserKey]:
    with tenancy.as_user(uid):
        q = select(UserKey).where(UserKey.owner_id == uid, UserKey.revoked_at.is_(None), UserKey.kind == kind)
        if address:
            q = q.where(UserKey.address == norm_address(address))
        return list(s.scalars(q.order_by(UserKey.created_at.desc())))


def all_keys(s: Session, uid: int, kind: str | None = "pgp") -> list[UserKey]:
    with tenancy.as_user(uid):
        q = select(UserKey).where(UserKey.owner_id == uid)
        if kind:
            q = q.where(UserKey.kind == kind)
        return list(s.scalars(q.order_by(UserKey.address, UserKey.created_at.desc())))


def _publish(s: Session, key: UserKey) -> None:
    with tenancy.system():
        row = s.scalar(select(KeyDirectory).where(KeyDirectory.address == key.address,
                                                  KeyDirectory.fingerprint == key.fingerprint)
                       .execution_options(all_users=True))
        if row is None:
            row = KeyDirectory(address=key.address, fingerprint=key.fingerprint, owner_id=key.owner_id)
            s.add(row)
        row.public_data, row.updated_at = key.public_data, utcnow()
        row.extra = False  # imported after all: now a key of the app itself
        s.flush()          # the directory is written by the system only (row-level security)


def _unpublish(s: Session, key: UserKey) -> None:
    with tenancy.system():
        s.execute(delete(KeyDirectory).where(KeyDirectory.address == key.address,
                                             KeyDirectory.fingerprint == key.fingerprint)
                  .execution_options(all_users=True))


def create_key(s: Session, uid: int, ring_key_: bytes, address: str, kind: str = "compat") -> UserKey:
    """``kind``: compat (default) | v4 | pq – see pgpcrypt.py."""
    address = norm_address(address)
    if "@" not in address or len(address) > 320:
        raise KeystoreError("Ungültige Adresse.")
    if held_by_another(s, uid, address):
        raise KeystoreError(TAKEN)
    new = pgpcrypt.generate(address, kind=kind)
    with tenancy.as_user(uid):
        key = UserKey(owner_id=uid, address=address, fingerprint=new.fingerprint, algorithm=new.algorithm,
                      public_data=new.public, secret_box=_seal(ring_key_, new.secret, _key_aad(uid, new.fingerprint)),
                      source="generated")
        s.add(key)
        s.flush()
    _publish(s, key)
    return key


def _store_key(s: Session, uid: int, ring_key_: bytes, **fields) -> UserKey:
    with tenancy.as_user(uid):
        if s.scalar(select(UserKey.id).where(UserKey.owner_id == uid, UserKey.fingerprint == fields["fingerprint"])):
            raise KeystoreError("Diesen Schlüssel gibt es hier schon.")
        secret = fields.pop("secret")
        key = UserKey(owner_id=uid, secret_box=_seal(ring_key_, secret, _key_aad(uid, fields["fingerprint"])),
                      source="imported", **fields)
        s.add(key)
        s.flush()
    forget_subjects(s, uid, SUBJECT_RETRY)      # a mail no key opened may open with this one
    return key


def import_pgp_key(s: Session, uid: int, ring_key_: bytes, data: bytes, password: str | None,
                   own_addresses: Iterable[str]) -> list[UserKey]:
    """An existing OpenPGP key of the user (e.g. from Thunderbird or GnuPG): one row
    per own address among its user ids; published for the other app users."""
    imp = pgpcrypt.read_secret_key(data, password)
    if imp.revoked:
        raise KeystoreError("Dieser Schlüssel ist zurückgezogen.")
    own = {norm_address(a) for a in own_addresses}
    found = []
    for uid_text in imp.user_ids:
        m = re.search(r"<([^<>\s]+@[^<>\s]+)>", uid_text) or re.fullmatch(r"\s*([^<>\s]+@[^<>\s]+)\s*", uid_text)
        addr = norm_address(m.group(1)) if m else ""
        if addr in own and addr not in found:
            found.append(addr)
    if not found:
        raise KeystoreError("Der Schlüssel gehört zu keiner deiner Absenderadressen.")
    if len(found) > 1:
        raise KeystoreError("Der Schlüssel gilt für mehrere deiner Adressen – bitte je Adresse einen eigenen "
                            "Schlüssel importieren.")
    if held_by_another(s, uid, found[0]):
        raise KeystoreError(TAKEN)
    key = _store_key(s, uid, ring_key_, address=found[0], fingerprint=imp.fingerprint, algorithm="imported",
                     public_data=imp.public, secret=imp.secret, kind="pgp")
    _publish(s, key)
    return [key]


def import_smime(s: Session, uid: int, ring_key_: bytes, data: bytes, password: str | None,
                 own_addresses: Iterable[str]) -> UserKey:
    """A S/MIME certificate with its private key (.p12) for one of the user's addresses."""
    from . import smimecrypt
    ident = smimecrypt.load_p12(data, password)
    own = {norm_address(a) for a in own_addresses}
    hit = next((a for a in ident.addresses if a in own), None)
    if hit is None:
        raise KeystoreError("Das Zertifikat gehört zu keiner deiner Absenderadressen.")
    return _store_key(s, uid, ring_key_, address=hit, fingerprint=ident.fingerprint, algorithm=ident.algorithm,
                      public_data=ident.public, secret=ident.secret, kind="smime", expires_at=ident.not_after)


def ensure_keys(s: Session, uid: int, ring_key_: bytes, addresses: Iterable[str]) -> list[UserKey]:
    """A key for every address that has none yet (simple mode: nothing to do by hand)."""
    made = []
    for addr in addresses:
        if not active_keys(s, uid, addr) and not held_by_another(s, uid, addr):
            made.append(create_key(s, uid, ring_key_, addr))
    return made


def make_compatible(s: Session, uid: int, ring_key_: bytes) -> list[UserKey]:
    """The user's generated v4 keys from before Review 7 announce SEIPDv2, which
    Thunderbird cannot read: their self-signatures are issued again with SEIPDv1
    only (B3), here and in the key directory. Needs the open ring; keys made as
    "v4 mit SEIPDv2" on purpose (algorithm cv25519-v2) and imported keys stay."""
    from . import pgpcompat
    changed = []
    with tenancy.as_user(uid):
        rows = list(s.scalars(select(UserKey).where(UserKey.owner_id == uid, UserKey.kind == "pgp",
                                                    UserKey.source == "generated",
                                                    UserKey.algorithm == "cv25519",
                                                    UserKey.revoked_at.is_(None))))
    for key in rows:
        if not pgpcompat.announces_seipd2(key.public_data):
            continue
        try:
            secret = pgpcompat.compatible(secret_of(s, uid, ring_key_, key))
            public = pgpcrypt.public_part(secret)
        except (KeystoreError, pgpcrypt.PgpError, ValueError) as exc:
            import logging
            logging.getLogger(__name__).warning("key %s of user %s not made compatible: %s",
                                                key.fingerprint, uid, exc)
            continue
        with tenancy.as_user(uid):
            key.public_data = public
            key.secret_box = _seal(ring_key_, secret, _key_aad(uid, key.fingerprint))
            s.flush()
        _publish(s, key)
        changed.append(key)
    return changed


def secret_of(s: Session, uid: int, ring_key_: bytes, key: UserKey) -> bytes:
    if key.owner_id != uid:
        raise KeystoreError("Fremder Schlüssel.")
    return _open(ring_key_, key.secret_box, _key_aad(uid, key.fingerprint))


def revoke_key(s: Session, uid: int, key_id: int) -> UserKey:
    with tenancy.as_user(uid):
        key = s.get(UserKey, key_id)
        if key is None or key.owner_id != uid:
            raise KeystoreError("Schlüssel nicht gefunden.")
        key.revoked_at = key.revoked_at or utcnow()
        s.flush()
    if key.kind == "pgp":
        _unpublish(s, key)
    return key


def directory_lookup(s: Session, addresses: Iterable[str]) -> dict[str, list[KeyDirectory]]:
    """Public keys of app users for the given addresses (any user may read them)."""
    wanted = {norm_address(a) for a in addresses if a}
    out: dict[str, list[KeyDirectory]] = {a: [] for a in wanted}
    if not wanted:
        return out
    with tenancy.system():
        for row in s.scalars(select(KeyDirectory).where(KeyDirectory.address.in_(wanted))
                             .order_by(KeyDirectory.updated_at.desc()).execution_options(all_users=True)):
            out[row.address].append(row)
    return out


# ------------------------------------------------------------------ further own keys (B1)
MAX_EXTRA = 3                 # per address


def extra_keys(s: Session, uid: int) -> list[KeyDirectory]:
    """The user's keys from other mail programs ("also mine", public part only)."""
    with tenancy.system():
        return list(s.scalars(select(KeyDirectory).where(KeyDirectory.owner_id == uid,
                                                         KeyDirectory.extra.is_(True))
                              .order_by(KeyDirectory.address, KeyDirectory.updated_at)
                              .execution_options(all_users=True)))


def own_extras(s: Session, uid: int, address: str) -> list[bytes]:
    """Public keys of the user's other programs for ``address`` – the sent copy of an
    encrypted mail stays readable there too."""
    address = norm_address(address)
    return [r.public_data for r in extra_keys(s, uid) if r.address == address]


def add_extra_key(s: Session, uid: int, address: str, data: bytes) -> KeyDirectory:
    """The owner says: this key (seen in a mail from my address) is mine too – mail to
    the address is then also encrypted to it. Only next to an app key of the address."""
    address = norm_address(address)
    if not active_keys(s, uid, address):
        raise KeystoreError("Für diese Adresse gibt es noch keinen Schlüssel in der App.")
    try:
        cert = pgpcrypt.info(data)
        public = pgpcrypt.public_part(data) if cert.has_secret else data
        pgpcrypt.encrypt(b"x", [public], armor=False)
    except pgpcrypt.PgpError as exc:
        raise KeystoreError("Mit diesem Schlüssel lässt sich nicht verschlüsseln.") from exc
    if cert.revoked:
        raise KeystoreError("Dieser Schlüssel ist zurückgezogen.")
    addrs = set()
    for uid_text in cert.user_ids:
        m = re.search(r"<([^<>\s]+@[^<>\s]+)>", uid_text) or re.fullmatch(r"\s*([^<>\s]+@[^<>\s]+)\s*", uid_text)
        if m:
            addrs.add(norm_address(m.group(1)))
    if address not in addrs:
        raise KeystoreError("Der Schlüssel gilt nicht für diese Adresse.")
    with tenancy.system():
        rows = list(s.scalars(select(KeyDirectory).where(KeyDirectory.address == address)
                              .execution_options(all_users=True)))
        if any(r.fingerprint == cert.fingerprint for r in rows):
            raise KeystoreError("Dieser Schlüssel ist schon eingetragen.")
        if any(r.owner_id != uid for r in rows):
            raise KeystoreError(TAKEN)
        if sum(1 for r in rows if r.extra) >= MAX_EXTRA:
            raise KeystoreError("Höchstens drei weitere Schlüssel je Adresse.")
        row = KeyDirectory(address=address, fingerprint=cert.fingerprint, owner_id=uid,
                           public_data=public, extra=True, updated_at=utcnow())
        s.add(row)
        s.flush()
    return row


def remove_extra_key(s: Session, uid: int, row_id: int) -> None:
    with tenancy.system():
        n = s.execute(delete(KeyDirectory).where(KeyDirectory.id == row_id, KeyDirectory.owner_id == uid,
                                                 KeyDirectory.extra.is_(True))
                      .execution_options(all_users=True)).rowcount
    if not n:
        raise KeystoreError("Diesen Schlüssel gibt es nicht.")


def fingerprint_groups(fingerprint: str) -> str:
    """For people comparing a fingerprint by eye: groups of four."""
    fp = (fingerprint or "").upper()
    return " ".join(fp[i:i + 4] for i in range(0, len(fp), 4))


def forget_user(s: Session, uid: int) -> None:
    """Remove a deleted user's keys (system context)."""
    with tenancy.system():
        s.execute(delete(KeyDirectory).where(KeyDirectory.owner_id == uid).execution_options(all_users=True))
        s.execute(delete(UserKey).where(UserKey.owner_id == uid).execution_options(all_users=True))
        s.execute(delete(Keyring).where(Keyring.owner_id == uid).execution_options(all_users=True))
        s.execute(delete(DecryptedText).where(DecryptedText.owner_id == uid).execution_options(all_users=True))
        s.execute(delete(SubjectBox).where(SubjectBox.owner_id == uid).execution_options(all_users=True))
        row = s.get(Setting, ESCROW_SETTING)
        if row is not None and isinstance(row.value, dict) and str(uid) in row.value:
            row.value = {k: v for k, v in row.value.items() if k != str(uid)}
        s.flush()


def describe(ring: Keyring | None) -> dict:
    """What the settings page shows about a ring (no secrets)."""
    if ring is None:
        return {"exists": False}
    kinds = [w.get("kind") for w in _wraps(ring) if not w.get("pending")]
    return {"exists": True, "mode": ring.mode, "password": "password" in kinds,
            "passkeys": [w.get("id") for w in _wraps(ring) if w.get("kind") == "passkey"],
            "emergency": "emergency" in kinds, "emergency_at": ring.recovery_at,
            "escrow": escrow_state(ring)}

