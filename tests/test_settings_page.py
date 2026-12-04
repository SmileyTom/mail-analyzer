"""Settings page: tabs and group-wise autosave."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from mailanalyzer.config import AppConfig
from mailanalyzer.settings import effective_ui
from mailanalyzer.web import app as webapp

JSON = {"origin": "http://testserver", "accept": "application/json"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    with TestClient(webapp.app) as c:
        yield c


def ui(c):
    with c.app.state.factory() as s:
        return effective_ui(s, c.app.state.config)


def test_tabs_and_mailbox_first(client):
    page = client.get("/settings").text
    assert 'data-panel="accounts" >' in page or 'data-panel="accounts">' in page   # visible by default
    assert "Noch kein Postfach verbunden" in page and "einrichten" in page
    assert 'data-panel="display" hidden' in page
    assert 'data-panel="backup" >' in client.get("/settings?tab=backup").text or \
        'data-panel="backup">' in client.get("/settings?tab=backup").text


def test_autosave_groups_only_touch_their_fields(client):
    r = client.post("/settings", headers=JSON, data={"group": "view", "view": "simple", "simple_strict": "on"})
    assert r.json() == {"ok": True}
    assert ui(client).view == "simple" and ui(client).simple_strict and not ui(client).simple_explanations
    r = client.post("/settings", headers=JSON, data={
        "group": "display", "language": "de", "theme": "dark", "layout": "three_column",
        "density": "compact", "page_size": "80", "visible_tabs": ["message"]})
    assert r.json()["ok"] and ui(client).theme == "dark" and ui(client).view == "simple"   # view untouched
    r = client.post("/settings", headers=JSON, data={"group": "display", "page_size": "5", "layout": "three_column",
                                                     "theme": "dark", "density": "compact"})
    assert r.status_code == 422 and "page_size" in r.json()["error"]
    r = client.post("/settings", headers=JSON, data={"group": "features", "upload_enabled": "on",
                                                     "undo_seconds": "20", "upload_retention_days": "9"})
    assert r.json()["ok"] and client.app.state.config.compose.undo_seconds == 20
    # the backup password is never saved with the autosave group (SR4 E4-02) …
    r = client.post("/settings", headers=JSON, data={"group": "backup", "backup_password": "x" * 20})
    assert r.json()["ok"] and not webapp._backup_password_set(client.app.state.config)
    # … but in its own form, typed twice
    r = client.post("/settings", headers=JSON, data={"group": "backup_password", "backup_password": "short",
                                                     "backup_password2": "short"})
    assert r.status_code == 422 and "16" in r.json()["error"]
    r = client.post("/settings", headers=JSON, data={"group": "backup_password", "backup_password": "x" * 20,
                                                     "backup_password2": "x" * 19 + "y"})
    assert r.status_code == 422 and not webapp._backup_password_set(client.app.state.config)
    r = client.post("/settings", headers=JSON, data={"group": "backup_password", "backup_password": "x" * 20,
                                                     "backup_password2": "x" * 20})
    assert r.json()["ok"] and client.app.state.config.backup.password() == "x" * 20
    # without JavaScript: redirect back to the same tab
    r = client.post("/settings", headers={"origin": "http://testserver"},
                    data={"group": "backup", "backup_run_at": "04:00"}, follow_redirects=False)
    assert r.headers["location"] == "/settings?tab=backup&saved=1"
