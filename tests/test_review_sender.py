"""Domain review 1.9, package 1: sender check and traffic light.

K01–K08 (DMARC wording, temperror, checked late, confirmed at delivery,
contacts, guessed connecting IP), K54 (bare authserv-id) and K58 (provider
hops without a domain name, results split over several headers, ARC).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from mailanalyzer import contacts as cs
from mailanalyzer.analysis import analyze_raw, store_results
from mailanalyzer.analysis.base import AnalysisContext, ModuleResult
from mailanalyzer.analysis.dmarccheck import enforced
from mailanalyzer.analysis.dns import RecordingDns
from mailanalyzer.config import ALL_MODULES
from mailanalyzer.models import AnalysisResult, Contact, ContactAddress, Message
from mailanalyzer.parsing import raw_headers
from mailanalyzer.verdict import checked_late, dmarc_ok, level_for_list, verdict

from test_analysis import TRUST, FakeDns, dns_for_sender, fake_spf, signed_mail  # noqa: F401

# contact_check, ai_verdict … are per user: the checks run inside a request
pytestmark = pytest.mark.usefixtures("as_admin")

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


class BrokenDns(FakeDns):
    """FakeDns with DNS errors for some names (timeout, SERVFAIL)."""

    def __init__(self, records, errors):
        super().__init__(records)
        self.errors = {k.lower(): v for k, v in errors.items()}

    def query(self, name, rtype):
        err = self.errors.get(name.lower().rstrip("."))
        if err:
            self.queries.append((name.lower(), rtype))
            return [], err
        return super().query(name, rtype)


def msg(**kw) -> Message:
    base = dict(id=1, sha256="0" * 64, size=1, source="imap", analysis_version=99, from_name="Shop",
                from_addr="news@shop.example", auth_dmarc=None, content_risk="ok",
                delivered_at=NOW - timedelta(hours=1), analyzed_at=NOW, auth_checked_at=NOW)
    base.update(kw)
    return Message(**base)


def ctx_for(raw: bytes, trust=TRUST) -> AnalysisContext:
    return AnalysisContext(raw=raw, headers=raw_headers(raw), dns=RecordingDns(FakeDns({})), now=NOW,
                           trust_boundary=trust)


# ---------------------------------------------------------------- provider result
def test_bare_authserv_id_counts_but_not_for_route_hosts(fake_spf):
    raw = signed_mail().replace(b"Authentication-Results: mx1.provider.example;",
                                b"Authentication-Results: provider.example;")
    res, _ = analyze_raw(raw, dns_for_sender(), ["received", "auth_results"], TRUST)
    view = res["auth_results"].data["provider"]
    assert view["trusted"] is True and view["dmarc"] == "pass" and view["authserv_id"] == "provider.example"
    ctx = ctx_for(raw)
    assert ctx.is_trusted_authserv("provider.example") and not ctx.is_trusted_host("provider.example")
    assert not ctx.is_trusted_authserv("evilprovider.example")


def _gmail_style(body: bytes, arc: bool = True, top: bytes | None = None) -> bytes:
    """Provider writes an IP literal as its topmost by-name and its own result below
    the entry hop (where the sender's headers begin); ARC-AR above it."""
    head = top or b"Received: by 2002:a05:6f02:30b:b0:136:1c98:e49b with SMTP id 11csp1; Mon, 03 Mar 2025 10:00:06 +0000\r\n"
    if arc:
        head += (b"ARC-Authentication-Results: i=1; mx.provider.example; dkim=pass header.d=sender.example; "
                 b"spf=pass smtp.mailfrom=bounce@sender.example; dmarc=pass header.from=sender.example\r\n")
    head += (b"Return-Path: <bounce@sender.example>\r\n"
             b"Received: from mail.sender.example (mail.sender.example. [80.1.2.10]) by mx.provider.example "
             b"with ESMTPS id x1; Mon, 03 Mar 2025 10:00:05 +0000\r\n"
             b"Received-SPF: pass (provider.example: designates 80.1.2.10) client-ip=80.1.2.10;\r\n"
             b"Authentication-Results: mx.provider.example; dmarc=pass header.from=sender.example\r\n")
    return head + body


def _body() -> bytes:
    """The signed message as the sender handed it over (no provider headers)."""
    raw = signed_mail()
    return raw[raw.index(b"DKIM-Signature:"):]


def test_provider_hop_without_domain_name_and_arc_results(fake_spf):
    raw = _gmail_style(_body())
    res, _ = analyze_raw(raw, dns_for_sender(), ["received", "auth_results", "spf"], TRUST)
    view = res["auth_results"].data["provider"]
    # the result below the entry hop is not trusted, the ARC-AR inside the boundary is
    assert view["trusted"] is True and view.get("via_arc") and view["dmarc"] == "pass"
    b = res["spf"].data["boundary"]
    assert b["ip"] == "80.1.2.10" and b["method"] == "Trust-Boundary" and not b.get("guess")
    entry = [h for h in res["received"].data["hops"] if h.get("entry")]
    assert [h["from_ip"] for h in entry] == ["80.1.2.10"]
    # without the ARC-AR: the header below the entry hop may be the sender's – not trusted
    res, _ = analyze_raw(_gmail_style(_body(), arc=False), dns_for_sender(), ["received", "auth_results"], TRUST)
    assert res["auth_results"].data["provider"]["trusted"] is False


def test_hop_without_domain_name_from_outside_ends_the_search(fake_spf):
    # a bare by-name that received from a foreign public IP may be the entry itself:
    # what is below could be the sender's (a forged provider hop with a forged result)
    top = b"Received: from attacker.example ([203.0.113.9]) by p00-mx-internal with ESMTP id 9; Mon, 03 Mar 2025 10:00:07 +0000\r\n"
    raw = _gmail_style(_body(), top=top)
    res, _ = analyze_raw(raw, dns_for_sender(), ["received", "auth_results", "spf"], TRUST)
    assert res["auth_results"].data["provider"]["trusted"] is False
    b = res["spf"].data["boundary"]
    assert b["ip"] == "203.0.113.9" and b.get("guess") is True


def test_results_split_over_several_headers_are_merged(fake_spf):
    head = (b"Received: from p00-mta-x by p179-gateway (mailgateway 1) with SMTP id 1; Mon, 03 Mar 2025 10:00:07 +0000\r\n"
            b"Received: from out.provider.example (ms-1.provider.example [57.103.74.100]) by p00-mta-x (Postfix) "
            b"with ESMTPS id 2; Mon, 03 Mar 2025 10:00:06 +0000\r\n"
            b"Authentication-Results: bimi.provider.example; bimi=none\r\n"
            b"Authentication-Results: dmarc.provider.example; dmarc=pass header.from=sender.example\r\n"
            b"Authentication-Results: dkim-verifier.provider.example; dkim=pass header.d=sender.example\r\n"
            b"Received: from mail.sender.example (mail.sender.example [80.1.2.10]) by out.provider.example "
            b"(Postfix) with ESMTPS id 3; Mon, 03 Mar 2025 10:00:05 +0000\r\n")
    raw = head + _body()
    res, _ = analyze_raw(raw, dns_for_sender(), ["received", "auth_results", "spf"], TRUST)
    view = res["auth_results"].data["provider"]
    assert view["trusted"] is True and view["dmarc"] == "pass" and view["dkim"] == "pass"
    assert view["authserv_id"] == "dmarc.provider.example"
    entry = [h for h in res["received"].data["hops"] if h.get("entry")]
    assert [h["from_ip"] for h in entry] == ["80.1.2.10"]
    assert res["spf"].data["boundary"]["ip"] == "80.1.2.10"
    # an internal name handed over by a host other than the one below: the search ends
    raw = head.replace(b"by p00-mta-x (Postfix)", b"by p01-other (Postfix)", 1) + _body()
    res, _ = analyze_raw(raw, dns_for_sender(), ["auth_results"], TRUST)
    assert res["auth_results"].data["provider"]["trusted"] is False


# ---------------------------------------------------------------- DNS errors (K04)
def test_dmarc_dns_error_is_temperror_not_no_record(fake_spf):
    dns = dns_for_sender()
    broken = BrokenDns(dns.records, {"_dmarc.sender.example": "TIMEOUT"})
    res, _ = analyze_raw(signed_mail(), broken, ALL_MODULES, TRUST)
    assert res["dmarc"].status == "temperror" and res["dmarc"].data["problem"] == "temperror"
    assert "DNS-Fehler" in res["dmarc"].summary


def test_several_records_end_the_policy_search(fake_spf):
    dns = dns_for_sender()
    dns.records[("_dmarc.sub.sender.example", "TXT")] = ["v=DMARC1; p=none", "v=DMARC1; p=reject"]
    res, _ = analyze_raw(signed_mail(from_dom="sub.sender.example"), dns, ALL_MODULES, TRUST)
    assert res["dmarc"].status == "permerror" and res["dmarc"].data["record_domain"] == "sub.sender.example"
    assert ("_dmarc.sender.example", "TXT") not in dns.queries     # no falling back


def test_key_dns_error_is_temperror_for_signature_and_dmarc(fake_spf):
    dns = dns_for_sender()
    broken = BrokenDns(dns.records, {"sel._domainkey.sender.example": "ERROR: NoNameservers"})
    raw = signed_mail().replace(b"[80.1.2.10]", b"[90.1.2.7]")     # SPF fails, DKIM alone decides
    res, _ = analyze_raw(raw, broken, ALL_MODULES, TRUST)
    assert res["dkim"].data["signatures"][0]["result"] == "temperror"
    assert res["dkim"].status == "temperror" and res["dmarc"].status == "temperror"
    # a missing key is no DNS error: fail
    del dns.records[("sel._domainkey.sender.example", "TXT")]
    res, _ = analyze_raw(raw, dns, ALL_MODULES, TRUST)
    assert res["dkim"].status == "fail" and res["dmarc"].status == "fail"


def test_enforced_policy():
    assert enforced({"p": "reject"}, "reject") == "reject"
    assert enforced({"p": "reject", "pct": "0"}, "reject") == "none"
    assert enforced({"p": "quarantine", "t": "y"}, "quarantine") == "none"
    assert enforced({"p": "none"}, "none") == "none"


# ---------------------------------------------------------------- guessed IP (K08)
def test_spf_on_guessed_ip_is_marked_and_does_not_confirm(fake_spf):
    res, _ = analyze_raw(signed_mail(tamper=True), dns_for_sender(), ALL_MODULES, [])
    assert res["spf"].data["boundary"].get("guess") is True
    assert res["dmarc"].status == "pass" and res["dmarc"].data["via"] == "spf_guess"
    assert "nur geschätzt" in res["dmarc"].summary
    # with a matching trust boundary the same mail is confirmed through SPF
    res, _ = analyze_raw(signed_mail(tamper=True), dns_for_sender(), ALL_MODULES, TRUST)
    assert res["dmarc"].data["via"] == "spf"

    m = msg(source="upload", delivered_at=None, auth_dmarc="pass", dmarc_via="spf_guess")
    assert not dmarc_ok(m.auth_dmarc, None, m.dmarc_via) and dmarc_ok("pass", "pass", "spf_guess")
    assert level_for_list(m) == "yellow" and level_for_list(m, strict=False) == "green"
    assert level_for_list(msg(auth_dmarc="pass", dmarc_via="spf_guess", auth_dmarc_delivery="pass")) == "green"


def test_guessed_ip_reason(factory):
    with factory() as s:
        v = verdict(s, msg(source="upload", delivered_at=None, auth_dmarc="pass", dmarc_via="spf_guess"),
                    [], pending=False)
        assert v.level == "yellow"
        assert v.reasons[0].text.startswith("Absender nicht sicher bestätigt")
        assert "hochgeladenen" in v.reasons[0].detail
        v = verdict(s, msg(auth_dmarc="pass", dmarc_via="spf_guess"), [], pending=False, strict=False)
        assert v.level == "green" and not any(r.level == "green" for r in v.reasons)


def test_spf_upgrade_keeps_result_but_reads_the_boundary_again(fake_spf):
    res, _ = analyze_raw(signed_mail(), dns_for_sender(), ALL_MODULES, [])
    old = res["spf"]
    stale = ModuleResult(old.status, old.summary, {**old.data, "boundary": {**old.data["boundary"], "guess": None}})
    res2, _ = analyze_raw(signed_mail(), dns_for_sender(), ["spf"], [], previous={"spf": stale})
    assert res2["spf"].status == old.status and res2["spf"].data["boundary"]["guess"] is True


# ---------------------------------------------------------------- traffic light texts
def test_fail_wording_follows_the_enforced_policy(factory):
    with factory() as s:
        v = verdict(s, msg(auth_dmarc="fail", dmarc_policy="reject"), [], pending=False)
        assert v.level == "red" and v.reasons[0].text.startswith("Absender nicht bestätigt: Weder ein gültiges Siegel")
        assert "verlangt, solche Mails abzuweisen" in v.reasons[0].detail
        v = verdict(s, msg(auth_dmarc="fail", dmarc_policy="none"), [], pending=False)
        assert v.level == "red" and "kann gefälscht sein" in v.reasons[0].detail
        assert "sehr wahrscheinlich" not in v.reasons[0].detail


def test_pass_detail_names_what_confirmed(factory):
    with factory() as s:
        for via, part in (("dkim", "Siegel (DKIM) von shop.example"), ("spf", "freigegeben (SPF)"),
                          ("both", "Siegel (DKIM) und freigegebener Server"), (None, "hat die Mail bestätigt")):
            v = verdict(s, msg(auth_dmarc="pass", dmarc_via=via), [], pending=False)
            assert v.level == "green" and v.reasons[0].text == "Absender bestätigt: Die Mail stammt von {org}."
            assert part in v.reasons[0].detail.format(org="shop.example"), via


def test_checked_long_after_delivery_without_provider_result_is_yellow(factory):
    late = msg(auth_dmarc="fail", dmarc_policy="reject", delivered_at=NOW - timedelta(days=60))
    assert level_for_list(late) == "yellow"
    with factory() as s:
        v = verdict(s, late, [], pending=False)
        assert v.level == "yellow" and v.reasons[0].text.startswith("Erst lange nach der Zustellung geprüft")
        assert v.reasons[0].params["days"] == 60
    # a few days are not "long after"; an upload has no known delivery time
    assert level_for_list(msg(auth_dmarc="fail", delivered_at=NOW - timedelta(days=10))) == "red"
    assert level_for_list(msg(auth_dmarc="fail", source="upload", delivered_at=None,
                              first_seen_at=NOW - timedelta(days=60))) == "red"
    # an analysis upgrade moves analyzed_at, not the time of the DKIM check (F1-30)
    upgraded = msg(auth_dmarc="fail", delivered_at=NOW - timedelta(days=60),
                   auth_checked_at=NOW - timedelta(days=60) + timedelta(minutes=5))
    assert level_for_list(upgraded) == "red" and not checked_late(upgraded)


def test_confirmed_at_delivery_also_for_no_record_and_dns_error(factory):
    for own in ("fail", "none", "temperror"):
        m = msg(auth_dmarc=own, auth_dmarc_delivery="pass")
        assert level_for_list(m) == "yellow" and level_for_list(m, strict=False) == "yellow", own
    with factory() as s:
        v = verdict(s, msg(auth_dmarc="none", auth_dmarc_delivery="pass"), [], pending=False)
        assert v.reasons[0].text == "Bei der Zustellung bestätigt, die eigene Prüfung weicht ab."
        v = verdict(s, msg(auth_dmarc="fail", auth_dmarc_delivery="pass",
                           delivered_at=NOW - timedelta(days=400)), [], pending=False)
        assert v.reasons[0].text == "Bei der Zustellung bestätigt, heute nicht mehr prüfbar."


def test_provider_fail_with_inconclusive_own_check_is_red(factory):
    for own in ("none", "temperror", "neutral"):
        assert level_for_list(msg(auth_dmarc=own, auth_dmarc_delivery="fail"), strict=False) == "red", own
    with factory() as s:
        v = verdict(s, msg(auth_dmarc="none", auth_dmarc_delivery="fail"), [], pending=False)
        assert v.level == "red" and "Dein Provider hat bei der Zustellung" in v.reasons[0].text


def test_dns_error_is_yellow_only_when_cautious(factory):
    m = msg(auth_dmarc="temperror")
    assert level_for_list(m) == "yellow" and level_for_list(m, strict=False) == "green"
    with factory() as s:
        v = verdict(s, m, [], pending=False)
        assert v.level == "yellow" and v.reasons[0].text.startswith("Nicht prüfbar: Das DNS des Absenders")
        assert verdict(s, m, [], pending=False, strict=False).level == "green"


# ---------------------------------------------------------------- contacts (K07)
def test_contact_changed_because_the_provider_disagrees(factory):
    with factory() as s:
        c = Contact(name="Anna", source="manual")
        c.addresses.append(ContactAddress(address="anna@example.org", expect_mode="learned", expect_dmarc="pass",
                                          deviation_count=0))
        s.add(c)
        m = Message(sha256="1" * 64, size=1, source="imap", from_addr="anna@example.org", from_name="Anna",
                    auth_dmarc="pass", auth_dmarc_delivery="fail", analysis_version=99,
                    delivered_at=NOW, analyzed_at=NOW, auth_checked_at=NOW)
        s.add(m)
        s.flush()
        s.add(AnalysisResult(message_id=m.id, module="dmarc", status="pass", created_at=NOW,
                             result={"dkim_aligned_domains": ["example.org"]}))
        s.flush()
        assert cs.check_message(s, m) == "changed"
        v = verdict(s, m, [], pending=False)
        texts = [r.text for r in v.reasons]
        assert "Mail von deinem Kontakt {name}, aber dein Provider hat den Absender bei der Zustellung " \
               "nicht bestätigt." in texts
        assert not any("anders signiert" in t for t in texts)


# ---------------------------------------------------------------- stored fields
def test_store_results_sets_policy_path_and_dkim_time(factory):
    with factory() as s:
        m = Message(sha256="2" * 64, size=1, source="imap")
        s.add(m)
        s.flush()
        earlier = NOW - timedelta(days=5)
        store_results(s, m, {"dkim": ModuleResult("pass", "", {"domains": ["shop.example"]}),
                             "dmarc": ModuleResult("pass", "", {"enforced_policy": "reject", "via": "dkim"})},
                      [], earlier)
        assert (m.dmarc_policy, m.dmarc_via, m.auth_checked_at) == ("reject", "dkim", earlier)
        # an upgrade without DKIM keeps the time of the DKIM check
        store_results(s, m, {"dmarc": ModuleResult("fail", "", {"enforced_policy": "none", "via": None})}, [], NOW)
        assert (m.dmarc_policy, m.dmarc_via, m.auth_checked_at) == ("none", None, earlier)
        assert m.analyzed_at == NOW
