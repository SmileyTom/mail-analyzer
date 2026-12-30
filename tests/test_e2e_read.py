"""Reading encrypted mail in the app (web/e2eview.py): decrypted on opening,
only for the recipient, never mixed with unencrypted parts, nothing loaded
from outside. Runs with the two users of test_multi_user (SQLite and, with
MA_TEST_PG_URL, Postgres with row-level security only)."""

from __future__ import annotations

import base64

import pytest
from sqlalchemy import select

from mailanalyzer import keystore, pgpcrypt, tenancy
from mailanalyzer.models import Message, UserKey, grant
from mailanalyzer.web.sanitize import frame_csp
from test_encryption_web import _drop_session_keys, _enable, _post, _security_unlocked, _sign_in  # noqa: F401
from test_multi_user import ORIGIN, PASSWORD, two  # noqa: F401

pytestmark = pytest.mark.real_access


def _key(c, uid: int) -> UserKey:
    with c.app.state.factory() as s:
        with tenancy.system():
            return s.scalars(select(UserKey).where(UserKey.owner_id == uid)).first()


def _secret(c, uid: int) -> bytes:
    """The secret key of a user (as the sending app would use it)."""
    from mailanalyzer.web import keysweb  # noqa: F401
    with c.app.state.factory() as s:
        key = keystore.ring_key(s, uid, c.app.state.config.data_dir)
        return keystore.secret_of(s, uid, key, _key(c, uid))


def _armor(data: bytes) -> bytes:
    return data if data.startswith(b"-----BEGIN") else b"-----BEGIN PGP MESSAGE-----\r\n\r\n" + \
        base64.encodebytes(data).replace(b"\n", b"\r\n") + b"-----END PGP MESSAGE-----\r\n"


def pgp_mime(ciphertext: bytes, subject: str = "...", mid: str = "enc1", extra_headers: str = "") -> bytes:
    return (f"From: Admin <box1@example.org>\r\nTo: box2@example.org\r\nSubject: {subject}\r\n"
            f"Message-ID: <{mid}@example.org>\r\nDate: Fri, 04 Dec 2026 10:00:00 +0000\r\n{extra_headers}"
            "MIME-Version: 1.0\r\n"
            'Content-Type: multipart/encrypted; protocol="application/pgp-encrypted"; boundary="b1"\r\n\r\n'
            "--b1\r\nContent-Type: application/pgp-encrypted\r\n\r\nVersion: 1\r\n\r\n"
            '--b1\r\nContent-Type: application/octet-stream; name="encrypted.asc"\r\n\r\n').encode() + \
        _armor(ciphertext) + b"\r\n--b1--\r\n"


INNER = ('Content-Type: multipart/mixed; boundary="i1"; protected-headers="v1"\r\n'
         "Subject: Geheimer Betreff\r\nFrom: Admin <box1@example.org>\r\n\r\n"
         "--i1\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
         '<p>Geheimer Text äöü <img src="https://tracker.example/x.png"></p>\r\n'
         '--i1\r\nContent-Type: application/octet-stream\r\nContent-Disposition: attachment; filename="plan.txt"\r\n'
         "\r\nGeheimer Anhang\r\n--i1--\r\n").encode()


def _store(c, raw: bytes, *uids: int) -> int:
    """A mail as the sync would store it, for the given users, analysed."""
    store = c.app.state.store
    with c.app.state.factory() as s:
        with tenancy.system():
            msg = Message(sha256=store.put(raw), size=len(raw), source="imap", subject="...",
                          from_addr="box1@example.org", to_addrs="box2@example.org", analysis_version=0,
                          message_id="<x>")
            s.add(msg)
            s.flush()
            for uid in uids:
                grant(s, uid, msg.id)
            mid = msg.id
        s.commit()
    c.app.state.runner.analyze_message(mid, full=True)
    return mid


@pytest.fixture
def setup(two):
    from test_analysis import FakeDns
    two.app.state.runner.dns = FakeDns({})
    _enable(two)
    _post(two, "/setup")                     # admin's keys
    _sign_in(two, 2)                         # anna's keys (made at sign-in)
    ciphertext = pgpcrypt.encrypt(INNER, [_key(two, 2).public_data], signer=_secret(two, 1))
    two.mid = _store(two, pgp_mime(ciphertext), 2)
    return two


def test_recipient_reads_it(setup):
    c = setup
    pane = c.get(f"/messages/{c.mid}/pane").text
    assert "Entschlüsselt – nur für dich" in pane
    assert "Geheimer Betreff" in pane                              # protected subject (RFC 9788)
    assert "Signiert vom Absender (Schlüssel bestätigt)" in pane  # admin's key from the app directory
    assert "Externe Inhalte laden" not in pane
    assert f"/messages/{c.mid}/parts/e" in pane and "plan.txt" in pane
    body = c.get(f"/messages/{c.mid}/body?remote=1")
    assert "Geheimer Text äöü" in body.text
    assert body.headers["content-security-policy"] == frame_csp(False)   # never loads the tracker
    part = next(p for p in pane.split('href="') if p.startswith(f"/messages/{c.mid}/parts/e"))
    r = c.get(part.split('"')[0])
    assert r.status_code == 200 and r.content.strip() == b"Geheimer Anhang"


def test_nothing_decrypted_is_stored(setup):
    c = setup
    c.get(f"/messages/{c.mid}/pane")
    with c.app.state.factory() as s:
        with tenancy.system():
            msg = s.get(Message, c.mid)
            stored = (msg.body_text or "") + (msg.snippet or "") + (msg.subject or "")
    assert "Geheim" not in stored


def test_locked_strict_ring_shows_unlock(setup):
    c = setup
    assert _post(c, "/mode", {"mode": "strict", "password": PASSWORD[2]}).status_code == 303
    _drop_session_keys(c)
    pane = c.get(f"/messages/{c.mid}/pane").text
    assert "Entsperre deine Schlüssel" in pane and "Geheimer" not in pane
    assert "Geheimer" not in c.get(f"/messages/{c.mid}/body").text
    assert c.get(f"/messages/{c.mid}/parts/e1.2").status_code == 404
    assert c.get(f"/messages/{c.mid}/preview/e1.2").status_code == 404
    _post(c, "/unlock", {"secret": PASSWORD[2]})
    assert "Geheimer Betreff" in c.get(f"/messages/{c.mid}/pane").text


def test_other_user_without_the_key(setup):
    c = setup
    with c.app.state.factory() as s:
        with tenancy.system():
            grant(s, 1, c.mid)
        s.commit()
    _sign_in(c, 1)
    pane = c.get(f"/messages/{c.mid}/pane").text
    assert "den du hier nicht hast" in pane and "Geheimer" not in pane
    assert c.get(f"/messages/{c.mid}/parts/e1.2").status_code == 404
    assert c.get(f"/messages/{c.mid}/preview/e1.2").status_code == 404


def test_tampered_or_unknown_signer(setup):
    c = setup
    stranger = pgpcrypt.generate("box1@example.org")
    ciphertext = pgpcrypt.encrypt(b"Content-Type: text/plain\r\n\r\nvon wem?\r\n", [_key(c, 2).public_data],
                                  signer=stranger.secret)
    mid = _store(c, pgp_mime(ciphertext, mid="enc2"), 2)
    pane = c.get(f"/messages/{mid}/pane").text
    assert "Entschlüsselt" in pane and "Signiert vom Absender" not in pane
    assert "Die Signatur passt nicht zum Inhalt" not in pane              # unknown, not invalid (C6)
    assert "von wem?" in c.get(f"/messages/{mid}/body").text


def test_signature_of_a_known_sender_that_does_not_verify(setup, monkeypatch):
    """SR7 C6: a known sender's signature inside the encryption that fails is shown as
    invalid, not as "not signed". (Sequoia cannot be made to write a wrong signature:
    its verification is replaced by a failing one that asked for the signer's key.)"""
    import pysequoia
    c = setup
    real = pysequoia.decrypt
    asked: list[str] = []

    def failing(data, decryptor, store=None):
        if store is None:
            return real(data, decryptor=decryptor)
        real(data, decryptor=decryptor, store=lambda ids: asked.extend(str(i) for i in ids) or store(ids))
        raise RuntimeError("Signature verification failed: no valid signatures found.")

    monkeypatch.setattr(pysequoia, "decrypt", failing)
    pane = c.get(f"/messages/{c.mid}/pane").text
    assert asked and "Die Signatur passt nicht zum Inhalt" in pane and "Nicht signiert" not in pane
    assert "Geheimer Text" in c.get(f"/messages/{c.mid}/body").text


def test_unsigned_and_inline(setup):
    c = setup
    armored = pgpcrypt.encrypt("Nur Text, ganz geheim.\n".encode(), [_key(c, 2).public_data])
    raw = (b"From: box1@example.org\r\nTo: box2@example.org\r\nSubject: inline\r\nMessage-ID: <in1@x>\r\n"
           b"Content-Type: text/plain; charset=us-ascii\r\n\r\n" + armored + b"\r\n")
    mid = _store(c, raw, 2)
    assert "ganz geheim" in c.get(f"/messages/{mid}/body").text
    assert "Nicht signiert" in c.get(f"/messages/{mid}/pane").text
    # text around the PGP block (e.g. a list footer): not decrypted, nothing mixed
    raw2 = raw.replace(b"\r\n\r\n-----BEGIN", b"\r\n\r\nHallo, hier der Text:\r\n-----BEGIN").replace(
        b"<in1@x>", b"<in2@x>")
    mid2 = _store(c, raw2, 2)
    pane = c.get(f"/messages/{mid2}/pane").text
    assert "nicht entschlüsselt" in pane
    assert "ganz geheim" not in c.get(f"/messages/{mid2}/body").text


def test_efail_layout_never_mixes(setup):
    """An encrypted part between attacker HTML: only the encrypted part is shown, or nothing."""
    c = setup
    armored = pgpcrypt.encrypt(b"Content-Type: text/plain\r\n\r\nGEHEIM\r\n", [_key(c, 2).public_data])
    raw = (b"From: box1@example.org\r\nTo: box2@example.org\r\nSubject: x\r\nMessage-ID: <ef@x>\r\n"
           b'MIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary="m"\r\n\r\n'
           b'--m\r\nContent-Type: text/html\r\n\r\n<img src="https://evil.example/?\r\n'
           b'--m\r\nContent-Type: text/plain\r\n\r\n' + armored + b"\r\n"
           b'--m\r\nContent-Type: text/html\r\n\r\n">\r\n--m--\r\n')
    mid = _store(c, raw, 2)
    body = c.get(f"/messages/{mid}/body?remote=1")
    assert "evil.example" not in body.text or "GEHEIM" not in body.text
    pane = c.get(f"/messages/{mid}/pane").text
    assert "Entschlüsselt" not in pane


def test_encryption_switched_off(setup):
    c = setup
    _sign_in(c, 1)
    _post(c, "/policy", {})
    _sign_in(c, 2)
    pane = c.get(f"/messages/{c.mid}/pane").text
    assert "nicht eingeschaltet" in pane and "Geheimer" not in pane


def test_simple_view_shows_it_plainly(setup):
    c = setup
    c.post("/settings", headers=ORIGIN, data={"layout": "three_column", "theme": "system", "density": "compact",
                                              "page_size": "50", "view": "simple"})
    pane = c.get(f"/messages/{c.mid}/pane").text
    assert "Entschlüsselt – nur für dich" in pane and "Geheimer Betreff" in pane


# ------------------------------------------------------------ stored decrypted text (admin setting)
def _dec_rows(c) -> list:
    from mailanalyzer.models import DecryptedText
    with c.app.state.factory() as s:
        with tenancy.system():
            return [(r.owner_id, r.message_id, r.subject) for r in s.scalars(select(DecryptedText))]


def test_not_stored_by_default(setup):
    c = setup
    c.get(f"/messages/{c.mid}/pane")
    assert _dec_rows(c) == []
    assert "Geheimer Betreff" not in c.get("/mail?view=all&q=Geheimer").text


def _allow_storing(c, **extra) -> None:
    _sign_in(c, 1)
    _enable(c, keep_plaintext="on", **extra)
    _sign_in(c, 2)


def test_stored_for_search_and_list(setup):
    c = setup
    _allow_storing(c)
    c.get(f"/messages/{c.mid}/pane")
    assert _dec_rows(c) == [(2, c.mid, "Geheimer Betreff")]
    page = c.get("/mail?view=all&q=Geheimer").text                    # word only in the decrypted text
    assert f'data-id="{c.mid}"' in page and "Geheimer</mark> Betreff" in page
    assert 'class="ic c-lock"' in c.get("/mail?view=all").text and "Geheimer Betreff" in c.get("/mail?view=all").text
    # the other user never finds it (row-level security / filter)
    with c.app.state.factory() as s:
        with tenancy.system():
            grant(s, 1, c.mid)
        s.commit()
    _sign_in(c, 1)
    assert f'data-id="{c.mid}"' not in c.get("/mail?view=all&q=Geheimer").text
    _sign_in(c, 2)
    # strict protection: nothing readable at rest
    _post(c, "/mode", {"mode": "strict", "password": PASSWORD[2]})
    assert _dec_rows(c) == []
    c.get(f"/messages/{c.mid}/pane")
    assert _dec_rows(c) == []


def test_switching_off_removes_stored_text(setup):
    c = setup
    _allow_storing(c)
    c.get(f"/messages/{c.mid}/pane")
    assert _dec_rows(c)
    _sign_in(c, 1)
    _enable(c)                                                # keep_plaintext off again
    assert _dec_rows(c) == []


def test_ai_reads_decrypted_text_only_when_allowed(setup):
    from mailanalyzer.mcptools import Tools
    c = setup
    _allow_storing(c)
    c.get(f"/messages/{c.mid}/pane")

    def body() -> dict:
        with tenancy.as_user(2):
            tools = Tools(c.app.state.factory, c.app.state.config, c.app.state.store, "body")
            return tools.get_message(c.mid, include_body=True), tools.search_messages("Geheimer")

    msg, found = body()
    assert "Geheim" not in msg["body_text"] and not found["messages"]
    _sign_in(c, 1)
    _enable(c, keep_plaintext="on", ai_may_read="on")
    msg, found = body()
    assert "Geheimer Text" in msg["body_text"] and msg.get("decrypted")
    assert [m["id"] for m in found["messages"]] == [c.mid]


def test_app_only_notice_and_putting_it_away(setup):
    """Review 7, A5: a quiet line on encrypted mail only; "do not show again" and back on."""
    c = setup
    pane = c.get(f"/messages/{c.mid}/pane").text
    assert "oder in einem Mailprogramm mit OpenPGP" in pane and "hint-hide" in pane
    r = c.post("/settings/encryption/hint", headers=ORIGIN, json={"hide": True})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert "hint-hide" not in c.get(f"/messages/{c.mid}/pane").text
    page = c.get("/settings", params={"tab": "display"}).text
    assert 'action="/settings/encryption/hint"' in page and "Hinweis bei verschlüsselten Mails" in page
    r = c.post("/settings/encryption/hint", headers={**ORIGIN, "Accept": "application/json"}, data={"app_only": "on"})
    assert r.json() == {"ok": True}
    assert "hint-hide" in c.get(f"/messages/{c.mid}/pane").text
    # an unencrypted mail never shows it
    plain = _store(c, b"From: box1@example.org\r\nTo: box2@example.org\r\nSubject: Hallo\r\n"
                      b"Message-ID: <plain1@example.org>\r\n\r\nHallo\r\n", 2)
    assert "hint-hide" not in c.get(f"/messages/{plain}/pane").text
