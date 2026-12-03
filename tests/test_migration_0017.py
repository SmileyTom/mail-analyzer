"""Migration 0017: upload name and "deleted on the server" move to each user's state."""

from __future__ import annotations

import os

import pytest
from alembic import command
from sqlalchemy import create_engine, text

from mailanalyzer.db import alembic_config

PG_URL = os.environ.get("MA_TEST_PG_URL")


@pytest.fixture(params=["sqlite"] + (["postgres"] if PG_URL else []))
def engine(request, tmp_path):
    if request.param == "postgres":
        from tests.test_multi_user import _fresh_postgres
        _fresh_postgres(PG_URL)
        e = create_engine(PG_URL)
    else:
        e = create_engine(f"sqlite:///{tmp_path}/m.db")
    yield e
    e.dispose()


def _upgrade(engine, rev):
    with engine.begin() as c:
        command.upgrade(alembic_config(c), rev)


def test_values_go_to_every_user_with_access(engine):
    _upgrade(engine, "0016")
    with engine.begin() as c:
        c.execute(text("INSERT INTO app_user (id, username, role, created_at) VALUES (2, 'anna', 'user', '2026-01-01')"))
        rows = [(1, "upload", "brief.eml", None), (2, "imap", None, "2026-02-01 10:00:00+00"), (3, "imap", None, None)]
        for mid, source, name, deleted in rows:
            c.execute(text("INSERT INTO message (id, sha256, size, source, upload_name, deleted_on_server_at, "
                           "first_seen_at, has_attachments, analysis_version) VALUES "
                           "(:i, :sha, 1, :src, :n, :d, '2026-01-05 08:00:00+00', false, 0)"),
                      {"i": mid, "sha": str(mid) * 64, "src": source, "n": name, "d": deleted})
        for owner, mid in ((1, 1), (2, 1), (1, 2), (1, 3)):
            c.execute(text("INSERT INTO message_access (owner_id, message_id) VALUES (:o, :m)"), {"o": owner, "m": mid})
        c.execute(text("INSERT INTO message_user_state (owner_id, message_id, contact_check) VALUES (1, 1, 'ok')"))
    _upgrade(engine, "0017")
    with engine.connect() as c:
        got = {(o, m): (u is not None, n, d is not None, cc) for o, m, u, n, d, cc in c.execute(text(
            "SELECT owner_id, message_id, uploaded_at, upload_name, deleted_on_server_at, contact_check "
            "FROM message_user_state ORDER BY owner_id, message_id"))}
    assert got == {(1, 1): (True, "brief.eml", False, "ok"),        # existing row kept its values
                   (2, 1): (True, "brief.eml", False, None),
                   (1, 2): (False, None, True, None)}
    with engine.begin() as c:
        command.downgrade(alembic_config(c), "0016")
    with engine.connect() as c:
        assert c.execute(text("SELECT upload_name FROM message WHERE id = 1")).scalar() == "brief.eml"
