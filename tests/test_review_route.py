"""Domain review 1.9, package 3: route, TLS, BIMI, uploads.

K18 (TLS only "recognisable", webmail over HTTPS counts), K19 (MTA-STS note
names the direction), K20 (provider names below the entry are the sender's),
K22 (no web fetches for senders known only from uploads), K23 (BIMI: policy of
a subdomain, no statement about other products).
"""
from __future__ import annotations

import datetime as dt

from mailanalyzer import bimilogo as bl
from mailanalyzer import netchecks
from mailanalyzer.analysis import analyze_raw
from mailanalyzer.analysis.received import parse_route
from mailanalyzer.config import ALL_MODULES, AppConfig
from mailanalyzer.dashboard import TLS_LABELS
from mailanalyzer.db import session_scope
from mailanalyzer.i18n import analysis, t
from mailanalyzer.models import AnalysisResult, Message
from mailanalyzer.web.cryptoweb import NOTES

from test_analysis import TRUST, FakeDns, dns_for_sender, fake_spf, signed_mail  # noqa: F401
from test_simple_view import client, upload  # noqa: F401

NOW = dt.datetime(2026, 12, 6, 12, 0, tzinfo=dt.timezone.utc)

PROVIDER_TOP = (
    b"Received: from mx1.provider.example (mx1.provider.example [10.0.0.5]) by store.provider.example "
    b"with LMTP; Mon, 03 Mar 2025 10:00:05 +0000\r\n"
    b"Received: from mail.sender.example (mail.sender.example [80.1.2.10]) by mx1.provider.example "
    b"with ESMTPS (version=TLS1_3 cipher=TLS_AES_256_GCM_SHA384) id abc; Mon, 03 Mar 2025 10:00:02 +0000\r\n")
FORGED = (
    b"Authentication-Results: mx1.provider.example; dkim=pass header.d=bank.example; "
    b"spf=pass smtp.mailfrom=bank.example; dmarc=pass header.from=bank.example\r\n"
    b"Received: from pc.bank.example ([192.0.2.7]) by mx2.provider.example with ESMTPS "
    b"(version=TLS1_3); Mon, 03 Mar 2025 09:59:00 +0000\r\n")
BODY = (b"From: Bank <service@bank.example>\r\nTo: bob@provider.example\r\nSubject: Konto\r\n"
        b"Date: Mon, 03 Mar 2025 09:58:00 +0000\r\nMessage-ID: <f@bank.example>\r\n\r\nHallo\r\n")


# ---------------------------------------------------------------- K20
def test_provider_names_below_the_entry_are_the_senders(fake_spf):  # noqa: F811
    res, _ = analyze_raw(PROVIDER_TOP + FORGED + BODY, FakeDns({}), ALL_MODULES, TRUST)
    hops = {h["index"]: h for h in res["received"].data["hops"]}
    assert res["received"].data["entry_index"] == 1
    assert hops[0]["provider"] and hops[1]["provider"]
    assert hops[2]["trusted_by"] and not hops[2]["provider"]       # mx2.provider.example, written by the sender
    view = res["auth_results"].data["provider"]
    assert view["trusted"] is False and view["below_entry"] is True and view["used"] == []
    assert view["authserv_id"] == "mx1.provider.example"


def test_the_used_result_header_is_named(fake_spf):  # noqa: F811
    res, _ = analyze_raw(signed_mail(), dns_for_sender(), ALL_MODULES, TRUST)
    view = res["auth_results"].data["provider"]
    assert view["trusted"] is True and view["used"] == [0] and "below_entry" not in view
    # a foreign authserv-id on top of an upload: not trusted, but not the provider's name either
    res, _ = analyze_raw(FORGED + BODY, FakeDns({}), ALL_MODULES, [])
    assert "below_entry" not in res["auth_results"].data["provider"]


def test_without_entry_only_the_unbroken_top_run_is_the_providers():
    from mailanalyzer.analysis.base import AnalysisContext
    from mailanalyzer.analysis.dns import RecordingDns
    from mailanalyzer.analysis.received import ReceivedModule
    from mailanalyzer.parsing import raw_headers
    raw = (b"Received: from a.provider.example ([10.0.0.1]) by b.provider.example with LMTP; "
           b"Mon, 03 Mar 2025 10:00:05 +0000\r\n"
           b"Received: from x.other.example ([10.9.9.9]) by gw.other.example with SMTP; "
           b"Mon, 03 Mar 2025 10:00:03 +0000\r\n"
           b"Received: from y ([192.0.2.1]) by mx9.provider.example with SMTP; Mon, 03 Mar 2025 10:00:01 +0000\r\n"
           + BODY)
    ctx = AnalysisContext(raw=raw, headers=raw_headers(raw), dns=RecordingDns(FakeDns({})), now=NOW,
                          trust_boundary=TRUST)
    res = ReceivedModule().run(ctx)
    flags = {h["by_host"]: h["provider"] for h in res.data["hops"]}
    assert flags == {"b.provider.example": True, "gw.other.example": False, "mx9.provider.example": False}


def test_report_and_compare_flag_an_untrusted_provider_result(client):  # noqa: F811
    a = upload(client, FORGED + BODY)
    b = upload(client, FORGED + BODY.replace(b"Konto", b"Konto 2").replace(b"<f@", b"<g@"))
    report = client.get(f"/messages/{a}/report").text
    assert "nicht in der Trust-Boundary – vom Absender fälschbar, nicht verwendet" in report
    compare = client.get(f"/compare?a={a}&b={b}").text
    assert "Provider-Ergebnis nicht in der Trust-Boundary" in compare


# ---------------------------------------------------------------- K18 / K19
def test_webmail_over_https_counts_as_tls():
    hops = parse_route([
        "from [192.0.2.1] by webmail.provider.example with HTTPS; Mon, 03 Mar 2025 10:00:00 +0000",
        "from [192.0.2.2] by webmail.provider.example with HTTP; Mon, 03 Mar 2025 10:00:00 +0000"])
    assert hops[0]["tls"] == "TLS (laut Protokoll)" and hops[1]["tls"] is None


def test_tls_words_say_what_is_visible():
    assert TLS_LABELS["none"] == "an keiner Station TLS erkennbar"
    assert t(TLS_LABELS["all"], "en") == "TLS recognisable at all stops"
    assert analysis("Zustellung 5 s, 2 öffentliche(r) Hop(s) ohne erkennbares TLS", "en") == \
        "delivery 5 s, 2 public hop(s) without recognisable TLS"
    note = NOTES["strict_but_plain"]
    assert "für Mail, die sie empfängt" in note and "trotzdem" not in note
    assert t(note, "en").startswith("The sender's domain requires TLS for mail it receives")


# ---------------------------------------------------------------- K22
def _mail(s, addr, source, summary=None, dmarc=None):
    m = Message(sha256=f"{addr}{source}".ljust(64, "0")[:64], size=1, source=source, from_addr=addr,
                date=NOW - dt.timedelta(days=1), subject="x", auth_dmarc=dmarc, auth_dmarc_delivery=dmarc,
                analysis_version=99)
    s.add(m)
    s.flush()
    if summary:
        s.add(AnalysisResult(message_id=m.id, module="e2e", status="info", summary=summary, result={}))
    return m


def test_no_web_fetches_for_senders_known_only_from_uploads(factory):
    with session_scope(factory) as s:
        _mail(s, "evil@upload-only.example", "upload", "OpenPGP, Signatur gültig", dmarc="pass")
        _mail(s, "news@mailbox.example", "imap", "OpenPGP, Signatur gültig", dmarc="pass")
    fetched = []

    def fetch(url, limit):
        fetched.append(url)
        raise netchecks.FetchError("HTTP 404")
    cfg = AppConfig(checks={"dane": False, "wkd": True})
    netchecks.refresh_domains(factory, cfg, FakeDns({}), NOW, fetch)
    netchecks.refresh_keys(factory, cfg, NOW, fetch)
    logos = []

    def loader(domain, dns, allow_without_cert, now):
        logos.append(domain)
        return bl.LogoResult("none", error="kein BIMI-Record")
    bl.refresh(factory, cfg, dns=object(), now=NOW, loader=loader)
    assert fetched and not any("upload-only" in u for u in fetched)
    assert any("mailbox.example" in u for u in fetched)
    assert logos == ["mailbox.example"]


# ---------------------------------------------------------------- K23
class _Dns:
    def __init__(self, records):
        self.records = records

    def txt(self, name):
        return self.records.get(name, []), None


def test_bimi_logo_of_a_subdomain_needs_the_subdomain_policy():
    def fetcher(url, limit):
        return b'<svg xmlns="http://www.w3.org/2000/svg" version="1.2" baseProfile="tiny-ps"><title>x</title></svg>'
    base = {"default._bimi.brand.example": ["v=BIMI1; l=https://brand.example/l.svg"]}
    weak_sub = _Dns({**base, "_dmarc.brand.example": ["v=DMARC1; p=reject; sp=none"]})
    assert bl.load_logo("news.brand.example", weak_sub, True, now=NOW, fetcher=fetcher).status == "none"
    strict_sub = _Dns({**base, "_dmarc.brand.example": ["v=DMARC1; p=none; sp=reject"]})
    logo = bl.load_logo("news.brand.example", strict_sub, True, now=NOW, fetcher=fetcher)
    assert (logo.status, logo.source) == ("ok", "self")


def test_bimi_summary_makes_no_statement_about_other_products(fake_spf):  # noqa: F811
    dns = dns_for_sender("v=DMARC1; p=reject")
    dns.records[("default._bimi.sender.example", "TXT")] = ["v=BIMI1; l=https://sender.example/l.svg"]
    res, _ = analyze_raw(signed_mail(), dns, ALL_MODULES, TRUST)
    assert res["bimi"].summary == ("Logo darf angezeigt werden ohne Zertifikat (VMC/CMC) – ob ein Logo erscheint, "
                                   "entscheidet das Mailprogramm des Empfängers")
    assert analysis(res["bimi"].summary, "en") == ("logo may be shown without certificate (VMC/CMC) – whether a logo "
                                                   "appears is up to the recipient's mail program")
    for old in ("Logo darf angezeigt werden ohne Zertifikat (Gmail/Apple zeigen dann kein Logo)",
                "Logo darf angezeigt werden ohne Zertifikat (große Postfachanbieter zeigen dann meist kein Logo)"):
        assert analysis(old) == res["bimi"].summary
