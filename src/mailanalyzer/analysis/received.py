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


def _is_public(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_global
    except ValueError:
        return False


def parse_received(value: str) -> dict:
    head, sep, date_part = value.rpartition(";")
    if not sep:
        head, date_part = value, ""
    clauses = _split_clauses(head.strip())
    hop: dict = {k: clauses.get(k) for k in KEYWORDS}
    frm = clauses.get("from") or ""
    first, _, rest = frm.strip().partition(" ")
    hop["from_helo"] = first or None
    # The first token is the HELO the client chose – "[10.0.0.5]" there proves
    # nothing (SR5 B5-01). The address is the one the receiving server logged in
    # the comment after it: Postfix/Sendmail "(rdns [ip])", Exchange "(ip)",
    # Exim "([ip] helo=…)" – without the helo= value, which the client chose too.
    comment = re.sub(r"\b(?:helo|ehlo)=\S+", " ", rest, flags=re.I)
    ips = _IP_BRACKET.findall(comment) or _IP_PAREN.findall(comment)
    if not ips and _IP_BRACKET.fullmatch(first) and re.search(r"\bhelo=", rest, re.I):
        ips = _IP_BRACKET.findall(first)     # Exim without reverse DNS: "[ip] (helo=…)"
    hop["from_ip"] = ips[0] if ips else None
    rdns = None
    m = re.search(r"\(([^()\[\]\s]+)\s*\[", comment)
    if m and _HOST.match(m.group(1)):
        rdns = m.group(1)
    hop["from_rdns"] = rdns
    by = clauses.get("by") or ""
    hop["by_host"] = by.split()[0] if by.split() else None
    hop["protocol"] = (clauses.get("with") or "").split()[0] if clauses.get("with") else None
    tls = _TLS.search(value)
    cipher = _CIPHER.search(value)
    hop["tls"] = tls.group(1) if tls else None
    hop["cipher"] = cipher.group(1) if cipher else None
    if not hop["tls"] and hop["protocol"] and hop["protocol"].upper().endswith(("S", "SA")) \
            and "SMTP" in hop["protocol"].upper():
        hop["tls"] = "TLS (laut Protokoll)"
    date = None
    if date_part.strip():
        try:
            date = parsedate_to_datetime(date_part.strip())
            if date is not None and date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError, IndexError):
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


def entry_hop(chrono: list[dict]) -> dict | None:
    """The hop where the mail entered the provider: oldest hop received by a
    trusted host from an untrusted, public sender."""
    candidate = None
    for hop in reversed(chrono):  # newest first
        if not hop.get("trusted_by"):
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

        for pos, hop in enumerate(chrono, 1):
            hop["trusted_by"] = ctx.is_trusted_host(hop["by_host"])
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
