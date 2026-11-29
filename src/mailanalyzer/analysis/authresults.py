"""Authentication-Results / Received-SPF as written by the receiving provider.

This is the provider's view at delivery time. It is shown next to our own
re-verification; differences are often the interesting part.
"""

from __future__ import annotations

import re

import authres

from .base import AnalysisContext, Module, ModuleResult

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


def provider_view(headers: list[dict], ctx: AnalysisContext) -> dict:
    """Pick the AR header to trust: the topmost one from a trusted authserv-id,
    otherwise simply the topmost. Lower ones could be forged by the sender."""
    chosen = None
    for h in headers:
        if ctx.is_trusted_host(h["authserv_id"]):
            chosen = h
            break
    if chosen is None and headers:
        chosen = headers[0]
    view: dict = {"authserv_id": chosen["authserv_id"] if chosen else None,
                  "trusted": bool(chosen and ctx.is_trusted_host(chosen["authserv_id"]))}
    if chosen:
        for r in chosen["results"]:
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
        view = provider_view(ar, ctx)
        if not ar and rspf:
            view["spf"] = rspf[0]["result"]
        parts = [f"{m}={view[m]}" for m in ("dkim", "spf", "dmarc", "arc") if m in view]
        summary = " ".join(parts) if parts else "keine Authentication-Results"
        if view.get("authserv_id"):
            summary += f" ({view['authserv_id']})"
        return ModuleResult("info" if ar or rspf else "none", summary,
                            {"headers": ar, "arc_headers": arc_ar, "received_spf": rspf,
                             "provider": view})
