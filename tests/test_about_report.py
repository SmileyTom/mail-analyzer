"""Phase 6f: analysis report, about page, diagnostics export, update check."""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from mailanalyzer import __version__
from mailanalyzer.config import AccountConfig, AppConfig

ORIGIN = {"origin": "http://testserver"}
PHISH = (b"Received: from mx.paypa1-service.top (mx.paypa1-service.top [192.0.2.7]) by mx.example.net\r\n"
         b"From: PayPal Service <konto@paypa1-service.top>\r\nTo: me@example.net\r\n"
         b"Subject: Konto gesperrt\r\nMessage-ID: <p1@paypa1-service.top>\r\n"
         b"Date: Mon, 03 Mar 2025 10:00:00 +0000\r\nMIME-Version: 1.0\r\n"
         b"Content-Type: multipart/mixed; boundary=b\r\n\r\n--b\r\nContent-Type: text/html\r\n\r\n"
         b'GEHEIMER-INHALT <a href="https://paypa1-service.top/x">www.paypal.com</a>\r\n'
         b"--b\r\nContent-Type: application/octet-stream; name=rechnung.pdf.exe\r\n"
         b"Content-Disposition: attachment; filename=rechnung.pdf.exe\r\nContent-Transfer-Encoding: base64\r\n\r\n"
         b"TVqQAAMAAAAEAAAA\r\n--b--\r\n")


@pytest.fixture
def client(tmp_path, monkeypatch):
    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    monkeypatch.setenv("SECRET_PW", "imap-secret-pw")
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path), accounts=[AccountConfig(
        id="privat", name="Privat", preset="gmx", username="ich@gmx.de", password_env="SECRET_PW")])
    from test_analysis import FakeDns
    with TestClient(webapp.app) as c:
        webapp.app.state.runner.dns = FakeDns({})
        yield c


def upload(c) -> int:
    r = c.post("/upload", headers={**ORIGIN, "accept": "application/json"},
               files=[("files", ("p.eml", PHISH, "message/rfc822"))])
    return int(r.json()["url"].split("msg=")[1].split("&")[0])


def test_report(client):
    mid = upload(client)
    assert f"/messages/{mid}/report" in client.get(f"/messages/{mid}/pane").text
    r = client.get(f"/messages/{mid}/report")
    assert r.status_code == 200 and "script-src" not in r.headers["content-security-policy"]
    html = r.text
    assert "Analysebericht" in html and "Wahrscheinlich Betrug" in html
    assert "konto@paypa1-service.top" in html and "Doppelte Endung" in html
    assert "rechnung.pdf.exe" in html and "SHA-256" in html
    assert "https://paypa1-service.top/x" in html and "Vollständige Kopfzeilen" in html
    assert "GEHEIMER-INHALT" not in html                       # body never in the report
    d = client.get(f"/messages/{mid}/report?download=1")
    assert "attachment" in d.headers["content-disposition"] and ".html" in d.headers["content-disposition"]


@pytest.mark.parametrize("eol,sep", [(b"\n", b"\n\r\n"), (b"\r", b"\r\r"), (b"\r\n", b"\r\n\n")])
def test_report_never_contains_the_body_whatever_the_line_ends(client, eol, sep):
    head = eol.join([b"From: a@shop.example", b"To: me@example.net", b"Subject: Kontonummer"])
    raw = head + sep + b"SECRET-BODY-LINE geheime Kontonummer" + eol
    r = client.post("/upload", headers={**ORIGIN, "accept": "application/json"},
                    files=[("files", ("x.eml", raw, "message/rfc822"))])
    mid = int(r.json()["url"].split("msg=")[1].split("&")[0])
    assert "SECRET-BODY-LINE" not in client.get(f"/messages/{mid}/report").text


def test_about_and_diagnostics(client):
    upload(client)
    page = client.get("/about").text
    assert __version__ in page and "sqlite" in page and "Diagnose herunterladen" in page
    r = client.get("/about/diagnostics")
    assert r.headers["content-type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    text = zf.read("diagnostics.json").decode()
    data = json.loads(text)
    assert data["facts"]["version"] == __version__ and data["facts"]["messages"] == 1
    assert data["accounts"][0]["id"] == "account-1" and data["accounts"][0]["preset"] == "gmx"
    for secret in ("ich@gmx.de", "imap-secret-pw", "privat", "paypa1"):
        assert secret not in text, secret


def test_update_check_is_opt_in(client, monkeypatch):
    from mailanalyzer.web import aboutweb
    calls = []
    monkeypatch.setattr(aboutweb, "fetch_latest", lambda timeout=5.0: calls.append(1) or "v99.0.0")
    client.get("/about")
    assert calls == []                                          # off by default: no request
    client.post("/about/update-check", headers=ORIGIN, data={"enabled": "on"})
    page = client.get("/about").text
    assert calls == [1] and "Neue Version verfügbar" in page and "v99.0.0" in page
    client.get("/about")
    assert calls == [1]                                         # cached for a day
    client.get("/about?checked=1", headers={"sec-fetch-site": "cross-site"})
    assert calls == [1]                                         # a link elsewhere does not trigger it
    monkeypatch.setattr(aboutweb, "fetch_latest", lambda timeout=5.0: "v0.0.1")
    assert "Neue Version verfügbar" not in client.get("/about?checked=1").text


def test_redact():
    from mailanalyzer.web.aboutweb import redact
    assert redact({"e": ["Login für a.b+c@mail.example.org abgelehnt"]}) == {"e": ["Login für <email> abgelehnt"]}


def test_credits_and_coffee_link(client):
    page = client.get("/about").text
    assert "SmileyTom" in page and "https://buymeacoffee.com/smileytom" in page
    assert 'href="/about#credits"' in client.get("/settings").text


def test_update_check_retries_after_error_and_404_is_no_error(client, monkeypatch):
    import urllib.error
    from mailanalyzer.web import aboutweb
    def not_found(timeout=5.0):
        raise urllib.error.HTTPError("u", 404, "Not Found", {}, None)
    monkeypatch.setattr(aboutweb, "fetch_latest", not_found)   # before enabling: never ask the real GitHub
    client.post("/about/update-check", headers=ORIGIN, data={"enabled": "on"})
    page = client.get("/about").text
    assert "Noch keine Version veröffentlicht" in page and "Fehler" not in page.split("Updates")[1]
    # the about page sits in the settings navigation
    assert 'class="settings-nav"' in page and 'href="/about" class="active"' in page
    assert 'href="/settings/security" class="active"' in client.get("/settings/security").text
