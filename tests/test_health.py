"""Notices for admins about attacks, the setup and the health of the installation
(sign-in protection, part 4): each condition keeps one warning open, counts it
up only when it gets worse, settles it when it clears, names no address."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from mailanalyzer import health, secalerts, tenancy
from mailanalyzer.models import Account, AppUser, LoginDaily, LoginEvent, SecurityAlert, Setting
from test_login_protection import factory  # noqa: F401

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _config(tmp_path, backup=False, accounts=()):
    """accounts: ids of the mailboxes that are set up (or (id, display name, enabled))."""
    rows = [a if isinstance(a, tuple) else (a, "", True) for a in accounts]
    return SimpleNamespace(data_dir=str(tmp_path), backup=SimpleNamespace(enabled=backup), all_accounts=[
        SimpleNamespace(id=i, display_name=name, enabled=on) for i, name, on in rows])


def _open(factory) -> dict[str, SecurityAlert]:
    with factory() as s, tenancy.system():
        return {a.key: a for a in s.scalars(select(SecurityAlert).where(SecurityAlert.resolved_at.is_(None)))}


@pytest.fixture(autouse=True)
def _enough_space(monkeypatch):
    monkeypatch.setattr(health.shutil, "disk_usage", lambda p: _disk(500 * GIB, 200 * GIB))


GIB = 2**30


def _disk(total, free):
    return SimpleNamespace(total=total, used=total - free, free=free)


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(secalerts, "notify", lambda factory, data_dir, alert_id: out.append(alert_id))
    return out


def _users(s, n):
    for i in range(1, n + 1):
        s.merge(AppUser(id=i, username=f"user{i}", display_name=f"Person {i}", role="admin" if i == 1 else "user"))


def test_many_failed_sign_ins(tmp_path, factory, sent):
    with factory() as s:
        for d in range(1, 31):
            s.add(LoginDaily(day=(NOW - timedelta(days=d)).date(), owner_id=0, outcome="failed", net="hosting",
                             country="", count=80))
        s.add(LoginDaily(day=NOW.date(), owner_id=0, outcome="failed", net="hosting", country="", count=700))
        s.commit()
    health.worker_checks(_config(tmp_path), factory, NOW)
    assert _open(factory) == {}                                 # 700 < 10 × 80: an ordinary day here
    with factory() as s:
        s.get(LoginDaily, (NOW.date(), 0, "failed", "hosting", "")).count = 900
        s.commit()
    new = health.worker_checks(_config(tmp_path), factory, NOW)
    alert = _open(factory)[f"attack:volume:{NOW.date().isoformat()}"]
    assert alert.kind == "attack" and alert.data["args"] == {"n": 900, "avg": 80} and sent == new == [alert.id]
    assert health.worker_checks(_config(tmp_path), factory, NOW) == []      # still open: not again
    assert _open(factory)[alert.key].count == 1


def test_distributed_guessing_and_spraying(tmp_path, factory, sent):
    with factory() as s:
        _users(s, 4)
        for i in range(20):                                     # 20 addresses against user 2
            s.add(LoginEvent(owner_id=2, at=NOW - timedelta(minutes=i), outcome="failed", ip=f"5.10.0.{i}"))
        for uid in (1, 2, 3, 4):                                # one address against every user
            s.add(LoginEvent(owner_id=uid, at=NOW - timedelta(minutes=5), outcome="failed", ip="88.0.0.9"))
        s.add(LoginEvent(owner_id=3, at=NOW - timedelta(hours=3), outcome="failed", ip="1.2.3.4"))
        s.commit()
    health.worker_checks(_config(tmp_path), factory, NOW)
    alerts = _open(factory)
    day = NOW.date().isoformat()
    assert alerts[f"attack:distributed:2:{day}"].data["user"] == "Person 2"
    assert alerts[f"attack:spray:{day}"].data["args"] == {"users": 4}
    text = json.dumps([a.data for a in alerts.values()])
    assert "88.0.0.9" not in text and "5.10.0." not in text     # never an address


def test_sync_backup_disk_and_geo(tmp_path, factory, sent, monkeypatch):
    with factory() as s:
        _users(s, 2)
        s.add(Account(id="a", name="Privat", host="imap.example.org", username="u", owner_id=2,
                      created_at=NOW - timedelta(days=9), last_sync_at=NOW - timedelta(hours=30), last_error="x"))
        s.add(Account(id="b", name="Neu", host="imap.example.org", username="u", owner_id=1,
                      created_at=NOW - timedelta(hours=2), last_error="x"))       # just added: not yet
        s.add(Setting(key="backup:status", value={"ok": True, "last_success_at": (NOW - timedelta(days=3)).isoformat()}))
        s.commit()
    monkeypatch.setattr(health.shutil, "disk_usage", lambda p: _disk(32 * GIB, GIB // 2))   # small disk, full
    health.worker_checks(_config(tmp_path, backup=True, accounts=["a", "b"]), factory, NOW)
    alerts = _open(factory)
    assert alerts["health:sync"].data["args"] == {"name": "Privat"} and alerts["health:sync"].data["user"] == "Person 2"
    assert alerts["health:sync"].data["link"] == "/status#acc-a"
    assert alerts["health:backup"].data["text"] == health.TEXTS["backup_old"]
    assert alerts["health:disk"].severity == "alert" and alerts["health:disk"].data["args"] == {"gib": 0.5, "pct": 1.6}
    # all cleared: settled by themselves
    with factory() as s:
        s.get(Account, "a").last_error = None
        s.get(Setting, "backup:status").value = {"ok": True, "last_success_at": NOW.isoformat()}
        s.commit()
    monkeypatch.setattr(health.shutil, "disk_usage", lambda p: _disk(460 * GIB, 15 * GIB))   # 3 %, but 15 GiB
    health.worker_checks(_config(tmp_path, backup=True, accounts=["a", "b"]), factory, NOW)
    assert _open(factory) == {}
    # a failed run comes back as a new warning
    with factory() as s:
        s.get(Setting, "backup:status").value = {"ok": False, "error": "disk full"}
        s.commit()
    assert len(health.worker_checks(_config(tmp_path, backup=True), factory, NOW)) == 1
    assert _open(factory)["health:backup"].data["text"] == "Der letzte Backup-Lauf ist fehlgeschlagen: disk full"


def test_one_broken_check_stops_no_other(tmp_path, factory, sent, monkeypatch):
    def broken(r):
        raise RuntimeError("boom")
    monkeypatch.setattr(health, "attack_checks", broken)
    monkeypatch.setattr(health.shutil, "disk_usage", lambda p: _disk(64 * GIB, 2 * GIB))
    health.worker_checks(_config(tmp_path), factory, NOW)
    assert _open(factory)["health:disk"].severity == "warn"


def test_worker_heartbeat(tmp_path, factory, sent):
    health.web_checks(factory, tmp_path, NOW)
    assert _open(factory) == {}                                 # never reported: no worker meant to run
    health.beat(factory, NOW - timedelta(minutes=20))
    health.web_checks(factory, tmp_path, NOW)
    assert _open(factory)["health:worker"].severity == "alert"
    health.beat(factory, NOW)
    health.web_checks(factory, tmp_path, NOW)
    assert _open(factory) == {}


def test_untrusted_proxy_and_plain_http(tmp_path, factory, sent):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from mailanalyzer.web import proxy
    inner = FastAPI()

    @inner.get("/")
    def root():
        return {}
    app = proxy.ProxyHeaders(inner, proxy.Trusted("127.0.0.1"))
    c = TestClient(app, client=("100.101.1.2", 50000))         # a Tailscale proxy, not trusted
    c.get("/", headers={"X-Forwarded-For": "203.0.113.9"})
    health.web_checks(factory, tmp_path, NOW)
    assert _open(factory) == {}                                 # once proves nothing – anybody can send it
    for ip in ("203.0.113.10", "203.0.113.11"):
        c.get("/", headers={"X-Forwarded-For": ip})
    health.web_checks(factory, tmp_path, NOW)
    assert "health:proxy" in _open(factory)
    outside = TestClient(app, client=("88.0.0.50", 50000))
    outside.get("/")                                            # http from a public address
    health.web_checks(factory, tmp_path, NOW)
    assert "health:http" in _open(factory)
    health._signs.clear()
    health.web_checks(factory, tmp_path, NOW)
    assert _open(factory) == {}


def test_webhook_text_is_translated_with_its_values():
    alert = SecurityAlert(kind="health", key="health:disk", severity="alert", count=1, updated_at=NOW,
                          data={"text": health.TEXTS["disk"], "args": {"gib": 0.8, "pct": 2.5}, "link": "/status"})
    assert "Only 0.8 GiB free" in secalerts.payload(alert, "https://mail.example.org", "en")["message"]
    alert.data["args"] = {}
    assert secalerts.payload(alert)["message"]                  # placeholders without values: never an error


def test_old_geo_data(tmp_path, factory, sent):
    from mailanalyzer import geoip, loginlog
    from test_login_protection import _install_geo
    _install_geo(tmp_path, int((NOW - timedelta(days=61)).timestamp()))
    geoip.forget()
    health.worker_checks(_config(tmp_path), factory, NOW)
    assert _open(factory)["health:geo"].severity == "info"
    with factory() as s:                                        # switched off: no notice about it
        p = loginlog.load_protection(s)
        p.geo = False
        loginlog.save_protection(s, p)
        s.commit()
    health.worker_checks(_config(tmp_path), factory, NOW)
    assert _open(factory) == {}
    geoip.forget()


def _failing(s, *ids):
    for i in ids:
        s.add(Account(id=i, name=f"Name {i}", host="imap.example.org", username="u", owner_id=1,
                      created_at=NOW - timedelta(days=9), last_error="Anmeldung abgelehnt"))


def test_sync_notice_only_for_mailboxes_that_should_synchronise(tmp_path, factory, sent):
    """A mailbox that was removed (or switched off) keeps its last error – no notice for it,
    and an open one settles by itself."""
    with factory() as s:
        _users(s, 1)
        _failing(s, "gone", "off")
        s.commit()
    health.worker_checks(_config(tmp_path, accounts=[("off", "Aus", False)]), factory, NOW)
    assert _open(factory) == {}
    health.worker_checks(_config(tmp_path, accounts=["gone", "off"]), factory, NOW)
    assert _open(factory)["health:sync"].data["args"] == {"n": 2, "names": "Name gone, Name off"}
    health.worker_checks(_config(tmp_path, accounts=[("off", "Aus", False)]), factory, NOW)   # "gone" removed
    assert _open(factory) == {}


def test_sync_notice_names_the_mailboxes(tmp_path, factory, sent):
    from mailanalyzer.i18n import t
    with factory() as s:
        _users(s, 1)
        _failing(s, "a")
        s.commit()
    cfg = lambda *ids: _config(tmp_path, accounts=[(i, f"Postfach {i.upper()}", True) for i in ids])   # noqa: E731
    new = health.worker_checks(cfg("a"), factory, NOW)
    alert = _open(factory)["health:sync"]
    assert sent == new == [alert.id]
    assert t(alert.data["text"], "de", **alert.data["args"]) == \
        "Das Postfach „Postfach A“ synchronisiert seit über 24 Stunden nicht."
    assert secalerts.payload(alert, lang="en")["message"].endswith(
        "The mailbox “Postfach A” has not synchronised for more than 24 hours.")
    with factory() as s:
        _failing(s, "b", "c", "d", "e")
        s.commit()
    assert health.worker_checks(cfg("a", "b", "c"), factory, NOW) == []      # the same warning, new text
    alert = _open(factory)["health:sync"]
    assert alert.count == 1 and t(alert.data["text"], "de", **alert.data["args"]) == \
        "3 Postfächer synchronisieren seit über 24 Stunden nicht: Postfach A, Postfach B, Postfach C."
    health.worker_checks(cfg("a", "b", "c", "d", "e"), factory, NOW)
    alert = _open(factory)["health:sync"]
    assert t(alert.data["text"], "en", **alert.data["args"]) == \
        "5 mailboxes have not synchronised for more than 24 hours: Postfach A, Postfach B, Postfach C and 2 more."


def test_missing_database_role_is_reported_and_settles(tmp_path, factory, sent, monkeypatch):
    """PostgreSQL after a dump was read in by hand: the role that keeps users apart is not in a dump."""
    from mailanalyzer import db
    state = ["no_rights"]
    monkeypatch.setattr(db, "rls_state", lambda conn: state[0])
    health.worker_checks(_config(tmp_path), factory, NOW)
    assert _open(factory)["health:rls"].data["text"] == health.TEXTS["rls"]
    state[0] = "no_role"
    health.worker_checks(_config(tmp_path), factory, NOW)
    assert "health:rls" in _open(factory)
    for fine in ("ok", "off"):
        state[0] = fine
        health.worker_checks(_config(tmp_path), factory, NOW)
        assert _open(factory) == {}



def test_full_backup_has_a_notice_of_its_own(tmp_path, factory, sent):
    """It is no mailbox: a run in which only the full backup failed does not count mailboxes."""
    from mailanalyzer import fullbackup
    cfg = _config(tmp_path, backup=True)
    cfg.backup.full = True
    fresh = (NOW - timedelta(hours=1)).isoformat()
    with factory() as s:
        s.add(Setting(key="backup:status", value={"ok": False, "last_success_at": fresh, "error": "x",
                                                  "stats": {"failed": {fullbackup.DIR: fullbackup.NO_PASSWORD}}}))
        s.commit()
    health.worker_checks(cfg, factory, NOW)
    alerts = _open(factory)
    assert set(alerts) == {"health:backup_full"}
    assert alerts["health:backup_full"].data["text"] == health.TEXTS["backup_full_failed"]
    # written, but long ago
    with factory() as s:
        s.get(Setting, "backup:status").value = {"ok": True, "last_success_at": fresh, "stats": {"failed": {}}}
        s.add(Setting(key=fullbackup.STATUS_KEY, value={"last": {"at": (NOW - timedelta(days=3)).isoformat()}}))
        s.commit()
    health.worker_checks(cfg, factory, NOW)
    assert _open(factory)["health:backup_full"].data["text"] == health.TEXTS["backup_full_old"]
    # a mailbox failed too: both notices
    with factory() as s:
        s.get(Setting, "backup:status").value = {"ok": False, "last_success_at": fresh, "stats": {"failed": {
            fullbackup.DIR: "x", "a": "y"}}}
        s.commit()
    health.worker_checks(cfg, factory, NOW)
    assert set(_open(factory)) == {"health:backup", "health:backup_full"}
    assert _open(factory)["health:backup"].data["text"] == health.TEXTS["backup_partly_one"]
    # switched off: its notice goes
    cfg.backup.full = False
    health.worker_checks(cfg, factory, NOW)
    assert "health:backup_full" not in _open(factory)
