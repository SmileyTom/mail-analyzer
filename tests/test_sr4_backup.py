"""Regression tests for review 4, phase V: backup names and manifest, missing
originals, SQLite downgrades."""
from __future__ import annotations

from datetime import datetime, timezone

from alembic import command
from sqlalchemy import text

from mailanalyzer import backup
from mailanalyzer.db import alembic_config, make_engine
from mailanalyzer.models import Message

from test_contacts import client, mail  # noqa: F401


# ---------------------------------------------------------------- E4-08
def test_long_folder_names_are_shortened_and_stay_unique():
    a, b = "x" * 300, "x" * 299 + "y"
    sa, sb = backup.safe_folder(a, "/"), backup.safe_folder(b, "/")
    assert len(sa.encode()) <= 200 and len(sb.encode()) <= 200 and sa != sb
    assert backup.safe_folder("ä" * 150 + "/kurz", "/").split("/")[1] == "kurz"
    assert len(backup.safe_folder("ä" * 150, "/").encode()) <= 200
    assert backup.safe_folder("INBOX/Rechnungen", "/") == "INBOX/Rechnungen"


# ---------------------------------------------------------------- D4-16
def test_manifest_cells_are_not_formulas():
    e = backup.Entry(path="=x/1.eml", sha256="a" * 64, date=datetime(2026, 1, 1, tzinfo=timezone.utc),
                     from_="@evil", to="+1", subject="=HYPERLINK(\"http://x\")", folder="-f",
                     message_id="<m@x>", status="present", deleted_at="")
    text_ = backup.manifest_csv([e]).decode()
    row = text_.splitlines()[1]
    assert row.startswith("'=x/1.eml") and ",'@evil,'+1," in row and "'=HYPERLINK" in row and ",'-f," in row
    assert backup._uncell("'=x/1.eml") == "=x/1.eml" and backup._uncell("'normal") == "'normal"


# ---------------------------------------------------------------- E4-07
def test_sqlite_downgrade_with_draft_attachments(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path}/d.db")      # foreign keys on, as in the app
    with engine.begin() as c:
        command.upgrade(alembic_config(c), "0022")
        c.execute(text("INSERT INTO draft (id, account_id, identity, to_addrs, cc_addrs, bcc_addrs, subject, body, "
                       "mode, state, created_at, updated_at) VALUES (1, 'a', 'me@x.example', '', '', '', "
                       "'s', 'b', 'new', 'editing', '2026-01-01', '2026-01-01')"))
        c.execute(text("INSERT INTO draft_attachment (draft_id, filename, content_type, size, data, created_at) "
                       "VALUES (1, 'a.txt', 'text/plain', 1, x'41', '2026-01-01')"))
    with engine.begin() as c:
        command.downgrade(alembic_config(c), "0021")
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM draft_attachment")).scalar() == 1
        assert c.execute(text("PRAGMA foreign_keys")).scalar() == 1
    with engine.begin() as c:
        command.upgrade(alembic_config(c), "head")
    engine.dispose()


# ---------------------------------------------------------------- E4-06
def test_missing_original_shows_a_notice_not_an_error(client):  # noqa: F811
    with client.app.state.factory() as s:
        m = mail(s, store=client.app.state.store)
        s.commit()
        mid, sha = m.id, m.sha256
    client.app.state.store.path(sha).unlink()
    pane = client.get(f"/messages/{mid}/pane")
    assert pane.status_code == 200 and "Originaldaten" in pane.text
    for tab in ("headers", "mime", "raw"):
        assert client.get(f"/messages/{mid}/pane?tab={tab}").status_code == 200
    r = client.get(f"/messages/{mid}/raw")
    assert r.status_code == 404 and "Originaldaten" in r.text
    assert client.get(f"/mail?msg={mid}&view=all").status_code == 200
    with client.app.state.factory() as s:
        assert s.get(Message, mid) is not None
