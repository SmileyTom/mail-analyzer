"""Alembic environment. Migrations run programmatically via db.init_db()."""

import logging
from collections import Counter

from alembic import context

from mailanalyzer.models import Base

config = context.config
target_metadata = Base.metadata
log = logging.getLogger("mailanalyzer.migrations")


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is None:  # CLI usage: alembic -x url=...
        from mailanalyzer.db import make_engine
        url = context.get_x_argument(as_dictionary=True).get("url")
        with make_engine(url).connect() as conn:
            _run(conn)
            conn.commit()
        return
    _run(connection)


def _violations(connection) -> Counter:
    """Rows whose parent is missing, counted per (table, parent table)."""
    return Counter((t, parent) for t, _, parent, _ in connection.exec_driver_sql("PRAGMA foreign_key_check"))


# orphans the app may leave behind and that nothing needs: removed before migrating
_KNOWN_ORPHANS = {("draft_attachment", "draft"): "DELETE FROM draft_attachment WHERE draft_id NOT IN (SELECT id FROM draft)"}


def _run(connection) -> None:
    sqlite = connection.dialect.name == "sqlite"
    before: Counter = Counter()
    if sqlite:
        # batch mode copies and drops tables: with foreign keys on, dropping "draft" fails while
        # attachments point at it (SR4 E4-07); checked again afterwards
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        before = _violations(connection)
        for key in before:
            if key in _KNOWN_ORPHANS:
                connection.exec_driver_sql(_KNOWN_ORPHANS[key])
                log.warning("removed %d %s rows without %s", before[key], *key)
        before = _violations(connection)
        for (table, parent), n in before.items():
            # older damage is reported, but does not stop the start (SR5 E5-13)
            log.warning("%d %s rows point to missing %s rows – remove them with: "
                        "sqlite3 <db> \"PRAGMA foreign_key_check(%s)\"", n, table, parent, table)
    try:
        _migrate(connection)
    finally:
        if sqlite:
            after = _violations(connection)
            # takes effect after the transaction; the engine also switches it on at every checkout
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            new = after - before
            if new:
                raise RuntimeError(f"foreign key check failed after the migration: {dict(new)} "
                                   "(rows of the table that point to missing rows of the second one)")


def _migrate(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=connection.dialect.name == "sqlite",
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


run_migrations_online()
