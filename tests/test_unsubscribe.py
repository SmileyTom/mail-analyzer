"""Newsletters: header fields, when the app offers to unsubscribe, the request itself, the overview."""

from __future__ import annotations

import html
import http.client
import re
import socket
import threading
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from mailanalyzer import dashboard, netguard, search, unsubscribe as un
from mailanalyzer.models import (AnalysisResult, Contact, ContactAddress, Draft, ListUnsubscribe, Location, Message,
                                 Outgoing, grant, utcnow)
from test_compose import web  # noqa: F401  (a mailbox that can send)

pytestmark = pytest.mark.usefixtures("as_admin")
ORIGIN = {"origin": "http://testserver"}

HEAD = {"List-Unsubscribe": "<mailto:off@shop.example?subject=off%20me>, <https://news.shop.example/u?id=1&k=2>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click", "List-Id": "Shop News <News.shop.example>"}
SIGNED = {"signatures": [{"result": "pass", "d": "shop.example", "h": ["from", "list-unsubscribe", "list-unsubscribe-post"]}]}


def raw(**kw) -> bytes:
    head = {"From": "Shop <news@shop.example>", "To": "me@example.com", "Subject": "Angebote", **HEAD, **kw}
    return ("".join(f"{k}: {v}\r\n" for k, v in head.items() if v is not None) + "\r\nHallo\r\n").encode()


# --------------------------------------------------------------------- headers
def test_header_fields():
    i = un.parse(raw(), "News@shop.example")
    assert i.is_list and i.post and i.key == "news.shop.example|shop.example"
    assert i.https == "https://news.shop.example/u?id=1&k=2" and un.mail_target(i.mailto) == ("off@shop.example", "off me", "")
    # folded lines, no List-Id
    i = un.parse(raw(**{"List-Id": None, "List-Unsubscribe": "<https://a.example/\r\n x>,\r\n <http://a.example/y>"}), "News@shop.example")
    assert (i.key, i.https, i.http, i.mailto) == ("news@shop.example", "https://a.example/x", "http://a.example/y", "")
    assert not un.parse(b"From: a@b.example\r\n\r\nList-Unsubscribe: <https://a.example>", "a@b.example").is_list
    # the same List-Id from somebody else is another newsletter
    assert un.parse(raw(), "x@other.example").key != un.parse(raw(), "a@shop.example").key


@pytest.mark.parametrize("kw", [
    {"List-Unsubscribe-Post": None}, {"List-Unsubscribe-Post": "yes"}, {"List-Unsubscribe": "<http://a.example/x>"},
    {"List-Unsubscribe": "<https://u:p@a.example/x>"}, {"List-Unsubscribe": "<https:///x>"},
    {"List-Unsubscribe": "<https://a.example:99999/x>"}, {"List-Unsubscribe": "<javascript:alert(1)>"},
    {"List-Unsubscribe": "<https://a.example\\@b.example/x>"}, {"List-Unsubscribe": "https://a.example/x"}])
def test_no_one_click(kw):
    assert not un.parse(raw(**kw), "a@shop.example").post


def test_two_fields_are_not_trusted():
    two = b"List-Unsubscribe: <https://evil.example/x>\r\n" + raw()
    i = un.parse(two, "news@shop.example")
    assert i.is_list and not (i.https or i.mailto or i.post)
    assert not un.parse(b"List-Unsubscribe-Post: List-Unsubscribe=One-Click\r\n" + raw(), "a@shop.example").post


def test_mail_target_takes_one_recipient_and_nothing_else():
    t = un.mail_target("mailto:a@x.example,b@x.example?cc=c@x.example&bcc=d@x.example&subject=a%0D%0ABcc:%20e@x.example&body=1+1%0D%0A2&attach=/etc/passwd")
    assert t[0] == "a@x.example" and "\n" not in t[1] and "\r" not in t[1] and t[2] == "1+1\n2"
    assert un.mail_target("mailto:a@x.example") == ("a@x.example", "unsubscribe", "")
    assert un.mail_target("mailto:a%40x.example")[0] == "a@x.example"
    for bad in ("mailto:", "mailto:?to=a@x.example", "mailto:a@x.example%0ABcc:b@x.example"):
        assert un.mail_target(bad) is None, bad


@pytest.mark.parametrize("sig,ok", [
    ({}, True), ({"result": "fail"}, False), ({"h": ["from", "list-unsubscribe"]}, False), ({"l_warning": True}, False),
    ({"d": "mail.shop.example"}, True), ({"d": "other.example"}, False), ({"d": None}, False)])
def test_the_senders_own_signature_has_to_cover_both_fields(sig, ok):
    assert un.one_click_signed({"signatures": [{**SIGNED["signatures"][0], **sig}]}, "news@shop.example") is ok
    assert not un.one_click_signed(None, "news@shop.example")


def test_somebody_elses_signature_over_the_fields_does_not_count():
    """Review 8, B8-03: the contact's own signature leaves the fields out, a second one of
    another domain covers them."""
    theirs = {"result": "pass", "d": "shop.example", "h": ["from", "to", "subject", "date"]}
    added = {"result": "pass", "d": "elsewhere.example", "h": ["from", "list-unsubscribe", "list-unsubscribe-post"]}
    assert not un.one_click_signed({"signatures": [added, theirs]}, "news@shop.example")
    assert un.one_click_signed({"signatures": [added, theirs]}, "x@elsewhere.example")


# ----------------------------------------------------------------- the request
class Server:
    """Answers one connection; what came in is in ``got``."""

    def __init__(self, answer: bytes | None):
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port, self.got = self.sock.getsockname()[1], b""
        threading.Thread(target=self._run, args=(answer,), daemon=True).start()

    def _run(self, answer):
        c, _ = self.sock.accept()
        while b"One-Click" not in self.got:
            self.got += c.recv(65536)
        if answer is None:      # one byte at a time, for ever
            try:
                while True:
                    c.sendall(b"X")
                    threading.Event().wait(.05)
            except OSError:
                return
        c.sendall(answer)
        c.close()


def _serve(monkeypatch, answer):
    srv = Server(answer)

    def connect(host, port):
        conn = http.client.HTTPConnection(host, port, timeout=5)
        conn.sock = socket.create_connection(("127.0.0.1", srv.port), timeout=5)
        return conn
    monkeypatch.setattr(un, "_connect", connect)
    return srv


def test_request_as_the_rfc_says(monkeypatch):
    srv = _serve(monkeypatch, b"HTTP/1.1 202 Accepted\r\nSet-Cookie: a=b\r\nContent-Length: 0\r\n\r\n")
    assert un.post("https://news.shop.example/u?id=1&k=2") == ""
    head, _, body = srv.got.partition(b"\r\n\r\n")
    assert head.startswith(b"POST /u?id=1&k=2 HTTP/1.1\r\n") and b"Host: news.shop.example" in head
    assert body == b"List-Unsubscribe=One-Click" and b"application/x-www-form-urlencoded" in head
    assert b"cookie" not in head.lower() and b"referer" not in head.lower()


@pytest.mark.parametrize("status", [b"302 Found\r\nLocation: http://127.0.0.1/", b"404 Not Found", b"500 Oops"])
def test_redirects_and_errors_are_no_success(monkeypatch, status):
    _serve(monkeypatch, b"HTTP/1.1 " + status + b"\r\nContent-Length: 0\r\n\r\n")
    assert "nicht angenommen" in un.post("https://a.example/x")


def test_a_server_that_never_finishes_is_cut_off(monkeypatch):
    monkeypatch.setattr(un, "DEADLINE", .4)
    _serve(monkeypatch, None)
    assert "antwortet nicht" in un.post("https://a.example/x")


@pytest.mark.parametrize("url", ["https://127.0.0.1/x", "https://localhost/x", "https://192.168.1.1/x", "https://[::1]/x",
                                 "https://[::ffff:10.0.0.1]/", "http://a.example/x", "https://a.example:8443/x",
                                 "https://a.example/x\r\nHost: b", "file:///etc/passwd"])
def test_internal_addresses_are_never_called(monkeypatch, url):
    monkeypatch.setenv("MA_ALLOW_PRIVATE_HOSTS", "1")       # admins and this switch included
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("connected"))
    assert un.post(url)


def test_the_checked_address_is_the_one_connected_to(monkeypatch):
    seen = []
    monkeypatch.setattr(netguard, "public_ip", lambda h, p: "203.0.113.7")

    def connect(addr, timeout):
        seen.append(addr)
        raise OSError
    monkeypatch.setattr(socket, "create_connection", connect)
    assert un.post("https://a.example/x")
    assert seen == [("203.0.113.7", 443)]


# --------------------------------------------------------------- in the open mail
def add(c, n=1, known=True, signed=SIGNED, folder=None, content=None, **kw):
    st = c.app.state
    with st.factory() as s:
        content = content or raw(**{"X-N": str(n)})
        m = Message(sha256=st.store.put(content), size=len(content), source="imap", from_addr="news@shop.example",
                    from_name="Shop", subject="Angebote", date=utcnow(), delivered_at=utcnow(), first_seen_at=utcnow(),
                    analyzed_at=utcnow(), auth_dmarc="pass", auth_dkim="pass", dmarc_via="dkim", content_risk="ok",
                    dkim_domains=" shop.example ", analysis_version=99)
        for k, v in kw.items():
            setattr(m, k, v)
        s.add(m)
        s.flush()
        grant(s, 1, m.id)
        s.add(Location(message_id=m.id, folder_id=folder or _inbox(s), uidvalidity=1, uid=1000 + m.id, flags=""))
        s.add(AnalysisResult(message_id=m.id, module="dkim", module_version=1, status="pass", summary="", result=signed))
        if known and s.scalar(select(ContactAddress.id)) is None:
            k = Contact(name="Shop", source="manual")
            k.addresses.append(ContactAddress(address="news@shop.example", expect_mode="manual", deviation_count=0))
            s.add(k)
        if known:
            m.contact_check = "ok"
        s.commit()
        return m.id


def _inbox(s, use="INBOX"):
    from mailanalyzer.models import Folder
    f = s.scalar(select(Folder).where(Folder.special_use == use)) or s.scalar(select(Folder).where(Folder.name == use))
    if f is None:
        acc = s.scalar(select(Folder.account_id).limit(1))
        f = Folder(account_id=acc or "privat", name=use.strip("\\"), special_use=use)
        s.add(f)
        s.flush()
    return f.id


def ways(c, mid):
    r = c.get(f"/messages/{mid}/unsubscribe").json()
    return [w["method"] for w in r["ways"]], r["reason"]


def test_offered_for_confirmed_known_senders_only(web):  # noqa: F811
    good = add(web)
    assert ways(web, good) == (["one_click", "mail", "web"], "")
    page = web.get(f"/messages/{good}/pane").text
    assert "Abmelden …" in page and 'class="link unsubscribe"' in page
    assert ways(web, add(web, 2, signed={"signatures": []}))[0] == ["mail", "web"]       # not signed: no request by the app
    for n, kw, text in ((3, {"auth_dmarc": "fail"}, "Ampel grün"), (4, {"content_risk": "warn"}, None),
                        (5, {"source": "upload"}, None), (6, {"own_sent": True}, None)):
        found, reason = ways(web, add(web, n, **kw))
        if text:
            assert found == [] and text in reason
        elif n != 4:
            assert found == []
    with web.app.state.factory() as s:
        junk = _inbox(s, "\\Junk")
        s.commit()
    mid = add(web, 7, folder=junk)
    assert ways(web, mid)[0] == [] and "Spam-Ordner" in ways(web, mid)[1]
    assert "unsubscribe" not in web.get(f"/messages/{mid}/pane").text


def test_unknown_sender_gets_the_advice_instead(web):  # noqa: F811
    mid = add(web, known=False)
    assert ways(web, mid)[0] == [] and "als Spam markieren" in ways(web, mid)[1]
    page = web.get(f"/messages/{mid}/pane").text
    assert "lieber als Spam markieren statt abmelden" in page and 'class="link unsubscribe"' not in page
    r = web.post(f"/messages/{mid}/unsubscribe", headers=ORIGIN, json={"method": "one_click"})
    assert r.status_code == 400


def test_an_address_that_joined_by_itself_is_not_known_yet(web):  # noqa: F811
    mid = add(web)
    with web.app.state.factory() as s:
        s.scalar(select(ContactAddress)).auto_added = True
        s.commit()
    assert ways(web, mid)[0] == []


def test_one_click(web, monkeypatch):  # noqa: F811
    mid, called = add(web), []
    monkeypatch.setattr(un, "post", lambda u: called.append(u) or "")
    web.get(f"/messages/{mid}/pane")
    web.get(f"/messages/{mid}/unsubscribe")
    assert called == []                                      # opening and asking sends nothing
    assert web.post(f"/messages/{mid}/unsubscribe", json={"method": "one_click"},
                    headers={"origin": "https://evil.example"}).status_code == 403
    assert web.post(f"/messages/{mid}/unsubscribe", headers=ORIGIN, json={"method": "one_click"}).json() == {"ok": True}
    assert called == ["https://news.shop.example/u?id=1&k=2"]
    assert "Abmeldung angefragt am" in web.get(f"/messages/{mid}/pane").text

    monkeypatch.setattr(un, "post", lambda u: "Der Server hat die Abmeldung nicht angenommen.")
    with web.app.state.factory() as s:
        s.delete(s.scalar(select(ListUnsubscribe)))
        s.commit()
    r = web.post(f"/messages/{mid}/unsubscribe", headers=ORIGIN, json={"method": "one_click"})
    assert r.status_code == 502 and "nicht angenommen" in r.json()["error"]
    with web.app.state.factory() as s:
        assert s.scalar(select(func.count(ListUnsubscribe.id))) == 0


def test_by_mail_only_a_draft(web):  # noqa: F811
    mid = add(web)
    r = web.post(f"/messages/{mid}/unsubscribe", headers=ORIGIN, json={"method": "mail"}).json()
    did = int(r["draft"].rsplit("/", 1)[1])
    with web.app.state.factory() as s:
        d = s.get(Draft, did)
        assert (d.to_addrs, d.cc_addrs, d.bcc_addrs, d.subject) == ("off@shop.example", "", "", "off me")
        assert s.scalar(select(func.count(Outgoing.id))) == 0
        acc = d.account_id
    assert "noch nicht gesendet" in web.get(f"/messages/{mid}/pane").text
    with web.app.state.factory() as s:
        s.add(Outgoing(account_id=acc, draft_id=did, message_id=mid, envelope_from="me@example.com", rcpt_to=["off@shop.example"],
                       state="sent", sent_at=utcnow()))
        s.delete(s.get(Draft, did))
        s.commit()
    assert "Abmeldung angefragt am" in web.get(f"/messages/{mid}/pane").text
    with web.app.state.factory() as s:       # thrown away without sending: nothing was asked
        s.delete(s.scalar(select(Outgoing)))
        s.commit()
    assert "Abmelden …" in web.get(f"/messages/{mid}/pane").text


def test_overview_and_mail_that_keeps_coming(web):  # noqa: F811
    ids = [add(web, n) for n in range(3)]
    other = add(web, 9, content=raw(**{"List-Id": "<other.shop.example>", "X-N": "9"}))
    with web.app.state.factory() as s:
        trash = _inbox(s, "\\Trash")
        s.commit()
    add(web, 10, folder=trash)
    dashboard.backfill_lists(web.app.state.factory, web.app.state.store)
    with web.app.state.factory() as s:
        rows, total = un.overview(s, web.app.state.config)
        assert total == 2 and (rows[0].count, rows[0].unread, rows[0].message.id) == (3, 3, ids[-1])
        assert rows[1].message.id == other and rows[0].status is None
        un.record(s, rows[0].account_id, rows[0].key, "one_click", "news.shop.example")
        s.commit()
        row = s.scalar(select(ListUnsubscribe))
        assert not un.status(s, row).still
        row.requested_at = utcnow() - timedelta(days=13)
        assert not un.status(s, row).still
        row.requested_at = utcnow() - timedelta(days=15)
        assert un.status(s, row).still
        s.commit()
    page = web.get("/newsletters").text
    assert "Es kommt weiter Post" in page and page.count('class="btn unsubscribe"') == 1
    assert 'href="/newsletters"' in web.get("/stats").text


def test_overview_order_search_and_links(web):  # noqa: F811
    from urllib.parse import parse_qs, urlsplit
    many = [add(web, n) for n in range(3)]
    add(web, 8, content=raw(**{"List-Id": '<d"a|i.daily.example>', "X-N": "8"}), from_name="Zeitung 100%", from_addr="post@daily.example")
    add(web, 9, content=raw(**{"List-Id": None, "X-N": "9"}), from_name="Verein", from_addr="info@club.example")
    dashboard.backfill_lists(web.app.state.factory, web.app.state.store)
    config = web.app.state.config
    with web.app.state.factory() as s:
        for m in s.scalars(select(Message)):
            m.delivered_at = utcnow() - timedelta(days=1 if m.from_addr == "info@club.example" else 5 + m.id)
        s.commit()

        def names(**kw):
            return [r.message.from_name for r in un.overview(s, config, **kw)[0]]

        def find(q):
            return s.scalars(search.apply(select(Message.id), q, "sqlite")[0]).all()
        assert names()[0] == "Shop" and names(sort="last")[0] == "Verein"
        assert names(q="0%") == ["Zeitung 100%"] and names(q="CLUB.example") == ["Verein"] and names(q="_") == []
        assert names(q="news.shop") == ["Shop"]
        rows, total = un.overview(s, config, limit=1)
        assert len(rows) == 1 and total == 3
        for r in un.overview(s, config)[0]:         # each link finds exactly the mail of its row
            hits = find(un.search_query(r.key, r.account_id))
            assert len(hits) == r.count and r.message.id in hits, r.key
        assert sorted(find("list:News.shop.example")) == sorted(many)
        assert len(find("-list:news.shop.example")) == 2
    page = web.get("/newsletters?sort=last&q=e").text
    assert page.index("Verein") < page.index("Zeitung") and 'aria-sort="descending"' in page and "Weitere anzeigen" not in page
    assert "Keine Treffer" in web.get("/newsletters?q=nirgends").text and web.get("/newsletters?n=99999999&sort=x").status_code == 200
    href = html.unescape(re.search(r'class="nl-name" href="([^"]+)"', web.get("/newsletters?q=daily").text)[1])
    assert parse_qs(urlsplit(href).query)["q"][0].startswith("list:") and "Zeitung 100%" in web.get(href).text


def test_more_newsletters_than_one_page(web, monkeypatch):  # noqa: F811
    monkeypatch.setattr(un, "PAGE", 2)
    for n in range(3):
        add(web, n, content=raw(**{"List-Id": None, "X-N": str(n)}), from_addr=f"l{n}@l{n}.example")
    dashboard.backfill_lists(web.app.state.factory, web.app.state.store)
    page = web.get("/newsletters?n=2").text
    assert "Gezeigt sind 2 von 3" in page and 'href="/newsletters?n=4#nl-3"' in page
    assert "Weitere anzeigen" not in web.get("/newsletters?n=4").text


def test_backfill_names_lists_found_earlier(factory, store):
    with factory() as s:
        a = Message(sha256=store.put(raw()), size=1, source="imap", from_addr="news@shop.example", is_list=True, first_seen_at=utcnow())
        b = Message(sha256="0" * 64, size=1, source="imap", is_list=True, first_seen_at=utcnow())
        s.add_all([a, b])
        s.commit()
        a, b = a.id, b.id
    assert dashboard.backfill_lists(factory, store) == 2 and dashboard.backfill_lists(factory, store) == 0
    with factory() as s:
        assert s.get(Message, a).list_key == "news.shop.example|shop.example"
        assert s.get(Message, b).is_list and s.get(Message, b).list_key == ""


def test_not_for_the_assistant():
    """No tool of the assistant or of MCP can unsubscribe."""
    from pathlib import Path
    from mailanalyzer import mcptools
    src = Path(mcptools.__file__).parent
    for name in ("mcptools.py", "mcpserver.py", "assistant.py"):
        assert "unsubscribe" not in (src / name).read_text().lower(), name
