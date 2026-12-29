from __future__ import annotations

import re
import smtplib
from datetime import timedelta
from email import message_from_bytes, policy

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from mailanalyzer import compose, i18n
from mailanalyzer.actions import ImapPool
from mailanalyzer.compose import build, parse_addresses, remove_header
from mailanalyzer.config import AccountConfig, AppConfig, ComposeConfig, Identity
from mailanalyzer.db import session_scope
from mailanalyzer.models import Draft, Event, Folder, Location, Message, Outgoing, utcnow
from mailanalyzer.outbox import Outbox, SendRejected
from mailanalyzer.smtp import SendError, submit
from mailanalyzer.sync import AccountSyncer

from fake_imap import FakeFolder, FakeIMAP, make_raw

ORIGIN = {"origin": "http://testserver"}
ME = Identity(address="me@web.de", name="Thomas")

ORIGINAL = (b"From: Bob <bob@example.org>\r\nTo: me@web.de, Carl <carl@example.com>\r\n"
            b"Cc: me2@gmx.de\r\nReply-To: Bob Office <office@example.org>\r\n"
            b"Subject: AW: Re: Rechnung\r\nMessage-ID: <abc@example.org>\r\nReferences: <root@example.org>\r\n"
            b"Date: Tue, 4 Mar 2025 08:00:00 +0000\r\n"
            b"DKIM-Signature: v=1; a=rsa-sha256; d=example.org; s=s1;\r\n b=AAAABBBB\r\n"
            b"MIME-Version: 1.0\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nHallo,\r\nanbei die Rechnung.\r\n")


# ------------------------------------------------------------------ config

def compose_url(client, query: str = "") -> str:
    """/compose with the token the app's own buttons carry (SR3 D-12)."""
    m = re.search(r"/compose\?t=([0-9a-f]+)", client.get("/mail").text)
    return "/compose?" + (query + "&" if query else "") + "t=" + (m.group(1) if m else "")

def test_sending_only_for_supported_presets_and_read_write(monkeypatch):
    ok = AccountConfig(id="w", preset="webde", username="me@web.de", password_env="X",
                       mode="read_write", send={"enabled": True})
    assert ok.send.smtp.host == "smtp.web.de" and ok.send.smtp.security == "starttls"
    assert ok.identities[0].address == "me@web.de"
    ionos = AccountConfig(id="i", preset="ionos", username="me@x.de", password_env="X", mode="read_write",
                          send={"enabled": True})                  # every preset can send
    assert ionos.send.smtp.port == 465 and ionos.send.save_sent
    gmail = AccountConfig(id="m", preset="gmail", username="me@gmail.com", password_env="X", mode="read_write",
                          send={"enabled": True})
    assert not gmail.send.save_sent                                 # Gmail files sent mail itself
    own = AccountConfig(id="o", host="imap.example.org", username="me@example.org", password_env="X",
                        mode="read_write", send={"enabled": True, "smtp": {"host": "smtp.example.org"}})
    assert own.can_send and own.send.smtp.port == 587
    with pytest.raises(ValueError, match="send.smtp"):
        AccountConfig(id="o", host="imap.example.org", username="me@example.org", password_env="X",
                      mode="read_write", send={"enabled": True})
    with pytest.raises(ValueError, match="read_write"):
        AccountConfig(id="g", preset="gmx", username="me@gmx.de", password_env="X", send={"enabled": True})
    cfg = ComposeConfig()
    assert cfg.undo_seconds == 10 and cfg.limits.per_hour == 30 and not cfg.enabled


# ------------------------------------------------------------------- build
def test_addresses():
    ok, bad = parse_addresses('Max <max@münchen.de>; bad@@x, "Doe, John" <j@d.org>, j@d.org, ü@x.de')
    assert ok == [("Max", "max@xn--mnchen-3ya.de"), ("Doe, John", "j@d.org")]
    assert bad == ["bad@@x", "ü@x.de"]


def test_subjects():
    assert compose.reply_subject("AW: Re: Rechnung") == "Re: Rechnung"
    assert compose.forward_subject("WG: Fwd: Info") == "Fwd: Info"
    assert compose.reply_subject("Re[2]: Test") == "Re: Test"


def test_reply_all_recipients_and_threading():
    p = compose.reply_prefill(ORIGINAL, "reply_all", {"me@web.de", "me2@gmx.de"}, "de")
    assert p.to == "Bob Office <office@example.org>"          # Reply-To wins
    assert p.cc == "Bob <bob@example.org>, Carl <carl@example.com>" or "carl@example.com" in p.cc
    assert "me2@gmx.de" not in p.cc and "me@web.de" not in p.cc
    assert p.in_reply_to == "<abc@example.org>"
    assert p.references == "<root@example.org> <abc@example.org>"
    assert p.subject == "Re: Rechnung" and p.identity_hint == "me@web.de"
    assert "schrieb Bob <bob@example.org>:" in p.body and "> anbei die Rechnung." in p.body
    en = compose.reply_prefill(ORIGINAL, "reply", set(), "en")
    assert "wrote:" in en.body and en.cc == ""


def test_reply_to_own_sent_mail_goes_to_its_recipients():
    sent = b"From: me@web.de\r\nTo: Anna <anna@example.net>\r\nSubject: Hi\r\nMessage-ID: <x@web.de>\r\n\r\nHi\r\n"
    p = compose.reply_prefill(sent, "reply", {"me@web.de"}, "de")
    assert p.to == "Anna <anna@example.net>" and p.identity_hint == "me@web.de"


def test_build_plain_text_with_bcc_copy():
    to, _ = parse_addresses("Bob <bob@example.org>")
    bcc, _ = parse_addresses("secret@example.net")
    b = build(ME, to, [], bcc, "Grüße", "Hallo Bob ✓\n\n-- \nThomas", attachments=[("r.pdf", "application/pdf", b"%PDF")])
    head = b.data.split(b"\r\n\r\n", 1)[0]
    assert b"Bcc: secret@example.net" in head
    assert b.rcpts == ["bob@example.org", "secret@example.net"]
    assert b.msgid.endswith("@web.de>") and b.envelope_from == "me@web.de"
    wire = remove_header(b.data, "Bcc")
    assert b"secret@example.net" not in wire
    m = message_from_bytes(wire, policy=policy.default)
    assert m["Subject"] == "Grüße" and m["X-Mailer"] is None
    assert m.get_body(("plain",)).get_content().startswith("Hallo Bob ✓")
    assert [p.get_filename() for p in m.iter_attachments()] == ["r.pdf"]


def test_header_injection_is_impossible():
    to, bad = parse_addresses("x@example.org\r\nBcc: victim@example.net")
    b = build(ME, to or [("", "x@example.org")], [], [], "Hi\r\nBcc: evil@example.net", "x")
    head = b.data.split(b"\r\n\r\n", 1)[0]
    assert b"\r\nBcc:" not in head


def test_forward_as_attachment_keeps_original_bytes():
    to, _ = parse_addresses("abuse@provider.example")
    b = build(ME, to, [], [], "Fwd: Rechnung", "Phishing, siehe Anhang", forward_raw=ORIGINAL)
    assert ORIGINAL.rstrip(b"\r\n") in b.data       # byte for byte, incl. DKIM-Signature folding
    m = message_from_bytes(b.data, policy=policy.default)
    parts = [p.get_content_type() for p in m.walk()]
    assert "message/rfc822" in parts


def test_forward_with_attachments_prefill():
    raw = (b"From: a@example.org\r\nSubject: Doc\r\nMIME-Version: 1.0\r\n"
           b"Content-Type: multipart/mixed; boundary=XX\r\n\r\n--XX\r\nContent-Type: text/plain\r\n\r\nsee file\r\n"
           b"--XX\r\nContent-Type: application/pdf; name=a.pdf\r\nContent-Disposition: attachment; filename=a.pdf\r\n"
           b"Content-Transfer-Encoding: base64\r\n\r\nJVBERg==\r\n--XX--\r\n")
    p = compose.forward_prefill(raw, "forward_attachments", "de")
    assert p.attachments == [("a.pdf", "application/pdf", b"%PDF")]
    assert "Weitergeleitete Nachricht" in p.body and p.subject == "Fwd: Doc"
    assert compose.forward_prefill(raw, "forward", "de").attachments == []


def test_lookalike_detection():
    known = {"paypal.com", "sparkasse.de", "example.org"}
    assert compose.lookalike_of("paypa1.com", known) == "paypal.com"
    assert compose.lookalike_of("sparkase.de", known) == "sparkasse.de"
    assert compose.lookalike_of("paypal.com", known) is None
    assert compose.lookalike_of("totally-different.de", known) is None


# -------------------------------------------------------------------- smtp
class FakeSMTP:
    """smtplib.SMTP stand-in; ``fail`` = (phase, code or exception)."""

    def __init__(self, fail=None, refuse=()):
        self.fail, self.refuse = fail, set(refuse)
        self.sent: list[tuple[str, list[str], bytes]] = []
        self.rcpts: list[str] = []

    def has_extn(self, name):
        return name == "8bitmime"

    def mail(self, sender, options=()):
        self.sender = sender
        if self.fail and self.fail[0] == "mail":
            return self.fail[1], b"try later"
        return 250, b"ok"

    def rcpt(self, r):
        if r in self.refuse:
            return 550, b"no such user"
        self.rcpts.append(r)
        return 250, b"ok"

    def data(self, data):
        if self.fail and self.fail[0] == "data":
            if isinstance(self.fail[1], Exception):
                raise self.fail[1]
            return self.fail[1], b"rejected"
        self.sent.append((self.sender, list(self.rcpts), data))
        return 250, b"2.0.0 queued as 4711"

    def quit(self):
        pass


def _acc(monkeypatch) -> AccountConfig:
    monkeypatch.setenv("TEST_PW", "secret")
    return AccountConfig(id="test", preset="webde", username="me@web.de", password_env="TEST_PW",
                         mode="read_write", send={"enabled": True},
                         identities=[{"address": "me@web.de", "name": "Thomas"}])


def test_submit_classifies_errors(monkeypatch):
    acc = _acc(monkeypatch)
    ok = FakeSMTP()
    r = submit(acc, "me@web.de", ["a@example.org"], b"x", connector=lambda c: ok)
    assert r.response.startswith("250") and ok.sent[0][1] == ["a@example.org"]
    part = FakeSMTP(refuse={"b@example.org"})
    r = submit(acc, "me@web.de", ["a@example.org", "b@example.org"], b"x", connector=lambda c: part)
    assert "b@example.org" in r.refused
    cases = [(("mail", 451), "temporary"), (("data", 554), "permanent"),
             (("data", smtplib.SMTPServerDisconnected("gone")), "uncertain")]
    for fail, kind in cases:
        with pytest.raises(SendError) as e:
            submit(acc, "me@web.de", ["a@example.org"], b"x", connector=lambda c, f=fail: FakeSMTP(fail=f))
        assert e.value.kind == kind
    with pytest.raises(SendError) as e:
        submit(acc, "me@web.de", ["b@example.org"], b"x", connector=lambda c: FakeSMTP(refuse={"b@example.org"}))
    assert e.value.kind == "permanent"

    def down(c):
        raise ConnectionRefusedError("nope")
    with pytest.raises(SendError) as e:
        submit(acc, "me@web.de", ["a@example.org"], b"x", connector=down)
    assert e.value.kind == "temporary"


def test_submit_against_real_smtp_server(monkeypatch):
    """aiosmtpd as a local SMTP server – checks the real smtplib dialogue."""
    aiosmtpd = pytest.importorskip("aiosmtpd.controller")
    received = []

    class Handler:
        async def handle_DATA(self, server, session, envelope):
            received.append((envelope.mail_from, envelope.rcpt_tos, envelope.content))
            return "250 OK"

    import socket
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    ctl = aiosmtpd.Controller(Handler(), hostname="127.0.0.1", port=port)
    ctl.start()
    try:
        acc = _acc(monkeypatch)
        b = build(ME, [("", "bob@example.org")], [], [("", "hidden@example.org")], "Test ä", "Hallo ✓")
        wire = remove_header(b.data, "Bcc")
        r = submit(acc, b.envelope_from, b.rcpts, wire,
                   connector=lambda c: smtplib.SMTP("127.0.0.1", port, timeout=5))
        assert r.response.startswith("250")
    finally:
        ctl.stop()
    frm, rcpts, content = received[0]
    assert frm == "me@web.de" and rcpts == ["bob@example.org", "hidden@example.org"]
    assert b"hidden@example.org" not in content
    assert message_from_bytes(content, policy=policy.default)["Subject"] == "Test ä"


# ------------------------------------------------------------------ outbox
@pytest.fixture
def env(monkeypatch, factory, store, clock):
    acc = _acc(monkeypatch)
    cfg = AppConfig(data_dir="/tmp", accounts=[acc], compose={"enabled": True})
    server = FakeIMAP(writable=True)
    server.folders["Gesendet"] = FakeFolder()
    server.add("INBOX", ORIGINAL)
    reader = FakeIMAP()
    reader.folders = server.folders
    AccountSyncer(acc, factory, store, clock=clock).run(reader)
    smtp = FakeSMTP()
    calls = []

    def fake_submit(a, sender, rcpts, data):
        calls.append(data)
        return submit(a, sender, rcpts, data, connector=lambda c: smtp)

    box = Outbox(cfg, factory, store, ImapPool(lambda c: server), submit=fake_submit, clock=clock)
    box.server, box.smtp, box.calls, box.cfg, box.clock = server, smtp, calls, cfg, clock
    return box


def _queue(box, rcpts=("bob@example.org",), bcc=(), mode="reply", ref=1, delay=None):
    built = build(ME, [("", r) for r in rcpts], [], [("", r) for r in bcc], "Re: Rechnung", "Danke!",
                  in_reply_to="<abc@example.org>")
    with session_scope(box.factory) as s:
        d = Draft(account_id="test", identity="me@web.de", to_addrs=", ".join(rcpts), mode=mode,
                  ref_message_id=ref, state="editing", subject="Re: Rechnung", body="Danke!")
        s.add(d)
        s.flush()
        row = box.enqueue(s, "test", built, draft_id=d.id, ref_message_id=ref,
                          ref_flag="answered" if mode == "reply" else None, delay=delay)
        return row.id, d.id


def test_outbox_undo_window_send_append_and_flag(env):
    oid, did = _queue(env, bcc=("hidden@example.org",))
    assert env.run_due() == 0                         # still within the undo period
    env.clock.advance(11)
    assert env.run_due() == 1
    sender, rcpts, data = env.smtp.sent[0]
    assert rcpts == ["bob@example.org", "hidden@example.org"] and b"hidden@example.org" not in data
    with env.factory() as s:
        row = s.get(Outgoing, oid)
        assert row.state == "sent" and row.append_state == "done" and row.smtp_response.startswith("250")
        assert s.get(Draft, did) is None
        types = [e.type for e in s.scalars(select(Event).where(Event.message_id == row.message_id))]
        assert {"send_queued", "sent", "appended"} <= set(types)
        loc = s.scalar(select(Location).where(Location.message_id == 1))
        assert "\\Answered" in loc.flags
    appended_raw, flags = list(env.server.folders["Gesendet"].messages.values())[0]
    assert flags == (b"\\Seen",) and b"Bcc: hidden@example.org" in appended_raw   # like Apple Mail
    assert b"\\Answered" in env.server.folders["INBOX"].messages[1][1]


def test_outbox_cancel_reopens_draft(env):
    oid, did = _queue(env)
    assert env.cancel(oid) == did
    env.clock.advance(60)
    assert env.run_due() == 0 and env.smtp.sent == []
    with env.factory() as s:
        assert s.get(Draft, did).state == "editing" and s.get(Outgoing, oid).state == "cancelled"
    assert env.cancel(oid) is None


def test_outbox_temporary_error_retries_then_fails(env):
    env.smtp.fail = ("mail", 451)
    oid, did = _queue(env, delay=0)
    for _ in range(5):
        env.run_due()
        env.clock.advance(3600)
    with env.factory() as s:
        row = s.get(Outgoing, oid)
        assert row.state == "failed" and row.attempts == 5 and "451" in row.last_error
        assert s.get(Draft, did).state == "editing"     # the user can fix and resend


def test_outbox_uncertain_is_never_resent(env):
    env.smtp.fail = ("data", smtplib.SMTPServerDisconnected("connection lost"))
    oid, _ = _queue(env, delay=0)
    env.run_due()
    env.clock.advance(3600)
    env.run_due()
    assert len(env.calls) == 1
    with env.factory() as s:
        assert s.get(Outgoing, oid).state == "uncertain"
    env.smtp.fail = None
    assert env.mark_sent(oid)
    with env.factory() as s:
        assert s.get(Outgoing, oid).append_state == "done"


def test_recover_marks_sending_as_uncertain(env):
    oid, _ = _queue(env, delay=0)
    with session_scope(env.factory) as s:
        s.get(Outgoing, oid).state = "sending"
    assert env.recover() == 1
    with env.factory() as s:
        assert s.get(Outgoing, oid).state == "uncertain"


def test_limits(env):
    lim = env.cfg.compose.limits
    with env.factory() as s:
        with pytest.raises(SendRejected, match="Empfänger"):
            env.check_limits(s, "test", [f"a{i}@example.org" for i in range(lim.max_recipients + 1)], [])
        with pytest.raises(SendRejected, match="MB"):
            env.check_limits(s, "test", ["bob@example.org"], [int(lim.max_attachment_mb * 1024 * 1024) + 1])
        with pytest.raises(SendRejected, match="neue Empfänger"):
            env.check_limits(s, "test", [f"new{i}@example.org" for i in range(11)], [])
        env.check_limits(s, "test", ["bob@example.org"], [])    # known sender → fine
    lim.per_hour = 2
    _queue(env)
    _queue(env)
    with env.factory() as s, pytest.raises(SendRejected, match="pro Stunde"):
        env.check_limits(s, "test", ["bob@example.org"], [])


def test_warnings(env):
    with env.factory() as s:
        ref = s.get(Message, 1)
        ref.auth_dmarc = "fail"
        w = compose.warnings(s, env.cfg.compose, rcpts=["office@example.org"], to_cc_count=12, subject="",
                             body="Siehe Anhang.\n> anbei", has_attachments=False, mode="reply", ref=ref,
                             ref_raw=ORIGINAL)
    codes = {x["code"] for x in w}
    assert {"dmarc_fail", "attachment", "subject", "visible"} <= codes
    env.cfg.compose.warnings.missing_attachment = False
    with env.factory() as s:
        w = compose.warnings(s, env.cfg.compose, rcpts=["a@xn--mnchen-3ya.de"], to_cc_count=1, subject="x",
                             body="Anhang", has_attachments=False, mode="new", ref=None, ref_raw=None)
    assert [x["code"] for x in w] == ["punycode"]


def test_reply_to_all_that_follows_a_foreign_followup_address_is_noticed(env):
    """Review 8, B8-04: Mail-Followup-To replaces the recipients of "reply to all"."""
    raw = (b'From: Petra <petra@verein.example>\r\nTo: ich@example.org\r\n'
           b'Mail-Followup-To: "Petra" <petra@post-dienst.example>\r\nSubject: x\r\n\r\nText\r\n')
    p = compose.reply_prefill(raw, "reply_all", {"ich@example.org"}, "de")
    assert "petra@post-dienst.example" in str(p.to) and "verein.example" not in str(p.to)

    def codes(mode, rcpts, source=raw):
        with env.factory() as s:
            return [(x["code"], x["detail"]) for x in compose.warnings(
                s, env.cfg.compose, rcpts=rcpts, to_cc_count=1, subject="x", body="y", has_attachments=False,
                mode=mode, ref=None, ref_raw=source)]
    assert codes("reply_all", ["petra@post-dienst.example"]) == [
        ("reply_to", "Mail-Followup-To petra@post-dienst.example · From petra@verein.example")]
    assert codes("reply", ["petra@verein.example"]) == []                 # the field only steers "reply to all"
    assert codes("reply_all", ["petra@verein.example"]) == []             # the user took the address out
    same = raw.replace(b"post-dienst.example", b"liste.verein.example")
    assert codes("reply_all", ["petra@liste.verein.example"], same) == []  # the sender's own domain


# --------------------------------------------------------------------- web
@pytest.fixture
def web(tmp_path, monkeypatch, factory, store, clock):
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    acc = _acc(monkeypatch)
    cfg = AppConfig(data_dir=str(tmp_path), accounts=[acc], compose={"enabled": True})
    server = FakeIMAP(writable=True)
    server.folders["Gesendet"] = FakeFolder()
    server.add("INBOX", ORIGINAL)
    server.add("INBOX", make_raw(2))
    reader = FakeIMAP()
    reader.folders = server.folders
    AccountSyncer(acc, factory, store).run(reader)
    from mailanalyzer.actions import ActionService
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = cfg
    webapp.app.state.actions = ActionService(cfg, factory, ImapPool(lambda c: server), store)
    smtp = FakeSMTP()
    with TestClient(webapp.app) as c:
        webapp.app.state.outbox = Outbox(cfg, factory, store, webapp.app.state.actions.pool,
                                         submit=lambda a, f, r, d: submit(a, f, r, d, connector=lambda x: smtp))
        c.smtp, c.server, c.factory = smtp, server, factory
        yield c
    del webapp.app.state.actions
    del webapp.app.state.outbox


def test_pane_shows_reply_buttons_and_compose_link(web):
    pane = web.get("/messages/1/pane").text
    assert "/compose?reply=1" in pane and "mode=forward_attachment" in pane
    assert "Neue E-Mail" in web.get("/mail").text
    assert "Postausgang" in web.get("/mail").text


def test_pane_bar_sits_above_the_mail_and_offers_every_action(web):
    pane = web.get("/messages/1/pane").text
    bar, head = pane.index('class="pane-bar"'), pane.index('class="msg-head"')
    assert bar < head                 # above subject and verdict: same place for every mail
    strip = pane[bar:head]
    for act in ('data-act="archive"', 'data-act="junk"', 'data-act="trash"', 'data-act="move"',
                'data-act="seen"', 'data-act="flag"'):
        assert act in strip, act
    assert " disabled" not in strip
    assert "/compose?reply=1&amp;" in strip and "/compose?reply_all=1&amp;" in strip
    for mode in ("forward", "forward_attachments", "forward_attachment"):
        assert f"/compose?forward=1&amp;mode={mode}&amp;" in strip, mode
    assert "/messages/1/report" in strip and "/messages/1/raw?download=1" in strip
    # where the mail lies: the mailbox's name and the folder in plain words, not the IDs
    assert "Liegt in: me@web.de · Posteingang" in pane


def test_pane_bar_of_an_uploaded_mail_names_the_reason(web):
    r = web.post("/upload", headers=ORIGIN,
                 files=[("files", ("fremd.eml", make_raw(7), "message/rfc822"))])
    assert r.status_code == 200
    pane = web.get("/messages/3/pane").text
    strip = pane[pane.index('class="pane-bar"'):pane.index('class="msg-head"')]
    assert 'title="Hochgeladene Mail – liegt in keinem Postfach" disabled' in strip
    assert "Postfach nur lesend" not in strip and "Liegt in:" not in pane


def test_reply_compose_send_flow(web, monkeypatch):
    r = web.get(compose_url(web, "reply_all=1"), follow_redirects=False)
    assert r.status_code == 303
    url = r.headers["location"]
    draft_id = int(url.rsplit("/", 1)[1])
    page = web.get(url).text
    assert "Re: Rechnung" in page and "office@example.org" in page and "Antwort auf" in page
    fields = {"identity": "test|me@web.de", "to": "office@example.org", "cc": "", "bcc": "",
              "subject": "Re: Rechnung", "body": "Danke!\n"}
    assert web.post(f"/compose/{draft_id}/save", headers=ORIGIN, json=fields).status_code == 200
    # unknown identity is refused
    r = web.post(f"/compose/{draft_id}/send", headers=ORIGIN, json={**fields, "identity": "test|ceo@web.de"})
    assert r.status_code == 400 and "Absender" in r.json()["error"]
    # warnings first (no attachment despite "Anhang")
    r = web.post(f"/compose/{draft_id}/send", headers=ORIGIN,
                 json={**fields, "identity": "test|me@web.de", "body": "Anbei der Anhang.\n"})
    assert r.status_code == 409 and r.json()["warnings"][0]["code"] == "attachment"
    with monkeypatch.context() as m:         # the remaining time is exact only while the clock stands still
        now = utcnow()
        m.setattr(web.app.state.outbox, "clock", lambda: now)
        r = web.post(f"/compose/{draft_id}/send", headers=ORIGIN, json={**fields, "confirm": True})
    assert r.status_code == 200
    data = r.json()
    assert data["undo_seconds"] == 10
    assert web.post(f"/compose/{draft_id}/save", headers=ORIGIN, json=fields).status_code == 409
    assert web.get(f"/outbox/{data['outgoing_id']}").json()["state"] == "queued"
    assert "wartet" in web.get("/outbox").text
    box = web.app.state.outbox
    with session_scope(web.factory) as s:
        s.get(Outgoing, data["outgoing_id"]).send_after = utcnow() - timedelta(seconds=1)
    assert box.run_due() == 1
    assert web.smtp.sent and web.get(f"/outbox/{data['outgoing_id']}").json()["state"] == "sent"
    assert len(web.server.folders["Gesendet"].messages) == 1


def test_undo_send_via_web(web):
    draft_id = int(web.get(compose_url(web), follow_redirects=False).headers["location"].rsplit("/", 1)[1])
    fields = {"identity": "test|me@web.de", "to": "sender2@example.org", "subject": "Hallo", "body": "Hi"}
    oid = web.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields).json()["outgoing_id"]
    r = web.post(f"/outbox/{oid}/cancel", headers={**ORIGIN, "accept": "application/json"})
    assert r.json() == {"ok": True, "draft_id": draft_id}
    assert web.post(f"/compose/{draft_id}/save", headers=ORIGIN, json=fields).status_code == 200


def test_attachments_upload_and_limits(web):
    web.app.state.config.compose.limits.max_attachment_mb = 0.001   # ~1 KB
    draft_id = int(web.get(compose_url(web), follow_redirects=False).headers["location"].rsplit("/", 1)[1])
    r = web.post(f"/compose/{draft_id}/attachments", headers=ORIGIN, files={"files": ("a.txt", b"x" * 100)})
    assert r.json()["attachments"][0]["filename"] == "a.txt"
    r = web.post(f"/compose/{draft_id}/attachments", headers=ORIGIN, files={"files": ("b.bin", b"x" * 2000)})
    assert r.status_code == 413
    aid = web.post(f"/compose/{draft_id}/attachments", headers=ORIGIN,
                   files={"files": ("c.txt", b"y")}).json()["attachments"][-1]["id"]
    r = web.post(f"/compose/{draft_id}/attachments/{aid}/delete", headers=ORIGIN)
    assert [a["filename"] for a in r.json()["attachments"]] == ["a.txt"]


def test_send_requires_fresh_login(web):
    from mailanalyzer.models import AuthSession
    pw = "correct horse battery"
    web.post("/settings/security/password", headers=ORIGIN, data={"password": pw, "password2": pw})
    web.post("/settings/security/level", headers=ORIGIN, data={"level": "password", "reauth_send": "120"})
    draft_id = int(web.get(compose_url(web), follow_redirects=False).headers["location"].rsplit("/", 1)[1])
    with session_scope(web.factory) as s:
        row = s.scalar(select(AuthSession).where(AuthSession.auth_at.is_not(None)))
        row.auth_at = utcnow() - timedelta(hours=3)
    fields = {"identity": "test|me@web.de", "to": "sender2@example.org", "subject": "Hallo", "body": "Text"}
    r = web.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields)
    assert r.status_code == 401 and r.json()["reauth"].startswith("/login?reauth=send")
    with web.factory() as s:
        assert s.get(Draft, draft_id).body == "Text"      # typed text kept
    web.post("/login/password", headers=ORIGIN, data={"password": pw, "reauth": "send",
                                                      "next": f"/compose/{draft_id}"})
    assert web.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields).status_code == 200


def test_testmail_and_contacts(web):
    r = web.post("/compose/testmail", headers=ORIGIN, data={"identity": "test|me@web.de"}, follow_redirects=False)
    assert r.headers["location"] == "/outbox?saved=test"
    with web.factory() as s:
        row = s.scalar(select(Outgoing).where(Outgoing.kind == "test"))
        assert row.rcpt_to == ["me@web.de"] and row.send_after <= utcnow().replace(tzinfo=None) + timedelta(seconds=1) \
            if row.send_after.tzinfo is None else row.send_after <= utcnow() + timedelta(seconds=1)
    sugg = web.get("/compose-contacts?q=bob").json()["suggestions"]
    assert sugg[0]["address"] == "bob@example.org"


def test_compose_disabled_is_404(web):
    web.app.state.config.compose.enabled = False
    assert web.get("/compose", follow_redirects=False).status_code == 404
    assert "/compose?reply" not in web.get("/messages/1/pane").text


def test_attachment_limit_editable_in_settings(web):
    page = web.get("/settings").text
    assert 'name="max_attachment_mb"' in page and 'value="25.0"' in page
    r = web.post("/settings", headers=ORIGIN, data={
        "layout": "three_column", "theme": "system", "density": "comfortable", "page_size": "100",
        "visible_tabs": ["message"], "max_attachment_mb": "0,001", "max_attachments": "3"})
    assert "Gespeichert" in r.text
    draft_id = int(web.get(compose_url(web), follow_redirects=False).headers["location"].rsplit("/", 1)[1])
    assert "3 Dateien" in web.get(f"/compose/{draft_id}").text
    r = web.post(f"/compose/{draft_id}/attachments", headers=ORIGIN, files={"files": ("b.bin", b"x" * 2000)})
    assert r.status_code == 413
    r = web.post("/settings", headers=ORIGIN, data={"visible_tabs": ["message"], "max_attachment_mb": "-1",
                                                    "max_attachments": "3"})
    assert "Nicht gespeichert" in r.text
    web.post("/settings", headers=ORIGIN, data={"reset": "1"})
    assert 'value="25.0"' in web.get("/settings").text


def test_compose_link_from_another_site_asks_first(web):
    """SEC-13: an <img src="/compose?to=..."> on another website created drafts."""
    from mailanalyzer.models import Draft
    with web.app.state.factory() as s:
        before = s.query(Draft).count()
    r = web.get("/compose?to=spam@example.org", headers={"sec-fetch-site": "cross-site"}, follow_redirects=False)
    assert r.status_code == 200 and "Neue Mail schreiben?" in r.text and 'href="/compose?to=spam' in r.text
    with web.app.state.factory() as s:
        assert s.query(Draft).count() == before
    r = web.get("/compose?to=x@example.org", headers={"sec-fetch-site": "same-origin"}, follow_redirects=False)
    assert r.status_code == 200 and "Neue Mail schreiben?" in r.text     # same site, but no token (D-12)
    r = web.get(compose_url(web, "to=x@example.org"), headers={"sec-fetch-site": "same-origin"},
                follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/compose/")
    r = web.get(compose_url(web, "to=x@example.org"), headers={"sec-fetch-site": "cross-site"},
                follow_redirects=False)
    assert r.status_code == 200 and "Neue Mail schreiben?" in r.text


def test_deleting_a_gone_draft_from_the_form_shows_a_page(web):
    """SR5: the drafts form never ends in raw JSON, also for a draft gone in another tab."""
    r = web.post("/compose/99999/delete", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/mail?view=drafts&error=")
    r = web.post("/compose/99999/delete", headers={**ORIGIN, "accept": "application/json"})
    assert r.status_code == 404 and "error" in r.json()


def test_outbox_actions_return_to_the_selected_entry(web):
    r = web.post("/outbox/99999/cancel", headers=ORIGIN, follow_redirects=False)
    assert r.status_code in (303, 404)
    if r.status_code == 303:
        assert r.headers["location"].startswith("/mail?view=outbox&out=99999")


def _new_draft(web, **over):
    r = web.get(compose_url(web), headers={"sec-fetch-site": "same-origin"})
    did = str(r.url).rsplit("/", 1)[1]
    version = re.search(r'data-version="(\d+)"', r.text).group(1)
    return did, {"identity": "test|me@web.de", "to": "bob@example.org", "cc": "", "bcc": "", "subject": "Hallo",
                 "body": "Text", "body_html": "", "version": version, **over}


def test_send_anyway_and_undo_go_on_with_the_stored_version(web):
    """Sending stores the text and with it a new version. The editor has to learn it: without it,
    "send anyway" after a warning and saving after undo were refused as an older state."""
    did, f = _new_draft(web, subject="")
    r = web.post(f"/compose/{did}/send", headers=ORIGIN, json=f)
    assert r.status_code == 409 and r.json()["warnings"]
    f["version"] = r.json()["version"]
    r = web.post(f"/compose/{did}/send", headers=ORIGIN, json={**f, "confirm": True})
    assert r.status_code == 200
    f["version"] = r.json()["version"]
    assert web.post(f"/outbox/{r.json()['outgoing_id']}/cancel", headers=ORIGIN).status_code == 200
    r = web.post(f"/compose/{did}/save", headers=ORIGIN, json={**f, "subject": "Neu"})
    assert r.status_code == 200
    # also after an error that came later than storing the text
    r = web.post(f"/compose/{did}/send", headers=ORIGIN, json={**f, "to": "kaputt", "version": r.json()["version"]})
    assert r.status_code == 400 and r.json()["version"]
    assert web.post(f"/compose/{did}/save", headers=ORIGIN, json={**f, "version": r.json()["version"]}).status_code == 200


def test_editor_has_no_submit_button_and_offers_the_limits(web):
    """Enter in a field must not send: a form without a submit button has no implicit submission."""
    did, _ = _new_draft(web)
    page = web.get(f"/compose/{did}").text
    form = page.split('<form class="compose-form"')[1].split("</form>")[0]
    assert 'type="submit"' not in form
    assert re.search(r'<button type="button" class="primary send"', form)
    assert 'data-max-files="20"' in page and 'class="att-drop"' in page


def _where(web, subject):
    with web.factory() as s:
        sent = s.scalar(select(Folder.id).where(Folder.name == "Gesendet"))
    pages = {"all": "/mail?view=all", "search": f"/mail?view=all&q=subject:{subject}", "drafts": "/mail?view=drafts",
             "outbox": "/mail?view=outbox", "sent": f"/mail?folder={sent}"}

    def listed(url):
        return subject in web.get(url).text.split('<section class="list">')[1].split('<ul class="')[1].split("</ul>")[0]
    return {k for k, url in pages.items() if listed(url)}


def _later(web, seconds=60):
    box = web.app.state.outbox
    now = box.clock()
    box.clock = lambda: now + timedelta(seconds=seconds)
    return box


def test_mail_is_only_in_the_outbox_until_it_is_sent(web):
    did, f = _new_draft(web, subject="WOBINICH")
    oid = web.post(f"/compose/{did}/send", headers=ORIGIN, json=f).json()["outgoing_id"]
    assert _where(web, "WOBINICH") == {"outbox"}
    assert "WOBINICH" in web.get("/mail?view=outbox&out=%d" % oid).text      # with undo
    before = web.get("/mail/stamp").json()
    box = _later(web)
    woken = []
    box.on_sent = woken.append
    assert box.run_due() == 1
    assert woken == ["test"]                                                  # its Sent folder is read again at once
    assert web.get("/mail/stamp").json()["outbox"] != before["outbox"]        # open pages notice
    reader = FakeIMAP()
    reader.folders = web.server.folders
    AccountSyncer(web.app.state.config.accounts[0], web.factory, web.app.state.store).run(reader)
    assert _where(web, "WOBINICH") == {"outbox", "all", "search", "sent"}


def test_undone_mail_is_a_draft_again_and_nowhere_else(web):
    did, f = _new_draft(web, subject="ZURUECK")
    oid = web.post(f"/compose/{did}/send", headers=ORIGIN, json=f).json()["outgoing_id"]
    web.post(f"/outbox/{oid}/cancel", headers=ORIGIN)
    assert _where(web, "ZURUECK") == {"outbox", "drafts"}


def test_failed_mail_is_announced_above_the_list_until_it_is_settled(web, monkeypatch):
    note = re.compile(r'<div class="warn outbox-note"( hidden)?>')
    did, f = _new_draft(web, subject="KAPUTT")
    web.post(f"/compose/{did}/send", headers=ORIGIN, json=f)
    assert note.search(web.get("/mail?view=inbox").text).group(1)             # nothing to say while it waits
    box = _later(web)

    def refuse(*a):
        raise SendError("550 no", "permanent")
    good, box.submit = box.submit, refuse
    box.run_due()
    assert _where(web, "KAPUTT") == {"outbox", "drafts"}
    assert not note.search(web.get("/mail?view=inbox").text).group(1)
    assert note.search(web.get("/mail?view=outbox").text).group(1)            # there the entry itself says it
    # sent again from the draft: the failed attempt is settled
    box.submit = good
    page = web.get(f"/compose/{did}").text
    f["version"] = re.search(r'data-version="(\d+)"', page).group(1)
    assert web.post(f"/compose/{did}/send", headers=ORIGIN, json=f).status_code == 200
    assert note.search(web.get("/mail?view=inbox").text).group(1)


def test_reloaded_editor_knows_the_rest_of_the_undo_period(web):
    did, f = _new_draft(web)
    web.post(f"/compose/{did}/send", headers=ORIGIN, json=f)
    left = int(re.search(r'data-pending="\d+" data-left="(\d+)"', web.get(f"/compose/{did}").text).group(1))
    assert 7 <= left <= 10


def test_a_name_before_somebody_elses_address_gets_a_note(web, monkeypatch):
    """Review 8, B8-16: the names come from the mail answered to. A note, nothing to confirm."""
    from mailanalyzer.models import Contact, ContactAddress
    monkeypatch.setattr(compose, "known_domains", lambda s: set())
    with web.app.state.factory() as s:
        c = Contact(name="Petra Sommer")
        s.add(c)
        s.flush()
        s.add(ContactAddress(contact_id=c.id, address="petra@verein.example"))
        s.commit()
    asked = ['Petra Sommer <petra@verein.example>', 'Petra Sommer <c3@elsewhere.example>',
             '"Sommer, Petra" <c4@elsewhere.example>', '"petra@verein.example" <c2@elsewhere.example>',
             'Niemand Bekanntes <n@elsewhere.example>', 'c5@elsewhere.example',
             '"a@b.example" <a@b.example>']
    rows = web.post("/compose-check", headers=ORIGIN, json={"addresses": asked}).json()["addresses"]
    assert [bool(x["warning"]) for x in rows] == [False, True, True, True, False, False, False]
    assert not any(x["problem"] for x in rows)
    assert "petra@verein.example" in rows[1]["warning"] and "c3@elsewhere.example" in rows[1]["warning"]
    assert rows[3]["warning"].startswith("Der Name nennt eine andere Adresse")
    for text in ("Der Name nennt eine andere Adresse", "Im Adressbuch hat dieser Name eine andere Adresse"):
        assert i18n.t(text, "en") != text
    # only a note: the mail is sent without a question
    did, f = _new_draft(web)
    f["to"] = asked[1]
    assert web.post(f"/compose/{did}/send", headers=ORIGIN, json=f).status_code == 200


def test_address_check_while_writing(web, monkeypatch):
    monkeypatch.setattr(compose, "known_domains", lambda s: {"sparkasse.de", "example.org"})
    asked = ["bob@example.org", '"Muster, Max" <max@example.org>', "bob", "@example.org", "a@b@c.de", "a b@c.de",
             "jürgen@c.de", "bob@example", "x@sparkase.de", "max@münchen.de", "b@d..de"]
    r = web.post("/compose-check", headers=ORIGIN, json={"addresses": asked})
    rows = r.json()["addresses"]
    assert [x["text"] for x in rows] == asked
    assert [x["problem"] for x in rows] == [
        "", "", "Das @ fehlt.", "Vor dem @ fehlt der Name.", "Es darf nur ein @ vorkommen.",
        "Eine Adresse darf keine Leerzeichen enthalten.",
        "Umlaute und andere Sonderzeichen vor dem @ werden nicht unterstützt.",
        "Die Endung fehlt, zum Beispiel .de oder .com.", "", "", "Diese Adresse ist ungültig."]
    assert [i for i, x in enumerate(rows) if x["warning"]] == [8, 9]
    assert "sparkasse.de" in rows[8]["warning"] and "münchen.de" in rows[9]["warning"]
    # the same rules as when sending: what the check accepts is sent, the rest refused
    for x in rows:
        good, bad = parse_addresses(x["text"])
        assert bool(x["problem"]) == bool(bad or not good), x["text"]
    assert all(i18n.t(p, "en") != p for p in compose.ADDRESS_PROBLEMS)
    for junk in ({}, {"addresses": "x"}, {"addresses": None}):
        assert web.post("/compose-check", headers=ORIGIN, json=junk).json() == {"addresses": []}


def test_plain_text_font_is_a_setting_and_off_by_default(web):
    did, _ = _new_draft(web)
    assert 'class="prose"' not in web.get(f"/compose/{did}").text
    web.post("/settings", headers=ORIGIN, data={"group": "writing", "compose_format": "plain", "reply_format": "original",
                                                "compose_prose": "on"})
    assert '<textarea name="body" class="prose"' in web.get(f"/compose/{did}").text
    web.post("/settings", headers=ORIGIN, data={"group": "writing", "compose_format": "plain", "reply_format": "original"})
    assert 'class="prose"' not in web.get(f"/compose/{did}").text


def test_shortcuts_are_not_written_for_one_system_only(web):
    """compose.js adds ⌘B or Ctrl+B to the buttons, whichever keyboard is in use."""
    did, _ = _new_draft(web)
    page = web.get(f"/compose/{did}").text
    assert "⌘" not in page and "Strg" not in page
    assert [k for k in ("B", "I", "U", "K", "Enter") if f'data-key="{k}"' not in page] == []
