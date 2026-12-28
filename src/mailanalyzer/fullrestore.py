"""Read a full backup (fullbackup.py) into an empty installation.

Order, and why:

1. Everything is checked before anything is written: password, header, database kind, a schema
   revision this version knows, the app key against one set in the environment, every data file
   against its checksum, and that the installation is empty.
2. PostgreSQL, in one transaction: the schema is emptied and built by the migrations up to the
   archive's revision (this also makes the role and rules that keep users apart), the rows are
   read in, the counters set, the migrations go on to the current revision, and what must not
   come back to life is settled (below). An error at any point leaves the database as it was.
   SQLite: the database file is replaced by the copy from the archive; the file before is kept
   until the migrations and the settling are through, and put back on an error.
3. Only then the app key is written.

What must not come back to life (the archive is a picture of one moment):

* a mail that was waiting to be sent is not sent – its draft is open for editing again;
* a mail that was just being sent counts as "uncertain", as after a crash;
* a copy for "Sent" and a change on the mail server that were still to do are not done;
* every session ends: everybody signs in again;
* a passkey registration that was open and requests to the backup service are dropped.

Kept on purpose: the used one-time values of the sign-in through Home Assistant. They are what
keeps a token from counting twice.
"""

from __future__ import annotations

import base64
import binascii
import logging
import os
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import delete, select, text, update
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from . import fullbackup as fb
from . import secretbox, tenancy
from .db import _MIGRATION_LOCK, alembic_config, make_engine

log = logging.getLogger("mailanalyzer.fullrestore")

NOT_SENT = "Nach dem Zurückspielen eines Backups nicht gesendet"
NOT_DONE = "Nach dem Zurückspielen eines Backups nicht ausgeführt"
# tables that say the installation is in use
IN_USE = ("message", "account_config", "contact", "draft")
LOCK_TIMEOUT = "30s"
KEY_CONFLICT = ("In der Umgebung ist ein anderer Schlüssel gesetzt (MA_SECRET_KEY) als im Vollbackup. "
                "Entferne ihn oder setze den der alten Installation, dann spiele das Backup zurück")
NOT_EMPTY = ("Diese Installation ist nicht leer. Ein Vollbackup lässt sich nur in eine neue, "
             "leere Installation zurückspielen")


class RestoreError(fb.FullBackupError):
    pass


def preview(engine: Engine, archive: Path, password: str) -> dict:
    """What an uploaded archive is, before anything is read in: its header, after the checks
    that need no long reading (password, format, database kind, revision, key). Raises with
    the reason if this installation cannot take it."""
    header = fb.read_header(archive, password)
    fits(engine, header)
    if key_conflict(key_of(archive, password, header)):
        raise RestoreError(KEY_CONFLICT)
    return header


def extras(archive: Path, password: str, header: dict, limit: int = 256 * 1024) -> dict:
    """What lay beside the database: the settings of the old environment and its config file."""
    out: dict = {"environment": {}, "config": None}
    names = header.get("extras") or []
    try:
        if fb.ENV_FILE in names:
            import json
            data = json.loads(fb.read_small(archive, f"{fb.EXTRAS}/{fb.ENV_FILE}", password, fb.EXTRA_MAX).decode("utf-8"))
            if isinstance(data, dict):
                out["environment"] = {str(k): str(v) for k, v in data.items() if k in fb.ENV_KEYS}
        if fb.CONFIG_FILE in names:
            raw = fb.read_small(archive, f"{fb.EXTRAS}/{fb.CONFIG_FILE}", password, fb.EXTRA_MAX)
            out["config"] = raw[:limit].decode("utf-8", errors="replace")
    except (fb.FullBackupError, ValueError):
        pass                    # extras are a convenience: never a reason to fail
    return out


# ------------------------------------------------------------------- checks
def known_revision(revision: str | None) -> bool:
    if not revision:
        return False
    try:
        return ScriptDirectory.from_config(alembic_config()).get_revision(revision) is not None
    except CommandError:
        return False


def fits(engine: Engine, header: dict) -> None:
    """Can this installation read the archive in? Raises with the reason."""
    if header.get("dialect") != engine.dialect.name:
        names = {"postgresql": "PostgreSQL", "sqlite": "SQLite"}
        raise RestoreError(
            f"Das Vollbackup stammt aus einer Installation mit {names.get(header.get('dialect'), header.get('dialect'))}, "
            f"diese läuft mit {names.get(engine.dialect.name, engine.dialect.name)}. Es lässt sich nur in dieselbe "
            "Datenbankart zurückspielen")
    if not known_revision(header.get("revision")):
        raise RestoreError(
            f"Das Vollbackup stammt aus Version {header.get('app_version') or 'unbekannt'} der App, diese Installation "
            "ist älter. Installiere mindestens diese Version und spiele das Backup dann zurück")


def in_use(engine: Engine) -> bool:
    """Does the installation hold mails, mailboxes, contacts or drafts?"""
    with engine.connect() as conn:
        for table in IN_USE:
            try:
                if conn.exec_driver_sql(f"SELECT 1 FROM {fb.ident(table)} LIMIT 1").first() is not None:
                    return True
            except Exception:       # a database that was never set up has no such table
                conn.rollback()
        return False


def key_of(archive: Path, password: str, header: dict) -> str | None:
    """The app key of the archive (base64), checked. None: the archive has none."""
    if not header.get("key"):
        return None
    value = fb.read_small(archive, fb.KEY_FILE, password, 4096).decode("ascii", errors="replace").strip()
    try:
        if len(base64.b64decode(value, validate=True)) != 32:
            raise ValueError
    except (binascii.Error, ValueError) as exc:
        raise RestoreError("Der Schlüssel im Vollbackup ist unlesbar") from exc
    return value


def key_conflict(key: str | None) -> bool:
    """A key set in the environment wins over the file: with another one than the archive's
    nothing stored in the database could be decrypted after the restore."""
    env = os.environ.get("MA_SECRET_KEY")
    if not env or key is None:
        return False
    try:
        return secretbox._parse_key(env) != base64.b64decode(key)
    except secretbox.SecretError:
        return True


def write_key(data_dir: str | os.PathLike, key: str) -> None:
    """Put the archive's key in place of the installation's (written next to it, then renamed)."""
    folder = Path(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".key-")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(key + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, folder / secretbox.KEY_FILE)
    finally:
        Path(tmp).unlink(missing_ok=True)
    secretbox.clear_cache()


# ------------------------------------------------------------ after reading in
def settle(s: Session, now: datetime) -> dict:
    """Settle what was under way when the archive was written (see the module text). Runs on the
    current schema, in the transaction of the restore. Returns what it did, in numbers."""
    from .appconfig import bump
    from .models import Action, AuthSession, Draft, Outgoing, Setting, UserSetting
    done = {}
    with tenancy.system():
        waiting = list(s.scalars(select(Outgoing.draft_id).where(Outgoing.state == "queued",
                                                                  Outgoing.draft_id.is_not(None))))
        if waiting:
            s.execute(update(Draft).where(Draft.id.in_(waiting), Draft.state == "queued").values(state="editing"))
        done["sends_cancelled"] = s.execute(update(Outgoing).where(Outgoing.state == "queued").values(
            state="cancelled", last_error=NOT_SENT, updated_at=now)).rowcount
        done["sends_uncertain"] = s.execute(update(Outgoing).where(Outgoing.state == "sending").values(
            state="uncertain", last_error=NOT_SENT, updated_at=now)).rowcount
        done["copies_skipped"] = s.execute(update(Outgoing).where(Outgoing.append_state == "pending").values(
            append_state="skipped", append_error=NOT_DONE, updated_at=now)).rowcount
        done["actions_stopped"] = s.execute(update(Action).where(Action.status == "pending").values(
            status="failed", error=NOT_DONE, finished_at=now)).rowcount
        done["sessions_ended"] = s.execute(delete(AuthSession)).rowcount
        s.execute(delete(UserSetting).where(UserSetting.key == "auth_reg_challenge"))
        # also the worker's sign of life: an old one would read as "the worker is silent"
        # … and what the old installation knew about its backups: which archives it had checked
        # and tested says nothing about the folder this one writes to (SR8b J8-02)
        s.execute(delete(Setting).where(Setting.key.in_(("backup:request", "backup:status", "backup:verify",
                                                         "backup:verified", "backup:full", "backup:refill",
                                                         "secwatch:heartbeat", "backup:full_pending"))))
        s.execute(delete(Setting).where(Setting.key.like("backup:purge:%")))
        # the wizard is through; nothing of a setup that was open in the old installation stays
        row = s.get(Setting, "setup") or Setting(key="setup")
        row.value, row.updated_at = {"done": True, "restored_at": now.isoformat(timespec="seconds")}, now
        s.add(row)
        bump(s)
        s.flush()
    return done


# ---------------------------------------------------------------- PostgreSQL
def _order(conn: Connection, schema: str, tables: list[str]) -> list[str]:
    """Parents before children, by the foreign keys of the schema as it is now."""
    needs: dict[str, set[str]] = {t: set() for t in tables}
    for child, parent in conn.execute(text(
            "SELECT c.relname, p.relname FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid "
            "JOIN pg_class p ON p.oid = k.confrelid JOIN pg_namespace n ON n.oid = k.connamespace "
            "WHERE k.contype = 'f' AND n.nspname = :s"), {"s": schema}):
        if child in needs and parent in needs and child != parent:
            needs[child].add(parent)
    out: list[str] = []
    while needs:
        free = sorted(t for t, parents in needs.items() if not parents - set(out))
        if not free:
            raise RestoreError("Die Tabellen des Backups verweisen im Kreis aufeinander")
        out.extend(free)
        for t in free:
            del needs[t]
    return out


def _restore_postgres(engine: Engine, archive: Path, password: str, header: dict, now: datetime,
                      progress=None, only_schema: str | None = None) -> dict:
    tell = progress or (lambda *a: None)
    cfg = alembic_config()
    with engine.connect() as conn:
        conn.exec_driver_sql(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'")
        if only_schema is None:         # the restore test must not hold up a start of the app
            conn.exec_driver_sql(f"SELECT pg_advisory_xact_lock({_MIGRATION_LOCK})")
        schema = conn.exec_driver_sql("SELECT current_schema()").scalar()
        if only_schema is not None and schema != only_schema:
            # the schema that is emptied below is the one the connection works in: never another
            # one than the caller named
            raise RestoreError("Der getrennte Bereich für den Wiederherstellungstest ist nicht eingerichtet")
        # the schema goes and comes back as it was: its owner and what everybody may do in it
        owner, usage, create = conn.execute(text(
            "SELECT pg_get_userbyid(nspowner), has_schema_privilege('public', oid, 'USAGE'), "
            "has_schema_privilege('public', oid, 'CREATE') FROM pg_namespace WHERE nspname = :s"), {"s": schema}).one()
        conn.exec_driver_sql(f"DROP SCHEMA {fb.ident(schema)} CASCADE")
        conn.exec_driver_sql(f"CREATE SCHEMA {fb.ident(schema)}")
        for right, had in (("USAGE", usage), ("CREATE", create)):
            if had:
                conn.exec_driver_sql(f"GRANT {right} ON SCHEMA {fb.ident(schema)} TO PUBLIC")
        if owner != conn.exec_driver_sql("SELECT current_user").scalar():
            conn.exec_driver_sql(f"ALTER SCHEMA {fb.ident(schema)} OWNER TO {fb.ident(owner)}")
        cfg.attributes["connection"] = conn
        tell("schema", 0, 0)
        command.upgrade(cfg, header["revision"])
        in_db: dict[str, set[str]] = {}
        for table, column in conn.execute(text(
                "SELECT table_name, column_name FROM information_schema.columns c JOIN pg_tables t "
                "ON t.schemaname = c.table_schema AND t.tablename = c.table_name WHERE c.table_schema = :s"),
                {"s": schema}):
            in_db.setdefault(table, set()).add(column)
        in_db.pop(fb.VERSION_TABLE, None)
        by_name = {t["name"]: t for t in header["tables"]}
        if set(by_name) != set(in_db):
            odd = sorted(set(by_name) ^ set(in_db))
            raise RestoreError(f"Die Tabellen des Backups passen nicht zu seiner Schema-Revision: {', '.join(odd)[:300]}")
        for name, t in by_name.items():
            if not set(t["columns"]) <= in_db[name]:
                raise RestoreError(f"Die Spalten der Tabelle {name} passen nicht zur Schema-Revision des Backups")
        # rows the migrations themselves put in would collide with the archive's
        conn.exec_driver_sql("TRUNCATE " + ", ".join(f"{fb.ident(schema)}.{fb.ident(t)}" for t in sorted(in_db)))
        raw = conn.connection.driver_connection
        rows = 0
        total = sum(t["bytes"] for t in by_name.values()) or 1
        read = 0
        for name in _order(conn, schema, list(by_name)):
            t = by_name[name]
            tell("tables", read, total)
            if not t["rows"]:
                continue
            cols = ", ".join(fb.ident(c) for c in t["columns"])
            with raw.cursor() as cur:
                with cur.copy(f"COPY {fb.ident(schema)}.{fb.ident(name)} ({cols}) FROM STDIN") as copy:
                    for block in fb.stream(archive, f"{fb.TABLES}/{name}.copy", password):
                        copy.write(block)
                        read += len(block)
                        tell("tables", read, total)
                if cur.rowcount != t["rows"]:
                    raise RestoreError(f"Tabelle {name}: {cur.rowcount} statt {t['rows']} Zeilen gelesen")
            rows += t["rows"]
        existing = {r[0] for r in conn.execute(text(
            "SELECT sequencename FROM pg_sequences WHERE schemaname = :s"), {"s": schema})}
        for name, last in (header.get("sequences") or {}).items():
            if last is not None and name in existing:
                conn.exec_driver_sql(f"SELECT setval('{fb.ident(schema)}.{fb.ident(name)}'::regclass, %s::bigint, true)",
                                     (int(last),))
        tell("migrate", 0, 0)
        command.upgrade(cfg, "head")
        with Session(bind=conn) as s:
            settled = settle(s, now)
            s.commit()          # ends the session's part only: the connection's transaction is ours
        tell("finish", 0, 0)
        conn.commit()
    if only_schema is None:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.exec_driver_sql("ANALYZE")          # the planner knows nothing about the new rows yet
    return {"tables": len(by_name), "rows": rows, **settled}


# -------------------------------------------------------------------- SQLite
def _copy_sqlite(source: Path, dest) -> None:
    src = sqlite3.connect(source)
    try:
        src.backup(dest)
    finally:
        src.close()


def _restore_sqlite(engine: Engine, archive: Path, password: str, header: dict, now: datetime,
                    tmp_dir: str | os.PathLike | None) -> dict:
    with tempfile.TemporaryDirectory(prefix="ma-restore-", dir=tmp_dir) as tmp:
        incoming, before = Path(tmp) / "incoming.sqlite", Path(tmp) / "before.sqlite"
        with open(incoming, "wb") as fh:
            for block in fb.stream(archive, fb.SQLITE_FILE, password):
                fh.write(block)
        try:
            counted = _count_sqlite(incoming)
        except sqlite3.Error:       # not a database: the copy below says so
            counted = {"tables": None, "rows": None}
        with engine.connect() as conn:
            dest = conn.connection.driver_connection
            keep = sqlite3.connect(before)
            try:
                dest.backup(keep)
            finally:
                keep.close()
            _copy_sqlite(incoming, dest)
        try:
            # a full engine: the migrations use functions it registers
            full = make_engine(engine.url)
            try:
                with full.begin() as conn:
                    cfg = alembic_config(conn.execution_options(no_rls=True))
                    command.upgrade(cfg, "head")
                with Session(full) as s:
                    settled = settle(s, now)
                    s.commit()
            finally:
                full.dispose()
        except Exception:
            with engine.connect() as conn:
                _copy_sqlite(before, conn.connection.driver_connection)
            raise
    return {**counted, **settled}


def _count_sqlite(path: Path) -> dict:
    """Tables and rows of a SQLite file, for the sentence that says what was read in (SR8b J8-07)."""
    db = sqlite3.connect(path)
    try:
        names = [n for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' "
                                          "AND name NOT LIKE 'sqlite_%'")]
        rows = sum(db.execute(f'SELECT count(*) FROM "{n.replace(chr(34), chr(34) * 2)}"').fetchone()[0] for n in names)
    finally:
        db.close()
    return {"tables": len(names), "rows": rows}


# ---------------------------------------------------------------------- whole
def restore(engine: Engine, archive: Path, password: str, data_dir: str | os.PathLike | None, now: datetime,
            tmp_dir: str | os.PathLike | None = None, allow_in_use: bool = False, progress=None,
            only_schema: str | None = None) -> dict:
    """Read the archive into the installation. ``engine``: db.plain_engine(). Raises
    FullBackupError with a reason for the user; then nothing was changed. ``progress`` is
    called with (step, done, of): "check", "schema", "tables" with bytes, "migrate", "finish"."""
    if progress:
        progress("check", 0, 0)
    header = fb.read_header(archive, password)
    fits(engine, header)
    key = key_of(archive, password, header)
    if key_conflict(key):
        raise RestoreError(KEY_CONFLICT)
    fb.check(archive, password)
    if not allow_in_use and in_use(engine):
        raise RestoreError(NOT_EMPTY)
    if engine.dialect.name == "postgresql":
        result = _restore_postgres(engine, archive, password, header, now, progress, only_schema)
    else:
        result = _restore_sqlite(engine, archive, password, header, now, tmp_dir)
    if key is not None and data_dir is not None and not os.environ.get("MA_SECRET_KEY"):
        write_key(data_dir, key)
    log.warning("full backup of %s (version %s, revision %s) read in: %s", header.get("created_at"),
                header.get("app_version"), header.get("revision"), result)
    return {"created_at": header.get("created_at"), "app_version": header.get("app_version"),
            "revision": header.get("revision"), "counts": header.get("counts") or {}, "key": key is not None, **result}


# ------------------------------------------------------------------ restore test
TEST_SCHEMA = "ma_restore_test"


def _head() -> str:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def restore_test(url, archive: Path, password: str, now: datetime, tmp_dir: str | os.PathLike | None = None) -> dict:
    """Does this archive really go back into a database? It is read in – schema by the
    migrations, every row, counters, migrations up to this version, what was under way settled
    – into a place of its own, which is removed again: on PostgreSQL a schema of its own in the
    same database (the app's schema is not touched: the connection sees only the other one, and
    the restore refuses to work anywhere else), on SQLite a file of its own. Nothing of the
    installation changes; no key is written. Needs about as much room as the database for a
    while. Raises FullBackupError with the reason if the archive cannot be read in."""
    from .db import plain_engine
    started = datetime.now()
    admin = plain_engine(url)
    try:
        if admin.dialect.name == "postgresql":
            with admin.connect() as c:
                if c.exec_driver_sql("SELECT current_schema()").scalar() == TEST_SCHEMA:
                    raise RestoreError("Der Wiederherstellungstest kann nicht im Bereich der App selbst laufen")

            def drop() -> None:
                with admin.begin() as c:
                    c.exec_driver_sql(f"DROP SCHEMA IF EXISTS {fb.ident(TEST_SCHEMA)} CASCADE")
            drop()
            with admin.begin() as c:
                c.exec_driver_sql(f"CREATE SCHEMA {fb.ident(TEST_SCHEMA)}")
            engine = plain_engine(url, schema=TEST_SCHEMA)
            try:
                result = restore(engine, archive, password, None, now, allow_in_use=True, only_schema=TEST_SCHEMA)
                with engine.connect() as c:
                    revision = c.exec_driver_sql(f"SELECT version_num FROM {fb.VERSION_TABLE}").scalar()
            finally:
                engine.dispose()
                drop()
        else:
            with tempfile.TemporaryDirectory(prefix="ma-restore-test-", dir=tmp_dir) as tmp:
                engine = plain_engine(f"sqlite:///{tmp}/test.db")
                try:
                    full = make_engine(engine.url)          # an empty database of this version to read into
                    try:
                        with full.begin() as c:
                            command.upgrade(alembic_config(c.execution_options(no_rls=True)), "head")
                    finally:
                        full.dispose()
                    result = restore(engine, archive, password, None, now, tmp_dir=tmp, allow_in_use=True)
                    with engine.connect() as c:
                        revision = c.exec_driver_sql(f"SELECT version_num FROM {fb.VERSION_TABLE}").scalar()
                finally:
                    engine.dispose()
    finally:
        admin.dispose()
    if revision != _head():
        raise RestoreError("Nach dem Einspielen steht die Datenbank nicht auf dem Stand dieser Version")
    return {"ok": True, "created_at": result.get("created_at"), "app_version": result.get("app_version"),
            "from_revision": result.get("revision"), "revision": revision, "tables": result.get("tables"),
            "rows": result.get("rows"), "seconds": int((datetime.now() - started).total_seconds())}
