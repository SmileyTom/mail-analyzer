"""Read-only IMAP synchronisation with change history.

Guarantees:

* Folders are only opened with EXAMINE (``select_folder(readonly=True)``)
  and messages are only fetched with ``BODY.PEEK[]`` – the server state
  (flags, \\Seen, folders) is never changed, so other clients are not
  affected.
* Messages that vanish from the server stay in the archive. Their
  disappearance is recorded as an event:

  - ``moved``               the same content showed up in another folder
  - ``removed_from_folder`` gone here, but still present in another folder
  - ``deleted_on_server``   gone everywhere (after ``deletion_grace``)

  The grace period exists because a move is seen as "gone in A" and "new
  in B" – possibly in two different sync cycles.

The ``client`` argument is an ``imapclient.IMAPClient`` (or any object with
the same methods, see tests/fake_imap.py).
"""

from __future__ import annotations

import logging
import threading
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from .config import AccountConfig
from .db import session_scope
from .models import (Account, Action, Event, Folder, Location, Message, MessageUserState, SyncRun, grant,
                     state_of, utcnow)
from .threads import key_from_raw
from .parsing import Summary, body_text, summarize
from .storage import RawStore

log = logging.getLogger(__name__)

FETCH_BATCH = 50
FLAG_CHUNK = 1000
# BODY.PEEK keeps the \Seen flag untouched. Never use BODY[] / RFC822 here.
TRUNCATED = "truncated"   # marks a headers-only body in the fetch result (not an IMAP item)
FETCH_ITEMS = [b"BODY.PEEK[]", b"FLAGS", b"INTERNALDATE", b"RFC822.SIZE"]

SPECIAL_USE = {b"\\All", b"\\Archive", b"\\Drafts", b"\\Flagged", b"\\Junk", b"\\Sent", b"\\Trash"}
NOSELECT = {b"\\Noselect", b"\\NonExistent"}


def _str(v: object) -> str:
    if isinstance(v, bytes):
        return v.decode("utf-8", errors="replace")
    return str(v)


def _flags_str(flags: Iterable) -> str:
    return " ".join(sorted(_str(f) for f in flags or ()))


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _chunks(seq: list, n: int) -> Iterable[list]:
    for i in range(0, len(seq), n):
        yield seq[i : i + n]


REFETCH_KEY = "sync:refetch"     # Setting: {"accounts": [ids still to do], "done": {id: what the pass did}}


def refetch_ask(factory, account_ids: list[str], now: datetime | None = None) -> None:
    """Ask the next sync of these mailboxes to fetch originals again that are missing in the app."""
    from .models import Setting
    with session_scope(factory) as s:
        row = s.get(Setting, REFETCH_KEY) or Setting(key=REFETCH_KEY)
        value = dict(row.value or {})
        value["accounts"] = sorted(set(value.get("accounts") or []) | set(account_ids))
        value["done"] = {k: v for k, v in (value.get("done") or {}).items() if k not in account_ids}
        row.value, row.updated_at = value, now or utcnow()
        s.add(row)


def refetch_wanted(factory, account_id: str) -> bool:
    from .models import Setting
    with factory() as s:
        row = s.get(Setting, REFETCH_KEY)
        return bool(row is not None and account_id in ((row.value or {}).get("accounts") or []))


def refetch_done(factory, account_id: str, result: dict, now: datetime) -> None:
    from .models import Setting
    with session_scope(factory) as s:
        row = s.get(Setting, REFETCH_KEY, with_for_update=True)
        if row is None:
            return
        value = dict(row.value or {})
        value["accounts"] = [a for a in value.get("accounts") or [] if a != account_id]
        value["done"] = {**(value.get("done") or {}), account_id: {**result, "at": now.isoformat()}}
        row.value, row.updated_at = value, now
        s.add(row)


class SyncStopped(Exception):
    """The mailbox was taken out of the app or changed while it synced."""


class AccountSyncer:
    def __init__(
        self,
        cfg: AccountConfig,
        session_factory: sessionmaker[Session],
        store: RawStore,
        clock: Callable[[], datetime] = utcnow,
        stop: threading.Event | None = None,
        create_account: bool = True,
    ):
        # The worker passes False: the rows of the mailboxes that are set up come with the
        # configuration (appconfig.sync_accounts). A missing row then means the mailbox – or
        # its user – was deleted a moment ago, and a sync must not bring it back.
        self.create_account = create_account
        self.cfg = cfg
        self.factory = session_factory
        self.store = store
        self.clock = clock
        self.stop = stop
        self._initial = False

    def _check_stop(self) -> None:
        """Between folders and batches: a mailbox removed during its first sync would
        otherwise still fetch all its mails (minutes for a large one)."""
        if self.stop is not None and self.stop.is_set():
            raise SyncStopped(self.cfg.id)

    # ------------------------------------------------------------------ run
    def run(self, client) -> dict:
        stats: Counter = Counter()
        with session_scope(self.factory) as s:
            self._initial = self._ensure_account(s)
            run = SyncRun(account_id=self.cfg.id, started_at=self.clock())
            s.add(run)
            s.flush()
            run_id = run.id
        try:
            caps = {c.upper() for c in client.capabilities()}
            condstore = b"CONDSTORE" in caps
            folder_ids = self._sync_folder_list(client, stats)
            for fid in folder_ids:
                self._check_stop()
                with session_scope(self.factory) as s:
                    self._sync_folder(s, client, s.get(Folder, fid), condstore, stats)
            if refetch_wanted(self.factory, self.cfg.id):
                self._refetch(client, stats)
            with session_scope(self.factory) as s:
                self._reconcile(s, stats)
                from .folderroles import mark_own_sent
                own = mark_own_sent(s, self.cfg.id, self.cfg)
                if own:
                    stats["own_sent"] += own
                acc = s.get(Account, self.cfg.id)
                acc.last_sync_at = self.clock()
                acc.last_error = None
                run = s.get(SyncRun, run_id)
                run.finished_at = self.clock()
                run.status = "ok"
                run.stats = dict(stats)
                self._prune_runs(s)
        except SyncStopped:
            with session_scope(self.factory) as s:
                run = s.get(SyncRun, run_id)
                if run is not None:         # gone with the mailbox
                    run.finished_at = self.clock()
                    run.status = "stopped"
                    run.stats = dict(stats)
            raise
        except Exception as exc:
            with session_scope(self.factory) as s:
                acc = s.get(Account, self.cfg.id)
                run = s.get(SyncRun, run_id)
                if acc is None or run is None:
                    # deleted while it synced: what failed is the write into rows that are gone
                    raise SyncStopped(self.cfg.id) from exc
                run.finished_at = self.clock()
                run.status = "error"
                run.error = f"{type(exc).__name__}: {exc}"
                run.stats = dict(stats)
                acc.last_error = run.error
            raise
        if any(stats.values()):
            log.info("[%s] sync done: %s", self.cfg.id, dict(stats))
        return dict(stats)

    def _prune_runs(self, s: Session, keep: int = 500) -> None:
        cutoff = s.scalar(select(SyncRun.id).where(SyncRun.account_id == self.cfg.id)
                          .order_by(SyncRun.id.desc()).offset(keep).limit(1))
        if cutoff:
            s.execute(delete(SyncRun).where(SyncRun.account_id == self.cfg.id, SyncRun.id <= cutoff))

    def _ensure_account(self, s: Session) -> bool:
        """Create/update the account row. True if it never synced successfully."""
        acc = s.get(Account, self.cfg.id)
        if acc is None:
            if not self.create_account:
                raise SyncStopped(self.cfg.id)
            acc = Account(id=self.cfg.id, owner_id=self.cfg.owner_id)
            s.add(acc)
        acc.owner_id = self.cfg.owner_id
        acc.name = self.cfg.display_name
        acc.host = self.cfg.host or ""
        acc.username = self.cfg.username
        return acc.last_sync_at is None

    # -------------------------------------------------------------- folders
    def _sync_folder_list(self, client, stats: Counter) -> list[int]:
        now = self.clock()
        listed: dict[str, tuple[set, str | None]] = {}
        for flags, delim, name in client.list_folders():
            listed[_str(name)] = ({f if isinstance(f, bytes) else str(f).encode() for f in flags},
                                  _str(delim) if delim else None)

        to_sync: list[int] = []
        with session_scope(self.factory) as s:
            existing = {
                f.name: f
                for f in s.scalars(select(Folder).where(Folder.account_id == self.cfg.id))
            }
            for name, (flags, delim) in listed.items():
                f = existing.get(name)
                if f is None:
                    f = Folder(account_id=self.cfg.id, name=name)
                    s.add(f)
                    stats["folders_new"] += 1
                f.delimiter = delim
                f.removed_at = None
                f.selectable = not (flags & NOSELECT)
                special = next((_str(x) for x in flags & SPECIAL_USE), None)
                if name.upper() == "INBOX":
                    special = "INBOX"
                f.special_use = special
            s.flush()
            for name, f in existing.items():
                if name not in listed and f.removed_at is None:
                    # Folder deleted/renamed on the server: its messages go
                    # missing and are resolved by _reconcile like any other.
                    f.removed_at = now
                    stats["folders_removed"] += 1
                    for loc in self._active_locations(s, f.id):
                        loc.missing_since = loc.missing_since or now
            for f in s.scalars(select(Folder).where(Folder.account_id == self.cfg.id)):
                if f.removed_at is None and f.selectable and self.cfg.folders.matches(f.name):
                    to_sync.append(f.id)
        return to_sync

    @staticmethod
    def _active_locations(s: Session, folder_id: int) -> list[Location]:
        return list(
            s.scalars(
                select(Location).where(
                    Location.folder_id == folder_id, Location.removed_at.is_(None)
                )
            )
        )

    def _sync_folder(self, s: Session, client, folder: Folder, condstore: bool, stats: Counter) -> None:
        now = self.clock()
        items = [b"MESSAGES", b"UIDNEXT", b"UIDVALIDITY"]
        if condstore:
            items.append(b"HIGHESTMODSEQ")
        status = client.folder_status(folder.name, items)
        uidvalidity = int(status[b"UIDVALIDITY"])
        uidnext = int(status[b"UIDNEXT"]) if status.get(b"UIDNEXT") is not None else None
        count = int(status.get(b"MESSAGES", 0))
        hms = int(status[b"HIGHESTMODSEQ"]) if status.get(b"HIGHESTMODSEQ") is not None else None

        locs = self._active_locations(s, folder.id)
        if folder.uidvalidity is not None and folder.uidvalidity != uidvalidity:
            log.warning("[%s] UIDVALIDITY changed for %s – re-indexing", self.cfg.id, folder.name)
            s.add(Event(account_id=self.cfg.id, type="folder_reset", folder_to=folder.name,
                        details={"old_uidvalidity": folder.uidvalidity, "new_uidvalidity": uidvalidity},
                        created_at=now))
            stats["folder_resets"] += 1
        for loc in locs:
            if loc.uidvalidity != uidvalidity:
                loc.missing_since = loc.missing_since or now
        known = {loc.uid: loc for loc in locs if loc.uidvalidity == uidvalidity}
        present = sum(1 for loc in known.values() if loc.missing_since is None)

        unchanged = (
            folder.uidvalidity == uidvalidity
            and uidnext is not None
            and folder.uidnext == uidnext
            and count == present
            and (hms is None or hms == folder.highestmodseq)
        )
        if unchanged:
            folder.last_synced_at = now
            return

        client.select_folder(folder.name, readonly=True)  # EXAMINE
        current = set(client.search(["ALL"])) if count else set()

        for uid, loc in known.items():
            if uid in current:
                loc.missing_since = None
            elif loc.missing_since is None:
                loc.missing_since = now
                stats["vanished"] += 1

        # Flag changes of already known messages (read/unread, flagged, ...).
        existing_uids = sorted(current & known.keys())
        # IMAPClient only accepts explicit UIDs (no "1:*" ranges); chunks keep
        # the command line short for folders with tens of thousands of mails.
        use_changedsince = condstore and hms is not None and folder.highestmodseq
        for chunk in _chunks(existing_uids, FLAG_CHUNK):
            if use_changedsince:
                resp = client.fetch(chunk, [b"FLAGS"],
                                    modifiers=[f"CHANGEDSINCE {folder.highestmodseq}"])
            else:
                resp = client.fetch(chunk, [b"FLAGS"])
            for uid, data in resp.items():
                loc = known.get(uid)
                if loc is not None and b"FLAGS" in data:
                    loc.flags = _flags_str(data[b"FLAGS"])

        new_uids = sorted(current - known.keys())
        # First sync of the account: copies of the same content in several
        # folders are the starting state, not something that happened.
        initial = self._initial
        limit = self.cfg.max_message_mb * 1024 * 1024
        for batch in _chunks(new_uids, FETCH_BATCH):
            sizes = client.fetch(batch, [b"RFC822.SIZE"])
            huge = [u for u in batch if int(sizes.get(u, {}).get(b"RFC822.SIZE") or 0) > limit]
            resp = client.fetch([u for u in batch if u not in huge], FETCH_ITEMS) if len(huge) < len(batch) else {}
            if huge:
                resp.update(self._headers_only(client, huge, sizes))
                stats["too_large"] += len(huge)
            for uid, data in sorted(resp.items()):
                raw = data.get(b"BODY[]")
                if raw is None:
                    log.warning("[%s] %s UID %s returned no body", self.cfg.id, folder.name, uid)
                    stats["fetch_errors"] += 1
                    continue
                try:
                    with s.begin_nested():  # savepoint: one bad message doesn't kill the batch
                        self._store_new(s, folder, uidvalidity, uid, raw, data, now, stats, initial)
                except IntegrityError:
                    # the same content stored at this moment by another sync (two users with
                    # one mailbox): the row exists now – take it (SR7 C1)
                    log.info("[%s] %s UID %s: stored at the same time elsewhere – using that copy",
                             self.cfg.id, folder.name, uid)
                    with s.begin_nested():
                        self._store_new(s, folder, uidvalidity, uid, raw, data, now, stats, initial)
                except Exception as exc:
                    log.warning("[%s] %s UID %s: %s – stored with minimal metadata",
                                self.cfg.id, folder.name, uid, exc)
                    stats["parse_errors"] += 1
                    with s.begin_nested():
                        self._store_new(s, folder, uidvalidity, uid, raw, data, now, stats, initial,
                                        minimal=True)
            s.commit()  # keep progress during long initial syncs
            self._check_stop()

        folder.uidvalidity = uidvalidity
        folder.uidnext = uidnext
        folder.highestmodseq = hms
        folder.message_count = count
        folder.last_synced_at = now

    def _store_new(self, s: Session, folder: Folder, uidvalidity: int, uid: int,
                   raw: bytes, data: dict, now: datetime, stats: Counter,
                   initial: bool = False, minimal: bool = False) -> None:
        sha = self.store.put(raw)
        msg = s.scalar(select(Message).where(Message.sha256 == sha).execution_options(all_users=True))
        is_new = msg is None
        # new for this user: new content, or content only other users (or an upload) had so far
        fresh = msg is None or s.scalar(
            select(Location.id).join(Folder, Location.folder_id == Folder.id).join(Account, Folder.account_id == Account.id)
            .where(Location.message_id == msg.id, Account.owner_id == self.cfg.owner_id).limit(1)
            .execution_options(all_users=True)) is None
        if msg is not None and msg.source == "upload":
            msg.source = "imap"      # uploaded earlier, now in a mailbox: backup and statistics include it
        if is_new:
            sm = Summary(subject="(Header nicht lesbar)") if minimal else summarize(raw)
            msg = Message(
                sha256=sha, source="imap",
                size=int(data.get(b"RFC822.SIZE") or 0) if data.get(TRUNCATED) else len(raw),
                truncated=bool(data.get(TRUNCATED)),
                message_id=sm.message_id or None, subject=sm.subject or None,
                from_name=sm.from_name or None, from_addr=sm.from_addr or None,
                to_addrs=sm.to_addrs or None, date=sm.date,
                has_attachments=sm.has_attachments, attachment_names=sm.attachment_names,
                snippet=sm.snippet or None,
                body_text=None if minimal else body_text(raw),
                thread_key=key_from_raw(raw),
                first_seen_at=now,
            )
            s.add(msg)
            s.flush()
            s.add(Event(message_id=msg.id, account_id=self.cfg.id, type="discovered",
                        folder_to=folder.name, created_at=now))
            stats["new"] += 1
        elif (gone := s.get(MessageUserState, (self.cfg.owner_id, msg.id))) is not None \
                and gone.deleted_on_server_at is not None:
            # Came back after it had been recorded as deleted for this user (e.g.
            # restored from a backup or re-uploaded by another client).
            s.add(Event(message_id=msg.id, account_id=self.cfg.id, type="restored",
                        folder_to=folder.name, created_at=now))
            gone.deleted_on_server_at = None
            is_new = True  # announced
            stats["restored"] += 1
        else:
            stats["known_content"] += 1
            # Moved by our own action without COPYUID: link it, no extra event.
            act = s.scalar(select(Action).where(
                Action.message_id == msg.id, Action.account_id == self.cfg.id,
                Action.kind == "move", Action.status == "done",
                Action.target_folder == folder.name, Action.result_uid.is_(None))
                .order_by(Action.id.desc()).limit(1))
            if act is not None:
                act.result_uid = int(uid)
                is_new = True  # announced by the action's own "moved" event
        internaldate = _aware(data.get(b"INTERNALDATE"))
        if internaldate is not None and (msg.delivered_at is None or internaldate < _aware(msg.delivered_at)):
            msg.delivered_at = internaldate
        s.add(Location(
            message_id=msg.id, folder_id=folder.id, uidvalidity=uidvalidity, uid=int(uid),
            flags=_flags_str(data.get(b"FLAGS", ())),
            internaldate=internaldate,
            first_seen_at=now, announced=is_new or initial,
        ))
        grant(s, self.cfg.owner_id, msg.id)
        s.flush()
        if fresh and not initial and folder.special_use == "INBOX" and b"\\Seen" not in data.get(b"FLAGS", ()):
            from . import notify
            notify.mail_arrived(s, self.cfg.owner_id, msg.id, self.cfg.id, internaldate, now)

    # ------------------------------------------------ originals back from the server
    def _refetch(self, client, stats: Counter) -> None:
        """Mails the database knows whose original is missing in the app (after a full backup
        was read into a new installation and the archives of the mailboxes did not hold
        everything): fetched again where they still lie in this mailbox. A mail is only stored
        if it is byte for byte what the database knows by its checksum – a server that hands
        out something else changes nothing. One pass per request (refetch_ask)."""
        from .storage import sha256_hex
        with self.factory() as s:
            rows = s.execute(
                select(Folder.name, Location.uid, Location.uidvalidity, Message.sha256, Message.truncated)
                .join(Folder, Location.folder_id == Folder.id).join(Message, Location.message_id == Message.id)
                .where(Folder.account_id == self.cfg.id, Folder.removed_at.is_(None), Folder.selectable.is_(True),
                       Location.removed_at.is_(None), Location.missing_since.is_(None))
                .order_by(Folder.name, Location.uid)).all()
        todo: dict[str, list] = {}
        seen: set[str] = set()
        for name, uid, validity, sha, truncated in rows:
            if sha in seen or self.store.exists(sha):
                continue
            seen.add(sha)                       # one place per mail is enough
            todo.setdefault(name, []).append((uid, validity, sha, truncated))
        result = Counter(missing=len(seen))
        for name, items in todo.items():
            self._check_stop()
            try:
                info = client.select_folder(name, readonly=True)
            except Exception as exc:
                log.warning("[%s] %s: cannot be opened to fetch originals again: %s", self.cfg.id, name, exc)
                continue
            validity = int(info[b"UIDVALIDITY"])
            items = [i for i in items if i[1] == validity]      # numbered anew since: not the same mails any more
            for batch in _chunks(items, FETCH_BATCH):
                whole = [i[0] for i in batch if not i[3]]
                cut = [i[0] for i in batch if i[3]]
                resp = client.fetch(whole, [b"BODY.PEEK[]"]) if whole else {}
                if cut:
                    resp.update(self._headers_only(client, cut, client.fetch(cut, [b"RFC822.SIZE"])))
                for uid, _, sha, _ in batch:
                    raw = (resp.get(uid) or {}).get(b"BODY[]")
                    if raw is None:
                        result["gone"] += 1
                    elif sha256_hex(raw) != sha:
                        result["differs"] += 1
                    else:
                        self.store.put(raw)
                        result["fetched"] += 1
                self._check_stop()
        refetch_done(self.factory, self.cfg.id, dict(result), self.clock())
        stats["refetched"] += result["fetched"]
        log.info("[%s] originals fetched again from the server: %s", self.cfg.id, dict(result))

    def _headers_only(self, client, uids: list[int], sizes: dict) -> dict:
        """Mails above max_message_mb: the headers and a note instead of the body."""
        out = {}
        for uid, data in client.fetch(uids, [b"BODY.PEEK[HEADER]", b"FLAGS", b"INTERNALDATE"]).items():
            head = (data.get(b"BODY[HEADER]") or b"").rstrip(b"\r\n") + b"\r\n"
            mb = int(sizes.get(uid, {}).get(b"RFC822.SIZE") or 0) / 1024 / 1024
            # the same mail gives the same file (and hash) every time – a move is recognised as one
            note = (f"[mail-analyzer: Diese Mail ist {mb:.0f} MB groß – nur die Kopfzeilen wurden "
                    "übernommen. Vollständig liegt sie auf dem Mailserver.]\r\n").encode()
            log.warning("[%s] UID %s: %.0f MB – headers only", self.cfg.id, uid, mb)
            out[uid] = {**data, b"BODY[]": head + b"\r\n" + note, TRUNCATED: True,
                        b"RFC822.SIZE": sizes.get(uid, {}).get(b"RFC822.SIZE")}
        return out

    # ------------------------------------------------------------ reconcile
    def _reconcile(self, s: Session, stats: Counter) -> None:
        now = self.clock()
        grace = timedelta(seconds=self.cfg.deletion_grace)
        account_locs = (
            select(Location)
            .join(Folder, Location.folder_id == Folder.id)
            .where(Folder.account_id == self.cfg.id, Location.removed_at.is_(None))
        )

        missing = list(s.scalars(account_locs.where(Location.missing_since.is_not(None))
                                 .order_by(Location.missing_since, Location.id)))
        # the same content can sit in another user's mailbox: only this user's
        # mailboxes count as "moved there" or "still in" (their names stay theirs)
        own = set(s.scalars(select(Account.id).where(Account.owner_id == self.cfg.owner_id))) | {self.cfg.id}
        for loc in missing:
            msg = loc.message
            mine = [o for o in msg.locations if o.folder.account_id in own]
            others = [o for o in mine
                      if o is not loc and o.removed_at is None and o.missing_since is None]
            partner = next((o for o in others if not o.announced), None)
            if partner is not None:
                partner.announced = True
                loc.removed_at = now
                if partner.folder_id == loc.folder_id:
                    continue  # same folder, new UID (UIDVALIDITY reset) – not a user action
                s.add(Event(message_id=msg.id, account_id=self.cfg.id, type="moved",
                            folder_from=loc.folder.name, folder_to=partner.folder.name,
                            details=self._cross_account(partner), created_at=now))
                stats["moved"] += 1
                continue
            if now - _aware(loc.missing_since) < grace:
                continue  # wait – the move target may show up in the next cycle
            loc.removed_at = now
            pending = [o for o in mine
                       if o is not loc and o.removed_at is None and o.missing_since is not None]
            if others or pending:
                s.add(Event(message_id=msg.id, account_id=self.cfg.id, type="removed_from_folder",
                            folder_from=loc.folder.name,
                            details={"still_in": sorted(o.folder.name for o in others)},
                            created_at=now))
                stats["removed_from_folder"] += 1
            else:
                state_of(s, self.cfg.owner_id, msg.id).deleted_on_server_at = now   # for this user
                s.add(Event(message_id=msg.id, account_id=self.cfg.id, type="deleted_on_server",
                            folder_from=loc.folder.name,
                            details={"missing_since": _aware(loc.missing_since).isoformat()},
                            created_at=now))
                stats["deleted"] += 1

        unannounced = list(s.scalars(account_locs.where(
            Location.missing_since.is_(None), Location.announced.is_(False))))
        for loc in unannounced:
            if now - _aware(loc.first_seen_at) < grace:
                continue  # may still turn out to be the target of a move
            loc.announced = True
            s.add(Event(message_id=loc.message_id, account_id=self.cfg.id, type="added_to_folder",
                        folder_to=loc.folder.name, created_at=now))
            stats["added_to_folder"] += 1

    def _cross_account(self, partner: Location) -> dict | None:
        if partner.folder.account_id != self.cfg.id:
            return {"to_account": partner.folder.account_id}
        return None
