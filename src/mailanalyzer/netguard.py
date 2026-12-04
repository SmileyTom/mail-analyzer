"""Connections to addresses that users type in (AI providers, mail servers).

The server sits inside a home or Docker network. Without a limit a user could
make it talk to the database, the router or other internal services and learn
from the error messages what runs there. Users without admin rights therefore
only reach public internet addresses (and mail servers only on mail ports).
Admins are trusted with the network anyway; ``MA_ALLOW_PRIVATE_HOSTS=1`` lifts
the limit for everybody (e.g. a family whose mail server runs at home).
"""

from __future__ import annotations

import http.client
import ipaddress
import os
import socket
import urllib.request
from contextvars import ContextVar
from urllib.parse import urlsplit

ALLOW_ENV = "MA_ALLOW_PRIVATE_HOSTS"
MAIL_PORTS = frozenset({25, 143, 465, 587, 993})


class PrivateTarget(ValueError):
    """The address is not allowed (internal address, unusual port, unknown name)."""


def private_allowed() -> bool:
    return os.environ.get(ALLOW_ENV, "").strip().lower() in ("1", "true", "yes", "on")


def public_ip(host: str, port: int) -> str:
    """The first address of ``host`` – only if every address it has is public."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise PrivateTarget(f"Name nicht auflösbar: {host}") from exc
    addrs = [i[4][0] for i in infos]
    if not addrs:
        raise PrivateTarget(f"keine Adresse für {host}")
    for a in addrs:
        if not ipaddress.ip_address(a.split("%")[0]).is_global:
            raise PrivateTarget(f"{host} zeigt auf eine interne Adresse – nicht erlaubt")
    return addrs[0]


def check_url(url: str) -> str:
    """The public IP the URL's host has (PrivateTarget if not public)."""
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise PrivateTarget("Adresse muss mit http:// oder https:// beginnen")
    try:
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError as exc:
        raise PrivateTarget("ungültiger Port") from exc
    return public_ip(u.hostname, port)


def check_mail_server(host: str, port: int) -> None:
    if port not in MAIL_PORTS:
        raise PrivateTarget(f"Port {port} ist für Mailserver nicht erlaubt (nur {', '.join(map(str, sorted(MAIL_PORTS)))})")
    public_ip(host, port)


def mail_address(host: str, port: int, public_only: bool) -> str:
    """Where to connect for a mail server: for users without admin rights the
    checked public IP itself – checked right before every connection (the name
    could point elsewhere by now) and used directly, so a second DNS answer
    cannot lead somewhere else. Otherwise the name."""
    if not public_only or private_allowed():
        return host
    check_mail_server(host, port)
    return public_ip(host, port)


# ------------------------------------------------------------ pinned HTTP
# AI requests of users without admin rights: the address checked by guard()
# is used for the connection (TLS still checks the certificate for the name).
_PIN: ContextVar[dict[str, str]] = ContextVar("netguard_pin", default={})


def pin(host: str, ip: str) -> None:
    """Connections to ``host`` in this context go to ``ip``."""
    _PIN.set({**_PIN.get(), host.lower(): ip})


def _pinned_connection(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, **kw):
    host, port = address
    return socket.create_connection((_PIN.get().get(str(host).lower(), host), port), timeout,
                                    source_address, **kw)


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self._create_connection = _pinned_connection


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self._create_connection = _pinned_connection


class PinnedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_PinnedHTTP, req)


class PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_PinnedHTTPS, req, context=self._context)


def pinned_ip(host: str) -> str | None:
    return _PIN.get().get((host or "").lower())


def httpx_client(timeout: float, on_response=None):
    """An httpx client for SDKs (Anthropic): connects to the pinned address of a
    host (TLS still checks the certificate for the name) and never follows a
    redirect – the SDK asks httpx to follow them, so the transport drops the
    ``Location`` header and the SDK sees the 3xx as an error."""
    try:
        import httpx2 as httpx       # what the Anthropic SDK uses since 2.x
    except ImportError:              # pragma: no cover – older SDKs
        import httpx

    class _Transport(httpx.HTTPTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            host = request.url.host
            ip = pinned_ip(host)
            if ip:
                request.url = request.url.copy_with(host=ip)
                request.extensions = {**request.extensions, "sni_hostname": host}
            response = super().handle_request(request)
            if 300 <= response.status_code < 400:
                response.headers.pop("Location", None)
            if on_response is not None:
                on_response(response)
            return response

    return httpx.Client(transport=_Transport(), timeout=timeout, follow_redirects=False)
