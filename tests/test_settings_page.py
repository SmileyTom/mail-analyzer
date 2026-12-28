"""Settings page: tabs and group-wise autosave."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from mailanalyzer.config import AppConfig
from mailanalyzer.settings import effective_ui
from mailanalyzer.web import app as webapp

JSON = {"origin": "http://testserver", "accept": "application/json"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    with TestClient(webapp.app) as c:
        yield c


def ui(c):
    with c.app.state.factory() as s:
        return effective_ui(s, c.app.state.config)


def test_tabs_and_mailbox_first(client):
    page = client.get("/settings").text
    assert 'data-panel="accounts" >' in page or 'data-panel="accounts">' in page   # visible by default
    assert "Noch kein Postfach verbunden" in page and "einrichten" in page
    assert 'data-panel="display" hidden' in page
    assert 'data-panel="backup" >' in client.get("/settings?tab=backup").text or \
        'data-panel="backup">' in client.get("/settings?tab=backup").text


def test_autosave_groups_only_touch_their_fields(client):
    r = client.post("/settings", headers=JSON, data={"group": "view", "view": "simple", "simple_strict": "on"})
    assert r.json() == {"ok": True}
    assert ui(client).view == "simple" and ui(client).simple_strict and not ui(client).simple_explanations
    r = client.post("/settings", headers=JSON, data={
        "group": "display", "language": "de", "theme": "dark", "layout": "three_column",
        "density": "compact", "page_size": "80", "visible_tabs": ["message"]})
    assert r.json()["ok"] and ui(client).theme == "dark" and ui(client).view == "simple"   # view untouched
    r = client.post("/settings", headers=JSON, data={"group": "display", "page_size": "5", "layout": "three_column",
                                                     "theme": "dark", "density": "compact"})
    assert r.status_code == 422 and "page_size" in r.json()["error"]
    r = client.post("/settings", headers=JSON, data={"group": "features", "upload_enabled": "on",
                                                     "undo_seconds": "20", "upload_retention_days": "9"})
    assert r.json()["ok"] and client.app.state.config.compose.undo_seconds == 20
    # the backup password is never saved with the autosave group (SR4 E4-02) …
    r = client.post("/settings", headers=JSON, data={"group": "backup", "backup_password": "x" * 20})
    assert r.json()["ok"] and not webapp._backup_password_set(client.app.state.config)
    # … but in its own form, typed twice
    r = client.post("/settings", headers=JSON, data={"group": "backup_password", "backup_password": "short",
                                                     "backup_password2": "short"})
    assert r.status_code == 422 and "16" in r.json()["error"]
    r = client.post("/settings", headers=JSON, data={"group": "backup_password", "backup_password": "x" * 20,
                                                     "backup_password2": "x" * 19 + "y"})
    assert r.status_code == 422 and not webapp._backup_password_set(client.app.state.config)
    r = client.post("/settings", headers=JSON, data={"group": "backup_password", "backup_password": "x" * 20,
                                                     "backup_password2": "x" * 20})
    assert r.json()["ok"] and client.app.state.config.backup.password() == "x" * 20
    # without JavaScript: redirect back to the same tab
    r = client.post("/settings", headers={"origin": "http://testserver"},
                    data={"group": "backup", "backup_run_at": "04:00"}, follow_redirects=False)
    assert r.headers["location"] == "/settings?tab=backup&saved=1"


def test_full_backup_is_switched_on_with_a_password_of_its_own(client):
    from mailanalyzer import appconfig, fullbackup
    from mailanalyzer.models import Setting

    def cfg():
        return client.app.state.config.backup

    def pending():
        with client.app.state.factory() as s:
            return appconfig.pending_full_backup_password(s, appconfig.key_for(client.app.state.live.file_cfg))

    page = client.get("/settings?tab=backup").text
    assert "Vollbackup der Installation" in page and cfg().full is False and cfg().full_password() is None
    # the app makes a password, shows it, and takes it only once it is confirmed
    assert client.post("/settings", headers=JSON, data={"group": "backup_full_generate"}).json()["ok"]
    shown = pending()
    assert len(shown) == appconfig.FULL_PASSWORD_LENGTH == 64 and shown in client.get("/settings?tab=backup").text
    assert cfg().full_password() is None
    r = client.post("/settings", headers=JSON, data={"group": "backup_full_confirm", "last4": "xxxx", "stored": "on"})
    assert r.status_code == 422 and cfg().full_password() is None
    r = client.post("/settings", headers=JSON, data={"group": "backup_full_confirm", "last4": shown[-4:]})
    assert r.status_code == 422 and cfg().full_password() is None            # "stored" not ticked
    r = client.post("/settings", headers=JSON, data={"group": "backup_full_confirm", "last4": shown[-4:], "stored": "on"})
    assert r.json()["ok"] and cfg().full_password() == shown and pending() is None
    assert shown not in client.get("/settings?tab=backup").text                # never shown again
    # it is not the password of the mailbox archives
    assert not webapp._backup_password_set(client.app.state.config)
    # a generated one can be thrown away
    client.post("/settings", headers=JSON, data={"group": "backup_full_generate"})
    assert pending() and client.post("/settings", headers=JSON, data={"group": "backup_full_discard"}).json()["ok"]
    assert pending() is None and cfg().full_password() == shown
    # an own one, typed twice
    r = client.post("/settings", headers=JSON, data={"group": "backup_full_password", "backup_full_password": "kurz",
                                                     "backup_full_password2": "kurz"})
    assert r.status_code == 422
    r = client.post("/settings", headers=JSON, data={"group": "backup_full_password", "backup_full_password": "y" * 30,
                                                     "backup_full_password2": "y" * 29 + "z"})
    assert r.status_code == 422 and cfg().full_password() == shown
    r = client.post("/settings", headers=JSON, data={"group": "backup_full_password", "backup_full_password": "y" * 30,
                                                     "backup_full_password2": "y" * 30})
    assert r.json()["ok"] and cfg().full_password() == "y" * 30
    # the switch and how long they are kept
    r = client.post("/settings", headers=JSON, data={"group": "backup_full", "backup_full": "on", "full_keep_days": "10",
                                                     "full_keep_weeks": "", "full_keep_months": "6"})
    assert r.json()["ok"] and (cfg().full, cfg().full_keep_days, cfg().full_keep_weeks, cfg().full_keep_months) == (True, 10, 4, 6)
    r = client.post("/settings", headers=JSON, data={"group": "backup_full", "backup_full": "on", "full_keep_days": "0"})
    assert r.status_code == 422 and cfg().full_keep_days == 10
    # saving the other backup settings does not switch it off
    client.post("/settings", headers=JSON, data={"group": "backup", "backup_enabled": "on", "backup_run_at": "04:00"})
    assert cfg().full is True and cfg().enabled is True
    # removing the archives is only asked for while it is off
    def asked():
        with client.app.state.factory() as s:
            return s.get(Setting, fullbackup.PURGE_KEY) is not None
    client.post("/settings", headers=JSON, data={"group": "backup_full_purge"})
    assert not asked()
    client.post("/settings", headers=JSON, data={"group": "backup_full"})
    assert cfg().full is False
    client.post("/settings", headers=JSON, data={"group": "backup_full_purge"})
    assert asked()
    assert "Entfernen angefordert" in client.get("/settings?tab=backup").text


def test_status_page_shows_the_full_backup(client):
    from mailanalyzer import fullbackup
    from mailanalyzer.backup import update_setting
    client.post("/settings", headers=JSON, data={"group": "backup", "backup_enabled": "on"})
    assert 'id="backup-full"' not in client.get("/status").text                 # off: not shown
    client.post("/settings", headers=JSON, data={"group": "backup_full", "backup_full": "on"})
    page = client.get("/status").text
    assert 'id="backup-full"' in page and "noch keines geschrieben" in page
    assert "Für das Vollbackup ist noch kein Passwort gesetzt" in page
    update_setting(client.app.state.factory, fullbackup.STATUS_KEY, count=3,
                   last={"file": "2026-12-27_0300.7z", "size": 152_000_000, "at": "2026-12-27T02:00:00+00:00"},
                   check={"at": "2026-12-27T02:05:00+00:00", "ok": True, "archive": "2026-12-27_0300.7z", "files": 63})
    page = client.get("/status").text
    assert "2026-12-27_0300.7z" in page and "3 vorhanden" in page and "Archiv geprüft: lesbar, vollständig, unverändert" in page
    # the check of the archive is not called a restore test; that word is for reading it in for real
    card = page.split('id="backup-full"')[1].split('class="backup-actions"')[0]
    assert "Wiederherstellungstest bestanden" not in card and "Wiederherstellungstest:" not in card
    assert "Der Wiederherstellungstest läuft nach jedem täglichen Lauf." in card
    client.post("/settings", headers=JSON, data={"group": "backup", "backup_enabled": "on", "backup_checks_shown": "1",
                                                 "backup_check": "on"})
    page = client.get("/status").text
    assert "Der Wiederherstellungstest läuft nicht automatisch." in page and "Wird nach jedem täglichen Lauf geprüft." in page
    client.post("/settings", headers=JSON, data={"group": "backup", "backup_enabled": "on", "backup_checks_shown": "1"})
    assert "Wird nicht automatisch geprüft." in client.get("/status").text
    client.post("/settings", headers=JSON, data={"group": "backup", "backup_enabled": "on", "backup_checks_shown": "1",
                                                 "backup_check": "on", "backup_restore_test": "on"})
    settings = client.get("/settings?tab=backup").text
    assert 'name="backup_check" checked' in settings and 'name="backup_restore_test" checked' in settings
    update_setting(client.app.state.factory, fullbackup.STATUS_KEY,
                   restore_test={"at": "2026-12-27T03:00:00+00:00", "ok": True, "rows": 1523786, "tables": 63})
    card = client.get("/status").text.split('id="backup-full"')[1].split('class="backup-actions"')[0]
    assert "Wiederherstellungstest bestanden: 1523786 Zeilen in 63 Tabellen" in card


def test_status_page_offers_to_bring_originals_back(client):
    from mailanalyzer.backup import REFILL_KEY, REQUEST_KEY, get_setting, update_setting
    client.post("/settings", headers=JSON, data={"group": "backup", "backup_enabled": "on"})
    page = client.get("/status").text
    assert "Originale zurückholen" in page and 'id="backup-refill"' not in page
    r = client.post("/backup/request", headers={"origin": "http://testserver"}, data={"kind": "refill"},
                    follow_redirects=False)
    assert r.status_code == 303 and get_setting(client.app.state.factory, REQUEST_KEY)["kind"] == "refill"
    update_setting(client.app.state.factory, REFILL_KEY, at="2026-12-27T10:00:00+00:00", running=False, ok=True,
                   restored=96000, missing=12, differs=0, archives=300, of=300, failed={}, error=None,
                   skipped=["gmx/2026-11.7z"])
    page = client.get("/status").text
    assert "96000 Originale zurückgeholt." in page and "12 Originale fehlen weiterhin." in page
    assert "gmx/2026-11.7z" in page and "nur im Cloud-Speicher" in page
    from mailanalyzer.sync import REFETCH_KEY
    update_setting(client.app.state.factory, REFETCH_KEY, accounts=["a", "b"],
                   done={"c": {"fetched": 9, "differs": 1, "gone": 2, "missing": 12}})
    page = client.get("/status").text
    assert "bei 2 Postfächern steht das noch aus" in page and "Vom Mailserver nachgeladen: 9 Originale." in page
    update_setting(client.app.state.factory, REFILL_KEY, running=True, archives=3)
    assert "Archiv 3 von 300" in client.get("/status").text
