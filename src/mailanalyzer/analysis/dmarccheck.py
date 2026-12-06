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


def transient(error: str | None) -> bool:
    """A DNS error that may go away (timeout, SERVFAIL) – unlike "no such record"."""
    return bool(error) and error not in ("NXDOMAIN", "NOANSWER")


def find_policy(ctx: AnalysisContext, from_domain: str) -> tuple[dict | None, str | None, str, str | None]:
    """Return (tags, record_domain, raw, problem). ``problem``: "temperror" when a
    lookup failed with a DNS error (that is no "no record", RFC 7489 §6.6.3), "multiple"
    when a domain publishes several records – then DMARC is not applied, and there is
    no falling back to the organisational domain (§6.6.3 step 5)."""
    candidates = [from_domain]
    org = org_domain(from_domain)
    if org != from_domain:
        candidates.append(org)
    for dom in candidates:
        recs, err = ctx.dns.txt(f"_dmarc.{dom}")
        if transient(err):
            return None, dom, "", "temperror"
        dmarc = [r for r in recs if r.lower().replace(" ", "").startswith("v=dmarc1")]
        if len(dmarc) == 1:
            return parse_record(dmarc[0]), dom, dmarc[0], None
        if len(dmarc) > 1:
            return None, dom, "", "multiple"
    return None, None, "", None


def lookup_policy(ctx: AnalysisContext, from_domain: str) -> tuple[dict | None, str | None, str]:
    """Return (tags, record_domain, raw); no record on any problem."""
    tags, dom, raw, _problem = find_policy(ctx, from_domain)
    return tags, dom, raw


def testing(tags: dict | None) -> bool:
    """DMARCbis test mode (RFC 9989 ``t=y``) – or ``pct`` below 100 of RFC 7489."""
    tags = tags or {}
    return (tags.get("pct") or "100").strip() != "100" or (tags.get("t") or "").strip().lower() == "y"


def nonexistent(ctx: AnalysisContext, domain: str) -> bool | None:
    """RFC 9989: a domain that answers NXDOMAIN or NODATA for A, AAAA and MX does not
    exist. None when a lookup failed – then it is not known."""
    for rtype in ("A", "AAAA", "MX"):
        recs, err = ctx.dns.query(domain, rtype)
        if recs:
            return False
        if transient(err):
            return None
    return True


def enforced(tags: dict, policy: str) -> str:
    """The policy the domain actually enforces: quarantine/reject, or "none" also
    while it only tests (pct=0, or t=y of DMARCbis)."""
    testing = (tags.get("pct") or "100").strip() == "0" or (tags.get("t") or "").strip().lower() == "y"
    return policy if policy in ("quarantine", "reject") and not testing else "none"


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
        tags, rec_domain, raw, problem = find_policy(ctx, from_domain)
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
        # the connecting IP was only guessed (no trust boundary): SPF on it never confirms alone (K08)
        spf_guess = bool(spf_aligned and ((spf_res.data.get("boundary") or {}).get("guess")))
        data.update({"adkim": adkim, "aspf": aspf, "dkim_aligned_domains": dkim_aligned,
                     "dkim_domains": dkim_res.data.get("domains", []) if dkim_res else [],
                     "spf_domain": spf_domain, "spf_pass": spf_pass, "spf_aligned": spf_aligned,
                     "spf_guess": spf_guess})
        if problem == "temperror":
            return ModuleResult("temperror", f"DMARC-Eintrag nicht abrufbar (DNS-Fehler bei _dmarc.{rec_domain}) "
                                             "– später erneut prüfen", {**data, "problem": problem})
        if problem == "multiple":
            return ModuleResult("permerror", f"mehrere DMARC-Einträge für {rec_domain} – DMARC ist so nicht anwendbar",
                                {**data, "problem": problem})
        if tags is None:
            return ModuleResult("none", f"kein DMARC-Record für {from_domain}", data)

        is_sub = rec_domain != from_domain
        policy = tags.get("sp", tags.get("p", "none")) if is_sub else tags.get("p", "none")
        if is_sub and tags.get("np") and nonexistent(ctx, from_domain):
            # RFC 9989: np= is the policy for subdomains that do not exist
            policy, data["nonexistent"] = tags["np"], True
        data.update({"p": tags.get("p"), "sp": tags.get("sp"), "np": tags.get("np"), "t": tags.get("t"),
                     "pct": tags.get("pct", "100"),
                     "rua": tags.get("rua"), "ruf": tags.get("ruf"), "effective_policy": policy,
                     "enforced_policy": enforced(tags, policy)})
        passed = bool(dkim_aligned) or spf_aligned
        data["via"] = ("both" if dkim_aligned and spf_aligned else "dkim" if dkim_aligned
                       else ("spf_guess" if spf_guess else "spf") if spf_aligned else None)
        if (not passed and dkim_res is not None and dkim_res.data.get("truncated")
                and (dkim_res.status == "temperror"
                     or any(aligned(d, from_domain, adkim) for d in dkim_res.data.get("header_ok_domains", [])))):
            # headers only: an aligned signature valid over the headers, the body could not be
            # checked – no verdict rather than a false "fail". A signature that fails even over
            # the headers proves nothing (SR4 B4-07).
            return ModuleResult("neutral", "nicht prüfbar – DKIM ohne Mailinhalt nicht prüfbar, SPF passt nicht",
                                {**data, "truncated": True})
        if not passed:
            # an aligned check that only failed for a DNS error: no verdict yet (RFC 7489 §11.2)
            dkim_temp = any(sig.get("result") == "temperror" and sig.get("d")
                            and aligned(sig["d"], from_domain, adkim)
                            for sig in (dkim_res.data.get("signatures") or [] if dkim_res else []))
            spf_temp = bool(spf_res and spf_res.status == "temperror" and spf_domain
                            and aligned(spf_domain, from_domain, aspf))
            if dkim_temp or spf_temp:
                return ModuleResult("temperror", "nicht prüfbar – DNS-Fehler bei "
                                    + " und ".join(x for x, on in (("DKIM", dkim_temp), ("SPF", spf_temp)) if on)
                                    + " – später erneut prüfen", data)
        status = "pass" if passed else "fail"
        how = []
        if dkim_aligned:
            how.append(f"DKIM ({', '.join(dkim_aligned)})")
        if spf_aligned:
            how.append(f"SPF ({spf_domain})")
        summary = (f"pass via {' + '.join(how)}" if passed
                   else f"fail – Policy {policy}" + (f", pct={tags.get('pct')}" if tags.get("pct") else ""))
        if passed and spf_guess and not dkim_aligned:
            summary += " – einliefernde IP nur geschätzt (keine Trust-Boundary)"
        return ModuleResult(status, summary, data)
