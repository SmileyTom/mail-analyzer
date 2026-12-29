from __future__ import annotations

import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from mailanalyzer import auth
from mailanalyzer.config import AppConfig
from mailanalyzer.db import session_scope
from mailanalyzer.models import AuthCredential, AuthSession, utcnow

ORIGIN = {"origin": "http://testserver"}
NAV = {"sec-fetch-mode": "navigate", "sec-fetch-site": "same-origin"}
PW = "correct horse battery"


# ------------------------------------------------------------------- units
def test_password_hash_roundtrip():
    h = auth.hash_password("geheim-123456")
    assert h.startswith("scrypt$") and auth.verify_password("geheim-123456", h)
    assert not auth.verify_password("geheim-123457", h)
    assert not auth.verify_password("x", "garbage")


def test_totp_window_and_replay():
    secret = auth.new_totp_secret()
    now = 1_700_000_000
    code = auth.totp_code(secret, now // 30)
    counter = auth.totp_match(secret, code, now)
    assert counter == now // 30
    assert auth.totp_match(secret, code, now + 30) == counter       # one step late is fine
    assert auth.totp_match(secret, code, now + 90) is None          # too late
    assert auth.totp_match(secret, code, now, last_counter=counter) is None  # no replay
    assert auth.totp_match(secret, "12345", now) is None


def test_rfc6238_vector():
    # RFC 6238 test secret "12345678901234567890" (SHA-1), T=59 → 94287082 (8 digits) → 287082
    import base64
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert auth.totp_code(secret, 59 // 30) == "287082"


def test_paths_and_next_factors():
    s = auth.AuthSettings(level="passkey", passkey_fallback=True)
    assert s.paths() == [["passkey"], ["password", "totp"]]
    assert auth.next_factors(s.paths(), []) == ["passkey", "password"]
    assert auth.next_factors(s.paths(), ["password"]) == ["totp"]
    assert auth.is_complete(s.paths(), ["passkey"]) and not auth.is_complete(s.paths(), ["password"])
    t = auth.AuthSettings(level="password_passkey_totp")
    assert auth.next_factors(t.paths(), ["password"]) == ["passkey"]
    assert auth.AuthSettings(level="passkey", passkey_fallback=False).paths() == [["passkey"]]


def test_recovery_codes_work_once(factory):
    with session_scope(factory) as s:
        codes = auth.new_recovery_codes(s)
    assert len(codes) == 10
    with session_scope(factory) as s:
        assert auth.use_recovery_code(s, codes[0].upper())
    with session_scope(factory) as s:
        assert not auth.use_recovery_code(s, codes[0])
        assert auth.recovery_left(s) == 9


# --------------------------------------------------------------------- web
@pytest.fixture
def web(tmp_path, monkeypatch, factory):
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    webapp._failures.clear()
    with TestClient(webapp.app) as c:
        c.factory = factory
        yield c


def _setup_password_totp(web) -> str:
    assert web.post("/settings/security/password", headers=ORIGIN,
                    data={"password": PW, "password2": PW}).status_code == 200
    r = web.post("/settings/security/totp/start", headers=ORIGIN, data={"name": "iPhone"},
                 follow_redirects=False)
    cred_id = int(r.headers["location"].split("totp=")[1].split("#")[0])
    page = web.get(f"/settings/security?totp={cred_id}").text
    assert "<svg" in page                         # QR code
    with web.factory() as s:
        secret = s.get(AuthCredential, cred_id).data["secret"]
    code = auth.totp_code(secret, int(time.time() // 30) - 1)
    r = web.post("/settings/security/totp/confirm", headers=ORIGIN, data={"id": cred_id, "code": code})
    assert "Gespeichert" in r.text
    return secret


def test_no_protection_by_default(web):
    assert web.get("/mail").status_code == 200
    assert "Kein Schutz" in web.get("/settings/security").text


def test_level_needs_factors_first(web):
    r = web.post("/settings/security/level", headers=ORIGIN, data={"level": "password_totp"})
    assert "Zuerst einrichten" in r.text and "Einmalcode" in r.text
    with web.factory() as s:
        assert auth.load_settings(s) is None


def test_full_login_flow(web, tmp_path):
    secret = _setup_password_totp(web)
    r = web.post("/settings/security/level", headers=ORIGIN, data={
        "level": "password_totp", "idle_hours": "12", "max_days": "30", "reauth_send": "120",
        "reauth_settings": "0", "reauth_security": "15", "reauth_actions": "0"}, follow_redirects=False)
    assert r.status_code == 303 and auth.COOKIE in r.headers.get("set-cookie", "")
    assert web.get("/mail").status_code == 200          # switched on → still logged in

    from mailanalyzer.web import app as webapp
    with TestClient(webapp.app) as other:
        r = other.get("/mail?view=inbox", headers=NAV, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/login?next=")
        r = other.get("/messages/1/pane")                # fetch from app.js
        assert r.status_code == 401 and r.json()["login"].startswith("/login")
        assert other.get("/static/app.css").status_code == 200
        assert other.get("/healthz").status_code == 200

        page = other.get("/login?next=/stats").text
        assert 'name="password"' in page and 'name="code"' not in page
        r = other.post("/login/password", headers=ORIGIN, data={"password": "wrong", "next": "/stats"})
        assert "Passwort falsch" in r.text
        r = other.post("/login/totp", headers=ORIGIN, data={"code": "123456", "next": "/stats"})
        assert "Passwort" in r.text                      # TOTP not allowed before the password
        r = other.post("/login/password", headers=ORIGIN, data={"password": PW, "next": "/stats"})
        assert 'name="code"' in r.text and "Passwort ✓" in r.text
        code = auth.totp_code(secret, int(time.time() // 30))
        r = other.post("/login/totp", headers=ORIGIN, data={"code": code, "next": "/stats"},
                       follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/stats"
        assert other.get("/stats").status_code == 200
        # the same code cannot be used again (replay)
        with web.factory() as s:
            assert not auth.check_totp(s, code)

        # logout
        assert other.post("/logout", headers=ORIGIN, follow_redirects=False).status_code == 303
        assert other.get("/mail", headers=NAV, follow_redirects=False).status_code == 303


def test_idle_timeout_and_reauth(web):
    assert web.post("/settings/security/password", headers=ORIGIN,
                    data={"password": PW, "password2": PW}).status_code == 200
    web.post("/settings/security/level", headers=ORIGIN, data={
        "level": "password", "idle_hours": "12", "max_days": "30", "reauth_send": "120",
        "reauth_settings": "5", "reauth_security": "15", "reauth_actions": "0"})
    assert web.get("/settings").status_code == 200
    with session_scope(web.factory) as s:
        row = s.scalar(select(AuthSession).where(AuthSession.auth_at.is_not(None)))
        row.auth_at = utcnow() - timedelta(minutes=10)
    r = web.get("/settings", headers=NAV, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login?reauth=settings")
    assert web.get("/mail").status_code == 200           # browsing is still fine
    page = web.get(r.headers["location"]).text
    assert "Erneut anmelden" in page
    r = web.post("/login/password", headers=ORIGIN, data={"password": PW, "next": "/settings",
                                                          "reauth": "settings"}, follow_redirects=False)
    assert r.headers["location"] == "/settings"
    assert web.get("/settings").status_code == 200
    # idle timeout
    with session_scope(web.factory) as s:
        row = s.scalar(select(AuthSession).where(AuthSession.auth_at.is_not(None),
                                                 AuthSession.revoked_at.is_(None)))
        row.last_seen_at = utcnow() - timedelta(hours=13)
    assert web.get("/mail", headers=NAV, follow_redirects=False).status_code == 303


def test_no_open_redirect(web):
    from mailanalyzer.web.authweb import safe_next
    assert safe_next("//evil.example/x") == "/mail?view=inbox"
    assert safe_next("https://evil.example") == "/mail?view=inbox"
    assert safe_next("/stats?days=7") == "/stats?days=7"
    assert safe_next("/login?next=/x") == "/mail?view=inbox"
    # browsers drop tabs and line breaks: "/<tab>/evil.example" is "//evil.example" to them (F8-02)
    for c in "\t\r\n\x0b\x00\x7f":
        assert safe_next(f"/{c}/evil.example") == "/mail?view=inbox"
    assert safe_next("/mail?q=a b") == "/mail?q=a b"          # a space inside is no trick


def test_cannot_remove_last_required_factor(web):
    _setup_password_totp(web)
    web.post("/settings/security/level", headers=ORIGIN, data={"level": "password_totp"})
    with web.factory() as s:
        cred = s.scalar(select(AuthCredential).where(AuthCredential.kind == "totp"))
    r = web.post(f"/settings/security/credentials/{cred.id}/delete", headers=ORIGIN)
    assert "zuerst Schutzstufe ändern" in r.text


def test_passkey_registration_options(web):
    r = web.post("/settings/security/passkey/options", headers=ORIGIN)
    data = r.json()
    assert data["rp"]["id"] == "testserver" and data["challenge"]
    r = web.post("/settings/security/passkey", headers=ORIGIN, json={"credential": {}, "name": "x"})
    assert r.status_code == 400


def test_recovery_code_replaces_second_factor(web):
    _setup_password_totp(web)
    web.post("/settings/security/level", headers=ORIGIN, data={"level": "password_totp"})
    r = web.post("/settings/security/recovery", headers=ORIGIN)
    codes = [c.strip() for c in r.text.split('<ol class="codes mono">')[1].split("</ol>")[0]
             .replace("<li>", "").split("</li>") if c.strip()]
    assert len(codes) == 10
    from mailanalyzer.web import app as webapp
    with TestClient(webapp.app) as other:
        other.post("/login/password", headers=ORIGIN, data={"password": PW, "next": "/stats"})
        r = other.post("/login/recovery", headers=ORIGIN, data={"code": codes[3], "next": "/stats"},
                       follow_redirects=False)
        assert r.headers["location"] == "/stats"


def test_admin_reset(web, monkeypatch, tmp_path):
    _setup_password_totp(web)
    web.post("/settings/security/level", headers=ORIGIN, data={"level": "password_totp"})
    from mailanalyzer import admin
    monkeypatch.setattr(admin, "_factory", lambda: web.factory)
    assert admin.cmd_reset(web.factory, disable=False, password="a-new-password-123") == 0
    with web.factory() as s:
        assert auth.load_settings(s).level == "password"
        assert auth.check_password(s, "a-new-password-123")
    assert web.get("/mail", headers=NAV, follow_redirects=False).status_code == 303  # sessions revoked
    assert admin.cmd_reset(web.factory, disable=True, password=None) == 0
    assert web.get("/mail").status_code == 200


# ------------------------------------------------- software passkey (WebAuthn)
class SoftAuthenticator:
    """Minimal 'none'-attestation authenticator with an EC P-256 key."""

    def __init__(self, rp_id: str = "testserver", origin: str = "http://testserver"):
        import os
        from cryptography.hazmat.primitives.asymmetric import ec
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cred_id = os.urandom(16)
        self.rp_id, self.origin, self.count = rp_id, origin, 0

    @staticmethod
    def b64(b: bytes) -> str:
        import base64
        return base64.urlsafe_b64encode(b).rstrip(b"=").decode()

    def _client_data(self, kind: str, challenge: str) -> bytes:
        import json
        return json.dumps({"type": kind, "challenge": challenge, "origin": self.origin}).encode()

    def _auth_data(self, flags: int, attested: bytes = b"") -> bytes:
        import hashlib
        import struct
        self.count += 1
        return hashlib.sha256(self.rp_id.encode()).digest() + bytes([flags]) + struct.pack(">I", self.count) + attested

    def create(self, options: dict) -> dict:
        import cbor2
        import struct
        nums = self.key.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: nums.x.to_bytes(32, "big"), -3: nums.y.to_bytes(32, "big")})
        attested = b"\0" * 16 + struct.pack(">H", len(self.cred_id)) + self.cred_id + cose
        auth_data = self._auth_data(0x45, attested)   # UP | UV | AT
        att = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
        return {"id": self.b64(self.cred_id), "rawId": self.b64(self.cred_id), "type": "public-key",
                "response": {"clientDataJSON": self.b64(self._client_data("webauthn.create", options["challenge"])),
                             "attestationObject": self.b64(att), "transports": ["internal"]},
                "clientExtensionResults": {}}

    def get(self, options: dict) -> dict:
        import hashlib
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        assert any(c["id"] == self.b64(self.cred_id) for c in options.get("allowCredentials", []))
        cd = self._client_data("webauthn.get", options["challenge"])
        auth_data = self._auth_data(0x05)              # UP | UV
        sig = self.key.sign(auth_data + hashlib.sha256(cd).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": self.b64(self.cred_id), "rawId": self.b64(self.cred_id), "type": "public-key",
                "response": {"clientDataJSON": self.b64(cd), "authenticatorData": self.b64(auth_data),
                             "signature": self.b64(sig)},
                "clientExtensionResults": {}}


def test_passkey_only_login(web):
    dev = SoftAuthenticator()
    opts = web.post("/settings/security/passkey/options", headers=ORIGIN).json()
    r = web.post("/settings/security/passkey", headers=ORIGIN, json={"credential": dev.create(opts), "name": "Mac"})
    assert r.json() == {"ok": True}
    assert "Mac" in web.get("/settings/security").text
    r = web.post("/settings/security/level", headers=ORIGIN, data={"level": "passkey", "passkey_fallback": "on"})
    assert "Zuerst einrichten" in r.text and "Einmalcode" in r.text   # fallback needs password + TOTP
    web.post("/settings/security/level", headers=ORIGIN, data={"level": "passkey"})  # no fallback
    with web.factory() as s:
        assert auth.load_settings(s).level == "passkey"

    from mailanalyzer.web import app as webapp
    with TestClient(webapp.app) as other:
        assert "Mit Passkey anmelden" in other.get("/login?next=/stats").text
        opts = other.post("/login/passkey/options", headers=ORIGIN).json()
        assert opts["userVerification"] == "required"
        r = other.post("/login/passkey", headers=ORIGIN, json={"credential": dev.get(opts), "next": "/stats"})
        assert r.json() == {"ok": True, "next": "/stats"}
        assert other.get("/stats").status_code == 200
        # a replayed assertion is refused (challenge used up)
        other.cookies.clear()
        opts2 = other.post("/login/passkey/options", headers=ORIGIN).json()
        bad = dev.get(opts)  # signed over the old challenge
        assert other.post("/login/passkey", headers=ORIGIN, json={"credential": bad}).status_code == 400
        # every challenge is single-use, also after a failure
        assert other.post("/login/passkey", headers=ORIGIN, json={"credential": dev.get(opts2)}).status_code == 400
        opts3 = other.post("/login/passkey/options", headers=ORIGIN).json()
        assert other.post("/login/passkey", headers=ORIGIN, json={"credential": dev.get(opts3)}).json()["ok"]
        # a tab in the target: browsers would make "//evil.example" of it in the script (F8-02)
        other.cookies.clear()
        page = other.get("/login?next=%2F%09%2Fevil.example").text
        assert "evil.example" not in page
        opts4 = other.post("/login/passkey/options", headers=ORIGIN).json()
        r = other.post("/login/passkey", headers=ORIGIN, json={"credential": dev.get(opts4), "next": "/\t/evil.example"})
        assert r.json() == {"ok": True, "next": "/mail?view=inbox"}


def test_second_factor_either_passkey_or_totp(web):
    s = auth.AuthSettings(level="password_passkey_or_totp")
    assert auth.next_factors(s.paths(), ["password"]) == ["passkey", "totp"]
    secret = _setup_password_totp(web)            # only TOTP set up, no passkey: enough
    r = web.post("/settings/security/level", headers=ORIGIN, data={"level": "password_passkey_or_totp"})
    assert "Gespeichert" in r.text
    from mailanalyzer.web import app as webapp
    with TestClient(webapp.app) as other:
        r = other.post("/login/password", headers=ORIGIN, data={"password": PW, "next": "/stats"})
        assert "Mit Passkey anmelden" in r.text and 'name="code"' in r.text and "oder" in r.text
        code = auth.totp_code(secret, int(time.time() // 30))
        r = other.post("/login/totp", headers=ORIGIN, data={"code": code, "next": "/stats"},
                       follow_redirects=False)
        assert r.headers["location"] == "/stats"
    # the TOTP may not be removed while it is the only second factor
    with web.factory() as s2:
        cred = s2.scalar(select(AuthCredential).where(AuthCredential.kind == "totp"))
    assert "zuerst Schutzstufe ändern" in web.post(
        f"/settings/security/credentials/{cred.id}/delete", headers=ORIGIN).text


def test_either_level_needs_one_second_factor(web):
    web.post("/settings/security/password", headers=ORIGIN, data={"password": PW, "password2": PW})
    r = web.post("/settings/security/level", headers=ORIGIN, data={"level": "password_passkey_or_totp"})
    assert "Zuerst einrichten" in r.text


def test_security_area_always_asks_for_a_factor(web):
    secret = _setup_password_totp(web)
    web.post("/settings/security/level", headers=ORIGIN, data={"level": "password_totp"})
    nav = {"sec-fetch-mode": "navigate"}
    assert "Schutzstufe" in web.get("/settings/security", headers=nav).text   # unlocked right after setup
    web.get("/mail", headers=nav)                                             # leaving the area …
    r = web.get("/settings/security", headers=nav, follow_redirects=False)
    assert r.headers["location"] == "/settings/security/unlock"                # … locks it again
    page = web.get("/settings/security/unlock").text
    assert "Einmalcode" in page and 'name="password"' not in page              # a real second factor
    r = web.post("/settings/security/unlock/totp", headers=ORIGIN, data={"code": "000000"})
    assert "Code ungültig" in r.text
    # actions need the unlock as well
    assert web.post("/settings/security/recovery", headers=ORIGIN).status_code == 401
    code = auth.totp_code(secret, int(time.time() // 30))
    r = web.post("/settings/security/unlock/totp", headers=ORIGIN, data={"code": code})
    assert r.url.path == "/settings/security" and "Schutzstufe" in r.text
    assert web.post("/settings/security/recovery", headers=ORIGIN).status_code == 200


def test_security_unlock_with_password_when_no_second_factor(web):
    assert web.post("/settings/security/password", headers=ORIGIN,
                    data={"password": PW, "password2": PW}).status_code == 200
    web.post("/settings/security/level", headers=ORIGIN, data={"level": "password"})
    web.get("/stats", headers={"sec-fetch-mode": "navigate"})
    assert 'name="password"' in web.get("/settings/security", headers={"sec-fetch-mode": "navigate"}).text
    r = web.post("/settings/security/unlock/password", headers=ORIGIN, data={"password": PW})
    assert r.url.path == "/settings/security"


def test_ipv6_addresses_of_one_network_share_a_counter():
    """A8-08: every IPv6 address had a counter of its own – as many tries as addresses."""
    import time
    from mailanalyzer.web import app as webapp
    webapp._failures.clear()
    assert webapp._net("2001:db8:1:2:aaaa::1") == webapp._net("2001:db8:1:2:bbbb::9") == "2001:db8:1:2::/64"
    assert webapp._net("2001:db8:1:3::1") != webapp._net("2001:db8:1:2::1")
    assert webapp._net("192.0.2.7") == "192.0.2.7" and webapp._net("::ffff:192.0.2.7") == "::ffff:192.0.2.7"
    assert webapp._net("user:anna") == "user:anna" and webapp._net("uid:2") == "uid:2"
    now = time.monotonic()
    for i in range(webapp.LOGIN_MAX_FAILURES):
        webapp._record_failure(f"2001:db8:1:2::{i + 1:x}", now)
    assert webapp._blocked("2001:db8:1:2:ffff::1", now)
    assert not webapp._blocked("2001:db8:1:3::1", now)
    assert webapp.ip_user_key("2001:db8:1:2::5", "Anna") == "ipuser:2001:db8:1:2::/64|anna"
    webapp._failures.clear()
    webapp._lockouts.clear()
