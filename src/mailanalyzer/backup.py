"""Encrypted .eml backup, independent of the analysis UI.

Output layout (one folder per account)::

    <target>/<account>/2023.7z        closed year
    <target>/<account>/2025-01.7z     current year: one archive per month
    <target>/<account>/_index.7z      index.csv: every message -> archive
    <target>/LIESMICH.txt             how to open the archives

Each archive is 7z, AES-256, with encrypted headers (file names and the
manifest are not visible without the password) and non-solid, so a single
mail can be extracted without unpacking the rest. Inside::

    INBOX/2025-03-14T10-22-05_3f9a1c2e.eml
    Archiv/Rechnungen/...
    _deleted/INBOX/...          messages deleted on the server
    manifest.csv

An archive is only rewritten when its content changes (new, moved or
deleted messages). On January 1st the previous year's month archives are
replaced by one year archive automatically.

Opening: Keka / The Unarchiver (macOS), 7-Zip (Windows), ``7zz x`` (CLI).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import logging
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .config import AppConfig, BackupConfig, ConfigError, load_config
from .db import init_db, make_engine, make_session_factory, session_scope
from .models import BackupState, Folder, Location, Message, utcnow
from .storage import RawStore

log = logging.getLogger("mailanalyzer.backup")

ARCHIVE_RE = re.compile(r"^(\d{4})(?:-(\d{2}))?\.7z$")
INDEX_NAME = "_index.7z"
MANIFEST_FIELDS = ["path", "date", "from", "to", "subject", "folder", "message_id", "sha256",
                   "status", "deleted_at"]
README = """mail-analyzer – E-Mail-Backup
==============================

Jeder Unterordner ist ein Postfach. Darin:

  JJJJ.7z      alle Mails eines abgeschlossenen Jahres
  JJJJ-MM.7z   Mails eines Monats im laufenden Jahr
  _index.7z    index.csv – welche Mail in welchem Archiv liegt

Die Archive sind mit AES-256 verschlüsselt (auch die Dateinamen).
Öffnen mit dem Backup-Passwort:
  macOS:   Keka oder The Unarchiver (Doppelklick), oder Terminal: 7zz x 2024.7z
  iOS:     z. B. die Dateien-App mit einer 7z-fähigen App (iZip, Documents)
  Windows: 7-Zip

Struktur im Archiv: <Ordner>/<Datum>_<Hash>.eml, gelöschte Mails unter _deleted/.
Jede .eml ist byte-genau wie vom Server geliefert (DKIM-prüfbar).
manifest.csv listet Datum, Absender, Empfänger, Betreff und Status.
"""


@dataclass
class Entry:
    path: str
    sha256: str
    date: datetime
    from_: str
    to: str
    subject: str
    folder: str
    message_id: str
    status: str            # present | deleted
    deleted_at: str


def seven_zip() -> str:
    exe = shutil.which("7zz") or shutil.which("7z")
    if not exe:
        raise RuntimeError("7-Zip (7zz/7z) not found – install the '7zip' package")
    return exe


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


_UNSAFE = re.compile(r'[\x00-\x1f<>:"\\|?*]')


def safe_folder(name: str, delimiter: str | None) -> str:
    parts = name.split(delimiter) if delimiter else [name]
    clean = []
    for p in parts:
        p = _UNSAFE.sub("_", p).strip().strip(".") or "_"
        clean.append(p)
    return "/".join(clean)


def period_of(dt: datetime, current_year: int) -> str:
    return f"{dt.year:04d}" if dt.year < current_year else f"{dt.year:04d}-{dt.month:02d}"


def collect(s: Session, account_id: str, now: datetime) -> dict[str, list[Entry]]:
    """All messages of an account, grouped by backup period."""
    rows = s.execute(
        select(Message, Location, Folder)
        .join(Location, Location.message_id == Message.id)
        .join(Folder, Location.folder_id == Folder.id)
        .where(Folder.account_id == account_id, Message.source == "imap")
        .order_by(Message.id, Location.id)
    ).all()
    by_msg: dict[int, tuple[Message, list[tuple[Location, Folder]]]] = {}
    for msg, loc, folder in rows:
        by_msg.setdefault(msg.id, (msg, []))[1].append((loc, folder))

    periods: dict[str, list[Entry]] = {}
    for msg, locs in by_msg.values():
        active = [(l, f) for l, f in locs if l.removed_at is None]
        if active:
            targets, status = active, "present"
        else:
            last = max(locs, key=lambda lf: _aware(lf[0].removed_at) or now)
            targets, status = [last], "deleted"
        for loc, folder in targets:
            date = _aware(loc.internaldate) or _aware(msg.date) or _aware(msg.first_seen_at)
            folder_path = safe_folder(folder.name, folder.delimiter)
            if status == "deleted":
                folder_path = f"_deleted/{folder_path}"
            path = f"{folder_path}/{date:%Y-%m-%dT%H-%M-%S}_{msg.sha256[:8]}.eml"
            deleted_at = _aware(msg.deleted_on_server_at)
            periods.setdefault(period_of(date, now.year), []).append(Entry(
                path=path, sha256=msg.sha256, date=date, from_=msg.from_addr or "",
                to=msg.to_addrs or "", subject=msg.subject or "", folder=folder.name,
                message_id=msg.message_id or "", status=status,
                deleted_at=deleted_at.isoformat() if deleted_at else "",
            ))
    for entries in periods.values():
        entries.sort(key=lambda e: (e.date, e.path))
        # identical content in the same folder (rare) – keep paths unique
        seen: dict[str, int] = {}
        for e in entries:
            n = seen.get(e.path, 0)
            seen[e.path] = n + 1
            if n:
                e.path = e.path[:-4] + f"_{n}.eml"
    return periods


def content_hash(entries: list[Entry]) -> str:
    h = hashlib.sha256()
    for e in sorted(entries, key=lambda e: e.path):
        h.update(f"{e.path}\t{e.sha256}\t{e.status}\t{e.subject}\n".encode())
    return h.hexdigest()


def manifest_csv(entries: list[Entry], archive: str | None = None) -> bytes:
    buf = io.StringIO()
    fields = MANIFEST_FIELDS + (["archive"] if archive is not None else [])
    w = csv.writer(buf)
    w.writerow(fields)
    for e in entries:
        row = [e.path, e.date.isoformat(), e.from_, e.to, e.subject, e.folder, e.message_id,
               e.sha256, e.status, e.deleted_at]
        if archive is not None:
            row.append(archive)
        w.writerow(row)
    return buf.getvalue().encode("utf-8")


def write_archive(files: dict[str, bytes | Path], target: Path, password: str, level: int) -> int:
    """Create an encrypted 7z at ``target`` atomically; returns its size."""
    exe = seven_zip()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ma-backup-") as tmp:
        root = Path(tmp) / "content"
        for rel, src in files.items():
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(src, Path):
                shutil.copyfile(src, dest)
            else:
                dest.write_bytes(src)
        tmp_archive = target.parent / f".{target.name}.partial"
        tmp_archive.unlink(missing_ok=True)
        cmd = [exe, "a", "-t7z", f"-mx={level}", "-mhe=on", "-ms=off", "-p", "-bd", "-bso0",
               "-bsp0", "-y", str(tmp_archive), "."]
        # Password via stdin – never on the command line (visible in ps).
        proc = subprocess.run(cmd, cwd=root, input=f"{password}\n", text=True,
                              capture_output=True)
        if proc.returncode != 0:
            tmp_archive.unlink(missing_ok=True)
            raise RuntimeError(f"7z failed ({proc.returncode}): {proc.stderr.strip()[:500]}")
        # For reading, "-p" without value would mean "empty password"; without
        # -p, 7-Zip prompts and reads the password from stdin.
        test = subprocess.run([exe, "t", "-bd", "-bso0", "-bsp0", str(tmp_archive)],
                              input=f"{password}\n", text=True, capture_output=True)
        if test.returncode != 0:
            tmp_archive.unlink(missing_ok=True)
            raise RuntimeError(f"7z test of {target.name} failed: {test.stderr.strip()[:500]}")
        os.replace(tmp_archive, target)
    return target.stat().st_size


class BackupRunner:
    def __init__(self, config: AppConfig, factory: sessionmaker[Session], store: RawStore,
                 clock=utcnow):
        self.config = config
        self.bcfg: BackupConfig = config.backup
        self.factory = factory
        self.store = store
        self.clock = clock
        self.target = Path(self.bcfg.target_dir)

    def run(self) -> dict:
        password = self.bcfg.password()
        now = self.clock()
        self.target.mkdir(parents=True, exist_ok=True)
        (self.target / "LIESMICH.txt").write_text(README, encoding="utf-8")
        stats = {"written": 0, "unchanged": 0, "removed": 0, "messages": 0}
        for acc in self.config.accounts:
            if not acc.include_in_backup:
                continue
            self._run_account(acc.id, password, now, stats)
        log.info("backup done: %s", stats)
        return stats

    def _run_account(self, account_id: str, password: str, now: datetime, stats: dict) -> None:
        acc_dir = self.target / account_id
        acc_dir.mkdir(parents=True, exist_ok=True)
        with self.factory() as s:
            periods = collect(s, account_id, now)
            states = {b.period: b for b in s.scalars(
                select(BackupState).where(BackupState.account_id == account_id))}
        changed = False
        for period, entries in sorted(periods.items()):
            stats["messages"] += len(entries)
            digest = content_hash(entries)
            name = f"{period}.7z"
            state = states.get(period)
            if state and state.content_hash == digest and (acc_dir / name).exists():
                stats["unchanged"] += 1
                continue
            files: dict[str, bytes | Path] = {e.path: self.store.path(e.sha256) for e in entries}
            missing = [p for p, src in files.items() if isinstance(src, Path) and not src.exists()]
            for p in missing:
                log.warning("[%s] raw file missing for %s – skipped", account_id, p)
                files.pop(p)
            files["manifest.csv"] = manifest_csv(entries)
            log.info("[%s] writing %s (%s messages)", account_id, name, len(entries))
            size = write_archive(files, acc_dir / name, password, self.bcfg.compression_level)
            with session_scope(self.factory) as s:
                row = s.scalar(select(BackupState).where(BackupState.account_id == account_id,
                                                         BackupState.period == period))
                if row is None:
                    row = BackupState(account_id=account_id, period=period)
                    s.add(row)
                row.content_hash, row.archive_name = digest, name
                row.message_count, row.archive_size, row.written_at = len(entries), size, self.clock()
            stats["written"] += 1
            changed = True

        # Remove archives that no longer belong to a period (e.g. month
        # archives of a year that has been consolidated).
        for f in acc_dir.iterdir():
            m = ARCHIVE_RE.match(f.name)
            if m and f.stem not in periods:
                log.info("[%s] removing superseded %s", account_id, f.name)
                f.unlink()
                stats["removed"] += 1
                changed = True
        with session_scope(self.factory) as s:
            for row in s.scalars(select(BackupState).where(BackupState.account_id == account_id)):
                if row.period not in periods:
                    s.delete(row)

        if changed or not (acc_dir / INDEX_NAME).exists():
            index = io.BytesIO()
            first = True
            for period, entries in sorted(periods.items()):
                data = manifest_csv(entries, archive=f"{period}.7z")
                index.write(data if first else data.split(b"\n", 1)[1])
                first = False
            write_archive({"index.csv": index.getvalue()}, acc_dir / INDEX_NAME, password,
                          self.bcfg.compression_level)


def next_run(now_local: datetime, run_at: str) -> datetime:
    hh, mm = (int(x) for x in run_at.split(":"))
    candidate = now_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if candidate <= now_local:
        candidate += timedelta(days=1)
    return candidate


def main() -> None:
    parser = argparse.ArgumentParser(description="mail-analyzer encrypted backup")
    parser.add_argument("--now", action="store_true", help="run once immediately and exit")
    args = parser.parse_args()
    logging.basicConfig(level=os.environ.get("MA_LOG_LEVEL", "INFO").upper(),
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        config = load_config()
        if not config.backup.enabled:
            log.error("backup is disabled (backup.enabled: false in config.yaml)")
            raise SystemExit(2)
        config.backup.password()  # fail early
        seven_zip()
    except (ConfigError, RuntimeError) as exc:
        log.error("%s", exc)
        raise SystemExit(2)
    engine = make_engine()
    init_db(engine)
    runner = BackupRunner(config, make_session_factory(engine), RawStore(config.raw_dir))
    if args.now:
        runner.run()
        return
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    if config.backup.run_on_start:
        runner.run()
    while not stop.is_set():
        nxt = next_run(datetime.now().astimezone(), config.backup.run_at)
        log.info("next backup at %s", nxt.isoformat(timespec="minutes"))
        if stop.wait((nxt - datetime.now().astimezone()).total_seconds()):
            break
        try:
            runner.run()
        except Exception:
            log.exception("backup failed – retrying at the next scheduled time")


if __name__ == "__main__":
    main()
