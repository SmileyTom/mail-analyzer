"""The traffic light: a contact's name with somebody else's address, and a known domain in
front of a foreign one, are yellow – in the list and in the reading pane alike."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

from sqlalchemy import select

from mailanalyzer import tenancy
from mailanalyzer.analysis import PIPELINE_VERSION
from mailanalyzer.models import Contact, ContactAddress, ContactDomain, Message
from mailanalyzer.verdict import Known, known_orgs, level_for_list, name_key, verdict
from test_multi_user import two  # noqa: F401


def test_names_are_compared_by_their_words():
    assert name_key("Anna Berg") == name_key("Berg, Anna") == name_key('"ANNA  BERG"') == "anna berg"
    assert name_key("Anna") == "" and name_key("") == "" and name_key(None) == "" and name_key("A B") == ""
    assert name_key("Dr. Anna Berg") == name_key("Anna Berg") == name_key("Frau Prof. Anna Berg")     # titles say nothing
    # as a reader sees it: look-alike letters, invisible characters, fullwidth forms, accents
    for disguised in ("\u0410nna Berg", "An\u200bna Berg", "\uff21\uff4e\uff4e\uff41 \uff22\uff45\uff52\uff47", "Anna B\u00e9rg"):
        assert name_key(disguised) == "anna berg", disguised
    assert name_key("x" * 300 + " y" * 5) == ""


def mail(name, addr, **more):
    now = datetime(2027, 1, 5, tzinfo=timezone.utc)
    values = dict(from_name=name, from_addr=addr, auth_dmarc="pass", auth_dmarc_delivery=None, dmarc_via=None,
                  content_risk=None, own_sent=False, analysis_version=PIPELINE_VERSION, source="imap",
                  delivered_at=now, first_seen_at=now, auth_checked_at=now, analyzed_at=now, contact_check=None,
                  ai_verdict=None, id=1)
    values.update(more)
    return SimpleNamespace(**values)


def book(c):
    with tenancy.as_user(1), c.app.state.factory() as s:
        for row in s.scalars(select(Contact)).all():
            s.delete(row)
        s.flush()
        anna = Contact(name="Anna Berg", source="manual")
        anna.addresses.append(ContactAddress(address="anna@firma.example", expect_mode="off", deviation_count=0))
        anna.addresses.append(ContactAddress(address="anna.berg@gmail.com", expect_mode="off", deviation_count=0))
        firm = Contact(name="Stadtwerke Musterstadt", source="manual", given_name="Max", family_name="Muster")
        firm.addresses.append(ContactAddress(address="info@stadtwerke.example", expect_mode="off", deviation_count=0))
        firm.domains.append(ContactDomain(domain="stadtwerke-kunden.example", include_sub=True))
        fresh = Contact(name="Neu Dazu", source="auto")
        fresh.addresses.append(ContactAddress(address="neu@dazu.example", expect_mode="learn", deviation_count=0, auto_added=True))
        only_phone = Contact(name="Nur Telefon", source="manual")
        s.add_all([anna, firm, fresh, only_phone])
        s.commit()


def test_a_contacts_name_with_a_foreign_address_is_yellow(two):  # noqa: F811
    book(two)
    with tenancy.as_user(1), two.app.state.factory() as s:
        known = known_orgs(s)
        assert isinstance(known, Known)

        def hint(name, addr, **more):
            return known.sender_hint(mail(name, addr, **more))
        assert hint("Anna Berg", "anna.berg1984@gmail.com") == ("name", "Anna Berg")        # the classic
        assert hint("Berg, Anna", "chef@fremd.example") == ("name", "Anna Berg")
        for more in ("Anna Berg via Liste", "Anna Berg (privat)", "Anna Berg | Firma GmbH", "Dr. Anna Berg"):
            assert hint(more, "chef@fremd.example") == ("name", "Anna Berg"), more
        assert hint("Anna und Otto Tal", "chef@fremd.example") is None
        assert hint("Max Muster", "max@fremd.example") == ("name", "Stadtwerke Musterstadt")  # given and family name
        assert level_for_list(mail("Anna Berg", "anna.berg1984@gmail.com"), True, False, known) == "yellow"
        assert level_for_list(mail("Anna Berg", "anna.berg1984@gmail.com"), True, False, set()) == "green"
        # her own addresses, another mailbox at her own (confirmed, not free) domain, the contact's domain
        assert hint("Anna Berg", "anna@firma.example") is None
        assert hint("Anna Berg", "a.berg@firma.example") is None
        assert hint("Anna Berg", "a.berg@firma.example", auth_dmarc="fail") == ("name", "Anna Berg")
        assert hint("Stadtwerke Musterstadt", "rechnung@mail.stadtwerke-kunden.example") is None
        assert level_for_list(mail("Anna Berg", "a.berg@firma.example"), True, False, known) == "green"
        # no full name, another name, a contact nobody looked at, one without any address, own copies
        assert hint("Anna", "x@fremd.example") is None and hint("Anne Berg", "x@fremd.example") is None
        assert hint("Neu Dazu", "x@fremd.example") is None and hint("Nur Telefon", "x@fremd.example") is None
        assert hint("Anna Berg", "x@fremd.example", own_sent=True) is None
        assert hint("Anna Berg", "") is None and hint(None, "x@fremd.example") is None
    with tenancy.as_user(2), two.app.state.factory() as s:                       # somebody else's address book never
        assert known_orgs(s).sender_hint(mail("Anna Berg", "anna.berg1984@gmail.com")) is None


def test_a_known_domain_in_front_of_a_foreign_one_is_yellow(two):  # noqa: F811
    book(two)
    with tenancy.as_user(1), two.app.state.factory() as s:
        known = Known({"firma.example", "bank.example"}, s)
        assert known.sender_hint(mail("Service", "info@bank.example.fremd.example")) == ("domain", "bank.example")
        assert known.sender_hint(mail("Service", "info@secure.bank.example.login.fremd.example")) == ("domain", "bank.example")
        assert known.sender_hint(mail("Service", "info@mail.bank.example")) is None            # a real subdomain
        assert known.sender_hint(mail("Service", "info@bank.example")) is None
        assert known.sender_hint(mail("Service", "info@a.b.fremd.example")) is None
        # the domain of a contact counts as one you know
        assert Known(set(), s).sender_hint(mail("Service", "x@stadtwerke.example.fremd.example")) == ("domain", "stadtwerke.example")
        assert level_for_list(mail("Service", "info@bank.example.fremd.example"), True, False, known) == "yellow"
        c = Contact(name="Fremd GmbH", source="manual")
        c.addresses.append(ContactAddress(address="info@bank.example.fremd.example", expect_mode="off", deviation_count=0))
        s.add(c)
        s.flush()
        assert Known({"bank.example"}, s).sender_hint(mail("Service", "info@bank.example.fremd.example")) is None   # a contact


def test_the_reading_pane_says_why(two):  # noqa: F811
    book(two)

    def sender(addr):
        with tenancy.system(), two.app.state.factory() as s:      # the mail itself is the system's to change
            m = s.get(Message, two.ids[1]["message"])
            m.from_name, m.from_addr, m.auth_dmarc, m.auth_dmarc_delivery, m.content_risk = "Anna Berg", addr, "pass", None, None
            m.analysis_version = PIPELINE_VERSION
            s.commit()
    sender("anna.berg1984@gmail.com")
    with tenancy.as_user(1), two.app.state.factory() as s:
        m = s.get(Message, two.ids[1]["message"])
        v = verdict(s, m, [], False)
        assert v.level == "yellow"
        (why,) = [r for r in v.reasons if "nennt sich" in r.text]
        assert why.level == "yellow" and why.params == {"name": "Anna Berg", "sender": "anna.berg1984@gmail.com"}
        assert level_for_list(m, True, False, known_orgs(s)) == "yellow"                     # the list agrees
    sender("anna.berg@gmail.com")                                                           # her address: nothing to say
    with tenancy.as_user(1), two.app.state.factory() as s:
        v = verdict(s, s.get(Message, two.ids[1]["message"]), [], False)
        assert not [r for r in v.reasons if "nennt sich" in r.text]
