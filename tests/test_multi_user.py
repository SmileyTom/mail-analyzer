"""Several users on one installation: nobody sees or changes another user's data.

User 1 (admin, "admin") and user 2 ("anna") each get a mailbox, a mail, a
tag, a search, a contact, a draft, an outbox entry, an MCP key, an AI
provider and an AI opinion. Every marker of user 2 contains "-ANNA-"; the
admin must never get to see one, whichever route or ID they try.
"""

from __future__ import annotations

import json
import re
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from mailanalyzer import auth, tenancy, users
from mailanalyzer.config import AccountConfig, AppConfig
from mailanalyzer.models import (Account, Action, AiOpinion, AiProvider, ApiToken, AppUser, AuthCredential,
                                 AuthSession, Contact, ContactAddress, Draft, Event, Folder, Location, Message,
                                 MessageAccess, MessageTag, Outgoing, SavedSearch, Tag, grant, utcnow)

pytestmark = pytest.mark.real_access
ORIGIN = {"origin": "http://testserver"}
PASSWORD = {1: "admin-passwort-123", 2: "anna-passwort-1234"}
NAMES = {1: "admin", 2: "anna"}
MARK = {1: "-ADMIN-", 2: "-ANNA-"}


def _raw(uid: int) -> bytes:
    m = MARK[uid]
    return (f"From: Sender{m} <s{uid}@example.org>\r\nTo: box{uid}@example.org\r\n"
            f"Subject: Betreff{m}\r\nMessage-ID: <m{uid}@example.org>\r\n"
            f"Content-Type: text/plain\r\n\r\nText{m}\r\n").encode()


def _seed(s, store, uid: int) -> dict:
    """One of everything for a user (system context, explicit owners)."""
    m, box = MARK[uid], f"box{uid}"
    folder = Folder(account_id=box, name="INBOX", delimiter="/")
    s.add(folder)
    raw = _raw(uid)
    msg = Message(sha256=store.put(raw), size=len(raw), source="imap", subject=f"Betreff{m}",
                  from_addr=f"s{uid}@example.org", from_name=f"Sender{m}", to_addrs=f"box{uid}@example.org",
                  snippet=f"Text{m}", body_text=f"Text{m}", first_seen_at=utcnow(), analysis_version=99)
    s.add(msg)
    s.flush()
    s.add(Location(message_id=msg.id, folder_id=folder.id, uidvalidity=1, uid=uid, flags=""))
    s.add(Event(message_id=msg.id, account_id=box, type="discovered", folder_to="INBOX"))
    grant(s, uid, msg.id)
    tag = Tag(owner_id=uid, name=f"Tag{m}")
    search = SavedSearch(owner_id=uid, name=f"Suche{m}", query=f"Betreff{m}")
    contact = Contact(owner_id=uid, name=f"Kontakt{m}", source="manual")
    s.add_all([tag, search, contact])
    s.flush()
    s.add(MessageTag(message_id=msg.id, tag_id=tag.id))
    s.add(ContactAddress(owner_id=uid, contact_id=contact.id, address=f"s{uid}@example.org", expect_mode="learn",
                         deviation_count=0))
    draft = Draft(account_id=box, identity=f"box{uid}@example.org", subject=f"Entwurf{m}", body=f"Body{m}")
    out = Outgoing(account_id=box, message_id=msg.id, envelope_from=f"box{uid}@example.org", rcpt_to=["x@example.org"],
                   subject=f"Ausgang{m}", state="queued", send_after=utcnow())
    token = ApiToken(owner_id=uid, name=f"Schluessel{m}", token_hash=f"{uid:064x}", prefix=f"ma_{uid}", scope="mcp")
    provider = AiProvider(owner_id=uid, kind="ollama", name=f"Anbieter{m}", model="m", base_url="http://127.0.0.1:1")
    opinion = AiOpinion(owner_id=uid, message_id=msg.id, provider="p", verdict="caution", summary=f"Meinung{m}",
                        level="meta")
    action = Action(batch_id=f"batch{uid}", account_id=box, message_id=msg.id, kind="add_flag", purpose="flag",
                    flag="\\Flagged", source_folder="INBOX", source_uidvalidity=1, source_uid=uid, status="done")
    s.add_all([draft, out, token, provider, opinion, action])
    s.flush()
    return {"message": msg.id, "folder": folder.id, "tag": tag.id, "search": search.id, "contact": contact.id,
            "draft": draft.id, "outgoing": out.id, "token": token.id, "provider": provider.id,
            "batch": f"batch{uid}", "account": box}


def _login(c: TestClient, uid: int, secret: str) -> None:
    c.cookies.clear()
    r = c.post("/login/password", headers=ORIGIN, follow_redirects=False,
               data={"username": NAMES[uid], "password": PASSWORD[uid], "next": "/"})
    assert r.status_code == 303 and "error" not in r.headers["location"], r.headers["location"]
    code = auth.totp_code(secret, int(time.time() // 30))
    r = c.post("/login/totp", headers=ORIGIN, follow_redirects=False, data={"code": code, "next": "/"})
    assert r.status_code == 303 and "/login" not in r.headers["location"], r.headers["location"]


@pytest.fixture
def two(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    monkeypatch.delenv("MA_AUTH_USER", raising=False)
    monkeypatch.setenv("BOX_PW", "secret")
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path), accounts=[
        AccountConfig(id=f"box{u}", host="127.0.0.1", username=f"box{u}@example.org", password_env="BOX_PW",
                      mode="read_write", owner_id=u) for u in (1, 2)])
    with TestClient(webapp.app) as c:
        factory, store = c.app.state.factory, c.app.state.store
        secrets_ = {}
        with factory() as s:
            for uid in (1, 2):
                if uid == 2:
                    user, _ = users.create_user(s, NAMES[2], "Anna")
                    assert user.id == 2
                with tenancy.as_user(uid):
                    auth.set_password(s, PASSWORD[uid])
                    row = auth.start_totp(s, "Handy")
                    secrets_[uid] = row.data["secret"]
                    assert auth.confirm_totp(s, row.id, auth.totp_code(row.data["secret"], int(time.time() // 30) - 1))
                if uid == 1:
                    auth.save_settings(s, auth.AuthSettings(level="password_totp", reauth_security=0,
                                                            reauth_send=0, reauth_settings=0, reauth_actions=0))
            ids = {uid: _seed(s, store, uid) for uid in (1, 2)}
            with tenancy.as_user(2):
                ids[2]["cred"] = s.scalar(select(AuthCredential.id).where(AuthCredential.kind == "totp"))
            s.commit()
        c.ids, c.secrets = ids, secrets_
        _login(c, 1, secrets_[1])
        yield c


def _no_anna(r, where: str) -> None:
    assert r.status_code != 500, f"{where}: server error"
    assert MARK[2] not in r.text, f"{where} shows another user's data"


# -------------------------------------------------------------- reading
LIST_PAGES = ["/", "/mail", "/mail?view=all", "/mail?q=Betreff", "/mail?q=ANNA", "/mail?view=deleted",
              "/mail/stamp", "/contacts", "/contacts?q=Kontakt", "/stats", "/status", "/outbox", "/compose",
              "/assistant", "/settings", "/settings?tab=display", "/settings/ai", "/settings/accounts",
              "/help", "/accounts/box1/folders"]


def test_own_data_is_visible(two):
    page = two.get("/mail").text
    assert "Betreff-ADMIN-" in page and "Tag-ADMIN-" in page


@pytest.mark.parametrize("url", LIST_PAGES)
def test_lists_and_pages_show_only_own_data(two, url):
    _no_anna(two.get(url), url)


def _url_for(path: str, ids: dict) -> str:
    values = {"message_id": ids["message"], "folder_id": ids["folder"], "tag_id": ids["tag"],
              "search_id": ids["search"], "contact_id": ids["contact"], "draft_id": ids["draft"],
              "outgoing_id": ids["outgoing"], "token_id": ids["token"], "pid": ids["provider"],
              "batch_id": ids["batch"], "account_id": ids["account"], "cred_id": ids.get("cred", 0),
              "att_id": 1, "action": "cancel", "path": "1", "digest": "0" * 64, "session_id": "x"}

    def repl(m):
        name = m.group(1).split(":")[0]
        return str(values.get(name, 1))
    return re.sub(r"\{([^}]+)\}", repl, path)


def _all_routes(routes):
    for r in routes:
        inner = getattr(r, "original_router", None)
        if inner is not None:
            yield from _all_routes(inner.routes)
        else:
            yield r


def test_every_route_refuses_other_users_ids(two):
    """Each route with an ID in its path, called with user 2's IDs."""
    anna = two.ids[2]
    checked = 0
    for route in _all_routes(two.app.routes):
        path = getattr(route, "path", "")
        if "{" not in path or path.startswith("/static"):
            continue
        url = _url_for(path, anna)
        for method in sorted(getattr(route, "methods", None) or []):
            if method == "HEAD":
                continue
            if method == "GET":
                r = two.get(url, follow_redirects=False)
            else:
                r = two.request(method, url, headers=ORIGIN, follow_redirects=False,
                                json={"name": "x", "mode": "", "tags": [], "tag": "x", "items": []})
            _no_anna(r, f"{method} {url}")
            checked += 1
    assert checked > 30
    _anna_unchanged(two)


def _anna_unchanged(c) -> None:
    anna = c.ids[2]
    with tenancy.system(), c.app.state.factory() as s:
        assert s.get(Tag, anna["tag"]).name == "Tag-ANNA-"
        assert s.get(SavedSearch, anna["search"]) is not None
        assert s.get(Contact, anna["contact"]) is not None
        assert s.get(Draft, anna["draft"]) is not None
        assert s.get(Outgoing, anna["outgoing"]).state == "queued"
        assert s.get(ApiToken, anna["token"]).revoked_at is None
        assert s.get(AiProvider, anna["provider"]) is not None
        assert s.get(Folder, anna["folder"]).name == "INBOX"
        assert s.get(AuthCredential, anna["cred"]) is not None
        assert s.scalar(select(MessageTag).where(MessageTag.message_id == anna["message"])) is not None
        assert s.get(MessageAccess, (2, anna["message"])) is not None
        assert s.get(MessageAccess, (1, anna["message"])) is None


@pytest.mark.parametrize("method,url,body", [
    ("post", "/tags/{tag}/delete", None),
    ("post", "/tags/{tag}", {"name": "geklaut"}),
    ("post", "/messages/{message}/tags", {"name": "Tag-ADMIN-"}),
    ("post", "/messages/{message}/tags/{tag}/remove", None),
    ("post", "/searches/{search}/delete", None),
    ("post", "/contacts/{contact}/delete", None),
    ("post", "/compose/{draft}/delete", None),
    ("post", "/compose/{draft}/save", {"subject": "geändert"}),
    ("post", "/outbox/{outgoing}/cancel", None),
    ("post", "/settings/ai/tokens/{token}/revoke", None),
    ("post", "/settings/ai/providers/{provider}/delete", None),
    ("post", "/settings/ai/providers/{provider}/activate", None),
    ("post", "/folders/{folder}/rename", {"name": "geklaut"}),
    ("post", "/folders/{folder}/delete", {"mode": "trash"}),
    ("post", "/actions/{batch}/undo", None),
    ("post", "/actions", {"purpose": "trash", "items": [{"message_id": "{message}"}]}),
    ("post", "/messages/{message}/analyze", None),
    ("post", "/messages/{message}/contact", {"name": "x"}),
    ("post", "/messages/{message}/ai-opinion", None),
    ("post", "/settings/security/credentials/{cred}/delete", None),
    ("post", "/accounts/{account}/folders/new", {"name": "neu"}),
    ("post", "/settings/accounts/{account}/delete", None),
    ("post", "/settings/accounts/{account}/color", {"color": "#ff0000"}),
])
def test_changes_to_other_users_data_are_refused(two, method, url, body):
    anna = two.ids[2]
    url = url.format(**anna)
    if body is not None:
        body = json.loads(json.dumps(body).replace('"{message}"', str(anna["message"])))
        r = two.post(url, headers=ORIGIN, json=body, follow_redirects=False)
        if r.status_code == 422:   # form endpoint
            r = two.post(url, headers=ORIGIN, data=body, follow_redirects=False)
    else:
        r = two.post(url, headers=ORIGIN, follow_redirects=False)
    _no_anna(r, url)
    _anna_unchanged(two)


def test_query_parameters_with_other_ids(two):
    anna = two.ids[2]
    for url in (f"/compare?a={anna['message']}&b={two.ids[1]['message']}", f"/go?m={anna['message']}&u=https://x.example",
                f"/mail?folder={anna['folder']}", f"/mail?tag={anna['tag']}", f"/mail?account=box2",
                f"/stats?account=box2", f"/compose?reply={anna['message']}", f"/compose?forward={anna['message']}",
                f"/mail?search={anna['search']}"):
        _no_anna(two.get(url, follow_redirects=True), url)


# ---------------------------------------------------------------- users
def test_second_user_sees_only_their_own(two):
    _login(two, 2, two.secrets[2])
    page = two.get("/mail").text
    assert "Betreff-ANNA-" in page and "Betreff-ADMIN-" not in page
    assert MARK[1] not in two.get("/contacts").text
    assert MARK[1] not in two.get(f"/messages/{two.ids[1]['message']}/pane").text
    assert two.get(f"/messages/{two.ids[1]['message']}/raw").status_code == 404


def test_login_needs_the_right_users_factors(two):
    two.cookies.clear()
    # anna's password with the admin's name: refused
    r = two.post("/login/password", headers=ORIGIN, follow_redirects=False,
                 data={"username": "admin", "password": PASSWORD[2], "next": "/"})
    assert "error" in r.headers["location"]
    # anna's password, then the admin's one-time code: refused
    two.cookies.clear()
    two.post("/login/password", headers=ORIGIN, data={"username": "anna", "password": PASSWORD[2], "next": "/"})
    code = auth.totp_code(two.secrets[1], int(time.time() // 30))
    r = two.post("/login/totp", headers=ORIGIN, follow_redirects=False, data={"code": code, "next": "/"})
    assert "error" in r.headers["location"]
    # unknown user name: same answer as a wrong password
    two.cookies.clear()
    r = two.post("/login/password", headers=ORIGIN, follow_redirects=False,
                 data={"username": "niemand", "password": "x" * 14, "next": "/"})
    assert "Passwort+falsch" in r.headers["location"] or "Passwort%20falsch" in r.headers["location"]
    assert "Benutzername" in two.get("/login").text


def test_disabled_user_is_logged_out(two):
    _login(two, 2, two.secrets[2])
    with two.app.state.factory() as s:
        users.set_disabled(s, s.get(AppUser, 2), True)
        s.commit()
    assert two.get("/mail", follow_redirects=False).status_code in (303, 401)


def test_mcp_key_only_reads_its_owners_mail(two):
    from mailanalyzer.mcpserver import McpServer
    from mailanalyzer.mcptools import SETTING
    from mailanalyzer.models import Setting
    with two.app.state.factory() as s:
        s.merge(Setting(key=SETTING, value={"enabled": True, "level": "full"}))
        s.commit()
    app = two.app
    for uid in (1, 2):
        server = McpServer(app.state.factory, lambda: app.state.config, app.state.store, owner_id=uid)
        reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": "search_messages", "arguments": {"query": "Betreff"}}})
        text = json.dumps(reply)
        assert MARK[uid] in text and MARK[3 - uid] not in text


def test_message_known_to_both_users_is_stored_once(two):
    """The same mail in two mailboxes: one content, two accesses, separate tags."""
    from mailanalyzer.models import Message as M
    app = two.app
    with tenancy.system(), app.state.factory() as s:
        admin_msg = s.get(M, two.ids[1]["message"])
        grant(s, 2, admin_msg.id)
        s.add(Location(message_id=admin_msg.id, folder_id=two.ids[2]["folder"], uidvalidity=1, uid=99, flags=""))
        s.commit()
    _login(two, 2, two.secrets[2])
    page = two.get("/mail?view=all").text      # (test mails without Message-ID: one "conversation")
    assert "Betreff-ADMIN-" in page            # anna got the same mail
    assert "Tag-ADMIN-" not in page            # …but not the admin's tag on it


def test_ingestion_gives_mail_to_the_mailbox_owner(two, tmp_path):
    """Sync of user 2's mailbox and an upload by the admin."""
    from mailanalyzer.sync import AccountSyncer
    from tests.fake_imap import FakeIMAP
    app = two.app
    cfg = app.state.config.all_accounts[1]
    assert cfg.owner_id == 2
    fake = FakeIMAP()
    fake.add("INBOX", b"From: a@example.org\r\nSubject: Neu-ANNA-\r\nMessage-ID: <n@x>\r\n\r\nx\r\n")
    AccountSyncer(cfg, app.state.factory, app.state.store).run(fake)
    with tenancy.system(), app.state.factory() as s:
        mid = s.scalar(select(Message.id).where(Message.subject == "Neu-ANNA-"))
        assert s.get(MessageAccess, (2, mid)) is not None and s.get(MessageAccess, (1, mid)) is None
    r = two.post("/upload", headers=ORIGIN, files={"files": ("a.eml", _raw(1).replace(b"m1@", b"up@"), "message/rfc822")})
    assert r.status_code in (200, 303)
    with tenancy.system(), app.state.factory() as s:
        up = s.scalar(select(Message.id).where(Message.source == "upload"))
        assert s.get(MessageAccess, (1, up)) is not None and s.get(MessageAccess, (2, up)) is None



# ------------------------------------------------------- admin area (stage 3)
ADMIN_ONLY = [("get", "/settings/users", None), ("post", "/settings/users", {"username": "x2"}),
              ("post", "/settings/users/1/disable", {"disabled": "1"}),
              ("post", "/settings/users/1/edit", {"role": "user"}),
              ("post", "/settings/users/1/delete", {"confirm": "admin"}),
              ("post", "/settings/security/level", {"level": "none"}),
              ("post", "/backup/request", None), ("get", "/about/diagnostics", None),
              ("post", "/about/update-check", None), ("post", "/setup/restart", None)]


@pytest.mark.parametrize("method,url,body", ADMIN_ONLY)
def test_admin_pages_are_closed_to_users(two, method, url, body):
    _login(two, 2, two.secrets[2])
    r = getattr(two, method)(url, headers=ORIGIN, follow_redirects=False, **({"data": body} if body else {}))
    assert r.status_code in (303, 401, 403), (url, r.status_code)
    if r.status_code == 303:
        assert r.headers["location"].startswith(("/settings?tab=accounts", "/login")), r.headers["location"]
    with two.app.state.factory() as s:
        admin = s.get(AppUser, 1)
        assert admin.role == "admin" and admin.disabled_at is None
        assert auth.load_settings(s).level == "password_totp"


def test_user_settings_hide_the_system_tabs(two):
    page = two.get("/settings").text          # the admin (one TOTP code per 30 s, so admin first)
    assert "tab=features" in page and "/settings/users" in page
    _login(two, 2, two.secrets[2])
    page = two.get("/settings").text
    assert "tab=features" not in page and "tab=backup" not in page and "/settings/users" not in page


def test_users_page_lists_without_mail_contents(two):
    page = two.get("/settings/users").text
    assert "Anna" in page and "anna" in page
    _no_anna(two.get("/settings/users"), "users page")


def test_level_without_second_factor_is_refused_with_several_users(two, monkeypatch):
    from mailanalyzer.web import authweb
    monkeypatch.setattr(authweb, "has_unlock", lambda request: True)
    r = two.post("/settings/security/level", headers=ORIGIN, follow_redirects=False,
                 data={"level": "password", "reauth_security": "0"})
    assert "error" in r.headers["location"]
    with two.app.state.factory() as s:
        assert auth.load_settings(s).level == "password_totp"


def _invite(c, username: str) -> str:
    page = c.post("/settings/users", headers=ORIGIN, data={"username": username, "display_name": "Papa"}).text
    m = re.search(r"/welcome/([A-Za-z0-9_\-]+)", page)
    assert m, "no invitation link on the page"
    return m.group(1)


def test_invitation_sets_up_login_and_is_used_up(two):
    token = _invite(two, "papa")
    two.cookies.clear()
    assert two.get(f"/welcome/{token}").status_code == 200
    assert two.get("/welcome/falsch").status_code == 404
    r = two.post(f"/welcome/{token}/password", headers=ORIGIN, follow_redirects=False,
                 data={"password": "papa-passwort-123", "password2": "papa-passwort-123"})
    assert "error" not in r.headers["location"]
    # not finished without the second factor
    r = two.post(f"/welcome/{token}/done", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and "error" in r.headers["location"]
    r = two.post(f"/welcome/{token}/totp/start", headers=ORIGIN, follow_redirects=False)
    cred = int(re.search(r"totp=(\d+)", r.headers["location"]).group(1))
    page = two.get(r.headers["location"]).text
    m = re.search(r'<p class="mono">([A-Z2-7]+)</p>', page)
    assert m, "no TOTP secret on the page"
    secret = m.group(1)
    r = two.post(f"/welcome/{token}/totp/confirm", headers=ORIGIN, follow_redirects=False,
                 data={"id": str(cred), "code": auth.totp_code(secret, int(time.time() // 30))})
    assert "error" not in r.headers["location"]
    r = two.post(f"/welcome/{token}/done", headers=ORIGIN)
    assert r.status_code == 200 and "/settings?tab=accounts" in r.text
    # logged in as the new user, who sees nobody else's mail
    page = two.get("/mail").text
    assert MARK[1] not in page and MARK[2] not in page
    assert two.get(f"/welcome/{token}").status_code == 404
    with two.app.state.factory() as s:
        papa = auth.find_user(s, "papa")
        assert papa.invite_hash is None and papa.last_login_at is not None and papa.role == "user"


def test_invitation_for_another_user_cannot_touch_the_admin(two):
    token = _invite(two, "papa")
    two.cookies.clear()
    two.post(f"/welcome/{token}/password", headers=ORIGIN,
             data={"password": "neues-passwort-123", "password2": "neues-passwort-123"})
    with two.app.state.factory() as s:
        with tenancy.as_user(1):
            assert auth.check_password(s, PASSWORD[1])          # the admin's password is unchanged
        with tenancy.as_user(auth.find_user(s, "papa").id):
            assert auth.check_password(s, "neues-passwort-123")   # … the new one belongs to papa


def test_deleting_a_user_removes_their_data(two):
    r = two.post("/settings/users/2/delete", headers=ORIGIN, follow_redirects=False, data={"confirm": "falsch"})
    assert "error" in r.headers["location"]
    r = two.post("/settings/users/2/delete", headers=ORIGIN, follow_redirects=False, data={"confirm": "anna"})
    assert "saved=deleted" in r.headers["location"]
    with two.app.state.factory() as s:
        assert s.get(AppUser, 2) is None
        assert s.get(Message, two.ids[2]["message"]) is None
        assert s.get(Message, two.ids[1]["message"]) is not None
        assert s.scalar(select(Tag.id).where(Tag.owner_id == 2)) is None
    r = two.post("/settings/users/1/delete", headers=ORIGIN, follow_redirects=False, data={"confirm": "admin"})
    assert "error" in r.headers["location"]
