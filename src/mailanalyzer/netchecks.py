"""Look-ups for encryption and transport security, in the background.

Each kind of request to the outside is switched on its own (settings →
features, ``checks:`` in config.yaml):

* **WKD** – the OpenPGP key a domain publishes for an address (Web Key
  Directory). Only for senders of signed OpenPGP mail. Off by default: the
  request tells the sender's domain that its mail was checked.
* **MTA-STS** (RFC 8461) – the record ``_mta-sts.<domain>`` and the policy at
  ``https://mta-sts.<domain>/.well-known/mta-sts.txt``.
* **DANE** (RFC 7672) – TLSA records of the MX hosts. They count only when a
  DNSSEC-validating resolver vouches for them (AD bit); without such a resolver
  in the settings DANE stays "not checkable".
* **TLS-RPT** (RFC 8460) – the record ``_smtp._tls.<domain>``.

Same rules as for BIMI logos: HTTPS only, no redirects, small size limits,
short timeouts, only public addresses (checked after the DNS answer and used
for the connection), results cached per domain or address. Nothing here runs
while a mail is analysed; the analysis and the display read the cache.
"""

from __future__ import annotations

import hashlib
import http.client
import logging
import re
import socket
import ssl
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlsplit

from . import netguard

log = logging.getLogger("mailanalyzer.netchecks")

TIMEOUT = 8
MAX_POLICY = 64 * 1024
MAX_KEY = 128 * 1024
REFRESH = timedelta(days=7)
RETRY = timedelta(days=1)
DOMAINS_PER_ROUND = 30
KEYS_PER_ROUND = 20
_DOMAIN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?)+")


class FetchError(Exception):
    pass


def https_get(url: str, limit: int, agent: str = "mail-analyzer", timeout: float = TIMEOUT,
              total: float | None = None) -> bytes:
    """GET over HTTPS to a public address, at most ``limit`` bytes, no redirects
    (RFC 8461 forbids them for MTA-STS; WKD has no need for them). ``timeout``
    limits each network step, ``total`` the whole request (default: 1.5 × timeout) –
    a server that trickles its answer byte by byte cannot hold the caller (SR7 C4)."""
    import time as _time
    deadline = _time.monotonic() + (total if total is not None else timeout * 1.5)
    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname:
        raise FetchError("nur https")
    port = u.port or 443
    try:
        ip = netguard.public_ip(u.hostname, port)
    except netguard.PrivateTarget as exc:
        raise FetchError(str(exc)) from exc
    raw = socket.create_connection((ip, port), timeout=timeout)
    try:
        ctx = ssl.create_default_context()
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2      # explicit (the default of current OpenSSL)
        sock = ctx.wrap_socket(raw, server_hostname=u.hostname)
    except Exception:
        raw.close()
        raise
    conn = http.client.HTTPSConnection(u.hostname, port, timeout=timeout)
    conn.sock = sock
    try:
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        conn.request("GET", path, headers={"User-Agent": agent, "Accept": "*/*", "Accept-Encoding": "identity"})
        r = conn.getresponse()
        if r.status != 200:
            raise FetchError(f"HTTP {r.status}")
        data = b""
        while len(data) <= limit:
            left = deadline - _time.monotonic()
            if left <= 0:
                raise FetchError("Zeitlimit überschritten")
            sock.settimeout(min(timeout, left))
            try:
                chunk = r.read1(min(16384, limit + 1 - len(data)))
            except TimeoutError as exc:
                raise FetchError("Zeitlimit überschritten") from exc
            if not chunk:
                break
            data += chunk
        if len(data) > limit:
            raise FetchError(f"größer als {limit // 1024} KB")
        return data
    finally:
        conn.close()


def _fetch_error(exc: Exception) -> str:
    if isinstance(exc, FetchError):
        return str(exc)[:200]
    return f"nicht erreichbar: {type(exc).__name__}"


# -------------------------------------------------------------------- WKD
_ZB32 = "ybndrfg8ejkmcpqxot1uwisza345h769"


def zbase32(data: bytes) -> str:
    bits = "".join(f"{b:08b}" for b in data)
    bits += "0" * (-len(bits) % 5)
    return "".join(_ZB32[int(bits[i:i + 5], 2)] for i in range(0, len(bits), 5))


def wkd_urls(addr: str) -> list[str]:
    """Advanced and direct method (draft-koch-openpgp-webkey-service)."""
    local, _, domain = addr.rpartition("@")
    domain = domain.lower().rstrip(".")
    h = zbase32(hashlib.sha1(local.lower().encode("utf-8")).digest())
    q = quote(local, safe="")
    return [f"https://openpgpkey.{domain}/.well-known/openpgpkey/{domain}/hu/{h}?l={q}",
            f"https://{domain}/.well-known/openpgpkey/hu/{h}?l={q}"]


@dataclass
class KeyResult:
    status: str                    # ok | none | error
    key: bytes | None = None
    fingerprint: str | None = None
    error: str | None = None


WKD_WRITE_TIMEOUT = 3                       # while writing: both URLs together stay short


def wkd_quick(url: str, limit: int) -> bytes:
    return https_get(url, limit, timeout=WKD_WRITE_TIMEOUT, total=WKD_WRITE_TIMEOUT)


def fetch_wkd(addr: str, fetcher=https_get) -> KeyResult:
    """The key for ``addr`` – only if one of its certified user IDs is that address."""
    from .pgp import cert_from_text, packets
    addr = addr.strip().lower()
    errors = []
    for url in wkd_urls(addr):
        try:
            data = fetcher(url, MAX_KEY)
        except (FetchError, OSError, ssl.SSLError, http.client.HTTPException) as exc:
            errors.append(_fetch_error(exc))
            continue
        cert = cert_from_text(data)
        if cert is None:
            return KeyResult("error", error="kein lesbarer OpenPGP-Schlüssel")
        if addr not in cert.emails:
            return KeyResult("none", error="Schlüssel ohne passende Adresse")
        if cert.revoked:
            return KeyResult("none", error="Schlüssel widerrufen")
        try:
            packets(data)        # binary as served (WKD serves binary keys)
        except ValueError:
            return KeyResult("error", error="Schlüssel nicht lesbar")
        return KeyResult("ok", key=data[:MAX_KEY], fingerprint=cert.primary.fingerprint)
    if errors and all(e.startswith("HTTP 404") for e in errors):
        return KeyResult("none", error="kein Schlüssel veröffentlicht")
    return KeyResult("error", error="; ".join(dict.fromkeys(errors))[:250] or "nicht erreichbar")


# ------------------------------------------------------------- keyserver
KEYSERVER = "https://keys.openpgp.org"      # fixed: verifies the addresses, serves only those user IDs
KEYSERVER_TIMEOUT = 4                       # it runs while writing – better "later" than a long wait


def keyserver_url(addr: str) -> str:
    """VKS interface of keys.openpgp.org (https://keys.openpgp.org/about/api)."""
    return f"{KEYSERVER}/vks/v1/by-email/{quote(addr, safe='@')}"


def fetch_keyserver(addr: str, fetcher=None) -> KeyResult:
    """The key keys.openpgp.org has for ``addr`` – only one whose certified user ID is
    exactly that address, not revoked. The binary key is returned."""
    from .pgp import cert_from_text, dearmor, packets
    addr = addr.strip().lower()
    try:
        if fetcher is None:
            data = https_get(keyserver_url(addr), MAX_KEY, timeout=KEYSERVER_TIMEOUT)
        else:
            data = fetcher(keyserver_url(addr), MAX_KEY)
    except FetchError as exc:
        if str(exc).startswith("HTTP 404"):
            return KeyResult("none", error="kein Schlüssel veröffentlicht")
        return KeyResult("error", error=_fetch_error(exc))
    except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
        return KeyResult("error", error=_fetch_error(exc))
    cert = cert_from_text(data)
    if cert is None:
        return KeyResult("error", error="kein lesbarer OpenPGP-Schlüssel")
    if addr not in cert.emails:
        return KeyResult("none", error="Schlüssel ohne passende Adresse")
    if cert.revoked:
        return KeyResult("none", error="Schlüssel widerrufen")
    try:
        blocks = dearmor(data) if b"-----BEGIN PGP" in data[:1000] else [("PUBLIC KEY BLOCK", data)]
        binary = next(b for kind, b in blocks if "PUBLIC KEY" in kind)
        packets(binary)
    except (ValueError, StopIteration):
        return KeyResult("error", error="Schlüssel nicht lesbar")
    return KeyResult("ok", key=binary[:MAX_KEY], fingerprint=cert.primary.fingerprint)


# ---------------------------------------------------------------- MTA-STS
def parse_policy(text: str) -> dict:
    out: dict = {"mx": []}
    for line in text.replace("\r\n", "\n").split("\n")[:200]:
        k, sep, v = line.partition(":")
        if not sep:
            continue
        k, v = k.strip().lower(), v.strip()
        if k == "mx":
            if len(out["mx"]) < 50:
                out["mx"].append(v.lower().rstrip("."))
        elif k in ("version", "mode", "max_age"):
            out[k] = v
    return out


def mx_matches(host: str, patterns: list[str]) -> bool:
    host = host.lower().rstrip(".")
    for p in patterns:
        if p.startswith("*."):
            rest = p[2:]
            if host.endswith("." + rest) and "." not in host[:-len(rest) - 1]:
                return True
        elif host == p:
            return True
    return False


def mx_hosts(dns, domain: str) -> list[str]:
    recs, _err = dns.query(domain, "MX")
    hosts = []
    for r in recs[:10]:
        parts = r.split()
        if len(parts) == 2 and parts[1] not in (".", ""):
            hosts.append(parts[1].lower().rstrip("."))
    return hosts


def check_mta_sts(dns, domain: str, fetcher=https_get) -> tuple[str, dict]:
    recs, err = dns.query(f"_mta-sts.{domain}", "TXT")
    sts = [r for r in recs if r.replace(" ", "").lower().startswith("v=stsv1")]
    if not sts:
        return ("missing" if err in (None, "NXDOMAIN", "NOANSWER") else "error"), {"error": err} if err else {}
    detail: dict = {"record": sts[0][:200]}
    try:
        text = fetcher(f"https://mta-sts.{domain}/.well-known/mta-sts.txt", MAX_POLICY).decode("utf-8", "replace")
    except (FetchError, OSError, ssl.SSLError, http.client.HTTPException) as exc:
        detail["error"] = _fetch_error(exc)
        return "error", detail
    pol = parse_policy(text)
    if pol.get("version") != "STSv1" or pol.get("mode") not in ("enforce", "testing", "none"):
        detail["error"] = "Policy ungültig"
        return "error", detail
    detail.update({"mode": pol["mode"], "mx": pol["mx"], "max_age": pol.get("max_age")})
    hosts = mx_hosts(dns, domain)
    detail["mx_hosts"] = hosts
    detail["mx_match"] = bool(hosts) and all(mx_matches(h, pol["mx"]) for h in hosts)
    return pol["mode"], detail


# ----------------------------------------------------------------- TLS-RPT
def check_tls_rpt(dns, domain: str) -> tuple[str, dict]:
    recs, err = dns.query(f"_smtp._tls.{domain}", "TXT")
    rpt = [r for r in recs if r.replace(" ", "").lower().startswith("v=tlsrptv1")]
    if rpt:
        m = re.search(r"rua\s*=\s*([^;]+)", rpt[0], re.I)
        return "yes", {"rua": (m.group(1).strip() if m else "")[:300]}
    return ("missing" if err in (None, "NXDOMAIN", "NOANSWER") else "error"), {}


# -------------------------------------------------------------------- DANE
def tlsa_lookup(resolver_ip: str, name: str, timeout: float = 5.0) -> tuple[int, bool, str | None]:
    """(number of TLSA records, authenticated by the resolver, error)."""
    import dns.exception
    import dns.flags
    import dns.rcode
    import dns.resolver
    r = dns.resolver.Resolver(configure=False)
    r.nameservers = [resolver_ip]
    r.timeout = r.lifetime = timeout
    r.use_edns(0, dns.flags.DO, 1232)
    r.flags = dns.flags.RD | dns.flags.AD
    try:
        ans = r.resolve(name, "TLSA", raise_on_no_answer=False)
    except dns.resolver.NXDOMAIN as exc:
        resp = exc.responses().get(exc.qnames()[0]) if exc.qnames() else None
        return 0, bool(resp is not None and resp.flags & dns.flags.AD), None
    except (dns.resolver.NoNameservers, dns.exception.DNSException) as exc:
        return 0, False, type(exc).__name__
    ad = bool(ans.response.flags & dns.flags.AD)
    return (len(ans.rrset) if ans.rrset is not None else 0), ad, None


def check_dane(dns, domain: str, resolver_ip: str, lookup=tlsa_lookup) -> tuple[str, dict]:
    if not resolver_ip:
        return "unchecked", {}
    hosts = mx_hosts(dns, domain)[:3]
    if not hosts:
        return "missing", {"mx_hosts": []}
    per = []
    for h in hosts:
        n, ad, err = lookup(resolver_ip, f"_25._tcp.{h}")
        per.append({"mx": h, "tlsa": n, "ad": ad, "error": err})
    if any(p["error"] for p in per) and not any(p["tlsa"] for p in per):
        return "error", {"mx": per}
    with_tlsa = [p for p in per if p["tlsa"]]
    if not with_tlsa:
        return "missing", {"mx": per}
    if any(not p["ad"] for p in with_tlsa):
        return "insecure", {"mx": per}             # records without DNSSEC do not count
    if len(with_tlsa) < len(per):
        return "partial", {"mx": per}
    return "valid", {"mx": per}


# ---------------------------------------------------------- domain checks
def enabled(cfg) -> list[str]:
    return [k for k in ("mta_sts", "dane", "tls_rpt") if getattr(cfg, k)]


def check_domain(domain: str, dns, cfg, fetcher=https_get, lookup=tlsa_lookup) -> dict:
    out: dict = {"mta_sts": None, "dane": None, "tls_rpt": None, "details": {}}
    if cfg.mta_sts:
        out["mta_sts"], out["details"]["mta_sts"] = check_mta_sts(dns, domain, fetcher)
    if cfg.dane:
        out["dane"], out["details"]["dane"] = check_dane(dns, domain, cfg.dane_resolver, lookup)
    if cfg.tls_rpt:
        out["tls_rpt"], out["details"]["tls_rpt"] = check_tls_rpt(dns, domain)
    return out


def own_domains(config) -> list[str]:
    out = []
    for acc in config.all_accounts:
        d = (acc.username or "").rpartition("@")[2].strip().lower()
        if d and _DOMAIN.fullmatch(d) and d not in out:
            out.append(d)
    return out


def _aware(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def _domain_of(addr: str | None) -> str:
    d = (addr or "").rpartition("@")[2].strip().strip(">").lower().rstrip(".")
    return d if _DOMAIN.fullmatch(d) else ""


def refresh_domains(factory, config, dns=None, now: datetime | None = None, fetcher=https_get,
                    lookup=tlsa_lookup, limit: int = DOMAINS_PER_ROUND) -> int:
    """Check own domains and sender domains of the last 30 days that have no
    fresh entry yet (or were checked with other switches). Domains known only from
    uploads are left out: the HTTPS fetch of their MTA-STS policy would tell their
    operator that the mail is being looked at (K22) – often an attacker's domain."""
    from sqlalchemy import func, select

    from .db import session_scope
    from .models import DomainTransport, Message
    cfg = config.checks
    switches = ",".join(enabled(cfg)) + (f",resolver={cfg.dane_resolver}" if cfg.dane and cfg.dane_resolver else "")
    if not enabled(cfg):
        return 0
    now = now or datetime.now(timezone.utc)
    with factory() as s:
        known = {d: (_aware(t), c) for d, t, c in
                 s.execute(select(DomainTransport.domain, DomainTransport.checked_at, DomainTransport.checks))}
        rows = s.execute(select(func.lower(Message.from_addr), func.max(Message.date)).where(
            Message.from_addr.like("%@%"), Message.date >= now - timedelta(days=30), Message.source != "upload")
            .group_by(func.lower(Message.from_addr))).all()
    latest: dict[str, datetime] = {}
    for a, d in rows:
        dom = _domain_of(a)
        if dom and d is not None and (dom not in latest or _aware(d) > latest[dom]):
            latest[dom] = _aware(d)
    order = own_domains(config) + sorted(latest, key=lambda k: latest[k], reverse=True)
    todo = []
    for d in dict.fromkeys(order):
        k = known.get(d)
        if k is None or k[1] != switches or now - (k[0] or now) > REFRESH:
            todo.append(d)
        if len(todo) >= limit:
            break
    if not todo:
        return 0
    if dns is None:
        from .analysis.dns import DnsClient
        dns = DnsClient(timeout=config.analysis.dns_timeout)
    for d in todo:
        try:
            res = check_domain(d, dns, cfg, fetcher, lookup)
        except Exception as exc:          # one broken domain must not stop the others
            log.info("transport check %s failed: %s", d, exc)
            res = {"mta_sts": "error" if cfg.mta_sts else None, "dane": None, "tls_rpt": None,
                   "details": {"error": type(exc).__name__}}
        with session_scope(factory) as s:
            row = s.get(DomainTransport, d) or DomainTransport(domain=d)
            row.mta_sts, row.dane, row.tls_rpt = res["mta_sts"], res["dane"], res["tls_rpt"]
            row.details, row.checks, row.checked_at = res["details"], switches, now
            s.add(row)
    return len(todo)


def refresh_keys(factory, config, now: datetime | None = None, fetcher=https_get,
                 limit: int = KEYS_PER_ROUND) -> int:
    """WKD keys for senders of signed OpenPGP mail (last 90 days) whose key is
    not known yet; mails of a sender whose key arrived or changed are checked
    again (e2e and the findings based on it). Senders known only from uploads are
    left out, as for the MTA-STS policy (K22)."""
    from sqlalchemy import func, select, update

    from .analysis import MODULE_SINCE
    from .db import session_scope
    from .models import AnalysisResult, Message, PeerKey
    if not config.checks.wkd:
        return 0
    now = now or datetime.now(timezone.utc)
    with factory() as s:
        addrs = [a for (a,) in s.execute(
            select(func.lower(Message.from_addr)).join(AnalysisResult, AnalysisResult.message_id == Message.id)
            .where(AnalysisResult.module == "e2e", AnalysisResult.summary.like("OpenPGP%Signatur%"),
                   Message.date >= now - timedelta(days=90), Message.from_addr.like("%@%"),
                   Message.source != "upload")
            .group_by(func.lower(Message.from_addr)).order_by(func.max(Message.date).desc()).limit(500))]
        known = {a: (st, _aware(f), fp) for a, st, f, fp in s.execute(
            select(PeerKey.address, PeerKey.status, PeerKey.fetched_at, PeerKey.fingerprint)
            .where(PeerKey.source == "wkd"))}
    todo = []
    for a in addrs:
        if not a or not _domain_of(a) or len(a) > 320:
            continue
        k = known.get(a)
        if k is None or now - (k[1] or now) > (RETRY if k[0] == "error" else REFRESH):
            todo.append(a)
        if len(todo) >= limit:
            break
    rechecked = 0
    for a in todo:
        res = fetch_wkd(a, fetcher)
        with session_scope(factory) as s:
            row = s.scalar(select(PeerKey).where(PeerKey.address == a, PeerKey.source == "wkd"))
            changed = res.status == "ok" and (row is None or row.fingerprint != res.fingerprint
                                              or row.status != "ok")
            if row is None:
                row = PeerKey(address=a, source="wkd", first_seen_at=now)
            row.status, row.key_data, row.fingerprint = res.status, res.key, res.fingerprint
            row.error, row.fetched_at = (res.error or None) and res.error[:255], now
            s.add(row)
            if changed:
                # run e2e (and what depends on it) again for this sender's mail
                again = MODULE_SINCE["e2e"] - 1
                ids = select(Message.id).where(func.lower(Message.from_addr) == a)
                rechecked += s.execute(update(Message).where(Message.id.in_(ids),
                                                             Message.analysis_version > again)
                                       .values(analysis_version=again)).rowcount or 0
        if res.status == "error":
            log.info("WKD %s: %s", a.rpartition("@")[2], res.error)
    if rechecked:
        log.info("WKD: %s mails are checked again with new keys", rechecked)
    return len(todo)


def refresh_loop(live, factory, stop) -> None:
    """Every ten minutes: domains and keys that are new or due again."""
    while True:
        try:
            cfg = live.get()
            n = refresh_domains(factory, cfg) + refresh_keys(factory, cfg)
            if n:
                log.info("transport/key checks: %s", n)
        except Exception:
            log.exception("transport/key checks failed")
        if stop.wait(600):
            return


# ------------------------------------------------------------- display
@dataclass
class DomainView:
    domain: str
    row: object | None
    notes: list[dict] = field(default_factory=list)


def domain_view(s, domain: str | None, transport: dict | None = None) -> DomainView | None:
    """The cached checks of the sender domain plus notes that combine them with
    this mail's route: a domain that demands TLS (MTA-STS enforce, DANE) and a
    public hop without it is worth a note – never a warning of the traffic light."""
    from .models import DomainTransport
    if not domain:
        return None
    row = s.get(DomainTransport, domain.lower())
    v = DomainView(domain.lower(), row)
    if row is not None and transport:
        strict = row.mta_sts == "enforce" or row.dane == "valid"
        if strict and transport.get("plain"):
            v.notes.append({"code": "strict_but_plain"})
    return v
