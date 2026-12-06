"""Phase 6: upload mode (mbox/zip/paste/attached mails), no-config start, serve CLI."""

from __future__ import annotations

import base64
import io
import zipfile
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from mailanalyzer import tenancy
from mailanalyzer import importing
from mailanalyzer.config import AccountConfig, AppConfig, ConfigError, load_config
from mailanalyzer.models import Message, utcnow

ORIGIN = {"origin": "http://testserver"}
JSON = {**ORIGIN, "accept": "application/json"}


def mail(n: int, body: str = "Hallo\r\n") -> bytes:
    return (f"Received: from mx.example.org by mx.example.net\r\n"
            f"From: Sender {n} <s{n}@example.org>\r\nTo: me@example.net\r\n"
            f"Subject: Mail {n}\r\nMessage-ID: <m{n}@example.org>\r\n"
            f"Date: Mon, 03 Mar 2025 10:00:00 +0000\r\n\r\n{body}").encode()


PHISH = mail(99, "Bitte Konto bestätigen\r\nFrom the team\r\n")


def forward_as_attachment(inner: bytes, encoding: str = "7bit") -> bytes:
    body = inner if encoding == "7bit" else base64.encodebytes(inner)
    ctype = "message/rfc822" if encoding == "7bit" else "application/octet-stream; name=phish.eml"
    return (b"From: Kollege <k@example.net>\r\nTo: abuse@example.net\r\nSubject: Fwd: Verdacht\r\n"
            b"Date: Tue, 04 Mar 2025 08:00:00 +0000\r\nMIME-Version: 1.0\r\n"
            b"Content-Type: multipart/mixed; boundary=\"b1\"\r\n\r\n"
            b"--b1\r\nContent-Type: text/plain\r\n\r\nSiehe Anhang\r\n"
            b"--b1\r\nContent-Type: " + ctype.encode() + b"\r\n"
            b"Content-Disposition: attachment; filename=\"phish.eml\"\r\n"
            b"Content-Transfer-Encoding: " + encoding.encode() + b"\r\n\r\n"
            + body + b"\r\n--b1--\r\n")


# ------------------------------------------------------------------ importing
def test_mbox_split_and_unquote():
    box = (b"From s1@example.org Mon Mar  3 10:00:00 2025\n" + mail(1) + b"\n"
           b"From s2@example.org Mon Mar  3 10:00:00 2025\n" + mail(2, ">From the team\r\nbye\r\n") + b"\n")
    res = importing.split_upload("export.mbox", box, 10**7)
    assert not res.errors
    assert [i.name for i in res.items] == ["export.mbox #1", "export.mbox #2"]
    assert res.items[0].raw == mail(1)
    assert b"\nFrom the team" in res.items[1].raw   # mboxrd quoting undone


def test_zip_with_eml_and_mbox_and_junk():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("a.eml", mail(1))
        zf.writestr("sub/b.mbox", b"From x Mon Mar  3 10:00:00 2025\n" + mail(2))
        zf.writestr("__MACOSX/._a.eml", b"junk")
        zf.writestr("notes.txt", b"just some notes")
        zf.writestr("outlook.msg", importing.OLE_MAGIC + b"rest")
    res = importing.split_upload("mails.zip", buf.getvalue(), 10**7)
    assert sorted(i.raw for i in res.items) == sorted([mail(1), mail(2)])
    assert any("notes.txt" in e and "keine E-Mail" in e for e in res.errors)
    assert any("outlook.msg" in e and ".msg" in e for e in res.errors)


def test_zip_bomb_is_limited():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("a.eml", mail(1) + b"x" * 2_000_000)
    res = importing.split_upload("big.zip", buf.getvalue(), 1_000_000)
    assert not res.items and "größer" in res.errors[0]


def test_zip_is_read_member_by_member_from_a_file():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("a.eml", mail(1))
        zf.writestr("gross.eml", mail(2) + b"x" * 300_000)
        zf.writestr("b.eml", mail(3))
    buf.seek(0)
    it = importing.iter_upload("mails.zip", buf, 10**7, max_member=100_000)
    first = next(it)                       # the first mail before the rest is unpacked
    assert isinstance(first, importing.Item) and first.raw == mail(1)
    rest = list(it)
    assert [x.raw for x in rest if isinstance(x, importing.Item)] == [mail(3)]
    assert any("gross.eml" in x and "größer" in x for x in rest if isinstance(x, str))


def test_msg_and_non_mail_rejected():
    assert "Format .msg" in importing.split_upload("x.msg", importing.OLE_MAGIC, 10**6).errors[0]
    assert importing.split_upload("bild.png", b"\x89PNG\r\n\x1a\n...", 10**6).errors
    assert importing.split_upload("leer.eml", b"just text\nno headers", 10**6).errors


def test_pasted_text_with_leading_blank_lines():
    res = importing.split_upload("eingefügt.eml", b"\xef\xbb\xbf\n\n  " + mail(5), 10**6)
    assert res.items[0].raw == mail(5)


@pytest.mark.parametrize("encoding", ["7bit", "base64"])
def test_attached_message_is_byte_exact(encoding):
    outer = forward_as_attachment(PHISH, encoding)
    found = importing.attached_messages(outer)
    assert len(found) == 1
    assert found[0][0] == "phish.eml"
    assert found[0][1] == PHISH   # unchanged, so DKIM can still verify
    assert importing.count_attached(outer) == 1
    assert importing.count_attached(PHISH) == 0


# ------------------------------------------------------------------- config
def test_missing_config_starts_in_upload_mode(tmp_path, monkeypatch):
    monkeypatch.delenv("MA_CONFIG_REQUIRED", raising=False)
    cfg = load_config(tmp_path / "nope.yaml")
    assert cfg.accounts == [] and cfg.upload.retention_days == 30
    monkeypatch.setenv("MA_CONFIG_REQUIRED", "1")
    with pytest.raises(ConfigError):
        load_config(tmp_path / "nope.yaml")


def test_postgres_password_file(tmp_path, monkeypatch):
    from mailanalyzer.db import database_url
    (tmp_path / "pw").write_text("s3cr@t/with:chars\n")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    monkeypatch.setenv("POSTGRES_HOST", "db")
    monkeypatch.setenv("POSTGRES_PASSWORD_FILE", str(tmp_path / "pw"))
    assert database_url().password == "s3cr@t/with:chars"


def test_cli_roles(monkeypatch):
    from mailanalyzer import cli
    seen = {}
    monkeypatch.setattr(cli, "serve", lambda role, host, port: seen.update(role=role, port=port))
    cli.main(["serve", "--role", "web", "--port", "9000"])
    assert seen == {"role": "web", "port": 9000}
    with pytest.raises(SystemExit):
        cli.main(["serve", "--role", "nonsense"])


# ---------------------------------------------------------------------- web
@pytest.fixture
def client(tmp_path, monkeypatch):
    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    from test_analysis import FakeDns
    with TestClient(webapp.app) as c:
        webapp.app.state.runner.dns = FakeDns({})
        yield c


def count(client, **where) -> int:
    with client.app.state.factory() as s:
        stmt = select(func.count()).select_from(Message)
        for k, v in where.items():
            stmt = stmt.where(getattr(Message, k) == v)
        return s.scalar(stmt)


def test_upload_only_start_page(client):
    r = client.get("/")
    assert r.url.path == "/mail" and "view=uploads" in str(r.url)
    assert "Mail hierher ziehen" in r.text and "Wie bekomme ich eine Mail als Datei?" in r.text
    assert "Alle Posteingänge" not in r.text and 'href="/stats"' not in r.text


def test_mailbox_mode_keeps_normal_start(client):
    client.app.state.config = AppConfig(accounts=[AccountConfig(
        id="a", name="A", host="imap.example.org", username="u", password_env="X")])
    try:
        r = client.get("/")
        assert "view=inbox" in str(r.url) and "Alle Posteingänge" in r.text
    finally:
        client.app.state.config = AppConfig()


def test_upload_mbox_json_with_errors(client):
    box = b"From a Mon Mar  3 10:00:00 2025\n" + mail(1) + b"\nFrom b Mon Mar  3 10:00:00 2025\n" + mail(2)
    r = client.post("/upload", headers=JSON, files=[
        ("files", ("box.mbox", box, "application/mbox")),
        ("files", ("x.msg", importing.OLE_MAGIC + b"..", "application/vnd.ms-outlook"))])
    data = r.json()
    assert r.status_code == 200 and data["count"] == 2
    assert len(data["errors"]) == 1 and "Format .msg" in data["errors"][0]
    assert "view=uploads" in data["url"]
    assert count(client, source="upload") == 2
    r = client.post("/upload", headers=JSON, files=[("files", ("x.txt", b"hello", "text/plain"))])
    assert r.status_code == 422 and r.json()["count"] == 0


def test_attached_mail_offered_and_imported(client):
    r = client.post("/upload", headers=JSON,
                    files=[("files", ("fwd.eml", forward_as_attachment(PHISH, "base64"), "message/rfc822"))])
    url = r.json()["url"]
    page = client.get(url).text
    assert "Angehängte Mail analysieren" in page
    mid = int(url.split("msg=")[1].split("&")[0])
    r = client.post(f"/messages/{mid}/attached", headers=ORIGIN)
    assert r.status_code == 200 and "Mail 99" in r.text
    with client.app.state.factory() as s, tenancy.as_user(1):
        inner = s.scalar(select(Message).where(Message.subject == "Mail 99"))
        assert inner.source == "upload" and "phish.eml" in inner.upload_name
        assert client.app.state.store.get(inner.sha256) == PHISH


def test_retention_setting_and_delete_all(client):
    client.post("/upload", headers=JSON, files=[("files", ("a.eml", mail(1), "message/rfc822")),
                                                ("files", ("b.eml", mail(2), "message/rfc822"))])
    page = client.get("/settings").text
    assert "Automatisch löschen nach (Tagen)" in page and "Alle hochgeladenen Mails löschen" in page
    r = client.post("/settings", headers=ORIGIN, data={"layout": "three_column", "theme": "system", "density": "compact",
                                                        "page_size": "50", "visible_tabs": ["message"],
                                                        "upload_retention_days": "7"})
    assert "saved=1" in str(r.url)
    # one upload is older than 7 days → removed by the cleanup
    with client.app.state.factory() as s:
        from mailanalyzer.models import MessageUserState
        m = s.scalar(select(Message).where(Message.subject == "Mail 1"))
        s.get(MessageUserState, (1, m.id)).uploaded_at = utcnow() - timedelta(days=8)
        s.commit()
    assert client.app.state.runner.cleanup_uploads() == 1
    assert count(client, source="upload") == 1
    r = client.post("/uploads/delete", headers=ORIGIN)
    assert "1 hochgeladene Mail(s) gelöscht" in r.text
    assert count(client, source="upload") == 0
    r = client.post("/settings", headers=ORIGIN, data={"upload_retention_days": "-3", "layout": "three_column",
                                                        "theme": "system", "density": "compact", "page_size": "50"})
    assert "error=" in str(r.url)


def test_empty_sections_in_config_are_ignored(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("compose:\n  enabled: true\nui:\naccounts:\n#  - id: old\n#    preset: gmx\n")
    cfg = load_config(cfg_file)
    assert cfg.accounts == [] and cfg.compose.enabled


def _deep_mime(levels: int) -> bytes:
    head = (b"From: a@example.org\r\nSubject: Tief\r\nMessage-ID: <deep@example.org>\r\nMIME-Version: 1.0\r\n"
            b"Content-Type: multipart/mixed; boundary=b0\r\n\r\n")
    body = b"".join(b"--b%d\r\nContent-Type: multipart/mixed; boundary=b%d\r\n\r\n" % (i - 1, i)
                    for i in range(1, levels))
    body += b"--b%d\r\nContent-Type: text/plain\r\n\r\nInnen\r\n--b%d--\r\n" % (levels - 1, levels - 1)
    return head + body + b"".join(b"--b%d--\r\n" % i for i in range(levels - 2, -1, -1))


@pytest.mark.parametrize("levels", [150, 1200])
def test_deeply_nested_mail_can_be_read_and_analysed(client, levels):
    """BUG-03: Python's parser gives up at about 1,000 MIME levels – 500 everywhere."""
    r = client.post("/upload", headers=JSON, files=[("files", ("tief.eml", _deep_mime(levels), "message/rfc822"))])
    assert r.status_code == 200, r.text
    mid = int(r.json()["url"].split("msg=")[1].split("&")[0])
    for path in (f"/messages/{mid}/pane", f"/messages/{mid}/body", f"/messages/{mid}/report"):
        r = client.get(path)
        assert r.status_code == 200, path
    assert "Innen" in client.get(f"/messages/{mid}/body").text
    assert "verschachtelte MIME-Struktur" in client.get(f"/messages/{mid}/report").text
