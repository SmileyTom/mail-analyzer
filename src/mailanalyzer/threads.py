"""Conversation (thread) keys.

A thread is identified by its root message: the first Message-ID in
``References`` (RFC 5322 keeps the root there), else ``In-Reply-To``, else
the message's own Message-ID. Replies therefore share the key of the mail
they started from. Subjects are deliberately not used – "Re: Rechnung"
from different senders must not be merged.

The key is a SHA-1 of the normalised Message-ID (fixed length, indexable).
"" marks a message without any usable ID: it forms a thread of its own.
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading
from email.parser import BytesHeaderParser
from email.policy import compat32

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .db import session_scope
from .models import Message
from .storage import RawStore

log = logging.getLogger("mailanalyzer.threads")

_MSGID = re.compile(r"<([^<>\s]+)>")


def _ids(value: str | None) -> list[str]:
    return [m.lower() for m in _MSGID.findall(value or "")]


def key_from_headers(references: str | None, in_reply_to: str | None, message_id: str | None) -> str:
    root = (_ids(references) or _ids(in_reply_to) or _ids(message_id) or [""])[0]
    if not root and message_id and message_id.strip():
        root = message_id.strip().strip("<>").lower()  # Message-ID without brackets
    return hashlib.sha1(root.encode()).hexdigest() if root else ""


def key_from_raw(raw: bytes) -> str:
    end = raw.find(b"\r\n\r\n")
    if end < 0:
        end = raw.find(b"\n\n")
    head = raw if end < 0 else raw[:end + 2]
    try:
        msg = BytesHeaderParser(policy=compat32).parsebytes(head)
        return key_from_headers(str(msg.get("References") or ""), str(msg.get("In-Reply-To") or ""),
                                str(msg.get("Message-ID") or ""))
    except Exception:  # broken headers: the message is its own thread
        return ""


def backfill(factory: sessionmaker[Session], store: RawStore, stop: threading.Event | None = None,
             batch: int = 500) -> int:
    """Compute missing keys for messages stored before threads existed."""
    done = 0
    while not (stop and stop.is_set()):
        with session_scope(factory) as s:
            msgs = list(s.scalars(select(Message).where(Message.thread_key.is_(None))
                                  .order_by(Message.id).limit(batch)))
            if not msgs:
                break
            for m in msgs:
                try:
                    m.thread_key = key_from_raw(store.get(m.sha256))
                except Exception:
                    m.thread_key = key_from_headers(None, None, m.message_id)
            done += len(msgs)
    if done:
        log.info("thread keys computed for %s messages", done)
    return done
