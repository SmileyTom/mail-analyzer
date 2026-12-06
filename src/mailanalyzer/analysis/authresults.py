"""Authentication-Results / Received-SPF as written by the receiving provider.

This is the provider's view at delivery time. It is shown next to our own
re-verification; differences are often the interesting part.
"""

from __future__ import annotations

import re

import authres

from .base import AnalysisContext, Module, ModuleResult
from .received import from_inside, inner_top_hop, parse_route

METHODS = ("dkim", "spf", "dmarc", "arc", "iprev", "bimi", "auth")
_PAIR = re.compile(r"\b([a-z][a-z0-9-]*)=([a-z]+)\b", re.I)


def parse_ar(value: str) -> dict:
    try:
        h = authres.AuthenticationResultsHeader.parse("Authentication-Results: " + value)
        results = [{
            "method": r.method,
            "result": (r.result or "").lower(),
            "reason": r.reason,
            "props": {f"{p.type}.{p.name}": p.value for p in r.properties},
        } for r in h.results]
        return {"authserv_id": h.authserv_id, "results": results, "raw": value, "parsed": True}
    except Exception:
        authserv = value.split(";", 1)[0].strip().split()[0] if value.strip() else ""
        results = [{"method": m.lower(), "result": r.lower(), "reason": None, "props": {}}
                   for m, r in _PAIR.findall(value) if m.lower() in METHODS]
        return {"authserv_id": authserv, "results": results, "raw": value, "parsed": False}


def parse_received_spf(value: str) -> dict:
    result = value.strip().split()[0].lower() if value.strip() else ""
    keys = dict((k.lower(), v.strip('"').rstrip(";")) for k, v in
                re.findall(r"([a-zA-Z-]+)=(\"[^\"]*\"|[^\s;]+)", value))
    return {"result": result, "client_ip": keys.get("client-ip"), "helo": keys.get("helo"),
            "envelope_from": keys.get("envelope-from"), "receiver": keys.get("receiver"),
            "raw": value}


def trusted_headers(ctx: AnalysisContext, name: str) -> list[str]:
    """Values of ``name`` added inside the trust boundary: above the Received
    header of the hop where the provider took the mail from outside (or of the
    first hop not run by the provider). Everything below was written before the
    provider saw the mail. Without a trust boundary (uploads) nothing counts –
    any header may be the sender's."""
    if not ctx.trust_boundary:
        return []
    hops = parse_route(ctx.values("Received"))
    out: list[str] = []
    pos = 0
    for n, v in ctx.headers:
        low = n.lower()
        if low == "received":
            h = hops[pos]
            below = hops[pos + 1] if pos + 1 < len(hops) else None
            pos += 1
            if not ctx.is_trusted_host(h["by_host"]):
                if inner_top_hop(h, ctx, below):
                    continue    # the provider's own hop without a domain name (K58)
                break
            # never the HELO: the connecting client chooses it (SR4 B4-01). A provider-logged
            # rDNS name is forward-confirmed by the MTA (Postfix writes "unknown" otherwise).
            if not from_inside(h, ctx):
                break   # the hop that received the mail from outside
        elif low == name.lower():
            out.append(v)
    return out


def provider_view(headers: list[dict], ctx: AnalysisContext, arc_headers: list[dict] | None = None) -> dict:
    """The provider's result at delivery: the Authentication-Results headers of a
    trusted authserv-id that were added inside the trust boundary. Lower ones
    could be forged by the sender. Some providers write one header per method
    (``dmarc.icloud.com``, ``dkim-verifier.icloud.com``): they are merged, the
    topmost result per method counts. Providers that put their own header below
    the entry hop (where the sender's headers begin) are read from the
    ARC-Authentication-Results they add inside the boundary instead (K58).
    Without any, the topmost header is shown, but not trusted."""
    inside = len(trusted_headers(ctx, "Authentication-Results"))
    used = [i for i, h in enumerate(headers) if i < inside and ctx.is_trusted_authserv(h["authserv_id"])]
    chosen = [headers[i] for i in used]
    via_arc = False
    if not chosen and arc_headers:
        arc_inside = len(trusted_headers(ctx, "ARC-Authentication-Results"))
        chosen = [h for i, h in enumerate(arc_headers)
                  if i < arc_inside and ctx.is_trusted_authserv(h["authserv_id"])]
        via_arc = bool(chosen)
    trusted = bool(chosen)
    if not chosen and headers:
        chosen = [headers[0]]
    shown = next((h for h in chosen if any(r["method"] == "dmarc" for r in h["results"])),
                 chosen[0] if chosen else None)
    view: dict = {"authserv_id": shown["authserv_id"] if shown else None, "trusted": trusted, "used": used}
    if via_arc:
        view["via_arc"] = True
    if not trusted and shown and ctx.trust_boundary and ctx.is_trusted_authserv(shown["authserv_id"]):
        # the provider's name, but written below the entry: brought along by the sender (K20)
        view["below_entry"] = True
    for h in chosen:
        for r in h["results"]:
            view.setdefault(r["method"], r["result"])
            if r["method"] == "dkim" and r["result"] == "pass":
                view["dkim"] = "pass"  # any passing signature counts
    return view


class AuthResultsModule(Module):
    name = "auth_results"
    title = "Provider-Ergebnis"
    version = 1

    def run(self, ctx: AnalysisContext) -> ModuleResult:
        ar = [parse_ar(v) for v in ctx.values("Authentication-Results")]
        arc_ar = [parse_ar(re.sub(r"^\s*i=\d+;\s*", "", v)) for v in ctx.values("ARC-Authentication-Results")]
        rspf = [parse_received_spf(v) for v in ctx.values("Received-SPF")]
        view = provider_view(ar, ctx, arc_ar)
        if not ar and rspf:
            view["spf"] = rspf[0]["result"]
        parts = [f"{m}={view[m]}" for m in ("dkim", "spf", "dmarc", "arc") if m in view]
        summary = " ".join(parts) if parts else "keine Authentication-Results"
        if view.get("authserv_id"):
            summary += f" ({view['authserv_id']})"
        return ModuleResult("info" if ar or rspf else "none", summary,
                            {"headers": ar, "arc_headers": arc_ar, "received_spf": rspf,
                             "provider": view})
