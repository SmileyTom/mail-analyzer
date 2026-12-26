"""Address book: one field at a time, contacts put together, and back."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from mailanalyzer import contactedit as ce
from mailanalyzer import contacts as cs
from mailanalyzer import tags, tenancy
from mailanalyzer.models import Contact, ContactAddress, ContactDomain, ContactTag, Tag, UserSetting, utcnow
from test_contacts import ORIGIN, client, mail  # noqa: F401

pytestmark = pytest.mark.usefixtures("as_admin")


def person(s, name, *addresses, tag=(), notes=None, domains=()):
    c = Contact(name=name, source="manual", notes=notes)
    s.add(c)
    for a in addresses:
        c.addresses.append(ContactAddress(address=a, expect_mode="manual", expect_dmarc="pass", deviation_count=0))
    s.flush()
    for d in domains:
        cs.add_domain(s, c, d)
    cs.set_tags(s, c, list(tag))
    return c


def effective(s) -> dict:
    """What mail of every address, and of a stranger at every domain, would get."""
    s.expire_all()
    out = {a.address: {t.tag.name for t in cs.rule_tags(a, cs.find_domain(s, a.address))}
           for a in s.scalars(select(ContactAddress))}
    out.update({"@" + d.domain: {t.tag.name for t in cs.rule_tags(None, d)} for d in s.scalars(select(ContactDomain))})
    return out


def picture(s) -> list:
    s.expire_all()
    return sorted((c.id, c.name, c.notes, sorted(t.tag.name for t in c.tags),
                   sorted((a.address, a.label, a.inherit_tags, a.expect_mode, sorted(t.tag.name for t in a.tags)) for a in c.addresses),
                   sorted((d.domain, d.auto_add, sorted(t.tag.name for t in d.tags)) for d in c.domains))
                  for c in s.scalars(select(Contact)))


def firm(s):
    a = person(s, "Anna Berg", "anna@firma.example", tag=["Kunde", "Wichtig"], notes="Einkauf")
    b = person(s, "Bernd", "bernd@mail.firma.example", "b@firma.example", tag=["Kunde"], notes="Technik")
    cs.set_tags(s, b.addresses[0], ["Server"])
    b.addresses[0].label = "Arbeit"
    b.addresses[1].inherit_tags = False
    c = person(s, "Firma", tag=["Kunde", "Firma"], domains=["firma.example"])
    cs.set_tags(s, c.domains[0], ["Domain"])
    s.flush()
    return a, b, c


def test_merge_keeps_everything_and_goes_back(factory):
    with factory() as s:
        rows = firm(s)
        before, was = effective(s), picture(s)
        ids = [c.id for c in rows]
        groups = ce.same_domain(s)
        assert [(g["domain"], g["ids"], g["freemail"]) for g in groups] == [("firma.example", set(ids), False)]
        cid, mark = ce.merge(s, ids, "Firma GmbH")
        s.commit()
        assert effective(s) == before
        c = s.scalars(select(Contact)).one()
        assert c.id == cid == ids[2] and c.name == "Firma GmbH" and [t.tag.name for t in c.tags] == ["Kunde"]
        assert c.notes == "Bernd:\nTechnik\n\nAnna Berg:\nEinkauf"
        assert {a.address: a.label for a in c.addresses} == {
            "anna@firma.example": "Anna Berg", "bernd@mail.firma.example": "Bernd · Arbeit", "b@firma.example": "Bernd"}
        assert ce.last_merge(s)["mark"] == mark and not ce.same_domain(s)
        assert ce.undo(s, mark) == cid
        s.commit()
        assert picture(s) == was and effective(s) == before
        with pytest.raises(ce.EditError):
            ce.undo(s, mark)


def test_dates_of_the_tags_survive(factory):
    from datetime import timedelta
    with factory() as s:
        a, b = person(s, "A", "a@x.example", tag=["T", "Alt"]), person(s, "B", "b@x.example", tag=["T"])
        for t in a.tags:
            t.created_at = utcnow() - timedelta(days=30)
        s.commit()
        ce.merge(s, [a.id, b.id])
        s.commit()
        s.expire_all()
        old = utcnow() - timedelta(days=29)
        assert all(cs._aware(t.created_at) < old for t in s.scalars(select(ContactTag)))


def test_merge_with_the_whole_domain(factory):
    with factory() as s:
        a, b = person(s, "A", "a@x.example", tag=["T"]), person(s, "B", "b@x.example")
        cid, mark = ce.merge(s, [a.id, b.id], whole="x.example")
        assert [d.domain for d in s.get(Contact, cid).domains] == ["x.example"]
        # an address that joined by itself is no change by the user
        s.add(ContactAddress(contact_id=cid, address="neu@x.example", expect_mode="learn", deviation_count=0, auto_added=True))
        s.commit()
        s.expire_all()
        ce.undo(s, mark)
        s.commit()
        assert s.scalar(select(func.count(ContactDomain.id))) == 0 and s.scalar(select(func.count(Contact.id))) == 2


def test_no_undo_after_a_change(factory):
    with factory() as s:
        a, b = person(s, "A", "a@x.example"), person(s, "B", "b@x.example")
        cid, mark = ce.merge(s, [a.id, b.id])
        ce.apply(s, s.get(Contact, cid), {"op": "notes", "value": "neu"})
        s.commit()
        assert ce.last_merge(s) is None
        with pytest.raises(ce.EditError) as e:
            ce.undo(s, mark)
        assert e.value.key == "undo" and s.scalar(select(func.count(Contact.id))) == 1


def test_merge_refuses(factory):
    with factory() as s:
        a = person(s, "A", "a@x.example", notes="x" * 15_000)
        b = person(s, "B", "b@x.example", notes="y" * 15_000)
        for ids, key in (([a.id], "few"), ([a.id, 999], "few"), ([a.id, b.id], "notes"), (list(range(1, 300)), "many")):
            with pytest.raises(ce.EditError) as e:
                ce.merge(s, ids)
            assert e.value.key == key


def test_other_users_are_out_of_reach(factory):
    with factory() as s:
        a = person(s, "A", "a@x.example")
        s.commit()
        aid = a.id
    with tenancy.as_user(2), factory() as s:
        b = person(s, "B", "b@x.example")
        s.commit()
        assert not ce.same_domain(s)
        with pytest.raises(ce.EditError):
            ce.merge(s, [aid, b.id])


def test_freemail_comes_last(factory):
    with factory() as s:
        for i in range(3):
            person(s, f"G{i}", f"g{i}@gmail.com")
        person(s, "A", "a@x.example"), person(s, "B", "b@x.example")
        assert [(g["domain"], g["freemail"]) for g in ce.same_domain(s)] == [("x.example", False), ("gmail.com", True)]


# ------------------------------------------------------------------------ page
def edit(client, cid, op, value=None, **kw):  # noqa: F811
    return client.post(f"/contacts/{cid}/edit", headers=ORIGIN, json={"op": op, "value": value, **kw})


def test_every_field_on_its_own(client):  # noqa: F811
    factory = client.app.state.factory
    with factory() as s:
        for _ in range(2):
            mail(s, "c@x.example", dkim=("x.example",), store=client.app.state.store)
        c = person(s, "A", "a@x.example", domains=["x.example"])
        person(s, "Anderer", "o@other.example", domains=["other.example"])
        s.commit()
        cid, aid, did = c.id, c.addresses[0].id, c.domains[0].id

    def ok(op, value=None, **kw):
        r = edit(client, cid, op, value, **kw)
        assert r.status_code == 200 and r.json()["ok"], r.text
        return r.json()

    def no(key, op, value=None, **kw):
        r = edit(client, cid, op, value, **kw)
        assert r.status_code == 400 and r.json()["error"] == ce.ERRORS[key], r.text
        return r.json()
    ok("name", "  Neuer   Name ")
    no("name", "name", "  ")
    ok("notes", "Zeile 1\nZeile 2")
    ok("label", "privat", id=aid)
    ok("mode", "off", id=aid)
    no("bad", "mode", "learned", id=aid)
    ok("inherit", False, id=aid)
    no("bad", "inherit", "on", id=aid)
    ok("sub", False, id=did)
    ok("auto", False, id=did)
    ok("tag_add", "Eins", level="c")
    ok("tag_add", "eins", level="c")
    ok("tag_add", "Zwei", level="a", id=aid)
    ok("tag_add", "Drei", level="d", id=did)
    no("tag", "tag_add", " ", level="c")
    no("bad", "tag_add", "x", level="z")
    no("gone", "label", "x", id=999)
    ok("tag_remove", "Zwei", level="a", id=aid)
    ok("add_address", "B@x.example")
    no("address_here", "add_address", "b@x.example")
    no("address_taken", "add_address", "o@other.example")
    no("address", "add_address", "quatsch")
    no("address_domain", "add_address", "x.example")
    ok("found", ["c@x.example", "o@other.example", 3])
    no("domain_taken", "add_domain", "other.example")
    no("domain_here", "add_domain", "x.example")
    no("suffix", "add_domain", "co.uk")
    no("domain", "add_domain", "-")
    no("bad", "weg")
    assert edit(client, 999, "name", "x").status_code == 404
    with factory() as s:
        c = s.get(Contact, cid)
        assert (c.name, c.notes, [t.tag.name for t in c.tags]) == ("Neuer Name", "Zeile 1\nZeile 2", ["Eins"])
        a = c.addresses[0]
        assert (a.label, a.expect_mode, a.inherit_tags, a.tags) == ("privat", "off", False, [])
        assert {x.address: x.expect_mode for x in c.addresses[1:]} == {"b@x.example": "learn", "c@x.example": "learned"}
        assert not (c.domains[0].include_sub or c.domains[0].auto_add) and c.domains[0].tags[0].tag.name == "Drei"
        assert s.scalar(select(Tag).where(Tag.name == "Zwei")) is None


def test_remove_and_undo(client):  # noqa: F811
    factory = client.app.state.factory
    with factory() as s:
        m = mail(s, "a@x.example", dkim=("x.example",), store=client.app.state.store)
        ca = cs.add_from_message(s, m, "A")
        cs.add_domain(s, ca.contact, "x.example")
        cs.set_tags(s, ca, ["Nur hier"])
        cs.set_tags(s, ca.contact.domains[0], ["Domain"])
        s.commit()
        cid, aid, did = ca.contact_id, ca.id, ca.contact.domains[0].id
        was = picture(s)
    page = client.get(f"/contacts/{cid}").text
    assert "a@x.example" in page and "Nur hier" in page
    mark = edit(client, cid, "drop_address", id=aid).json()["undo"]
    with factory() as s:
        assert s.scalar(select(ContactDomain.skipped)) == ["a@x.example"]
        assert s.scalar(select(Tag).where(Tag.name == "Nur hier")) is None
    r = edit(client, cid, "drop_domain", id=did)
    assert r.status_code == 400 and r.json()["last"]
    assert client.post("/contacts/undo", headers=ORIGIN, json={"mark": "nein"}).status_code == 400
    assert client.post("/contacts/undo", headers=ORIGIN, json={"mark": mark}).json() == {"ok": True, "contact": cid}
    with factory() as s:
        assert picture(s) == was and s.scalar(select(ContactDomain.skipped)) is None
        assert s.scalar(select(ContactAddress.learned_from_message_id)) == 1
    mark = edit(client, cid, "drop_domain", id=did).json()["undo"]
    client.post("/contacts/undo", headers=ORIGIN, json={"mark": mark})
    with factory() as s:
        assert picture(s) == was
        did = s.scalar(select(ContactDomain.id))
    edit(client, cid, "drop_domain", id=did)
    client.post(f"/contacts/{cid}/delete", headers=ORIGIN)
    with factory() as s:
        assert s.scalar(select(UserSetting).where(UserSetting.key == ce.UNDO_KEY)) is None


def test_merge_page(client):  # noqa: F811
    factory = client.app.state.factory
    with factory() as s:
        ids = [c.id for c in firm(s)]
        for i in range(2):
            person(s, f"G{i}", f"g{i}@gmail.com")
        s.commit()
        was = picture(s)
    assert "/contacts/tidy" in client.get("/contacts").text and "/contacts/merge" in client.get("/contacts/tidy").text
    page = client.get("/contacts/merge").text
    assert page.index("firma.example") < page.index("gmail.com")
    page = client.get("/contacts/merge?domain=firma.example").text
    assert page.count('name="id"') == page.count(" checked") == 3 and "Bernd" in page
    page = client.get("/contacts/merge?domain=gmail.com").text
    assert page.count('name="id"') == 2 and " checked" not in page and "nichts miteinander zu tun" in page
    assert "/contacts/merge?domain=firma.example" in client.get(f"/contacts/{ids[0]}").text
    r = client.post("/contacts/merge", headers=ORIGIN, data={"id": ids[:1], "domain": "firma.example"}, follow_redirects=False)
    assert "error" in r.headers["location"]
    r = client.post("/contacts/merge", headers=ORIGIN, data={"id": ids, "name": "Firma", "domain": "firma.example", "whole": "on"},
                    follow_redirects=False)
    assert r.headers["location"] == f"/contacts/{ids[2]}?merged=1"        # the domain is there already
    page = client.get(r.headers["location"]).text
    assert 'action="/contacts/undo"' in page and 'action="/contacts/undo"' in client.get("/contacts/merge").text
    with factory() as s:
        mark = ce.last_merge(s)["mark"]
    r = client.post("/contacts/undo", headers=ORIGIN, data={"mark": mark}, follow_redirects=False)
    assert r.status_code == 303
    with factory() as s:
        assert picture(s) == was


def test_letter_bar(client):  # noqa: F811
    import re

    from mailanalyzer.web.contactsweb import BAR_FROM
    with client.app.state.factory() as s:
        for i, name in enumerate(["Ärmel", "anton", "Zoe", "1st Aid"]):
            person(s, name, f"few{i}@one{i}.example")
        s.commit()
    assert 'class="ab-bar"' not in client.get("/contacts").text      # few contacts: no bar
    with client.app.state.factory() as s:
        for i in range(BAR_FROM):
            person(s, f"Müller {i}", f"m{i}@many{i}.example")
        s.commit()
    page = client.get("/contacts").text
    bar = page[page.index('class="ab-bar"'):page.index("</nav>", page.index('class="ab-bar"'))]
    links = re.findall(r'<a href="#([^"]+)" data-letter="(.)"', bar)
    assert [letter for _, letter in links] == ["#", "A", "M", "Z"]     # Ä stands with A
    assert all(page.count(f'id="{target}"') == 1 for target, _ in links)
    assert len(re.findall(r'data-letter="', bar)) == 27


def test_form_without_scripts(client):  # noqa: F811
    with client.app.state.factory() as s:
        cid = person(s, "Nora", "nora@shop.example", tag=["Alt"]).id
        s.commit()
    page = client.get(f"/contacts/{cid}").text
    form = page[page.index('class="contact-form"'):]
    assert "<noscript>" in form and 'name="drop"' in form and 'name="addr_id"' in form
