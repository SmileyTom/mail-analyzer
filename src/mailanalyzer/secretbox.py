"""Encryption of secrets stored in the database (account and backup passwords).

AES-256-GCM with a key that never touches the database:

* ``MA_SECRET_KEY`` (32 bytes, base64 or hex) – e.g. from a Docker secret, or
* ``<data_dir>/secret.key`` – generated on first use (mode 0600).

This protects passwords in database dumps and copies of the database. It does
not protect against someone who can read the whole data volume (key and
database together) – that is stated in the docs.

Each value is bound to its purpose (associated data, e.g. ``account:gmx:imap``)
so an encrypted password cannot be copied to another account or field.
"""

from __future__ import annotations

import base64
import binascii
import os
import tempfile
import threading
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "v1:"
KEY_FILE = "secret.key"

_lock = threading.Lock()
# path -> (what the file looked like, key). The look is checked at every use: when the file is
# replaced (a full backup read in), every process works with the new key without a restart.
_cache: dict[str, tuple[tuple, bytes]] = {}


def _look(path: Path) -> tuple | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino)


class SecretError(Exception):
    pass


def _parse_key(text: str) -> bytes:
    text = text.strip()
    for decode in (base64.b64decode, bytes.fromhex):
        try:
            key = decode(text)
        except (binascii.Error, ValueError):
            continue
        if len(key) == 32:
            return key
    raise SecretError("MA_SECRET_KEY must be 32 bytes, base64 or hex encoded "
                      "(e.g. `openssl rand -base64 32`)")


def load_key(data_dir: str | os.PathLike) -> bytes:
    """The key: MA_SECRET_KEY, else <data_dir>/secret.key (created if missing).

    Several containers may start at the same time; the file is created with
    an atomic link so all of them end up with the same key."""
    env = os.environ.get("MA_SECRET_KEY")
    if env:
        return _parse_key(env)
    path = Path(data_dir) / KEY_FILE
    with _lock:
        look = _look(path)
        cached = _cache.get(str(path))
        if cached is not None and look is not None and cached[0] == look:
            return cached[1]
        if look is None:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".key-")
            except OSError as exc:   # e.g. read-only mount in the backup container
                raise SecretError(f"cannot create {path}: {exc}") from exc
            try:
                with os.fdopen(fd, "w") as fh:
                    fh.write(base64.b64encode(os.urandom(32)).decode() + "\n")
                os.chmod(tmp, 0o600)
                try:
                    os.link(tmp, path)      # fails if another process was faster
                except FileExistsError:
                    pass
                except OSError:             # file system without hard links
                    if not path.exists():
                        os.replace(tmp, path)
            finally:
                Path(tmp).unlink(missing_ok=True)
        try:
            key = _parse_key(path.read_text())
        except OSError as exc:
            raise SecretError(f"cannot read {path}: {exc}") from exc
        _cache[str(path)] = (_look(path), key)
        return key


def encrypt(key: bytes, plaintext: str, purpose: str) -> str:
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), purpose.encode())
    return PREFIX + base64.b64encode(nonce + ct).decode("ascii")


def decrypt(key: bytes, token: str, purpose: str) -> str:
    if not token or not token.startswith(PREFIX):
        raise SecretError("unknown secret format")
    try:
        raw = base64.b64decode(token[len(PREFIX):])
        return AESGCM(key).decrypt(raw[:12], raw[12:], purpose.encode()).decode("utf-8")
    except Exception as exc:  # wrong key, tampered value, wrong purpose
        raise SecretError("stored password cannot be decrypted – was the secret key "
                          "(secret.key / MA_SECRET_KEY) replaced?") from exc


def clear_cache() -> None:
    with _lock:
        _cache.clear()
