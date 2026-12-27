"""Setup wizard: a full backup is read into a new, empty installation (restoreweb.py)."""

from __future__ import annotations

import shutil
import time
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from mailanalyzer import fullbackup as fb
from mailanalyzer import secretbox, tenancy
from mailanalyzer.db import init_db, make_engine, make_session_factory, plain_engine
from mailanalyzer.models import AppUser, AuthSession, Setting, Tag
from mailanalyzer.web import restoreweb

from test_setup import make_client  # noqa: F401

HAS_7Z = bool(shutil.which("7zz") or shutil.which("7z"))
pytestmark = pytest.mark.skipif(not HAS_7Z, reason="7-Zip not installed")
PW = "p" * 64
ORIGIN = {"origin": "http://localhost:8080"}


@pytest.fixture
def archive(tmp_path, monkeypatch):
    """The full backup of an old installation: two users, a tag, a session, its own key."""
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    old = tmp_path / "old"
    old.mkdir()
    secretbox.clear_cache()
    key = secretbox.load_key(old)
    url = f"sqlite:///{old}/old.db"
    engine = make_engine(url)
    init_db(engine)
    factory = make_session_factory(engine)
    with tenancy.system(), factory() as s:
        if s.get(AppUser, 1) is None:
            s.add(AppUser(id=1, username="admin", role="admin"))
        s.add(AppUser(id=7, username="anna", display_name="Anna aus der alten Installation"))
        s.add(Tag(owner_id=7, name="von früher"))
        s.add(AuthSession(id="s" * 64, owner_id=1))
        s.commit()
    engine.dispose()
    plain = plain_engine(url)
    cfg = old / "config.yaml"
    cfg.write_text("ui:\n  theme: dark\n")
    monkeypatch.setenv("MA_TRUSTED_PROXIES", "192.0.2.7")
    path, _ = fb.write(plain, tmp_path / "bk" / fb.DIR, PW, 1, old, datetime(2026, 12, 27, 3, 0, tzinfo=timezone.utc),
                       config_file=cfg)
    plain.dispose()
    monkeypatch.delenv("MA_TRUSTED_PROXIES")
    secretbox.clear_cache()
    return path, key


def _upload(c, path, password=PW):
    with open(path, "rb") as fh:
        return c.post("/setup/restore", headers=ORIGIN, data={"password": password},
                      files={"archive": (path.name, fh, "application/x-7z-compressed")}, follow_redirects=False)


def _wait(c, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        st = c.app.state.restore
        if st and st.get("state") in ("done", "failed"):
            return st
        time.sleep(0.05)
    raise AssertionError("the restore did not finish")


def test_the_wizard_reads_a_full_backup_into_a_new_installation(make_client, archive, tmp_path):  # noqa: F811
    path, key = archive
    c = make_client()
    c.app.state.restore = None
    assert "Aus einem Vollbackup wiederherstellen" in c.get("/setup?step=welcome").text
    page = c.get("/setup?step=restore").text
    assert 'name="archive"' in page and 'name="password"' in page

    # a wrong password: said, nothing kept
    r = _upload(c, path, "falsch" * 4)
    assert r.status_code == 303 and "error=" in r.headers["location"]
    assert c.app.state.restore is None and not (tmp_path / restoreweb.UPLOAD_DIR).exists()
    assert "falsches Passwort" in c.get(r.headers["location"]).text

    # the right one: the wizard says what it found; the password is not written anywhere
    r = _upload(c, path)
    assert r.status_code == 303 and "error" not in r.headers["location"]
    page = c.get("/setup?step=restore").text
    assert "2 Benutzer" in page and "Jetzt wiederherstellen" in page and path.name in page
    with c.app.state.factory() as s:
        assert PW not in str([row.value for row in s.scalars(select(Setting))])
    assert [f.suffix for f in (tmp_path / restoreweb.UPLOAD_DIR).iterdir()] == [".7z"]

    # another browser sees neither the found archive nor can it start the restore
    other = make_client()
    assert "Jetzt wiederherstellen" not in other.get("/setup?step=restore").text
    other.post("/setup/restore/run", headers=ORIGIN, follow_redirects=False)
    assert c.app.state.restore["state"] == "found"

    r = c.post("/setup/restore/run", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/setup/restore"
    st = _wait(c)
    assert st["state"] == "done", st.get("error")
    assert st["password"] is None and not (tmp_path / restoreweb.UPLOAD_DIR).exists()
    assert c.app.state.setup_pending is False
    # the old installation is here: its users, its key – and nobody is signed in
    with tenancy.system(), c.app.state.factory() as s:
        assert s.get(AppUser, 7).display_name == "Anna aus der alten Installation"
        assert [t.name for t in s.scalars(select(Tag))] == ["von früher"]
        assert s.scalars(select(AuthSession)).all() == []
        assert s.get(Setting, "setup").value["done"] is True
    secretbox.clear_cache()
    assert secretbox.load_key(tmp_path) == key
    # the result, for the browser that started it: what comes next, and the old environment
    page = c.get("/setup/restore").text
    assert "Wiederherstellung abgeschlossen" in page and "MA_TRUSTED_PROXIES" in page and "192.0.2.7" in page
    assert "theme: dark" in page and "docker compose restart" in page
    r = other.get("/setup/restore", follow_redirects=False)
    assert r.status_code == 303 and "192.0.2.7" not in r.text
    # the wizard is closed: no second restore
    assert _upload(c, path).status_code in (403, 404)
    secretbox.clear_cache()


def test_every_page_waits_while_a_backup_is_read_in(make_client):  # noqa: F811
    c = make_client()
    c.app.state.restore = {"token": "t", "state": "running", "phase": "tables", "done": 50, "of": 200, "lang": "de"}
    try:
        for path in ("/setup", "/mail", "/settings", "/setup/restore"):
            r = c.get(path, follow_redirects=False)
            assert r.status_code == 200 and "Wiederherstellung läuft" in r.text and "25 %" in r.text, path
            assert 'http-equiv="refresh"' in r.text
        assert c.get("/static/app.css").status_code == 200
        assert c.post("/setup/restore/run", headers=ORIGIN, follow_redirects=False).status_code == 200
    finally:
        c.app.state.restore = None


def test_a_large_upload_is_only_taken_while_the_first_setup_is_open(make_client):  # noqa: F811
    c = make_client()
    c.app.state.restore = None
    big = {"content-length": str(200 * 1024 * 1024), "content-type": "multipart/form-data; boundary=x", **ORIGIN}
    assert c.post("/setup/restore", headers=big, content=b"").status_code != 413
    c.app.state.setup_pending = False
    try:
        assert c.post("/setup/restore", headers=big, content=b"").status_code in (413, 403, 401, 303)
        from mailanalyzer.web import app as webapp
        assert webapp.body_limit("/setup/restore", c.app.state.config) == webapp.SMALL_BODY
    finally:
        c.app.state.setup_pending = True


def test_an_installation_in_use_is_refused(make_client, archive, tmp_path):  # noqa: F811
    from mailanalyzer.models import Message
    path, _ = archive
    c = make_client()
    c.app.state.restore = None
    with tenancy.system(), c.app.state.factory() as s:
        s.add(Message(sha256="a" * 64, size=1))
        s.commit()
    r = _upload(c, path)
    assert "error=" in r.headers["location"] and c.app.state.restore is None
    assert "nicht leer" in c.get(r.headers["location"]).text
    assert not (tmp_path / restoreweb.UPLOAD_DIR).exists()
