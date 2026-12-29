"""Sign-in protection, parts 2 and 3: levels of a sign-in, "was it you?",
warnings for admins (banner, status, Home Assistant webhook), a further factor
for very suspicious sign-ins and refusals that look exactly like a wrong
password. Synthetic geo data (mmdb_tiny), global address ranges."""

from __future__ import annotations

import http.server
import json
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from mailanalyzer import auth, loginlog, loginrisk, loginwatch, secalerts, tenancy
from mailanalyzer.models import AuthCredential, AuthSession, LoginEvent, SecurityAlert, Setting
from mailanalyzer.settings import set_user_value
from test_encryption_web import _sign_in
from test_login_protection import (DE_ISP, ES_ISP, HETZNER, IPHONE, TOR, _from, _install_geo, factory,  # noqa: F401
                                   _fresh_geo_cache)
from test_ha_login import ha  # noqa: F401
from test_multi_user import NAMES, ORIGIN, PASSWORD, two  # noqa: F401

pytestmark = pytest.mark.real_access

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/143.0 Safari/537.36"
US_ISP = "24.1.2.3"


@pytest.fixture(autouse=True)
def _webhook_in_line(monkeypatch):
    """Warnings go to the webhook in the background; in tests right away (no stray threads)."""
    monkeypatch.setattr(secalerts, "notify", lambda factory, data_dir, alert_id:
                        secalerts.deliver(factory, data_dir, alert_id) if alert_id else None)


def _geo(data_dir):
    import mmdb_tiny
    from mailanalyzer import geoip
    import test_login_protection as base
    d = geoip.directory(data_dir)
    _install_geo(data_dir)
    (d / geoip.FILES["country"]).write_bytes(mmdb_tiny.country_db({**base.COUNTRY, "24.0.0.0/8": "US"}, base.EPOCH))
    (d / geoip.FILES["asn"]).write_bytes(mmdb_tiny.asn_db({**base.ASN, "24.0.0.0/8": (7922, "Comcast Cable")},
                                                          base.EPOCH))
    geoip.forget()


def _seen(s, data_dir, uid, ip, ua=IPHONE, n=1, ago=timedelta(days=1), outcome="ok", risk=0, confirmed=None,
          at_hour=None):
    for i in range(n):
        when = NOW - ago - timedelta(minutes=i)
        if at_hour is not None:
            when = (NOW - timedelta(days=i + 1)).replace(hour=at_hour)
        ev = loginlog.record(s, data_dir, owner_id=uid, outcome=outcome, ip=ip, user_agent=ua, risk=risk, now=when)
        ev.confirmed = confirmed
    s.flush()


# ------------------------------------------------------------------ levels
@pytest.mark.parametrize("reasons, level", [
    ([], 0), (["device_new"], 0), (["hour_unusual"], 0), (["network_new", "device_new"], 1),
    (["device_new", "hour_unusual"], 1), (["country_foreign"], 1), (["hosting"], 1),
    (["country_foreign", "device_new"], 2), (["tor", "travel"], 2), (["guessed", "network_new"], 2),
    (["country_new"], 0), (["country_new", "device_new"], 1), (["ai"], 1), (["ai", "device_new"], 2),
])
def test_level_of(reasons, level):
    assert loginrisk.level_of(reasons) == level


def _assess(s, data_dir, ip, ua=IPHONE, uid=1, now=NOW, **kw):
    return loginrisk.assess(s, data_dir, uid, ip, ua, now=now, **kw)


def test_home_network_tailscale_and_learning(tmp_path, factory):
    _geo(tmp_path)
    with factory() as s:
        assert _assess(s, tmp_path, "192.168.1.5", WINDOWS).level == 0
        assert _assess(s, tmp_path, "100.100.1.1", WINDOWS).level == 0
        first = _assess(s, tmp_path, TOR, WINDOWS)
        assert first.level == 0 and first.learning                  # nothing known yet: the app learns


def test_country_device_and_network_signals(tmp_path, factory):
    _geo(tmp_path)
    with factory() as s:
        _seen(s, tmp_path, 1, DE_ISP, n=3)
        assert _assess(s, tmp_path, DE_ISP).level == 0
        spain = _assess(s, tmp_path, ES_ISP)
        assert spain.reasons == ["country_foreign"] and spain.level == 1 and spain.place.country == "ES"
        thief = _assess(s, tmp_path, ES_ISP, WINDOWS)
        assert thief.reasons == ["country_foreign", "device_new"] and thief.level == 2
        assert _assess(s, tmp_path, HETZNER).reasons == ["hosting"]             # no "new network" on top
        assert _assess(s, tmp_path, TOR, WINDOWS).level == 2
        # allowed by the admin: only "new for this user"
        p = loginlog.load_protection(s)
        p.countries = ["ES"]
        assert _assess(s, tmp_path, ES_ISP, protection=p).reasons == ["country_new"]
        assert _assess(s, tmp_path, ES_ISP, WINDOWS, protection=p).level == 1
        # a trip for this user, not for another one
        p = loginlog.Protection(travel=[{"user": 1, "country": "ES", "until": "2026-12-20"}]).clean()
        assert _assess(s, tmp_path, ES_ISP, protection=p).reasons == ["country_new"]
        assert _assess(s, tmp_path, ES_ISP, uid=2, protection=p).learning
        # switched off: never anything
        assert _assess(s, tmp_path, TOR, WINDOWS, protection=loginlog.Protection(risk=False)).level == 0


def test_only_trusted_sign_ins_teach(tmp_path, factory):
    _geo(tmp_path)
    with factory() as s:
        _seen(s, tmp_path, 1, DE_ISP, n=2)
        _seen(s, tmp_path, 1, ES_ISP, WINDOWS, outcome="allowed_risky", risk=1)      # not answered yet
        assert "country_foreign" in _assess(s, tmp_path, ES_ISP, WINDOWS).reasons
        _seen(s, tmp_path, 1, ES_ISP, WINDOWS, outcome="allowed_risky", risk=2, confirmed="no")
        assert _assess(s, tmp_path, ES_ISP, WINDOWS).level == 2                       # "not me" never counts
        _seen(s, tmp_path, 1, ES_ISP, WINDOWS, outcome="allowed_risky", risk=1, confirmed="yes")
        assert _assess(s, tmp_path, ES_ISP, WINDOWS).level == 0                       # "yes, that was me"
        # what another user did teaches the installation's countries, not this user's devices
        _seen(s, tmp_path, 2, US_ISP, IPHONE, n=1)
        assert _assess(s, tmp_path, US_ISP).reasons == ["country_new"]


def test_travel_guessing_and_hour(tmp_path, factory):
    _geo(tmp_path)
    with factory() as s:
        _seen(s, tmp_path, 1, DE_ISP, n=2, ago=timedelta(days=2))
        _seen(s, tmp_path, 1, US_ISP, ago=timedelta(hours=1))
        assert "travel" in _assess(s, tmp_path, DE_ISP).reasons                       # America an hour ago
        assert "travel" not in _assess(s, tmp_path, DE_ISP, now=NOW + timedelta(hours=8)).reasons
        with tenancy.as_user(1):
            set_user_value(s, loginwatch.FAIL_KEY, {"count": 12, "last_at": (NOW - timedelta(hours=2)).isoformat()})
        assert "guessed" in _assess(s, tmp_path, DE_ISP, now=NOW + timedelta(hours=8)).reasons
        assert "guessed" not in _assess(s, tmp_path, DE_ISP, now=NOW + timedelta(days=2)).reasons
    with factory() as s:
        _seen(s, tmp_path, 3, DE_ISP, n=25, at_hour=10)
        night = NOW.replace(hour=3)
        assert _assess(s, tmp_path, DE_ISP, uid=3, now=night).reasons == ["hour_unusual"]
        assert _assess(s, tmp_path, DE_ISP, uid=3, now=night).level == 0
        assert _assess(s, tmp_path, DE_ISP, WINDOWS, uid=3, now=night).level == 1
        assert _assess(s, tmp_path, DE_ISP, uid=3, now=NOW.replace(hour=11)).reasons == []


def test_sign_ins_before_the_update_count_as_known(tmp_path, factory):
    _geo(tmp_path)
    with factory() as s:
        with tenancy.as_user(1):
            set_user_value(s, loginwatch.SEEN_KEY, {"ips": [DE_ISP], "agents": ["iPhone/Safari"], "sessions": {}})
        a = _assess(s, tmp_path, DE_ISP)
        assert not a.learning and a.level == 0
        assert _assess(s, tmp_path, ES_ISP, WINDOWS).level == 2


def test_plan_step_up(factory):
    with factory() as s:
        assert loginrisk.plan_step_up(s, 1, [["password"]], ["password"]) == ("none", [])
        assert loginrisk.plan_step_up(s, 1, [["password", "totp"]], ["password"])[0] == "covered"
        assert loginrisk.plan_step_up(s, 1, [["passkey"], ["password", "totp"]], ["passkey"])[0] == "covered"
        with tenancy.as_user(1):
            auth.set_password(s, PASSWORD[1])
            row = auth.start_totp(s, "Handy")
            assert auth.confirm_totp(s, row.id, auth.totp_code(row.data["secret"], int(time.time() // 30)))
        assert loginrisk.plan_step_up(s, 1, [["password"]], ["password"]) == ("stepup", [["password", "totp"]])
        assert loginrisk.plan_step_up(s, 1, [["ha"]], ["ha"]) == ("stepup", [["ha", "totp"]])
    assert loginrisk.outcome_of(0, ["password"]) == "ok"
    assert loginrisk.outcome_of(1, ["password", "totp"]) == "allowed_risky"
    assert loginrisk.outcome_of(2, ["password", "totp"]) == "stepup"
    assert loginrisk.outcome_of(2, ["password"]) == "allowed_risky"


# ------------------------------------------------------------------ warnings
def test_alerts_count_up_and_come_back_when_worse(factory):
    with factory() as s:
        a = secalerts.raise_alert(s, "risky", "k1", "warn", data={"user": "Anna"})
        secalerts.raise_alert(s, "risky", "k1", "warn")
        assert a.count == 2 and [x.id for x in secalerts.open_alerts(s, banner=True)] == [a.id]
        secalerts.mark_seen(s, a.id)
        assert secalerts.open_alerts(s, banner=True) == [] and secalerts.open_alerts(s) == [a]
        secalerts.raise_alert(s, "risky", "k1", "warn")
        assert secalerts.open_alerts(s, banner=True) == []                      # the same again: stays away
        secalerts.raise_alert(s, "risky", "k1", "alert")
        assert secalerts.open_alerts(s, banner=True) == [a] and a.severity == "alert"
        assert secalerts.resolve(s, key="k1") == 1 and secalerts.open_alerts(s) == []
        secalerts.raise_alert(s, "risky", "k1", "info")
        assert secalerts.open_alerts(s) == [a] and a.data["user"] == "Anna"    # back, and still about Anna


@pytest.mark.parametrize("url", ["ftp://ha.local/api/webhook/x", "http://ha.local/api/webhook/", "http:///api/webhook/x",
                                 "http://user:pw@ha.local/api/webhook/x", "http://ha.local/api/webhook/x?y=1",
                                 "http://ha.local/api/services/notify", "http://ha.local:99999/api/webhook/x",
                                 "http://ha.local/api/webhook/a/b", "javascript:alert(1)"])
def test_webhook_address_is_checked(url):
    with pytest.raises(secalerts.WebhookError):
        secalerts.check_webhook(url)


def test_webhook_address_examples():
    for url in ("http://homeassistant.local:8123/api/webhook/mail-analyzer-alarm",
                "https://192.168.1.10/api/webhook/AbC_123-x"):
        assert secalerts.check_webhook(url) == url
    assert secalerts.webhook_host("http://h.local:8123/api/webhook/geheim") == "http://h.local:8123/api/webhook/…"


class Receiver:
    """A tiny local stand-in for Home Assistant."""

    def __init__(self, status: int = 200):
        self.bodies, self.paths, outer = [], [], self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                outer.paths.append(self.path)
                outer.bodies.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(status)
                self.end_headers()

            def log_message(self, *args):
                pass
        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/api/webhook/test-alarm"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def receiver():
    r = Receiver()
    yield r
    r.close()


# ------------------------------------------------------------------ in the web app
def _unlock(monkeypatch):
    from mailanalyzer.web import authweb
    monkeypatch.setattr(authweb, "has_unlock", lambda request: True)


def _second(c, uid: int) -> TestClient:
    """Another browser (own cookies) on the same app."""
    other = TestClient(c.app)
    other.secrets = c.secrets
    other.headers["user-agent"] = c.headers.get("user-agent", "testclient")
    return other


def _events(c, uid=None) -> list[LoginEvent]:
    with c.app.state.factory() as s, tenancy.system():
        stmt = select(LoginEvent).order_by(LoginEvent.id)
        if uid is not None:
            stmt = stmt.where(LoginEvent.owner_id == uid)
        return list(s.scalars(stmt))


def _alerts(c) -> list[SecurityAlert]:
    with c.app.state.factory() as s, tenancy.system():
        return list(s.scalars(select(SecurityAlert).order_by(SecurityAlert.id)))


DE_OTHER_ISP = "91.0.1.10"


def _geo_with_a_second_network(data_dir):
    import mmdb_tiny
    from mailanalyzer import geoip
    import test_login_protection as base
    d = geoip.directory(data_dir)
    _install_geo(data_dir)
    (d / geoip.FILES["country"]).write_bytes(mmdb_tiny.country_db({**base.COUNTRY, "91.0.0.0/16": "DE"}, base.EPOCH))
    (d / geoip.FILES["asn"]).write_bytes(mmdb_tiny.asn_db({**base.ASN, "91.0.0.0/16": (64503, "Stadtnetz Beispiel")},
                                                          base.EPOCH))
    geoip.forget()


def _a_while_ago(c, uid: int, days: int = 8) -> None:
    """The sign-ins so far happened some days ago: network and device are familiar by now."""
    with c.app.state.factory() as s, tenancy.system():
        for ev in s.scalars(select(LoginEvent).where(LoginEvent.owner_id == uid)):
            ev.at = ev.at - timedelta(days=days)
        s.commit()


def test_a_session_from_a_fresh_network_cannot_answer_the_question(two, monkeypatch):
    """Review 8, A8-03: a single new network is level 0 – but who came in that way must not
    say "yes, that was me" for a sign-in from abroad and so teach the app that country."""
    _geo_with_a_second_network(two.app.state.config.data_dir)
    _from(monkeypatch, DE_ISP)
    two.headers["user-agent"] = IPHONE
    _sign_in(two, 2)
    _a_while_ago(two, 2)
    thief = _second(two, 2)
    thief.headers["user-agent"] = IPHONE                        # the victim's kind of device
    _from(monkeypatch, DE_OTHER_ISP)
    _sign_in(thief, 2)
    first = _events(two, 2)[-1]
    assert (first.outcome, first.risk, first.reasons) == ("ok", 0, ["network_new"])
    again = _second(two, 2)
    again.headers["user-agent"] = IPHONE
    _sign_in(again, 2)                                          # a second time: the network is "known" now
    assert (_events(two, 2)[-1].risk, _events(two, 2)[-1].reasons or []) == (0, [])
    abroad = _second(two, 2)
    abroad.headers["user-agent"] = IPHONE
    _from(monkeypatch, ES_ISP)
    _sign_in(abroad, 2)
    ev = _events(two, 2)[-1]
    assert ev.ask and ev.risk >= 1
    _from(monkeypatch, DE_OTHER_ISP)
    for c in (thief, again):
        assert "Warst du das?" not in c.get("/").text
        c.post(f"/signin-question/{ev.id}", headers=ORIGIN, data={"answer": "yes"}, follow_redirects=False)
    with two.app.state.factory() as s, tenancy.system():
        assert s.get(LoginEvent, ev.id).confirmed is None
    # Anna herself, where she has been for longer, is asked and may answer
    _from(monkeypatch, DE_ISP)
    _sign_in(two, 2)
    assert "Warst du das?" in two.get("/").text
    two.post(f"/signin-question/{ev.id}", headers=ORIGIN, data={"answer": "no"}, follow_redirects=False)
    with two.app.state.factory() as s, tenancy.system():
        assert s.get(LoginEvent, ev.id).confirmed == "no"


def test_unusual_sign_in_is_asked_later_and_not_in_its_own_session(two, monkeypatch):
    _unlock(monkeypatch)
    _geo(two.app.state.config.data_dir)
    _from(monkeypatch, DE_ISP)
    two.headers["user-agent"] = IPHONE
    _sign_in(two, 2)                                            # learning: usual from now on
    _a_while_ago(two, 2)
    thief = _second(two, 2)
    thief.headers["user-agent"] = WINDOWS
    _from(monkeypatch, ES_ISP)
    _sign_in(thief, 2)                                          # level 2, the code was asked anyway
    ev = _events(two, 2)[-1]
    assert (ev.outcome, ev.risk, ev.ask, ev.country) == ("stepup", 2, True, "ES")
    assert set(ev.reasons) == {"country_foreign", "device_new"}
    page = thief.get("/").text
    assert "Warst du das?" not in page                          # never in the suspicious session itself
    r = thief.post(f"/signin-question/{ev.id}", headers=ORIGIN, data={"answer": "yes"}, follow_redirects=False)
    assert r.headers["location"] == "/"
    assert _events(two, 2)[-1].confirmed is None                # a direct POST does not help either
    # the admin sees the warning
    _from(monkeypatch, DE_ISP)
    _sign_in(two, 1)
    page = two.get("/").text
    assert "Zusätzlicher Faktor verlangt" in page and "Anna" in page and "Spanien" in page
    assert ES_ISP not in page                                   # the banner names no address
    # the real Anna, at home again
    _sign_in(two, 2)
    page = two.get("/").text
    assert "Warst du das?" in page and "Spanien" in page and "Windows/Chrome" in page
    r = two.post(f"/signin-question/{ev.id}", headers=ORIGIN, data={"answer": "no"}, follow_redirects=False)
    assert r.headers["location"] == "/?notme=1"
    assert "Jemand kannte dein Passwort" in two.get(r.headers["location"]).text
    assert thief.get("/stats", follow_redirects=False).status_code in (303, 401)   # the intruder is out
    assert two.get("/stats", follow_redirects=False).status_code == 200           # Anna stays
    assert _events(two, 2)[-2].confirmed == "no"
    kinds = {a.kind: a for a in _alerts(two)}
    assert kinds["not_me"].severity == "alert" and kinds["not_me"].resolved_at is None
    assert "Warst du das?" not in two.get("/").text


def test_yes_settles_the_warning_and_teaches_the_place(two, monkeypatch):
    _geo(two.app.state.config.data_dir)
    _from(monkeypatch, DE_ISP)
    two.headers["user-agent"] = IPHONE
    _sign_in(two, 2)
    _a_while_ago(two, 2)
    _from(monkeypatch, ES_ISP)
    _sign_in(two, 2)                                            # Anna on holiday with her own iPhone: level 1
    ev = _events(two, 2)[-1]
    assert (ev.outcome, ev.risk) == ("allowed_risky", 1)
    assert "Warst du das?" not in two.get("/").text             # not in this (unusual) session
    [alert] = _alerts(two)
    assert alert.kind == "risky" and alert.severity == "warn" and alert.data["country"] == "ES"
    _from(monkeypatch, DE_ISP)
    _sign_in(two, 2)
    r = two.post(f"/signin-question/{ev.id}", headers=ORIGIN, data={"answer": "yes", "back": "/contacts"},
                 follow_redirects=False)
    assert r.headers["location"] == "/contacts"
    assert _alerts(two)[0].resolved_at is not None and _events(two, 2)[-2].confirmed == "yes"
    _from(monkeypatch, ES_ISP)
    _sign_in(two, 2)
    assert _events(two, 2)[-1].risk == 0                        # Spain is known now


def test_wrong_code_after_the_right_password(two, monkeypatch):
    _geo(two.app.state.config.data_dir)
    _from(monkeypatch, DE_ISP)
    _sign_in(two, 2)
    _a_while_ago(two, 2)
    two.cookies.clear()
    two.post("/login/password", headers=ORIGIN, data={"username": NAMES[2], "password": PASSWORD[2], "next": "/"})
    for _ in range(2):
        r = two.post("/login/totp", headers=ORIGIN, data={"code": "000000", "next": "/"}, follow_redirects=False)
        assert "error=totp" in r.headers["location"]
    failed = [e for e in _events(two, 2) if e.outcome == "stepup_failed"]
    assert len(failed) == 2 and [e.ask for e in failed] == [True, False]       # one question per attempt
    assert _alerts(two)[-1].kind == "stepup"
    # a typo: the same attempt gets through – no question, the warning is settled
    code = auth.totp_code(two.secrets[2], int(time.time() // 30))
    with two.app.state.factory() as s, tenancy.system():
        for row in s.scalars(select(AuthCredential).where(AuthCredential.kind == "totp")):
            row.data = {**row.data, "last_counter": -1}
        s.commit()
    r = two.post("/login/totp", headers=ORIGIN, data={"code": code, "next": "/"}, follow_redirects=False)
    assert r.headers["location"] == "/"
    assert all(e.confirmed == "yes" for e in _events(two, 2) if e.outcome == "stepup_failed")
    assert _alerts(two)[-1].resolved_at is not None
    assert "Warst du das?" not in two.get("/").text
    # given up after a wrong code: asked at the next usual sign-in
    two.cookies.clear()
    two.post("/login/password", headers=ORIGIN, data={"username": NAMES[2], "password": PASSWORD[2], "next": "/"})
    two.post("/login/totp", headers=ORIGIN, data={"code": "000000", "next": "/"})
    _sign_in(two, 2)
    page = two.get("/").text
    assert "Warst du das?" in page and "aber den zweiten Faktor nicht" in page


def test_admin_acts_on_warnings(two, monkeypatch):
    _unlock(monkeypatch)
    _geo(two.app.state.config.data_dir)
    _from(monkeypatch, DE_ISP)
    two.headers["user-agent"] = IPHONE
    _sign_in(two, 2)
    holiday = _second(two, 2)
    holiday.headers["user-agent"] = IPHONE
    _from(monkeypatch, ES_ISP)
    _sign_in(holiday, 2)
    [alert] = _alerts(two)
    assert holiday.post(f"/settings/security/alerts/{alert.id}/travel", headers=ORIGIN,
                        follow_redirects=False).status_code in (303, 403)
    assert _alerts(two)[0].resolved_at is None                  # not for a normal user
    _from(monkeypatch, DE_ISP)
    _sign_in(two, 1)
    assert "Spanien für Anna 14 Tage erlauben" in two.get("/").text
    assert "Auffällige Anmeldung" in two.get("/status").text and "Offene Warnungen" in two.get("/stats/logins").text
    r = two.post(f"/settings/security/alerts/{alert.id}/end", headers=ORIGIN, data={"back": "/stats"},
                 follow_redirects=False)
    assert r.headers["location"] == "/stats"
    assert holiday.get("/stats", follow_redirects=False).status_code in (303, 401)
    two.post(f"/settings/security/alerts/{alert.id}/travel", headers=ORIGIN)
    with two.app.state.factory() as s:
        trips = loginlog.load_protection(s).travel
    assert trips[0]["user"] == 2 and trips[0]["country"] == "ES"
    assert _alerts(two)[0].resolved_at is not None
    _from(monkeypatch, ES_ISP)
    _sign_in(holiday, 2)
    assert _events(two, 2)[-1].reasons == ["country_new"] and _events(two, 2)[-1].risk == 0
    # seen: gone from the banner, still on the status page
    a = _alerts(two)[-1] if _alerts(two)[-1].resolved_at is None else None
    with two.app.state.factory() as s:
        b = secalerts.raise_alert(s, "attack", "attack:test", "warn", data={"text": "Mit zusätzlichem Faktor bestätigt."})
        s.commit()
    assert "Ungewöhnlich viele Fehlversuche" in two.get("/").text
    two.post(f"/settings/security/alerts/{b.id}/seen", headers=ORIGIN)
    assert "Ungewöhnlich viele Fehlversuche" not in two.get("/").text
    assert "Ungewöhnlich viele Fehlversuche" in two.get("/status").text
    two.post(f"/settings/security/alerts/{b.id}/resolve", headers=ORIGIN)
    assert "Ungewöhnlich viele Fehlversuche" not in two.get("/status").text
    del a
    # unusual for another reason than the country: nothing to allow
    with two.app.state.factory() as s:
        c = secalerts.raise_alert(s, "risky", "risky:2:DE:test", "warn",
                                  data={"user": "Anna", "uid": 2, "country": "DE", "country_name": "Deutschland",
                                        "reasons": ["network_new", "device_new"], "text": "Zugelassen."})
        s.commit()
    page = two.get("/").text
    assert "Auffällige Anmeldung" in page and "Deutschland für Anna 14 Tage erlauben" not in page
    two.post(f"/settings/security/alerts/{c.id}/travel", headers=ORIGIN)
    with two.app.state.factory() as s:
        assert [t["country"] for t in loginlog.load_protection(s).travel] == ["ES"]
    assert _alerts(two)[-1].resolved_at is None


def _fresh_code(c, uid: int) -> str:
    with c.app.state.factory() as s, tenancy.system():
        for row in s.scalars(select(AuthCredential).where(AuthCredential.kind == "totp")):
            row.data = {**row.data, "last_counter": -1}
        s.commit()
    return auth.totp_code(c.secrets[uid], int(time.time() // 30))


def test_warning_actions_survive_the_security_factor(two, monkeypatch):
    """Leaving the settings ends the step-up, so a button in the banner first asks for the
    factor – afterwards a confirmation page still knows the action (it used to be lost)."""
    _geo(two.app.state.config.data_dir)
    _from(monkeypatch, DE_ISP)
    two.headers["user-agent"] = IPHONE
    _sign_in(two, 2)
    holiday = _second(two, 2)
    _from(monkeypatch, ES_ISP)
    _sign_in(holiday, 2)
    [alert] = _alerts(two)
    _from(monkeypatch, DE_ISP)
    _sign_in(two, 1)
    nav = {**ORIGIN, "sec-fetch-mode": "navigate", "sec-fetch-site": "same-origin"}
    action = f"/settings/security/alerts/{alert.id}/travel"
    assert 'name="back" value="/mail?view=uploads&amp;msg=1"' in two.get("/mail?view=uploads&msg=1").text
    r = two.post(action, headers=nav, data={"back": "/status"}, follow_redirects=False)
    assert r.headers["location"] == "/settings/security/unlock?next=" + action.replace("/", "%2F") + "%3Fback%3D%252Fstatus"
    page = two.get(r.headers["location"]).text
    assert f'name="next" value="{action}?back=%2Fstatus"' in page
    r = two.post("/settings/security/unlock/totp", headers=ORIGIN, follow_redirects=False,
                 data={"code": _fresh_code(two, 1), "next": f"{action}?back=%2Fstatus"})
    assert r.headers["location"] == f"{action}?back=%2Fstatus"
    page = two.get(r.headers["location"]).text
    assert "Spanien für Anna 14 Tage erlauben" in page and 'name="back" value="/status"' in page
    with two.app.state.factory() as s:
        assert loginlog.load_protection(s).travel == []              # nothing happened on the way
    r = two.post(action, headers=nav, data={"back": "/status"}, follow_redirects=False)
    assert r.headers["location"] == "/status"
    with two.app.state.factory() as s:
        assert [t["country"] for t in loginlog.load_protection(s).travel] == ["ES"]
    assert _alerts(two)[0].resolved_at is not None
    # settled or unknown warnings and other actions lead back; a foreign "back" is ignored
    assert two.get(f"{action}?back=%2Fstatus", follow_redirects=False).headers["location"] == "/status"
    for path in (f"/settings/security/alerts/{alert.id}/delete?back=//evil.example",
                 f"/settings/security/alerts/999/end?back=//evil.example"):
        assert two.get(path, follow_redirects=False).headers["location"] in ("/status#alerts", "/mail?view=inbox")
    # not for a normal user, not even the page
    assert holiday.get(action, follow_redirects=False).status_code in (303, 403)
    # "end session" the same way: a new suspicious sign-in, the factor, the page, the action
    _from(monkeypatch, HETZNER)
    _sign_in(holiday, 2)
    risky = [a for a in _alerts(two) if a.resolved_at is None and a.kind in ("risky", "stepup")
             and (a.data or {}).get("outcome") in ("allowed_risky", "stepup")][-1]
    _from(monkeypatch, DE_ISP)
    two.get("/status", headers=nav)                                # leaving the settings ends the step-up
    end = f"/settings/security/alerts/{risky.id}/end"
    r = two.post(end, headers=nav, data={"back": "/stats"}, follow_redirects=False)
    assert r.headers["location"].startswith("/settings/security/unlock?next=" + end.replace("/", "%2F"))
    two.post("/settings/security/unlock/totp", headers=ORIGIN,
             data={"code": _fresh_code(two, 1), "next": f"{end}?back=%2Fstats"})
    assert "Sitzung beenden" in two.get(f"{end}?back=%2Fstats").text
    r = two.post(end, headers=nav, data={"back": "/stats"}, follow_redirects=False)
    assert r.headers["location"] == "/stats"
    assert holiday.get("/stats", follow_redirects=False).status_code in (303, 401)


def test_protection_settings_and_webhook(two, monkeypatch, receiver):
    _unlock(monkeypatch)
    data_dir = two.app.state.config.data_dir
    form = {"risk_form": "1", "risk": "on", "geo": "on", "retention_days": "90", "countries": "de, at",
            "without_factor": "allow", "alert_banner": "on", "webhook": receiver.url, "event_risky": "on",
            "event_not_me": "on"}
    r = two.post("/settings/security/protection", headers=ORIGIN, data=form, follow_redirects=False)
    assert "saved=1" in r.headers["location"]
    with two.app.state.factory() as s:
        p = loginlog.load_protection(s)
        raw = json.dumps(s.get(Setting, loginlog.POLICY_KEY).value)
    assert p.countries == ["AT", "DE"] and p.without_factor == "allow" and not p.alert_status
    assert p.webhook_events == ["risky", "not_me"] and p.link_base == "http://testserver"
    assert "test-alarm" not in raw and secalerts.webhook_url(data_dir, p.webhook) == receiver.url   # encrypted
    page = two.get("/settings/security").text
    assert "test-alarm" not in page and "/api/webhook/…" in page and "Test senden" in page
    r = two.post("/settings/security/webhook/test", headers=ORIGIN, follow_redirects=False)
    assert "saved=webhook" in r.headers["location"]
    assert receiver.bodies[-1]["title"] == "mail-analyzer: Test" and receiver.paths[-1] == "/api/webhook/test-alarm"
    for bad in ({"countries": "DE, Narnia"}, {"webhook": "http://ha.local/api/states"}):
        r = two.post("/settings/security/protection", headers=ORIGIN, data={**form, **bad}, follow_redirects=False)
        assert "error=" in r.headers["location"]
    # a sign-in warning reaches the webhook – without the address it came from
    _geo(data_dir)
    _from(monkeypatch, DE_ISP)
    two.headers["user-agent"] = IPHONE
    _sign_in(two, 2)
    _from(monkeypatch, ES_ISP)
    _sign_in(two, 2)
    body = receiver.bodies[-1]
    assert body["kind"] == "risky" and body["user"] == "Anna" and body["country"] == "ES"
    assert body["url"] == "http://testserver/stats/logins" and ES_ISP not in json.dumps(body)
    assert "Spanien" in body["message"] and "iPhone/Safari" in body["message"]
    # kinds the admin did not choose stay at home; a dead webhook never blocks a sign-in
    n = len(receiver.bodies)
    with two.app.state.factory() as s:
        q = loginlog.load_protection(s)
        q.webhook = secalerts.store_webhook(data_dir, "http://127.0.0.1:9/api/webhook/nobody")
        q.webhook_events = list(loginlog.ALERT_EVENTS)
        loginlog.save_protection(s, q)
        s.commit()
    two.headers["user-agent"] = WINDOWS
    _from(monkeypatch, TOR)
    _sign_in(two, 2)
    assert len(receiver.bodies) == n and two.get("/stats", follow_redirects=False).status_code == 200
    assert _alerts(two)[-1].send_error
    _from(monkeypatch, DE_ISP)
    _sign_in(two, 1)                                            # the admin again
    r = two.post("/settings/security/protection", headers=ORIGIN, data={**form, "webhook": "", "webhook_clear": "on"},
                 follow_redirects=False)
    with two.app.state.factory() as s:
        assert loginlog.load_protection(s).webhook == ""
    # travel entries
    r = two.post("/settings/security/travel", headers=ORIGIN, follow_redirects=False,
                 data={"user": "2", "country": "es", "until": "2099-01-31"})
    assert "saved=1" in r.headers["location"]
    assert "Spanien" in two.get("/settings/security").text
    assert "error=" in two.post("/settings/security/travel", headers=ORIGIN, follow_redirects=False,
                                data={"user": "2", "country": "ES", "until": "2001-01-01"}).headers["location"]
    two.post("/settings/security/travel/remove", headers=ORIGIN, data={"index": "0"})
    with two.app.state.factory() as s:
        assert loginlog.load_protection(s).travel == []


# ------------------------------------------------------------------ a further factor, or a refusal
@pytest.fixture
def single(tmp_path, monkeypatch):
    """One user, "password only", with a code app in reserve; a known place and device."""
    from mailanalyzer.config import AppConfig
    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/one.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    monkeypatch.delenv("MA_AUTH_USER", raising=False)
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    _geo(tmp_path)
    with TestClient(webapp.app) as c:
        with c.app.state.factory() as s:
            with tenancy.as_user(1):
                auth.set_password(s, PASSWORD[1])
                row = auth.start_totp(s, "Handy")
                c.secret = row.data["secret"]
                assert auth.confirm_totp(s, row.id, auth.totp_code(c.secret, int(time.time() // 30) - 1))
            auth.save_settings(s, auth.AuthSettings(level="password", reauth_security=0, reauth_send=0,
                                                    reauth_settings=0, reauth_actions=0))
            _seen(s, tmp_path, 1, DE_ISP, n=3, ago=timedelta(hours=30))
            s.commit()
        c.headers["user-agent"] = IPHONE
        yield c


def _password(c, password=PASSWORD[1]):
    c.cookies.clear()
    return c.post("/login/password", headers=ORIGIN, follow_redirects=False,
                  data={"username": "admin", "password": password, "next": "/stats"})


def test_usual_sign_in_needs_only_the_password(single, monkeypatch):
    _from(monkeypatch, DE_ISP)
    r = _password(single)
    assert r.headers["location"] == "/stats"
    assert _events(single)[-1].outcome == "ok"


def test_very_suspicious_sign_in_asks_the_code(single, monkeypatch):
    _from(monkeypatch, TOR)
    single.headers["user-agent"] = WINDOWS
    r = _password(single)
    assert r.headers["location"].startswith("/login?")                  # not in yet
    page = single.get(r.headers["location"]).text
    assert "Bitte bestätige sie zusätzlich" in page and 'name="code"' in page
    assert single.get("/stats", follow_redirects=False).status_code != 200
    code = auth.totp_code(single.secret, int(time.time() // 30))
    r = single.post("/login/totp", headers=ORIGIN, data={"code": code, "next": "/stats"}, follow_redirects=False)
    assert r.headers["location"] == "/stats"
    ev = _events(single)[-1]
    assert (ev.outcome, ev.risk, ev.factor, ev.ask) == ("stepup", 2, "totp", True)
    assert _alerts(single)[-1].kind == "stepup"


def _strip(r):
    """What an attacker can compare: status, target (without the signed time stamp of the
    error, which differs on every answer), cookie names."""
    import re
    cookies = sorted(c.split("=", 1)[0] for c in r.headers.get_list("set-cookie"))
    return r.status_code, re.sub(r"&es=[0-9a-f]+\.[0-9a-f]+", "&es=…", r.headers.get("location") or ""), cookies


def test_refusal_looks_exactly_like_a_wrong_password(single, monkeypatch):
    from mailanalyzer.web import app as webapp
    with single.app.state.factory() as s:                              # no further factor
        with tenancy.as_user(1):
            s.execute(delete(AuthCredential).where(AuthCredential.kind == "totp"))
        s.commit()
    _from(monkeypatch, TOR)
    single.headers["user-agent"] = WINDOWS
    wrong = _password(single, "falsch-falsch-falsch")
    wrong_page = single.get(wrong.headers["location"]).text
    failures_after_wrong = {k: len(v) for k, v in webapp._failures.items()}
    webapp._failures.clear()
    refused = _password(single)
    refused_page = single.get(refused.headers["location"]).text
    assert _strip(wrong) == _strip(refused)
    assert wrong_page == refused_page and "Passwort falsch." in refused_page
    assert {k: len(v) for k, v in webapp._failures.items()} == failures_after_wrong   # same brakes
    assert single.get("/stats", follow_redirects=False).status_code != 200
    ev = _events(single)[-1]
    assert (ev.outcome, ev.risk, ev.ask) == ("denied", 2, True)
    assert _alerts(single)[-1].kind == "denied" and _alerts(single)[-1].severity == "alert"
    with single.app.state.factory() as s, tenancy.as_user(1):
        # no "fended-off attempts" notice for a refusal with the right password
        from mailanalyzer.settings import user_value
        assert int(user_value(s, loginwatch.FAIL_KEY).get("count") or 0) == 1
    # the next usual sign-in asks
    _from(monkeypatch, DE_ISP)
    single.headers["user-agent"] = IPHONE
    webapp._failures.clear()
    assert _password(single).headers["location"] == "/stats"
    page = single.get("/").text
    assert "Warst du das?" in page and "die App hat das abgelehnt" in page
    # the admin's other rule: allowed and warned at once
    with single.app.state.factory() as s:
        p = loginlog.load_protection(s)
        p.without_factor = "allow"
        loginlog.save_protection(s, p)
        s.commit()
    _from(monkeypatch, TOR)
    single.headers["user-agent"] = WINDOWS
    assert _password(single).headers["location"] == "/stats"
    ev = _events(single)[-1]
    assert (ev.outcome, ev.risk) == ("allowed_risky", 2)
    assert [a for a in _alerts(single) if a.kind == "risky"][0].severity == "alert"


def test_home_assistant_sign_in_steps_up_or_is_refused(ha, monkeypatch):
    from test_ha_login import _go, _logged_in, _refused, make_token
    ha.make(counts_as="full")
    _geo(ha.app.state.config.data_dir)
    with ha.app.state.factory() as s:
        _seen(s, ha.app.state.config.data_dir, 1, DE_ISP, n=3, ago=timedelta(hours=30))
        s.commit()
    ha.headers["user-agent"] = IPHONE
    _from(monkeypatch, DE_ISP)
    assert _go(ha, make_token(ha.key)).headers["location"] == "/stats"            # usual: straight in
    ha.cookies.clear()
    ha.headers["user-agent"] = WINDOWS
    _from(monkeypatch, TOR)
    r = _go(ha, make_token(ha.key))
    assert r.headers["location"].startswith("/login?") and not _logged_in(ha)
    page = ha.get(r.headers["location"]).text
    assert 'name="code"' in page and 'name="password"' not in page
    code = auth.totp_code(ha.secrets[1], int(time.time() // 30))
    r = ha.post("/login/totp", headers=ORIGIN, data={"code": code, "next": "/stats"}, follow_redirects=False)
    assert r.headers["location"] == "/stats" and _logged_in(ha)
    ev = _events(ha, 1)[-1]
    assert (ev.outcome, ev.via, ev.risk) == ("stepup", "ha", 2)
    # without a code app: refused like any other Home Assistant refusal
    with ha.app.state.factory() as s:
        with tenancy.as_user(1):
            s.execute(delete(AuthCredential).where(AuthCredential.kind == "totp"))
        s.execute(delete(AuthSession))
        s.commit()
    ha.cookies.clear()
    _from(monkeypatch, ES_ISP)                  # Tor and Windows are known now (the code was right)
    ha.headers["user-agent"] = "Mozilla/5.0 (Linux; Android 15; Pixel) Gecko/140.0 Firefox/140.0"
    r = _go(ha, make_token(ha.key))
    assert _refused(r) and not _logged_in(ha)
    assert _events(ha, 1)[-1].outcome == "denied"
