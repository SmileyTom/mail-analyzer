"""Live list updates (change marker) and date formatting in conversations."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from mailanalyzer.config import AppConfig
from mailanalyzer.models import Account, Message, SyncRun, utcnow


def test_stamp_changes_with_new_mail_and_syncs(tmp_path, monkeypatch):
    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    with TestClient(webapp.app) as c:
        first = c.get("/mail/stamp").json()["stamp"]
        assert c.get("/mail/stamp").json()["stamp"] == first          # stable while nothing happens
        with c.app.state.factory() as s:
            s.add(Message(sha256="a" * 64, size=1, source="imap", first_seen_at=utcnow()))
            s.commit()
        second = c.get("/mail/stamp").json()["stamp"]
        assert second != first
        with c.app.state.factory() as s:
            s.add(Account(id="x", name="x", host="", username="x"))   # the admin's mailbox
            s.add(SyncRun(account_id="x", status="ok", started_at=utcnow(), finished_at=utcnow()))
            s.commit()
        assert c.get("/mail/stamp").json()["stamp"] != second        # flags/moves arrive with a sync run


def test_conversation_dates_show_the_time():
    from mailanalyzer.web.app import fmt_dt
    now = datetime.now().astimezone()
    old = (now - timedelta(days=800)).replace(tzinfo=None, hour=10, minute=16).astimezone()
    assert fmt_dt(old, True) == old.strftime("%d.%m.%y")
    assert fmt_dt(old, True, True) == old.strftime("%d.%m.%y 10:16")
    today = now.replace(hour=9, minute=5)
    assert fmt_dt(today.astimezone(timezone.utc), True, True) == "09:05"
