"""The backup folder in a synchronised cloud folder: files the sync client keeps only in the
cloud are placeholders here – they have a size, take no space, and cannot be read or
overwritten (renaming over them and deleting them work). The instructions file must never stop
a run, errors are said in plain words, and the verification takes archives that are here."""

from __future__ import annotations

import errno
import os
import random
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from mailanalyzer import backup, health, secalerts, tenancy
from mailanalyzer.backup import (NOT_CHECKED, NOT_LOCAL, OLD_README, README, README_NAME, STATUS_KEY, VERIFY_KEY,
                                 BackupRunner, describe, get_setting, update_setting, write_readme)
from mailanalyzer.config import AccountConfig, AppConfig, BackupConfig
from mailanalyzer.db import session_scope
from mailanalyzer.i18n import t
from mailanalyzer.models import BackupState, SecurityAlert, Setting, utcnow

from test_health import NOW, _config  # noqa: F401
from test_login_protection import factory as login_factory  # noqa: F401
from test_web_actions import ORIGIN, web  # noqa: F401  (fixture)

PW = "test-backup-passwort-1234"


def _placeholder(monkeypatch, *names: str) -> None:
    """Files with these names behave like placeholders: no blocks, opening them fails."""
    real_open = Path.open

    def fake_open(self, mode="r", *args, **kwargs):
        if self.name in names and self.exists():
            raise OSError(errno.EDEADLK if "w" in mode else errno.EIO, os.strerror(errno.EDEADLK), str(self))
        return real_open(self, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fake_open)
    monkeypatch.setattr(backup, "not_local", lambda path: Path(path).name in names and Path(path).exists())


def test_readme_is_bilingual_and_names_no_program():
    assert "DEUTSCH" in README and "ENGLISH" in README and README.count("headers_only=yes") == 2
    for word in ("Keka", "Unarchiver", "iZip", "7-Zip", "Windows", "macOS", "iOS"):
        assert word not in README


def test_readme_written_once_and_old_one_removed(tmp_path):
    (tmp_path / OLD_README).write_text("alt")
    assert write_readme(tmp_path) is None
    target = tmp_path / README_NAME
    assert target.read_text(encoding="utf-8") == README and not (tmp_path / OLD_README).exists()
    assert not list(tmp_path.glob(".*.partial"))
    stamp = target.stat().st_mtime_ns
    os.utime(target, ns=(stamp - 10**9, stamp - 10**9))
    assert write_readme(tmp_path) is None
    assert target.stat().st_mtime_ns == stamp - 10**9          # same size: left alone, no new upload
    target.write_text("etwas anderes")
    assert write_readme(tmp_path) is None and target.read_text(encoding="utf-8") == README


def test_readme_replaces_a_placeholder_by_renaming(tmp_path, monkeypatch):
    """What failed on 2026-12-06: the old file lay only in the cloud and was opened for writing."""
    (tmp_path / README_NAME).write_text("alte Fassung")
    (tmp_path / OLD_README).write_text("alt")
    _placeholder(monkeypatch, README_NAME, OLD_README)
    with pytest.raises(OSError):
        (tmp_path / README_NAME).write_text("x")                # the old way
    monkeypatch.setattr(backup, "not_local", lambda path: False)     # after the rename it is a new file
    assert write_readme(tmp_path) is None
    assert not (tmp_path / OLD_README).exists()                 # deleting a placeholder works
    monkeypatch.undo()
    assert (tmp_path / README_NAME).read_text(encoding="utf-8") == README


def test_run_goes_on_when_the_readme_cannot_be_written(factory, store, tmp_path, monkeypatch):
    monkeypatch.setenv("MA_BACKUP_PASSWORD", PW)
    target = tmp_path / "bk"
    cfg = AppConfig(accounts=[], backup=BackupConfig(enabled=True, target_dir=str(target)))

    def refuse(src, dst):
        raise OSError(errno.EACCES, "Permission denied", str(dst))

    monkeypatch.setattr(backup.os, "replace", refuse)
    stats = BackupRunner(cfg, factory, store).run()
    assert stats["failed"] == {} and len(stats["warnings"]) == 1 and "Permission denied" in stats["warnings"][0]
    st = get_setting(factory, STATUS_KEY)
    assert st["ok"] is True and st["stats"]["warnings"] == stats["warnings"]


def test_aborted_run_shows_no_old_numbers(factory, store, tmp_path, monkeypatch, account_cfg):
    update_setting(factory, STATUS_KEY, ok=True, stats={"written": 6, "unchanged": 136, "messages": 9})
    monkeypatch.delenv("MA_BACKUP_PASSWORD", raising=False)
    cfg = AppConfig(accounts=[account_cfg], backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "bk")))
    with pytest.raises(Exception):
        BackupRunner(cfg, factory, store).run()
    st = get_setting(factory, STATUS_KEY)
    assert st["ok"] is False and st["error"] and st["stats"] is None


def test_error_in_plain_words_only_for_a_placeholder(tmp_path, monkeypatch):
    f = tmp_path / "2024.7z"
    f.write_bytes(b"x" * 10)
    exc = OSError(errno.EDEADLK, "Resource deadlock avoided", str(f))
    assert describe(exc) == f"OSError: [Errno {errno.EDEADLK}] Resource deadlock avoided: '{f}'"    # a file that is here
    monkeypatch.setattr(backup, "not_local", lambda path: True)
    assert describe(exc) == NOT_LOCAL + "2024.7z"
    assert describe(OSError(errno.EIO, "Input/output error", str(f))) == NOT_LOCAL + "2024.7z"
    assert describe(OSError(errno.ENOSPC, "No space left on device", str(f))).startswith("OSError: ")
    assert describe(RuntimeError("7z failed")) == "RuntimeError: 7z failed"
    # shown after a prefix – both parts are translated
    text = t("Letzter Backup-Lauf fehlgeschlagen: " + NOT_LOCAL + "2024.7z", "en")
    assert text == ("Last backup run failed: The file is currently not on this computer but only in the cloud "
                    "storage, so it cannot be read: 2024.7z")
    assert t("Letzter Backup-Lauf fehlgeschlagen: RuntimeError: x", "en") == "Last backup run failed: RuntimeError: x"
    assert t("Letzter Backup-Lauf fehlgeschlagen: ", "en") == "Last backup run failed: "


def test_not_local_goes_by_size_and_blocks(tmp_path, monkeypatch):
    f = tmp_path / "a.7z"
    f.write_bytes(b"x" * 5000)
    assert backup.not_local(f) is False and backup.not_local(tmp_path / "missing") is False
    monkeypatch.setattr(Path, "stat", lambda self, **kw: SimpleNamespace(st_size=5000, st_blocks=0))
    assert backup.not_local(f) is True
    # a part of it is here, the rest in the cloud: reading it fails all the same
    monkeypatch.setattr(Path, "stat", lambda self, **kw: SimpleNamespace(st_size=513_343_797, st_blocks=13152))
    assert backup.not_local(f) is True
    monkeypatch.setattr(Path, "stat", lambda self, **kw: SimpleNamespace(st_size=4_945_473, st_blocks=9664))
    assert backup.not_local(f) is False
    monkeypatch.setattr(Path, "stat", lambda self, **kw: SimpleNamespace(st_size=0, st_blocks=0))
    assert backup.not_local(f) is False                         # an empty file is not a placeholder


def _states(factory, target: Path, account_id: str, *names: str) -> None:
    (target / account_id).mkdir(parents=True, exist_ok=True)
    with session_scope(factory) as s:
        for name in names:
            (target / account_id / name).write_bytes(b"not a real archive")
            s.add(BackupState(account_id=account_id, period=name[:-3], content_hash="x", archive_name=name,
                              message_count=1, archive_size=1, written_at=utcnow()))


def _accounts(*ids: str) -> list[AccountConfig]:
    return [AccountConfig(id=i, preset="gmx", username=f"{i}@gmx.de", password_env="TEST_PW") for i in ids]


def test_verify_takes_an_archive_that_is_here(factory, store, tmp_path, monkeypatch):
    monkeypatch.setenv("MA_BACKUP_PASSWORD", PW)
    monkeypatch.setattr(backup, "seven_zip", lambda: "/usr/bin/false")       # every archive test fails
    target = tmp_path / "bk"
    _states(factory, target, "a", "2023.7z", "2024.7z", "2025.7z", "2026-11.7z")
    _states(factory, target, "b", "2024.7z", "2025.7z")
    monkeypatch.setattr(backup, "not_local", lambda path: not (path.parent.name == "a" and path.name == "2026-11.7z"))
    cfg = AppConfig(accounts=_accounts("a", "b"), backup=BackupConfig(enabled=True, target_dir=str(target)))
    for seed in range(5):                                       # whatever the dice say
        r = BackupRunner(cfg, factory, store).verify(rng=random.Random(seed))
        a, b = r["accounts"]
        assert a["archive"] == "2026-11.7z" and a["ok"] is False and "Archivtest" in a["error"]
        assert b == {"account": "b", "archive": None, "checked": 0, "ok": False, "error": NOT_CHECKED, "skipped": True}
        assert r["ok"] is False and r["skipped"] == 1 and r["checked"] == 0      # a's archive really is broken


def test_verify_with_only_placeholders_is_not_an_error(factory, store, tmp_path, monkeypatch):
    monkeypatch.setenv("MA_BACKUP_PASSWORD", PW)
    monkeypatch.setattr(backup, "seven_zip", lambda: "/usr/bin/false")
    monkeypatch.setattr(backup, "not_local", lambda path: True)
    target = tmp_path / "bk"
    _states(factory, target, "a", "2024.7z")
    cfg = AppConfig(accounts=_accounts("a"), backup=BackupConfig(enabled=True, target_dir=str(target)))
    r = BackupRunner(cfg, factory, store).verify()
    assert r["ok"] is True and r["skipped"] == 1 and r["checked"] == 0
    assert r["accounts"][0]["skipped"] is True and r["accounts"][0]["error"] == NOT_CHECKED
    assert get_setting(factory, VERIFY_KEY)["skipped"] == 1
    assert t(NOT_CHECKED, "en").startswith("Not verified – the archives are currently not on this computer")


def test_notice_for_admins_gives_the_reason(tmp_path, login_factory, monkeypatch):  # noqa: F811
    from sqlalchemy import select
    monkeypatch.setattr(secalerts, "notify", lambda factory, data_dir, alert_id: None)
    monkeypatch.setattr(health.shutil, "disk_usage", lambda p: SimpleNamespace(total=500 * 2**30, used=0, free=200 * 2**30))
    update_setting(login_factory, STATUS_KEY, ok=False, error=NOT_LOCAL + "README.txt",
                   last_success_at=(NOW - timedelta(days=1)).isoformat())
    health.worker_checks(_config(tmp_path, backup=True), login_factory, NOW)
    with login_factory() as s, tenancy.system():
        alert = s.scalar(select(SecurityAlert).where(SecurityAlert.key == "health:backup"))
        assert alert.data["text"] == "Der letzte Backup-Lauf ist fehlgeschlagen: " + NOT_LOCAL + "README.txt"
        assert secalerts.payload(alert, lang="en")["message"] == (
            "The last backup run failed: The file is currently not on this computer but only in the cloud "
            "storage, so it cannot be read: README.txt")
        assert t(alert.data["text"], "de", **alert.data["args"]) == alert.data["text"]


def test_status_page_says_partly_or_not_verified(web, factory):  # noqa: F811
    web.app.state.config = web.app.state.config.model_copy(update={
        "backup": BackupConfig(enabled=True, target_dir="/nowhere")})
    skipped = {"account": "other", "archive": None, "checked": 0, "ok": False, "error": NOT_CHECKED, "skipped": True}
    fine = {"account": "test", "archive": "2025.7z", "checked": 3, "ok": True, "error": None}
    update_setting(factory, STATUS_KEY, ok=True, finished_at=utcnow().isoformat(), heartbeat_at=utcnow().isoformat(),
                   stats={"written": 1, "unchanged": 2, "messages": 3, "warnings": [NOT_LOCAL + "README.txt"]})
    update_setting(factory, VERIFY_KEY, at=utcnow().isoformat(), ok=True, checked=1, skipped=1, accounts=[fine, skipped])
    page = web.get("/status").text
    assert "Teilweise geprüft – bei 1 Postfächern liegen die Archive nur im Cloud-Speicher" in page
    assert "– Nicht geprüft – die Archive liegen gerade nicht auf diesem Rechner" in page and "✓ ok" in page
    assert "Hinweis: Die Datei liegt gerade nicht auf diesem Rechner" in page and "README.txt" in page
    assert "Die letzte Backup-Prüfung hat Fehler gefunden" not in page
    update_setting(factory, VERIFY_KEY, checked=0, skipped=2, accounts=[skipped, skipped])
    page = web.get("/status").text
    assert "Teilweise geprüft" not in page and "Stichprobe entschlüsselt" not in page
    update_setting(factory, STATUS_KEY, ok=False, error=NOT_LOCAL + "README.txt", stats=None)
    page = web.get("/status").text
    assert "Letzter Backup-Lauf fehlgeschlagen: Die Datei liegt gerade nicht auf diesem Rechner" in page
    assert "unverändert" not in page                             # no numbers of an aborted run


def test_failed_mailboxes_one_line_each_and_translated(web, factory, tmp_path, monkeypatch):  # noqa: F811
    web.app.state.config = web.app.state.config.model_copy(update={
        "backup": BackupConfig(enabled=True, target_dir="/nowhere")})
    failed = {"test": NOT_LOCAL + "2026-12.7z", "other": "RuntimeError: 7z failed (2)"}
    update_setting(factory, STATUS_KEY, ok=False, finished_at=utcnow().isoformat(), heartbeat_at=utcnow().isoformat(),
                   error="; ".join(f"{a}: {e}" for a, e in sorted(failed.items())),
                   stats={"written": 1, "unchanged": 2, "messages": 3, "failed": failed, "warnings": []})
    page = web.get("/status").text
    assert "Beim letzten Backup-Lauf wurden nicht alle Postfächer gesichert:" in page
    assert "Letzter Backup-Lauf fehlgeschlagen" not in page
    assert "me@gmx.de: Die Datei liegt gerade nicht auf diesem Rechner" in page or \
        "test: Die Datei liegt gerade nicht auf diesem Rechner" in page
    assert "RuntimeError: 7z failed (2)" in page
    # each reason is a text of its own – the English page has no German sentence left
    web.post("/settings", headers={"origin": "http://testserver", "accept": "application/json"},
             data={"group": "display", "language": "en", "theme": "light", "layout": "three_column",
                   "density": "comfortable", "page_size": "50"})
    web.app.state.config = web.app.state.config.model_copy(update={      # saving reloaded the configuration
        "backup": BackupConfig(enabled=True, target_dir="/nowhere")})
    page = web.get("/status").text
    assert "In the last backup run not all mailboxes were backed up:" in page
    assert "The file is currently not on this computer but only in the cloud storage" in page and "2026-12.7z" in page
    assert "Die Datei liegt gerade" not in page
    # the notice for admins counts them (which and why is on the status page)
    monkeypatch.setattr(secalerts, "notify", lambda factory, data_dir, alert_id: None)
    monkeypatch.setattr(health.shutil, "disk_usage", lambda p: SimpleNamespace(total=500 * 2**30, used=0, free=200 * 2**30))
    health.worker_checks(_config(tmp_path, backup=True), factory, NOW)
    from sqlalchemy import select
    with factory() as s, tenancy.system():
        alert = s.scalar(select(SecurityAlert).where(SecurityAlert.key == "health:backup"))
        assert secalerts.payload(alert, lang="en")["message"] == "In the last backup run 2 mailboxes were not backed up."


def test_run_and_verification_count_what_lies_only_in_the_cloud(tmp_path, factory, store, monkeypatch):
    cfg = AppConfig(data_dir=str(tmp_path), accounts=[
        AccountConfig(id=a, preset="gmx", username=f"{a}@gmx.de", password_env="TEST_PW") for a in ("a", "b")],
        backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "backup")))
    runner = BackupRunner(cfg, factory, store)
    with session_scope(factory) as s:
        for acc, name in (("a", "2024.7z"), ("a", "2026-11.7z"), ("b", "2025.7z")):
            s.add(BackupState(account_id=acc, period=name[:-3], content_hash="x", archive_name=name,
                              message_count=1, archive_size=1, written_at=utcnow()))
    monkeypatch.setattr(backup, "not_local", lambda path: Path(path).name in ("2024.7z", "2025.7z"))
    assert runner.offloaded() == 2
    runner._note_offloaded()
    with session_scope(factory) as s:
        assert s.get(Setting, backup.STATUS_KEY).value["offloaded"] == 2


def test_hint_in_the_settings_until_understood(web, factory):  # noqa: F811
    def page() -> str:
        return web.get("/settings?tab=backup").text

    assert "backup-cloud-hint" not in page()                        # backup off
    web.app.state.config = web.app.state.config.model_copy(update={
        "backup": BackupConfig(enabled=True, target_dir="/nowhere")})
    assert "backup-cloud-hint" not in page()                        # nothing found
    with session_scope(factory) as s:
        s.add(Setting(key=backup.STATUS_KEY, value={"offloaded": 0}))
    assert "backup-cloud-hint" not in page()
    with session_scope(factory) as s:
        s.get(Setting, backup.STATUS_KEY).value = {"offloaded": 31}
    text = page()
    assert "backup-cloud-hint" in text and "Ein Teil der Backup-Archive (31)" in text
    assert 'href="/help/backup#cloud"' in text
    r = web.post("/backup/cloud-hint", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/settings?tab=backup"
    assert "backup-cloud-hint" not in page()
