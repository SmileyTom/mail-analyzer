"""Domain review 1.9, package 4: translation and wording.

K24 (English interface: no German analysis texts, reason values translated),
K25 ("Einlieferung" is the entry at the provider, not a submission), K27 (one
definition of a known sender), K40 (sender line without a domain, no double
finding for several addresses).
"""
from __future__ import annotations

import ast
import itertools
import re
from pathlib import Path

import mailanalyzer
from mailanalyzer.analysis import analyze_raw
from mailanalyzer.help import term_for
from mailanalyzer.i18n import analysis, reason_params, t
from mailanalyzer.parsing import NO_DOMAIN, parse_from

from test_analysis import FakeDns
from test_simple_view import ORIGIN, PHISH, client, upload  # noqa: F401

SRC = Path(mailanalyzer.__file__).parent
GERMAN = re.compile(r"[äöüÄÖÜß]|\b(?:und|oder|nicht|kein|keine|ohne|mit|der|die|das|von|für|aus|bei|ist|wird|"
                    r"laut|Einlieferung|Übergabe|Adressen|Absenderzeile|prüfen|Ziel|Verzögerung|Zeitstempel)\b")
SAMPLES = ("2", "x.example", "5 min")       # a placeholder is a number, a host or a duration


def _fillings(node) -> list[str] | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        parts = [[v.value] if isinstance(v, ast.Constant) else list(SAMPLES) for v in node.values]
        if sum(len(p) > 1 for p in parts) > 4:
            return None
        return ["".join(c) for c in itertools.product(*parts)]
    return None


def _stored_texts():
    """(file:line, fillings, translate) for every text the analysis stores: module
    summaries, route notes, finding titles and details, SPF explanations, sender problems."""
    en = lambda x: analysis(x, "en")                      # noqa: E731
    title = lambda x: t(x, "en")                          # noqa: E731
    for f in sorted((SRC / "analysis").glob("*.py")) + [SRC / "parsing.py"]:
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            items = []
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                if name in ("ModuleResult", "add") and len(node.args) > 1:
                    items.append((node.args[1], en))
                elif name == "Finding":
                    items += [(a, how) for a, how in zip(node.args[2:4], (title, en))]
                items += [(k.value, en) for k in node.keywords if k.arg == "problem"]
            elif isinstance(node, ast.Dict):
                items += [(v, en) for k, v in zip(node.keys, node.values)
                          if isinstance(k, ast.Constant) and k.value in ("explanation", "note")]
            for arg, how in items:
                texts = _fillings(arg)
                if texts and any(GERMAN.search(x) for x in texts):
                    yield f"{f.name}:{node.lineno}", texts, how


def test_every_stored_analysis_text_has_an_english_form():
    gaps = [f"{where}: {texts[0]}" for where, texts, how in _stored_texts()
            if all(GERMAN.search(how(x)) for x in texts)]
    assert gaps == []


def test_reason_values_are_shown_in_english():
    params = {"detail": "angezeigt: www.bank.example · Ziel: evil.example",
              "expected": "DMARC bestanden · signiert von bank.example", "domain": "evil.example"}
    assert reason_params(params, "en") == {"detail": "shown: www.bank.example · target: evil.example",
                                           "expected": "DMARC passed · signed by bank.example",
                                           "domain": "evil.example"}
    assert reason_params(params, "de") == params


def test_simple_view_in_english_shows_the_detail_in_english(client):  # noqa: F811
    mid = upload(client, PHISH)
    client.post("/settings/view", headers=ORIGIN, data={"back": "/mail"})
    client.post("/settings", headers=ORIGIN, data={"layout": "three_column", "theme": "system", "density": "compact",
                                                   "page_size": "50", "language": "en"})
    pane = client.get(f"/messages/{mid}/pane").text
    assert "shown: www.paypal.com · target: paypa1-service.top" in pane
    assert "angezeigt: www.paypal.com" not in pane


# ---------------------------------------------------------------- K25
def test_einlieferung_is_the_entry_at_the_provider():
    assert analysis("Einlieferung ohne erkennbares TLS", "en") == "entry at the provider without recognisable TLS"
    assert analysis("Einlieferung: kein Reverse-DNS für 192.0.2.1 protokolliert", "en") == \
        "entry at the provider: no reverse DNS logged for 192.0.2.1"
    assert t("Einlieferung beim Provider", "en") == "Entry at the provider"


# ---------------------------------------------------------------- K27
def test_known_sender_has_one_definition():
    from mailanalyzer import verdict
    src = Path(verdict.__file__).read_text(encoding="utf-8")
    reason = "Du hast dieser Adresse schon geschrieben oder an mindestens zwei Tagen bestätigte Mails von ihr bekommen."
    assert reason in src and term_for(reason) == "known-sender"
    assert t(reason, "en") == ("You have written to this address before or received confirmed mail from it "
                               "on at least two days.")
    for lang in ("de", "en"):
        terms = (SRC / "help" / lang / "terms.yaml").read_text(encoding="utf-8")
        block = " ".join(terms.split("known-sender:")[1].split("\n\n")[0].split())
        assert ("zwei verschiedenen Tagen" if lang == "de" else "two different days") in block
        assert ("oder eine" if lang == "de" else "or one") not in block
    manual = " ".join((SRC.parents[1] / "docs" / "ANLEITUNG.md").read_text(encoding="utf-8").split())
    assert "an mindestens zwei verschiedenen Tagen bestätigte Mails" in manual


# ---------------------------------------------------------------- K40
def _sender_findings(from_line: str):
    raw = (f"From: {from_line}\r\nTo: a@b.example\r\nSubject: x\r\n\r\nHallo\r\n").encode()
    res, _ = analyze_raw(raw, FakeDns({}), ["indicators"], [])
    return [(f["level"], f["title"]) for f in res["indicators"].data["findings"] if f["area"] == "sender"]


def test_a_sender_line_without_domain_is_incomplete_not_forged():
    assert parse_from("root").problem == NO_DOMAIN
    assert _sender_findings("root") == [("warn", "Keine vollständige Absenderadresse")]
    assert t("Keine vollständige Absenderadresse", "en") == "No complete sender address"


def test_several_addresses_give_one_finding():
    assert _sender_findings("a@x.example, b@y.example") == [("high", "Absenderzeile mehrdeutig")]
    assert analysis("2 Adressen in der Absenderzeile: a@x.example, b@y.example", "en") == \
        "2 addresses in the sender line: a@x.example, b@y.example"
    assert analysis("Absender nicht eindeutig: 2 Adressen in der Absenderzeile", "en") == \
        "sender not unambiguous: 2 addresses in the sender line"


# ---------------------------------------------------------------- K37 – K39 links
def _ctx(html: str, from_dom: str = "shop-real.com", dmarc: str | None = None):
    import datetime as dt
    from mailanalyzer.analysis.base import AnalysisContext, ModuleResult
    from mailanalyzer.analysis.dns import RecordingDns
    from mailanalyzer.parsing import raw_headers
    raw = (f"From: Shop <info@{from_dom}>\r\nTo: a@b.example\r\nSubject: x\r\nMIME-Version: 1.0\r\n"
           f"Content-Type: text/html; charset=utf-8\r\n\r\n{html}\r\n").encode()
    ctx = AnalysisContext(raw=raw, headers=raw_headers(raw), dns=RecordingDns(FakeDns({})),
                          now=dt.datetime(2026, 12, 6, tzinfo=dt.timezone.utc), trust_boundary=[])
    if dmarc:
        ctx.results["dmarc"] = ModuleResult(dmarc, "", {"from_domain": from_dom})
    return ctx


def _links(html: str, **kw):
    from mailanalyzer.analysis.indicators import IndicatorsModule
    res = IndicatorsModule().run(_ctx(html, **kw))
    return [(f["level"], f["title"], f["detail"]) for f in res.data["findings"] if f["area"] == "link"], res.data


def test_an_ordinary_umlaut_domain_is_information_only():
    from mailanalyzer.analysis.indicators import brand_orgs
    from mailanalyzer.textnorm import idn_confusion
    assert idn_confusion("xn--bcher-kva.de", brand_orgs()) is None
    assert idn_confusion("münchen.de") is None and idn_confusion("пример.рф") is None
    assert idn_confusion("pаypal.com") == ("mixed", "pаypal")          # Cyrillic а among Latin letters
    assert idn_confusion("рарус.com") == ("whole", "papyc")            # all Cyrillic, reads as Latin
    assert idn_confusion("päypal.com", brand_orgs()) == ("like", "paypal.com")
    found, data = _links('<a href="https://bücher.de/x">Bücher</a> <a href="https://päypal.com/">hier</a>')
    assert ("info", "Domain mit Sonderzeichen", "xn--bcher-kva.de = bücher.de") in found
    assert ("warn", "Internationalisierte Domain (Punycode)",
            "xn--pypal-gra.com = päypal.com – sieht aus wie paypal.com") in found
    assert analysis("xn--pypal-gra.com = päypal.com – sieht aus wie paypal.com", "en") == \
        "xn--pypal-gra.com = päypal.com – looks like paypal.com"
    # an information is not a problem of the link
    assert [l["findings"] for l in data["links"]] == [[], ["Internationalisierte Domain (Punycode)"]]


SAFE = "https://eur01.safelinks.protection.outlook.com/?url={}&data=05%7C02&reserved=0"


def test_links_rewritten_by_a_mail_gateway_are_compared_with_their_target():
    from urllib.parse import quote
    from mailanalyzer.analysis.indicators import unwrap_protection
    assert unwrap_protection(SAFE.format(quote("https://www.shop-real.com/a?b=1", safe=""))) == \
        (True, "https://www.shop-real.com/a?b=1")
    assert unwrap_protection("https://urldefense.proofpoint.com/v2/url?u=https-3A__www.shop-2Dreal.com_x&d=D") == \
        (True, "https://www.shop-real.com/x")
    assert unwrap_protection("https://urldefense.com/v3/__https://www.shop-real.com/x__;!!AB!cd$") == \
        (True, "https://www.shop-real.com/x")
    assert unwrap_protection("https://safelinks.protection.outlook.com.evil.example/?url=https://a.example") == \
        (False, None)
    assert unwrap_protection(SAFE.format("javascript:alert(1)")) == (True, None)
    good = SAFE.format(quote("https://www.paypal.com/", safe=""))
    bad = SAFE.format(quote("https://login.evil-site.com/", safe=""))
    found, data = _links(f'<a href="{good}">www.paypal.com</a>')
    assert found == [] and data["links"][0]["original"] == "https://www.paypal.com/"
    found, _ = _links(f'<a href="{bad}">www.paypal.com</a>')
    assert found == [("high", "Angezeigter Link ≠ echtes Ziel", "angezeigt: www.paypal.com · Ziel: login.evil-site.com")]
    found, _ = _links('<a href="https://protect-eu.mimecast.com/s/AbCd?domain=paypal.com">www.paypal.com</a>')
    assert [lv for lv, *_ in found] == ["warn"] and "Link-Schutz eines Mail-Gateways" in found[0][2]


def test_click_tracking_behind_the_confirmed_sender_domain_is_a_hint():
    html = '<a href="https://trk.counter-service.com/c/123">www.shop-real.com</a>'
    assert [lv for lv, *_ in _links(html)[0]] == ["high"]                     # not confirmed: red as before
    found, _ = _links(html, dmarc="pass")
    assert found == [("warn", "Angezeigter Link ≠ echtes Ziel", "angezeigt: www.shop-real.com · Ziel: "
                      "trk.counter-service.com (Linktext nennt die bestätigte Absender-Domain, vermutlich Klick-Tracking)")]
    assert [lv for lv, *_ in _links(html, dmarc="fail")[0]] == ["high"]
    from mailanalyzer.verdict import _plain
    assert "typischer Trick" in _plain("Angezeigter Link ≠ echtes Ziel", "high")
    assert "meist harmlos" in _plain("Angezeigter Link ≠ echtes Ziel", "warn")


def test_link_check_page_names_the_target_behind_the_gateway(client):  # noqa: F811
    from urllib.parse import quote
    href = SAFE.format(quote("https://login.evil-site.com/", safe=""))
    raw = PHISH.replace(b"https://paypa1-service.top/login?x=1&amp;y=2", href.replace("&", "&amp;").encode())
    mid = upload(client, raw)
    page = client.get(f"/go?m={mid}&u={quote(href, safe='')}").text
    assert "führt aber zu login.evil-site.com" in page
    assert "Link-Schutz eines Mail-Gateways und führt dann zu login.evil-site.com" in page
