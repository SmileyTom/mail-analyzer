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
    assert page.index('data-side="newsletters"') < page.index('data-side="all"')
    for key in ("inbox", "newsletters", "all", "deleted", "uploads", "searches", "tags"):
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
    # no JSON at all is a bad request, not an error of the app (SR8 A8-05)
    assert web.post("/settings/sidebar", headers=ORIGIN, content=b"x").status_code == 400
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


# ------------------------------------------------------------------ tags
def _tags(web, spec: dict[str, int]):
    """Tag messages 1..n with each name (n = the wanted count)."""
    for name, n in spec.items():
        for mid in range(1, n + 1):
            assert web.post(f"/messages/{mid}/tags", headers=ORIGIN, json={"name": name}).status_code == 200


@pytest.fixture
def many(tmp_path, monkeypatch, factory, store, clock):
    monkeypatch.setenv("TEST_PW", "secret")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("MA_AUTH_PASSWORD", "pw")
    acc = AccountConfig(id="test", preset="gmx", username="me@gmx.de", password_env="TEST_PW")
    imap = FakeIMAP()
    for i in range(1, 6):
        imap.add("INBOX", make_raw(i))
    AccountSyncer(acc, factory, store, clock=clock).run(imap)
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path), accounts=[acc])
    with TestClient(webapp.app) as c:
        c.auth = ("admin", "pw")
        c.factory = factory
        yield c


def _group(page: str) -> str:
    start = page.rindex("<div", 0, page.index('data-side="tags"'))
    return page[start:page.index('data-fold="test"', start)]


def _names(group: str) -> list[str]:
    import re
    return re.findall(r'aria-label="Farbe ändern – ([^"]+)"', group)


def test_few_tags_show_all_without_tools(many):
    _tags(many, {"Bank": 1, "Arzt": 3, "Ärger": 2})
    g = _group(many.get("/mail").text)
    assert _names(g) == ["Arzt", "Ärger", "Bank"]            # most used first, then by name
    assert "tag-tools" not in g and "tag-all" not in g and " limited" not in g


def test_many_tags_show_the_most_used_first(many):
    spec = {f"T{i:02d}": 1 for i in range(1, 11)} | {"Oft": 5, "Mittel": 3}
    _tags(many, spec)
    g = _group(many.get("/mail").text)
    names = _names(g)
    assert names[:2] == ["Oft", "Mittel"] and len(names) == 12
    assert "fold-group tag-group limited" in g and 'class="tag-filter"' in g
    assert "Alle 12 anzeigen" in g
    rows = g.split('class="nav-row tag-row')[1:]
    assert all(" more" not in r.split('"')[0] for r in rows[:8])
    assert all(r.startswith(" more") for r in rows[8:])
    # by name (cookie of the sort switch), all shown (fold cookie)
    many.cookies.set("ma_tagsort", "name")
    many.cookies.set("ma_fold", "%3Atags-all")
    g = _group(many.get("/mail").text)
    assert _names(g) == ["Mittel", "Oft"] + [f"T{i:02d}" for i in range(1, 11)]
    assert " limited" not in g and 'data-order="name" aria-pressed="true"' in g


def test_eleven_tags_limit_without_filter(many):
    _tags(many, {f"T{i:02d}": 1 for i in range(1, 12)})
    g = _group(many.get("/mail").text)
    assert " limited" in g and "tag-filter" not in g and "tag-order" in g


def test_unused_tags_come_last_and_dimmed(many):
    from sqlalchemy import delete
    from mailanalyzer.models import MessageTag, Tag
    _tags(many, {"Alt": 1, "Neu": 2})
    with many.factory() as s:       # the mail of "Alt" went away, the tag stayed
        alt = s.query(Tag).filter_by(name="Alt").one()
        s.execute(delete(MessageTag).where(MessageTag.tag_id == alt.id))
        s.commit()
    assert _names(_group(many.get("/mail").text)) == ["Neu"]        # not in this view
    g = _group(many.get("/mail?view=all").text)
    assert _names(g) == ["Neu", "Alt"]
    assert 'tag-row unused" data-key="alt" data-count="0"' in g


def test_tags_and_searches_fold(many):
    _tags(many, {"Bank": 1})
    many.post("/searches", headers=ORIGIN, json={"name": "Neu", "query": "is:unread"})
    page = many.get("/mail").text
    assert 'class="group fold-group" data-side="searches" data-fold=":searches"' in page
    assert 'class="group fold-group tag-group" data-side="tags" data-fold=":tags"' in page
    many.cookies.set("ma_fold", "%3Atags%2C%3Asearches%2Ctest")
    page = many.get("/mail").text
    assert 'fold-group folded" data-side="searches"' in page
    assert 'fold-group tag-group folded" data-side="tags"' in page
    assert 'acc-group fold-group folded" data-account="test"' in page
    assert '<span class="count fold-count">1</span>' in page        # the number shows when folded


def test_sort_key_ignores_case_and_accents():
    from mailanalyzer.web.app import tag_sort_key
    assert tag_sort_key("Ärger") == "arger" and tag_sort_key("ÉCOLE") == "ecole"
