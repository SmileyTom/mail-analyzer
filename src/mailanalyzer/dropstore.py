"""Where the files users hand each other lie: encrypted pieces in a directory.

A file is cut into pieces of ``CHUNK`` bytes (the last one shorter). Every piece
is sealed with the file's own key (AES-256-GCM) and a fresh nonce; the name of
the file, the number of the piece and how many pieces there are go in as
associated data, so a piece cannot be moved to another place or file, and a
file cannot be cut short without the reader noticing. The store knows no file
names: pieces lie under a random id, ``<root>/<id[:2]>/<id>/<number>``.

The directory is usually a mount of its own (an external disk). It carries a
marker file. Once files were stored, a directory without the marker is "the
disk is not there" – never an empty store to start over in.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Iterator

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

CHUNK = 8 * 1024 * 1024
NONCE = 12
TAG = 16
MARKER = ".drop-store"
_ID = re.compile(r"[0-9a-f]{32}")


class StoreError(Exception):
    """A piece is missing, damaged or was tampered with."""


def new_key() -> bytes:
    return AESGCM.generate_key(256)


def new_id() -> str:
    return os.urandom(16).hex()


def _aad(token: str, index: int, total: int) -> bytes:
    return f"drop:{token}:{index}:{total}".encode()


def seal(key: bytes, token: str, index: int, total: int, plain: bytes) -> bytes:
    nonce = os.urandom(NONCE)
    return nonce + AESGCM(key).encrypt(nonce, plain, _aad(token, index, total))


def unseal(key: bytes, token: str, index: int, total: int, sealed: bytes) -> bytes:
    if len(sealed) < NONCE + TAG:
        raise StoreError("piece too short")
    try:
        return AESGCM(key).decrypt(sealed[:NONCE], sealed[NONCE:], _aad(token, index, total))
    except InvalidTag as exc:
        raise StoreError("piece does not belong here or was changed") from exc


class DirStore:
    def __init__(self, root: str | os.PathLike):
        self.root = Path(root)

    # ------------------------------------------------------------- state
    def state(self, expect_files: bool) -> str | None:
        """None when the store can be used, else why not: ``gone`` (files were stored, but
        this is not the directory they are in – the disk is not connected), ``unwritable``."""
        marker = self.root / MARKER
        try:
            if marker.is_file():
                return None if os.access(self.root, os.W_OK) else "unwritable"
            if expect_files:
                return "gone"
            self.root.mkdir(parents=True, exist_ok=True)
            marker.write_text("mail-analyzer: encrypted pieces of shared files. Do not edit or remove.\n")
            return None
        except OSError:
            return "gone" if expect_files else "unwritable"

    def free(self) -> int:
        return shutil.disk_usage(self.root).free

    # ------------------------------------------------------------ pieces
    def _dir(self, store_id: str) -> Path:
        if not _ID.fullmatch(store_id):
            raise ValueError("invalid store id")
        return self.root / store_id[:2] / store_id

    def put(self, store_id: str, index: int, sealed: bytes) -> None:
        if not (self.root / MARKER).is_file():
            # the disk went away while a file was on its way: never write onto what is left
            # in its place (the bare mount point lies on another disk)
            raise OSError("the store is not there")
        target = self._dir(store_id)
        target.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(sealed)
            os.replace(tmp, target / f"{index:06d}")
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def get(self, store_id: str, index: int) -> bytes:
        try:
            return (self._dir(store_id) / f"{index:06d}").read_bytes()
        except OSError as exc:
            raise StoreError(f"piece {index} cannot be read") from exc

    def remove(self, store_id: str) -> None:
        shutil.rmtree(self._dir(store_id), ignore_errors=True)

    def ids(self, older_than: float = 0) -> Iterator[str]:
        """The ids something lies under – those untouched for ``older_than`` seconds."""
        limit = time.time() - older_than
        try:
            groups = [g for g in self.root.iterdir() if g.is_dir() and len(g.name) == 2]
        except OSError:
            return
        for group in groups:
            try:
                entries = list(group.iterdir())
            except OSError:
                continue
            for entry in entries:
                try:
                    if _ID.fullmatch(entry.name) and entry.is_dir() and entry.stat().st_mtime <= limit:
                        yield entry.name
                except OSError:
                    continue


def read(store: DirStore, key: bytes, token: str, store_id: str, size: int, chunk_size: int, chunks: int,
         start: int = 0, end: int | None = None) -> Iterator[bytes]:
    """The bytes ``start`` to ``end`` (inclusive) of a file, piece by piece."""
    end = size - 1 if end is None else min(end, size - 1)
    if size == 0 or start > end:
        return
    for index in range(start // chunk_size, end // chunk_size + 1):
        plain = unseal(key, token, index, chunks, store.get(store_id, index))
        base = index * chunk_size
        if len(plain) != min(chunk_size, size - base):
            raise StoreError(f"piece {index} has the wrong length")
        yield plain[max(start - base, 0):end - base + 1]
