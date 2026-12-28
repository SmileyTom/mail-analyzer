"""What follows each scheduled backup run by itself: the check, then the restore test."""
from __future__ import annotations

import threading
from datetime import datetime, timezone

import pytest

from mailanalyzer import backup, tenancy
from mailanalyzer.backup import BackupRunner, serve
from mailanalyzer.config import AppConfig, BackupConfig
from mailanalyzer.models import AppUser, Contact, utcnow
from test_contact_edit import person
from test_contact_trash import HAS_7Z, PW

pytestmark = pytest.mark.usefixtures("as_admin")


def _runner(factory, store, tmp_path, **more):
    cfg = AppConfig(data_dir=str(tmp_path), backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "bk"), **more))
    return BackupRunner(cfg, factory, store, clock=lambda: datetime(2026, 6, 1, 3, 0, tzinfo=timezone.utc))


def test_both_switches_are_on_by_default_and_can_be_set_in_the_app():
    from mailanalyzer import appconfig
    cfg = BackupConfig()
    assert cfg.check_after_run and cfg.restore_test_after_run
    assert {"check_after_run", "restore_test_after_run"} <= set(appconfig.EDITABLE["backup"])


@pytest.mark.parametrize("check, test, full, expected", [
    (True, True, True, ["verify", "restore_test"]),
    (True, True, False, ["verify"]),            # no full backup: nothing to read in
    (False, True, True, ["restore_test"]),
    (True, False, True, ["verify"]),
    (False, False, True, []),
])
def test_after_run_does_what_is_switched_on(factory, store, tmp_path, check, test, full, expected):
    runner = _runner(factory, store, tmp_path, check_after_run=check, restore_test_after_run=test, full=full)
    calls = []
    runner.refresh = lambda: None
    runner.verify = lambda: calls.append("verify")
    runner.restore_test = lambda: calls.append("restore_test")
    runner.after_run()
    assert calls == expected


def test_a_check_that_cannot_run_is_noted_and_the_test_still_follows(factory, store, tmp_path):
    runner = _runner(factory, store, tmp_path, full=True)
    calls = []
    runner.refresh = lambda: None

    def boom():
        raise RuntimeError("no 7-Zip")
    runner.verify = boom
    runner.restore_test = lambda: calls.append("restore_test")
    runner.after_run()
    noted = backup.get_setting(factory, backup.VERIFY_KEY)
    assert noted["ok"] is False and noted["error"] == "Die Prüfung konnte nicht laufen" and calls == ["restore_test"]


def test_only_a_scheduled_run_is_followed_by_the_checks(factory, store, tmp_path, monkeypatch):
    runner = _runner(factory, store, tmp_path)
    calls = []
    runner.run = lambda: calls.append("run")
    runner.after_run = lambda: calls.append("after")
    stop = threading.Event()
    t = threading.Thread(target=serve, args=(runner, "03:00", stop), kwargs={"poll": 0.02})
    t.start()
    try:
        for _ in range(200):
            if backup.get_setting(factory, backup.STATUS_KEY):
                break
            stop.wait(0.01)
        backup.update_setting(factory, backup.REQUEST_KEY, kind="run")      # asked for by hand
        for _ in range(200):
            if calls:
                break
            stop.wait(0.01)
        stop.wait(0.1)
    finally:
        stop.set()
        t.join(5)
    assert calls == ["run"]

    # the time of the daily run has come
    calls.clear()
    real = backup.next_run
    first = []

    def due(now, run_at):
        if not first:
            first.append(1)
            return now          # due at once
        return real(now, run_at)
    monkeypatch.setattr(backup, "next_run", due)
    stop = threading.Event()
    t = threading.Thread(target=serve, args=(runner, "03:00", stop), kwargs={"poll": 0.02})
    t.start()
    try:
        for _ in range(200):
            if len(calls) >= 2:
                break
            stop.wait(0.01)
    finally:
        stop.set()
        t.join(5)
    assert calls == ["run", "after"]


@pytest.mark.skipif(not HAS_7Z, reason="7-Zip not installed")
def test_the_check_reads_the_newest_archive_of_every_address_book(factory, store, tmp_path, monkeypatch):
    monkeypatch.setenv("MA_BACKUP_PASSWORD", PW)
    with factory() as s:
        person(s, "Anna Berg", "anna@example.org")
        person(s, "Ben Tal", "ben@example.org")
        with tenancy.system():
            s.add(AppUser(id=2, username="zwei", role="user", created_at=utcnow()))
            s.commit()
        with tenancy.as_user(2):
            s.add(Contact(name="Kontakt von Zwei", source="manual", owner_id=2))
        s.commit()
    with tenancy.system():
        runner = _runner(factory, store, tmp_path)
        assert not runner.run()["failed"]
        result = runner.verify()
        books = {b["owner"]: b for b in result["contacts"]}
        assert result["ok"] and books[1]["ok"] and books[1]["cards"] == 2 and books[2]["cards"] == 1
        assert books[1]["folder"] == "" and books[2]["folder"] == "zwei" and books[1]["archive"].endswith(".7z")
        assert backup.get_setting(factory, backup.VERIFY_KEY)["contacts"][0]["ok"]

        # a damaged archive is found
        archive = next((tmp_path / "bk" / "users" / "zwei" / "_contacts").glob("*.7z"))
        data = bytearray(archive.read_bytes())
        data[len(data) // 2] ^= 0xFF
        archive.write_bytes(bytes(data))
        result = runner.verify()
        books = {b["owner"]: b for b in result["contacts"]}
        assert not result["ok"] and books[1]["ok"] and not books[2]["ok"] and books[2]["error"]

        # one that lies only in the cloud is not checked, and that is no error
        monkeypatch.setattr(backup, "not_local", lambda p: "_contacts" in str(p))
        result = runner.verify()
        assert all(b.get("skipped") and b["error"] == backup.NOT_CHECKED for b in result["contacts"])
        assert result["skipped"] == 2
