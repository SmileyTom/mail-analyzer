"""Put mail back on the server that is gone there ("Auf Server gelöscht")."""

from __future__ import annotations

import imaplib
import time

import pytest
from sqlalchemy import select

from mailanalyzer import restore
from mailanalyzer.actions import ActionError
from mailanalyzer.models import Action, Folder, Location, Message, MessageUserState, utcnow

from fake_imap import FakeFolder, make_raw
from test_actions import events, locations, setup  # noqa: F401
from test_web_actions import ORIGIN, web  # noqa: F401


def finish(job):
    for _ in range(500):
        if not job.running:
            return job
        time.sleep(0.01)
    raise AssertionError("still running")


def deleted(factory):
    with factory() as s:
        return sorted(s.scalars(select(MessageUserState.message_id).where(
            MessageUserState.deleted_on_server_at.is_not(None))))


def folder_id(factory, name):
    with factory() as s:
        return s.scalar(select(Folder.id).where(Folder.name == name))


@pytest.fixture
def gone(setup, factory, clock):   # noqa: F811
    """n mails deleted by another program; ``path``: the folders they went through."""
    def build(n=1, path=("INBOX",), flags=(), raw=None, **kw):
        reader, writer, syncer, svc = setup(**kw)
        for i in range(1, n + 1):
            uid = reader.add(path[0], raw or make_raw(i), flags)
            syncer.run(reader)
            for a, b in zip(path, path[1:]):
                uid = reader.move_msg(a, uid, b)
                syncer.run(reader)
            reader.delete(path[-1], uid)
        syncer.run(reader)
        clock.advance(700)
        syncer.run(reader)
        assert deleted(factory) == list(range(1, n + 1))
        return reader, writer, syncer, svc
    return build


def again(svc, *ids, folder=None):
    return finish(svc.restorer.start(list(ids), folder))


def test_goes_back_byte_for_byte_with_its_date(gone, factory, clock):
    reader, writer, syncer, svc = gone(flags=(b"\\Flagged", b"\\Deleted", b"$Label1"))
    job = again(svc, 1)
    assert job.done == [1] and not job.failed
    assert list(reader.folders["INBOX"].messages.values()) == [(make_raw(1), (b"\\Flagged", b"\\Seen"))]
    assert writer.append_time.year == 2025                       # its old date, not today
    assert deleted(factory) == [] and locations(factory) == [("INBOX", 2)]
    # the sync knows it: no second mail, no further entries
    for _ in range(3):
        clock.advance(700)
        syncer.run(reader)
    with factory() as s:
        assert len(list(s.scalars(select(Message)))) == 1
    assert [e.details["by"] for e in events(factory, "restored")] == ["user"]
    assert events(factory, "added_to_folder") == [] and len(events(factory, "deleted_on_server")) == 1


@pytest.mark.parametrize("path,target", [
    (("INBOX", "Papierkorb"), "INBOX"), (("INBOX", "Projekte", "Papierkorb"), "Projekte"),
    (("INBOX", "Projekte", "Spam", "Papierkorb"), "Projekte"), (("Papierkorb",), "INBOX"), (("Spam",), "INBOX")])
def test_goes_where_it_was_before_the_trash(gone, path, target):
    reader, _, _, svc = gone(path=path)
    assert again(svc, 1).done == [1]
    assert [n for n, f in reader.folders.items() if f.messages] == [target]


def test_inbox_when_the_folder_is_gone(gone):
    reader, _, syncer, svc = gone(path=("Projekte",))
    del reader.folders["Projekte"]
    syncer.run(reader)
    assert again(svc, 1).done == [1] and len(reader.folders["INBOX"].messages) == 1


def test_all_mail_gives_way_to_the_inbox(gone, factory):
    reader, _, _, svc = gone()
    with factory() as s:
        box = Folder(account_id="test", name="Alle", delimiter="/", special_use="\\All", selectable=True)
        s.add(box)
        s.flush()
        s.add(Location(message_id=1, folder_id=box.id, uidvalidity=1, uid=5, flags="",
                       removed_at=s.scalar(select(Location.removed_at))))
        s.commit()
        assert svc.restorer.plan(s, 1).folder == "INBOX"


def test_another_folder_can_be_chosen_but_not_the_trash(gone, factory):
    reader, _, _, svc = gone(2)
    assert again(svc, 1, folder=folder_id(factory, "Archiv")).done == [1]
    assert len(reader.folders["Archiv"].messages) == 1
    job = again(svc, 2, folder=folder_id(factory, "Papierkorb"))
    assert job.done == [] and deleted(factory) == [2]


def test_a_mail_that_is_there_again_is_not_doubled(gone, factory):
    reader, writer, _, svc = gone()
    reader.add("INBOX", make_raw(1))                 # put back by another program, not synced yet
    assert again(svc, 1).done == [1]
    assert len(reader.folders["INBOX"].messages) == 1
    assert not [w for w in writer.write_log if w[0] == "append"] and deleted(factory) == []


def test_a_mail_still_in_the_trash_is_moved_back(gone, factory):
    reader, writer, _, svc = gone()
    reader.add("Papierkorb", make_raw(1))
    assert again(svc, 1).done == [1]
    assert len(reader.folders["INBOX"].messages) == 1 and reader.folders["Papierkorb"].messages == {}
    assert not [w for w in writer.write_log if w[0] == "append"]
    assert [n for n, _ in locations(factory)] == ["INBOX"] and deleted(factory) == []


def test_another_mail_with_the_same_message_id_does_not_count(gone):
    reader, _, _, svc = gone()
    reader.add("INBOX", make_raw(1, subject="Something else"))
    assert again(svc, 1).done == [1] and len(reader.folders["INBOX"].messages) == 2


def test_connection_lost_after_the_server_took_it(gone, factory, monkeypatch):
    reader, writer, _, svc = gone()
    real = writer.append

    def append(*a, **kw):
        real(*a, **kw)
        raise OSError("connection lost")
    monkeypatch.setattr(writer, "append", append)
    job = again(svc, 1)
    assert job.done == [] and sum(job.failed.values()) == 1 and deleted(factory) == [1]
    assert again(svc, 1).done == [1] and len(reader.folders["INBOX"].messages) == 1


def test_server_without_appenduid(gone, factory, monkeypatch):
    reader, writer, _, svc = gone()
    real = writer.append
    monkeypatch.setattr(writer, "append", lambda *a, **kw: (real(*a, **kw), b"APPEND done")[1])
    assert again(svc, 1).done == [1] and locations(factory) == [("INBOX", 2)]


def test_server_that_changes_the_mail_does_not_make_a_second_one(gone, factory, clock, monkeypatch):
    reader, writer, syncer, svc = gone()
    real = writer.append
    monkeypatch.setattr(writer, "append", lambda f, raw, **kw: real(f, b"X-Stored: yes\r\n" + raw, **kw))
    assert again(svc, 1).done == [1]
    for _ in range(3):
        clock.advance(700)
        syncer.run(reader)
    with factory() as s:
        assert len(list(s.scalars(select(Message)))) == 1
    assert deleted(factory) == []


def test_full_mailbox_stops_after_a_few(gone, factory, monkeypatch):
    reader, writer, _, svc = gone(5)
    calls = []

    def append(*a, **kw):
        calls.append(1)
        raise imaplib.IMAP4.error("append failed: [OVERQUOTA] mailbox full")
    monkeypatch.setattr(writer, "append", append)
    job = again(svc, 1, 2, 3, 4, 5)
    assert job.done == [] and sum(job.failed.values()) == 5 and len(calls) == restore.MAX_FAILURES
    assert "mailbox full" in next(iter(job.failed)) and deleted(factory) == [1, 2, 3, 4, 5]


def test_reasons_why_not(gone, factory, store):
    _, writer, _, svc = gone(3)
    acc = svc.config.accounts[0]

    def reason(mid):
        with factory() as s:
            return svc.restorer.plan(s, mid).reason
    acc.mode = "read_only"
    assert reason(1) == restore.NOT_WRITABLE and again(svc, 1).done == []
    acc.mode = "read_write"
    svc.config.all_accounts = []
    assert reason(1) == restore.NO_MAILBOX
    svc.config.all_accounts = [acc]
    with factory() as s:
        s.get(Message, 1).truncated = True
        damaged, missing = store.path(s.get(Message, 2).sha256), store.path(s.get(Message, 3).sha256)
        s.commit()
    damaged.chmod(0o644)
    damaged.write_bytes(damaged.read_bytes() + b"x")
    missing.unlink()
    assert reason(1) == restore.HEADERS_ONLY and reason(3) == restore.NO_ORIGINAL
    job = again(svc, 1, 2, 3)
    assert job.done == [] and job.failed == {restore.HEADERS_ONLY: 1, restore.NO_ORIGINAL: 2}
    assert not [w for w in writer.write_log if w[0] == "append"]


def test_mail_in_a_mailbox_is_refused(gone):
    reader, _, syncer, svc = gone()
    reader.add("INBOX", make_raw(2))
    syncer.run(reader)
    assert again(svc, 2).failed == {restore.STILL_THERE: 1}


def test_a_second_click_while_it_runs(gone, monkeypatch):
    reader, writer, _, svc = gone()
    real = writer.append
    monkeypatch.setattr(writer, "append", lambda *a, **kw: (time.sleep(0.3), real(*a, **kw))[1])
    job = svc.restorer.start([1])
    with pytest.raises(ActionError):
        svc.restorer.start([1])
    assert finish(job).done == [1] and len(reader.folders["INBOX"].messages) == 1


def test_restoring_is_not_part_of_undo(gone, factory):
    _, _, _, svc = gone()
    again(svc, 1)
    with factory() as s:
        assert s.scalar(select(Action.purpose)) == "restore"
        batch = s.scalar(select(Action.batch_id))
    with pytest.raises(ActionError):
        svc.undo(batch)


# ------------------------------------------------------------------- in the app
@pytest.fixture
def web_gone(web, factory):   # noqa: F811
    """Mails 1 and 2 deleted on the server; they belong to one conversation."""
    web.reader.folders["INBOX"].messages.clear()
    with factory() as s:
        for loc in s.scalars(select(Location).where(Location.message_id.in_([1, 2]))):
            loc.removed_at = utcnow()
            s.get(Message, loc.message_id).thread_key = "t"
            st = s.get(MessageUserState, (1, loc.message_id)) or MessageUserState(owner_id=1, message_id=loc.message_id)
            st.deleted_on_server_at = utcnow()
            s.add(st)
        s.commit()
    return web


def _done(c, job):
    for _ in range(300):
        if not job["running"]:
            return job
        time.sleep(0.01)
        job = c.get(f"/restore/{job['id']}").json()
    raise AssertionError("still running")


def test_button_question_and_result(web_gone, factory):
    c = web_gone
    pane = c.get("/messages/1/pane").text
    assert "restore-mail" in pane and "Hochgeladene Mail" not in pane
    page = c.get("/mail?view=deleted").text
    assert 'data-bulk="restore"' in page and 'data-bulk="archive"' not in page
    assert 'data-bulk="restore"' not in c.get("/mail?view=inbox").text
    plan = c.post("/restore/plan", headers=ORIGIN, json={"items": [{"message_id": 1}, {"message_id": 3}]}).json()
    assert plan["ids"] == [1]
    assert [f["label"] for f in plan["folders"] if f["id"] == plan["folder_id"]] == ["Posteingang"]
    assert plan["blocked"] == [{"reason": restore.STILL_THERE, "count": 1}]
    assert "Papierkorb" not in [f["label"] for f in plan["folders"]]
    job = _done(c, c.post("/restore", headers=ORIGIN, json={"items": [{"message_id": 1}]}).json())
    assert job["done"] == [1] and job["folders"][0]["label"].endswith("Posteingang")
    assert "restore-mail" not in c.get("/messages/1/pane").text
    assert "Test message 1" in c.get("/mail?view=inbox").text


def test_a_conversation_row_stands_for_all_its_deleted_mails(web_gone):
    plan = web_gone.post("/restore/plan", headers=ORIGIN, json={"items": [{"message_id": 2, "thread": True}]}).json()
    assert plan["ids"] == [1, 2]


def test_read_only_mailbox_names_the_reason_and_the_file(web_gone):
    from mailanalyzer.web.app import app
    app.state.config.accounts[0].mode = "read_only"
    pane = web_gone.get("/messages/1/pane").text
    assert "restore-mail" not in pane and restore.NOT_WRITABLE in pane and "raw?download=1" in pane


@pytest.mark.parametrize("body", [{}, {"items": []}, {"items": ["x"]}, {"items": [{"message_id": "a"}]},
                                  {"items": [{"message_id": 1}], "folder": "INBOX"}])
def test_bad_input(web_gone, body):
    assert web_gone.post("/restore", headers=ORIGIN, json=body).status_code == 400
    assert web_gone.get("/restore/nope").status_code == 404


def test_same_headers_with_another_body_is_not_the_mail(gone, factory):
    """B8-18: another version with the same header lines (say, the attachment taken out) lay in
    the folder; the mail counted as put back and was nowhere on the server."""
    reader, writer, _, svc = gone()
    raw = make_raw(1)
    head, _, _body = raw.partition(b"\r\n\r\n")
    reader.add("INBOX", head + b"\r\n\r\nGanz anderer Inhalt\r\n")
    assert again(svc, 1).done == [1]
    assert len(reader.folders["INBOX"].messages) == 2
    assert [w for w in writer.write_log if w[0] == "append"] and deleted(factory) == []

