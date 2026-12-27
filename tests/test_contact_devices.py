"""Which contacts phones and tablets are given: a switch per contact, what the user chose
for new ones, and what devices learn when a contact is taken off them or put back."""

from __future__ import annotations

from sqlalchemy import select

from mailanalyzer import contactedit as ce
from mailanalyzer import contacttrash as trash
from mailanalyzer import dav, devices, sharing, tenancy, transfer
from mailanalyzer.models import Contact, ContactAddress
from test_dav import (CARD, NAMES, NS, ORIGIN, PROPFIND_ETAGS, SYNC, contact, dav_request, empty_book,  # noqa: F401
                      multistatus, provide_new, setup_book, sign_in, two)


def on_devices(c, uid: int, cid: int) -> bool:
    with tenancy.as_user(uid), c.app.state.factory() as s:
        return s.get(Contact, cid).on_devices


def set_on(c, uid: int, cid: int, on: bool) -> None:
    with tenancy.as_user(uid), c.app.state.factory() as s:
        ce.apply(s, s.get(Contact, cid), {"op": "on_devices", "value": on})
        s.commit()


def cards(c, auth, book) -> list[str]:
    found = multistatus(dav_request(c, "PROPFIND", book, auth, PROPFIND_ETAGS, depth="1"))
    return sorted(k[len(book):] for k in found if k != book)


def token_of(c, uid: int) -> str:
    with tenancy.as_user(uid), c.app.state.factory() as s:
        return dav.sync_token(s)


def changes(c, uid: int, token: str, book: str = dav.BOOK):
    with tenancy.as_user(uid), c.app.state.factory() as s:
        return dav.changes_since(s, token, book)


def test_new_contacts_stay_in_the_app_until_the_user_says_otherwise(two):  # noqa: F811
    auth, book = setup_book(two)
    cid = contact(two, 2, "Nur in der App", "app@example.org")
    assert on_devices(two, 2, cid) is False and cards(two, auth, book) == []
    provide_new(two, uids=(2,))
    yes = contact(two, 2, "Gleich dabei", "dabei@example.org")
    other = contact(two, 1, "Beim Admin", "admin@example.org")       # the choice is each user's own
    assert on_devices(two, 2, yes) is True and on_devices(two, 1, other) is False
    assert on_devices(two, 2, cid) is False                          # only new ones follow the choice
    assert len(cards(two, auth, book)) == 1
    provide_new(two, on=False, uids=(2,))
    assert on_devices(two, 2, contact(two, 2, "Wieder nicht", "nicht@example.org")) is False


def test_every_way_a_contact_is_made_in_the_app_follows_the_choice(two):  # noqa: F811
    empty_book(two, 2)
    sign_in(two, 2)
    for wanted in (False, True):
        provide_new(two, on=wanted, uids=(2,))
        tail = "an" if wanted else "aus"
        r = two.post("/contacts", headers=ORIGIN, follow_redirects=False,
                     data={"name": f"Seite {tail}", "new_address": f"seite-{tail}@example.org"})
        assert r.status_code == 303
        with tenancy.as_user(2), two.app.state.factory() as s:
            transfer.import_data(s, {"format": transfer.FORMAT, "version": transfer.VERSION, "contacts": [{"name": f"Datei {tail}", "addresses": [{"address": f"datei-{tail}@example.org"}]},
                                                  {"name": f"Wie es war {tail}", "on_devices": not wanted,
                                                   "addresses": [{"address": f"war-{tail}@example.org"}]}]})
            s.commit()
            got = dict(s.execute(select(Contact.name, Contact.on_devices)).all())
        assert got[f"Seite {tail}"] is wanted and got[f"Datei {tail}"] is wanted
        assert got[f"Wie es war {tail}"] is (not wanted)             # a backup brings back what it says


def test_a_contact_made_on_a_device_is_on_the_devices(two):  # noqa: F811
    auth, book = setup_book(two)
    assert dav_request(two, "PUT", book + "A1B2-C3.vcf", auth, CARD, **{"if-none-match": "*"}).status_code == 201
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert s.scalar(select(Contact.on_devices).where(Contact.dav_name == "A1B2-C3.vcf")) is True
    assert cards(two, auth, book) == ["A1B2-C3.vcf"]


def test_taken_off_the_devices_it_is_gone_there_and_untouched_in_the_app(two):  # noqa: F811
    provide_new(two)
    auth, book = setup_book(two)
    cid = contact(two, 2, "Anna Berg", "anna@example.org")
    with tenancy.as_user(2), two.app.state.factory() as s:
        name = s.get(Contact, cid).dav_name
    tag = dav_request(two, "GET", book + name, auth).headers["etag"]
    token = token_of(two, 2)
    set_on(two, 2, cid, False)
    assert changes(two, 2, token) == ([], [name])                    # the device learns: gone
    assert cards(two, auth, book) == []
    assert dav_request(two, "GET", book + name, auth).status_code == 404
    assert dav_request(two, "DELETE", book + name, auth).status_code == 404
    assert "404" in dav_request(two, "REPORT", book, auth, SYNC.format(token=token)).text
    with tenancy.as_user(2), two.app.state.factory() as s:
        c = s.get(Contact, cid)                                      # still there, as it was, and not in the trash
        assert c.name == "Anna Berg" and [a.address for a in c.addresses] == ["anna@example.org"]
        assert trash.count(s) == 0
    # a device that has not heard of it yet and stores its old state: the app's state stands
    assert dav_request(two, "PUT", book + name, auth, CARD, **{"if-match": tag}).status_code == 412
    assert on_devices(two, 2, cid) is False
    token = token_of(two, 2)
    set_on(two, 2, cid, True)
    assert changes(two, 2, token) == ([name], [])                    # and: there again
    assert cards(two, auth, book) == [name]


def test_a_device_cannot_write_to_a_contact_taken_off_the_devices(two):  # noqa: F811
    """Its card is older than the user's choice – and a device password reaches only what the
    address book holds. Nothing is overwritten, nothing is made twice."""
    provide_new(two)
    auth, book = setup_book(two)
    cid = contact(two, 2, "Bernd", "bernd@tal.example")
    with tenancy.as_user(2), two.app.state.factory() as s:
        name = s.get(Contact, cid).dav_name
    set_on(two, 2, cid, False)
    with tenancy.as_user(2), two.app.state.factory() as s:
        ce.apply(s, s.get(Contact, cid), {"op": "add_phone", "value": {"number": "+49 89 1234567"}})   # newer, in the app
        s.commit()
    assert dav_request(two, "PUT", book + name, auth, CARD, **{"if-none-match": "*"}).status_code == 412
    assert dav_request(two, "PUT", book + name, auth, CARD, **{"if-match": "*"}).status_code == 412
    assert dav_request(two, "PUT", book + name, auth, CARD).status_code == 403
    with tenancy.as_user(2), two.app.state.factory() as s:
        rows = list(s.scalars(select(Contact)))
        assert [(c.id, c.name, c.on_devices, len(c.phones)) for c in rows] == [(cid, "Bernd", False, 1)]
    assert cards(two, auth, book) == []


def test_merged_contacts_stay_on_the_devices_if_one_of_them_was(two):  # noqa: F811
    empty_book(two, 2)
    a, b = contact(two, 2, "Anna", "anna@example.org"), contact(two, 2, "Anna B.", "anna@example.net")
    set_on(two, 2, b, True)
    with tenancy.as_user(2), two.app.state.factory() as s:
        target, mark = ce.merge(s, [a, b])
        s.commit()
        assert s.get(Contact, target).on_devices is True
        ce.undo(s, mark)
        s.commit()
        assert {c.name: c.on_devices for c in s.scalars(select(Contact))} == {"Anna": False, "Anna B.": True}


def test_import_and_adding_from_a_file_follow_the_choice_and_the_export_keeps_it(two):  # noqa: F811
    from mailanalyzer import contactimport as ci
    from mailanalyzer import vcard
    empty_book(two, 2)
    for wanted in (False, True):
        provide_new(two, on=wanted, uids=(2,))
        tail = "an" if wanted else "aus"
        with tenancy.as_user(2), two.app.state.factory() as s:
            text = f"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Karte {tail}\r\nEMAIL:karte-{tail}@example.org\r\nEND:VCARD\r\n"
            ci.apply(s, vcard.parse(text))
            s.commit()
            assert s.scalar(select(Contact.on_devices).where(Contact.name == f"Karte {tail}")) is wanted
    with tenancy.as_user(2), two.app.state.factory() as s:
        out = {c["name"]: c["on_devices"] for c in transfer.export_data(s)["contacts"]}
    assert out == {"Karte aus": False, "Karte an": True}


def test_the_switch_on_the_pages(two):  # noqa: F811
    auth, book = setup_book(two)
    a, b = contact(two, 2, "Anna", "anna@example.org"), contact(two, 2, "Bernd", "bernd@example.org")
    sign_in(two, 2)
    page = two.get(f"/contacts/{a}").text
    assert 'data-op="on_devices"' in page and 'name="on_devices" data-op' in page       # shown, and off
    assert two.post(f"/contacts/{a}/edit", headers=ORIGIN, json={"op": "on_devices", "value": True}).status_code == 200
    assert on_devices(two, 2, a) is True and 'name="on_devices" checked' in two.get(f"/contacts/{a}").text
    # the page without scripts sends the whole form
    with tenancy.as_user(2), two.app.state.factory() as s:
        kept = [x.id for x in s.get(Contact, a).addresses]
    r = two.post("/contacts", headers=ORIGIN, follow_redirects=False,
                 data={"id": a, "name": "Anna", "devices_field": "1", "addr_id": kept})
    assert r.status_code == 303 and "error" not in r.headers["location"] and on_devices(two, 2, a) is False
    r = two.post("/contacts/bulk", headers=ORIGIN, follow_redirects=False, data={"action": "devices_on", "id": [a, b]})
    assert r.status_code == 303 and "saved=1" in r.headers["location"]
    assert on_devices(two, 2, a) and on_devices(two, 2, b) and len(cards(two, auth, book)) == 2
    two.post("/contacts/bulk", headers=ORIGIN, follow_redirects=False, data={"action": "devices_off", "id": [b]})
    assert on_devices(two, 2, b) is False
    sign_in(two, 2)
    page = two.get("/contacts").text
    assert 'value="devices_on"' in page and 'href="/contacts?f=dev"' in page and page.count('class="ab-ondev"') == 1
    only = two.get("/contacts?dev=off").text
    assert f'href="/contacts/{b}"' in only and f'href="/contacts/{a}"' not in only
    # the user's choice for new contacts, saved at once
    assert 'name="new_contacts">' in two.get("/settings/devices").text.replace(" >", ">")
    r = two.post("/settings/devices/new-contacts", headers={**ORIGIN, "accept": "application/json"}, data={"new_contacts": "on"})
    assert r.json() == {"ok": True, "new_contacts": True}
    assert 'name="new_contacts" checked' in two.get("/settings/devices").text
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert devices.new_contacts_on(s) is True
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert devices.new_contacts_on(s) is False


def test_the_pages_say_nothing_of_devices_while_those_are_off(two):  # noqa: F811
    cid = contact(two, 2, "Anna", "anna@example.org")
    sign_in(two, 2)
    assert "on_devices" not in two.get(f"/contacts/{cid}").text
    page = two.get("/contacts?dev=off").text
    assert "devices_on" not in page and "ab-ondev" not in page and f'href="/contacts/{cid}"' in page
    r = two.post("/settings/devices/new-contacts", headers={**ORIGIN, "accept": "application/json"}, data={"new_contacts": "on"})
    assert r.status_code == 404


def test_what_somebody_shares_follows_the_receivers_choice_and_stays_theirs(two):  # noqa: F811
    for uid in (1, 2):
        empty_book(two, uid)
    auth, book = setup_book(two)
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.ask(s, 2)
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        sharing.accept(s, 1)
        s.commit()
    provide_new(two, uids=(1,))                                      # the owner has it on the devices, the receiver decides anew
    read, write = contact(two, 1, "Zum Lesen", "lesen@example.org"), contact(two, 1, "Zum Bearbeiten", "schreiben@example.org")
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, read), "read")
        sharing.share(s, 2, s.get(Contact, write), "write")
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        copies = {c.shared_level: c.id for c in s.scalars(select(Contact))}
        assert [c.on_devices for c in s.scalars(select(Contact))] == [False, False]
        assert not dav.has_read_book(s)
    home = f"/dav/addressbooks/{NAMES[2]}/"
    assert dav_request(two, "PROPFIND", home + "nur-lesen/", auth).status_code == 404   # no second book for nothing
    for cid in copies.values():
        set_on(two, 2, cid, True)                                    # allowed on a copy for reading, too
    assert len(cards(two, auth, book)) == 1 and len(cards(two, auth, home + "nur-lesen/")) == 1
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert s.get(Contact, read).on_devices and s.get(Contact, write).on_devices
        revs = (s.get(Contact, read).rev, s.get(Contact, write).rev)
    set_on(two, 2, copies["write"], False)                           # nothing of it is written back
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert s.get(Contact, write).on_devices is True and (s.get(Contact, read).rev, s.get(Contact, write).rev) == revs
    # and the owner's switch is not the receiver's: a change over there leaves the copy as it is
    set_on(two, 1, write, False)
    with tenancy.as_user(1), two.app.state.factory() as s:
        s.get(Contact, write).name = "Zum Bearbeiten 2"
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        c = s.get(Contact, copies["write"])
        assert c.name == "Zum Bearbeiten 2" and c.on_devices is False
        assert s.get(Contact, copies["read"]).on_devices is True


def test_back_from_the_trash_as_it_was(two):  # noqa: F811
    provide_new(two, uids=(2,))
    empty_book(two, 2)
    on, off = contact(two, 2, "War dabei", "dabei@example.org"), contact(two, 2, "War nicht dabei", "nicht@example.org")
    set_on(two, 2, off, False)
    provide_new(two, on=False, uids=(2,))
    with tenancy.as_user(2), two.app.state.factory() as s:
        rows = [trash.put(s, s.get(Contact, cid)) for cid in (on, off)]
        s.flush()
        old = dict(rows[0].data)                                     # one deleted before the switch existed
        old["contact"] = {k: v for k, v in old["contact"].items() if k != "on_devices"}
        rows[0].data = old
        back = [trash.restore(s, row)[0] for row in rows]
        s.commit()
        assert [(c.name, c.on_devices) for c in back] == [("War dabei", True), ("War nicht dabei", False)]


def test_a_receiver_who_wants_new_contacts_on_the_devices_gets_shared_ones_there(two):  # noqa: F811
    for uid in (1, 2):
        empty_book(two, uid)
    auth, book = setup_book(two)
    home = f"/dav/addressbooks/{NAMES[2]}/"
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.ask(s, 2)
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        sharing.accept(s, 1)
        s.commit()
    provide_new(two, uids=(2,))
    read = contact(two, 1, "Zum Lesen", "lesen@example.org")         # not on the owner's devices: that is theirs
    with tenancy.as_user(1), two.app.state.factory() as s:
        sharing.share(s, 2, s.get(Contact, read), "read")
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        copy = s.scalar(select(Contact))
        cid, name = copy.id, copy.dav_name
        assert copy.on_devices is True
    assert cards(two, auth, home + "nur-lesen/") == [name]
    assert dav_request(two, "PUT", book + name, auth, CARD).status_code == 403
    # taken off through the selection, as for any contact: nothing of it reaches the owner
    sign_in(two, 2)
    token = token_of(two, 2)
    r = two.post("/contacts/bulk", headers=ORIGIN, follow_redirects=False, data={"action": "devices_off", "id": [cid]})
    assert r.status_code == 303 and "saved=1" in r.headers["location"]
    assert changes(two, 2, token, dav.READ_BOOK) == ([], [name])
    assert dav_request(two, "PROPFIND", home + "nur-lesen/", auth).status_code == 404   # the book goes with its last card
    assert dav_request(two, "PUT", book + name, auth, CARD).status_code == 403
    assert on_devices(two, 2, cid) is False
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert s.get(Contact, read).name == "Zum Lesen" and s.get(Contact, read).on_devices is False
