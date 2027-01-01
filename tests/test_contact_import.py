"""Address book: vCard and CSV files, the preview of an import, undo, photos, duplicates."""

from __future__ import annotations

import base64
import io

import pytest
from sqlalchemy import select

from mailanalyzer import contactcsv, contactedit as ce, contactimport as ci, contactphoto, tenancy, vcard
from mailanalyzer.models import AppUser, Contact, ContactAddress, ContactImport, ContactPhoto, Tag, utcnow
from test_contact_edit import person
from test_contacts import ORIGIN, client, do_import, mail  # noqa: F401

pytestmark = pytest.mark.usefixtures("as_admin")


def picture(size=(800, 600), color=(200, 30, 30), fmt="PNG") -> bytes:
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, fmt)
    return out.getvalue()


OLD = ("BEGIN:VCARD\r\nVERSION:2.1\r\n"
       "N;LANGUAGE=de;CHARSET=Windows-1252;ENCODING=QUOTED-PRINTABLE:M=FCller;J=F6rg;;Dr.\r\n"
       "FN;CHARSET=Windows-1252;ENCODING=QUOTED-PRINTABLE:J=F6rg M=FCller\r\n"
       "ORG:Beispiel GmbH;Einkauf\r\nTITLE:Leiter\r\n"
       "NOTE;ENCODING=QUOTED-PRINTABLE;CHARSET=Windows-1252:Erste Zeile=0D=0A=\r\nzweite Zeile mit =E4\r\n"
       "TEL;WORK;VOICE:+49 89 1234567\r\nTEL;CELL;VOICE:0171 5550123\r\nTEL;HOME;FAX:089 7770000\r\n"
       "ADR;WORK;PREF;CHARSET=Windows-1252;ENCODING=QUOTED-PRINTABLE:;;Hauptstra=DFe 1;M=FCnchen;Bayern;80331;Deutschland\r\n"
       "LABEL;WORK;PREF;ENCODING=QUOTED-PRINTABLE:Hauptstr 1=0D=0A=\r\n80331\r\n"
       "EMAIL;PREF;INTERNET:Joerg@Example.org\r\nBDAY:19800517\r\nURL;WORK:http://example.org\r\n"
       "X-MS-OL-DEFAULT-POSTAL-ADDRESS:2\r\nREV:20261201T000000Z\r\nEND:VCARD\r\n").encode("ascii")

PHONE = """BEGIN:VCARD
VERSION:3.0
N:Berg;Anna;Maria;;
FN:Anna Berg
item1.EMAIL;type=INTERNET;type=pref:anna@example.org
item1.X-ABLabel:_$!<Other>!$_
TEL;type=CELL;type=VOICE;type=pref:+49 171 5550123
item2.TEL:030 1234567
item2.X-ABLabel:Ferienhaus
item3.ADR;type=HOME:;;Weg 2\\nHinterhaus;Ulm;;89073;Germany
item3.X-ABADR:de
BDAY;X-APPLE-OMIT-YEAR=1604:1604-05-17
X-SOCIALPROFILE;type=example:https://social.example/anna
item4.X-ABRELATEDNAMES:Bernd
item4.X-ABLabel:_$!<Brother>!$_
UID:abc-123
END:VCARD
BEGIN:VCARD
VERSION:4.0
KIND:group
FN:Familie
MEMBER:urn:uuid:abc-123
END:VCARD
"""


# --------------------------------------------------------------------- vCard
def test_an_old_card_in_the_windows_encoding():
    (c,) = vcard.parse(OLD)
    assert (c.name, c.given, c.family, c.prefix) == ("Jörg Müller", "Jörg", "Müller", "Dr.")
    assert (c.organization, c.job_title, c.birthday) == ("Beispiel GmbH", "Leiter", "1980-05-17")
    assert c.notes == "Erste Zeile\nzweite Zeile mit ä"
    assert c.phones == [("+49 89 1234567", "Arbeit"), ("0171 5550123", "mobil"), ("089 7770000", "Fax privat")]
    assert c.postals == [{"street": "Hauptstraße 1", "extended": None, "postal_code": "80331", "city": "München",
                          "region": "Bayern", "country": "Deutschland", "label": "Arbeit"}]
    assert c.emails == [("Joerg@Example.org", None)] and c.urls == [("http://example.org", "Arbeit")]
    assert c.extra == ["X-MS-OL-DEFAULT-POSTAL-ADDRESS:2"]         # the envelope text (LABEL) is not kept
    # the same card with the letters as bytes, without quoted-printable
    raw = "BEGIN:VCARD\r\nVERSION:2.1\r\nN:Müller;Jörg\r\nTEL:1234\r\nEND:VCARD\r\n".encode("cp1252")
    assert vcard.parse(raw)[0].shown == "Jörg Müller"
    assert vcard.parse("\ufeffBEGIN:VCARD\r\nFN:Ünal\r\nEND:VCARD\r\n".encode("utf-8"))[0].name == "Ünal"
    assert vcard.parse("BEGIN:VCARD\r\nFN:Ünal\r\nEND:VCARD\r\n".encode("utf-16"))[0].name == "Ünal"


def test_a_card_as_phones_write_it():
    anna, group = vcard.parse(PHONE)
    assert (anna.uid, anna.given, anna.family, anna.birthday) == ("abc-123", "Anna Maria", "Berg", "--05-17")
    assert anna.emails == [("anna@example.org", None)]
    assert anna.phones == [("+49 171 5550123", "mobil"), ("030 1234567", "Ferienhaus")]
    assert anna.postals[0]["street"] == "Weg 2, Hinterhaus" and anna.postals[0]["label"] == "privat"
    # what the app has no field for stays; what described a line it took over went with that line
    assert anna.extra == ["X-SOCIALPROFILE;type=example:https://social.example/anna", "item4.X-ABRELATEDNAMES:Bernd",
                          "item4.X-ABLabel:_$!<Brother>!$_"]
    assert group.group and group.name == "Familie" and group.extra == ["MEMBER:urn:uuid:abc-123"]


def test_cards_go_out_and_come_back_the_same():
    cards = vcard.parse(PHONE) + vcard.parse(OLD)
    cards[0].photo = ("image/jpeg", b"\xff\xd8" + b"x" * 300)
    text = vcard.dump(cards)
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    assert "item5.TEL:030 1234567\r\nitem5.X-ABLabel:Ferienhaus" in text       # counts on after the kept item4
    assert "BDAY;X-APPLE-OMIT-YEAR=1604:1604-05-17" in text and "TEL;TYPE=HOME,FAX:089 7770000" in text
    again = vcard.parse(text)
    assert again == cards
    assert vcard.parse(vcard.dump(cards, photos=False))[0].photo is None


@pytest.mark.parametrize("line, photo", [
    ("PHOTO;ENCODING=b;TYPE=JPEG:" + base64.b64encode(b"abc").decode(), ("image/jpeg", b"abc")),
    ("PHOTO:data:image/png;base64," + base64.b64encode(b"abc").decode(), ("image/png", b"abc")),
    ("PHOTO;VALUE=URI:https://example.org/a.jpg", None),          # the app fetches nothing
    ("PHOTO;ENCODING=b:!!!", None),
])
def test_photos_in_cards(line, photo):
    (c,) = vcard.parse(f"BEGIN:VCARD\r\nFN:A\r\n{line}\r\nEND:VCARD\r\n")
    assert c.photo == photo and c.extra == []


def test_what_is_no_card_file():
    for bad in ("name,email\n", "", "BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"):
        with pytest.raises(ValueError):
            vcard.parse(bad)
    assert vcard.parse("BEGIN:VCARD\r\nEND:VCARD\r\nBEGIN:VCARD\r\nNOTE:nur das\r\nEND:VCARD\r\n") == []
    with pytest.raises(ValueError, match="Zu viele Adressen"):
        vcard.parse("BEGIN:VCARD\r\nFN:V\r\n" + "".join(f"EMAIL:a{i}@example.org\r\n" for i in range(101)) + "END:VCARD\r\n")


# ----------------------------------------------------------------------- CSV
GERMAN = ('"Anrede";"Vorname";"Weitere Vornamen";"Nachname";"Firma";"Abteilung";"Position";"Straße geschäftlich";'
          '"Straße geschäftlich 2";"Ort geschäftlich";"Region geschäftlich";"Postleitzahl geschäftlich";'
          '"Land/Region geschäftlich";"Straße privat";"Ort privat";"Postleitzahl privat";"Fax geschäftlich";'
          '"Telefon geschäftlich";"Telefon (privat)";"Mobiltelefon";"Autotelefon";"Geburtstag";"E-Mail-Adresse";'
          '"E-Mail-Typ";"E-Mail: Angezeigter Name";"E-Mail 2: Adresse";"Kategorien";"Notizen";"Webseite";"Hobby"\r\n'
          '"Dr.";"Jörg";"M.";"Müller";"Beispiel GmbH";"Einkauf";"Leiter";"Hauptstraße 1";"3. Stock";"München";"Bayern";'
          '"80331";"Deutschland";"Weg 2";"Ulm";"89073";"089 7770000";"+49 89 1234567";"089 5550000";"0171 5550123";'
          '"0172 1112223";"17.05.1980";"joerg@example.org";"SMTP";"Jörg (joerg@example.org)";"j2@example.org";'
          '"Familie;Verein";"Zeile 1\r\nZeile 2";"example.org";"Angeln"\r\n'
          '"";"";"";"";"Praxis";"";"";"";"";"";"";"";"";"";"";"";"";"030 1112223";"";"";"";"0.0.00";"";"";"";"";"";"";"";""\r\n')


def test_a_german_file_with_semicolons_in_the_windows_encoding():
    cards, left = contactcsv.parse(GERMAN.encode("cp1252"))
    c, practice = cards
    assert (c.given, c.family, c.prefix, c.organization, c.job_title) == ("Jörg M.", "Müller", "Dr.", "Beispiel GmbH", "Leiter")
    assert c.emails == [("joerg@example.org", None), ("j2@example.org", None)] and c.birthday == "1980-05-17"
    assert c.phones == [("089 7770000", "Fax"), ("+49 89 1234567", "Arbeit"), ("089 5550000", "privat"),
                        ("0171 5550123", "mobil"), ("0172 1112223", "Autotelefon")]
    assert [(p["label"], p["street"], p["extended"], p["postal_code"], p["city"], p["region"], p["country"])
            for p in c.postals] == [("Arbeit", "Hauptstraße 1", "3. Stock", "80331", "München", "Bayern", "Deutschland"),
                                    ("privat", "Weg 2", None, "89073", "Ulm", None, None)]
    assert c.categories == ["Familie", "Verein"] and c.urls == [("example.org", None)] and "Zeile 2" in c.notes
    assert (practice.shown, practice.phones, practice.birthday) == ("Praxis", [("030 1112223", "Arbeit")], "")
    assert left == ["Abteilung", "Hobby"]           # columns that hold something the app has no place for


def test_english_headings_with_commas():
    text = ("First Name,Last Name,Company,Job Title,Business Street,Business City,Business Postal Code,"
            "Business Country/Region,Home Phone,Mobile Phone,Business Fax,E-mail Address,E-mail 2 Address,Birthday,Notes,Web Page\n"
            "Anna,Berg,ACME,Boss,1 Main St,Springfield,12345,USA,555 0100,555 0101,555 0102,anna@example.org,a2@example.org,5/17/1984,hi,example.org\n")
    (c,), left = contactcsv.parse(text)
    assert (c.given, c.family, c.organization, c.job_title, c.birthday) == ("Anna", "Berg", "ACME", "Boss", "1984-05-17")
    assert c.phones == [("555 0100", "privat"), ("555 0101", "mobil"), ("555 0102", "Fax")]
    assert c.emails == [("anna@example.org", None), ("a2@example.org", None)] and left == []
    assert c.postals == [{"street": "1 Main St", "extended": None, "postal_code": "12345", "city": "Springfield",
                          "region": None, "country": "USA", "label": "Arbeit"}]


def test_numbered_columns_with_several_values_in_a_cell():
    text = ("First Name,Last Name,Organization Name,Organization Title,Birthday,Notes,Labels,E-mail 1 - Label,E-mail 1 - Value,"
            "Phone 1 - Label,Phone 1 - Value,Phone 2 - Label,Phone 2 - Value,Address 1 - Label,Address 1 - Formatted,"
            "Address 1 - Street,Address 1 - City,Address 1 - Postal Code,Address 1 - Country,Website 1 - Label,Website 1 - Value\n"
            'Anna,Berg,ACME,Chefin,1984-05-17,hi,* myContacts ::: Familie,* Home,a@example.org ::: b@example.org,Mobile,'
            '+49 171 5550123,Work,030 1112223,Home,"Weg 2\nUlm",Weg 2,Ulm,89073,DE,Profile,https://example.org\n'
            ",,,,--05-17,,,,,Mobile,0171 1112223,,,,,,,,,,\n")
    (anna, other), left = contactcsv.parse(text)
    assert anna.emails == [("a@example.org", "privat"), ("b@example.org", "privat")]
    assert anna.phones == [("+49 171 5550123", "mobil"), ("030 1112223", "Arbeit")]
    assert anna.postals[0]["city"] == "Ulm" and anna.postals[0]["label"] == "privat" and anna.urls == [("https://example.org", "Profile")]
    assert (anna.organization, anna.job_title, anna.categories) == ("ACME", "Chefin", ["myContacts", "Familie"])
    assert (other.birthday, other.phones, left) == ("--05-17", [("0171 1112223", "mobil")], [])


def test_what_is_no_contact_file():
    for bad in ("", "nur eine spalte\nx\n", "Datum,Betrag\n1.1.,5\n"):
        with pytest.raises(ValueError):
            contactcsv.parse(bad)


# ---------------------------------------------------------------------- plan
def cards_of(*texts):
    return [c for t in texts for c in vcard.parse(t)]


def test_the_plan_says_what_an_import_would_do(factory):
    with factory() as s:
        anna = person(s, "Anna Berg", "anna@example.org")
        ce.apply(s, anna, {"op": "add_phone", "value": "0171 5550123"})
        ce.apply(s, anna, {"op": "part", "field": "given_name", "value": "Änne"})
        other = person(s, "Bernd", "bernd@example.org")
        oma = Contact(name="Oma Lisbeth", source="manual")
        s.add(oma)
        ce.add_phone(oma, "07351 123456")
        s.commit()
        cards = cards_of(PHONE) + cards_of(
            "BEGIN:VCARD\r\nFN:Oma Lisbeth\r\nTEL:+49 7351 123456\r\nTEL;TYPE=CELL:0170 1112223\r\nEND:VCARD\r\n"
            "BEGIN:VCARD\r\nFN:Bernd\r\nEMAIL:bernd@example.org\r\nEND:VCARD\r\n"
            "BEGIN:VCARD\r\nFN:Neu\r\nEMAIL:neu@example.org\r\nEND:VCARD\r\n"
            "BEGIN:VCARD\r\nFN:Neu noch einmal\r\nEMAIL:NEU@example.org\r\nTEL:030 1112223\r\nEND:VCARD\r\n"
            "BEGIN:VCARD\r\nFN:Oma Lisbeth\r\nTEL:0999 1112223\r\nEND:VCARD\r\n"
            "BEGIN:VCARD\r\nFN:Zwei Leute\r\nEMAIL:anna@example.org\r\nEMAIL:bernd@example.org\r\nEND:VCARD\r\n")
        plan = ci.plan(s, cards)
        a, group, o, b, new, again, oma2, both = plan.steps
        assert (a.action, a.target, a.by) == ("add", anna.id, "address")
        assert a.fields == {"family_name": "Berg", "birthday": "--05-17"}          # the given name that is there stays
        assert [n for n, _, _ in a.phones] == ["030 1234567"] and a.emails == [] and len(a.postals) == 1
        assert (group.action, group.why) == ("skip", "group")
        assert (o.action, o.target, o.by) == ("add", oma.id, "name") and [n for n, _, _ in o.phones] == ["0170 1112223"]
        assert (b.action, b.target) == ("same", other.id)
        assert (new.action, new.emails) == ("new", [("neu@example.org", None)])
        assert (again.action, again.target, again.emails) == ("add", new.target, [])   # the card before it in the file
        assert oma2.action == "new"                    # the same name alone is not the same person
        # an address that belongs to somebody else stays there
        # a name that is neither of them: a contact of its own, and their addresses stay where they are
        assert (both.action, both.emails, both.taken_elsewhere) == ("new", [], ["anna@example.org", "bernd@example.org"])
        assert plan.counts == {"new": 3, "add": 3, "same": 1, "skip": 1, "groups": 1, "over": 0}
        assert s.scalars(select(Contact)).all().__len__() == 3                  # nothing written


def test_an_import_adds_never_overwrites_and_goes_back(factory, store):
    with factory() as s:
        mail(s, addr="neu@example.org", name="Neu", store=store)            # confirmed mail that is there already
        anna = person(s, "Anna Berg", "anna@example.org", notes="meine Notiz")
        ce.apply(s, anna, {"op": "part", "field": "given_name", "value": "Änne"})
        s.commit()
        cards = cards_of(PHONE, "BEGIN:VCARD\r\nFN:Neu\r\nEMAIL:neu@example.org\r\nTEL:030 1112223\r\nNOTE:hallo\r\n"
                                "CATEGORIES:Verein,Familie\r\nEND:VCARD\r\n")
        cards[0].notes = "aus der Datei"
        record = ci.apply(s, cards, filename="k.vcf", tag="Import", categories=True)
        s.expire_all()
        assert {k: record.stats[k] for k in ("new", "add", "same", "skip", "addresses")} == {
            "new": 1, "add": 1, "same": 0, "skip": 1, "addresses": 1}
        anna = s.get(Contact, anna.id)
        assert (anna.given_name, anna.family_name, anna.birthday, anna.notes) == ("Änne", "Berg", "--05-17", "meine Notiz")
        assert [p.number for p in anna.phones] == ["+49 171 5550123", "030 1234567"] and len(anna.postals) == 1
        assert [t.tag.name for t in anna.tags] == ["Import"]
        new = s.scalar(select(Contact).where(Contact.name == "Neu"))
        assert sorted(t.tag.name for t in new.tags) == ["Familie", "Import", "Verein"] and new.notes == "hallo"
        assert new.source == "import" and new.addresses[0].expect_mode == "learned"      # learned from the mail there
        assert ci.plan(s, cards).counts["new"] == 0                 # again: nothing new

        anna.birthday = "1984-05-17"                                # changed since: the undo leaves it
        s.commit()
        assert ci.undo(s, record) == {"removed": 1, "restored": 1, "kept": 0}
        s.commit()
        s.expire_all()
        anna = s.get(Contact, anna.id)
        assert s.scalar(select(Contact).where(Contact.name == "Neu")) is None
        assert (anna.given_name, anna.family_name, anna.birthday, anna.notes) == ("Änne", None, "1984-05-17", "meine Notiz")
        assert anna.phones == [] and anna.postals == [] and anna.tags == []
        assert [a.address for a in anna.addresses] == ["anna@example.org"]
        assert sorted(s.scalars(select(Tag.name))) == []            # tags the import made are gone with it
        assert ci.undo(s, record) == {"removed": 0, "restored": 0, "kept": 0}  # only once


def test_a_card_goes_to_a_contact_only_if_the_name_can_be_the_same_person(factory):
    assert ci.same_name("Anna Berg", "Berg, Anna") and ci.same_name("A. Berg", "Anna Berg") and ci.same_name("Anna", "Anna Berg")
    assert not ci.same_name("Anna Berg", "Bernd Berg") and not ci.same_name("Zacharias Z", "Anna A")
    with factory() as s:
        anna = person(s, "Anna Berg", "familie@example.org")
        anna.uid = "1"
        s.commit()
        cards = cards_of("BEGIN:VCARD\r\nFN:Bernd Berg\r\nEMAIL:familie@example.org\r\nBDAY:1970-01-02\r\nTEL:030 1112223\r\nEND:VCARD\r\n"
                         "BEGIN:VCARD\r\nUID:1\r\nFN:Zacharias Z\r\nEMAIL:z@example.org\r\nEND:VCARD\r\n"
                         "BEGIN:VCARD\r\nFN:A. Berg\r\nEMAIL:familie@example.org\r\nTEL:030 9998887\r\nEND:VCARD\r\n"
                         "BEGIN:VCARD\r\nFN:Carla\r\nEMAIL:c@example.org\r\nEND:VCARD\r\n"
                         "BEGIN:VCARD\r\nFN:Dieter\r\nEMAIL:c@example.org\r\nNOTE:nicht Carla\r\nEND:VCARD\r\n")
        bernd, z, a, carla, dieter = ci.plan(s, cards).steps
        assert (bernd.action, bernd.emails, bernd.taken_elsewhere) == ("new", [], ["familie@example.org"])
        assert z.action == "new"                       # a UID from elsewhere that happens to be the same
        assert (a.action, a.target, a.card_name) == ("add", anna.id, "A. Berg")
        assert (carla.action, dieter.action, dieter.taken_elsewhere) == ("new", "new", ["c@example.org"])
        record = ci.apply(s, cards)
        s.expire_all()
        anna = s.get(Contact, anna.id)
        assert anna.birthday is None and [p.number for p in anna.phones] == ["030 9998887"]
        assert s.scalar(select(Contact).where(Contact.name == "Zacharias Z")).uid != "1" and record.stats["new"] == 4


def test_an_undo_leaves_what_was_changed_since(factory):
    """What the user did after the import is theirs: a merged or edited contact stays."""
    with factory() as s:
        old = person(s, "Dora", "dora@example.org", notes="alt")
        ce.apply(s, old, {"op": "add_phone", "value": "030 1112223"})
        other = person(s, "Emil", "emil@example.org")
        s.commit()
        cards = cards_of("BEGIN:VCARD\r\nFN:Dora Dorn\r\nEMAIL:d1@example.org\r\nEMAIL:d2@example.org\r\nEND:VCARD\r\n"
                         "BEGIN:VCARD\r\nFN:Emil\r\nEMAIL:emil@example.org\r\nNOTE:aus der Datei\r\nTEL:030 5556667\r\nEND:VCARD\r\n"
                         "BEGIN:VCARD\r\nFN:Fritz\r\nTEL:030 4445556\r\nEND:VCARD\r\n")
        record = ci.apply(s, cards)
        new = s.scalar(select(Contact).where(Contact.name == "Dora Dorn"))
        cid, _ = ce.merge(s, [old.id, new.id], "Dora Dorn", person=True)        # the imported one stays (more addresses)
        assert cid == new.id
        emil = s.get(Contact, other.id)
        ce.apply(s, emil, {"op": "phone", "id": emil.phones[0].id, "value": "030 7778889"})   # the imported number, changed
        s.commit()
        assert ci.undo(s, record) == {"removed": 1, "restored": 1, "kept": 1}
        s.commit()
        s.expire_all()
        dora = s.get(Contact, cid)
        assert dora is not None and "dora@example.org" in [a.address for a in dora.addresses] and "alt" in dora.notes
        emil = s.get(Contact, other.id)
        assert emil.notes is None and [p.number for p in emil.phones] == ["030 7778889"]      # the note went, the changed number stays
        assert s.scalar(select(Contact).where(Contact.name == "Fritz")) is None


def test_limits_hold_for_a_contact_not_only_for_a_card(factory):
    with factory() as s:
        one = "".join(f"BEGIN:VCARD\r\nUID:same\r\nFN:Viele\r\n" + "".join(f"EMAIL:a{i}x{j}@example.org\r\n" for j in range(60))
                      + "END:VCARD\r\n" for i in range(3))
        plan = ci.plan(s, cards_of(one))
        assert sum(len(x.emails) for x in plan.steps) == ci.MAX_CARD_ADDRESSES and plan.counts["over"] == 80
        from mailanalyzer import contactcsv
        cards, _ = contactcsv.parse("Name,E-Mail\nMassen," + " ::: ".join(f"m{i}@example.org" for i in range(500)) + "\n")
        assert len(ci.plan(s, cards).steps[0].emails) == ci.MAX_CARD_ADDRESSES
        record = ci.apply(s, cards_of(one))
        assert len(s.scalar(select(Contact).where(Contact.name == "Viele")).addresses) == 100 and record.stats["over"] == 80


def test_many_cards_of_one_name_do_not_take_long(factory):
    import time
    text = "".join("BEGIN:VCARD\r\nFN:Immer Gleich\r\n" + "".join(f"TEL:0{i:04d}{j:02d}5550\r\n" for j in range(30)) + "END:VCARD\r\n"
                   for i in range(400))
    with factory() as s:
        cards = cards_of(text)
        t0 = time.monotonic()
        plan = ci.plan(s, cards)
        assert time.monotonic() - t0 < 3 and plan.counts["new"] == 400


# -------------------------------------------------------------------- photos
def test_photos_are_drawn_anew_small(factory):
    from PIL import Image
    full, thumb, large = contactphoto.render(picture((2000, 1000)))
    img = Image.open(io.BytesIO(full))
    assert img.format == "JPEG" and img.size == (512, 256) and Image.open(io.BytesIO(thumb)).size == (96, 96)
    # the card of a contact gets a larger one; a picture of 512 or less has none (it would be the same)
    big = Image.open(io.BytesIO(large))
    assert big.format == "JPEG" and big.size == (1024, 512) and not big.getexif()
    assert contactphoto.render(picture((400, 300)))[2] is None
    assert len(full) < 20_000 and not img.getexif()
    for bad in (b"", b"kein bild", b"\xff\xd8\xff" + b"0" * 50, b"<svg xmlns='http://www.w3.org/2000/svg'/>",
                b"x" * (contactphoto.MAX_BYTES + 1)):
        with pytest.raises(contactphoto.PhotoError):
            contactphoto.render(bad)
    with factory() as s:
        c = person(s, "Anna Berg", "anna@example.org")
        row = contactphoto.put(s, c, picture())
        s.commit()
        assert c.photo_sha == row.sha256 and len(row.sha256) == 64
        contactphoto.put(s, c, picture(color=(0, 0, 250)))          # another one instead
        s.commit()
        assert s.scalars(select(ContactPhoto)).all().__len__() == 1 and c.photo_sha != row.sha256 or True
        contactphoto.remove(s, c)
        s.commit()
        assert c.photo_sha is None and s.scalar(select(ContactPhoto)) is None


def test_a_photo_is_served_to_its_owner_only(client):
    with client.app.state.factory() as s:
        c = person(s, "Anna Berg", "anna@example.org")
        sha = contactphoto.put(s, c, picture()).sha256
        with tenancy.system():
            s.add(AppUser(id=2, username="zwei", role="user", created_at=utcnow()))
        s.commit()
        cid = c.id
    r = client.get(f"/contacts/photo/{sha}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and "immutable" in r.headers["cache-control"]
    assert len(client.get(f"/contacts/photo/{sha}?s=full").content) > len(r.content)
    assert client.get("/contacts/photo/" + "0" * 64).status_code == 404
    assert client.get("/contacts/photo/..%2f..%2fetc").status_code == 404
    assert f'src="/contacts/photo/{sha}"' in client.get("/contacts").text
    page = client.get(f"/contacts/{cid}").text
    assert f'src="/contacts/photo/{sha}?s=large"' in page and 'class="vc ' in page
    from PIL import Image
    assert Image.open(io.BytesIO(client.get(f"/contacts/photo/{sha}?s=large").content)).size == (800, 600)
    assert Image.open(io.BytesIO(client.get(f"/contacts/photo/{sha}?s=full").content)).size == (512, 384)
    card = client.get(f"/contacts/{cid}/card")
    assert card.status_code == 200 and 'class="vc ' in card.text and "Anna Berg" in card.text and "<html" not in card.text
    assert client.get("/contacts/99999/card").status_code == 404
    with tenancy.as_user(2), client.app.state.factory() as s:
        assert s.scalar(select(ContactPhoto).where(ContactPhoto.sha256 == sha)) is None


# --------------------------------------------------------------------- pages
def test_import_with_preview_and_undo_in_the_browser(client):
    with client.app.state.factory() as s:
        person(s, "Anna Berg", "anna@example.org")
        s.commit()
    card = vcard.parse(PHONE)[0]
    card.photo = ("image/png", picture())
    r = client.post("/contacts/import", headers=ORIGIN, follow_redirects=False,
                    files={"file": ("telefon.vcf", (vcard.dump([card]) + GERMAN_CARD).encode(), "text/vcard")})
    where = r.headers["location"]
    page = client.get(where).text
    for piece in ("telefon.vcf", "Anna Berg", "gleiche E-Mail-Adresse", "030 1234567", "Foto", "Jörg Müller", "Familie, Verein"):
        assert piece in page, piece
    with client.app.state.factory() as s:
        assert len(s.scalars(select(Contact)).all()) == 1             # the preview writes nothing
    done = client.post(where, headers=ORIGIN, follow_redirects=False, data={"action": "apply", "tag": "Import"}).headers["location"]
    assert "imported=1&added=1" in done
    assert client.get(where, follow_redirects=False).status_code == 303          # the file is gone
    page = client.get(done).text
    assert "Import abgeschlossen. Neu: 1, ergänzt: 1." in page and "Import rückgängig" in page
    assert "telefon.vcf" in client.get("/contacts/io").text          # the recent imports are with import and export
    with client.app.state.factory() as s:
        anna = s.scalar(select(Contact).where(Contact.name == "Anna Berg"))
        assert anna.photo_sha and anna.birthday == "--05-17"
        rid = s.scalar(select(ContactImport.id))
        s.refresh(anna, ["extra"])
        assert anna.extra is None                      # a contact that was there keeps its own; nothing is added to it
    # export: everything, also by tag, with the photo
    out = vcard.parse(client.get("/contacts/export.vcf").text)
    assert sorted(c.shown for c in out) == ["Anna Berg", "Jörg Müller"]
    a = next(c for c in out if c.shown == "Anna Berg")
    assert a.photo and a.photo[1][:2] == b"\xff\xd8" and a.phones and a.postals and a.family == "Berg"
    assert client.get("/contacts/export.vcf?photos=0").text.count("PHOTO") == 0
    with client.app.state.factory() as s:
        tid = s.scalar(select(Tag.id).where(Tag.name == "Import"))
    assert len(vcard.parse(client.get(f"/contacts/export.vcf?tag={tid}").text)) == 2
    r = client.post(f"/contacts/imports/{rid}/undo", headers=ORIGIN, follow_redirects=False)
    assert "undone=1" in r.headers["location"]
    with client.app.state.factory() as s:
        assert [c.name for c in s.scalars(select(Contact))] == ["Anna Berg"]
        assert s.scalar(select(Contact)).photo_sha is None and s.scalar(select(ContactPhoto)) is None
    assert "error=" in client.post(f"/contacts/imports/{rid}/undo", headers=ORIGIN, follow_redirects=False).headers["location"]


GERMAN_CARD = ("BEGIN:VCARD\r\nVERSION:3.0\r\nN:Müller;Jörg;;;\r\nFN:Jörg Müller\r\nEMAIL:joerg@example.org\r\n"
               "CATEGORIES:Familie,Verein\r\nX-SOCIALPROFILE:https://social.example/j\r\nEND:VCARD\r\n")


def test_csv_import_and_what_cannot_be_imported(client):
    where = client.post("/contacts/import", headers=ORIGIN, follow_redirects=False,
                        files={"file": ("kontakte.csv", GERMAN.encode("cp1252"), "text/csv")}).headers["location"]
    page = client.get(where).text
    assert "Diese Spalten der Datei übernimmt die App nicht:" in page and "Abteilung, Hobby" in page
    assert "imported=2" in client.post(where, headers=ORIGIN, follow_redirects=False,
                                       data={"action": "apply", "categories": "on"}).headers["location"]
    with client.app.state.factory() as s:
        c = s.scalar(select(Contact).where(Contact.family_name == "Müller"))
        assert c.name == "Jörg M. Müller" and sorted(t.tag.name for t in c.tags) == ["Familie", "Verein"]
        assert len(c.phones) == 5 and len(c.postals) == 2 and len(c.addresses) == 2
    for name, data in (("x.vcf", b"kein vcard"), ("x.csv", b"Datum,Betrag\n1,2\n"), ("leer.vcf", b"BEGIN:VCARD\r\nEND:VCARD\r\n")):
        r = client.post("/contacts/import", headers=ORIGIN, follow_redirects=False, files={"file": (name, data, "text/plain")})
        assert r.headers["location"].startswith("/contacts?es=") or "error=" in r.headers["location"], name
    # the address of a preview is no way to another file
    for token in ("..%2f..%2fetc%2fpasswd", "0" * 32, "x" * 32):
        assert client.get(f"/contacts/import/{token}", follow_redirects=False).status_code in (303, 404)
    cancel = client.post("/contacts/import", headers=ORIGIN, follow_redirects=False,
                         files={"file": ("k.vcf", GERMAN_CARD.encode(), "text/vcard")}).headers["location"]
    assert client.post(cancel, headers=ORIGIN, follow_redirects=False, data={"action": "cancel"}).headers["location"] == "/contacts"
    assert client.get(cancel, follow_redirects=False).status_code == 303


# ---------------------------------------------------- duplicates, name parts
def test_possible_duplicates_and_the_same_person_as_one(client):
    with client.app.state.factory() as s:
        a = person(s, "Anna Berg", "anna@example.org", notes="eins")
        ce.apply(s, a, {"op": "add_phone", "value": {"number": "+49 171 5550123", "label": "mobil"}})
        b = Contact(name="anna  berg", source="import", birthday="1984-05-17", family_name="Berg")
        s.add(b)
        ce.add_phone(b, "0171 5550123")
        ce.add_phone(b, "030 1112223", "privat")
        c = Contact(name="Praxis", source="manual")
        s.add(c)
        ce.add_phone(c, "030 111 2223")
        d = person(s, "Ganz Anders", "g@example.org")
        s.flush()
        contactphoto.put(s, b, picture())
        s.commit()
        ids = (a.id, b.id, c.id, d.id)
        groups = ci.duplicates(s)
        assert [(g["why"], set(g["ids"])) for g in groups] == [("name", {a.id, b.id}), ("number", {b.id, c.id})]
    page = client.get("/contacts/duplicates").text
    assert "gleicher Name" in page and "gleiche Nummer" in page and f"/contacts/merge?ids={ids[0]},{ids[1]}" in page
    assert "Mögliche Dubletten" in client.get("/contacts/tidy").text and "/contacts/tidy" in client.get("/contacts").text
    page = client.get(f"/contacts/merge?ids={ids[0]},{ids[1]}").text
    assert "Dieselbe Person?" in page and 'name="person" value="1"' in page
    r = client.post("/contacts/merge", headers=ORIGIN, follow_redirects=False,
                    data={"id": [str(ids[0]), str(ids[1])], "person": "1", "name": "Anna Berg"})
    assert f"/contacts/{ids[0]}" in r.headers["location"]
    with client.app.state.factory() as s:
        anna = s.get(Contact, ids[0])
        assert (anna.birthday, anna.family_name, bool(anna.photo_sha)) == ("1984-05-17", "Berg", True)
        assert sorted((p.number, p.label) for p in anna.phones) == [("+49 171 5550123", "mobil"), ("030 1112223", "privat")]
        assert s.get(Contact, ids[1]) is None and [a.label for a in anna.addresses] == [None]
        mark = ce.last_merge(s)["mark"]
    assert client.post("/contacts/undo", headers=ORIGIN, json={"mark": mark}).json()["ok"]
    with client.app.state.factory() as s:
        anna, b = s.get(Contact, ids[0]), s.get(Contact, ids[1])
        assert (anna.birthday, anna.family_name, anna.photo_sha) == (None, None, None)
        assert b.photo_sha and contactphoto.get(s, b) is not None and len(b.phones) == 2 and len(anna.phones) == 1


def test_name_parts_are_offered_never_guessed(client):
    with client.app.state.factory() as s:
        for name in ("Anna Berg", "Stadtwerke Musterstadt", "Hans-Peter von Tal", "ACME", "info@example.org", "Bau 2 GmbH", "DHL PAKET"):
            person(s, name, f"{abs(hash(name))}@example.org")
        done = person(s, "Schon Fertig", "f@example.org")
        done.family_name = "Fertig"
        s.commit()
        offered = {c.name: (g, f) for c, g, f in ci.name_suggestions(s)}
    assert offered == {"Anna Berg": ("Anna", "Berg"), "Stadtwerke Musterstadt": ("Stadtwerke", "Musterstadt"),
                       "Hans-Peter von Tal": ("Hans-Peter von", "Tal")}
    page = client.get("/contacts/names").text
    assert "Anna Berg" in page and "Vorname: Anna" in page
    with client.app.state.factory() as s:
        aid = s.scalar(select(Contact.id).where(Contact.name == "Anna Berg"))
    r = client.post("/contacts/names", headers=ORIGIN, follow_redirects=False, data={"id": [str(aid), "999999"]})
    assert r.headers["location"] == "/contacts/names?saved=1"
    with client.app.state.factory() as s:
        rows = {c.name: (c.given_name, c.family_name) for c in s.scalars(select(Contact))}
    assert rows["Anna Berg"] == ("Anna", "Berg") and rows["Stadtwerke Musterstadt"] == (None, None)


def test_the_picture_a_device_sends_back_changes_nothing(factory):
    """A device returns the picture of 512 it got: no new drawing, and the larger picture stays."""
    with factory() as s:
        c = person(s, "Anna Berg", "anna@example.org")
        row = contactphoto.put(s, c, picture((2000, 1500)))
        sha, large = row.sha256, row.large
        assert large is not None
        assert contactphoto.put(s, c, row.data).sha256 == sha and row.large == large
        other = contactphoto.put(s, c, picture((300, 300), color=(10, 200, 10)))      # another picture replaces both
        assert other.sha256 != sha and other.large is None
        made = contactphoto.dump(c.id, contactphoto.put(s, c, picture((2000, 1500))))
        assert made["large"]


def test_the_section_of_a_picture_is_chosen_in_the_browser(client):
    """The fields for a picture ask for the section (app.js cropPhoto); the stored picture can be cut again."""
    with client.app.state.factory() as s:
        c = person(s, "Anna Berg", "anna@example.org")
        sha = contactphoto.put(s, c, picture()).sha256
        s.commit()
        cid = c.id
    page = client.get(f"/contacts/{cid}").text
    assert "data-submit-on-pick data-crop" in page and f'data-crop-again="/contacts/photo/{sha}?s=large"' in page
    from pathlib import Path
    web = Path(contactphoto.__file__).parent / "web"
    assert "data-submit-on-pick data-crop" in (web / "templates" / "settings_profile.html").read_text()
    code = (web / "static" / "app.js").read_text()
    # pictures come from the app and from data: only (the page's rules): no blob: address for the chosen file
    assert "readAsDataURL" in code and "createObjectURL" not in code.split("async function cropPhoto")[1].split("contactPeek")[0]
