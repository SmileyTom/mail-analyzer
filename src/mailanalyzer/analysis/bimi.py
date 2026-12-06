"""BIMI (Brand Indicators for Message Identification).

Looks up ``<selector>._bimi.<domain>`` (falling back to the organisational
domain) and checks the DMARC prerequisites. The logo is not fetched here
(that would tell the sender the mail was processed): bimilogo.py loads logos
separately, once per domain and with the default selector only.
"""

from __future__ import annotations

import re

from ..parsing import parse_from
from .base import AnalysisContext, Module, ModuleResult
from .dmarccheck import lookup_policy, org_domain, parse_record, testing

_SELECTOR = re.compile(r"\bs\s*=\s*([A-Za-z0-9._-]+)")


def _selector(ctx: AnalysisContext) -> str:
    hdr = ctx.first("BIMI-Selector") or ""
    m = _SELECTOR.search(hdr)
    return m.group(1) if m else "default"


class BimiModule(Module):
    name = "bimi"
    title = "BIMI"
    version = 1

    def run(self, ctx: AnalysisContext) -> ModuleResult:
        sender = parse_from(ctx.first("From"))
        domain = sender.addr.rpartition("@")[2].rstrip(".") if sender.addr and not sender.problem else ""
        if not domain:
            return ModuleResult("none", "keine Absender-Domain")
        selector = _selector(ctx)
        record, rec_domain = None, None
        for dom in dict.fromkeys([domain, org_domain(domain)]):
            recs, _err = ctx.dns.txt(f"{selector}._bimi.{dom}")
            bimi = [r for r in recs if r.lower().replace(" ", "").startswith("v=bimi1")]
            if bimi:
                record, rec_domain = bimi[0], dom
                break
        data: dict = {"domain": domain, "selector": selector, "record": record,
                      "record_domain": rec_domain,
                      "selector_header": ctx.first("BIMI-Selector"),
                      "indicator_header": bool(ctx.first("BIMI-Indicator")),
                      "location_header": ctx.first("BIMI-Location")}
        if record is None:
            return ModuleResult("none", f"kein BIMI-Record für {domain}", data)
        tags = parse_record(record)
        data.update({"logo": tags.get("l") or None, "vmc": tags.get("a") or None})
        if not tags.get("l") and not tags.get("a"):
            return ModuleResult("neutral", "BIMI-Record ohne Logo (Opt-out)", data)

        # prerequisites: DMARC enforcement on the org domain and a DMARC pass
        dmarc = ctx.results.get("dmarc")
        if dmarc and dmarc.data.get("record"):
            p = dmarc.data.get("effective_policy") or dmarc.data.get("p")
            pct = str(dmarc.data.get("pct") or "100")
            t = dmarc.data.get("t")
        else:
            dtags, policy_domain, _ = lookup_policy(ctx, domain)
            dtags = dtags or {}
            p = dtags.get("sp", dtags.get("p")) if policy_domain and policy_domain != domain else dtags.get("p")
            pct = dtags.get("pct", "100")
            t = dtags.get("t")
        test = testing({"pct": pct, "t": t})
        enforced = p in ("quarantine", "reject") and not test
        dmarc_pass = bool(dmarc and dmarc.status == "pass")
        data.update({"dmarc_policy": p, "dmarc_pct": pct, "dmarc_t": t, "dmarc_enforced": enforced,
                     "dmarc_pass": dmarc_pass})
        problems = []
        if not enforced:
            problems.append(f"DMARC-Policy {p or 'fehlt'}" + (f", pct={pct}" if pct != "100" else "")
                            + (f", t={t}" if (t or "").strip().lower() == "y" else "")
                            + " – BIMI verlangt quarantine/reject ohne Testmodus (pct=100, kein t=y)")
        if dmarc is not None and not dmarc_pass:
            problems.append("DMARC dieser Mail nicht bestanden")
        data["problems"] = problems
        vmc = (" mit VMC/CMC" if tags.get("a")
               else " ohne Zertifikat (VMC/CMC) – ob ein Logo erscheint, entscheidet das Mailprogramm des Empfängers")
        if problems:
            return ModuleResult("fail", f"Record vorhanden{vmc}, aber: {'; '.join(problems)}", data)
        return ModuleResult("pass", f"Logo darf angezeigt werden{vmc}", data)
