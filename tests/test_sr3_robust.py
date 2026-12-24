"""Security review 3, phase Q: robustness and small fixes."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from mailanalyzer import netguard, transfer
from mailanalyzer.compose import known_addresses
from mailanalyzer.models import ContactAddress, Message, Outgoing, utcnow
from mailanalyzer.outbox import SendRejected
from mailanalyzer.smtp import SendError, submit

from fake_imap import make_raw
from test_actions import setup  # noqa: F401
from test_compose import _queue, env, web  # noqa: F401


# ------------------------------------------------------------ R3-23 settings import
def _import(factory, data):
    with factory() as s:
        out = transfer.import_data(s, {"format": transfer.FORMAT, "version": 1, **data})
        s.commit()
        return out


def test_import_ignores_wrong_types(factory):
    stats = _import(factory, {
        "tags": [{"name": "A", "color": 5, "messages": 7}, {"name": "B", "messages": [{"x": 1}, None]}],
        "contacts": [{"name": "x", "addresses": "a@b.de"}, {"name": {}, "notes": {"x": 1},
                     "addresses": [{"address": 5}, {"address": "ok@example.org", "expect_mode": ["x"],
                                                    "expect_dkim": [1, "d.example"], "label": []}]}],
        "searches": [{"name": "s", "query": {"a": 1}}],
        "display": "nonsense"})
    assert stats["tags"] == 2 and stats["addresses"] == 1


def test_import_caps_new_addresses(factory, monkeypatch):
    monkeypatch.setattr(transfer, "MAX_ADDRESSES", 3)
    monkeypatch.setattr(transfer, "BATCH", 2)
    stats = _import(factory, {"contacts": [{"name": f"c{i}", "addresses": [{"address": f"c{i}@example.org"}]}
                                           for i in range(6)]})
    assert stats["addresses"] == 3 and stats["skipped"] == 3
    with factory() as s:
        assert len(list(s.scalars(select(ContactAddress)))) == 3


# ------------------------------------------------------------ R3-31 sending
def test_uploaded_mail_does_not_make_a_recipient_known(factory):
    with factory() as s:
        s.add(Message(sha256="u" * 64, size=1, source="upload", from_addr="stranger@example.org",
                      first_seen_at=utcnow()))
        s.add(Message(sha256="i" * 64, size=1, source="imap", from_addr="friend@example.org",
                      first_seen_at=utcnow()))
        s.commit()
        assert known_addresses(s, ["stranger@example.org", "friend@example.org"]) == {"friend@example.org"}


def test_blocked_smtp_server_is_a_failure_not_uncertain():
    def blocked(cfg):
        raise netguard.PrivateTarget("10.0.0.1 is internal")
    with pytest.raises(SendError) as err:
        submit(None, "a@example.org", ["b@example.org"], b"x", connector=blocked)
    assert err.value.kind == "permanent"


def test_retry_counts_towards_the_limits(env):  # noqa: F811
    oid, _ = _queue(env, delay=0)
    with env.factory() as s:
        row = s.get(Outgoing, oid)
        row.state = "failed"
        s.commit()
    env.config = env.cfg.model_copy(update={"compose": env.cfg.compose.model_copy(update={
        "limits": env.cfg.compose.limits.model_copy(update={"per_hour": 1})})})
    _queue(env, delay=0)       # a second mail this hour uses the limit up
    with pytest.raises(SendRejected):
        env.retry(oid)


def test_answered_flag_can_be_undone(setup):  # noqa: F811
    reader, writer, syncer, svc = setup()
    uid = reader.add("INBOX", make_raw(1))
    syncer.run(reader)
    r = svc.perform("answered", [(1, None)])
    assert b"\\Answered" in reader.folders["INBOX"].messages[uid][1]
    svc.undo(r.batch_id)
    assert b"\\Answered" not in reader.folders["INBOX"].messages[uid][1]


@pytest.mark.parametrize("name", ["a*b", "50%", 'x"y', "a\x7fb", "back\\slash"])
def test_folder_names_with_imap_specials_are_refused(setup, name):  # noqa: F811
    from mailanalyzer.actions import ActionError
    _, _, _, svc = setup()
    with pytest.raises(ActionError):
        svc._leaf_name(name)


# ------------------------------------------------------------ R3-32 parser, zip, odd input
def test_many_mime_parts_are_capped_and_reported():
    import time
    from mailanalyzer.analysis.indicators import Finding  # noqa: F401 – module import check
    from mailanalyzer.parsing import MAX_PARTS, mime_parts
    parts = b"".join(b"--b\r\nContent-Type: text/plain\r\n\r\nx\r\n" for _ in range(MAX_PARTS + 500))
    raw = (b"From: a@example.org\r\nSubject: many\r\nMIME-Version: 1.0\r\n"
           b"Content-Type: multipart/mixed; boundary=b\r\n\r\n" + parts + b"--b--\r\n")
    start = time.monotonic()
    found = mime_parts(raw)
    assert time.monotonic() - start < 10
    assert len(found) <= MAX_PARTS + 1 and any(p.too_many for p in found)


def test_damaged_zip_member_is_skipped_and_the_rest_imported():
    import io
    import zipfile
    from mailanalyzer.importing import Item, iter_upload
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("good.eml", make_raw(1))
        z.writestr("bad.eml", make_raw(2) * 50)
    data = bytearray(buf.getvalue())
    with zipfile.ZipFile(io.BytesIO(bytes(data))) as z:
        info = z.getinfo("bad.eml")
    start = info.header_offset + 30 + len(info.filename) + len(info.extra)
    for i in range(start + 5, start + 40):
        data[i] ^= 0xFF
    out = list(iter_upload("x.zip", bytes(data), max_total=50 * 1024 * 1024))
    items = [x for x in out if isinstance(x, Item)]
    notes = [x for x in out if isinstance(x, str)]
    assert len(items) == 1 and any("bad.eml" in n for n in notes)


def test_odd_input_gets_400_not_500(web):  # noqa: F811
    assert web.get("/mail?q=a%00b").status_code == 400
    assert web.get("/messages/" + "9" * 30 + "/pane").status_code in (400, 404)
    deep = "[" * 50_000 + "]" * 50_000
    r = web.post("/actions", content=deep, headers={"Origin": "http://testserver",
                                                     "Content-Type": "application/json"})
    assert r.status_code < 500


def test_long_search_is_cut():
    from mailanalyzer import search
    pq = search.parse("a\x00b " + "x" * 50_000)
    assert pq.text[0].text == "ab" and sum(len(t.text) for t in pq.text) < search.MAX_QUERY


def test_header_text_stays_on_one_line():
    from mailanalyzer.compose import one_line
    assert one_line("Hallo\r\nBcc: x@evil.example y\x85z") == "Hallo Bcc: x@evil.example y z"


# ------------------------------------------------------------ R3-33 login error, known sender
def test_login_page_shows_only_known_error_texts(web):  # noqa: F811
    web.cookies.clear()
    page = web.get("/login?error=Ihr+Konto+wurde+gesperrt.+Bitte+evil.example+aufrufen").text
    assert "evil.example" not in page


def test_known_sender_needs_synced_and_authenticated_mail(factory):
    from mailanalyzer.verdict import is_known_sender
    with factory() as s:
        for i, (source, dmarc) in enumerate([("upload", "pass"), ("upload", "pass"),
                                             ("imap", "fail"), ("imap", "fail")]):
            s.add(Message(sha256=f"{i}" * 64, size=1, source=source, auth_dmarc=dmarc,
                          from_addr="boss@example.org", first_seen_at=utcnow()))
        s.commit()
        assert not is_known_sender(s, "boss@example.org")
        for i in (7, 8):           # on two different days (SR6 B6-02)
            s.add(Message(sha256=f"{i}" * 64, size=1, source="imap", auth_dmarc="pass",
                          from_addr="boss@example.org", first_seen_at=utcnow() - timedelta(days=i - 7)))
        s.commit()
        assert is_known_sender(s, "boss@example.org")


# ------------------------------------------------------------ R3-34 texts in the interface
def test_analysis_texts_follow_the_interface_language():
    from mailanalyzer.i18n import analysis
    assert analysis("keine DKIM-Signatur", "en") == "no DKIM signature"
    assert analysis("keine DKIM-Signatur", "de") == "keine DKIM-Signatur"
    assert analysis("etwas ganz Unbekanntes", "en") == "etwas ganz Unbekanntes"


def test_action_errors_are_readable():
    import socket
    from imapclient.exceptions import LoginError
    from mailanalyzer.actions import friendly_error
    assert friendly_error(ConnectionRefusedError(61, "Connection refused")) == "Mailserver nicht erreichbar"
    assert friendly_error(socket.timeout()) == "Mailserver antwortet nicht (Zeitüberschreitung)"
    assert friendly_error(LoginError("x")) == "Anmeldung am Mailserver fehlgeschlagen"
    msg = friendly_error(Exception(b"[TRYCREATE] no such\r\nmailbox"))
    assert msg == "Mailserver meldet: [TRYCREATE] no such mailbox"


def test_status_says_why_the_backup_service_did_not_start(web, monkeypatch):  # noqa: F811
    from mailanalyzer import backup
    from mailanalyzer.web import app as webapp
    monkeypatch.setattr(webapp.app.state.config.backup, "enabled", True)
    backup.update_setting(web.factory, backup.STATUS_KEY, not_started="Kein Backup-Passwort gesetzt")
    page = web.get("/status").text
    assert "Backup-Dienst nicht gestartet: Kein Backup-Passwort gesetzt" in page
