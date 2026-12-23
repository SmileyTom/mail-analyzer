"""Tagging several mails at once ("Tag …" in the selection bar, key t)."""

from __future__ import annotations

import re

import pytest
from sqlalchemy import select

from mailanalyzer import tenancy
from mailanalyzer.config import UIConfig
from mailanalyzer.db import session_scope
from mailanalyzer.models import Message, MessageAccess, MessageTag, Tag
from mailanalyzer.settings import save_ui

from test_tag_filter import ORIGIN, _set, _shown, _tag, web  # noqa: F401  (fixture)


def _items(web, *mails, **extra):
    return {"items": [{"message_id": web.mid[n]} for n in mails], **extra}


def _post(web, path, payload, status=200):
    r = web.post(f"/mail/tags/{path}", headers=ORIGIN, json=payload)
    assert r.status_code == status, r.text
    return r.json()


def _tags(web) -> dict[str, list[int]]:
    by_id = {v: k for k, v in web.mid.items()}
    out: dict[str, list[int]] = {}
    with tenancy.as_user(1), session_scope(web.factory) as s:
        for name, mid in s.execute(select(Tag.name, MessageTag.message_id).join(
                MessageTag, MessageTag.tag_id == Tag.id, isouter=True)):
            out.setdefault(name, []).extend([by_id[mid]] if mid else [])
    return {k: sorted(v) for k, v in out.items()}


def test_choice_shows_all_some_none(web):
    _tag(web, "Alle", 1, 2)
    _tag(web, "Einige", 1)
    _tag(web, "Keine", 5)
    r = _post(web, "choice", _items(web, 1, 2))
    assert sorted(r["ids"]) == sorted([web.mid[1], web.mid[2]])
    state = dict(re.findall(r'data-name="(\w+)">.*?data-state="(\w+)"', r["html"], re.S))
    assert state == {"alle": "all", "einige": "some", "keine": "none"}
    assert "Tags für 2 Mails" in r["html"] and "1 von 2" in r["html"]
    assert "Tags dieser Mail" in _post(web, "choice", _items(web, 1))["html"]


def test_add_new_and_existing_tag(web):
    r = _post(web, "set", _items(web, 1, 2, name="  Neu   hier ", on=True))
    assert r["name"] == "Neu hier" and sorted(r["changed"]) == sorted([web.mid[1], web.mid[2]])
    r = _post(web, "set", _items(web, 2, 3, name="neu HIER", on=True))        # same tag, any case
    assert r["changed"] == [web.mid[3]]
    assert _tags(web) == {"Neu hier": [1, 2, 3]}


def test_undo_leaves_alone_what_was_there_before(web):
    _tag(web, "Rechnung", 1)
    r = _post(web, "set", _items(web, 1, 2, 3, name="Rechnung", on=True))
    back = {"items": [{"message_id": i} for i in r["changed"]], "name": r["name"], "color": r["color"]}
    _post(web, "set", {**back, "on": False})
    assert _tags(web) == {"Rechnung": [1]}


def test_removing_the_last_one_drops_the_tag_and_undo_brings_it_back(web):
    a = _tag(web, "Rechnung", 1, 2)
    web.post(f"/tags/{a}", headers=ORIGIN, json={"color": "#123456"})
    r = _post(web, "set", _items(web, 1, 2, 3, tag_id=a, on=False))
    assert sorted(r["changed"]) == sorted([web.mid[1], web.mid[2]]) and _tags(web) == {}
    _post(web, "set", {"items": [{"message_id": i} for i in r["changed"]], "name": r["name"],
                       "color": r["color"], "on": True})
    assert _tags(web) == {"Rechnung": [1, 2]}
    with tenancy.as_user(1), session_scope(web.factory) as s:
        assert s.scalar(select(Tag.color)) == "#123456"


def test_removing_an_unknown_name_leaves_nothing_behind(web):
    assert _post(web, "set", _items(web, 1, name="Tippfehler", on=False))["changed"] == []
    assert _tags(web) == {}


def test_conversation_row_stands_for_its_mails(web):
    _set(web, threads="on")
    page = web.get("/mail", params={"folder": web.folder["INBOX"]}).text
    loc = re.search(rf'data-id="{web.mid[4]}" data-loc="(\d+)" data-thread="3"', page).group(1)
    row = {"message_id": web.mid[4], "location_id": int(loc), "thread": True}
    ids = _post(web, "choice", {"items": [row]})["ids"]
    assert sorted(ids) == sorted(web.mid[n] for n in (2, 3, 4))
    # under a filter only the mails that match; the answer names them, so the first new
    # tag ("Ohne Tag" no longer matches then) does not change what the next one reaches
    _tag(web, "Steuer", 3)
    ids = _post(web, "choice", {"items": [row], "tags": "none"})["ids"]
    assert sorted(ids) == sorted(web.mid[n] for n in (2, 4))


@pytest.mark.parametrize("payload", [{}, {"items": []}, {"items": [{"x": 1}]}, {"items": "1"}])
def test_bad_selection_is_refused(web, payload):
    _post(web, "choice", payload, 400)
    _post(web, "set", {**payload, "name": "X"}, 400)


def test_bad_tag_is_refused(web):
    _post(web, "set", _items(web, 1, name="   "), 400)
    _post(web, "set", _items(web, 1, tag_id=999), 404)
    r = _post(web, "set", _items(web, 1, name="Farbe", color="url(x)", on=True))
    assert re.fullmatch("#[0-9a-f]{6}", r["color"])


def test_only_own_mails_and_tags(web):
    with tenancy.system(), session_scope(web.factory) as s:
        other = Tag(owner_id=2, name="Fremd-ANNA")
        s.add(other)
        s.add(Message(id=777, sha256="f" * 64, size=1, source="upload"))
        s.flush()
        s.add(MessageAccess(owner_id=2, message_id=777))
        oid = other.id
    _post(web, "set", _items(web, 1, tag_id=oid, on=True), 404)
    assert "Fremd" not in _post(web, "choice", _items(web, 1))["html"]


@pytest.mark.real_access
def test_mails_of_others_are_not_found(web):
    with tenancy.system(), session_scope(web.factory) as s:
        s.add(Message(id=778, sha256="e" * 64, size=1, source="upload"))
        s.flush()
        s.add(MessageAccess(owner_id=2, message_id=778))
    _post(web, "choice", {"items": [{"message_id": 778}]}, 404)
    _post(web, "set", {"items": [{"message_id": 778}], "name": "X", "on": True}, 404)
    # mixed with own ones: only those are tagged
    assert _post(web, "set", {"items": [{"message_id": 778}, {"message_id": web.mid[1]}], "name": "X",
                              "on": True})["changed"] == [web.mid[1]]


def test_button_and_language(web):
    page = web.get("/mail").text
    assert 'data-bulk="tag"' in page and "tagassign-pop" in page
    with tenancy.as_user(1), session_scope(web.factory) as s:
        save_ui(s, web.app.state.config, UIConfig(language="en").model_dump())
    # the setting decides, not the browser
    de = {"accept-language": "de"}
    assert "Without a tag" in web.get("/mail/tags", headers=de).text
    r = web.post("/mail/tags/choice", headers={**ORIGIN, **de}, json=_items(web, 1)).json()
    assert "Tags of this message" in r["html"]


def test_other_site_cannot_tag(web):
    r = web.post("/mail/tags/set", headers={"origin": "https://evil.example"}, json=_items(web, 1, name="X", on=True))
    assert r.status_code == 403 and _shown(web, view="inbox") == [1, 2, 3, 4] and _tags(web) == {}
