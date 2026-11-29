from __future__ import annotations

import csv
import io
import shutil
import subprocess
from datetime import datetime, timezone

import pytest

from mailanalyzer.backup import BackupRunner, collect, next_run, period_of, safe_folder
from mailanalyzer.config import AppConfig, BackupConfig

from fake_imap import FakeIMAP, make_raw

HAS_7Z = bool(shutil.which("7zz") or shutil.which("7z"))
PW = "test-backup-passwort-1234"


def test_period_and_folder_names():
    assert period_of(datetime(2024, 5, 1), 2025) == "2024"
    assert period_of(datetime(2025, 5, 1), 2025) == "2025-05"
    assert safe_folder("Archiv/2024/Rech:nung", "/") == "Archiv/2024/Rech_nung"
    assert safe_folder("../..", "/") == "_/_"
    now = datetime(2025, 3, 1, 4, 0).astimezone()
    assert next_run(now, "03:00").day == 2


def test_collect_groups_and_marks_deleted(syncer, factory, clock):
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    uid = imap.add("INBOX", make_raw(2))
    imap.add("Archiv/Alt", make_raw(3))
    syncer.run(imap)
    imap.delete("INBOX", uid)
    clock.advance(700); syncer.run(imap); clock.advance(700); syncer.run(imap)
    with factory() as s:
        periods = collect(s, "test", datetime(2026, 1, 1, tzinfo=timezone.utc))
    # FakeIMAP INTERNALDATE is 2025-01-01 -> closed year in 2026
    assert list(periods) == ["2025"]
    paths = sorted(e.path for e in periods["2025"])
    assert any(p.startswith("_deleted/INBOX/") for p in paths)
    assert any(p.startswith("Archiv/Alt/") for p in paths)
    assert len(paths) == 3


@pytest.mark.skipif(not HAS_7Z, reason="7-Zip not installed")
def test_backup_writes_encrypted_archives_incrementally(syncer, factory, store, clock, tmp_path,
                                                         monkeypatch, account_cfg):
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    imap.add("INBOX", make_raw(2))
    syncer.run(imap)
    monkeypatch.setenv("MA_BACKUP_PASSWORD", PW)
    cfg = AppConfig(accounts=[account_cfg], backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "bk")))
    fixed = lambda: datetime(2026, 6, 1, tzinfo=timezone.utc)  # noqa: E731
    runner = BackupRunner(cfg, factory, store, clock=fixed)
    stats = runner.run()
    assert stats["written"] == 1
    archive = tmp_path / "bk" / "test" / "2025.7z"
    assert archive.exists() and (tmp_path / "bk" / "test" / "_index.7z").exists()
    exe = shutil.which("7zz") or shutil.which("7z")
    # wrong password: not even the file list is readable (encrypted headers)
    assert subprocess.run([exe, "l", "-pwrong", str(archive)], capture_output=True).returncode != 0
    out = subprocess.run([exe, "x", f"-p{PW}", "-so", str(archive), "manifest.csv"],
                         capture_output=True, check=True).stdout.decode()
    rows = list(csv.DictReader(io.StringIO(out)))
    assert len(rows) == 2 and {r["status"] for r in rows} == {"present"}
    eml = subprocess.run([exe, "x", f"-p{PW}", "-so", str(archive), rows[0]["path"]],
                         capture_output=True, check=True).stdout
    assert eml in (make_raw(1), make_raw(2))
    # unchanged content -> nothing rewritten
    mtime = archive.stat().st_mtime_ns
    assert runner.run()["written"] == 0 and archive.stat().st_mtime_ns == mtime
    # new mail -> archive rewritten
    imap.add("INBOX", make_raw(3)); clock.advance(60); syncer.run(imap)
    assert runner.run()["written"] == 1
