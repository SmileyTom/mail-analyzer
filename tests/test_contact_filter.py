"""Filters of the contact list: off, with, without – and all that are on together (contactfilter.py);
shares shown in the list with the person's picture and an eye or a pencil."""

from __future__ import annotations

import re

from sqlalchemy import select

from mailanalyzer import contactfilter as flt
from mailanalyzer import sharing, tenancy
from mailanalyzer.models import Contact, ContactAddress, ContactPhone, ContactTag, Tag

from test_dav import sign_in
from test_multi_user import ORIGIN, two  # noqa: F401
from test_sharing_web import empty


# ------------------------------------------------------------------ the choice
def test_the_choice_travels_in_the_address():
    assert flt.parse("phone,-dev,tag:12") == {"phone": True, "dev": False, "tag:12": True}
    assert flt.encode({"phone": True, "dev": False, "tag:12": True}) == "phone,-dev,tag:12"
    # unknown names and nonsense are dropped; the last word about a filter wins
    assert flt.parse("phone,evil,tag:x,to:,-phone, ,tag:99999999999") == {"phone": False}
    # the older links still mean the same
    assert flt.parse("", tag="7", dev="off") == {"tag:7": True, "dev": False}
    assert flt.parse("-tag:7", tag="7") == {"tag:7": False}          # the new form goes first
    assert len(flt.parse(",".join(f"tag:{i}" for i in range(50)))) == flt.MAX_FILTERS


def test_one_click_moves_a_filter_on():
    sel = flt.step({}, "phone")
    assert sel == {"phone": True}
    sel = flt.step(sel, "phone")
    assert sel == {"phone": False}
    assert flt.step(sel, "phone") == {}
    assert flt.link({"phone": False, "tag:3": True}, q="anna") == "/contacts?q=anna&f=-phone%2Ctag%3A3"
    assert flt.link({}) == "/contacts"


def test_all_filters_that_are_on_apply_together():
    assert flt.keep({"phone", "dev"}, {"phone": True, "dev": True})
    assert not flt.keep({"phone"}, {"phone": True, "dev": True})
    assert flt.keep({"phone"}, {"phone": True, "dev": False})
    assert not flt.keep({"phone", "dev"}, {"phone": True, "dev": False})
    assert flt.keep(set(), {}) and flt.keep(set(), {"phone": False})


def test_a_filter_that_would_change_nothing_or_leave_nothing_is_pale():
    facts = [{"phone", "mail"}, {"mail"}, {"mail", "bday"}]
    offered = [(k, k, {}) for k in ("phone", "mail", "post", "bday")]
    by = {c.key: c for c in flt.chips(offered, facts, {})}
    assert (by["phone"].count, by["phone"].faded) == (1, False)
    assert by["mail"].faded          # everybody has one: "with" changes nothing, "without" leaves nothing
    assert by["post"].faded          # nobody has one
    assert by["phone"].href == "/contacts?f=phone" and by["phone"].state == ""
    # with "phone" on: of the one contact left none has a birthday – "bday" goes pale
    by = {c.key: c for c in flt.chips(offered, facts, {"phone": True})}
    assert by["bday"].faded and by["phone"].state == "with" and by["phone"].href == "/contacts?f=-phone"
    assert not by["phone"].faded and by["phone"].count == 1
    # turned round: the count is what "without" shows; the next click switches it off
    by = {c.key: c for c in flt.chips(offered, facts, {"phone": False})}
    assert by["phone"].state == "without" and by["phone"].count == 2 and by["phone"].href == "/contacts"
    assert not by["bday"].faded and by["bday"].count == 1
    # a filter that is on is never pale, and always shown at once
    by = {c.key: c for c in flt.chips(offered, facts, {"post": True})}
    assert not by["post"].faded and by["post"].first and by["post"].count == 0


# ------------------------------------------------------------------ the page
def _add(c, uid, name, address=None, phone=None, tag=None, birthday=None):
    with tenancy.as_user(uid), c.app.state.factory() as s:
        row = Contact(name=name, source="manual", birthday=birthday)
        s.add(row)
        if address:
            row.addresses.append(ContactAddress(address=address, expect_mode="off", deviation_count=0))
        if phone:
            row.phones.append(ContactPhone(number=phone, number_norm=phone, position=0))
        s.flush()
        if tag:
            t = s.scalar(select(Tag).where(Tag.name == tag)) or Tag(name=tag)
            s.add(t)
            s.flush()
            s.add(ContactTag(tag_id=t.id, contact_id=row.id))
        s.commit()
        return row.id


def _shown(page: str) -> set[int]:
    return {int(x) for x in re.findall(r'class="ab-name" href="/contacts/(\d+)"', page)}


def _tag_id(c, uid, name):
    with tenancy.as_user(uid), c.app.state.factory() as s:
        return s.scalar(select(Tag.id).where(Tag.name == name))


def test_with_without_and_together_on_the_page(two):  # noqa: F811
    empty(two)
    anna = _add(two, 1, "Anna", "anna@example.org", "+49891234", tag="Familie")
    ben = _add(two, 1, "Ben", "ben@example.org", tag="Familie")
    cora = _add(two, 1, "Cora", None, "+49301234", birthday="1980-05-17")
    dirk = _add(two, 1, "Dirk", "dirk@example.org")
    sign_in(two, 1)
    page = two.get("/contacts").text
    assert _shown(page) == {anna, ben, cora, dirk}
    assert 'href="/contacts?f=phone"' in page and "Mehr Filter" in page and "Filter zurücksetzen" not in page

    assert _shown(two.get("/contacts?f=phone").text) == {anna, cora}
    page = two.get("/contacts?f=-phone").text
    assert _shown(page) == {ben, dirk} and "ohne Telefonnummer" in page
    assert "2 von 4 Kontakten" in page and "Filter zurücksetzen" in page
    assert _shown(two.get("/contacts?f=bday").text) == {cora}
    assert _shown(two.get("/contacts?f=-mail").text) == {cora}

    fam = _tag_id(two, 1, "Familie")
    assert _shown(two.get(f"/contacts?f=tag:{fam}").text) == {anna, ben}
    # who in the family still lacks a number
    page = two.get(f"/contacts?f=tag:{fam},-phone").text
    assert _shown(page) == {ben} and "1 von 4 Kontakten" in page
    assert _shown(two.get(f"/contacts?f=-tag:{fam},phone").text) == {cora}
    # the older links still work, and the search applies in addition
    assert _shown(two.get(f"/contacts?tag={fam}").text) == {anna, ben}
    assert _shown(two.get("/contacts?f=phone&q=cora").text) == {cora}
    # nothing left: said, with the way back
    page = two.get(f"/contacts?f=tag:{fam},bday").text
    assert _shown(page) == set() and "Keine Treffer." in page and "Filter zurücksetzen" in page
    # a pale filter is no link: with "birthday" on, the family tag would leave nothing
    page = two.get("/contacts?f=bday").text
    assert re.search(r'<span class="ab-f faded tag"[^>]*aria-disabled="true"[^>]*>\s*Familie', page)
    # nonsense in the address changes nothing
    assert _shown(two.get("/contacts?f=evil,,-,tag:abc").text) == {anna, ben, cora, dirk}


def _connect(c):
    with tenancy.as_user(1), c.app.state.factory() as s:
        sharing.ask(s, 2)
        s.commit()
    with tenancy.as_user(2), c.app.state.factory() as s:
        sharing.accept(s, 1)
        s.commit()


def _share(c, cid, level):
    with tenancy.as_user(1), c.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, cid) if cid else None, level)
        s.commit()


def test_shares_are_seen_in_the_list_and_can_be_filtered(two):  # noqa: F811
    empty(two)
    anna = _add(two, 1, "Anna", "anna@example.org")
    ben = _add(two, 1, "Ben", "ben@example.org")
    cora = _add(two, 1, "Cora", "cora@example.org")
    own = _add(two, 2, "Eigener", "eigen@example.org")
    _connect(two)
    _share(two, anna, "read")
    _share(two, ben, "write")

    sign_in(two, 1)
    page = two.get("/contacts").text
    assert page.count('class="ab-share ab-share-out"') == 2
    row = page.split(f'href="/contacts/{anna}"')[1].split('class="ab-row')[0]
    assert "#i-eye" in row and "#i-pencil" not in row and "nur lesen" in row
    row = page.split(f'href="/contacts/{ben}"')[1].split('class="ab-row')[0]
    assert "#i-pencil" in row and "bearbeiten" in row
    assert "ab-share" not in page.split(f'href="/contacts/{cora}"')[1].split('class="ab-row')[0]
    assert _shown(two.get("/contacts?f=out").text) == {anna, ben}
    assert _shown(two.get("/contacts?f=-out").text) == {cora}
    assert _shown(two.get("/contacts?f=to:2").text) == {anna, ben}
    assert "Dein ganzes Adressbuch" not in page

    # the receiver: the giver's picture with what the receiver may do, and the filter the other way
    sign_in(two, 2)
    page = two.get("/contacts").text
    assert page.count('class="ab-share ct-from"') == 2 and "ab-share-out" not in page
    theirs = _shown(two.get("/contacts?f=in").text)
    assert len(theirs) == 2 and own not in theirs
    assert _shown(two.get("/contacts?f=-in").text) == {own}
    # nobody sees shares they have no part in: user 2 shares nothing
    assert _shown(two.get("/contacts?f=out").text) == set()

    # the whole address book: said once above the list; the rows only show what differs
    _share(two, None, "read")
    sign_in(two, 1)
    page = two.get("/contacts").text
    assert "Dein ganzes Adressbuch ist für" in page and page.count('class="ab-book-shared"') == 1
    assert page.count('class="ab-share ab-share-out"') == 1                  # Ben, who may also be edited
    assert "ab-share" not in page.split(f'href="/contacts/{anna}"')[1].split('class="ab-row')[0]
    assert _shown(two.get("/contacts?f=out").text) == {anna, ben, cora}
    # the same on the cards
    two.post("/contacts/view", headers={**ORIGIN, "accept": "application/json"}, data={"layout": "cards"})
    cards = two.get("/contacts").text
    if "ab-cards" in cards:
        assert cards.count('class="ab-share ab-share-out"') == 1


def test_the_list_loads_the_shares_once(two):  # noqa: F811
    """Not one question to the database per row."""
    from sqlalchemy import event
    empty(two)
    for i in range(30):
        _add(two, 1, f"Kontakt {i:02d}", f"k{i}@example.org")
    _connect(two)
    _share(two, None, "read")
    sign_in(two, 1)
    seen = []
    engine = two.app.state.factory.kw["bind"]

    def count(conn, cursor, statement, *a):
        if "contact_share" in statement:
            seen.append(statement)
    event.listen(engine, "before_cursor_execute", count)
    try:
        assert len(_shown(two.get("/contacts").text)) == 30
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert len(seen) <= 4, len(seen)
