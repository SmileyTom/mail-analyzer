"""A WebDAV store for the files users hand each other.

With such a store switched on, the directory (dropstore.py) is only where files
arrive and where the newest ones stay; everything is copied to the store, and
what was not fetched for longest leaves the directory when room is needed.

In the store a file is a few objects: its sealed pieces, eight to an object
(64 MiB), named ``<random id>-<number>``. Large objects, because stores answer
each request slowly and often limit the number of files; a single piece is still
read with a byte range. The store sees no names and nothing readable.

Deleting: many stores keep what was deleted in a trash folder that counts
against the space. So an object is first overwritten with nothing, then
deleted, then deleted from the trash folder (if the admin named one).
"""

from __future__ import annotations

import base64
import http.client
import re
import ssl
from urllib.parse import quote, unquote, urlsplit

from .dropstore import CHUNK, NONCE, TAG

PIECES = 8                              # sealed pieces in one object
TIMEOUT = 120
NAME = re.compile(r"([0-9a-f]{32})-(\d{5})")
_HREF = re.compile(r"<[^<>]*href>([^<]*)", re.I)


class RemoteError(Exception):
    """The store did not do what was asked (not reachable, refused, an odd answer)."""


class LoginRefused(RemoteError):
    """The store does not accept user name and password. Asking again with the same ones
    helps nobody – and many refused logins in a row can get an account locked."""


def object_name(store_id: str, number: int) -> str:
    return f"{store_id}-{number:05d}"


def objects(chunks: int) -> int:
    return (chunks + PIECES - 1) // PIECES


def sealed_len(size: int, chunk_size: int, index: int) -> int:
    return min(chunk_size, size - index * chunk_size) + NONCE + TAG


def where(size: int, chunk_size: int, index: int) -> tuple[int, int, int]:
    """(number of the object, offset in it, length) of a sealed piece."""
    return index // PIECES, (index % PIECES) * (chunk_size + NONCE + TAG), sealed_len(size, chunk_size, index)


class WebDav:
    def __init__(self, url: str, user: str, password: str, folder: str, trash: str = "", timeout: float = TIMEOUT):
        u = urlsplit(url)
        if u.scheme not in ("https", "http") or not u.hostname:
            raise RemoteError("no usable address")
        self.secure, self.host, self.port = u.scheme == "https", u.hostname, u.port
        self.base = u.path.rstrip("/")
        self.folder, self.trash, self.timeout = folder.strip("/"), trash.strip("/"), timeout
        self.auth = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()

    # ---------------------------------------------------------------- wire
    def _path(self, *parts: str) -> str:
        segs = [s for p in parts for s in p.split("/") if s]
        return self.base + "/" + "/".join(quote(s, safe="") for s in segs)

    def _request(self, method: str, path: str, body=None, headers: dict | None = None,
                 limit: int | None = None, length: int | None = None) -> tuple[int, dict, bytes]:
        """``body``: bytes, or parts that come one by one (then with their ``length`` in all)."""
        head = {"Authorization": self.auth, "User-Agent": "mail-analyzer", **(headers or {})}
        if body is not None:
            head["Content-Length"] = str(len(body) if length is None else length)
        try:
            if self.secure:
                conn = http.client.HTTPSConnection(self.host, self.port, timeout=self.timeout,
                                                   context=ssl.create_default_context())
            else:
                conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
            try:
                conn.request(method, path, body=body, headers=head)
                res = conn.getresponse()
                data = res.read() if limit is None else res.read(limit + 1)
                return res.status, {k.lower(): v for k, v in res.getheaders()}, data
            finally:
                conn.close()
        except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
            raise RemoteError(f"{method}: {exc.__class__.__name__}: {exc}"[:200]) from exc

    def _fail(self, what: str, status: int) -> RemoteError:
        if status in (401, 403):
            return LoginRefused("Der WebDAV-Speicher lehnt die Anmeldung ab.")
        if status == 507:
            return RemoteError("Der WebDAV-Speicher ist voll.")
        return RemoteError(f"{what}: HTTP {status}")

    # ------------------------------------------------------------- objects
    def ensure(self) -> None:
        """The folder exists (made level by level; "already there" is fine)."""
        made = ""
        for seg in self.folder.split("/"):
            made = f"{made}/{seg}" if made else seg
            status, _, _ = self._request("MKCOL", self._path(made) + "/")
            if status not in (200, 201, 204, 301, 405):
                raise self._fail("MKCOL", status)

    def put(self, name: str, data, length: int | None = None) -> None:
        """``data``: bytes, or the parts of the object one by one with their ``length`` in all –
        so a large object never lies in memory as a whole."""
        status, _, _ = self._request("PUT", self._path(self.folder, name), data,
                                     {"Content-Type": "application/octet-stream"}, length=length)
        if status not in (200, 201, 204):
            raise self._fail("PUT", status)

    def get(self, name: str, start: int | None = None, length: int | None = None) -> bytes:
        headers = {} if start is None else {"Range": f"bytes={start}-{start + length - 1}"}
        status, _, data = self._request("GET", self._path(self.folder, name), headers=headers)
        if status == 206 or (status == 200 and start is None):
            return data
        if status == 200:                       # a store without byte ranges sent everything
            return data[start:start + length]
        raise self._fail("GET", status)

    def delete(self, name: str) -> None:
        self._request("PUT", self._path(self.folder, name), b"", {"Content-Type": "application/octet-stream"})
        status, _, _ = self._request("DELETE", self._path(self.folder, name))
        if status not in (200, 202, 204, 404):
            raise self._fail("DELETE", status)
        if self.trash:
            self._request("DELETE", self._path(self.trash, name))

    def names(self, folder: str | None = None) -> list[str]:
        """What lies in the folder (names only)."""
        status, _, data = self._request("PROPFIND", self._path(folder if folder is not None else self.folder) + "/",
                                        headers={"Depth": "1"})
        if status == 404:
            return []
        if status != 207:
            raise self._fail("PROPFIND", status)
        out = []
        for href in _HREF.findall(data.decode("utf-8", "replace")):
            path = urlsplit(href.strip()).path
            if not path or path.endswith("/"):
                continue                        # a closing tag; the folder itself, and folders in it
            out.append(unquote(path.rsplit("/", 1)[-1]))
        return out

    def check(self) -> dict:
        """Tries everything Shuttle needs with a small object and says what it found:
        ``ranges`` (byte ranges work), ``trash`` (a folder the deleted object turned up in)."""
        import os
        self.ensure()
        name = object_name(os.urandom(16).hex(), 0)
        data = os.urandom(4096)
        self.put(name, data)
        try:
            if self.get(name) != data:
                raise RemoteError("Der WebDAV-Speicher gab etwas anderes zurück, als gespeichert wurde.")
            status, _, part = self._request("GET", self._path(self.folder, name), headers={"Range": "bytes=100-199"})
            ranges = status == 206 and part == data[100:200]
            if name not in self.names():
                raise RemoteError("Der WebDAV-Speicher listet nicht auf, was in seinem Ordner liegt.")
        finally:
            self._request("PUT", self._path(self.folder, name), b"")
            self._request("DELETE", self._path(self.folder, name))
        found = ""
        for guess in ([self.trash] if self.trash else []) + ["Papierkorb", "Trash", ".Trash", "Recycle Bin", "Deleted"]:
            try:
                if guess and name in self.names(guess):
                    found = guess
                    self._request("DELETE", self._path(guess, name))
                    break
            except RemoteError:
                continue
        return {"ranges": ranges, "trash": found}


def from_config(d) -> WebDav | None:
    """The store the settings name – also while it is switched off for new files, as long as
    address and password are there: what lies in it must stay readable."""
    if not (d.webdav_url and d.webdav_user and d.webdav_folder and d.webdav_password()):
        return None
    return WebDav(d.webdav_url, d.webdav_user, d.webdav_password(), d.webdav_folder, d.webdav_trash)
