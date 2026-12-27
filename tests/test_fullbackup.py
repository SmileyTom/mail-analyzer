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


# --------------------------------------------------------------------------- restore
from mailanalyzer import fullrestore as fr  # noqa: E402

LATER = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)
SETTLED = {"setting", "auth_session"}       # tables the restore changes on purpose


def _snapshot(url: str) -> dict:
    """Every row of every table, to compare a database before and after."""
    engine = plain_engine(url)
    out = {}
    with engine.connect() as c:
        if engine.dialect.name == "postgresql":
            names = [r[0] for r in c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()"))]
        else:
            names = [r[0] for r in c.execute(text("SELECT name FROM sqlite_master WHERE type = 'table' "
                                                  "AND name NOT LIKE 'sqlite_%'"))]
        for name in sorted(names):
            rows = [tuple(json.dumps(v, sort_keys=True) if isinstance(v, (dict, list)) else
                          bytes(v) if isinstance(v, memoryview) else v for v in row)
                    for row in c.execute(text(f'SELECT * FROM "{name}"'))]
            out[name] = sorted(rows, key=repr)
    engine.dispose()
    return out


def _restore(db, archive, data_dir, **kw):
    engine = plain_engine(db.url)
    try:
        return fr.restore(engine, archive, PW, data_dir, LATER, **kw)
    finally:
        engine.dispose()


def _change(url: str) -> None:
    """What a new, empty installation might hold – and what must be gone after a restore."""
    engine = plain_engine(url)
    with engine.begin() as c:
        c.execute(text("DELETE FROM tag"))
        c.execute(text("DELETE FROM user_avatar"))
        c.execute(text("UPDATE app_user SET display_name = 'anders' WHERE id = 7"))
        c.execute(text("INSERT INTO saved_search (owner_id, name, query, position, created_at) "
                       "VALUES (1, 'neu', 'x', 0, '2026-01-01 00:00:00')"))
    engine.dispose()


@needs_7z
def test_restore_brings_every_row_back(db, tmp_path, monkeypatch):
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    secretbox.clear_cache()
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    key = secretbox.load_key(old)
    before = _snapshot(db.url)
    archive, header = _write(db, tmp_path, old)
    _change(db.url)
    assert _snapshot(db.url) != before
    result = _restore(db, archive, new)
    after = _snapshot(db.url)
    for name in before:
        if name not in SETTLED:
            assert after[name] == before[name], name
    assert set(after) == set(before)
    assert result["revision"] == header["revision"] and result["counts"]["users"] == 2 and result["key"]
    # the key of the old installation is the key of the new one
    assert secretbox.load_key(new) == key
    assert oct((new / secretbox.KEY_FILE).stat().st_mode & 0o777) == "0o600"
    # the wizard is through, the configuration counts as changed
    settings = {row[0]: json.loads(row[1]) for row in after["setting"] if isinstance(row[1], str)}
    assert settings["setup"]["done"] is True and settings["test:json"]["a"][2]["b"] == AWKWARD
    secretbox.clear_cache()


@needs_7z
def test_new_rows_get_new_numbers_after_a_restore(db, tmp_path):
    """The counters come back too: a row made after the restore does not take a number in use."""
    archive, _ = _write(db, tmp_path)
    _restore(db, archive, tmp_path / "new")
    factory = make_session_factory(make_engine(db.url))
    with tenancy.system(), factory() as s:
        top = s.scalar(select(func.max(Tag.id)))
        tag = Tag(owner_id=1, name="danach")
        s.add(tag)
        s.commit()
        assert tag.id > top
    factory.kw["bind"].dispose()


@needs_7z
def test_restore_keeps_the_users_apart(db, tmp_path):
    if db.kind != "postgres":
        pytest.skip("row-level security is a PostgreSQL matter")
    from mailanalyzer.db import rls_state
    archive, _ = _write(db, tmp_path)
    _restore(db, archive, tmp_path / "new")
    engine = make_engine(db.url)
    factory = make_session_factory(engine)
    with engine.connect() as c:
        assert rls_state(c.execution_options(no_rls=True)) == "ok"
    with tenancy.as_user(7), factory() as s:
        assert [t.name for t in s.scalars(select(Tag).execution_options(all_users=False))] == ["Ärger"]
        # also below the app's own filter: asked without it, the database still shows only user 7's row
        assert [r[0] for r in s.execute(text("SELECT name FROM tag"))] == ["Ärger"]
    engine.dispose()


def _in_flight(url: str) -> None:
    """A send that waits, one under way, a copy for "Sent" and a mailbox action still to do,
    sessions and one-time values."""
    from mailanalyzer.models import (Action, AuthSession, Draft, HaLoginNonce, Message, Outgoing, UserSetting)
    engine = make_engine(url)
    factory = make_session_factory(engine)
    with tenancy.system(), factory() as s:
        msgs = [Message(sha256=f"{i:064x}", size=1) for i in range(1, 5)]
        s.add_all(msgs)
        drafts = [Draft(account_id="a", identity="me@example.org", state="queued") for _ in range(2)]
        s.add_all(drafts + [Draft(account_id="a", identity="me@example.org", state="editing")])
        s.flush()
        common = dict(account_id="a", envelope_from="me@example.org", rcpt_to=["you@example.org"])
        s.add(Outgoing(message_id=msgs[0].id, draft_id=drafts[0].id, state="queued", **common))
        s.add(Outgoing(message_id=msgs[1].id, draft_id=drafts[1].id, state="sending", **common))
        s.add(Outgoing(message_id=msgs[2].id, state="sent", append_state="pending", **common))
        s.add(Outgoing(message_id=msgs[3].id, state="sent", append_state="done", **common))
        act = dict(batch_id="b", account_id="a", message_id=msgs[0].id, kind="move", purpose="archive",
                   source_folder="INBOX", source_uidvalidity=1, source_uid=1)
        s.add(Action(status="pending", **act))
        s.add(Action(status="done", **act))
        s.add(AuthSession(id="s" * 64, owner_id=1))
        s.add(HaLoginNonce(nonce="n" * 16, expires_at=LATER))
        s.add(UserSetting(owner_id=1, key="auth_reg_challenge", value={"c": 1}))
        s.add(UserSetting(owner_id=1, key="ui", value={"theme": "dark"}))
        for key in ("backup:request", "backup:status", "backup:verify", "backup:purge:gone", "setup",
                    "secwatch:heartbeat"):
            s.add(Setting(key=key, value={"kind": "run", "token_hash": "x", "owner_id": 1}))
        s.commit()
    engine.dispose()


@needs_7z
def test_nothing_that_was_under_way_comes_back_to_life(db, tmp_path):
    from mailanalyzer.models import Action, AuthSession, Draft, HaLoginNonce, Outgoing, UserSetting
    _in_flight(db.url)
    archive, _ = _write(db, tmp_path)
    result = _restore(db, archive, tmp_path / "new", allow_in_use=True)
    assert (result["sends_cancelled"], result["sends_uncertain"], result["actions_stopped"],
            result["sessions_ended"]) == (1, 1, 1, 1)
    engine = make_engine(db.url)
    factory = make_session_factory(engine)
    with tenancy.system(), factory() as s:
        states = sorted((o.state, o.append_state) for o in s.scalars(select(Outgoing)))
        assert states == [("cancelled", "skipped"), ("sent", "done"), ("sent", "skipped"), ("uncertain", "skipped")]
        assert not list(s.scalars(select(Outgoing).where(Outgoing.state.in_(("queued", "sending")))))
        # the draft of the mail that waited is open again; the one under way stays as after a crash
        assert sorted(d.state for d in s.scalars(select(Draft))) == ["editing", "editing", "queued"]
        assert sorted(a.status for a in s.scalars(select(Action))) == ["done", "failed"]
        assert s.scalar(select(func.count()).select_from(AuthSession)) == 0
        # a used one-time value of the sign-in through Home Assistant stays used
        assert s.scalar(select(func.count()).select_from(HaLoginNonce)) == 1
        assert [u.key for u in s.scalars(select(UserSetting))] == ["ui"]
        keys = set(s.scalars(select(Setting.key)))
        assert not {k for k in keys if k.startswith("backup:")} and "secwatch:heartbeat" not in keys
        assert s.get(Setting, "setup").value == {"done": True, "restored_at": LATER.isoformat(timespec="seconds")}
    engine.dispose()


@needs_7z
def test_restore_refuses_before_it_changes_anything(db, tmp_path, monkeypatch):
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    secretbox.clear_cache()
    old = tmp_path / "old"
    old.mkdir()
    secretbox.load_key(old)
    archive, header = _write(db, tmp_path, old)
    _change(db.url)
    before = _snapshot(db.url)

    def refused(arch, match, **kw):
        with pytest.raises(fb.FullBackupError, match=match):
            _restore(db, arch, tmp_path / "new", **kw)
        assert _snapshot(db.url) == before
        assert not (tmp_path / "new" / secretbox.KEY_FILE).exists()

    def repacked(name, **changes):
        folder = tmp_path / name
        folder.mkdir()
        (folder / fb.HEADER).write_text(json.dumps({**header, **changes}))
        pack_dir(folder, tmp_path / f"{name}.7z", PW, 1)
        return tmp_path / f"{name}.7z"

    # written by a later version: a revision this one does not know
    refused(repacked("later", revision="9999", app_version="9.9.9"), "9.9.9")
    # the other kind of database
    refused(repacked("other", dialect="sqlite" if db.kind == "postgres" else "postgresql"), "Datenbankart")
    # another key in the environment than in the archive
    monkeypatch.setenv("MA_SECRET_KEY", base64.b64encode(os.urandom(32)).decode())
    refused(archive, "MA_SECRET_KEY")
    monkeypatch.delenv("MA_SECRET_KEY")
    # wrong password
    with pytest.raises(fb.FullBackupError):
        fr.restore(plain_engine(db.url), archive, "y" * 64, tmp_path / "new", LATER)
    assert _snapshot(db.url) == before
    # an installation in use
    from mailanalyzer.models import Message
    factory = make_session_factory(make_engine(db.url))
    with tenancy.system(), factory() as s:
        s.add(Message(sha256="f" * 64, size=1))
        s.commit()
    factory.kw["bind"].dispose()
    before = _snapshot(db.url)
    refused(archive, "nicht leer")
    secretbox.clear_cache()


@needs_7z
def test_an_error_while_reading_in_leaves_the_database_as_it_was(db, tmp_path, monkeypatch):
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    secretbox.clear_cache()
    old = tmp_path / "old"
    old.mkdir()
    secretbox.load_key(old)
    archive, _ = _write(db, tmp_path, old)
    _change(db.url)
    before = _snapshot(db.url)

    def broken(*a, **kw):
        raise RuntimeError("mittendrin")
    monkeypatch.setattr(fr, "settle", broken)       # the last step before the end
    with pytest.raises(RuntimeError, match="mittendrin"):
        _restore(db, archive, tmp_path / "new")
    assert _snapshot(db.url) == before
    assert not (tmp_path / "new" / secretbox.KEY_FILE).exists()
    secretbox.clear_cache()


@needs_7z
def test_rows_that_do_not_fit_stop_the_restore(db, tmp_path):
    """PostgreSQL: a table file that passes the check but cannot be read in."""
    if db.kind != "postgres":
        pytest.skip("tables are read in one by one on PostgreSQL only")
    import hashlib
    dest = tmp_path / "out"
    dest.mkdir()
    engine = plain_engine(db.url)
    header = fb.export(engine, dest, tmp_path, NOW, config_file=tmp_path / "none.yaml")
    engine.dispose()
    garbage = b"not\ta\trow\tof\tthis\ttable\n"
    (dest / fb.TABLES / "tag.copy").write_bytes(garbage)
    tag = next(t for t in header["tables"] if t["name"] == "tag")
    tag.update(rows=1, bytes=len(garbage), sha256=hashlib.sha256(garbage).hexdigest())
    (dest / fb.HEADER).write_text(json.dumps(header))
    pack_dir(dest, tmp_path / "bad.7z", PW, 1)
    _change(db.url)
    before = _snapshot(db.url)
    with pytest.raises(Exception):
        _restore(db, tmp_path / "bad.7z", tmp_path / "new")
    assert _snapshot(db.url) == before


@needs_7z
def test_an_archive_of_an_older_version_is_read_in_and_brought_up_to_date(db, tmp_path):
    """The archive says which schema revision it has: the schema is built up to it, the rows
    are read in, then the migrations go on."""
    from alembic import command

    from mailanalyzer.db import alembic_config
    OLD = "0050"
    # SQLite: the old installation is a file of its own
    old_url = db.url if db.kind == "postgres" else f"sqlite:///{tmp_path}/old.db"
    engine = make_engine(old_url)
    with engine.begin() as c:
        c = c.execution_options(no_rls=True)
        if db.kind == "postgres":
            c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        command.upgrade(alembic_config(c), OLD)
        c.execute(text("DELETE FROM app_user"))
        c.execute(text("INSERT INTO app_user (id, username, display_name, role, created_at) "
                       "VALUES (1, 'admin', '', 'admin', '2026-01-01 00:00:00'), "
                       "(7, 'alt', 'aus der alten Version', 'user', '2026-01-01 00:00:00')"))
        c.execute(text("INSERT INTO tag (owner_id, name, color, created_at) "
                       "VALUES (7, 'von früher', '#00ff00', '2026-01-01 00:00:00')"))
    engine.dispose()

    class Old:
        kind, url = db.kind, old_url
    archive, header = _write(Old, tmp_path)
    assert header["revision"] == OLD
    # a new installation at the current revision
    engine = make_engine(db.url)
    if db.kind == "postgres":
        with engine.begin() as c:
            c.execution_options(no_rls=True).execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    init_db(engine)
    with engine.connect() as c:
        head = c.execute(text("SELECT version_num FROM alembic_version")).scalar()
    engine.dispose()
    assert head != OLD
    _restore(db, archive, tmp_path / "new")
    engine = make_engine(db.url)
    factory = make_session_factory(engine)
    with engine.connect() as c:
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == head
    with tenancy.system(), factory() as s:
        assert s.get(AppUser, 7).display_name == "aus der alten Version"
        assert [t.name for t in s.scalars(select(Tag))] == ["von früher"]
    engine.dispose()


def test_missing_rights_of_the_role_are_set_up_again(tmp_path):
    """A database read in with pg_restore has the rules, but the role has no rights."""
    if not PG_URL:
        pytest.skip("PostgreSQL only")
    from test_multi_user import _fresh_postgres

    from mailanalyzer.db import ensure_rls, rls_state
    _fresh_postgres(PG_URL)
    engine = make_engine(PG_URL)
    init_db(engine)
    with engine.begin() as c:
        c = c.execution_options(no_rls=True)
        assert rls_state(c) == "ok"
        c.execute(text("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM ma_rls"))
        assert rls_state(c) == "no_rights"
        c.execute(text("GRANT SELECT ON ALL TABLES IN SCHEMA public TO ma_rls"))
        assert rls_state(c) == "no_rights"          # reading alone is not enough
        assert ensure_rls(c) == "ok"
    init_db(engine)                                  # and every start looks again
    with engine.connect() as c:
        assert rls_state(c.execution_options(no_rls=True)) == "ok"
    engine.dispose()


# ----------------------------------------------------------- in the backup service
from datetime import date  # noqa: E402


def test_which_full_backups_stay(tmp_path):
    today = date(2026, 12, 27)

    def make(*names):
        for old in tmp_path.iterdir():
            old.unlink()
        for name in names:
            (tmp_path / name).write_bytes(b"x")

    def left():
        return sorted(p.name for p in tmp_path.iterdir())

    # several on one day: the newest of the day stays – and the one before it, as one of the two newest
    make("2026-12-27_0300.7z", "2026-12-27_1100.7z", "2026-12-27_1105.7z", "2026-12-26_0300.7z", "notes.txt")
    assert fb.thin_out(tmp_path, today, 7, 4, 3) == 1
    assert left() == ["2026-12-26_0300.7z", "2026-12-27_1100.7z", "2026-12-27_1105.7z", "notes.txt"]
    # the next day it goes
    assert fb.thin_out(tmp_path, date(2026, 12, 28), 7, 4, 3) == 0
    (tmp_path / "2026-12-28_0300.7z").write_bytes(b"x")
    assert fb.thin_out(tmp_path, date(2026, 12, 28), 7, 4, 3) == 1
    assert left() == ["2026-12-26_0300.7z", "2026-12-27_1105.7z", "2026-12-28_0300.7z", "notes.txt"]
    # days, then weeks, then months
    names = [f"2026-{m:02d}-{d:02d}_0300.7z" for m in (8, 9, 10, 11, 12) for d in range(1, 29)]
    make(*names)
    fb.thin_out(tmp_path, today, 7, 4, 3)
    kept = left()
    assert [n for n in kept if n >= "2026-12-21"] == [f"2026-12-{d:02d}_0300.7z" for d in range(21, 29)]
    weekly = [n for n in kept if "2026-11-23" <= n < "2026-12-21"]
    assert len(weekly) == 4 and weekly[-1] == "2026-12-20_0300.7z"      # a Sunday: the last of its week
    monthly = [n for n in kept if n < "2026-11-23"]
    assert monthly == ["2026-08-28_0300.7z", "2026-09-28_0300.7z", "2026-10-28_0300.7z", "2026-11-22_0300.7z"][-len(monthly):]
    assert len(monthly) <= 4 and "2026-08-01_0300.7z" not in kept
    # the backup did not run for two years: the two newest stay all the same
    make("2024-01-01_0300.7z", "2024-01-02_0300.7z", "2024-01-03_0300.7z")
    assert fb.thin_out(tmp_path, today, 7, 4, 3) == 1
    assert left() == ["2024-01-02_0300.7z", "2024-01-03_0300.7z"]
    # removing all of them leaves what is not a full backup
    make("2026-12-27_0300.7z", "notes.txt")
    assert fb.remove_all(tmp_path) == 1 and left() == ["notes.txt"]


def _runner(db, tmp_path, monkeypatch, full=True, password=PW, clock=None):
    from mailanalyzer.backup import BackupRunner
    from mailanalyzer.config import AppConfig, BackupConfig
    from mailanalyzer.storage import RawStore
    monkeypatch.setenv("MA_BACKUP_PASSWORD", "mailbox-archive-password")
    backup = BackupConfig(enabled=True, target_dir=str(tmp_path / "bk"), full=full, compression_level=1)
    backup._full_password = password
    cfg = AppConfig(backup=backup, data_dir=str(tmp_path / "data"))
    (tmp_path / "data").mkdir(exist_ok=True)
    factory = make_session_factory(make_engine(db.url))
    return BackupRunner(cfg, factory, RawStore(tmp_path / "raw"), clock=clock or (lambda: NOW)), factory


@needs_7z
def test_the_backup_run_writes_the_full_backup_when_switched_on(db, tmp_path, monkeypatch):
    from mailanalyzer.backup import STATUS_KEY, VERIFY_KEY, get_setting
    runner, factory = _runner(db, tmp_path, monkeypatch, full=False)
    stats = runner.run()
    assert "full" not in stats and not (tmp_path / "bk" / fb.DIR).exists()          # off by default

    runner, factory = _runner(db, tmp_path, monkeypatch, password=None)
    stats = runner.run()
    assert stats["failed"] == {fb.DIR: fb.NO_PASSWORD} and not fb.archives(tmp_path / "bk" / fb.DIR)
    assert get_setting(factory, STATUS_KEY)["ok"] is False

    runner, factory = _runner(db, tmp_path, monkeypatch)
    stats = runner.run()
    assert stats["failed"] == {} and stats["full"]["file"] == fb.file_name(NOW.astimezone())
    found = fb.archives(tmp_path / "bk" / fb.DIR)
    assert [p.name for p in found] == [stats["full"]["file"]]
    assert fb.check(found[0], PW)["ok"]
    with pytest.raises(fb.FullBackupError):                 # not the password of the mailbox archives
        fb.read_header(found[0], "mailbox-archive-password")
    status = get_setting(factory, fb.STATUS_KEY)
    assert status["count"] == 1 and status["last"]["size"] == found[0].stat().st_size
    # the check of the backup looks at the newest full backup too
    result = runner.verify()
    assert result["full"]["ok"] and result["full"]["archive"] == found[0].name and result["full"]["files"]
    assert get_setting(factory, fb.STATUS_KEY)["check"]["ok"] is True
    assert get_setting(factory, VERIFY_KEY)["full"]["ok"] is True
    # a second run a day later, and thinning out
    later = datetime(2026, 12, 28, 3, 0, tzinfo=timezone.utc)
    runner, factory = _runner(db, tmp_path, monkeypatch, clock=lambda: later)
    runner.run()
    assert len(fb.archives(tmp_path / "bk" / fb.DIR)) == 2
    factory.kw["bind"].dispose()


@needs_7z
def test_a_broken_full_backup_fails_the_check_and_switching_off_can_remove_them(db, tmp_path, monkeypatch):
    import threading

    from mailanalyzer.backup import get_setting, serve, update_setting
    runner, factory = _runner(db, tmp_path, monkeypatch)
    runner.run()
    archive = fb.archives(tmp_path / "bk" / fb.DIR)[0]
    archive.write_bytes(archive.read_bytes()[:-200] + b"\0" * 200)
    result = runner.verify()
    assert result["ok"] is False and result["full"]["ok"] is False and result["full"]["error"]
    # no password any more: said, not crashed
    runner.config.backup._full_password = None
    assert runner.verify()["full"]["error"] == fb.NO_PASSWORD
    # the admin switched it off and asked for the archives to go
    (tmp_path / "bk" / fb.DIR / "eigene-notiz.txt").write_text("bleibt")
    update_setting(factory, fb.PURGE_KEY, at="now")
    stop = threading.Event()

    def once():
        serve(runner, "03:00", stop, poll=0.01)
    runner.config.backup.full = True            # still on: nothing goes
    t = threading.Thread(target=once)
    t.start()
    for _ in range(300):
        if get_setting(factory, fb.PURGE_KEY) is None:
            break
        stop.wait(0.01)
    assert archive.exists()
    runner.config.backup.full = False
    update_setting(factory, fb.PURGE_KEY, at="now")
    for _ in range(300):
        if not archive.exists():
            break
        stop.wait(0.01)
    stop.set()
    t.join(timeout=5)
    assert not archive.exists() and (tmp_path / "bk" / fb.DIR / "eigene-notiz.txt").exists()
    assert get_setting(factory, fb.STATUS_KEY)["count"] == 0
    factory.kw["bind"].dispose()


def test_the_password_of_the_full_backup_is_stored_encrypted_and_apart(tmp_path, monkeypatch):
    from mailanalyzer import appconfig
    from mailanalyzer.config import AppConfig
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    secretbox.clear_cache()
    engine = make_engine(f"sqlite:///{tmp_path}/app.db")
    init_db(engine)
    factory = make_session_factory(engine)
    file_cfg = AppConfig(data_dir=str(tmp_path))
    key = appconfig.key_for(file_cfg)
    with factory() as s:
        assert appconfig.effective(file_cfg, s).backup.full_password() is None
        with pytest.raises(ValueError):
            appconfig.save_full_backup_password(s, key, "zu kurz")
        appconfig.save_backup_password(s, key, "a" * 20)
        appconfig.save_full_backup_password(s, key, "b" * 64)
        appconfig.save_sections(s, file_cfg, {"backup": {"full": True, "full_keep_days": 10}})
        s.commit()
    with factory() as s:
        stored = appconfig.overlay(s)
        assert "b" * 64 not in json.dumps(stored) and stored[appconfig.FULL_SECRET].startswith("v1:")
        cfg = appconfig.effective(file_cfg, s)
        assert cfg.backup.full_password() == "b" * 64 and cfg.backup.password() == "a" * 20
        assert cfg.backup.full is True and cfg.backup.full_keep_days == 10 and cfg.backup.full_keep_weeks == 4
        assert appconfig.has_full_backup_password(s) and appconfig.needs_key(s)
        appconfig.reset_sections(s)                   # "reset settings" keeps the passwords
        s.commit()
    with factory() as s:
        cfg = appconfig.effective(file_cfg, s)
        assert cfg.backup.full is False and cfg.backup.full_password() == "b" * 64
    engine.dispose()
    secretbox.clear_cache()


def test_a_replaced_key_file_is_used_without_a_restart(tmp_path, monkeypatch):
    """After a restore the web process writes the archive's key; worker and backup service
    read the same file and must not go on with the key they had loaded before."""
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    secretbox.clear_cache()
    first = secretbox.load_key(tmp_path)
    assert secretbox.load_key(tmp_path) == first
    other = os.urandom(32)
    # written by another process: this one's cache is not cleared
    tmp = tmp_path / "new"
    tmp.write_text(base64.b64encode(other).decode() + "\n")
    os.replace(tmp, tmp_path / secretbox.KEY_FILE)
    assert secretbox.load_key(tmp_path) == other
    token = secretbox.encrypt(secretbox.load_key(tmp_path), "geheim", "zweck")
    assert secretbox.decrypt(other, token, "zweck") == "geheim"
    secretbox.clear_cache()


@needs_7z
def test_preview_and_extras_of_an_uploaded_archive(db, tmp_path, monkeypatch):
    monkeypatch.setenv("MA_TRUSTED_PROXIES", "192.0.2.1")
    cfg = tmp_path / "config.yaml"
    cfg.write_text("ui:\n  theme: dark\n")
    archive, _ = _write(db, tmp_path, config_file=cfg)
    engine = plain_engine(db.url)
    header = fr.preview(engine, archive, PW)
    assert header["counts"]["users"] == 2 and header["revision"]
    with pytest.raises(fb.FullBackupError):
        fr.preview(engine, archive, "y" * 64)
    extra = fr.extras(archive, PW, header)
    assert extra["environment"]["MA_TRUSTED_PROXIES"] == "192.0.2.1" and "theme: dark" in extra["config"]
    seen = []
    fr.restore(engine, archive, PW, tmp_path / "new", LATER, progress=lambda step, done, of: seen.append(step))
    engine.dispose()
    assert seen[0] == "check" and seen[-1] == "finish" or db.kind == "sqlite"


# ------------------------------------------------------------------ restore test
@needs_7z
def test_the_restore_test_reads_the_archive_in_and_leaves_no_trace(db, tmp_path, monkeypatch):
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    secretbox.clear_cache()
    old = tmp_path / "old"
    old.mkdir()
    secretbox.load_key(old)
    _in_flight(db.url)                       # an installation in use: the test never asks for an empty one
    archive, header = _write(db, tmp_path, old)
    before = _snapshot(db.url)
    result = fr.restore_test(db.url, archive, PW, LATER, tmp_dir=tmp_path)
    assert result["ok"] and result["from_revision"] == header["revision"] == result["revision"]
    assert _snapshot(db.url) == before                              # the installation: every row as it was
    assert not list(old.parent.glob("**/secret.key.*")) and not (tmp_path / "new").exists()
    if db.kind == "postgres":
        assert result["rows"] == sum(t["rows"] for t in header["tables"])
        engine = plain_engine(db.url)
        with engine.connect() as c:
            assert c.execute(text("SELECT count(*) FROM pg_namespace WHERE nspname = :n"),
                             {"n": fr.TEST_SCHEMA}).scalar() == 0
            # nothing of the test is left in the catalogue of the app's schema either
            assert c.execute(text("SELECT count(*) FROM pg_tables WHERE schemaname = :n"),
                             {"n": fr.TEST_SCHEMA}).scalar() == 0
        engine.dispose()
    secretbox.clear_cache()


@needs_7z
def test_the_restore_test_finds_an_archive_that_cannot_be_read_in(db, tmp_path):
    if db.kind != "postgres":
        pytest.skip("tables are read in one by one on PostgreSQL only")
    import hashlib
    dest = tmp_path / "out"
    dest.mkdir()
    engine = plain_engine(db.url)
    header = fb.export(engine, dest, tmp_path, NOW, config_file=tmp_path / "none.yaml")
    engine.dispose()
    garbage = b"not\ta\trow\n"
    (dest / fb.TABLES / "tag.copy").write_bytes(garbage)
    tag = next(t for t in header["tables"] if t["name"] == "tag")
    tag.update(rows=1, bytes=len(garbage), sha256=hashlib.sha256(garbage).hexdigest())
    (dest / fb.HEADER).write_text(json.dumps(header))
    pack_dir(dest, tmp_path / "bad.7z", PW, 1)
    assert fb.check(tmp_path / "bad.7z", PW)["ok"]                  # readable, complete, unchanged – and still no good
    before = _snapshot(db.url)
    with pytest.raises(Exception):
        fr.restore_test(db.url, tmp_path / "bad.7z", PW, LATER)
    assert _snapshot(db.url) == before
    engine = plain_engine(db.url)
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM pg_namespace WHERE nspname = :n"), {"n": fr.TEST_SCHEMA}).scalar() == 0
    engine.dispose()


def test_the_restore_never_empties_another_schema_than_the_one_named(db, tmp_path):
    """The safety net of the restore test: its connection must work in the test schema."""
    if db.kind != "postgres" or not HAS_7Z:
        pytest.skip("PostgreSQL with 7-Zip")
    archive, _ = _write(db, tmp_path)
    before = _snapshot(db.url)
    engine = plain_engine(db.url)              # works in the app's schema
    with pytest.raises(fb.FullBackupError):
        fr.restore(engine, archive, PW, None, LATER, allow_in_use=True, only_schema=fr.TEST_SCHEMA)
    engine.dispose()
    # the test schema does not exist: the connection has no schema at all – refused as well
    engine = plain_engine(db.url, schema=fr.TEST_SCHEMA)
    with pytest.raises(fb.FullBackupError):
        fr.restore(engine, archive, PW, None, LATER, allow_in_use=True, only_schema=fr.TEST_SCHEMA)
    engine.dispose()
    assert _snapshot(db.url) == before


@needs_7z
def test_the_backup_service_runs_the_restore_test_on_request(db, tmp_path, monkeypatch):
    from mailanalyzer.backup import REQUEST_KEY, get_setting, take_request, update_setting
    runner, factory = _runner(db, tmp_path, monkeypatch, password=None)
    assert runner.restore_test()["error"] == fb.NO_PASSWORD
    runner, factory = _runner(db, tmp_path, monkeypatch)
    assert runner.restore_test()["error"] == "Noch kein Vollbackup vorhanden"
    runner.run()
    before = _snapshot(db.url)
    entry = runner.restore_test()
    assert entry["ok"] and entry["archive"] == fb.archives(tmp_path / "bk" / fb.DIR)[-1].name and not entry["running"]
    stored = get_setting(factory, fb.STATUS_KEY)["restore_test"]
    assert stored["ok"] is True and stored["revision"]
    after = _snapshot(db.url)
    after["setting"] = before["setting"] = []           # the result itself is written there
    assert after == before
    update_setting(factory, REQUEST_KEY, kind="restoretest")
    assert take_request(factory) == "restoretest"
    factory.kw["bind"].dispose()
