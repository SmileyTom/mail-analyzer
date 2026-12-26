"""Asking an online database of known malware about a file – by its checksum only.

Nothing of the file leaves the installation but its SHA-256. A file the database does not
know is not "clean": it is simply unknown, and the app says nothing about it. Only an admin
switches this on, with a key of their own.
"""

from __future__ import annotations

import http.client
import json
import re
import ssl

HOST = "www.virustotal.com"
_SHA = re.compile(r"[0-9a-f]{64}")


class ScanError(Exception):
    """``kind``: key (the key is refused), quota (too many questions), down (anything else)."""

    def __init__(self, kind: str, text: str = ""):
        super().__init__(text or kind)
        self.kind = kind


def lookup(key: str, sha256: str, timeout: float = 15) -> dict:
    """{"known": False} for a file the database has never seen, else {"known": True,
    "bad": programs that call it malware, "total": programs that looked at it}."""
    if not _SHA.fullmatch(sha256 or ""):
        raise ValueError("not a SHA-256")
    try:
        conn = http.client.HTTPSConnection(HOST, timeout=timeout, context=ssl.create_default_context())
        try:
            conn.request("GET", f"/api/v3/files/{sha256}", headers={"x-apikey": key, "Accept": "application/json",
                                                                 "User-Agent": "mail-analyzer"})
            res = conn.getresponse()
            body = res.read(2_000_000)
        finally:
            conn.close()
    except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
        raise ScanError("down", f"{type(exc).__name__}: {exc}"[:200]) from exc
    if res.status == 404:
        return {"known": False}
    if res.status in (401, 403):
        raise ScanError("key")
    if res.status == 429:
        raise ScanError("quota")
    if res.status != 200:
        raise ScanError("down", f"HTTP {res.status}")
    try:
        stats = json.loads(body)["data"]["attributes"]["last_analysis_stats"]
        bad = int(stats.get("malicious") or 0)
        total = sum(int(v or 0) for k, v in stats.items() if k in ("malicious", "suspicious", "harmless", "undetected"))
    except (ValueError, KeyError, TypeError) as exc:
        raise ScanError("down", "unexpected answer") from exc
    return {"known": True, "bad": bad, "total": total}
