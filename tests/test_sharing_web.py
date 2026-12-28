"""Address book: sharing contacts between users – the pages and what devices get."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from mailanalyzer import sharing, tenancy, vcard
from mailanalyzer.models import Contact, ContactAddress, ContactPhone, ContactTrash
from test_dav import HTTPS, NS, basic, dav_request, device, multistatus, sign_in, switch
from test_multi_user import NAMES, ORIGIN, two  # noqa: F401

JSON = {**ORIGIN, "accept": "application/json"}


def empty(c):
    for uid in (1, 2):
        with tenancy.as_user(uid), c.app.state.factory() as s:
            for row in s.scalars(select(Contact)).all():
                s.delete(row)
            s.commit()


def add(c, uid, name, address):
    with tenancy.as_user(uid), c.app.state.factory() as s:
        row = Contact(name=name, source="manual")
        s.add(row)
        row.addresses.append(ContactAddress(address=address, expect_mode="manual", expect_dmarc="pass", deviation_count=0))
        s.commit()
        return row.id


def names(c, uid):
    with tenancy.as_user(uid), c.app.state.factory() as s:
        return sorted((x.name, x.shared_level) for x in s.scalars(select(Contact)))


def test_asking_accepting_sharing_and_ending_on_the_pages(two):  # noqa: F811
    empty(two)
    cid = add(two, 1, "Anna Berg", "anna@example.org")
    add(two, 1, "Zweiter", "zwei@example.org")
    sign_in(two, 1)
    page = two.get("/contacts/sharing").text
    assert "Anna" in page and "Teilen anfragen" in page and "nicht verbunden" in page      # user 2 is called Anna
    card = two.get(f"/contacts/{cid}").text                                                # nobody to share with yet:
    assert 'id="freigabe"' in card and 'href="/contacts/sharing"' in card and "data-share=" not in card   # where it starts (K8-05)
    r = two.post(f"/contacts/{cid}/share", headers=JSON, json={"peer": 2, "level": "read"})
    assert r.status_code == 400 and "frag zuerst an" in r.json()["error"]
    two.post("/contacts/sharing/link", headers=ORIGIN, data={"peer": "2", "action": "ask"})
    assert "Wartet auf Antwort." in two.get("/contacts/sharing").text
    sign_in(two, 2)
    page = two.get("/contacts").text
    assert "Jemand möchte Kontakte mit dir teilen." in page and "Anfragen: 1" in page
    assert "möchte Kontakte mit dir teilen. Nimmst du an" in two.get("/contacts/sharing").text
    two.post("/contacts/sharing/link", headers=ORIGIN, data={"peer": "1", "action": "accept"})
    assert "verbunden" in two.get("/contacts/sharing").text
    sign_in(two, 1)
    page = two.get(f"/contacts/{cid}").text
    assert 'id="freigabe"' in page and 'data-peer="2"' in page
    assert two.post(f"/contacts/{cid}/share", headers=JSON, json={"peer": 2, "level": "read", "with_expectation": True}).json() == {"ok": True}
    assert names(two, 2) == [("Anna Berg", "read")]
    # the receiver: marked in the list, the fields locked, the own notes free
    sign_in(two, 2)
    page = two.get("/contacts").text
    assert "nur lesen" in page and ">Anna Berg</a>" in page
    with tenancy.as_user(2), two.app.state.factory() as s:
        copy_id = s.scalar(select(Contact.id))
    page = two.get(f"/contacts/{copy_id}").text
    # … and it vouches for nothing until the receiver says so (SR8b H8-02)
    assert 'id="share-confirm"' in page and "Ich kenne diesen Kontakt" in page
    assert two.post(f"/contacts/{copy_id}/share-confirm", follow_redirects=False).status_code == 403    # no origin
    two.post(f"/contacts/{copy_id}/share-confirm", headers=ORIGIN)
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert s.get(Contact, copy_id).share_confirmed_at is not None
    page = two.get(f"/contacts/{copy_id}").text
    assert 'id="share-confirm"' not in page
    assert "teilt diesen Kontakt mit dir zum Lesen" in page and 'id="cf-name" disabled' in page
    assert '<fieldset class="cf-lock" disabled>' in page and "Kontakt ausblenden" in page and 'id="freigabe"' not in page
    r = two.post(f"/contacts/{copy_id}/edit", headers=JSON, json={"op": "name", "value": "Gekapert"})
    assert r.status_code == 400 and "nur zum Lesen" in r.json()["error"]
    assert two.post(f"/contacts/{copy_id}/edit", headers=JSON, json={"op": "notes", "value": "meins"}).json()["ok"]
    r = two.post("/contacts", headers=ORIGIN, follow_redirects=False,                     # the form without scripts
                 data={"id": str(copy_id), "name": "Gekapert", "addr_id": "1"})
    assert names(two, 1)[0] == ("Anna Berg", None) and names(two, 2) == [("Anna Berg", "read")]
    assert r.status_code in (303, 409)
    # passing it on is not the receiver's
    r = two.post(f"/contacts/{copy_id}/share", headers=JSON, json={"peer": 1, "level": "read"})
    assert r.status_code == 400
    # now the whole address book, for writing
    sign_in(two, 1)
    r = two.post("/contacts/sharing/book", headers=JSON, data={"peer": "2", "level": "write", "with_expectation": "on"})
    assert r.json() == {"ok": True}
    assert names(two, 2) == [("Anna Berg", "read"), ("Zweiter", "write")]                 # the single share stays what it is
    sign_in(two, 2)
    with tenancy.as_user(2), two.app.state.factory() as s:
        zid = s.scalar(select(Contact.id).where(Contact.name == "Zweiter"))
    page = two.get(f"/contacts/{zid}").text
    assert "zum Bearbeiten" in page and 'id="cf-name" disabled' not in page and "Kontakt für alle löschen" in page
    assert two.post(f"/contacts/{zid}/edit", headers=JSON, json={"op": "add_phone", "value": "030 1112223"}).json()["ok"]
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert [p.number for p in s.scalar(select(Contact).where(Contact.name == "Zweiter")).phones] == ["030 1112223"]
    two.post(f"/contacts/{zid}/delete", headers=ORIGIN)
    assert names(two, 1) == [("Anna Berg", None)]
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert [(t.name, t.source) for t in s.scalars(select(ContactTrash))] == [("Zweiter", "share")]
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert s.scalar(select(ContactTrash)) is None
    # hiding a contact shared for reading, and ending it all while keeping what is there
    two.post(f"/contacts/{copy_id}/delete", headers=ORIGIN)
    assert names(two, 2) == []
    two.post("/contacts/sharing/link", headers=ORIGIN, data={"peer": "1", "action": "unhide"})
    assert names(two, 2) == [("Anna Berg", "read")]
    two.post("/contacts/sharing/link", headers=ORIGIN, data={"peer": "1", "action": "end", "keep": "on"})
    assert names(two, 2) == [("Anna Berg", None)] and "von dir beendet" in two.get("/contacts/sharing").text
    sign_in(two, 1)
    page = two.get("/contacts/sharing").text
    assert "hat das Teilen beendet." in page and "Teilen anfragen" not in page
    r = two.post("/contacts/sharing/link", headers=ORIGIN, data={"peer": "2", "action": "ask"}, follow_redirects=False)
    assert "es=" in r.headers["location"]
    for bad in ({"peer": "1", "action": "ask"}, {"peer": "999", "action": "ask"}, {"peer": "x", "action": "ask"},
                {"peer": "2", "action": "nonsense"}):
        r = two.post("/contacts/sharing/link", headers=ORIGIN, data=bad, follow_redirects=False)
        assert "es=" in r.headers["location"], bad


def test_devices_get_what_is_shared_for_reading_in_a_book_they_cannot_change(two):  # noqa: F811
    from test_dav import provide_new
    provide_new(two)
    empty(two)
    switch(two)
    secret = device(two, 2)
    auth, home = basic(NAMES[2], secret), f"/dav/addressbooks/{NAMES[2]}/"
    own = add(two, 2, "Eigener", "eigen@example.org")
    books = multistatus(dav_request(two, "PROPFIND", home, auth, depth="1"))
    assert list(books) == [home, home + "kontakte/"]                         # no second book while nothing is shared
    assert dav_request(two, "PROPFIND", home + "nur-lesen/", auth).status_code == 404
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.ask(s, 2)
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        sharing.accept(s, 1)
        s.commit()
    rid, wid = add(two, 1, "Nur lesen", "lesen@example.org"), add(two, 1, "Zum Bearbeiten", "schreiben@example.org")
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, rid), "read")
        sharing.share(s, 2, s.get(Contact, wid), "write")
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        rname = s.scalar(select(Contact.dav_name).where(Contact.name == "Nur lesen"))
        wname = s.scalar(select(Contact.dav_name).where(Contact.name == "Zum Bearbeiten"))
        oname = s.get(Contact, own).dav_name
    books = multistatus(dav_request(two, "PROPFIND", home, auth, depth="1"))
    assert list(books) == [home, home + "kontakte/", home + "nur-lesen/"]
    ro = books[home + "nur-lesen/"].find("d:propstat/d:prop", NS)
    assert ro.find("d:current-user-privilege-set/d:privilege/d:write", NS) is None
    assert ro.find("d:current-user-privilege-set/d:privilege/d:read", NS) is not None
    assert ro.findtext("d:displayname", namespaces=NS) == "Kontakte (nur lesen)"
    main = multistatus(dav_request(two, "PROPFIND", home + "kontakte/", auth, depth="1"))
    assert set(main) == {home + "kontakte/", home + "kontakte/" + oname, home + "kontakte/" + wname}
    other = multistatus(dav_request(two, "PROPFIND", home + "nur-lesen/", auth, depth="1"))
    assert set(other) == {home + "nur-lesen/", home + "nur-lesen/" + rname}
    r = dav_request(two, "GET", home + "nur-lesen/" + rname, auth)
    (card,) = vcard.parse(r.text)
    assert card.shown == "Nur lesen" and card.notes.startswith("Nur lesen / read only ·")     # said where every device shows it
    assert dav_request(two, "GET", home + "kontakte/" + rname, auth).status_code == 404
    # a device cannot change or delete it – by either address
    for path in (home + "nur-lesen/" + rname, home + "kontakte/" + rname):
        assert dav_request(two, "PUT", path, auth, r.text.replace("Nur lesen", "Gekapert")).status_code == 403
        assert dav_request(two, "DELETE", path, auth).status_code in (403, 404)
    assert dav_request(two, "PUT", home + "nur-lesen/neu.vcf", auth, r.text).status_code == 403
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert s.get(Contact, rid).name == "Nur lesen" and s.get(Contact, rid).notes is None
    # with write access a device's change reaches the owner
    text = dav_request(two, "GET", home + "kontakte/" + wname, auth).text
    assert dav_request(two, "PUT", home + "kontakte/" + wname, auth, text.replace("END:VCARD", "TEL;TYPE=CELL:0171 5550123\r\nEND:VCARD")).status_code == 204
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert [p.number for p in s.get(Contact, wid).phones] == ["0171 5550123"]
        assert s.get(Contact, wid).addresses[0].expect_mode == "manual"


# ---------------------------------------------------------------- what the review of this feature found
def connect(c):
    with tenancy.as_user(1), c.app.state.factory() as s:
        sharing.ask(s, 2)
        s.commit()
    with tenancy.as_user(2), c.app.state.factory() as s:
        sharing.accept(s, 1)
        s.commit()


def addresses(c, uid, name):
    with tenancy.as_user(uid), c.app.state.factory() as s:
        row = s.scalar(select(Contact).where(Contact.name == name))
        return None if row is None else sorted((a.address, a.expect_mode) for a in row.addresses)


def test_sharing_an_address_the_receiver_has_mail_from(two):  # noqa: F811
    """Every row is written as its owner (with row-level security the database refuses anything
    else): the receiver's mail from a shared address is judged anew while the owner shares."""
    from mailanalyzer.models import Message
    empty(two)
    connect(two)
    with tenancy.system(), two.app.state.factory() as s:
        m = s.get(Message, two.ids[2]["message"])
        m.auth_dmarc, m.delivered_at = "pass", m.first_seen_at
        s.commit()
    cid = add(two, 1, "Absender von Anna", "s2@example.org")
    other = add(two, 1, "Noch einer", "s1@example.org")
    sign_in(two, 1)
    assert two.post(f"/contacts/{cid}/share", headers=JSON, json={"peer": 2, "level": "read", "with_expectation": True, "with_tags": True}).json() == {"ok": True}
    assert two.post("/contacts/sharing/book", headers=JSON, data={"peer": "2", "level": "write", "with_expectation": "on"}).json() == {"ok": True}
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert s.get(Message, two.ids[2]["message"]).contact_check == "ok"
    assert names(two, 2) == [("Absender von Anna", "read"), ("Noch einer", "write")]
    # hidden, shown again, the share taken back, the whole thing ended: the same care
    sign_in(two, 2)
    with tenancy.as_user(2), two.app.state.factory() as s:
        copy_id = s.scalar(select(Contact.id).where(Contact.name == "Absender von Anna"))
    two.post(f"/contacts/{copy_id}/delete", headers=ORIGIN)
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert s.get(Message, two.ids[2]["message"]).contact_check is None
    assert two.post("/contacts/sharing/link", headers=ORIGIN, data={"peer": "1", "action": "unhide"}, follow_redirects=False).headers["location"].endswith("saved=1")
    assert names(two, 2) == [("Absender von Anna", "read"), ("Noch einer", "write")]
    sign_in(two, 1)
    assert two.post(f"/contacts/{cid}/share", headers=JSON, json={"peer": 2, "level": ""}).json() == {"ok": True}
    assert names(two, 2) == [("Absender von Anna", "write"), ("Noch einer", "write")]       # now through the whole book
    assert two.post(f"/contacts/{other}/share", headers=JSON, json={"peer": 2, "level": "nonsense"}).status_code == 400
    two.post("/contacts/sharing/link", headers=ORIGIN, data={"peer": "2", "action": "end"})
    assert names(two, 2) == []
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert s.get(Message, two.ids[2]["message"]).contact_check is None


def test_what_is_saved_without_a_flush_reaches_the_copy_and_nothing_is_written_back_by_a_note(two):  # noqa: F811
    empty(two)
    connect(two)
    cid = add(two, 1, "Anna Berg", "anna@example.org")
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, cid), "write")
        s.commit()
    with tenancy.as_user(1), two.app.state.factory() as s:
        s.get(Contact, cid).name = "Anna Tal"
        s.commit()                                          # nobody flushed before
    assert names(two, 2) == [("Anna Tal", "write")]
    with tenancy.as_user(2), two.app.state.factory() as s:
        copy = s.scalar(select(Contact))
        copy.notes = "nur für mich"
        s.commit()
    with tenancy.as_user(1), two.app.state.factory() as s:
        c = s.get(Contact, cid)
        assert (c.name, c.notes) == ("Anna Tal", None)


def test_an_address_the_receiver_never_had_stays_with_the_owner(two):  # noqa: F811
    empty(two)
    connect(two)
    own = add(two, 2, "Meine Anna", "anna@example.org")
    cid = add(two, 1, "Anna", "anna@example.org")
    with tenancy.as_user(1), two.app.state.factory() as s:
        c = s.get(Contact, cid)
        c.addresses.append(ContactAddress(address="zweite@example.org", expect_mode="manual", expect_dmarc="pass", deviation_count=0))
        s.flush()
        sharing.share(s, 2, c, "write", with_expectation=False)
        s.commit()
    assert addresses(two, 2, "Anna") == [("zweite@example.org", "off")] or addresses(two, 2, "Anna")[0][0] == "zweite@example.org"
    with tenancy.as_user(2), two.app.state.factory() as s:
        s.delete(s.get(Contact, own))
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        copy = s.scalar(select(Contact).where(Contact.name == "Anna"))
        copy.notes = "eine Notiz"
        copy.phones.append(ContactPhone(number="030 123", number_norm="030123", position=0))
        s.commit()
    assert addresses(two, 1, "Anna") == [("anna@example.org", "manual"), ("zweite@example.org", "manual")]
    # taken away by the receiver, it goes at the owner – and comes back as it was, not as a new address
    with tenancy.as_user(2), two.app.state.factory() as s:
        copy = s.scalar(select(Contact).where(Contact.name == "Anna"))
        copy.addresses.remove(next(a for a in copy.addresses if a.address == "zweite@example.org"))
        s.commit()
    assert addresses(two, 1, "Anna") == [("anna@example.org", "manual")]
    with tenancy.as_user(2), two.app.state.factory() as s:
        copy = s.scalar(select(Contact).where(Contact.name == "Anna"))
        copy.addresses.append(ContactAddress(address="zweite@example.org", expect_mode="learn", deviation_count=0))
        s.commit()
    assert addresses(two, 1, "Anna") == [("anna@example.org", "manual"), ("zweite@example.org", "manual")]
    # the same with the expectation passed along: what the owner had stands
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, cid), "write", with_expectation=True)
        s.commit()
    for step in ("remove", "add"):
        with tenancy.as_user(2), two.app.state.factory() as s:
            copy = s.scalar(select(Contact).where(Contact.name == "Anna"))
            if step == "remove":
                copy.addresses.remove(next(a for a in copy.addresses if a.address == "zweite@example.org"))
            else:
                copy.addresses.append(ContactAddress(address="zweite@example.org", expect_mode="learn", deviation_count=0))
            s.commit()
    assert addresses(two, 1, "Anna") == [("anna@example.org", "manual"), ("zweite@example.org", "manual")]
    assert ("zweite@example.org", "manual") in addresses(two, 2, "Anna")


def test_tags_reach_the_copy_at_once_and_a_stale_copy_never_undoes_the_owner(two):  # noqa: F811
    from sqlalchemy import update
    from mailanalyzer import contacts as cs
    empty(two)
    connect(two)
    cid = add(two, 1, "Anna", "anna@example.org")
    with tenancy.as_user(1), two.app.state.factory() as s:
        c = s.get(Contact, cid)
        c.phones.append(ContactPhone(number="111", number_norm="111", position=0))
        s.flush()
        sharing.share(s, 2, c, "write", with_tags=True)
        s.commit()
    with tenancy.as_user(1), two.app.state.factory() as s:
        cs.set_tags(s, s.get(Contact, cid), ["Familie"])
        s.commit()                                              # nothing else changed
    with tenancy.as_user(2), two.app.state.factory() as s:
        copy = s.scalar(select(Contact).where(Contact.name == "Anna"))
        assert [t.tag.name for t in copy.tags] == ["Familie"]
        cs.set_tags(s, copy, ["Familie", "Meins"])              # the receiver's own tag stays theirs
        s.commit()
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert [t.tag.name for t in s.get(Contact, cid).tags] == ["Familie"]
    # The owner's contact moved on without this copy (as when two people save at the same moment):
    # what the receiver then saves does not undo it – the owner's state stands and the copy follows.
    with tenancy.system(), two.app.state.factory() as s:
        s.execute(update(ContactPhone).where(ContactPhone.contact_id == cid).values(number="222", number_norm="222"))
        s.execute(update(Contact).where(Contact.id == cid).values(rev=Contact.rev + 1))
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        copy = s.scalar(select(Contact).where(Contact.name == "Anna"))
        copy.nickname = "Anni"
        s.commit()
    with tenancy.as_user(1), two.app.state.factory() as s:
        c = s.get(Contact, cid)
        assert [p.number for p in c.phones] == ["222"] and c.nickname is None
    with tenancy.as_user(2), two.app.state.factory() as s:
        copy = s.scalar(select(Contact).where(Contact.name == "Anna"))
        assert [p.number for p in copy.phones] == ["222"] and copy.nickname is None
        copy.nickname = "Anni"                                  # now from the current state: it goes through
        s.commit()
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert s.get(Contact, cid).nickname == "Anni"


def test_the_whole_address_book_is_shared_once_per_pair(two):  # noqa: F811
    import pytest
    from sqlalchemy.exc import IntegrityError
    from mailanalyzer.models import ContactShare
    empty(two)
    connect(two)
    with tenancy.as_user(1), two.app.state.factory() as s:
        s.add(ContactShare(grantee_id=2, contact_id=None, level="read"))
        s.flush()
        s.add(ContactShare(grantee_id=2, contact_id=None, level="write"))
        with pytest.raises(IntegrityError):
            s.flush()
        s.rollback()


def test_devices_learn_that_a_card_changed_its_address_book(two):  # noqa: F811
    from test_dav import provide_new
    provide_new(two)
    from mailanalyzer import dav
    empty(two)
    connect(two)
    cid = add(two, 1, "Wandert", "wandert@example.org")
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, cid), "read")
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        token = dav.sync_token(s)
        name = s.scalar(select(Contact.dav_name))
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, cid), "write")
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert dav.changes_since(s, token, dav.BOOK) == ([name], [])
        token = dav.sync_token(s)
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, cid), "read")
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert dav.changes_since(s, token, dav.BOOK) == ([], [name])
        assert dav.changes_since(s, token, dav.READ_BOOK) == ([name], [])
        token = dav.sync_token(s)
        sharing.end(s, 1, keep=True)
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert dav.changes_since(s, token, dav.BOOK) == ([name], [])


def test_a_label_and_the_expectation_in_one_go_are_both_noticed(two):  # noqa: F811
    empty(two)
    cid = add(two, 1, "Beides", "beides@example.org")
    with tenancy.as_user(1), two.app.state.factory() as s:
        c = s.get(Contact, cid)
        rev = c.rev
        c.addresses[0].label, c.addresses[0].expect_mode = "Büro", "off"
        s.commit()
        assert s.get(Contact, cid).rev == rev + 1


def test_no_address_joins_a_shared_contact_by_itself(two):  # noqa: F811
    from mailanalyzer import contacts as cs
    from mailanalyzer.models import ContactDomain, Message
    empty(two)
    connect(two)
    cid = add(two, 1, "Firma", "info@firma.example")
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, cid), "write")
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        copy = s.scalar(select(Contact).where(Contact.name == "Firma"))
        copy.domains.append(ContactDomain(domain="example.org", include_sub=True, auto_add=True))
        s.commit()
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, cid), "read")
        s.commit()
    with tenancy.system(), two.app.state.factory() as s:     # the mail itself is the system's to change
        s.get(Message, two.ids[2]["message"]).auth_dmarc = "pass"
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert cs.check_message(s, s.get(Message, two.ids[2]["message"])) is None     # no error, and nothing joined
        s.commit()
    assert addresses(two, 2, "Firma") == [("info@firma.example", "manual")]


def test_a_selection_never_deletes_for_everybody(two):  # noqa: F811
    empty(two)
    connect(two)
    rid, wid = add(two, 1, "Lesen", "lesen@example.org"), add(two, 1, "Schreiben", "schreiben@example.org")
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, rid), "read")
        sharing.share(s, 2, s.get(Contact, wid), "write")
        s.commit()
    own = add(two, 2, "Eigener", "eigen@example.org")
    with tenancy.as_user(2), two.app.state.factory() as s:
        ids = list(s.scalars(select(Contact.id)))
    sign_in(two, 2)
    r = two.post("/contacts/bulk", headers=ORIGIN, data={"action": "delete", "id": [str(i) for i in ids]}, follow_redirects=False)
    assert "es=" in r.headers["location"] and "deleted=2" in r.headers["location"]
    assert names(two, 2) == [("Schreiben", "write")] and len(names(two, 1)) == 2
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert [t.name for t in s.scalars(select(ContactTrash))] == ["Eigener"]
    assert own


def test_a_selection_is_shared_in_one_go_and_requests_are_announced(two):  # noqa: F811
    from mailanalyzer import notify
    from mailanalyzer.models import Notification
    empty(two)
    sign_in(two, 1)
    a, b = add(two, 1, "Eins", "eins@example.org"), add(two, 1, "Zwei", "zwei@example.org")
    assert 'name="peer"' not in two.get("/contacts").text                   # nobody to share with yet
    two.post("/contacts/sharing/link", headers=ORIGIN, data={"peer": "2", "action": "ask"})
    two.post("/contacts/sharing/link", headers=ORIGIN, data={"peer": "2", "action": "withdraw"})
    two.post("/contacts/sharing/link", headers=ORIGIN, data={"peer": "2", "action": "ask"})
    with tenancy.system(), two.app.state.factory() as s:
        (row,) = s.scalars(select(Notification).where(Notification.kind == "share")).all()   # asked twice, told once
        assert row.owner_id == 2 and row.data["what"] == "asked"
        text = notify._text([row], "full", "de")
        assert text["url"] == "/contacts/sharing" and "möchte Kontakte mit dir teilen" in text["body"]
        assert notify._text([row], "none", "de")["body"] == "Jemand möchte Kontakte mit dir teilen."
    r = two.post("/contacts/bulk", headers=ORIGIN, data={"action": "share", "peer": "2", "level": "read", "id": [str(a), str(b)]}, follow_redirects=False)
    assert "es=" in r.headers["location"] and names(two, 2) == []           # not before the other one agreed
    sign_in(two, 2)
    two.post("/contacts/sharing/link", headers=ORIGIN, data={"peer": "1", "action": "accept"})
    with tenancy.system(), two.app.state.factory() as s:
        told = [(r.owner_id, r.data["what"]) for r in s.scalars(select(Notification).where(Notification.kind == "share").order_by(Notification.id))]
        assert told == [(2, "asked"), (1, "accepted")]
    sign_in(two, 1)
    assert 'name="peer"' in two.get("/contacts").text
    r = two.post("/contacts/bulk", headers=ORIGIN, data={"action": "share", "peer": "2", "level": "write", "id": [str(a), str(b)]}, follow_redirects=False)
    assert r.headers["location"] == "/contacts?shared=2"
    assert names(two, 2) == [("Eins", "write"), ("Zwei", "write")]
    assert "Freigabe geändert für 2 Kontakte." in two.get("/contacts?shared=2").text
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, a), "write", with_tags=True, with_expectation=False)
        s.commit()
    two.post("/contacts/bulk", headers=ORIGIN, data={"action": "share", "peer": "2", "level": "read", "id": [str(a)]})
    with tenancy.as_user(1), two.app.state.factory() as s:
        rule = sharing.shares_of(s, s.get(Contact, a))[2]
        assert (rule.level, rule.with_tags, rule.with_expectation) == ("read", True, False)   # what is passed along stays
    two.post("/contacts/bulk", headers=ORIGIN, data={"action": "share", "peer": "2", "level": "", "id": [str(a), str(b)]})
    assert names(two, 2) == []
    for bad in ({"peer": "x", "level": "read"}, {"peer": "2", "level": "nonsense"}, {"peer": "1", "level": "read"}):
        r = two.post("/contacts/bulk", headers=ORIGIN, data={"action": "share", "id": [str(a)], **bad}, follow_redirects=False)
        assert "es=" in r.headers["location"], bad
    # what somebody shares with me is not mine to pass on: left out, and said so
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, a), "write")
        s.commit()
    own = add(two, 2, "Meiner", "meiner@example.org")
    with tenancy.as_user(2), two.app.state.factory() as s:
        copy_id = s.scalar(select(Contact.id).where(Contact.name == "Eins"))
    sign_in(two, 2)
    r = two.post("/contacts/bulk", headers=ORIGIN, data={"action": "share", "peer": "1", "level": "read", "id": [str(own), str(copy_id)]}, follow_redirects=False)
    assert r.headers["location"] == "/contacts?shared=1&skipped=1"
    assert sorted(names(two, 1)) == [("Eins", None), ("Meiner", "read"), ("Zwei", None)]


def test_style_names_of_sharing_and_of_shuttle_stay_apart():
    """Both once began with "sh-": Shuttle's rules for a recipient chip then drew the card of a
    connected user as a chip. Sharing contacts uses "ct-", and neither side uses the other's."""
    import re
    from pathlib import Path
    web = Path(__file__).parent.parent / "src" / "mailanalyzer" / "web"
    used = {f.name: set(re.findall(r'class="([^"]*)"', f.read_text(encoding="utf-8")))
            for f in (web / "templates").glob("*.html")}

    def classes(name: str) -> set[str]:
        return {c for attr in used[name] for c in re.findall(r"[\w-]+", attr)}
    for name in ("contact.html", "contacts.html", "contacts_sharing.html"):
        assert not {c for c in classes(name) if c.startswith("sh-")}, name
    for name in ("shuttle.html", "_drop_files.html", "_shuttle_stage.html", "settings_shuttle.html"):
        assert not {c for c in classes(name) if c.startswith("ct-")}, name
    css = (web / "static" / "app.css").read_text(encoding="utf-8")
    for c in sorted(classes("contacts_sharing.html") | classes("contact.html")):
        if c.startswith("ct-") and c != "ct-row":       # (a row of the share card: named, not styled)
            assert re.search(r"\." + re.escape(c) + r"(?![\w-])", css), c      # every name has its rule
