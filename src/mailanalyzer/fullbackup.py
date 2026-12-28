"""Full backup of the installation: the whole database, the app key and what was set outside.

Next to the archives of the mailboxes (backup.py) the backup folder holds::

    <target>/_installation/2026-12-27_0300.7z

One encrypted 7z (AES-256, names hidden), written like the others: next to its place, tested,
then renamed. It has a password of its own. Inside::

    backup.json            what this is: format, app version, schema revision, database kind,
                           and for every table its columns, rows and checksum
    tables/<name>.copy     PostgreSQL: the rows of a table, as COPY writes them
    database.sqlite        SQLite: a copy of the database file (instead of tables/)
    secret.key             the app key – it decrypts the passwords stored in the database
    extras/config.yaml     the configuration file, as it was
    extras/environment.json  settings from the environment that are no secrets

The files users hand each other (Shuttle) and the originals of the mails are not in here: the
originals are in the archives of the mailboxes.

The export reads every table in one transaction, so the tables fit each other. It goes by what
the database holds, not by the models of this version – an archive describes itself, and a later
version can still read it (restore: the schema is built by the migrations up to the archive's
revision, the rows are read in, then the migrations go on to the current one).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from . import __version__, secretbox
from .backup import _extract, pack_dir, seven_zip

log = logging.getLogger("mailanalyzer.fullbackup")

FORMAT = "mail-analyzer-installation"
FORMAT_VERSION = 1
DIR = "_installation"
NAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{4}\.7z$")
HEADER = "backup.json"
TABLES = "tables"
SQLITE_FILE = "database.sqlite"
KEY_FILE = "secret.key"
EXTRAS = "extras"
CONFIG_FILE = "config.yaml"
ENV_FILE = "environment.json"
VERSION_TABLE = "alembic_version"
STATUS_KEY = "backup:full"       # Setting: {"last": {...}, "count": n} – written by the backup service
PURGE_KEY = "backup:full_purge"  # Setting: the admin switched the full backup off and wants the archives gone
NO_PASSWORD = "Für das Vollbackup ist noch kein Passwort gesetzt"
THREADS = 2            # measured: with all cores 7-Zip needs more memory than a container has
PASSWORD_MIN = 16
# settings read from the environment that say how the installation was set up – no secrets
ENV_KEYS = ("MA_PUBLIC_URL", "MA_TRUSTED_PROXIES", "MA_FORWARDED_ALLOW_IPS", "MA_ALLOWED_HOSTS", "MA_ADMIN_NETWORKS",
            "MA_LOGIN_MAX_PER_IP", "MA_ALLOW_PRIVATE_HOSTS", "MA_HA_LOGIN", "MA_HA_AUDIENCE", "MA_HA_COUNTS_AS",
            "MA_HA_MAX_AGE", "MA_HA_PUBLIC_KEY", "MA_ENCRYPTION", "MA_DB_RLS", "MA_SETUP", "MA_HEIC", "MA_PORT",
            "MA_MEM_LIMIT", "MA_UPDATE_REPO", "TZ")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
CHUNK = 1 << 20


class FullBackupError(Exception):
    """What went wrong, for the status page (German, translated in the template)."""


def ident(name: str) -> str:
    """A table or column name as it may stand in a statement. The names come from the database's
    own catalogue or from an archive – only plain identifiers pass, quoted."""
    if not _IDENT.match(name or ""):
        raise FullBackupError(f"Unerwarteter Name in der Datenbank: {name!r}")
    return f'"{name}"'


def file_name(now_local: datetime) -> str:
    return f"{now_local:%Y-%m-%d_%H%M}.7z"


def archives(folder: Path) -> list[Path]:
    """The full backups in a folder, oldest first (the name is the time)."""
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.is_file() and NAME_RE.match(p.name))


def _stamp(path: Path) -> datetime | None:
    try:
        return datetime.strptime(path.stem, "%Y-%m-%d_%H%M")
    except ValueError:
        return None


def thin_out(folder: Path, today, days: int, weeks: int, months: int) -> int:
    """Which full backups stay: the newest of each of the last ``days`` days, before that the
    newest of each week for ``weeks`` weeks, before that the newest of each month for
    ``months`` months. The two newest always stay, however old – the last usable state never
    goes because the backup did not run for a while. Only files with the name of a full
    backup are touched. Returns how many went."""
    dated = [(stamp, p) for p in archives(folder) if (stamp := _stamp(p)) is not None and not p.is_symlink()]
    dated.sort()
    keep = {p for _, p in dated[-2:]}
    slots: dict[tuple, Path] = {}
    for stamp, path in dated:                       # oldest first: the newest of a slot wins
        age = (today - stamp.date()).days
        if age < days:
            slots[("day", stamp.date())] = path
        elif age < days + 7 * weeks:
            slots[("week", *stamp.isocalendar()[:2])] = path
        elif age < days + 7 * weeks + 31 * months:
            slots[("month", stamp.year, stamp.month)] = path
    keep |= set(slots.values())
    gone = 0
    for _, path in dated:
        if path not in keep:
            try:
                path.unlink()
                gone += 1
            except OSError as exc:
                log.warning("could not remove %s: %s", path, exc)
    return gone


def remove_all(folder: Path) -> int:
    """Remove every full backup of a folder (the admin switched it off and asked for that)."""
    gone = 0
    for path in archives(folder):
        if path.is_symlink():
            continue
        try:
            path.unlink()
            gone += 1
        except OSError as exc:
            log.warning("could not remove %s: %s", path, exc)
    try:
        folder.rmdir()
    except OSError:
        pass                # other files in it, or not there
    return gone


# ------------------------------------------------------------------ export
def _revision(conn: Connection) -> str:
    rows = [r[0] for r in conn.exec_driver_sql(f"SELECT version_num FROM {VERSION_TABLE}")]
    if len(rows) != 1:
        raise FullBackupError("Die Datenbank hat keine eindeutige Schema-Revision")
    return rows[0]


def _counts(conn: Connection, tables: set[str]) -> dict:
    """A few numbers to show before an archive is read in."""
    out = {}
    for key, table in (("users", "app_user"), ("mailboxes", "account_config"), ("messages", "message")):
        if table in tables:
            out[key] = int(conn.exec_driver_sql(f"SELECT count(*) FROM {ident(table)}").scalar() or 0)
    return out


def _export_postgres(engine: Engine, dest: Path) -> dict:
    (dest / TABLES).mkdir()
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")      # first statement: one view of all tables
        schema = conn.exec_driver_sql("SELECT current_schema()").scalar()
        names = [r[0] for r in conn.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname = :s ORDER BY tablename"), {"s": schema})]
        columns: dict[str, list[str]] = {n: [] for n in names}
        for table, column, generated in conn.execute(text(
                "SELECT table_name, column_name, is_generated FROM information_schema.columns "
                "WHERE table_schema = :s ORDER BY table_name, ordinal_position"), {"s": schema}):
            if table in columns and generated != "ALWAYS":       # a computed column cannot be written
                columns[table].append(column)
        revision = _revision(conn)
        raw = conn.connection.driver_connection
        tables = []
        for name in names:
            if name == VERSION_TABLE:
                continue
            cols = ", ".join(ident(c) for c in columns[name])
            digest, size, rows = hashlib.sha256(), 0, 0
            with open(dest / TABLES / f"{name}.copy", "wb") as fh, raw.cursor() as cur:
                with cur.copy(f"COPY {ident(schema)}.{ident(name)} ({cols}) TO STDOUT") as copy:
                    for block in copy:
                        data = bytes(block)
                        fh.write(data)
                        digest.update(data)
                        size += len(data)
                        rows += data.count(b"\n")       # one line per row: a line break inside a value is written \n
            tables.append({"name": name, "columns": columns[name], "rows": rows, "bytes": size,
                           "sha256": digest.hexdigest()})
        sequences = {name: last for name, last in conn.execute(text(
            "SELECT sequencename, last_value FROM pg_sequences WHERE schemaname = :s ORDER BY sequencename"),
            {"s": schema})}
        counts = _counts(conn, set(names))
        conn.rollback()
    return {"dialect": "postgresql", "revision": revision, "tables": tables, "sequences": sequences, "counts": counts}


def _export_sqlite(engine: Engine, dest: Path) -> dict:
    target = dest / SQLITE_FILE
    with engine.connect() as conn:
        revision = _revision(conn)
        names = {r[0] for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'table'")}
        counts = _counts(conn, names)
        copy = sqlite3.connect(target)
        try:
            conn.connection.driver_connection.backup(copy)      # a consistent copy, also while the app writes
        finally:
            copy.close()
    return {"dialect": "sqlite", "revision": revision, "counts": counts,
            "database": {"bytes": target.stat().st_size, "sha256": _sha256(target)}}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(CHUNK):
            digest.update(block)
    return digest.hexdigest()


def app_key(data_dir: str | os.PathLike) -> str | None:
    """The app key as the file holds it (base64), from the environment or the file. None when
    there is none yet – this never makes one."""
    env = os.environ.get("MA_SECRET_KEY")
    path = Path(data_dir) / secretbox.KEY_FILE
    if not env and not path.is_file():
        return None
    import base64
    return base64.b64encode(secretbox.load_key(data_dir)).decode("ascii")


def environment() -> dict[str, str]:
    return {k: os.environ[k] for k in ENV_KEYS if os.environ.get(k)}


def _file_mailboxes(cfg: Path, engine: Engine) -> int:
    """Mailboxes that stand in the configuration file only (the table of the app does not
    hold them): the numbers of the header count them too."""
    try:
        import yaml
        data = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
        ids = {str(a.get("id")) for a in (data.get("accounts") or []) if isinstance(a, dict) and a.get("id")}
        if not ids:
            return 0
        with engine.connect() as conn:
            known = {str(r[0]) for r in conn.exec_driver_sql("SELECT id FROM account_config")}
        return len(ids - known)
    except Exception:           # a number for the preview; the backup does not depend on it
        log.warning("counting the mailboxes of the configuration file failed", exc_info=True)
        return 0


def export(engine: Engine, dest: Path, data_dir: str | os.PathLike, now: datetime,
           config_file: str | os.PathLike | None = None) -> dict:
    """Write the content of a full backup into the empty folder ``dest``; returns the header."""
    if engine.dialect.name == "postgresql":
        header = _export_postgres(engine, dest)
    elif engine.dialect.name == "sqlite":
        header = _export_sqlite(engine, dest)
    else:
        raise FullBackupError(f"Datenbankart {engine.dialect.name} wird nicht unterstützt")
    key = app_key(data_dir)
    if key is not None:
        path = dest / KEY_FILE
        path.write_text(key + "\n")
        os.chmod(path, 0o600)
    extras = []
    (dest / EXTRAS).mkdir()
    cfg = Path(config_file or os.environ.get("MA_CONFIG", "/config/config.yaml"))
    if cfg.is_file():
        shutil.copyfile(cfg, dest / EXTRAS / CONFIG_FILE)
        extras.append(CONFIG_FILE)
        in_file = _file_mailboxes(cfg, engine)
        if in_file:
            counts = dict(header.get("counts") or {})
            counts["mailboxes"] = int(counts.get("mailboxes", 0)) + in_file
            counts["mailboxes_file"] = in_file
            header["counts"] = counts
    (dest / EXTRAS / ENV_FILE).write_text(json.dumps(environment(), ensure_ascii=False, sort_keys=True, indent=1))
    extras.append(ENV_FILE)
    header = {"format": FORMAT, "version": FORMAT_VERSION, "app_version": __version__,
              "created_at": now.isoformat(timespec="seconds"), "key": key is not None, "extras": extras, **header}
    (dest / HEADER).write_text(json.dumps(header, ensure_ascii=False, indent=1))
    return header


def write(engine: Engine, folder: Path, password: str, level: int, data_dir: str | os.PathLike, now: datetime,
          config_file: str | os.PathLike | None = None, tmp_dir: str | os.PathLike | None = None) -> tuple[Path, dict]:
    """Write a full backup into ``folder``; returns the archive and its header. The export lies
    unpacked in a temporary folder meanwhile (about as large as the database's rows)."""
    if len(password or "") < PASSWORD_MIN:
        raise FullBackupError(f"Passwort des Vollbackups: mindestens {PASSWORD_MIN} Zeichen")
    seven_zip()
    target = folder / file_name(now.astimezone())
    with tempfile.TemporaryDirectory(prefix="ma-full-", dir=tmp_dir) as tmp:
        root = Path(tmp) / "content"
        root.mkdir()
        header = export(engine, root, data_dir, now, config_file)
        size = pack_dir(root, target, password, level, threads=THREADS)
    header["archive_size"] = size
    log.info("full backup written: %s (%s bytes)", target.name, size)
    return target, header


# ------------------------------------------------------------------- reading
def read_header(archive: Path, password: str) -> dict:
    """The header of an archive. Raises with a plain reason when the password is wrong, the file
    is no full backup or a later version wrote it."""
    too_large = "Das Archiv ist kein Vollbackup dieser App"
    try:
        data = read_small(archive, HEADER, password, HEADER_MAX)
    except FullBackupError as exc:
        if str(exc) == too_large:
            raise
        raise FullBackupError("Das Archiv lässt sich nicht öffnen: falsches Passwort oder kein Vollbackup") from exc
    try:
        header = json.loads(data.decode("utf-8"))
    except ValueError as exc:
        raise FullBackupError("Das Archiv ist kein Vollbackup dieser App") from exc
    if not isinstance(header, dict) or header.get("format") != FORMAT:
        raise FullBackupError("Das Archiv ist kein Vollbackup dieser App")
    if header.get("version") != FORMAT_VERSION:
        raise FullBackupError("Dieses Vollbackup stammt aus einer neueren Version der App "
                              f"({header.get('app_version') or 'unbekannt'}) und lässt sich hier nicht lesen")
    return header


def members(header: dict) -> list[dict]:
    """The data files an archive must hold: name in the archive, bytes, checksum, rows (None: not counted)."""
    if header.get("dialect") == "postgresql":
        return [{"member": f"{TABLES}/{t['name']}.copy", "bytes": t["bytes"], "sha256": t["sha256"], "rows": t["rows"],
                 "table": t["name"]} for t in header.get("tables") or []]
    db = header.get("database") or {}
    return [{"member": SQLITE_FILE, "bytes": db.get("bytes"), "sha256": db.get("sha256"), "rows": None, "table": None}]


def read_small(archive: Path, member: str, password: str, limit: int) -> bytes:
    """One small file of an archive, whole. Raises when it is larger than ``limit``: an archive
    made to fill the memory is given up, not read to its end (SR8b J8-03)."""
    parts, size = [], 0
    blocks = stream(archive, member, password)
    try:
        for block in blocks:
            size += len(block)
            if size > limit:
                raise FullBackupError("Das Archiv ist kein Vollbackup dieser App")
            parts.append(block)
    finally:
        blocks.close()
    return b"".join(parts)


HEADER_MAX = 8 * 1024 * 1024
EXTRA_MAX = 1024 * 1024


def stream(archive: Path, member: str, password: str):
    """The bytes of one file of an archive, in blocks, without unpacking it to disk."""
    proc = subprocess.Popen([seven_zip(), "x", "-so", f"-mmt={THREADS}", "-bd", "-bsp0", "--", str(archive), member],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        proc.stdin.write(f"{password}\n".encode())
        proc.stdin.close()
        while block := proc.stdout.read(CHUNK):
            yield block
        err = proc.stderr.read()
        if proc.wait() != 0:
            raise FullBackupError(f"{member}: {err.decode(errors='replace').strip()[:300]}")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        for pipe in (proc.stdout, proc.stderr):
            pipe.close()


def check(archive: Path, password: str) -> dict:
    """Is the archive readable, complete and unchanged: tested as a whole, then every data file
    read and compared with what the header says (bytes, checksum, rows). This is not a restore
    test – it does not show that the rows can be read into a database."""
    exe = seven_zip()
    test = subprocess.run([exe, "t", f"-mmt={THREADS}", "-bd", "-bso0", "-bsp0", "--", str(archive)],
                          input=f"{password}\n", text=True, capture_output=True)
    if test.returncode != 0:
        raise FullBackupError(f"Archivtest fehlgeschlagen: {test.stderr.strip()[:300]}")
    header = read_header(archive, password)
    checked = 0
    for m in members(header):
        digest, size, rows = hashlib.sha256(), 0, 0
        for block in stream(archive, m["member"], password):
            digest.update(block)
            size += len(block)
            rows += block.count(b"\n")
        if size != m["bytes"] or digest.hexdigest() != m["sha256"] or (m["rows"] is not None and rows != m["rows"]):
            raise FullBackupError(f"{m['member']}: Inhalt weicht von der Kopfdatei ab")
        checked += 1
    return {"ok": True, "files": checked, "revision": header.get("revision"), "app_version": header.get("app_version"),
            "created_at": header.get("created_at"), "counts": header.get("counts") or {}}
