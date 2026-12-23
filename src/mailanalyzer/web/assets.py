"""The app's own stylesheets, scripts and icons under /static.

Their address carries a checksum of the content (``static_url``), so a browser may keep
them: a changed file has a new address and is fetched at once, also when the version of
the app stays the same. Any other address is answered like the rest of the app, not stored."""
from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs

from fastapi.staticfiles import StaticFiles

STATIC = Path(__file__).resolve().parent / "static"
KEEP = "private, max-age=31536000, immutable"


@lru_cache(maxsize=256)
def _checksum(name: str, mtime_ns: int, size: int) -> str:
    return hashlib.sha256((STATIC / name).read_bytes()).hexdigest()[:12]


def checksum(name: str) -> str:
    """Read again only when the file changed (development)."""
    st = (STATIC / name).stat()
    return _checksum(name, st.st_mtime_ns, st.st_size)


def static_url(name: str) -> str:
    return f"/static/{name}?v={checksum(name)}"


class Assets(StaticFiles):
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)      # raises 404 for anything that is no file here
        asked = parse_qs(scope.get("query_string", b"").decode("latin-1")).get("v")
        # only the address of this very content: an old page asking during an update must
        # not store the new file under the old address, or the other way round
        if asked and response.status_code in (200, 304) and asked == [checksum(path)]:
            response.headers["Cache-Control"] = KEEP
        return response
