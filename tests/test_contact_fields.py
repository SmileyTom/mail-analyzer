"""Address book: telephone numbers, postal addresses and the other fields of a contact."""

from __future__ import annotations

import pytest
from alembic import command
from sqlalchemy import select, text

from mailanalyzer import contactedit as ce
from mailanalyzer import contactfields as cf
from mailanalyzer import transfer
from mailanalyzer.db import alembic_config
from mailanalyzer.models import Contact, ContactAddress, ContactPhone
from mailanalyzer.settings import KEY as UI_KEY, set_user_value
from test_contact_edit import person
from test_contacts import ORIGIN, client  # noqa: F401
from test_migration_0017 import _upgrade, engine  # noqa: F401

pytestmark = pytest.mark.usefixtures("as_admin")


# ------------------------------------------------------------------ the values
@pytest.mark.parametrize("typed, norm", [
    ("+49 (0) 89 / 12 34-5", "+498912345"), ("0049 89 12345", "+498912345"), ("089 12345", "08912345"),
    ("+1 (555) 010-9999 x12", "+15550109999"), ("*100#", "*100#"), ("110", "110"),
])
def test_numbers_are_compared_without_their_spelling(typed, norm):
    assert cf.phone(typed) == (typed, norm)


@pytest.mark.parametrize("typed", ["", "ruf mich an", "12", "+", "anna@example.org", "0" * 80])
def test_what_is_no_number_is_refused(typed):
    assert cf.phone(typed) is None


def test_the_same_line_with_and_without_country_code():
    assert cf.same_number("+498912345", "08912345")
    assert cf.same_number("08912345", "08912345")
    assert not cf.same_number("+498912345", "+438912345")
    assert not cf.same_number("+498912345", "012345")        # too short a tail proves nothing
    assert not cf.same_number("08912345", "8912345")         # both national: only equal counts


@pytest.mark.parametrize("typed, stored", [
    ("17.5.1980", "1980-05-17"), ("17.05.", "--05-17"), ("1980-05-17", "1980-05-17"), ("--05-17", "--05-17"),
    ("5/17/1980", "1980-05-17"), ("19800517", "1980-05-17"), ("29.02.", "--02-29"), ("", ""),
    ("17.5.84", "1984-05-17"), ("1.1.07", "2007-01-01"), ("05-17", "--05-17"),
])
def test_birthdays_with_and_without_a_year(typed, stored):
    assert cf.birthday(typed) == stored


@pytest.mark.parametrize("typed", ["31.02.1980", "17.13.", "morgen", "17.05.3000", "17.05.1200", "1980-5-17x"])
def test_what_is_no_date_is_refused(typed):
    assert cf.birthday(typed) is None


def test_birthday_as_people_write_it():
    assert cf.birthday_text("1980-05-17", "de") == "17.05.1980" and cf.birthday_text("--05-17", "de") == "17.05."
    assert cf.birthday_text("1980-05-17", "en") == "1980-05-17" and cf.birthday_text("--05-17", "en") == "05-17"
    for stored in ("1980-05-17", "--05-17"):          # what the field shows can be saved again as it is
        for lang in ("de", "en"):
            assert cf.birthday(cf.birthday_text(stored, lang)) == stored
    assert cf.birthday_text(None) == ""


@pytest.mark.parametrize("typed, stored", [
    ("example.org", "https://example.org"), ("http://example.org/a?b=1", "http://example.org/a?b=1"),
    ("javascript:alert(1)", None), ("ftp://example.org", None), ("https://user:pw@example.org", None),
    ("localhost", None), ("zwei worte.example", None),
])
def test_web_pages_are_http_addresses_only(typed, stored):
    assert cf.url(typed) == stored


def test_sorting_by_family_name_without_stored_parts():
    assert cf.sort_name("Anna Berg", "Anna", "Berg", None, "family") == "Berg Anna"
    assert cf.sort_name("Anna Berg", None, None, None, "family") == "Anna Berg"       # nothing stored: no guessing
    assert cf.sort_name("Stadtwerke Musterstadt", None, None, None, "family") == "Stadtwerke Musterstadt"
    assert cf.sort_name("Anna Berg", "Anna", "Berg", None, "given") == "Anna Berg"
    assert cf.family_first("Anna Berg", "Anna", "Berg") == "Berg, Anna"
    assert cf.family_first("Anna Berg", None, None) == "Anna Berg"
    assert cf.family_first("Familie Berg", None, "Berg") == "Familie Berg"


# ------------------------------------------------------------------ one field at a time
def test_the_shown_name_follows_the_parts_until_somebody_chose_one(factory):
    with factory() as s:
        c = person(s, "Tante Anna", "anna@example.org")
        ce.apply(s, c, {"op": "part", "field": "given_name", "value": " Anna "})
        assert (c.given_name, c.name) == ("Anna", "Tante Anna")            # a name somebody chose stays
        c.name = "anna@example.org"                                        # the address stood in for a name
        ce.apply(s, c, {"op": "part", "field": "given_name", "value": "Anna"})
        assert c.name == "Anna"
        ce.apply(s, c, {"op": "part", "field": "family_name", "value": "Berg"})
        assert c.name == "Anna Berg"
        ce.apply(s, c, {"op": "name", "value": "Tante Anna"})
        ce.apply(s, c, {"op": "part", "field": "family_name", "value": "Tal"})
        assert c.name == "Tante Anna" and c.family_name == "Tal"
        ce.apply(s, c, {"op": "part", "field": "organization", "value": "Beispiel GmbH"})
        ce.apply(s, c, {"op": "part", "field": "organization", "value": ""})
        assert c.organization is None
        with pytest.raises(ce.EditError, match="bad"):
            ce.apply(s, c, {"op": "part", "field": "owner_id", "value": "2"})
        with pytest.raises(ce.EditError, match="bad"):
            ce.apply(s, c, {"op": "part", "field": "given_name", "value": 7})
        with pytest.raises(ce.EditError, match="bad"):
            ce.apply(s, c, {"op": "part", "field": ["given_name"], "value": "x"})
        # a name the app put there itself (address or number) gives way as well
        d = Contact(name="0171 5550", source="manual")
        s.add(d)
        ce.add_phone(d, "0171 5550")
        ce.apply(s, d, {"op": "part", "field": "given_name", "value": "Lisbeth"})
        assert d.name == "Lisbeth"


def test_numbers_addresses_and_web_pages(factory):
    with factory() as s:
        c = person(s, "Anna Berg", "anna@example.org")
        ce.apply(s, c, {"op": "add_phone", "value": {"number": "+49 89 12345", "label": "mobil"}})
        ce.apply(s, c, {"op": "add_phone", "value": "030 555"})
        assert [(p.number, p.number_norm, p.label) for p in c.phones] == [
            ("+49 89 12345", "+498912345", "mobil"), ("030 555", "030555", None)]
        with pytest.raises(ce.EditError, match="phone_here"):
            ce.apply(s, c, {"op": "add_phone", "value": "0049 89 12345"})
        with pytest.raises(ce.EditError, match="phone$"):
            ce.apply(s, c, {"op": "add_phone", "value": "keine Nummer"})
        first, second = c.phones
        ce.apply(s, c, {"op": "phone", "id": second.id, "value": "030 556"})
        ce.apply(s, c, {"op": "phone_label", "id": second.id, "value": "Arbeit"})
        with pytest.raises(ce.EditError, match="phone_here"):
            ce.apply(s, c, {"op": "phone", "id": second.id, "value": "+498912345"})
        assert (second.number_norm, second.label) == ("030556", "Arbeit")

        ce.apply(s, c, {"op": "add_postal", "value": {"street": "Hauptstr. 1", "postal_code": "80331", "city": "München"}})
        with pytest.raises(ce.EditError, match="postal$"):
            ce.apply(s, c, {"op": "add_postal", "value": {"country": "Deutschland"}})
        po = c.postals[0]
        ce.apply(s, c, {"op": "postal", "id": po.id, "field": "country", "value": "Deutschland"})
        ce.apply(s, c, {"op": "postal", "id": po.id, "field": "label", "value": "privat"})
        assert cf.postal_lines(po) == ["Hauptstr. 1", "80331 München", "Deutschland"] and po.label == "privat"
        with pytest.raises(ce.EditError, match="bad"):
            ce.apply(s, c, {"op": "postal", "id": po.id, "field": "contact_id", "value": "1"})

        ce.apply(s, c, {"op": "add_url", "value": "example.org"})
        with pytest.raises(ce.EditError, match="url_here"):
            ce.apply(s, c, {"op": "add_url", "value": "https://example.org"})
        with pytest.raises(ce.EditError, match="url$"):
            ce.apply(s, c, {"op": "add_url", "value": "javascript:alert(1)"})
        ce.apply(s, c, {"op": "birthday", "value": "17.5.1980"})
        assert c.birthday == "1980-05-17"
        with pytest.raises(ce.EditError, match="birthday"):
            ce.apply(s, c, {"op": "birthday", "value": "bald"})
        ce.apply(s, c, {"op": "birthday", "value": ""})
        assert c.birthday is None


def test_removed_entries_come_back(factory):
    with factory() as s:
        c = person(s, "Anna Berg", "anna@example.org")
        ce.apply(s, c, {"op": "add_phone", "value": {"number": "+49 89 12345", "label": "mobil"}})
        ce.apply(s, c, {"op": "add_postal", "value": {"street": "Hauptstr. 1", "city": "München"}})
        ce.apply(s, c, {"op": "add_url", "value": "example.org"})
        s.commit()
        for kind, rows in (("phone", "phones"), ("postal", "postals"), ("url", "urls")):
            row = getattr(c, rows)[0]
            mark = ce.apply(s, c, {"op": "drop_" + kind, "id": row.id})
            s.commit()
            assert mark and getattr(c, rows) == []
            assert ce.undo(s, mark) == c.id
            s.commit()
            s.refresh(c)
            assert len(getattr(c, rows)) == 1
        assert (c.phones[0].number, c.phones[0].label) == ("+49 89 12345", "mobil")
        assert cf.postal_lines(c.postals[0]) == ["Hauptstr. 1", "München"] and c.urls[0].url == "https://example.org"
        with pytest.raises(ce.EditError, match="undo"):
            ce.undo(s, mark)                 # only once


def test_the_last_entry_of_a_contact_is_not_removed_by_the_way(factory):
    with factory() as s:
        c = person(s, "Anna Berg", "anna@example.org")
        ce.apply(s, c, {"op": "add_phone", "value": "030 555"})
        s.commit()
        ce.apply(s, c, {"op": "drop_address", "id": c.addresses[0].id})      # the number stays: fine
        s.commit()
        assert c.addresses == [] and ce.entries(c) == 1
        with pytest.raises(ce.EditError, match="last"):
            ce.apply(s, c, {"op": "drop_phone", "id": c.phones[0].id})


def test_merging_takes_numbers_and_addresses_along_and_gives_them_back(factory):
    with factory() as s:
        a = person(s, "Anna Berg", "anna@firma.example")
        b = person(s, "Bernd Tal", "bernd@firma.example", "b@firma.example")
        ce.apply(s, a, {"op": "add_phone", "value": {"number": "+49 89 1112223", "label": "mobil"}})
        ce.apply(s, a, {"op": "birthday", "value": "17.05.1980"})
        ce.apply(s, b, {"op": "add_phone", "value": "089 1112223"})         # the same line, written nationally
        ce.apply(s, b, {"op": "add_phone", "value": "089 222"})
        ce.apply(s, b, {"op": "add_postal", "value": {"street": "Weg 2", "city": "Ulm"}})
        ce.apply(s, b, {"op": "add_url", "value": "firma.example"})
        s.commit()
        ids = [a.id, b.id]
        cid, mark = ce.merge(s, ids, "Firma")
        s.commit()
        s.expire_all()
        c = s.get(Contact, cid)
        assert cid == b.id                   # the one with more addresses stays
        assert sorted((p.number, p.label) for p in c.phones) == [("089 1112223", "Bernd Tal"), ("089 222", "Bernd Tal")]
        assert [(p.street, p.label) for p in c.postals] == [("Weg 2", "Bernd Tal")] and [u.url for u in c.urls] == ["https://firma.example"]
        assert ce.last_merge(s)["mark"] == mark
        ce.undo(s, mark)
        s.commit()
        s.expire_all()
        anna, bernd = (s.get(Contact, i) for i in ids)
        assert [(p.number, p.label) for p in anna.phones] == [("+49 89 1112223", "mobil")] and anna.birthday == "1980-05-17"
        assert sorted((p.number, p.label) for p in bernd.phones) == [("089 1112223", None), ("089 222", None)]
        assert [p.street for p in bernd.postals] == ["Weg 2"] and anna.postals == [] and anna.urls == []


def test_a_merge_that_would_leave_something_behind_is_refused(factory):
    with factory() as s:
        rows = [person(s, f"P{i}", f"p{i}@firma.example") for i in range(11)]
        for c in rows:
            ce.apply(s, c, {"op": "add_postal", "value": {"city": f"Ort {c.id}"}})
        s.commit()
        with pytest.raises(ce.EditError, match="postals"):
            ce.merge(s, [c.id for c in rows])
        s.rollback()
        assert len(s.scalars(select(Contact)).all()) == 11


def test_a_merge_gives_the_other_ones_numbers_their_name(factory):
    with factory() as s:
        a = person(s, "Firma", "info@firma.example", "post@firma.example")
        b = person(s, "Anna Berg", "anna@firma.example")
        ce.apply(s, b, {"op": "add_phone", "value": {"number": "0171 5550", "label": "mobil"}})
        ce.apply(s, b, {"op": "add_postal", "value": {"city": "Ulm"}})
        s.commit()
        cid, _ = ce.merge(s, [a.id, b.id])
        s.commit()
        c = s.get(Contact, cid)
        assert [(p.number, p.label) for p in c.phones] == [("0171 5550", "Anna Berg · mobil")]
        assert [(p.city, p.label) for p in c.postals] == [("Ulm", "Anna Berg")]


# ------------------------------------------------------------------------ pages
def test_a_contact_needs_no_mail_address(client):
    r = client.post("/contacts", headers=ORIGIN, data={"name": "Oma Lisbeth", "new_phone": "07351 12345"}, follow_redirects=False)
    assert r.status_code == 303 and "/contacts/" in r.headers["location"]
    page = client.get(r.headers["location"]).text
    assert "Oma Lisbeth" in page and 'href="tel:0735112345"' in page and 'id="anschriften"' in page
    r = client.post("/contacts", headers=ORIGIN, data={"name": "Nur ein Name"}, follow_redirects=False)
    assert "/contacts/" in r.headers["location"]
    r = client.post("/contacts", headers=ORIGIN, data={"new_phone": "0171 5550"}, follow_redirects=False)
    assert "0171 5550" in client.get(r.headers["location"]).text          # the number is the name for now
    for bad in ({}, {"name": "X", "new_phone": "keine"}, {"name": "X", "new_address": "kein at"}):
        r = client.post("/contacts", headers=ORIGIN, data=bad, follow_redirects=False)
        assert "error=" in r.headers["location"], bad
    with client.app.state.factory() as s:
        assert sorted(s.scalars(select(Contact.name))) == ["0171 5550", "Nur ein Name", "Oma Lisbeth"]
    # the form without scripts keeps a contact that never had more than its name
    with client.app.state.factory() as s:
        cid = s.scalar(select(Contact.id).where(Contact.name == "Nur ein Name"))
    r = client.post("/contacts", headers=ORIGIN, follow_redirects=False,
                    data={"id": str(cid), "name": "Nur ein Name", "notes": "hallo", "given_name": "Nur", "new_url": "example.org"})
    assert r.headers["location"].startswith(f"/contacts/{cid}")
    with client.app.state.factory() as s:
        c = s.get(Contact, cid)
        assert (c.notes, c.given_name, [u.url for u in c.urls]) == ("hallo", "Nur", ["https://example.org"])
    # no address: not offered for writing, not a sender in the address book
    assert client.get("/contacts.json?q=oma").json() == []


def test_the_page_saves_each_new_field(client):
    with client.app.state.factory() as s:
        c = person(s, "Anna Berg", "anna@example.org")
        s.commit()
        cid = c.id

    def edit(**data):
        return client.post(f"/contacts/{cid}/edit", headers=ORIGIN, json=data)
    assert edit(op="add_phone", value={"number": "+49 89 12345", "label": "mobil"}).json() == {"ok": True, "undo": None}
    assert edit(op="add_postal", value={"street": "Hauptstr. 1", "postal_code": "80331", "city": "München"}).json()["ok"]
    assert edit(op="part", field="organization", value="Beispiel GmbH").json()["ok"]
    assert edit(op="birthday", value="17.05.").json()["ok"]
    assert edit(op="add_url", value="example.org").json()["ok"]
    r = edit(op="add_phone", value="nein")
    assert r.status_code == 400 and r.json()["error"] == "Das ist keine gültige Telefonnummer"
    page = client.get(f"/contacts/{cid}").text
    for piece in ('href="tel:+498912345"', "Hauptstr. 1, 80331 München", "Beispiel GmbH", 'value="17.05."',
                  'href="https://example.org"', 'rel="noopener noreferrer"', "data-copy=\"Anna Berg\nHauptstr. 1\n80331 München\""):
        assert piece in page, piece
    with client.app.state.factory() as s:
        pid = s.scalar(select(ContactPhone.id))
    undo = edit(op="drop_phone", id=pid).json()["undo"]
    assert undo and "tel:" not in client.get(f"/contacts/{cid}").text
    assert client.post("/contacts/undo", headers=ORIGIN, json={"mark": undo}).json() == {"ok": True, "contact": cid}
    assert 'href="tel:+498912345"' in client.get(f"/contacts/{cid}").text


def test_errors_in_the_language_of_the_user(client):
    with client.app.state.factory() as s:
        set_user_value(s, UI_KEY, {"language": "en"})
        c = person(s, "Anna Berg", "anna@example.org")
        other = person(s, "Bernd", domains=["firma.example"])
        s.commit()
        cid, oid = c.id, other.id
    r = client.post(f"/contacts/{cid}/edit", headers=ORIGIN, json={"op": "add_phone", "value": "no"})
    assert r.json()["error"] == "This is not a valid telephone number"
    assert client.get("/contacts/999999").json()["detail"] == "Unknown contact"
    r = client.post("/contacts", headers=ORIGIN, data={"id": str(cid), "name": "Anna", "addr_id": "1", "new_domain": "firma.example"},
                    follow_redirects=False)
    page = client.get(r.headers["location"]).text
    assert "The domain already belongs to another contact: firma.example" in page and oid


def test_the_list_finds_numbers_places_and_organisations(client):
    with client.app.state.factory() as s:
        a = person(s, "Anna Berg", "anna@example.org")
        ce.apply(s, a, {"op": "add_phone", "value": "+49 89 12345"})
        ce.apply(s, a, {"op": "add_postal", "value": {"street": "Hauptstr. 1", "city": "München"}})
        ce.apply(s, a, {"op": "part", "field": "organization", "value": "Beispiel GmbH"})
        b = person(s, "Carl Zeller", "carl@example.net")
        ce.apply(s, b, {"op": "part", "field": "given_name", "value": "Carl"})
        ce.apply(s, b, {"op": "part", "field": "family_name", "value": "Zeller"})
        s.commit()

    def names(q):
        page = client.get("/contacts", params={"q": q}).text
        return [n for n in ("Anna Berg", "Carl Zeller") if f">{n}</a>" in page]
    assert names("089 123") == ["Anna Berg"] and names("0049 8912") == ["Anna Berg"] and names("münchen") == ["Anna Berg"]
    assert names("beispiel gmbh") == ["Anna Berg"] and names("zeller") == ["Carl Zeller"] and names("0171") == []
    page = client.get("/contacts").text
    assert 'data-ab-digits="498912345"' in page and "Beispiel GmbH" in page and 'href="tel:+498912345"' in page
    assert page.index(">Anna Berg</a>") < page.index(">Carl Zeller</a>")

    assert client.post("/contacts/view", headers=ORIGIN, json={"sort": "family", "show": "family", "x": 1}).json() == {
        "ok": True, "sort": "family", "show": "family", "layout": "list"}
    page = client.get("/contacts").text
    assert ">Zeller, Carl</a>" in page and ">Anna Berg</a>" in page       # no stored parts: the name as it is
    assert 'data-letter="Z" id="letter-Z"' in page and 'data-letter="A" id="letter-A"' in page
    assert client.post("/contacts/view", headers=ORIGIN, json={"sort": "nonsense"}).json()["sort"] == "family"


def test_the_new_fields_do_not_reach_ai_clients(client):
    from mailanalyzer.config import AppConfig
    from mailanalyzer.mcpserver import McpServer
    from test_mcp import call, set_mcp
    set_mcp(client.app.state.factory)
    with client.app.state.factory() as s:
        a = person(s, "Anna Berg", "anna@example.org")
        ce.apply(s, a, {"op": "add_phone", "value": "+49 89 12345"})
        ce.apply(s, a, {"op": "add_postal", "value": {"street": "Hauptstr. 1", "city": "München"}})
        ce.apply(s, a, {"op": "birthday", "value": "17.05.1980"})
        s.commit()
    cfg = AppConfig(data_dir=str(client.app.state.config.data_dir))
    server = McpServer(client.app.state.factory, lambda: cfg, client.app.state.store, base_url="http://testserver")
    out = call(server, "list_contacts")["structuredContent"]
    assert [c["address"] for c in out["contacts"]] == ["anna@example.org"]
    assert not any(word in str(out) for word in ("12345", "Hauptstr", "München", "1980"))


# ------------------------------------------------------------------- transfer
def test_export_and_import_keep_the_new_fields(factory):
    with factory() as s:
        a = person(s, "Anna Berg", "anna@example.org")
        for data in ({"op": "add_phone", "value": {"number": "+49 89 12345", "label": "mobil"}},
                     {"op": "add_postal", "value": {"street": "Hauptstr. 1", "city": "München", "label": "privat"}},
                     {"op": "add_url", "value": "example.org"}, {"op": "birthday", "value": "17.05."},
                     {"op": "part", "field": "family_name", "value": "Berg"}):
            ce.apply(s, a, data)
        b = Contact(name="Oma Lisbeth", source="manual")
        s.add(b)
        ce.add_phone(b, "07351 12345")
        s.commit()
        data = transfer.export_data(s)
        assert data["version"] == 2
        for c in s.scalars(select(Contact)).all():
            s.delete(c)
        s.commit()
        stats = transfer.import_data(s, data)
        assert stats["contacts"] == 2
        anna = s.scalar(select(Contact).where(Contact.name == "Anna Berg"))
        assert (anna.family_name, anna.birthday, anna.uid) == ("Berg", "--05-17", a.uid)
        assert [(p.number, p.label) for p in anna.phones] == [("+49 89 12345", "mobil")]
        assert [(p.street, p.city, p.label) for p in anna.postals] == [("Hauptstr. 1", "München", "privat")]
        assert [u.url for u in anna.urls] == ["https://example.org"]
        oma = s.scalar(select(Contact).where(Contact.name == "Oma Lisbeth"))
        assert [p.number_norm for p in oma.phones] == ["0735112345"] and oma.addresses == []
        assert transfer.import_data(s, data)["contacts"] == 0       # again: nothing twice
        for item in data["contacts"]:                               # from another installation: other UIDs
            item["uid"] = "x-" + item["uid"]
        data["contacts"].append({"name": "J", "uid": "j", "postals": [{"street": 5}]})
        stats = transfer.import_data(s, data)
        assert stats["contacts"] == 1 and len(s.scalars(select(Contact)).all()) == 3     # Oma again (no address to know her by)
        assert s.scalar(select(ContactAddress.address)) == "anna@example.org"


# ------------------------------------------------------------------ migration
def test_contacts_from_before_get_a_uid(engine):  # noqa: F811
    _upgrade(engine, "0040")
    with engine.begin() as c:
        for i in (1, 2):
            c.execute(text("INSERT INTO contact (id, name, source, owner_id, created_at, updated_at) VALUES "
                           "(:i, :n, 'manual', :o, '2026-12-01 08:00:00+00', '2026-12-01 08:00:00+00')"),
                      {"i": i, "n": f"Kontakt {i}", "o": i})
    _upgrade(engine, "0041")
    with engine.connect() as c:
        uids = c.execute(text("SELECT uid FROM contact ORDER BY id")).scalars().all()
        assert len(set(uids)) == 2 and all(len(u) == 36 for u in uids)
        assert c.execute(text("SELECT count(*) FROM contact_phone")).scalar() == 0
    with engine.begin() as c:
        command.downgrade(alembic_config(c), "0040")
    with engine.connect() as c:
        assert c.execute(text("SELECT name FROM contact ORDER BY id")).scalars().all() == ["Kontakt 1", "Kontakt 2"]
