"""The users' key rings and OpenPGP keys (keystore.py, pgpcrypt.py, migration 0027).

Runs on SQLite and – with MA_TEST_PG_URL – on Postgres with the per-user ORM
filter switched off, so only the row-level security keeps the users apart.
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import select, text

from mailanalyzer import keystore, pgpcrypt, tenancy
from mailanalyzer.config import AccountConfig, AppConfig, Identity
from mailanalyzer.db import init_db, make_engine, make_session_factory
from mailanalyzer.models import AppUser, AuthSession, KeyDirectory, Keyring, UserKey, utcnow

PG_URL = os.environ.get("MA_TEST_PG_URL")
pytestmark = pytest.mark.real_access
PASSWORD = "ein-langes-passwort-1"


@pytest.fixture(params=["sqlite"] + (["postgres-rls"] if PG_URL else []))
def factory(request, tmp_path, monkeypatch):
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    monkeypatch.delenv("MA_ENCRYPTION", raising=False)
    if request.param == "postgres-rls":
        from mailanalyzer import models
        from tests.test_multi_user import _fresh_postgres
        _fresh_postgres(PG_URL)
        monkeypatch.setattr(models, "_criteria", lambda uid: [])
        engine = make_engine(PG_URL)
    else:
        engine = make_engine(f"sqlite:///{tmp_path}/k.db")
    init_db(engine)
    f = make_session_factory(engine)
    f.kind = request.param
    with f() as s:
        s.add(AppUser(id=2, username="anna", role="user", created_at=utcnow()))
        s.commit()
    yield f
    engine.dispose()


@pytest.fixture
def data_dir(tmp_path):
    from mailanalyzer import secretbox
    secretbox.clear_cache()
    d = tmp_path / "data"
    d.mkdir()
    yield d
    secretbox.clear_cache()


def _ring(s, uid, data_dir):
    ring, key = keystore.create_ring(s, uid, data_dir)
    s.commit()
    return ring, key


# ------------------------------------------------------------------ standard
def test_standard_ring_and_keys(factory, data_dir):
    with factory() as s:
        ring, key = _ring(s, 1, data_dir)
        assert ring.mode == "standard" and ring.std_box and "v1:" in ring.std_box
        assert keystore.ring_key(s, 1, data_dir) == key
        made = keystore.ensure_keys(s, 1, key, ["Box1@Example.org", "box1@example.org"])
        s.commit()
        assert len(made) == 1 and made[0].address == "box1@example.org"
        assert keystore.ensure_keys(s, 1, key, ["box1@example.org"]) == []
        secret = keystore.secret_of(s, 1, key, made[0])
        assert pgpcrypt.info(secret).has_secret and secret not in made[0].secret_box
        assert not pgpcrypt.info(made[0].public_data).has_secret
        # the private part is not readable without the ring key
        with pytest.raises(keystore.KeystoreError):
            keystore.secret_of(s, 1, os.urandom(32), made[0])
        # the public key is in the directory for everybody
        found = keystore.directory_lookup(s, ["BOX1@example.org", "nobody@example.org"])
        assert [r.fingerprint for r in found["box1@example.org"]] == [made[0].fingerprint]
        assert found["nobody@example.org"] == []


def test_app_users_write_to_each_other(factory, data_dir):
    with factory() as s:
        _, k1 = _ring(s, 1, data_dir)
        _, k2 = _ring(s, 2, data_dir)
        a = keystore.create_key(s, 1, k1, "box1@example.org")
        b = keystore.create_key(s, 2, k2, "box2@example.org")
        s.commit()
        with tenancy.as_user(1):
            peer = keystore.directory_lookup(s, ["box2@example.org"])["box2@example.org"][0]
            msg = pgpcrypt.encrypt(b"Hallo Anna", [peer.public_data, a.public_data],
                                   signer=keystore.secret_of(s, 1, k1, a))
        with tenancy.as_user(2):
            out = pgpcrypt.decrypt(msg, keystore.secret_of(s, 2, k2, b),
                                   [r.public_data for r in keystore.directory_lookup(s, ["box1@example.org"])
                                    ["box1@example.org"]])
        assert out.data == b"Hallo Anna" and out.signers == (a.fingerprint,)


def test_revoke_takes_key_out_of_directory(factory, data_dir):
    with factory() as s:
        _, k = _ring(s, 1, data_dir)
        key = keystore.create_key(s, 1, k, "box1@example.org")
        s.commit()
        keystore.revoke_key(s, 1, key.id)
        s.commit()
        assert keystore.directory_lookup(s, ["box1@example.org"])["box1@example.org"] == []
        assert keystore.active_keys(s, 1) == [] and len(keystore.all_keys(s, 1)) == 1
        assert keystore.ensure_keys(s, 1, k, ["box1@example.org"])      # a new one
        with pytest.raises(keystore.KeystoreError):
            keystore.revoke_key(s, 2, key.id)


def test_post_quantum_key(factory, data_dir):
    with factory() as s:
        _, k = _ring(s, 1, data_dir)
        key = keystore.create_key(s, 1, k, "box1@example.org", kind="pq")
        assert key.algorithm == "pq" and len(key.fingerprint) == 64
        msg = pgpcrypt.encrypt(b"pq", [key.public_data])
        assert pgpcrypt.decrypt(msg, keystore.secret_of(s, 1, k, key)).data == b"pq"


def _protection(message: bytes) -> str | None:
    from mailanalyzer import pgp
    return pgp.describe_message(pgp.dearmor(message)[0][1]).protection


def test_key_kinds_and_old_keys_made_compatible(factory, data_dir):
    """Review 7, B3: new keys announce SEIPDv1 only (Thunderbird reads mail to them);
    "v4 mit SEIPDv2" stays as chosen; keys from before are switched when the ring
    opens – same fingerprint, in the directory too."""
    from mailanalyzer import pgpcompat
    with factory() as s:
        _, k = _ring(s, 1, data_dir)
        compat = keystore.create_key(s, 1, k, "box1@example.org")
        v2 = keystore.create_key(s, 1, k, "box1@example.org", kind="v4")
        assert (compat.algorithm, v2.algorithm) == ("cv25519", "cv25519-v2")
        assert _protection(pgpcrypt.encrypt(b"x", [compat.public_data])) == "seipd1"
        assert _protection(pgpcrypt.encrypt(b"x", [v2.public_data])) == "seipd2"
        # a key as the app made it up to 1.6: algorithm cv25519, announcing SEIPDv2
        old = pgpcrypt.generate("box1@example.org", kind="v4")
        with tenancy.as_user(1):
            row = UserKey(owner_id=1, address="box1@example.org", fingerprint=old.fingerprint,
                          algorithm="cv25519", public_data=old.public,
                          secret_box=keystore._seal(k, old.secret, keystore._key_aad(1, old.fingerprint)),
                          source="generated")
            s.add(row)
            s.flush()
        keystore._publish(s, row)
        s.commit()
        changed = keystore.make_compatible(s, 1, k)
        s.commit()
        assert [c.fingerprint for c in changed] == [old.fingerprint]
        assert not pgpcompat.announces_seipd2(row.public_data) and pgpcompat.announces_seipd2(v2.public_data)
        assert pgpcrypt.info(row.public_data).fingerprint == old.fingerprint
        with tenancy.as_user(1):
            peer = [d for d in keystore.directory_lookup(s, ["box1@example.org"])["box1@example.org"]
                    if d.fingerprint == old.fingerprint][0]
        assert _protection(pgpcrypt.encrypt(b"x", [peer.public_data])) == "seipd1"
        secret = keystore.secret_of(s, 1, k, row)
        msg = pgpcrypt.encrypt(b"Hallo", [row.public_data], signer=secret)
        assert pgpcrypt.decrypt(msg, secret, [row.public_data]).data == b"Hallo"
        assert keystore.make_compatible(s, 1, k) == []                     # once


def test_compatible_refuses_what_it_cannot_sign():
    from mailanalyzer import pgpcompat
    with pytest.raises(pgpcompat.CompatError):
        pgpcompat.compatible(pgpcrypt.generate("pq@example.org", kind="pq").secret)
    with pytest.raises(pgpcompat.CompatError):
        pgpcompat.compatible(pgpcrypt.generate("a@example.org", kind="v4").public)
    from mailanalyzer.pgpprotect import protect_packets
    with pytest.raises(pgpcompat.CompatError):
        pgpcompat.compatible(protect_packets(pgpcrypt.generate("a@example.org", kind="v4").secret, "x" * 12))


def test_wrong_app_key_is_reported(factory, data_dir, monkeypatch):
    with factory() as s:
        _ring(s, 1, data_dir)
        monkeypatch.setenv("MA_SECRET_KEY", "A" * 43 + "=")
        with pytest.raises(keystore.KeystoreError, match="secret.key"):
            keystore.ring_key(s, 1, data_dir)


# ------------------------------------------------------------------ strict
def test_strict_needs_own_secret_and_locks(factory, data_dir):
    with factory() as s:
        ring, key = _ring(s, 1, data_dir)
        with pytest.raises(keystore.KeystoreError):
            keystore.to_strict(s, ring, key)                     # neither password nor passkey
        keystore.to_strict(s, ring, key, PASSWORD)
        code = keystore.new_emergency_code(ring, key)
        s.commit()
        assert ring.mode == "strict" and ring.std_box is None
        assert len(code.replace("-", "")) == 30
        # no app key wrap any more: a locked session gets nothing
        with pytest.raises(keystore.Locked):
            keystore.ring_key(s, 1, data_dir)
        assert keystore.unwrap_with_password(ring, PASSWORD) == key
        assert keystore.unwrap_with_password(ring, PASSWORD + "x") is None
        assert keystore.unwrap_with_emergency(ring, code) == key
        assert keystore.unwrap_with_emergency(ring, " " + code.upper().replace("-", " ") + " ") == key
        assert keystore.unwrap_with_emergency(ring, code[:-1] + ("a" if code[-1] != "a" else "b")) is None
        # nothing in the database opens it with the app key
        for w in ring.wraps:
            assert "v1:" not in str(w.get("box", ""))


def test_new_emergency_code_replaces_old(factory, data_dir):
    with factory() as s:
        ring, key = _ring(s, 1, data_dir)
        keystore.to_strict(s, ring, key, PASSWORD)
        old = keystore.new_emergency_code(ring, key)
        new = keystore.new_emergency_code(ring, key)
        assert keystore.unwrap_with_emergency(ring, old) is None
        assert keystore.unwrap_with_emergency(ring, new) == key


def test_session_seal_and_carry_over(factory, data_dir):
    with factory() as s:
        ring, key = _ring(s, 1, data_dir)
        keystore.to_strict(s, ring, key, PASSWORD)
        row = AuthSession(id="a" * 64, owner_id=1)
        keystore.seal_for_session(row, "token-1", 1, key)
        assert keystore.open_from_session(row, "token-1", 1) == key
        assert keystore.open_from_session(row, "token-2", 1) is None       # another cookie
        assert keystore.open_from_session(row, "token-1", 2) is None       # another user
        assert keystore.ring_key(s, 1, data_dir, row, "token-1") == key
        new = AuthSession(id="b" * 64, owner_id=1)
        keystore.carry_over(row.key_box, "token-1", new, "token-9", 1)
        assert keystore.open_from_session(new, "token-9", 1) == key
        assert key.hex() not in (row.key_box or "") and key.hex() not in (new.key_box or "")


def test_passkey_prf_wrap(factory, data_dir):
    with factory() as s:
        ring, key = _ring(s, 1, data_dir)
        prf = os.urandom(32)
        keystore.wrap_with_passkey(ring, key, "cred-1", prf)
        keystore.to_strict(s, ring, key)                            # the passkey is enough
        assert ring.mode == "strict"
        assert keystore.unwrap_with_passkey(ring, "cred-1", prf) == key
        assert keystore.unwrap_with_passkey(ring, "cred-1", os.urandom(32)) is None
        assert keystore.unwrap_with_passkey(ring, "cred-2", prf) is None
        keystore.drop_passkey(ring, "cred-1")
        assert keystore.unwrap_with_passkey(ring, "cred-1", prf) is None
        with pytest.raises(keystore.KeystoreError):
            keystore.wrap_with_passkey(ring, key, "cred-3", b"short")


def test_back_to_standard(factory, data_dir):
    with factory() as s:
        ring, key = _ring(s, 1, data_dir)
        keystore.to_strict(s, ring, key, PASSWORD)
        keystore.to_standard(ring, key, data_dir)
        s.commit()
        assert keystore.ring_key(s, 1, data_dir) == key


# ------------------------------------------------------------------ escrow
def test_admin_escrow(factory, data_dir):
    with factory() as s:
        admin_ring, admin_key = _ring(s, 1, data_dir)
        keystore.to_strict(s, admin_ring, admin_key, "admin-passwort-123")
        with tenancy.as_user(1):
            keystore.ensure_admin_escrow(s, admin_ring, admin_key)
            s.flush()
        ring, key = _ring(s, 2, data_dir)
        keystore.to_strict(s, ring, key, PASSWORD)
        with tenancy.as_user(2):
            keystore.request_escrow(ring, 1)
            s.flush()
        assert keystore.escrow_state(ring) == "pending"
        with pytest.raises(keystore.KeystoreError):
            keystore.open_by_escrow(ring, admin_ring, admin_key)
        keystore.after_unlock(s, 2, key)               # the user's next unlocked request
        s.commit()
        assert keystore.escrow_state(ring) == "on"
        assert keystore.open_by_escrow(ring, admin_ring, admin_key) == key
        with pytest.raises(keystore.KeystoreError):
            keystore.open_by_escrow(ring, admin_ring, os.urandom(32))
        keystore.cancel_escrow(ring)
        assert keystore.escrow_state(ring) == "off"


# ------------------------------------------------------------------ settings, users
def test_policy_and_env_switch(factory, monkeypatch):
    with factory() as s:
        assert keystore.load_policy(s).enabled is False
        keystore.save_policy(s, keystore.EncryptionPolicy(enabled=True, default_mode="strict"))
        s.commit()
        assert keystore.enabled(s) and keystore.load_policy(s).default_mode == "strict"
        monkeypatch.setenv("MA_ENCRYPTION", "off")
        assert not keystore.enabled(s)


def test_user_addresses():
    cfg = AppConfig(accounts=[
        AccountConfig(id="a", host="h", username="Me@Example.org", password_env="X", owner_id=1,
                      identities=[Identity(address="Me@Example.org"), Identity(address="alias@example.org")]),
        AccountConfig(id="b", host="h", username="login-name", password_env="X", owner_id=2),
        AccountConfig(id="c", host="h", username="anna@example.org", password_env="X", owner_id=2)])
    assert keystore.user_addresses(cfg, 1) == ["me@example.org", "alias@example.org"]
    assert keystore.user_addresses(cfg, 2) == ["anna@example.org"]


def test_forget_user(factory, data_dir):
    with factory() as s:
        _, k = _ring(s, 2, data_dir)
        keystore.create_key(s, 2, k, "box2@example.org")
        s.commit()
        keystore.forget_user(s, 2)
        s.commit()
        with tenancy.system():
            for model in (Keyring, UserKey, KeyDirectory):
                assert s.scalars(select(model).execution_options(all_users=True)).all() == []


# ------------------------------------------------------------------ row-level security
def test_rings_and_secrets_stay_with_their_owner(factory, data_dir):
    if factory.kind != "postgres-rls":
        pytest.skip("only the database rules (Postgres)")
    with factory() as s:
        _, k1 = _ring(s, 1, data_dir)
        keystore.create_key(s, 1, k1, "box1@example.org")
        s.commit()
    with factory() as s, tenancy.as_user(2):
        assert s.scalars(select(Keyring)).all() == []
        assert s.scalars(select(UserKey)).all() == []
        assert len(s.scalars(select(KeyDirectory)).all()) == 1          # public keys: readable
        with pytest.raises(Exception):
            s.add(KeyDirectory(address="box1@example.org", fingerprint="f" * 40, owner_id=2,
                               public_data=b"x", updated_at=utcnow()))
            s.flush()
        s.rollback()
    with factory() as s, tenancy.as_user(2):
        with pytest.raises(Exception):
            s.execute(text("UPDATE key_directory SET public_data = 'x'"))
            s.execute(text("SELECT 1 FROM key_directory WHERE public_data = 'x'")).one()
        s.rollback()
