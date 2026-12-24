"""Empty the trash folder of a mailbox – the only thing the app deletes for good on a server.

* Only the folder shown as trash, only in a mailbox that may be tidied up and whose switch
  ``empty_trash`` is on; checked again before every batch, so switching it off stops a run.
* Only mails the app holds a complete copy of. Each one is compared with the server first
  (see actions.py). A mail kept with its headers only (above ``max_message_mb``) stays.
* Only mails that were there when the question was shown: ``up_to`` is the highest location then.
* UID EXPUNGE for exactly these mails; without UIDPLUS nothing is deleted.

The copy stays in the app under "Auf Server gelöscht". A run goes on in the background of the
web process when the window is closed; after a restart the rest is simply still in the trash.
"""

from __future__ import annotations

import contextvars
import logging
import threading
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import func, select

from .actions import GONE, MISMATCH, REINDEXED, ActionError, Result, friendly_error
from .db import session_scope
from .models import Action, Folder, Location, Message

log = logging.getLogger(__name__)

BATCH = 200
SHOWN_FOR = timedelta(minutes=10)     # how long the result stays above the list
NOT_FOUND = "Ordner nicht gefunden"
NOT_ALLOWED = "Papierkorb leeren ist für dieses Postfach nicht erlaubt"
NOT_TRASH = "Dieser Ordner ist nicht der Papierkorb"
BAD_CHOICE = "Ungültige Auswahl"
TRASH_ERRORS = (NOT_FOUND, NOT_ALLOWED, NOT_TRASH, BAD_CHOICE)      # what info() and start() may answer
NEVER = {"INBOX", "\\All", "\\Archive", "\\Sent", "\\Drafts"}


@dataclass
class Job:
    total: int
    large: int = 0                    # headers only in the app: stay on the server
    done: int = 0
    gone: int = 0                     # moved or deleted by another program meanwhile
    kept: Counter = field(default_factory=Counter)      # "changed" | "refused"
    running: bool = True
    error: str | None = None
    finished_at: datetime | None = None

    def as_dict(self) -> dict:
        return {"total": self.total, "done": self.done, "large": self.large, "gone": self.gone,
                "changed": self.kept["changed"], "refused": self.kept["refused"],
                "running": self.running, "error": self.error}


class TrashJobs:
    def __init__(self, service):
        self.service = service
        self._jobs: dict[int, Job] = {}
        self._guard = threading.Lock()

    def allowed(self, account_id: str) -> bool:
        acc = self.service.config.account(account_id)
        return self.service.writable(account_id) and bool(acc.empty_trash)

    def _check(self, s, folder_id: int) -> Folder:
        from .folderroles import folder_roles
        folder = s.get(Folder, folder_id)
        if folder is None or folder.removed_at is not None:
            raise ActionError(NOT_FOUND)
        if not self.allowed(folder.account_id):
            raise ActionError(NOT_ALLOWED)
        siblings = list(s.scalars(select(Folder).where(Folder.account_id == folder.account_id,
                                                       Folder.removed_at.is_(None))))
        roles = folder_roles(s, folder.account_id, siblings, self.service.config.account(folder.account_id))
        if roles.get(folder.id) != "trash" or folder.special_use in NEVER or folder.name.upper() == "INBOX":
            raise ActionError(NOT_TRASH)
        return folder

    def info(self, folder_id: int) -> dict:
        """What the question before emptying shows."""
        with self.service.factory() as s:
            folder = self._check(s, folder_id)
            acc = self.service.config.account(folder.account_id)
            rows = dict(s.execute(select(Message.truncated, func.count())
                                  .join(Location, Location.message_id == Message.id)
                                  .where(Location.folder_id == folder_id, Location.removed_at.is_(None),
                                         Location.missing_since.is_(None))
                                  .group_by(Message.truncated)).all())
            up_to = s.scalar(select(func.max(Location.id)).where(Location.folder_id == folder_id))
            return {"account": acc.name or acc.id, "folder": folder.name, "up_to": up_to or 0,
                    "count": rows.get(False, 0), "large": rows.get(True, 0)}

    def job(self, folder_id: int) -> Job | None:
        """The run of this folder: active or just finished. The caller checked the folder."""
        with self._guard:
            job = self._jobs.get(folder_id)
            if job and job.finished_at and self.service.clock() - job.finished_at > SHOWN_FOR:
                del self._jobs[folder_id]
                return None
            return job

    def start(self, folder_id: int, up_to: int) -> Job:
        if not isinstance(up_to, int) or isinstance(up_to, bool) or not 0 < up_to < 2 ** 31:
            raise ActionError(BAD_CHOICE)
        with self.service.factory() as s:
            self._check(s, folder_id)
            rows = s.execute(select(Location.id, Message.truncated)
                             .join(Message, Message.id == Location.message_id)
                             .where(Location.folder_id == folder_id, Location.id <= up_to,
                                    Location.removed_at.is_(None), Location.missing_since.is_(None))
                             .order_by(Location.id)).all()
        ids = [r[0] for r in rows if not r[1]]
        with self._guard:
            running = self._jobs.get(folder_id)
            if running and running.running:
                return running            # a second click
            job = self._jobs[folder_id] = Job(total=len(ids), large=len(rows) - len(ids))
        # a thread does not take over the user of the request by itself (tenancy.py)
        ctx = contextvars.copy_context()
        threading.Thread(target=ctx.run, args=(self._run, folder_id, ids, job), name="empty-trash",
                         daemon=True).start()
        return job

    def _run(self, folder_id: int, ids: list[int], job: Job) -> None:
        batch_id = uuid.uuid4().hex
        try:
            for i in range(0, len(ids), BATCH):
                self._batch(folder_id, ids[i:i + BATCH], batch_id, job)
        except ActionError as exc:
            job.error = str(exc)
        except Exception as exc:
            log.warning("emptying trash %s failed: %s", folder_id, exc)
            job.error = friendly_error(exc)
        finally:
            job.finished_at = self.service.clock()
            job.running = False
            log.info("trash %s: %s of %s mails deleted on the server", folder_id, job.done, job.total)

    def _batch(self, folder_id: int, ids: list[int], batch_id: str, job: Job) -> None:
        svc = self.service
        with session_scope(svc.factory) as s:
            folder = self._check(s, folder_id)
            cfg = svc.config.account(folder.account_id)
            acts = [Action(batch_id=batch_id, account_id=folder.account_id, message_id=loc.message_id,
                           kind="delete", purpose="empty_trash", source_folder=folder.name,
                           source_uidvalidity=loc.uidvalidity, source_uid=loc.uid, status="pending",
                           created_at=svc.clock())
                    for loc in s.scalars(select(Location).where(Location.id.in_(ids), Location.removed_at.is_(None))
                                         .order_by(Location.id))]
            job.gone += len(ids) - len(acts)
            s.add_all(acts)
            s.flush()
            action_ids = [a.id for a in acts]
        if not action_ids:
            return
        result = Result(batch_id=batch_id, purpose="empty_trash")
        try:
            with svc.pool.session(cfg) as client:
                svc._execute_group(client, folder_id, action_ids, result)
        except Exception as exc:
            svc._fail(action_ids, str(exc) if isinstance(exc, ActionError) else friendly_error(exc), result)
            raise
        job.done += len(result.done)
        for f in result.failed:
            if f["error"] == REINDEXED:
                raise ActionError(REINDEXED)       # every other mail of the folder would fail too
            if f["error"] == GONE:
                job.gone += 1
            else:
                job.kept["changed" if f["error"] == MISMATCH else "refused"] += 1
