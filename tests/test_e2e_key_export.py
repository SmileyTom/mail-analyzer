"""Export of the own private keys (Review 7, A2): protected with a passphrase the
user chooses, only after the security factor, only if the admin allows it."""

from __future__ import annotations

import re

import pytest
from cryptography.hazmat.primitives.serialization import pkcs12

from mailanalyzer import keystore, pgpcrypt, pgpprotect, smimecrypt
from test_e2e_import import _error, _import, _keys, _p12
from test_e2e_send import send  # noqa: F401
from test_encryption_web import PAGE, _enable, _security_unlocked, _sign_in  # noqa: F401
from test_multi_user import ORIGIN, PASSWORD, two  # noqa: F401

pytestmark = pytest.mark.real_access
PW = "korrekt Pferd Batterie"


def _export(c, key_id: int, passphrase: str = PW, again: str | None = None, headers: dict | None = None):
    return c.post(f"{PAGE}/keys/{key_id}/export", headers=headers or ORIGIN, follow_redirects=False,
                  data={"passphrase": passphrase, "again": passphrase if again is None else again})


def _own_pgp(c, uid: int = 1):
    return next(k for k in _keys(c, uid, "pgp") if k.revoked_at is None)


def test_export_openpgp_key_with_passphrase(send):
    c = send
    key = _own_pgp(c)
    assert "Privaten Schlüssel exportieren" in c.get(PAGE).text
    r = _export(c, key.id)
    assert r.status_code == 200, r.headers.get("location")
    assert r.headers["content-type"].startswith("application/pgp-keys")
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["content-disposition"].startswith("attachment;") and "private.asc" in r.headers["content-disposition"]
    assert "BEGIN PGP PRIVATE KEY BLOCK" in r.text
    data = r.content
    assert pgpcrypt.opens_with(data, PW)                    # Sequoia opens it with the passphrase …
    assert not pgpcrypt.opens_with(data, None)              # … and not without
    assert not pgpcrypt.opens_with(data, "falsche Passphrase")
    assert pgpcrypt.read_secret_key(data, PW).fingerprint == key.fingerprint
    with c.app.state.factory() as s:
        assert key.fingerprint in keystore.user_prefs(s, 1)["exported"]
    assert "zuletzt exportiert am" in c.get(PAGE).text


def test_export_refuses_short_or_different_passphrases(send):
    c = send
    key = _own_pgp(c)
    assert "zu kurz" in _error(_export(c, key.id, "kurz"))
    assert "nicht überein" in _error(_export(c, key.id, PW, PW + "!"))
    with c.app.state.factory() as s:
        assert keystore.user_prefs(s, 1)["exported"] == {}


def test_only_own_keys(send):
    c = send
    admin_key = _own_pgp(c, 1)
    _sign_in(c, 2)
    assert _export(c, admin_key.id).status_code == 404


def test_admin_can_switch_the_export_off(send):
    c = send
    key = _own_pgp(c)
    _enable(c, protect_subject="on", allow_secret_export="")
    assert "Privaten Schlüssel exportieren" not in c.get(PAGE).text
    assert "erlaubt der Admin nicht" in _error(_export(c, key.id))


def test_post_quantum_key_is_protected_too():
    key = pgpcrypt.generate("pq@example.org", kind="pq")
    armored = pgpprotect.protect(key.secret, PW)
    assert pgpcrypt.opens_with(armored.encode(), PW) and not pgpcrypt.opens_with(armored.encode(), None)
    with pytest.raises(pgpprotect.ProtectError):
        pgpprotect.protect(key.secret, "kurz")


def test_imported_key_keeps_its_own_passphrase(send):
    c = send
    mine = pgpcrypt.generate("box1@example.org")
    protected = pgpprotect.protect(mine.secret, "eigene Passphrase 42").encode()
    r = _import(c, protected, "pgp", "eigene Passphrase 42")
    assert "saved=1" in r.headers["location"], r.headers["location"]
    row = next(k for k in _keys(c, 1, "pgp") if k.fingerprint == mine.fingerprint)
    r = _export(c, row.id, "", "")                         # no new passphrase needed
    assert r.status_code == 200, r.headers.get("location")
    assert pgpcrypt.opens_with(r.content, "eigene Passphrase 42") and not pgpcrypt.opens_with(r.content, None)


def test_export_smime_as_p12(send):
    c = send
    data, cert = _p12("box1@example.org")
    assert "saved=1" in _import(c, data, "smime", "pw").headers["location"]
    row = _keys(c, 1, "smime")[0]
    assert f"/keys/{row.id}.pem" in c.get(PAGE).text                      # the certificate as .pem (SR7 D4) …
    for ext in ("pem", "asc"):                                             # … old links still work
        r = c.get(f"{PAGE}/keys/{row.id}.{ext}")
        assert r.status_code == 200 and b"BEGIN CERTIFICATE" in r.content and ".pem" in r.headers["content-disposition"]
    assert "zu kurz" in _error(_export(c, row.id, "kurz"))
    r = _export(c, row.id)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-pkcs12")
    key, loaded, _extra = pkcs12.load_key_and_certificates(r.content, PW.encode())
    assert loaded == cert and key is not None
    with pytest.raises(ValueError):
        pkcs12.load_key_and_certificates(r.content, b"falsch")


def test_simple_view_has_no_export(send):
    c = send
    c.post("/settings", headers=ORIGIN, data={"layout": "three_column", "theme": "system", "density": "compact",
                                              "page_size": "50", "view": "simple"})
    assert "Privaten Schlüssel exportieren" not in c.get(PAGE).text


def test_export_asks_for_the_security_factor(send, monkeypatch):
    from mailanalyzer.web import authweb
    c = send
    monkeypatch.setattr(authweb, "has_unlock", lambda request: False)   # set-up done, now without a factor
    key = _own_pgp(c)
    nav = {**ORIGIN, "sec-fetch-mode": "navigate", "sec-fetch-site": "same-origin"}
    r = _export(c, key.id, headers=nav)
    assert r.status_code == 303 and r.headers["location"].startswith("/settings/security/unlock")
    r = _export(c, key.id)                                  # not a navigation: JSON with the way back
    assert r.status_code == 401 and "reauth" in r.json()
    # a further key for an address that has one: others would write to it (SR7 C5)
    r = c.post(PAGE + "/keys", headers=nav, data={"address": "box1@example.org"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/settings/security/unlock")


# ------------------------------------------------------------------ the passphrase (GitHub CodeQL #46–48)
def test_suggested_passphrase_is_random_and_long():
    seen = {pgpprotect.suggest_passphrase() for _ in range(50)}
    assert len(seen) == 50
    for s in seen:
        assert re.fullmatch(r"[a-hj-km-np-z2-9]{4}(-[a-hj-km-np-z2-9]{4}){4}", s), s
        assert len(s) >= pgpprotect.MIN_PASSPHRASE


def test_export_form_offers_a_suggestion(send):
    c = send
    page = c.get(PAGE).text
    found = re.findall(r'data-fill-pass="([a-z0-9-]+)"', page)
    assert found and all(len(x) == 24 for x in found)
    assert "In beide Felder übernehmen" in page and "nicht dein Anmelde-Passwort" in page
    r = _export(c, _own_pgp(c).id, found[0])                # the suggestion works as a passphrase
    assert r.status_code == 200 and pgpcrypt.opens_with(r.content, found[0])


def test_export_refuses_the_sign_in_password(send):
    c = send
    key = _own_pgp(c)
    assert "Anmelde-Passwort" in _error(_export(c, key.id, PASSWORD[1]))
    data, _cert = _p12("box1@example.org")
    assert "saved=1" in _import(c, data, "smime", "pw").headers["location"]
    assert "Anmelde-Passwort" in _error(_export(c, _keys(c, 1, "smime")[0].id, PASSWORD[1]))
    with c.app.state.factory() as s:
        assert keystore.user_prefs(s, 1)["exported"] == {}
    _sign_in(c, 2)                                          # another user's password is no reason to refuse
    assert _export(c, _own_pgp(c, 2).id, PASSWORD[1]).status_code == 200


def test_p12_export_uses_many_rounds():
    from cryptography.hazmat.primitives import serialization
    data, cert = _p12("box1@example.org")
    key, certs, _extra = pkcs12.load_key_and_certificates(data, b"pw")
    public = cert.public_bytes(serialization.Encoding.PEM)
    secret = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                               serialization.NoEncryption())
    out = smimecrypt.export_p12(public, secret, PW, "box1@example.org")
    assert smimecrypt.P12_ROUNDS >= 600_000
    assert b"\x02\x03" + smimecrypt.P12_ROUNDS.to_bytes(3, "big") in out   # DER INTEGER in the PBKDF2 parameters
    loaded_key, loaded, _ = pkcs12.load_key_and_certificates(out, PW.encode())
    assert loaded == cert and loaded_key is not None
