"""Tag filter above the message list: narrows the current folder or view to mails with
one of the tags, all of them, or none; the sidebar lists the tags of the view."""

from __future__ import annotations

import html
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from mailanalyzer import tenancy
from mailanalyzer.actions import ActionService, ImapPool
from mailanalyzer.config import AccountConfig, AppConfig, UIConfig
from mailanalyzer.db import session_scope
from mailanalyzer.models import Folder, Message, MessageTag, Tag
from mailanalyzer.search import TagFilter, parse, tag_query
from mailanalyzer.sync import AccountSyncer

from fake_imap import FakeFolder, FakeIMAP, make_raw

ORIGIN = {"origin": "http://testserver"}


@pytest.fixture
def web(tmp_path, monkeypatch, factory, store, clock):
    """INBOX: mails 1–4 (3 and 4 answer 2: one conversation), Projekte: mail 5."""
    monkeypatch.setenv("TEST_PW", "secret")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("MA_AUTH_PASSWORD", "pw")
    acc = AccountConfig(id="test", preset="gmx", username="me@gmx.de", password_env="TEST_PW", mode="read_write")
    imap = FakeIMAP(writable=True)
    for name in ("Archiv", "Projekte"):
        imap.folders[name] = FakeFolder()
    reply = "References: <msg2@example.org>\r\nIn-Reply-To: <msg2@example.org>\r\n"
    for i in range(1, 5):
        imap.add("INBOX", make_raw(i, extra=reply if i > 2 else ""))
    imap.add("Projekte", make_raw(5))
    AccountSyncer(acc, factory, store, clock=clock).run(imap)
    cfg = AppConfig(data_dir=str(tmp_path), accounts=[acc])
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = cfg
    webapp.app.state.actions = ActionService(cfg, factory, ImapPool(lambda c: imap), store)
    with TestClient(webapp.app) as c:
        c.auth = ("admin", "pw")
        c.imap, c.factory = imap, factory
        with session_scope(factory) as s:
            c.mid = {int(m.subject.rsplit(" ", 1)[1]): m.id for m in s.scalars(select(Message))}
            c.folder = {f.name: f.id for f in s.scalars(select(Folder))}
        yield c
    del webapp.app.state.actions


def _tag(web, name: str, *mails: int) -> int:
    for n in mails:
        r = web.post(f"/messages/{web.mid[n]}/tags", headers=ORIGIN, json={"name": name})
        assert r.status_code == 200
    return r.json()["id"]


def _shown(web, **params) -> list[int]:
    r = web.get("/mail", params=params)
    assert r.status_code == 200
    by_id = {v: k for k, v in web.mid.items()}
    return sorted(by_id[int(i)] for i in re.findall(r'<li class="msg[^>]*?data-id="(\d+)"', r.text, re.S))


def _bar(page: str) -> str:
    return html.unescape(page[page.index('<div class="filter-bar"'):page.index('<ul class="messages">')])


def _side(page: str) -> str:
    return html.unescape(page[page.index('<aside class="sidebar">'):page.index("</aside>")])


def _set(web, **values):
    form = {"group": "display", "layout": "three_column", "theme": "system", "density": "comfortable",
            "page_size": "100", "visible_tabs": ["message"], **values}
    r = web.post("/settings", headers={**ORIGIN, "accept": "application/json"}, data=form)
    assert r.status_code == 200, r.text


def test_any_all_and_untagged_in_a_folder(web):
    a, b = _tag(web, "Rechnung", 1, 2, 5), _tag(web, "Steuer", 2, 3)
    inbox = web.folder["INBOX"]
    assert _shown(web, folder=inbox) == [1, 2, 3, 4]
    assert _shown(web, folder=inbox, tags=a) == [1, 2]             # not mail 5 of the other folder
    assert _shown(web, view="inbox", tags=a) == [1, 2]
    assert _shown(web, view="all", tags=a) == [1, 2, 5]
    assert _shown(web, folder=inbox, tags=f"{a},{b}") == [1, 2, 3]
    assert _shown(web, folder=inbox, tags=f"{a},{b}", match="all") == [2]
    assert _shown(web, folder=inbox, tags="none") == [4]
    assert _shown(web, folder=inbox, tags=f"{b},none") == [2, 3, 4]


def test_filter_from_the_address_is_read_strictly():
    f = TagFilter.parse("3, 7,3,x,-1,none,99999999999", "all")
    assert f.ids == (3, 7) and f.untagged and not f.all            # "none" and "all" exclude each other
    assert TagFilter.parse("3,7", "all").params == {"tags": "3,7", "match": "all"}
    assert TagFilter.parse("3", "all").params == {"tags": "3", "match": None}
    assert TagFilter.parse("3,7", "all").without(3).params == {"tags": "7", "match": None}
    for junk in ("", None, 5, ["3"], "abc", "²"):
        assert not TagFilter.parse(junk)
    assert len(TagFilter.parse(",".join(map(str, range(200)))).ids) == 50


def test_a_deleted_tag_stays_visible_in_the_filter(web):
    a = _tag(web, "Rechnung", 1)
    web.post(f"/tags/{a}/delete", headers={**ORIGIN, "accept": "application/json"})
    page = web.get("/mail", params={"view": "inbox", "tags": a}).text
    assert "gelöschter Tag" in _bar(page) and "Keine Mail passt hier zum Tag-Filter." in page
    assert _shown(web, view="inbox", tags=a) == []


def test_search_starts_in_the_filtered_view(web):
    a = _tag(web, "Rechnung", 1, 5)
    inbox = web.folder["INBOX"]
    assert _shown(web, folder=inbox, q="subject:message") == [1, 2, 3, 4, 5]        # everywhere, as ever
    assert _shown(web, folder=inbox, q="subject:message", tags=a) == [1]
    assert _shown(web, folder=inbox, q="subject:message", tags=a, scope="all") == [1, 5]
    # taking the filter away keeps the place searched, although the default differs
    here = _bar(web.get("/mail", params={"folder": inbox, "q": "subject:message", "tags": a}).text)
    assert re.search(r'filter-reset" href="[^"]*scope=here', here)
    everywhere = _bar(web.get("/mail", params={"folder": inbox, "q": "subject:message"}).text)
    assert re.search(r'data-base="[^"]*scope=all', everywhere)
    # the search field sends the filter along
    page = web.get("/mail", params={"folder": inbox, "tags": a}).text
    assert f'<input type="hidden" name="tags" value="{a}">' in page


def test_bar_links(web):
    _tag(web, "Rechnung", 1)
    page = web.get("/mail").text
    assert "filter-open" in _bar(page) and "filter-chip" not in _bar(page) and "filter-reset" not in _bar(page)
    a, b = _tag(web, "Rechnung", 2), _tag(web, "Steuer", 2)
    one = _bar(web.get("/mail", params={"tags": a}).text)
    assert one.count("filter-chip") == 1 and "filter-match" not in one and "filter-reset" in one
    two = _bar(web.get("/mail", params={"tags": f"{a},{b}", "match": "all"}).text)
    assert two.count("filter-chip") == 2 and "filter-match" in two
    # paging and opening a mail keep the filter
    web_page = html.unescape(web.get("/mail", params={"tags": f"{a},{b}", "match": "all"}).text)
    assert re.search(rf'href="/mail\?[^"]*tags={a}%2C{b}&match=all[^"]*msg=|href="/mail\?msg=[^"]*tags={a}%2C{b}&match=all',
                     web_page)


def test_no_tags_no_bar(web):
    page = web.get("/mail").text
    assert re.search(r'<div class="filter-bar"[^>]* hidden>', page)


def test_folder_change_clears_or_keeps(web):
    a = _tag(web, "Rechnung", 1)
    web.post("/searches", headers=ORIGIN, json={"name": "Neu", "query": "is:unread"})
    side = _side(web.get("/mail", params={"tags": a}).text)
    assert "tags=" not in side           # the tag itself links to the view without the filter
    _set(web, tag_filter="keep")
    side = _side(web.get("/mail", params={"tags": a}).text)
    assert f'/mail?folder={web.folder["Projekte"]}&tags={a}"' in side
    assert f'/mail?view=all&tags={a}"' in side
    # saved searches in the sidebar start without it
    assert len(re.findall(r'href="/mail\?view=all&q=[^"]*tags=', side)) == 0
    assert re.findall(r'href="([^"]*tags=[^"]*)"', _side(web.get("/mail").text)) == [f"/mail?view=inbox&tags={a}"]
    # a form without the field (older page still open) changes nothing
    _set(web)
    assert 'value="keep" selected' in web.get("/settings?tab=display").text
    r = web.post("/settings", headers={**ORIGIN, "accept": "application/json"},
                 data={"group": "display", "tag_filter": "x", "layout": "three_column", "theme": "system",
                       "density": "comfortable", "page_size": "100"})
    assert r.status_code == 422
    assert UIConfig().tag_filter == "clear"


def test_choice_counts_the_view(web):
    a, b = _tag(web, "Rechnung", 1, 2, 5), _tag(web, "Projekt", 5)

    def counts(**params):
        page = web.get("/mail/tags", params=params).text
        return {v: int(n) for v, n in re.findall(r'value="(\w+)".*?class="count"[^>]*>(\d+)<', page, re.S)}
    assert counts(folder=web.folder["INBOX"]) == {str(a): 2, str(b): 0, "none": 2}
    assert counts(view="all") == {str(a): 3, str(b): 1, "none": 2}
    # the numbers are those before the filter, and the active tags are ticked
    page = web.get("/mail/tags", params={"view": "all", "tags": f"{a},none"}).text
    assert page.count(" checked") == 2 and counts(view="all", tags=a)[str(b)] == 1
    assert counts(folder=web.folder["INBOX"], q="subject:message", scope="all")[str(b)] == 1
    assert counts(folder=web.folder["INBOX"], q="subject:message", scope="here")[str(b)] == 0
    assert web.get("/mail/tags", params={"folder": 9999}).status_code == 404


def test_conversation_actions_only_reach_matching_mails(web):
    a = _tag(web, "Rechnung", 2, 3)
    _set(web, threads="on")
    page = web.get("/mail", params={"folder": web.folder["INBOX"], "tags": a}).text
    row = re.search(rf'<li class="msg[^>]*?data-id="{web.mid[3]}" data-loc="(\d+)" data-thread="(\d+)"', page, re.S)
    assert row and row.group(2) == "2"          # 2 of the 3 mails of the conversation match
    item = {"message_id": web.mid[3], "location_id": int(row.group(1)), "thread": True}
    r = web.post("/actions", headers=ORIGIN, json={"purpose": "archive", "items": [item], "tags": str(a)}).json()
    assert sorted(r["done"]) == sorted([web.mid[2], web.mid[3]])
    assert _shown(web, folder=web.folder["INBOX"]) == [1, 4]


def test_the_mail_itself_is_always_part_of_the_action(web):
    a = _tag(web, "Rechnung", 2, 3)
    page = web.get("/mail", params={"folder": web.folder["INBOX"]}).text
    loc = re.search(rf'data-id="{web.mid[4]}" data-loc="(\d+)"', page).group(1)
    item = {"message_id": web.mid[4], "location_id": int(loc), "thread": True}      # its tag was just removed
    r = web.post("/actions", headers=ORIGIN, json={"purpose": "archive", "items": [item], "tags": str(a)}).json()
    assert sorted(r["done"]) == sorted(web.mid[n] for n in (2, 3, 4))


def test_tags_are_clickable_in_list_and_mail(web):
    a = _tag(web, "Rechnung", 1)
    assert re.search(rf'class="tag small" role="button"[^>]*data-tag-id="{a}"', web.get("/mail").text)
    assert f'class="tag-name" data-tag-id="{a}"' in web.get(f"/messages/{web.mid[1]}/pane").text


@pytest.mark.parametrize("name", ['5" Rohr', "a\\b", 'x\\" y', "O'Neil", "zwei Worte"])
def test_sidebar_link_finds_any_tag_name(web, name):
    assert parse(tag_query(name)).filters == [("tag", name, False)]
    _tag(web, name, 1)
    _set(web, sidebar_form="1", sidebar_show=["tags"])           # every tag, whatever the view
    side = _side(web.get("/mail").text)
    href = re.search(r'class="nav" href="(/mail\?view=all&q=tag[^"]*)"', side).group(1)
    assert len(re.findall('<li class="msg', web.get(href).text)) == 1


def test_only_own_tags_count(web):
    """Another user's tag on a shared mail neither matches nor makes it "tagged"."""
    with tenancy.system(), session_scope(web.factory) as s:
        other = Tag(owner_id=2, name="Fremd-ANNA")
        s.add(other)
        s.flush()
        s.add(MessageTag(message_id=web.mid[1], tag_id=other.id))
        oid = other.id
    assert _shown(web, view="inbox", tags=oid) == []
    assert _shown(web, view="inbox", tags="none") == [1, 2, 3, 4]
    page = web.get("/mail/tags", params={"tags": oid}).text
    assert "Fremd" not in page and re.search(r'value="none".*?class="count"[^>]*>4<', page, re.S)
    assert "Fremd" not in web.get("/mail", params={"tags": oid}).text
