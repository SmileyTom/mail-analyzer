from __future__ import annotations

import pytest
from sqlalchemy import select

from mailanalyzer.actions import ActionError, ActionService, ImapPool, parse_copyuid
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
    # MOVE: imaplib keeps "* OK [COPYUID 7 3 20]" as {"COPYUID": [b"7 3 20"]} (SR4 C-06)
    assert parse_copyuid(b"Move completed", codes=[b"1 1 1", b"7 3:4 20:21"]) == (7, {3: 20, 4: 21})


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


def test_missing_special_folder_can_be_created(setup, factory):
    reader, writer, syncer, svc = setup()
    del reader.folders["Archiv"]
    reader.add("INBOX", make_raw(1))
    syncer.run(reader)
    r = svc.perform("archive", [(1, None)])
    f = r.failed[0]
    assert "special_folders.archive" in f["error"]
    assert (f["code"], f["account"], f["purpose"]) == ("missing_folder", "test", "archive")
    assert svc.create_special_folder("test", "archive", "Ablage") == "Ablage"
    assert "Ablage" in reader.folders and ("subscribe", "Ablage") in writer.write_log
    r = svc.perform("archive", [(1, None)])          # found immediately, before the next sync
    assert r.done == [1] and r.target == "Ablage"
    syncer.run(reader)                                # sync keeps the folder (no duplicate)
    assert locations(factory) == [("Ablage", 1)]


def test_create_special_folder_uses_namespace_prefix_and_checks_mode(setup):
    reader, writer, syncer, svc = setup()
    syncer.run(reader)                    # the mailbox exists in the database
    writer.prefix = "INBOX."
    assert svc.create_special_folder("test", "junk", "Spam2") == "INBOX.Spam2"
    with pytest.raises(ActionError):
        svc.create_special_folder("test", "junk", "  ")
    _, _, _, ro = setup(mode="read_only")
    with pytest.raises(ActionError):
        ro.create_special_folder("test", "archive", "Archive")


def test_unflagged_folder_found_by_name(setup, factory):
    """Folders created by hand often carry no SPECIAL-USE flag."""
    reader, writer, syncer, svc = setup()
    del reader.folders["Archiv"]
    reader.folders["Archive"] = FakeFolder()          # no \\Archive flag in FakeIMAP
    reader.add("INBOX", make_raw(1))
    syncer.run(reader)
    r = svc.perform("archive", [(1, None)])
    assert r.done == [1] and r.target == "Archive"


def test_gmail_archives_to_all_mail(monkeypatch, factory, store, clock):
    monkeypatch.setenv("TEST_PW", "secret")
    acc = AccountConfig(id="g", preset="gmail", username="me@gmail.com", password_env="TEST_PW",
                        mode="read_write")
    reader = FakeIMAP()
    reader.folders["[Gmail]/Alle Nachrichten"] = FakeFolder(flags=(b"\\HasNoChildren", b"\\All"))
    reader.add("INBOX", make_raw(1))
    AccountSyncer(acc, factory, store, clock=clock).run(reader)
    writer = FakeIMAP(writable=True)
    writer.folders = reader.folders
    svc = ActionService(AppConfig(accounts=[acc]), factory, ImapPool(lambda c: writer), store, clock=clock)
    r = svc.perform("archive", [(1, None)])
    assert r.done == [1] and r.target == "[Gmail]/Alle Nachrichten"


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


def test_header_check_ignores_refolding_but_not_changes():
    from mailanalyzer.actions import same_headers
    original = (b"Received: from mx.example.org (mx.example.org [192.0.2.1]) by mail.example.net with ESMTPS id 1\r\n"
                b"Subject: Hallo\r\nDKIM-Signature: v=1; a=rsa-sha256;\r\n\td=example.org; s=s1\r\n\r\nbody\r\n")
    gmail = (b"Received: from mx.example.org (mx.example.org [192.0.2.1])\r\n        by mail.example.net with ESMTPS id 1\r\n"
             b"Subject: Hallo\r\nDKIM-Signature: v=1; a=rsa-sha256; d=example.org;\r\n s=s1\r\n\r\n")
    assert same_headers(gmail, original)
    assert not same_headers(gmail.replace(b"Hallo", b"Hello"), original)
    assert not same_headers(gmail.replace(b"Subject", b"X-Subject"), original)


def gmail_view(head: bytes) -> bytes:
    """What Gmail does to BODY[HEADER] of some old mails (the whole mail, BODY[], stays as it is)."""
    head = head.replace(b" \r\n", b"\r\n").replace(b"X-Old:caf\xe9", b"X-Old: caf\xef\xbf\xbd")
    return head[:-2] + b"Delivered-To: me@example.net\r\n\r\n"


def test_header_view_changed_by_the_server_is_checked_on_the_whole_mail(setup, factory):
    reader, writer, syncer, svc = setup()
    # a Latin-1 byte (not UTF-8), no blank after the colon, a blank at the end of the line
    reader.add("INBOX", make_raw(1, extra="X-Old:caf# \r\n").replace(b"caf#", b"caf\xe9"))
    syncer.run(reader)
    writer.header_view = gmail_view
    r = svc.perform("archive", [(1, None)])
    assert r.done == [1] and r.failed == []
    assert [i for _, i in writer.fetch_log if b"BODY.PEEK[]" in i]        # decided on the whole mail
    assert len(reader.folders["Archiv"].messages) == 1


def test_whole_mail_check_refuses_another_mail_with_the_same_headers(setup, factory):
    """A different mail at the stored UID – same headers, other body – is never moved, even
    when the server's header view is changed and the decision falls to the whole mail."""
    reader, writer, syncer, svc = setup()
    uid = reader.add("INBOX", make_raw(1))
    syncer.run(reader)
    raw, flags = reader.folders["INBOX"].messages[uid]
    reader.folders["INBOX"].messages[uid] = (raw.replace(b"Hello world 1", b"Hello world 2"), flags)
    writer.header_view = gmail_view
    r = svc.perform("archive", [(1, None)])
    assert r.done == [] and "passt nicht" in r.failed[0]["error"]
    assert reader.folders["Archiv"].messages == {} and len(reader.folders["INBOX"].messages) == 1


def test_matching_headers_need_no_download_and_headers_only_copies_none_either(setup, factory):
    reader, writer, syncer, svc = setup()
    reader.add("INBOX", make_raw(1))
    reader.add("INBOX", make_raw(2))
    syncer.run(reader)
    assert svc.perform("archive", [(1, None)]).done == [1]
    assert not [i for _, i in writer.fetch_log if b"BODY.PEEK[]" in i]   # the header block was enough
    with factory() as s:                    # a mail above max_message_mb: the app keeps its headers only
        s.get(Message, 2).truncated = True
        s.commit()
    writer.header_view = gmail_view
    r = svc.perform("archive", [(2, None)])
    assert r.done == [] and "passt nicht" in r.failed[0]["error"]
    assert not [i for _, i in writer.fetch_log if b"BODY.PEEK[]" in i]
