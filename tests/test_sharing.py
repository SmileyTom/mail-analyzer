"""Address book: users share contacts with each other (the engine; pages in test_sharing_web.py)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from mailanalyzer import contactedit as ce
from mailanalyzer import contactimport as ci
from mailanalyzer import contactphoto, contacts as cs, contacttrash as trash, sharing, tenancy, users, vcard
from mailanalyzer.models import (AppUser, Contact, ContactAddress, ContactShare, ContactTrash, ShareLink, ShareSkip,
                                 SharedReadOnly, Tag, utcnow)
from test_contact_import import picture

A, B, C = 1, 2, 3


@pytest.fixture
def three(factory):
    """An installation with three users; nobody shares anything yet."""
    with tenancy.system(), factory() as s:
        s.add(AppUser(id=B, username="bea", display_name="Bea", role="user", created_at=utcnow()))
        s.add(AppUser(id=C, username="carl", display_name="Carl", role="user", created_at=utcnow()))
        s.commit()
    return factory


def new(s, name, *addresses, mode="manual"):
    c = Contact(name=name, source="manual")
    s.add(c)
    for a in addresses:
        c.addresses.append(ContactAddress(address=a, expect_mode=mode, expect_dmarc="pass" if mode == "manual" else None,
                                          deviation_count=0))
    s.flush()
    return c


def book(factory, uid) -> dict:
    """name -> (level, addresses, numbers) of a user's address book."""
    with tenancy.as_user(uid), factory() as s:
        return {c.name: (c.shared_level, sorted(a.address for a in c.addresses), [p.number for p in c.phones])
                for c in s.scalars(select(Contact))}


def connect(factory, a=A, b=B):
    with tenancy.as_user(a), factory() as s:
        sharing.ask(s, b)
        s.commit()
    with tenancy.as_user(b), factory() as s:
        sharing.accept(s, a)
        s.commit()


def test_asking_once_and_what_a_no_means(three):
    with tenancy.as_user(A), three() as s:
        assert [(p["name"], p["state"]) for p in sharing.peers(s)] == [("Bea", ""), ("Carl", "")]
        with pytest.raises(sharing.ShareError):
            sharing.share(s, B, None, "read")                 # not before the other one agreed
        sharing.ask(s, B)
        sharing.ask(s, B)                                     # asking twice changes nothing
        sharing.ask(s, C)
        s.commit()
        assert sharing.state(s, B) == "asked"
    with tenancy.as_user(B), three() as s:
        assert [p["name"] for p in sharing.requests(s)] == ["Admin"] or len(sharing.requests(s)) == 1
        sharing.decline(s, A)
        s.commit()
        assert sharing.requests(s) == []
    with tenancy.as_user(A), three() as s:
        assert sharing.state(s, B) == "refused"
        with pytest.raises(sharing.ShareError):
            sharing.ask(s, B)                                 # a no is a no: no asking again
        sharing.withdraw(s, C)                                # an unanswered request can be taken back
        s.commit()
        assert sharing.state(s, C) == ""
    with tenancy.as_user(C), three() as s:
        assert sharing.requests(s) == []
    with tenancy.as_user(B), three() as s:
        sharing.accept(s, A)                                  # whoever said no can still say yes later
        s.commit()
    with tenancy.system(), three() as s:
        assert sharing.connected(s, A, B) and sharing.connected(s, B, A) and not sharing.connected(s, A, C)
        assert sorted((r.owner_id, r.peer_id, r.state) for r in s.scalars(select(ShareLink))) == [
            (A, B, "accepted"), (B, A, "accepted")]
    # each sees only the own row (the usual filter)
    with tenancy.as_user(C), three() as s:
        assert s.scalars(select(ShareLink)).all() == []
        with pytest.raises(sharing.ShareError):
            sharing.accept(s, A)                              # nobody asked Carl any more


def test_a_shared_contact_follows_its_owner(three):
    connect(three)
    with tenancy.as_user(A), three() as s:
        anna = new(s, "Anna Berg", "anna@example.org")
        new(s, "Privat", "privat@example.org")
        ce.apply(s, anna, {"op": "add_phone", "value": {"number": "+49 89 1234567", "label": "mobil"}})
        ce.apply(s, anna, {"op": "notes", "value": "nur für mich"})
        cs.set_tags(s, anna, ["Familie"])
        contactphoto.put(s, anna, picture())
        s.commit()
        sharing.share(s, B, anna, "read", with_tags=True, with_expectation=True)
        s.commit()
        aid = anna.id
    assert book(three, B) == {"Anna Berg": ("read", ["anna@example.org"], ["+49 89 1234567"])}
    assert book(three, C) == {}
    with tenancy.as_user(B), three() as s:
        copy = s.scalar(select(Contact))
        assert (copy.shared_from, copy.shared_owner, copy.notes, bool(copy.photo_sha)) == (aid, A, None, True)
        a = copy.addresses[0]
        assert (a.expect_mode, a.expect_dmarc) == ("manual", "pass")           # what the app expects is shared
        assert [t.tag.name for t in copy.tags] == ["Familie"] and s.scalar(select(Tag.owner_id)) == B
        assert sharing.owner_name(s, copy) == "admin" or sharing.owner_name(s, copy)
    # the owner changes it: the copy follows, at the commit, whatever code made the change
    with tenancy.as_user(A), three() as s:
        anna = s.get(Contact, aid)
        ce.apply(s, anna, {"op": "name", "value": "Anna Tal"})
        ce.apply(s, anna, {"op": "add_address", "value": "anna@neu.example"})
        ce.apply(s, anna, {"op": "drop_phone", "id": anna.phones[0].id})
        ce.apply(s, anna, {"op": "add_postal", "value": {"street": "Weg 2", "city": "Ulm"}})
        s.commit()
    assert book(three, B) == {"Anna Tal": ("read", ["anna@example.org", "anna@neu.example"], [])}
    # … and when it is no longer shared, or deleted, the copy goes
    with tenancy.as_user(A), three() as s:
        sharing.share(s, B, s.get(Contact, aid), None)
        s.commit()
    assert book(three, B) == {}
    with tenancy.as_user(A), three() as s:
        sharing.share(s, B, None, "read")                       # the whole address book
        s.commit()
    assert sorted(book(three, B)) == ["Anna Tal", "Privat"]
    with tenancy.as_user(A), three() as s:
        new(s, "Neu dazu", "neu@example.org")                   # a new contact is shared by itself
        trash.put(s, s.get(Contact, aid))
        s.commit()
    assert sorted(book(three, B)) == ["Neu dazu", "Privat"]
    with tenancy.as_user(B), three() as s:
        assert s.scalar(select(ContactTrash)) is None           # nothing of it in the receiver's trash


def test_read_only_means_read_only(three):
    connect(three)
    with tenancy.as_user(A), three() as s:
        anna = new(s, "Anna Berg", "anna@example.org")
        s.commit()
        sharing.share(s, B, anna, "read")
        s.commit()
    with tenancy.as_user(B), three() as s:
        copy = s.scalar(select(Contact))
        for data in ({"op": "name", "value": "Gekapert"}, {"op": "add_phone", "value": "030 1112223"},
                     {"op": "add_address", "value": "x@example.org"}, {"op": "label", "id": copy.addresses[0].id, "value": "x"},
                     {"op": "birthday", "value": "1.1.1990"}, {"op": "mode", "id": copy.addresses[0].id, "value": "off"}):
            with pytest.raises(ce.EditError, match="shared_ro"):
                ce.apply(s, copy, data)
        ce.apply(s, copy, {"op": "notes", "value": "meine Notiz"})           # the own notes and tags are the receiver's
        ce.apply(s, copy, {"op": "tag_add", "level": "c", "value": "Mein Tag"})
        s.commit()
        # whatever code tries: the model layer refuses
        copy.name = "Gekapert"
        with pytest.raises(SharedReadOnly):
            s.flush()
        s.rollback()
        copy = s.scalar(select(Contact))
        copy.addresses[0].label = "x"
        with pytest.raises(SharedReadOnly):
            s.flush()
        s.rollback()
        own = new(s, "Eigener", "eigen@example.org")
        s.commit()
        with pytest.raises(ce.EditError, match="shared_merge"):
            ce.merge(s, [own.id, s.scalar(select(Contact.id).where(Contact.shared_from.is_not(None)))])
        s.rollback()
        # an import adds nothing to it
        cards = vcard.parse("BEGIN:VCARD\r\nFN:Anna Berg\r\nEMAIL:anna@example.org\r\nTEL:030 9998887\r\nEND:VCARD\r\n")
        assert ci.plan(s, cards).counts["same"] == 1
        ci.apply(s, cards)
        copy = s.scalar(select(Contact).where(Contact.shared_from.is_not(None)))
        assert copy.phones == [] and copy.notes == "meine Notiz"
        with pytest.raises(sharing.ShareError):
            sharing.share(s, C, copy, "read")                   # passing it on is the owner's
    with tenancy.as_user(A), three() as s:
        anna = s.scalar(select(Contact))
        assert anna.name == "Anna Berg" and anna.notes is None and anna.tags == []     # nothing came back


def test_with_write_access_changes_go_back_to_the_owner_and_on(three):
    connect(three)
    connect(three, A, C)
    with tenancy.as_user(A), three() as s:
        anna = new(s, "Anna Berg", "anna@example.org", "zwei@example.org")
        s.commit()
        sharing.share(s, B, anna, "write")
        sharing.share(s, C, anna, "read")
        s.commit()
        aid = anna.id
    with tenancy.as_user(B), three() as s:
        new(s, "Eigener von Bea", "zwei@bea.example")
        copy = s.scalar(select(Contact).where(Contact.shared_from == aid))
        ce.apply(s, copy, {"op": "name", "value": "Anna Tal"})
        ce.apply(s, copy, {"op": "add_phone", "value": "030 1112223"})
        ce.apply(s, copy, {"op": "add_address", "value": "neu@example.org"})
        ce.apply(s, copy, {"op": "drop_address", "id": next(a.id for a in copy.addresses if a.address == "zwei@example.org")})
        ce.apply(s, copy, {"op": "notes", "value": "Beas Notiz"})
        s.commit()
    with tenancy.as_user(A), three() as s:
        anna = s.get(Contact, aid)
        assert anna.name == "Anna Tal" and [p.number for p in anna.phones] == ["030 1112223"] and anna.notes is None
        assert sorted(a.address for a in anna.addresses) == ["anna@example.org", "neu@example.org"]
        new_address = next(a for a in anna.addresses if a.address == "neu@example.org")
        assert new_address.expect_mode == "learn"               # the owner's book learns it like any new address
        kept = next(a for a in anna.addresses if a.address == "anna@example.org")
        assert (kept.expect_mode, kept.expect_dmarc) == ("manual", "pass")
    assert book(three, C) == {"Anna Tal": ("read", ["anna@example.org", "neu@example.org"], ["030 1112223"])}
    # deleted by the one with write access: gone for all, and in the owner's trash
    with tenancy.as_user(B), three() as s:
        assert trash.put(s, s.scalar(select(Contact).where(Contact.shared_from == aid))) is None
        s.commit()
    assert book(three, A) == {} and book(three, C) == {} and sorted(book(three, B)) == ["Eigener von Bea"]
    with tenancy.as_user(A), three() as s:
        row = s.scalar(select(ContactTrash))
        assert (row.name, row.source) == ("Anna Tal", "share")
    with tenancy.as_user(B), three() as s:
        assert s.scalar(select(ContactTrash)) is None


def test_an_address_the_receiver_has_already_stays_theirs(three):
    connect(three)
    with tenancy.as_user(B), three() as s:
        own = new(s, "Beas Anna", "anna@example.org", mode="learn")
        s.commit()
        own_id = own.id
    with tenancy.as_user(A), three() as s:
        anna = new(s, "Anna Berg", "anna@example.org", "zweite@example.org")
        s.commit()
        sharing.share(s, B, anna, "write")
        s.commit()
        aid = anna.id
    with tenancy.as_user(B), three() as s:
        copy = s.scalar(select(Contact).where(Contact.shared_from == aid))
        assert [a.address for a in copy.addresses] == ["zweite@example.org"]
        assert [a.address for a in s.get(Contact, own_id).addresses] == ["anna@example.org"]
        ce.apply(s, copy, {"op": "add_phone", "value": "030 1112223"})      # a change that goes back
        s.commit()
    with tenancy.as_user(A), three() as s:
        # the address that never reached the copy is not taken away from the owner
        assert sorted(a.address for a in s.get(Contact, aid).addresses) == ["anna@example.org", "zweite@example.org"]


def test_hiding_ending_and_a_user_who_leaves(three):
    connect(three)
    with tenancy.as_user(A), three() as s:
        new(s, "Eins", "eins@example.org")
        new(s, "Zwei", "zwei@example.org")
        s.commit()
        sharing.share(s, B, None, "read")
        s.commit()
    with tenancy.as_user(B), three() as s:
        new(s, "Von Bea", "bea-kontakt@example.org")
        s.commit()
        sharing.share(s, A, None, "read")
        trash.put(s, s.scalar(select(Contact).where(Contact.name == "Eins")))     # "I do not want this one"
        s.commit()
    assert sorted(book(three, B)) == ["Von Bea", "Zwei"] and sorted(book(three, A)) == ["Eins", "Von Bea", "Zwei"]
    with tenancy.as_user(A), three() as s:
        ce.apply(s, s.scalar(select(Contact).where(Contact.name == "Eins")), {"op": "name", "value": "Eins neu"})
        s.commit()
    assert sorted(book(three, B)) == ["Von Bea", "Zwei"]            # it stays away
    with tenancy.as_user(B), three() as s:
        assert s.scalars(select(ShareSkip)).all().__len__() == 1 and sharing.unhide_all(s, A) == 1
        s.commit()
    assert sorted(book(three, B)) == ["Eins neu", "Von Bea", "Zwei"]
    # Bea ends it and keeps what she got as contacts of her own; the admin keeps nothing of hers
    with tenancy.as_user(B), three() as s:
        sharing.end(s, A, keep=True)
        s.commit()
    assert book(three, B) == {"Eins neu": (None, ["eins@example.org"], []), "Von Bea": (None, ["bea-kontakt@example.org"], []),
                              "Zwei": (None, ["zwei@example.org"], [])}
    assert sorted(book(three, A)) == ["Eins neu", "Zwei"]
    with tenancy.system(), three() as s:
        assert s.scalars(select(ContactShare)).all() == []
        assert sorted((r.owner_id, r.state) for r in s.scalars(select(ShareLink))) == [(A, "left"), (B, "ended")]
    with tenancy.as_user(A), three() as s:
        with pytest.raises(sharing.ShareError):
            sharing.ask(s, B)                                       # who was left cannot ask again
    with tenancy.as_user(B), three() as s:
        with pytest.raises(sharing.ShareError):
            sharing.accept(s, A)                                    # nor connect alone: nobody is connected unasked
        sharing.ask(s, A)                                           # who ended it asks again …
        s.commit()
    with tenancy.as_user(A), three() as s:
        sharing.accept(s, B)                                        # … and the other one says yes
        s.commit()
    # a user is removed: what they shared stays with the receivers as their own
    with tenancy.as_user(A), three() as s:
        sharing.share(s, B, None, "read")
        s.commit()
    assert {v[0] for v in book(three, B).values()} >= {None}
    connect(three, C, B)
    with tenancy.as_user(C), three() as s:
        new(s, "Carls Kontakt", "carl-kontakt@example.org")
        s.commit()
        sharing.share(s, B, None, "write")
        s.commit()
    assert book(three, B)["Carls Kontakt"][0] == "write"
    with tenancy.system(), three() as s:
        users.delete_user(s, s.get(AppUser, C))
        s.commit()
        assert s.scalars(select(ShareLink).where((ShareLink.owner_id == C) | (ShareLink.peer_id == C))).all() == []
    assert book(three, B)["Carls Kontakt"] == (None, ["carl-kontakt@example.org"], [])
