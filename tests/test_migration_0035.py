"""Migration 0035: of the analysis results only the newest of each module and mail stays."""

from __future__ import annotations

from alembic import command
from sqlalchemy import text

from mailanalyzer.db import alembic_config
from test_migration_0017 import _upgrade, engine  # noqa: F401


def test_only_the_newest_result_per_module_stays(engine):  # noqa: F811
    _upgrade(engine, "0034")
    rows = [(1, "dkim", "alt"), (1, "spf", "einzig"), (1, "dkim", "neu"), (2, "dkim", "andere Mail"),
            (1, "dns", "alt"), (1, "dns", "mitte"), (1, "dns", "neu")]
    with engine.begin() as c:
        for mid in (1, 2):
            c.execute(text("INSERT INTO message (id, sha256, size, source, first_seen_at, has_attachments, "
                           "analysis_version, own_sent) VALUES (:i, :sha, 1, 'imap', '2026-12-01 08:00:00+00', "
                           "false, 9, false)"), {"i": mid, "sha": str(mid) * 64})
        for mid, module, summary in rows:
            c.execute(text("INSERT INTO analysis_result (message_id, module, module_version, status, summary, "
                           "created_at) VALUES (:m, :mod, 1, 'info', :s, '2026-12-01 08:00:00+00')"),
                      {"m": mid, "mod": module, "s": summary})
    _upgrade(engine, "0035")
    with engine.connect() as c:
        got = sorted(c.execute(text("SELECT message_id, module, summary FROM analysis_result")).all())
    assert [tuple(r) for r in got] == [(1, "dkim", "neu"), (1, "dns", "neu"), (1, "spf", "einzig"),
                                       (2, "dkim", "andere Mail")]
    with engine.begin() as c:
        command.downgrade(alembic_config(c), "0034")
