"""Regression tests for the findings of security review 6 (phase 1)."""
from __future__ import annotations

import time

import pytest

from mailanalyzer.analysis import analyze_raw
from mailanalyzer.analysis.received import parse_received
from mailanalyzer.config import ALL_MODULES
from mailanalyzer.verdict import level_for_list

from tests.test_analysis import TRUST, dns_for_sender, fake_spf  # noqa: F401
from tests.test_sr4_analysis import BODY, FAKE_AR, FAKE_RCV, RSPF, _stored

# ------------------------------------------------------------------ R6-01 (B6-01)
# The provider's hop as different MTAs write it; the spoof came from 90.1.2.7.
PROVIDER_HOPS = {
    "exim literal, no comment": "from [90.1.2.7]",
    "exim port + helo": "from [90.1.2.7]:54321 (helo=mail.attacker.example)",
    "communigate helo name": "from [90.1.2.7] (HELO mail.attacker.example)",
    "communigate helo literal": "from [90.1.2.7] (HELO [10.0.0.5])",
    "exim ident": "from [90.1.2.7] (ident=[10.0.0.5])",
    "exim helo + ident": "from [90.1.2.7] (helo=x.example ident=[10.0.0.5])",
    "qmail helo literal": "from unknown (HELO [10.0.0.5]) (90.1.2.7)",
    "qmail helo v6 literal": "from unknown (HELO [IPv6:fd00::5]) (90.1.2.7)",
    "qmail remoteinfo": "from unknown (HELO x.example) (user@90.1.2.7)",
    "exchange tab": "from [10.0.0.5]\t(90.1.2.7)",
    "sendmail ident": "from x.example ([10.0.0.5]@mail.attacker.example [90.1.2.7])",
    "postfix helo with spaces": "from a (mx2.provider.example [10.0.0.5]) (unknown [90.1.2.7])",
    "postfix helo with by": "from x by mx1.provider.example (unknown [90.1.2.7])",
    "postfix helo with from": "from x from [10.0.0.5] (unknown [90.1.2.7])",
    "postfix helo literal": "from [10.0.0.5] (unknown [90.1.2.7])",
    "exim helo literal": "from rdns.example ([90.1.2.7] helo=[10.0.0.5])",
}


def _mail(provider_from: str, below: str) -> bytes:
    hop = (f"Received: {provider_from} by mx1.provider.example (Postfix) with ESMTPS id AB12; "
           "Mon, 03 Mar 2025 10:00:02 +0000\r\n")
    return ("Return-Path: <service@sender.example>\r\n" + hop + below + BODY).encode()


@pytest.mark.parametrize("below", [FAKE_RCV, RSPF, FAKE_AR], ids=["rcv", "rspf", "ar"])
@pytest.mark.parametrize("name", list(PROVIDER_HOPS))
def test_no_provider_hop_layout_makes_a_spoof_green(fake_spf, name, below):  # noqa: F811
    res, _ = analyze_raw(_mail(PROVIDER_HOPS[name], below), dns_for_sender(), ALL_MODULES, TRUST)
    assert res["spf"].data["boundary"]["ip"] in ("90.1.2.7", None), name
    m = _stored(res)
    assert m.auth_dmarc_delivery != "pass"
    assert level_for_list(m) != "green", name


@pytest.mark.parametrize("value, ip, rdns", [
    ("from [85.10.20.30]:54321 (helo=mail.attacker.example) by mx", "85.10.20.30", None),
    ("from [85.10.20.30] (HELO [10.0.0.5]) by mx", "85.10.20.30", None),
    ("from [85.10.20.30] (ident=[10.0.0.5]) by mx", "85.10.20.30", None),
    ("from unknown (HELO [10.0.0.5]) (85.10.20.30) by mx", "85.10.20.30", None),
    ("from unknown (HELO x.example) (user@85.10.20.30) by mx", "85.10.20.30", None),
    ("from mail.attacker.example (2a01:4f8:1:2::3) by mx (10.1.1.1)", "2a01:4f8:1:2::3", None),
    ("from x.example ([10.0.0.5]@mail.attacker.example [85.10.20.30]) by mx", "85.10.20.30",
     "mail.attacker.example"),
    ("from a (mx2.provider.example [10.0.0.5]) (unknown [85.10.20.30]) by mx", "85.10.20.30", None),
    ("from helo.example (host.x.example [85.10.20.30] (may be forged)) by mx", "85.10.20.30", "host.x.example"),
    ("from mx.provider.example by imap.provider.example with LMTP", None, None),
])
def test_only_the_server_written_address_counts(value, ip, rdns):
    hop = parse_received(value + "; Mon, 03 Mar 2025 10:00:02 +0000")
    assert (hop["from_ip"], hop["from_rdns"]) == (ip, rdns)


def test_genuine_mail_behind_lmtp_still_finds_the_sender(fake_spf):  # noqa: F811
    lmtp = ("Received: from mx1.provider.example by imap.provider.example with LMTP id x; "
            "Mon, 03 Mar 2025 10:00:03 +0000\r\n")
    raw = _mail("from mail.sender.example (mail.sender.example [80.1.2.10])", "").decode()
    raw = raw.replace("Received:", lmtp + "Received:", 1)
    res, _ = analyze_raw(raw.encode(), dns_for_sender(), ALL_MODULES, TRUST)
    assert res["spf"].data["boundary"]["ip"] == "80.1.2.10"


# ------------------------------------------------------------------ R6-02 (C6-01)
def _real_depth(html: str, tag: str) -> int:
    """Depth of ``tag`` as the cleaner's HTML5 parser builds it."""
    import re

    import nh3
    out = nh3.clean(html, tags={tag}, strip_comments=True)
    d = top = 0
    for m in re.finditer(r"<(/?)[^\s>/]+", out):
        d += -1 if m.group(1) else 1
        top = max(top, d)
    return top


@pytest.mark.parametrize("letter", ["Ä", "Σ", "Д", "Ａ", "İ", "K"])   # last: KELVIN SIGN
def test_non_ascii_capitals_do_not_hide_nesting(letter):
    from mailanalyzer.htmldepth import MAX_DEPTH, flatten
    tag = "x" + letter
    for html in (f"<{tag}></{tag}>" * 60_000 + "t", f"<{tag}>" * 3_000 + "t"):
        start = time.perf_counter()
        out = flatten(html)
        assert time.perf_counter() - start < 5
        assert _real_depth(out, tag) <= MAX_DEPTH


def test_raw_text_end_ignores_unicode_case_folding():
    from mailanalyzer.htmldepth import flatten
    out = flatten("<style>p{}</ſtyle><p>Text</p>" + "<div>" * 300 + "x")
    assert "<p>Text</p>" not in out       # still inside the style element, as the parser reads it


# ------------------------------------------------------------------ R6-03 (C6-02)
@pytest.mark.parametrize("html", [
    "<p>" + ('<b title="' + "a" * 10_000 + '">') * 6 + "x" + "<p>x" * 4_000,
    "<i>" * 240 + ('<div title="' + "a" * 10_000 + '">') * 8 + "</i>" * 240,
    ('<b title="' + "a" * 30_000 + '">') * 30 + "<p>x" * 220,
    "<p>" + ('<b title="' + "a" * 1_500 + '">') * 6 + "x" + "<p>x" * 60_000,
], ids=["pending", "reopen-blocks", "few-tags", "short-attributes"])
def test_reopened_formatting_cannot_blow_up_the_page(html):
    from mailanalyzer import composehtml
    from mailanalyzer.web.sanitize import sanitize_html
    start = time.perf_counter()
    out = sanitize_html(html, {})[0]
    assert len(out) <= 4 * len(html) + 200_000
    try:
        assert len(composehtml.clean(html, limit=10**7)) <= 4 * len(html) + 200_000
    except composehtml.HtmlTooLarge:
        pass
    assert time.perf_counter() - start < 5
