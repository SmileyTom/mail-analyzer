"""Sign-in security with real client addresses (Review 7, part F): failed attempts
since the last visit, new address/device marks, longer repeated lock-outs, the
optional admin networks."""

from __future__ import annotations

import time

import pytest

from mailanalyzer import loginwatch
from test_encryption_web import _sign_in
from test_multi_user import NAMES, ORIGIN, PASSWORD, _login, two  # noqa: F401

pytestmark = pytest.mark.real_access


# ------------------------------------------------------------------ classification (no look-ups)
@pytest.mark.parametrize("ip, kind", [
    ("192.168.1.1", "home"), ("10.0.0.7", "home"), ("172.20.0.1", "home"), ("127.0.0.1", "home"),
    ("fd00::1", "home"), ("100.101.102.103", "private"), ("9.9.9.9", "external"),
    ("2a02:908::1", "external"), ("::ffff:192.168.1.1", "home"), ("unknown", ""), ("", ""),
])
def test_ip_kind(ip, kind):
    assert loginwatch.ip_kind(ip) == kind


def test_device_kind_ignores_versions():
    a = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 Version/26.1 Safari/604.1"
    b = a.replace("26_1", "26_2").replace("26.1", "26.2")
    assert loginwatch.device_kind(a) == loginwatch.device_kind(b) == "iPhone/Safari"
    mac = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/143.0 Safari/537.36"
    assert loginwatch.device_kind(mac) == "Mac/Chrome"


# ------------------------------------------------------------------ lock-outs grow when they repeat
def test_repeated_lockouts_last_longer():
    from mailanalyzer.web import app as webapp
    key, t0 = "ip:203.0.113.9", 1000.0
    for i in range(10):
        webapp._record_failure(key, t0 + i)
    assert webapp._blocked(key, t0 + 10)                       # first lock-out: the sliding window
    assert not webapp._blocked(key, t0 + 9 + webapp.LOGIN_WINDOW + 1)
    t1 = t0 + webapp.LOGIN_WINDOW + 100
    for i in range(10):
        webapp._record_failure(key, t1 + i)
    assert webapp._blocked(key, t1 + 10)                       # second one: 30 minutes from its start
    assert webapp._blocked(key, t1 + 10 + 25 * 60)             # failures long gone, still locked
    assert not webapp._blocked(key, t1 + 10 + 31 * 60)
    assert webapp._lockouts[key][0] == 2
    assert webapp._lock_seconds(3) == 60 * 60 and webapp._lock_seconds(20) == webapp.LOCKOUT_MAX
    # a day without a lock-out: forgotten
    assert not webapp._blocked(key, t1 + webapp.LOCKOUT_MEMORY + 3600)
    assert key not in webapp._lockouts


def test_limit_per_address_is_configurable(monkeypatch):
    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("MA_LOGIN_MAX_PER_IP", "120")
    assert webapp._max_per_ip() == 120
    monkeypatch.setenv("MA_LOGIN_MAX_PER_IP", "1")
    assert webapp._max_per_ip() == 5
    monkeypatch.setenv("MA_LOGIN_MAX_PER_IP", "viele")
    assert webapp._max_per_ip() == 50


def test_known_browser_is_not_kept_out_by_a_locked_address(two):
    from mailanalyzer.web import app as webapp
    _sign_in(two, 2)
    known = two.cookies.get(webapp.KNOWN_COOKIE)
    now = time.monotonic()
    webapp._failures["testclient"] = [now] * webapp.LOGIN_MAX_PER_IP    # someone behind the same address
    two.cookies.clear()
    two.cookies.set(webapp.KNOWN_COOKIE, known, path="/login")
    r = two.post("/login/password", headers=ORIGIN, follow_redirects=False,
                 data={"username": NAMES[2], "password": PASSWORD[2], "next": "/"})
    assert r.status_code == 303 and "error" not in r.headers["location"]
    two.cookies.clear()                                                  # an unknown browser waits
    r = two.post("/login/password", headers=ORIGIN, data={"username": NAMES[2], "password": PASSWORD[2]})
    assert r.status_code == 429


# ------------------------------------------------------------------ failed attempts since the last visit
def test_failed_attempts_are_shown_after_the_next_sign_in(two):
    from mailanalyzer.web import app as webapp
    two.cookies.clear()
    for _ in range(3):
        r = two.post("/login/password", headers=ORIGIN, follow_redirects=False,
                     data={"username": NAMES[2], "password": "falsch-falsch-falsch", "next": "/"})
        assert "error" in r.headers["location"]
    two.post("/login/password", headers=ORIGIN, data={"username": "niemand", "password": "x" * 12})   # no user
    webapp._failures.clear()
    _sign_in(two, 2)
    assert two.cookies.get(loginwatch.NOTICE_COOKIE) == "1"
    page = two.get("/").text
    assert "wurden 3 Anmeldeversuche mit falschem Passwort abgewehrt" in page
    assert "ändere dein Passwort" not in page                               # no advice to change it
    # the other user sees nothing of it
    _sign_in(two, 1)
    assert "mit falschem Passwort abgewehrt" not in two.get("/").text
    _sign_in(two, 2)
    page = two.get("/").text
    assert "mit falschem Passwort abgewehrt" in page                       # until it is put away
    r = two.post("/settings/security/notice", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303
    assert "mit falschem Passwort abgewehrt" not in two.get("/").text


def test_sessions_show_network_and_new_device(two, monkeypatch):
    from mailanalyzer.web import authweb
    monkeypatch.setattr(authweb, "has_unlock", lambda request: True)
    _sign_in(two, 1)
    two.headers["user-agent"] = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) Safari/604.1"
    _sign_in(two, 1)
    page = two.get("/settings/security").text
    assert "neues Gerät" in page and "Aktive Sitzungen" in page


# ------------------------------------------------------------------ admin networks (off by default)
def test_admin_networks(two, monkeypatch):
    from mailanalyzer.web import app as webapp
    from mailanalyzer.web import authweb
    monkeypatch.setattr(authweb, "has_unlock", lambda request: True)
    _sign_in(two, 1)
    nav = {**ORIGIN, "sec-fetch-mode": "navigate", "sec-fetch-site": "same-origin"}
    assert two.get("/settings/security").status_code == 200                # default: no restriction
    monkeypatch.setenv("MA_ADMIN_NETWORKS", "192.168.1.0/24, 100.64.0.0/10")
    monkeypatch.setattr(webapp, "client_ip", lambda request: "9.9.9.9")   # from outside
    r = two.get("/settings/security", headers=nav)
    assert r.status_code == 403 and "9.9.9.9" in r.text
    assert two.get("/settings/users", headers=nav).status_code == 403
    r = two.post("/settings", headers=ORIGIN, data={"group": "features"})
    assert r.status_code == 403                                             # admin settings elsewhere
    r = two.post("/settings", headers={**ORIGIN, "Accept": "application/json"},
                 data={"group": "display", "layout": "three_column", "theme": "system", "density": "compact",
                       "page_size": "50"})
    assert r.status_code == 200                                             # own display settings stay
    assert two.get("/").status_code == 200
    # A8-10: the admin parts of pages every user has – from outside as for any user
    from mailanalyzer.web.mcpweb import mcp_settings
    with two.app.state.factory() as s:
        before = mcp_settings(s)["system"]
    two.post("/settings/ai", headers={**ORIGIN, "Accept": "application/json"},
             data={"enabled": "on", "level": "read", "system": "" if before else "on"})
    with two.app.state.factory() as s:
        assert mcp_settings(s)["system"] == before
    page = two.get("/stats/logins").text
    assert two.get("/stats/logins").status_code == 200 and 'name="mine"' not in page   # no choice "all users"
    monkeypatch.setattr(webapp, "client_ip", lambda request: "192.168.1.1")  # at home
    assert 'name="mine"' in two.get("/stats/logins").text
    assert two.get("/settings/security").status_code == 200
    monkeypatch.setenv("MA_ADMIN_NETWORKS", "kein-netz")                    # broken: locked, not open
    assert two.get("/settings/security", headers=nav).status_code == 403
