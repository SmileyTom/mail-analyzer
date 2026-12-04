"""DMARC evaluation based on our own DKIM and SPF results."""

from __future__ import annotations


from publicsuffixlist import PublicSuffixList

from ..parsing import parse_from
from .base import AnalysisContext, Module, ModuleResult

_PSL = PublicSuffixList()


def org_domain(domain: str) -> str:
    domain = domain.lower().rstrip(".")
    return _PSL.privatesuffix(domain) or domain


def parse_record(record: str) -> dict[str, str]:
    tags = {}
    for part in record.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            tags[k.strip().lower()] = v.strip()
    return tags


def aligned(a: str, b: str, mode: str) -> bool:
    a, b = a.lower().rstrip("."), b.lower().rstrip(".")
    if mode == "s":
        return a == b
    return org_domain(a) == org_domain(b)


def lookup_policy(ctx: AnalysisContext, from_domain: str) -> tuple[dict | None, str | None, str]:
    """Return (tags, record_domain, raw)."""
    candidates = [from_domain]
    org = org_domain(from_domain)
    if org != from_domain:
        candidates.append(org)
    for dom in candidates:
        recs, _err = ctx.dns.txt(f"_dmarc.{dom}")
        dmarc = [r for r in recs if r.lower().replace(" ", "").startswith("v=dmarc1")]
        if len(dmarc) == 1:
            return parse_record(dmarc[0]), dom, dmarc[0]
    return None, None, ""


class DmarcModule(Module):
    name = "dmarc"
    title = "DMARC"
    version = 1

    def run(self, ctx: AnalysisContext) -> ModuleResult:
        froms = ctx.values("From")
        sender = parse_from(froms[0] if froms else "")
        if len(froms) != 1 or not sender.addr or sender.problem:
            why = sender.problem or f"{len(froms)} From-Header"
            return ModuleResult("permerror", f"Absender nicht eindeutig: {why}",
                                {"from_headers": froms, "problem": why})
        from_domain = sender.addr.rpartition("@")[2].rstrip(".")
        tags, rec_domain, raw = lookup_policy(ctx, from_domain)
        data: dict = {"from_domain": from_domain, "org_domain": org_domain(from_domain),
                      "record": raw or None, "record_domain": rec_domain}

        dkim_res = ctx.results.get("dkim")
        spf_res = ctx.results.get("spf")
        adkim = (tags or {}).get("adkim", "r")
        aspf = (tags or {}).get("aspf", "r")
        dkim_aligned = [d for d in (dkim_res.data.get("pass_domains", []) if dkim_res else [])
                        if aligned(d, from_domain, adkim)]
        spf_domain = spf_res.data.get("domain") if spf_res else None
        spf_pass = bool(spf_res and spf_res.status == "pass")
        spf_aligned = bool(spf_pass and spf_domain and aligned(spf_domain, from_domain, aspf))
        data.update({"adkim": adkim, "aspf": aspf, "dkim_aligned_domains": dkim_aligned,
                     "dkim_domains": dkim_res.data.get("domains", []) if dkim_res else [],
                     "spf_domain": spf_domain, "spf_pass": spf_pass, "spf_aligned": spf_aligned})
        if tags is None:
            return ModuleResult("none", f"kein DMARC-Record für {from_domain}", data)

        is_sub = rec_domain != from_domain
        policy = tags.get("sp", tags.get("p", "none")) if is_sub else tags.get("p", "none")
        data.update({"p": tags.get("p"), "sp": tags.get("sp"), "pct": tags.get("pct", "100"),
                     "rua": tags.get("rua"), "ruf": tags.get("ruf"), "effective_policy": policy})
        passed = bool(dkim_aligned) or spf_aligned
        if (not passed and dkim_res is not None and dkim_res.data.get("truncated")
                and (dkim_res.status == "temperror"
                     or any(aligned(d, from_domain, adkim) for d in dkim_res.data.get("header_ok_domains", [])))):
            # headers only: an aligned signature valid over the headers, the body could not be
            # checked – no verdict rather than a false "fail". A signature that fails even over
            # the headers proves nothing (SR4 B4-07).
            return ModuleResult("neutral", "nicht prüfbar – DKIM ohne Mailinhalt nicht prüfbar, SPF passt nicht",
                                {**data, "truncated": True})
        status = "pass" if passed else "fail"
        how = []
        if dkim_aligned:
            how.append(f"DKIM ({', '.join(dkim_aligned)})")
        if spf_aligned:
            how.append(f"SPF ({spf_domain})")
        summary = (f"pass via {' + '.join(how)}" if passed
                   else f"fail – Policy {policy}" + (f", pct={tags.get('pct')}" if tags.get("pct") else ""))
        return ModuleResult(status, summary, data)
