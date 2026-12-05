"""Migration 0030: the outbox no longer keeps protected subjects of encrypted mail (SR7 C3)."""

from __future__ import annotations

from alembic import command
from sqlalchemy import text

from mailanalyzer.db import alembic_config
from test_migration_0017 import _upgrade, engine  # noqa: F401


def test_protected_subjects_leave_the_outbox(engine):  # noqa: F811
    _upgrade(engine, "0029")
    with engine.begin() as c:
        for mid, subject in ((1, "..."), (2, "[...]"), (3, "Hallo")):
            c.execute(text("INSERT INTO message (id, sha256, size, source, subject, first_seen_at, has_attachments, "
                           "analysis_version, own_sent) VALUES (:i, :sha, 1, 'sent', :s, '2026-12-01 08:00:00+00', "
                           "false, 0, true)"), {"i": mid, "sha": str(mid) * 64, "s": subject})
            c.execute(text("INSERT INTO outgoing (id, account_id, kind, message_id, envelope_from, rcpt_to, subject, "
                           "state, append_state, send_after, attempts, created_at, updated_at) VALUES (:i, 'box', 'mail', :i, "
                           "'a@example.org', '[]', :s, 'sent', 'done', '2026-12-01 08:00:00+00', 1, "
                           "'2026-12-01 08:00:00+00', '2026-12-01 08:00:00+00')"),
                      {"i": mid, "s": f"Geheim {mid}"})
    _upgrade(engine, "0030")
    with engine.connect() as c:
        got = dict(c.execute(text("SELECT id, subject FROM outgoing ORDER BY id")).all())
    assert got == {1: "...", 2: "[...]", 3: "Geheim 3"}
    with engine.begin() as c:
        command.downgrade(alembic_config(c), "0029")
