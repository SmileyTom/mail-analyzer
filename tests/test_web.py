from __future__ import annotations

import base64

import pytest
from fastapi.testclient import TestClient

from mailanalyzer.config import AppConfig
from mailanalyzer.parsing import raw_headers, summarize
from mailanalyzer.web.sanitize import sanitize_html

from fake_imap import FakeIMAP, make_raw

HTML_MAIL = (
    b"From: =?utf-8?q?M=C3=BCller?= <bad@example.org>\r\n"
    b"To: me@example.net\r\n"
    b"Subject: =?utf-8?b?R3LDvMOfZQ==?=\r\n"
    b"Date: Tue, 4 Mar 2025 08:00:00 +0000\r\n"
    b"Authentication-Results: mx.example.net; dkim=pass header.d=example.org;\r\n"
    b" spf=pass smtp.mailfrom=example.org\r\n"
    b"MIME-Version: 1.0\r\n"
    b"Content-Type: multipart/mixed; boundary=XX\r\n\r\n"
    b"--XX\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
    b"<p onclick=\"evil()\">Hi<script>alert(1)</script></p>"
    b"<img src=\"https://tracker.example/p.gif\"><a href=\"javascript:alert(1)\">x</a>\r\n"
    b"--XX\r\nContent-Type: application/pdf; name=r.pdf\r\n"
    b"Content-Disposition: attachment; filename=r.pdf\r\nContent-Transfer-Encoding: base64\r\n\r\n"
    + base64.b64encode(b"%PDF-1.4 fake") + b"\r\n--XX--\r\n"
)


def test_summarize_decodes_headers():
    s = summarize(HTML_MAIL)
    assert s.subject == "Grüße"
    assert s.from_name == "Müller" and s.from_addr == "bad@example.org"
    assert s.has_attachments


def test_raw_headers_keeps_order_and_unfolds():
    h = raw_headers(HTML_MAIL)
    assert h[0][0] == "From"
    ar = dict(h)["Authentication-Results"]
    assert "dkim=pass" in ar and "spf=pass" in ar


def test_summarize_survives_garbage():
    s = summarize(b"\x00\xff garbage without headers")
    assert s.subject == ""


def test_sanitizer_strips_active_content():
    clean, remote = sanitize_html('<p onclick="x()">a<script>bad()</script></p>'
                                  '<img src="https://t.example/x.gif"><a href="javascript:x()">l</a>'
                                  '<img src="cid:logo">', {"logo": "data:image/png;base64,AAAA"})
    assert "script" not in clean and "onclick" not in clean and "javascript" not in clean
    assert remote == 1
    assert "data:image/png;base64,AAAA" in clean


@pytest.fixture
def client(tmp_path, monkeypatch, factory, store, syncer):
    imap = FakeIMAP()
    imap.add("INBOX", HTML_MAIL)
    imap.add("INBOX", make_raw(2), (b"\\Seen",))
    syncer.run(imap)

    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("MA_AUTH_PASSWORD", "pw")
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    from test_analysis import FakeDns
    with TestClient(webapp.app) as c:
        c.auth = ("admin", "pw")
        webapp.app.state.runner.dns = FakeDns({})
        yield c


def test_auth_required(client):
    r = client.get("/mail", auth=("admin", "wrong"))
    assert r.status_code == 401
    assert client.get("/healthz", auth=None).status_code == 200


def test_mail_list_and_pane(client):
    r = client.get("/mail?view=inbox")
    assert r.status_code == 200
    assert "Grüße" in r.text and "Test message 2" in r.text
    for tab in ("message", "auth", "route", "headers", "mime", "raw", "history"):
        r = client.get(f"/messages/1/pane?tab={tab}")
        assert r.status_code == 200, tab
    assert "externe Inhalte blockiert" in client.get("/messages/1/pane").text
    assert "Entdeckt" in client.get("/messages/1/pane?tab=history").text


def test_body_is_sanitized_with_strict_csp(client):
    r = client.get("/messages/1/body")
    assert "<script" not in r.text and "onclick" not in r.text
    csp = r.headers["content-security-policy"]
    assert "img-src data:;" in csp and "sandbox" in csp
    assert "https:" in client.get("/messages/1/body?remote=1").headers["content-security-policy"]


def test_raw_and_attachment_download(client):
    assert client.get("/messages/1/raw").content == HTML_MAIL
    r = client.get("/messages/1/parts/2")
    assert r.headers["content-type"] == "application/octet-stream"
    assert "attachment" in r.headers["content-disposition"]
    assert r.content == b"%PDF-1.4 fake"


def test_status_page(client):
    r = client.get("/status")
    assert r.status_code == 200 and "Letzte Synchronisationen" in r.text


ORIGIN = {"origin": "http://testserver"}


def test_post_without_origin_is_blocked(client):
    r = client.post("/messages/1/analyze")
    assert r.status_code == 403
    r = client.post("/messages/1/analyze", headers={"origin": "https://evil.example"})
    assert r.status_code == 403


def test_analyze_and_auth_tab(client):
    r = client.post("/messages/1/analyze", headers=ORIGIN)
    assert r.status_code == 200  # redirected to the pane
    assert "Vergleich" in r.text and "DKIM" in r.text
    assert "mx.example.net" in r.text  # provider authserv-id
    r = client.get("/messages/1/pane?tab=route")
    assert r.status_code == 200


def test_upload_eml_and_search(client):
    from test_analysis import signed_mail
    raw = signed_mail()
    r = client.post("/upload", headers=ORIGIN,
                    files=[("files", ("fremd.eml", raw.replace(b"\r\n", b"\n"), "message/rfc822"))])
    assert r.status_code == 200
    assert "view=uploads" in str(r.url)
    page = client.get("/mail?view=uploads").text
    assert "Test" in page and "Hochgeladen" in page
    r = client.get("/mail", params={"view": "all", "q": "dkim:fail"})
    assert "alice@sender.example" in r.text or "Alice" in r.text
    r = client.get("/mail", params={"view": "all", "q": "is:upload"})
    assert "Alice" in r.text and "Grüße" not in r.text
    r = client.get("/mail", params={"view": "all", "q": "-is:upload"})
    assert "Alice" not in r.text
    r = client.get("/mail", params={"view": "all", "q": "Hallo"})  # full text in body
    assert "Alice" in r.text
    r = client.get("/mail", params={"view": "all", "q": "foo:bar after:kaputt"})
    assert "Ungültiges Datum" in r.text


def test_upload_too_large(client, monkeypatch):
    client.app.state.config.upload.max_size_mb = 0
    r = client.post("/upload", headers=ORIGIN, files=[("files", ("x.eml", b"x" * 10, "message/rfc822"))])
    assert r.status_code == 413


def test_oversized_request_bodies_are_refused(client, monkeypatch):
    from mailanalyzer.web import app as webapp
    monkeypatch.setattr(webapp, "SMALL_BODY", 1000)
    r = client.post("/settings/tags", headers=ORIGIN, data={"x": "y" * 2000})
    assert r.status_code == 413
    # without Content-Length (chunked): counted while it arrives
    r = client.post("/settings/account-colors", headers={**ORIGIN, "Content-Type": "application/x-www-form-urlencoded"},
                    content=iter([b"x=" + b"y" * 600, b"y" * 600]))
    assert r.status_code == 413
    # uploads have their own, larger limit
    assert webapp.body_limit("/upload", client.app.state.config) > 1000
    r = client.post("/upload", headers=ORIGIN, files=[("files", ("x.eml", b"x" * 2000, "message/rfc822"))])
    assert r.status_code != 413


def test_bruteforce_lockout(client):
    from mailanalyzer.web import app as webapp
    webapp._failures.clear()
    webapp.LOGIN_FAIL_DELAY = 0
    xff = {"x-forwarded-for": "1.2.3.4, 198.51.100.9"}  # proxy appended the real IP last
    assert client.get("/status", headers=xff, auth=None).status_code == 401  # no creds: not counted
    for _ in range(20):  # scanners guessing other user names don't lock the owner out
        assert client.get("/status", headers=xff, auth=("root", "toor")).status_code == 401
    assert client.get("/status", headers=xff).status_code == 200
    assert client.get("/status", headers=xff, auth=("Jürgen", "ä")).status_code == 401
    for _ in range(webapp.LOGIN_MAX_FAILURES):
        assert client.get("/status", headers=xff, auth=("admin", "falsch")).status_code == 401
    # now even the right password is refused for this IP ...
    assert client.get("/status", headers=xff).status_code == 429
    # ... a forged left-most entry doesn't help, other IPs are unaffected
    assert client.get("/status", headers={"x-forwarded-for": "9.9.9.9, 198.51.100.9"}).status_code == 429
    assert client.get("/status", headers={"x-forwarded-for": "198.51.100.10"}).status_code == 200
    webapp._failures.clear()


def test_icons_are_public(client):
    for path in ("/favicon.ico", "/static/favicon.svg", "/static/apple-touch-icon.png"):
        r = client.get(path, auth=None)
        assert r.status_code == 200, path
    assert client.get("/static/app.css", auth=None).status_code == 401
    assert 'rel="icon"' in client.get("/mail").text


def test_download_names_outside_latin1_work():
    """BUG-02: "Rechnung €.pdf" as a header value gave HTTP 500."""
    from starlette.responses import Response

    from mailanalyzer.web.sanitize import content_disposition
    value = content_disposition('Rechnung €\r\n"x";.pdf')
    Response(b"", headers={"Content-Disposition": value})            # must be encodable
    assert value.startswith('attachment; filename="Rechnung _"x"_.pdf"'.replace('"x"', "_x_"))
    assert "filename*=UTF-8''Rechnung%20%E2%82%AC%22x%22%3B.pdf" in value
    assert content_disposition("r.pdf") == 'attachment; filename="r.pdf"'
    assert content_disposition("") == 'attachment; filename="download"'


def test_remote_content_in_style_blocks_is_counted():
    """SEC-14: url(...) and @import inside <style> were not counted as remote content."""
    from mailanalyzer.web.sanitize import sanitize_html
    html = ("<style>@import url(https://t.example/a.css); body{background:url('https://t.example/p.gif')}"
            " .x{background:url(data:image/png;base64,AAAA)} .y{font: url(//cdn.example/f.woff)}</style><p>Hi</p>")
    clean, remote = sanitize_html(html, {})
    assert remote == 3 and "@import" not in clean and "t.example/p.gif" in clean
    assert sanitize_html("<style>p{color:red}</style><p>x</p>", {})[1] == 0
