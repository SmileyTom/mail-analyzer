"""Put a mail back on the mail server that is gone there ("Auf Server gelöscht").

The original stored in the app is appended byte for byte, with its old date and marked as read. It
goes where it was before the trash or spam folder, if that folder still exists, else to the inbox.

No duplicates: the target, the last known folder and the trash are searched first (Message-ID, then
the content is compared as in actions.py). A mail still in the trash is moved out of it instead. The
same search settles a run that broke off after the server had already taken the mail.
"""

from __future__ import annotations

import contextvars
import imaplib
import logging
import re
import threading
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import tenancy
from .actions import ActionError, friendly_error, same_headers
from .db import session_scope
from .models import Account, Action, Event, Folder, Location, Message, MessageUserState
from .storage import sha256_hex

log = logging.getLogger(__name__)

STILL_THERE = "Die Mail liegt noch in einem Postfach"
NO_MAILBOX = "Das Postfach dieser Mail ist nicht mehr eingerichtet"
NOT_WRITABLE = "Das Postfach ist nur lesend oder ausgeschaltet"
HEADERS_ONLY = "Die App hat von dieser Mail nur die Kopfzeilen gespeichert"
NO_ORIGINAL = "Das Original dieser Mail fehlt in der App oder ist beschädigt"
NO_INBOX = "Kein passender Ordner im Postfach gefunden"
BUSY = "Diese Mail wird gerade wiederhergestellt"
RESTORE_ERRORS = (BUSY,)       # what start() may answer; later failures are part of the job

KEEP_FLAGS = {"\\Flagged", "\\Answered"}
VIRTUAL = {"\\All", "\\Flagged", "\\Important"}      # show mail that also lies in a real folder
TOGETHER = timedelta(hours=1)
MAX_FAILURES = 3        # in a row: the server refuses everything (mailbox full …)
KEPT = timedelta(minutes=10)
_APPENDUID = re.compile(rb"APPENDUID\s+(\d+)\s+(\d+)", re.I)


@dataclass
class Plan:
    message_id: int
    reason: str | None = None          # why it cannot be put back
    account_id: str | None = None
    folder: str | None = None          # where it goes unless the user chooses another folder
    folder_id: int | None = None
    last_id: int | None = None         # its last location


@dataclass
class Job:
    id: str
    owner: int
    total: int
    done: list[int] = field(default_factory=list)
    folders: Counter = field(default_factory=Counter)      # (account id, folder id) -> mails
    failed: Counter = field(default_factory=Counter)       # reason -> mails
    running: bool = True
    finished_at: datetime | None = None


def _utc(d: datetime | None) -> datetime | None:
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


class Restorer:
    def __init__(self, service):
        self.service = service
        self._jobs: dict[str, Job] = {}
        self._busy: set[tuple[int, int]] = set()
        self._guard = threading.Lock()

    # ----------------------------------------------------------------- where to
    def plan(self, s: Session, message_id: int) -> Plan:
        svc, owner = self.service, tenancy.owner_default()
        p = Plan(message_id)
        msg = s.get(Message, message_id)
        state = s.get(MessageUserState, (owner, message_id)) if msg is not None else None
        if state is None or state.deleted_on_server_at is None:
            p.reason = STILL_THERE
            return p
        own = select(Account.id).where(Account.owner_id == owner)
        rows = [(loc, f) for loc, f in s.execute(
            select(Location, Folder).join(Folder, Location.folder_id == Folder.id)
            .where(Location.message_id == message_id, Folder.account_id.in_(own))).all()]
        if any(loc.removed_at is None for loc, _ in rows):
            p.reason = STILL_THERE
            return p
        rows.sort(key=lambda r: (_utc(r[0].removed_at), r[0].id), reverse=True)
        known = [r for r in rows if svc.config.account(r[1].account_id) is not None]
        usable = [r for r in known if svc.writable(r[1].account_id)]
        if not usable:
            p.reason = NOT_WRITABLE if known else NO_MAILBOX
        elif msg.truncated:
            p.reason = HEADERS_ONLY
        elif not svc.store.exists(msg.sha256):
            p.reason = NO_ORIGINAL
        if p.reason:
            return p
        p.account_id, p.last_id = usable[0][1].account_id, usable[0][0].id
        rows = [r for r in usable if r[1].account_id == p.account_id]
        folders, roles = self._folders(s, p.account_id)
        there = [r for r in rows if r[1].id in folders and roles.get(r[1].id) not in ("trash", "junk")
                 and r[1].special_use not in ("\\Trash", "\\Junk")]
        real = [r for r in there if r[1].special_use not in VIRTUAL]
        if there and there[0] not in real:      # "All Mail": the folder it lay in at the same time
            real = [r for r in real if _utc(there[0][0].removed_at) - _utc(r[0].removed_at) <= TOGETHER]
        target = (real or there or [(None, None)])[0][1]
        if target is None:
            target = next((f for f in folders.values() if roles.get(f.id) == "inbox"), None)
        if target is None:
            p.account_id, p.reason = None, NO_INBOX
        else:
            p.folder, p.folder_id = target.name, target.id
        return p

    def _folders(self, s: Session, account_id: str) -> tuple[dict[int, Folder], dict[int, str]]:
        from .folderroles import folder_roles
        folders = {f.id: f for f in s.scalars(select(Folder).where(
            Folder.account_id == account_id, Folder.removed_at.is_(None), Folder.selectable.is_(True)))}
        return folders, folder_roles(s, account_id, list(folders.values()), self.service.config.account(account_id))

    def targets(self, s: Session, account_id: str) -> list[dict]:
        """Folders to choose from: all but the trash (often emptied by the provider)."""
        from .folderroles import sort_key
        folders, roles = self._folders(s, account_id)
        return [{"id": f.id, "name": f.name, "role": roles.get(f.id)}
                for f in sorted(folders.values(), key=lambda f: sort_key(f, roles.get(f.id)))
                if roles.get(f.id) != "trash" and f.special_use not in {"\\Trash"} | VIRTUAL]

    # --------------------------------------------------------------------- run
    def job(self, job_id: str) -> Job | None:
        with self._guard:
            now = self.service.clock()
            for k in [k for k, j in self._jobs.items() if j.finished_at and now - j.finished_at > KEPT]:
                del self._jobs[k]
            job = self._jobs.get(job_id)
        return job if job and job.owner == tenancy.owner_default() else None

    def start(self, message_ids: list[int], folder_id: int | None = None) -> Job:
        owner = tenancy.owner_default()
        ids = list(dict.fromkeys(message_ids))
        with self._guard:
            free = [i for i in ids if (owner, i) not in self._busy]
            if not free:
                raise ActionError(BUSY)
            self._busy |= {(owner, i) for i in free}
            job = Job(id=uuid.uuid4().hex, owner=owner, total=len(free))
            self._jobs[job.id] = job
        # a thread does not take over the user of the request by itself (tenancy.py)
        ctx = contextvars.copy_context()
        threading.Thread(target=ctx.run, args=(self._run, job, free, folder_id), name="restore", daemon=True).start()
        return job

    def _run(self, job: Job, ids: list[int], folder_id: int | None) -> None:
        failures: Counter = Counter()
        stopped: dict[str, str] = {}           # account -> why nothing more is tried there
        try:
            for mid in ids:
                account = None
                try:
                    with self.service.factory() as s:
                        p = self._target(s, mid, folder_id)
                    account = p.account_id
                    if account in stopped:
                        raise ActionError(stopped[account])
                    where = self._restore(p, job.id)
                    job.done.append(mid)
                    job.folders[(account, where)] += 1
                    failures[account] = 0
                except ActionError as exc:
                    job.failed[str(exc)] += 1
                except Exception as exc:
                    log.warning("[%s] restoring message %s failed: %s", account, mid, exc)
                    reason = friendly_error(exc)
                    job.failed[reason] += 1
                    failures[account] += 1
                    refused = isinstance(exc, imaplib.IMAP4.error) and not isinstance(exc, imaplib.IMAP4.abort)
                    if account and (not refused or failures[account] >= MAX_FAILURES):
                        stopped[account] = reason
        finally:
            with self._guard:
                self._busy -= {(job.owner, i) for i in ids}
            job.finished_at = self.service.clock()
            job.running = False

    def _target(self, s: Session, message_id: int, folder_id: int | None) -> Plan:
        p = self.plan(s, message_id)
        if p.reason:
            raise ActionError(p.reason)
        if folder_id is not None and folder_id != p.folder_id:
            chosen = next((t for t in self.targets(s, p.account_id) if t["id"] == folder_id), None)
            if chosen is None:
                raise ActionError("Ordner nicht gefunden")
            p.folder, p.folder_id = chosen["name"], chosen["id"]
        return p

    def _restore(self, p: Plan, batch_id: str) -> int:
        """Returns the id of the folder the mail lies in now."""
        svc = self.service
        with svc.factory() as s:
            msg, last = s.get(Message, p.message_id), s.get(Location, p.last_id)
            sha, message_id = msg.sha256, (msg.message_id or "").strip()
            when = _utc(last.internaldate or msg.delivered_at or msg.date)
            flags = sorted((set(last.flags.split()) & KEEP_FLAGS) | {"\\Seen"})
            folders, roles = self._folders(s, p.account_id)
            trash = {i for i, r in roles.items() if r == "trash"}
            look = list(dict.fromkeys(i for i in [p.folder_id, last.folder_id, *trash] if i in folders))
            names = {i: folders[i].name for i in look}
        try:
            raw = svc.store.get(sha)
        except FileNotFoundError:
            raw = b""
        if sha256_hex(raw) != sha:
            raise ActionError(NO_ORIGINAL)
        found = None
        with svc.pool.session(svc.config.account(p.account_id)) as client:
            for fid in look:
                info = client.select_folder(names[fid], readonly=True)
                uid = self._find(client, message_id, raw, sha)
                if uid is not None:
                    found = (fid, int(info[b"UIDVALIDITY"]), uid)
                    break
            if found is None:
                answer = client.append(p.folder, raw, flags=[f.encode() for f in flags], msg_time=when)
                info = client.select_folder(p.folder, readonly=True)
                validity = int(info[b"UIDVALIDITY"])
                m = _APPENDUID.search(answer if isinstance(answer, bytes) else str(answer).encode())
                uid = int(m.group(2)) if m and int(m.group(1)) == validity else self._find(client, message_id, raw, sha)
                if uid is not None:
                    got = (client.fetch([uid], [b"BODY.PEEK[]"]).get(uid) or {}).get(b"BODY[]")
                    if got is None:
                        uid = None
                    elif sha256_hex(got) != sha:
                        log.warning("[%s] the server changed message %s while storing it", p.account_id, p.message_id)
        if found is None:
            self._record(p, batch_id, p.folder_id, validity, uid, flags, when, "append")
            return p.folder_id
        fid, validity, uid = found
        self._record(p, batch_id, fid, validity, uid, flags, when, "found")
        if fid in trash:
            with svc.factory() as s:
                loc = s.scalar(select(Location.id).where(Location.folder_id == fid, Location.uid == uid,
                                                         Location.uidvalidity == validity))
            r = svc.perform("move", [(p.message_id, loc)], target=p.folder)
            if not r.done:
                raise ActionError(r.failed[0]["error"] if r.failed else "Mailserver-Aktion fehlgeschlagen")
            return p.folder_id
        return fid

    @staticmethod
    def _find(client, message_id: str, raw: bytes, sha: str) -> int | None:
        """The mail in the selected folder, compared by content – a Message-ID can be used twice."""
        if not message_id or not message_id.isascii() or any(ord(c) < 32 for c in message_id):
            return None
        uids = sorted(client.search(["HEADER", "Message-ID", message_id]), reverse=True)[:10]
        if not uids:
            return None
        heads = client.fetch(uids, [b"BODY.PEEK[HEADER]"])

        def like(uid) -> bool:
            head = next((v for k, v in heads.get(uid, {}).items() if k.startswith(b"BODY[HEADER")), None)
            return head is not None and same_headers(head, raw)

        def lines(data: bytes) -> bytes:        # a server may store other line ends than it was given
            return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n").rstrip()
        # the same headers are not the same mail: another program may have put a version without
        # its attachment in their place. Only the whole content decides (B8-18); mails with the
        # same headers are looked at first.
        for uid in sorted(uids, key=lambda u: (not like(u), -u)):
            body = (client.fetch([uid], [b"BODY.PEEK[]"]).get(uid) or {}).get(b"BODY[]")
            if body is not None and (sha256_hex(body) == sha or lines(body) == lines(raw)):
                return uid
        return None

    def _record(self, p: Plan, batch_id: str, folder_id: int, validity: int, uid: int | None, flags: list[str],
                when: datetime | None, how: str) -> None:
        for attempt in (1, 2):
            try:
                return self._write(p, batch_id, folder_id, validity, uid, flags, when, how)
            except IntegrityError:      # the sync saw the mail at the same moment
                if attempt == 2:
                    raise

    def _write(self, p, batch_id, folder_id, validity, uid, flags, when, how) -> None:
        now = self.service.clock()
        with session_scope(self.service.factory) as s:
            folder, last = s.get(Folder, folder_id), s.get(Location, p.last_id)
            if uid is not None:
                loc = s.scalar(select(Location).where(Location.folder_id == folder_id, Location.uid == uid,
                                                      Location.uidvalidity == validity))
                if loc is None:
                    s.add(Location(message_id=p.message_id, folder_id=folder_id, uidvalidity=validity, uid=uid,
                                   flags=" ".join(flags), internaldate=when, first_seen_at=now, announced=True))
                elif loc.message_id == p.message_id:
                    loc.removed_at = loc.missing_since = None
                    loc.announced = True
            act = Action(batch_id=batch_id, account_id=p.account_id, message_id=p.message_id, kind="append",
                         purpose="restore", source_folder=last.folder.name, source_uidvalidity=last.uidvalidity,
                         source_uid=last.uid, target_folder=folder.name, result_uid=uid, status="done",
                         created_at=now, finished_at=now)
            s.add(act)
            s.flush()
            s.get(MessageUserState, (tenancy.owner_default(), p.message_id)).deleted_on_server_at = None
            s.add(Event(message_id=p.message_id, account_id=p.account_id, type="restored", folder_to=folder.name,
                        created_at=now, details={"action_id": act.id, "by": "user", "how": how}))
