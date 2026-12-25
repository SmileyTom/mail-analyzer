"""Address book: sharing contacts between users – the pages and what devices get."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from mailanalyzer import sharing, tenancy, vcard
from mailanalyzer.models import Contact, ContactAddress, ContactTrash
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
    assert 'id="freigabe"' not in two.get(f"/contacts/{cid}").text                         # nobody to share with yet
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
