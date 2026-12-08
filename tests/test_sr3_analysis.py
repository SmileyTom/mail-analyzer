"""Regression tests for the analysis findings of security review 3 (phase L)."""
from __future__ import annotations

from mailanalyzer.analysis import analyze_raw
from mailanalyzer.config import ALL_MODULES
from mailanalyzer.parsing import parse_from, summarize

from tests.test_analysis import TRUST, dns_for_sender, fake_spf, signed_mail  # noqa: F401

SPOOF = "=?utf-8?q?service=40bank=2Eexample?= alice@sender.example"


def test_parse_from_reads_the_raw_line():
    f = parse_from(SPOOF)
    assert f.addr == "alice@sender.example" and f.problem
    assert parse_from('"PayPal" <service@paypal.example>').problem == ""
    assert parse_from("=?utf-8?b?UGF5UGFs?= <x@evil.example>").name == "PayPal"
    assert parse_from("a@x.example, b@y.example").addr == ""


def test_encoded_address_in_from_is_not_shown_as_sender(fake_spf):
    raw = signed_mail(from_line=SPOOF)
    s = summarize(raw)
    assert s.from_addr == "alice@sender.example"           # the address DMARC checks
    res, _ = analyze_raw(raw, dns_for_sender(), ALL_MODULES, TRUST)
    assert res["dkim"].status == "pass"
    assert res["dmarc"].status == "permerror"
    titles = [f["title"] for f in res["indicators"].data["findings"]]
    assert "Absenderzeile mehrdeutig" in titles


def test_provider_result_at_delivery_is_kept(factory, store, fake_spf):  # noqa: F811
    from sqlalchemy import select  # noqa: F401
    from mailanalyzer.analysis import AnalysisRunner
    from mailanalyzer.config import AppConfig
    from mailanalyzer.db import session_scope
    from mailanalyzer.models import Message
    raw = signed_mail()
    with session_scope(factory) as s:
        m = Message(sha256=store.put(raw), size=len(raw), source="upload", subject="x")
        s.add(m)
        s.flush()
        mid = m.id
    AnalysisRunner(AppConfig(accounts=[]), factory, store, dns_client=dns_for_sender()).analyze_message(mid)
    with factory() as s:
        # an upload has no trust boundary: the Authentication-Results inside are not the user's provider
        assert s.get(Message, mid).auth_dmarc_delivery is None


def test_trusted_provider_result_is_stored(fake_spf):  # noqa: F811
    from datetime import datetime, timezone
    from mailanalyzer.analysis import store_results
    from mailanalyzer.models import Message

    class S:   # store_results only replaces rows
        def add(self, _):
            pass

        def execute(self, _):
            pass
    m = Message(sha256="0" * 64, size=1)
    res, log = analyze_raw(signed_mail(), dns_for_sender(), ALL_MODULES, TRUST)
    store_results(S(), m, res, log, datetime.now(timezone.utc))
    assert m.auth_dmarc_delivery == "pass"


def _from_other_ip(extra: str) -> bytes:
    # the mail really came from 90.1.2.7 (not in the sender's SPF); the sender adds a header
    raw = signed_mail().replace(b"[80.1.2.10]", b"[90.1.2.7]")
    head, body = raw.split(b"\r\n\r\n", 1)
    return head + b"\r\n" + extra.encode() + b"\r\n\r\n" + body


def test_sender_written_received_spf_does_not_pick_the_ip(fake_spf):  # noqa: F811
    raw = _from_other_ip("Received-SPF: pass (sender.example) client-ip=80.1.2.10; "
                         "envelope-from=bounce@sender.example; helo=mail.sender.example")
    for trust in (TRUST, []):          # synced (with trust boundary) and uploaded
        res, _ = analyze_raw(raw, dns_for_sender(), ALL_MODULES, trust)
        assert res["spf"].data["boundary"]["ip"] == "90.1.2.7", trust
        assert res["spf"].status == "fail"


def test_sender_written_authentication_results_do_not_pick_the_ip(fake_spf):  # noqa: F811
    raw = _from_other_ip("Authentication-Results: mx1.provider.example; spf=pass "
                         "smtp.mailfrom=bounce@sender.example smtp.remote-ip=80.1.2.10")
    for trust in (TRUST, []):
        res, _ = analyze_raw(raw, dns_for_sender(), ALL_MODULES, trust)
        assert res["spf"].data["boundary"]["ip"] == "90.1.2.7", trust


def test_provider_received_spf_above_the_boundary_still_counts(fake_spf):  # noqa: F811
    raw = b"Received-SPF: pass client-ip=80.1.2.10; helo=mail.sender.example\r\n" + signed_mail()
    res, _ = analyze_raw(raw, dns_for_sender(), ALL_MODULES, TRUST)
    assert res["spf"].data["boundary"]["method"] == "Received-SPF"


def test_sender_written_dmarc_pass_is_not_the_providers_result(fake_spf):  # noqa: F811
    raw = signed_mail()
    head, body = raw.split(b"\r\n\r\n", 1)
    # drop the provider's own header, add one the sender wrote below the boundary hop
    head = b"\r\n".join(l for l in head.split(b"\r\n") if not l.startswith(b"Authentication-Results"))
    head += b"\r\nAuthentication-Results: mx1.provider.example; dmarc=pass header.from=sender.example"
    res, _ = analyze_raw(head + b"\r\n\r\n" + body, dns_for_sender(), ALL_MODULES, TRUST)
    assert res["auth_results"].data["provider"]["trusted"] is False


def _titles(res):
    return [f["title"] for f in res["indicators"].data["findings"]]


def test_dkim_l_with_appended_content_is_a_finding(fake_spf):  # noqa: F811
    import dkim as dkimpy
    from tests.test_analysis import PRIVKEY
    msg = (b"From: Alice <alice@sender.example>\r\nTo: bob@provider.example\r\nSubject: Test\r\n"
           b"Date: Mon, 03 Mar 2025 10:00:00 +0000\r\n\r\nHallo Welt\r\n")
    sig = dkimpy.sign(msg, b"sel", b"sender.example", PRIVKEY, include_headers=[b"from", b"subject"],
                      length=True)
    raw = signed_mail().split(b"DKIM-Signature")[0] + sig + msg + b"<a href='https://evil.example'>Jetzt</a>\r\n"
    res, _ = analyze_raw(raw, dns_for_sender(), ALL_MODULES, TRUST)
    assert res["dkim"].status == "pass"
    assert "Nicht signierter Inhalt angehängt (DKIM l=)" in _titles(res)
    clean, _ = analyze_raw(raw.rsplit(b"<a href", 1)[0], dns_for_sender(), ALL_MODULES, TRUST)
    assert "Nicht signierter Inhalt angehängt (DKIM l=)" not in _titles(clean)


def test_unsigned_second_subject_is_a_finding(fake_spf):  # noqa: F811
    raw = b"Subject: Dringend: Konto gesperrt\r\n" + signed_mail()
    res, _ = analyze_raw(raw, dns_for_sender(), ALL_MODULES, TRUST)
    assert res["dkim"].status == "pass"
    assert "Kopfzeile doppelt – angezeigter Wert nicht sicher signiert" in _titles(res)
    assert res["indicators"].status == "warn"


def test_normalisation_helpers():
    from mailanalyzer.textnorm import browser_host, skeleton, visible
    assert visible("www．example．com") == "www.example.com"
    assert visible("exam​ple.com") == "example.com" and visible("exam­ple.com") == "example.com"
    assert skeleton("ＰａｙＰａｌ") == "paypal" and skeleton("Рay​Рal") == "paypal"
    assert browser_host("https://login.example.net\\www.example.com/")[0] == "login.example.net"
    assert browser_host("https://login.example.net\\@www.example.com/")[0] == "login.example.net"
    assert browser_host(" https://www.exa\tmple.com./x")[0] == "www.example.com"


def _link_titles(html: str, from_="Shop <info@shop.example>"):
    raw = (f"From: {from_}\r\nTo: a@b.example\r\nSubject: x\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
           f"{html}\r\n").encode()
    res, _ = analyze_raw(raw, dns_for_sender(), ["indicators"], [])
    return _titles(res)


def test_link_text_tricks_are_seen():
    target = "https://login.example.net/x"
    for text in ("www.exam​ple.com", "www.exam&shy;ple.com", "www．example．com", "www.example.com.",
                 '<img alt="www.example.com" src="cid:x">'):
        assert "Angezeigter Link ≠ echtes Ziel" in _link_titles(f'<a href="{target}">{text}</a>'), text
    backslash = '<a href="https://login.example.net\\www.example.com/">https://www.example.com/</a>'
    assert "Angezeigter Link ≠ echtes Ziel" in _link_titles(backslash)
    css = ("<style>.x::after{content:'https://www.example.com/login'}</style>"
           f'<a class="x" href="{target}"></a>')
    assert "Linktext per CSS eingeblendet" in _link_titles(css)


def test_display_name_tricks_are_seen():
    for name in ("=?utf-8?q?service=40bank=2Eexample?=", "service＠bank.example"):
        titles = _link_titles("<p>x</p>", from_=f"{name} <x@evil.example>")
        assert "Anzeigename enthält eine andere E-Mail-Adresse" in titles, name


def test_brand_homoglyphs_and_lookalikes():
    from mailanalyzer.verdict import brand_lookalike, claimed_brand
    for name in ("ＰａｙＰａｌ", "Pay​Pal", "РayРal"):
        assert claimed_brand(name, "service@evil.example") == "PayPal", name
    assert claimed_brand("PayPal", "service@paypal-hilfe.example", True) is None
    assert brand_lookalike("PayPal", "service@paypal-hilfe.example", True) == "PayPal"
    assert brand_lookalike("PayPal", "service@paypal.com", True) is None
    assert brand_lookalike("Sparkasse KölnBonn", "info@sparkasse-koelnbonn.de", True) is None
    assert claimed_brand("Sparkasse KölnBonn", "info@sparkasse-koelnbonn.de", True) is None


def test_uploaded_headers_alone_are_not_a_forgery(factory, store, fake_spf):  # noqa: F811
    from mailanalyzer.analysis import AnalysisRunner
    from mailanalyzer.config import AppConfig
    from mailanalyzer.db import session_scope
    from mailanalyzer.models import Message
    head = signed_mail().split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"
    with session_scope(factory) as s:
        m = Message(sha256=store.put(head), size=len(head), source="upload", subject="x")
        s.add(m)
        s.flush()
        mid = m.id
    AnalysisRunner(AppConfig(accounts=[]), factory, store, dns_client=dns_for_sender()).analyze_message(mid)
    with factory() as s:
        m = s.get(Message, mid)
        assert m.auth_dkim == "neutral" and m.auth_dmarc == "pass"       # confirmed through SPF
