"""Regression tests for the analysis findings of security review 4 (phase R)."""
from __future__ import annotations

from mailanalyzer.analysis import analyze_raw
from mailanalyzer.config import ALL_MODULES
from mailanalyzer.models import Message
from mailanalyzer.verdict import dmarc_ok, level_for_list

from tests.test_analysis import TRUST, dns_for_sender, fake_spf  # noqa: F401

# A spoofed sender.example mail (SPF ip4:80.1.2.0/24, DMARC p=reject, no DKIM) delivered
# from 90.1.2.7. The client says HELO mx2.provider.example – a name of the user's provider.
HOP = ("Received: from {helo} ({rdns} [90.1.2.7]) by mx1.provider.example (Postfix) with ESMTPS id AB12; "
       "Mon, 03 Mar 2025 10:00:02 +0000\r\n")
BODY = ("From: Bank Service <service@sender.example>\r\n"
        "To: bob@provider.example\r\n"
        "Subject: Konto\r\n"
        "Date: Mon, 03 Mar 2025 10:00:00 +0000\r\n"
        "Message-ID: <sr4@sender.example>\r\n"
        "\r\n"
        "Bitte Konto bestaetigen.\r\n")
RSPF = ("Received-SPF: pass (mx1.provider.example: domain of service@sender.example designates 80.1.2.10 "
        "as permitted sender) client-ip=80.1.2.10; envelope-from=<service@sender.example>; "
        "helo=mail.sender.example;\r\n")
FAKE_RCV = ("Received: from mail.sender.example (mail.sender.example [80.1.2.10]) by mx3.provider.example "
            "with ESMTPS id CD34; Mon, 03 Mar 2025 10:00:01 +0000\r\n")
FAKE_AR = ("Authentication-Results: mx1.provider.example; spf=pass smtp.mailfrom=sender.example "
           "smtp.remote-ip=80.1.2.10; dkim=none; dmarc=pass header.from=sender.example\r\n")
PROVIDER_FAIL = ("Authentication-Results: mx1.provider.example; spf=fail smtp.mailfrom=sender.example; "
                 "dkim=none; dmarc=fail (p=reject) header.from=sender.example\r\n")


def _mail(below: str, helo="mx2.provider.example", rdns="unknown", top="") -> bytes:
    return ("Return-Path: <service@sender.example>\r\n" + top + HOP.format(helo=helo, rdns=rdns)
            + below + BODY).encode()


CASES = {
    "B_helo_rspf": _mail(RSPF),
    "C_helo_fakercv": _mail(FAKE_RCV),
    "D_helo_ar": _mail(FAKE_AR),
    "F_provAR_fail_helo_ar": _mail(FAKE_AR, top=PROVIDER_FAIL),
    "G_provAR_fail_helo_rcv": _mail(FAKE_RCV, top=PROVIDER_FAIL),
    "A_rspf_below": _mail(RSPF, helo="mail.attacker.example"),
    "E_ar_below": _mail(FAKE_AR, helo="mail.attacker.example"),
}


def _stored(res) -> Message:
    from datetime import datetime, timezone
    from mailanalyzer.analysis import store_results

    class S:
        def add(self, _):
            pass

        def execute(self, _):
            pass
    m = Message(sha256="0" * 64, size=1, source="imap", from_addr="service@sender.example",
                from_name="Bank Service", analysis_version=99)
    store_results(S(), m, res, [], datetime.now(timezone.utc))
    return m


def test_helo_with_a_provider_name_does_not_move_the_boundary(fake_spf):  # noqa: F811
    for name, raw in CASES.items():
        res, _ = analyze_raw(raw, dns_for_sender(), ALL_MODULES, TRUST)
        assert res["spf"].data["boundary"]["ip"] == "90.1.2.7", name
        assert res["spf"].status == "fail", name
        assert res["dmarc"].status == "fail", name
        m = _stored(res)
        assert m.auth_dmarc_delivery != "pass", name      # the forged AR is not the provider's
        assert level_for_list(m) == "red", name


def test_provider_fail_is_kept_as_delivery_result(fake_spf):  # noqa: F811
    res, _ = analyze_raw(CASES["F_provAR_fail_helo_ar"], dns_for_sender(), ALL_MODULES, TRUST)
    assert _stored(res).auth_dmarc_delivery == "fail"


def test_provider_fail_is_never_green():
    from mailanalyzer import tenancy
    with tenancy.as_user(1):
        _never_green()


def _never_green():
    m = Message(sha256="0" * 64, size=1, source="imap", from_addr="a@sender.example",
                analysis_version=99, auth_dmarc="pass", auth_dmarc_delivery="fail")
    assert not dmarc_ok(m.auth_dmarc, m.auth_dmarc_delivery)
    assert level_for_list(m) == "yellow"
    assert level_for_list(m, strict=False) == "yellow"
    m.auth_dmarc_delivery = None
    assert level_for_list(m) == "green"


def test_contradicted_mail_does_not_make_a_known_sender(factory):
    from mailanalyzer.db import session_scope
    from mailanalyzer.verdict import is_known_sender
    with session_scope(factory) as s:
        for i in range(3):
            s.add(Message(sha256=f"{i:064d}", size=1, source="imap", from_addr="service@sender.example",
                          auth_dmarc="pass", auth_dmarc_delivery="fail"))
    with factory() as s:
        assert not is_known_sender(s, "service@sender.example")
    with session_scope(factory) as s:
        for i in range(3, 5):      # on two different days (SR6 B6-02)
            from datetime import datetime, timedelta, timezone
            s.add(Message(sha256=f"{i:064d}", size=1, source="imap", from_addr="service@sender.example",
                          auth_dmarc="pass", auth_dmarc_delivery="pass",
                          first_seen_at=datetime.now(timezone.utc) - timedelta(days=i)))
    with factory() as s:
        assert is_known_sender(s, "service@sender.example")


# ------------------------------------------------------------------ R4-08
def _dns_two():
    from tests.test_analysis import PUBKEY
    dns = dns_for_sender()
    dns.records[("sel._domainkey.other.example", "TXT")] = [f"v=DKIM1; k=rsa; p={PUBKEY}"]
    return dns


def _resign(raw: bytes, headers: list[bytes]) -> bytes:
    """The attacker adds a valid signature of his own domain over everything."""
    import dkim as dkimpy
    from tests.test_analysis import PRIVKEY
    head, body = raw.split(b"\r\n\r\n", 1)
    lines = head.split(b"\r\n")
    cut = max(i for i, l in enumerate(lines) if l.startswith(b"Received:")) + 1
    delivery, msg = b"\r\n".join(lines[:cut]) + b"\r\n", b"\r\n".join(lines[cut:]) + b"\r\n\r\n" + body
    sig = dkimpy.sign(msg, b"sel", b"other.example", PRIVKEY, include_headers=headers)
    return delivery + sig + msg


def _titles(res):
    return [f["title"] for f in res["indicators"].data["findings"]]


def test_own_signature_does_not_hide_dkim_l(fake_spf):  # noqa: F811
    import dkim as dkimpy
    from tests.test_analysis import PRIVKEY, signed_mail
    msg = (b"From: Alice <alice@sender.example>\r\nTo: bob@provider.example\r\nSubject: Test\r\n"
           b"Date: Mon, 03 Mar 2025 10:00:00 +0000\r\n\r\nHallo Welt\r\n")
    sig = dkimpy.sign(msg, b"sel", b"sender.example", PRIVKEY, include_headers=[b"from", b"subject"],
                      length=True)
    raw = signed_mail().split(b"DKIM-Signature")[0] + sig + msg + b"Neue Bankverbindung: pay.attacker.example\r\n"
    raw = _resign(raw, [b"from", b"subject"])
    res, _ = analyze_raw(raw, _dns_two(), ALL_MODULES, TRUST)
    assert [s["result"] for s in res["dkim"].data["signatures"]] == ["pass", "pass"]
    assert "Nicht signierter Inhalt angehängt (DKIM l=)" in _titles(res)


def test_own_signature_does_not_hide_a_second_subject(fake_spf):  # noqa: F811
    from tests.test_analysis import signed_mail
    raw = b"Subject: Ihr Konto wird geloescht\r\n" + signed_mail()
    head, body = raw.split(b"\r\n\r\n", 1)
    # move the forged subject below the delivery headers so the attacker's signature covers it
    lines = [l for l in head.split(b"\r\n") if not l.startswith(b"Subject: Ihr Konto")]
    cut = max(i for i, l in enumerate(lines) if l.startswith(b"Received:")) + 1
    lines.insert(cut, b"Subject: Ihr Konto wird geloescht")
    raw = _resign(b"\r\n".join(lines) + b"\r\n\r\n" + body, [b"subject", b"subject", b"subject", b"from"])
    res, _ = analyze_raw(raw, _dns_two(), ALL_MODULES, TRUST)
    assert all(s["result"] == "pass" for s in res["dkim"].data["signatures"])
    assert "Kopfzeile doppelt – angezeigter Wert nicht sicher signiert" in _titles(res)


# ------------------------------------------------------------------ R4-12
def _headers_only(raw: bytes):
    head = raw.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"
    return analyze_raw(head, dns_for_sender(), ALL_MODULES, TRUST, truncated=True)[0]


def test_headers_only_checks_the_signature_over_the_headers(fake_spf):  # noqa: F811
    from tests.test_analysis import signed_mail
    raw = signed_mail().replace(b"[80.1.2.10]", b"[90.1.2.7]")      # SPF fails, only DKIM can help
    res = _headers_only(raw)
    assert res["dkim"].status == "neutral" and res["dkim"].data["header_ok_domains"] == ["sender.example"]
    assert res["dmarc"].status == "neutral"
    bogus = raw.replace(b"Subject: Test", b"Subject: Konto gesperrt")    # header changed after signing
    res = _headers_only(bogus)
    assert res["dkim"].status == "fail" and res["dmarc"].status == "fail"
    head, body = raw.split(b"\r\n\r\n", 1)
    made_up = b"\r\n".join(l for l in head.split(b"\r\n") if not l.startswith((b"DKIM-Signature", b"\t", b" ")))
    made_up += (b"\r\nDKIM-Signature: v=1; a=rsa-sha256; d=sender.example; s=sel; h=from:subject; "
                b"bh=AAAA; b=AAAA")
    res = _headers_only(made_up + b"\r\n\r\n" + body)
    assert res["dkim"].status == "fail" and res["dmarc"].status == "fail"


# ------------------------------------------------------------------ R4-13
def test_report_header_text_never_contains_the_body():
    from mailanalyzer.parsing import parsed_header_text
    head = b"From: a@b.example\r\nSubject: Hallo\r\n weiter\r\nTo: c@d.example"
    for sep in (b"\r\n\r\n", b"\r\n", b"\r\n \r\n", b"\r\n\x00\r\n", b"\r\n\x0c\r\n", b"\n\n", b"\r\r",
                b"\n\r\n", b"\r\n\n"):
        out = parsed_header_text(head + sep + b"SECRET-BODY-LINE geheime Kontonummer\r\n")
        assert "SECRET" not in out and "To: c@d.example" in out, sep
    assert parsed_header_text("Subject: Grüße\r\n\r\nx".encode()) == "Subject: Grüße"


# ------------------------------------------------------------------ R4-07
def test_brand_tricks_with_invisible_and_look_alike_letters():
    from mailanalyzer.verdict import claimed_brand
    for name in ("Pay͏Pal", "Pay️Pal", "Pay឴Pal", "Pay᠋Pal", "PayPaI", "ꓑayꓑal",
                 "PɑyPɑl", "Pay Pal", "P.a.y.P.a.l", "PàyPal", "ᏢayPal"):
        assert claimed_brand(name, "info@pass.example", True) == "PayPal", name
    assert claimed_brand("Amazօn", "info@pass.example", True) == "Amazon"
    assert claimed_brand("Amaz0n Kundenservice", "info@pass.example", True) == "Amazon"
    assert claimed_brand("Spark͏asse", "info@pass.example", True) == "Sparkasse"
    for name in ("Stadtwerke 02/2026", "Termin 1.1.", "Anna Schmidt", "Gogle Fan", "Paypalmer"):
        assert claimed_brand(name, "info@pass.example", True) is None, name


def _link_titles(html: str, from_="Bank <service@bank.example>"):
    raw = (f"From: {from_}\r\nTo: bob@provider.example\r\nSubject: x\r\n"
           "MIME-Version: 1.0\r\nContent-Type: text/html; charset=utf-8\r\n\r\n" + html).encode()
    res, _ = analyze_raw(raw, dns_for_sender(), ["received", "indicators"], [])
    return {f["title"]: f["level"] for f in res["indicators"].data["findings"]}


def test_link_text_tricks_of_review_4():
    shown = "Angezeigter Link ≠ echtes Ziel"
    target = "https://login.example.net/x"
    for text in ("https://www.exam͏ple.com/login", "https://www.exam️ple.com/login",
                 "https://www.example.com/login?user=victim@rcpt.example",
                 "www.example.com (Hilfe: support@example.com)", "www。example。com",
                 "https://www.example.com<span style='display:none'>.login.example.net</span>",
                 "<bdo dir='rtl'>moc.elpmaxe.www</bdo>", "&#x202E;moc.elpmaxe.www"):
        assert _link_titles(f"<a href='{target}'>{text}</a>").get(shown) == "high", text
    assert "Richtungszeichen im Linktext" in _link_titles(f"<a href='{target}'>&#x202E;moc.elpmaxe.www</a>")
    assert _link_titles(f"<a href='{target}'>kontakt@example.com</a>").get(shown) is None


def test_css_link_text_with_escapes_concatenation_and_attr():
    css = "Linktext per CSS eingeblendet"
    for style, attrs in ((r"content:'https:\2f\2fwww.example.com\2flogin'", ""),
                         ("content:'https://www.exa' 'mple.com/login'", ""),
                         ('content:"www.example.com"', ""),
                         ("content:attr(data-u)", " data-u='https://www.example.com/login'")):
        html = f"<style>.y::after{{{style}}}</style><a class=y{attrs} href='https://login.example.net/w'></a>"
        assert _link_titles(html).get(css) == "high", style
    # text the link really goes to: only a hint
    html = "<style>.y::after{content:'www.example.net'}</style><a class=y href='https://login.example.net/'></a>"
    assert _link_titles(html).get(css) == "warn"


def test_numeric_hosts_are_ip_links():
    from mailanalyzer.textnorm import whatwg_ipv4
    assert whatwg_ipv4("3232235777") == whatwg_ipv4("0xc0a80101") == whatwg_ipv4("0300.0250.1.1") == "192.168.1.1"
    assert whatwg_ipv4("www.example.com") is None and whatwg_ipv4("08.1.1.1") is None
    for href in ("https://3232235777/", "https://0xC0A80101/"):
        assert "Link auf eine IP-Adresse statt Domain" in _link_titles(f"<a href='{href}'>klick</a>")


def test_display_name_with_invisible_address_and_domain():
    titles = _link_titles("<p>x</p>", from_="\"service@ba͏nk.example\" <info@pass.example>")
    assert "Anzeigename enthält eine andere E-Mail-Adresse" in titles
    titles = _link_titles("<p>x</p>", from_="\"amazon.de Kundenservice\" <info@pass.example>")
    assert "Anzeigename nennt eine fremde Domain" in titles


def test_upgrade_keeps_the_spf_result_for_the_same_ip(factory, store, fake_spf):  # noqa: F811
    from sqlalchemy import select
    from mailanalyzer.analysis import AnalysisRunner
    from mailanalyzer.config import AppConfig
    from mailanalyzer.db import session_scope
    from mailanalyzer.models import AnalysisResult
    from tests.test_analysis import signed_mail
    raw = signed_mail()
    old = {"boundary": {"ip": "80.1.2.10"}, "domain": "sender.example"}
    with session_scope(factory) as s:
        m = Message(sha256=store.put(raw), size=len(raw), source="upload", analysis_version=4, subject="x")
        s.add(m)
        s.flush()
        s.add(AnalysisResult(message_id=m.id, module="spf", status="softfail", summary="at the time", result=old))
        mid = m.id
    AnalysisRunner(AppConfig(accounts=[]), factory, store, dns_client=dns_for_sender()).analyze_message(mid)
    with factory() as s:
        spf = s.scalars(select(AnalysisResult).where(AnalysisResult.message_id == mid, AnalysisResult.module == "spf")
                        .order_by(AnalysisResult.id.desc())).first()
        assert spf.status == "softfail" and spf.summary == "at the time"
