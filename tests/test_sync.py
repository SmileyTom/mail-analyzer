from __future__ import annotations

import pytest
from sqlalchemy import select

from mailanalyzer import tenancy
from mailanalyzer.models import Event, Folder, Location, Message

from fake_imap import FakeIMAP, make_raw


def events(factory, type_=None):
    with factory() as s:
        stmt = select(Event).order_by(Event.id)
        if type_:
            stmt = stmt.where(Event.type == type_)
        return list(s.scalars(stmt))


def active_locations(factory):
    with factory() as s:
        rows = s.execute(select(Folder.name, Location.uid)
                         .join(Folder, Location.folder_id == Folder.id)
                         .where(Location.removed_at.is_(None), Location.missing_since.is_(None))).all()
        return sorted(rows)


def test_initial_sync_discovers_all_folders(syncer, factory, store):
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    imap.add("INBOX", make_raw(2), (b"\\Seen",))
    imap.add("Archiv/2024", make_raw(3))
    stats = syncer.run(imap)

    assert stats["new"] == 3
    with factory() as s:
        msgs = list(s.scalars(select(Message)))
        assert {m.subject for m in msgs} == {"Test message 1", "Test message 2", "Test message 3"}
        assert all(store.exists(m.sha256) for m in msgs)
        assert store.get(msgs[0].sha256) in {make_raw(1), make_raw(2), make_raw(3)}
        seen = s.scalar(select(Location).where(Location.uid == 2,
                        Location.folder.has(Folder.name == "INBOX")))
        assert seen.is_seen
        # delivery time from the server, not from the sender's Date header (R3-03)
        assert all(m.delivered_at is not None and m.delivered_at.year == 2025 for m in msgs)
    assert len(events(factory, "discovered")) == 3
    # read-only contract: only BODY.PEEK, sizes and FLAGS were ever fetched
    assert all(b"BODY.PEEK[]" in items or items in ((b"FLAGS",), (b"RFC822.SIZE",))
               for _, items in imap.fetch_log)


def test_huge_mail_is_kept_with_headers_only(syncer, factory, store, clock):
    syncer.cfg.max_message_mb = 1
    imap = FakeIMAP()
    imap.folders.setdefault("Archiv", __import__("fake_imap").FakeFolder())
    imap.add("INBOX", make_raw(1))
    imap.add("INBOX", make_raw(2) + b"x" * (2 * 1024 * 1024))
    stats = syncer.run(imap)

    assert stats["new"] == 2 and stats["too_large"] == 1
    with factory() as s:
        big = s.scalar(select(Message).where(Message.subject == "Test message 2"))
        raw = store.get(big.sha256)
        assert len(raw) < 10_000 and b"nur die Kopfzeilen" in raw
        assert b"Message-ID: <msg2@example.org>" in raw
        assert big.truncated and big.size > 2 * 1024 * 1024        # the real size, not the stub's
        small = s.scalar(select(Message).where(Message.subject == "Test message 1"))
        assert store.get(small.sha256) == make_raw(1) and not small.truncated
    # moved on the server: recognised as the same mail, also with another limit
    syncer.cfg.max_message_mb = 2
    uid = next(u for u, (r, _) in imap.folders["INBOX"].messages.items() if len(r) > 1000)
    imap.move_msg("INBOX", uid, "Archiv")
    clock.advance(60)
    stats = syncer.run(imap)
    assert stats.get("new", 0) == 0 and stats["moved"] == 1


def test_resync_without_changes_is_idempotent(syncer, factory):
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    syncer.run(imap)
    imap.fetch_log.clear()
    stats = syncer.run(imap)
    assert stats == {}
    assert imap.fetch_log == []  # unchanged folder skipped via STATUS
    assert len(events(factory)) == 1


def test_move_between_folders_is_recorded_as_move(syncer, factory, clock):
    imap = FakeIMAP()
    uid = imap.add("INBOX", make_raw(1))
    imap.folders.setdefault("Archiv", __import__("fake_imap").FakeFolder())
    syncer.run(imap)

    imap.move_msg("INBOX", uid, "Archiv")
    clock.advance(60)
    stats = syncer.run(imap)

    assert stats["moved"] == 1
    moved = events(factory, "moved")
    assert len(moved) == 1
    assert (moved[0].folder_from, moved[0].folder_to) == ("INBOX", "Archiv")
    assert active_locations(factory) == [("Archiv", 1)]
    assert events(factory, "deleted_on_server") == []


def test_move_seen_across_two_cycles(syncer, factory, clock):
    """Target appears in a later cycle than the source disappeared."""
    imap = FakeIMAP()
    uid = imap.add("INBOX", make_raw(1))
    syncer.run(imap)

    raw, flags = imap.folders["INBOX"].messages.pop(uid)  # gone, target not yet visible
    clock.advance(60)
    syncer.run(imap)
    assert events(factory, "moved") == []
    assert events(factory, "deleted_on_server") == []  # still within grace

    imap.add("Archiv", raw, flags)
    clock.advance(60)
    syncer.run(imap)
    assert len(events(factory, "moved")) == 1


def test_delete_is_recorded_after_grace_and_message_kept(syncer, factory, clock, store):
    imap = FakeIMAP()
    uid = imap.add("INBOX", make_raw(1))
    syncer.run(imap)

    imap.delete("INBOX", uid)
    clock.advance(60)
    syncer.run(imap)
    assert events(factory, "deleted_on_server") == []

    clock.advance(600)
    stats = syncer.run(imap)
    assert stats["deleted"] == 1
    with factory() as s, tenancy.as_user(1):
        msg = s.scalar(select(Message))
        assert msg.deleted_on_server_at is not None
        assert store.exists(msg.sha256)  # archive keeps it
    ev = events(factory, "deleted_on_server")[0]
    assert ev.folder_from == "INBOX"


def test_copy_is_added_to_folder(syncer, factory, clock):
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    syncer.run(imap)
    imap.add("Wichtig", make_raw(1))
    clock.advance(60)
    syncer.run(imap)
    assert events(factory, "added_to_folder") == []  # could still be a move
    clock.advance(600)
    syncer.run(imap)
    assert len(events(factory, "added_to_folder")) == 1
    assert len(active_locations(factory)) == 2
    with factory() as s, tenancy.as_user(1):
        assert s.scalar(select(Message).where(Message.id == 1)).deleted_on_server_at is None


def test_delete_from_one_of_two_folders(syncer, factory, clock):
    imap = FakeIMAP()
    uid = imap.add("INBOX", make_raw(1))
    imap.add("Wichtig", make_raw(1))
    syncer.run(imap)
    imap.delete("INBOX", uid)
    clock.advance(700)
    syncer.run(imap)
    clock.advance(700)
    syncer.run(imap)
    rem = events(factory, "removed_from_folder")
    assert len(rem) == 1 and rem[0].details == {"still_in": ["Wichtig"]}
    assert events(factory, "deleted_on_server") == []


def test_uidvalidity_reset_does_not_fake_deletions(syncer, factory, clock):
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    imap.add("INBOX", make_raw(2))
    syncer.run(imap)
    imap.reset_uidvalidity("INBOX")
    clock.advance(60)
    syncer.run(imap)
    clock.advance(700)
    syncer.run(imap)
    assert events(factory, "deleted_on_server") == []
    assert events(factory, "moved") == []
    assert len(events(factory, "folder_reset")) == 1
    assert len(active_locations(factory)) == 2


def test_removed_folder_messages_become_deleted(syncer, factory, clock):
    imap = FakeIMAP()
    imap.add("Alt", make_raw(1))
    syncer.run(imap)
    del imap.folders["Alt"]
    clock.advance(700)
    syncer.run(imap)
    clock.advance(700)
    syncer.run(imap)
    assert len(events(factory, "deleted_on_server")) == 1
    with factory() as s:
        assert s.scalar(select(Folder).where(Folder.name == "Alt")).removed_at is not None


def test_restore_after_delete(syncer, factory, clock):
    imap = FakeIMAP()
    uid = imap.add("INBOX", make_raw(1))
    syncer.run(imap)
    imap.delete("INBOX", uid)
    clock.advance(700)
    syncer.run(imap)
    clock.advance(700)
    syncer.run(imap)
    imap.add("INBOX", make_raw(1))
    clock.advance(60)
    syncer.run(imap)
    assert len(events(factory, "restored")) == 1
    with factory() as s, tenancy.as_user(1):
        assert s.scalar(select(Message)).deleted_on_server_at is None


def test_flag_changes_are_updated(syncer, factory, clock):
    imap = FakeIMAP()
    uid = imap.add("INBOX", make_raw(1))
    syncer.run(imap)
    # mark as read on another client; a new mail makes the folder "changed"
    raw, _ = imap.folders["INBOX"].messages[uid]
    imap.folders["INBOX"].messages[uid] = (raw, (b"\\Seen",))
    imap.add("INBOX", make_raw(2))
    clock.advance(60)
    syncer.run(imap)
    with factory() as s:
        loc = s.scalar(select(Location).where(Location.uid == uid))
        assert loc.is_seen


def test_folder_filter_excludes(account_cfg, factory, store, clock):
    from mailanalyzer.sync import AccountSyncer
    account_cfg.folders.exclude = ["Spam"]
    syncer = AccountSyncer(account_cfg, factory, store, clock=clock)
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    imap.add("Spam", make_raw(2))
    syncer.run(imap)
    assert active_locations(factory) == [("INBOX", 1)]
    with factory() as s:
        assert s.scalar(select(Folder).where(Folder.name == "Spam")).special_use == "\\Junk"


def test_nul_bytes_are_stripped_and_do_not_block(syncer, factory):
    imap = FakeIMAP()
    bad = make_raw(1, subject="Kaputt\x00Betreff", extra="X-Weird: a\x00b\r\n").replace(
        b"Hello world 1", b"Text mit \x00 NUL")
    imap.add("INBOX", bad)
    imap.add("INBOX", make_raw(2))
    stats = syncer.run(imap)
    assert stats["new"] == 2
    with factory() as s:
        m = s.scalar(select(Message).where(Message.message_id == "<msg1@example.org>"))
        assert m.subject == "KaputtBetreff" and "\x00" not in (m.body_text or "")


def test_unstorable_message_falls_back_to_minimal(syncer, factory, monkeypatch):
    import mailanalyzer.sync as sync_mod
    real = sync_mod.summarize

    def boom(raw):
        if b"msg1@" in raw:
            raise ValueError("kaputt")
        return real(raw)
    monkeypatch.setattr(sync_mod, "summarize", boom)
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    imap.add("INBOX", make_raw(2))
    stats = syncer.run(imap)
    assert stats["parse_errors"] == 1 and stats["new"] == 2
    with factory() as s:
        assert {m.subject for m in s.scalars(select(Message))} == {"(Header nicht lesbar)", "Test message 2"}


def test_mailcom_preset(monkeypatch):
    from mailanalyzer.config import AccountConfig
    monkeypatch.setenv("X_PW", "x")
    a = AccountConfig(id="mc", preset="mailcom", username="me@mail.com", password_env="X_PW")
    assert (a.host, a.port) == ("imap.mail.com", 993)
    assert "*.mail.com" in a.trust_boundary


def test_login_error_pauses_account(account_cfg, factory, store, monkeypatch):
    import threading
    from imapclient.exceptions import LoginError
    from mailanalyzer import worker
    from mailanalyzer.models import Account
    from mailanalyzer.sync import AccountSyncer
    calls = []

    def bad_connect(cfg):
        calls.append(1)
        raise LoginError("authentication failed")
    monkeypatch.setattr(worker, "connect", bad_connect)
    monkeypatch.setattr(worker, "RETRY_POLL_SECONDS", 0.05)
    syncer = AccountSyncer(account_cfg, factory, store)
    stop = threading.Event()
    t = threading.Thread(target=worker.account_loop, args=(account_cfg, syncer, stop))
    t.start()
    import time
    time.sleep(0.4)
    assert t.is_alive() and calls == [1]              # tried once, now paused
    with factory() as s:
        assert "Anmeldung abgelehnt" in s.get(Account, "test").last_error
    # "Erneut versuchen" in the web UI -> exactly one new attempt
    from mailanalyzer.db import session_scope
    from mailanalyzer.models import Setting
    with session_scope(factory) as s:
        s.add(Setting(key="retry:test", value={}))
    time.sleep(0.4)
    assert calls == [1, 1]
    stop.set(); t.join(timeout=5)
    assert not t.is_alive()


def test_condstore_flag_refresh_with_explicit_uids(syncer, factory, clock):
    """Gmail/CONDSTORE path: second sync must not use '1:*' (IMAPClient rejects it)."""
    imap = FakeIMAP(condstore=True)
    uid = imap.add("INBOX", make_raw(1))
    syncer.run(imap)
    raw, _ = imap.folders["INBOX"].messages[uid]
    imap.folders["INBOX"].messages[uid] = (raw, (b"\\Seen",))
    imap.folders["INBOX"].modseq += 1
    clock.advance(60)
    syncer.run(imap)
    with factory() as s:
        assert s.scalar(select(Location)).is_seen


def test_own_mail_in_sent_folder_is_marked(syncer, factory):
    """SR7 C8: a copy in "Sent" from the mailbox's own address was not delivered to the
    user – no delivery checks, no red light. Mail from others in "Sent", and own mail in
    other folders, stays as it is."""
    from types import SimpleNamespace

    from mailanalyzer.verdict import level_for_list
    imap = FakeIMAP()
    own = make_raw(1).replace(b"Sender 1 <sender1@example.org>", b"Ich <ME@gmx.de>")
    imap.add("Gesendet", own)
    imap.add("Gesendet", make_raw(2))                                         # someone else's address
    imap.add("INBOX", make_raw(3).replace(b"sender3@example.org", b"me@gmx.de"))  # own address, inbox
    stats = syncer.run(imap)
    assert stats["own_sent"] == 1
    with factory() as s:
        marked = {m.subject: m.own_sent for m in s.scalars(select(Message))}
    assert marked == {"Test message 1": True, "Test message 2": False, "Test message 3": False}
    assert "own_sent" not in syncer.run(imap)                                  # marked once
    row = dict(auth_dmarc="fail", auth_dmarc_delivery=None, content_risk="none", analysis_version=99,
               from_name="Ich", from_addr="me@gmx.de", contact_check=None, ai_verdict=None)
    assert level_for_list(SimpleNamespace(**row, own_sent=True)) == "own"
    assert level_for_list(SimpleNamespace(**row, own_sent=False)) == "red"
    assert level_for_list(SimpleNamespace(**{**row, "content_risk": "high"}, own_sent=True)) == "red"
    from mailanalyzer.verdict import verdict
    v = verdict(None, SimpleNamespace(**row, own_sent=True), [], pending=False)
    assert v.level == "own" and v.headline == "Von dir gesendet"
    v = verdict(None, SimpleNamespace(**row, own_sent=True),
                [{"level": "high", "area": "link", "title": "Link auf eine IP-Adresse statt Domain"}], pending=False)
    assert v.level == "red"


@pytest.mark.parametrize("caps", [(b"IMAP4REV1",), (b"IMAP4REV1", b"IDLE")])
def test_waiting_account_syncs_at_once_when_asked(account_cfg, caps):
    """A mail just sent: its mailbox does not wait for the next interval."""
    import threading
    import time

    class Client:
        def capabilities(self):
            return caps

        def select_folder(self, *a, **kw):
            pass

        def idle(self):
            pass

        def idle_done(self):
            pass

        def idle_check(self, timeout):
            time.sleep(min(timeout, 0.05))
            return []
    from mailanalyzer import worker
    t = threading.Thread(target=worker.wait_for_changes, args=(Client(), account_cfg, threading.Event()), daemon=True)
    t.start()
    time.sleep(0.05)
    assert t.is_alive()
    worker.wake_account(account_cfg.id)
    t.join(timeout=5)
    assert not t.is_alive()
