"""Two syncs store the same new mail at the same moment (two users with one
mailbox, SR7 C1). On Postgres with row-level security a rollback to a savepoint
after an error used to fail a second time (the role was set again before the
ROLLBACK, inside the aborted transaction); the sync then stored nothing.

Runs only with MA_TEST_PG_URL (a throw-away Postgres database; its schema is dropped).
"""

from __future__ import annotations

import hashlib
import os

import pytest
from sqlalchemy import select

from fake_imap import FakeIMAP, make_raw
from mailanalyzer import tenancy
from mailanalyzer.config import AccountConfig
from mailanalyzer.db import init_db, make_engine, make_session_factory
from mailanalyzer.models import AppUser, Location, Message, MessageAccess, Tag, utcnow
from mailanalyzer.sync import AccountSyncer

PG_URL = os.environ.get("MA_TEST_PG_URL")
pytestmark = [pytest.mark.skipif(not PG_URL, reason="needs MA_TEST_PG_URL"), pytest.mark.real_access]


@pytest.fixture
def pg():
    from tests.test_multi_user import _fresh_postgres
    _fresh_postgres(PG_URL)
    engine = make_engine(PG_URL)
    init_db(engine)
    f = make_session_factory(engine)
    with f() as s:
        s.add(AppUser(id=2, username="anna", role="user", created_at=utcnow()))
        s.commit()
    yield f
    engine.dispose()


@pytest.mark.parametrize("uid", [None, 1])
def test_savepoint_rollback_after_an_error_works(pg, uid):
    """The plain case below the sync: an error inside a savepoint, then on."""
    with tenancy.as_user(uid), pg() as s:
        s.add(Tag(owner_id=1, name="eins"))
        s.flush()
        with pytest.raises(Exception, match="unique|duplicate"):
            with s.begin_nested():
                s.add(Tag(owner_id=1, name="eins"))
                s.flush()
        s.add(Tag(owner_id=1, name="zwei"))                      # the transaction goes on
        s.commit()
        assert sorted(s.scalars(select(Tag.name))) == ["eins", "zwei"]


def test_same_mail_stored_by_two_syncs_at_once(pg, tmp_path, monkeypatch):
    import mailanalyzer.sync as sync_mod
    from mailanalyzer.storage import RawStore
    monkeypatch.setenv("TEST_PW", "secret")
    raw = make_raw(1)
    sha = hashlib.sha256(raw).hexdigest()
    real = sync_mod.summarize

    def other_sync_first(data):
        # between the look-up and the insert, the other user's sync commits the same mail
        if data == raw:
            with pg() as other:
                m = Message(sha256=sha, size=len(raw), source="imap", subject="Test message 1",
                            first_seen_at=utcnow())
                other.add(m)
                other.flush()
                other.add(MessageAccess(owner_id=2, message_id=m.id))
                other.commit()
        return real(data)
    monkeypatch.setattr(sync_mod, "summarize", other_sync_first)
    cfg = AccountConfig(id="geteilt", preset="gmx", username="me@gmx.de", password_env="TEST_PW")
    imap = FakeIMAP()
    imap.add("INBOX", raw)
    stats = AccountSyncer(cfg, pg, RawStore(tmp_path / "raw")).run(imap)
    assert stats.get("known_content") == 1 and not stats.get("parse_errors") and not stats.get("new")
    with pg() as s:
        msgs = list(s.scalars(select(Message).where(Message.sha256 == sha)))
        assert len(msgs) == 1 and msgs[0].subject == "Test message 1"          # not "(Header nicht lesbar)"
        assert s.scalar(select(Location).where(Location.message_id == msgs[0].id)) is not None
        assert set(s.scalars(select(MessageAccess.owner_id).where(MessageAccess.message_id == msgs[0].id))) == {1, 2}
