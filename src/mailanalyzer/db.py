"""Database engine and session handling."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import URL, Engine
from sqlalchemy.orm import Session, sessionmaker


def _postgres_password() -> str | None:
    """POSTGRES_PASSWORD, or the file named by POSTGRES_PASSWORD_FILE (the
    quick-start compose generates the password into a shared volume)."""
    if os.environ.get("POSTGRES_PASSWORD"):
        return os.environ["POSTGRES_PASSWORD"]
    path = os.environ.get("POSTGRES_PASSWORD_FILE")
    if path:
        return Path(path).read_text().strip()
    return None


def database_url() -> str | URL:
    """DATABASE_URL wins; otherwise build a Postgres URL from POSTGRES_*.

    Building it via URL.create escapes special characters in the password
    (@ : / " { ...), which plain string interpolation would break.
    """
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    if os.environ.get("POSTGRES_HOST"):
        return URL.create(
            "postgresql+psycopg",
            username=os.environ.get("POSTGRES_USER", "mailanalyzer"),
            password=_postgres_password(),
            host=os.environ["POSTGRES_HOST"],
            port=int(os.environ.get("POSTGRES_PORT", "5432")),
            database=os.environ.get("POSTGRES_DB", "mailanalyzer"),
        )
    return "sqlite:///./data/mail-analyzer.db"


def _lower(value):
    """lower() for SQLite as Postgres has it: SQLite's own only folds A–Z, so the
    tag "Ärger" was not found again as "ärger" and ``tag:ärger`` missed it."""
    return value.lower() if isinstance(value, str) else value


def make_engine(url: str | URL | None = None, statement_seconds: int = 0) -> Engine:
    """``statement_seconds`` (PostgreSQL): the server ends a statement that runs longer. For the
    web process, where one request must not keep a connection and a processor for minutes."""
    url = url or database_url()
    kwargs: dict = {"future": True, "pool_pre_ping": True, "hide_parameters": True}
    if str(url).startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    elif statement_seconds:
        kwargs["connect_args"] = {"options": f"-c statement_timeout={int(statement_seconds) * 1000}"}
    engine = create_engine(url, **kwargs)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def _unicode_lower(dbapi_connection, record):
            from .search import fold
            dbapi_connection.create_function("lower", 1, _lower, deterministic=True)
            # in Postgres a function of migration 0040
            dbapi_connection.create_function("ma_fold", 1, lambda v: None if v is None else fold(str(v)), deterministic=True)

        # enforce foreign keys like Postgres does (SQLite leaves them off by default) – at every
        # checkout: a migration switches them off for its batch steps (see migrations/env.py)
        @event.listens_for(engine, "checkout")
        def _foreign_keys(dbapi_connection, record, proxy):
            cur = dbapi_connection.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
    if engine.dialect.name == "postgresql" and os.environ.get("MA_DB_RLS", "on").lower() not in ("0", "off", "no"):
        _row_level_security(engine)
    return engine


def plain_engine(url: str | URL | None = None, schema: str | None = None) -> Engine:
    """An engine of its own for work on the whole database (full backup and its restore): every
    connection is new and stays the database owner – no per-user role, no pool that could hand
    out a connection a request left in that role. ``schema`` (PostgreSQL): every connection
    sees this schema and no other – the restore test works in one of its own."""
    from sqlalchemy.pool import NullPool
    url = url or database_url()
    kwargs: dict = {"future": True, "hide_parameters": True, "poolclass": NullPool}
    if str(url).startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    elif schema:
        if not schema.replace("_", "").isalnum():
            raise ValueError("schema name")
        kwargs["connect_args"] = {"options": f"-csearch_path={schema}"}
    return create_engine(url, **kwargs)


RLS_ROLE = "ma_rls"          # created by migration 0015
_STATE = "ma_rls_state"       # (role on, user) last set on this database connection


def _row_level_security(engine: Engine) -> None:
    """Second layer below the ORM filter (see migration 0015): a statement for a
    user runs as ``ma_rls`` with ``app.user_id`` set to that user; system
    context, ``all_users`` statements and migrations (``no_rls``) run as the
    database owner, as before."""
    from . import tenancy
    available: dict[str, bool] = {}

    def role_exists(cursor) -> bool:
        if not available.get("yes"):
            with cursor.connection.cursor() as plain:
                plain.execute("SELECT pg_has_role(current_user, %s, 'MEMBER') "
                              "FROM pg_roles WHERE rolname = %s", (RLS_ROLE, RLS_ROLE))
                row = plain.fetchone()
            available["yes"] = bool(row and row[0])   # checked again until the migration created it
        return available["yes"]

    @event.listens_for(engine, "before_cursor_execute")
    def _set(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith(("ROLLBACK", "RELEASE SAVEPOINT")):
            # transaction control: allowed in an aborted transaction, a set_config before it
            # is not – it would turn every rollback to a savepoint after an error into a
            # second error (SR7 C1). The next statement sets the role again.
            return
        opts = context.execution_options if context is not None else conn.get_execution_options()
        info = conn.connection.info if conn.connection is not None else {}
        uid = None if opts.get("no_rls") or opts.get("all_users") else tenancy.user_id()
        wanted = (False, "") if uid is None else (True, str(int(uid)))
        if info.get(_STATE) == wanted:
            return
        if wanted[0] and not role_exists(cursor):
            wanted = (False, wanted[1])
            if info.get(_STATE) == wanted:
                return
        # on a plain cursor of the same connection: a server-side cursor (yield_per)
        # would only DECLARE this query, so the settings would never be applied
        with cursor.connection.cursor() as plain:
            plain.execute("SELECT set_config('role', %s, false), set_config('app.user_id', %s, false)",
                          (RLS_ROLE if wanted[0] else "none", wanted[1]))
        info[_STATE] = wanted

    def _forget(dbapi_connection, record, reset_state):
        # a rollback also undoes SET inside that transaction: set it again next time
        record.info.pop(_STATE, None)

    @event.listens_for(engine, "rollback")
    def _rolled_back(conn):
        if conn.connection is not None:
            conn.connection.info.pop(_STATE, None)

    @event.listens_for(engine, "rollback_savepoint")
    def _savepoint_rolled_back(conn, name, context):
        _rolled_back(conn)

    event.listen(engine.pool, "reset", _forget)


MIGRATIONS = Path(__file__).parent / "migrations"
BASELINE = "0001"
_MIGRATION_LOCK = 742_311  # arbitrary pg advisory lock id


def alembic_config(connection=None) -> AlembicConfig:
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    if connection is not None:
        cfg.attributes["connection"] = connection
    return cfg


def init_db(engine: Engine) -> None:
    """Bring the schema to the latest version (Alembic).

    Databases created by phase 1 (create_all, no alembic_version table)
    are stamped as the baseline first. An advisory lock keeps web and
    worker from migrating at the same time.
    """
    with engine.begin() as conn:
        conn = conn.execution_options(no_rls=True)   # schema changes as the owner
        if conn.dialect.name == "postgresql":
            # a migration may wait for the other process and build an index: no time limit here
            conn.execute(text("SET LOCAL statement_timeout = 0"))
            conn.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _MIGRATION_LOCK})
        tables = set(inspect(conn).get_table_names())
        cfg = alembic_config(conn)
        if "message" in tables and "alembic_version" not in tables:
            command.stamp(cfg, BASELINE)
        command.upgrade(cfg, "head")
        ensure_rls(conn)


# functions the per-user role may call, as the migrations grant them (0015, 0016, 0021, 0039, 0040)
_RLS_FUNCTIONS = ("ma_uid()", "ma_user_row(integer)", "ma_is_admin()", "ma_fts(text)", "ma_search(text, text[])",
                  "ma_find(tsquery, text[])")
# of these the migrations take the right to call away from everybody else (0016, 0039, 0040)
_RLS_ONLY = ("ma_fts(text)", "ma_search(text, text[])", "ma_find(tsquery, text[])")


def rls_state(conn) -> str:
    """How the second layer between the users stands on PostgreSQL: "ok", "off" (switched off
    with MA_DB_RLS, or no rules in this database yet), "no_role" (the role is missing or the
    database user is no member of it) or "no_rights" (the role lacks rights on tables)."""
    if conn.dialect.name != "postgresql" or os.environ.get("MA_DB_RLS", "on").lower() in ("0", "off", "no"):
        return "off"
    if not conn.exec_driver_sql(
            "SELECT 1 FROM pg_policies WHERE schemaname = current_schema() LIMIT 1").first():
        return "off"
    member = conn.exec_driver_sql(
        "SELECT pg_has_role(current_user, oid, 'MEMBER') FROM pg_roles WHERE rolname = %s", (RLS_ROLE,)).scalar()
    if not member:
        return "no_role"
    # every right on its own: with a list, has_table_privilege is content with any one of them
    lacking = conn.exec_driver_sql(
        "SELECT count(*) FROM (SELECT format('%%I.%%I', schemaname, tablename) AS t FROM pg_tables "
        "WHERE schemaname = current_schema()) x WHERE NOT (has_table_privilege(%s, t, 'SELECT') "
        "AND has_table_privilege(%s, t, 'INSERT') AND has_table_privilege(%s, t, 'UPDATE') "
        "AND has_table_privilege(%s, t, 'DELETE'))", (RLS_ROLE,) * 4).scalar()
    usage = conn.exec_driver_sql("SELECT has_schema_privilege(%s, current_schema(), 'USAGE')", (RLS_ROLE,)).scalar()
    return "ok" if usage and not lacking else "no_rights"


def ensure_rls(conn) -> str:
    """The role that keeps the users apart is not part of a database dump: a database restored
    with pg_restore into a server where the app never ran has the rules but neither the role
    nor its rights, and every statement would silently run as the owner. Make both again, as
    migration 0015 and the later ones do. Returns the state afterwards (rls_state)."""
    state = rls_state(conn)
    if state in ("ok", "off"):
        return state
    import logging
    log = logging.getLogger("mailanalyzer.db")
    log.warning("row-level security: role %s or its rights are missing (%s) – setting them up again", RLS_ROLE, state)
    with conn.begin_nested():
        conn.execute(text(f"""
            DO $$
            BEGIN
              IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{RLS_ROLE}') THEN
                CREATE ROLE {RLS_ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS;
              END IF;
              IF NOT pg_has_role(current_user, '{RLS_ROLE}', 'MEMBER') THEN
                EXECUTE format('GRANT {RLS_ROLE} TO %I', current_user);
              END IF;
            EXCEPTION WHEN insufficient_privilege THEN
              RAISE NOTICE 'mail-analyzer: no permission to create role {RLS_ROLE}';
            END $$;
        """))
    if not conn.exec_driver_sql("SELECT 1 FROM pg_roles WHERE rolname = %s", (RLS_ROLE,)).first():
        log.error("row-level security stays off: the database user may not create the role %s", RLS_ROLE)
        return "no_role"
    conn.execute(text(f"""
        DO $$
        DECLARE fn text;
        BEGIN
          EXECUTE format('GRANT USAGE ON SCHEMA %I TO {RLS_ROLE}', current_schema());
          EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA %I TO {RLS_ROLE}',
                         current_schema());
          EXECUTE format('GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA %I TO {RLS_ROLE}',
                         current_schema());
          EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT SELECT, INSERT, UPDATE, DELETE '
                         'ON TABLES TO {RLS_ROLE}', current_schema());
          EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT USAGE, SELECT, UPDATE '
                         'ON SEQUENCES TO {RLS_ROLE}', current_schema());
          FOREACH fn IN ARRAY ARRAY[{", ".join("'" + f + "'" for f in _RLS_FUNCTIONS)}] LOOP
            IF to_regprocedure(format('%I.%s', current_schema(), fn)) IS NOT NULL THEN
              EXECUTE format('GRANT EXECUTE ON FUNCTION %I.%s TO {RLS_ROLE}', current_schema(), fn);
            END IF;
          END LOOP;
          FOREACH fn IN ARRAY ARRAY[{", ".join("'" + f + "'" for f in _RLS_ONLY)}] LOOP
            IF to_regprocedure(format('%I.%s', current_schema(), fn)) IS NOT NULL THEN
              EXECUTE format('REVOKE ALL ON FUNCTION %I.%s FROM PUBLIC', current_schema(), fn);
            END IF;
          END LOOP;
        END $$;
    """))
    return rls_state(conn)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
