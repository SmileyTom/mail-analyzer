"""Alembic environment. Migrations run programmatically via db.init_db()."""

from alembic import context

from mailanalyzer.models import Base

config = context.config
target_metadata = Base.metadata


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


def _run(connection) -> None:
    sqlite = connection.dialect.name == "sqlite"
    if sqlite:
        # batch mode copies and drops tables: with foreign keys on, dropping "draft" fails while
        # attachments point at it (SR4 E4-07); checked again afterwards
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
    try:
        _migrate(connection)
    finally:
        if sqlite:
            broken = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
            # takes effect after the transaction; the engine also switches it on at every checkout
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            if broken:
                raise RuntimeError(f"foreign key check failed after the migration: {broken[:5]}")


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
