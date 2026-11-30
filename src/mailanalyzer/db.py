"""Database engine and session handling."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, inspect, text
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


def make_engine(url: str | URL | None = None) -> Engine:
    url = url or database_url()
    kwargs: dict = {"future": True, "pool_pre_ping": True, "hide_parameters": True}
    if str(url).startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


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
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _MIGRATION_LOCK})
        tables = set(inspect(conn).get_table_names())
        cfg = alembic_config(conn)
        if "message" in tables and "alembic_version" not in tables:
            command.stamp(cfg, BASELINE)
        command.upgrade(cfg, "head")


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
