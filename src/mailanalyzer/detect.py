"""Guess the IMAP settings from an e-mail address.

1. well-known domains (gmx.de → GMX, …)
2. the domain's MX records (own domain hosted at IONOS, Google Workspace, iCloud+ …)
3. DNS SRV records ``_imaps._tcp`` / ``_imap._tcp`` (RFC 6186)

Only DNS is used – nothing is sent to third parties (no Mozilla ISPDB).
"""

from __future__ import annotations

import logging

import dns.exception
import dns.resolver

log = logging.getLogger("mailanalyzer.detect")

DOMAINS = {
    "gmx": ["gmx.de", "gmx.net", "gmx.at", "gmx.ch", "gmx.eu", "gmx.info", "gmx.org", "gmx.biz"],
    "webde": ["web.de"],
    "mailcom": ["mail.com", "email.com", "usa.com", "post.com", "consultant.com", "engineer.com",
                "myself.com", "europe.com", "dr.com"],
    "gmail": ["gmail.com", "googlemail.com"],
    "icloud": ["icloud.com", "me.com", "mac.com"],
}
MX_HINTS = [  # suffix of an MX host → preset
    (".kundenserver.de", "ionos"), (".ionos.de", "ionos"), (".ionos.com", "ionos"), (".1and1.com", "ionos"),
    (".gmx.net", "gmx"), (".web.de", "webde"), (".mail.com", "mailcom"),
    (".google.com", "gmail"), (".googlemail.com", "gmail"),
    (".icloud.com", "icloud"), (".me.com", "icloud"),
]


def _resolver(timeout: float) -> dns.resolver.Resolver:
    r = dns.resolver.Resolver()
    r.lifetime = timeout
    return r


def detect(address: str, timeout: float = 3.0) -> dict | None:
    """{"preset": ...} or {"host", "port", "tls"} plus "source"; None if unknown."""
    address = (address or "").strip().lower()
    if "@" not in address:
        return None
    domain = address.rsplit("@", 1)[1].strip(".")
    if not domain or "." not in domain:
        return None
    for preset, domains in DOMAINS.items():
        if domain in domains:
            return {"preset": preset, "source": "domain"}
    resolver = _resolver(timeout)
    try:
        mx = [str(r.exchange).rstrip(".").lower() for r in resolver.resolve(domain, "MX")]
    except (dns.exception.DNSException, OSError):
        mx = []
    for host in mx:
        for suffix, preset in MX_HINTS:
            if host.endswith(suffix):
                return {"preset": preset, "source": "mx", "mx": host}
    for service, tls in (("_imaps._tcp", "implicit"), ("_imap._tcp", "starttls")):
        try:
            answers = sorted(resolver.resolve(f"{service}.{domain}", "SRV"),
                             key=lambda r: (r.priority, -r.weight))
        except (dns.exception.DNSException, OSError):
            continue
        for r in answers:
            target = str(r.target).rstrip(".")
            if target and target != ".":
                return {"host": target, "port": int(r.port), "tls": tls, "source": "srv"}
    return None
