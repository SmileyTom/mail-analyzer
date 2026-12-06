"""Analysis module interface.

A module gets an ``AnalysisContext`` (raw bytes, parsed headers, DNS
client, results of earlier modules) and returns a ``ModuleResult``.
Modules run in the order of ``REGISTRY``; later modules may use earlier
results (e.g. DMARC uses DKIM and SPF).

To add a module: subclass ``Module``, implement ``run`` and register it
in ``mailanalyzer.analysis.REGISTRY``.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .dns import RecordingDns


@dataclass
class ModuleResult:
    # pass | fail | none | neutral | softfail | temperror | permerror | info | error
    status: str
    summary: str = ""
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class AnalysisContext:
    raw: bytes
    headers: list[tuple[str, str]]          # original order, top = newest
    dns: RecordingDns
    now: datetime
    message_date: datetime | None = None    # Date: – written by the sender
    arrived_at: datetime | None = None      # delivery (IMAP INTERNALDATE) or first seen – never from Date:
    trust_boundary: list[str] = field(default_factory=list)
    results: dict[str, ModuleResult] = field(default_factory=dict)
    truncated: bool = False                 # only the headers are stored (Message.truncated)
    previous: dict[str, ModuleResult] = field(default_factory=dict)   # earlier run of a module run again
    peer_keys: list[bytes] = field(default_factory=list)   # OpenPGP keys of the sender from WKD (peer_key)
    smime_roots: str | None = None                         # extra S/MIME root certificates (PEM file)

    def values(self, name: str) -> list[str]:
        name = name.lower()
        return [v for n, v in self.headers if n.lower() == name]

    def first(self, name: str) -> str | None:
        vals = self.values(name)
        return vals[0] if vals else None

    def is_trusted_host(self, host: str | None) -> bool:
        if not host:
            return False
        host = host.lower().rstrip(".")
        return any(fnmatch.fnmatchcase(host, p.lower()) for p in self.trust_boundary)

    def is_trusted_authserv(self, authserv_id: str | None) -> bool:
        """authserv-id of an Authentication-Results header: providers often write
        their bare domain (``web.de``, ``kundenserver.de``, RFC 8601 §2.5), which
        ``*.web.de`` does not match – here the pattern ``*.x`` also stands for ``x``.
        Only for the authserv-id, never for hosts of the route: whether the header
        was added inside the trust boundary is checked by position (trusted_headers)."""
        if self.is_trusted_host(authserv_id):
            return True
        aid = (authserv_id or "").lower().rstrip(".")
        return bool(aid) and any(p.lower().startswith("*.") and p.lower()[2:] == aid
                                 for p in self.trust_boundary)


class Module:
    name: str = ""
    version: int = 1
    title: str = ""

    def run(self, ctx: AnalysisContext) -> ModuleResult:  # pragma: no cover - interface
        raise NotImplementedError
