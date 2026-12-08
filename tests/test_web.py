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
    # the mailbox that fetched these mails is not set up here (upload mode): its mails are in
    # "All messages", not in "All inboxes"
    r = client.get("/mail?view=all")
    assert r.status_code == 200
    assert "Grüße" in r.text and "Test message 2" in r.text
    assert "Grüße" not in client.get("/mail?view=inbox").text
    for tab in ("message", "auth", "route", "headers", "mime", "raw", "history"):
        r = client.get(f"/messages/1/pane?tab={tab}")
        assert r.status_code == 200, tab
    assert "externe Inhalte blockiert" in client.get("/messages/1/pane").text
    assert "Entdeckt" in client.get("/messages/1/pane?tab=history").text


def test_pane_bar_of_a_read_only_mailbox_keeps_its_buttons_disabled(client):
    # no account in the config may write: the buttons stay in place, greyed out with the
    # reason, so that nothing moves between mails
    pane = client.get("/messages/1/pane").text
    strip = pane[pane.index('class="pane-bar"'):pane.index('class="msg-head"')]
    for act in ("archive", "junk", "trash", "move", "seen", "flag"):
        tag = strip[strip.index(f'data-act="{act}"'):]
        tag = tag[:tag.index(">")]
        assert 'title="Postfach nur lesend"' in tag and tag.endswith(" disabled"), act
    assert "Weitere Aktionen" in strip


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
    # no mailbox configured (upload only): an uploaded mail gets no move buttons at all
    pane = client.get("/messages/3/pane").text
    strip = pane[pane.index('class="pane-bar"'):pane.index('class="msg-head"')]
    assert "data-act=" not in strip and "Liegt in:" not in pane
    assert "/messages/3/report" in strip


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
    from fastapi.testclient import TestClient
    from mailanalyzer.web import app as webapp
    webapp._failures.clear()
    # requests through the reverse proxy (a private address, e.g. the Docker gateway)
    proxied = TestClient(client.app, client=("172.17.0.1", 50000), base_url=str(client.base_url))
    proxied.auth = client.auth
    client = proxied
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


def test_wrong_mcp_keys_do_not_lock_the_login(client):
    from mailanalyzer.web import app as webapp
    bad = {"authorization": "Bearer ma_guess"}
    rpc = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    for _ in range(webapp.LOGIN_MAX_FAILURES):
        assert client.post("/mcp", json=rpc, headers=bad, auth=None).status_code == 401
    assert client.post("/mcp", json=rpc, headers=bad, auth=None).status_code == 429  # guessing keys is limited ...
    assert client.get("/status").status_code == 200                         # ... the login is not


def test_login_failure_waits_outside_the_thread_pool(client, monkeypatch):
    import inspect
    import time
    from mailanalyzer.web import app as webapp, authweb
    assert "sleep(" not in inspect.getsource(authweb._advance)      # no thread held while waiting
    assert "sleep(" not in inspect.getsource(authweb._unlock_step)
    monkeypatch.setattr(webapp, "LOGIN_FAIL_DELAY", 0.3)
    t0 = time.monotonic()
    assert client.get("/status", auth=("admin", "falsch")).status_code == 401
    assert time.monotonic() - t0 >= 0.3


def test_forged_forwarded_for_does_not_reset_the_count(client):
    from fastapi.testclient import TestClient
    from mailanalyzer.web import app as webapp
    webapp._failures.clear()
    # straight from the internet, no proxy: X-Forwarded-For is ignored
    direct = TestClient(client.app, client=("198.51.100.7", 50000), base_url=str(client.base_url))
    for i in range(webapp.LOGIN_MAX_FAILURES):
        r = direct.get("/status", headers={"x-forwarded-for": f"10.0.0.{i}"}, auth=("admin", "falsch"))
        assert r.status_code == 401
    assert direct.get("/status", headers={"x-forwarded-for": "10.9.9.9"}, auth=client.auth).status_code == 429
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


def test_css_escapes_do_not_hide_remote_content():
    """NEU-08: escaped @import stayed, image-set() and u\\72l() were not counted."""
    from mailanalyzer.web.sanitize import content_disposition, sanitize_html

    def run(css):
        return sanitize_html(f"<style>{css}</style><p>x</p>", {})
    clean, remote = run(r"@\69mport url(https://x.example/a.css); p{color:red}")
    assert remote == 1 and "x.example" not in clean and "color:red" in clean
    assert run('p{background:image-set("https://x.example/t.png" 1x)}')[1] == 1
    assert run(r"p{background:u\72l(https://x.example/t.png)}")[1] == 1
    assert run("@media screen { p{color:red} } @font-face{font-family:x}")[1] == 0
    assert "@media screen" in run("@media screen { p{color:red} }")[0]
    assert 'filename="a_"' in content_disposition("a\\")


def test_own_login_does_not_reset_guessing_at_others():
    import time
    from mailanalyzer.web import app as webapp
    webapp._failures.clear()
    now = time.monotonic()
    for _ in range(8):                          # guessing at somebody else's account ...
        webapp._record_failure("203.0.113.1", now)
        webapp._record_failure("user:anna", now)
    webapp._record_failure("203.0.113.1", now)  # ... and one own typo
    webapp._record_failure("user:bob", now)
    webapp.forgive("203.0.113.1", "uid:2", "user:bob")
    assert len(webapp._failures["203.0.113.1"]) == 8 and "user:bob" not in webapp._failures
    assert len(webapp._failures["user:anna"]) == 8
    webapp._failures.clear()


def test_flooding_the_failure_table_keeps_the_heavy_counters(monkeypatch):
    import time
    from mailanalyzer.web import app as webapp
    webapp._failures.clear()
    monkeypatch.setattr(webapp, "FAILURE_KEYS", 100)
    now = time.monotonic()
    webapp._failures["old"] = [now - webapp.LOGIN_WINDOW - 1]
    for _ in range(9):
        webapp._record_failure("203.0.113.1", now)
    webapp._record_failure("uid:1", now)
    for i in range(300):                        # throw-away user names
        webapp._record_failure(f"user:x{i}", now)
    assert len(webapp._failures) <= 100
    assert len(webapp._failures["203.0.113.1"]) == 9 and "uid:1" in webapp._failures
    assert "old" not in webapp._failures
    webapp._failures.clear()


def test_trusted_proxy_rules():
    from mailanalyzer.web import proxy
    t = proxy.Trusted(proxy.DEFAULT)
    assert "172.17.0.1" in t and "::ffff:192.168.65.1" in t and "127.0.0.1" in t
    assert "198.51.100.7" not in t and "testclient" not in t
    # right to left, first address that is not a proxy; forged left part ignored
    assert proxy.client_from("6.6.6.6, 198.51.100.9", t) == "198.51.100.9"
    assert proxy.client_from("198.51.100.9, 10.0.0.2", t) == "198.51.100.9"
    assert proxy.client_from("[2001:db8::1]:443", t) == "2001:db8::1"
    assert proxy.client_from("10.0.0.5", t) == "10.0.0.5"
    assert "1.2.3.4" not in proxy.Trusted("") and "1.2.3.4" in proxy.Trusted("*")
    import pytest
    with pytest.raises(ValueError):
        proxy.Trusted("10.0.0.0/8, kaputt")


def test_invitation_token_is_hidden_in_the_access_log():
    import logging
    from mailanalyzer.web.app import HideTokens
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                            ("172.20.0.1:5", "POST", "/welcome/abcDEF123_-x/totp/start?x=1", "1.1", 303), None)
    HideTokens().filter(rec)
    assert "abcDEF123" not in rec.getMessage() and "/welcome/***/totp/start?x=1" in rec.getMessage()
    assert logging.getLogger("uvicorn.access").filters


def test_home_assistant_token_is_hidden_in_the_access_log():
    import logging
    from mailanalyzer.web.app import HideTokens
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                            ("172.20.0.1:5", "GET", "/login/ha?token=eyJh.eyJz.c2ln&next=%2Fstatus", "1.1", 303),
                            None)
    HideTokens().filter(rec)
    assert "eyJ" not in rec.getMessage() and "/login/ha?token=***&next=%2Fstatus" in rec.getMessage()
