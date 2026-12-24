from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from mailanalyzer.config import AccountConfig, AppConfig
from mailanalyzer.models import Message
from mailanalyzer.sync import AccountSyncer
from mailanalyzer.threads import backfill, key_from_headers, key_from_raw

from fake_imap import FakeFolder, FakeIMAP, make_raw

ORIGIN = {"origin": "http://testserver"}


def reply(n: int, root: int, parent: int) -> bytes:
    return make_raw(n, subject=f"Re: Thema {root}",
                    extra=f"In-Reply-To: <msg{parent}@example.org>\r\n"
                          f"References: <msg{root}@example.org> <msg{parent}@example.org>\r\n")


def test_keys():
    root = key_from_raw(make_raw(1))
    assert root and key_from_raw(reply(2, 1, 1)) == root and key_from_raw(reply(3, 1, 2)) == root
    assert key_from_headers(None, "<MSG1@example.org>", None) == root      # case-insensitive
    assert key_from_raw(make_raw(4)) != root
    assert key_from_raw(b"Subject: x\r\n\r\nbody") == ""                  # no ID: own thread


@pytest.fixture
def web(tmp_path, monkeypatch, factory, store, clock):
    monkeypatch.setenv("TEST_PW", "secret")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("MA_AUTH_PASSWORD", "pw")
    acc = AccountConfig(id="test", preset="gmx", username="me@gmx.de", password_env="TEST_PW")
    imap = FakeIMAP()
    imap.folders["Gesendet"] = FakeFolder()
    imap.add("INBOX", make_raw(1, subject="Thema 1"))
    imap.add("Gesendet", reply(2, 1, 1))
    imap.add("INBOX", reply(3, 1, 2))
    imap.add("INBOX", make_raw(4))
    imap.add("INBOX", b"Subject: ohne ID\r\n\r\nx")
    AccountSyncer(acc, factory, store, clock=clock).run(imap)
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path), accounts=[acc])
    with TestClient(webapp.app) as c:
        c.auth = ("admin", "pw")
        yield c


def rows(page: str) -> int:
    return page.count('<li class="msg')


def test_list_grouping_is_optional(web):
    flat = web.get("/mail?view=inbox").text
    assert rows(flat) == 4 and "thread-count" not in flat
    r = web.post("/settings/threads", headers=ORIGIN, data={"back": "/mail?view=inbox"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/mail?view=inbox"
    grouped = web.get("/mail?view=inbox").text
    # messages 1 and 3 are one conversation in the inbox; 4 and the ID-less one stay alone
    assert rows(grouped) == 3 and '<span class="thread-count"' in grouped
    assert "Re: Thema 1" in grouped and "Test message 4" in grouped and "ohne ID" in grouped
    allv = web.get("/mail?view=all").text            # includes the sent reply
    assert '>3</span>' in allv
    web.post("/settings/threads", headers=ORIGIN, data={"back": "https://evil.example/"})
    assert rows(web.get("/mail?view=inbox").text) == 4   # toggled back off
    # open redirect is not possible
    r = web.post("/settings/threads", headers=ORIGIN, data={"back": "https://evil.example/"},
                 follow_redirects=False)
    assert r.headers["location"] == "/mail"
    for bad in ("//evil.example/mail?x", "/mail.evil.example?x", "/mail@evil.example"):
        for form in ("threads", "view"):
            r = web.post(f"/settings/{form}", headers=ORIGIN, data={"back": bad}, follow_redirects=False)
            assert r.headers["location"] == "/mail", bad


def ids(factory) -> dict[str, int]:
    with factory() as s:
        return {m.message_id or "": m.id for m in s.query(Message)}


def test_pane_lists_conversation(web, factory):
    i = ids(factory)
    pane = web.get(f"/messages/{i['<msg3@example.org>']}/pane").text
    assert "thread-strip" in pane and pane.count("<li class=") == 3
    assert "thread-strip" not in web.get(f"/messages/{i['<msg4@example.org>']}/pane").text


def test_backfill(factory, store, web):
    with factory() as s:
        s.execute(update(Message).values(thread_key=None))
        s.commit()
    assert backfill(factory, store) == 5
    with factory() as s:
        k = {m.message_id or "": m.thread_key for m in s.query(Message)}
    assert k["<msg1@example.org>"] == k["<msg2@example.org>"] == k["<msg3@example.org>"]
    assert k["<msg4@example.org>"] != k["<msg1@example.org>"] and k[""] == ""
