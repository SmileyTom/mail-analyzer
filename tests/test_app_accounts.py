"""Phase 6c: accounts, features and backup managed in the app."""

from __future__ import annotations

import re

import base64
import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from mailanalyzer import appconfig, secretbox
from mailanalyzer.config import AccountConfig, AppConfig, BackupConfig, ComposeConfig
from mailanalyzer.db import session_scope
from mailanalyzer.models import AccountRecord, Setting

ORIGIN = {"origin": "http://testserver"}


@pytest.fixture(autouse=True)
def _no_env_key(monkeypatch):
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    secretbox.clear_cache()
    yield
    secretbox.clear_cache()


def file_account(acc_id="filebox", env="FILE_PW") -> AccountConfig:
    return AccountConfig(id=acc_id, name="Datei", preset="gmx", username=f"{acc_id}@gmx.net",
                         password_env=env, mode="read_write")


# ------------------------------------------------------------------ secretbox
def test_secretbox_roundtrip_and_binding(tmp_path):
    key = secretbox.load_key(tmp_path)
    assert (tmp_path / "secret.key").stat().st_mode & 0o777 == 0o600
    assert secretbox.load_key(tmp_path) == key
    token = secretbox.encrypt(key, "geheim€", "account:a:imap")
    assert "geheim" not in token
    assert secretbox.decrypt(key, token, "account:a:imap") == "geheim€"
    with pytest.raises(secretbox.SecretError):
        secretbox.decrypt(key, token, "account:b:imap")      # copied to another account
    with pytest.raises(secretbox.SecretError):
        secretbox.decrypt(b"\0" * 32, token, "account:a:imap")


def test_secret_key_from_env(tmp_path, monkeypatch):
    key = bytes(range(32))
    monkeypatch.setenv("MA_SECRET_KEY", base64.b64encode(key).decode())
    assert secretbox.load_key(tmp_path) == key
    assert not (tmp_path / "secret.key").exists()
    monkeypatch.setenv("MA_SECRET_KEY", "too short")
    with pytest.raises(secretbox.SecretError):
        secretbox.load_key(tmp_path)


# ----------------------------------------------------------------- merging
def test_effective_config_file_wins_and_secrets(tmp_path, factory, monkeypatch):
    monkeypatch.setenv("FILE_PW", "file-secret")
    file_cfg = AppConfig(data_dir=str(tmp_path), accounts=[file_account()])
    key = appconfig.key_for(file_cfg)
    with session_scope(factory) as s:
        appconfig.save_account(s, key, {"id": "appbox", "preset": "webde", "username": "me@web.de",
                                        "mode": "read_write", "send": {"enabled": True}}, "app-secret")
        appconfig.save_account(s, key, {"id": "filebox", "preset": "gmx", "username": "x@gmx.net"}, "shadow")
    with session_scope(factory) as s:
        cfg = appconfig.effective(file_cfg, s)
        rec = s.get(AccountRecord, "appbox")
        assert "app-secret" not in rec.imap_secret and "password" not in str(rec.data)
    assert [a.id for a in cfg.accounts] == ["filebox", "appbox"]
    assert cfg.account("filebox").password() == "file-secret"      # config.yaml wins
    app = cfg.account("appbox")
    assert app.source == "app" and app.password() == "app-secret" and app.smtp_password() == "app-secret"
    assert app.can_send and app.send.smtp.host == "smtp.web.de"
    assert app.identities[0].address == "me@web.de"


def test_sections_store_only_differences(tmp_path, factory):
    file_cfg = AppConfig(data_dir=str(tmp_path), compose=ComposeConfig(enabled=True),
                         backup=BackupConfig(run_at="03:00"))
    with session_scope(factory) as s:
        appconfig.save_sections(s, file_cfg, {"compose": {"enabled": True, "undo_seconds": 20},
                                              "backup": {"enabled": True, "run_at": "03:00"}})
        appconfig.save_backup_password(s, appconfig.key_for(file_cfg), "a-very-long-backup-pw")
        stored = s.get(Setting, appconfig.OVERLAY_KEY).value
        assert stored["compose"] == {"undo_seconds": 20}          # enabled equals the file
        assert stored["backup"] == {"enabled": True}
        assert "a-very-long" not in str(stored)
        cfg = appconfig.effective(file_cfg, s)
    assert cfg.compose.enabled and cfg.compose.undo_seconds == 20
    assert cfg.backup.enabled and cfg.backup.password() == "a-very-long-backup-pw"
    with session_scope(factory) as s:
        with pytest.raises(ValueError):
            appconfig.save_sections(s, file_cfg, {"backup": {"run_at": "25:99"}})
        with pytest.raises(ValueError):
            appconfig.save_backup_password(s, appconfig.key_for(file_cfg), "short")


def test_import_from_file_then_takes_over(tmp_path, factory, monkeypatch):
    monkeypatch.setenv("FILE_PW", "from-env")
    acc = file_account()
    file_cfg = AppConfig(data_dir=str(tmp_path), accounts=[acc])
    with session_scope(factory) as s:
        appconfig.import_file_account(s, appconfig.key_for(file_cfg), acc)
    monkeypatch.delenv("FILE_PW")
    without_file = AppConfig(data_dir=str(tmp_path))          # account removed from config.yaml
    with session_scope(factory) as s:
        cfg = appconfig.effective(without_file, s)
    imported = cfg.account("filebox")
    assert imported.source == "app" and imported.password() == "from-env"
    assert imported.mode == "read_write" and imported.name == "Datei"


def test_live_refresh_on_version_change(tmp_path, factory):
    file_cfg = AppConfig(data_dir=str(tmp_path))
    live = appconfig.Live(file_cfg, factory, check_every=0)
    assert live.refresh() is False
    with session_scope(factory) as s:
        appconfig.save_account(s, appconfig.key_for(file_cfg),
                               {"id": "neu", "preset": "gmx", "username": "neu@gmx.net"}, "pw")
    assert live.refresh() is True
    assert [a.id for a in live.get().accounts] == ["neu"]


# -------------------------------------------------------------- supervisor
def test_supervisor_restarts_changed_accounts(tmp_path, factory, store, monkeypatch):
    from mailanalyzer import worker
    started: list[tuple[str, str]] = []

    def fake_loop(cfg, syncer, stop):
        started.append((cfg.id, cfg.password()))
        stop.wait()

    monkeypatch.setattr(worker, "account_loop", fake_loop)
    file_cfg = AppConfig(data_dir=str(tmp_path))
    key = appconfig.key_for(file_cfg)
    with session_scope(factory) as s:
        appconfig.save_account(s, key, {"id": "a", "preset": "gmx", "username": "a@gmx.net"}, "pw1")
        appconfig.save_account(s, key, {"id": "b", "preset": "gmx", "username": "b@gmx.net"}, "pw1")
    live = appconfig.Live(file_cfg, factory, check_every=0)
    stop = threading.Event()
    sup = worker.Supervisor(live, factory, store, stop, services=False)
    sup._apply_accounts(live.get())
    time.sleep(0.1)
    assert sorted(started) == [("a", "pw1"), ("b", "pw1")]
    with session_scope(factory) as s:   # new password for a, b removed, c added
        appconfig.save_account(s, key, {"id": "a", "preset": "gmx", "username": "a@gmx.net"}, "pw2")
        appconfig.delete_account(s, "b")
        appconfig.save_account(s, key, {"id": "c", "preset": "gmx", "username": "c@gmx.net"}, "pw1")
    assert live.refresh()
    sup._apply_accounts(live.get())
    time.sleep(0.1)
    assert sorted(sup.accounts) == ["a", "c"]
    assert ("a", "pw2") in started and ("c", "pw1") in started
    sup.shutdown()
    assert all(not t.is_alive() for _, _, t in sup.accounts.values())


# ---------------------------------------------------------------------- web
@pytest.fixture
def client(tmp_path, monkeypatch):
    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    monkeypatch.setenv("FILE_PW", "file-secret")
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path), accounts=[file_account()])
    with TestClient(webapp.app) as c:
        yield c


FORM = {"preset": "webde", "username": "neu@web.de", "password": "imap-pw", "name": "WEB.DE neu",
        "mode": "read_write", "enabled": "on", "include_in_backup": "on", "send": "on",
        "sender_name": "Neu", "signature": "Gruß", "exclude": "Trash\nSpam*"}


def test_add_edit_delete_account(client):
    page = client.get("/settings").text
    assert "Postfach hinzufügen" in page and "In die App übernehmen" in page
    assert "Postfach hinzufügen" in client.get("/settings/accounts/new").text
    r = client.post("/settings/accounts/save", headers=ORIGIN, data=FORM)
    assert r.status_code == 200 and "Gespeichert" in r.text and "WEB.DE neu" in r.text
    cfg = client.app.state.config                                    # reloaded without restart
    acc = cfg.account("neu-web-de")
    assert acc and acc.password() == "imap-pw" and acc.can_send
    assert acc.folders.exclude == ["Trash", "Spam*"] and acc.identities[0].signature == "Gruß"
    # edit without password keeps it, special folders set elsewhere survive
    with client.app.state.factory() as s:
        rec = s.get(AccountRecord, "neu-web-de")
        rec.data = {**rec.data, "special_folders": {"archive": "Archiv"}}
        s.commit()
    edit = client.get("/settings/accounts/neu-web-de").text
    assert "unverändert lassen" in edit and "imap-pw" not in edit
    r = client.post("/settings/accounts/save", headers=ORIGIN,
                    data={**FORM, "account_id": "neu-web-de", "password": "", "name": "Umbenannt", "send": ""})
    acc = client.app.state.config.account("neu-web-de")
    assert acc.name == "Umbenannt" and acc.password() == "imap-pw" and not acc.send.enabled
    assert acc.special_folders == {"archive": "Archiv"}
    # invalid input is shown in the form, nothing saved
    r = client.post("/settings/accounts/save", headers=ORIGIN,
                    data={**FORM, "preset": "", "host": "", "username": "x@example.org"})
    assert r.status_code == 422 and "Nicht gespeichert" in r.text
    r = client.post("/settings/accounts/neu-web-de/delete", headers=ORIGIN)
    assert client.app.state.config.account("neu-web-de") is None


def test_import_and_connection_test(client, monkeypatch):
    r = client.post("/settings/accounts/filebox/import", headers=ORIGIN)
    assert "Kopie in der App" in r.text
    with client.app.state.factory() as s:
        assert s.scalar(select(AccountRecord.id)) == "filebox"
    assert client.app.state.config.account("filebox").source == "file"   # file still wins

    from mailanalyzer.web import accountsweb
    seen = {}
    monkeypatch.setattr(accountsweb, "test_imap", lambda cfg: seen.update(imap=cfg.password()) or "Anmeldung ok")
    monkeypatch.setattr(accountsweb, "test_smtp", lambda cfg: "SMTP ok")
    r = client.post("/settings/accounts/test", headers=ORIGIN, data=FORM)
    assert r.json() == {"ok": True, "imap": "Anmeldung ok", "smtp": "SMTP ok"} and seen["imap"] == "imap-pw"
    # stored password is used when the field is left empty
    r = client.post("/settings/accounts/test", headers=ORIGIN,
                    data={**FORM, "account_id": "filebox", "preset": "gmx", "username": "filebox@gmx.net",
                          "password": "", "send": ""})
    assert r.json()["ok"] and seen["imap"] == "file-secret"

    def boom(cfg):
        raise OSError("connection refused")
    monkeypatch.setattr(accountsweb, "test_imap", boom)
    r = client.post("/settings/accounts/test", headers=ORIGIN, data=FORM)
    assert r.json()["ok"] is False and "connection refused" in r.json()["imap"]


def test_features_and_backup_in_settings(client):
    data = {"layout": "three_column", "theme": "system", "density": "compact", "page_size": "50",
            "sections": "1", "upload_enabled": "on", "compose_enabled": "on", "undo_seconds": "15",
            "backup_enabled": "on", "backup_run_at": "04:30", "backup_target_dir": "/backup",
            "backup_password": "x" * 20, "backup_password2": "x" * 20}
    r = client.post("/settings", headers=ORIGIN, data=data)
    assert "saved=1" in str(r.url)
    cfg = client.app.state.config
    assert cfg.compose.enabled and cfg.compose.undo_seconds == 15
    assert cfg.backup.enabled and cfg.backup.run_at == "04:30" and cfg.backup.password() == "x" * 20
    assert "gesetzt" in client.get("/settings").text
    r = client.post("/settings", headers=ORIGIN, data={**data, "backup_password": "kurz", "backup_password2": "kurz"})
    assert "error=" in str(r.url)
    r = client.post("/settings", headers=ORIGIN, data={**data, "backup_password": "y" * 20})   # not repeated
    assert "error=" in str(r.url) and client.app.state.config.backup.password() == "x" * 20
    client.post("/settings", headers=ORIGIN, data={"reset": "1"})
    assert not client.app.state.config.compose.enabled and not client.app.state.config.backup.enabled


def test_own_server_can_send(client):
    form = {"preset": "", "host": "imap.example.org", "port": "993", "tls": "implicit",
            "username": "me@example.org", "password": "pw", "mode": "read_write", "enabled": "on",
            "send": "on", "smtp_host": "smtp.example.org", "smtp_port": "465", "smtp_security": "tls"}
    r = client.post("/settings/accounts/save", headers=ORIGIN, data=form)
    assert r.status_code == 200
    acc = client.app.state.config.account("me-example-org")
    assert acc.can_send and acc.send.smtp.host == "smtp.example.org" and acc.send.smtp.security == "tls"
    page = client.get("/settings/accounts/me-example-org").text
    assert 'name="smtp_host" value="smtp.example.org"' in page and "Lesen und aufräumen" in page


def test_stored_password_never_goes_to_a_changed_server(client, monkeypatch):
    """SEC-03: host changed + empty password sent the stored password to that host."""
    from mailanalyzer.web import accountsweb
    calls = []
    monkeypatch.setattr(accountsweb, "test_imap", lambda cfg: calls.append(cfg.host) or "Anmeldung ok")
    monkeypatch.setattr(accountsweb, "test_smtp", lambda cfg: "SMTP ok")
    own = {**FORM, "preset": "", "host": "imap.example.org", "port": "993", "tls": "implicit", "send": "",
           "username": "ich@example.org"}
    client.post("/settings/accounts/save", headers=ORIGIN, data=own)
    aid = "ich-example-org"
    assert client.app.state.config.account(aid).host == "imap.example.org"
    same = {**own, "account_id": aid, "password": ""}
    assert client.post("/settings/accounts/test", headers=ORIGIN, data=same).json()["ok"]   # unchanged: fine
    for change in ({"host": "evil.example"}, {"port": "143"}, {"tls": "starttls"}, {"username": "x@example.org"},
                   {"send": "on", "smtp_host": "evil.example", "smtp_port": "587"}):
        calls.clear()
        r = client.post("/settings/accounts/test", headers=ORIGIN, data={**same, **change})
        assert r.json() == {"ok": False, "imap": accountsweb.NEW_PASSWORD} and calls == [], change
        r = client.post("/settings/accounts/save", headers=ORIGIN, data={**same, **change})
        assert r.status_code == 422, change
    acc = client.app.state.config.account(aid)
    assert acc.host == "imap.example.org" and acc.port == 993 and not acc.send.enabled
    # typed again: allowed
    r = client.post("/settings/accounts/save", headers=ORIGIN, data={**same, "host": "imap2.example.org",
                                                                      "password": "neu"})
    assert client.app.state.config.account(aid).host == "imap2.example.org"
    # no unencrypted connection through the form
    client.post("/settings/accounts/save", headers=ORIGIN, data={**same, "host": "imap2.example.org", "tls": "none"})
    assert client.app.state.config.account(aid).tls == "implicit"
