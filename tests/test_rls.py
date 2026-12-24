"""Postgres row-level security (migration 0015) – the layer below the ORM filter.

Runs only with MA_TEST_PG_URL (a throw-away Postgres database; its schema is
dropped), e.g. postgresql+psycopg://mailanalyzer:test@127.0.0.1:55433/mailanalyzer
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import select, text

from mailanalyzer import tenancy
from mailanalyzer.db import init_db, make_engine, make_session_factory
from mailanalyzer.models import AppUser, Message, MessageAccess, Tag, grant, utcnow

PG_URL = os.environ.get("MA_TEST_PG_URL")
pytestmark = [pytest.mark.skipif(not PG_URL, reason="needs MA_TEST_PG_URL"), pytest.mark.real_access]


@pytest.fixture
def factory():
    from tests.test_multi_user import _fresh_postgres
    _fresh_postgres(PG_URL)
    engine = make_engine(PG_URL)
    init_db(engine)
    f = make_session_factory(engine)
    with f() as s:
        s.add(AppUser(id=2, username="anna", role="user", created_at=utcnow()))
        s.add_all([Tag(owner_id=1, name="a"), Tag(owner_id=2, name="b")])
        m = Message(sha256="0" * 64, size=1, source="imap", subject="nur-anna", first_seen_at=utcnow())
        s.add(m)
        s.flush()
        grant(s, 2, m.id)
        s.commit()
    yield f
    engine.dispose()


def test_raw_sql_is_limited_too(factory):
    with tenancy.as_user(1), factory() as s:
        assert s.execute(text("SELECT name FROM tag")).scalars().all() == ["a"]
        assert s.execute(text("SELECT count(*) FROM message")).scalar() == 0
        assert s.execute(text("SELECT current_user")).scalar() == "ma_rls"
    with tenancy.as_user(2), factory() as s:
        assert s.execute(text("SELECT subject FROM message")).scalars().all() == ["nur-anna"]


def test_writes_to_other_users_rows_are_refused(factory):
    with tenancy.as_user(1), factory() as s:
        assert s.execute(text("UPDATE tag SET color = '#000000' WHERE name = 'b'")).rowcount == 0
        assert s.execute(text("DELETE FROM message_access")).rowcount == 0
        with pytest.raises(Exception, match="row-level security"):
            s.execute(text("INSERT INTO tag (owner_id, name, color, created_at) VALUES (2, 'x', '#fff', now())"))
        s.rollback()
        # a user can never give themself access to a message (SR4 A4-03)
        mid = s.execute(text("SELECT id FROM message")).scalar()
        assert mid is None                                                  # anna's mail: invisible
        with pytest.raises(Exception, match="row-level security"):
            s.execute(text("INSERT INTO message_access (owner_id, message_id) "
                           "SELECT 1, max(message_id) FROM message_access"))
        s.rollback()
        with pytest.raises(Exception, match="row-level security"):
            s.execute(text("INSERT INTO message_access (owner_id, message_id) VALUES (1, 1)"))
        s.rollback()
        # after the rollback the connection is limited again
        assert s.execute(text("SELECT name FROM tag")).scalars().all() == ["a"]


def test_system_context_and_all_users_see_everything(factory):
    with factory() as s:
        assert len(s.execute(text("SELECT name FROM tag")).all()) == 2
    with tenancy.as_user(1), factory() as s:
        names = s.scalars(select(Tag.name).execution_options(all_users=True)).all()
        assert sorted(names) == ["a", "b"]
        assert s.scalars(select(Tag.name)).all() == ["a"]                   # next statement: limited again


def test_the_restricted_role_without_a_user_sees_nothing(factory):
    with factory() as s:
        s.execute(text("SET ROLE ma_rls"))
        assert s.execute(text("SELECT count(*) FROM tag")).scalar() == 0
        assert s.execute(text("SELECT count(*) FROM message")).scalar() == 0
        s.rollback()


def test_migrations_run_as_the_owner(factory):
    engine = factory.kw["bind"]
    with engine.connect() as c:
        c = c.execution_options(no_rls=True)
        assert c.execute(text("SELECT current_user")).scalar() != "ma_rls"
    with tenancy.as_user(1), factory() as s:
        assert s.execute(text("SELECT current_user")).scalar() == "ma_rls"
        assert s.get(MessageAccess, (2, 1)) is None


def test_full_text_search_uses_the_index_and_stays_per_user(factory):
    from mailanalyzer import search
    with factory() as s:
        s.execute(text("UPDATE message SET body_text = 'Ihre Rechnung'"))
        m = Message(sha256="1" * 64, size=1, source="imap", subject="admin", body_text="Rechnung vom Admin",
                    first_seen_at=utcnow())
        s.add(m)
        s.flush()
        grant(s, 1, m.id)
        s.commit()
    for uid, subject in ((1, "admin"), (2, "nur-anna")):
        with tenancy.as_user(uid), factory() as s:
            assert search.backend(s) == "postgresql"
            stmt, _ = search.apply(select(Message.subject), "rechnung", "postgresql")
            assert s.scalars(stmt).all() == [subject]
    with factory() as s:       # the function itself is not open to everybody
        assert s.execute(text("SELECT has_function_privilege('ma_rls', 'ma_fts(text)', 'EXECUTE')")).scalar()
        assert not s.execute(text("SELECT has_function_privilege('public', 'ma_fts(text)', 'EXECUTE')")).scalar()


def test_streamed_queries_switch_the_user_too(factory):
    """yield_per uses a server-side cursor: the user switch must still happen."""
    for uid, expected in ((2, ["nur-anna"]), (1, []), (2, ["nur-anna"])):
        with tenancy.as_user(uid), factory() as s:
            rows = s.scalars(select(Message.subject).execution_options(yield_per=10)).all()
            assert rows == expected, uid
            assert s.execute(text("SELECT current_setting('app.user_id')")).scalar() == str(uid)


def test_send_limit_check_holds_a_lock_until_the_transaction_ends(factory):
    """BUG-06: limit check and enqueue must not interleave between parallel sends."""
    from mailanalyzer.outbox import SEND_LOCK, Outbox
    from mailanalyzer.config import AppConfig
    box = Outbox(AppConfig(), factory, store=None, pool=None)
    held = "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND objid = :k AND granted"
    with tenancy.as_user(1), factory() as s:
        box.check_limits(s, "x", ["a@example.org"], [])
        with factory.kw["bind"].connect() as other:
            assert other.execute(text(held), {"k": SEND_LOCK}).scalar() == 1
        s.commit()
        with factory.kw["bind"].connect() as other:
            assert other.execute(text(held), {"k": SEND_LOCK}).scalar() == 0


def test_search_function_only_returns_the_callers_mail(factory):
    """SEC-11: ma_fts returned every matching id to anybody running SQL as ma_rls."""
    with factory() as s:
        s.execute(text("UPDATE message SET body_text = 'Geheimwort'"))
        s.commit()
        assert s.execute(text("SELECT count(*) FROM ma_fts('geheimwort')")).scalar() == 1   # system: all
    with tenancy.as_user(1), factory() as s:
        assert s.execute(text("SELECT count(*) FROM ma_fts('geheimwort')")).scalar() == 0
    with tenancy.as_user(2), factory() as s:
        assert s.execute(text("SELECT count(*) FROM ma_fts('geheimwort')")).scalar() == 1


def test_shared_content_is_changed_by_the_system_only(factory):
    """Message rows and analysis results are stored once for everybody (SR5 A5-05)."""
    with factory() as s:
        mid = s.execute(text("SELECT id FROM message")).scalar()
        s.execute(text("INSERT INTO analysis_result (message_id, module, module_version, status, created_at) "
                       "VALUES (:m, 'dkim', 1, 'fail', now())"), {"m": mid})
        s.commit()
    with tenancy.as_user(2), factory() as s:                 # anna has the mail
        assert s.execute(text("UPDATE message SET auth_dmarc = 'pass'")).rowcount == 0
        assert s.execute(text("UPDATE analysis_result SET status = 'pass'")).rowcount == 0
        assert s.execute(text("DELETE FROM analysis_result")).rowcount == 0
        s.execute(text("INSERT INTO analysis_result (message_id, module, module_version, status, created_at) "
                       "VALUES (:m, 'note', 1, 'info', now())"), {"m": mid})
        s.rollback()
    with tenancy.as_user(1), factory() as s:                 # admin has no access to it
        with pytest.raises(Exception, match="row-level security"):
            s.execute(text("INSERT INTO analysis_result (message_id, module, module_version, status, created_at) "
                           "VALUES (:m, 'dkim', 1, 'pass', now())"), {"m": mid})
        s.rollback()
    with factory() as s:
        assert s.execute(text("SELECT status FROM analysis_result")).scalars().all() == ["fail"]


def test_domain_checks_and_keys_are_read_only_for_users(factory):
    """Migration 0026: transport checks and WKD keys are written by the system only."""
    with factory() as s:
        s.execute(text("INSERT INTO domain_transport (domain, mta_sts, checks, checked_at) "
                       "VALUES ('example.org', 'enforce', 'mta_sts', now())"))
        s.execute(text("INSERT INTO peer_key (address, source, status, first_seen_at, fetched_at) "
                       "VALUES ('a@example.org', 'wkd', 'none', now(), now())"))
        s.commit()
    with tenancy.as_user(2), factory() as s:
        assert s.execute(text("SELECT mta_sts FROM domain_transport")).scalars().all() == ["enforce"]
        assert s.execute(text("SELECT count(*) FROM peer_key")).scalar() == 1
        assert s.execute(text("UPDATE domain_transport SET mta_sts = 'none'")).rowcount == 0
        assert s.execute(text("DELETE FROM peer_key")).rowcount == 0
        with pytest.raises(Exception, match="row-level security"):
            s.execute(text("INSERT INTO peer_key (address, source, status, first_seen_at, fetched_at) "
                           "VALUES ('b@example.org', 'wkd', 'ok', now(), now())"))
        s.rollback()
