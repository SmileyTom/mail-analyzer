"""The state of all backups in one value (backupstate.py), the dot at the Status icon and the
backup section that fetches itself again."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from mailanalyzer import backup, backupstate, fullbackup, tenancy
from mailanalyzer.config import AppConfig
from mailanalyzer.models import Account, BackupState, Setting

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
JSON = {"origin": "http://testserver", "accept": "application/json"}


def _cfg(enabled=True, full=False, password=None):
    return SimpleNamespace(backup=SimpleNamespace(enabled=enabled, full=full, full_password=lambda: password))


def _set(factory, key, **value):
    with factory() as s:
        row = s.get(Setting, key) or Setting(key=key)
        row.value = value
        s.add(row)
        s.commit()


def _fine(factory, **more):
    """A run an hour ago without errors, the service reporting, a check that passed."""
    at = (NOW - timedelta(hours=1)).isoformat()
    _set(factory, backup.STATUS_KEY, ok=True, running=False, finished_at=at, last_success_at=at,
         heartbeat_at=(NOW - timedelta(minutes=1)).isoformat(), stats={"failed": {}}, **more)
    _set(factory, backup.VERIFY_KEY, at=at, ok=True, accounts=[{"account": "a", "ok": True, "archive": "2026.7z"}])
    with factory() as s:
        if s.get(Account, "a") is None:
            s.add(Account(id="a", name="A", host="h", username="u", last_sync_at=NOW))
            s.add(BackupState(account_id="a", period="2026", content_hash="x" * 64, archive_name="2026.7z",
                              message_count=1, archive_size=1, written_at=NOW))
        s.commit()


def _state(factory, cfg=None):
    with tenancy.system(), factory() as s:
        return backupstate.summary(s, cfg or _cfg(), NOW)


def _texts(state):
    return [(level, text) for level, text, _ in state["problems"]]


def test_switched_off_is_grey_and_all_well_is_green(factory):
    assert _state(factory, _cfg(enabled=False))["color"] == "grey"
    _fine(factory)
    state = _state(factory)
    assert state["color"] == "green" and state["count"] == 0 and not state["running"]
    assert state["parts"]["mails"]["mailboxes"] == 1 and state["parts"]["full"]["on"] is False
    # a full backup that is switched off is a choice, not a problem
    assert _state(factory, _cfg(full=False))["color"] == "green"


def test_what_makes_it_red(factory):
    _fine(factory)
    old = (NOW - timedelta(minutes=30)).isoformat()
    _set(factory, backup.STATUS_KEY, ok=True, finished_at=old, last_success_at=old, heartbeat_at=old, stats={"failed": {}})
    assert _texts(_state(factory)) == [("red", backupstate.TEXTS["silent"])]
    _fine(factory)
    with factory() as s:
        row = s.get(Setting, backup.STATUS_KEY)
        row.value = {**row.value, "ok": False, "stats": {"failed": {"a": "kaputt", "b": "auch"}}}
        s.commit()
    state = _state(factory)
    assert state["color"] == "red" and state["problems"][0][2] == {"n": 2}
    _fine(factory)
    _set(factory, backup.VERIFY_KEY, at=NOW.isoformat(), ok=False,
         accounts=[{"account": "a", "ok": False, "error": "weicht ab"}])
    assert _texts(_state(factory)) == [("red", backupstate.TEXTS["check_failed"])]
    # the full backup, switched on
    _fine(factory)
    assert _texts(_state(factory, _cfg(full=True))) == [("red", backupstate.TEXTS["full_no_password"])]
    _set(factory, fullbackup.STATUS_KEY, last={"at": (NOW - timedelta(days=3)).isoformat()})
    assert _texts(_state(factory, _cfg(full=True, password="p" * 64))) == [("red", backupstate.TEXTS["full_old"])]
    _set(factory, fullbackup.STATUS_KEY, last={"at": NOW.isoformat()},
         restore_test={"at": NOW.isoformat(), "ok": False, "running": False, "error": "x"})
    assert _texts(_state(factory, _cfg(full=True, password="p" * 64))) == [("red", backupstate.TEXTS["full_test"])]
    _set(factory, fullbackup.STATUS_KEY, last={"at": NOW.isoformat()}, check={"at": NOW.isoformat(), "ok": True})
    assert _state(factory, _cfg(full=True, password="p" * 64))["color"] == "green"


def test_what_makes_it_yellow(factory):
    _fine(factory)
    old = (NOW - timedelta(hours=30)).isoformat()
    _set(factory, backup.STATUS_KEY, ok=True, finished_at=old, last_success_at=old,
         heartbeat_at=NOW.isoformat(), stats={"failed": {}})
    assert _texts(_state(factory)) == [("yellow", backupstate.TEXTS["run_old"])]
    _fine(factory)
    with factory() as s:
        s.delete(s.get(Setting, backup.VERIFY_KEY))
        s.commit()
    assert _texts(_state(factory)) == [("yellow", backupstate.TEXTS["never_checked"])]
    # originals are missing in the app: the archives stay as they are – worth a look, nothing is lost
    _fine(factory)
    with factory() as s:
        row = s.get(Setting, backup.STATUS_KEY)
        row.value = {**row.value, "ok": False, "stats": {"failed": {"a": backup.MISSING_ORIGINALS}}}
        s.commit()
    state = _state(factory)
    assert state["color"] == "yellow" and _texts(state) == [("yellow", backupstate.TEXTS["originals"])]


def test_a_mailbox_that_cannot_be_checked_is_fine_while_it_is_fetched(factory):
    """Its archives lie only in the cloud storage. The run has seen everything as long as the
    mailbox is fetched without errors; only when that fails nobody knows what is new in it."""
    _fine(factory)
    _set(factory, backup.VERIFY_KEY, at=NOW.isoformat(), ok=True, skipped=1,
         accounts=[{"account": "a", "ok": False, "skipped": True, "error": backup.NOT_CHECKED}])
    assert _state(factory)["color"] == "green"
    with factory() as s:
        acc = s.get(Account, "a")
        acc.last_error, acc.last_sync_at = "authentication failed", NOW - timedelta(minutes=10)
        s.commit()
    assert _state(factory)["color"] == "green"                      # a hiccup of ten minutes is none yet
    with factory() as s:
        s.get(Account, "a").last_sync_at = NOW - timedelta(hours=3)
        s.commit()
    state = _state(factory)
    assert state["color"] == "yellow" and _texts(state) == [("yellow", backupstate.TEXTS["unfetched"])]
    # a mailbox that can be checked is not judged by its fetching here (that has a notice of its own)
    _set(factory, backup.VERIFY_KEY, at=NOW.isoformat(), ok=True, accounts=[{"account": "a", "ok": True}])
    assert _state(factory)["color"] == "green"


def test_running_and_asked_for(factory):
    _fine(factory)
    assert _state(factory)["running"] is False
    _set(factory, backup.REQUEST_KEY, kind="verify")
    assert _state(factory)["running"] is True
    with factory() as s:
        s.delete(s.get(Setting, backup.REQUEST_KEY))
        s.commit()
    _set(factory, backup.REFILL_KEY, running=True)
    assert _state(factory)["running"] is True


# ------------------------------------------------------------------ the pages
@pytest.fixture
def client(tmp_path, monkeypatch):
    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    webapp.app.state.backup_state_cache = None
    with TestClient(webapp.app) as c:
        yield c


def test_the_dot_at_the_status_icon_and_the_section_on_its_own(client):
    page = client.get("/mail").text
    assert 'id="backup-dot"' in page and "nd-grey" in page and "Backup: ausgeschaltet" in page
    client.post("/settings", headers=JSON, data={"group": "backup", "backup_enabled": "on"})
    client.app.state.backup_state_cache = None
    page = client.get("/mail").text
    # no run yet and the service silent: red, with the number and the way to the section
    assert "nd-red" in page and 'href="/status#backup"' in page and '<span class="nd-n">' in page
    assert "Der Backup-Dienst meldet sich nicht" in page
    # worked out once a minute at most
    seen = client.app.state.backup_state_cache
    client.get("/mail")
    assert client.app.state.backup_state_cache is seen

    part = client.get("/status/backup", headers={"x-background": "1"})
    assert part.status_code == 200 and part.headers["cache-control"] == "no-store"
    html = part.text.strip()
    assert html.startswith("{#") is False and '<div id="backup-part"' in html and html.endswith("</div>")
    assert 'data-dot="red"' in html and 'data-busy="0"' in html and "<html" not in html
    assert "Stand" in html and 'id="backup-stale"' in html and "Seite neu laden" not in html
    assert client.app.state.backup_state_cache is not seen                  # the section itself is always fresh
    # the whole page holds the same section once
    whole = client.get("/status").text
    assert whole.count('id="backup-part"') == 1 and "Jetzt sichern" in whole
    # something asked for: the page fetches faster
    client.post("/backup/request", headers={"origin": "http://testserver"}, data={"kind": "run"})
    assert 'data-busy="1"' in client.get("/status/backup").text


def test_a_mailbox_that_could_not_be_checked_says_when_it_last_was(client):
    from mailanalyzer.backup import NOT_CHECKED, VERIFIED_KEY, VERIFY_KEY, update_setting
    client.post("/settings", headers=JSON, data={"group": "backup", "backup_enabled": "on"})
    f = client.app.state.factory
    update_setting(f, VERIFY_KEY, at="2026-12-27T10:00:00+00:00", ok=True, checked=0, skipped=2, accounts=[
        {"account": "a", "archive": None, "checked": 0, "ok": False, "skipped": True, "error": NOT_CHECKED},
        {"account": "b", "archive": None, "checked": 0, "ok": False, "skipped": True, "error": NOT_CHECKED}])
    update_setting(f, VERIFIED_KEY, a={"at": "2026-12-04T03:00:00+00:00", "archive": "2026-04.7z"})
    page = client.get("/status/backup").text
    assert "zuletzt geprüft am" in page and "04.12.2026" in page and "noch nie geprüft" in page


# ------------------------------------------------------------ checks that follow each run
def _auto(check=True, test=True, full=False, password=None):
    return SimpleNamespace(backup=SimpleNamespace(enabled=True, full=full, full_password=lambda: password,
                                                  check_after_run=check, restore_test_after_run=test))


def test_a_check_that_is_old_is_yellow_only_while_checks_follow_each_run(factory):
    _fine(factory)
    old = (NOW - timedelta(days=3)).isoformat()
    _set(factory, backup.VERIFY_KEY, at=old, ok=True, accounts=[{"account": "a", "ok": True, "archive": "2026.7z"}])
    state = _state(factory, _auto())
    assert state["color"] == "yellow" and _texts(state) == [("yellow", backupstate.TEXTS["check_old"])]
    assert _state(factory, _auto(check=False))["color"] == "green"      # switched off: only said on the page
    assert _state(factory)["color"] == "green"                          # a config without the switches


def test_an_address_book_that_failed_the_check_is_red(factory):
    _fine(factory)
    at = (NOW - timedelta(hours=1)).isoformat()
    _set(factory, backup.VERIFY_KEY, at=at, ok=False, accounts=[{"account": "a", "ok": True, "archive": "2026.7z"}],
         contacts=[{"owner": 1, "ok": False, "error": "x"}, {"owner": 2, "ok": True},
                   {"owner": 3, "ok": False, "skipped": True}])
    state = _state(factory, _auto())
    assert state["color"] == "red" and state["problems"][0][2] == {"n": 1}
    assert state["problems"][0][1] == backupstate.TEXTS["books_failed"]


def test_restore_test_old_never_run_and_skipped(factory):
    _fine(factory)
    recent, old = (NOW - timedelta(hours=1)).isoformat(), (NOW - timedelta(days=3)).isoformat()
    cfg = _auto(full=True, password="p" * 20)
    _set(factory, fullbackup.STATUS_KEY, last={"at": recent}, restore_test={"at": old, "ok": True})
    assert _texts(_state(factory, cfg)) == [("yellow", backupstate.TEXTS["full_test_old"])]
    assert _state(factory, _auto(test=False, full=True, password="p" * 20))["color"] == "green"
    _set(factory, fullbackup.STATUS_KEY, last={"at": recent})           # written an hour ago: the test follows
    assert _state(factory, cfg)["color"] == "green"
    _set(factory, fullbackup.STATUS_KEY, last={"at": old})
    assert backupstate.TEXTS["full_never_tested"] in [t for _, t in _texts(_state(factory, cfg))]
    # only in the cloud: not tested, but not a failure
    _set(factory, fullbackup.STATUS_KEY, last={"at": recent},
         restore_test={"at": recent, "ok": False, "skipped": True, "error": backup.NOT_CHECKED})
    assert _state(factory, cfg)["color"] == "green"
