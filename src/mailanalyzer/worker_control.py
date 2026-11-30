"""Small control channel between web UI and worker (separate processes).

The web UI writes a ``Setting`` row ``retry:<account>``; the worker polls
for it while an account is paused and removes it when it acts on it.
"""

from __future__ import annotations

from sqlalchemy.orm import Session, sessionmaker

from .db import session_scope
from .models import Setting

RETRY_PREFIX = "retry:"


def take_retry_request(factory: sessionmaker[Session], account_id: str) -> bool:
    """True (once) if the user asked to retry this account."""
    with session_scope(factory) as s:
        row = s.get(Setting, RETRY_PREFIX + account_id)
        if row is None:
            return False
        s.delete(row)
        return True
