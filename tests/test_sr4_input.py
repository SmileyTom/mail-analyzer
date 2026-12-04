"""Regression tests for review 4, phase T/U: malformed input gives 400 instead of
500, the sender name stays on one line, the address book saves all or nothing."""
from __future__ import annotations

import email
from datetime import timedelta
from email import policy

import pytest
from sqlalchemy import func, select

from mailanalyzer import compose
from mailanalyzer.assistant import bad_base_url
from mailanalyzer.config import Identity
from mailanalyzer.db import session_scope
from mailanalyzer.models import Contact, ContactAddress, Outgoing, utcnow

from test_compose import ORIGIN, compose_url, web  # noqa: F401
from test_contacts import client, mail  # noqa: F401


# ---------------------------------------------------------------- C-04
def test_sender_name_with_line_break_stays_one_line():
    ident = Identity(address="bob@example.org", name="Bob\r\nBcc: x@evil.example")
    built = compose.build(ident, [("", "a@example.org")], [], [], "Test", "Hallo")
    msg = email.message_from_bytes(built.data, policy=policy.default)
    assert msg["Bcc"] is None and "\n" not in str(msg["From"])
    ident = Identity(address="bob@example.org", name="=?utf-8?q?Bob=0D=0ABcc:_x@evil.example?=")
    msg = email.message_from_bytes(compose.build(ident, [("", "a@example.org")], [], [], "T", "x").data,
                                   policy=policy.default)
    assert "\n" not in str(msg["From"])


# ---------------------------------------------------------------- C-07
def test_append_unknown_id_is_404_and_done_is_not_repeated(web):  # noqa: F811
    assert web.post("/outbox/999999/append", headers={**ORIGIN, "accept": "application/json"}).status_code == 404
    draft_id = int(web.get(compose_url(web), follow_redirects=False).headers["location"].rsplit("/", 1)[1])
    fields = {"identity": "test|me@web.de", "to": "a@example.org", "subject": "x", "body": "y", "confirm": True}
    oid = web.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields).json()["outgoing_id"]
    with session_scope(web.factory) as s:
        s.get(Outgoing, oid).send_after = utcnow() - timedelta(seconds=1)
    assert web.app.state.outbox.run_due() == 1
    assert len(web.server.folders["Gesendet"].messages) == 1
    for _ in range(2):
        r = web.post(f"/outbox/{oid}/append", headers={**ORIGIN, "accept": "application/json"})
        assert r.status_code == 200 and r.json()["ok"]
    assert len(web.server.folders["Gesendet"].messages) == 1


# ---------------------------------------------------------------- D4-12
@pytest.mark.parametrize("payload", [{"items": [{"message_id": "abc"}]}, {"items": "x"}, {"items": [1]},
                                     {"items": [{"message_id": 1}], "target": {"x": 1}}])
def test_actions_with_malformed_items_are_400(client, payload):  # noqa: F811
    r = client.post("/actions", headers=ORIGIN, json={"purpose": "archive", **payload})
    assert r.status_code == 400


def test_ai_help_with_malformed_body_is_400(client):  # noqa: F811
    for body in (b"notjson", b"[1]"):
        r = client.post("/compose/1/ai", headers={**ORIGIN, "content-type": "application/json"}, content=body)
        assert r.status_code == 400


def test_contact_inputs_are_checked(client):  # noqa: F811
    assert client.post("/contacts", headers=ORIGIN, data={"id": "abc"}, follow_redirects=False).status_code == 400
    r = client.post("/contacts", headers=ORIGIN, follow_redirects=False,
                    data={"name": "X", "new_address": "x@example.org", "new_mode": "bogus"})
    assert r.status_code == 303 and "error=" in r.headers["location"]
    r = client.post("/contacts", headers=ORIGIN, follow_redirects=False,
                    data={"name": "X", "new_address": "x@example.org", "new_mode": "learned"})
    assert r.status_code == 303 and "error=" in r.headers["location"]
    with client.app.state.factory() as s:
        assert s.scalar(select(func.count()).select_from(Contact)) == 0
        m = mail(s, store=client.app.state.store)
        s.commit()
        mid = m.id
    r = client.post(f"/messages/{mid}/contact", headers=ORIGIN, json={"contact_id": "abc"})
    assert r.status_code == 400 and "invalid literal" not in r.text
    assert client.post(f"/messages/{mid}/tags", headers=ORIGIN, json={"name": None}).status_code == 400
    assert client.post(f"/messages/{mid}/tags", headers=ORIGIN, json={"name": ["a"]}).status_code == 400


# ---------------------------------------------------------------- A4-04 / E4-10
def test_contact_form_saves_all_or_nothing(client):  # noqa: F811
    def save(**data):
        return client.post("/contacts", headers=ORIGIN, data=data, follow_redirects=False)
    r = save(name="Verein", new_address="kasse@verein.example")
    first = int(r.headers["location"].split("/contacts/")[1].split("?")[0])
    r = save(name="Anna", new_address="anna@example.org")
    anna = int(r.headers["location"].split("/contacts/")[1].split("?")[0])
    with client.app.state.factory() as s:
        aid = s.scalar(select(ContactAddress.id).where(ContactAddress.contact_id == anna))
    # renamed and given an address that belongs to another contact: nothing is saved
    r = save(id=str(anna), name="Anna Neu", addr_id=str(aid), new_address="kasse@verein.example")
    assert "error=" in r.headers["location"]
    # a new contact with an address that is taken leaves no empty contact behind
    r = save(name="Leer", new_address="kasse@verein.example")
    assert "error=" in r.headers["location"]
    with client.app.state.factory() as s:
        assert s.get(Contact, anna).name == "Anna"
        assert sorted(s.scalars(select(Contact.name))) == ["Anna", "Verein"]
    page = client.get(f"/contacts/{first}?error=" + "Adresse gehört schon zu einem anderen Kontakt: a (b)",
                      headers={"accept-language": "en"})
    assert page.status_code == 200


# ---------------------------------------------------------------- D4-13
def test_ai_base_url_check_and_connection_see_the_same_host():
    for bad in ("http://127.0.0.1:18242\\@ai.example/", "http://user@ai.example/", "http://a b.example/",
                "http://ai.example:x/", "ftp://ai.example/", "http://ai.example:/"):
        assert bad_base_url(bad), bad
    for good in ("https://api.openai.com/v1", "http://localhost:11434", "http://[::1]:8080/v1",
                 "https://AI.Example/"):
        assert bad_base_url(good) is None, good
