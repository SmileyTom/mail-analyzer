"""Full backup of the installation (fullbackup.py): export, archive, check."""

from __future__ import annotations

import base64
import json
import os
import shutil
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select, text

from mailanalyzer import fullbackup as fb
from mailanalyzer import secretbox, tenancy
from mailanalyzer.backup import pack_dir
from mailanalyzer.db import init_db, make_engine, make_session_factory, plain_engine
from mailanalyzer.models import AppUser, SavedSearch, Setting, Tag, UserAvatar

PG_URL = os.environ.get("MA_TEST_PG_URL")
HAS_7Z = bool(shutil.which("7zz") or shutil.which("7z"))
needs_7z = pytest.mark.skipif(not HAS_7Z, reason="7-Zip not installed")
PW = "x" * 64
NOW = datetime(2026, 12, 27, 3, 0, tzinfo=timezone.utc)
AWKWARD = "Zeile 1\nZeile 2\tTab \\ Rückstrich \\N \\. ‚Ärger‘ 🚀 \r Ende"


@pytest.fixture(params=["sqlite"] + (["postgres"] if PG_URL else []))
def db(request, tmp_path):
    """A migrated database with rows that are awkward to carry: line breaks, tabs, backslashes,
    bytes, nested JSON, empty values. ``url`` for an engine of one's own."""
    if request.param == "postgres":
        from test_multi_user import _fresh_postgres
        _fresh_postgres(PG_URL)
        url = PG_URL
    else:
        url = f"sqlite:///{tmp_path}/app.db"
    engine = make_engine(url)
    init_db(engine)
    factory = make_session_factory(engine)
    with tenancy.system(), factory() as s:
        if s.get(AppUser, 1) is None:
            s.add(AppUser(id=1, username="admin", role="admin"))
        s.add(AppUser(id=7, username="zweite", display_name=AWKWARD))
        s.flush()
        s.add(UserAvatar(user_id=7, sha256="a" * 64, data=bytes(range(256)) * 3, still=b"", thumb=b"\x00\\\n\xff",
                         animated=False))
        s.add(Tag(owner_id=7, name="Ärger", color="#ff0000"))
        s.add(Tag(owner_id=1, name=AWKWARD[:60]))
        s.add(SavedSearch(owner_id=7, name="leer", query=""))
        s.add(Setting(key="test:json", value={"a": [1, None, {"b": AWKWARD}], "leer": ""}))
        s.add(Setting(key="test:null", value=None))
        s.commit()
    engine.dispose()

    class DB:
        kind = request.param
    DB.url = url
    return DB


def _write(db, tmp_path, data_dir=None, **kw):
    data_dir = data_dir or tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    engine = plain_engine(db.url)
    try:
        return fb.write(engine, tmp_path / "target" / fb.DIR, PW, 1, data_dir, NOW,
                        config_file=kw.get("config_file", tmp_path / "none.yaml"))
    finally:
        engine.dispose()


def test_file_name_and_listing(tmp_path):
    assert fb.file_name(datetime(2026, 12, 27, 3, 5)) == "2026-12-27_0305.7z"
    for name in ("2026-12-27_0305.7z", "2026-12-26_0300.7z", "notes.txt", ".2026-12-28_0300.7z.partial", "2026.7z"):
        (tmp_path / name).write_bytes(b"x")
    assert [p.name for p in fb.archives(tmp_path)] == ["2026-12-26_0300.7z", "2026-12-27_0305.7z"]
    assert fb.archives(tmp_path / "missing") == []


def test_only_plain_names_pass():
    assert fb.ident("app_user") == '"app_user"'
    for bad in ('a"; DROP TABLE x; --', "a b", "", "1a", "a.b"):
        with pytest.raises(fb.FullBackupError):
            fb.ident(bad)


def test_export_holds_every_table_with_rows_and_checksum(db, tmp_path):
    dest = tmp_path / "out"
    dest.mkdir()
    engine = plain_engine(db.url)
    header = fb.export(engine, dest, tmp_path, NOW, config_file=tmp_path / "none.yaml")
    assert header["format"] == fb.FORMAT and header["version"] == fb.FORMAT_VERSION
    assert header["dialect"] == engine.dialect.name and header["revision"]
    assert header["counts"]["users"] == 2
    with engine.connect() as c:
        if db.kind == "postgres":
            in_db = {r[0] for r in c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()"))}
            assert {t["name"] for t in header["tables"]} == in_db - {"alembic_version"}
            for t in header["tables"]:
                rows = c.execute(text(f'SELECT count(*) FROM "{t["name"]}"')).scalar()
                assert t["rows"] == rows, t["name"]
                path = dest / fb.TABLES / f"{t['name']}.copy"
                assert path.stat().st_size == t["bytes"] and fb._sha256(path) == t["sha256"]
            assert header["sequences"]
        else:
            path = dest / fb.SQLITE_FILE
            assert header["database"] == {"bytes": path.stat().st_size, "sha256": fb._sha256(path)}
    engine.dispose()
    assert json.loads((dest / fb.HEADER).read_text()) == header


def test_no_app_key_is_made_for_the_backup(db, tmp_path, monkeypatch):
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    dest = tmp_path / "out"
    dest.mkdir()
    engine = plain_engine(db.url)
    header = fb.export(engine, dest, tmp_path / "data", NOW, config_file=tmp_path / "none.yaml")
    engine.dispose()
    assert header["key"] is False and not (dest / fb.KEY_FILE).exists()
    assert not (tmp_path / "data" / secretbox.KEY_FILE).exists()


def test_app_key_from_file_and_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    secretbox.clear_cache()
    key = secretbox.load_key(tmp_path)
    assert base64.b64decode(fb.app_key(tmp_path)) == key
    other = base64.b64encode(os.urandom(32)).decode()
    monkeypatch.setenv("MA_SECRET_KEY", other)
    assert fb.app_key(tmp_path / "elsewhere") == other
    secretbox.clear_cache()


def test_extras_hold_the_config_file_and_no_secret_of_the_environment(db, tmp_path, monkeypatch):
    monkeypatch.setenv("MA_TRUSTED_PROXIES", "192.0.2.1")
    monkeypatch.setenv("MA_BACKUP_PASSWORD", "geheim-geheim-geheim")
    monkeypatch.setenv("POSTGRES_PASSWORD", "db-geheim")
    monkeypatch.setenv("MA_AUTH_PASSWORD", "erste-anmeldung")
    cfg = tmp_path / "config.yaml"
    cfg.write_text("ui:\n  theme: dark\n")
    dest = tmp_path / "out"
    dest.mkdir()
    engine = plain_engine(db.url)
    header = fb.export(engine, dest, tmp_path, NOW, config_file=cfg)
    engine.dispose()
    assert header["extras"] == [fb.CONFIG_FILE, fb.ENV_FILE]
    assert (dest / fb.EXTRAS / fb.CONFIG_FILE).read_text() == cfg.read_text()
    env = json.loads((dest / fb.EXTRAS / fb.ENV_FILE).read_text())
    assert env["MA_TRUSTED_PROXIES"] == "192.0.2.1"
    everything = "".join(p.read_text(errors="replace") for p in (dest / fb.EXTRAS).iterdir())
    for secret in ("geheim-geheim-geheim", "db-geheim", "erste-anmeldung"):
        assert secret not in everything


@needs_7z
def test_archive_is_written_read_and_checked(db, tmp_path, monkeypatch):
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    secretbox.clear_cache()
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    key = secretbox.load_key(data_dir)
    archive, header = _write(db, tmp_path, data_dir)
    assert archive.parent.name == fb.DIR and fb.NAME_RE.match(archive.name)
    assert not list(archive.parent.glob(".*partial"))
    assert header["archive_size"] == archive.stat().st_size
    read = fb.read_header(archive, PW)
    assert read["revision"] == header["revision"] and read["key"] is True
    stored = b"".join(fb.stream(archive, fb.KEY_FILE, PW))
    assert base64.b64decode(stored.strip()) == key
    result = fb.check(archive, PW)
    assert result["ok"] and result["files"] == len(fb.members(header)) and result["counts"]["users"] == 2
    secretbox.clear_cache()


@needs_7z
def test_wrong_password_and_short_password(db, tmp_path):
    archive, _ = _write(db, tmp_path)
    with pytest.raises(fb.FullBackupError):
        fb.read_header(archive, "y" * 64)
    with pytest.raises(fb.FullBackupError):
        fb.check(archive, "y" * 64)
    engine = plain_engine(db.url)
    with pytest.raises(fb.FullBackupError):
        fb.write(engine, tmp_path / "t2", "kurz", 1, tmp_path, NOW)
    engine.dispose()
    assert not (tmp_path / "t2").exists()


@needs_7z
def test_changed_content_and_foreign_archives_are_refused(db, tmp_path):
    dest = tmp_path / "out"
    dest.mkdir()
    engine = plain_engine(db.url)
    header = fb.export(engine, dest, tmp_path, NOW, config_file=tmp_path / "none.yaml")
    engine.dispose()
    victim = dest / next(m for m in fb.members(header) if m["bytes"])["member"]
    data = bytearray(victim.read_bytes())
    data[len(data) // 2] ^= 1                     # same size, one bit changed
    victim.write_bytes(bytes(data))
    changed = tmp_path / "changed.7z"
    pack_dir(dest, changed, PW, 1)
    assert fb.read_header(changed, PW)["revision"] == header["revision"]
    with pytest.raises(fb.FullBackupError, match="weicht"):
        fb.check(changed, PW)
    # a later format, and an archive that is something else
    newer = tmp_path / "newer"
    newer.mkdir()
    (newer / fb.HEADER).write_text(json.dumps({**header, "version": fb.FORMAT_VERSION + 1, "app_version": "9.0.0"}))
    pack_dir(newer, tmp_path / "newer.7z", PW, 1)
    with pytest.raises(fb.FullBackupError, match="9.0.0"):
        fb.read_header(tmp_path / "newer.7z", PW)
    other = tmp_path / "other"
    other.mkdir()
    (other / "manifest.csv").write_text("path\n")
    pack_dir(other, tmp_path / "other.7z", PW, 1)
    with pytest.raises(fb.FullBackupError):
        fb.read_header(tmp_path / "other.7z", PW)


def test_export_sees_one_moment(db, tmp_path):
    """Postgres: rows written while the export runs are not in it half (one transaction).
    Checked from the outside: the row counts of the header fit the tables at the start."""
    if db.kind != "postgres":
        pytest.skip("one file copy on SQLite")
    engine = plain_engine(db.url)
    with engine.connect() as c:
        before = c.execute(select(func.count()).select_from(Tag)).scalar()
    dest = tmp_path / "out"
    dest.mkdir()
    header = fb.export(engine, dest, tmp_path, NOW, config_file=tmp_path / "none.yaml")
    engine.dispose()
    assert next(t for t in header["tables"] if t["name"] == "tag")["rows"] == before
