from __future__ import annotations

from pathlib import Path

import dkim
import pytest

from mailanalyzer.analysis import MODULES, analyze_raw
from mailanalyzer.analysis import spfcheck
from mailanalyzer.analysis.dns import DnsClient
from mailanalyzer.analysis.received import parse_received
from mailanalyzer.analysis.authresults import parse_ar
from mailanalyzer.config import ALL_MODULES

DATA = Path(__file__).parent / "data"
PRIVKEY = (DATA / "dkim_test_key.pem").read_bytes()
PUBKEY = (DATA / "dkim_test_pub.b64").read_text().strip()
TRUST = ["*.provider.example"]


class FakeDns(DnsClient):
    def __init__(self, records: dict[tuple[str, str], list[str]]):
        super().__init__(timeout=1)
        self.records = {(k[0].lower(), k[1]): v for k, v in records.items()}
        self.queries: list[tuple[str, str]] = []

    def query(self, name, rtype):
        key = (name.lower().rstrip("."), rtype)
        self.queries.append(key)
        if key in self.records:
            return list(self.records[key]), None
        return [], "NXDOMAIN"


def dns_for_sender(dmarc="v=DMARC1; p=reject; adkim=r; aspf=r"):
    return FakeDns({
        ("sel._domainkey.sender.example", "TXT"): [f"v=DKIM1; k=rsa; p={PUBKEY}"],
        ("_dmarc.sender.example", "TXT"): [dmarc],
        ("sender.example", "TXT"): ["v=spf1 ip4:80.1.2.0/24 -all"],
        ("10.2.1.80.in-addr.arpa", "PTR"): ["mail.sender.example"],
        ("mail.sender.example", "A"): ["80.1.2.10"],
    })


def signed_mail(body: str = "Hallo Welt\r\n", tamper: bool = False, from_dom="sender.example",
                from_line: str | None = None) -> bytes:
    msg = (
        f"From: {from_line or f'Alice <alice@{from_dom}>'}\r\n"
        "To: bob@provider.example\r\n"
        "Subject: Test\r\n"
        "Date: Mon, 03 Mar 2025 10:00:00 +0000\r\n"
        "Message-ID: <t1@sender.example>\r\n"
        "\r\n" + body
    ).encode()
    sig = dkim.sign(msg, b"sel", b"sender.example", PRIVKEY,
                    include_headers=[b"from", b"to", b"subject", b"date"])
    if tamper:
        msg = msg.replace(b"Hallo Welt", b"Hallo Welt (geaendert)")
    delivery = (
        "Return-Path: <bounce@sender.example>\r\n"
        "Authentication-Results: mx1.provider.example; dkim=pass header.d=sender.example; "
        "spf=pass smtp.mailfrom=bounce@sender.example; dmarc=pass header.from=sender.example\r\n"
        "Received: from mx1.provider.example (mx1.provider.example [10.0.0.5]) by store.provider.example "
        "with LMTP; Mon, 03 Mar 2025 10:00:05 +0000\r\n"
        "Received: from mail.sender.example (mail.sender.example [80.1.2.10]) by mx1.provider.example "
        "with ESMTPS (version=TLS1_3 cipher=TLS_AES_256_GCM_SHA384) id abc for <bob@provider.example>; "
        "Mon, 03 Mar 2025 10:00:02 +0000\r\n"
    ).encode()
    return delivery + sig + msg


@pytest.fixture
def fake_spf(monkeypatch):
    calls = []

    def check2(i, s, h, timeout=20, querytime=20):
        calls.append((i, s, h))
        ok = i.startswith("80.1.2.")
        return ("pass" if ok else "fail"), "test"
    spfcheck._CACHE.clear()
    monkeypatch.setattr(spfcheck.spf, "check2", check2)
    return calls


def run(raw, dns, trust=TRUST):
    results, log = analyze_raw(raw, dns, ALL_MODULES, trust)
    return results, log


def test_registry_matches_config():
    assert list(MODULES) == ALL_MODULES


def test_valid_signature_full_pipeline(fake_spf):
    res, log = run(signed_mail(), dns_for_sender())
    assert res["dkim"].status == "pass"
    sig = res["dkim"].data["signatures"][0]
    assert sig["d"] == "sender.example" and sig["key"]["bits"] == 2048
    assert sig["key_lookup"]["name"] == "sel._domainkey.sender.example"
    assert res["spf"].status == "pass"
    b = res["spf"].data["boundary"]
    assert b["ip"] == "80.1.2.10"
    assert res["spf"].data["fcrdns"] is True
    assert fake_spf == [("80.1.2.10", "bounce@sender.example", "mail.sender.example")]
    assert res["dmarc"].status == "pass"
    assert res["dmarc"].data["dkim_aligned_domains"] == ["sender.example"]
    assert res["auth_results"].data["provider"]["dkim"] == "pass"
    assert res["auth_results"].data["provider"]["trusted"] is True
    assert res["arc"].status == "none"
    hops = res["received"].data["hops"]
    assert [h["by_host"] for h in hops] == ["mx1.provider.example", "store.provider.example"]
    assert hops[1]["delay"] == 3.0 and hops[0]["tls"] == "TLS1_3"
    assert any(l["name"] == "_dmarc.sender.example" for l in log)


def test_tampered_body_fails_with_body_hash_mismatch(fake_spf):
    res, _ = run(signed_mail(tamper=True), dns_for_sender())
    assert res["dkim"].status == "fail"
    assert res["dkim"].data["signatures"][0].get("body_hash_mismatch")
    assert res["dmarc"].status == "pass"  # still aligned via SPF


def test_missing_key_and_spf_fail_gives_dmarc_fail(fake_spf):
    dns = dns_for_sender()
    del dns.records[("sel._domainkey.sender.example", "TXT")]
    raw = signed_mail().replace(b"[80.1.2.10]", b"[90.1.2.7]")
    res, _ = run(raw, dns)
    assert res["dkim"].status == "fail"
    assert res["dkim"].data["signatures"][0]["key_lookup"]["error"] == "NXDOMAIN"
    assert res["spf"].status == "fail"
    assert res["dmarc"].status == "fail"
    assert res["dmarc"].data["effective_policy"] == "reject"


def test_unaligned_dkim_domain(fake_spf):
    raw = signed_mail(from_dom="other.example")
    dns = dns_for_sender()
    dns.records[("_dmarc.other.example", "TXT")] = ["v=DMARC1; p=quarantine"]
    res, _ = run(raw, dns)
    assert res["dkim"].status == "pass"
    assert res["dmarc"].status == "fail"  # signed by sender.example, From other.example
    assert res["dmarc"].data["dkim_aligned_domains"] == []


def test_boundary_without_trust_uses_heuristic(fake_spf):
    res, _ = run(signed_mail(), dns_for_sender(), trust=[])
    b = res["spf"].data["boundary"]
    assert b["method"] in ("Heuristik", "Authentication-Results")
    assert b["ip"] == "80.1.2.10"


def test_received_parser_edge_cases():
    h = parse_received("from [127.0.0.1] (helo=x) by localhost with esmtp; garbage date")
    assert h["from_ip"] == "127.0.0.1" and h["date"] is None and h["public_ip"] is False
    h = parse_received("by mx.example.org (Postfix, from userid 0) id 123; Tue, 4 Mar 2025 08:00:00 +0000")
    assert h["by_host"] == "mx.example.org" and h["from_ip"] is None


def test_ar_fallback_parser_on_garbage():
    r = parse_ar("mx.example; dkim=pass (((unbalanced spf=fail")
    assert r["authserv_id"] == "mx.example"
    assert {x["method"] for x in r["results"]} >= {"dkim"}


def test_garbage_message_does_not_crash(fake_spf):
    res, _ = run(b"\x00\xffno headers at all", FakeDns({}))
    assert set(res) == set(ALL_MODULES)
    assert all(r.status != "error" for r in res.values()), {k: v.summary for k, v in res.items()}


def test_lf_only_message_is_normalised(fake_spf):
    raw = signed_mail().replace(b"\r\n", b"\n")
    res, _ = run(raw, dns_for_sender())
    assert res["dkim"].status == "pass"


def test_headers_only_mail_is_not_a_dkim_failure(fake_spf):
    # a mail above max_message_mb: headers kept, the body replaced by a note
    head = signed_mail().split(b"\r\n\r\n", 1)[0]
    stub = head + b"\r\n\r\n[mail-analyzer: nur die Kopfzeilen]\r\n"
    res, _ = analyze_raw(stub, dns_for_sender(), ALL_MODULES, TRUST)
    assert res["dkim"].status == "fail"                          # without the mark: a false alarm
    res, _ = analyze_raw(stub, dns_for_sender(), ALL_MODULES, TRUST, truncated=True)
    assert res["dkim"].status == "neutral" and "nicht prüfbar" in res["dkim"].summary
    assert res["dmarc"].status == "pass"                         # SPF still aligns
    other_ip = stub.replace(b"[80.1.2.10]", b"[90.1.2.7]")
    res, _ = analyze_raw(other_ip, dns_for_sender(), ALL_MODULES, TRUST, truncated=True)
    assert res["spf"].status == "fail" and res["dmarc"].status == "neutral"   # unknown, not "fail"
