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


# ---------------------------------------------------------------- A4-07 / D4-06 / D4-07
def test_vcard_export_escapes_every_line_break():
    from mailanalyzer import vcard
    text = vcard.dump([vcard.Card(name="Anna", emails=[("anna@example.org", None)],
                                  notes="Zeile 1\rBEGIN:VCARD\rFN:Versteckt\rEMAIL:x@evil.example\rEND:VCARD\r\nZeile 2",
                                  extra=["X-OK:1", "END:VCARD", "X-BAD:1\r\nBEGIN:VCARD", "kein kopf"])])
    cards = vcard.parse(text)
    assert len(cards) == 1 and cards[0].notes.count("\n") == 5 and cards[0].notes.endswith("Zeile 2")
    assert cards[0].extra == ["X-OK:1"]         # a kept line cannot end the card or begin another


def test_vcard_import_dedupes_skips_long_addresses_and_is_bounded(client):  # noqa: F811
    from mailanalyzer import vcard
    from test_contacts import do_import
    long_addr = "a" * 250 + "@example.org"
    vcf = ("BEGIN:VCARD\r\nFN:Eins\r\nEMAIL:dup@example.org\r\nEMAIL:dup@example.org\r\nEND:VCARD\r\n"
           "BEGIN:VCARD\r\nFN:Zwei\r\nEMAIL:DUP@example.org\r\nEND:VCARD\r\n"
           f"BEGIN:VCARD\r\nFN:Lang\r\nEMAIL:{long_addr}\r\nEND:VCARD\r\n")
    # the address is taken once; "Zwei" is another name, so another contact (without it);
    # "Lang" has no usable address left: a contact with only its name
    assert "imported=3&added=0" in do_import(client, vcf)
    with client.app.state.factory() as s:
        assert list(s.scalars(select(ContactAddress.address))) == ["dup@example.org"]
    many = "".join(f"BEGIN:VCARD\r\nEMAIL:p{i}@example.org\r\nEND:VCARD\r\n"
                   for i in range(vcard.MAX_CARDS + 1))
    r = client.post("/contacts/import", headers=ORIGIN, follow_redirects=False,
                    files={"file": ("k.vcf", many.encode(), "text/vcard")})
    assert "error=" in r.headers["location"]


# ---------------------------------------------------------------- C-08
def test_conversation_row_action_takes_the_whole_conversation(web):  # noqa: F811
    from mailanalyzer.models import Location, Message
    from mailanalyzer.web.app import _whole_threads
    with session_scope(web.factory) as s:
        locs = list(s.scalars(select(Location).where(Location.removed_at.is_(None)).order_by(Location.id)))
        for loc in locs:
            s.get(Message, loc.message_id).thread_key = "t1"
        newest = locs[-1]
        expected = sorted((loc.message_id, loc.id) for loc in locs if loc.folder_id == newest.folder_id)
        assert len(expected) >= 2
    with web.factory() as s:
        assert sorted(_whole_threads(s, [(newest.message_id, newest.id)], {0})) == expected
        assert _whole_threads(s, [(newest.message_id, newest.id)], set()) == [(newest.message_id, newest.id)]
    r = web.post("/actions", headers=ORIGIN, json={"purpose": "seen", "items": [
        {"message_id": newest.message_id, "location_id": newest.id, "thread": True}]})
    assert r.status_code == 200 and len(r.json()["done"]) == len(expected)


# ---------------------------------------------------------------- D4-08 / D4-11
def test_parallel_first_ai_requests_of_the_day_all_count(factory):
    from concurrent.futures import ThreadPoolExecutor

    from mailanalyzer.models import AiProvider, AiUsage
    from mailanalyzer.web import assistantweb
    with factory() as s:
        p = AiProvider(kind="ollama", name="x", model="m", base_url="http://x")
        s.add(p)
        s.commit()
        pid = p.id
    with ThreadPoolExecutor(8) as pool:      # no counter row yet: every request creates it at once
        list(pool.map(lambda _: assistantweb.reserve_request(factory, pid, 1, False), range(12)))
    with factory() as s:
        assert s.get(AiUsage, (assistantweb._today(), pid, 1)).requests == 12


def test_settings_import_caps_new_tags(factory, monkeypatch):
    from mailanalyzer import transfer
    from mailanalyzer.models import Tag
    monkeypatch.setattr(transfer, "MAX_NEW_TAGS", 3)
    monkeypatch.setattr(transfer, "BATCH", 2)
    with factory() as s:
        stats = transfer.import_data(s, {"format": transfer.FORMAT, "version": 1,
                                         "tags": [{"name": f"t{i}"} for i in range(5)]})
        s.commit()
    assert stats["tags"] == 3 and stats["skipped"] == 2
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(Tag)) == 3


# ---------------------------------------------------------------- D4-09
def test_pseudonyms_cover_recipients_and_encoded_parts():
    from mailanalyzer import assistant
    p = assistant.Pseudonymizer()
    data = {"from": "anna@familie.example", "from_name": "Anna Berg",
            "to": "Jonas Tester <jonas@pub.example>, Max Muster <max@pub.example>",
            "headers": "From: Anna Berg <anna@familie.example>\nCc: =?utf-8?q?Bernd_B=C3=B6te?=\n <bb@x.example>",
            "body": "Grüße, oder an Anna Berg direkt"}
    p.learn_names(data)
    import json
    text = p.mask(json.dumps(data, ensure_ascii=False))
    for name in ("Anna", "Jonas", "Max Muster", "Bernd"):
        assert name not in text, name
    eml = ("From: =?utf-8?q?Bernd_Bote?= <bernd@x.example>\r\nTo: a@b.example\r\nSubject: x\r\nMIME-Version: 1.0\r\n"
           "Content-Type: multipart/mixed; boundary=b\r\n\r\n--b\r\nContent-Type: text/plain; charset=utf-8\r\n"
           "Content-Transfer-Encoding: quoted-printable\r\n\r\nKontakt: qp.person=40familie.example\r\n--b\r\n"
           "Content-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: base64\r\n\r\n"
           "S29udGFrdDogZ2VoZWltLnBlcnNvbkBmYW1pbGllLmV4YW1wbGU=\r\n--b--\r\n")
    decoded = assistant.decoded_mail(eml)
    q = assistant.Pseudonymizer()
    q.learn_text(decoded)
    masked = q.mask(decoded)
    assert "Bernd" not in masked and "qp.person" not in masked and "geheim.person" not in masked
    assert "@familie.example" in masked


def test_reply_help_masks_the_names_in_its_prompt(monkeypatch):
    from mailanalyzer import assistant
    sent = {}
    monkeypatch.setattr(assistant, "guard", lambda cfg: None)

    def fake_http(method, url, headers, body=None):
        sent["b"] = body
        return {"choices": [{"message": {"content": "Hallo Person 1"}}]}
    monkeypatch.setattr(assistant, "_http", fake_http)
    cfg = {"kind": "compatible", "base_url": "http://ai.example", "model": "m", "api_key": "k", "pseudonymize": True}
    out = assistant.complete(cfg, "sys", "From: Anna Berg <anna@familie.example>\nSubject: x\n\nHallo Anna Berg")
    assert "Anna" not in json_dump(sent["b"]) and out == "Hallo Anna Berg"


def json_dump(obj) -> str:
    import json
    return json.dumps(obj, ensure_ascii=False)


# ---------------------------------------------------------------- A4-09 / E4-11
def test_error_text_from_a_foreign_link_is_not_shown(client):  # noqa: F811
    page = client.get("/contacts", params={"error": "Bitte Passwort an support@evil.example senden"}).text
    assert "evil.example" not in page and "Aktion nicht möglich" in page
    r = client.post("/contacts", headers=ORIGIN, data={"name": "X", "new_address": "kein-adresse"})
    assert "es=" in str(r.url) and "Das ist keine gültige E-Mail-Adresse oder Domain" in r.text


def test_address_book_groups_accented_names_under_the_base_letter(client):  # noqa: F811
    import re
    for name, addr in (("ärmel", "a1"), ("Émile Zola", "e1"), ("Anna Berg", "a2"), ("Zoe", "z1"), ("Ölaf", "o1")):
        client.post("/contacts", headers=ORIGIN, data={"name": name, "new_address": f"{addr}@example.org"})
    page = client.get("/contacts").text
    assert re.findall(r'class="ab-letter"[^>]*>(\w)<', page) == ["A", "E", "O", "Z"]


# ---------------------------------------------------------------- C-10, R4-24
def test_folder_names_refuse_invisible_characters():
    from mailanalyzer.actions import ActionError, ActionService
    leaf = ActionService._leaf_name
    assert leaf(None, "Rechnungen 2026") == "Rechnungen 2026"
    for bad in ("Bidi‮evil", "a​b", "x﻿"):
        with pytest.raises(ActionError):
            leaf(None, bad)


def test_healthz_answers_head(client):  # noqa: F811
    assert client.head("/healthz").status_code == 200
