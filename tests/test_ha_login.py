"""Login through Home Assistant (halogin.py, web/haweb.py, migration 0025).

The web tests run on SQLite and – with MA_TEST_PG_URL – on Postgres with the
per-user ORM filter switched off, so only the row-level security keeps the
users apart (as in test_multi_user).
"""

from __future__ import annotations

import base64
import json
import os
import time
from datetime import timedelta

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update

from mailanalyzer import auth, halogin, tenancy, users
from mailanalyzer.config import AppConfig
from mailanalyzer.db import session_scope
from mailanalyzer.models import AppUser, AuthSession, HaLink, HaLoginNonce, utcnow

PG_URL = os.environ.get("MA_TEST_PG_URL")
ORIGIN = {"origin": "http://testserver"}
NAV = {"sec-fetch-mode": "navigate", "sec-fetch-site": "same-origin"}
AUD = "https://mail.example.org"
PASSWORD = {1: "admin-passwort-123", 2: "anna-passwort-1234"}
NAMES = {1: "admin", 2: "anna"}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _pub(key: Ed25519PrivateKey) -> str:
    return _b64(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))


def make_token(key: Ed25519PrivateKey, sub: str = "ha-admin", aud: str = AUD, iat: int | None = None,
               jti: str | None = None, header: dict | None = None, **extra) -> str:
    head = _b64(json.dumps(header or {"alg": "EdDSA", "typ": "JWT"}).encode())
    claims = {"sub": sub, "aud": aud, "iat": int(time.time()) if iat is None else iat,
              "jti": jti or _b64(os.urandom(16)), **extra}
    body = _b64(json.dumps(claims).encode())
    return f"{head}.{body}.{_b64(key.sign(f'{head}.{body}'.encode()))}"


@pytest.fixture(autouse=True)
def _no_ha_env(monkeypatch):
    for name in ("MA_HA_LOGIN", "MA_HA_PUBLIC_KEY", "MA_HA_AUDIENCE", "MA_HA_MAX_AGE", "MA_HA_COUNTS_AS",
                 "MA_PUBLIC_URL"):
        monkeypatch.delenv(name, raising=False)


# ------------------------------------------------------------------- units
@pytest.fixture
def key():
    return Ed25519PrivateKey.generate()


@pytest.fixture
def settings(key):
    return halogin.HaSettings(enabled=True, public_key=_pub(key), audience=AUD)


def test_valid_token(key, settings):
    claims = halogin.verify_token(make_token(key, sub="abc123"), settings)
    assert claims.sub == "abc123" and len(claims.jti) >= 16


@pytest.mark.parametrize("change, reason", [
    ({"aud": "https://other.example.org"}, "wrong audience"),
    ({"aud": AUD + "/"}, "wrong audience"),
    ({"iat": lambda now: now - 61}, "expired"),
    ({"iat": lambda now: now + 60}, "issued in the future"),
    ({"iat": str(int(time.time()))}, "time is not an integer"),
    ({"jti": "short"}, "bad nonce"),
    ({"jti": "x" * 20 + "/"}, "bad nonce"),
    ({"sub": ""}, "bad subject"),
    ({"sub": "x" * 129}, "bad subject"),
    ({"exp": lambda now: now + 600}, "bad expiry"),
    ({"exp": lambda now: now - 1}, "bad expiry"),
    ({"header": {"alg": "none"}}, "unsupported header"),
    ({"header": {"alg": "EdDSA", "crit": ["x"]}}, "unsupported header"),
])
def test_refused_tokens(key, settings, change, reason):
    # times are computed when the test runs, not when the tests are collected (slow CI runners)
    now = int(time.time())
    change = {k: (v(now) if callable(v) else v) for k, v in change.items()}
    with pytest.raises(halogin.HaTokenError) as err:
        halogin.verify_token(make_token(key, **change), settings)
    assert err.value.reason == reason


def test_wrong_key_and_tampering(key, settings):
    other = Ed25519PrivateKey.generate()
    with pytest.raises(halogin.HaTokenError, match="bad signature"):
        halogin.verify_token(make_token(other), settings)
    head, body, sig = make_token(key, sub="ha-anna").split(".")
    claims = json.loads(base64.urlsafe_b64decode(body + "=="))
    forged = _b64(json.dumps({**claims, "sub": "ha-admin"}).encode())
    with pytest.raises(halogin.HaTokenError, match="bad signature"):
        halogin.verify_token(f"{head}.{forged}.{sig}", settings)
    for bad in ("", "a.b", "a.b.c.d", "x" * 5000, f"{head}.{body}.", f"{head}.{body}.!!"):
        with pytest.raises(halogin.HaTokenError):
            halogin.verify_token(bad, settings)


def test_shorter_max_age(key, settings):
    settings.max_age = 30
    with pytest.raises(halogin.HaTokenError, match="expired"):
        halogin.verify_token(make_token(key, iat=int(time.time()) - 31), settings)
    assert halogin.verify_token(make_token(key, iat=int(time.time()) - 25), settings)
    with pytest.raises(ValueError):
        halogin.HaSettings(max_age=61)


def test_off_unless_complete_and_env_off(key, settings, monkeypatch):
    token = make_token(key)
    for broken in (settings.model_copy(update={"enabled": False}), settings.model_copy(update={"audience": ""}),
                   settings.model_copy(update={"public_key": ""})):
        with pytest.raises(halogin.HaTokenError, match="switched off"):
            halogin.verify_token(token, broken)
    monkeypatch.setenv("MA_HA_LOGIN", "off")
    with pytest.raises(halogin.HaTokenError, match="switched off"):
        halogin.verify_token(token, settings)


def test_public_key_formats(key):
    raw = _pub(key)
    pem = key.public_key().public_bytes(serialization.Encoding.PEM,
                                        serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    std = base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,
                                                         serialization.PublicFormat.Raw)).decode()
    for form in (raw, pem, base64.b64encode(der).decode(), std):
        assert halogin.normalize_public_key(form) == raw
    from cryptography.hazmat.primitives.asymmetric import ec
    ec_pem = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    for bad in ("", "garbage!", _b64(b"x" * 31), ec_pem):
        with pytest.raises(halogin.InputError):
            halogin.normalize_public_key(bad)


def test_audience_form():
    assert halogin.norm_audience(" https://mail.example.org/ ") == "https://mail.example.org"
    assert halogin.norm_audience("http://10.0.0.5:8081") == "http://10.0.0.5:8081"
    for bad in ("mail.example.org", "ftp://x", "https://x/path", "https://u:p@x", "https://x?q=1"):
        with pytest.raises(halogin.InputError):
            halogin.norm_audience(bad)


def test_env_defaults(key, monkeypatch, factory):
    monkeypatch.setenv("MA_HA_LOGIN", "on")
    monkeypatch.setenv("MA_HA_PUBLIC_KEY", _pub(key))
    monkeypatch.setenv("MA_PUBLIC_URL", "https://mail.example.org/sub")
    with factory() as s:
        loaded = halogin.load(s)
        assert loaded.enabled and loaded.audience == AUD and loaded.counts_as == "factor"
        assert halogin.active(s) is not None
        halogin.save(s, loaded.model_copy(update={"enabled": False}))   # saved settings win
        assert halogin.active(s) is None


def test_ha_paths():
    assert auth.ha_paths([["password", "totp"]]) == [["ha", "totp"]]
    assert auth.ha_paths([["password"]]) == [["ha", "password"]]
    assert auth.ha_paths([["passkey"], ["password", "totp"]]) == [["ha", "passkey"], ["ha", "totp"]]
    assert auth.ha_paths([["password", "passkey", "totp"]]) == [["ha", "passkey", "totp"]]


def test_nonce_once_and_cleanup(key, settings, factory):
    claims = halogin.verify_token(make_token(key), settings)
    with session_scope(factory) as s:
        assert halogin.use_nonce(s, claims)
    with session_scope(factory) as s:
        assert not halogin.use_nonce(s, claims)
    with session_scope(factory) as s:
        assert halogin.cleanup_nonces(s, utcnow()) == 0                    # still within its time
        assert halogin.cleanup_nonces(s, utcnow() + timedelta(seconds=70)) == 1


# --------------------------------------------------------------------- web
@pytest.fixture(params=["sqlite"] + (["postgres-rls"] if PG_URL else []))
def ha(request, tmp_path, monkeypatch):
    """Session login (password + one-time code), the Home Assistant login on.
    ``ha.make(several=…, counts_as=…)`` sets up admin (and anna)."""
    if request.param == "postgres-rls":
        from mailanalyzer import models
        from test_multi_user import _fresh_postgres
        _fresh_postgres(PG_URL)
        monkeypatch.setenv("DATABASE_URL", PG_URL)
        monkeypatch.setattr(models, "_criteria", lambda uid: [])
    else:
        monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    monkeypatch.delenv("MA_AUTH_USER", raising=False)
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    with TestClient(webapp.app) as c:
        c.key = Ed25519PrivateKey.generate()
        c.pg = request.param == "postgres-rls"

        def make(several: bool = False, counts_as: str = "factor", full_with_several_users: bool = False):
            factory = c.app.state.factory
            c.secrets = {}
            with factory() as s:
                for uid in ((1, 2) if several else (1,)):
                    if uid == 2:      # a second user only after a level with two factors
                        user, _ = users.create_user(s, NAMES[2], "Anna")
                        users.finish_invite(s, user)
                    with tenancy.as_user(uid):
                        auth.set_password(s, PASSWORD[uid])
                        row = auth.start_totp(s, "Handy")
                        c.secrets[uid] = row.data["secret"]
                        assert auth.confirm_totp(s, row.id, auth.totp_code(row.data["secret"],
                                                                           int(time.time() // 30) - 1))
                    if uid == 1:
                        auth.save_settings(s, auth.AuthSettings(level="password_totp", reauth_security=0,
                                                                reauth_send=120, reauth_settings=0, reauth_actions=0))
                halogin.save(s, halogin.HaSettings(enabled=True, public_key=_pub(c.key), audience=AUD,
                                                   counts_as=counts_as,
                                                   full_with_several_users=full_with_several_users))
                halogin.add_link(s, "ha-admin", 1)
                if several:
                    halogin.add_link(s, "ha-anna", 2, "Tablet")
                s.commit()
        c.make = make
        yield c


def _go(c, token: str, nxt: str = "/stats"):
    return c.get("/login/ha", params={"token": token, "next": nxt}, follow_redirects=False)


def _logged_in(c) -> bool:
    return c.get("/stats", headers=NAV, follow_redirects=False).status_code == 200


def _refused(r) -> bool:
    return r.status_code == 303 and r.headers["location"].startswith("/login?error=ha")


def _sessions(c) -> list[AuthSession]:
    with c.app.state.factory() as s:
        return list(s.scalars(select(AuthSession).where(AuthSession.auth_at.is_not(None),
                                                        AuthSession.revoked_at.is_(None))))


def test_off_by_default(ha):
    ha.make()
    with session_scope(ha.app.state.factory) as s:
        halogin.save(s, halogin.HaSettings())
    assert _go(ha, make_token(ha.key)).status_code == 404


def test_factor_mode_asks_the_own_second_factor(ha):
    ha.make()
    r = _go(ha, make_token(ha.key))
    assert r.status_code == 303 and r.headers["location"].startswith("/login?next=")
    assert not _logged_in(ha)
    page = ha.get(r.headers["location"]).text
    assert "Home Assistant ✓" in page and 'name="code"' in page and 'name="password"' not in page
    code = auth.totp_code(ha.secrets[1], int(time.time() // 30))
    r = ha.post("/login/totp", headers=ORIGIN, data={"code": code, "next": "/stats"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/stats"
    assert _logged_in(ha)
    [row] = _sessions(ha)
    assert row.via == "ha" and row.owner_id == 1


def test_factor_mode_has_no_recovery_shortcut(ha):
    ha.make()
    with session_scope(ha.app.state.factory) as s, tenancy.as_user(1):
        codes = auth.new_recovery_codes(s)
    r = _go(ha, make_token(ha.key))
    assert "Wiederherstellungscode" not in ha.get(r.headers["location"]).text
    ha.post("/login/recovery", headers=ORIGIN, data={"code": codes[0], "next": "/stats"})
    assert not _logged_in(ha)


def test_full_mode_logs_in_and_keeps_sensitive_actions_for_own_factors(ha):
    ha.make(counts_as="full")
    r = _go(ha, make_token(ha.key), "/stats")
    assert r.status_code == 303 and r.headers["location"] == "/stats"
    assert _logged_in(ha)
    [row] = _sessions(ha)
    assert row.via == "ha"
    settings = auth.AuthSettings(level="password_totp", reauth_send=120)
    assert not auth.is_fresh(row, settings, "send") and auth.is_fresh(row, settings, "settings")
    # the re-login asks the own factors, starting with the password
    page = ha.get("/login?reauth=send&next=/stats").text
    assert 'name="password"' in page and "Erneut anmelden" in page
    r = ha.post("/login/password", headers=ORIGIN, data={"password": PASSWORD[1], "next": "/stats",
                                                          "reauth": "send"}, follow_redirects=False)
    code = auth.totp_code(ha.secrets[1], int(time.time() // 30))
    r = ha.post("/login/totp", headers=ORIGIN, data={"code": code, "next": "/stats", "reauth": "send"},
                follow_redirects=False)
    assert r.headers["location"] == "/stats"
    [row] = _sessions(ha)
    assert row.via is None and auth.is_fresh(row, settings, "send")


def test_replay_is_refused(ha):
    ha.make(counts_as="full")
    token = make_token(ha.key)
    assert _go(ha, token).headers["location"] == "/stats"
    ha.cookies.clear()
    assert _refused(_go(ha, token))
    assert not _logged_in(ha)
    with ha.app.state.factory() as s:
        assert s.scalar(select(HaLoginNonce.nonce)) is not None


@pytest.mark.parametrize("attack", ["audience", "expired", "signature", "unknown", "disabled", "garbage"])
def test_attacks_are_refused(ha, attack):
    ha.make(several=True, counts_as="full", full_with_several_users=True)
    if attack == "disabled":
        with session_scope(ha.app.state.factory) as s:
            s.execute(update(AppUser).where(AppUser.id == 2).values(disabled_at=utcnow()))
    token = {"audience": lambda: make_token(ha.key, sub="ha-anna", aud="https://other.example.org"),
             "expired": lambda: make_token(ha.key, sub="ha-anna", iat=int(time.time()) - 120),
             "signature": lambda: make_token(Ed25519PrivateKey.generate(), sub="ha-anna"),
             "unknown": lambda: make_token(ha.key, sub="ha-nobody"),
             "disabled": lambda: make_token(ha.key, sub="ha-anna"),
             "garbage": lambda: "not-a-token"}[attack]()
    r = _go(ha, token)
    assert _refused(r) and auth.COOKIE not in r.headers.get("set-cookie", "")
    assert not _logged_in(ha) and _sessions(ha) == []
    assert "Anmeldung über Home Assistant nicht möglich" in ha.get(r.headers["location"]).text


def test_several_users_need_a_second_factor_unless_chosen(ha):
    ha.make(several=True, counts_as="full")
    r = _go(ha, make_token(ha.key, sub="ha-anna"))
    assert r.headers["location"].startswith("/login?next=")       # "full" does not apply yet
    page = ha.get(r.headers["location"]).text
    assert 'name="code"' in page and 'name="password"' not in page
    code = auth.totp_code(ha.secrets[1], int(time.time() // 30))    # the admin's code is no use for anna
    ha.post("/login/totp", headers=ORIGIN, data={"code": code, "next": "/stats"})
    assert not _logged_in(ha)
    code = auth.totp_code(ha.secrets[2], int(time.time() // 30))
    ha.post("/login/totp", headers=ORIGIN, data={"code": code, "next": "/stats"})
    assert _logged_in(ha) and _sessions(ha)[0].owner_id == 2

    ha.cookies.clear()
    with session_scope(ha.app.state.factory) as s:
        halogin.save(s, halogin.load(s).model_copy(update={"full_with_several_users": True}))
    r = _go(ha, make_token(ha.key, sub="ha-anna"))
    assert r.headers["location"] == "/stats" and _logged_in(ha)


def test_a_user_cannot_manage_links(ha):
    ha.make(several=True, counts_as="full", full_with_several_users=True)
    assert _go(ha, make_token(ha.key, sub="ha-anna")).headers["location"] == "/stats"
    r = ha.post("/settings/security/ha/links", headers=ORIGIN, follow_redirects=False,
                data={"ha_user_id": "ha-mine", "user_id": "1"})
    assert r.status_code in (303, 401, 403) and "saved" not in r.headers.get("location", "")
    ha.post("/settings/security/ha", headers=ORIGIN, data={"enabled": "on", "audience": AUD,
                                                           "counts_as": "full", "full_with_several_users": "on"})
    with ha.app.state.factory() as s:
        assert sorted(s.scalars(select(HaLink.ha_user_id))) == ["ha-admin", "ha-anna"]
    assert "Home-Assistant-Benutzer" not in ha.get("/settings/security").text


def test_row_level_security(ha):
    if not ha.pg:
        pytest.skip("Postgres only")
    ha.make(several=True)
    with session_scope(ha.app.state.factory) as s:
        s.add(HaLoginNonce(nonce="n" * 20, used_at=utcnow(), expires_at=utcnow() + timedelta(minutes=1)))
    factory = ha.app.state.factory
    with tenancy.as_user(2), factory() as s:
        assert s.execute(text("SELECT count(*) FROM ha_link")).scalar() == 0
        assert s.execute(text("SELECT count(*) FROM ha_login_nonce")).scalar() == 0
        assert s.execute(text("DELETE FROM ha_link")).rowcount == 0
        with pytest.raises(Exception, match="row-level security"):
            s.execute(text("INSERT INTO ha_link (ha_user_id, user_id, note, created_at) "
                           "VALUES ('evil', 2, '', now())"))
        s.rollback()
    with tenancy.as_user(1), factory() as s:
        assert s.execute(text("SELECT count(*) FROM ha_link")).scalar() == 2       # admin
        assert s.execute(text("SELECT count(*) FROM ha_login_nonce")).scalar() == 0  # system only
        assert s.execute(text("DELETE FROM ha_login_nonce")).rowcount == 0


def test_removing_a_user_or_its_login_drops_the_link(ha):
    ha.make(several=True)
    with session_scope(ha.app.state.factory) as s:
        anna = s.get(AppUser, 2)
        users.reset_login(s, anna)
    with ha.app.state.factory() as s:
        assert list(s.scalars(select(HaLink.ha_user_id))) == ["ha-admin"]
    with session_scope(ha.app.state.factory) as s:
        halogin.add_link(s, "ha-anna", 2)
    with session_scope(ha.app.state.factory) as s:
        users.delete_user(s, s.get(AppUser, 2))
    with ha.app.state.factory() as s:
        assert list(s.scalars(select(HaLink.ha_user_id))) == ["ha-admin"]


# --------------------------------------------------------- settings page
@pytest.fixture
def web(tmp_path, monkeypatch, factory):
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    with TestClient(webapp.app) as c:
        c.factory = factory
        yield c


def test_settings_page_and_links(web, key):
    page = web.get("/settings/security").text
    assert "Anmeldung über Home Assistant" in page and "Noch keiner hinterlegt" in page
    r = web.post("/settings/security/ha", headers=ORIGIN, data={"enabled": "on", "public_key": "", "audience": AUD})
    assert "fehlen Schlüssel oder Adresse" in r.text
    r = web.post("/settings/security/ha", headers=ORIGIN, data={"public_key": "kein-schluessel", "audience": AUD})
    assert "Kein gültiger Ed25519-Schlüssel" in r.text
    r = web.post("/settings/security/ha", headers=ORIGIN, data={"audience": "mail.example.org"})
    assert "https://name[:port]" in r.text
    pem = key.public_key().public_bytes(serialization.Encoding.PEM,
                                        serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    r = web.post("/settings/security/ha", headers=ORIGIN, data={
        "enabled": "on", "public_key": pem, "audience": AUD + "/", "max_age": "500", "counts_as": "full"})
    assert "Gespeichert" in r.text and halogin.key_fingerprint(_pub(key)) in r.text
    with web.factory() as s:
        saved = halogin.load(s)
    assert saved.public_key == _pub(key) and saved.audience == AUD and saved.max_age == 60
    assert saved.counts_as == "full" and not saved.full_with_several_users
    # saving again without a key keeps the key
    web.post("/settings/security/ha", headers=ORIGIN, data={"enabled": "on", "audience": AUD})
    with web.factory() as s:
        assert halogin.load(s).public_key == _pub(key) and halogin.load(s).counts_as == "factor"

    r = web.post("/settings/security/ha/links", headers=ORIGIN, data={"ha_user_id": " abc123 ", "user_id": "1",
                                                                      "note": "Küche"})
    assert "abc123" in r.text and "Küche" in r.text
    r = web.post("/settings/security/ha/links", headers=ORIGIN, data={"ha_user_id": "abc123", "user_id": "1"})
    assert "schon verknüpft" in r.text
    r = web.post("/settings/security/ha/links", headers=ORIGIN, data={"ha_user_id": "x", "user_id": "99"})
    assert "Benutzer nicht gefunden" in r.text
    with web.factory() as s:
        link = s.scalar(select(HaLink))
    web.post(f"/settings/security/ha/links/{link.id}/delete", headers=ORIGIN)
    with web.factory() as s:
        assert s.scalar(select(HaLink)) is None
    r = web.post("/settings/security/ha", headers=ORIGIN, data={"remove_key": "on", "enabled": "on",
                                                               "audience": AUD})
    with web.factory() as s:
        assert halogin.load(s).public_key == "" and not halogin.load(s).enabled


def test_settings_page_in_english(web):
    r = web.post("/settings", headers=ORIGIN, data={
        "language": "en", "layout": "three_column", "theme": "system", "density": "comfortable",
        "page_size": "50", "visible_tabs": ["message"]})
    assert "Saved" in r.text
    page = web.get("/settings/security").text
    assert "3. Sign-in through Home Assistant" in page and "One factor (recommended)" in page
    r = web.post("/settings/security/ha", headers=ORIGIN, data={"audience": "nope"})
    assert "The address must look like https://name[:port]." in r.text


def test_migration_down_and_up(tmp_path):
    from alembic import command

    from mailanalyzer.db import alembic_config, init_db, make_engine
    engine = make_engine(f"sqlite:///{tmp_path}/m.db")
    init_db(engine)
    with engine.begin() as conn:
        command.downgrade(alembic_config(conn), "0024")
    with engine.begin() as conn:
        assert "ha_link" not in {r[0] for r in conn.execute(text("SELECT name FROM sqlite_master"))}
    init_db(engine)
    with engine.begin() as conn:
        assert {"ha_link", "ha_login_nonce"} <= {r[0] for r in conn.execute(text("SELECT name FROM sqlite_master"))}


def test_passkey_hint_only_in_the_home_assistant_app(web):
    """iPhone/iPad/Android/Mac app of Home Assistant: passkeys are refused there at once –
    a clear hint instead of "Cancelled" (SR7 C7). Browsers see nothing of it."""
    hint = "In der Home-Assistant-App lassen sich Passkeys nicht einrichten"
    assert hint not in web.get("/settings/security").text
    ios = "Home Assistant/2025.11 (io.robbie.HomeAssistant; build:1; iOS 18.1.0) Mozilla/5.0 (iPhone)"
    assert hint in web.get("/settings/security", headers={"user-agent": ios}).text
    js = web.get("/static/auth.js").text
    assert "Home Assistant\\/" in js and "In der Home-Assistant-App gehen Passkeys nicht" in js
