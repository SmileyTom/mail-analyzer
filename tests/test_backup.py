from __future__ import annotations

import csv
import io
import shutil
import subprocess
from datetime import datetime, timezone

import pytest

import random
import threading

from mailanalyzer.backup import (README, REQUEST_KEY, STATUS_KEY, VERIFY_KEY, BackupRunner, collect, get_setting,
                                 manifest_csv, next_run, period_of, safe_folder, serve, update_setting)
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


def test_mail_sent_from_the_app_is_in_the_backup_once_it_lies_in_a_folder(syncer, factory, clock):
    """The copy the server files under "Sent" is the same message row, and that row keeps the
    source "sent": the backup goes by where a mail lies, not by where the app got it from."""
    from mailanalyzer.models import Message
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    imap.add("Sent", make_raw(2))
    syncer.run(imap)
    with factory() as s:
        sent = [m for m in s.query(Message) if "Sent" in {loc.folder.name for loc in m.locations}]
        assert len(sent) == 1
        sent[0].source = "sent"
        sha = sent[0].sha256
        s.commit()
    with factory() as s:
        entries = [e for es in collect(s, "test", clock()).values() for e in es]
    assert len(entries) == 2
    assert [e.path.split("/")[0] for e in entries if e.sha256 == sha] == ["Sent"]
    # deleted on the server later: it stays in the backup like any other mail
    imap.delete("Sent", 1)
    clock.advance(700); syncer.run(imap); clock.advance(700); syncer.run(imap)
    with factory() as s:
        entries = [e for es in collect(s, "test", clock()).values() for e in es]
    assert [e.status for e in entries if e.sha256 == sha] == ["deleted"]


def test_headers_only_mail_is_marked_in_the_manifest(syncer, factory, clock):
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    imap.add("INBOX", make_raw(2) + b"x" * (2 * 1024 * 1024))
    syncer.cfg.max_message_mb = 1
    syncer.run(imap)
    with factory() as s:
        entries = [e for es in collect(s, "test", clock()).values() for e in es]
    rows = list(csv.DictReader(io.StringIO(manifest_csv(entries).decode())))
    assert sorted(r["headers_only"] for r in rows) == ["", "yes"]
    assert "headers_only=yes" in README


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


@pytest.mark.skipif(not HAS_7Z, reason="7-Zip not installed")
def test_run_records_status_and_verify_finds_corruption(syncer, factory, store, tmp_path,
                                                         monkeypatch, account_cfg):
    imap = FakeIMAP()
    for i in range(1, 8):
        imap.add("INBOX", make_raw(i))
    syncer.run(imap)
    monkeypatch.setenv("MA_BACKUP_PASSWORD", PW)
    cfg = AppConfig(accounts=[account_cfg], backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "bk")))
    runner = BackupRunner(cfg, factory, store, clock=lambda: datetime(2026, 6, 1, tzinfo=timezone.utc))
    runner.run()
    st = get_setting(factory, STATUS_KEY)
    assert st["ok"] is True and st["running"] is False and st["stats"]["written"] == 1
    r = runner.verify(sample=3, rng=random.Random(1))
    assert r["ok"] and r["accounts"][0]["checked"] == 3
    assert get_setting(factory, VERIFY_KEY)["ok"] is True
    # damaged archive -> verification reports it
    archive = tmp_path / "bk" / "test" / "2025.7z"
    data = bytearray(archive.read_bytes())
    data[len(data) // 2] ^= 0xFF
    archive.write_bytes(bytes(data))
    r = runner.verify(sample=3, rng=random.Random(1))
    assert not r["ok"] and r["accounts"][0]["error"]
    archive.unlink()
    r = runner.verify()
    assert not r["ok"] and "Kein Archiv" in r["accounts"][0]["error"]


def test_failed_run_is_recorded(factory, store, tmp_path, monkeypatch, account_cfg):
    monkeypatch.delenv("MA_BACKUP_PASSWORD", raising=False)
    cfg = AppConfig(accounts=[account_cfg], backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "bk")))
    with pytest.raises(Exception):
        BackupRunner(cfg, factory, store).run()
    st = get_setting(factory, STATUS_KEY)
    assert st["ok"] is False and st["error"] and st["running"] is False


def test_serve_handles_requests_and_heartbeat(factory, store, tmp_path, account_cfg):
    cfg = AppConfig(accounts=[account_cfg], backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "bk")))
    runner = BackupRunner(cfg, factory, store)
    calls = []
    runner.run = lambda: calls.append("run")
    runner.verify = lambda: calls.append("verify")
    update_setting(factory, REQUEST_KEY, kind="run")   # stale request from before the start
    stop = threading.Event()
    t = threading.Thread(target=serve, args=(runner, "03:00", stop), kwargs={"poll": 0.02})
    t.start()
    try:
        for _ in range(200):
            if get_setting(factory, STATUS_KEY):
                break
            stop.wait(0.01)
        update_setting(factory, REQUEST_KEY, kind="verify")
        for _ in range(200):
            if calls:
                break
            stop.wait(0.01)
    finally:
        stop.set()
        t.join(5)
    assert calls == ["verify"]                            # stale "run" was dropped
    st = get_setting(factory, STATUS_KEY)
    assert st["heartbeat_at"] and st["next_run_at"]


@pytest.mark.skipif(not HAS_7Z, reason="7-Zip not installed")
def test_missing_originals_never_shrink_or_remove_an_archive(syncer, factory, store, clock, tmp_path,
                                                             monkeypatch, account_cfg):
    """The data folder was lost, or the database was read in from a backup: the app knows the
    mails, their originals are gone. The archives may be the only place they still are."""
    from mailanalyzer.backup import MISSING_ORIGINALS
    imap = FakeIMAP()
    for i in range(1, 4):
        imap.add("INBOX", make_raw(i))
    syncer.run(imap)
    monkeypatch.setenv("MA_BACKUP_PASSWORD", PW)
    cfg = AppConfig(accounts=[account_cfg], backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "bk")))
    # FakeIMAP dates are 2025-01-01: month archives in 2025, one year archive from 2026 on
    in_2025 = lambda: datetime(2025, 6, 1, tzinfo=timezone.utc)  # noqa: E731
    in_2026 = lambda: datetime(2026, 6, 1, tzinfo=timezone.utc)  # noqa: E731
    folder = tmp_path / "bk" / "test"
    assert BackupRunner(cfg, factory, store, clock=in_2025).run()["written"] == 1
    month = folder / "2025-01.7z"
    before = month.read_bytes()
    index = (folder / "_index.7z").read_bytes()

    files = sorted(store.root.rglob("*.eml"))
    assert len(files) == 3
    kept = {f: f.read_bytes() for f in files}
    files[0].unlink()                                   # one original is gone
    stats = BackupRunner(cfg, factory, store, clock=in_2025).run()
    assert stats["failed"] == {"test": MISSING_ORIGINALS} and stats["written"] == 0 and stats["removed"] == 0
    assert month.read_bytes() == before and (folder / "_index.7z").read_bytes() == index
    assert get_setting(factory, STATUS_KEY)["ok"] is False

    for f in files[1:]:                                  # all of them are gone
        f.unlink()
    stats = BackupRunner(cfg, factory, store, clock=in_2025).run()
    assert stats["failed"] == {"test": MISSING_ORIGINALS} and stats["removed"] == 0
    assert month.read_bytes() == before

    # a new year: the month archive is not tidied away while the year archive cannot be complete
    stats = BackupRunner(cfg, factory, store, clock=in_2026).run()
    assert stats["removed"] == 0 and month.read_bytes() == before and not (folder / "2025.7z").exists()

    for f, data in kept.items():                         # the originals are back
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    stats = BackupRunner(cfg, factory, store, clock=in_2026).run()
    assert stats["failed"] == {} and stats["written"] == 1 and stats["removed"] == 1
    assert (folder / "2025.7z").exists() and not month.exists()
    assert get_setting(factory, STATUS_KEY)["ok"] is True


@pytest.mark.skipif(not HAS_7Z, reason="7-Zip not installed")
def test_originals_come_back_from_the_archives(syncer, factory, store, clock, tmp_path, monkeypatch, account_cfg):
    """After a full backup was read into a new installation the database knows the mails, the
    data folder is empty: the archives of the mailboxes hold the originals."""
    from mailanalyzer.backup import MISSING_ORIGINALS, REFILL_KEY
    from mailanalyzer.models import Message
    imap = FakeIMAP()
    for i in range(1, 5):
        imap.add("INBOX", make_raw(i))
    imap.add("Archiv/Ärger & Co", make_raw(5))
    syncer.run(imap)
    monkeypatch.setenv("MA_BACKUP_PASSWORD", PW)
    cfg = AppConfig(accounts=[account_cfg], backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "bk")))
    fixed = lambda: datetime(2026, 6, 1, tzinfo=timezone.utc)  # noqa: E731
    runner = BackupRunner(cfg, factory, store, clock=fixed)
    assert runner.run()["failed"] == {}
    originals = {f.name: f.read_bytes() for f in store.root.rglob("*.eml")}
    assert len(originals) == 5
    # an uploaded mail is in no archive: it is neither looked for nor counted
    with factory() as s:
        s.add(Message(sha256="e" * 64, size=1, source="upload"))
        s.commit()

    shutil.rmtree(store.root)                               # the new installation: no original at all
    assert runner.run()["failed"] == {"test": MISSING_ORIGINALS}
    result = runner.refill()
    assert result["ok"] and result["restored"] == 5 and result["missing"] == 0 and result["differs"] == 0
    assert result["of"] == result["archives"] == 1 and result["skipped"] == [] and result["running"] is False
    assert {f.name: f.read_bytes() for f in store.root.rglob("*.eml")} == originals
    assert not (store.root / ".refill").exists()
    assert get_setting(factory, REFILL_KEY)["restored"] == 5
    assert runner.run()["failed"] == {}                     # the backup is content again
    # a second time: nothing to do
    again = runner.refill()
    assert again["ok"] and again["restored"] == 0 and again["missing"] == 0

    # one original gone, and the archive holds something else under its name: not stored
    victim = next(iter(store.root.rglob("*.eml")))
    sha = victim.stem
    victim.unlink()
    archive = tmp_path / "bk" / "test" / "2025.7z"
    exe = shutil.which("7zz") or shutil.which("7z")
    out = subprocess.run([exe, "x", f"-p{PW}", "-so", str(archive), "manifest.csv"], capture_output=True, check=True)
    rows = list(csv.DictReader(io.StringIO(out.stdout.decode())))
    rel = next(r["path"] for r in rows if r["sha256"] == sha)
    fake = tmp_path / "fake"
    (fake / rel).parent.mkdir(parents=True)
    (fake / rel).write_bytes(b"not the mail")
    (fake / "manifest.csv").write_bytes(out.stdout)
    from mailanalyzer.backup import pack_dir
    pack_dir(fake, archive, PW, 1)
    result = runner.refill()
    assert result["ok"] is False and result["differs"] == 1 and result["restored"] == 0 and result["missing"] == 1
    assert not store.exists(sha)


@pytest.mark.skipif(not HAS_7Z, reason="7-Zip not installed")
def test_bringing_originals_back_says_what_it_could_not_do(syncer, factory, store, clock, tmp_path, monkeypatch,
                                                            account_cfg):
    from mailanalyzer import backup as backup_mod
    from mailanalyzer.backup import RAW_READ_ONLY
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    syncer.run(imap)
    monkeypatch.setenv("MA_BACKUP_PASSWORD", PW)
    cfg = AppConfig(accounts=[account_cfg], backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "bk")))
    runner = BackupRunner(cfg, factory, store, clock=lambda: datetime(2026, 6, 1, tzinfo=timezone.utc))
    runner.run()
    shutil.rmtree(store.root)
    # the archive lies only in the cloud: skipped and named, not an error – and it can be done later
    monkeypatch.setattr(backup_mod, "not_local", lambda p: p.name == "2025.7z")
    result = runner.refill()
    assert result["skipped"] == ["test/2025.7z"] and result["restored"] == 0 and result["missing"] == 1
    assert result["failed"] == {} and result["ok"]
    monkeypatch.setattr(backup_mod, "not_local", lambda p: False)
    # the service may not write into the folder of the originals
    monkeypatch.setattr(BackupRunner, "_writable", lambda self: False)
    result = runner.refill()
    assert result["ok"] is False and result["error"] == RAW_READ_ONLY and result["running"] is False
    monkeypatch.undo()
    monkeypatch.setenv("MA_BACKUP_PASSWORD", PW)
    assert runner.refill()["restored"] == 1
    # asked for through the app, like "back up now"
    update_setting(factory, REQUEST_KEY, kind="refill")
    assert backup_mod.take_request(factory) == "refill"


@pytest.mark.skipif(not HAS_7Z, reason="7-Zip not installed")
def test_a_check_that_could_not_read_the_archives_keeps_the_date_of_the_last_one_that_passed(
        syncer, factory, store, clock, tmp_path, monkeypatch, account_cfg):
    from mailanalyzer import backup as backup_mod
    from mailanalyzer.backup import VERIFIED_KEY
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    syncer.run(imap)
    monkeypatch.setenv("MA_BACKUP_PASSWORD", PW)
    cfg = AppConfig(accounts=[account_cfg], backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "bk")))
    times = iter([datetime(2026, 6, d, tzinfo=timezone.utc) for d in range(1, 30)])
    runner = BackupRunner(cfg, factory, store, clock=lambda: next(times))
    runner.run()
    first = runner.verify()
    assert first["ok"] and get_setting(factory, VERIFIED_KEY)["test"] == {"at": first["at"], "archive": "2025.7z"}
    # the archives lie only in the cloud now: not checked – but when it last was stays known
    monkeypatch.setattr(backup_mod, "not_local", lambda p: True)
    second = runner.verify()
    assert second["skipped"] == 1 and second["at"] != first["at"]
    assert get_setting(factory, VERIFIED_KEY)["test"]["at"] == first["at"]
    monkeypatch.setattr(backup_mod, "not_local", lambda p: False)
    third = runner.verify()
    assert get_setting(factory, VERIFIED_KEY)["test"]["at"] == third["at"]
