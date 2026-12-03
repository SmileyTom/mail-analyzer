"""Security review 3, phase P: backup."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from pathlib import Path

import pytest

from mailanalyzer import backup
from mailanalyzer.backup import BackupRunner, get_setting, inside, safe_folder
from mailanalyzer.config import AccountConfig, AppConfig, BackupConfig
from mailanalyzer.models import BackupState

from fake_imap import FakeIMAP, make_raw

PW = "test-backup-passwort-1234"
FIXED = lambda: datetime(2026, 6, 1, tzinfo=timezone.utc)  # noqa: E731


@pytest.fixture
def written(monkeypatch):
    """write_archive without 7-Zip: records what would go into each archive."""
    out: list[tuple[Path, dict, str]] = []

    def fake(files, target, password, level):
        for rel in files:
            assert inside(Path("/x"), rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"7z")
        out.append((target, files, password))
        return 2

    monkeypatch.setattr(backup, "write_archive", fake)
    monkeypatch.setenv("MA_BACKUP_PASSWORD", PW)
    return out


def _cfg(tmp_path, *accounts):
    return AppConfig(accounts=list(accounts), backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "bk")))


def test_folder_names_cannot_leave_the_backup_folder():
    # "." as delimiter: a slash stays inside a part – it must not become a path
    assert safe_folder("jonas/pwned", ".") == "jonas_pwned"
    assert safe_folder("/etc.cron", ".") == "_etc/cron"
    assert safe_folder("..\\..", "/") == "_"
    assert safe_folder("a\x00b", None) == "a_b"
    assert not inside(Path("/bk/test"), "/backup/users/jonas/x.eml")
    assert not inside(Path("/bk/test"), "a/../../x.eml")
    assert inside(Path("/bk/test"), "INBOX/x.eml")


def test_one_broken_mailbox_does_not_stop_the_others(syncer, factory, store, tmp_path, written, account_cfg):
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    syncer.run(imap)
    other = AccountConfig(id="other", preset="gmx", username="o@gmx.de", password_env="TEST_PW")
    runner = BackupRunner(_cfg(tmp_path, other, account_cfg), factory, store, clock=FIXED)
    real = runner._run_account

    def broken(account_id, *a, **kw):
        if account_id == "other":
            raise PermissionError("folder not writable")
        return real(account_id, *a, **kw)

    runner._run_account = broken
    stats = runner.run()
    assert stats["written"] == 1 and "other" in stats["failed"]
    st = get_setting(factory, backup.STATUS_KEY)
    assert st["ok"] is False and "other" in st["error"] and st["running"] is False


def test_mailboxes_added_in_the_app_are_included_without_restart(syncer, factory, store, tmp_path, written,
                                                                 account_cfg):
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    syncer.run(imap)
    current = {"cfg": _cfg(tmp_path)}
    runner = BackupRunner(current["cfg"], factory, store, clock=FIXED, live=lambda: current["cfg"])
    assert runner.run()["written"] == 0
    current["cfg"] = _cfg(tmp_path, account_cfg)
    assert runner.run()["written"] == 1


def test_changed_password_rewrites_the_archives(syncer, factory, store, tmp_path, written, account_cfg,
                                               monkeypatch):
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    syncer.run(imap)
    runner = BackupRunner(_cfg(tmp_path, account_cfg), factory, store, clock=FIXED)
    assert runner.run()["written"] == 1
    assert runner.run()["written"] == 0
    monkeypatch.setenv("MA_BACKUP_PASSWORD", "another-backup-passwort-5678")
    runner = BackupRunner(_cfg(tmp_path, account_cfg), factory, store, clock=FIXED)
    assert runner.run()["written"] == 1
    assert written[-1][2] == "another-backup-passwort-5678"
    with factory() as s:
        digest = s.query(BackupState).one().content_hash
    assert PW not in digest and "another" not in digest


def test_mail_without_raw_file_is_left_out_of_the_manifest(syncer, factory, store, tmp_path, written,
                                                          account_cfg):
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    imap.add("INBOX", make_raw(2))
    syncer.run(imap)
    import hashlib
    store.path(hashlib.sha256(make_raw(2)).hexdigest()).unlink()
    BackupRunner(_cfg(tmp_path, account_cfg), factory, store, clock=FIXED).run()
    files = next(f for t, f, _ in written if t.name == "2025.7z")
    rows = list(csv.DictReader(io.StringIO(files["manifest.csv"].decode())))
    assert len(rows) == 1 and len(files) == 2


def test_admin_mailbox_called_users_gets_its_own_folder(factory, store, tmp_path, written):
    acc = AccountConfig(id="users", preset="gmx", username="u@gmx.de", password_env="TEST_PW")
    runner = BackupRunner(_cfg(tmp_path, acc), factory, store, clock=FIXED)
    assert runner.account_dir("users") == tmp_path / "bk" / "_account-users"


def test_restore_test_skips_removed_mailboxes(factory, store, tmp_path, written, monkeypatch, account_cfg):
    with factory() as s:
        s.add(BackupState(account_id="gone", period="2025", content_hash="x", archive_name="2025.7z",
                          message_count=1, archive_size=1))
        s.commit()
    monkeypatch.setattr(backup, "seven_zip", lambda: "7z")
    r = BackupRunner(_cfg(tmp_path, account_cfg), factory, store, clock=FIXED).verify()
    assert all(a["account"] != "gone" for a in r["accounts"])
