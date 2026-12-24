"""Outbox: queue, send, store in "Sent", flag the original.

The web process only *queues* (``enqueue``); the worker sends (``run_due``)
once the undo period has passed. Every mail is stored in the RawStore before
it is sent, so nothing gets lost.

States: queued → sending → sent | failed | cancelled | uncertain
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import delete, exists, func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from . import smtp as smtp_mod
from .actions import ActionError, ActionService, ImapPool, SPECIAL_PREFIX, _leaf
from .compose import Built, known_addresses, remove_header
from .config import AppConfig
from .db import session_scope
from . import tenancy
from .models import Draft, DraftAttachment, Event, Folder, Location, Message, Outgoing, Setting, add_message, grant, utcnow
from .parsing import body_text, summarize
from .storage import RawStore
from .threads import key_from_raw

log = logging.getLogger("mailanalyzer.outbox")

COUNTING = ("queued", "sending", "sent", "uncertain")
SEND_LOCK = 742_312      # pg advisory lock id: limit check + enqueue (next to db._MIGRATION_LOCK)
SENT_NAMES = {"sent", "gesendet", "gesendete objekte", "gesendete elemente", "sent items", "sent messages",
              "sent mail", "gesendete nachrichten", "postausgang gesendet"}


class SendRejected(Exception):
    """Validation/limit problem – nothing was queued."""


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def not_unsent():
    """Condition for lists of all messages: leaves out the stored copy of a mail that was not
    sent (waiting, failed, cancelled, unclear) – it is in the outbox only."""
    # as a list of the few unsent ones: asking per message made PostgreSQL plan for the whole archive
    in_folder = exists(select(Location.id).where(Location.message_id == Outgoing.message_id))
    return Message.id.not_in(select(Outgoing.message_id).where(Outgoing.state != "sent", ~in_folder))


class Outbox:
    def __init__(self, config: AppConfig, factory: sessionmaker[Session], store: RawStore,
                 pool: ImapPool, submit: Callable = smtp_mod.submit,
                 clock: Callable[[], datetime] = utcnow, on_sent: Callable[[str], None] | None = None):
        self.factory = factory
        self.on_sent = on_sent              # called with the mailbox id once a mail has left
        self.store = store
        self.pool = pool
        self.submit = submit
        self.clock = clock
        self.actions = ActionService(config, factory, pool, store, clock)
        self.config = config

    @property
    def config(self) -> AppConfig:
        return self._config

    @config.setter
    def config(self, value: AppConfig) -> None:
        """A changed configuration reaches the sending and the flagging of the
        original alike (SR4 C-02)."""
        self._config = value
        if getattr(self, "actions", None) is not None:
            self.actions.config = value

    # ------------------------------------------------------------ limits
    def check_limits(self, s: Session, account_id: str, rcpts: list[str], attachments: list[int]) -> None:
        from .settings import compose_limits
        lim = compose_limits(s, self.config)
        if len(rcpts) > lim.max_recipients:
            raise SendRejected(f"Zu viele Empfänger ({len(rcpts)}, erlaubt {lim.max_recipients})")
        if len(attachments) > lim.max_attachments:
            raise SendRejected(f"Zu viele Anhänge ({len(attachments)}, erlaubt {lim.max_attachments})")
        if sum(attachments) > lim.max_attachment_mb * 1024 * 1024:
            raise SendRejected(f"Anhänge zusammen größer als {lim.max_attachment_mb:g} MB")
        now = self.clock()
        if s.get_bind().dialect.name == "postgresql":
            # check and enqueue happen in this transaction: parallel sends wait here
            # until it ends, so they cannot both slip under a limit
            s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": SEND_LOCK})

        def count(since: datetime, account: str | None) -> int:
            q = select(func.count()).select_from(Outgoing).where(Outgoing.state.in_(COUNTING),
                                                                 Outgoing.created_at >= since)
            if account:
                q = q.where(Outgoing.account_id == account)
            else:   # the installation's limit counts every user's mail
                q = q.execution_options(all_users=True)
            return s.scalar(q) or 0

        if count(now - timedelta(hours=1), account_id) >= lim.per_hour:
            raise SendRejected(f"Limit erreicht: höchstens {lim.per_hour} Mails pro Stunde für dieses Konto")
        if count(now - timedelta(days=1), account_id) >= lim.per_day:
            raise SendRejected(f"Limit erreicht: höchstens {lim.per_day} Mails pro Tag für dieses Konto")
        if count(now - timedelta(hours=1), None) >= lim.global_per_hour:
            raise SendRejected(f"Limit erreicht: höchstens {lim.global_per_hour} Mails pro Stunde insgesamt")
        if lim.max_new_recipients_per_mail:
            known = known_addresses(s, rcpts)
            new = [r for r in rcpts if r.lower() not in known]
            if len(new) > lim.max_new_recipients_per_mail:
                raise SendRejected(f"Zu viele neue Empfänger ({len(new)}, erlaubt "
                                   f"{lim.max_new_recipients_per_mail}) – Adressen, an die noch nie "
                                   "gesendet und von denen nie Mail empfangen wurde")

    # ------------------------------------------------- state changes
    @staticmethod
    def _move(s: Session, model, row_id: int, old: tuple[str, ...], **values) -> bool:
        """Change the state only if it is still one of ``old`` – one statement,
        so of two requests (two tabs, the undo and the worker) only one wins (SR5 C5-02, C5-03).
        The caller has loaded the row through the per-user filter first."""
        res = s.execute(update(model).where(model.id == row_id, model.state.in_(old)).values(**values)
                        .execution_options(synchronize_session=False))
        s.expire_all()
        return res.rowcount == 1

    # ----------------------------------------------------------- enqueue
    def enqueue(self, s: Session, account_id: str, built: Built, *, draft_id: int | None = None,
                kind: str = "mail", ref_message_id: int | None = None, ref_flag: str | None = None,
                delay: int | None = None) -> Outgoing:
        now = self.clock()
        if draft_id:
            # a draft is queued once: a second send of the same draft (another tab, a
            # repeated request) finds it no longer "editing" (SR5 C5-02)
            d = s.get(Draft, draft_id)
            if d is None or not self._move(s, Draft, draft_id, ("editing",), state="queued"):
                raise SendRejected("Dieser Entwurf wird bereits gesendet")
            # sent again from the editor: the failed attempt is settled and needs no warning any more
            s.execute(update(Outgoing).where(Outgoing.draft_id == draft_id, Outgoing.state == "failed")
                      .values(state="discarded", updated_at=now).execution_options(synchronize_session=False))
        sha = self.store.put(built.data)
        msg = s.scalar(select(Message).where(Message.sha256 == sha).execution_options(all_users=True))
        if msg is None:
            sm = summarize(built.data)
            msg = Message(sha256=sha, size=len(built.data), source="sent", message_id=sm.message_id or None,
                          subject=sm.subject or None, from_name=sm.from_name or None,
                          from_addr=sm.from_addr or None, to_addrs=sm.to_addrs or None, date=sm.date,
                          has_attachments=sm.has_attachments, attachment_names=sm.attachment_names,
                          snippet=sm.snippet or None,
                          body_text=body_text(built.data), thread_key=key_from_raw(built.data),
                          first_seen_at=now, own_sent=True)
        acc = self.config.account(account_id)
        owner = acc.owner_id if acc is not None else tenancy.owner_default()
        if msg.id is None:
            add_message(s, msg, owner)
        else:
            grant(s, owner, msg.id)
        delay = self.config.compose.undo_seconds if delay is None else delay
        row = Outgoing(account_id=account_id, kind=kind, draft_id=draft_id, message_id=msg.id,
                       header_message_id=built.msgid, envelope_from=built.envelope_from,
                       rcpt_to=built.rcpts, subject=built.subject[:2000], state="queued",
                       send_after=now + timedelta(seconds=delay), created_at=now, updated_at=now,
                       ref_message_id=ref_message_id, ref_flag=ref_flag)
        s.add(row)
        s.flush()
        s.add(Event(message_id=msg.id, account_id=account_id, type="send_queued", created_at=now,
                    details={"outgoing_id": row.id, "recipients": len(built.rcpts)}))
        return row

    # ------------------------------------------------------- user actions
    def cancel(self, outgoing_id: int) -> int | None:
        """Undo within the waiting time. Returns the draft id to reopen."""
        with session_scope(self.factory) as s:
            row = s.get(Outgoing, outgoing_id)
            if row is None or row.state != "queued":
                return None
            message_id, account_id, draft_id = row.message_id, row.account_id, row.draft_id
            # only while still waiting: once the worker has taken it, undo says no (SR5 C5-03)
            if not self._move(s, Outgoing, outgoing_id, ("queued",), state="cancelled", updated_at=self.clock()):
                return None
            s.add(Event(message_id=message_id, account_id=account_id, type="send_cancelled",
                        created_at=self.clock(), details={"outgoing_id": outgoing_id}))
            d = s.get(Draft, draft_id) if draft_id else None
            if d is not None:
                d.state = "editing"
                return d.id
            return -1

    def retry(self, outgoing_id: int) -> bool:
        """Send again – counts as a new mail for the limits (SendRejected if one is reached)."""
        with session_scope(self.factory) as s:
            row = s.get(Outgoing, outgoing_id)
            if row is None or row.state not in ("failed", "uncertain"):
                return False
            d = s.get(Draft, row.draft_id) if row.draft_id else None
            if d is not None and d.state == "editing":
                # the draft was opened again after the failure: what is sent is decided
                # there, not by this older copy (SR5 C5-05)
                raise SendRejected("Der Entwurf wurde wieder geöffnet – bitte von dort senden")
            self.check_limits(s, row.account_id, list(row.rcpt_to), [])
            now = self.clock()
            return self._move(s, Outgoing, outgoing_id, ("failed", "uncertain"), state="queued", send_after=now,
                              updated_at=now, created_at=now, attempts=0)

    def mark_sent(self, outgoing_id: int) -> bool:
        """'uncertain' resolved by the user: it did arrive."""
        with session_scope(self.factory) as s:
            row = s.get(Outgoing, outgoing_id)
            if row is None or row.state != "uncertain":
                return False
            if not self._move(s, Outgoing, outgoing_id, ("uncertain",), state="sending"):
                return False
            row = s.get(Outgoing, outgoing_id)
            self._sent(s, row, "von Hand als gesendet markiert")
        self._after_send(outgoing_id)
        return True

    def discard(self, outgoing_id: int) -> bool:
        with session_scope(self.factory) as s:
            row = s.get(Outgoing, outgoing_id)
            if row is None or row.state not in ("failed", "uncertain", "cancelled"):
                return False
            return self._move(s, Outgoing, outgoing_id, ("failed", "uncertain", "cancelled"), state="discarded",
                              updated_at=self.clock())

    # -------------------------------------------------------------- worker
    def recover(self) -> int:
        """After a crash: whatever was 'sending' may or may not have left."""
        with session_scope(self.factory) as s:
            rows = list(s.scalars(select(Outgoing).where(Outgoing.state == "sending")))
            for r in rows:
                r.state, r.updated_at = "uncertain", self.clock()
                r.last_error = "Worker wurde während des Sendens beendet – unklar, ob die Mail angekommen ist"
            return len(rows)

    def due(self) -> list[int]:
        with self.factory() as s:
            return list(s.scalars(select(Outgoing.id).where(Outgoing.state == "queued",
                                                            Outgoing.send_after <= self.clock())
                                  .order_by(Outgoing.send_after, Outgoing.id).limit(20)))

    def run_due(self) -> int:
        n = 0
        for oid in self.due():
            self.process(oid)
            n += 1
        return n

    def process(self, outgoing_id: int) -> str:
        with session_scope(self.factory) as s:
            row = s.get(Outgoing, outgoing_id)
            if row is None or row.state != "queued" or _aware(row.send_after) > self.clock():
                return row.state if row else "missing"
            acc = self.config.account(row.account_id)
            if acc is None or not acc.can_send or not self.config.compose.enabled:
                row.state, row.last_error = "failed", "Senden für dieses Konto nicht (mehr) freigeschaltet"
                return row.state
            # taken only if nobody cancelled it in the meantime (SR5 C5-03)
            if not self._move(s, Outgoing, outgoing_id, ("queued",), state="sending",
                              attempts=row.attempts + 1, updated_at=self.clock()):
                return "cancelled"
            row = s.get(Outgoing, outgoing_id)
            sha = s.get(Message, row.message_id).sha256
            envelope, rcpts = row.envelope_from, list(row.rcpt_to)
        wire = remove_header(remove_header(self.store.get(sha), "Bcc"), "Resent-Bcc")
        try:
            result = self.submit(acc, envelope, rcpts, wire)
        except smtp_mod.SendError as exc:
            log.warning("[%s] outgoing %s: %s (%s)", acc.id, outgoing_id, exc, exc.kind)
            return self._failed(outgoing_id, exc)
        except Exception as exc:  # unexpected – do not resend blindly
            log.exception("[%s] outgoing %s crashed", acc.id, outgoing_id)
            return self._failed(outgoing_id, smtp_mod.SendError(f"{type(exc).__name__}: {exc}", "uncertain"))
        with session_scope(self.factory) as s:
            row = s.get(Outgoing, outgoing_id)
            note = result.response
            if result.refused:
                note += " · abgelehnt: " + "; ".join(f"{k}: {v}" for k, v in result.refused.items())
            self._sent(s, row, note)
        self._after_send(outgoing_id)
        if self.on_sent is not None:
            self.on_sent(acc.id)
        return "sent"

    def _sent(self, s: Session, row: Outgoing, response: str) -> None:
        now = self.clock()
        row.state, row.sent_at, row.smtp_response, row.updated_at = "sent", now, response[:2000], now
        row.last_error = None
        s.add(Event(message_id=row.message_id, account_id=row.account_id, type="sent", created_at=now,
                    details={"outgoing_id": row.id, "recipients": len(row.rcpt_to), "response": response[:300]}))
        if row.draft_id:
            # only a draft that is still waiting for this send – never one opened
            # again for editing (SR5 C5-03, C5-05)
            d = s.get(Draft, row.draft_id)
            if d is not None and d.state == "queued":
                s.execute(delete(DraftAttachment).where(DraftAttachment.draft_id == row.draft_id))
                s.execute(delete(Draft).where(Draft.id == row.draft_id))

    def _failed(self, outgoing_id: int, exc: smtp_mod.SendError) -> str:
        retry = self.config.compose.retry
        with session_scope(self.factory) as s:
            row = s.get(Outgoing, outgoing_id)
            now = self.clock()
            row.last_error, row.updated_at = str(exc)[:2000], now
            if exc.kind == "temporary" and row.attempts < retry.attempts:
                steps = retry.backoff_minutes or [5]
                wait = steps[min(row.attempts - 1, len(steps) - 1)]
                row.state, row.send_after = "queued", now + timedelta(minutes=wait)
            else:
                row.state = "uncertain" if exc.kind == "uncertain" else "failed"
                s.add(Event(message_id=row.message_id, account_id=row.account_id, type="send_failed",
                            created_at=now, details={"outgoing_id": row.id, "error": str(exc)[:500],
                                                     "kind": exc.kind}))
                if row.draft_id and row.state == "failed":
                    d = s.get(Draft, row.draft_id)
                    if d is not None:
                        d.state = "editing"
            return row.state

    # ------------------------------------------------- Sent copy and flags
    def sent_folder(self, s: Session, account_id: str) -> str | None:
        acc = self.config.account(account_id)
        if acc and "sent" in acc.special_folders:
            return acc.special_folders["sent"]  # type: ignore[index]
        folders = list(s.scalars(select(Folder).where(Folder.account_id == account_id,
                                                      Folder.removed_at.is_(None),
                                                      Folder.selectable.is_(True))))
        chosen = s.get(Setting, SPECIAL_PREFIX + account_id + ":sent")
        if chosen and chosen.value and chosen.value.get("name") in {f.name for f in folders}:
            return chosen.value["name"]
        flagged = sorted(f.name for f in folders if f.special_use == "\\Sent")
        if flagged:
            return flagged[0]
        named = [f.name for f in folders if _leaf(f).casefold() in SENT_NAMES]
        return min(named, key=lambda n: (len(n), n)) if named else None

    def append_sent(self, outgoing_id: int) -> str:
        """Copy into the Sent folder; "missing" for an unknown id. Once done it is
        not copied a second time (SR4 C-07)."""
        with session_scope(self.factory) as s:
            row = s.get(Outgoing, outgoing_id)
            if row is None:
                return "missing"
            acc = self.config.account(row.account_id)
            if row.state != "sent" or row.append_state == "done":
                return row.append_state
            if acc is None or not acc.send.save_sent:
                row.append_state = "skipped"
                return row.append_state
            folder = self.sent_folder(s, row.account_id)
            msg = s.get(Message, row.message_id)
            sha, date = msg.sha256, msg.date
            if folder is None:
                row.append_state, row.append_error = "failed", "Kein Gesendet-Ordner gefunden (special_folders.sent)"
                return row.append_state
        try:
            with self.pool.session(acc) as client:
                client.append(folder, self.store.get(sha), flags=(b"\\Seen",), msg_time=_aware(date))
            state, error = "done", None
        except Exception as exc:
            log.warning("[%s] append to %s failed: %s", acc.id, folder, exc)
            state, error = "failed", f"{type(exc).__name__}: {exc}"[:1000]
        with session_scope(self.factory) as s:
            row = s.get(Outgoing, outgoing_id)
            row.append_state, row.append_error = state, error
            if state == "done":
                s.add(Event(message_id=row.message_id, account_id=row.account_id, type="appended",
                            folder_to=folder, created_at=self.clock(), details={"outgoing_id": row.id}))
        return state

    def flag_original(self, outgoing_id: int) -> None:
        with self.factory() as s:
            row = s.get(Outgoing, outgoing_id)
            ref, flag = row.ref_message_id, row.ref_flag
            acc = self.config.account(row.account_id)
        if not ref or flag not in ("answered", "forwarded") or acc is None:
            return
        try:
            # as the sender: a mail two users have is flagged in the sender's mailboxes only
            with tenancy.as_user(acc.owner_id):
                r = self.actions.perform(flag, [(ref, None)])
            if r.failed:
                log.info("flag %s on message %s: %s", flag, ref, r.failed[0].get("error"))
        except ActionError as exc:
            log.info("flag %s on message %s: %s", flag, ref, exc)

    def _after_send(self, outgoing_id: int) -> None:
        self.append_sent(outgoing_id)
        self.flag_original(outgoing_id)

    def cleanup_drafts(self) -> int:
        days = self.config.compose.draft_retention_days
        if not days:
            return 0
        cutoff = self.clock() - timedelta(days=days)
        with session_scope(self.factory) as s:
            ids = list(s.scalars(select(Draft.id).where(Draft.state == "editing", Draft.updated_at < cutoff)))
            if ids:
                s.execute(delete(DraftAttachment).where(DraftAttachment.draft_id.in_(ids)))
                s.execute(delete(Draft).where(Draft.id.in_(ids)))
            return len(ids)
