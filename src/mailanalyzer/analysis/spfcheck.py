"""SPF re-evaluation.

Needs three inputs the message does not state explicitly:

* connecting IP  – Received-SPF client-ip, else Authentication-Results
  (policy.iprev / smtp.remote-ip), else the trust boundary in the Received chain.
  Received-SPF and Authentication-Results count only when they were added
  inside the trust boundary (above the first foreign hop) – the sender can
  write such headers too.
* MAIL FROM      – Return-Path (added by the final delivery)
* HELO           – from the boundary hop

The result is evaluated against today's DNS, which may differ from the
DNS at delivery time; the provider's original result is shown alongside.
"""

from __future__ import annotations

import ipaddress
import threading
import time

import spf

from .authresults import parse_ar, parse_received_spf, trusted_headers
from .base import AnalysisContext, Module, ModuleResult
from .received import inner_top_hop, local_hop, parse_route


def _valid_ip(ip: str | None) -> bool:
    try:
        ipaddress.ip_address(ip or "")
        return True
    except ValueError:
        return False


def find_boundary(ctx: AnalysisContext) -> dict:
    """Return {ip, helo, method, hop_index, explanation}."""
    for value in trusted_headers(ctx, "Received-SPF"):
        rs = parse_received_spf(value)
        if _valid_ip(rs.get("client_ip")):
            return {"ip": rs["client_ip"], "helo": rs.get("helo"), "method": "Received-SPF",
                    "hop_index": None, "explanation": "client-ip aus dem obersten Received-SPF-Header"}
    for h in map(parse_ar, trusted_headers(ctx, "Authentication-Results")):
        if not ctx.is_trusted_authserv(h["authserv_id"]):
            continue
        for r in h["results"]:
            for key in ("policy.iprev", "smtp.remote-ip", "smtp.client-ip"):
                if _valid_ip(r["props"].get(key)):
                    return {"ip": r["props"][key], "helo": r["props"].get("smtp.helo"),
                            "method": "Authentication-Results", "hop_index": None,
                            "explanation": f"{key} aus Authentication-Results ({h['authserv_id']})"}

    hops = parse_route(ctx.values("Received"))  # top (newest) first
    if ctx.trust_boundary:
        candidate = None
        inside = False
        below = None
        for i, hop in enumerate(hops):
            if not ctx.is_trusted_host(hop["by_host"]):
                if inner_top_hop(hop, ctx, hops[i + 1] if i + 1 < len(hops) else None):
                    continue  # the provider's own hop without a domain name (K58)
                below = hop
                break  # left the provider's infrastructure
            inside = True
            if not hop["from_ip"]:
                if local_hop(hop):
                    continue  # local delivery inside the provider
                # the provider took the mail here, but from whom is not readable: what is
                # below was written by the sender – no guessing (SR6 B6-01)
                return {"ip": None, "helo": None, "method": None, "hop_index": hop["index"],
                        "explanation": "Übergabe an den Provider ohne lesbare IP – nicht bestimmbar"}
            if hop["from_ip"] and not hop["public_ip"]:
                continue  # internal hop
            if hop["from_ip"] and ctx.is_trusted_host(hop["from_rdns"]):   # not the HELO (SR4 B4-01)
                candidate = hop  # provider-internal relay with public IP
                continue
            if hop["from_ip"]:
                return {"ip": hop["from_ip"], "helo": hop["from_helo"], "method": "Trust-Boundary",
                        "hop_index": hop["index"],
                        "explanation": f"erster Hop von außerhalb der Trust-Boundary ({hop['by_host']} empfing von "
                                       f"{hop['from_rdns'] or hop['from_helo']})"}
        if candidate:
            return {"ip": candidate["from_ip"], "helo": candidate["from_helo"], "method": "Trust-Boundary",
                    "hop_index": candidate["index"],
                    "explanation": "letzter vertrauenswürdiger Hop mit öffentlicher IP"}
        if inside:
            # the provider's last hop came from one of its own machines: the hop below was
            # written by that machine (a host missing from the trust boundary) – only that
            # one, never further down, where the sender writes (SR6 B6-01)
            if below is not None and below["public_ip"]:
                return {"ip": below["from_ip"], "helo": below["from_helo"], "method": "Heuristik",
                        "hop_index": below["index"],
                        "explanation": "Hop direkt unter der Trust-Boundary (Provider-Host nicht in der Liste?)"}
            return {"ip": None, "helo": None, "method": None, "hop_index": None,
                    "explanation": "keine verbindende IP ermittelbar"}
    for hop in hops:    # only when no hop of the provider is known at all
        if hop["public_ip"]:
            # a guess: without a trust boundary any Received header may be the sender's
            # (uploads, a forwarded .eml) – SPF on it never confirms the sender alone (K08)
            return {"ip": hop["from_ip"], "helo": hop["from_helo"], "method": "Heuristik",
                    "hop_index": hop["index"], "guess": True,
                    "explanation": "oberster Received-Header mit öffentlicher IP (keine Trust-Boundary passend)"}
    return {"ip": None, "helo": None, "method": None, "hop_index": None,
            "explanation": "keine verbindende IP ermittelbar"}


def mail_from(ctx: AnalysisContext) -> tuple[str, str]:
    """(address, source). Return-Path first, then what the provider logged."""
    rp = (ctx.first("Return-Path") or "").strip().strip("<>").strip()
    if rp:
        return rp, "Return-Path"
    for value in trusted_headers(ctx, "Received-SPF"):
        rs = parse_received_spf(value)
        if rs.get("envelope_from"):
            return rs["envelope_from"].strip("<>"), "Received-SPF"
    for h in map(parse_ar, trusted_headers(ctx, "Authentication-Results")):
        if not ctx.is_trusted_authserv(h["authserv_id"]):
            continue
        for r in h["results"]:
            mf = r["props"].get("smtp.mailfrom")
            if r["method"] == "spf" and mf:
                return (mf if "@" in mf else f"postmaster@{mf}"), "Authentication-Results"
    return "", ""


# SPF results are cached: many mails come from the same IP/domain, and slow
# or broken DNS (temperror) must not block the analysis workers repeatedly.
_CACHE: dict[tuple, tuple[float, str, str]] = {}
_CACHE_LOCK = threading.Lock()
_TTL_OK, _TTL_TEMP = 3600, 600


def check_spf(ip: str, sender: str, helo: str, timeout: float) -> tuple[str, str, bool]:
    key = (ip, sender.lower(), helo.lower())
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1], hit[2], True
    result, explanation = spf.check2(i=ip, s=sender, h=helo, timeout=timeout, querytime=timeout)
    ttl = _TTL_TEMP if result == "temperror" else _TTL_OK
    with _CACHE_LOCK:
        _CACHE[key] = (time.monotonic() + ttl, result, explanation)
    return result, explanation, False


class SpfModule(Module):
    name = "spf"
    title = "SPF"
    version = 1

    def run(self, ctx: AnalysisContext) -> ModuleResult:
        boundary = find_boundary(ctx)
        mfrom, mfrom_source = mail_from(ctx)
        helo = boundary.get("helo") or ""
        if not helo and boundary["ip"]:
            hop = next((h for h in parse_route(ctx.values("Received")) if h["from_ip"] == boundary["ip"]), None)
            helo = (hop or {}).get("from_helo") or ""
        data: dict = {"boundary": boundary, "mail_from": mfrom or "<>", "mail_from_source": mfrom_source,
                      "helo": helo}
        if not boundary["ip"]:
            return ModuleResult("none", boundary["explanation"], data)
        sender = mfrom or (f"postmaster@{helo}" if helo else "")
        domain = sender.rpartition("@")[2].lower() if "@" in sender else ""
        data["domain"] = domain
        data["scope"] = "mfrom" if mfrom else "helo"
        old = ctx.previous.get("spf")
        if (old is not None and old.status not in ("error", "temperror")
                and (old.data.get("boundary") or {}).get("ip") == boundary["ip"]
                and old.data.get("domain", "") == domain):
            # upgrade with the same connecting IP: keep the check of that time
            # (SPF records change, today's answer could wrongly say fail); how the IP
            # was found is today's reading
            return ModuleResult(old.status, old.summary, {**old.data, "boundary": boundary})
        if domain:
            recs, err = ctx.dns.txt(domain)
            data["record"] = next((r for r in recs if r.lower().startswith("v=spf1")), None)
            data["record_error"] = err
        rdns, confirmed = ctx.dns.fcrdns(boundary["ip"])
        data["ptr"] = rdns
        data["fcrdns"] = confirmed
        timeout = max(4.0, ctx.dns.client.resolver.lifetime * 2)
        try:
            result, explanation, cached = check_spf(boundary["ip"], sender or "postmaster@invalid",
                                                    helo or "unknown", timeout)
        except Exception as exc:
            return ModuleResult("temperror", f"{type(exc).__name__}: {exc}", data)
        data["explanation"] = explanation
        data["cached"] = cached
        summary = f"{result} für {domain or '?'} von {boundary['ip']} ({boundary['method']})"
        return ModuleResult(result, summary, data)
