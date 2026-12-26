"""A mailbox that was taken out of the app: its last error no longer counts, one that never
fetched anything leaves nothing behind, and one with mails can be removed for good – with the
mails that came only through it and, if asked for, its backup archives."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from mailanalyzer import tenancy, users
from mailanalyzer.backup import PURGE_PREFIX, STATUS_KEY, BackupRunner, take_purges
from mailanalyzer.config import AccountConfig, AppConfig, BackupConfig
from mailanalyzer.db import session_scope
from mailanalyzer.models import (Account, BackupState, Folder, Location, Message, MessageAccess, Setting, SyncRun,
                                 utcnow)
from mailanalyzer.models import grant
from mailanalyzer.sync import AccountSyncer, SyncStopped
from mailanalyzer.worker_control import RETRY_PREFIX

from fake_imap import FakeIMAP, make_raw
from test_app_accounts import FORM, client  # noqa: F401  (fixture)
from test_web_actions import ORIGIN, web  # noqa: F401  (fixture)

pytestmark = pytest.mark.real_access


def _sync(factory, store, clock, account_id: str, *numbers: int) -> AccountConfig:
    cfg = AccountConfig(id=account_id, preset="gmx", username=f"{account_id}@gmx.de", password_env="TEST_PW")
    imap = FakeIMAP()
    for n in numbers:
        imap.add("INBOX", make_raw(n))
    AccountSyncer(cfg, factory, store, clock=clock).run(imap)
    return cfg


def _archive(account_id: str) -> BackupState:
    return BackupState(account_id=account_id, period="2025", content_hash="x", archive_name="2025.7z",
                       message_count=1, archive_size=1, written_at=utcnow())


def _messages(factory) -> dict[str, list[int]]:
    """sha256 → owners who may see it."""
    with tenancy.system(), factory() as s:
        return {m.sha256: sorted(s.scalars(select(MessageAccess.owner_id).where(MessageAccess.message_id == m.id)))
                for m in s.scalars(select(Message))}


def test_purge_removes_only_what_came_through_this_mailbox(factory, store, clock, monkeypatch):
    monkeypatch.setenv("TEST_PW", "secret")
    _sync(factory, store, clock, "keep", 1, 2)
    _sync(factory, store, clock, "gone", 1, 4)          # mail 1 is in both mailboxes
    before = _messages(factory)
    assert len(before) == 3 and all(owners == [1] for owners in before.values())
    with session_scope(factory) as s:
        s.add(_archive("gone"))
        s.add(Setting(key="special:gone:archive", value={"x": 1}))
    with session_scope(factory) as s:
        assert users.purge_account(s, "gone") == 1
    with tenancy.system(), factory() as s:
        assert s.get(Account, "gone") is None and s.get(Account, "keep") is not None
        assert not list(s.scalars(select(Folder).where(Folder.account_id == "gone")))
        assert not list(s.scalars(select(SyncRun).where(SyncRun.account_id == "gone")))
        assert not list(s.scalars(select(BackupState).where(BackupState.account_id == "gone")))
        assert s.get(Setting, "special:gone:archive") is None
        orphans = users.orphaned_messages(s)
        assert len(orphans) == 1                          # mail 4: nobody has it any more
        assert s.scalar(select(Location.id).where(Location.message_id == orphans[0])) is None
    after = _messages(factory)
    assert sorted(len(o) for o in after.values()) == [0, 1, 1]     # mails 1 and 2 stay visible


def test_removed_mailbox_without_content_leaves_nothing(factory, store, clock, monkeypatch):
    monkeypatch.setenv("TEST_PW", "secret")
    with session_scope(factory) as s:
        s.add(Account(id="never", name="Nie", host="h", username="u", last_error="Anmeldung abgelehnt"))
        s.add(SyncRun(account_id="never", status="error", error="x"))
        s.add(Setting(key=RETRY_PREFIX + "never", value={}))
    _sync(factory, store, clock, "full", 1)
    with session_scope(factory) as s:
        s.get(Account, "full").last_error = "Anmeldung abgelehnt"
    with session_scope(factory) as s:
        assert users.tidy_removed_account(s, "never") is True
        assert users.tidy_removed_account(s, "full") is False
        assert users.tidy_removed_account(s, "unknown") is False
    with tenancy.system(), factory() as s:
        assert s.get(Account, "never") is None and s.get(Setting, RETRY_PREFIX + "never") is None
        assert not list(s.scalars(select(SyncRun).where(SyncRun.account_id == "never")))
        full = s.get(Account, "full")
        assert full is not None and full.last_error is None           # its mails stay in the archive
        assert s.scalar(select(Folder.id).where(Folder.account_id == "full")) is not None


def test_deleting_a_mailbox_that_never_worked_in_settings(client):  # noqa: F811
    client.post("/settings/accounts/save", headers=ORIGIN, data=FORM)
    with session_scope(client.app.state.factory) as s:
        s.get(Account, "neu-web-de").last_error = "Anmeldung abgelehnt (x)."
    client.post("/settings/accounts/neu-web-de/delete", headers=ORIGIN)
    with tenancy.system(), client.app.state.factory() as s:
        assert s.get(Account, "neu-web-de") is None
    assert "Nicht mehr eingerichtete Postfächer" not in client.get("/status").text


def _remove_from_config(web_client, account_id: str) -> None:
    cfg = web_client.app.state.config
    web_client.app.state.config = cfg.model_copy(update={
        "all_accounts": [a for a in cfg.all_accounts if a.id != account_id]})


def test_remove_for_good_on_the_status_page(web, factory, store):  # noqa: F811
    assert web.post("/settings/accounts/other/purge", headers=ORIGIN, follow_redirects=False).status_code == 409
    assert web.post("/settings/accounts/nobody/purge", headers=ORIGIN, follow_redirects=False).status_code == 404
    _remove_from_config(web, "other")
    with tenancy.system(), factory() as s:
        sha = s.scalar(select(Message.sha256).join(Location, Location.message_id == Message.id)
                       .join(Folder, Folder.id == Location.folder_id).where(Folder.account_id == "other"))
    assert store.path(sha).exists()
    page = web.get("/status").text
    assert "Nicht mehr eingerichtete Postfächer" in page and "/settings/accounts/other/purge" in page
    assert "Endgültig entfernen" in page and 'name="archives"' not in page      # no archives, no tick
    r = web.post("/settings/accounts/other/purge", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/status"
    with tenancy.system(), factory() as s:
        assert s.get(Account, "other") is None
        assert s.scalar(select(Message.id).where(Message.sha256 == sha)) is None
        assert s.scalar(select(Message.id)) is not None                         # the other mailbox's mails
        assert not list(s.scalars(select(Setting.key).where(Setting.key.like(PURGE_PREFIX + "%"))))
    assert not store.path(sha).exists()
    assert "Nicht mehr eingerichtete Postfächer" not in web.get("/status").text


def test_backup_archives_go_only_with_the_tick_and_a_running_service(web, factory):  # noqa: F811
    _remove_from_config(web, "other")
    web.app.state.config = web.app.state.config.model_copy(update={
        "backup": BackupConfig(enabled=True, target_dir="/nowhere")})
    with session_scope(factory) as s:
        s.add(_archive("other"))
        s.add(Setting(key=STATUS_KEY, value={"heartbeat_at": (utcnow() - timedelta(hours=2)).isoformat()}))
    page = web.get("/status").text
    assert 'name="archives"' not in page and "der Backup-Dienst läuft nicht" in page
    with session_scope(factory) as s:
        s.get(Setting, STATUS_KEY).value = {"heartbeat_at": utcnow().isoformat()}
    page = web.get("/status").text
    assert 'name="archives"' in page and "Ohne Häkchen bleiben die Backup-Archive" in page
    web.post("/settings/accounts/other/purge", headers=ORIGIN, data={"archives": "1"}, follow_redirects=False)
    assert take_purges(factory) == [("other", 1)]
    assert take_purges(factory) == []                                           # taken once


def test_backup_service_removes_only_that_mailbox_s_archives(tmp_path, factory, store):
    target = tmp_path / "backup"
    cfg = AppConfig(data_dir=str(tmp_path), accounts=[
        AccountConfig(id="kept", preset="gmx", username="k@gmx.de", password_env="TEST_PW")],
        backup=BackupConfig(enabled=True, target_dir=str(target)))
    runner = BackupRunner(cfg, factory, store)
    for acc in ("kept", "gone", "mixed"):
        (target / acc).mkdir(parents=True)
        for name in ("2024.7z", "2025-03.7z", "_index.7z", ".2025-04.7z.partial"):
            (target / acc / name).write_bytes(b"x")
    (target / "mixed" / "notizen.txt").write_text("meins")
    (target / "LIESMICH.txt").write_text("x")
    assert runner.purge("kept", 1) == 0 and len(list((target / "kept").iterdir())) == 4    # still set up
    assert runner.purge("gone", 1) == 4 and not (target / "gone").exists()
    assert runner.purge("mixed", 1) == 4
    assert [f.name for f in (target / "mixed").iterdir()] == ["notizen.txt"]              # not the backup's file
    for bad in ("..", ".", "", "users", "gone/../kept", "missing"):
        assert runner.purge(bad, 1) == 0
    assert (target / "LIESMICH.txt").exists() and len(list((target / "kept").iterdir())) == 4
    # another user's mailbox lies under users/<name>/
    (target / "users" / "user-7" / "gone").mkdir(parents=True)
    (target / "users" / "user-7" / "gone" / "2024.7z").write_bytes(b"x")
    assert runner.purge("gone", 7) == 1 and not (target / "users" / "user-7" / "gone").exists()


# ------------------------------------------------- a sync that runs into a removal
def test_worker_sync_does_not_bring_a_deleted_mailbox_back(factory, store, clock, monkeypatch):
    """The worker learns of a removal seconds later; a sync starting in between found no row
    and created it again – with the deleted user as its owner."""
    monkeypatch.setenv("TEST_PW", "secret")
    cfg = AccountConfig(id="gone", preset="gmx", username="gone@gmx.de", password_env="TEST_PW")
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    with pytest.raises(SyncStopped):
        AccountSyncer(cfg, factory, store, clock=clock, create_account=False).run(imap)
    with tenancy.system(), factory() as s:
        assert s.get(Account, "gone") is None
        assert s.scalar(select(Folder.id)) is None and s.scalar(select(Message.id)) is None


def test_sync_ends_quietly_when_its_mailbox_goes_meanwhile(factory, store, clock, monkeypatch):
    monkeypatch.setenv("TEST_PW", "secret")
    cfg = _sync(factory, store, clock, "gone", 1)
    syncer = AccountSyncer(cfg, factory, store, clock=clock, create_account=False)

    def removed_now(client, stats):
        with session_scope(factory) as s:
            users.purge_account(s, "gone")
        raise RuntimeError("write into rows that are gone")
    monkeypatch.setattr(syncer, "_sync_folder_list", removed_now)
    with pytest.raises(SyncStopped):
        syncer.run(FakeIMAP())
    with tenancy.system(), factory() as s:
        assert s.get(Account, "gone") is None


# --------------------------------------------------- content nobody has any more
def _orphans(factory, store, clock, *numbers: int) -> dict[int, str]:
    """Mails of a mailbox that was removed for good: id → sha256."""
    _sync(factory, store, clock, "gone", *numbers)
    with session_scope(factory) as s:
        users.purge_account(s, "gone")
    with tenancy.system(), factory() as s:
        found = dict(s.execute(select(Message.id, Message.sha256)).all())
    assert len(found) == len(numbers) and all(store.path(sha).exists() for sha in found.values())
    return found


def test_purge_orphans_removes_rows_and_files(factory, store, clock, monkeypatch):
    monkeypatch.setenv("TEST_PW", "secret")
    found = _orphans(factory, store, clock, 1, 2, 3)
    assert users.purge_orphans(factory, store, batch=2) == 3
    with tenancy.system(), factory() as s:
        assert s.scalar(select(Message.id)) is None
    assert not any(store.path(sha).exists() for sha in found.values())


def test_purge_orphans_leaves_a_mail_somebody_got_back_meanwhile(factory, store, clock, monkeypatch):
    """The same content arrived in another mailbox after the list was made: deleting it
    answered with a server error, and the rows of the mails before it stayed without a file."""
    monkeypatch.setenv("TEST_PW", "secret")
    found = _orphans(factory, store, clock, 1, 2)
    back = min(found)
    listed = users.orphaned_messages

    def then_it_comes_back(s):
        ids = listed(s)
        with tenancy.system(), session_scope(factory) as other:
            grant(other, 1, back)
        return ids
    monkeypatch.setattr(users, "orphaned_messages", then_it_comes_back)
    assert users.purge_orphans(factory, store) == 1
    with tenancy.system(), factory() as s:
        assert list(s.scalars(select(Message.id))) == [back]
    assert store.path(found[back]).exists()
    assert not store.path(found[max(found)]).exists()


def test_purge_orphans_that_breaks_off_leaves_no_row_without_its_file(factory, store, clock, monkeypatch):
    monkeypatch.setenv("TEST_PW", "secret")
    found = _orphans(factory, store, clock, 1, 2, 3)
    opened = []

    def breaking():         # the list, the first batch – and then the database is away
        opened.append(1)
        if len(opened) > 2:
            raise RuntimeError("database away")
        return factory()
    with pytest.raises(RuntimeError):
        users.purge_orphans(breaking, store, batch=1)
    with tenancy.system(), factory() as s:
        left = dict(s.execute(select(Message.id, Message.sha256)).all())
    assert len(left) == 2
    assert all(store.path(sha).exists() for sha in left.values())
    assert [store.path(sha).exists() for mid, sha in found.items() if mid not in left] == [False]
    assert users.purge_orphans(factory, store) == 2         # the next run takes the rest


def test_removing_for_good_answers_even_if_the_clean_up_fails(web, factory, monkeypatch, caplog):  # noqa: F811
    _remove_from_config(web, "other")

    def fails(*a, **k):
        raise RuntimeError("clean-up broke")
    monkeypatch.setattr(users, "purge_orphans", fails)
    r = web.post("/settings/accounts/other/purge", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/status"
    with tenancy.system(), factory() as s:
        assert s.get(Account, "other") is None
    assert "nobody has any more failed" in caplog.text
