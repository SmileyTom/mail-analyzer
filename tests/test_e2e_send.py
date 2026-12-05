"""Sending with OpenPGP (cryptosend.py, compose): encrypted to every recipient
and to oneself, signed, protected subject, Autocrypt header; never silently
in plain text when "encrypted" was chosen. Runs with the two users of
test_multi_user (SQLite and, with MA_TEST_PG_URL, Postgres with row-level
security only)."""

from __future__ import annotations

import re
from email import message_from_bytes, policy

import pytest
from sqlalchemy import func, select

from mailanalyzer import cryptosend, keystore, pgpcrypt, tenancy
from mailanalyzer.config import AccountConfig, AppConfig
from mailanalyzer.models import Draft, Message, Outgoing
from test_compose import compose_url
from test_e2e_read import INNER, _key, _secret, _store, pgp_mime
from test_encryption_web import _drop_session_keys, _enable, _post, _security_unlocked, _sign_in  # noqa: F401
from test_multi_user import ORIGIN, PASSWORD, two  # noqa: F401

pytestmark = pytest.mark.real_access


@pytest.fixture
def send(two):
    from mailanalyzer.outbox import Outbox
    from test_analysis import FakeDns
    app = two.app
    app.state.runner.dns = FakeDns({})
    old = app.state.config
    app.state.config = AppConfig(data_dir=old.data_dir, compose={"enabled": True}, accounts=[
        AccountConfig(id=f"box{u}", host="127.0.0.1", username=f"box{u}@example.org", password_env="BOX_PW",
                      mode="read_write", owner_id=u, send={"enabled": True, "smtp": {"host": "127.0.0.1"}})
        for u in (1, 2)])
    old_file, app.state.live.file_cfg = app.state.live.file_cfg, app.state.config   # survives a settings change
    app.state.outbox = Outbox(app.state.config, app.state.factory, app.state.store, pool=None)
    _enable(two, protect_subject="on")
    _post(two, "/setup")                     # admin's keys
    _sign_in(two, 2)                         # anna's keys (made at sign-in)
    _sign_in(two, 1)
    yield two
    del app.state.outbox
    app.state.config, app.state.live.file_cfg = old, old_file


def _draft(c, to="box2@example.org", subject="Geheimer Betreff", body="Geheimer Text\n", **extra) -> tuple[int, dict]:
    r = c.get(compose_url(c), follow_redirects=False)
    assert r.status_code == 303, r.text
    draft_id = int(r.headers["location"].rsplit("/", 1)[1])
    uid = 1 if "box1" in c.get("/compose/" + str(draft_id)).text else 2
    fields = {"identity": f"box{uid}|box{uid}@example.org", "to": to, "cc": "", "bcc": "",
              "subject": subject, "body": body, "confirm": True, **extra}
    return draft_id, fields


def _crypto(c, draft_id: int, fields: dict) -> dict:
    r = c.post(f"/compose/{draft_id}/crypto", headers=ORIGIN, json=fields)
    assert r.status_code == 200, r.text
    return r.json()


def _sent(c, outgoing_id: int) -> bytes:
    with c.app.state.factory() as s:
        with tenancy.system():
            row = s.get(Outgoing, outgoing_id)
            return c.app.state.store.get(s.get(Message, row.message_id).sha256)


def _queued(c) -> int:
    with c.app.state.factory() as s:
        with tenancy.system():
            return s.scalar(select(func.count(Outgoing.id)))


def test_compose_shows_what_will_happen(send):
    c = send
    draft_id, fields = _draft(c)
    page = c.get(f"/compose/{draft_id}").text
    assert 'id="crypto-state"' in page or "crypto-row" in page
    j = _crypto(c, draft_id, fields)
    assert j["enabled"] and j["action"] == "encrypt" and j["possible"]
    assert j["sources"] == {"box2@example.org": "app"} and not j["locked"]
    j = _crypto(c, draft_id, {**fields, "to": "box2@example.org, fremd@example.net"})
    assert j["action"] == "plain" and j["missing"] == ["fremd@example.net"] and "Schlüssel" in j["reason"]
    j = _crypto(c, draft_id, {**fields, "bcc": "box2@example.org", "to": "box1@example.org"})
    assert j["action"] == "plain" and "Blindkopie" in j["reason"]   # key ids would reveal the Bcc
    j = _crypto(c, draft_id, {**fields, "crypto": "off"})
    assert j["action"] == "plain" and j["mode"] == "off"
    with c.app.state.factory() as s:
        with tenancy.system():
            assert s.get(Draft, draft_id).crypto == "off"         # the choice is kept with the draft
    j = _crypto(c, draft_id, {**fields, "crypto": "erfunden"})
    assert j["mode"] == "auto"


def test_encrypted_mail_is_readable_by_recipient_and_sender(send):
    c = send
    draft_id, fields = _draft(c)
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields)
    assert r.status_code == 200, r.text
    raw = _sent(c, r.json()["outgoing_id"])
    assert b"Geheim" not in raw                                   # neither subject nor text on the way
    outer = message_from_bytes(raw, policy=policy.default)
    assert outer.get_content_type() == "multipart/encrypted"
    assert outer["Subject"] == "[...]" and outer["To"] == "box2@example.org"
    assert outer["Autocrypt"].startswith("addr=box1@example.org; prefer-encrypt=mutual; keydata=")
    armored = re.search(rb"-----BEGIN PGP MESSAGE-----.*?-----END PGP MESSAGE-----", raw, re.S).group(0)
    for uid in (2, 1):                                            # the recipient and the own copy in "Sent"
        dec = pgpcrypt.decrypt(armored, _secret(c, uid), verify_with=[_key(c, 1).public_data])
        assert dec.signers == (_key(c, 1).fingerprint,)
        assert b"Subject: Geheimer Betreff" in dec.data and b"Geheimer Text" in dec.data
        assert b'protected-headers="v1"' in dec.data and b'hp="cipher"' in dec.data
    # the outbox keeps the placeholder, not the protected subject (SR7 C3), and lists say so (D2)
    out_id = r.json()["outgoing_id"]
    with c.app.state.factory() as s:
        with tenancy.system():
            assert s.get(Outgoing, out_id).subject == cryptosend.HIDDEN_SUBJECT
    for page in ("/mail?view=outbox", f"/mail?view=outbox&out={out_id}"):
        text = c.get(page).text
        assert "Verschlüsselter Betreff" in text and "Geheimer Betreff" not in text
    # the app itself reads it as anna: decrypted, protected subject, confirmed signature
    _sign_in(c, 2)
    mid = _store(c, b"Received: by mx.example.org\r\n" + raw, 2)      # as delivered to anna
    pane = c.get(f"/messages/{mid}/pane").text
    assert "Entschlüsselt – nur für dich" in pane and "Geheimer Betreff" in pane
    assert "Signiert vom Absender (Schlüssel bestätigt)" in pane
    assert "Verschlüsselter Betreff" in c.get("/mail?view=all").text   # the list, without a stored subject


def test_subject_stays_visible_when_the_admin_says_so(send):
    c = send
    _enable(c)                                                     # protect_subject off
    draft_id, fields = _draft(c)
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields)
    raw = _sent(c, r.json()["outgoing_id"])
    assert message_from_bytes(raw, policy=policy.default)["Subject"] == "Geheimer Betreff"
    assert b"Geheimer Text" not in raw
    with c.app.state.factory() as s:
        with tenancy.system():
            assert s.get(Outgoing, r.json()["outgoing_id"]).subject == "Geheimer Betreff"


def test_encrypt_chosen_but_key_missing_is_not_sent(send):
    c = send
    draft_id, fields = _draft(c, to="fremd@example.net")
    before = _queued(c)
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json={**fields, "crypto": "encrypt"})
    assert r.status_code == 400 and "fremd@example.net" in r.json()["error"]
    assert _queued(c) == before
    # in the automatic mode the mail goes out readable (with the own key along)
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json={**fields, "crypto": "auto"})
    assert r.status_code == 200
    raw = _sent(c, r.json()["outgoing_id"])
    assert b"Geheimer Text" in raw and b"Autocrypt: addr=box1@example.org" in raw


def test_bcc_is_never_encrypted_automatically_nor_written_inside(send):
    c = send
    draft_id, fields = _draft(c, to="box2@example.org", bcc="box1@example.org")
    fields["bcc"] = "box1@example.org"
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields)
    raw = _sent(c, r.json()["outgoing_id"])
    assert b"multipart/encrypted" not in raw
    draft_id, fields = _draft(c)
    fields["bcc"] = "box1@example.org"
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json={**fields, "crypto": "encrypt"})
    raw = _sent(c, r.json()["outgoing_id"])
    armored = re.search(rb"-----BEGIN PGP MESSAGE-----.*?-----END PGP MESSAGE-----", raw, re.S).group(0)
    inner = pgpcrypt.decrypt(armored, _secret(c, 2)).data
    assert b"Bcc" not in inner and b"Geheimer Text" in inner


def test_locked_keys_ask_to_unlock(send):
    c = send
    assert _post(c, "/mode", {"mode": "strict", "password": PASSWORD[1]}).status_code == 303
    _drop_session_keys(c)
    draft_id, fields = _draft(c)
    before = _queued(c)
    assert _crypto(c, draft_id, fields)["locked"]
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields)
    assert r.status_code == 409 and r.json()["unlock"] == "/settings/encryption#unlock"
    assert _queued(c) == before
    _post(c, "/unlock", {"secret": PASSWORD[1]})
    assert c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields).status_code == 200


def test_signed_only(send):
    c = send
    draft_id, fields = _draft(c, to="fremd@example.net")
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json={**fields, "crypto": "sign"})
    assert r.status_code == 200, r.text
    raw = _sent(c, r.json()["outgoing_id"])
    outer = message_from_bytes(raw, policy=policy.default)
    assert outer.get_content_type() == "multipart/signed" and outer["Subject"] == "Geheimer Betreff"
    boundary = outer.get_param("boundary").encode()
    signed = raw.split(b"--" + boundary + b"\r\n")[1].rsplit(b"\r\n", 1)[0]
    sig = re.search(rb"-----BEGIN PGP SIGNATURE-----.*?-----END PGP SIGNATURE-----", raw, re.S).group(0)
    assert pgpcrypt.verify_detached(signed, sig, [_key(c, 1).public_data]) == (_key(c, 1).fingerprint,)
    assert pgpcrypt.verify_detached(signed.replace(b"Geheimer", b"Anderer"), sig, [_key(c, 1).public_data]) == ()


def test_off_and_disabled_send_plain(send):
    c = send
    draft_id, fields = _draft(c)
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json={**fields, "crypto": "off"})
    assert b"Geheimer Text" in _sent(c, r.json()["outgoing_id"])
    # the stored copy is the user's own: no delivery checks, no red light (SR7 C8)
    with c.app.state.factory() as s:
        with tenancy.system():
            mid = s.get(Outgoing, r.json()["outgoing_id"]).message_id
            assert s.get(Message, mid).own_sent
    c.app.state.runner.analyze_message(mid, full=True)
    pane = c.get(f"/messages/{mid}/pane").text
    assert "Deine eigene gesendete Mail" in pane and "s-fail" not in pane
    _post(c, "/policy", {})                                        # encryption off for the installation
    draft_id, fields = _draft(c)
    assert not _crypto(c, draft_id, fields)["enabled"]
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json={**fields, "crypto": "encrypt"})
    raw = _sent(c, r.json()["outgoing_id"])
    assert b"Geheimer Text" in raw and b"Autocrypt" not in raw


def test_answer_to_encrypted_mail_stays_encrypted(send):
    c = send
    ciphertext = pgpcrypt.encrypt(INNER, [_key(c, 2).public_data], signer=_secret(c, 1))
    _sign_in(c, 2)
    mid = _store(c, pgp_mime(ciphertext), 2)
    r = c.get(compose_url(c, f"reply={mid}"), follow_redirects=False)
    assert r.status_code == 303
    draft_id = int(r.headers["location"].rsplit("/", 1)[1])
    with c.app.state.factory() as s:
        with tenancy.system():
            d = s.get(Draft, draft_id)
            assert d.crypto == "encrypt" and "Geheimer Text" in (d.body + (d.body_html or ""))
            assert d.subject == "Re: Geheimer Betreff"


def _dkim_result(c, message_id: int, pass_domains: list[str]) -> None:
    """The message passed DKIM for these domains (DMARC failed)."""
    from mailanalyzer.models import AnalysisResult
    with c.app.state.factory() as s:
        with tenancy.system():
            msg = s.get(Message, message_id)
            msg.auth_dkim, msg.auth_dmarc = "pass", "fail"
            s.add(AnalysisResult(message_id=message_id, module="dkim", module_version=1, status="pass",
                                 summary="", result={"pass_domains": pass_domains}))
        s.commit()


def test_learned_key_only_from_authenticated_mail(send):
    c = send
    stranger = pgpcrypt.generate("fremd@example.net")
    header = cryptosend.autocrypt_header("fremd@example.net", stranger.public, True).decode()
    raw = (f"From: fremd@example.net\r\nTo: box1@example.org\r\nSubject: Hallo\r\n{header}\r\n"
           "Message-ID: <ac1@example.net>\r\n\r\nHallo\r\n").encode()
    store = c.app.state.store
    with c.app.state.factory() as s:
        with tenancy.system():
            msg = Message(sha256=store.put(raw), size=len(raw), source="imap", subject="Hallo",
                          from_addr="fremd@example.net", to_addrs="box1@example.org", analysis_version=0,
                          auth_dkim="fail", auth_dmarc="fail")
            s.add(msg)
            s.flush()
            from mailanalyzer.models import grant
            grant(s, 1, msg.id)
            mid = msg.id
        s.commit()
    with tenancy.as_user(1), c.app.state.factory() as s:
        assert cryptosend.find_keys(s, store, ["fremd@example.net"])["fremd@example.net"] is None
    # a valid DKIM signature of another domain proves nothing about the From address (SR7 C2)
    _dkim_result(c, mid, ["attacker.example"])
    with tenancy.as_user(1), c.app.state.factory() as s:
        assert cryptosend.find_keys(s, store, ["fremd@example.net"])["fremd@example.net"] is None
    _dkim_result(c, mid, ["mail.example.net"])          # aligned (relaxed): the sender's own domain
    with tenancy.as_user(1), c.app.state.factory() as s:
        found = cryptosend.find_keys(s, store, ["Fremd@Example.NET"])["fremd@example.net"]
        assert found.source == "autocrypt" and found.fingerprint == stranger.fingerprint and found.prefer_encrypt
    draft_id, fields = _draft(c, to="fremd@example.net")
    j = _crypto(c, draft_id, fields)
    assert j["action"] == "encrypt" and j["sources"] == {"fremd@example.net": "autocrypt"}
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields)
    raw = _sent(c, r.json()["outgoing_id"])
    armored = re.search(rb"-----BEGIN PGP MESSAGE-----.*?-----END PGP MESSAGE-----", raw, re.S).group(0)
    assert b"Geheimer Text" in pgpcrypt.decrypt(armored, stranger.secret).data


def test_learned_key_with_dmarc_pass(send):
    c = send
    other = pgpcrypt.generate("partner@example.com")
    header = cryptosend.autocrypt_header("partner@example.com", other.public, False).decode()
    raw = (f"From: partner@example.com\r\nTo: box1@example.org\r\nSubject: Hi\r\n{header}\r\n"
           "Message-ID: <ac2@example.com>\r\n\r\nHi\r\n").encode()
    store = c.app.state.store
    with c.app.state.factory() as s:
        with tenancy.system():
            msg = Message(sha256=store.put(raw), size=len(raw), source="imap", subject="Hi",
                          from_addr="partner@example.com", to_addrs="box1@example.org", analysis_version=0,
                          auth_dkim="none", auth_dmarc="pass")
            s.add(msg)
            s.flush()
            from mailanalyzer.models import grant
            grant(s, 1, msg.id)
        s.commit()
    with tenancy.as_user(1), c.app.state.factory() as s:
        found = cryptosend.find_keys(s, store, ["partner@example.com"])["partner@example.com"]
        assert found is not None and found.fingerprint == other.fingerprint


def test_learned_key_from_an_attached_key(send):
    """R7-B8: a key attached to an authenticated mail (Proton, Mailvelope) is used like
    an Autocrypt key; two different attached keys for the address: none of them."""
    c = send
    other = pgpcrypt.generate("partner@example.com")
    second = pgpcrypt.generate("partner@example.com")

    def mail_with(*keys: bytes, mid: str) -> bytes:
        parts = "".join("--m\r\nContent-Type: application/pgp-keys\r\n\r\n" + pgpcrypt.armor_public(k) + "\r\n"
                        for k in keys)
        return ("From: partner@example.com\r\nTo: box1@example.org\r\nSubject: Hi\r\n"
                f"Message-ID: <{mid}@example.com>\r\nDate: Fri, 04 Dec 2026 10:00:00 +0000\r\n"
                'Content-Type: multipart/mixed; boundary="m"\r\n\r\n--m\r\nContent-Type: text/plain\r\n\r\nHi\r\n'
                f"{parts}--m--\r\n").encode()

    store = c.app.state.store
    raw = mail_with(other.public, mid="att1")
    with c.app.state.factory() as s:
        with tenancy.system():
            msg = Message(sha256=store.put(raw), size=len(raw), source="imap", subject="Hi",
                          from_addr="partner@example.com", to_addrs="box1@example.org", analysis_version=0,
                          auth_dkim="none", auth_dmarc="pass")
            s.add(msg)
            s.flush()
            from mailanalyzer.models import grant
            grant(s, 1, msg.id)
            mid = msg.id
        s.commit()
    with tenancy.as_user(1), c.app.state.factory() as s:
        found = cryptosend.find_keys(s, store, ["partner@example.com"])["partner@example.com"]
    assert found is not None and found.source == "attached" and found.auto_ok
    assert found.fingerprint == other.fingerprint
    raw2 = mail_with(other.public, second.public, mid="att2")
    with c.app.state.factory() as s:
        with tenancy.system():
            m = s.get(Message, mid)
            m.sha256 = store.put(raw2)
        s.commit()
    with tenancy.as_user(1), c.app.state.factory() as s:
        assert cryptosend.find_keys(s, store, ["partner@example.com"])["partner@example.com"] is None


def test_revoked_or_foreign_users_keys(send):
    c = send
    with tenancy.as_user(1), c.app.state.factory() as s:
        own = cryptosend.own_key(s, 1, "box1@example.org")
        assert own is not None and cryptosend.own_key(s, 1, "box2@example.org") is None
        assert keystore.norm_address(" Box2@Example.org ") == "box2@example.org"
