"""Encryption settings page and the key ring at sign-in (web/keysweb.py).

Runs with the two users of test_multi_user (admin and anna, password + TOTP)
on SQLite and – with MA_TEST_PG_URL – on Postgres with only the row-level
security keeping the users apart.
"""

from __future__ import annotations

import re
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from mailanalyzer import auth, keystore, tenancy
from mailanalyzer.config import AccountConfig
from mailanalyzer.models import AuthCredential, AuthSession, KeyDirectory, Keyring, UserKey, utcnow
from test_multi_user import ORIGIN, PASSWORD, _login, two  # noqa: F401

pytestmark = pytest.mark.real_access
PAGE = "/settings/encryption"


@pytest.fixture(autouse=True)
def _security_unlocked(request, monkeypatch):
    """The security factor counts as confirmed (TOTP codes cannot be used twice
    in one window); test_sensitive_steps_ask_for_the_security_factor checks the gate."""
    if request.node.get_closest_marker("gate"):
        return
    from mailanalyzer.web import authweb
    monkeypatch.setattr(authweb, "has_unlock", lambda request: True)


def _sign_in(c, uid: int) -> None:
    """Sign in again (the TOTP code of this window may already have been used)."""
    from mailanalyzer.models import AuthCredential
    with c.app.state.factory() as s:
        with tenancy.system():
            for row in s.scalars(select(AuthCredential).where(AuthCredential.kind == "totp")):
                row.data = {**row.data, "last_counter": -1}
        s.commit()
    _login(c, uid, c.secrets[uid])


def _post(c, path: str, data: dict | None = None):
    return c.post(PAGE + path, headers=ORIGIN, data=data or {}, follow_redirects=False)


def _enable(c, **extra) -> None:
    data = {"enabled": "on", "auto_keys": "on", "allow_strict": "on", "auto_encrypt": "on", "autocrypt": "on",
            "allow_plain_per_mail": "on", "allow_plain_per_mailbox": "on", "allow_secret_export": "on"}
    data.update(extra)
    r = _post(c, "/policy", data)
    assert r.status_code == 303 and "error" not in r.headers["location"], r.headers["location"]


def _ring(c, uid: int) -> Keyring | None:
    with c.app.state.factory() as s:
        with tenancy.system():
            return s.scalar(select(Keyring).where(Keyring.owner_id == uid))


def _keys(c, uid: int) -> list[UserKey]:
    with c.app.state.factory() as s:
        with tenancy.system():
            return list(s.scalars(select(UserKey).where(UserKey.owner_id == uid)))


def _drop_session_keys(c) -> None:
    """As after a restart of a session that never saw a factor: no sealed ring key."""
    with c.app.state.factory() as s:
        with tenancy.system():
            s.execute(update(AuthSession).values(key_box=None))
        s.commit()


def test_page_off_by_default(two):
    r = two.get(PAGE)
    assert r.status_code == 200
    assert "Mit Verschlüsselung kann eine Mail nur lesen" in r.text
    assert 'action="/settings/encryption/policy"' in r.text          # the admin sees the switches
    assert "/settings/encryption" in two.get("/settings").text   # navigation entry


def test_users_cannot_change_the_policy(two):
    _sign_in(two, 2)
    r = two.get(PAGE)
    assert r.status_code == 200 and 'action="/settings/encryption/policy"' not in r.text
    r = _post(two, "/policy", {"enabled": "on"})
    assert r.status_code in (303, 403)
    with two.app.state.factory() as s:
        assert keystore.load_policy(s).enabled is False


def test_setup_makes_ring_and_keys(two):
    _enable(two)
    r = two.get(PAGE)
    assert "Jetzt einrichten" in r.text
    assert _post(two, "/setup").status_code == 303
    ring = _ring(two, 1)
    assert ring is not None and ring.mode == "standard"
    keys = _keys(two, 1)
    assert [k.address for k in keys] == ["box1@example.org"]
    r = two.get(PAGE)
    assert "Verschlüsselung ist eingerichtet" in r.text and keystore.fingerprint_groups(keys[0].fingerprint) in r.text
    with two.app.state.factory() as s:
        assert keystore.directory_lookup(s, ["box1@example.org"])["box1@example.org"]


def test_sign_in_sets_up_the_keys_automatically(two):
    _enable(two)
    _sign_in(two, 2)
    assert _ring(two, 2) is not None
    assert [k.address for k in _keys(two, 2)] == ["box2@example.org"]
    # both see each other's public key (the internal directory), nobody the secret
    with two.app.state.factory() as s:
        with tenancy.as_user(1):
            found = s.scalars(select(KeyDirectory.address)).all()
    assert "box2@example.org" in found


def test_download_public_key_only_own(two):
    _enable(two)
    _post(two, "/setup")
    mine = _keys(two, 1)[0]
    r = two.get(f"{PAGE}/keys/{mine.id}.asc")
    assert r.status_code == 200 and "BEGIN PGP PUBLIC KEY BLOCK" in r.text and "PRIVATE" not in r.text
    _sign_in(two, 2)
    assert two.get(f"{PAGE}/keys/{mine.id}.asc").status_code == 404
    assert _post(two, f"/keys/{mine.id}/revoke").status_code == 303
    assert _keys(two, 1)[0].revoked_at is None                         # not anna's to revoke


def test_new_key_only_for_own_addresses_and_revoke(two):
    _enable(two)
    _post(two, "/setup")
    r = _post(two, "/keys", {"address": "box2@example.org"})
    assert "error" in r.headers["location"]
    assert _post(two, "/keys", {"address": "box1@example.org", "pq": "on"}).headers["location"].count("error") == 1
    assert _post(two, "/keys", {"address": "box1@example.org", "kind": "pq"}).headers["location"].count("error") == 1
    page = two.get(PAGE).text
    assert 'name="kind" value="compat" checked' in page and 'value="v4"' in page and 'value="pq"' not in page
    assert "Weiteren Schlüssel erzeugen" in page               # a key already: the choice is folded away
    assert _post(two, "/keys", {"address": "box1@example.org"}).status_code == 303
    keys = _keys(two, 1)
    assert len(keys) == 2 and {k.algorithm for k in keys} == {"cv25519"}
    assert _post(two, "/keys", {"address": "box1@example.org", "kind": "v4"}).status_code == 303
    assert _keys(two, 1)[-1].algorithm == "cv25519-v2"
    assert _post(two, f"/keys/{_keys(two, 1)[-1].id}/revoke").status_code == 303
    assert _post(two, f"/keys/{keys[0].id}/revoke").status_code == 303
    with two.app.state.factory() as s:
        published = {d.fingerprint for d in keystore.directory_lookup(s, ["box1@example.org"])["box1@example.org"]}
    assert keys[0].fingerprint not in published and keys[1].fingerprint in published


def _directory(c, address: str) -> list:
    with c.app.state.factory() as s:
        return [(d.owner_id, d.fingerprint) for d in keystore.directory_lookup(s, [address])[address]]


def _claim(c, uid: int, address: str, signed_in: bool) -> None:
    """The user sets up a further mailbox with this sender address."""
    from mailanalyzer.models import Account
    config = c.app.state.config
    more = [*config.all_accounts, AccountConfig(id=f"claim{uid}", host="mail.elsewhere.example", username=address,
                                                password_env="BOX_PW", owner_id=uid)]
    c.app.state.config = config.model_copy(update={"accounts": more, "all_accounts": more})
    with c.app.state.factory() as s, tenancy.system():
        s.add(Account(id=f"claim{uid}", name="x", host="mail.elsewhere.example", username=address, owner_id=uid,
                      last_sync_at=utcnow() if signed_in else None))
        s.commit()


def test_no_key_for_a_mailbox_that_never_signed_in(two):
    """Review 8, C8-06: typing an address into the form of a mailbox is no proof of having it."""
    _enable(two)
    _post(two, "/setup")
    _claim(two, 1, "chef@firma.example", signed_in=False)
    r = _post(two, "/keys", {"address": "chef@firma.example"})
    assert "error" in r.headers["location"] and _directory(two, "chef@firma.example") == []
    assert "noch nicht angemeldet" in two.get(r.headers["location"]).text
    _sign_in(two, 1)                                  # keys are prepared at every sign-in: not for this one
    assert [k.address for k in _keys(two, 1)] == ["box1@example.org"]
    with two.app.state.factory() as s, tenancy.system():
        from mailanalyzer.models import Account
        s.get(Account, "claim1").last_sync_at = utcnow()
        s.commit()
    _sign_in(two, 1)                                  # the mailbox works: now it gets its key by itself
    assert sorted(k.address for k in _keys(two, 1)) == ["box1@example.org", "chef@firma.example"]
    assert [owner for owner, _ in _directory(two, "chef@firma.example")] == [1]


def test_no_key_for_an_address_another_user_holds(two):
    _enable(two)
    _post(two, "/setup")
    [(owner, fingerprint)] = _directory(two, "box1@example.org")
    assert owner == 1
    _sign_in(two, 2)
    _post(two, "/setup")
    _claim(two, 2, "box1@example.org", signed_in=True)     # even with a mailbox that signs in somewhere
    r = _post(two, "/keys", {"address": "box1@example.org"})
    assert "error" in r.headers["location"]
    assert "einem anderen Benutzer" in two.get(r.headers["location"]).text
    _sign_in(two, 2)
    assert [k.address for k in _keys(two, 2)] == ["box2@example.org"]
    assert _directory(two, "box1@example.org") == [(1, fingerprint)]


def test_a_compared_fingerprint_weighs_more_than_the_directory(two):
    """Should a second entry get into the directory all the same, what the user compared holds."""
    from mailanalyzer import cryptosend, pgpcrypt
    from mailanalyzer.models import KeyDirectory
    _enable(two)
    _post(two, "/setup")
    [(_, real)] = _directory(two, "box1@example.org")
    other = pgpcrypt.generate("box1@example.org")
    with two.app.state.factory() as s:
        with tenancy.system():
            s.add(KeyDirectory(address="box1@example.org", fingerprint=other.fingerprint, owner_id=2,
                               public_data=other.public, updated_at=utcnow() + timedelta(minutes=5)))
            s.commit()
        store, addr = two.app.state.store, "box1@example.org"
        with tenancy.as_user(2):
            newest = cryptosend.find_keys(s, store, [addr])[addr]
            assert (newest.fingerprint, newest.trust) == (other.fingerprint, "app")
            sure = cryptosend.find_keys(s, store, [addr], {addr: real})[addr]
            assert (sure.fingerprint, sure.trust, sure.auto_ok) == (real, "app", True)
            gone = cryptosend.find_keys(s, store, [addr], {addr: "ab" * 20})[addr]
            assert (gone.fingerprint, gone.trust, gone.auto_ok) == (other.fingerprint, "changed", False)


def test_strict_mode_locks_and_unlocks(two):
    _enable(two)
    _post(two, "/setup")
    r = _post(two, "/mode", {"mode": "strict", "password": "falsch-falsch-falsch"})
    assert "error" in r.headers["location"]
    r = _post(two, "/mode", {"mode": "strict", "password": PASSWORD[1]})
    assert "error" not in r.headers["location"], r.headers["location"]
    ring = _ring(two, 1)
    assert ring.mode == "strict" and ring.std_box is None
    page = two.get(PAGE).text
    assert "noch keinen Notfall-Code" in page                       # reminder banner

    # a new sign-in with the password opens the ring again
    _sign_in(two, 1)
    assert "Verschlüsselung ist eingerichtet" in two.get(PAGE).text

    # without the sealed key the session is locked
    _drop_session_keys(two)
    page = two.get(PAGE).text
    assert "Deine Schlüssel sind gesperrt" in page
    r = _post(two, "/unlock", {"secret": "nicht-das-passwort"})
    assert "error" in r.headers["location"]
    r = _post(two, "/unlock", {"secret": PASSWORD[1]})
    assert "error" not in r.headers["location"]
    assert "Verschlüsselung ist eingerichtet" in two.get(PAGE).text


def test_emergency_code_opens_a_strict_ring(two):
    _enable(two)
    _post(two, "/setup")
    _post(two, "/mode", {"mode": "strict", "password": PASSWORD[1]})
    r = _post(two, "/emergency")
    assert r.status_code == 200
    code = re.search(r'class="emergency-code mono"[^>]*>([^<]+)<', r.text).group(1).strip()
    assert len(code.replace("-", "").replace(" ", "")) == 30
    assert "noch keinen Notfall-Code" not in two.get(PAGE).text
    _drop_session_keys(two)
    r = _post(two, "/unlock", {"secret": code.lower().replace("-", " ")})
    assert "error" not in r.headers["location"], r.headers["location"]
    assert "Verschlüsselung ist eingerichtet" in two.get(PAGE).text


def test_password_change_keeps_a_strict_ring_open(two):
    _enable(two)
    _post(two, "/setup")
    _post(two, "/mode", {"mode": "strict", "password": PASSWORD[1]})
    new = "ganz-neues-passwort-42"
    r = two.post("/settings/security/password", headers=ORIGIN, follow_redirects=False,
                 data={"old_password": PASSWORD[1], "password": new, "password2": new})
    assert r.status_code == 303
    ring = _ring(two, 1)
    assert keystore.unwrap_with_password(ring, new) is not None
    assert keystore.unwrap_with_password(ring, PASSWORD[1]) is None


def test_back_to_standard(two):
    _enable(two)
    _post(two, "/setup")
    _post(two, "/mode", {"mode": "strict", "password": PASSWORD[1]})
    assert _post(two, "/mode", {"mode": "standard"}).status_code == 303
    ring = _ring(two, 1)
    assert ring.mode == "standard" and ring.std_box
    _drop_session_keys(two)
    assert "Verschlüsselung ist eingerichtet" in two.get(PAGE).text   # standard needs no unlock


def test_strict_not_allowed_by_policy(two):
    _enable(two, allow_strict="")
    _post(two, "/setup")
    r = _post(two, "/mode", {"mode": "strict", "password": PASSWORD[1]})
    assert "error" in r.headers["location"]
    assert _ring(two, 1).mode == "standard"


def test_admin_escrow_and_restore(two):
    _enable(two, allow_escrow="on")
    _post(two, "/setup")                                      # admin ring (escrow key of the admin)
    with two.app.state.factory() as s:
        assert keystore.escrow_keys(s).get("1")
    _sign_in(two, 2)
    assert _post(two, "/mode", {"mode": "strict", "password": PASSWORD[2]}).status_code == 303
    _sign_in(two, 1)
    assert _post(two, "/escrow/2", {"on": "on"}).status_code == 303
    assert keystore.escrow_state(_ring(two, 2)) == "pending"
    page = two.get(PAGE).text
    assert "angefordert" in page
    _sign_in(two, 2)                            # anna's next sign-in completes it
    assert keystore.escrow_state(_ring(two, 2)) == "on"
    assert "Notfallzugang des Admins" in two.get(PAGE).text   # anna sees it
    # anna may not touch the escrow of others
    assert _post(two, "/escrow/1", {"on": "on"}).status_code in (303, 403)
    assert keystore.escrow_state(_ring(two, 1)) == "off"
    _sign_in(two, 1)
    r = _post(two, "/escrow/2/restore")
    assert "error" not in r.headers["location"], r.headers["location"]
    assert _ring(two, 2).mode == "standard"


def test_escrow_off_by_default(two):
    _enable(two)
    _post(two, "/setup")
    _sign_in(two, 2)
    _sign_in(two, 1)
    r = _post(two, "/escrow/2", {"on": "on"})
    assert "error" in r.headers["location"]
    assert keystore.escrow_state(_ring(two, 2)) == "off"


def test_env_switch_turns_it_off(two, monkeypatch):
    _enable(two)
    monkeypatch.setenv("MA_ENCRYPTION", "off")
    r = two.get(PAGE)
    assert "MA_ENCRYPTION=off" in r.text
    assert "error" in _post(two, "/setup").headers["location"]
    assert _ring(two, 1) is None


def test_deleting_a_user_removes_ring_and_keys(two):
    _enable(two)
    _sign_in(two, 2)
    assert _keys(two, 2)
    from mailanalyzer import users
    from mailanalyzer.models import AppUser
    with two.app.state.factory() as s:
        with tenancy.system():
            users.delete_user(s, s.get(AppUser, 2))
        s.commit()
    assert _ring(two, 2) is None and not _keys(two, 2)
    with two.app.state.factory() as s:
        assert not keystore.directory_lookup(s, ["box2@example.org"])["box2@example.org"]


def test_simple_view_hides_the_details(two):
    _enable(two)
    _post(two, "/setup")
    two.post("/settings", headers=ORIGIN, data={"layout": "three_column", "theme": "system", "density": "compact",
                                                "page_size": "50", "view": "simple"})
    page = two.get(PAGE).text
    assert "Verschlüsselung ist eingerichtet" in page
    assert "Fingerabdruck" not in page and "Schutzstufe" not in page


def test_prf_extension_in_passkey_options(two):
    from mailanalyzer.web import keysweb
    _enable(two)
    _post(two, "/setup")
    with two.app.state.factory() as s:
        out = keysweb.with_prf('{"challenge": "x"}', s, 1)
    assert '"prf"' in out and _ring(two, 1).prf_salt in out
    assert '"prf": {}' in keysweb.with_prf_create('{"challenge": "x"}')
    cred = {"clientExtensionResults": {"prf": {"results": {"first": keystore._b64(b"\x01" * 32)}}}}
    assert keysweb._prf_output(cred) == b"\x01" * 32
    assert keysweb._prf_output({"clientExtensionResults": {"prf": {"results": {"first": 5}}}}) is None


def test_passkey_prf_opens_a_strict_ring(two):
    """The sign-in hook with a PRF result: added as a way to open the ring, then opens it alone."""
    from mailanalyzer.web import keysweb
    _enable(two)
    _post(two, "/setup")
    _post(two, "/mode", {"mode": "strict", "password": PASSWORD[1]})
    prf = b"\x07" * 32
    cred = {"rawId": "Y3JlZC0x", "clientExtensionResults": {"prf": {"results": {"first": keystore._b64(prf)}}}}
    token = two.cookies.get("ma_session")
    with two.app.state.factory() as s:
        with tenancy.system():
            row = auth.get_session(s, token)
        keysweb.on_passkey(s, 1, row, token, cred, two.app.state.config)
        s.commit()
    ring = _ring(two, 1)
    assert keystore.has_wrap_kind(ring, "passkey")
    assert keystore.unwrap_with_passkey(ring, "Y3JlZC0x", prf) is not None
    assert keystore.unwrap_with_passkey(ring, "Y3JlZC0x", b"\x08" * 32) is None


@pytest.mark.gate
def test_sensitive_steps_ask_for_the_security_factor(two):
    from mailanalyzer.web import authweb
    nav = {**ORIGIN, "sec-fetch-mode": "navigate", "sec-fetch-site": "same-origin"}
    _enable_r = two.post(PAGE + "/policy", headers=nav, data={"enabled": "on"}, follow_redirects=False)
    assert _enable_r.headers["location"] == "/settings/security/unlock?next=%2Fsettings%2Fencryption"
    page = two.get(_enable_r.headers["location"]).text
    assert 'name="next" value="/settings/encryption"' in page
    for path in ("/mode", "/emergency", "/keys/1/revoke", "/escrow/2", "/import"):
        r = two.post(PAGE + path, headers=nav, data={"mode": "strict"}, follow_redirects=False)
        assert r.headers["location"].startswith("/settings/security/unlock"), path
    # a wrong code keeps the target, a foreign target is ignored
    r = two.post("/settings/security/unlock/totp", headers=ORIGIN, follow_redirects=False,
                 data={"code": "000000", "next": "/settings/encryption"})
    assert "next=%2Fsettings%2Fencryption" in r.headers["location"]
    for bad in ("https://evil.example/", "//evil.example", "/settings/../logout", "/messages/1", "/settings/\\x",
                "/settings//evil.example", "/settings/security/unlock"):
        assert authweb.unlock_next(bad) == "/settings/security", bad
    assert authweb.unlock_next("/settings/encryption") == "/settings/encryption"


@pytest.mark.gate
def test_confirmed_factor_holds_on_the_encryption_page(two):
    """Back on the encryption page after confirming the factor, saving works
    (the page view itself used to end the step-up – saving asked again and again)."""
    import time
    nav = {**ORIGIN, "sec-fetch-mode": "navigate", "sec-fetch-site": "same-origin"}
    r = two.post(PAGE + "/policy", headers=nav, data={"enabled": "on"}, follow_redirects=False)
    assert r.headers["location"].startswith("/settings/security/unlock")
    code = auth.totp_code(two.secrets[1], int(time.time() // 30))
    with two.app.state.factory() as s:
        with tenancy.system():
            for row in s.scalars(select(AuthCredential).where(AuthCredential.kind == "totp")):
                row.data = {**row.data, "last_counter": -1}
        s.commit()
    r = two.post("/settings/security/unlock/totp", headers=nav, follow_redirects=False,
                 data={"code": code, "next": "/settings/encryption"})
    assert r.headers["location"] == "/settings/encryption"
    assert two.get("/settings/encryption", headers=nav).status_code == 200
    r = two.post(PAGE + "/policy", headers=nav, data={"enabled": "on", "auto_keys": "on"}, follow_redirects=False)
    assert "saved=1" in r.headers["location"], r.headers["location"]
    two.get("/mail", headers=nav)                                  # leaving the area ends it
    r = two.post(PAGE + "/policy", headers=nav, data={"enabled": "on"}, follow_redirects=False)
    assert r.headers["location"].startswith("/settings/security/unlock")


def test_admin_list_counts_the_keys(two):
    _enable(two)
    _post(two, "/setup")
    page = two.get(PAGE).text
    assert "Standard · 1 Schlüssel" in page and "built-in" not in page


@pytest.mark.gate
def test_choice_survives_the_factor_check(two):
    """The admin's switches are filled in again after confirming the factor (not lost)."""
    nav = {**ORIGIN, "sec-fetch-mode": "navigate", "sec-fetch-site": "same-origin"}
    r = two.post(PAGE + "/policy", headers=nav, data={"enabled": "on", "keep_plaintext": "on"},
                 follow_redirects=False)
    assert r.headers["location"].startswith("/settings/security/unlock")
    page = two.get(PAGE).text
    assert "Noch nicht gespeichert" in page
    assert re.search(r'name="keep_plaintext"[^>]*checked', page)
    assert "Noch nicht gespeichert" not in two.get(PAGE).text           # shown once
    with two.app.state.factory() as s:
        assert not keystore.load_policy(s).enabled                      # nothing saved without the factor
