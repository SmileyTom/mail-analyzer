"""Domain review 1.9, package 2: DKIM, ARC and DMARCbis.

K12 (l= counts the canonical body), K13 (rsa-sha1 is not counted), K14 (a chain
a hop already reported as failed is "fail", not "none"), K16 (np= for subdomains
that do not exist, t=y as test mode, also for BIMI); upgrades keep the
verification of back then.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import dkim as dkimpy

from mailanalyzer import bimilogo as bl
from mailanalyzer.analysis import analyze_raw, modules_for_upgrade, store_results
from mailanalyzer.analysis import dkimcheck
from mailanalyzer.analysis.base import ModuleResult
from mailanalyzer.analysis.dkimcheck import body_exceeds
from mailanalyzer.config import ALL_MODULES
from mailanalyzer.i18n import analysis
from mailanalyzer.models import Message
from mailanalyzer.parsing import raw_headers

from test_analysis import PRIVKEY, TRUST, FakeDns, dns_for_sender, fake_spf, signed_mail  # noqa: F401

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
L_FINDING = "Nicht signierter Inhalt angehängt (DKIM l=)"


def _mail(body: bytes, canon=(b"relaxed", b"relaxed"), algos=(b"rsa-sha256",), length=False,
          appended: bytes = b"", from_dom: str = "sender.example") -> bytes:
    msg = (f"From: Alice <alice@{from_dom}>\r\nTo: bob@provider.example\r\nSubject: Test\r\n"
           "Date: Mon, 03 Mar 2025 10:00:00 +0000\r\nMessage-ID: <t2@sender.example>\r\n\r\n").encode() + body
    sigs = b"".join(dkimpy.sign(msg, b"sel", b"sender.example", PRIVKEY, canonicalize=canon, signature_algorithm=a,
                                include_headers=[b"from", b"to", b"subject", b"date"], length=length)
                    for a in algos)
    delivery = signed_mail().split(b"DKIM-Signature")[0]
    return delivery + sigs + msg + appended


def _titles(res) -> list[str]:
    return [f["title"] for f in res["indicators"].data["findings"]]


# ---------------------------------------------------------------- K12: l=
def test_l_counts_the_canonical_body():
    raw = b"From: a@b.example\r\n\r\nHallo   Welt  \r\nZeile\t \r\n\r\n\r\n"
    # relaxed: blanks folded, blanks at line ends dropped, empty lines at the end dropped
    assert body_exceeds(raw, "relaxed/relaxed", "19") is False       # "Hallo Welt" CRLF "Zeile" CRLF
    assert body_exceeds(raw, "relaxed/relaxed", "18") is True
    # simple: only the empty lines at the end go
    assert body_exceeds(raw, "simple/simple", "19") is True
    assert body_exceeds(raw, "simple/simple", "25") is False
    assert body_exceeds(raw, "relaxed", "25") is False     # c= without a body part: simple body
    assert body_exceeds(raw, "relaxed/relaxed", "x") is True
    assert body_exceeds(raw, "bogus/bogus", "19") is None
    assert body_exceeds(raw, "relaxed/relaxed", None) is None


def test_relaxed_signature_with_l_is_no_false_alarm(fake_spf):  # noqa: F811
    raw = _mail(b"Hallo   Welt  \r\nZweite Zeile   \r\n", length=True)
    res, _ = analyze_raw(raw, dns_for_sender(), ALL_MODULES, TRUST)
    sig = res["dkim"].data["signatures"][0]
    assert res["dkim"].status == "pass" and sig["l"] and sig["l_warning"] is False
    assert L_FINDING not in _titles(res)
    # content appended after signing is still found
    res, _ = analyze_raw(_mail(b"Hallo   Welt  \r\n", length=True, appended=b"Neu: https://evil.example\r\n"),
                         dns_for_sender(), ALL_MODULES, TRUST)
    assert res["dkim"].status == "pass" and L_FINDING in _titles(res)


# ---------------------------------------------------------------- K13: rsa-sha1
def test_rsa_sha1_is_not_verified_and_does_not_count(fake_spf):  # noqa: F811
    res, log = analyze_raw(_mail(b"Hallo Welt\r\n", algos=(b"rsa-sha1",)), dns_for_sender(), ALL_MODULES, TRUST)
    sig = res["dkim"].data["signatures"][0]
    assert (sig["result"], sig["obsolete"]) == ("permerror", True)
    assert res["dkim"].status == "fail" and res["dkim"].data["pass_domains"] == []
    assert res["dkim"].summary == "sender.example: permerror (rsa-sha1)"
    assert not any(x["name"].startswith("sel._domainkey") for x in log)      # no key fetched
    # DMARC passes through SPF alone, never through the sha1 signature
    assert res["dmarc"].data["dkim_aligned_domains"] == [] and res["dmarc"].data["via"] == "spf"


def test_rsa_sha256_beside_sha1_still_counts(fake_spf):  # noqa: F811
    raw = _mail(b"Hallo Welt\r\n", algos=(b"rsa-sha1", b"rsa-sha256"))
    res, _ = analyze_raw(raw, dns_for_sender(), ALL_MODULES, TRUST)
    results = sorted(s["result"] for s in res["dkim"].data["signatures"])
    assert results == ["pass", "permerror"] and res["dkim"].status == "pass"
    assert res["dmarc"].data["dkim_aligned_domains"] == ["sender.example"]


# ---------------------------------------------------------------- upgrades keep DKIM
def _old_dkim(**sig) -> ModuleResult:
    base = {"index": 0, "d": "sender.example", "s": "sel", "a": "rsa-sha256", "c": "relaxed/relaxed",
            "result": "pass", "h": ["from"]}
    base.update(sig)
    return ModuleResult("pass", "sender.example: pass",
                        {"signatures": [base], "domains": ["sender.example"], "pass_domains": ["sender.example"],
                         "late_verification_days": 400})


def test_upgrade_keeps_the_old_verification_and_rejudges_l_and_algorithm(fake_spf):  # noqa: F811
    assert "dkim" in modules_for_upgrade(8, ALL_MODULES) and "arc" in modules_for_upgrade(8, ALL_MODULES)
    raw = _mail(b"Hallo   Welt  \r\n", length=True)
    l_tag = dkimcheck.parse_tags(next(v for n, v in raw_headers(raw) if n.lower() == "dkim-signature"))["l"]
    no_key = FakeDns({})        # today the key is gone: checking again would give "fail"
    old = _old_dkim(l=l_tag, l_warning=True)          # stored by a version that measured the raw body
    res, log = analyze_raw(raw, no_key, ["dkim"], TRUST, previous={"dkim": old})
    sig = res["dkim"].data["signatures"][0]
    assert res["dkim"].status == "pass" and sig["result"] == "pass"
    assert sig["l_warning"] is False and res["dkim"].data["kept"] is True
    assert res["dkim"].data["late_verification_days"] == 400 and log == []
    # an old pass with rsa-sha1 no longer counts
    res, _ = analyze_raw(raw, no_key, ["dkim"], TRUST, previous={"dkim": _old_dkim(a="rsa-sha1")})
    assert res["dkim"].status == "fail" and res["dkim"].data["pass_domains"] == []
    assert res["dkim"].data["signatures"][0]["obsolete"] is True
    # an old module error is checked again
    res, _ = analyze_raw(raw, dns_for_sender(), ["dkim"], TRUST,
                         previous={"dkim": ModuleResult("error", "boom", {})})
    assert res["dkim"].status == "pass" and "kept" not in res["dkim"].data


def test_kept_dkim_leaves_the_time_of_the_check(factory):
    with factory() as s:
        m = Message(sha256="3" * 64, size=1, source="imap")
        s.add(m)
        s.flush()
        earlier = NOW - timedelta(days=50)
        store_results(s, m, {"dkim": ModuleResult("pass", "", {"domains": ["a.example"]})}, [], earlier)
        store_results(s, m, {"dkim": ModuleResult("pass", "", {"domains": ["a.example"], "kept": True})}, [], NOW)
        assert m.auth_checked_at == earlier and m.analyzed_at == NOW


# ---------------------------------------------------------------- K14: ARC
def test_chain_reported_as_failed_is_fail_not_none(fake_spf, monkeypatch):  # noqa: F811
    raw = b"ARC-Seal: i=1; a=rsa-sha256; cv=fail; d=list.example; s=s; b=AAAA\r\n" + signed_mail()
    monkeypatch.setattr(dkimcheck.dkim, "arc_verify", lambda *a, **k: (
        None, [{"instance": 1, "cv": b"fail", "as-valid": True}], "ARC-Seal[1] reported failure, the chain is terminated"))
    res, _ = analyze_raw(raw, dns_for_sender(), ["arc"], TRUST)
    assert res["arc"].status == "fail" and res["arc"].data["broken"] is True
    assert res["arc"].summary == "cv=fail – Kette gebrochen, eine Station meldete schon cv=fail (1 Instanz(en))"
    assert analysis(res["arc"].summary, "en") == "cv=fail – chain broken, a hop had already reported cv=fail (1 instance(s))"


def test_arc_upgrade_maps_an_ended_chain_and_keeps_the_rest(monkeypatch):
    raw = b"ARC-Seal: i=1; a=rsa-sha256; cv=none; d=list.example; s=s; b=AAAA\r\n" + signed_mail()
    monkeypatch.setattr(dkimcheck.dkim, "arc_verify", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    ended = ModuleResult("none", "cv=none (2 Instanz(en))",
                         {"cv": "none", "instances": [{}, {}], "reason": "ARC-Seal[1] reported failure, the chain is terminated"})
    res, _ = analyze_raw(raw, FakeDns({}), ["arc"], TRUST, previous={"arc": ended})
    assert (res["arc"].status, res["arc"].data["cv"]) == ("fail", "fail")
    ok = ModuleResult("pass", "cv=pass (1 Instanz(en))", {"cv": "pass", "instances": [{}], "reason": "success"})
    res, _ = analyze_raw(raw, FakeDns({}), ["arc"], TRUST, previous={"arc": ok})
    assert res["arc"].status == "pass" and res["arc"].summary == ok.summary


# ---------------------------------------------------------------- K16: np=, t=y
def _np_dns(extra=None):
    dns = dns_for_sender("v=DMARC1; p=none; np=reject")
    dns.records.update(extra or {})
    return dns


def test_np_applies_to_a_subdomain_that_does_not_exist(fake_spf):  # noqa: F811
    raw = _mail(b"Hallo\r\n", from_dom="ghost.sender.example")
    res, _ = analyze_raw(raw, _np_dns(), ALL_MODULES, TRUST)
    d = res["dmarc"].data
    assert (d["effective_policy"], d.get("nonexistent"), d["np"]) == ("reject", True, "reject")
    # the subdomain exists (it has an MX): sp= or p= applies
    res, _ = analyze_raw(raw, _np_dns({("ghost.sender.example", "MX"): ["10 mx.sender.example"]}), ALL_MODULES, TRUST)
    assert res["dmarc"].data["effective_policy"] == "none" and "nonexistent" not in res["dmarc"].data


def test_np_not_used_when_existence_is_unknown(fake_spf):  # noqa: F811
    class Timeout(FakeDns):
        def query(self, name, rtype):
            if name.lower().startswith("ghost.") and rtype == "A":
                return [], "TIMEOUT"
            return super().query(name, rtype)
    dns = Timeout(dict(_np_dns().records))
    res, _ = analyze_raw(_mail(b"Hallo\r\n", from_dom="ghost.sender.example"), dns, ALL_MODULES, TRUST)
    assert res["dmarc"].data["effective_policy"] == "none"


def test_t_y_is_shown_and_counts_as_test_mode(fake_spf):  # noqa: F811
    res, _ = analyze_raw(signed_mail(), dns_for_sender("v=DMARC1; p=reject; t=y"), ALL_MODULES, TRUST)
    d = res["dmarc"].data
    assert (d["effective_policy"], d["enforced_policy"], d["t"]) == ("reject", "none", "y")


def test_bimi_sees_t_y_as_test_mode(fake_spf):  # noqa: F811
    dns = dns_for_sender("v=DMARC1; p=reject; t=y")
    dns.records[("default._bimi.sender.example", "TXT")] = ["v=BIMI1; l=https://sender.example/l.svg"]
    res, _ = analyze_raw(signed_mail(), dns, ALL_MODULES, TRUST)
    b = res["bimi"]
    assert b.status == "fail" and b.data["dmarc_enforced"] is False and b.data["dmarc_t"] == "y"
    assert "t=y – BIMI verlangt quarantine/reject ohne Testmodus (pct=100, kein t=y)" in b.summary
    assert "BIMI requires quarantine/reject without test mode" in analysis(b.summary, "en")
    dns.records[("_dmarc.sender.example", "TXT")] = ["v=DMARC1; p=reject"]
    res, _ = analyze_raw(signed_mail(), dns, ALL_MODULES, TRUST)
    assert res["bimi"].status == "pass"


def test_bimi_logo_needs_an_enforced_policy_without_test_mode():
    class Dns:
        def __init__(self, dmarc):
            self.records = {"default._bimi.brand.example": ["v=BIMI1; l=https://brand.example/l.svg"],
                            "_dmarc.brand.example": [dmarc]}

        def txt(self, name):
            return self.records.get(name, []), None

    def fetcher(url, limit):
        raise AssertionError("must not fetch")

    for record in ("v=DMARC1; p=reject; t=y", "v=DMARC1; p=quarantine; pct=50", "v=DMARC1; p=none"):
        res = bl.load_logo("brand.example", Dns(record), True, now=NOW, fetcher=fetcher)
        assert res.status == "none", record


def test_upgrade_through_the_runner_keeps_dkim_and_its_time(factory, store, fake_spf):  # noqa: F811
    from sqlalchemy import select

    from mailanalyzer.analysis import AnalysisRunner
    from mailanalyzer.config import AppConfig
    from mailanalyzer.db import session_scope
    from mailanalyzer.models import AnalysisResult
    raw = signed_mail()
    checked = NOW - timedelta(days=200)
    with session_scope(factory) as s:
        m = Message(sha256=store.put(raw), size=len(raw), source="imap", analysis_version=4, subject="x",
                    auth_dkim="pass", auth_checked_at=checked)
        s.add(m)
        s.flush()
        s.add(AnalysisResult(message_id=m.id, module="dkim", status="pass", summary="sender.example: pass",
                             result=_old_dkim().data, created_at=checked))
        mid = m.id
    no_key = FakeDns({k: v for k, v in dns_for_sender().records.items() if "_domainkey" not in k[0]})
    AnalysisRunner(AppConfig(accounts=[]), factory, store, dns_client=no_key).analyze_message(mid)
    with factory() as s:
        m = s.get(Message, mid)
        dkim_row = s.scalars(select(AnalysisResult).where(AnalysisResult.message_id == mid,
                                                          AnalysisResult.module == "dkim")
                             .order_by(AnalysisResult.id.desc())).first()
        assert dkim_row.status == "pass" and dkim_row.result["kept"] is True
        assert m.auth_dkim == "pass" and m.auth_dmarc == "pass"
        assert m.auth_checked_at.replace(tzinfo=timezone.utc) == checked
    assert not any("_domainkey" in q[0] for q in no_key.queries)
