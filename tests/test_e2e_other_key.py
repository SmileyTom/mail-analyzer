"""The same address in the app and in another mail program with a key of its own
(Review 7, B1): the owner is told and may mark the other key "mine too" – mail to
the address is then encrypted to both keys. Default: nothing changes."""

from __future__ import annotations

import re

import pytest
from sqlalchemy import select

from mailanalyzer import cryptosend, keystore, pgpcrypt, tenancy
from mailanalyzer.models import KeyDirectory, Message, grant
from test_e2e_send import _draft, _sent, send  # noqa: F401
from test_encryption_web import PAGE, _security_unlocked, _sign_in  # noqa: F401
from test_multi_user import ORIGIN, two  # noqa: F401

pytestmark = pytest.mark.real_access
HINT = "Nutzt du ein anderes Mailprogramm mit eigenem Schlüssel?"


def _mail_from_other_program(c, other, dmarc: str = "pass", mid: str = "tb1") -> int:
    """A mail the user wrote with the other program, delivered to one of their mailboxes."""
    header = cryptosend.autocrypt_header("box1@example.org", other.public, True).decode()
    raw = (f"From: box1@example.org\r\nTo: box2@example.org\r\nSubject: Aus Thunderbird\r\n{header}\r\n"
           f"Message-ID: <{mid}@example.org>\r\n\r\nHallo\r\n").encode()
    with c.app.state.factory() as s:
        with tenancy.system():
            msg = Message(sha256=c.app.state.store.put(raw), size=len(raw), source="imap", subject="Aus Thunderbird",
                          from_addr="box1@example.org", to_addrs="box2@example.org", analysis_version=0,
                          auth_dkim=dmarc, auth_dmarc=dmarc)
            s.add(msg)
            s.flush()
            grant(s, 1, msg.id)
            mid_ = msg.id
        s.commit()
    return mid_


def _extras(c) -> list[KeyDirectory]:
    with c.app.state.factory() as s:
        with tenancy.system():
            return list(s.scalars(select(KeyDirectory).where(KeyDirectory.extra.is_(True))
                                  .execution_options(all_users=True)))


def _add(c, fingerprint: str, compared: bool = True, headers: dict | None = None):
    data = {"address": "box1@example.org", "fingerprint": fingerprint}
    if compared:
        data["compared"] = "on"
    return c.post(PAGE + "/extra", headers=headers or ORIGIN, data=data, follow_redirects=False)


def test_no_hint_without_an_authenticated_mail(send):
    c = send
    other = pgpcrypt.generate("box1@example.org")
    _mail_from_other_program(c, other, dmarc="fail")
    assert HINT not in c.get(PAGE).text
    assert "error=" in _add(c, other.fingerprint).headers["location"]
    assert _extras(c) == []                                  # nothing offered, nothing added


def test_other_program_key_mine_too(send):
    c = send
    other = pgpcrypt.generate("box1@example.org")
    _mail_from_other_program(c, other)
    page = c.get(PAGE).text
    assert HINT in page and keystore.fingerprint_groups(other.fingerprint) in page
    assert "Schlüssel gehört auch mir" in page
    # default: nothing changes – mail to box1 is encrypted to the app key only
    with tenancy.as_user(2), c.app.state.factory() as s:
        found = cryptosend.find_keys(s, c.app.state.store, ["box1@example.org"])["box1@example.org"]
        assert found.source == "app" and found.extra == []
    # the fingerprint has to be compared first
    assert "error=" in _add(c, other.fingerprint, compared=False).headers["location"]
    assert _extras(c) == []
    # a fingerprint the mails never offered is refused (the key comes from the mail, not the form)
    assert "error=" in _add(c, "ab" * 20).headers["location"]
    r = _add(c, other.fingerprint)
    assert "saved=1" in r.headers["location"], r.headers["location"]
    rows = _extras(c)
    assert len(rows) == 1 and rows[0].fingerprint == other.fingerprint and rows[0].owner_id == 1
    assert b"PRIVATE" not in rows[0].public_data
    page = c.get(PAGE).text
    assert HINT not in page and "Weiterer eigener Schlüssel (anderes Programm)" in page
    assert "error=" in _add(c, other.fingerprint).headers["location"]          # not twice

    # anna writes to box1: encrypted to the app key and to the other program's key
    _sign_in(c, 2)
    draft_id, fields = _draft(c, to="box1@example.org")
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields)
    assert r.status_code == 200, r.text
    armored = re.search(rb"-----BEGIN PGP MESSAGE-----.*?-----END PGP MESSAGE-----",
                        _sent(c, r.json()["outgoing_id"]), re.S).group(0)
    assert b"Geheimer Text" in pgpcrypt.decrypt(armored, other.secret).data        # readable in the other program
    # box1 writes to anna: the sent copy is readable in the other program too
    _sign_in(c, 1)
    draft_id, fields = _draft(c, to="box2@example.org")
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields)
    armored = re.search(rb"-----BEGIN PGP MESSAGE-----.*?-----END PGP MESSAGE-----",
                        _sent(c, r.json()["outgoing_id"]), re.S).group(0)
    assert b"Geheimer Text" in pgpcrypt.decrypt(armored, other.secret).data

    # and out again
    r = c.post(f"{PAGE}/extra/{rows[0].id}/remove", headers=ORIGIN, follow_redirects=False)
    assert "saved=1" in r.headers["location"] and _extras(c) == []
    with tenancy.as_user(2), c.app.state.factory() as s:
        assert cryptosend.find_keys(s, c.app.state.store, ["box1@example.org"])["box1@example.org"].extra == []


def test_not_my_key_hides_the_hint(send):
    c = send
    other = pgpcrypt.generate("box1@example.org")
    _mail_from_other_program(c, other)
    r = c.post(PAGE + "/extra/not-mine", headers=ORIGIN, data={"fingerprint": other.fingerprint},
               follow_redirects=False)
    assert "saved=1" in r.headers["location"]
    assert HINT not in c.get(PAGE).text and _extras(c) == []


def test_only_the_owner_and_not_for_others(send):
    c = send
    other = pgpcrypt.generate("box1@example.org")
    _mail_from_other_program(c, other)
    _sign_in(c, 2)                                   # anna cannot see box1's mail, nor add box1's keys
    assert HINT not in c.get(PAGE).text
    assert "error=" in _add(c, other.fingerprint).headers["location"]
    assert _extras(c) == []


def test_a_further_own_key_asks_for_the_security_factor(send, monkeypatch):
    from mailanalyzer.web import authweb
    c = send
    other = pgpcrypt.generate("box1@example.org")
    _mail_from_other_program(c, other)
    monkeypatch.setattr(authweb, "has_unlock", lambda request: False)
    nav = {**ORIGIN, "sec-fetch-mode": "navigate", "sec-fetch-site": "same-origin"}
    r = _add(c, other.fingerprint, headers=nav)
    assert r.status_code == 303 and r.headers["location"].startswith("/settings/security/unlock")
    assert _extras(c) == []


def test_imported_after_all_is_an_app_key(send):
    """The same key imported with its private part later: a key of the app, no longer "extra"."""
    c = send
    other = pgpcrypt.generate("box1@example.org")
    _mail_from_other_program(c, other)
    assert "saved=1" in _add(c, other.fingerprint).headers["location"]
    with tenancy.as_user(1), c.app.state.factory() as s:
        keystore.import_pgp_key(s, 1, keystore.ring_key(s, 1, c.app.state.config.data_dir), other.secret, None,
                                ["box1@example.org"])
        s.commit()
    assert _extras(c) == []


def test_app_key_of_another_user_of_a_shared_mailbox_is_no_hint(send):
    """Two users with one mailbox: the other user's app key in a mail from the shared
    address is a key of the app, not "another program"."""
    c = send
    other = pgpcrypt.generate("box1@example.org")
    _mail_from_other_program(c, other)
    with c.app.state.factory() as s:
        with tenancy.system():
            s.add(KeyDirectory(address="box1@example.org", fingerprint=other.fingerprint, owner_id=2,
                               public_data=other.public))
        s.commit()
    assert HINT not in c.get(PAGE).text
