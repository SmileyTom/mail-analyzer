"""Domain review 1.9, package 5: brand detection and the admin's lists.

K29 (user domains of mailbox providers are no brand domains, system addresses),
K30 (short names as a whole word – as written where they are ordinary words or
the admin's own; a brand domain in the name counts; the local part alone is a hint), K31 (a
mailbox of this app), K32 (ELSTER instead of "Finanzamt"), K33 (naming scheme
of regional banks: a hint while the domain is new), K34 (more domains), K35
(neutral wording), K36 (two domains of one brand are no look-alikes), K55 (the
sender's own address in the name), K57 (admin overlay: domains, brands, system
addresses, exemptions).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from mailanalyzer import brands
from mailanalyzer.i18n import t
from mailanalyzer.models import Event, Message, Setting
from mailanalyzer.verdict import _BRAND_TEXTS, brand_check, level_for_list, same_brand

from test_simple_view import ORIGIN, client, upload  # noqa: F401


@pytest.fixture(autouse=True)
def _builtin_lists():
    brands.use(brands.build(None))
    yield
    brands.use(brands.build(None))


def kind(name, addr, ok=True):
    hit = brand_check(name, addr, ok)
    return hit.kind if hit else None


# ------------------------------------------------------------------ K29
def test_user_domains_of_mailbox_providers_are_no_brand_domains():
    assert kind("Google", "max@gmail.com") == "claimed"
    assert kind("GMX Team", "service@gmx.net") == "claimed"          # not a look-alike: anybody has an address there
    assert kind("WEB.DE", "keineantwortadresse@web.de") is None      # built-in system address
    assert kind("WEB.DE", "mailer-daemon@web.de") is None
    assert kind("WEB.DE Produktinfo", "info@produkte.web.de") is None  # subdomains of the provider count
    assert kind("Google", "noreply@google.com") is None


def test_system_addresses_only_on_user_domains():
    overlay, errors = brands.parse_form({"system": "news@gmx.net\nnews@shop.example"})
    assert overlay["system"] == ["news@gmx.net"]
    assert [m for m, _ in errors] == ["„{a}“: Systemadressen gibt es nur auf Postfach-Domains für Nutzer"]


# ------------------------------------------------------------------ K30
def test_short_names_count_only_as_written_and_as_a_whole_word():
    assert kind("Ups, das war knapp", "max@example.org", ok=False) is None
    assert kind("o2 trinken", "max@example.org", ok=False) is None
    assert kind("UPS", "info@versand.example", ok=False) == "claimed"
    assert kind("O2 Kunde", "info@versand.example", ok=False) == "claimed"
    assert kind("Finanz Start-Ups", "info@versand.example", ok=False) is None


@pytest.mark.parametrize("name", ["Gmx-Support", "gmx.de-Unterstützung", "DhL--# 1229", "DKВ", "DKВ.dе", "ո26.сom",
                                  "www.ups.com", "Ups.com", "Outlook.com Team"])
def test_short_names_in_other_spellings_and_brand_domains_in_the_name(name):
    """From real phishing: other cases of short names that are no ordinary word,
    look-alike capitals, and a domain of the brand in the display name."""
    assert kind(name, "info@versand.example", ok=False) == "claimed"


def test_look_alike_capitals_still_join_a_brand_name():
    assert kind("РауРаІ™", "info@shop.example") == "joined"          # Cyrillic, "PayPaI" + "TM"


def test_addresses_on_mailbox_domains_in_the_name_name_no_brand():
    assert kind("anna@gmx.de über Kleinanzeigen", "post@markt.example") is None
    assert kind("security@paypal.com", "info@versand.example", ok=False) == "claimed"


def test_own_short_brands_count_as_written():
    brands.use(brands.build({**brands.EMPTY, "custom": {"ABC": ["abc.example"]}}))
    assert kind("ABC", "info@versand.example", ok=False) == "claimed"
    assert kind("Abc", "info@versand.example", ok=False) is None


def test_the_local_part_alone_is_a_hint():
    assert kind("Max", "paypal-team@mail.example", ok=False) == "local"
    assert kind("Max", "ups-info@mail.example", ok=False) is None     # short names never in the local part
    m = SimpleNamespace(analysis_version=9, auth_dmarc="pass", auth_dmarc_delivery=None, content_risk=None,
                        contact_check=None, ai_verdict=None, from_name="Max", from_addr="paypal-team@mail.example",
                        own_sent=False, delivered_at=None, first_seen_at=None, source="imap")
    assert level_for_list(m, strict=False) == "yellow"


# ------------------------------------------------------------------ K31
def test_a_mailbox_of_this_app_naming_a_brand_is_a_hint():
    brands.use(brands.build(None, own=frozenset({"me@example.org"})))
    assert kind("PayPal Test", "me@example.org") == "own"
    assert kind("PayPal Test", "me@example.org", ok=False) == "claimed"   # unconfirmed: could be anybody
    assert kind("PayPal Test", "other@example.org") == "claimed"


# ------------------------------------------------------------------ K32 / K34
def test_new_and_changed_brand_domains():
    for name, addr in [("ELSTER", "noreply@elster.de"), ("Sparkasse", "info@haspa.de"),
                       ("Amazon Web Services", "aws@aws.com"), ("Kleinanzeigen", "noreply@kleinanzeigen.de"),
                       ("eBay Kleinanzeigen", "noreply@ebay-kleinanzeigen.de"), ("Hermes", "news@hermes.com"),
                       ("UPS", "mcinfo@upsemail.com"), ("Microsoft", "news@microsoftrewards.com")]:
        assert kind(name, addr) is None, (name, addr)
    assert "Finanzamt" not in brands.BUILTIN
    assert kind("Finanzamt", "info@steuer.example", ok=False) is None
    assert kind("ELSTER", "info@steuer.example", ok=False) == "claimed"
    assert kind("PayPal", "service@paypal.org") == "lookalike"


# ------------------------------------------------------------------ K33
def test_regional_bank_scheme_is_a_hint_while_the_domain_is_new():
    assert kind("Sparkasse KölnBonn", "info@sparkasse-koelnbonn.de") == "pattern"
    assert kind("Sparkasse KölnBonn", "info@sparkasse-koelnbonn.de", ok=False) == "claimed"
    assert kind("Sparkasse", "info@spk-musterstadt.de") == "pattern"
    assert kind("Volksbank", "info@voba-musterstadt.de") == "pattern"
    # a lure word next to the name is never the bank's scheme
    assert kind("Sparkasse", "info@sparkasse-sicherheit.de") == "lookalike"
    assert kind("Volksbank", "info@vr-sicherheit.de") == "claimed"
    m = SimpleNamespace(analysis_version=9, auth_dmarc="pass", auth_dmarc_delivery=None, content_risk=None,
                        contact_check=None, ai_verdict=None, from_name="Sparkasse KölnBonn",
                        from_addr="info@sparkasse-koelnbonn.de", own_sent=False, delivered_at=None,
                        first_seen_at=None, source="imap")
    assert level_for_list(m, strict=False) == "yellow"
    assert level_for_list(m, strict=False, known_orgs={"sparkasse-koelnbonn.de"}) == "green"


# ------------------------------------------------------------------ K35
def test_brand_texts_are_neutral_and_translated():
    for level, text, detail in _BRAND_TEXTS.values():
        for x in (text, detail):
            assert "gibt sich" not in x.lower() and "betrug" not in x.lower()
            assert t(x, "en") != x, x
    assert _BRAND_TEXTS["claimed"][0] == "red"
    assert {lv for k, (lv, _, _) in _BRAND_TEXTS.items() if k != "claimed"} == {"yellow"}


# ------------------------------------------------------------------ K36 / K55
def test_two_domains_of_one_brand_are_no_look_alikes():
    assert same_brand("amazon.de", "amazon.co.uk")
    assert same_brand("news.paypal.de", "paypal.com")
    assert not same_brand("paypal.com", "paypa1.com")


def test_the_senders_own_address_in_the_name_names_no_brand():
    assert kind("max@gmx.de", "max@gmx.de", ok=False) is None
    assert kind("web.de-Nutzer", "anna@web.de", ok=False) is None
    assert kind("Telekom Rechnung", "anna@web.de", ok=False) == "claimed"


# ------------------------------------------------------------------ K57: overlay
def test_form_is_checked_line_by_line():
    overlay, errors = brands.parse_form({
        "add": "PayPal: paypal-news.example, gmail.com\nUnbekannt: x.example\nohne Doppelpunkt",
        "off": "PayPal: nicht-eingebaut.example",
        "custom": "PayPal: x.example\nMusterbank: musterbank.example\nX: x.example",
        "disabled": "Netflix\nGibtsNicht",
        "system": "kein-at",
        "exempt": "intern.example, *.firma.example\nweb.de\nkaputt..example",
    })
    msgs = [m.format(**p) for m, p in errors]
    assert "PayPal: „gmail.com“ ist eine Postfach-Domain für Nutzer – dafür eine Systemadresse eintragen" in msgs
    assert "„Unbekannt“ ist keine eingebaute Marke" in msgs
    assert "„ohne Doppelpunkt“: Format „Marke: domain1, domain2“" in msgs
    assert "PayPal: „nicht-eingebaut.example“ ist keine eingebaute Domain der Marke" in msgs
    assert "„PayPal“ ist schon eingebaut – Domains dort ergänzen" in msgs
    assert "„X“: der Name ist zu kurz" in msgs
    assert "„GibtsNicht“ ist keine eingebaute Marke" in msgs
    assert "„kein-at“ ist keine gültige Adresse" in msgs
    assert "„web.de“ ist eine Postfach-Domain für Nutzer – dort kann jeder eine Adresse anlegen" in msgs
    assert "„kaputt..example“ ist keine gültige Domain" in msgs
    assert overlay["add"] == {"PayPal": ["paypal-news.example"]}
    assert overlay["custom"]["Musterbank"] == ["musterbank.example"]
    assert overlay["disabled"] == ["Netflix"]
    assert overlay["exempt"] == ["intern.example", "firma.example"]
    for m, p in errors:
        assert t(m, "en", **p) != m.format(**p), m


def test_overlay_changes_the_check_at_once():
    assert kind("PayPal", "news@paypal-news.example") == "lookalike"
    assert kind("Netflix", "info@streaming.example", ok=False) == "claimed"
    assert kind("Musterbank", "info@muster-bank.example", ok=False) is None
    overlay, errors = brands.parse_form({"add": "PayPal: paypal-news.example", "off": "Amazon: amazon.it",
                                         "disabled": "Netflix", "custom": "Musterbank: musterbank.example"})
    assert not errors
    brands.use(brands.build(overlay))       # clears the cached results
    assert kind("PayPal", "news@paypal-news.example") is None
    assert kind("PayPal", "news@sub.paypal-news.example") is None
    assert kind("Amazon", "news@amazon.it", ok=False) == "claimed"
    assert kind("Netflix", "info@streaming.example", ok=False) is None
    assert kind("Musterbank", "info@muster-bank.example", ok=False) == "claimed"
    assert kind("Musterbank", "info@musterbank.example", ok=False) is None
    tables = brands.current()
    assert tables.added == {"PayPal": ("paypal-news.example",)} and tables.off == {"Amazon": ("amazon.it",)}
    assert tables.disabled == ("Netflix",) and tables.custom == ("Musterbank",)


def test_system_address_from_the_overlay():
    assert kind("GMX", "news@gmx.net") == "claimed"
    overlay, _ = brands.parse_form({"system": "News@GMX.net"})
    brands.use(brands.build(overlay))
    assert kind("GMX", "news@gmx.net") is None
    assert kind("GMX", "other@gmx.net") == "claimed"


def test_exemption_only_for_a_confirmed_sender():
    overlay, _ = brands.parse_form({"exempt": "nas.example"})
    brands.use(brands.build(overlay))
    assert kind("UPS Status", "alert@nas.example") is None
    assert kind("UPS Status", "alert@box.nas.example") is None
    assert kind("UPS Status", "alert@nas.example", ok=False) == "claimed"
    assert kind("UPS Status", "alert@nas-example.example") == "claimed"


# ------------------------------------------------------------------ K57: admin page
def test_admin_page_saves_logs_and_applies(client):  # noqa: F811
    page = client.get("/settings/brands")
    assert page.status_code == 200 and "Marken-Erkennung" in page.text and "ELSTER" in page.text
    assert 'href="/settings/brands"' in client.get("/settings").text
    r = client.post("/settings/brands", headers=ORIGIN, follow_redirects=False,
                    data={"add": "PayPal: kaputt", "exempt": ""})
    assert r.status_code == 400 and "„kaputt“ ist keine gültige Domain" in r.text
    assert 'PayPal: kaputt' in r.text                       # the input stays
    with client.app.state.factory() as s:
        before = s.get(Setting, "config_version")
        before = before.value if before else None
        assert s.get(Setting, brands.SETTING_KEY) is None
    r = client.post("/settings/brands", headers=ORIGIN, follow_redirects=False,
                    data={"add": "PayPal: paypal-news.example", "exempt": "nas.example"})
    assert r.status_code == 303 and r.headers["location"] == "/settings/brands?saved=1"
    with client.app.state.factory() as s:
        row = s.get(Setting, brands.SETTING_KEY)
        assert row.value["add"] == {"PayPal": ["paypal-news.example"]} and row.value["exempt"] == ["nas.example"]
        ev = s.scalars(select(Event).where(Event.type == "brand_lists")).one()
        assert set(ev.details["changes"]) == {"add", "exempt"}
        assert s.get(Setting, "config_version").value != before
    assert kind("PayPal", "news@paypal-news.example") is None      # this process uses the new lists
    page = client.get("/settings/brands?saved=1").text
    assert "Gespeichert" in page and "paypal-news.example" in page and "nas.example" in page
    assert "Zuletzt geändert am" in page


def test_indicators_tab_notes_the_exemption(client):  # noqa: F811
    raw = ("From: UPS Status <alert@nas.example>\r\nTo: me@example.net\r\nSubject: Strom\r\n"
           "Message-ID: <u1@nas.example>\r\nDate: Mon, 03 Mar 2025 10:00:00 +0000\r\n"
           "Content-Type: text/plain\r\n\r\nBatterie\r\n").encode()
    mid = upload(client, raw)
    note = "Marken-Erkennung für diese Domain abgeschaltet"
    client.post("/settings/brands", headers=ORIGIN, data={"exempt": "nas.example"})
    assert note not in client.get(f"/messages/{mid}/pane?tab=indicators").text     # not confirmed
    with client.app.state.factory() as s:
        s.get(Message, mid).auth_dmarc = "pass"
        s.commit()
    assert note in client.get(f"/messages/{mid}/pane?tab=indicators").text
