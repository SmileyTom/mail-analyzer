"""Several users on one installation: who is asking.

The user of the current request (web login, MCP access key, ``--user`` of the
stdio server) sits in a context variable. While it is set, every ORM query is
limited to that user's rows automatically – lists, ``Session.get``, counts,
bulk UPDATE/DELETE, relationship loads (see ``models._limit_to_user``). A
forgotten filter in a route therefore cannot show another user's mail.

``None`` means system context: worker, sync, backup, migrations and the admin
pages that need totals. Code that runs there sees all rows and has to pass
the owner explicitly where it creates user data.

Starlette copies context variables into the thread pool, so
``run_in_threadpool`` keeps the user; ``threading.Thread`` does not, so
background threads always start in system context.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator

ADMIN_ID = 1  # created by migration 0014; owns everything from before multi-user

_current: ContextVar[int | None] = ContextVar("mailanalyzer_user", default=None)


def user_id() -> int | None:
    """The user the current code runs for, or None (system context)."""
    return _current.get()


def owner_default() -> int:
    """Owner of a new row when none is given: the current user, in system
    context the admin (single-user installations, config.yaml accounts)."""
    uid = _current.get()
    return ADMIN_ID if uid is None else uid


def set_user(uid: int | None):
    """Set for the rest of this context (middleware); returns the reset token."""
    return _current.set(uid)


@contextmanager
def as_user(uid: int | None) -> Iterator[None]:
    token = _current.set(uid)
    try:
        yield
    finally:
        _current.reset(token)


def system():
    """Run a block without the per-user filter (totals for the admin, worker code)."""
    return as_user(None)
