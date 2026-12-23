"""Empty the trash: the only place where the app deletes for good on a mail server."""

from __future__ import annotations

import re
import time

import pytest
from sqlalchemy import select

from mailanalyzer.actions import NO_UIDPLUS, REINDEXED, ActionError
from mailanalyzer.models import Action, Event, Folder, Location, Message, MessageUserState

from fake_imap import make_raw
from test_actions import events, setup  # noqa: F401
from test_web_actions import ORIGIN, web  # noqa: F401


def folder_id(factory, name="Papierkorb"):
    with factory() as s:
        return s.scalar(select(Folder.id).where(Folder.name == name))


def finish(job):
    for _ in range(500):
        if not job.running:
            return job
        time.sleep(0.01)
    raise AssertionError("still running")


def empty(svc, fid):
    return finish(svc.trash.start(fid, svc.trash.info(fid)["up_to"]))


@pytest.fixture
def box(setup, factory):   # noqa: F811
    def build(n=3, **kw):
        reader, writer, syncer, svc = setup(**kw)
        for i in range(1, n + 1):
            reader.add("Papierkorb", make_raw(i))
        syncer.run(reader)
        return reader, writer, syncer, svc, folder_id(factory)
    return build


def test_deletes_on_the_server_and_keeps_the_copy(box, factory, store, clock):
    reader, writer, syncer, svc, fid = box()
    reader.add("INBOX", make_raw(9))
    syncer.run(reader)
    job = empty(svc, fid)
    assert (job.done, job.total, job.error, sum(job.kept.values())) == (3, 3, None, 0)
    assert reader.folders["Papierkorb"].messages == {} and len(reader.folders["INBOX"].messages) == 1
    with factory() as s:
        assert len(list(s.scalars(select(MessageUserState).where(
            MessageUserState.deleted_on_server_at.is_not(None))))) == 3
        assert all(store.exists(m.sha256) for m in s.scalars(select(Message)))
        assert {(a.kind, a.purpose, a.status) for a in s.scalars(select(Action))} == {
            ("delete", "empty_trash", "done")}
    # the sync finds nothing more to say about them
    for _ in range(3):
        clock.advance(700)
        syncer.run(reader)
    assert [e.details["by"] for e in events(factory, "deleted_on_server")] == ["user"] * 3


def test_works_in_batches(box, monkeypatch):
    monkeypatch.setattr("mailanalyzer.trash.BATCH", 2)
    reader, _, _, svc, fid = box(5)
    assert empty(svc, fid).done == 5 and reader.folders["Papierkorb"].messages == {}


def test_mail_that_came_after_the_question_stays(box):
    reader, _, syncer, svc, fid = box()
    up_to = svc.trash.info(fid)["up_to"]
    reader.add("Papierkorb", make_raw(4))
    syncer.run(reader)                              # known to the app by now
    unknown = reader.add("Papierkorb", make_raw(5))     # not even known
    assert finish(svc.trash.start(fid, up_to)).done == 3
    assert sorted(reader.folders["Papierkorb"].messages) == [4, unknown]


def test_mail_marked_by_another_program_is_left_alone(box):
    reader, _, _, svc, fid = box()
    other = reader.add("Papierkorb", make_raw(7), (b"\\Deleted",))
    assert empty(svc, fid).done == 3
    assert list(reader.folders["Papierkorb"].messages) == [other]


def test_other_content_at_the_uid_stays(box):
    reader, _, _, svc, fid = box()
    reader.folders["Papierkorb"].messages[2] = (make_raw(8), ())
    job = empty(svc, fid)
    assert job.done == 2 and job.kept["changed"] == 1
    assert reader.folders["Papierkorb"].messages == {2: (make_raw(8), ())}


def test_nothing_is_deleted_without_a_complete_copy(box, factory, store):
    reader, _, _, svc, fid = box()
    with factory() as s:
        headers_only, damaged = s.get(Message, 1), s.get(Message, 2)
        headers_only.truncated = True
        s.commit()
        path = store.path(damaged.sha256)
    path.chmod(0o644)
    path.write_bytes(path.read_bytes().replace(b"Hello", b"Hullo"))     # same headers, broken body
    info = svc.trash.info(fid)
    assert (info["count"], info["large"]) == (2, 1)
    job = empty(svc, fid)
    assert (job.done, job.large, job.kept["changed"]) == (1, 1, 1)
    assert sorted(reader.folders["Papierkorb"].messages) == [1, 2]


def test_moved_out_by_another_program_meanwhile(box):
    reader, _, _, svc, fid = box()
    up_to = svc.trash.info(fid)["up_to"]
    reader.move_msg("Papierkorb", 2, "INBOX")
    job = finish(svc.trash.start(fid, up_to))
    assert (job.done, job.gone, sum(job.kept.values())) == (2, 1, 0)
    assert len(reader.folders["INBOX"].messages) == 1


def test_reindexed_folder_stops(box):
    reader, _, _, svc, fid = box()
    reader.reset_uidvalidity("Papierkorb")
    job = empty(svc, fid)
    assert job.done == 0 and job.error == REINDEXED and len(reader.folders["Papierkorb"].messages) == 3


def test_server_without_uidplus_deletes_nothing(box, monkeypatch):
    reader, writer, _, svc, fid = box()
    monkeypatch.setattr(writer, "capabilities", lambda: (b"IMAP4REV1", b"MOVE"))
    job = empty(svc, fid)
    assert job.done == 0 and job.error == NO_UIDPLUS
    assert [f for _, f in reader.folders["Papierkorb"].messages.values()] == [()] * 3


@pytest.mark.parametrize("how", ["raises", "ignores"])
def test_failed_expunge_takes_the_mark_back(box, factory, monkeypatch, how):
    reader, writer, _, svc, fid = box()

    def expunge(uids):
        if how == "raises":
            raise OSError("connection lost")
    monkeypatch.setattr(writer, "uid_expunge", expunge)
    job = empty(svc, fid)
    assert job.done == 0 and (job.error if how == "raises" else job.kept["refused"] == 3)
    assert [f for _, f in reader.folders["Papierkorb"].messages.values()] == [()] * 3
    with factory() as s:
        assert {a.status for a in s.scalars(select(Action))} == {"failed"}
        assert s.scalar(select(Location.id).where(Location.removed_at.is_not(None))) is None


def test_mail_also_in_another_folder_is_not_reported_as_deleted(box, factory):
    reader, _, syncer, svc, fid = box(1)
    reader.add("INBOX", make_raw(1))
    syncer.run(reader)
    assert empty(svc, fid).done == 1
    assert events(factory, "deleted_on_server") == []
    assert events(factory, "removed_from_folder")[0].details["still_in"] == ["INBOX"]
    with factory() as s:
        assert s.scalar(select(MessageUserState).where(MessageUserState.deleted_on_server_at.is_not(None))) is None


def test_only_the_trash_and_only_where_allowed(box, factory):
    reader, writer, _, svc, fid = box()
    for name in ("INBOX", "Projekte", "Archiv", "Spam"):
        with pytest.raises(ActionError):
            svc.trash.start(folder_id(factory, name), 10)
    for bad in (None, True, "5", 0, -1, 2 ** 40):
        with pytest.raises(ActionError):
            svc.trash.start(fid, bad)
    acc = svc.config.accounts[0]
    acc.empty_trash = False
    with pytest.raises(ActionError):
        svc.trash.start(fid, 10)
    acc.empty_trash, acc.mode = True, "read_only"
    with pytest.raises(ActionError):
        svc.trash.info(fid)
    assert len(reader.folders["Papierkorb"].messages) == 3


def test_a_folder_chosen_as_trash_is_never_the_sent_folder(box, factory):
    reader, _, _, svc, _ = box()
    svc.config.accounts[0].special_folders = {"trash": "Archiv"}
    with pytest.raises(ActionError):
        svc.trash.info(folder_id(factory, "Archiv"))


def test_switching_off_stops_a_run(box, monkeypatch):
    monkeypatch.setattr("mailanalyzer.trash.BATCH", 1)
    reader, writer, _, svc, fid = box()
    real = writer.uid_expunge

    def expunge(uids):
        real(uids)
        svc.config.accounts[0].empty_trash = False
    monkeypatch.setattr(writer, "uid_expunge", expunge)
    job = empty(svc, fid)
    assert job.done == 1 and job.error and len(reader.folders["Papierkorb"].messages) == 2


def test_emptying_cannot_be_undone(box, factory):
    _, _, _, svc, fid = box()
    empty(svc, fid)
    with factory() as s:
        batch = s.scalar(select(Action.batch_id))
    with pytest.raises(ActionError):
        svc.undo(batch)


# ------------------------------------------------------------------- in the app
def test_button_question_and_result(web, factory):   # noqa: F811
    fid = folder_id(factory)
    page = lambda q="": web.get(f"/mail?folder={fid}{q}").text   # noqa: E731
    assert 'class="link danger empty-trash"' not in page()          # empty
    web.post("/actions", headers=ORIGIN, json={"purpose": "trash", "items": [{"message_id": 1}]})
    assert 'class="link danger empty-trash"' in page() and 'data-can-empty="1"' in page()
    assert 'class="link danger empty-trash"' not in page("&q=test&scope=here")
    assert 'class="link danger empty-trash"' not in web.get("/mail?view=inbox").text
    info = web.get(f"/folders/{fid}/empty").json()
    assert info["count"] == 1 and info["job"] is None
    assert web.post(f"/folders/{fid}/empty", headers=ORIGIN, json={}).status_code == 400
    assert web.post(f"/folders/{fid}/empty", headers=ORIGIN, json={"up_to": info["up_to"]}).json()["ok"]
    from mailanalyzer.web.app import app
    assert finish(app.state.actions.trash.job(fid)).done == 1
    text = page()
    assert "Endgültig vom Mailserver gelöscht:" in text and "empty-trash" not in text
    assert "Test message 1" in web.get("/mail?view=deleted").text
    assert "Hello world 1" in web.get("/messages/1/body").text


def test_switch_hides_the_button(web, factory):   # noqa: F811
    from mailanalyzer.web.app import app
    web.post("/actions", headers=ORIGIN, json={"purpose": "trash", "items": [{"message_id": 1}]})
    app.state.config.accounts[0].empty_trash = False
    fid = folder_id(factory)
    page = web.get(f"/mail?folder={fid}").text
    assert "empty-trash" not in page and "data-can-empty" not in page
    assert web.post(f"/folders/{fid}/empty", headers=ORIGIN, json={"up_to": 99}).status_code == 400
    assert len(web.reader.folders["Papierkorb"].messages) == 1


def test_sidebar_counts_the_deleted_mails(web, factory):   # noqa: F811
    from mailanalyzer.web.app import app
    fid = folder_id(factory)
    web.post("/actions", headers=ORIGIN, json={"purpose": "trash", "items": [{"message_id": 1}, {"message_id": 2}]})
    empty(app.state.actions, fid)
    assert re.search(r'data-side="deleted".*?<span class="count">2</span>', web.get("/mail").text, re.S)


def test_history_names_the_folder(box, factory):
    _, _, _, svc, fid = box(1)
    empty(svc, fid)
    with factory() as s:
        ev = s.scalar(select(Event).where(Event.type == "deleted_on_server"))
        assert ev.folder_from == "Papierkorb"
