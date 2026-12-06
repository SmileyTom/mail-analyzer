"""Domain review 1.9, package 7: end-to-end encryption.

K41 (SEIPDv2: who can write, where you can read), K42 (the "readable in the
app" notice only where the app can read the mail), K43 (a compressed signed
OpenPGP message is not encrypted), K44 (signed by an unknown key is not "not
signed"), K45 (a fingerprint the user confirmed counts in the display), K46
(protected subject and headers only count with a valid signature), K47 (the
signature explanation only where there is a signature), K48/K49 (help texts).
"""
from __future__ import annotations

import bz2
import struct
import zlib
from pathlib import Path

import pytest

import mailanalyzer
from mailanalyzer import keystore, pgp, pgpcrypt, tenancy
from mailanalyzer.analysis import analyze_raw
from mailanalyzer.i18n import analysis
from mailanalyzer.models import Message, PeerKey, grant, utcnow

import e2e_samples as S
from test_analysis import FakeDns
from test_e2e_read import _key, pgp_mime, setup  # noqa: F401
from test_encryption_web import _security_unlocked, _sign_in  # noqa: F401
from test_multi_user import ORIGIN, two  # noqa: F401

pytestmark = pytest.mark.real_access

SRC = Path(mailanalyzer.__file__).parent
TEXT = b"Treffen um 10 Uhr.\r\n- Alice\r\n"


def _e2e(raw: bytes):
    res, _ = analyze_raw(raw, FakeDns({}), ["received", "e2e"], [], now=S.NOW, arrived_at=S.NOW)
    return res["e2e"]


def _signed_packets(key: S.PgpKey) -> bytes:
    lit = S.packet(11, b"b" + b"\x00" + struct.pack(">I", 1_750_000_000) + TEXT)
    ops = S.packet(4, bytes([3, 0x00, 8, 22]) + key.fpr[-8:] + b"\x01")
    return ops + lit + key.sign(TEXT)


def _inline(data: bytes, key: S.PgpKey) -> bytes:
    body = S.armor("MESSAGE", data).replace(b"\n", b"\r\n")
    return S.mail({**S.BASE, "Content-Type": "text/plain; charset=utf-8", "Autocrypt": S.autocrypt_header(key)},
                  body)


def _store(c, raw: bytes, from_addr: str, *uids: int) -> int:
    store = c.app.state.store
    with c.app.state.factory() as s:
        with tenancy.system():
            msg = Message(sha256=store.put(raw), size=len(raw), source="imap", subject="Hallo",
                          from_addr=from_addr, to_addrs="box2@example.org", analysis_version=0,
                          message_id=f"<{len(raw)}-{from_addr}>")
            s.add(msg)
            s.flush()
            for uid in uids:
                grant(s, uid, msg.id)
            mid = msg.id
        s.commit()
    c.app.state.runner.analyze_message(mid, full=True)
    return mid


def _confirm(c, uid: int, address: str, fingerprint: str) -> None:
    with c.app.state.factory() as s:
        keystore.save_user_prefs(s, uid, confirmed={address: fingerprint.lower()})
        s.commit()


# ------------------------------------------------------------------ K43
@pytest.mark.parametrize("algo,pack", [(1, lambda d: (lambda c: c.compress(d) + c.flush())(
    zlib.compressobj(9, zlib.DEFLATED, -15))), (2, zlib.compress), (3, bz2.compress)])
def test_compressed_signed_message_is_signed_not_encrypted(algo, pack):
    key = S.PgpKey()
    data = S.packet(8, bytes([algo]) + pack(_signed_packets(key)))
    info = pgp.describe_message(data)
    assert len(info.signatures) == 1 and info.literal == TEXT and not info.compressed
    r = _e2e(_inline(data, key))
    assert r.data["encrypted"] is False and r.data["signed"] is True
    assert [i["what"] for i in r.data["items"]] == ["signed"]
    assert r.data["items"][0]["signature"]["status"] == "valid"


def test_unreadable_compressed_message_is_never_encrypted():
    key = S.PgpKey()
    data = S.packet(8, b"\x09" + _signed_packets(key))          # unknown compression algorithm
    r = _e2e(_inline(data, key))
    assert r.data["encrypted"] is False and r.data["signed"] is False
    assert r.data["items"][0]["what"] == "plain"
    assert r.summary == "OpenPGP, ohne Verschlüsselung"
    assert analysis(r.summary, "en") == "OpenPGP, without encryption"
    assert analysis(r.data["items"][0]["error"], "en") == "content and signature cannot be checked"


def test_compression_bomb_stays_a_broken_packet():
    body = b"\x02" + zlib.compress(b"\0" * (pgp.MAX_INPUT + 1024))
    assert pgp.decompress(body) is None
    assert pgp.describe_message(S.packet(8, body)).compressed


# ------------------------------------------------------------------ K44 / K45 (decrypted)
def test_signed_by_an_unknown_key_after_decryption(setup):
    c = setup
    stranger = pgpcrypt.generate("eve@extern.example")
    ct = pgpcrypt.encrypt(b"Content-Type: text/plain\r\n\r\nvon Eve\r\n", [_key(c, 2).public_data],
                          signer=stranger.secret)
    raw = pgp_mime(ct, mid="eve1").replace(b"From: Admin <box1@example.org>", b"From: Eve <eve@extern.example>")
    mid = _store(c, raw, "eve@extern.example", 2)
    pane = c.get(f"/messages/{mid}/pane").text
    assert "Signiert mit einem unbekannten Schlüssel" in pane and "Nicht signiert" not in pane
    # K45: the user compared the fingerprint of the key from the keyserver
    fpr = pgpcrypt.info(stranger.public).fingerprint
    with c.app.state.factory() as s:
        with tenancy.system():
            s.add(PeerKey(address="eve@extern.example", source="keyserver", status="ok", fingerprint=fpr.lower(),
                          key_data=stranger.public, first_seen_at=utcnow(), fetched_at=utcnow()))
        s.commit()
    _confirm(c, 2, "eve@extern.example", fpr)
    pane = c.get(f"/messages/{mid}/pane").text
    assert "Signiert vom Absender (Schlüssel von dir bestätigt)" in pane
    assert "unbekannten Schlüssel" not in pane


def test_unsigned_mail_stays_not_signed(setup):
    c = setup
    ct = pgpcrypt.encrypt(b"Content-Type: text/plain\r\n\r\nohne Signatur\r\n", [_key(c, 2).public_data])
    mid = _store(c, pgp_mime(ct, mid="nosig"), "box1@example.org", 2)
    pane = c.get(f"/messages/{mid}/pane").text
    assert "Nicht signiert" in pane and "unbekannten Schlüssel" not in pane
    # K47: no signature, no explanation of one
    crypto = c.get(f"/messages/{mid}/pane?tab=crypto").text
    assert "Eine gültige Signatur bestätigt" not in crypto


# ------------------------------------------------------------------ K42
def test_app_only_notice_only_where_the_app_can_read_it(setup):
    c = setup
    assert "nicht jedes Mailprogramm kann sie anzeigen" in c.get(f"/messages/{c.mid}/pane").text
    with c.app.state.factory() as s:
        with tenancy.system():
            grant(s, 1, c.mid)
        s.commit()
    _sign_in(c, 1)                       # the admin: encrypted to anna's key, not to theirs
    pane = c.get(f"/messages/{c.mid}/pane").text
    assert "den du hier nicht hast" in pane and "nicht jedes Mailprogramm kann sie anzeigen" not in pane


# ------------------------------------------------------------------ K45 (signed only) / K46
def test_seal_counts_the_fingerprint_the_user_confirmed(setup):
    c = setup
    key = S.PgpKey()
    mid = _store(c, S.pgp_mime_signed(key), S.SENDER, 2)
    pane = c.get(f"/messages/{mid}/pane").text
    assert "signiert, nicht bestätigt" in pane
    _confirm(c, 2, S.SENDER, key.fpr.hex())
    pane = c.get(f"/messages/{mid}/pane").text
    assert "signiert, nicht bestätigt" not in pane and "den Schlüssel hast du mit dem Absender abgeglichen" in pane


def test_protected_subject_counts_only_with_a_valid_signature(setup):
    c = setup
    key = S.PgpKey()
    inner = '; hp="clear"\r\nSubject: =?utf-8?q?Echter_Betreff_=C3=A4?='
    mid = _store(c, S.pgp_mime_signed(key, inner_headers=inner), S.SENDER, 2)
    r = c.get(f"/messages/{mid}/pane").text
    assert "<h1>Echter Betreff ä" in r                             # valid signature: the signed subject
    crypto = c.get(f"/messages/{mid}/pane?tab=crypto").text
    assert "Der geschützte Betreff „Echter Betreff ä“ weicht vom sichtbaren ab" in crypto
    assert "Kopfzeilen geschützt – im signierten Teil stehen zusätzlich: Betreff." in crypto
    bad = _store(c, S.pgp_mime_signed(key, inner_headers=inner, tamper=True, **{"Message-ID": "<t@x>"}),
                 S.SENDER, 2)
    r = c.get(f"/messages/{bad}/pane").text
    assert "<h1>Echter Betreff" not in r
    crypto = c.get(f"/messages/{bad}/pane?tab=crypto").text
    assert "Im signierten Teil stehen zusätzlich Kopfzeilen (Betreff)" in crypto
    assert "Kopfzeilen geschützt" not in crypto


# ------------------------------------------------------------------ K41 / K48 / K49
def test_help_and_settings_name_the_right_direction():
    page = (SRC / "web/templates/encryption.html").read_text(encoding="utf-8")
    assert "leer oder gar nicht an" not in page and "alle anderen schreiben dir wie gewohnt" in page
    for lang in ("de", "en"):
        text = (SRC / f"help/{lang}/encryption.md").read_text(encoding="utf-8")
        assert "GnuPG ab 2.5" not in text and "GnuPG 2.5 and later" not in text
        assert "Mailvelope" not in text and "Entwurf)" not in text and "draft)" not in text
        assert "RFC 9980" in text
