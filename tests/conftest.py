from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from mailanalyzer.config import AccountConfig
from mailanalyzer.db import init_db, make_engine, make_session_factory
from mailanalyzer.storage import RawStore
from mailanalyzer.sync import AccountSyncer


class Clock:
    def __init__(self):
        self.now = datetime(2025, 6, 1, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def advance(self, seconds: int):
        self.now += timedelta(seconds=seconds)


@pytest.fixture(autouse=True)
def _no_setup_wizard(monkeypatch):
    """Fresh test databases would start the setup wizard; its own tests turn it on."""
    monkeypatch.setenv("MA_SETUP", "off")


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
