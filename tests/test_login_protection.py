"""Sign-in protection, part 1: countries and networks (local look-up), the
sign-in history, the statistics page and the quieter notice about fended-off
attempts. Synthetic geo data only (mmdb_tiny); addresses from global ranges –
Python counts the documentation ranges as private."""

from __future__ import annotations

import gzip
import hashlib
import re
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

import mmdb_tiny
from mailanalyzer import geoip, loginlog, tenancy
from mailanalyzer.db import init_db, make_engine, make_session_factory
from mailanalyzer.models import LoginDaily, LoginEvent, Setting
from test_encryption_web import _sign_in
from test_multi_user import NAMES, ORIGIN, PASSWORD, two  # noqa: F401

pytestmark = pytest.mark.real_access

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
EPOCH = int((NOW - timedelta(days=5)).timestamp())
DE_ISP, DE_ISP_2, ES_ISP, HETZNER, TOR = "46.114.1.10", "46.114.2.20", "88.0.1.5", "5.10.1.1", "185.220.101.5"
COUNTRY = {"46.114.0.0/16": "DE", "88.0.0.0/16": "ES", "5.10.0.0/16": "DE", "185.220.101.0/24": "DE"}
ASN = {"46.114.0.0/16": (3320, "Deutsche Telekom AG"), "88.0.0.0/16": (3352, "Telefonica de Espana"),
       "5.10.0.0/16": (24940, "Hetzner Online GmbH"), "185.220.101.0/24": (208294, "Some Relay e.V.")}
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 Version/26.1 Safari/604.1"


def _install_geo(data_dir, epoch: int = EPOCH) -> None:
    d = geoip.directory(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    (d / geoip.FILES["country"]).write_bytes(mmdb_tiny.country_db(COUNTRY, epoch))
    (d / geoip.FILES["asn"]).write_bytes(mmdb_tiny.asn_db(ASN, epoch))
    (d / geoip.TOR_FILE).write_text("# exits\n185.220.101.5\nkein-eintrag\n", encoding="ascii")
    geoip.forget()


@pytest.fixture
def factory(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path}/t.db")
    init_db(engine)
    yield make_session_factory(engine)
    engine.dispose()


@pytest.fixture(autouse=True)
def _fresh_geo_cache():
    geoip.forget()
    loginlog._fail_rows.clear()
    yield
    geoip.forget()
    loginlog._fail_rows.clear()


# ------------------------------------------------------------------ countries and networks
def test_lookup_country_network_and_kind(tmp_path):
    _install_geo(tmp_path)
    de = geoip.lookup(tmp_path, DE_ISP)
    assert (de.country, de.asn, de.net) == ("DE", 3320, "isp") and "Telekom" in de.asn_org
    assert geoip.lookup(tmp_path, ES_ISP).country == "ES"
    assert geoip.lookup(tmp_path, HETZNER).net == "hosting"
    assert geoip.lookup(tmp_path, TOR).net == "tor"
    assert geoip.lookup(tmp_path, f"::ffff:{DE_ISP}").country == "DE"          # IPv4 in IPv6
    assert geoip.lookup(tmp_path, "192.168.1.20") == geoip.Place(net="home")
    assert geoip.lookup(tmp_path, "100.101.102.103") == geoip.Place(net="tailnet")
    for odd in ("", None, "testclient", "999.1.1.1"):
        assert geoip.lookup(tmp_path, odd) == geoip.Place()
    nowhere = geoip.lookup(tmp_path, "13.1.1.1")                               # not in the files
    assert nowhere.country == "" and nowhere.net == "unknown"


def test_lookup_without_files_or_with_a_broken_file(tmp_path):
    assert geoip.lookup(tmp_path, DE_ISP) == geoip.Place(net="unknown")
    d = geoip.directory(tmp_path)
    d.mkdir(parents=True)
    (d / geoip.FILES["country"]).write_bytes(b"no database at all")
    geoip.forget()
    assert geoip.lookup(tmp_path, DE_ISP).country == ""                         # no exception
    assert geoip.installed(tmp_path) == {}


def test_net_kind():
    assert geoip.net_kind(16509, "Amazon.com, Inc.") == "hosting"
    assert geoip.net_kind(99999, "Example Cloud Hosting Ltd") == "hosting"
    assert geoip.net_kind(36183, "Akamai") == "relay"
    assert geoip.net_kind(3320, "Deutsche Telekom AG") == "isp"
    assert geoip.net_kind(3320, "Deutsche Telekom AG", tor=True) == "tor"
    assert geoip.net_kind(None, "") == "unknown"


def test_validate_refuses_wrong_old_and_incomplete_files(tmp_path):
    good = tmp_path / "c.mmdb"
    good.write_bytes(mmdb_tiny.country_db(COUNTRY, EPOCH))
    assert geoip.validate("country", good, NOW)["type"] == "DBIP-Country-Lite"
    with pytest.raises(geoip.GeoError, match="wrong kind"):
        geoip.validate("asn", good, NOW)
    old = tmp_path / "old.mmdb"
    old.write_bytes(mmdb_tiny.country_db(COUNTRY, int((NOW - timedelta(days=200)).timestamp())))
    with pytest.raises(geoip.GeoError, match="too old"):
        geoip.validate("country", old, NOW)
    future = tmp_path / "future.mmdb"
    future.write_bytes(mmdb_tiny.country_db(COUNTRY, int((NOW + timedelta(days=30)).timestamp())))
    with pytest.raises(geoip.GeoError, match="future"):
        geoip.validate("country", future, NOW)
    partial = tmp_path / "partial.mmdb"
    partial.write_bytes(mmdb_tiny.build([("46.114.0.0/16", {"country": {"iso_code": "DE"}})],
                                        "DBIP-Country-Lite", EPOCH))
    with pytest.raises(geoip.GeoError, match="sample"):
        geoip.validate("country", partial, NOW)
    junk = tmp_path / "junk.mmdb"
    junk.write_bytes(b"\x00" * 100)
    with pytest.raises(geoip.GeoError):
        geoip.validate("country", junk, NOW)


class FakeDownloads:
    """Stands in for geoip._fetch: serves gzip'd synthetic files per month."""

    def __init__(self, published: set[str], epoch: int = EPOCH):
        self.published, self.epoch, self.urls, self.fail = published, epoch, [], None

    def __call__(self, url, dest, limit):
        self.urls.append(url)
        if self.fail:
            raise geoip.GeoError(self.fail)
        if url == geoip.TOR_URL:
            dest.write_bytes(b"185.220.101.5\n185.220.101.6\n")
            return
        month = url.rsplit("-lite-", 1)[1].split(".")[0]
        if month not in self.published:
            raise geoip.NotPublished(url)
        raw = (mmdb_tiny.country_db(COUNTRY, self.epoch) if "country" in url
               else mmdb_tiny.asn_db(ASN, self.epoch))
        dest.write_bytes(gzip.compress(raw))


def test_refresh_monthly_with_fallback_and_backoff(tmp_path, factory, monkeypatch):
    fake = FakeDownloads(published={"2026-11"})
    monkeypatch.setattr(geoip, "_fetch", fake)
    # the 1st of December, nothing installed and December not out yet: November's files
    first = datetime(2026, 12, 1, 3, 0, tzinfo=timezone.utc)
    assert geoip.refresh(tmp_path, factory, now=first)
    st = geoip.status(factory)
    assert st["version"] == "2026-11" and st["tor"]["count"] == 2 and not st["error"]
    assert geoip.lookup(tmp_path, ES_ISP).country == "ES" and geoip.lookup(tmp_path, TOR).net == "tor"
    assert set(geoip.installed(tmp_path)) == {"country", "asn"}
    # an hour later: December is still missing – one try, then a few hours' rest
    fake.urls.clear()
    geoip.refresh(tmp_path, factory, now=first + timedelta(hours=1))
    assert any("2026-12" in u for u in fake.urls)
    assert geoip.status(factory)["pending"] == "2026-12" and geoip.status(factory)["version"] == "2026-11"
    fake.urls.clear()
    geoip.refresh(tmp_path, factory, now=first + timedelta(hours=2))
    assert fake.urls == []                                     # no hammering while it is not out
    # December is out: installed at the next try
    fake.published.add("2026-12")
    geoip.refresh(tmp_path, factory, now=first + timedelta(hours=8))
    assert geoip.status(factory)["version"] == "2026-12" and not geoip.status(factory)["pending"]
    fake.urls.clear()
    geoip.refresh(tmp_path, factory, now=first + timedelta(hours=9))
    assert fake.urls == []                                     # once a month, Tor list daily
    geoip.refresh(tmp_path, factory, now=first + timedelta(hours=40))
    assert fake.urls == [geoip.TOR_URL]


def test_refresh_errors_keep_the_old_files_and_wait(tmp_path, factory, monkeypatch):
    fake = FakeDownloads(published={"2026-12"})
    monkeypatch.setattr(geoip, "_fetch", fake)
    assert geoip.refresh(tmp_path, factory, now=NOW)
    fake.fail = "HTTP 503"
    fake.published.add("2027-01")
    jan = datetime(2027, 1, 2, tzinfo=timezone.utc)
    geoip.refresh(tmp_path, factory, now=jan)
    st = geoip.status(factory)
    assert st["error"] == "HTTP 503" and st["version"] == "2026-12"
    assert geoip.lookup(tmp_path, DE_ISP).country == "DE"     # last month's files still work
    fake.urls.clear()
    geoip.refresh(tmp_path, factory, now=jan + timedelta(hours=1))
    assert fake.urls == []
    fake.fail = None
    geoip.refresh(tmp_path, factory, now=jan + timedelta(hours=7))
    assert geoip.status(factory)["version"] == "2027-01" and not geoip.status(factory)["error"]


def test_refresh_refuses_a_wrong_file(tmp_path, factory, monkeypatch):
    def wrong(url, dest, limit):
        dest.write_bytes(gzip.compress(mmdb_tiny.asn_db(ASN, EPOCH)) if "country" in url
                         else b"185.220.101.5\n")
    monkeypatch.setattr(geoip, "_fetch", wrong)
    geoip.refresh(tmp_path, factory, now=NOW)
    assert "wrong kind" in geoip.status(factory)["error"]
    assert not (geoip.directory(tmp_path) / geoip.FILES["country"]).exists()
    assert not list(geoip.directory(tmp_path).glob(".*part"))  # nothing half-written stays


def test_refresh_switched_off_unless_asked(tmp_path, factory, monkeypatch):
    fake = FakeDownloads(published={"2026-12"})
    monkeypatch.setattr(geoip, "_fetch", fake)
    assert not geoip.refresh(tmp_path, factory, now=NOW, enabled=False)
    assert fake.urls == []
    with factory() as s:
        geoip.request_refresh(s)                               # the admin's "update now"
        s.commit()
    assert geoip.refresh(tmp_path, factory, now=NOW, enabled=False)
    geoip.remove(tmp_path)
    assert geoip.installed(tmp_path) == {} and geoip.lookup(tmp_path, DE_ISP).country == ""


def test_fetch_only_over_https_to_public_addresses():
    with pytest.raises(geoip.GeoError, match="https"):
        geoip._fetch("http://download.db-ip.com/x", None, 10)
    with pytest.raises(geoip.GeoError):
        geoip._fetch("https://127.0.0.1/x", None, 10)


# ------------------------------------------------------------------ the history
def test_record_counts_and_events(tmp_path, factory):
    _install_geo(tmp_path)
    with factory() as s:
        ev = loginlog.record(s, tmp_path, owner_id=1, outcome="ok", factor="password", ip=ES_ISP,
                             user_agent=IPHONE, session="a" * 64, now=NOW)
        assert (ev.country, ev.net, ev.device, ev.session) == ("ES", "isp", "iPhone/Safari", "a" * 16)
        loginlog.record(s, tmp_path, owner_id=None, outcome="failed", factor="password", ip=HETZNER, now=NOW)
        loginlog.record(s, tmp_path, owner_id=None, outcome="failed", factor="password", ip=HETZNER, now=NOW)
        loginlog.record(s, tmp_path, owner_id=1, outcome="nonsense", ip=TOR, now=NOW)
        s.commit()
        with tenancy.system():
            daily = {(r.owner_id, r.outcome, r.net, r.country): r.count for r in s.scalars(select(LoginDaily))}
            assert daily == {(1, "ok", "isp", "ES"): 1, (0, "failed", "hosting", "DE"): 2,
                             (1, "failed", "tor", "DE"): 1}
            events = list(s.scalars(select(LoginEvent).order_by(LoginEvent.id)))
        assert [e.owner_id for e in events] == [1, None, None, 1]
        assert events[0].reasons is None and events[0].ask is False


def test_failed_attempts_are_stored_one_by_one_only_up_to_a_limit(tmp_path, factory, monkeypatch):
    monkeypatch.setattr(loginlog, "MAX_FAILED_ROWS", 3)
    with factory() as s:
        for _ in range(10):
            loginlog.record(s, tmp_path, owner_id=None, outcome="failed", ip=DE_ISP, now=NOW)
        loginlog.record(s, tmp_path, owner_id=1, outcome="ok", ip=DE_ISP, now=NOW)
        loginlog.record(s, tmp_path, owner_id=1, outcome="denied", ip=DE_ISP, now=NOW)   # always kept
        s.commit()
        with tenancy.system():
            assert s.scalar(select(func.count()).select_from(LoginEvent)) == 5
            assert s.scalar(select(func.sum(LoginDaily.count))) == 12             # all counted


def test_cleanup_keeps_counts_longer_than_single_events(tmp_path, factory):
    with factory() as s:
        loginlog.record(s, tmp_path, owner_id=1, outcome="ok", ip=DE_ISP, now=NOW - timedelta(days=100))
        loginlog.record(s, tmp_path, owner_id=1, outcome="ok", ip=DE_ISP, now=NOW - timedelta(days=500))
        loginlog.record(s, tmp_path, owner_id=1, outcome="ok", ip=DE_ISP, now=NOW - timedelta(days=2))
        s.commit()
        with tenancy.system():
            assert loginlog.cleanup(s, 90, now=NOW) == 2
            s.commit()
            assert s.scalar(select(func.count()).select_from(LoginEvent)) == 1
            assert s.scalar(select(func.count()).select_from(LoginDaily)) == 2      # the 500-day one is gone


def test_build_statistics(tmp_path, factory):
    _install_geo(tmp_path)
    from mailanalyzer.models import AppUser
    today = NOW.date()
    with factory() as s:
        with tenancy.system():
            s.add(AppUser(username="anna", display_name="Anna", role="user"))
            s.flush()
        for ip, outcome, owner in [(DE_ISP, "ok", 1), (DE_ISP_2, "ok", 1), (ES_ISP, "allowed_risky", 1),
                                   (HETZNER, "failed", None), (HETZNER, "failed", 1), (TOR, "denied", 1),
                                   (DE_ISP, "ok", 2)]:
            loginlog.record(s, tmp_path, owner_id=owner, outcome=outcome, ip=ip, now=NOW)
        s.commit()
        with tenancy.as_user(1):
            mine = loginlog.build(s, 7, everyone=False, today=today)
        assert mine.totals == {"ok": 3, "failed": 1, "blocked": 1, "risky": 1}
        assert mine.failed_by_net == {"hosting": 1, "tor": 1}
        assert len(mine.per_day) == 7 and mine.per_day[-1][0] == today and mine.per_day[-1][1]["ok"] == 3
        assert {c for c, _, _ in mine.countries} == {"DE", "ES"} and mine.users == []
        assert all(e.owner_id == 1 for e in mine.recent)
        with tenancy.as_user(1):
            everyone = loginlog.build(s, 7, everyone=True, today=today)
        assert everyone.totals["ok"] == 4 and everyone.unknown_names == 1
        assert {u["id"] for u in everyone.users} == {1, 2}
        assert everyone.networks[0][0] == "Deutsche Telekom AG"


def test_protection_settings_are_cleaned(factory):
    with factory() as s:
        p = loginlog.load_protection(s)
        assert p.risk and p.geo and p.without_factor == "deny" and p.ai_provider is None and not p.ai_cloud_ok
        p.countries = ["de", "XX", 7, "es", "DE"]
        p.travel = [{"user": 2, "country": "es", "until": "2026-12-20"}, {"country": "QQ", "until": "2026-12-20"},
                    {"country": "FR", "until": "bald"}, "kaputt"]
        p.retention_days, p.without_factor, p.webhook_events = 5, "vielleicht", ["risky", "erfunden"]
        loginlog.save_protection(s, p)
        s.commit()
        q = loginlog.load_protection(s)
        assert q.countries == ["DE", "ES"] and q.retention_days == 7 and q.without_factor == "deny"
        assert q.travel == [{"user": 2, "country": "ES", "until": "2026-12-20"}]
        assert q.webhook_events == ["risky"]
        assert q.trips_for(2, date(2026, 12, 20)) == {"ES"} and q.trips_for(2, date(2026, 12, 21)) == set()
        assert q.trips_for(1, date(2026, 12, 10)) == set()


def test_country_names():
    from mailanalyzer import countries
    assert countries.name("DE", "de") == "Deutschland" and countries.name("DE", "en") == "Germany"
    assert countries.continent("ES") == countries.continent("DE") != countries.continent("US")
    assert countries.valid("es") and not countries.valid("ZZ") and not countries.valid("Deutschland")


# ------------------------------------------------------------------ in the web app
def _from(monkeypatch, ip: str) -> None:
    from mailanalyzer.web import app as webapp
    monkeypatch.setattr(webapp, "client_ip", lambda request: ip)


def _wrong(c, name: str = NAMES[2]):
    c.cookies.clear()
    return c.post("/login/password", headers=ORIGIN, follow_redirects=False,
                  data={"username": name, "password": "falsch-falsch-falsch", "next": "/"})


def test_wrong_password_and_unknown_name_look_the_same(two):
    """Several users: the answer names neither which part was wrong nor whether the name exists."""
    known, unknown = _wrong(two), _wrong(two, "niemand-hier")

    def unsigned(location: str) -> str:     # es= signs the error with the second it was sent in
        assert "&es=" in location
        return re.sub(r"&es=[0-9a-f]+\.[0-9a-f]+", "", location)
    assert unsigned(known.headers["location"]) == unsigned(unknown.headers["location"])
    assert "error=credentials" in known.headers["location"]
    page = two.get(known.headers["location"]).text
    assert "Benutzername oder Passwort falsch." in page
    with two.app.state.factory() as s, tenancy.system():
        outcomes = [(e.owner_id, e.outcome) for e in s.scalars(select(LoginEvent).order_by(LoginEvent.id))]
    assert (2, "failed") in outcomes and (None, "failed") in outcomes


def test_sign_in_is_recorded_with_country_and_session(two, monkeypatch):
    from mailanalyzer import auth
    _install_geo(two.app.state.config.data_dir)
    _from(monkeypatch, ES_ISP)
    two.headers["user-agent"] = IPHONE
    _sign_in(two, 2)
    token = two.cookies.get(auth.COOKIE)
    with two.app.state.factory() as s, tenancy.as_user(2):
        ev = loginlog.event_of_session(s, hashlib.sha256(token.encode()).hexdigest())
        assert ev is not None and ev.outcome == "ok" and ev.factor == "totp"
        assert (ev.country, ev.net, ev.device, ev.ip) == ("ES", "isp", "iPhone/Safari", ES_ISP)
    with two.app.state.factory() as s, tenancy.as_user(1):
        assert loginlog.event_of_session(s, hashlib.sha256(token.encode()).hexdigest()) is None   # not hers


def test_notice_only_for_experts_and_can_be_switched_off(two, monkeypatch):
    from mailanalyzer import settings as app_settings
    from mailanalyzer.web import app as webapp
    for _ in range(2):
        _wrong(two)
    webapp._failures.clear()
    _sign_in(two, 2)
    page = two.get("/").text
    assert "wurden 2 Anmeldeversuche mit falschem Passwort abgewehrt" in page and "Nicht mehr melden" in page
    r = two.post("/settings/security/notice", headers=ORIGIN, data={"off": "1"}, follow_redirects=False)
    assert r.status_code == 303
    with two.app.state.factory() as s, tenancy.as_user(2):
        assert loginlog.prefs(s) == {"notify_failed": False}
    _wrong(two)
    webapp._failures.clear()
    _sign_in(two, 2)
    assert "mit falschem Passwort abgewehrt" not in two.get("/").text
    # simple view: never, even with the switch on
    with two.app.state.factory() as s, tenancy.as_user(2):
        loginlog.save_prefs(s, True)
        app_settings.save_ui(s, two.app.state.config, {"view": "simple"})
        s.commit()
    _wrong(two)
    webapp._failures.clear()
    _sign_in(two, 2)
    assert "mit falschem Passwort abgewehrt" not in two.get("/").text
    # the statistics show them anyway
    page = two.get("/stats/logins?mine=1&days=7").text
    assert "abgewehrte Versuche" in page


def test_statistics_show_own_or_for_admins_everybody(two, monkeypatch):
    from mailanalyzer.web import app as webapp
    _install_geo(two.app.state.config.data_dir)
    _from(monkeypatch, DE_ISP)
    _sign_in(two, 1)
    _from(monkeypatch, ES_ISP)
    _wrong(two)
    webapp._failures.clear()
    _sign_in(two, 2)
    page = two.get("/stats/logins").text
    assert two.get("/stats/logins").status_code == 200
    assert ES_ISP in page and DE_ISP not in page and "Spanien" in page
    assert "Zweiter Faktor" not in page                                   # the users table is the admin's
    _from(monkeypatch, DE_ISP)
    _sign_in(two, 1)
    page = two.get("/stats/logins").text
    assert ES_ISP in page and DE_ISP in page and "Zweiter Faktor" in page and "Anna" in page
    mine = two.get("/stats/logins?mine=1").text
    assert ES_ISP not in mine and DE_ISP in mine
    for days in (7, 90, 365, 12345):
        assert two.get(f"/stats/logins?days={days}").status_code == 200
    assert "IP Geolocation by DB-IP" in page


def test_security_page_and_admin_settings(two, monkeypatch, tmp_path):
    from mailanalyzer.web import authweb
    monkeypatch.setattr(authweb, "has_unlock", lambda request: True)
    data_dir = two.app.state.config.data_dir
    _install_geo(data_dir)
    page = two.get("/settings/security").text
    assert 'id="protection"' in page and "Länder- und Netzdaten" in page and "DBIP-Country-Lite" in page
    r = two.post("/settings/security/protection", headers=ORIGIN, follow_redirects=False,
                 data={"retention_days": "30"})                              # geo switched off
    assert r.status_code == 303 and "saved=1" in r.headers["location"]
    assert geoip.installed(data_dir) == {} and not (geoip.directory(data_dir) / geoip.TOR_FILE).exists()
    with two.app.state.factory() as s:
        p = loginlog.load_protection(s)
        assert not p.geo and p.retention_days == 30
    r = two.post("/settings/security/protection", headers=ORIGIN, follow_redirects=False,
                 data={"geo": "on", "retention_days": "viele"})
    assert "error=" in r.headers["location"]
    r = two.post("/settings/security/protection", headers=ORIGIN, follow_redirects=False,
                 data={"geo": "on", "retention_days": "90"})
    with two.app.state.factory() as s:
        assert loginlog.load_protection(s).geo
        assert s.get(Setting, geoip.REQUEST_KEY) is not None                # the worker fetches soon
    r = two.post("/settings/security/geoip/refresh", headers=ORIGIN, follow_redirects=False)
    assert "saved=geo" in r.headers["location"]
    # a normal user: own switch only
    _sign_in(two, 2)
    page = two.get("/settings/security").text
    assert 'id="protection"' in page and "Länder- und Netzdaten" not in page
    r = two.post("/settings/security/protection", headers=ORIGIN, follow_redirects=False, data={"geo": "on"})
    assert r.status_code in (303, 403) and "saved" not in r.headers.get("location", "")
    assert two.post("/settings/security/geoip/refresh", headers=ORIGIN,
                    follow_redirects=False).status_code in (303, 403)
    r = two.post("/settings/security/loginwatch", headers=ORIGIN, follow_redirects=False, data={})
    assert r.status_code == 303
    with two.app.state.factory() as s, tenancy.as_user(2):
        assert loginlog.prefs(s) == {"notify_failed": False}
    with two.app.state.factory() as s, tenancy.as_user(1):
        assert loginlog.prefs(s) == {"notify_failed": True}                # the admin's stays


def test_single_user_says_password_wrong(tmp_path, monkeypatch):
    """One user only: there is no name to guess, the shorter text is fine."""
    from fastapi.testclient import TestClient

    from mailanalyzer import auth
    from mailanalyzer.config import AppConfig
    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/one.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    monkeypatch.delenv("MA_AUTH_USER", raising=False)
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    with TestClient(webapp.app) as c:
        with c.app.state.factory() as s:
            with tenancy.as_user(1):
                auth.set_password(s, PASSWORD[1])
            auth.save_settings(s, auth.AuthSettings(level="password"))
            s.commit()
        r = c.post("/login/password", headers=ORIGIN, follow_redirects=False,
                   data={"username": "admin", "password": "falsch-falsch-falsch", "next": "/"})
        assert "error=password" in r.headers["location"]
        assert "Passwort falsch." in c.get(r.headers["location"]).text
