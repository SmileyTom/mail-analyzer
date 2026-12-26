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


MOUNTS = "/proc/self/mountinfo"
# file systems through which a container sees folders of the computer it runs on
_HOST_SHARES = ("fakeowner", "virtiofs", "fuse.grpcfuse", "fuse.osxfs", "osxfs")


def _mount_of(path: Path, table: str | None = None) -> tuple[str, str] | None:
    """(file system type, source) of the mount ``path`` lies on, from the kernel's list."""
    try:
        text = Path(MOUNTS).read_text() if table is None else table
        where = os.path.realpath(path)
    except OSError:
        return None
    best: tuple[int, str, str] | None = None
    for line in text.splitlines():
        left, sep, right = line.partition(" - ")
        fields, kind = left.split(), right.split()
        if not sep or len(fields) < 5 or len(kind) < 2:
            continue
        point = fields[4].replace("\\040", " ")
        if where == point or where.startswith(point.rstrip("/") + "/"):
            if best is None or len(point) > best[0]:
                best = (len(point), kind[0], kind[1])
    return (best[1], best[2]) if best else None


def free_space_known(path: Path, table: str | None = None) -> bool:
    """Whether the free space the system reports for ``path`` is that of the disk the files
    lie on. Not so for a folder of another volume of the computer that reaches a container
    through one share for all volumes: there the number is that of the computer's own disk."""
    found = _mount_of(path, table)
    if found is None:
        return True
    kind, source = found
    return not (kind in _HOST_SHARES and source.rstrip("/").endswith("/Volumes"))


class DirStore:
    def __init__(self, root: str | os.PathLike):
        self.root = Path(root)

    # ------------------------------------------------------------- state
    def state(self, expect_files: bool) -> str | None:
        """None when the store can be used, else why not: ``gone`` (files were stored, but
        this is not the directory they are in – the disk is not connected), ``unwritable``."""
        marker = self.root / MARKER
        try:
            try:
                os.stat(self.root)
            except FileNotFoundError:
                pass                    # not made yet: below
            except OSError:
                return "gone"           # the folder is there in name only (a disk that was taken away)
            if marker.is_file():
                return None if os.access(self.root, os.W_OK) else "unwritable"
            if expect_files:
                return "gone"
            self.root.mkdir(parents=True, exist_ok=True)
            marker.write_text("mail-analyzer: encrypted pieces of shared files. Do not edit or remove.\n")
            return None
        except OSError:
            return "gone" if expect_files else "unwritable"

    def free(self) -> int | None:
        """Bytes free where the pieces lie – None where the system cannot tell (see
        ``free_space_known``) or the folder cannot be asked."""
        if not free_space_known(self.root):
            return None
        try:
            return shutil.disk_usage(self.root).free
        except OSError:
            return None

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

    def has(self, store_id: str, index: int) -> bool:
        try:
            return (self._dir(store_id) / f"{index:06d}").is_file()
        except OSError:
            return False

    def remove(self, store_id: str) -> None:
        shutil.rmtree(self._dir(store_id), ignore_errors=True)

    def evict(self, store_id: str) -> None:
        """The pieces of a file leave the directory (they lie in the WebDAV store too); what
        else lies with them – the small pictures made of the file – stays."""
        try:
            for entry in self._dir(store_id).iterdir():
                if entry.name.isdigit():
                    entry.unlink(missing_ok=True)
        except OSError:
            pass

    # ------------------------------------------------- what lies with a file
    def put_extra(self, store_id: str, name: str, sealed: bytes) -> None:
        """Something small that belongs to a file and stays in the directory as long as the
        file exists (``name``: letters only, so it is never taken for a piece)."""
        if not name.isalpha():
            raise ValueError("invalid name")
        if not (self.root / MARKER).is_file():
            raise OSError("the store is not there")
        target = self._dir(store_id)
        target.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(sealed)
            os.replace(tmp, target / name)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def get_extra(self, store_id: str, name: str) -> bytes | None:
        if not name.isalpha():
            raise ValueError("invalid name")
        try:
            return (self._dir(store_id) / name).read_bytes()
        except OSError:
            return None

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
         start: int = 0, end: int | None = None, get=None) -> Iterator[bytes]:
    """The bytes ``start`` to ``end`` (inclusive) of a file, piece by piece. ``get(index)``
    fetches a sealed piece from somewhere else than the directory."""
    end = size - 1 if end is None else min(end, size - 1)
    if size == 0 or start > end:
        return
    for index in range(start // chunk_size, end // chunk_size + 1):
        plain = unseal(key, token, index, chunks, get(index) if get is not None else store.get(store_id, index))
        base = index * chunk_size
        if len(plain) != min(chunk_size, size - base):
            raise StoreError(f"piece {index} has the wrong length")
        yield plain[max(start - base, 0):end - base + 1]
