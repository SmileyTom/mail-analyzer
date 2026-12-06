"""Transport of one mail: TLS per hop, TLS-Required, and where the time went.

Builds on the route (received.py) and never looks anything up: the domain
checks (MTA-STS, DANE, TLS-RPT) run in the background (netchecks.py), are
cached per domain and shown next to this result.

Delivery time is split along the route:

* submission – from the Date header to the first Received (sender's client);
* sender – inside the sender's systems, up to the last hop before the provider;
* handover – from there into the own provider (``entry_hop``); a gap of a few
  minutes here is typical for greylisting;
* provider – inside the own provider up to the last Received;
* mailbox – from the last Received to the delivery into the mailbox (IMAP
  INTERNALDATE), if known.
"""

from __future__ import annotations

import re
from datetime import datetime

from .base import AnalysisContext, Module, ModuleResult

_OLD_TLS = re.compile(r"^(?:SSLv[23]|TLSv1(?:\.[01])?|TLS1_[01]|TLS\s?1\.[01])$", re.I)
_WEAK_CIPHER = re.compile(r"RC4|3DES|DES-CBC|DES_CBC|_DES_|EXPORT|NULL|MD5|anon", re.I)
GREYLIST_MIN, GREYLIST_MAX = 4 * 60, 30 * 60
SLOW = 15 * 60


def rate_hop(hop: dict) -> str:
    """good | weak | none (public hop without TLS) | internal (no public address) | unknown."""
    tls = (hop.get("tls") or "").strip()
    if not hop.get("from_ip"):
        return "unknown" if not tls else ("weak" if _OLD_TLS.match(tls) else "good")
    if not hop.get("public_ip"):
        return "internal" if not tls else ("weak" if _OLD_TLS.match(tls) else "good")
    if not tls:
        return "none"
    if _OLD_TLS.match(tls) or _WEAK_CIPHER.search(hop.get("cipher") or ""):
        return "weak"
    return "good"


def _dt(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value) if isinstance(value, str) else value
    except ValueError:
        return None


def _secs(a: datetime | None, b: datetime | None) -> float | None:
    return (b - a).total_seconds() if a and b else None


class TransportModule(Module):
    name = "transport"
    title = "Transport"
    version = 1

    def run(self, ctx: AnalysisContext) -> ModuleResult:
        route = ctx.results.get("received")
        hops = list((route.data.get("hops") if route else None) or [])
        rated = []
        for pos, h in enumerate(hops, 1):
            rated.append({"pos": pos, "index": h.get("index"), "rating": rate_hop(h), "tls": h.get("tls"),
                          "cipher": h.get("cipher")})
        weak = [r for r in rated if r["rating"] == "weak"]
        plain = [r for r in rated if r["rating"] == "none"]

        tls_required = (ctx.first("TLS-Required") or "").strip().lower() or None
        requiretls = any("REQUIRETLS" in (h.get("raw") or "").upper() for h in hops)

        # ------------------------------------------------------------ timing
        dates = [_dt(h.get("date")) for h in hops]
        known = [(i, d) for i, d in enumerate(dates) if d]
        first = known[0][1] if known else None
        last = known[-1][1] if known else None
        entry_pos = next((i for i, h in enumerate(hops) if h.get("entry")), None)
        segments: dict[str, float | None] = {
            "submission": _secs(ctx.message_date, first) if ctx.message_date and first else None,
            "sender": None, "handover": None, "provider": None,
            "mailbox": _secs(last, ctx.arrived_at) if ctx.arrived_at and last else None,
        }
        causes: list[dict] = []
        if entry_pos is not None and dates[entry_pos]:
            before = [d for d in dates[:entry_pos] if d]
            entry_at = dates[entry_pos]
            if before:
                segments["sender"] = _secs(first, before[-1])
                segments["handover"] = _secs(before[-1], entry_at)
            segments["provider"] = _secs(entry_at, last)
            hand = segments["handover"]
            if hand is not None and GREYLIST_MIN <= hand <= GREYLIST_MAX:
                causes.append({"code": "greylisting", "seconds": hand})
            elif hand is not None and hand > GREYLIST_MAX:
                causes.append({"code": "queue", "seconds": hand})
            if segments["provider"] is not None and segments["provider"] > SLOW:
                causes.append({"code": "provider_slow", "seconds": segments["provider"]})
        elif first and last:
            gaps = [(_secs(dates[i - 1], dates[i]) or 0, i) for i in range(1, len(dates))
                    if dates[i] and dates[i - 1]]
            big = max(gaps, default=(0, None))
            if big[0] > SLOW:
                causes.append({"code": "queue", "seconds": big[0], "hop": big[1] + 1})
        if segments["submission"] is not None and segments["submission"] > SLOW:
            causes.append({"code": "late_submission", "seconds": segments["submission"]})
        if segments["mailbox"] is not None and segments["mailbox"] > SLOW:
            causes.append({"code": "mailbox_slow", "seconds": segments["mailbox"]})
        # clocks of different servers disagree: tiny negative values are noise
        for k, v in segments.items():
            if v is not None and -120 < v < 0:
                segments[k] = 0.0
        timeline = []
        for i, d in enumerate(dates):
            timeline.append({"pos": i + 1, "offset": _secs(first, d) if d and first else None})
        total = None
        start = ctx.message_date or first
        end = ctx.arrived_at or last
        if start and end:
            total = _secs(start, end)

        parts = []
        if total is not None and total >= 0:
            parts.append(f"Zustellung {_fmt(total)}")
        if plain:
            parts.append(f"{len(plain)} öffentliche(r) Hop(s) ohne erkennbares TLS")
        if weak:
            parts.append(f"{len(weak)} Hop(s) mit veraltetem TLS")
        if tls_required == "no":
            parts.append("TLS-Required: No")
        summary = ", ".join(parts) or "keine Zeitangaben"
        status = "warn" if weak or plain else "info"
        return ModuleResult(status, summary, {
            "hops": rated, "weak": len(weak), "plain": len(plain), "tls_required": tls_required,
            "requiretls": requiretls, "segments": segments, "causes": causes, "timeline": timeline,
            "total_seconds": total, "entry_pos": entry_pos + 1 if entry_pos is not None else None,
        })


def _fmt(seconds: float) -> str:
    from .received import _fmt_dur
    return _fmt_dur(seconds)
