"""Tags in the sidebar belong to the open view: only those that occur there, with their
number there, and a click filters it. Switched off: every tag with its total."""

from __future__ import annotations

import re

from mailanalyzer.config import SIDEBAR_ITEMS, UIConfig

from test_tag_filter import ORIGIN, _set, _shown, _side, _tag, web  # noqa: F401


def _rows(web, **params) -> dict[str, tuple[int, str, bool]]:   # noqa: F811
    """{tag: (number, link, active)} of the sidebar."""
    out = {}
    for row in _side(web.get("/mail", params=params).text).split('class="nav-row tag-row')[1:]:
        name = re.search(r'aria-label="Farbe ändern – (.*?)"><span', row).group(1)
        cls, href = re.search(r'<a class="(nav[^"]*)"[^>]*? href="([^"]*)"', row).groups()
        out[name] = (int(re.search(r'data-count="(\d+)"', row).group(1)), href, "active" in cls.split())
    return out


def _counts(web, **params) -> dict[str, int]:                    # noqa: F811
    return {name: n for name, (n, _, _) in _rows(web, **params).items()}


def test_only_the_tags_of_the_view(web):                         # noqa: F811
    _tag(web, "Rechnung", 1, 2, 5), _tag(web, "Projekt", 5)
    inbox, projects = web.folder["INBOX"], web.folder["Projekte"]
    assert _counts(web, view="inbox") == _counts(web, folder=inbox) == {"Rechnung": 2}
    assert _counts(web, folder=projects) == {"Rechnung": 1, "Projekt": 1}
    assert _counts(web, view="all") == {"Rechnung": 3, "Projekt": 1}
    assert _counts(web, view="deleted") == {}
    assert "Keine Tags in dieser Ansicht." in _side(web.get("/mail", params={"view": "deleted"}).text)


def test_a_search_shows_the_tags_of_its_results(web):            # noqa: F811
    _tag(web, "Rechnung", 1, 5), _tag(web, "Projekt", 5)
    inbox = web.folder["INBOX"]
    assert _counts(web, folder=inbox, q="subject:message") == {"Rechnung": 2, "Projekt": 1}      # everywhere
    assert _counts(web, folder=inbox, q="subject:message", scope="here") == {"Rechnung": 1}
    assert _counts(web, view="all", q="subject:nothing-like-this") == {}


def test_a_click_filters_the_view_and_a_second_one_ends_it(web):  # noqa: F811
    a, b = _tag(web, "Rechnung", 1, 2, 5), _tag(web, "Steuer", 2)
    inbox = web.folder["INBOX"]
    n, href, active = _rows(web, folder=inbox)["Rechnung"]
    assert (n, href, active) == (2, f"/mail?folder={inbox}&tags={a}", False)
    assert _shown(web, folder=inbox, tags=a) == [1, 2]
    rows = _rows(web, folder=inbox, tags=a)
    assert rows["Rechnung"] == (2, f"/mail?folder={inbox}", True)
    assert rows["Steuer"] == (1, f"/mail?folder={inbox}&tags={b}", False)       # numbers before the filter
    # of several tags, a click leaves the one
    assert _rows(web, folder=inbox, tags=f"{a},{b}")["Steuer"] == (1, f"/mail?folder={inbox}&tags={b}", True)


def test_the_chosen_tag_stays_without_a_hit(web):                # noqa: F811
    p = _tag(web, "Projekt", 5)
    _tag(web, "Rechnung", 1)
    rows = _rows(web, view="inbox", tags=p)
    assert rows["Projekt"] == (0, "/mail?view=inbox", True) and rows["Rechnung"][0] == 1


def test_switched_off_every_tag_with_its_total(web):             # noqa: F811
    _tag(web, "Rechnung", 1, 2, 5), _tag(web, "Projekt", 5)
    assert UIConfig().sidebar_tags_view
    assert 'name="sidebar_tags_view" checked' in re.sub(r'value="on" ', "", web.get("/settings?tab=display").text)
    _set(web, sidebar_form="1", sidebar_show=list(SIDEBAR_ITEMS))
    rows = _rows(web, view="inbox")
    assert {k: v[0] for k, v in rows.items()} == {"Rechnung": 3, "Projekt": 1}
    assert all(v[1].startswith("/mail?view=all&q=tag") for v in rows.values())
    # a form without the section (another page still open) keeps the choice
    _set(web)
    assert _counts(web, view="inbox") == {"Rechnung": 3, "Projekt": 1}
    _set(web, sidebar_form="1", sidebar_show=list(SIDEBAR_ITEMS), sidebar_tags_view="on")
    assert _counts(web, view="inbox") == {"Rechnung": 2}


def test_a_mail_in_two_folders_counts_once(web):                 # noqa: F811
    from mailanalyzer.db import session_scope
    from mailanalyzer.models import Location
    _tag(web, "Rechnung", 1)
    with session_scope(web.factory) as s:
        loc = s.query(Location).filter_by(message_id=web.mid[1]).one()
        s.add(Location(message_id=loc.message_id, folder_id=loc.folder_id, uid=9999, uidvalidity=loc.uidvalidity))
    assert _counts(web, view="inbox") == {"Rechnung": 1}


def test_menu_has_icons_names_and_the_open_page(web):            # noqa: F811
    page = web.get("/mail").text
    nav = page[page.index('<nav class="topnav"'):page.index("</nav>", page.index('<nav class="topnav"'))]
    links = re.findall(r"<a [^>]*>.*?</a>", nav, re.S)
    assert len(links) >= 6
    for link in links:
        assert 'title="' in link and "<use href=" in link and '<span class="label">' in link
    assert [l for l in links if 'aria-current="page"' in l] == [links[0]]
    sprite = set(re.findall(r'<symbol id="([^"]+)"', page))
    assert {u for u in re.findall(r'<use href="#([^"]+)"', page)} <= sprite
