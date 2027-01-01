"""Encrypted .eml backup, independent of the analysis UI.

Output layout (one folder per account)::

    <target>/<account>/2023.7z        closed year
    <target>/<account>/2025-01.7z     current year: one archive per month
    <target>/<account>/_index.7z      index.csv: every message -> archive
    <target>/README.txt               how to open the archives (German and English)
    <target>/users/<name>/<account>/  mailboxes of further users (multi-user);
                                      the first admin's stay at the top level

A user may set an own backup password (Settings → Backup); their archives are
then encrypted with it instead of the installation's password.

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

Opening: any program that opens encrypted 7z archives (AES-256), or ``7zz x`` (CLI).
"""

from __future__ import annotations

import argparse
import csv
import errno
import hashlib
import json
import io
import logging
import os
import random
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from .config import AppConfig, BackupConfig, ConfigError, load_config
from .db import init_db, make_engine, make_session_factory, session_scope
from . import secretbox, tenancy
from .models import AppUser, BackupState, Folder, Location, Message, Setting, UserSetting, utcnow
from .storage import RawStore

log = logging.getLogger("mailanalyzer.backup")

# Web <-> backup service, via Setting rows (the web container has neither the
# backup folder nor the password).
STATUS_KEY = "backup:status"     # heartbeat, last run, next run (written by the service)
VERIFY_KEY = "backup:verify"     # result of the last verification
VERIFIED_KEY = "backup:verified"  # mailbox -> {"at", "archive"}: its last check that passed (kept across checks)
CLOUD_HINT_KEY = "backup:cloud_hint"   # {"seen": true} once an admin has read the hint in the settings
REQUEST_KEY = "backup:request"   # {"kind": "run"|"verify"} (written by the web UI)
CONTACTS_DIR = "_contacts"          # in the folder of each user: their address book, one archive per day of change
CONTACTS_STATE = "backup:contacts:"  # + owner id, {"hash": …}: what the newest archive holds
CONTACTS_DAYS = 30
REFILL_KEY = "backup:refill"     # state and result of bringing originals back from the archives
PURGE_PREFIX = "backup:purge:"   # + account id, {"owner_id": n}: remove a removed mailbox's archives
USER_KEY = "backup"              # UserSetting: {"password": encrypted} – the user's own password
USERS_DIR = "users"
POLL_SECONDS = 10
HEARTBEAT_SECONDS = 60

ARCHIVE_RE = re.compile(r"^(\d{4})(?:-(\d{2}))?\.7z$")
INDEX_NAME = "_index.7z"
MANIFEST_FIELDS = ["path", "date", "from", "to", "subject", "folder", "message_id", "sha256",
                   "status", "deleted_at", "headers_only"]
README_NAME = "README.txt"
OLD_README = "LIESMICH.txt"     # until 1.8.2: German only – removed when the new one is written
README = """mail-analyzer – E-Mail-Backup / e-mail backup
=============================================

DEUTSCH
-------

Jeder Unterordner ist ein Postfach. Darin:

  JJJJ.7z      alle Mails eines abgeschlossenen Jahres
  JJJJ-MM.7z   Mails eines Monats im laufenden Jahr
  _index.7z    index.csv – welche Mail in welchem Archiv liegt

Die Archive haben das Format 7z und sind mit AES-256 verschlüsselt (auch die
Dateinamen). Zum Öffnen braucht es das Backup-Passwort und ein Programm, das
verschlüsselte 7z-Archive öffnet.

Struktur im Archiv: <Ordner>/<Datum>_<Hash>.eml, gelöschte Mails unter _deleted/.
Jede .eml ist byte-genau wie vom Server geliefert (DKIM-prüfbar).
manifest.csv listet Datum, Absender, Empfänger, Betreff und Status.
Ausnahme: headers_only=yes im Manifest – die Mail war zu groß, im Archiv
stehen nur ihre Kopfzeilen. Vollständig liegt sie nur auf dem Mailserver.

Der Ordner _contacts enthält das Adressbuch: je Tag, an dem sich etwas geändert
hat, ein Archiv JJJJ-MM-TT.7z (die letzten 30 Tage, davor ein Jahr lang das
letzte je Monat). Darin:

  contacts.vcf   alle Kontakte als vCard, mit Fotos – für jedes Adressbuch-Programm
  contacts.json  die Exportdatei der App: Kontakte mit Tags, erwarteter Bestätigung
                 und Domains, dazu die Tags der Mails und gespeicherte Suchen
  trash.json     der Papierkorb des Adressbuchs (zum Nachschlagen)

Zurückholen in der App: contacts.json unter Einstellungen → Export & Import
einspielen, danach contacts.vcf im Adressbuch importieren (bringt die Fotos).
Ältere Archive des Adressbuchs behalten das Passwort, mit dem sie geschrieben wurden.

Der Ordner _installation ist nur da, wenn das Vollbackup der Installation
eingeschaltet ist. Er enthält je Lauf ein Archiv JJJJ-MM-TT_HHMM.7z mit der
Datenbank der App (Einstellungen, Benutzer, Postfächer) und ihrem Schlüssel.
Diese Archive haben ein eigenes Passwort und lassen sich nur mit der App
zurückspielen: in einer neuen, leeren Installation im Einrichtungsassistenten.
Die Mails selbst stehen nicht darin, sondern in den Ordnern der Postfächer.


ENGLISH
-------

Each subfolder is a mailbox. Inside:

  YYYY.7z      all messages of a closed year
  YYYY-MM.7z   messages of a month in the current year
  _index.7z    index.csv – which message is in which archive

The archives are in 7z format and encrypted with AES-256 (file names too).
To open them you need the backup password and a program that opens
encrypted 7z archives.

Layout inside an archive: <folder>/<date>_<hash>.eml, deleted messages under
_deleted/. Every .eml is byte for byte what the server delivered (DKIM can be
checked). manifest.csv lists date, sender, recipients, subject and status.
Exception: headers_only=yes in the manifest – the message was too large, the
archive only holds its headers. The full message is only on the mail server.

The folder _contacts holds the address book: one archive YYYY-MM-DD.7z for each
day on which something changed (the last 30 days, before that the last one of
each month for a year). Inside:

  contacts.vcf   all contacts as vCard, with photos – for any address book program
  contacts.json  the app's export file: contacts with tags, expected authentication
                 and domains, plus the tags of messages and saved searches
  trash.json     the trash of the address book (to look things up)

To bring it back in the app: load contacts.json under Settings → Export & import,
then import contacts.vcf in the address book (it brings the photos).
Older archives of the address book keep the password they were written with.

The folder _installation is only there when the full backup of the installation
is switched on. It holds one archive YYYY-MM-DD_HHMM.7z per run with the app's
database (settings, users, mailboxes) and its key. These archives have a
password of their own and can only be read in with the app: in a new, empty
installation, in the setup wizard. The mails themselves are not in them but in
the folders of the mailboxes.
"""

# A file a sync client keeps only in the cloud (a placeholder on this machine): it has a
# size but takes no space, and reading or overwriting it fails here – the service cannot
# make the client fetch it. Renaming over it and deleting it work.
NOT_LOCAL = ("Die Datei liegt gerade nicht auf diesem Rechner, sondern nur im Cloud-Speicher, "
             "und lässt sich deshalb nicht lesen: ")
RAW_READ_ONLY = ("Der Backup-Dienst darf nicht in den Ordner der Originale schreiben. In docker-compose.yml "
                 "braucht der Dienst „backup“ den Ordner data/raw mit Schreibrecht")
MISSING_ORIGINALS = ("Originale von Mails fehlen in der App – die vorhandenen Archive dieses Postfachs bleiben, "
                     "wie sie sind")
NOT_CHECKED = "Nicht geprüft – die Archive liegen gerade nicht auf diesem Rechner, sondern nur im Cloud-Speicher"
_NOT_LOCAL_ERRNOS = {errno.EDEADLK, errno.EIO}


def not_local(path: Path) -> bool:
    """Whether the file is not fully here (its content lies in the cloud, all of it or a part): it takes up
    less room than it is long. An archive is encrypted and cannot be stored in less than its size."""
    try:
        st = path.stat()
    except OSError:
        return False
    blocks = getattr(st, "st_blocks", None)
    return blocks is not None and blocks * 512 < st.st_size


def describe(exc: BaseException) -> str:
    """An error for the status page: plain words where the cause is known, else as raised."""
    name = getattr(exc, "filename", None)
    if isinstance(exc, OSError) and name and exc.errno in _NOT_LOCAL_ERRNOS and not_local(Path(name)):
        return NOT_LOCAL + Path(name).name
    return f"{type(exc).__name__}: {exc}"


def write_readme(folder: Path) -> str | None:
    """Put the instructions into a backup folder. Written only when missing or different (no
    daily upload by a sync client), by renaming over the old file – overwriting in place fails
    for a file that lies only in the cloud. Never stops a run: returns the problem instead."""
    data = README.encode("utf-8")
    target = folder / README_NAME
    try:
        if not (target.is_file() and target.stat().st_size == len(data)):
            tmp = folder / f".{README_NAME}.partial"
            tmp.write_bytes(data)
            os.replace(tmp, target)
        (folder / OLD_README).unlink(missing_ok=True)
    except OSError as exc:
        log.warning("could not write %s: %s", target, exc)
        return describe(exc)
    return None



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
    headers_only: bool = False   # too large: the archived file has the headers only


def seven_zip() -> str:
    exe = shutil.which("7zz") or shutil.which("7z")
    if not exe:
        raise RuntimeError("7-Zip (7zz/7z) not found – install the '7zip' package")
    return exe


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


_UNSAFE = re.compile(r'[\x00-\x1f<>:"/\\|?*]')
UNSAFE_DIR = "_unsafe"


def safe_folder(name: str, delimiter: str | None) -> str:
    """A relative path from an IMAP folder name. The name comes from the mail
    server – a user's own server can choose any name, also ``/etc`` or ``..``
    with ``.`` as delimiter: slashes, backslashes, control characters and
    leading/trailing dots are replaced, so every part stays one directory."""
    parts = name.split(delimiter) if delimiter else [name]
    clean = []
    for p in parts:
        p = _UNSAFE.sub("_", p).strip().strip(".") or "_"
        clean.append(_short(p))
    return "/".join(clean)


def _short(part: str, limit: int = 200) -> str:
    """File systems take 255 bytes per name: a longer folder name is cut and
    gets a short hash of the full name, so it stays unique (SR4 E4-08)."""
    data = part.encode("utf-8")
    if len(data) <= limit:
        return part
    head = data[:limit - 12].decode("utf-8", errors="ignore").rstrip(". ")
    return f"{head}~{hashlib.sha256(data).hexdigest()[:10]}"


def inside(root: Path, rel: str) -> bool:
    """``rel`` stays below ``root`` (no absolute path, no ``..``)."""
    try:
        return (root / rel).resolve().is_relative_to(root.resolve())
    except (OSError, ValueError):
        return False


def period_of(dt: datetime, current_year: int) -> str:
    return f"{dt.year:04d}" if dt.year < current_year else f"{dt.year:04d}-{dt.month:02d}"


def collect(s: Session, account_id: str, now: datetime) -> dict[str, list[Entry]]:
    """All messages of an account, grouped by backup period: every mail that lies or lay in one
    of its folders, wherever the app first got it from. A mail written in the app keeps the
    source "sent" when the server files the very same bytes under "Sent" – it belongs here too."""
    rows = s.execute(
        select(Message, Location, Folder)
        .join(Location, Location.message_id == Message.id)
        .join(Folder, Location.folder_id == Folder.id)
        .where(Folder.account_id == account_id)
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
            if not inside(Path("/archive"), path):         # safe_folder should prevent this
                log.warning("[%s] unsafe folder name %r – stored under %s/", account_id, folder.name, UNSAFE_DIR)
                path = f"{UNSAFE_DIR}/{date:%Y-%m-%dT%H-%M-%S}_{msg.sha256[:8]}.eml"
            deleted_at = _aware(loc.removed_at) if status == "deleted" else None
            periods.setdefault(period_of(date, now.year), []).append(Entry(
                path=path, sha256=msg.sha256, date=date, from_=msg.from_addr or "",
                to=msg.to_addrs or "", subject=msg.subject or "", folder=folder.name,
                message_id=msg.message_id or "", status=status,
                deleted_at=deleted_at.isoformat() if deleted_at else "",
                headers_only=bool(msg.truncated),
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


_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def _cell(value) -> str:
    """Text a spreadsheet would run as a formula gets a leading ' (SR4 D4-16)."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_FORMULA) else text


def _uncell(text: str) -> str:
    return text[1:] if text.startswith("'") and text[1:].startswith(_FORMULA) else text


def manifest_csv(entries: list[Entry], archive: str | None = None) -> bytes:
    buf = io.StringIO()
    fields = MANIFEST_FIELDS + (["archive"] if archive is not None else [])
    w = csv.writer(buf)
    w.writerow(fields)
    for e in entries:
        row = [_cell(v) for v in (e.path, e.date.isoformat(), e.from_, e.to, e.subject, e.folder, e.message_id,
                                  e.sha256, e.status, e.deleted_at, "yes" if e.headers_only else "")]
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
        root.mkdir()
        for rel, src in files.items():
            if not inside(root, rel):
                raise RuntimeError(f"unsafe path in archive: {rel!r}")
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(src, Path):
                shutil.copyfile(src, dest)
            else:
                dest.write_bytes(src)
        return pack_dir(root, target, password, level)


def pack_dir(root: Path, target: Path, password: str, level: int, threads: int | None = None) -> int:
    """Pack everything below ``root`` into an encrypted 7z at ``target`` – written next to it,
    tested, then renamed over it; returns its size. ``threads`` caps what 7-Zip uses: with
    large files every thread takes a dictionary of its own, and a container has a memory limit."""
    exe = seven_zip()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_archive = target.parent / f".{target.name}.partial"
    tmp_archive.unlink(missing_ok=True)
    mmt = [f"-mmt={threads}"] if threads else []
    cmd = [exe, "a", "-t7z", f"-mx={level}", *mmt, "-mhe=on", "-ms=off", "-p", "-bd", "-bso0",
           "-bsp0", "-y", "--", str(tmp_archive), "."]
    # Password via stdin – never on the command line (visible in ps).
    proc = subprocess.run(cmd, cwd=root, input=f"{password}\n", text=True,
                          capture_output=True)
    if proc.returncode != 0:
        tmp_archive.unlink(missing_ok=True)
        raise RuntimeError(f"7z failed ({proc.returncode}): {proc.stderr.strip()[:500]}")
    # For reading, "-p" without value would mean "empty password"; without
    # -p, 7-Zip prompts and reads the password from stdin.
    test = subprocess.run([exe, "t", *mmt, "-bd", "-bso0", "-bsp0", "--", str(tmp_archive)],
                          input=f"{password}\n", text=True, capture_output=True)
    if test.returncode != 0:
        tmp_archive.unlink(missing_ok=True)
        raise RuntimeError(f"7z test of {target.name} failed: {test.stderr.strip()[:500]}")
    os.replace(tmp_archive, target)
    return target.stat().st_size


def thin_out(folder: Path, today) -> int:
    """Of the daily archives of an address book the last 30 days stay, of older months the
    last one each, for a year. Returns how many went."""
    from datetime import date
    dated = []
    for path in folder.glob("*.7z"):
        try:
            dated.append((date.fromisoformat(path.stem), path))
        except ValueError:
            continue                    # not one of ours: left alone
    # the two newest always stay, however old: the state before the last change must not go
    keep, months = {path for _, path in sorted(dated)[-2:]}, {}
    for day, path in sorted(dated):
        age = (today - day).days
        if age < CONTACTS_DAYS:
            keep.add(path)
        elif age < 366:
            months[(day.year, day.month)] = path        # the last of its month wins
    keep |= set(months.values())
    gone = 0
    for _, path in dated:
        if path not in keep:
            try:
                path.unlink()
                gone += 1
            except OSError as exc:
                log.warning("could not remove %s: %s", path, exc)
    return gone


def get_setting(factory: sessionmaker[Session], key: str) -> dict | None:
    with factory() as s:
        row = s.get(Setting, key)
        return dict(row.value) if row and row.value else None


def update_setting(factory: sessionmaker[Session], key: str, **values) -> None:
    with session_scope(factory) as s:
        row = s.get(Setting, key) or Setting(key=key)
        row.value = {**(row.value or {}), **values}
        row.updated_at = utcnow()
        s.add(row)


def take_request(factory: sessionmaker[Session]) -> str | None:
    with session_scope(factory) as s:
        row = s.get(Setting, REQUEST_KEY)
        if row is None:
            return None
        kind = (row.value or {}).get("kind")
        s.delete(row)
        return kind if kind in ("run", "verify", "refill", "restoretest") else None


def take_purges(factory: sessionmaker[Session]) -> list[tuple[str, int]]:
    """Mailboxes removed for good whose archives are to go as well: (account id, owner)."""
    out = []
    with session_scope(factory) as s:
        for row in s.scalars(select(Setting).where(Setting.key.like(PURGE_PREFIX + "%"))):
            try:
                out.append((row.key[len(PURGE_PREFIX):], int((row.value or {}).get("owner_id"))))
            except (TypeError, ValueError):
                log.error("backup: unreadable request %s dropped", row.key)
            s.delete(row)
    return out


def user_purpose(owner_id: int) -> str:
    return f"backup:user:{owner_id}"


def save_user_password(s: Session, key: bytes, owner_id: int, password: str | None) -> None:
    """Own backup password of a user (None: back to the installation's)."""
    row = s.get(UserSetting, (owner_id, USER_KEY))
    if not password:
        if row is not None:
            s.delete(row)
        return
    if len(password) < 16:
        raise ValueError("Backup-Passwort: mindestens 16 Zeichen")
    if row is None:
        row = UserSetting(owner_id=owner_id, key=USER_KEY)
        s.add(row)
    row.value, row.updated_at = {"password": secretbox.encrypt(key, password, user_purpose(owner_id))}, utcnow()


def has_user_password(s: Session, owner_id: int) -> bool:
    row = s.get(UserSetting, (owner_id, USER_KEY))
    return bool(row is not None and isinstance(row.value, dict) and row.value.get("password"))


def dir_name(owner_id: int, account_id: str) -> str:
    """Folder of a mailbox in its owner's backup folder. The first admin's
    folder also holds ``users/`` – a mailbox with that id gets another name
    (account ids never start with ``_``)."""
    return f"_account-{account_id}" if owner_id == tenancy.ADMIN_ID and account_id == USERS_DIR else account_id


def _extract(exe: str, archive: Path, member: str, password: str) -> bytes:
    proc = subprocess.run([exe, "x", "-so", "-bd", "-bsp0", "--", str(archive), member],
                          input=f"{password}\n".encode(), capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{member}: {proc.stderr.decode(errors='replace').strip()[:300]}")
    return proc.stdout


class BackupRunner:
    def __init__(self, config: AppConfig, factory: sessionmaker[Session], store: RawStore,
                 clock=utcnow, live=None, settled=None):
        """``live``: returns the current configuration – mailboxes added in the
        app since the start are included in the next run. ``settled``: says whether that
        configuration is the stored one; a run asked for in the app waits until it is."""
        self.settled = settled
        self.config = config
        self.bcfg: BackupConfig = config.backup
        self.factory = factory
        self.store = store
        self.clock = clock
        self.live = live
        self.target = Path(self.bcfg.target_dir)
        self._owners = {a.id: a.owner_id for a in config.all_accounts}

    def refresh(self) -> None:
        if self.live is not None:
            self.config = self.live()
            self._owners = {a.id: a.owner_id for a in self.config.all_accounts}

    # ------------------------------------------------ per user: folder, password
    def owner_root(self, owner_id: int) -> Path:
        if owner_id == tenancy.ADMIN_ID:
            return self.target
        with tenancy.system(), self.factory() as s:
            user = s.get(AppUser, owner_id)
            name = user.username if user is not None else f"user-{owner_id}"
        return self.target / USERS_DIR / name

    def purge(self, account_id: str, owner_id: int) -> int:
        """Remove the archives of a mailbox that was removed for good. Only this mailbox's own
        folder, only files the backup wrote, never a mailbox that is (again) set up."""
        self.refresh()
        if account_id in self._owners:
            log.warning("[%s] is set up – its archives stay", account_id)
            return 0
        root = self.owner_root(owner_id)
        name = dir_name(owner_id, account_id)
        folder = root / name
        if (not account_id or name in (".", "..", USERS_DIR) or "/" in name or "\\" in name
                or folder.is_symlink() or not folder.is_dir() or folder.resolve().parent != root.resolve()):
            log.warning("[%s] no backup folder to remove", account_id)
            return 0
        removed = 0
        for f in list(folder.iterdir()):
            ours = ARCHIVE_RE.match(f.name) or f.name == INDEX_NAME or (
                f.name.startswith(".") and f.name.endswith(".7z.partial"))
            if ours and f.is_file() and not f.is_symlink():
                f.unlink()
                removed += 1
        try:
            folder.rmdir()
        except OSError:
            log.info("[%s] backup folder kept – it holds other files", account_id)
        log.info("[%s] %s backup archives removed", account_id, removed)
        return removed

    def account_dir(self, account_id: str) -> Path:
        owner = self._owners.get(account_id, tenancy.ADMIN_ID)
        return self.owner_root(owner) / dir_name(owner, account_id)

    def offloaded(self) -> int:
        """How many of the archives written so far are not fully on this computer right now."""
        with self.factory() as s:
            states = list(s.scalars(select(BackupState)))
        return sum(1 for st in states if not_local(self.account_dir(st.account_id) / st.archive_name))

    def _note_offloaded(self) -> None:
        try:
            update_setting(self.factory, STATUS_KEY, offloaded=self.offloaded())
        except Exception:      # a number for a hint, never a reason for a run to count as failed
            log.exception("counting the archives that lie only in the cloud failed")

    def password_for(self, owner_id: int, default: str) -> tuple[str, str]:
        """(password, tag): the user's own password if set, else the installation's.
        The tag goes into the content hash, so a changed password – the user's or
        the installation's – rewrites all archives in the next run. It is keyed
        with the app's secret: the database does not allow checking guesses."""
        import hmac
        from .appconfig import key_for
        with tenancy.system(), self.factory() as s:
            row = s.get(UserSetting, (owner_id, USER_KEY))
            enc = row.value.get("password") if row is not None and isinstance(row.value, dict) else None
        if enc:
            key = key_for(self.config)
            pw = secretbox.decrypt(key, enc, user_purpose(owner_id))
        else:
            pw = default
            try:
                key = key_for(self.config)
            except secretbox.SecretError:     # no app key (backup-only setup): a slow hash instead
                key = None
        if key is not None:
            tag = hmac.new(key, f"mail-analyzer-backup-password:{pw}".encode(), "sha256").hexdigest()[:16]
        else:
            tag = hashlib.scrypt(pw.encode(), salt=b"mail-analyzer-backup", n=2 ** 14, r=8, p=1, dklen=8).hex()
        return pw, ":" + tag

    def run(self) -> dict:
        started = self.clock()
        self.refresh()
        update_setting(self.factory, STATUS_KEY, running=True, started_at=started.isoformat())
        try:
            stats = self._run()
        except Exception as exc:
            update_setting(self.factory, STATUS_KEY, running=False, ok=False, stats=None,   # not the last run's
                           error=describe(exc)[:500], finished_at=self.clock().isoformat())
            raise
        failed = stats.get("failed") or {}
        if failed:   # the other mailboxes were saved
            update_setting(self.factory, STATUS_KEY, running=False, ok=False, stats=stats,
                           error="; ".join(f"{a}: {e}" for a, e in sorted(failed.items()))[:500],
                           finished_at=self.clock().isoformat())
            self._note_offloaded()
            return stats
        update_setting(self.factory, STATUS_KEY, running=False, ok=True, error=None, stats=stats,
                       finished_at=self.clock().isoformat(),
                       last_success_at=self.clock().isoformat())
        self._note_offloaded()
        return stats

    def verify(self, sample: int = 5, rng: random.Random | None = None) -> dict:
        """Restore test: per account pick one archive, test it completely with
        7-Zip, extract a few messages and compare them with the originals
        (SHA-256 from the manifest)."""
        rng = rng or random.Random()
        self.refresh()
        default = self.bcfg.password()
        exe = seven_zip()
        result = {"at": self.clock().isoformat(), "ok": True, "accounts": [], "checked": 0, "skipped": 0}
        with self.factory() as s:
            states = list(s.scalars(select(BackupState).order_by(BackupState.account_id,
                                                                 BackupState.period)))
        current = {a.id for a in self.config.all_accounts if a.include_in_backup}
        by_acc: dict[str, list[BackupState]] = {}
        for st in states:
            if st.account_id in current:      # a removed mailbox's old archives are not tested
                by_acc.setdefault(st.account_id, []).append(st)
        if not by_acc:
            result.update(ok=False, error="Noch keine Archive vorhanden")
        never = sorted(current - by_acc.keys())
        empty = {a for a in never if not self._has_content(a)}
        if not by_acc and len(empty) == len(never):
            result.pop("error", None)
            result["ok"] = True                 # nothing anywhere to back up yet – not an error (SR5 E5-04)
        for account_id in never:                 # never written: say so (SR4 E4-08) – unless it is empty
            if account_id in empty:
                result["accounts"].append({"account": account_id, "archive": None, "checked": 0, "ok": True,
                                           "empty": True, "error": None})
                continue
            result["accounts"].append({"account": account_id, "archive": None, "checked": 0, "ok": False,
                                       "error": "Noch nie gesichert – Fehler siehe Status"})
            result["ok"] = False
        for account_id, rows in sorted(by_acc.items()):
            acc_dir = self.account_dir(account_id)
            password, _ = self.password_for(self._owners.get(account_id, tenancy.ADMIN_ID), default)
            rows = [r for r in rows if (acc_dir / r.archive_name).exists()]
            entry = {"account": account_id, "archive": None, "checked": 0, "ok": False, "error": None}
            result["accounts"].append(entry)
            if not rows:
                entry["error"] = "Kein Archiv im Zielordner gefunden"
                result["ok"] = False
                continue
            here = [r for r in rows if not not_local(acc_dir / r.archive_name)]
            if not here:      # all of them lie only in the cloud: not an error, but not verified either
                entry.update(skipped=True, error=NOT_CHECKED)
                result["skipped"] += 1
                continue
            row = rng.choice(here)
            archive = acc_dir / row.archive_name
            entry["archive"] = row.archive_name
            try:
                test = subprocess.run([exe, "t", "-bd", "-bso0", "-bsp0", "--", str(archive)],
                                      input=f"{password}\n", text=True, capture_output=True)
                if test.returncode != 0:
                    raise RuntimeError(f"Archivtest fehlgeschlagen: {test.stderr.strip()[:300]}")
                manifest = list(csv.DictReader(io.StringIO(
                    _extract(exe, archive, "manifest.csv", password).decode("utf-8"))))
                picks = rng.sample(manifest, min(sample, len(manifest)))
                for m in picks:
                    data = _extract(exe, archive, _uncell(m["path"]), password)
                    if hashlib.sha256(data).hexdigest() != m["sha256"]:
                        raise RuntimeError(f"{m['path']}: Inhalt weicht vom Original ab")
                    entry["checked"] += 1
                entry["ok"] = True
                result["checked"] += 1
            except Exception as exc:
                if not_local(archive):      # moved to the cloud meanwhile
                    entry.update(skipped=True, checked=0, error=NOT_CHECKED)
                    result["skipped"] += 1
                    continue
                entry["error"] = str(exc)[:400]
                result["ok"] = False
        try:
            self._verify_contacts(result, default, exe)
        except Exception:
            log.exception("checking the address book archives failed")
        try:
            self._verify_full(result)
        except Exception:
            log.exception("checking the full backup failed")
        # when each mailbox last passed: a later check that could not read its archives (they
        # lie only in the cloud) does not take that away
        passed = {a["account"]: {"at": result["at"], "archive": a["archive"]}
                  for a in result["accounts"] if a.get("ok") and a.get("archive")}
        kept = {k: v for k, v in (get_setting(self.factory, VERIFIED_KEY) or {}).items() if k in current}
        with session_scope(self.factory) as s:
            row = s.get(Setting, VERIFIED_KEY) or Setting(key=VERIFIED_KEY)
            row.value, row.updated_at = {**kept, **passed}, utcnow()
            s.add(row)
        update_setting(self.factory, VERIFY_KEY, **result)
        self._note_offloaded()
        log.info("backup verification: %s", "ok" if result["ok"] else result)
        return result

    # ------------------------------------------------ originals back from the archives
    def refill(self) -> dict:
        """Bring the originals of mails back from the archives of the mailboxes – after a full
        backup was read into a new installation, or when the data folder was lost. Only mails
        the database knows and whose original is missing are taken; every one is compared with
        its checksum before it is stored. Archives that lie only in the cloud are skipped and
        named: the run can be repeated as often as needed."""
        started = self.clock()
        self.refresh()
        result = {"at": started.isoformat(), "running": True, "ok": False, "restored": 0, "differs": 0,
                  "archives": 0, "of": 0, "skipped": [], "failed": {}, "missing": None, "error": None}
        update_setting(self.factory, REFILL_KEY, **result)
        try:
            self._refill(result)
            result["ok"] = not result["failed"] and not result["differs"]
        except Exception as exc:
            log.exception("bringing originals back failed")
            result["error"] = str(exc)[:400] if isinstance(exc, RuntimeError) else describe(exc)[:400]
        result.update(running=False, finished_at=self.clock().isoformat())
        update_setting(self.factory, REFILL_KEY, **result)
        log.info("originals brought back: %s", {k: v for k, v in result.items() if k != "skipped"})
        return result

    def _writable(self) -> bool:
        try:
            self.store.root.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.store.root, prefix=".probe-")
            os.close(fd)
            os.unlink(tmp)
            return True
        except OSError:
            return False

    def _refill(self, result: dict) -> None:
        from .models import Account
        exe = seven_zip()
        if not self._writable():
            raise RuntimeError(RAW_READ_ONLY)
        default = self.bcfg.password()
        with tenancy.system(), self.factory() as s:
            # every mail that lies or lay in a mailbox, also one that is no longer set up
            # (an uploaded mail is in no archive: it is not looked for and not counted as missing)
            known = set(s.scalars(select(Message.sha256).where(Message.id.in_(select(Location.message_id)))))
            accounts = [(a.id, a.owner_id or tenancy.ADMIN_ID) for a in s.scalars(select(Account))]
        todo: list[tuple[str, Path, str]] = []
        for account_id, owner in sorted(accounts):
            folder = self.owner_root(owner) / dir_name(owner, account_id)
            if not folder.is_dir() or folder.is_symlink():
                continue
            password, _ = self.password_for(owner, default)
            todo += [(account_id, f, password) for f in sorted(folder.iterdir())
                     if ARCHIVE_RE.match(f.name) and f.is_file() and not f.is_symlink()]
        result["of"] = len(todo)
        work = self.store.root / ".refill"
        shutil.rmtree(work, ignore_errors=True)
        try:
            for account_id, archive, password in todo:
                label = f"{account_id}/{archive.name}"
                if not_local(archive):
                    result["skipped"].append(label)
                else:
                    try:
                        self._refill_archive(exe, archive, password, known, work, result)
                    except Exception as exc:
                        if not_local(archive):          # moved to the cloud meanwhile
                            result["skipped"].append(label)
                        else:
                            log.warning("[%s] %s: %s", account_id, archive.name, exc)
                            result["failed"][label] = str(exc)[:200]
                result["archives"] += 1
                update_setting(self.factory, REFILL_KEY, **result)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        result["missing"] = sum(1 for sha in known if not self.store.exists(sha))
        if result["missing"]:
            # what the archives did not hold may still lie on the mail server: the next sync of
            # every mailbox that is set up looks (sync.AccountSyncer._refetch)
            from .sync import refetch_ask
            refetch_ask(self.factory, [a.id for a in self.config.all_accounts], self.clock())

    def _refill_archive(self, exe: str, archive: Path, password: str, known: set[str], work: Path,
                        result: dict) -> None:
        manifest = list(csv.DictReader(io.StringIO(_extract(exe, archive, "manifest.csv", password).decode("utf-8"))))
        need: dict[str, str] = {}
        for m in manifest:
            sha, rel = m.get("sha256") or "", _uncell(m.get("path") or "")
            if sha in known and sha not in need and not self.store.exists(sha):
                need[sha] = rel
        if not need:
            return
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        try:
            names = work / ".names"
            names.write_text("".join(rel + "\n" for rel in need.values()), encoding="utf-8")
            out = work / "x"
            proc = subprocess.run([exe, "x", f"-o{out}", f"-i@{names}", "-scsUTF-8", "-bd", "-bso0", "-bsp0", "-y",
                                   "--", str(archive)], input=f"{password}\n", text=True, capture_output=True)
            if proc.returncode != 0:
                raise RuntimeError(f"7z: {proc.stderr.strip()[:300]}")
            for sha, rel in need.items():
                path = out / rel
                if not inside(out, rel) or not path.is_file() or path.is_symlink():
                    result["differs"] += 1
                    continue
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() != sha:     # never stored under a name it does not have
                    result["differs"] += 1
                    continue
                self.store.put(data)
                result["restored"] += 1
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _has_content(self, account_id: str) -> bool:
        """Is there anything to back up: a mail of the mailbox whose original is stored."""
        with self.factory() as s:
            periods = collect(s, account_id, self.clock())
        return any(self.store.path(e.sha256).exists() for entries in periods.values() for e in entries)

    def _run(self) -> dict:
        default = self.bcfg.password()
        now = self.clock()
        self.target.mkdir(parents=True, exist_ok=True)
        stats = {"written": 0, "unchanged": 0, "removed": 0, "messages": 0, "failed": {}, "warnings": []}
        readmes = {self.target: write_readme(self.target)}
        for acc in self.config.all_accounts:
            if not acc.include_in_backup:
                continue
            try:   # one broken mailbox (folder not writable, …) does not stop the others
                root = self.owner_root(acc.owner_id)
                if root not in readmes:
                    root.mkdir(parents=True, exist_ok=True)
                    readmes[root] = write_readme(root)
                password, tag = self.password_for(acc.owner_id, default)
                self._run_account(acc.id, password, now, stats, root / dir_name(acc.owner_id, acc.id), tag)
            except Exception as exc:
                log.exception("[%s] backup failed", acc.id)
                stats["failed"][acc.id] = describe(exc)[:300]
        try:
            self._run_contacts(default, now, stats, readmes)
        except Exception as exc:
            log.exception("backup of the address books failed")
            stats["failed"][CONTACTS_DIR] = describe(exc)[:300]
        try:
            self._run_full(now, stats)
        except Exception as exc:
            from . import fullbackup
            log.exception("full backup of the installation failed")
            stats["failed"][fullbackup.DIR] = describe(exc)[:300] if not isinstance(
                exc, fullbackup.FullBackupError) else str(exc)[:300]
        stats["warnings"] = sorted({w for w in readmes.values() if w})
        log.info("backup done: %s", stats)
        return stats

    def full_dir(self) -> Path:
        from . import fullbackup
        return Path(self.config.backup.target_dir) / fullbackup.DIR

    def _run_full(self, now: datetime, stats: dict) -> None:
        """The full backup of the installation (fullbackup.py), if an admin switched it on."""
        from . import fullbackup
        from .db import plain_engine
        bcfg = self.config.backup
        if not bcfg.full:
            return
        password = bcfg.full_password()
        if not password:
            stats["failed"][fullbackup.DIR] = fullbackup.NO_PASSWORD
            return
        folder = self.full_dir()
        engine = plain_engine(self.factory.kw["bind"].url)
        try:
            archive, header = fullbackup.write(engine, folder, password, bcfg.compression_level,
                                               self.config.data_dir, now)
        finally:
            engine.dispose()
        stats["written"] += 1
        stats["removed"] += fullbackup.thin_out(folder, now.astimezone().date(), bcfg.full_keep_days,
                                                bcfg.full_keep_weeks, bcfg.full_keep_months)
        stats["full"] = {"file": archive.name, "size": header["archive_size"], "at": now.isoformat(),
                         "revision": header["revision"], "app_version": header["app_version"]}
        update_setting(self.factory, fullbackup.STATUS_KEY, last=stats["full"],
                       count=len(fullbackup.archives(folder)))

    def purge_full(self) -> int:
        from . import fullbackup
        gone = fullbackup.remove_all(self.full_dir())
        update_setting(self.factory, fullbackup.STATUS_KEY, last=None, count=0, check=None)
        log.info("%s full backups removed", gone)
        return gone

    def restore_test(self) -> dict:
        """The newest full backup is read in for real, into a place of its own that is removed
        again (fullrestore.restore_test). The result goes to the status page."""
        from . import fullbackup, fullrestore
        self.refresh()
        bcfg = self.config.backup
        entry = {"at": self.clock().isoformat(), "running": True, "ok": False, "error": None, "archive": None}
        update_setting(self.factory, fullbackup.STATUS_KEY, restore_test=entry)
        try:
            found = [p for p in fullbackup.archives(self.full_dir()) if not not_local(p)]
            password = bcfg.full_password()
            if not bcfg.full:
                entry["error"] = "Das Vollbackup der Installation ist ausgeschaltet"
            elif not password:
                entry["error"] = fullbackup.NO_PASSWORD
            elif not found:
                if fullbackup.archives(self.full_dir()):    # only in the cloud: not tested, not an error
                    entry.update(skipped=True, error=NOT_CHECKED)
                else:
                    entry["error"] = "Noch kein Vollbackup vorhanden"
            else:
                entry["archive"] = found[-1].name
                done = fullrestore.restore_test(self.factory.kw["bind"].url, found[-1], password, self.clock())
                entry.update(ok=True, rows=done["rows"], tables=done["tables"], seconds=done["seconds"],
                             revision=done["revision"], from_revision=done["from_revision"])
        except Exception as exc:
            log.exception("restore test of the full backup failed")
            entry["error"] = str(exc)[:400] if isinstance(exc, fullbackup.FullBackupError) else describe(exc)[:400]
        entry["running"] = False
        update_setting(self.factory, fullbackup.STATUS_KEY, restore_test=entry)
        return entry

    def _verify_contacts(self, result: dict, default: str, exe: str) -> None:
        """The newest archive of every address book: tested completely, and both files in it
        are read – the vCard file and the app's own export."""
        from . import vcard
        books: list[dict] = []
        result["contacts"] = books
        with self.factory() as s:       # settings belong to the installation, not to a user
            keys = sorted(s.scalars(select(Setting.key).where(Setting.key.like(CONTACTS_STATE + "%"))))
        for key in keys:
            try:
                owner = int(key[len(CONTACTS_STATE):])
            except ValueError:
                continue
            try:
                root = self.owner_root(owner)
            except Exception:           # the user is gone: nothing of theirs is written any more
                continue
            entry = {"owner": owner, "folder": root.name if owner != tenancy.ADMIN_ID else "",
                     "archive": None, "cards": 0, "ok": False, "error": None}
            found = sorted((root / CONTACTS_DIR).glob("*.7z"))
            if not found:
                entry["error"] = "Kein Archiv im Zielordner gefunden"
            elif not_local(found[-1]):
                entry.update(archive=found[-1].name, skipped=True, error=NOT_CHECKED)
                result["skipped"] += 1
                books.append(entry)
                continue
            else:
                archive = found[-1]
                entry["archive"] = archive.name
                try:
                    password, _ = self.password_for(owner, default)
                    test = subprocess.run([exe, "t", "-bd", "-bso0", "-bsp0", "--", str(archive)],
                                          input=f"{password}\n", text=True, capture_output=True)
                    if test.returncode != 0:
                        raise RuntimeError(f"Archivtest fehlgeschlagen: {test.stderr.strip()[:300]}")
                    data = json.loads(_extract(exe, archive, "contacts.json", password).decode("utf-8"))
                    if not isinstance(data, dict):
                        raise RuntimeError("contacts.json: unerwarteter Inhalt")
                    cards = vcard.decode(_extract(exe, archive, "contacts.vcf", password))
                    entry["cards"] = sum(1 for ln in cards.splitlines() if ln.strip().upper() == "BEGIN:VCARD")
                    listed = data.get("contacts")
                    if isinstance(listed, list) and len(listed) != entry["cards"]:
                        raise RuntimeError("contacts.vcf und contacts.json enthalten nicht gleich viele Kontakte")
                    entry["ok"] = True
                    result["checked"] += 1
                except Exception as exc:
                    if not_local(archive):
                        entry.update(skipped=True, error=NOT_CHECKED)
                        result["skipped"] += 1
                        books.append(entry)
                        continue
                    entry["error"] = str(exc)[:400]
            if not entry["ok"]:
                result["ok"] = False
            books.append(entry)

    def after_run(self) -> None:
        """What follows a scheduled run by itself, each part if it is switched on: the check of
        what was written, then the restore test of the newest full backup."""
        self.refresh()
        bcfg = self.config.backup
        if bcfg.check_after_run:
            try:
                self.verify()
            except Exception:
                log.exception("check after the backup run failed")
                update_setting(self.factory, VERIFY_KEY, at=self.clock().isoformat(), ok=False, accounts=[],
                               contacts=[], checked=0, skipped=0, error="Die Prüfung konnte nicht laufen")
        if bcfg.full and bcfg.restore_test_after_run:
            self.restore_test()         # catches its own errors and notes them

    def _verify_full(self, result: dict) -> None:
        """The newest full backup: readable, complete, unchanged (fullbackup.check). Not a restore test."""
        from . import fullbackup
        bcfg = self.config.backup
        if not bcfg.full:
            return
        entry = {"archive": None, "ok": False, "error": None, "files": 0}
        result["full"] = entry
        found = fullbackup.archives(self.full_dir())
        password = bcfg.full_password()
        if not password:
            entry["error"] = fullbackup.NO_PASSWORD
        elif not found:
            entry["error"] = "Noch kein Vollbackup vorhanden"
        elif not_local(found[-1]):
            entry.update(archive=found[-1].name, skipped=True, error=NOT_CHECKED)
            result["skipped"] += 1
            return
        else:
            entry["archive"] = found[-1].name
            try:
                checked = fullbackup.check(found[-1], password)
                entry.update(ok=True, files=checked["files"])
            except Exception as exc:
                entry["error"] = str(exc)[:400] if isinstance(exc, fullbackup.FullBackupError) else describe(exc)[:400]
        if not entry["ok"]:
            result["ok"] = False
        update_setting(self.factory, fullbackup.STATUS_KEY, check={"at": result["at"], **entry})

    def _run_contacts(self, default: str, now: datetime, stats: dict, readmes: dict) -> None:
        """The address book of every user: one archive per day on which something changed,
        with the contacts as a vCard file (for any program) and in the app's own format
        (with tags, expected authentication, domains and the trash)."""
        from .models import Contact, ContactTrash
        stats.setdefault("contacts", 0)
        with tenancy.system(), self.factory() as s:
            owners = sorted(set(s.scalars(select(Contact.owner_id).distinct()))
                            | set(s.scalars(select(ContactTrash.owner_id).distinct())))
        for owner in owners:
            try:        # one user's trouble (own password, folder) does not stop the others
                self._run_contacts_of(owner, default, now, stats, readmes)
            except Exception as exc:
                log.exception("backup of the address book of user %s failed", owner)
                stats["failed"][f"{CONTACTS_DIR} ({self.owner_root(owner).name})"] = describe(exc)[:300]

    def _run_contacts_of(self, owner: int, default: str, now: datetime, stats: dict, readmes: dict) -> None:
        from . import contactimport, transfer, vcard
        from .models import Contact, ContactPhoto, ContactTrash
        if True:
            with tenancy.as_user(owner), self.factory() as s:
                rows = list(s.scalars(select(Contact).order_by(Contact.id)))
                # the larger picture where the contact has one: reading the backup in gives both sizes back
                pictures = dict(s.execute(select(ContactPhoto.contact_id,
                                                 func.coalesce(ContactPhoto.large, ContactPhoto.data))).all())
                for c in rows:
                    c.extra        # noqa: B018  (deferred: loaded while the session is open)
                cards = vcard.dump([contactimport.as_card(c, ("image/jpeg", pictures[c.id]) if c.id in pictures else None)
                                    for c in rows]).encode("utf-8")
                own = transfer.export_data(s)
                own.pop("exported_at", None)            # the same book gives the same file
                gone = [{"name": t.name, "uid": t.uid, "deleted_at": t.deleted_at.isoformat(), "source": t.source,
                         "data": t.data} for t in s.scalars(select(ContactTrash).order_by(ContactTrash.id))]
            data = json.dumps(own, ensure_ascii=False, sort_keys=True, indent=1).encode("utf-8")
            trash_data = json.dumps({"format": "mail-analyzer-contact-trash", "version": 1, "trash": gone},
                                    ensure_ascii=False, sort_keys=True, indent=1).encode("utf-8")
            password, tag = self.password_for(owner, default)
            # an update of the app alone is no change of the address book
            same = json.dumps({k: v for k, v in own.items() if k != "app_version"}, ensure_ascii=False, sort_keys=True)
            digest = hashlib.sha256(cards + b"\0" + same.encode("utf-8") + b"\0" + trash_data + tag.encode()).hexdigest()
            key = f"{CONTACTS_STATE}{owner}"
            root = self.owner_root(owner)
            if root not in readmes:
                root.mkdir(parents=True, exist_ok=True)
                readmes[root] = write_readme(root)
            folder = root / CONTACTS_DIR
            target = folder / f"{now.astimezone().date().isoformat()}.7z"
            if (get_setting(self.factory, key) or {}).get("hash") == digest and any(folder.glob("*.7z")):
                stats["unchanged"] += 1
                return
            if not rows and not gone and not folder.exists():
                return
            write_archive({"contacts.vcf": cards, "contacts.json": data, "trash.json": trash_data}, target, password,
                          self.bcfg.compression_level)
            update_setting(self.factory, key, hash=digest, at=now.isoformat())
            stats["written"] += 1
            stats["contacts"] += len(rows)
            stats["removed"] += thin_out(folder, now.astimezone().date())

    def _run_account(self, account_id: str, password: str, now: datetime, stats: dict,
                     acc_dir: Path | None = None, tag: str = "") -> None:
        acc_dir = acc_dir or self.account_dir(account_id)
        acc_dir.mkdir(parents=True, exist_ok=True)
        with self.factory() as s:
            periods = collect(s, account_id, now)
            states = {b.period: b for b in s.scalars(
                select(BackupState).where(BackupState.account_id == account_id))}
            s.expunge_all()
        lost = 0
        for period, entries in list(periods.items()):
            # a message without raw file cannot be archived – leave it out of the manifest too
            # (the restore test would report it as "differs"); it comes back once the file is there
            present = [e for e in entries if self.store.path(e.sha256).exists()]
            gone = len(entries) - len(present)
            if gone:
                lost += gone
                log.warning("[%s] %s: the originals of %s of %s mails are missing in the app", account_id, period,
                            gone, len(entries))
                if (acc_dir / f"{period}.7z").exists():
                    # the archive may be the only place these mails still are (a data folder that
                    # was lost, a database read in from a backup): it is neither written anew
                    # without them nor removed
                    del periods[period]
                    stats["messages"] += len(entries)
                    stats["unchanged"] += 1
                    continue
            if present:
                periods[period] = present
            else:
                del periods[period]
        changed = False
        for period, entries in sorted(periods.items()):
            stats["messages"] += len(entries)
            digest = content_hash(entries)
            if tag:   # own password: fold it in (the column holds 64 characters)
                digest = hashlib.sha256((digest + tag).encode()).hexdigest()
            name = f"{period}.7z"
            state = states.get(period)
            if state and state.content_hash == digest and (acc_dir / name).exists():
                stats["unchanged"] += 1
                continue
            files: dict[str, bytes | Path] = {e.path: self.store.path(e.sha256) for e in entries}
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

        if lost:
            # while originals are missing nothing is tidied up: no archive goes, the index stays
            stats["failed"][account_id] = MISSING_ORIGINALS
            if (acc_dir / INDEX_NAME).exists():
                return
        else:
            # Remove archives that no longer belong to a period (e.g. month
            # archives of a year that has been consolidated).
            for f in acc_dir.iterdir():
                m = ARCHIVE_RE.match(f.name)
                if m and f.is_file() and f.stem not in periods:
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


def main(argv: list[str] | None = None) -> None:
    """Backup process: `--now` runs once; otherwise the scheduler, which follows
    changes made in the app (enable/disable, time, password) without restart."""
    parser = argparse.ArgumentParser(description="mail-analyzer encrypted backup")
    parser.add_argument("--now", action="store_true", help="run once immediately and exit")
    args = parser.parse_args(argv)
    logging.basicConfig(level=os.environ.get("MA_LOG_LEVEL", "INFO").upper(),
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    from .appconfig import Live
    try:
        file_config = load_config()
    except ConfigError as exc:
        log.error("%s", exc)
        raise SystemExit(2)
    engine = make_engine()
    init_db(engine)
    factory = make_session_factory(engine)
    live = Live(file_config, factory)
    config = live.get()
    if args.now:
        try:
            if not config.backup.enabled:
                raise ConfigError("backup is disabled")
            config.backup.password()
            seven_zip()
        except (ConfigError, RuntimeError) as exc:
            log.error("%s", exc)
            raise SystemExit(2)
        BackupRunner(config, factory, RawStore(config.raw_dir)).run()
        return
    from .worker import Supervisor
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    if not config.backup.enabled:
        log.info("backup is disabled – waiting until it is enabled in the app or config.yaml")
    threads = Supervisor(live, factory, RawStore(config.raw_dir), stop, services=False, backup=True).start()
    stop.wait()
    for t in threads:
        t.join(timeout=60)


def _settled(runner: BackupRunner) -> bool:
    if runner.settled is None:
        return True
    try:
        return bool(runner.settled())
    except Exception:
        log.exception("could not tell whether the configuration is current")
        return True


def serve(runner: BackupRunner, run_at: str, stop: threading.Event, run_now: bool = False,
          poll: float | None = None, keep_request: bool = False) -> None:
    """Scheduled runs plus on-demand runs/verifications requested in the web UI."""
    factory = runner.factory
    for left in Path(tempfile.gettempdir()).glob("ma-full-*"):      # the export of a run that was cut off:
        shutil.rmtree(left, ignore_errors=True)                     # the database in plain files (SR8b J8-09)
    if not keep_request:        # started anew because a setting changed: what was asked for since stays
        take_request(factory)  # drop requests from before this start
    nxt = next_run(datetime.now().astimezone(), run_at)
    last_beat = float("-inf")   # monotonic() counts from boot – may be < 60 on a fresh machine
    log.info("next backup at %s", nxt.isoformat(timespec="minutes"))
    while not stop.is_set():
        try:
            for account_id, owner_id in take_purges(factory):
                runner.purge(account_id, owner_id)
        except Exception:
            log.exception("removing backup archives failed")
        try:
            from . import fullbackup
            with session_scope(factory) as s:
                row = s.get(Setting, fullbackup.PURGE_KEY)
                wanted = row is not None
                if wanted:
                    s.delete(row)
            runner.refresh()
            if wanted and not runner.config.backup.full:      # switched on again meanwhile: they stay
                runner.purge_full()
        except Exception:
            log.exception("removing the full backups failed")
        if run_now:
            kind = "run"
        elif _settled(runner):
            kind = take_request(factory)
        else:                   # a setting was just changed: the run asked for after it waits a moment,
            kind = None         # so that it does not work with the settings from before (SR8b J8-08)
        run_now = False
        scheduled = kind is None and datetime.now().astimezone() >= nxt
        if scheduled:
            kind = "run"
        if kind:
            try:
                {"run": runner.run, "verify": runner.verify, "refill": runner.refill,
                 "restoretest": runner.restore_test}[kind]()
            except Exception:
                log.exception("backup %s failed", kind)
            if scheduled:               # also after a run that failed: what is there is checked
                try:
                    runner.after_run()
                except Exception:
                    log.exception("checks after the backup run failed")
            if datetime.now().astimezone() >= nxt:
                nxt = next_run(datetime.now().astimezone(), run_at)
                log.info("next backup at %s", nxt.isoformat(timespec="minutes"))
            last_beat = float("-inf")
        if time.monotonic() - last_beat >= HEARTBEAT_SECONDS:
            update_setting(factory, STATUS_KEY, heartbeat_at=utcnow().isoformat(),
                           next_run_at=nxt.isoformat())
            last_beat = time.monotonic()
        stop.wait(POLL_SECONDS if poll is None else poll)


if __name__ == "__main__":
    main()
