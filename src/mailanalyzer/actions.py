"""Write actions on IMAP servers: archive, spam, trash, move, flags – with undo.

Only accounts with ``mode: read_write`` are touched. Every action is
recorded in the ``action`` table (audit log) and in the message history.

Safety rules:

* Before acting, the message at the stored UID is re-checked on the server:
  UIDVALIDITY must match and the complete header block must be byte-identical
  to the archived copy (Message-ID, Received chain, signatures …). If another
  client moved it in the meantime, the action fails instead of touching a
  different message. (RFC822.SIZE is not used – some servers report it wrongly.)
  Gmail serves the header block of some (mostly old) mails changed – blanks at
  line ends dropped, a blank added after the colon, 8-bit bytes as U+FFFD, even
  header lines that are not in the mail. Then the whole mail is fetched and
  must be byte for byte the archived copy (SHA-256); the header comparison is
  never loosened.
* MOVE (RFC 6851) is used when available. The fallback COPY + \\Deleted +
  UID EXPUNGE requires UIDPLUS; a plain EXPUNGE could remove other messages
  that another client marked \\Deleted, so without UIDPLUS we refuse.
* "trash" moves to the trash folder. Only emptying the trash (trash.py) deletes for good, and
  only mails whose complete original is stored in the app.
"""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Iterator

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .config import AccountConfig, AppConfig
from .db import session_scope
from .models import (Account, Action, Event, Folder, Location, Message, MessageUserState, Setting, state_of,
                     utcnow)
from .storage import RawStore, sha256_hex


def friendly_error(exc: BaseException) -> str:
    """A short message for the UI instead of the raw exception text (the log keeps the details)."""
    import socket
    import ssl
    from imapclient.exceptions import LoginError
    if isinstance(exc, LoginError):
        return "Anmeldung am Mailserver fehlgeschlagen"
    if isinstance(exc, ssl.SSLError):
        return "TLS-Verbindung zum Mailserver fehlgeschlagen"
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "Mailserver antwortet nicht (Zeitüberschreitung)"
    if isinstance(exc, OSError):
        return "Mailserver nicht erreichbar"
    text = exc.args[0] if exc.args else ""
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", str(text)).strip()
    if not text:
        return "Mailserver-Aktion fehlgeschlagen"
    return "Mailserver meldet: " + text[:200]

log = logging.getLogger(__name__)

MOVE_PURPOSES = {"archive": "\\Archive", "junk": "\\Junk", "trash": "\\Trash", "move": None}
FLAG_PURPOSES = {
    "seen": ("add_flag", "\\Seen"), "unseen": ("remove_flag", "\\Seen"),
    "flag": ("add_flag", "\\Flagged"), "unflag": ("remove_flag", "\\Flagged"),
    # set after replying / forwarding from the app (Apple Mail shows the arrow)
    "answered": ("add_flag", "\\Answered"), "forwarded": ("add_flag", "$Forwarded"),
    "unanswered": ("remove_flag", "\\Answered"), "unforwarded": ("remove_flag", "$Forwarded"),   # their undo
}
PURPOSE_LABELS = {"archive": "Archiviert", "junk": "Als Spam markiert", "trash": "In den Papierkorb",
                  "move": "Verschoben", "undo": "Rückgängig gemacht", "seen": "Als gelesen markiert",
                  "unseen": "Als ungelesen markiert", "flag": "Markiert", "unflag": "Markierung entfernt",
                  "answered": "Beantwortet", "forwarded": "Weitergeleitet",
                  "unanswered": "Beantwortet entfernt", "unforwarded": "Weitergeleitet entfernt"}
_COPYUID = re.compile(rb"COPYUID\s+(\d+)\s+([\d:,]+)\s+([\d:,]+)", re.I)
_COPYUID_DATA = re.compile(rb"^\s*(?:COPYUID\s+)?(\d+)\s+([\d:,]+)\s+([\d:,]+)", re.I)
REINDEXED = "Ordner wurde auf dem Server neu indiziert (UIDVALIDITY)"
GONE = "Mail nicht mehr unter dieser UID – wurde sie woanders verschoben?"
NOT_DELETED = "Der Mailserver hat die Mail nicht gelöscht"
NO_UIDPLUS = "Der Mailserver kann einzelne Mails nicht gezielt löschen (UIDPLUS fehlt) – nichts gelöscht"
MISMATCH = "Mail auf dem Server passt nicht zur Mail in der App – abgebrochen"
FULL_CHECK_BYTES = 20 * 1024 * 1024   # whole mails fetched per round trip for the content check

_HEADER_END = re.compile(rb"\r?\n\r?\n")


def header_block(raw: bytes) -> bytes:
    """Header section, line endings normalised, without the blank line."""
    m = _HEADER_END.search(raw)
    head = raw[: m.start()] if m else raw
    return head.replace(b"\r\n", b"\n").rstrip()


def same_headers(a: bytes, b: bytes) -> bool:
    """Same header section, ignoring how lines are folded and spaced: Gmail
    returns ``BODY[HEADER]`` re-folded, while ``BODY[]`` keeps the original."""
    def norm(head: bytes) -> bytes:
        head = re.sub(rb"\n[ \t]+", b" ", header_block(head))
        return re.sub(rb"[ \t]+", b" ", head).strip()
    return norm(a) == norm(b)


SPECIAL_PREFIX = "special:"  # Setting key special:<account>:<purpose> → {"name": folder}

# Folder names (last path segment, case-insensitive) used when the server sets
# no SPECIAL-USE flag – typical for folders created by hand.
FOLDER_NAME_HINTS = {
    "archive": {"archive", "archiv", "archives", "archived", "archivio", "archivo", "archief"},
    "junk": {"junk", "spam", "junk e-mail", "junk-e-mail", "junk email", "junk mail", "bulk mail",
             "unerwünscht", "werbung"},
    "trash": {"trash", "papierkorb", "deleted items", "deleted messages", "gelöscht",
              "gelöschte objekte", "gelöschte elemente", "bin"},
}


def _leaf(folder: Folder) -> str:
    if folder.delimiter and folder.delimiter in folder.name:
        return folder.name.rsplit(folder.delimiter, 1)[1]
    return folder.name


def _is_gmail(acc: AccountConfig) -> bool:
    host = (acc.host or "").lower()
    return acc.preset == "gmail" or host.endswith(("gmail.com", "googlemail.com"))


def _with_personal_prefix(client, name: str) -> str:
    """Some servers only allow folders below a prefix such as "INBOX."."""
    try:
        personal = client.namespace().personal or []
    except Exception:
        return name
    if not personal:
        return name
    prefix = personal[0][0]
    prefix = prefix.decode() if isinstance(prefix, bytes) else (prefix or "")
    if prefix and not name.startswith(prefix):
        return prefix + name
    return name


class ActionError(Exception):
    pass


class FolderNotEmpty(ActionError):
    def __init__(self, count: int, gmail: bool):
        super().__init__(f"Der Ordner enthält noch {count} Mail(s)")
        self.count, self.gmail = count, gmail


class MissingFolder(ActionError):
    """No archive/junk/trash folder – the UI offers to create one."""

    LABELS = {"archive": "Archiv", "junk": "Spam", "trash": "Papierkorb"}

    def __init__(self, account_id: str, purpose: str):
        self.account_id, self.purpose = account_id, purpose
        super().__init__(f"Kein {self.LABELS[purpose]}-Ordner gefunden – in config.yaml unter "
                         f"special_folders.{purpose} festlegen oder in der App anlegen")


def expand_uid_set(text: str) -> list[int]:
    out: list[int] = []
    for part in text.split(","):
        if ":" in part:
            a, b = (int(x) for x in part.split(":"))
            out.extend(range(a, b + 1) if a <= b else range(a, b - 1, -1))
        elif part:
            out.append(int(part))
    return out


def parse_copyuid(*responses, codes=()) -> tuple[int | None, dict[int, int]]:
    """Find COPYUID in any of the given responses → (uidvalidity, {src: dst}).
    ``codes``: what imaplib keeps of ``* OK [COPYUID v src dst]`` – the data
    without the word COPYUID; MOVE answers this way (RFC 6851, SR4 C-06)."""
    candidates = [(r, _COPYUID.search) for resp in responses
                  for r in (resp if isinstance(resp, (list, tuple)) else [resp])]
    candidates += [(r, _COPYUID_DATA.match) for r in reversed(list(codes))]
    for item, find in candidates:
        data = item if isinstance(item, bytes) else str(item).encode()
        m = find(data)
        if m:
            src = expand_uid_set(m.group(2).decode())
            dst = expand_uid_set(m.group(3).decode())
            if len(src) == len(dst):
                return int(m.group(1)), dict(zip(src, dst))
    return None, {}


# ------------------------------------------------------------------ IMAP pool
class ImapPool:
    """One cached, writable IMAP connection per account (separate from the
    read-only sync connection), serialised by a lock."""

    def __init__(self, connect: Callable[[AccountConfig], object], idle_timeout: int = 300):
        self._connect = connect
        self.idle_timeout = idle_timeout
        self._clients: dict[str, tuple[object, float]] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _lock(self, account_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(account_id, threading.Lock())

    def forget_all(self) -> None:
        """Drop cached connections (after a configuration change: new password,
        server or removed account). Busy sessions are closed when they finish."""
        with self._guard:
            clients, self._clients = self._clients, {}
        for client, _ in clients.values():
            _logout(client)

    @contextmanager
    def session(self, cfg: AccountConfig) -> Iterator[object]:
        with self._lock(cfg.id):
            client, last = self._clients.pop(cfg.id, (None, 0.0))
            if client is not None and time.monotonic() - last > self.idle_timeout:
                _logout(client)
                client = None
            if client is not None:
                try:
                    client.noop()
                except Exception:
                    _logout(client)
                    client = None
            if client is None:
                client = self._connect(cfg)
            try:
                yield client
            except Exception:
                _logout(client)  # unknown state – don't reuse
                raise
            self._clients[cfg.id] = (client, time.monotonic())


def _logout(client) -> None:
    try:
        client.logout()
    except Exception:
        pass


# --------------------------------------------------------------------- service
@dataclass
class Result:
    batch_id: str
    purpose: str
    done: list[int] = field(default_factory=list)        # message ids
    failed: list[dict] = field(default_factory=list)     # {message_id, error}
    target: str | None = None

    def as_dict(self) -> dict:
        return {"batch_id": self.batch_id, "purpose": self.purpose, "done": self.done,
                "failed": self.failed, "target": self.target,
                "label": PURPOSE_LABELS.get(self.purpose, self.purpose),
                "undoable": bool(self.done) and self.purpose != "undo"}


class ActionService:
    def __init__(self, config: AppConfig, factory: sessionmaker[Session], pool: ImapPool,
                 store: RawStore, clock: Callable[[], datetime] = utcnow):
        self.config = config
        self.factory = factory
        self.pool = pool
        self.store = store
        self.clock = clock
        from .restore import Restorer
        from .trash import TrashJobs
        self.restorer = Restorer(self)
        self.trash = TrashJobs(self)

    # ---------------------------------------------------------------- helpers
    def writable(self, account_id: str) -> bool:
        acc = self.config.account(account_id)
        return bool(acc and acc.enabled and acc.mode == "read_write")

    def target_folder(self, s: Session, account_id: str, purpose: str) -> str:
        """Target folder for archive/junk/trash. Order: config.yaml, folder created
        or chosen in the app, SPECIAL-USE flag, Gmail's "All Mail" for archive,
        then a folder with a well-known name (many servers don't flag folders
        that were created by hand)."""
        acc = self.config.account(account_id)
        if acc and purpose in acc.special_folders:
            return acc.special_folders[purpose]  # type: ignore[index]
        folders = list(s.scalars(select(Folder).where(Folder.account_id == account_id,
                                                      Folder.removed_at.is_(None),
                                                      Folder.selectable.is_(True))))
        by_name = {f.name: f for f in folders}
        chosen = s.get(Setting, SPECIAL_PREFIX + account_id + ":" + purpose)
        if chosen and chosen.value and chosen.value.get("name") in by_name:
            return chosen.value["name"]
        flag = MOVE_PURPOSES[purpose]
        flagged = sorted(f.name for f in folders if f.special_use == flag)
        if flagged:
            return flagged[0]
        if purpose == "archive" and acc and _is_gmail(acc):
            all_mail = sorted(f.name for f in folders if f.special_use == "\\All")
            if all_mail:
                return all_mail[0]  # Gmail: archiving = removing the INBOX label
        hints = FOLDER_NAME_HINTS[purpose]
        named = [f.name for f in folders if _leaf(f).casefold() in hints]
        if named:
            return min(named, key=lambda n: (len(n), n))  # prefer top level
        raise MissingFolder(account_id, purpose)

    def create_special_folder(self, account_id: str, purpose: str, name: str,
                              existing: bool = False) -> str:
        """Create the archive/junk/trash folder on the server (after the user
        confirmed it in the UI) and remember it as the target. existing=True:
        use a folder the user picked from the server's list as it is."""
        if purpose not in FOLDER_NAME_HINTS:
            raise ActionError(f"Unbekannter Ordnertyp: {purpose}")
        if not self.writable(account_id):
            raise ActionError(f"Konto {account_id} ist nur lesend (mode: read_only)")
        name = str(name).strip() if existing else " ".join(str(name).split())
        if existing:
            if not name or len(name) > 200 or any(ord(c) < 32 for c in name) or name.upper() == "INBOX":
                raise ActionError("Ungültiger Ordnername")
        else:
            name = self._leaf_name(name)
        cfg = self.config.account(account_id)
        with self.pool.session(cfg) as client:
            full = name if existing else _with_personal_prefix(client, name)
            if existing and not client.folder_exists(full):
                raise ActionError(f"Ordner {full} gibt es auf dem Server nicht")
            if not client.folder_exists(full):
                client.create_folder(full)
                log.info("[%s] created folder %r for %s", account_id, full, purpose)
            try:
                client.subscribe_folder(full)
            except Exception:  # not every server supports/needs subscriptions
                pass
            delim = None
            for _flags, d, n in client.list_folders("", full):
                delim = (d.decode() if isinstance(d, bytes) else d) if d else None
        with session_scope(self.factory) as s:
            f = s.scalar(select(Folder).where(Folder.account_id == account_id, Folder.name == full))
            if f is None:
                s.add(Folder(account_id=account_id, name=full, delimiter=delim, selectable=True))
            else:
                f.removed_at = None
            key = SPECIAL_PREFIX + account_id + ":" + purpose
            row = s.get(Setting, key) or Setting(key=key)
            row.value, row.updated_at = {"name": full}, self.clock()
            s.add(row)
        return full

    # ------------------------------------------------------ folder management
    def _leaf_name(self, name: str) -> str:
        """A new folder name: no control characters (DEL included) and none of
        the IMAP wildcards and quoting characters – ``*``, ``%`` and ``"`` break
        listing and syncing on some servers."""
        import unicodedata
        name = " ".join(str(name or "").split())
        # invisible and direction characters too: "Bidi\u202eevil" would be shown reversed (SR4 C-10)
        if not name or len(name) > 200 or name.upper() == "INBOX" \
                or any(ord(c) < 32 or ord(c) == 127 or c in '*%"\\' or unicodedata.category(c) == "Cf"
                       for c in name):
            raise ActionError("Ungültiger Ordnername (nicht erlaubt: Steuerzeichen, * % \" \\)")
        return name

    def _editable(self, s: Session, folder: Folder) -> AccountConfig:
        """The folder may be renamed/deleted: writable account, no system folder."""
        from .folderroles import folder_roles
        if folder is None or folder.removed_at is not None:
            raise ActionError("Ordner nicht gefunden")
        if not self.writable(folder.account_id):
            raise ActionError(f"Konto {folder.account_id} ist nur lesend (mode: read_only)")
        acc = self.config.account(folder.account_id)
        siblings = list(s.scalars(select(Folder).where(Folder.account_id == folder.account_id,
                                                       Folder.removed_at.is_(None))))
        if folder_roles(s, folder.account_id, siblings, acc).get(folder.id) or folder.special_use:
            raise ActionError("Systemordner (Posteingang, Gesendet, Archiv, Spam, Papierkorb …) "
                              "lassen sich nicht umbenennen oder löschen")
        return acc

    def create_folder(self, account_id: str, name: str, parent_id: int | None = None) -> str:
        """New folder on the server – top level or below ``parent_id`` – subscribed."""
        if not self.writable(account_id):
            raise ActionError(f"Konto {account_id} ist nur lesend (mode: read_only)")
        leaf = self._leaf_name(name)
        cfg = self.config.account(account_id)
        with self.factory() as s:
            parent = s.get(Folder, parent_id) if parent_id else None
            if parent_id and (parent is None or parent.account_id != account_id or parent.removed_at):
                raise ActionError("Übergeordneter Ordner nicht gefunden")
            pname, pdelim = (parent.name, parent.delimiter) if parent else (None, None)
        with self.pool.session(cfg) as client:
            delim = pdelim
            if not delim:
                for _f, d, _n in client.list_folders("", "INBOX"):
                    delim = (d.decode() if isinstance(d, bytes) else d) if d else None
            if delim and delim in leaf:
                raise ActionError(f"Der Name darf kein „{delim}“ enthalten")
            full = f"{pname}{delim}{leaf}" if pname and delim else (pname + "/" + leaf if pname else
                                                                   _with_personal_prefix(client, leaf))
            if client.folder_exists(full):
                raise ActionError(f"Ordner {full} gibt es schon")
            client.create_folder(full)
            try:
                client.subscribe_folder(full)
            except Exception:  # not every server supports/needs subscriptions
                pass
        log.info("[%s] created folder %r", account_id, full)
        with session_scope(self.factory) as s:
            f = s.scalar(select(Folder).where(Folder.account_id == account_id, Folder.name == full))
            if f is None:
                s.add(Folder(account_id=account_id, name=full, delimiter=delim, selectable=True))
            else:
                f.removed_at = None
        return full

    def rename_folder(self, folder_id: int, name: str) -> str:
        """Rename on the server; sub-folders move along. The app keeps the
        folder (history, locations) under its new name."""
        leaf = self._leaf_name(name)
        with self.factory() as s:
            folder = s.get(Folder, folder_id)
            acc = self._editable(s, folder)
            old, delim, account_id = folder.name, folder.delimiter, folder.account_id
        if delim and delim in leaf:
            raise ActionError(f"Der Name darf kein „{delim}“ enthalten")
        new = (old.rsplit(delim, 1)[0] + delim + leaf) if delim and delim in old else leaf
        if new == old:
            return old
        with self.pool.session(acc) as client:
            if client.folder_exists(new):
                raise ActionError(f"Ordner {new} gibt es schon")
            client.rename_folder(old, new)
            try:
                client.subscribe_folder(new)
            except Exception:
                pass
        log.info("[%s] renamed folder %r to %r", account_id, old, new)
        with session_scope(self.factory) as s:
            prefix = old + (delim or "\0")
            for f in s.scalars(select(Folder).where(Folder.account_id == account_id)):
                if f.name == old:
                    f.name = new
                elif delim and f.name.startswith(prefix):
                    f.name = new + delim + f.name[len(prefix):]
            for row in s.scalars(select(Setting).where(Setting.key.like(SPECIAL_PREFIX + account_id + ":%"))):
                if isinstance(row.value, dict) and row.value.get("name") == old:
                    row.value = {**row.value, "name": new}
        return new

    def delete_folder(self, folder_id: int, mode: str = "") -> dict:
        """Delete a folder on the server. Only an empty one – unless ``mode`` is
        "trash" (move its mails to the trash first) or, on Gmail, "keep" (only
        the label goes, the mails stay in All Mail)."""
        with self.factory() as s:
            folder = s.get(Folder, folder_id)
            acc = self._editable(s, folder)
            name, delim, account_id = folder.name, folder.delimiter, folder.account_id
            children = [f.name for f in s.scalars(select(Folder).where(
                Folder.account_id == account_id, Folder.removed_at.is_(None))) if delim and
                f.name.startswith(name + delim)]
            if children:
                raise ActionError("Der Ordner hat Unterordner – bitte diese zuerst löschen oder verschieben")
            trash = self.target_folder(s, account_id, "trash") if mode == "trash" else None
        gmail = _is_gmail(acc)
        with self.pool.session(acc) as client:
            info = client.select_folder(name, readonly=mode != "trash")
            count = int(info.get(b"EXISTS", 0))
            if count and mode == "keep" and gmail:
                pass
            elif count and mode == "trash":
                uids = client.search(["ALL"])
                if b"MOVE" in client.capabilities():
                    client.move(uids, trash)
                else:
                    client.copy(uids, trash)
                    client.add_flags(uids, [b"\\Deleted"])
                    client.uid_expunge(uids)
            elif count:
                raise FolderNotEmpty(count, gmail)
            client.select_folder("INBOX", readonly=True)   # never delete the selected folder
            client.delete_folder(name)
        log.info("[%s] deleted folder %r (%s mails, mode %r)", account_id, name, count, mode)
        now = self.clock()
        with session_scope(self.factory) as s:
            f = s.get(Folder, folder_id)
            f.removed_at = now
            for loc in s.scalars(select(Location).where(Location.folder_id == folder_id,
                                                        Location.removed_at.is_(None))):
                loc.missing_since = loc.missing_since or now   # resolved by the next sync (moved/deleted)
        return {"name": name, "moved": count if mode == "trash" else 0, "trash": trash}

    def resolve(self, s: Session, message_id: int, location_id: int | None) -> Location:
        """The location to act on: the given one, else the best active one in a
        writable account (INBOX first)."""
        if location_id:
            loc = s.get(Location, location_id)
            if loc is None or loc.message_id != message_id or loc.removed_at is not None:
                raise ActionError("Mail liegt nicht mehr in diesem Ordner")
            return loc
        locs = [l for l in s.scalars(select(Location).where(Location.message_id == message_id,
                                                            Location.removed_at.is_(None)))
                if self.writable(l.folder.account_id)]
        if not locs:
            raise ActionError("Mail liegt in keinem Postfach mit Schreibzugriff")
        locs.sort(key=lambda l: (l.folder.special_use != "INBOX", l.id))
        return locs[0]

    # ---------------------------------------------------------------- perform
    def perform(self, purpose: str, items: list[tuple[int, int | None]],
                target: str | None = None, undo_of: dict[int, int] | None = None) -> Result:
        """items: [(message_id, location_id or None)]. undo_of: {message_id: action_id}."""
        if purpose not in MOVE_PURPOSES and purpose not in FLAG_PURPOSES and purpose != "undo":
            raise ActionError(f"Unbekannte Aktion: {purpose}")
        result = Result(batch_id=uuid.uuid4().hex, purpose=purpose)
        # 1) create pending actions, grouped by (account, folder)
        groups: dict[tuple[str, int], list[int]] = {}
        with session_scope(self.factory) as s:
            for message_id, location_id in items:
                try:
                    loc = self.resolve(s, message_id, location_id)
                    account_id = loc.folder.account_id
                    if not self.writable(account_id):
                        raise ActionError(f"Konto {account_id} ist nur lesend (mode: read_only)")
                    kind, flag, dest = "move", None, None
                    if purpose in FLAG_PURPOSES:
                        kind, flag = FLAG_PURPOSES[purpose]
                    else:
                        dest = target if purpose in ("move", "undo") else self.target_folder(s, account_id, purpose)
                        if not dest:
                            raise ActionError("Kein Zielordner angegeben")
                        if dest == loc.folder.name:
                            raise ActionError(f"Mail liegt bereits in {dest}")
                    act = Action(batch_id=result.batch_id, account_id=account_id, message_id=message_id,
                                 kind=kind, purpose=purpose, flag=flag, source_folder=loc.folder.name,
                                 source_uidvalidity=loc.uidvalidity, source_uid=loc.uid,
                                 target_folder=dest, status="pending",
                                 undo_of=(undo_of or {}).get(message_id), created_at=self.clock())
                    s.add(act)
                    s.flush()
                    groups.setdefault((account_id, loc.folder_id), []).append(act.id)
                    result.target = result.target or dest
                except MissingFolder as exc:
                    result.failed.append({"message_id": message_id, "location_id": location_id,
                                          "error": str(exc), "code": "missing_folder",
                                          "account": exc.account_id, "purpose": exc.purpose,
                                          "account_name": (self.config.account(exc.account_id).name
                                                           or exc.account_id)})
                except ActionError as exc:
                    result.failed.append({"message_id": message_id, "error": str(exc)})
        # 2) execute per account/folder on one connection
        for (account_id, folder_id), action_ids in groups.items():
            cfg = self.config.account(account_id)
            try:
                with self.pool.session(cfg) as client:
                    self._execute_group(client, folder_id, action_ids, result)
            except Exception as exc:
                log.warning("[%s] action failed: %s", account_id, exc)
                self._fail(action_ids, friendly_error(exc), result)
        return result

    def _fail(self, action_ids: list[int], error: str, result: Result) -> None:
        with session_scope(self.factory) as s:
            for aid in action_ids:
                act = s.get(Action, aid)
                if act.status == "pending":
                    act.status, act.error, act.finished_at = "failed", error, self.clock()
                    result.failed.append({"message_id": act.message_id, "error": error})

    def _execute_group(self, client, folder_id: int, action_ids: list[int], result: Result) -> None:
        with session_scope(self.factory) as s:
            folder = s.get(Folder, folder_id)
            acts = [s.get(Action, a) for a in action_ids]
            info = client.select_folder(folder.name, readonly=False)
            uidvalidity = int(info[b"UIDVALIDITY"])
            ok: list[Action] = []
            for act in acts:
                if act.source_uidvalidity != uidvalidity:
                    act.status, act.error = "failed", REINDEXED
            pending = [a for a in acts if a.status == "pending"]
            unsure: list[tuple[Action, Message]] = []
            if pending:
                check = client.fetch([a.source_uid for a in pending], [b"BODY.PEEK[HEADER]"])
                for act in pending:
                    msg = s.get(Message, act.message_id)
                    data = check.get(act.source_uid)
                    if data is None:
                        act.status, act.error = "failed", GONE
                        continue
                    server_head = next((v for k, v in data.items() if k.startswith(b"BODY[HEADER")), None)
                    try:
                        local_raw = self.store.get(msg.sha256)
                    except FileNotFoundError:
                        local_raw = None
                    if server_head is None or local_raw is None or (act.kind == "delete" and (
                            msg.truncated or sha256_hex(local_raw) != msg.sha256)):
                        act.status, act.error = "failed", MISMATCH
                    elif same_headers(server_head, local_raw):
                        ok.append(act)
                    else:
                        unsure.append((act, msg))
                ok += self._same_content(client, unsure)
            for act in acts:
                if act.status == "failed":
                    act.finished_at = self.clock()
                    result.failed.append({"message_id": act.message_id, "error": act.error})
            if not ok:
                return

            if ok[0].kind == "move":
                by_target: dict[str, list[Action]] = {}
                for a in ok:
                    by_target.setdefault(a.target_folder, []).append(a)
                for dest, group in by_target.items():
                    self._move(s, client, folder, dest, group, result)
            elif ok[0].kind == "delete":
                self._delete(s, client, folder, ok, result)
            else:
                uids = [a.source_uid for a in ok]
                flag = ok[0].flag.encode()
                if ok[0].kind == "add_flag":
                    client.add_flags(uids, [flag], silent=True)
                else:
                    client.remove_flags(uids, [flag], silent=True)
                now = self.clock()
                for a in ok:
                    loc = s.scalar(select(Location).where(Location.folder_id == folder.id,
                                                          Location.uidvalidity == a.source_uidvalidity,
                                                          Location.uid == a.source_uid))
                    if loc is not None:
                        flags = set(loc.flags.split())
                        (flags.add if a.kind == "add_flag" else flags.discard)(a.flag)
                        loc.flags = " ".join(sorted(flags))
                    a.status, a.finished_at = "done", now
                    s.add(Event(message_id=a.message_id, account_id=a.account_id, type="flags_changed",
                                folder_to=folder.name, created_at=now,
                                details={"action_id": a.id, "purpose": a.purpose, "by": "user"}))
                    result.done.append(a.message_id)

    def _same_content(self, client, unsure: list[tuple[Action, Message]]) -> list[Action]:
        """The header block did not match: the whole mail at the UID must be the archived
        copy byte for byte (its SHA-256 is the stored one). A copy with the headers only (a
        mail above max_message_mb) can never match, so it is not downloaded."""
        same: list[Action] = []
        chunk: list[tuple[Action, Message]] = []
        for n, (act, msg) in enumerate(unsure):
            if msg.truncated:
                act.status, act.error = "failed", MISMATCH
            else:
                chunk.append((act, msg))
            if chunk and (n == len(unsure) - 1 or sum(m.size or 0 for _, m in chunk) >= FULL_CHECK_BYTES):
                found = client.fetch([a.source_uid for a, _ in chunk], [b"BODY.PEEK[]"])
                for a, m in chunk:
                    body = (found.get(a.source_uid) or {}).get(b"BODY[]")
                    if body is not None and sha256_hex(body) == m.sha256:
                        same.append(a)
                    else:
                        a.status, a.error = "failed", MISMATCH
                chunk = []
        return same

    def _move(self, s: Session, client, folder: Folder, dest: str, acts: list[Action], result: Result) -> None:
        caps = {c.upper() for c in client.capabilities()}
        uids = [a.source_uid for a in acts]
        if b"MOVE" in caps:
            tagged = client.move(uids, dest)
        elif b"UIDPLUS" in caps:
            tagged = client.copy(uids, dest)
            client.add_flags(uids, [b"\\Deleted"], silent=True)
            client.uid_expunge(uids)
        else:
            raise ActionError("Server kann weder MOVE noch UID EXPUNGE – Verschieben nicht sicher möglich")
        untagged = getattr(getattr(client, "_imap", None), "untagged_responses", {}) or {}
        dst_validity, mapping = parse_copyuid(
            tagged, codes=untagged.pop("COPYUID", []) if isinstance(untagged, dict) else [])
        dest_folder = s.scalar(select(Folder).where(Folder.account_id == folder.account_id,
                                                    Folder.name == dest))
        now = self.clock()
        for a in acts:
            src = s.scalar(select(Location).where(Location.folder_id == folder.id,
                                                  Location.uidvalidity == a.source_uidvalidity,
                                                  Location.uid == a.source_uid))
            new_uid = mapping.get(a.source_uid)
            if src is not None:
                src.removed_at, src.missing_since = now, None
            if new_uid and dest_folder is not None and dst_validity:
                exists = s.scalar(select(Location).where(Location.folder_id == dest_folder.id,
                                                         Location.uidvalidity == dst_validity,
                                                         Location.uid == new_uid))
                if exists is None:
                    s.add(Location(message_id=a.message_id, folder_id=dest_folder.id,
                                   uidvalidity=dst_validity, uid=new_uid,
                                   flags=src.flags if src is not None else "",
                                   internaldate=src.internaldate if src is not None else None,
                                   first_seen_at=now, announced=True))
            a.result_uid = new_uid
            a.status, a.finished_at = "done", now
            gone = s.get(MessageUserState, (folder.account.owner_id, a.message_id))
            if gone is not None and gone.deleted_on_server_at is not None:
                gone.deleted_on_server_at = None
            s.add(Event(message_id=a.message_id, account_id=a.account_id, type="moved",
                        folder_from=folder.name, folder_to=dest, created_at=now,
                        details={"action_id": a.id, "purpose": a.purpose, "by": "user"}))
            result.done.append(a.message_id)

    def _delete(self, s: Session, client, folder: Folder, acts: list[Action], result: Result) -> None:
        """Delete these mails for good (trash.py). Recorded at once, not after the grace period of
        the sync, in the same words: "deleted" only if the user has the mail in no other folder."""
        if b"UIDPLUS" not in {c.upper() for c in client.capabilities()}:
            raise ActionError(NO_UIDPLUS)
        uids = [a.source_uid for a in acts]
        client.add_flags(uids, [b"\\Deleted"], silent=True)
        try:
            client.uid_expunge(uids)
        except Exception:
            try:      # not left marked: another program could remove them later
                client.remove_flags(uids, [b"\\Deleted"], silent=True)
            except Exception:
                log.warning("[%s] could not take back \\Deleted in %r", folder.account_id, folder.name)
            raise
        left = set(client.fetch(uids, [b"FLAGS"])) & set(uids)
        if left:
            client.remove_flags(sorted(left), [b"\\Deleted"], silent=True)
        now, owner = self.clock(), folder.account.owner_id
        own = set(s.scalars(select(Account.id).where(Account.owner_id == owner))) | {folder.account_id}
        for a in acts:
            a.finished_at = now
            if a.source_uid in left:
                a.status, a.error = "failed", NOT_DELETED
                result.failed.append({"message_id": a.message_id, "error": a.error})
                continue
            loc = s.scalar(select(Location).where(Location.folder_id == folder.id,
                                                  Location.uidvalidity == a.source_uidvalidity,
                                                  Location.uid == a.source_uid))
            if loc is not None:
                loc.removed_at, loc.missing_since, loc.announced = now, None, True
            a.status = "done"
            s.flush()
            elsewhere = list(s.scalars(select(Folder).join(Location, Location.folder_id == Folder.id).where(
                Location.message_id == a.message_id, Location.removed_at.is_(None), Folder.account_id.in_(own))))
            details = {"action_id": a.id, "purpose": a.purpose, "by": "user"}
            if elsewhere:
                details["still_in"] = sorted(f.name for f in elsewhere)
            else:
                state_of(s, owner, a.message_id).deleted_on_server_at = now
            s.add(Event(message_id=a.message_id, account_id=a.account_id, folder_from=folder.name,
                        type="removed_from_folder" if elsewhere else "deleted_on_server",
                        created_at=now, details=details))
            result.done.append(a.message_id)

    # ------------------------------------------------------------------- undo
    def undo(self, batch_id: str) -> Result:
        with self.factory() as s:
            acts = list(s.scalars(select(Action).where(Action.batch_id == batch_id, Action.kind.not_in(("delete", "append")),
                                                       Action.status == "done")))
        if not acts:
            raise ActionError("Nichts rückgängig zu machen")
        moves = [a for a in acts if a.kind == "move"]
        flags = [a for a in acts if a.kind != "move"]
        combined = Result(batch_id=uuid.uuid4().hex, purpose="undo")
        # moves back: one perform() per original source folder
        by_source: dict[str, list[Action]] = {}
        for a in moves:
            by_source.setdefault(a.source_folder, []).append(a)
        for source, group in by_source.items():
            items, undo_of = [], {}
            with self.factory() as s:
                for a in group:
                    loc = self._current_location(s, a)
                    items.append((a.message_id, loc.id if loc else -1))
                    undo_of[a.message_id] = a.id
            r = self.perform("undo", items, target=source, undo_of=undo_of)
            r.batch_id = combined.batch_id
            combined.done += r.done
            combined.failed += r.failed
            self._mark_undone(group, r.done)
        inverse = {"seen": "unseen", "unseen": "seen", "flag": "unflag", "unflag": "flag",
                   "answered": "unanswered", "unanswered": "answered",
                   "forwarded": "unforwarded", "unforwarded": "forwarded"}
        for purpose in {a.purpose for a in flags}:
            group = [a for a in flags if a.purpose == purpose]
            r = self.perform(inverse[purpose], [(a.message_id, None) for a in group])
            combined.done += r.done
            combined.failed += r.failed
            self._mark_undone(group, r.done)
        return combined

    def _current_location(self, s: Session, act: Action) -> Location | None:
        q = (select(Location).join(Folder, Location.folder_id == Folder.id)
             .where(Location.message_id == act.message_id, Location.removed_at.is_(None),
                    Folder.account_id == act.account_id, Folder.name == act.target_folder))
        if act.result_uid:
            hit = s.scalar(q.where(Location.uid == act.result_uid))
            if hit:
                return hit
        return s.scalar(q.order_by(Location.id.desc()))

    def _mark_undone(self, acts: list[Action], done_ids: list[int]) -> None:
        with session_scope(self.factory) as s:
            for a in acts:
                if a.message_id in done_ids:
                    s.get(Action, a.id).status = "undone"
