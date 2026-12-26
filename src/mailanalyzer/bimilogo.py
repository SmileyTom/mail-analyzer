"""BIMI logos – fetched safely, verified and cleaned, cached per domain.

Safety rules (see also the settings help):

* The app fetches, never the browser; once per domain (cached), never per
  message, and only with the ``default`` selector – a per-recipient
  ``BIMI-Selector`` would turn the logo into a tracking pixel.
* HTTPS only, small size limits, no private or local addresses (checked
  after DNS resolution and used for the connection, so DNS rebinding cannot
  sneak in an internal address).
* With a mark certificate (VMC/CMC) the logo is taken from the certificate
  itself; the chain must lead to one of the approved BIMI roots
  (data/bimi_roots.pem), the certificate must be valid, carry the BIMI key
  usage and name the domain.
* Every SVG is rebuilt from an allowlist (SVG Tiny PS): no scripts, no
  foreign content, no event handlers, no external references.
* Logos are only shown for messages that passed DMARC in time and whose
  traffic light is green (decided in the web layer).
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import http.client
import logging
import re
import socket
import ssl
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from importlib import resources
from types import SimpleNamespace
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET

from . import netguard

log = logging.getLogger("mailanalyzer.bimi")

MODES = ("off", "vmc", "any")          # setting: off | only with certificate | also without
REFRESH = timedelta(days=7)            # re-check a domain after a week
RETRY = timedelta(days=1)              # after an error
MAX_SVG = 32 * 1024                    # BIMI recommends ≤ 32 KB
MAX_PEM = 64 * 1024
TIMEOUT = 10
VMC_EKU = "1.3.6.1.5.5.7.3.31"         # id-kp-BrandIndicatorforMessageIdentification
LOGOTYPE_OID = "1.3.6.1.5.5.7.1.12"


class BimiError(Exception):
    pass


# ------------------------------------------------------------------ fetch
def _public_ip(host: str, port: int) -> str:
    try:
        return netguard.public_ip(host, port)
    except netguard.PrivateTarget as exc:
        raise BimiError(str(exc)) from exc


def fetch(url: str, limit: int, redirects: int = 3) -> bytes:
    """GET over HTTPS to a public address, at most ``limit`` bytes."""
    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname:
        raise BimiError("nur https-Adressen werden geladen")
    port = u.port or 443
    ip = _public_ip(u.hostname, port)
    raw = socket.create_connection((ip, port), timeout=TIMEOUT)
    try:
        ctx = ssl.create_default_context()
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2      # explicit (the default of current OpenSSL)
        sock = ctx.wrap_socket(raw, server_hostname=u.hostname)
    except Exception:
        raw.close()
        raise
    conn = http.client.HTTPSConnection(u.hostname, port, timeout=TIMEOUT)
    conn.sock = sock
    try:
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        conn.request("GET", path, headers={"User-Agent": "mail-analyzer (BIMI)", "Accept": "*/*",
                                           "Accept-Encoding": "identity"})
        r = conn.getresponse()
        if r.status in (301, 302, 303, 307, 308) and redirects > 0 and r.getheader("Location"):
            return fetch(urljoin(url, r.getheader("Location")), limit, redirects - 1)
        if r.status != 200:
            raise BimiError(f"HTTP {r.status}")
        data = r.read(limit + 1)
        if len(data) > limit:
            raise BimiError(f"größer als {limit // 1024} KB")
        return data
    finally:
        conn.close()


# ---------------------------------------------------------- certificate
@lru_cache(maxsize=1)
def trusted_roots():
    from cryptography import x509
    pem = resources.files("mailanalyzer").joinpath("data/bimi_roots.pem").read_bytes()
    return x509.load_pem_x509_certificates(pem)


@dataclass
class CertInfo:
    svg: bytes
    issuer: str
    expires: datetime
    subject: str


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def verify_vmc(pem: bytes, domain: str, now: datetime | None = None, roots=None) -> CertInfo:
    """Check a VMC/CMC chain and return the logo embedded in it."""
    from cryptography import x509
    from cryptography.x509.oid import ExtensionOID, NameOID

    from .analysis.dmarccheck import org_domain
    now = now or datetime.now(timezone.utc)
    roots = trusted_roots() if roots is None else roots
    try:
        certs = x509.load_pem_x509_certificates(pem)
    except ValueError as exc:
        raise BimiError("Zertifikat nicht lesbar") from exc
    leaf, pool = certs[0], certs[1:]

    def valid_now(c) -> bool:
        return _aware(c.not_valid_before_utc) <= now <= _aware(c.not_valid_after_utc)

    if not valid_now(leaf):
        raise BimiError("Zertifikat abgelaufen oder noch nicht gültig")
    try:
        eku = [o.dotted_string for o in leaf.extensions.get_extension_for_oid(ExtensionOID.EXTENDED_KEY_USAGE).value]
    except x509.ExtensionNotFound:
        eku = []
    if VMC_EKU not in eku:
        raise BimiError("kein BIMI-Markenzertifikat")
    try:
        names = {n.lower() for n in leaf.extensions.get_extension_for_oid(
            ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value.get_values_for_type(x509.DNSName)}
    except x509.ExtensionNotFound:
        names = set()
    if domain.lower() not in names and org_domain(domain.lower()) not in names:
        raise BimiError(f"Zertifikat gilt nicht für {domain}")

    # chain: each certificate signed by the next, ending at a trusted root
    current, depth = leaf, 0
    root_fps = {r.fingerprint(_sha256()) for r in roots}
    while True:
        for r in roots:
            if r.subject == current.issuer:
                try:
                    current.verify_directly_issued_by(r)
                except Exception:
                    continue
                if not valid_now(r):
                    raise BimiError("Wurzelzertifikat abgelaufen")
                break
        else:
            issuer = next((c for c in pool if c.subject == current.issuer and c is not current), None)
            if issuer is None or depth >= 4:
                raise BimiError("Zertifikatskette endet nicht bei einer anerkannten BIMI-Stelle")
            if issuer.fingerprint(_sha256()) in root_fps:
                current = issuer
                continue
            try:
                current.verify_directly_issued_by(issuer)
                bc = issuer.extensions.get_extension_for_oid(ExtensionOID.BASIC_CONSTRAINTS).value
            except Exception as exc:
                raise BimiError("Zertifikatskette ungültig") from exc
            if not bc.ca or not valid_now(issuer):
                raise BimiError("Zwischenzertifikat ungültig")
            current, depth = issuer, depth + 1
            continue
        break

    svg = _logotype_svg(leaf)
    issuer_org = leaf.issuer.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
    subj_org = leaf.subject.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
    return CertInfo(svg=svg, issuer=issuer_org[0].value if issuer_org else leaf.issuer.rfc4514_string()[:120],
                    expires=_aware(leaf.not_valid_after_utc),
                    subject=subj_org[0].value if subj_org else "")


def _sha256():
    from cryptography.hazmat.primitives import hashes
    return hashes.SHA256()


_DATA_URI = re.compile(rb"data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)")


def _logotype_svg(cert) -> bytes:
    """The SVG in the logotype extension (RFC 3709): a data: URI, usually gzip-compressed."""
    ext = next((e for e in cert.extensions if e.oid.dotted_string == LOGOTYPE_OID), None)
    if ext is None:
        raise BimiError("Zertifikat enthält kein Logo")
    raw = getattr(ext.value, "value", b"")
    m = _DATA_URI.search(raw)
    if not m:
        raise BimiError("Logo im Zertifikat nicht gefunden")
    data = base64.b64decode(m.group(1))
    if data[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=__import__("io").BytesIO(data)) as g:
            data = g.read(MAX_SVG * 4 + 1)
        if len(data) > MAX_SVG * 4:
            raise BimiError("Logo zu groß")
    return data


# ----------------------------------------------------------------- SVG
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ELEMENTS = {"svg", "g", "defs", "title", "desc", "path", "rect", "circle", "ellipse", "line", "polyline",
            "polygon", "linearGradient", "radialGradient", "stop", "use", "text", "tspan", "solidColor",
            "clipPath"}
ATTRS = {"id", "d", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "fx", "fy", "width",
         "height", "viewBox", "points", "fill", "fill-opacity", "fill-rule", "stroke", "stroke-width",
         "stroke-opacity", "stroke-linecap", "stroke-linejoin", "stroke-miterlimit", "stroke-dasharray",
         "stroke-dashoffset", "opacity", "transform", "offset", "stop-color", "stop-opacity", "gradientUnits",
         "gradientTransform", "spreadMethod", "version", "baseProfile", "font-family", "font-size",
         "font-weight", "font-style", "text-anchor", "clip-path", "clip-rule", "clipPathUnits",
         "preserveAspectRatio", "solid-color", "solid-opacity", "color", "display", "visibility",
         "letter-spacing", "dx", "dy"}
_URL = re.compile(r"url\(\s*['\"]?([^)'\"]*)", re.I)


def _value_ok(v: str) -> bool:
    low = v.lower()
    if any(bad in low for bad in ("javascript:", "expression(", "@import", "\\", "<", "data:")):
        return False
    return all(u.startswith("#") for u in _URL.findall(v))


def clean_svg(data: bytes) -> bytes:
    """Rebuild the SVG from an allowlist; raises BimiError for anything unusable."""
    if len(data) > MAX_SVG * 4:
        raise BimiError("Logo zu groß")
    head = data[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in data.lower():
        raise BimiError("SVG mit DOCTYPE/ENTITY – abgelehnt")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise BimiError("SVG nicht lesbar") from exc
    if root.tag != f"{{{SVG_NS}}}svg":
        raise BimiError("keine SVG-Datei")

    def local(tag: str) -> str | None:
        if not isinstance(tag, str) or not tag.startswith(f"{{{SVG_NS}}}"):
            return None
        return tag.split("}", 1)[1]

    def copy(el) -> ET.Element | None:
        name = local(el.tag)
        if name not in ELEMENTS:
            return None
        out = ET.Element(f"{{{SVG_NS}}}{name}")
        for k, v in el.attrib.items():
            if k in (f"{{{XLINK_NS}}}href", "href"):
                if v.startswith("#") and re.fullmatch(r"#[A-Za-z0-9_.:-]{1,100}", v):
                    out.set(f"{{{XLINK_NS}}}href", v)
                continue
            if k == "style":
                kept = []
                for decl in v.split(";"):
                    prop, _, val = decl.partition(":")
                    prop, val = prop.strip(), val.strip()
                    if prop in ATTRS and val and _value_ok(val):
                        kept.append(f"{prop}:{val}")
                if kept:
                    out.set("style", ";".join(kept))
                continue
            if k in ATTRS and _value_ok(v):
                out.set(k, v[:20000])
        if name in ("title", "desc", "text", "tspan") and el.text:
            out.text = el.text[:500]
        for child in el:
            c = copy(child)
            if c is not None:
                out.append(c)
            if child.tail and name in ("text", "tspan"):
                (c if c is not None else out).tail = child.tail[:500]
        return out

    clean = copy(root)
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", XLINK_NS)
    svg = ET.tostring(clean, encoding="utf-8")
    if len(svg) > MAX_SVG * 4:
        raise BimiError("Logo zu groß")
    return svg


# ---------------------------------------------------------- per domain
@dataclass
class LogoResult:
    status: str                  # ok | none | error
    source: str | None = None    # vmc | self
    svg: bytes | None = None
    issuer: str | None = None
    expires: datetime | None = None
    error: str | None = None
    record_domain: str | None = None


def load_logo(domain: str, dns, allow_without_cert: bool, now: datetime | None = None,
              fetcher=fetch, roots=None) -> LogoResult:
    """Look up ``default._bimi`` for the domain (or its organisational domain),
    check the DMARC prerequisites and return the cleaned logo."""
    from .analysis.dmarccheck import lookup_policy, org_domain, parse_record, testing
    if not hasattr(dns, "txt"):     # plain DnsClient: offers query() only
        dns = SimpleNamespace(txt=lambda name, _c=dns: _c.query(name, "TXT"))
    domain = domain.lower().strip(".")
    record, rec_domain = None, None
    for dom in dict.fromkeys([domain, org_domain(domain)]):
        recs, _err = dns.txt(f"default._bimi.{dom}")
        bimi = [r for r in recs if r.lower().replace(" ", "").startswith("v=bimi1")]
        if bimi:
            record, rec_domain = bimi[0], dom
            break
    if record is None:
        return LogoResult("none", error="kein BIMI-Record")
    tags = parse_record(record)
    dtags, policy_domain, _ = lookup_policy(SimpleNamespace(dns=dns), domain)
    dtags = dtags or {}
    # the policy DMARC applies to the sender domain: sp= when it comes from the organisational domain
    policy = dtags.get("sp", dtags.get("p")) if policy_domain and policy_domain != domain else dtags.get("p")
    if policy not in ("quarantine", "reject") or testing(dtags):
        return LogoResult("none", error="DMARC-Policy nicht streng genug für BIMI", record_domain=rec_domain)
    try:
        if tags.get("a"):
            pem = fetcher(tags["a"], MAX_PEM)
            info = verify_vmc(pem, domain, now=now, roots=roots)
            return LogoResult("ok", "vmc", clean_svg(info.svg), info.issuer, info.expires, record_domain=rec_domain)
        if not allow_without_cert:
            return LogoResult("none", error="kein Markenzertifikat", record_domain=rec_domain)
        if not tags.get("l"):
            return LogoResult("none", error="kein Logo im Record", record_domain=rec_domain)
        return LogoResult("ok", "self", clean_svg(fetcher(tags["l"], MAX_SVG)), record_domain=rec_domain)
    except BimiError as exc:
        return LogoResult("error", error=str(exc), record_domain=rec_domain)
    except RecursionError:           # nested thousands deep: no logo, and the next domain still gets its turn
        return LogoResult("error", error="SVG zu tief verschachtelt", record_domain=rec_domain)
    except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
        return LogoResult("error", error=f"nicht erreichbar: {type(exc).__name__}", record_domain=rec_domain)


def sha(svg: bytes) -> str:
    return hashlib.sha256(svg).hexdigest()


# ------------------------------------------------------------ background
def refresh(factory, config, dns=None, limit: int = 40, now: datetime | None = None, loader=load_logo) -> int:
    """Check sender domains of authenticated mail from the last 90 days that
    have no fresh entry yet. Returns the number of domains checked. Uploads are
    left out: their logo is never shown, and fetching it would tell the domain's
    operator that the mail is being looked at (K22)."""
    from sqlalchemy import func, select

    from .db import session_scope
    from .models import BimiLogo, Message
    from .settings import effective_ui
    now = now or datetime.now(timezone.utc)
    with factory() as s:
        mode = effective_ui(s, config).bimi_logos
        if mode == "off":
            return 0
        known = {d: (_aware(f), st, cm) for d, f, st, cm in
                 s.execute(select(BimiLogo.domain, BimiLogo.fetched_at, BimiLogo.status, BimiLogo.checked_mode))}
        addr = func.lower(Message.from_addr)
        from .verdict import dmarc_ok_sql
        rows = s.execute(select(addr, func.max(Message.date)).where(
            dmarc_ok_sql(), Message.from_addr.like("%@%"), Message.source != "upload",
            Message.date >= now - timedelta(days=90)).group_by(addr)).all()
    latest: dict[str, datetime] = {}
    for a, d in rows:
        dom_ = (a or "").rpartition("@")[2].strip().strip(">").lower()
        if d is not None and (dom_ not in latest or _aware(d) > latest[dom_]):
            latest[dom_] = _aware(d)
    todo = []
    for d in sorted(latest, key=lambda k: latest[k], reverse=True):
        if not d or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", d):
            continue
        k = known.get(d)
        if k is None or k[2] != mode:
            todo.append(d)
        elif now - k[0] > (RETRY if k[1] == "error" else REFRESH):
            todo.append(d)
        if len(todo) >= limit:
            break
    if not todo:
        return 0
    if dns is None:
        from .analysis.dns import DnsClient
        dns = DnsClient(timeout=config.analysis.dns_timeout)
    for d in todo:
        res = loader(d, dns, allow_without_cert=(mode == "any"), now=now)
        with session_scope(factory) as s:
            row = s.get(BimiLogo, d) or BimiLogo(domain=d)
            row.status, row.source, row.issuer, row.expires_at = res.status, res.source, res.issuer, res.expires
            row.svg = res.svg.decode("utf-8") if res.svg else None
            row.sha256 = sha(res.svg) if res.svg else None
            row.record_domain, row.error, row.checked_mode = res.record_domain, (res.error or None) and res.error[:255], mode
            row.fetched_at = now
            s.add(row)
        if res.status == "error":
            log.info("BIMI %s: %s", d, res.error)
    return len(todo)


def refresh_loop(live, factory, stop) -> None:
    """Every ten minutes: logos for new sender domains (only when switched on)."""
    while True:
        try:
            n = refresh(factory, live.get())
            if n:
                log.info("BIMI checked for %s domains", n)
        except Exception:
            log.exception("BIMI refresh failed")
        if stop.wait(600):
            return


# ------------------------------------------------------------- display
def eligible(m, strict: bool = True, lookalike: bool = False, known_orgs=None) -> bool:
    """A logo only for mail that is confirmed and looks fine: DMARC pass,
    checked in time, not uploaded, green traffic light, contact as usual."""
    from .verdict import checked_late, dmarc_ok, level_for_list
    return (m is not None and dmarc_ok(m.auth_dmarc, m.auth_dmarc_delivery, m.dmarc_via) and m.source != "upload"
            and not checked_late(m) and m.contact_check in (None, "ok")
            and level_for_list(m, strict, lookalike, known_orgs) == "green")


def logos_for(s, messages, mode: str, strict: bool = True, now: datetime | None = None,
              red: set[int] | None = None, known=None) -> dict:
    """{message id: BimiLogo row} for the messages that may show a logo. ``red``: their
    look-alike senders (verdict.lookalike_ids), ``known``: verdict.known_orgs – if the page
    has them already."""
    from sqlalchemy import select

    from .models import BimiLogo
    if mode == "off":
        return {}
    now = now or datetime.now(timezone.utc)
    from .verdict import known_orgs, lookalike_ids
    messages = list(messages)
    red, known = lookalike_ids(s, messages) if red is None else red, known_orgs(s) if known is None else known
    want = {}
    for m in messages:
        if eligible(m, strict, m.id in red, known):
            want[m.id] = (m.from_addr or "").rpartition("@")[2].strip(">").lower()
    if not want:
        return {}
    rows = {r.domain: r for r in s.scalars(select(BimiLogo).where(
        BimiLogo.domain.in_(set(want.values())), BimiLogo.status == "ok", BimiLogo.sha256.is_not(None)))}
    out = {}
    for mid, dom in want.items():
        r = rows.get(dom)
        if r is None or (mode == "vmc" and r.source != "vmc"):
            continue
        if r.expires_at is not None and _aware(r.expires_at) < now:
            continue
        out[mid] = r
    return out
