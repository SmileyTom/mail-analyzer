"""Write actions on IMAP servers: archive, spam, trash, move, flags – with undo.

Only accounts with ``mode: read_write`` are touched. Every action is
recorded in the ``action`` table (audit log) and in the message history.

Safety rules:

* Before acting, the message at the stored UID is re-checked on the server:
  UIDVALIDITY must match and the complete header block must be byte-identical
  to the archived copy (Message-ID, Received chain, signatures …). If another
  client moved it in the meantime, the action fails instead of touching a
  different message. (RFC822.SIZE is not used – some servers report it wrongly.)
* MOVE (RFC 6851) is used when available. The fallback COPY + \\Deleted +
  UID EXPUNGE requires UIDPLUS; a plain EXPUNGE could remove other messages
  that another client marked \\Deleted, so without UIDPLUS we refuse.
* Nothing is ever permanently deleted – "trash" moves to the trash folder.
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
from .models import Action, Event, Folder, Location, Message, utcnow
from .storage import RawStore

log = logging.getLogger(__name__)

MOVE_PURPOSES = {"archive": "\\Archive", "junk": "\\Junk", "trash": "\\Trash", "move": None}
FLAG_PURPOSES = {
    "seen": ("add_flag", "\\Seen"), "unseen": ("remove_flag", "\\Seen"),
    "flag": ("add_flag", "\\Flagged"), "unflag": ("remove_flag", "\\Flagged"),
}
PURPOSE_LABELS = {"archive": "Archiviert", "junk": "Als Spam markiert", "trash": "In den Papierkorb",
                  "move": "Verschoben", "undo": "Rückgängig gemacht", "seen": "Als gelesen markiert",
                  "unseen": "Als ungelesen markiert", "flag": "Markiert", "unflag": "Markierung entfernt"}
_COPYUID = re.compile(rb"COPYUID\s+(\d+)\s+([\d:,]+)\s+([\d:,]+)", re.I)
_HEADER_END = re.compile(rb"\r?\n\r?\n")


def header_block(raw: bytes) -> bytes:
    """Header section, line endings normalised, without the blank line."""
    m = _HEADER_END.search(raw)
    head = raw[: m.start()] if m else raw
    return head.replace(b"\r\n", b"\n").rstrip()


class ActionError(Exception):
    pass


def expand_uid_set(text: str) -> list[int]:
    out: list[int] = []
    for part in text.split(","):
        if ":" in part:
            a, b = (int(x) for x in part.split(":"))
            out.extend(range(a, b + 1) if a <= b else range(a, b - 1, -1))
        elif part:
            out.append(int(part))
    return out


def parse_copyuid(*responses) -> tuple[int | None, dict[int, int]]:
    """Find COPYUID in any of the given responses → (uidvalidity, {src: dst})."""
    for resp in responses:
        items = resp if isinstance(resp, (list, tuple)) else [resp]
        for item in items:
            data = item if isinstance(item, bytes) else str(item).encode()
            m = _COPYUID.search(data)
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

    # ---------------------------------------------------------------- helpers
    def writable(self, account_id: str) -> bool:
        acc = self.config.account(account_id)
        return bool(acc and acc.enabled and acc.mode == "read_write")

    def target_folder(self, s: Session, account_id: str, purpose: str) -> str:
        acc = self.config.account(account_id)
        if acc and purpose in acc.special_folders:
            return acc.special_folders[purpose]  # type: ignore[index]
        flag = MOVE_PURPOSES[purpose]
        name = s.scalar(select(Folder.name).where(Folder.account_id == account_id,
                                                  Folder.special_use == flag,
                                                  Folder.removed_at.is_(None)))
        if not name:
            labels = {"archive": "Archiv", "junk": "Spam", "trash": "Papierkorb"}
            raise ActionError(f"Kein {labels[purpose]}-Ordner gefunden – in config.yaml unter "
                              f"special_folders.{purpose} festlegen")
        return name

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
                self._fail(action_ids, f"{type(exc).__name__}: {exc}", result)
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
                    act.status, act.error = "failed", "Ordner wurde auf dem Server neu indiziert (UIDVALIDITY)"
            pending = [a for a in acts if a.status == "pending"]
            if pending:
                check = client.fetch([a.source_uid for a in pending], [b"BODY.PEEK[HEADER]"])
                for act in pending:
                    msg = s.get(Message, act.message_id)
                    data = check.get(act.source_uid)
                    if data is None:
                        act.status, act.error = "failed", "Mail nicht mehr unter dieser UID – wurde sie woanders verschoben?"
                        continue
                    server_head = next((v for k, v in data.items() if k.startswith(b"BODY[HEADER")), None)
                    try:
                        local_head = header_block(self.store.get(msg.sha256))
                    except FileNotFoundError:
                        local_head = None
                    if server_head is None or local_head is None or header_block(server_head) != local_head:
                        act.status, act.error = "failed", "Mail auf dem Server passt nicht zur Mail in der App – abgebrochen"
                        continue
                    ok.append(act)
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
        dst_validity, mapping = parse_copyuid(tagged, untagged.pop("COPYUID", []) if isinstance(untagged, dict) else [])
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
            msg = s.get(Message, a.message_id)
            if msg.deleted_on_server_at is not None:
                msg.deleted_on_server_at = None
            s.add(Event(message_id=a.message_id, account_id=a.account_id, type="moved",
                        folder_from=folder.name, folder_to=dest, created_at=now,
                        details={"action_id": a.id, "purpose": a.purpose, "by": "user"}))
            result.done.append(a.message_id)

    # ------------------------------------------------------------------- undo
    def undo(self, batch_id: str) -> Result:
        with self.factory() as s:
            acts = list(s.scalars(select(Action).where(Action.batch_id == batch_id,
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
        inverse = {"seen": "unseen", "unseen": "seen", "flag": "unflag", "unflag": "flag"}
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
