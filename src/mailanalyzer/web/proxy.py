"""Which reverse proxy may tell the app the client's address.

``X-Forwarded-For`` and ``X-Forwarded-Proto`` are plain request headers –
anybody can send them. They only count when the connection comes from a
trusted proxy. Default: loopback and private networks. Behind Docker the
reverse proxy on the host shows up with the address of the Docker network's
gateway (a private address), so the usual setup needs no configuration.
``MA_TRUSTED_PROXIES`` (comma-separated addresses/networks, ``*`` = anybody,
empty = nobody) narrows or widens it.
"""

from __future__ import annotations

import ipaddress
import os
from functools import lru_cache

ENV = "MA_TRUSTED_PROXIES"
OLD_ENV = "MA_FORWARDED_ALLOW_IPS"
DEFAULT = "127.0.0.0/8, ::1/128, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, fc00::/7, fe80::/10"


class Trusted:
    def __init__(self, spec: str) -> None:
        spec = spec.strip()
        self.everybody = spec == "*"
        self.nets = []
        for item in filter(None, (i.strip() for i in spec.split(","))):
            if item == "*":
                self.everybody = True
                continue
            try:
                self.nets.append(ipaddress.ip_network(item, strict=False))
            except ValueError:
                raise ValueError(f"{ENV}: '{item}' ist keine IP-Adresse oder kein Netz") from None

    def __contains__(self, host: str | None) -> bool:
        if self.everybody:
            return True
        try:
            ip = ipaddress.ip_address((host or "").split("%")[0])
        except ValueError:
            return False
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        return any(ip in n for n in self.nets)


def from_env() -> Trusted:
    spec = os.environ.get(ENV)
    if spec is None:
        spec = os.environ.get(OLD_ENV, DEFAULT)
    return Trusted(spec)


def _strip_port(entry: str) -> str:
    entry = entry.strip()
    if entry.startswith("["):
        return entry[1:].split("]", 1)[0]
    if entry.count(":") == 1:
        return entry.split(":", 1)[0]
    return entry


def client_from(xff: str, trusted: Trusted) -> str | None:
    """Right to left: the first address that is not a trusted proxy. Each proxy
    appends the address it saw, so entries left of it may be forged."""
    entries = [_strip_port(e) for e in xff.split(",") if e.strip()]
    for entry in reversed(entries):
        if entry not in trusted:
            return entry
    return entries[0] if entries else None


class ProxyHeaders:
    """ASGI middleware: client address and scheme from a trusted proxy's headers."""

    def __init__(self, app, trusted: Trusted | None = None) -> None:
        self.app = app
        self.trusted = trusted

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            trusted = self.trusted or _default()
            peer = (scope.get("client") or (None, 0))[0]
            if peer in trusted:
                xff = b", ".join(v for k, v in scope["headers"] if k == b"x-forwarded-for").decode("latin1")
                proto = next((v for k, v in scope["headers"] if k == b"x-forwarded-proto"), b"")
                proto = proto.decode("latin1").strip().lower()
                if proto in ("http", "https"):
                    scope["scheme"] = proto if scope["type"] == "http" else proto.replace("http", "ws")
                host = client_from(xff, trusted) if xff else None
                if host:
                    scope["client"] = (host, 0)
            elif peer:
                _untrusted(scope, peer)
            if scope["type"] == "http" and scope.get("scheme") == "http":
                _plain_http(scope)
        return await self.app(scope, receive, send)


def _untrusted(scope, peer: str) -> None:
    """A notice for the admin (health.py) when a proxy forwards but is not trusted."""
    xff = next((v for k, v in scope["headers"] if k == b"x-forwarded-for"), b"")
    if xff:
        from .. import health
        health.saw_untrusted_proxy(peer, xff.decode("latin1").split(",")[0].strip())


def _plain_http(scope) -> None:
    """A notice for the admin (health.py) when requests from outside come without HTTPS."""
    from ..loginwatch import ip_kind
    if ip_kind((scope.get("client") or ("", 0))[0]) == "external":
        from .. import health
        health.saw_plain_http_from_outside()


@lru_cache(maxsize=1)
def _default() -> Trusted:
    return from_env()


def via_proxy(scope) -> bool:
    """The request names a forwarded client (whether or not it was believed)."""
    return any(k in (b"x-forwarded-for", b"forwarded", b"x-real-ip") for k, _ in scope["headers"])
