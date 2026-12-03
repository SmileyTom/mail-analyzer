"""Connections to addresses that users type in (AI providers, mail servers).

The server sits inside a home or Docker network. Without a limit a user could
make it talk to the database, the router or other internal services and learn
from the error messages what runs there. Users without admin rights therefore
only reach public internet addresses (and mail servers only on mail ports).
Admins are trusted with the network anyway; ``MA_ALLOW_PRIVATE_HOSTS=1`` lifts
the limit for everybody (e.g. a family whose mail server runs at home).
"""

from __future__ import annotations

import ipaddress
import os
import socket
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


def check_url(url: str) -> None:
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise PrivateTarget("Adresse muss mit http:// oder https:// beginnen")
    try:
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError as exc:
        raise PrivateTarget("ungültiger Port") from exc
    public_ip(u.hostname, port)


def check_mail_server(host: str, port: int) -> None:
    if port not in MAIL_PORTS:
        raise PrivateTarget(f"Port {port} ist für Mailserver nicht erlaubt (nur {', '.join(map(str, sorted(MAIL_PORTS)))})")
    public_ip(host, port)
