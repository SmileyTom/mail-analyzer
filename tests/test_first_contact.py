"""The neutral note "first contact" in the open mail."""

from __future__ import annotations

from datetime import timedelta

import pytest

from mailanalyzer import contacts as cs
from mailanalyzer import tenancy
from mailanalyzer.compose import clear_domain_cache
from mailanalyzer.models import Account, Message, Outgoing, grant
from mailanalyzer.verdict import first_contact, verdict
from test_contacts import NOW, ORIGIN, client, mail  # noqa: F401

pytestmark = pytest.mark.usefixtures("as_admin")


@pytest.fixture(autouse=True)
def _domains():
    clear_domain_cache()
    yield
    clear_domain_cache()


def at(m, days):
    m.delivered_at = NOW + timedelta(days=days)
    return m


def test_goes_by_the_delivery_not_by_the_number(factory):
    with factory() as s:
        newer, older = at(mail(s), 0), at(mail(s, addr="Anna@Example.org"), -30)   # the first import: newest first
        s.flush()
        assert first_contact(s, older) == "new"
        assert first_contact(s, newer) is None


def test_note_does_not_change_the_light(factory):
    with factory() as s:
        m = mail(s)
        assert first_contact(s, m) == "new"
        assert verdict(s, m, [], pending=False).level == "green"


def test_known_domain(factory):
    with factory() as s:
        for d in (-9, -8):
            at(mail(s, addr="info@news.example.org"), d)
        s.flush()
        assert first_contact(s, at(mail(s, addr="new@example.org"), 0)) == "domain"
        # forged: the domain vouches for nothing
        assert first_contact(s, at(mail(s, addr="fake@example.org", dmarc="fail", dkim=()), 0)) == "new"
        # another domain that only ends or starts alike
        for other in ("a@xexample.org", "a@example.org.example.com"):
            assert first_contact(s, at(mail(s, addr=other), 0)) == "new"
        # before those: nothing earlier from the domain
        assert first_contact(s, at(mail(s, addr="first@example.org"), -20)) == "new"


def test_freemail_domain_is_no_acquaintance(factory):
    with factory() as s:
        for d in (-9, -8):
            at(mail(s, addr="one@gmail.com"), d)
        s.flush()
        assert first_contact(s, at(mail(s, addr="two@gmail.com"), 0)) == "new"


def test_no_note_for_people_i_know(factory):
    with factory() as s:
        contact, written = mail(s, addr="contact@example.net"), mail(s, addr="written@example.com")
        cs.add_from_message(s, contact)
        s.add(Account(id="test", name="Test", host="h", username="u"))
        s.add(Outgoing(account_id="test", state="sent", rcpt_to=["written@example.com"],
                       envelope_from="me@example.org", message_id=written.id))
        s.flush()
        assert first_contact(s, contact) is None
        assert first_contact(s, written) is None
        assert first_contact(s, mail(s, addr="up@example.com", source="upload")) is None
        assert first_contact(s, mail(s, addr="me@example.com"), {"me@example.com"}) is None
        own = mail(s, addr="sent@example.com")
        own.own_sent = True
        assert first_contact(s, own) is None
        assert first_contact(s, mail(s, addr="")) is None


@pytest.mark.real_access
def test_mail_of_another_user_counts_for_nobody_else(factory):
    with tenancy.system(), factory() as s:
        earlier, m = at(mail(s), -5), at(mail(s), 0)
        s.flush()
        grant(s, 2, earlier.id)
        grant(s, 1, m.id)
        grant(s, 2, m.id)
        s.commit()
        mid = m.id
    for uid, note in ((1, "new"), (2, None)):
        with tenancy.as_user(uid), factory() as s:
            assert first_contact(s, s.get(Message, mid)) == note


def test_pane_shows_it_in_both_views(client):  # noqa: F811
    with client.app.state.factory() as s:
        m = mail(s, store=client.app.state.store)
        s.commit()
        mid = m.id
    assert "Erster Kontakt: In der App liegt keine frühere Mail" in client.get(f"/messages/{mid}/pane").text
    client.post("/settings/view", headers=ORIGIN, data={"view": "expert"})
    assert "Erster Kontakt" in client.get(f"/messages/{mid}/pane").text
    client.post(f"/messages/{mid}/contact", headers=ORIGIN, json={})
    assert "Erster Kontakt" not in client.get(f"/messages/{mid}/pane").text
