"""Brings an existing archive to the search index of migration 0040, in the background:
first the names of the attachments, then the index itself. The search uses the old
index until the new one is complete (``search.backend``)."""

from __future__ import annotations

import logging
import threading

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session, sessionmaker

from .db import session_scope
from .models import Message
from .parsing import attachment_names, mime_parts
from .storage import RawStore

log = logging.getLogger("mailanalyzer.searchindex")

_LOCK = 742_340      # arbitrary pg advisory lock id: one worker builds
INDEX = ("CREATE INDEX CONCURRENTLY ix_message_words ON message USING gin "
         "(ma_words(subject, from_name::text, from_addr::text, to_addrs, attachment_names, body_text))")
VALID = ("SELECT indisvalid FROM pg_index WHERE indexrelid = to_regclass('ix_message_words')")


def backfill_names(factory: sessionmaker[Session], store: RawStore, stop: threading.Event | None = None,
                   batch: int = 200) -> int:
    """Names of the attachments of mail that was stored before 0040."""
    done = 0
    while not (stop and stop.is_set()):
        with factory() as s:
            rows = s.execute(select(Message.id, Message.sha256).where(
                Message.has_attachments.is_(True), Message.attachment_names.is_(None))
                .order_by(Message.id).limit(batch)).all()
        if not rows:
            break
        found = []
        for mid, sha in rows:        # reading the files holds no database connection
            try:
                names = attachment_names(mime_parts(store.get(sha)))
            except Exception:
                names = ""           # the file is gone or unreadable
            found.append({"id": mid, "attachment_names": names})
        with session_scope(factory) as s:
            s.execute(update(Message), found)
        done += len(rows)
    return done


def build(factory: sessionmaker[Session]) -> bool:
    """The new index, without blocking anything; the old one goes afterwards. True when it is in place."""
    engine = factory.kw["bind"]
    if engine.dialect.name != "postgresql":
        return True
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT", no_rls=True) as c:
        if not c.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": _LOCK}):
            return False
        try:
            valid = c.scalar(text(VALID))
            if not valid:
                if valid is False:       # left over from an interrupted attempt
                    c.execute(text("DROP INDEX CONCURRENTLY IF EXISTS ix_message_words"))
                log.info("building the new search index")
                c.execute(text("SET client_min_messages = error"))      # "word is too long to be indexed"
                c.execute(text(INDEX))
                c.execute(text("RESET client_min_messages"))
                c.execute(text("ANALYZE message"))
                log.info("new search index in use")
            c.execute(text("DROP INDEX CONCURRENTLY IF EXISTS ix_message_fts"))
        finally:
            c.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK})
    return True


def loop(factory: sessionmaker[Session], store: RawStore, stop: threading.Event) -> None:
    """Runs until everything is in place, then ends."""
    while True:
        try:
            n = backfill_names(factory, store, stop)
            if n:
                log.info("names of attachments read for %s messages", n)
            if stop.is_set() or build(factory):
                return
        except Exception:
            log.exception("preparing the search index failed, trying again later")
        if stop.wait(300):
            return
