from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest

from mailanalyzer.config import AccountConfig
from mailanalyzer.db import init_db, make_engine, make_session_factory
from mailanalyzer.storage import RawStore
from mailanalyzer.sync import AccountSyncer

# TestClient sends "Host: testserver"; without a login only allowed names get an answer
os.environ.setdefault("MA_ALLOWED_HOSTS", "testserver")


class Clock:
    def __init__(self):
        self.now = datetime(2025, 6, 1, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def advance(self, seconds: int):
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def as_admin():
    """Run the test for the first admin, like web requests and the assistant do
    (per-user state of a message is refused in system context)."""
    from mailanalyzer import tenancy
    with tenancy.as_user(1):
        yield


@pytest.fixture(autouse=True)
def _fresh_login_counters(monkeypatch):
    """Failed logins are counted per address for 15 minutes – all tests share one.
    The wait after a failure is off (test_login_failure_waits checks it)."""
    from mailanalyzer.web import app as webapp
    monkeypatch.setattr(webapp, "LOGIN_FAIL_DELAY", 0)
    webapp._failures.clear()
    webapp._lockouts.clear()
    yield
    webapp._failures.clear()
    webapp._lockouts.clear()


@pytest.fixture(autouse=True)
def _no_background_health_checks(monkeypatch):
    """The admin pages start the web health checks in a thread – not in tests (test_health)."""
    from mailanalyzer import health
    monkeypatch.setattr(health, "maybe_web_checks", lambda app: None)
    health._signs.clear()
    health._proxy_peers.clear()


@pytest.fixture(autouse=True)
def _no_setup_wizard(monkeypatch):
    """Fresh test databases would start the setup wizard; its own tests turn it on."""
    monkeypatch.setenv("MA_SETUP", "off")


@pytest.fixture(autouse=True)
def _messages_belong_to_admin(request):
    """Most tests insert messages directly (no sync/upload/send) – give those
    to the admin so the per-user filter shows them as in a single-user install.
    Tests of the real ownership use the marker ``real_access``."""
    if request.node.get_closest_marker("real_access"):
        yield
        return
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    from mailanalyzer.models import Message, grant

    def grant_admin(session, flush_context, instances):
        new = [o for o in session.new if isinstance(o, Message)]
        if new:
            session.info.setdefault("_grant_admin", []).extend(new)

    def after(session, flush_context):
        pending = session.info.pop("_grant_admin", [])
        for m in pending:
            grant(session, 1, m.id)

    event.listen(Session, "before_flush", grant_admin)
    event.listen(Session, "after_flush_postexec", after)
    yield
    event.remove(Session, "before_flush", grant_admin)
    event.remove(Session, "after_flush_postexec", after)


@pytest.fixture
def factory(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path}/test.db")
    init_db(engine)
    return make_session_factory(engine)


@pytest.fixture
def store(tmp_path):
    return RawStore(tmp_path / "raw")


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def account_cfg(monkeypatch):
    monkeypatch.setenv("TEST_PW", "secret")
    return AccountConfig(id="test", preset="gmx", username="me@gmx.de",
                         password_env="TEST_PW", deletion_grace=600)


@pytest.fixture
def syncer(account_cfg, factory, store, clock):
    return AccountSyncer(account_cfg, factory, store, clock=clock)
