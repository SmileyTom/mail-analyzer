"""Tidying the address book: the suggestions in one place, and what the user leaves as it is."""

from __future__ import annotations

import re

from sqlalchemy import select

from mailanalyzer import contactedit as ce
from mailanalyzer import contacttidy as tidy
from mailanalyzer.models import Contact, ContactAddress
from test_contacts import ORIGIN, client  # noqa: F401


def person(s, name, *addresses, phone=None):
    c = Contact(name=name, source="manual")
    s.add(c)
    for a in addresses:
        c.addresses.append(ContactAddress(address=a, expect_mode="manual", expect_dmarc="pass", deviation_count=0))
    if phone:
        ce.add_phone(c, phone)
    s.flush()
    return c


def book(client):  # noqa: F811
    """Two namesakes, two contacts of a company, two customers of a mailbox provider."""
    with client.app.state.factory() as s:
        for c in s.scalars(select(Contact)).all():
            s.delete(c)
        s.flush()
        ids = [person(s, "Anna Berg", "anna@firma.example").id, person(s, "Anna Berg", "a.berg@anders.example").id,
               person(s, "Einkauf", "einkauf@firma.example").id,
               person(s, "Carl", "carl@gmail.com").id, person(s, "Dora", "dora@gmail.com").id]
        s.commit()
    return ids


def marks(page: str) -> list[str]:
    return re.findall(r'name="mark" value="([0-9a-f]{16})"', page)


def test_one_number_for_everything_and_one_page(client):  # noqa: F811
    book(client)
    with client.app.state.factory() as s:
        still, left = tidy.suggestions(s)
        assert {k: len(v) for k, v in still.items()} == {"domains": 2, "duplicates": 1, "names": 2}
        assert tidy.count(s) == 5 and not any(left.values())
    page = client.get("/contacts").text
    assert '<span class="ab-count" title="Vorschläge: 5">5</span>' in page
    for gone in ("Kontakte liegen nur in der App", "Mögliche Dubletten", "Kontakte zusammenfassen", 'class="ab-merge"', 'name="file"'):
        assert gone not in page, gone
    assert page.index('class="ab-links"') < page.index('class="s-box ab-list')       # the links are above the list
    menu = page[page.index('class="pb-menu ab-more"'):page.index("</nav>", page.index('class="pb-menu ab-more"'))]
    assert "Vorschläge: 5" in menu and "Vorschläge" not in page.replace(menu, "")       # the number only in the menu
    assert 'href="/contacts/trash"' in menu and page.count('href="/contacts/trash"') == 1   # bin empty: only in the menu
    for href in ("/contacts/tidy", "/contacts/io"):
        assert f'href="{href}"' in page
    page = client.get("/contacts/tidy").text
    assert page.count("Vorschläge: ") == 3 and "Vorschläge: 1" in page and page.count("Vorschläge: 2") == 2
    io = client.get("/contacts/io").text
    assert 'action="/contacts/import"' in io and "/contacts/export.vcf" in io


def test_what_is_left_is_not_suggested_or_counted_again_until_it_changes(client):  # noqa: F811
    ids = book(client)
    # the namesakes are two people
    page = client.get("/contacts/duplicates").text
    (mark,) = marks(page)
    r = client.post("/contacts/tidy/leave", headers=ORIGIN, follow_redirects=False, data={"kind": "duplicates", "mark": mark})
    assert r.status_code == 303 and r.headers["location"] == "/contacts/duplicates"
    page = client.get("/contacts/duplicates").text
    assert marks(page) == [] and "Keine möglichen Dubletten offen." in page and "So gelassen: 1" in page
    assert 'title="Vorschläge: 4">4<' in client.get("/contacts").text
    # a third namesake: that is a new suggestion
    with client.app.state.factory() as s:
        person(s, "Anna Berg", "dritte@example.org")
        s.commit()
    assert len(marks(client.get("/contacts/duplicates").text)) == 1
    # the company's contacts stay apart – also on the contact's own page
    assert "Weitere Kontakte mit @firma.example" in client.get(f"/contacts/{ids[0]}").text
    page = client.get("/contacts/merge").text
    by_domain = dict(zip(re.findall(r'merge\?domain=([a-z.]+)"', page), marks(page)))
    client.post("/contacts/tidy/leave", headers=ORIGIN, data={"kind": "domains", "mark": by_domain["firma.example"]})
    client.post("/contacts/tidy/leave", headers=ORIGIN, data={"kind": "domains", "mark": by_domain["gmail.com"]})
    page = client.get("/contacts/merge").text
    assert marks(page) == [] and "So gelassen: 2" in page
    assert "Weitere Kontakte mit @firma.example" not in client.get(f"/contacts/{ids[0]}").text
    assert "Anna Berg" in client.get("/contacts/merge?domain=firma.example").text     # still possible, on purpose
    with client.app.state.factory() as s:
        person(s, "Vertrieb", "vertrieb@firma.example")       # the company: suggested again
        person(s, "Emil", "emil@gmail.com")                   # the mailbox provider: left as a whole
        s.commit()
    page = client.get("/contacts/merge").text
    assert re.findall(r'merge\?domain=([a-z.]+)"', page) == ["firma.example"]
    # everything back
    r = client.post("/contacts/tidy/again", headers=ORIGIN, follow_redirects=False, data={"kind": "domains"})
    assert r.headers["location"] == "/contacts/merge"
    assert len(marks(client.get("/contacts/merge").text)) == 2


def test_names_meant_as_they_are(client):  # noqa: F811
    ids = book(client)
    page = client.get("/contacts/names").text
    assert page.count('name="id"') == 2 and 'value="leave"' in page        # the two Anna Berg – not "Einkauf", "Carl", "Dora"
    r = client.post("/contacts/names", headers=ORIGIN, follow_redirects=False, data={"action": "leave", "id": [ids[0]]})
    assert r.status_code == 303
    page = client.get("/contacts/names").text
    assert page.count('name="id"') == 1 and "So gelassen: 1" in page
    with client.app.state.factory() as s:
        assert s.get(Contact, ids[0]).given_name is None                  # nothing was taken over
        s.get(Contact, ids[0]).name = "Anna Maria Berg"                   # another name: another suggestion
        s.commit()
    assert client.get("/contacts/names").text.count('name="id"') == 2


def test_only_marks_of_real_suggestions_are_kept(client):  # noqa: F811
    book(client)
    for kind in ("duplicates", "nonsense"):
        client.post("/contacts/tidy/leave", headers=ORIGIN, data={"kind": kind, "mark": ["0" * 16, "x" * 4000]})
    assert "error=" in client.post("/contacts/tidy/again", headers=ORIGIN, follow_redirects=False,
                                   data={"kind": "nonsense"}).headers["location"]
    with client.app.state.factory() as s:
        from mailanalyzer.settings import user_value
        assert not any(user_value(s, tidy.KEY).values())
        assert tidy.count(s) == 5
