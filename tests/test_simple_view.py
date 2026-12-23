"""Phase 6e: simple view – traffic light, real sender, plain language, link check."""

from __future__ import annotations

import re
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from mailanalyzer.config import AppConfig
from mailanalyzer.models import Message
from mailanalyzer.verdict import claimed_brand, level_for_list, verdict

# these functions run inside a web request (for a user) in the app
pytestmark = pytest.mark.usefixtures("as_admin")

ORIGIN = {"origin": "http://testserver"}

PHISH = (
    "From: PayPal Service <konto@paypa1-service.top>\r\n"
    "To: me@example.net\r\nSubject: Konto gesperrt\r\nMessage-ID: <p1@paypa1-service.top>\r\n"
    "Date: Mon, 03 Mar 2025 10:00:00 +0000\r\nMIME-Version: 1.0\r\n"
    "Content-Type: text/html; charset=utf-8\r\n\r\n"
    '<p>Bitte bestätigen: <a href="https://paypa1-service.top/login?x=1&amp;y=2">www.paypal.com</a></p>\r\n'
).encode()


def msg(**kw) -> Message:
    base = dict(id=1, sha256="0" * 64, size=1, source="upload", analysis_version=99,
                from_name=None, from_addr=None, auth_dmarc=None, content_risk=None)
    base.update(kw)
    return Message(**base)


def test_claimed_brand():
    assert claimed_brand("PayPal Service", "konto@paypa1-service.top") == "PayPal"
    assert claimed_brand("PayPal", "service@paypal.de") is None
    assert claimed_brand("Max", "paypal-team@mail.ru") is None      # only the address names it: yellow (K30)
    assert claimed_brand("Dipl.-Ing. Meier", "m@meier.de") is None
    # regional banks: authenticated own domain that carries the name
    assert claimed_brand("Sparkasse KölnBonn", "info@sparkasse-koelnbonn.de", dmarc_pass=True) is None
    assert claimed_brand("Sparkasse KölnBonn", "info@sparkasse-koelnbonn.de") == "Sparkasse"
    assert claimed_brand("Sparkasse", "x@spk-sicherheit.com", dmarc_pass=True) == "Sparkasse"


def test_level_for_list():
    assert level_for_list(msg(analysis_version=0)) == "grey"
    assert level_for_list(msg(auth_dmarc="pass", content_risk="ok", from_addr="a@x.de")) == "green"
    assert level_for_list(msg(auth_dmarc="none", content_risk="ok", from_addr="a@x.de")) == "yellow"
    assert level_for_list(msg(auth_dmarc="none", content_risk="ok", from_addr="a@x.de"), strict=False) == "green"
    assert level_for_list(msg(auth_dmarc="fail", from_addr="a@x.de")) == "red"
    assert level_for_list(msg(auth_dmarc="pass", content_risk="high", from_addr="a@x.de")) == "red"
    assert level_for_list(msg(auth_dmarc="pass", from_name="PayPal", from_addr="a@x.de")) == "red"


def test_verdict_reasons(factory):
    with factory() as s:
        v = verdict(s, msg(from_name="PayPal Service", from_addr="konto@paypa1-service.top", auth_dmarc="pass"),
                    [{"level": "high", "title": "Angezeigter Link ≠ echtes Ziel", "detail": "x"},
                     {"level": "info", "title": "egal"}], pending=False)
        assert v.level == "red" and v.impersonates == "PayPal" and v.sender_domain == "paypa1-service.top"
        texts = [r.text for r in v.reasons]
        assert texts[0].startswith("Der Absendername nennt {brand}")
        assert any("Link zeigt eine andere Adresse" in t for t in texts)
        assert not any(t == "egal" for t in texts)
        ok = verdict(s, msg(from_name="Shop", from_addr="news@shop.de", auth_dmarc="pass"), [], pending=False)
        assert ok.level == "green" and ok.reasons[0].text.startswith("Absender bestätigt")
        unsure = verdict(s, msg(from_addr="a@b.de", auth_dmarc="none"), [], pending=False)
        assert unsure.level == "yellow"
        assert verdict(s, msg(from_addr="a@b.de", auth_dmarc="none"), [], pending=False, strict=False).level == "green"
        assert verdict(s, msg(from_addr="a@b.de", analysis_version=0), [], pending=True).level == "grey"


@pytest.fixture
def client(tmp_path, monkeypatch):
    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    from test_analysis import FakeDns
    with TestClient(webapp.app) as c:
        webapp.app.state.runner.dns = FakeDns({})
        yield c


def upload(c, raw: bytes) -> int:
    r = c.post("/upload", headers={**ORIGIN, "accept": "application/json"},
               files=[("files", ("p.eml", raw, "message/rfc822"))])
    return int(r.json()["url"].split("msg=")[1].split("&")[0])


def test_simple_view_in_pane_and_list(client):
    mid = upload(client, PHISH)
    expert = client.get(f"/messages/{mid}/pane").text
    assert "Absenderadresse:" not in expert and 'class="verdict' not in expert
    client.post("/settings/view", headers=ORIGIN, data={"back": "/mail"})
    pane = client.get(f"/messages/{mid}/pane").text
    assert "Wahrscheinlich Betrug" in pane and "Absenderadresse:" in pane
    assert ("Der Absendername nennt PayPal – die Adresse gehört aber zu paypa1-service.top, keiner bekannten "
            "Domain von PayPal.") in pane
    assert "Technische Details anzeigen" in pane and 'data-tab="headers"' not in pane
    assert f'src="/messages/{mid}/body"' in pane and "allow-popups-to-escape-sandbox" in pane
    assert "Mail hierher ziehen" in client.get("/mail?view=uploads").text
    listing = client.get("/mail?view=uploads").text
    assert 'class="light l-red"' in listing
    # not by colour alone: a text alternative for screen readers (SR6 E6-05)
    assert 'class="light l-red" role="img" aria-label="Wahrscheinlich Betrug"' in listing
    # technical tabs still reachable on request
    assert 'data-tab="headers"' in client.get(f"/messages/{mid}/pane?tab=indicators").text
    # English
    client.post("/settings", headers=ORIGIN, data={"layout": "three_column", "theme": "system", "density": "compact",
                                                   "page_size": "50", "language": "en"})
    assert "Probably fraud" in client.get(f"/messages/{mid}/pane").text
    assert ("The sender name says PayPal – but the address belongs to paypa1-service.top, none of the known "
            "domains of PayPal.") in client.get(f"/messages/{mid}/pane").text


def test_link_check_page(client):
    mid = upload(client, PHISH)
    # expert view: links stay inert, no rewriting
    assert "/go?" not in client.get(f"/messages/{mid}/body").text
    client.post("/settings/view", headers=ORIGIN, data={"back": "/mail"})
    body = client.get(f"/messages/{mid}/body").text
    href = re.search(r'href="(/go\?[^"]+)"', body).group(1).replace("&amp;", "&")
    assert 'target="_blank"' not in body and '<base target="_self">' in body
    page = client.get(href)
    assert page.status_code == 200 and "frame-ancestors 'self'" in page.headers["content-security-policy"]
    assert "paypa1-service.top" in page.text and "Trotzdem öffnen" in page.text
    assert "Der Link zeigt „www.paypal.com“ an, führt aber zu paypa1-service.top." in page.text
    assert 'href="https://paypa1-service.top/login?x=1&amp;y=2" target="_blank" rel="noopener noreferrer"' in page.text
    # a link that is not in the mail is never offered (no open redirect)
    other = client.get(f"/go?m={mid}&u=" + quote("https://elsewhere.example/", safe=""))
    assert "steht nicht in der Mail" in other.text and "Seite öffnen" not in other.text


def test_view_settings_saved(client):
    data = {"layout": "three_column", "theme": "system", "density": "compact", "page_size": "50",
            "view": "simple", "simple_traffic_light": "on", "simple_explanations": "on",
            "simple_strict": "", "light_in_expert": "on"}
    client.post("/settings", headers=ORIGIN, data=data)
    with client.app.state.factory() as s:
        from mailanalyzer.settings import effective_ui
        ui = effective_ui(s, client.app.state.config)
    assert ui.view == "simple" and ui.simple_traffic_light and not ui.link_contacts_direct and not ui.expert_links_off
    assert not ui.simple_strict and ui.light_in_expert
    page = client.get("/settings").text
    assert 'name="view" value="simple" checked' in page


def test_dmarc_fail_is_only_yellow_when_the_provider_confirmed_it(factory):
    # the Date header is written by the sender – a backdated one must not soften "fail" (R3-03)
    from datetime import datetime, timedelta, timezone
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    confirmed = msg(from_addr="a@shop.example", auth_dmarc="fail", auth_dmarc_delivery="pass",
                    content_risk="ok", date=now - timedelta(days=900), analyzed_at=now)
    backdated = msg(from_addr="a@shop.example", auth_dmarc="fail", content_risk="ok",
                    date=now - timedelta(days=900), analyzed_at=now, dkim_domains=" shop.example ")
    failed = msg(from_addr="a@shop.example", auth_dmarc="fail", auth_dmarc_delivery="fail",
                 content_risk="ok", date=now - timedelta(days=900), analyzed_at=now)
    assert level_for_list(confirmed) == "yellow"
    assert level_for_list(backdated) == "red" and level_for_list(failed) == "red"
    with factory() as s:
        v = verdict(s, confirmed, [], pending=False)
        assert v.level == "yellow" and v.reasons[0].text.startswith("Bei der Zustellung bestätigt")
        v = verdict(s, backdated, [], pending=False)
        # uploaded: when it arrived is unknown, the failed signature of the sender may be old (F3-08)
        assert v.level == "red" and "kann gefälscht sein" in v.reasons[0].detail
        assert any(r.level == "info" and r.text.startswith("Hochgeladen: Wann die Mail ankam") for r in v.reasons)
        v = verdict(s, failed, [], pending=False)
        assert v.level == "red" and not any(r.text.startswith("Hochgeladen:") for r in v.reasons)
