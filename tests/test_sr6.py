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
from test_multi_user import two  # noqa: F401  (fixture)
from test_simple_view import client  # noqa: F401  (fixture)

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
    end = out.find("</style>")             # still inside the style element, as the parser reads it
    assert out.startswith("<style>") and (end < 0 or end > out.find("<p>Text</p>"))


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


# ------------------------------------------------------------------ R6-05/06/11 (D6-01 … D6-04)
import threading as _threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class _Hostile(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        if self.path == "/drip":
            self.send_response(200)
            self.end_headers()
            try:
                for _ in range(200):
                    self.wfile.write(b" ")
                    self.wfile.flush()
                    time.sleep(0.1)
            except OSError:
                pass
        else:                                         # a huge error page
            self.send_response(500)
            self.send_header("Content-Length", str(50_000_000))
            self.end_headers()
            try:
                for _ in range(50):
                    self.wfile.write(b"x" * 1_000_000)
            except OSError:
                pass


@pytest.fixture()
def hostile():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Hostile)
    _threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_ai_call_has_a_total_deadline(hostile):
    from mailanalyzer import assistant as asst
    asst._state.deadline = time.monotonic() + 1.0
    try:
        start = time.perf_counter()
        with pytest.raises(asst.AssistantError, match="Zeitüberschreitung"):
            asst._http("POST", hostile + "/drip", {}, {})
        assert time.perf_counter() - start < 4
    finally:
        asst._state.deadline = None


def test_ai_error_page_is_not_read_in_full(hostile):
    from mailanalyzer import assistant as asst
    start = time.perf_counter()
    with pytest.raises(asst.AssistantError, match="HTTP 500"):
        asst._http("POST", hostile + "/error", {}, {})
    assert time.perf_counter() - start < 3


def test_only_a_few_ai_calls_at_once():
    from mailanalyzer import assistant as asst
    cfg = {"limits": {"parallel": 2, "parallel_user": 1}, "owner": 1}
    seen = []

    def inner():
        with pytest.raises(asst.AssistantError, match="ausgelastet"):
            with asst._limited({**cfg, "owner": 1}):
                pass
        with asst._limited({**cfg, "owner": 2}):
            seen.append("other user")
    t = _threading.Thread(target=lambda: None)
    with asst._limited(cfg):
        t = _threading.Thread(target=inner)
        t.start()
        t.join()
    assert seen == ["other user"]
    assert asst._active == {}


def test_limits_are_clamped():
    from mailanalyzer.assistant import LIMIT_DEFAULTS, clean_limits
    assert clean_limits(None) == LIMIT_DEFAULTS
    out = clean_limits({"timeout": 99999, "tools_per_round": 0, "parallel": "x", "tools_per_question": True})
    assert out["timeout"] == 900 and out["tools_per_round"] == 1
    assert out["parallel"] == LIMIT_DEFAULTS["parallel"]
    assert out["tools_per_question"] == LIMIT_DEFAULTS["tools_per_question"]


def test_tool_calls_per_answer_and_question_are_limited():
    from mailanalyzer.assistant import _Runner

    class Tools:
        n = 0

        def search_messages(self, **kw):
            Tools.n += 1
            return {"messages": []}
    r = _Runner(Tools(), limits={"tools_per_round": 3, "tools_per_question": 5})
    results = [r("search_messages", {}) for _ in range(1000)]
    assert Tools.n == 3 and all(err for _, err in results[3:])
    r.new_round()
    for _ in range(10):
        r("search_messages", {})
    assert Tools.n == 3            # the question's limit (5) was already passed by the first round's calls


def test_anthropic_without_key_never_uses_the_servers_credentials(monkeypatch):
    from mailanalyzer import assistant as asst
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-server-secret")
    with pytest.raises(asst.AssistantError, match="Schlüssel fehlt"):
        asst._anthropic_client("https://ai.example", None)
    c = asst._anthropic_client("", "user-key")
    assert c.api_key == "user-key" and str(c.base_url).startswith("https://api.anthropic.com")


def test_anthropic_answers_are_capped_and_not_decompressed():
    import gzip

    from mailanalyzer import assistant as asst
    try:
        import httpx2 as httpx
    except ImportError:
        import httpx
    class Stream(httpx.SyncByteStream):
        def __init__(self, data):
            self.data = data

        def __iter__(self):
            for i in range(0, len(self.data), 65_536):
                yield self.data[i:i + 65_536]
    bomb = gzip.compress(b"{" + b" " * 50_000_000)
    resp = httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=Stream(bomb))
    asst._cap_response(resp)
    assert len(resp.read()) == len(bomb)        # as sent, not 50 MB
    big = httpx.Response(200, stream=Stream(b"x" * (asst.MAX_RESPONSE + 10)))
    asst._cap_response(big)
    with pytest.raises(asst.AssistantError, match="zu groß"):
        big.read()


# ------------------------------------------------------------------ R6-07 (A6-02)
def test_password_guesses_without_a_name_count_for_the_single_user(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from mailanalyzer import auth
    from mailanalyzer.config import AppConfig
    from mailanalyzer.models import AppUser
    from mailanalyzer.web import app as webapp
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    webapp._failures.clear()
    origin = {"origin": "http://testserver"}
    pw = "ein-langes-testpasswort-123"
    with TestClient(webapp.app) as web:
        with web.app.state.factory() as s:
            auth.set_password(s, pw)
            auth.save_settings(s, auth.AuthSettings(level="password"))
            name = s.get(AppUser, 1).username.lower()
            s.commit()
        with TestClient(webapp.app) as other:
            for _ in range(3):
                other.post("/login/password", headers=origin, data={"password": "falsch", "next": "/"})
            assert len(webapp._failures.get("user:" + name, [])) == 3
            assert len(webapp._failures.get("ipuser:testclient|" + name, [])) == 3
            r = other.post("/login/password", headers=origin, data={"password": pw, "next": "/"})
            assert r.status_code == 429          # the wait applies, as with the name typed
    webapp._failures.clear()


# ------------------------------------------------------------------ D8-10
def test_known_sender_goes_by_arrival_not_by_the_order_of_reading(factory):
    """The first retrieval reads the inbox before the archive: the newest mail gets the
    lowest number. Older mail of the same sender read later still vouches for it."""
    from datetime import timedelta

    from mailanalyzer import tenancy
    from mailanalyzer.models import Message, utcnow
    from mailanalyzer.verdict import arrived, is_known_sender, verdict
    now = utcnow()

    def mail(i, days_ago):
        return Message(sha256=f"{i:064d}", size=1, source="imap", from_addr="news@verein.example", from_name="Verein",
                       auth_dmarc="pass", analysis_version=7, delivered_at=now - timedelta(days=days_ago),
                       first_seen_at=now)
    with tenancy.as_user(1), factory() as s:
        newest = mail(1, 1)                       # inbox, read first
        s.add(newest)
        s.flush()
        s.add_all([mail(2, 40), mail(3, 30)])     # archive, read afterwards
        s.commit()
        assert newest.id < min(m.id for m in s.query(Message).filter(Message.id != newest.id))
        assert is_known_sender(s, "news@verein.example", arrived(newest))
        assert verdict(s, newest, [], False).known_sender
        oldest = s.query(Message).filter(Message.sha256 == f"{2:064d}").one()
        assert not is_known_sender(s, "news@verein.example", arrived(oldest))     # nothing came before it


# ------------------------------------------------------------------ R6-04 (B6-02)
def test_a_look_alike_stays_red_after_more_mails(factory):
    from datetime import timedelta

    from mailanalyzer.compose import clear_domain_cache
    from mailanalyzer.models import Message, utcnow
    from mailanalyzer.verdict import is_known_sender, verdict
    now = utcnow()

    def mail(i, addr, days_ago):
        return Message(sha256=f"{i:064d}", size=1, source="imap", from_addr=addr, from_name="Shop",
                       auth_dmarc="pass", analysis_version=7, first_seen_at=now - timedelta(days=days_ago))
    from mailanalyzer import tenancy
    with tenancy.as_user(1), factory() as s:
        s.add_all([mail(1, "info@shop.example", 30), mail(2, "info@shop.example", 20)])
        fakes = [mail(10 + i, "info@sh0p.example", 3 - i) for i in range(4)]      # four days in a row
        s.add_all(fakes)
        s.add(mail(20, "news@shop.com", 12))                                       # same name, other ending
        s.add(mail(21, "news@shop.com", 11))
        s.add(mail(22, "news@shop.com", 10))
        s.commit()
        clear_domain_cache()
        for m in fakes:
            v = verdict(s, m, [], False)
            assert v.level == "red" and not v.known_sender, m.id
        assert not is_known_sender(s, "info@sh0p.example", fakes[1].first_seen_at)   # one earlier day only
        from sqlalchemy import select
        v = verdict(s, s.scalar(select(Message).where(Message.sha256 == f"{22:064d}")), [], False)
        assert v.known_sender and v.level != "red"


# ------------------------------------------------------------------ R6-09 (E6-01 … E6-03)
def test_custom_themes_are_readable_where_they_are_drawn():
    """Selected rows, active entries, "pale" buttons and the red/green status
    text stay readable whatever colours the AI answers."""
    import random

    from mailanalyzer.themes import (KEYS, ON_ACCENT, _mix, _muted, _surfaces, contrast, make,
                                     pale_accent, status)
    rnd = random.Random(11)

    def colour():
        return "#" + "".join(f"{rnd.randrange(256):02x}" for _ in range(3))
    hostile = [{"accent": "#000000", "bg": "#00ff00", "bg2": "#ffff00", "fg": "#808080"},
               {"accent": "#ffffff", "bg": "#00ff00", "bg2": "#000000", "fg": "#ff00ff"},
               {"accent": "#cdff05", "bg": "#415441", "bg2": "#2f308d"}]
    samples = [(h, h) for h in hostile] + [({k: colour() for k in KEYS}, {k: colour() for k in KEYS})
                                         for _ in range(300)]
    for light, dark_raw in samples:
        t = make("x", light, dark_raw)
        for dark in (False, True):
            v = t["dark" if dark else "light"]
            surf = _surfaces(v, dark)
            plain, tinted = surf[:3], surf[3:]
            assert min(contrast(v["fg"], s) for s in plain) >= 7
            assert min(contrast(v["fg"], s) for s in tinted) >= 4.5
            assert min(contrast(_mix(s, v["fg"], 0.72), s) for s in tinted) >= 4.5     # selected-row muted
            assert min(contrast(_muted(v), s) for s in plain) >= 4.5
            for a in (v["accent"], pale_accent(v["accent"], dark)):
                assert min(contrast(a, s) for s in plain) >= 4.5
                assert contrast(ON_ACCENT[dark], a) >= 4.5
                ab = _mix(v["bg"], a, 0.22 if dark else 0.16)
                assert contrast(_mix(v["fg"], a, 0.7), ab) >= 4.5                   # active entries
            assert min(contrast(c, s) for c in status(v, dark).values() for s in surf) >= 4.5


@pytest.mark.parametrize("accent", ["#d93025", "#ff0000", "#f2a600", "#ffd60a", "#1e8e3e", "#34c759"])
def test_traffic_light_colours_are_never_the_accent(accent):
    from mailanalyzer.themes import make, traffic_hue
    t = make("x", {"accent": accent}, {"accent": accent})
    assert not traffic_hue(t["light"]["accent"]) and not traffic_hue(t["dark"]["accent"])


def test_custom_theme_css_carries_readable_status_colours():
    from mailanalyzer.themes import css, make
    out = css(make("x", {"bg": "#ffe0e0", "bg2": "#ffd0d0"}, {"bg": "#300000", "bg2": "#400000"}))
    assert out.count("--err:") == 3 and "--good-text:" in out and "--warn:" in out
    assert "--bad:" not in out and "--good:" not in out and "--caution:" not in out


def test_theme_link_changes_when_the_colours_behind_an_id_change():
    from types import SimpleNamespace

    from mailanalyzer.themes import make
    from mailanalyzer.web.app import theme_link
    a = make("x", {"accent": "#2050a0"}, {}, "abcd1234")
    b = make("x", {"accent": "#203080"}, {}, "abcd1234")
    link = lambda t: str(theme_link(SimpleNamespace(palette="custom:abcd1234", custom_themes=[t])))  # noqa: E731
    assert link(a) != link(b) and "abcd1234" not in link(a)


def test_traffic_light_dots_have_a_symbol_and_the_yellow_one_an_outline():
    import re
    from pathlib import Path

    import mailanalyzer.web as web
    css = (Path(web.__file__).parent / "static" / "app.css").read_text()
    for level in ("red", "yellow", "green", "grey"):
        assert re.search(rf"\.light\.l-{level}::before\s*\{{\s*content:", css), level
    assert re.search(r"\.light\.l-yellow\s*\{[^}]*box-shadow", css)


# ------------------------------------------------------------------ R6-12 (A6-01, A6-03)
def test_known_browser_ends_with_a_new_password_and_logout(two):  # noqa: F811
    from test_multi_user import NAMES, ORIGIN, PASSWORD, _login

    from mailanalyzer import auth, tenancy
    from mailanalyzer.db import session_scope
    from mailanalyzer.web import app as webapp
    webapp._failures.clear()
    _login(two, 2, two.secrets[2])
    known = two.cookies.get(webapp.KNOWN_COOKIE)
    assert known and webapp.known_device(_Req(two, known), NAMES[2])
    with session_scope(webapp.app.state.factory) as s, tenancy.as_user(2):
        auth.set_password(s, PASSWORD[2] + "-neu")              # reset / new password
    assert not webapp.known_device(_Req(two, known), NAMES[2])
    r = two.post("/logout", headers=ORIGIN, follow_redirects=False)
    assert any(h.startswith(webapp.KNOWN_COOKIE + "=") and "Max-Age=0" in h
               for h in r.headers.get_list("set-cookie"))


class _Req:
    def __init__(self, client, value):
        from mailanalyzer.web import app as webapp
        self.app = webapp.app
        self.cookies = {webapp.KNOWN_COOKIE: value}


def test_error_key_without_app_key_is_not_a_constant(monkeypatch):
    from types import SimpleNamespace

    from mailanalyzer.web import app as webapp

    def broken(cfg):
        raise RuntimeError("no key")
    monkeypatch.setattr("mailanalyzer.appconfig.key_for", broken)
    key = webapp._error_key(SimpleNamespace(state=SimpleNamespace(config=None)))
    assert key != b"mail-analyzer-errors" and len(key) == 32


# ------------------------------------------------------------------ R6-18 (E6-04, E6-08)
def test_older_green_results_show_grey_until_checked_again():
    from types import SimpleNamespace

    from mailanalyzer.analysis import PIPELINE_VERSION
    from mailanalyzer.dashboard import _light
    m = SimpleNamespace(analysis_version=PIPELINE_VERSION - 1, auth_dmarc="pass", auth_dmarc_delivery=None,
                        content_risk="ok", contact_check=None, ai_verdict=None, from_name="Shop",
                        from_addr="news@shop.example")
    assert level_for_list(m) == "grey"
    assert _light("pass", "ok", PIPELINE_VERSION - 1, "Shop", "news@shop.example") == "grey"
    m.analysis_version = PIPELINE_VERSION
    assert level_for_list(m) == "green"
    m.analysis_version, m.auth_dmarc = PIPELINE_VERSION - 1, "fail"
    assert level_for_list(m) == "red"                        # an old warning stays a warning


def test_auth_reset_refuses_an_empty_user_name(capsys, tmp_path, monkeypatch):
    from mailanalyzer import admin
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/t.db")   # never the real data folder
    monkeypatch.setattr(admin, "_factory", lambda: pytest.fail("no database for a refused call"))
    assert admin.main(["auth-reset", "--user", "  "]) == 2
    assert "Benutzernamen" in capsys.readouterr().err


# ------------------------------------------------------------------ R6-13 (B6-04)
@pytest.mark.parametrize("ip, public", [
    ("100.64.12.34", True), ("2001:0:5ef5:79fd:0:59d:a0e5:ba1", True), ("2002:550a:141e::1", True),
    ("198.18.0.1", True), ("10.1.2.3", False), ("172.20.0.1", False), ("192.168.1.1", False),
    ("127.0.0.1", False), ("fe80::1", False), ("fd00::5", False), ("::ffff:10.0.0.1", False),
    ("::ffff:100.64.0.1", True), ("not-an-ip", False)])
def test_only_private_addresses_count_as_inside_the_provider(ip, public):
    from mailanalyzer.analysis.received import _is_public
    assert _is_public(ip) is public


# ------------------------------------------------------------------ R6-14 (D6-05)
@pytest.mark.parametrize("body", [
    {"choices": "abc"}, {"choices": [None]}, {"choices": [{"message": "hi"}]},
    {"choices": [{"message": {"content": None, "tool_calls": "abc"}}]},
    {"choices": [{"message": {"content": None, "tool_calls": [{"function": "x"}]}}]},
    {"choices": [{"message": {"content": None, "tool_calls": [{"id": "1", "function": {"name": "x",
                                                                                       "arguments": "[1]"}}]}}]},
    {"choices": [{"message": {"content": ["a"]}}]}, {"choices": [{"message": {"content": 5}}]}])
def test_odd_assistant_answers_are_an_error_message(monkeypatch, body):
    import io
    import json as _json

    from mailanalyzer import assistant

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(assistant._OPENER, "open", lambda req, timeout=None: Resp(_json.dumps(body).encode()))
    monkeypatch.setattr(assistant, "guard", lambda cfg: None)
    cfg = {"kind": "compatible", "base_url": "http://ai.example/v1", "model": "m"}
    try:                    # an error message or an answer – never an internal error
        assistant.ask(cfg, "Frage", _NoTools())
    except assistant.AssistantError:
        pass


class _NoTools:
    def __getattr__(self, name):
        def call(*a, **k):
            return {}
        return call


@pytest.mark.parametrize("kind, body", [
    ("compatible", {"data": "abc"}), ("compatible", {"data": [{"id": 1}, {"id": "a"}]}), ("compatible", {"data": [None]}),
    ("gemini", {"models": "abc"}), ("gemini", {"models": [{"supportedGenerationMethods": ["generateContent"]}]})])
def test_odd_model_lists_are_an_error_message_or_empty(monkeypatch, kind, body):
    import io
    import json as _json

    from mailanalyzer import assistant

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(assistant._OPENER, "open", lambda req, timeout=None: Resp(_json.dumps(body).encode()))
    monkeypatch.setattr(assistant, "guard", lambda cfg: None)
    try:
        out = assistant.list_models({"kind": kind, "base_url": "http://ai.example/v1", "api_key": "k"})
    except assistant.AssistantError:
        return
    assert isinstance(out, list)


# ------------------------------------------------------------------ R6-15 (A6-04, A6-06, D6-06)
def test_theme_name_drops_lone_surrogates():
    from mailanalyzer.themes import clean_list, make
    assert make("a\ud800b\U000f0000c", {}, {})["name"] == "abc"
    stored = clean_list([{"id": "abcd1234", "name": "x\udfffy", "light": {}, "dark": {}}])
    assert stored[0]["name"] == "xy" and stored[0]["id"] == "abcd1234"
    stored[0]["name"].encode("utf-8")


def test_a_huge_known_tab_list_is_not_walked():
    from mailanalyzer.config import ALL_TABS, AppConfig
    from mailanalyzer import settings as st
    huge = ["x"] * 2_000_000 + list(ALL_TABS)

    class S:
        pass
    orig = st.user_value
    try:
        st.user_value = lambda s, key: {st.KNOWN_TABS: huge, "visible_tabs": ["message"]}
        t0 = time.monotonic()
        ui = st.effective_ui(S(), AppConfig())
        assert time.monotonic() - t0 < 0.5
        assert "message" in ui.visible_tabs
    finally:
        st.user_value = orig


def test_vcard_unfold_is_linear():
    from mailanalyzer.vcard import _unfold
    text = "BEGIN:VCARD\r\nNOTE:" + "\r\n x" * 400_000 + "\r\nEND:VCARD\r\n"
    t0 = time.monotonic()
    lines = _unfold(text)
    assert time.monotonic() - t0 < 1
    assert lines[1] == "NOTE:" + "x" * 400_000 and lines[2] == "END:VCARD"


# ------------------------------------------------------------------ R6-16 (D6-07, D6-08)
@pytest.mark.parametrize("svg", [
    '<!DOCTYPE svg [<!ENTITY a "x">]><svg xmlns="http://www.w3.org/2000/svg"><text>&a;</text></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><?foo > <img src=x onerror=alert(1)> ?><rect/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><text><![CDATA[<img src=x>]]></text></svg>'])
def test_svg_with_hidden_markup_is_refused(svg):
    from mailanalyzer import help as helpdocs
    assert not helpdocs._svg_allowed(svg)


def test_diagrams_are_written_from_the_checked_tree():
    from mailanalyzer import help as helpdocs
    files = sorted((helpdocs.ROOT / "diagrams").glob("*.svg"))
    for f in files:
        name = f.name.split(".")[0]
        out = helpdocs.diagram_svg(name, "de")
        assert out.startswith("<svg") and 'class="diagram"' in out and "<?" not in out and "<!" not in out


def test_help_index_follows_the_language_in_the_address(client):
    import json
    de = json.loads(client.get("/help/index.json?v=1&l=de").text)
    en = json.loads(client.get("/help/index.json?v=1&l=en").text)
    assert {i["sec"]: i["s"] for i in de}["start"] == "Erste Schritte"
    assert {i["sec"]: i["s"] for i in en}["start"] == "Getting started"


# ------------------------------------------------------------------ R6-17 (C6-03)
_FIDELITY = {
    "font-table": '<font face=Georgia color=green><table><tr><td>A</font></td><td>B</td></tr></table>',
    "b-div": '<b>fett<div style="border:2px solid red">innen</b> weiter</div>',
    "colours": '<p><font color=red><font color=blue>eins<p>zwei<p>drei',
    "deep-b": '<b>x' + '<div>' * 9 + 'y</b>' + '</div>' * 9 + '<p>soll normal sein</p>',
    "xmp": '<xmp>if a < b then</xmp>',
    "mi": '<span>a<mi>b</span>c</mi>d',
    "fuzz": '<b>w1<table><tr><td>w3</pre>w5<col>w7</center>w9<button>w11</b>w13',
}


@pytest.mark.parametrize("name", list(_FIDELITY))
def test_flattened_misnested_mail_looks_as_in_the_browser(name):
    """The cleaner's result is the same with and without the rewrite – the
    rewrite runs for any mail with many tags, so it must not change the look."""
    import nh3

    from mailanalyzer.htmldepth import flatten
    tags = set(nh3.ALLOWED_TAGS) | {"font", "div", "table", "tbody", "tr", "td", "p", "b", "xmp", "span"}

    def clean(h):
        return nh3.clean(h, tags=tags, attributes={"*": {"style", "color", "face", "class"}})
    html = _FIDELITY[name] + "<br>" * 300                    # enough tags for the rewrite to run
    assert clean(flatten(html)) == clean(html)
