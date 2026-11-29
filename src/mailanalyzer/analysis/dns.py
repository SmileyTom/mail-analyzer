"""DNS lookups with a shared cache and a per-message log.

Every record an analysis relied on is logged with a timestamp, so the
result stays explainable after keys or policies change (DKIM key
rotation, SPF/DMARC edits).
"""

from __future__ import annotations

import ipaddress
import threading
import time
from datetime import datetime, timezone

import dns.exception
import dns.resolver
import dns.reversename

_NEGATIVE = ("NXDOMAIN", "NOANSWER")


class DnsClient:
    def __init__(self, timeout: float = 5.0, cache_ttl: int = 3600, nameservers: list[str] | None = None):
        self.resolver = dns.resolver.Resolver()
        if nameservers:
            self.resolver.nameservers = nameservers
        self.resolver.timeout = timeout
        self.resolver.lifetime = timeout
        self.cache_ttl = cache_ttl
        self._cache: dict[tuple[str, str], tuple[float, list[str], str | None]] = {}
        self._lock = threading.Lock()

    def query(self, name: str, rtype: str) -> tuple[list[str], str | None]:
        """Return (records, error). error is None, NXDOMAIN, NOANSWER, TIMEOUT or a message."""
        key = (name.lower().rstrip("."), rtype)
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > time.monotonic():
                return list(hit[1]), hit[2]
        records: list[str] = []
        error: str | None = None
        try:
            answer = self.resolver.resolve(name, rtype)
            for r in answer:
                if rtype == "TXT":
                    records.append(b"".join(r.strings).decode("utf-8", errors="replace"))
                else:
                    records.append(r.to_text().rstrip("."))
        except dns.resolver.NXDOMAIN:
            error = "NXDOMAIN"
        except dns.resolver.NoAnswer:
            error = "NOANSWER"
        except dns.exception.Timeout:
            error = "TIMEOUT"
        except (dns.resolver.NoNameservers, dns.exception.DNSException) as exc:
            error = f"ERROR: {type(exc).__name__}"
        ttl = self.cache_ttl if (error is None or error in _NEGATIVE) else 300
        with self._lock:  # failures are cached briefly so broken zones don't stall workers
            self._cache[key] = (time.monotonic() + ttl, records, error)
        return records, error


class RecordingDns:
    """Per-message wrapper that logs every lookup."""

    def __init__(self, client: DnsClient):
        self.client = client
        self.log: list[dict] = []

    def query(self, name: str, rtype: str) -> tuple[list[str], str | None]:
        records, error = self.client.query(name, rtype)
        self.log.append({
            "name": name.rstrip("."), "type": rtype, "records": records, "error": error,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        })
        return records, error

    def txt(self, name: str) -> tuple[list[str], str | None]:
        return self.query(name, "TXT")

    def dkim_dnsfunc(self, name: bytes, timeout: int = 5) -> bytes | None:
        """dnsfunc signature expected by dkimpy."""
        records, _ = self.txt(name.decode("ascii", errors="replace"))
        return records[0].encode() if records else None

    def ptr(self, ip: str) -> list[str]:
        try:
            rev = dns.reversename.from_address(ip).to_text()
        except (ValueError, dns.exception.DNSException):
            return []
        records, _ = self.query(rev, "PTR")
        return records

    def fcrdns(self, ip: str) -> tuple[str | None, bool]:
        """Forward-confirmed reverse DNS: (ptr name, confirmed)."""
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return None, False
        names = self.ptr(ip)
        if not names:
            return None, False
        rtype = "AAAA" if addr.version == 6 else "A"
        for name in names:
            forward, _ = self.query(name, rtype)
            if any(_same_ip(f, ip) for f in forward):
                return name, True
        return names[0], False


def _same_ip(a: str, b: str) -> bool:
    try:
        return ipaddress.ip_address(a) == ipaddress.ip_address(b)
    except ValueError:
        return False
