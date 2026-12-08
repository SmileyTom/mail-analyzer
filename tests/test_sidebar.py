"""Sidebar per user: entries above the mailboxes can be hidden (Settings → Display →
Sidebar or the context menu). Hiding "Hochgeladen" also removes the upload button and
dropping files on the window; in upload-only mode it stays."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from mailanalyzer.config import SIDEBAR_ITEMS, AccountConfig, AppConfig, UIConfig
from mailanalyzer.sync import AccountSyncer

from fake_imap import FakeIMAP, make_raw

ORIGIN = {"origin": "http://testserver"}


@pytest.fixture
def web(tmp_path, monkeypatch, factory, store, clock):
    monkeypatch.setenv("TEST_PW", "secret")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("MA_AUTH_PASSWORD", "pw")
    acc = AccountConfig(id="test", preset="gmx", username="me@gmx.de", password_env="TEST_PW")
    cfg = AppConfig(data_dir=str(tmp_path), accounts=[acc])
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    AccountSyncer(acc, factory, store, clock=clock).run(imap)
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = cfg
    with TestClient(webapp.app) as c:
        c.auth = ("admin", "pw")
        assert c.post("/messages/1/tags", headers=ORIGIN, json={"name": "Rechnung"}).status_code == 200
        assert c.post("/searches", headers=ORIGIN, json={"name": "Ungelesen", "query": "is:unread"}).status_code == 200
        yield c


def _display(web, shown: list[str], **extra):
    form = {"group": "display", "layout": "three_column", "theme": "system", "density": "comfortable",
            "page_size": "100", "visible_tabs": ["message"], "sidebar_form": "1", "sidebar_show": shown, **extra}
    r = web.post("/settings", headers={**ORIGIN, "accept": "application/json"}, data=form)
    assert r.status_code == 200, r.text


def test_everything_is_shown_by_default(web):
    page = web.get("/mail").text
    for key in ("inbox", "all", "deleted", "uploads", "searches", "tags"):
        assert f'data-side="{key}"' in page, key
    assert 'class="upload"' in page and 'data-upload="1"' in page
    settings = web.get("/settings?tab=display").text
    assert 'id="seitenleiste"' in settings and 'name="sidebar_show" value="uploads" checked' in settings


def test_hidden_entries_leave_the_sidebar(web):
    _display(web, ["inbox", "contacts", "all", "deleted", "uploads"])
    page = web.get("/mail").text
    assert 'data-side="tags"' not in page and 'data-side="searches"' not in page
    assert 'data-side="inbox"' in page and 'class="upload"' in page
    # the views themselves still open, e.g. from a link or the search
    assert web.get("/mail?view=all&q=tag:Rechnung").status_code == 200
    # shown again: the switch brings it back
    _display(web, list(SIDEBAR_ITEMS))
    assert 'data-side="tags"' in web.get("/mail").text


def test_hiding_uploads_removes_button_and_dropping(web):
    _display(web, ["inbox", "contacts", "all", "deleted", "searches", "tags"])
    page = web.get("/mail").text
    assert 'data-side="uploads"' not in page and "view=uploads" not in page
    assert 'class="upload"' not in page and "data-upload" not in page
    settings = web.get("/settings?tab=display").text
    assert 'name="sidebar_show" value="uploads" >' in settings      # switch off


def test_a_form_without_the_section_keeps_the_sidebar(web):
    _display(web, ["inbox"])
    r = web.post("/settings", headers={**ORIGIN, "accept": "application/json"},
                 data={"group": "display", "layout": "three_column", "theme": "dark", "density": "comfortable",
                       "page_size": "100", "visible_tabs": ["message"]})
    assert r.status_code == 200
    page = web.get("/mail").text
    assert 'data-side="all"' not in page and 'data-side="inbox"' in page


def test_context_menu_hides_one_entry(web):
    r = web.post("/settings/sidebar", headers=ORIGIN, json={"item": "deleted"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    page = web.get("/mail").text
    assert 'data-side="deleted"' not in page and 'data-side="all"' in page
    # entries this installation does not offer (no sending mailbox: no drafts) and
    # unknown names are refused
    assert web.post("/settings/sidebar", headers=ORIGIN, json={"item": "drafts"}).status_code == 400
    assert web.post("/settings/sidebar", headers=ORIGIN, json={"item": "../x"}).status_code == 400
    assert web.post("/settings/sidebar", headers=ORIGIN, json=["tags"]).status_code == 400


def test_upload_only_mode_keeps_the_upload_view(web):
    web.post("/settings/sidebar", headers=ORIGIN, json={"item": "uploads"})
    web.app.state.config = AppConfig(data_dir=web.app.state.config.data_dir)      # no mailboxes
    page = web.get("/mail?view=uploads").text
    assert "view=uploads" in page and 'class="upload"' in page and 'data-upload="1"' in page
    assert 'data-side="uploads"' not in page               # nothing to hide it with
    assert 'value="uploads"' not in web.get("/settings?tab=display").text


def test_unknown_names_are_dropped_and_order_is_fixed():
    ui = UIConfig(sidebar_hidden=["tags", "nonsense", "inbox", "tags"])
    assert ui.sidebar_hidden == ["inbox", "tags"]
