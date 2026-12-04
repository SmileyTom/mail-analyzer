"""Phase 6d: setup wizard and provider detection."""

from __future__ import annotations

import re
import time

import pytest
from fastapi.testclient import TestClient

from mailanalyzer import auth, detect, secretbox
from mailanalyzer.config import AppConfig


# -------------------------------------------------------------------- detect
class _Rec:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeResolver:
    def __init__(self, answers):
        self.answers, self.lifetime = answers, 0

    def resolve(self, name, rtype):
        key = (name, rtype)
        if key not in self.answers:
            raise detect.dns.resolver.NXDOMAIN()
        return self.answers[key]


def test_detect_known_domains_mx_and_srv(monkeypatch):
    assert detect.detect("Max@GMX.de") == {"preset": "gmx", "source": "domain"}
    assert detect.detect("a@icloud.com")["preset"] == "icloud"
    assert detect.detect("no-address") is None
    answers = {
        ("firma.de", "MX"): [_Rec(exchange="mx00.kundenserver.de.")],
        ("workspace.example", "MX"): [_Rec(exchange="aspmx.l.google.com.")],
        ("own.example", "MX"): [_Rec(exchange="mx.own.example.")],
        ("_imaps._tcp.own.example", "SRV"): [_Rec(target="imap.own.example.", port=993, priority=0, weight=1)],
    }
    monkeypatch.setattr(detect, "_resolver", lambda timeout: FakeResolver(answers))
    assert detect.detect("me@firma.de")["preset"] == "ionos"
    assert detect.detect("me@workspace.example")["preset"] == "gmail"
    assert detect.detect("me@own.example") == {"host": "imap.own.example", "port": 993, "tls": "implicit",
                                               "source": "srv"}
    assert detect.detect("me@unknown.example") is None


# ---------------------------------------------------------------------- web
@pytest.fixture
def make_client(tmp_path, monkeypatch):
    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    monkeypatch.delenv("MA_SETUP", raising=False)
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    monkeypatch.setenv("MA_CONFIG", str(tmp_path / "missing.yaml"))
    monkeypatch.setenv("MA_SETUP_TOKEN", "the-token")
    secretbox.clear_cache()
    from mailanalyzer.web import setupweb
    monkeypatch.setattr(setupweb, "_gateways", lambda: frozenset({"172.17.0.1"}))   # Docker network
    clients = []

    def make(base_url="http://localhost:8080", config=None, peer="172.17.0.1"):
        # peer: with Docker the browser on the host arrives from the network's gateway
        webapp.app.state.config = config or AppConfig(data_dir=str(tmp_path))
        c = TestClient(webapp.app, base_url=base_url, client=(peer, 50000))
        c.__enter__()
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.__exit__(None, None, None)
    secretbox.clear_cache()


def origin(c):
    return {"origin": str(c.base_url).rstrip("/")}


def post(c, **data):
    return c.post("/setup", headers=origin(c), data=data)


def test_existing_install_skips_wizard(make_client, tmp_path):
    from mailanalyzer.config import AccountConfig
    cfg = AppConfig(data_dir=str(tmp_path), accounts=[AccountConfig(
        id="x", preset="gmx", username="x@gmx.net", password_env="X")])
    c = make_client(config=cfg)
    assert c.app.state.setup_pending is False
    assert "/setup" not in str(c.get("/").url)


def test_token_required_when_not_localhost(make_client):
    c = make_client(base_url="http://192.168.1.20:8080")
    r = c.get("/setup")
    assert r.status_code == 403 and "Einrichtung geschützt" in r.text
    assert c.get("/settings").status_code == 403            # everything, not only /setup
    assert c.get("/healthz").status_code == 200
    r = c.get("/setup?token=wrong")
    assert r.status_code == 403
    r = c.get("/setup?token=the-token")                     # sets the cookie, then works
    assert r.status_code == 200 and "Willkommen" in r.text
    assert c.get("/settings").status_code == 200
    # a DNS rebinding page uses its own host name → blocked as well
    c2 = make_client(base_url="http://evil.example")
    assert c2.get("/setup").status_code == 403


def test_localhost_name_alone_is_not_enough(make_client):
    # "Host: localhost" can be sent by anybody who reaches the port
    c = make_client(peer="203.0.113.5")
    assert c.get("/setup").status_code == 403
    # a reverse proxy in between (e.g. without ProxyPreserveHost) needs the token as well
    c2 = make_client()
    assert c2.get("/setup", headers={"X-Forwarded-For": "203.0.113.5"}).status_code == 403
    assert c2.get("/setup").status_code == 200
    c3 = make_client(peer="127.0.0.1")
    assert c3.get("/setup").status_code == 200
    # another machine in the same private network is not local (SR4 D4-10)
    for peer in ("192.168.1.50", "10.0.0.7", "172.17.0.5"):
        assert make_client(peer=peer).get("/setup").status_code == 403, peer
    assert make_client(peer="::1").get("/setup").status_code == 200


def test_gateway_is_read_from_the_routing_table(tmp_path, monkeypatch):
    from mailanalyzer.web import setupweb
    route = tmp_path / "route"
    route.write_text("Iface\tDestination\tGateway \tFlags\n"
                     "eth0\t00000000\t010011AC\t0003\n"
                     "eth0\t000011AC\t00000000\t0001\n")
    monkeypatch.setattr(setupweb, "ROUTE_FILE", str(route))
    setupweb._gateways.cache_clear()
    try:
        assert setupweb._gateways() == {"172.17.0.1"}
    finally:
        setupweb._gateways.cache_clear()


def test_upload_profile_flow(make_client):
    c = make_client()
    r = c.get("/")
    assert r.url.path == "/setup" and "Willkommen bei mail-analyzer" in r.text
    r = post(c, step="welcome", language="de")
    assert "Wofür möchtest du" in r.text
    r = post(c, step="profile", profile="upload")
    assert "Kein Schutz" in r.text                          # allowed: upload only + localhost
    r = post(c, step="protection", choice="none")
    assert "Darstellung" in r.text and "Postfächer verbinden" not in r.text
    r = post(c, step="display", layout="three_column", block_remote_content="on", retention_days="14")
    assert "Fertig eingerichtet" in r.text
    r = post(c, step="done")
    assert r.url.path == "/mail" and "view=uploads" in str(r.url)
    assert c.app.state.setup_pending is False
    assert not c.app.state.config.compose.enabled
    assert "Mail hierher ziehen" in c.get("/").text


def test_client_profile_flow_with_totp_and_backup(make_client):
    c = make_client()
    post(c, step="welcome", language="de")
    r = post(c, step="profile", profile="client")
    assert "Kein Schutz" not in r.text and "empfohlen" in r.text
    assert c.app.state.config.compose.enabled
    r = post(c, step="protection", choice="none")            # refused for this profile
    assert "Ohne Schutz geht es nur" in r.text
    r = post(c, step="protection", choice="2fa", password="ein-langes-passwort", password2="ein-langes-passwort")
    assert "QR-Code" in r.text
    secret = re.search(r"Code zum Abtippen: <code>([A-Z2-7]+)</code>", r.text).group(1)
    r = post(c, step="protection", action="totp_confirm", code="000000")
    assert "Code ungültig" in r.text
    code = auth.totp_code(secret, int(time.time()) // 30)
    r = post(c, step="protection", action="totp_confirm", code=code)
    assert "Wiederherstellungscodes" in r.text
    with c.app.state.factory() as s:
        assert auth.load_settings(s).level == "password_passkey_or_totp"
    r = post(c, step="protection", action="keep")             # still logged in (session cookie)
    assert "Postfächer verbinden" in r.text
    assert "Postfach hinzufügen" in c.get("/settings/accounts/new?setup=1").text
    r = post(c, step="accounts")
    assert "Backup einrichten" in r.text
    r = post(c, step="backup", action="generate")
    pw = re.search(r'class="secret-box"><code>([^<]+)</code>', r.text).group(1)
    assert len(pw) >= 16
    r = post(c, step="backup", action="confirm", stored="on", last4="xxxx", run_at="02:30", target_dir="/backup")
    assert "letzten 4 Zeichen" in r.text
    r = post(c, step="backup", action="confirm", stored="on", last4=pw[-4:], run_at="02:30", target_dir="/backup")
    assert "Darstellung" in r.text
    cfg = c.app.state.config
    assert cfg.backup.enabled and cfg.backup.run_at == "02:30" and cfg.backup.password() == pw
    post(c, step="display", layout="three_column", block_remote_content="on", retention_days="30")
    r = post(c, step="done")
    assert r.url.path == "/status"
    # re-running needs a fresh login like the settings; the session is fresh here
    assert "Willkommen" in c.post("/setup/restart", headers=origin(c)).text


def test_protection_step_can_go_back_and_choose_passkey(make_client):
    c = make_client()
    post(c, step="welcome", language="de")
    post(c, step="profile", profile="client")
    r = post(c, step="protection", choice="2fa", password="ein-langes-passwort", password2="ein-langes-passwort")
    assert "QR-Code" in r.text and "Anderen Schutz wählen" in r.text
    r = post(c, step="protection", action="change")                  # back to the choice
    assert "Passwort + Passkey" in r.text and "leer lassen = bisheriges Passwort" in r.text
    from mailanalyzer.models import AuthCredential
    with c.app.state.factory() as s:
        assert not s.query(AuthCredential).filter_by(kind="totp").count()   # abandoned TOTP removed
    r = post(c, step="protection", choice="passkey")                  # password kept
    assert "passkey-register" in r.text and 'data-next="/setup?step=protection"' in r.text
    # the passkey endpoints are unlocked for this session
    assert c.post("/settings/security/passkey/options", headers=origin(c)).json()["challenge"]
    r = post(c, step="protection", action="passkey_done")
    assert "Noch kein Passkey eingerichtet" in r.text
    r = post(c, step="protection", action="switch_totp")
    assert "QR-Code" in r.text
    # visited steps are links
    assert '<a href="/setup?step=profile">' in r.text


def test_admin_reset_clears_unfinished_totp(make_client):
    from mailanalyzer import admin
    from mailanalyzer.models import AuthCredential
    c = make_client()
    post(c, step="welcome", language="de")
    post(c, step="profile", profile="client")
    post(c, step="protection", choice="2fa", password="ein-langes-passwort", password2="ein-langes-passwort")
    admin.cmd_reset(c.app.state.factory, disable=True, password=None)
    with c.app.state.factory() as s:
        assert not s.query(AuthCredential).filter_by(pending=True).count()
    assert "Passwort + Passkey" in c.get("/setup?step=protection").text
