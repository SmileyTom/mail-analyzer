"""Several users on one installation: nobody sees or changes another user's data.

User 1 (admin, "admin") and user 2 ("anna") each get a mailbox, a mail, a
tag, a search, a contact, a draft, an outbox entry, an MCP key, an AI
provider and an AI opinion. Every marker of user 2 contains "-ANNA-"; the
admin must never get to see one, whichever route or ID they try.
"""

from __future__ import annotations

import json
import os
import re
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from mailanalyzer import auth, brands, tenancy, users
from mailanalyzer.config import AccountConfig, AppConfig
from mailanalyzer.models import (Account, Action, AiOpinion, AiProvider, ApiToken, AppUser, AuthCredential,
                                 AuthSession, Contact, ContactAddress, Draft, Event, Folder, Location, Message,
                                 MessageAccess, MessageTag, Outgoing, SavedSearch, Tag, grant, utcnow)
from test_compose import compose_url  # noqa: E402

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
                  snippet=f"Text{m}", body_text=f"Text{m}", first_seen_at=utcnow(), analysis_version=99,
                  message_id=f"<m{uid}@example.org>")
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


PG_URL = os.environ.get("MA_TEST_PG_URL")   # e.g. postgresql+psycopg://user:pw@127.0.0.1:55433/db


def _fresh_postgres(url: str) -> None:
    from sqlalchemy import create_engine, text
    engine = create_engine(url)
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    engine.dispose()


# "postgres-rls": the per-user ORM filter is switched OFF – only the database
# policies (migration 0015) keep the users apart. Runs when MA_TEST_PG_URL is set.
@pytest.fixture(params=["sqlite"] + (["postgres-rls"] if PG_URL else []))
def two(request, tmp_path, monkeypatch):
    if request.param == "postgres-rls":
        from mailanalyzer import models
        _fresh_postgres(PG_URL)
        monkeypatch.setenv("DATABASE_URL", PG_URL)
        monkeypatch.setattr(models, "_criteria", lambda uid: [])
    else:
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
            with tenancy.system():       # both mailboxes have signed in at their server before
                for uid in (1, 2):
                    row = s.get(Account, f"box{uid}") or Account(id=f"box{uid}", name=f"box{uid}", host="127.0.0.1",
                                                                 username=f"box{uid}@example.org", owner_id=uid)
                    row.last_sync_at = utcnow()
                    s.add(row)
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
    assert "Betreff-ADMIN-" in two.get("/mail").text
    page = two.get("/mail?view=all").text            # the sidebar lists every tag here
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
    ("post", "/folders/{folder}/empty", {"up_to": 2000000000}),
    ("post", "/restore/plan", {"items": [{"message_id": "{message}"}]}),
    ("post", "/restore", {"items": [{"message_id": "{message}"}]}),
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
                f"/stats?account=box2", compose_url(two, f"reply={anna['message']}"), compose_url(two, f"forward={anna['message']}"),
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
    assert "error=credentials" in r.headers["location"]  # a key, the text comes from the app
    assert "Benutzername" in two.get("/login").text


def test_disabled_user_is_logged_out(two):
    _login(two, 2, two.secrets[2])
    with two.app.state.factory() as s:
        users.set_disabled(s, s.get(AppUser, 2), True)
        s.commit()
    assert two.get("/mail", follow_redirects=False).status_code in (303, 401)


def test_mcp_key_only_reads_its_owners_mail(two):
    from mailanalyzer.mcpserver import McpServer
    from mailanalyzer.mcptools import save_settings
    with two.app.state.factory() as s:
        for uid in (1, 2):
            with tenancy.as_user(uid):
                save_settings(s, True, "full", False, system=True if uid == 1 else None)   # installation switch: admin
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
              ("get", "/settings/brands", None), ("post", "/settings/brands", {"exempt": "example.org"}),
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
        assert brands.stored(s)["exempt"] == []


def test_user_settings_hide_the_system_tabs(two):
    page = two.get("/settings").text          # the admin (one TOTP code per 30 s, so admin first)
    assert "tab=features" in page and "/settings/users" in page
    _login(two, 2, two.secrets[2])
    page = two.get("/settings").text
    assert "tab=features" not in page and "/settings/users" not in page
    assert 'name="backup_own_password"' in page and 'name="backup_target_dir"' not in page


def test_about_tells_only_the_admin_what_the_server_runs_on(two, tmp_path):
    page = two.get("/about").text
    assert "Python " in page and str(tmp_path) in page and "password_totp" in page and "Schema" in page
    _login(two, 2, two.secrets[2])
    page = two.get("/about").text
    assert "Version" in page and "Postfächer" in page
    for inner in ("Python ", str(tmp_path), "password_totp", "Schema", "secret.key", "Datenordner"):
        assert inner not in page, inner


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
    # on the phone the code on the screen cannot be scanned: a link for the app and the key to copy (D8-20)
    assert 'href="otpauth://totp/' in page and f'data-copy="{secret}"' in page
    r = two.post(f"/welcome/{token}/totp/confirm", headers=ORIGIN, follow_redirects=False,
                 data={"id": str(cred), "code": auth.totp_code(secret, int(time.time() // 30))})
    assert "error" not in r.headers["location"]
    r = two.post(f"/welcome/{token}/done", headers=ORIGIN)
    assert r.status_code == 200 and "/settings?tab=accounts" in r.text
    # logged in as the new user, who sees nobody else's mail
    page = two.get("/mail").text
    assert MARK[1] not in page and MARK[2] not in page
    # invited into the simple view (D8-19), and an empty start page says what to do
    assert re.search(r'aria-pressed="true"\s+title="Einfache Ansicht', page)
    assert "Noch kein Postfach verbunden." in page and 'href="/settings/accounts/new"' in page
    assert two.get(f"/welcome/{token}").status_code == 404
    with two.app.state.factory() as s:
        papa = auth.find_user(s, "papa")
        assert papa.invite_hash is None and papa.last_login_at is not None and papa.role == "user"



def test_the_admin_chooses_the_view_a_new_user_starts_in(two):
    from mailanalyzer.settings import effective_ui
    page = two.get("/settings/users").text
    assert '<select name="view"><option value="simple">' in page          # simple is the default
    two.post("/settings/users", headers=ORIGIN, data={"username": "opa", "view": "expert"})
    two.post("/settings/users", headers=ORIGIN, data={"username": "oma"})
    with two.app.state.factory() as s:
        for name, view in (("opa", "expert"), ("oma", "simple")):
            with tenancy.as_user(auth.find_user(s, name).id):
                assert effective_ui(s, two.app.state.config).view == view
        with tenancy.as_user(2):                                             # who was there keeps their view
            assert effective_ui(s, two.app.state.config).view == "expert"


BROWSER = {"accept": "text/html,application/xhtml+xml,*/*;q=0.8"}


def test_errors_are_pages_for_a_browser_and_json_for_a_script(two):
    """F8-06, E8-12: a page of the app with the menu and a way back, in the user's language."""
    for url in ("/gibt/es/nicht", "/messages/99999999", "/messages/abc"):
        r = two.get(url, headers=BROWSER)
        assert r.status_code in (404, 422), url
        assert 'class="page error-page"' in r.text and 'id="topnav"' in r.text and "Zur Mailliste" in r.text, url
        assert "{" not in r.text.split("<main", 1)[1].split("</main>", 1)[0], url
    assert "Nicht gefunden" in two.get("/gibt/es/nicht", headers=BROWSER).text
    r = two.get("/gibt/es/nicht")                       # a script: JSON as before
    assert r.status_code == 404 and r.json() == {"detail": "Not Found"}     # word for word, see test_dav
    r = two.get("/messages/99999999/raw")
    assert r.status_code == 404 and r.json()["detail"] in ("Mail nicht gefunden", "Nicht gefunden")
    assert two.post("/mail", headers={**ORIGIN, **BROWSER}).status_code == 405
    # another user's mail: the same page as for one that does not exist
    r = two.get(f"/messages/{two.ids[2]['message']}", headers=BROWSER)
    assert r.status_code == 404 and MARK[2] not in r.text
    two.post("/settings/language", headers=ORIGIN, data={"language": "en"})
    with two.app.state.factory() as s, tenancy.as_user(1):
        from mailanalyzer.settings import effective_ui, save_ui
        save_ui(s, two.app.state.config, {**effective_ui(s, two.app.state.config).model_dump(), "language": "en"})
        s.commit()
    assert "Not found" in two.get("/gibt/es/nicht", headers=BROWSER).text
    assert two.get("/messages/99999999/raw").json()["detail"] in ("Mail not found", "Not found")


def test_aids_for_screen_readers_and_keyboard(two):
    """Review 8, package 4 (F8-09, F8-11, F8-12): the message is announced, every view has a heading,
    there is a way past the menu, and the two switches reach the page."""
    from mailanalyzer.settings import effective_ui, save_ui
    page = two.get("/mail").text
    assert '<div class="toast" role="status" aria-live="polite" hidden>' in page
    assert re.search(r'<h1 class="sr-only" id="list-title">[^<]+</h1>', page)
    assert '<a class="skip-link" href="#list">' in page and 'id="list" tabindex="-1"' in page
    assert '<aside class="sidebar" id="sidebar" aria-label="' in page
    assert "no-keys" not in page.split("<head>")[0] and "mono-icons" not in page.split("<head>")[0]
    settings = two.get("/settings?tab=display").text
    assert 'name="shortcuts"' in settings and 'name="color_icons"' in settings
    with two.app.state.factory() as s, tenancy.as_user(1):
        save_ui(s, two.app.state.config, {**effective_ui(s, two.app.state.config).model_dump(),
                                          "shortcuts": False, "color_icons": False})
        s.commit()
    head = two.get("/mail").text.split("<head>")[0]
    assert "no-keys" in head and "mono-icons" in head
    css = two.get(re.search(r'href="(/static/app\.css[^"]*)"', page).group(1)).text
    assert "color-scheme: dark" in css and "--field-line" in css


def test_simple_view_keeps_every_action_in_the_menu(two):
    """D8-18: on a phone the bar shows two buttons; the others are entries of the menu."""
    mid = two.ids[1]["message"]
    page = two.get(f"/messages/{mid}/pane").text
    assert 'class="pb-x' not in page                                        # expert view: the bar as it was
    two.post("/settings/view", headers=ORIGIN, data={"back": "/mail"})
    page = two.get(f"/messages/{mid}/pane").text
    assert 'class="pane-inner simple"' in page
    menu = page.split('class="pb-pop" role="menu"')[-1]
    for act in ("seen", "flag", "move", "junk"):
        assert f'data-act="{act}"' in menu, act
    assert menu.count('class="pb-x"') >= 3


def _set_up_totp(c, token: str) -> str:
    r = c.post(f"/welcome/{token}/totp/start", headers=ORIGIN, follow_redirects=False)
    cred = int(re.search(r"totp=(\d+)", r.headers["location"]).group(1))
    secret = re.search(r'<p class="mono">([A-Z2-7]+)</p>', c.get(r.headers["location"]).text).group(1)
    r = c.post(f"/welcome/{token}/totp/confirm", headers=ORIGIN, follow_redirects=False,
               data={"id": str(cred), "code": auth.totp_code(secret, int(time.time() // 30))})
    assert "error" not in r.headers["location"]
    return secret


def test_invitation_link_only_goes_on_in_the_browser_that_chose_the_password(two):
    """F8-03: whoever gets hold of the link later can neither add a factor nor use the last
    step to sign in as the new user."""
    token = _invite(two, "papa")
    two.cookies.clear()
    two.post(f"/welcome/{token}/password", headers=ORIGIN,
             data={"password": "papa-passwort-123", "password2": "papa-passwort-123"})
    other = TestClient(two.app)
    page = other.get(f"/welcome/{token}").text
    assert "nur in dem Browser weiter" in page and "/totp/start" not in page and "/done" not in page
    r = other.post(f"/welcome/{token}/totp/start", headers=ORIGIN, follow_redirects=False)
    assert "error=" in r.headers["location"] and "totp=" not in r.headers["location"]
    assert other.post(f"/welcome/{token}/passkey/options", headers=ORIGIN).status_code == 403
    assert other.post(f"/welcome/{token}/passkey", headers=ORIGIN, json={"credential": {}}).status_code == 403
    other.cookies.set("ma_welcome", "geraten", path="/welcome/")
    r = other.post(f"/welcome/{token}/totp/start", headers=ORIGIN, follow_redirects=False)
    assert "error=" in r.headers["location"]
    _set_up_totp(two, token)                                      # the right browser goes on
    r = other.post(f"/welcome/{token}/done", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and "error=" in r.headers["location"]
    assert auth.COOKIE not in other.cookies
    with two.app.state.factory() as s, tenancy.system():
        papa = auth.find_user(s, "papa")
        assert papa.invite_hash is not None and papa.last_login_at is None
        assert len([c for c in s.scalars(select(AuthCredential).where(AuthCredential.owner_id == papa.id,
                                                                     AuthCredential.kind == "totp"))]) == 1


def test_signing_in_uses_the_invitation_up(two):
    """Set up, but the last step never clicked: the first sign-in ends the link (F8-03)."""
    token = _invite(two, "papa")
    two.cookies.clear()
    two.post(f"/welcome/{token}/password", headers=ORIGIN,
             data={"password": "papa-passwort-123", "password2": "papa-passwort-123"})
    secret = _set_up_totp(two, token)
    with two.app.state.factory() as s, tenancy.system():
        for row in s.scalars(select(AuthCredential).where(AuthCredential.kind == "totp")):
            row.data = {**row.data, "last_counter": -1}
        s.commit()
    signed = TestClient(two.app)
    signed.post("/login/password", headers=ORIGIN, data={"username": "papa", "password": "papa-passwort-123",
                                                         "next": "/"})
    r = signed.post("/login/totp", headers=ORIGIN, follow_redirects=False,
                    data={"code": auth.totp_code(secret, int(time.time() // 30)), "next": "/"})
    assert r.headers["location"] == "/"
    assert two.get(f"/welcome/{token}").status_code == 404
    assert two.post(f"/welcome/{token}/done", headers=ORIGIN).status_code == 404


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
    from datetime import date
    from mailanalyzer import loginlog, secalerts
    from mailanalyzer.models import LoginDaily, LoginEvent, SecurityAlert
    with two.app.state.factory() as s, tenancy.system():
        ev = LoginEvent(owner_id=2, outcome="allowed_risky", ip="198.51.100.7", country="ES", risk=1, ask=True)
        s.add(ev)
        s.add(LoginDaily(day=date.today(), owner_id=2, outcome="ok", count=1))
        s.flush()
        secalerts.raise_alert(s, "risky", "risky:2:ES:test", "warn", user_id=2, event_id=ev.id, data={"uid": 2})
        p = loginlog.load_protection(s)
        p.travel = [{"user": 2, "country": "ES", "until": "2099-01-01"}, {"user": 0, "country": "IT", "until": "2099-01-01"}]
        loginlog.save_protection(s, p)
        s.commit()
    r = two.post("/settings/users/2/delete", headers=ORIGIN, follow_redirects=False, data={"confirm": "falsch"})
    assert "error" in r.headers["location"]
    r = two.post("/settings/users/2/delete", headers=ORIGIN, follow_redirects=False, data={"confirm": "anna"})
    assert "saved=deleted" in r.headers["location"]
    with two.app.state.factory() as s:
        assert s.get(AppUser, 2) is None
        assert s.get(Message, two.ids[2]["message"]) is None
        assert s.get(Message, two.ids[1]["message"]) is not None
        assert s.scalar(select(Tag.id).where(Tag.owner_id == 2)) is None
        with tenancy.system():
            assert s.scalar(select(LoginEvent.id).where(LoginEvent.owner_id == 2)) is None
            assert s.scalar(select(LoginDaily.day).where(LoginDaily.owner_id == 2)) is None
            assert s.scalar(select(SecurityAlert.id).where(SecurityAlert.user_id == 2)) is None
            assert [t["country"] for t in loginlog.load_protection(s).travel] == ["IT"]
    r = two.post("/settings/users/1/delete", headers=ORIGIN, follow_redirects=False, data={"confirm": "admin"})
    assert "error" in r.headers["location"]


# ------------------------------------------- settings per user (stage 4)
def _mcp_call(app, uid: int) -> dict:
    from mailanalyzer.mcpserver import McpServer
    server = McpServer(app.state.factory, lambda: app.state.config, app.state.store, owner_id=uid)
    return server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": "search_messages", "arguments": {"query": "Betreff"}}})["result"]


def test_deleting_a_user_answers_even_if_the_clean_up_fails(two, monkeypatch):
    """The user is gone before the mail content is cleaned up: a failure there is for the
    log, not a server error on a page that did its work."""
    from mailanalyzer import users

    def fails(*a, **k):
        raise RuntimeError("clean-up broke")
    monkeypatch.setattr(users, "purge_orphans", fails)
    r = two.post("/settings/users/2/delete", headers=ORIGIN, follow_redirects=False, data={"confirm": "anna"})
    assert r.status_code == 303 and "saved=deleted" in r.headers["location"]
    with two.app.state.factory() as s:
        assert s.get(AppUser, 2) is None


def test_mcp_needs_the_installation_switch_and_the_users_own(two):
    from mailanalyzer.mcptools import save_settings
    with two.app.state.factory() as s:
        with tenancy.as_user(2):
            save_settings(s, True, "meta", False)            # anna: on for herself …
            s.commit()                                       # (rows are written as their user)
        with tenancy.as_user(1):
            save_settings(s, False, "meta", False, system=False)   # … but the installation is off
        s.commit()
    assert _mcp_call(two.app, 2)["isError"]
    # anna cannot switch the installation on
    _login(two, 2, two.secrets[2])
    two.post("/settings/ai", headers=ORIGIN, data={"enabled": "on", "level": "full", "system": "on"})
    assert _mcp_call(two.app, 2)["isError"]
    with two.app.state.factory() as s:
        with tenancy.as_user(1):
            save_settings(s, False, "meta", False, system=True)
        s.commit()
    assert not _mcp_call(two.app, 2)["isError"]             # anna's own level "full" applies
    assert _mcp_call(two.app, 1)["isError"]                 # the admin left it off for himself


def _share_admin_provider(two) -> int:
    with two.app.state.factory() as s:
        p = s.get(AiProvider, two.ids[1]["provider"])
        p.shared = True
        s.commit()
        return p.id


def test_shared_provider_is_usable_but_stays_the_admins(two):
    pid = _share_admin_provider(two)
    _login(two, 2, two.secrets[2])
    page = two.get("/settings/ai").text
    assert "Anbieter-ADMIN-" in page and "geteilt vom Admin" in page
    assert f'name="id" value="{pid}"' not in page                     # no edit form
    r = two.post("/settings/ai/providers", headers=ORIGIN, follow_redirects=False,
                 data={"id": str(pid), "kind": "ollama", "model": "x", "base_url": "http://evil.example"})
    assert r.status_code == 404 or "error=" in r.headers["location"]       # not the owner / not a public address
    r = two.post("/settings/ai/providers/test", headers=ORIGIN,
                 data={"id": str(pid), "kind": "ollama", "base_url": "http://evil.example"})
    assert r.status_code == 403                                      # stored key never goes elsewhere
    two.post(f"/settings/ai/providers/{pid}/delete", headers=ORIGIN)
    two.post(f"/settings/ai/providers/{pid}/activate", headers=ORIGIN)
    from mailanalyzer.web.assistantweb import active_provider
    with two.app.state.factory() as s:
        p = s.get(AiProvider, pid)
        assert p is not None and p.base_url == "http://127.0.0.1:1"
        with tenancy.as_user(2):
            assert active_provider(s).id == pid
        with tenancy.as_user(1):
            assert active_provider(s) is None or active_provider(s).id != two.ids[2]["provider"]


def test_unshared_provider_of_another_user_cannot_be_chosen(two):
    _login(two, 2, two.secrets[2])
    r = two.post(f"/settings/ai/providers/{two.ids[1]['provider']}/activate", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 404


def test_daily_limit_for_shared_providers(two):
    from types import SimpleNamespace

    from mailanalyzer.assistant import AssistantError
    from mailanalyzer.models import AiUsage, Setting
    from mailanalyzer.web import assistantweb
    pid = _share_admin_provider(two)
    with two.app.state.factory() as s:
        s.add(Setting(key=assistantweb.LIMITS, value={"shared_per_day": 2}))
        s.add(AiUsage(day=assistantweb._today(), provider_id=pid, owner_id=2, requests=2, chars_in=0, chars_out=0))
        s.commit()
        p = s.get(AiProvider, pid)
        s.expunge(p)
    request = SimpleNamespace(app=two.app)
    with tenancy.as_user(2):
        meter = assistantweb.provider_cfg(request, p)["meter"]
        with pytest.raises(AssistantError, match="geteilten"):
            meter.check()
    with tenancy.as_user(1):
        assistantweb.provider_cfg(request, p)["meter"].check()     # the owner is not limited by it


def test_backup_per_user_folder_and_password(two, tmp_path, monkeypatch):
    from mailanalyzer import backup
    written = []

    def fake_write(files, target, password, level):
        written.append((target.relative_to(tmp_path / "b").as_posix(), password))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x")
        return 1
    monkeypatch.setattr(backup, "write_archive", fake_write)
    cfg = two.app.state.config.model_copy(update={"backup": two.app.state.config.backup.model_copy(
        update={"enabled": True, "target_dir": str(tmp_path / "b")})})
    cfg.backup._stored_password = "installation-passwort-1"
    runner = lambda: backup.BackupRunner(cfg, two.app.state.factory, two.app.state.store)  # noqa: E731
    runner().run()
    assert all(pw == "installation-passwort-1" for _, pw in written)
    # the mailboxes, and the address book of each user who has one
    assert {p.rsplit("/", 1)[0] for p, _ in written} - {"_contacts", "users/anna/_contacts"} == {"box1", "users/anna/box2"}

    _login(two, 2, two.secrets[2])
    r = two.post("/settings", headers=ORIGIN, follow_redirects=False,
                 data={"group": "backup_user", "backup_own_password": "annas-eigenes-passwort",
                       "backup_own_password2": "annas-eigenes-passwort"})
    assert "error" not in r.headers["location"]
    written.clear()
    runner().run()
    # only anna's rewritten: her mailbox, and her address book
    assert written and {p.rsplit("/", 1)[0] for p, _ in written} == {"users/anna/box2", "users/anna/_contacts"}
    assert all(pw == "annas-eigenes-passwort" for _, pw in written)
    # anna cannot change the installation's backup
    r = two.post("/settings", headers=ORIGIN, follow_redirects=False,
                 data={"group": "backup", "backup_target_dir": "/tmp/x", "backup_enabled": "on"})
    assert r.status_code in (303, 403) and "saved=1" not in r.headers.get("location", "")


# ------------------------------------------------ export / import (stage 5)
def test_export_contains_only_own_data_and_imports_into_another_user(two):
    from mailanalyzer.models import Tag as TagModel
    r = two.get("/settings/export.json")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert MARK[2] not in r.text
    assert {t["name"] for t in data["tags"]} == {"Tag-ADMIN-"}
    assert data["tags"][0]["messages"] == ["<m1@example.org>"]
    assert data["contacts"][0]["addresses"][0]["address"] == "s1@example.org"
    # anna has the admin's mail too (same Message-ID): the tag finds it again
    with two.app.state.factory() as s:
        grant(s, 2, two.ids[1]["message"])
        s.commit()
    _login(two, 2, two.secrets[2])
    data["searches"].append({"name": "Suche-ANNA-", "query": "doppelt"})      # exists already: skipped
    r = two.post("/settings/import", headers=ORIGIN, follow_redirects=False,
                 files={"file": ("x.json", json.dumps(data).encode(), "application/json")})
    assert "imported" in r.headers["location"], r.headers["location"]
    assert "Übernommen" in two.get(r.headers["location"]).text
    with two.app.state.factory() as s, tenancy.as_user(2):
        tags = {t.name: t for t in s.scalars(select(TagModel))}
        assert set(tags) == {"Tag-ANNA-", "Tag-ADMIN-"}
        assert s.scalar(select(MessageTag.message_id).where(MessageTag.tag_id == tags["Tag-ADMIN-"].id)) \
            == two.ids[1]["message"]
        assert {x.name for x in s.scalars(select(SavedSearch))} == {"Suche-ANNA-", "Suche-ADMIN-"}
        assert s.scalar(select(ContactAddress.owner_id).where(ContactAddress.address == "s1@example.org")) == 2
    with two.app.state.factory() as s, tenancy.as_user(1):    # the admin's data is untouched
        assert {t.name for t in s.scalars(select(TagModel))} == {"Tag-ADMIN-"}
    # a second import adds nothing
    r = two.post("/settings/import", headers=ORIGIN, follow_redirects=False,
                 files={"file": ("x.json", json.dumps(data).encode(), "application/json")})
    from urllib.parse import unquote_plus
    stats = json.loads(unquote_plus(re.search(r"imported=([^&]+)", r.headers["location"]).group(1)))
    assert stats["tags"] == stats["searches"] == stats["contacts"] == stats["tagged"] == 0


def test_import_refuses_other_files(two):
    r = two.post("/settings/import", headers=ORIGIN, follow_redirects=False,
                 files={"file": ("x.json", b'{"hello": 1}', "application/json")})
    assert "error" in r.headers["location"]
    r = two.post("/settings/import", headers=ORIGIN, follow_redirects=False,
                 files={"file": ("x.json", b"not json", "application/json")})
    assert "error" in r.headers["location"]


# ------------------------------------------------------ review fixes
def test_deleting_own_uploads_removes_their_analysis(two):
    """BUG-01: under Postgres the analysis rows blocked the delete (foreign key)."""
    from mailanalyzer.models import AnalysisResult
    live = two.app.state.live
    live.file_cfg = live.file_cfg.model_copy(update={"upload": live.file_cfg.upload.model_copy(update={"enabled": True})})
    two.app.state.config = two.app.state.config.model_copy(
        update={"upload": two.app.state.config.upload.model_copy(update={"enabled": True})})
    _login(two, 2, two.secrets[2])
    raw = (b"From: x@example.org\r\nSubject: Hochgeladen-ANNA-\r\nMessage-ID: <up2@example.org>\r\n"
           b"Content-Type: text/plain\r\n\r\nText\r\n")
    r = two.post("/upload", headers={**ORIGIN, "accept": "application/json"},
                 files=[("files", ("a.eml", raw, "message/rfc822"))])
    assert r.status_code == 200, r.text
    mid = int(re.search(r"msg=(\d+)", r.json()["url"]).group(1))
    with two.app.state.factory() as s:
        s.add(AnalysisResult(message_id=mid, module="dkim", status="ok", result={}, created_at=utcnow()))
        s.commit()
    r = two.post("/uploads/delete", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303, r.text
    with two.app.state.factory() as s:
        assert s.get(Message, mid) is None
        assert s.scalar(select(AnalysisResult.id).where(AnalysisResult.message_id == mid)) is None
        assert s.get(Message, two.ids[2]["message"]) is not None        # anna's IMAP mail stays


def test_dashboard_figures_are_not_shared_between_users(two):
    """SEC-01: the dashboard cache handed the first user's figures to everyone."""
    from mailanalyzer import dashboard
    from mailanalyzer.mcpserver import McpServer
    from mailanalyzer.mcptools import save_settings
    dashboard._cache.clear()
    app = two.app
    with tenancy.system(), app.state.factory() as s:    # anna has a second mail
        extra = Message(sha256="e" * 64, size=1, source="imap", subject="Zweite-ANNA-", first_seen_at=utcnow())
        s.add(extra)
        s.flush()
        grant(s, 2, extra.id)
        s.execute(update(Message).values(date=utcnow()))          # inside the dashboard's window
        s.commit()
    with app.state.factory() as s:
        for uid in (1, 2):
            with tenancy.as_user(uid):
                save_settings(s, True, "full", False, system=True if uid == 1 else None)   # installation switch: admin
                s.commit()
    totals = {}
    for uid in (1, 2, 1):
        server = McpServer(app.state.factory, lambda: app.state.config, app.state.store, owner_id=uid)
        reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": "stats", "arguments": {}}})
        totals.setdefault(uid, set()).add(json.loads(reply["result"]["content"][0]["text"])["messages"])
    assert totals == {1: {1}, 2: {2}}
    # the web page goes through the same cache
    with tenancy.as_user(2):
        assert dashboard.cached(app.state.factory, 90, "").total == 2
    with tenancy.as_user(1):
        assert dashboard.cached(app.state.factory, 90, "").total == 1


def test_import_ignores_broken_display_settings_and_colours(two):
    """BUG-04: '_known_tabs: 5' in an import file broke every page of the user."""
    from mailanalyzer.models import Tag as T
    from mailanalyzer.settings import KEY, user_value
    data = {"format": "mail-analyzer-export", "version": 1, "tags": [{"name": "Bunt", "color": "red;x", "messages": []}],
            "searches": [], "contacts": [], "display": {"_known_tabs": 5, "evil": "x", "visible_tabs": ["message"]}}
    _login(two, 2, two.secrets[2])
    r = two.post("/settings/import", headers=ORIGIN, follow_redirects=False, data={"display": "on"},
                 files={"file": ("x.json", json.dumps(data).encode(), "application/json")})
    assert "imported" in r.headers["location"], r.headers["location"]
    assert two.get("/mail").status_code == 200
    with two.app.state.factory() as s, tenancy.as_user(2):
        assert user_value(s, KEY) == {"visible_tabs": ["message"]}
        assert s.scalar(select(T.color).where(T.name == "Bunt")).startswith("#")
    with two.app.state.factory() as s, tenancy.as_user(2):     # an old broken value no longer breaks pages
        from mailanalyzer.settings import set_user_value
        set_user_value(s, KEY, {"_known_tabs": 5, "visible_tabs": ["message"]})
        s.commit()
    assert two.get("/mail").status_code == 200


def test_ai_provider_of_a_user_only_reaches_public_addresses(two, monkeypatch):
    """SEC-06: any user could make the server talk to internal services via base_url."""
    import socket

    from mailanalyzer import assistant
    from mailanalyzer.models import AiProvider as P
    connects = []
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: connects.append(a) or (_ for _ in ()).throw(OSError("x")))
    form = {"kind": "compatible", "base_url": "http://127.0.0.1:5432/v1", "model": "m", "level": "meta"}
    r = two.post("/settings/ai/providers", headers=ORIGIN, follow_redirects=False, data=form)
    assert "saved=1" in r.headers["location"]                                    # admins may use local ones
    form["base_url"] = "http://127.0.0.1:5433/v1"
    _login(two, 2, two.secrets[2])
    r = two.post("/settings/ai/providers", headers=ORIGIN, follow_redirects=False, data=form)
    assert "interne+Adresse" in r.headers["location"]
    with two.app.state.factory() as s, tenancy.as_user(2):
        assert s.scalar(select(P.id).where(P.base_url.like("%:5433%"))) is None
    r = two.post("/settings/ai/providers/test", headers=ORIGIN, data=form).json()
    assert r["ok"] is False and "interne Adresse" in r["error"] and connects == []
    with pytest.raises(assistant.AssistantError, match="interne Adresse"):       # also at request time
        assistant.complete({**form, "public_only": True, "api_key": None}, "s", "p")
    monkeypatch.setenv("MA_ALLOW_PRIVATE_HOSTS", "1")                             # home setups can allow it
    assistant.guard({**form, "public_only": True})
    monkeypatch.delenv("MA_ALLOW_PRIVATE_HOSTS")


def test_own_mail_server_of_a_user_must_be_public(two, monkeypatch):
    """SEC-07: the connection test could probe internal hosts and ports."""
    from mailanalyzer.web import accountsweb
    calls = []
    monkeypatch.setattr(accountsweb, "test_imap", lambda cfg: calls.append(cfg.host) or "Anmeldung ok")
    form = {"preset": "", "host": "127.0.0.1", "port": "993", "tls": "implicit", "username": "anna@example.org",
            "password": "pw", "mode": "read_only", "enabled": "on"}
    r = two.post("/settings/accounts/test", headers=ORIGIN, data=form)            # admin: allowed
    assert r.json()["ok"] and calls == ["127.0.0.1"]
    _login(two, 2, two.secrets[2])
    calls.clear()
    for change in ({}, {"host": "8.8.8.8", "port": "5432"},
                   {"host": "8.8.8.8", "send": "on", "smtp_host": "10.0.0.1", "smtp_port": "587"}):
        r = two.post("/settings/accounts/test", headers=ORIGIN, data={**form, **change}).json()
        assert r["ok"] is False and "nur für Admins" in r["imap"] and calls == [], change
        r = two.post("/settings/accounts/save", headers=ORIGIN, data={**form, **change})
        assert r.status_code == 422 and "nur für Admins" in r.text, change
    monkeypatch.setenv("MA_ALLOW_PRIVATE_HOSTS", "1")
    assert two.post("/settings/accounts/test", headers=ORIGIN, data=form).json()["ok"]


def test_mailboxes_of_users_are_checked_before_every_connection(two):
    """NEU-04: the worker connects to mailboxes of users without admin rights only via a
    fresh check (the name could point inside by now); the admin's mailboxes are trusted."""
    from mailanalyzer import appconfig
    app = two.app
    key = appconfig.key_for(app.state.live.file_cfg)
    data = {"host": "imap.example.org", "port": 993, "username": "x@example.org", "mode": "read_only"}
    with app.state.factory() as s:
        for uid in (1, 2):
            with tenancy.as_user(uid):
                appconfig.save_account(s, key, {**data, "id": f"app{uid}"}, "pw")
        s.commit()
        accounts = {a.id: a for a in appconfig.effective(app.state.live.file_cfg, s).all_accounts}
    assert accounts["app2"]._public_only and not accounts["app1"]._public_only
    assert not accounts["box2"]._public_only          # config.yaml: written by the admin


def test_sync_history_never_mentions_another_users_mailbox(two):
    """SEC-05: the same mail leaving A's mailbox while new at B was logged as "moved to B's folder"."""
    from mailanalyzer.models import Event
    from mailanalyzer.sync import AccountSyncer
    from tests.conftest import Clock
    from tests.fake_imap import FakeIMAP, FakeFolder
    app, clock = two.app, Clock()
    box1, box2 = app.state.config.all_accounts
    raw = b"From: a@example.org\r\nSubject: Geteilt\r\nMessage-ID: <geteilt@x>\r\n\r\nx\r\n"
    fa, fb = FakeIMAP(), FakeIMAP()
    uid = fa.add("Eingang", raw)              # (the seed data has UID 1 in INBOX)
    fb.folders.setdefault("Projekt", FakeFolder())
    sync_a = AccountSyncer(box1, app.state.factory, app.state.store, clock=clock)
    sync_b = AccountSyncer(box2, app.state.factory, app.state.store, clock=clock)
    sync_a.run(fa)
    sync_b.run(fb)
    fa.delete("Eingang", uid)
    fb.add("Projekt", raw)
    clock.advance(60)
    sync_b.run(fb)
    sync_a.run(fa)
    for _ in range(2):
        clock.advance(box1.deletion_grace + 60)
        sync_a.run(fa)
        sync_b.run(fb)
    with tenancy.system(), app.state.factory() as s:
        mid = s.scalar(select(Message.id).where(Message.subject == "Geteilt"))
        ev = {(e.account_id, e.type): e for e in s.scalars(select(Event).where(Event.message_id == mid))}
        assert ("box1", "moved") not in ev
        assert ev[("box1", "deleted_on_server")].folder_to is None
        assert "box2" not in json.dumps(ev[("box1", "deleted_on_server")].details)
        assert "Projekt" not in json.dumps([e.details for e in ev.values() if e.account_id == "box1"])
        assert ev[("box2", "added_to_folder")].folder_to == "Projekt"
        from mailanalyzer.models import MessageUserState as St
        assert s.get(St, (1, mid)).deleted_on_server_at is not None      # gone for the admin …
        assert getattr(s.get(St, (2, mid)), "deleted_on_server_at", None) is None   # … not for anna


def _enable_upload(two):
    live = two.app.state.live
    live.file_cfg = live.file_cfg.model_copy(update={"upload": live.file_cfg.upload.model_copy(update={"enabled": True})})
    two.app.state.config = two.app.state.config.model_copy(
        update={"upload": two.app.state.config.upload.model_copy(update={"enabled": True})})


def _upload(two, name: str, raw: bytes) -> int:
    r = two.post("/upload", headers={**ORIGIN, "accept": "application/json"},
                 files=[("files", (name, raw, "message/rfc822"))])
    assert r.status_code == 200, r.text
    return int(re.search(r"msg=(\d+)", r.json()["url"]).group(1))


def test_upload_name_and_list_are_per_user(two):
    """SEC-09: anna saw the admin's file name for the same mail."""
    _enable_upload(two)
    raw = b"From: bank@example.org\r\nSubject: Auszug\r\nMessage-ID: <auszug@x>\r\n\r\nx\r\n"
    mid = _upload(two, "kontoauszug-mai.eml", raw)
    _login(two, 2, two.secrets[2])
    assert _upload(two, "weitergeleitet.eml", raw) == mid                   # same content, stored once
    pane = two.get(f"/messages/{mid}/pane").text
    assert "weitergeleitet.eml" in pane and "kontoauszug" not in pane
    assert f'data-pane="/messages/{mid}/pane' in two.get("/mail?view=uploads").text
    r = two.post("/uploads/delete", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303
    with tenancy.system(), two.app.state.factory() as s:
        assert s.get(MessageAccess, (2, mid)) is None and s.get(MessageAccess, (1, mid)) is not None
        assert s.get(Message, mid) is not None                              # the admin still has it


def test_upload_of_mail_another_user_has_by_imap(two):
    """BUG-05: the upload did not show under "uploaded" and could not be removed."""
    _enable_upload(two)
    _login(two, 2, two.secrets[2])
    admin_mail = two.ids[1]["message"]
    assert _upload(two, "x.eml", _raw(1)) == admin_mail
    row = f'data-pane="/messages/{admin_mail}/pane'
    assert row in two.get("/mail?view=uploads").text
    two.post("/uploads/delete", headers=ORIGIN, follow_redirects=False)
    assert row not in two.get("/mail?view=all").text
    with tenancy.system(), two.app.state.factory() as s:
        assert s.get(Message, admin_mail) is not None and s.get(MessageAccess, (1, admin_mail)) is not None


def test_own_upload_of_a_mailbox_mail_keeps_the_mail(two):
    """Deleting uploads only removes the upload mark when the mail is in the user's own mailbox."""
    _enable_upload(two)
    mine = two.ids[1]["message"]
    assert _upload(two, "x.eml", _raw(1)) == mine
    row = f'data-pane="/messages/{mine}/pane'
    assert row in two.get("/mail?view=uploads").text
    two.post("/uploads/delete", headers=ORIGIN, follow_redirects=False)
    assert row in two.get("/mail?view=all").text
    assert row not in two.get("/mail?view=uploads").text


def test_uploaded_mail_arriving_by_imap_counts_as_mailbox_mail(two):
    from mailanalyzer.sync import AccountSyncer
    from tests.fake_imap import FakeIMAP
    _enable_upload(two)
    raw = b"From: a@example.org\r\nSubject: Erst-hoch\r\nMessage-ID: <eh@x>\r\n\r\nx\r\n"
    mid = _upload(two, "a.eml", raw)
    fake = FakeIMAP()
    fake.add("Eingang", raw)
    AccountSyncer(two.app.state.config.all_accounts[0], two.app.state.factory, two.app.state.store).run(fake)
    with tenancy.system(), two.app.state.factory() as s:
        assert s.get(Message, mid).source == "imap"


def test_upload_mark_follows_the_user_not_the_content(two):
    """NEU-07: the view and "Über" used the content's source, not the user's own upload."""
    from mailanalyzer.sync import AccountSyncer
    from tests.fake_imap import FakeIMAP
    _enable_upload(two)
    raw = b"From: a@example.org\r\nSubject: Beide\r\nMessage-ID: <beide@x>\r\n\r\nx\r\n"
    mid = _upload(two, "verdacht.eml", raw)
    fake = FakeIMAP()
    fake.add("Eingang", raw)
    AccountSyncer(two.app.state.config.all_accounts[1], two.app.state.factory, two.app.state.store).run(fake)
    assert "verdacht.eml" in two.get(f"/messages/{mid}/pane").text        # still the admin's upload
    assert "davon hochgeladen: 1" in two.get("/about").text
    _login(two, 2, two.secrets[2])
    pane = two.get(f"/messages/{mid}/pane").text                            # anna has it by IMAP
    assert pane.count("Hochgeladen") == 0 and "verdacht.eml" not in pane
    assert "davon hochgeladen" not in two.get("/about").text


def test_per_user_state_is_refused_in_system_context(two):
    """NEU-06: in system context the relationship would hold any user's row."""
    with tenancy.system(), two.app.state.factory() as s:
        m = s.get(Message, two.ids[1]["message"])
        for name in ("contact_check", "ai_verdict", "uploaded_at", "upload_name", "deleted_on_server_at"):
            with pytest.raises(RuntimeError):
                getattr(m, name)
        with pytest.raises(RuntimeError):
            m.ai_verdict = "ok"


def test_installation_send_limit_counts_every_user(two, monkeypatch):
    """BUG-06: the "in total" limit only counted the current user's mail."""
    from mailanalyzer.outbox import Outbox, SendRejected
    from mailanalyzer.settings import compose_limits
    app = two.app
    box = Outbox(app.state.config, app.state.factory, app.state.store, pool=None)
    real = compose_limits

    def limits(s, config):
        lim = real(s, config).model_copy()
        lim.global_per_hour, lim.max_new_recipients_per_mail = 2, 0
        return lim
    monkeypatch.setattr("mailanalyzer.settings.compose_limits", limits)
    with tenancy.as_user(1), app.state.factory() as s:          # one queued mail each (seed data)
        with pytest.raises(SendRejected, match="insgesamt"):
            box.check_limits(s, "box1", ["x@example.org"], [])


def test_password_guessing_slows_down_instead_of_locking_out(two, monkeypatch):
    """SEC-08: ten wrong passwords for a user name locked the real user out for 15 minutes."""
    from mailanalyzer.web import app as webapp
    webapp._failures.clear()
    two.cookies.clear()
    wrong = {"username": NAMES[2], "password": "falsch", "next": "/"}
    for _ in range(webapp.USER_FREE_FAILURES + 1):
        r = two.post("/login/password", headers=ORIGIN, data=wrong)
    r = two.post("/login/password", headers=ORIGIN, data={**wrong, "password": PASSWORD[2]})
    assert r.status_code == 429 and "Sekunden warten" in r.text           # even the right one waits …
    key = "user:" + NAMES[2]
    webapp._failures[key] = [t - 5 for t in webapp._failures[key]]          # … a few seconds later
    _login(two, 2, two.secrets[2])
    assert key not in webapp._failures                                    # success resets the user's count


def test_guessing_other_names_does_not_lock_out_the_address(two, monkeypatch):
    """SR4 A4-06: ten failures with made-up names locked every user behind the same address."""
    from mailanalyzer.web import app as webapp
    webapp._failures.clear()
    for i in range(webapp.LOGIN_MAX_FAILURES + 2):
        two.cookies.clear()
        two.post("/login/password", headers=ORIGIN, data={"username": f"gast{i}", "password": "x", "next": "/"})
    _login(two, 2, two.secrets[2])                                          # a real user still gets in
    for _ in range(webapp.LOGIN_MAX_FAILURES):
        two.cookies.clear()
        two.post("/login/password", headers=ORIGIN, data={"username": "gast", "password": "x", "next": "/"})
    r = two.post("/login/password", headers=ORIGIN, data={"username": "gast", "password": "x", "next": "/"})
    assert r.status_code == 429                                           # one name at one address: limited
    webapp._failures["testclient"] = [time.monotonic()] * webapp.LOGIN_MAX_PER_IP
    two.cookies.clear()
    r = two.post("/login/password", headers=ORIGIN, data={"username": NAMES[2], "password": PASSWORD[2],
                                                          "next": "/"})
    assert r.status_code == 429                                           # the address as a whole: limited


def test_second_factor_attempts_are_limited_per_login_and_user(two, monkeypatch):
    """SEC-08: with the password known, TOTP could be guessed from changing addresses without limit."""
    from mailanalyzer.web import app as webapp
    from mailanalyzer.web import authweb
    webapp._failures.clear()

    def password():
        two.cookies.clear()
        r = two.post("/login/password", headers=ORIGIN, follow_redirects=False,
                     data={"username": NAMES[2], "password": PASSWORD[2], "next": "/"})
        assert "error" not in r.headers["location"]

    def wrong_code():
        webapp._failures.pop("testclient", None)                          # a new address each time
        return two.post("/login/totp", headers=ORIGIN, data={"code": "000000", "next": "/"})

    password()
    for _ in range(authweb.FLOW_MAX_FAILURES):
        wrong_code()
    r = two.post("/login/totp", headers=ORIGIN, data={"code": "000000", "next": "/"})
    assert 'name="password"' in r.text                                    # this attempt is used up
    password()
    for _ in range(webapp.LOGIN_MAX_FAILURES - authweb.FLOW_MAX_FAILURES):
        wrong_code()
    password()
    code = auth.totp_code(two.secrets[2], int(time.time() // 30))
    r = two.post("/login/totp", headers=ORIGIN, data={"code": code, "next": "/"})
    assert r.status_code == 429 and "Zu viele falsche Codes" in r.text   # even the right code


def test_password_change_needs_the_old_one_and_ends_other_logins(two, monkeypatch):
    """SEC-10: an unlocked security area was enough to set a new password; other sessions stayed."""
    from mailanalyzer.models import AuthSession
    from mailanalyzer.web import authweb
    monkeypatch.setattr(authweb, "has_unlock", lambda request: True)
    with tenancy.as_user(1), two.app.state.factory() as s:               # a second login of the admin
        s.add(AuthSession(id="anderes-geraet", auth_at=utcnow(), owner_id=1))
        s.commit()
    new = "ganz-neues-Passwort-123"
    r = two.post("/settings/security/password", headers=ORIGIN, follow_redirects=False,
                 data={"password": new, "password2": new})
    assert "error" in r.headers["location"]
    r = two.post("/settings/security/password", headers=ORIGIN, follow_redirects=False,
                 data={"old_password": "falsch", "password": new, "password2": new})
    assert "error" in r.headers["location"]
    r = two.post("/settings/security/password", headers=ORIGIN, follow_redirects=False,
                 data={"old_password": PASSWORD[1], "password": new, "password2": new})
    assert "saved=password" in r.headers["location"]
    assert two.get("/mail", headers={"sec-fetch-mode": "navigate"}, follow_redirects=False).status_code == 200
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert s.get(AuthSession, "anderes-geraet").revoked_at is not None
    with tenancy.as_user(2), two.app.state.factory() as s:               # anna's logins are not touched
        assert s.scalar(select(AuthSession.id).where(AuthSession.revoked_at.is_not(None))) is None


def test_emptying_the_trash_runs_as_its_user(two):
    """The run goes on in a thread of its own: it must keep the user (row-level security)."""
    from fake_imap import FakeFolder, FakeIMAP
    from mailanalyzer.actions import ActionError, ActionService, ImapPool
    from mailanalyzer.models import MessageUserState
    state = two.app.state
    anna = two.ids[2]
    writer = FakeIMAP(writable=True)
    writer.folders["Papierkorb"] = FakeFolder()
    uid = writer.add("Papierkorb", _raw(2))
    with state.factory() as s:
        trash = Folder(account_id="box2", name="Papierkorb", delimiter="/", special_use="\\Trash")
        s.add(trash)
        s.flush()
        s.add(Location(message_id=anna["message"], folder_id=trash.id, uidvalidity=1, uid=uid, flags=""))
        s.query(Location).filter(Location.folder_id == anna["folder"]).delete()
        s.commit()
        fid = trash.id
    svc = ActionService(state.config, state.factory, ImapPool(lambda c: writer), state.store)
    with tenancy.as_user(1), pytest.raises(ActionError):
        svc.trash.start(fid, 10 ** 6)
    assert len(writer.folders["Papierkorb"].messages) == 1
    with tenancy.as_user(2):
        job = svc.trash.start(fid, 10 ** 6)
        for _ in range(500):
            if not job.running:
                break
            time.sleep(0.01)
    assert (job.done, job.error) == (1, None) and writer.folders["Papierkorb"].messages == {}
    with state.factory() as s:
        assert s.get(MessageUserState, (2, anna["message"])).deleted_on_server_at is not None
        assert s.get(MessageUserState, (1, anna["message"])) is None


def test_restoring_runs_as_its_user(two):
    """Same mail in both users' mailboxes: only Anna's copy is put back, in her mailbox."""
    from fake_imap import FakeIMAP
    from mailanalyzer.actions import ActionService, ImapPool
    from mailanalyzer.models import MessageUserState
    state, anna, admin = two.app.state, two.ids[2], two.ids[1]
    asked = []
    writer = FakeIMAP(writable=True)
    svc = ActionService(state.config, state.factory, ImapPool(lambda c: asked.append(c.id) or writer), state.store)
    with state.factory() as s:
        grant(s, 1, anna["message"])
        s.add(Location(message_id=anna["message"], folder_id=admin["folder"], uidvalidity=1, uid=77, flags=""))
        for loc in s.scalars(select(Location).where(Location.message_id == anna["message"])):
            loc.removed_at = utcnow()
        for uid in (1, 2):
            s.add(MessageUserState(owner_id=uid, message_id=anna["message"], deleted_on_server_at=utcnow()))
        s.commit()
    with tenancy.as_user(2):
        job = svc.restorer.start([anna["message"]])
        for _ in range(500):
            if not job.running:
                break
            time.sleep(0.01)
        assert svc.restorer.job(job.id) is job
    assert job.done == [anna["message"]] and set(asked) == {"box2"} and len(writer.folders["INBOX"].messages) == 1
    with tenancy.as_user(1):
        assert svc.restorer.job(job.id) is None
    with state.factory() as s:
        assert s.get(MessageUserState, (2, anna["message"])).deleted_on_server_at is None
        assert s.get(MessageUserState, (1, anna["message"])).deleted_on_server_at is not None


def test_a_burst_of_wrong_passwords_is_counted_and_harms_nobody_else(two):
    """A8-01, A8-02, C8-05: thirty wrong passwords at once emptied the connection pool (500 for
    everybody) and ran past the wait per user name, which was read before any of them counted."""
    from concurrent.futures import ThreadPoolExecutor
    from mailanalyzer.web import app as webapp, authweb
    webapp._failures.clear()
    webapp._lockouts.clear()
    wrong = {"username": NAMES[2], "password": "falsch", "next": "/"}

    def guess(_n):
        c = TestClient(two.app, follow_redirects=False)      # no "with": the app is already up
        return c.post("/login/password", headers=ORIGIN, data=wrong).status_code
    with ThreadPoolExecutor(30) as pool:
        codes = list(pool.map(guess, range(30)))
    assert set(codes) <= {303, 429, 503}, codes
    # checked at all: the free tries plus those that were in the check at the same moment
    assert codes.count(303) <= webapp.USER_FREE_FAILURES + authweb.CHECKS_AT_ONCE, codes
    assert authweb._checks.acquire(blocking=False)          # every turn was given back
    authweb._checks.release()
    webapp._failures.clear()
    webapp._lockouts.clear()


def test_purge_does_not_tell_whether_somebody_else_has_the_mailbox(two):
    """C8-03: 409 "still set up" for another user's mailbox, 404 for one nobody has."""
    assert two.post("/settings/accounts/box1/purge", headers=ORIGIN, follow_redirects=False).status_code == 409
    assert two.post("/settings/accounts/box2/purge", headers=ORIGIN, follow_redirects=False).status_code == 404
    assert two.post("/settings/accounts/nobody/purge", headers=ORIGIN, follow_redirects=False).status_code == 404
