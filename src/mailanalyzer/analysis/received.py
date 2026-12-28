"""Received header parsing and route timeline."""

from __future__ import annotations

import ipaddress
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from .base import AnalysisContext, Module, ModuleResult

KEYWORDS = ("from", "by", "via", "with", "id", "for")
_IP_BRACKET = re.compile(r"\[(?:IPv6:)?([0-9a-fA-F:.]+)\]")
_IP_PAREN = re.compile(r"\((?:[^()]*?\s)?((?:\d{1,3}\.){3}\d{1,3})\)")
_HOST = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$")
_TLS = re.compile(r"(TLSv1(?:\.\d)?|TLS1_\d|TLS\s?1\.\d|SSLv3)", re.I)
_CIPHER = re.compile(r"(?:cipher[= ]|with cipher\s+)([A-Za-z0-9_-]+)", re.I)


def _split_clauses(value: str) -> dict[str, str]:
    """Split 'from X (...) by Y with Z id W' into clauses, ignoring
    keywords inside parentheses/comments."""
    clauses: dict[str, str] = {}
    depth = 0
    current: str | None = None
    buf: list[str] = []
    i = 0
    low = value.lower()
    while i < len(value):
        ch = value[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if depth == 0 and (i == 0 or value[i - 1].isspace()):
            for kw in KEYWORDS:
                end = i + len(kw)
                if low.startswith(kw, i) and end < len(value) and value[end].isspace():
                    if current is not None and current not in clauses:
                        clauses[current] = "".join(buf).strip()
                    current, buf = kw, []
                    i = end
                    break
            else:
                buf.append(ch)
                i += 1
                continue
            continue
        buf.append(ch)
        i += 1
    if current is not None and current not in clauses:
        clauses[current] = "".join(buf).strip()
    return clauses


# Inside a provider's own network: private, loopback and link-local addresses
# only. "Not globally routable" is not "internal" – CGNAT (100.64/10), Teredo,
# 6to4, benchmark and documentation ranges are somebody else's (SR6 B6-04).
_INTERNAL = [ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16", "0.0.0.0/8",
    "::1/128", "::/128", "fe80::/10", "fc00::/7")]


def _is_public(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if addr.version == 6 and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return not any(addr in net for net in _INTERNAL if net.version == addr.version)


def _groups(text: str) -> list[str]:
    """The top-level parenthesised groups of ``text`` (contents, without the parentheses)."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "(":
            if depth == 0:
                start = i + 1
            depth += 1
        elif ch == ")" and depth:
            depth -= 1
            if depth == 0:
                out.append(text[start:i])
    return out


_CLIENT_TEXT = re.compile(r"\b(?:helo|ehlo|ident|auth|user)=\S*|[^\s()]*@", re.I)
_LITERAL = re.compile(r"^\[(?:IPv6:)?([0-9a-fA-F:.]+)\](?::\d+)?$", re.I)


def _ip(text: str) -> str | None:
    try:
        return str(ipaddress.ip_address(text.strip()))
    except ValueError:
        return None


def _logged_peer(frm: str) -> tuple[str | None, str | None]:
    """(IP, rDNS) of the connecting client as the receiving server logged them.

    The from-clause starts with the HELO the client chose, and some MTAs add more
    client text in comments: qmail/CommuniGate "(HELO x)", Exim "helo=x ident=y",
    Sendmail/qmail "ident@…". None of that may yield the address (SR5 B5-01,
    SR6 B6-01). The server's own record is the LAST comment that is not a HELO
    note – Postfix/Sendmail "(rdns [ip])", Exim "([ip]:port helo=…)", qmail and
    Exchange "(ip)" / "(user@ip)" – or, with no such comment, Exim's and
    CommuniGate's "[ip]" / "[ip]:port" in the first place."""
    parts = frm.split(None, 1)
    if not parts:
        return None, None
    first, rest = parts[0], (parts[1] if len(parts) > 1 else "")
    groups = [g for g in _groups(rest) if not re.match(r"\s*(?:helo|ehlo)\b", g, re.I)]
    if groups:
        g = _CLIENT_TEXT.sub(" ", groups[-1])
        g = " ".join(_groups(g) and re.sub(r"\([^()]*\)", " ", g).split() or g.split())   # "(may be forged)"
        brackets = _IP_BRACKET.findall(g)
        if brackets:
            ip = _ip(brackets[-1])
            m = re.match(r"^([^\s\[\]]+)\s+\[", g)
            rdns = m.group(1) if m and _HOST.match(m.group(1)) else None
            return ip, (rdns if ip else None)
        tokens = g.split()
        if len(tokens) == 1:
            m = _LITERAL.match(tokens[0])
            return _ip(m.group(1) if m else tokens[0]), None
        if tokens or len(groups) > 1:
            return None, None
        rest = ""            # Exim "[ip] (ident=…)": the comment held only client text
    elif "(" in rest:        # only HELO notes: the address can only be Exim's/CommuniGate's literal
        rest = re.sub(r"\([^()]*\)", " ", rest)
    else:                    # no comment at all: nothing the server logged – "[ip]" may be the HELO
        return None, None
    if rest.strip():         # anything else after it: not a layout we know
        return None, None
    m = _LITERAL.match(first)
    return (_ip(m.group(1)) if m else None), None


def parse_received(value: str) -> dict:
    head, sep, date_part = value.rpartition(";")
    if not sep:
        head, date_part = value, ""
    clauses = _split_clauses(head.strip())
    hop: dict = {k: clauses.get(k) for k in KEYWORDS}
    frm = (clauses.get("from") or "").strip()
    parts = frm.split(None, 1)
    hop["from_helo"] = parts[0] if parts else None
    hop["from_ip"], hop["from_rdns"] = _logged_peer(frm)
    by = clauses.get("by") or ""
    hop["by_host"] = by.split()[0] if by.split() else None
    hop["protocol"] = (clauses.get("with") or "").split()[0] if clauses.get("with") else None
    tls = _TLS.search(value)
    cipher = _CIPHER.search(value)
    hop["tls"] = tls.group(1) if tls else None
    hop["cipher"] = cipher.group(1) if cipher else None
    proto = (hop["protocol"] or "").upper()
    if not hop["tls"] and ((proto.endswith(("S", "SA")) and "SMTP" in proto) or proto == "HTTPS"):
        hop["tls"] = "TLS (laut Protokoll)"     # ESMTPS (RFC 3848), webmail over HTTPS
    date = None
    if date_part.strip():
        try:
            date = parsedate_to_datetime(date_part.strip())
            if date is not None and date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError, IndexError, OverflowError):
            date = None
    hop["date"] = date.isoformat() if date else None
    hop["public_ip"] = bool(hop["from_ip"] and _is_public(hop["from_ip"]))
    return hop


def parse_route(headers_values: list[str]) -> list[dict]:
    """Hops top (newest) to bottom (oldest), each with index."""
    hops = []
    for i, value in enumerate(headers_values):
        hop = parse_received(value)
        hop["index"] = i
        hop["raw"] = value
        hops.append(hop)
    return hops


LONG_DELAY = 3600           # seconds between two hops
DATE_FUTURE = 15 * 60       # Date header after delivery
DATE_PAST = 24 * 3600       # Date header long before the first hop
MAX_HOPS = 15


def _is_ip_literal(helo: str) -> bool:
    h = helo.strip("[]")
    if h.lower().startswith("ipv6:"):
        h = h[5:]
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        return False


def _org(host: str | None) -> str | None:
    if not host or "." not in host or _is_ip_literal(host):
        return None
    from .dmarccheck import org_domain
    return org_domain(host)


_LOCAL_PROTOCOLS = {"LMTP", "LMTPS", "LMTPA", "LMTPSA", "LOCAL", "HTTP", "HTTPS", "IMAP", "UTF8LMTP", "UTF8LMTPS"}


def local_hop(hop: dict) -> bool:
    """A hop inside the provider that has no connecting address by nature – a
    local delivery (LMTP, pickup, webmail) – and may be passed on the way down.
    Any other hop without a readable address ends the search: what lies below
    it cannot be told apart from what the sender wrote (SR6 B6-01)."""
    return not hop.get("from") or (hop.get("protocol") or "").upper() in _LOCAL_PROTOCOLS


def _bare(host: str | None) -> bool:
    """No domain name: an IP address or an internal name without a dot."""
    return not host or "." not in host or _is_ip_literal(host)


def from_inside(hop: dict, ctx: AnalysisContext) -> bool:
    """The hop received the mail from inside the provider: a local delivery, a
    private IP or a provider rDNS (never the HELO, SR4 B4-01)."""
    return (local_hop(hop) or bool(hop.get("from_ip") and not hop.get("public_ip"))
            or ctx.is_trusted_host(hop.get("from_rdns")))


def inner_top_hop(hop: dict, ctx: AnalysisContext, below: dict | None = None) -> bool:
    """A hop at the top of the route that the provider wrote although no pattern
    matches its by-name: some providers write an IP address or an internal name
    there (``by 2002:a05:…``, ``by p00-icloudmta-…``). Passed on the way down only
    when it came from inside, or was handed over by an internal name without IP
    that is exactly the host of the hop below. With a foreign sender it could be
    the entry hop itself, so the search ends there as before (K58). Callers only
    ask while walking down from the top, before the first hop of someone else."""
    if not _bare(hop.get("by_host")):
        return False
    if from_inside(hop, ctx):
        return True
    helo = (hop.get("from_helo") or "").lower()
    return bool(helo and not hop.get("from_ip") and not hop.get("from_rdns") and _bare(helo)
                and below is not None and (below.get("by_host") or "").lower() == helo)


def entry_hop(chrono: list[dict]) -> dict | None:
    """The hop where the mail entered the provider: oldest hop received by a
    trusted host from an untrusted, public sender."""
    candidate = None
    for hop in reversed(chrono):  # newest first
        if not hop.get("trusted_by"):
            break
        if not hop["from_ip"] and not local_hop(hop) and not hop.get("inner"):
            break
        if hop["from_ip"] and hop["public_ip"] and not hop.get("trusted_from"):
            candidate = hop
            break
    return candidate


class ReceivedModule(Module):
    name = "received"
    title = "Route"
    version = 2

    def run(self, ctx: AnalysisContext) -> ModuleResult:
        hops = parse_route(ctx.values("Received"))
        # chronological order: oldest first
        chrono = list(reversed(hops))
        prev: datetime | None = None
        first: datetime | None = None
        anomalies: list[dict] = []

        def add(level: str, text: str) -> None:
            anomalies.append({"level": level, "text": text})

        # the provider's hops from the top; one without a domain name counts while
        # everything above it was the provider's (K58)
        top = bool(ctx.trust_boundary)
        for i, hop in enumerate(hops):
            below = hops[i + 1] if i + 1 < len(hops) else None
            hop["inner"] = top and not ctx.is_trusted_host(hop["by_host"]) and inner_top_hop(hop, ctx, below)
            top = top and (hop["inner"] or (ctx.is_trusted_host(hop["by_host"]) and from_inside(hop, ctx)))
        for pos, hop in enumerate(chrono, 1):
            hop["trusted_by"] = ctx.is_trusted_host(hop["by_host"]) or hop["inner"]
            # only what the provider logged counts: a private IP or a (forward-confirmed) rDNS
            # name – never the HELO, which the connecting client chooses (SR4 B4-01)
            hop["trusted_from"] = bool(hop["from_ip"] and not hop["public_ip"]) \
                or ctx.is_trusted_host(hop["from_rdns"])
            d = datetime.fromisoformat(hop["date"]) if hop["date"] else None
            hop["delay"] = None
            if d and prev:
                hop["delay"] = (d - prev).total_seconds()
                if hop["delay"] < -60:
                    add("warn", f"Hop {pos}: Zeitstempel {abs(int(hop['delay']))} s vor dem vorherigen "
                                "(Uhr falsch oder Header eingefügt)")
                elif hop["delay"] > LONG_DELAY:
                    add("info", f"Hop {pos}: {_fmt_dur(hop['delay'])} Verzögerung "
                                "(Warteschlange, Greylisting oder Zustellversuch)")
            if d:
                prev = d
                first = first or d
        total = (prev - first).total_seconds() if prev and first else None
        no_tls = [h for h in chrono if h["from_ip"] and h["public_ip"] and not h["tls"]]
        if len(hops) > MAX_HOPS:
            add("warn", f"{len(hops)} Hops – ungewöhnlich lange Route (Weiterleitungen/Schleife?)")

        if ctx.message_date and first:
            md = ctx.message_date
            diff = (md - first).total_seconds()
            if diff > DATE_FUTURE:
                add("warn", f"Date-Header liegt {_fmt_dur(diff)} nach dem ersten Received – "
                            "Datum gefälscht oder Absender-Uhr falsch")
            elif -diff > DATE_PAST:
                add("info", f"Date-Header liegt {_fmt_dur(-diff)} vor dem ersten Received "
                            "(Rückdatierung, Entwurf oder lange Warteschlange)")

        entry = entry_hop(chrono) if ctx.trust_boundary else None
        # the provider's own hops: down to the entry, or – without one – the unbroken run of
        # trusted hops from the top. A provider name further down was written before the
        # provider had the mail, by the sender: it proves nothing (K20, RFC 5321 §4.4)
        top_run = True
        for hop in hops:
            in_run = top_run and hop["trusted_by"]
            top_run = in_run
            hop["provider"] = bool(hop["trusted_by"] and (hop["index"] <= entry["index"] if entry else in_run))
        if entry is not None:
            entry["entry"] = True
            helo = entry["from_helo"] or ""
            rdns = entry["from_rdns"]
            if helo and _is_ip_literal(helo):
                add("info", f"Einlieferung: HELO ist eine IP-Adresse ({helo})")
            elif helo and "." not in helo:
                add("warn", f"Einlieferung: HELO „{helo}“ ist kein vollständiger Hostname")
            elif helo and ctx.is_trusted_host(helo) and not ctx.is_trusted_host(rdns):
                add("warn", f"Einlieferung: HELO „{helo}“ gibt sich als Provider-Server aus, "
                            f"IP {entry['from_ip']} gehört nicht dazu")
            if not rdns:
                add("warn", f"Einlieferung: kein Reverse-DNS für {entry['from_ip']} protokolliert")
            elif helo and not _is_ip_literal(helo) and _org(helo) and _org(rdns) and _org(helo) != _org(rdns):
                add("info", f"Einlieferung: HELO {helo} und rDNS {rdns} gehören zu verschiedenen Domains")
            if not entry["tls"]:
                add("info", "Einlieferung ohne erkennbares TLS")

        summary = f"{len(hops)} Hops"
        if total is not None:
            summary += f", Gesamtdauer {_fmt_dur(total)}"
        if no_tls:
            summary += f", {len(no_tls)} öffentliche(r) Hop(s) ohne erkennbares TLS"
        if anomalies:
            summary += f", {len(anomalies)} Auffälligkeit(en)"
        status = "warn" if any(a["level"] == "warn" for a in anomalies) else "info"
        return ModuleResult(status, summary, {"hops": chrono, "total_seconds": total,
                                              "anomalies": anomalies,
                                              "entry_index": entry["index"] if entry else None})


def _fmt_dur(seconds: float) -> str:
    seconds = int(abs(seconds))
    if seconds < 120:
        return f"{seconds} s"
    if seconds < 7200:
        return f"{seconds // 60} min"
    if seconds < 172800:
        return f"{seconds / 3600:.1f} h"
    return f"{seconds / 86400:.1f} Tage"
