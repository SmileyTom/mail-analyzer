from __future__ import annotations

import pytest
from sqlalchemy import select

from mailanalyzer.actions import ActionService, ImapPool, parse_copyuid
from mailanalyzer.config import AccountConfig, AppConfig
from mailanalyzer.models import Action, Event, Folder, Location, Message
from mailanalyzer.sync import AccountSyncer

from fake_imap import FakeFolder, FakeIMAP, make_raw


@pytest.fixture
def setup(monkeypatch, factory, store, clock):
    monkeypatch.setenv("TEST_PW", "secret")

    def build(mode="read_write", **imap_kw):
        acc = AccountConfig(id="test", preset="gmx", username="me@gmx.de", password_env="TEST_PW",
                            mode=mode, deletion_grace=600)
        cfg = AppConfig(accounts=[acc])
        reader = FakeIMAP(**imap_kw)          # the sync connection (read-only)
        for name in ("Archiv", "Spam", "Papierkorb", "Projekte"):
            reader.folders[name] = FakeFolder()
        writer = FakeIMAP(writable=True, **imap_kw)
        writer.folders = reader.folders       # same mailbox, writable connection
        syncer = AccountSyncer(acc, factory, store, clock=clock)
        service = ActionService(cfg, factory, ImapPool(lambda c: writer), store, clock=clock)
        return reader, writer, syncer, service
    return build


def locations(factory):
    with factory() as s:
        return sorted(s.execute(select(Folder.name, Location.uid).join(Folder)
                                .where(Location.removed_at.is_(None))).all())


def events(factory, type_):
    with factory() as s:
        return list(s.scalars(select(Event).where(Event.type == type_).order_by(Event.id)))


def test_parse_copyuid():
    assert parse_copyuid(b"[COPYUID 7 3:5,9 20:22,30] Done") == (7, {3: 20, 4: 21, 5: 22, 9: 30})
    assert parse_copyuid(b"OK") == (None, {})


def test_archive_moves_on_server_and_records_history(setup, factory, clock):
    reader, writer, syncer, svc = setup()
    reader.add("INBOX", make_raw(1))
    syncer.run(reader)
    r = svc.perform("archive", [(1, None)])
    assert r.done == [1] and not r.failed and r.target == "Archiv"
    assert reader.folders["INBOX"].messages == {} and len(reader.folders["Archiv"].messages) == 1
    assert locations(factory) == [("Archiv", 1)]
    ev = events(factory, "moved")[0]
    assert (ev.folder_from, ev.folder_to, ev.details["by"]) == ("INBOX", "Archiv", "user")
    # the next sync sees a consistent state: no extra events, nothing "deleted"
    clock.advance(700)
    syncer.run(reader)
    clock.advance(700)
    syncer.run(reader)
    assert len(events(factory, "moved")) == 1
    assert events(factory, "deleted_on_server") == [] and events(factory, "added_to_folder") == []


def test_undo_moves_back(setup, factory, clock):
    reader, writer, syncer, svc = setup()
    reader.add("INBOX", make_raw(1))
    reader.add("INBOX", make_raw(2))
    syncer.run(reader)
    r = svc.perform("junk", [(1, None), (2, None)])
    assert sorted(r.done) == [1, 2] and len(reader.folders["Spam"].messages) == 2
    u = svc.undo(r.batch_id)
    assert sorted(u.done) == [1, 2]
    assert len(reader.folders["INBOX"].messages) == 2 and reader.folders["Spam"].messages == {}
    with factory() as s:
        statuses = [a.status for a in s.scalars(select(Action).order_by(Action.id))]
    assert statuses == ["undone", "undone", "done", "done"]
    clock.advance(1400)
    syncer.run(reader)
    assert events(factory, "deleted_on_server") == [] and events(factory, "added_to_folder") == []


def test_refuses_when_message_changed_on_server(setup, factory):
    reader, writer, syncer, svc = setup()
    uid = reader.add("INBOX", make_raw(1))
    syncer.run(reader)
    # phone moved it away and something else now has... nothing at that UID
    reader.move_msg("INBOX", uid, "Projekte")
    r = svc.perform("archive", [(1, None)])
    assert r.done == [] and "nicht mehr unter dieser UID" in r.failed[0]["error"]
    assert len(reader.folders["Projekte"].messages) == 1  # untouched


def test_read_only_account_is_never_written(setup, factory):
    reader, writer, syncer, svc = setup(mode="read_only")
    reader.add("INBOX", make_raw(1))
    syncer.run(reader)
    r = svc.perform("trash", [(1, None)])
    assert r.done == [] and r.failed
    assert writer.write_log == [] and len(reader.folders["INBOX"].messages) == 1


def test_flags_and_flag_undo(setup, factory):
    reader, writer, syncer, svc = setup()
    uid = reader.add("INBOX", make_raw(1))
    syncer.run(reader)
    r = svc.perform("seen", [(1, None)])
    assert r.done == [1] and b"\\Seen" in reader.folders["INBOX"].messages[uid][1]
    with factory() as s:
        assert s.scalar(select(Location)).is_seen
    svc.undo(r.batch_id)
    assert b"\\Seen" not in reader.folders["INBOX"].messages[uid][1]


def test_move_without_copyuid_is_linked_by_sync(setup, factory, clock):
    reader, writer, syncer, svc = setup(copyuid=False)
    reader.add("INBOX", make_raw(1))
    syncer.run(reader)
    r = svc.perform("move", [(1, None)], target="Projekte")
    assert r.done == [1]
    syncer.run(reader)
    clock.advance(1400)
    syncer.run(reader)
    assert locations(factory) == [("Projekte", 1)]
    assert events(factory, "added_to_folder") == [] and len(events(factory, "moved")) == 1
    with factory() as s:
        assert s.scalar(select(Action)).result_uid == 1


def test_fallback_copy_expunge_without_move(setup, factory):
    reader, writer, syncer, svc = setup(move=False)
    reader.add("INBOX", make_raw(1))
    reader.add("INBOX", make_raw(2), (b"\\Deleted",))  # marked by another client
    syncer.run(reader)
    r = svc.perform("archive", [(1, None)])
    assert r.done == [1]
    assert list(reader.folders["INBOX"].messages) == [2]  # the other \\Deleted mail survives


def test_missing_special_folder_gives_clear_error(setup, factory):
    reader, writer, syncer, svc = setup()
    del reader.folders["Archiv"]
    reader.add("INBOX", make_raw(1))
    syncer.run(reader)
    r = svc.perform("archive", [(1, None)])
    assert "special_folders.archive" in r.failed[0]["error"]


def test_refuses_when_other_message_sits_at_uid(setup, factory):
    """UID reused/confused: a different mail at the stored UID must not be moved."""
    reader, writer, syncer, svc = setup()
    uid = reader.add("INBOX", make_raw(1))
    syncer.run(reader)
    raw, flags = reader.folders["INBOX"].messages[uid]
    reader.folders["INBOX"].messages[uid] = (make_raw(9), flags)  # different mail, same UID
    r = svc.perform("archive", [(1, None)])
    assert r.done == [] and "passt nicht" in r.failed[0]["error"]
    assert reader.folders["Archiv"].messages == {}
