"""Protected subjects in the mail list (Settings → Encryption → Mail list): a user may have
the subject of encrypted mail shown in the list before opening it. The mail is decrypted in
the background (web/subjectsweb.py) or when it is opened; only the subject is kept, sealed
with the user's ring key (keystore.seal_subject). Runs with the two users of test_multi_user."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from mailanalyzer import keystore, pgpcrypt, tenancy
from mailanalyzer.models import Message, SubjectBox, grant
from mailanalyzer.web import e2eview, subjectsweb
from test_e2e_read import INNER, _key, _secret, _store, pgp_mime, setup  # noqa: F401
from test_encryption_web import _drop_session_keys, _enable, _post, _security_unlocked, _sign_in  # noqa: F401
from test_multi_user import ORIGIN, PASSWORD, two  # noqa: F401

pytestmark = pytest.mark.real_access

PLACEHOLDER = "Verschlüsselter Betreff"


def _rows(c) -> list:
    with c.app.state.factory() as s:
        with tenancy.system():
            return sorted((r.owner_id, r.message_id, r.state, r.box) for r in s.scalars(select(SubjectBox)))


def _allow(c, uid: int = 2, **extra) -> None:
    """The admin allows it (the form of the tests names every switch that is on)."""
    _sign_in(c, 1)
    _enable(c, allow_list_subjects="on", **extra)
    _sign_in(c, uid)


def _switch(c, on: bool = True):
    return _post(c, "/list-subjects", {"list_subjects": "on"} if on else {})


def _ask(c, *ids):
    return c.post("/mail/subjects", headers=ORIGIN, json={"ids": list(ids)})


@pytest.fixture
def on(setup):  # noqa: F811
    _allow(setup)
    assert _switch(setup).status_code == 303
    return setup


def test_off_by_default(setup):  # noqa: F811
    c = setup
    _allow(c)
    page = c.get("/mail?view=all").text
    assert PLACEHOLDER in page and 'data-subject="ask"' not in page
    assert _ask(c, c.mid).json() == {"subjects": {}, "later": []}
    c.get(f"/messages/{c.mid}/pane")                                # opening keeps nothing either
    assert _rows(c) == []


def test_list_asks_and_then_shows_it(on):
    c = on
    page = c.get("/mail?view=all").text
    assert 'data-subject="ask"' in page and PLACEHOLDER in page and "Geheimer Betreff" not in page
    r = _ask(c, c.mid)
    assert r.json() == {"subjects": {str(c.mid): "Geheimer Betreff"}, "later": []}
    assert r.headers["cache-control"] == "no-store"
    (uid, mid, state, box), = _rows(c)
    assert (uid, mid, state) == (2, c.mid, "ok") and b"Geheim" not in box     # sealed, not plain text
    page = c.get("/mail?view=all").text
    assert "Geheimer Betreff" in page and 'class="ic c-lock"' in page
    assert 'data-subject="ask"' not in page and PLACEHOLDER not in page


def test_nothing_readable_elsewhere(on):
    c = on
    _ask(c, c.mid)
    with c.app.state.factory() as s:
        with tenancy.system():
            msg = s.get(Message, c.mid)
            assert "Geheim" not in (msg.subject or "") + (msg.body_text or "") + (msg.snippet or "")
    from test_e2e_read import _dec_rows
    assert _dec_rows(c) == []                                       # not the store of the search
    assert f'data-id="{c.mid}"' not in c.get("/mail?view=all&q=Geheimer").text


def test_opening_the_mail_keeps_the_subject(on):
    c = on
    c.get(f"/messages/{c.mid}/pane")
    assert [(r[0], r[1], r[2]) for r in _rows(c)] == [(2, c.mid, "ok")]
    assert "Geheimer Betreff" in c.get("/mail?view=all").text


def test_large_mail_waits_for_being_opened(on, monkeypatch):
    c = on
    monkeypatch.setattr(e2eview, "SUBJECT_MAX_SIZE", 10)
    assert _ask(c, c.mid).json()["subjects"] == {}
    assert [r[2] for r in _rows(c)] == ["large"]
    page = c.get("/mail?view=all").text
    assert PLACEHOLDER in page and 'data-subject="ask"' not in page          # not tried on every view
    c.get(f"/messages/{c.mid}/pane")
    assert [r[2] for r in _rows(c)] == ["ok"]
    assert "Geheimer Betreff" in c.get("/mail?view=all").text


def test_a_try_is_noted_before_the_mail_is_decrypted(on, monkeypatch):
    """A prepared mail that ends the process while it is decrypted is not tried on every view."""
    c = on
    seen = []

    def dying(s, request, msg, raw, remember=False):
        seen.append([r[2] for r in _rows(c)])
        raise RuntimeError("as if the process had ended here")

    monkeypatch.setattr(e2eview, "open_for_view", dying)
    assert _ask(c, c.mid).json()["subjects"] == {}
    assert seen == [["tried"]]
    assert 'data-subject="ask"' not in c.get("/mail?view=all").text


def test_only_the_users_own_mail(on):
    c = on
    other = _store(c, pgp_mime(pgpcrypt.encrypt(INNER, [_key(c, 2).public_data]), mid="enc2"), 1)
    assert _ask(c, other, 999999).json() == {"subjects": {}, "later": []}
    assert _rows(c) == []


def test_a_mail_for_another_key_is_tried_once(on):
    c = on
    with c.app.state.factory() as s:
        with tenancy.system():
            grant(s, 1, c.mid)
        s.commit()
    _sign_in(c, 1)
    assert _switch(c).status_code == 303
    assert 'data-subject="ask"' in c.get("/mail?view=all").text
    assert _ask(c, c.mid).json()["subjects"] == {}
    assert [(r[0], r[2], r[3]) for r in _rows(c)] == [(1, "notmine", None)]
    page = c.get("/mail?view=all").text
    assert 'data-subject="ask"' not in page and "Geheimer" not in page
    with c.app.state.factory() as s:                                # a key is added: worth another try
        keystore.forget_subjects(s, 1, keystore.SUBJECT_RETRY)
        s.commit()
    assert _rows(c) == []


def test_placeholder_without_encryption_and_plain_subjects(on):
    c = on
    plain = (b"From: a@example.org\r\nTo: box2@example.org\r\nSubject: ...\r\nMessage-ID: <p1@example.org>\r\n"
             b"Date: Fri, 04 Dec 2026 10:00:00 +0000\r\n\r\nHallo\r\n")
    pid = _store(c, plain, 2)
    assert _ask(c, pid).json()["subjects"] == {}
    assert (2, pid, "none", None) in _rows(c)
    # an encrypted mail without a protected subject inside
    bare = b"Content-Type: text/plain; charset=utf-8\r\n\r\nNur Text\r\n"
    bid = _store(c, pgp_mime(pgpcrypt.encrypt(bare, [_key(c, 2).public_data]), mid="enc3"), 2)
    assert _ask(c, bid).json()["subjects"] == {}
    assert (2, bid, "none", None) in _rows(c)


def test_efail_layout_is_never_opened(on):
    c = on
    ciphertext = pgpcrypt.encrypt(INNER, [_key(c, 2).public_data])
    raw = pgp_mime(ciphertext, mid="enc4").replace(
        b'Content-Type: multipart/encrypted; protocol="application/pgp-encrypted"; boundary="b1"',
        b'Content-Type: multipart/mixed; boundary="b1"')
    mid = _store(c, raw, 2)
    assert _ask(c, mid).json()["subjects"] == {}
    state = next(r[2] for r in _rows(c) if r[1] == mid)
    assert state in ("unsafe", "none")                               # whatever the analysis calls it: no subject


def test_strict_protection_needs_the_open_ring(on):
    c = on
    _ask(c, c.mid)
    assert _post(c, "/mode", {"mode": "strict", "password": PASSWORD[2]}).status_code == 303
    assert [r[2] for r in _rows(c)] == ["ok"]                        # sealed: it may stay under strict protection
    assert "Geheimer Betreff" in c.get("/mail?view=all").text
    _drop_session_keys(c)
    page = c.get("/mail?view=all").text
    assert "Geheimer" not in page and PLACEHOLDER in page and 'data-subject="ask"' not in page
    assert _ask(c, c.mid).json() == {"subjects": {}, "later": []}
    _post(c, "/unlock", {"secret": PASSWORD[2]})
    assert "Geheimer Betreff" in c.get("/mail?view=all").text


def test_switching_off_removes_what_was_kept(on):
    c = on
    _ask(c, c.mid)
    assert _rows(c)
    assert _switch(c, False).status_code == 303
    assert _rows(c) == []
    assert "Geheimer" not in c.get("/mail?view=all").text


def test_admin_can_lock_it(on):
    c = on
    _ask(c, c.mid)
    _sign_in(c, 1)
    _enable(c)                                                       # allow_list_subjects off
    assert _rows(c) == []
    _sign_in(c, 2)
    page = c.get("/mail?view=all").text
    assert "Geheimer" not in page and 'data-subject="ask"' not in page
    r = _switch(c)
    assert r.status_code == 303 and "error" in r.headers["location"]
    assert _ask(c, c.mid).json() == {"subjects": {}, "later": []}
    assert "Das erlaubt der Admin zurzeit nicht." in c.get("/settings/encryption").text


def test_a_few_per_call_the_rest_later(on, monkeypatch):
    c = on
    monkeypatch.setattr(subjectsweb, "MAX_OPENED", 1)
    second = _store(c, pgp_mime(pgpcrypt.encrypt(INNER, [_key(c, 2).public_data]), mid="enc5"), 2)
    first = _ask(c, c.mid, second).json()
    assert first == {"subjects": {str(c.mid): "Geheimer Betreff"}, "later": [second]}
    assert _ask(c, c.mid, second).json() == {"subjects": {str(c.mid): "Geheimer Betreff", str(second): "Geheimer Betreff"},
                                             "later": []}


def test_a_box_of_another_ring_counts_as_missing(on):
    c = on
    _ask(c, c.mid)
    with c.app.state.factory() as s:
        subjects, known = keystore.sealed_subjects(s, 2, b"\x01" * 32, [c.mid])
    assert subjects == {} and known == set()
    with c.app.state.factory() as s:                                 # and a box does not move to another mail
        key = keystore.ring_key(s, 2, c.app.state.config.data_dir)
        with tenancy.system():
            row = s.get(SubjectBox, (2, c.mid))
            box = row.box
        assert keystore._open(key, box, keystore._subject_aad(2, c.mid)) == "Geheimer Betreff".encode()
        with pytest.raises(keystore.KeystoreError):
            keystore._open(key, box, keystore._subject_aad(2, c.mid + 1))


def test_bad_requests(on):
    c = on
    assert _ask(c).json() == {"subjects": {}, "later": []}
    assert c.post("/mail/subjects", headers=ORIGIN, json={"ids": ["x", -1, True, None]}).json() == {"subjects": {}, "later": []}
    assert c.post("/mail/subjects", headers=ORIGIN, json={"ids": "1"}).json() == {"subjects": {}, "later": []}


def test_settings_page_has_the_switch(on):
    c = on
    page = c.get("/settings/encryption").text
    assert 'action="/settings/encryption/list-subjects"' in page
    assert "Geschützte Betreffs in der Mailliste zeigen" in page
