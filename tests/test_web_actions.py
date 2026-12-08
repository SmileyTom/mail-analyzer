from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from mailanalyzer.actions import ActionService, ImapPool
from mailanalyzer.config import AccountConfig, AppConfig
from mailanalyzer.sync import AccountSyncer

from fake_imap import FakeFolder, FakeIMAP, make_raw

ORIGIN = {"origin": "http://testserver"}


@pytest.fixture
def web(tmp_path, monkeypatch, factory, store, clock):
    monkeypatch.setenv("TEST_PW", "secret")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("MA_AUTH_PASSWORD", "pw")
    rw = AccountConfig(id="test", preset="gmx", username="me@gmx.de", password_env="TEST_PW",
                       mode="read_write")
    ro = AccountConfig(id="other", preset="gmx", username="x@gmx.de", password_env="TEST_PW")
    cfg = AppConfig(data_dir=str(tmp_path), accounts=[rw, ro])
    reader = FakeIMAP()
    for name in ("Archiv", "Spam", "Papierkorb", "Projekte"):
        reader.folders[name] = FakeFolder()
    reader.add("INBOX", make_raw(1))
    reader.add("INBOX", make_raw(2))
    AccountSyncer(rw, factory, store, clock=clock).run(reader)
    other = FakeIMAP()
    other.add("INBOX", make_raw(3))
    AccountSyncer(ro, factory, store, clock=clock).run(other)
    writer = FakeIMAP(writable=True)
    writer.folders = reader.folders

    from mailanalyzer.web import app as webapp
    webapp.app.state.config = cfg
    webapp.app.state.actions = ActionService(cfg, factory, ImapPool(lambda c: writer), store)
    with TestClient(webapp.app) as c:
        c.auth = ("admin", "pw")
        c.reader = reader
        yield c
    del webapp.app.state.actions


def test_toolbar_only_for_writable_accounts(web):
    assert "Archivieren" in web.get("/messages/1/pane").text
    assert "Postfach nur lesend" in web.get("/messages/3/pane").text


def test_archive_and_undo_via_api(web):
    r = web.post("/actions", headers=ORIGIN, json={"purpose": "archive", "items": [{"message_id": 1}]})
    body = r.json()
    assert r.status_code == 200 and body["done"] == [1] and body["undoable"] and body["target"] == "Archiv"
    assert len(web.reader.folders["Archiv"].messages) == 1
    inbox = web.get("/mail?view=inbox").text
    assert "Test message 1" not in inbox and "Test message 2" in inbox
    u = web.post(f"/actions/{body['batch_id']}/undo", headers=ORIGIN).json()
    assert u["done"] == [1] and len(web.reader.folders["INBOX"].messages) == 2
    assert "Test message 1" in web.get("/mail?view=inbox").text


def test_read_only_account_refused_via_api(web):
    r = web.post("/actions", headers=ORIGIN, json={"purpose": "trash", "items": [{"message_id": 3}]}).json()
    assert r["done"] == [] and r["failed"]


def test_move_target_list_and_flags(web):
    folders = web.get("/accounts/test/folders").json()
    assert "Projekte" in folders["folders"] and folders["writable"] is True
    r = web.post("/actions", headers=ORIGIN,
                 json={"purpose": "move", "items": [{"message_id": 2}], "target": "Projekte"}).json()
    assert r["done"] == [2]
    r = web.post("/actions", headers=ORIGIN, json={"purpose": "flag", "items": [{"message_id": 2}]}).json()
    assert r["done"] == [2]
    page = web.get("/mail", params={"view": "all", "q": "is:flagged"}).text
    assert "Test message 2" in page and "Test message 1" not in page


def test_actions_require_same_origin(web):
    r = web.post("/actions", json={"purpose": "trash", "items": [{"message_id": 1}]})
    assert r.status_code == 403
    evil = {"origin": "https://evil.example"}
    assert web.post("/actions", headers=evil, json={"purpose": "trash", "items": []}).status_code == 403
    assert web.post("/settings", headers={"origin": "null"}, data={"reset": "1"}).status_code == 403
    cross = {"sec-fetch-site": "cross-site", "origin": "http://testserver"}
    assert web.post("/settings", headers=cross, data={"reset": "1"}).status_code == 403
    # Chrome form post under Referrer-Policy no-referrer: Origin null, but same-origin fetch metadata
    ok = {"sec-fetch-site": "same-origin", "origin": "null"}
    assert web.post("/settings", headers=ok, data={"reset": "1"}).status_code == 200


def test_tags_and_saved_searches(web):
    t = web.post("/messages/1/tags", headers=ORIGIN, json={"name": "Phishing Fall"}).json()
    web.post("/messages/1/tags", headers=ORIGIN, json={"name": "phishing fall"})  # same tag, no dupe
    page = web.get("/mail", params={"view": "all", "q": 'tag:"phishing fall"'}).text
    assert "Test message 1" in page and "Test message 2" not in page
    assert "Phishing Fall" in web.get("/mail?view=inbox").text  # sidebar + list chip
    web.post("/searches", headers=ORIGIN, json={"name": "Phish", "query": 'tag:"Phishing Fall"'})
    assert ">Phish<" in web.get("/mail?view=inbox").text
    web.post(f"/messages/1/tags/{t['id']}/remove", headers=ORIGIN)
    assert "Phishing Fall</span>" not in web.get("/messages/1/pane").text


def test_settings_roundtrip(web):
    r = web.post("/settings", headers=ORIGIN, data={
        "layout": "preview_below", "theme": "dark", "density": "compact", "page_size": "25",
        "list_badges": "on", "visible_tabs": ["message", "auth"]})
    assert r.status_code == 200 and "Gespeichert" in r.text
    page = web.get("/mail?view=inbox").text
    assert "layout-preview_below" in page and "density-compact" in page and "theme-dark" in page
    pane = web.get("/messages/1/pane").text
    assert "Authentifizierung" in pane and ">Route<" not in pane
    web.post("/settings", headers=ORIGIN, data={"reset": "1"})
    assert "layout-three_column" in web.get("/mail?view=inbox").text
    bad = web.post("/settings", headers=ORIGIN, data={"layout": "x", "page_size": "5"})
    assert "Nicht gespeichert" in bad.text


def test_create_missing_folder_via_api(web):
    del web.reader.folders["Archiv"]
    # the folder row still exists in the DB until the next sync; drop it there too
    from mailanalyzer.web import app as webapp
    from mailanalyzer.models import Folder, utcnow
    from sqlalchemy import update
    with webapp.app.state.actions.factory() as s:
        s.execute(update(Folder).where(Folder.name == "Archiv").values(removed_at=utcnow()))
        s.commit()
    r = web.post("/actions", headers=ORIGIN, json={"purpose": "archive", "items": [{"message_id": 1}]}).json()
    assert r["failed"][0]["code"] == "missing_folder"
    c = web.post("/accounts/test/special-folders", headers=ORIGIN, json={"purpose": "archive", "name": "Archiv neu"})
    assert c.status_code == 200 and c.json()["name"] == "Archiv neu"
    r = web.post("/actions", headers=ORIGIN, json={"purpose": "archive", "items": [{"message_id": 1}]}).json()
    assert r["done"] == [1] and r["target"] == "Archiv neu"
    bad = web.post("/accounts/other/special-folders", headers=ORIGIN, json={"purpose": "archive", "name": "X"})
    assert bad.status_code == 400


def test_list_star_clickable_only_on_writable_accounts(web):
    import re
    web.post("/actions", headers=ORIGIN, json={"purpose": "flag", "items": [{"message_id": 1}]})
    page = web.get("/mail", params={"view": "inbox"}).text
    stars = {m.group(1): m.group(2) for m in re.finditer(
        r'data-id="(\d+)" data-loc="\d*" data-account="[^"]*">.*?(<span class="star[^>]*>|<span class="date)', page, re.S)}
    assert 'class="star on"' in stars["1"] and 'role="button"' in stars["1"] and 'aria-pressed="true"' in stars["1"]
    assert 'class="star"' in stars["2"] and 'aria-pressed="false"' in stars["2"]
    assert stars["3"] == '<span class="date'  # read-only account: no clickable star
    assert 'class="badge flag"' not in page


def test_mailbox_colors(web):
    import re
    json_h = {**ORIGIN, "accept": "application/json"}
    r = web.post("/settings/accounts/test/color", headers=json_h, data={"color": "#34C759"})
    assert r.json() == {"ok": True, "error": ""}
    r = web.post("/settings/accounts/other/color", headers=json_h, data={"color": "custom", "custom": "#123abc"})
    assert r.json()["ok"]
    bad = web.post("/settings/accounts/test/color", headers=json_h, data={"color": "red;x"})
    assert bad.status_code == 400 and not bad.json()["ok"]
    for view in ("inbox", "all"):  # "all" rows carry no location: colour comes from the account
        page = web.get("/mail", params={"view": view}).text
        colors = dict(re.findall(r'data-id="(\d+)"[^>]*?data-acc-color="([^"]+)"', page))
        assert colors == {"1": "#34c759", "2": "#34c759", "3": "#123abc"}
    assert 'class="dot acc-dot" data-acc-color="#34c759"' in page
    web.post("/settings/account-colors", headers=ORIGIN, data={"action": "none"})
    assert "data-acc-color" not in web.get("/mail", params={"view": "inbox"}).text
    web.post("/settings/account-colors", headers=ORIGIN, data={"action": "auto"})
    page = web.get("/settings", params={"tab": "accounts"}).text
    assert 'value="#0a84ff" checked' in page and 'value="#34c759" checked' in page


def test_tag_color_rename_and_delete(web):
    tag = web.post("/messages/1/tags", headers=ORIGIN, json={"name": "Rechnung"}).json()
    web.post("/messages/2/tags", headers=ORIGIN, json={"name": "Bank"})
    auto = tag["color"]
    r = web.post(f"/tags/{tag['id']}", headers=ORIGIN, json={"color": "#BF5AF2"}).json()
    assert r["ok"] and r["color"] == "#bf5af2"
    assert 'data-tag-color="#bf5af2"' in web.get("/mail", params={"view": "inbox"}).text
    assert web.post(f"/tags/{tag['id']}", headers=ORIGIN, json={"color": "url(x)"}).status_code == 400
    assert web.post(f"/tags/{tag['id']}", headers=ORIGIN, json={"color": "auto"}).json()["color"] == auto
    # settings form: own colour via the "custom" choice, rename
    r = web.post(f"/tags/{tag['id']}", headers=ORIGIN, data={"name": "Rechnungen", "color": "custom", "custom": "#112233"})
    assert r.json() == {"ok": True, "id": tag["id"], "name": "Rechnungen", "color": "#112233"}
    assert web.post(f"/tags/{tag['id']}", headers=ORIGIN, json={"name": "bank"}).status_code == 400
    web.post(f"/tags/{tag['id']}/delete", headers={**ORIGIN, "accept": "application/json"})
    page = web.get("/mail", params={"view": "inbox"}).text
    assert "Rechnungen" not in page and "Bank" in page



def test_umlaut_tags_match_in_any_case(web):
    """SQLite's own lower() only folds A–Z; the app gives it one that folds "Ä" too,
    as Postgres does – otherwise "ärger" made a second tag and a repeat gave a 500."""
    tag = web.post("/messages/1/tags", headers=ORIGIN, json={"name": "Ärger"}).json()
    again = web.post("/messages/2/tags", headers=ORIGIN, json={"name": "ärger"})
    assert again.status_code == 200 and again.json()["id"] == tag["id"]
    assert web.post("/messages/2/tags", headers=ORIGIN, json={"name": "Ärger"}).json()["id"] == tag["id"]
    other = web.post("/messages/1/tags", headers=ORIGIN, json={"name": "Öl"}).json()
    r = web.post(f"/tags/{other['id']}", headers=ORIGIN, json={"name": "ÄRGER"})
    assert r.status_code == 400 and "gibt es schon" in r.json()["error"]

def test_folder_roles_icons_and_order(factory):
    from mailanalyzer.folderroles import folder_roles, sort_key
    from mailanalyzer.models import Account, Folder
    with factory() as s:
        s.add(Account(id="x", name="X", host="h", username="u"))
        names = [("INBOX", "INBOX"), ("INBOX.Projekte", None), ("Archiv", None), ("Gesendete Objekte", None),
                 ("Werbung", None), ("Zeug", "\\Trash"), ("Alt.Spam", None), ("Entwürfe", "\\Drafts"), ("Kunden", None)]
        folders = [Folder(account_id="x", name=n, special_use=su, delimiter=".") for n, su in names]
        s.add_all(folders)
        s.flush()
        roles = folder_roles(s, "x", folders)
        by = {f.name: roles.get(f.id) for f in folders}
        assert by == {"INBOX": "inbox", "INBOX.Projekte": None, "Archiv": "archive", "Gesendete Objekte": "sent",
                      "Werbung": "junk", "Zeug": "trash", "Alt.Spam": None, "Entwürfe": "drafts", "Kunden": None}
        order = [f.name for f in sorted(folders, key=lambda f: sort_key(f, roles.get(f.id)))]
        assert order == ["INBOX", "INBOX.Projekte", "Entwürfe", "Gesendete Objekte", "Archiv", "Werbung", "Zeug",
                         "Alt.Spam", "Kunden"]


def test_move_dialog_lists_roles(web):
    data = web.get("/accounts/test/folders").json()
    assert data["folders"][:4] == ["INBOX", "Archiv", "Spam", "Papierkorb"]
    assert data["roles"] == {"INBOX": "inbox", "Archiv": "archive", "Spam": "junk", "Papierkorb": "trash"}
    page = web.get("/mail", params={"view": "inbox"}).text
    assert '<use href="#fi-trash"/>' in page and 'id="fi-inbox"' in page


def test_contacts_view(web):
    import re
    assert "view=contacts" not in web.get("/mail", params={"view": "inbox"}).text   # empty address book
    r = web.post("/contacts", headers=ORIGIN, data={"name": "Zwei", "new_address": "sender2@example.org"})
    assert r.status_code == 200
    web.post("/contacts", headers=ORIGIN, data={"name": "Drei", "new_address": "sender3@example.org"})
    web.post("/actions", headers=ORIGIN, json={"purpose": "archive", "items": [{"message_id": 2}]})

    def ids(view):
        return re.findall(r'<li class="msg[^"]*"\s+data-id="(\d+)"', web.get("/mail", params={"view": view}).text)
    page = web.get("/mail", params={"view": "inbox"}).text
    assert 'href="/mail?view=contacts"' in page and '#i-person' in page
    assert ids("contacts") == ["3"]                 # message 2 now sits in the archive
    assert sorted(ids("contacts_all")) == ["2", "3"]


def test_folder_create_rename_delete(web):
    from mailanalyzer.models import Folder, Location
    reader = web.reader
    ids = {}
    with web.app.state.factory() as s:
        for f in s.query(Folder).filter_by(account_id="test"):
            ids[f.name] = f.id
    # create (top level and below a parent), refused on a read-only account
    r = web.post("/accounts/test/folders/new", headers=ORIGIN, json={"name": "Kunden"}).json()
    assert r == {"ok": True, "result": "Kunden"} and "Kunden" in reader.folders
    r = web.post("/accounts/test/folders/new", headers=ORIGIN, json={"name": "Müller GmbH", "parent_id": ids["Projekte"]})
    assert r.json()["result"] == "Projekte/Müller GmbH"
    assert web.post("/accounts/other/folders/new", headers=ORIGIN, json={"name": "x"}).status_code == 400
    assert web.post("/accounts/test/folders/new", headers=ORIGIN, json={"name": "a/b"}).status_code == 400
    page = web.get("/mail", params={"view": "inbox"}).text
    assert "Kunden" in page and "Müller GmbH" in page

    # rename: sub-folders move along, the app keeps the folder rows
    r = web.post(f"/folders/{ids['Projekte']}/rename", headers=ORIGIN, json={"name": "Aufträge"}).json()
    assert r["result"] == "Aufträge" and "Aufträge/Müller GmbH" in reader.folders and "Projekte" not in reader.folders
    with web.app.state.factory() as s:
        assert s.get(Folder, ids["Projekte"]).name == "Aufträge"
        assert s.query(Folder).filter_by(name="Aufträge/Müller GmbH").count() == 1
    # system folders are protected
    for name in ("INBOX", "Archiv", "Papierkorb"):
        assert web.post(f"/folders/{ids[name]}/rename", headers=ORIGIN, json={"name": "x"}).status_code == 400
        assert web.post(f"/folders/{ids[name]}/delete", headers=ORIGIN, json={}).status_code == 400

    # delete: not with sub-folders, not when it still holds mail – unless moved to the trash
    assert "Unterordner" in web.post(f"/folders/{ids['Projekte']}/delete", headers=ORIGIN, json={}).json()["error"]
    sub = web.app.state.factory().query(Folder).filter_by(name="Aufträge/Müller GmbH").one().id
    assert web.post(f"/folders/{sub}/delete", headers=ORIGIN, json={}).json()["ok"]
    web.post("/actions", headers=ORIGIN, json={"purpose": "move", "items": [{"message_id": 1}], "target": "Aufträge"})
    r = web.post(f"/folders/{ids['Projekte']}/delete", headers=ORIGIN, json={})
    assert r.status_code == 409 and r.json()["code"] == "not_empty" and r.json()["count"] == 1
    r = web.post(f"/folders/{ids['Projekte']}/delete", headers=ORIGIN, json={"mode": "trash"}).json()
    assert r["ok"] and r["result"]["moved"] == 1 and r["result"]["trash"] == "Papierkorb"
    assert "Aufträge" not in reader.folders and len(reader.folders["Papierkorb"].messages) == 1
    with web.app.state.factory() as s:
        assert s.get(Folder, ids["Projekte"]).removed_at is not None
        assert all(l.missing_since for l in s.query(Location).filter_by(folder_id=ids["Projekte"], removed_at=None))
    assert "Aufträge" not in web.get("/mail", params={"view": "inbox"}).text


def test_folder_errors_from_the_server_are_readable(web, monkeypatch):
    def boom(*a, **k):
        raise OSError("[Errno 8] nodename nor servname provided, or not known")
    monkeypatch.setattr(web.app.state.actions, "create_folder", boom)
    r = web.post("/accounts/test/folders/new", headers=ORIGIN, json={"name": "x"})
    assert r.status_code == 502 and r.json()["error"].startswith("Mailserver: [Errno 8]")
    import socket
    monkeypatch.setattr(web.app.state.actions, "create_folder",
                        lambda *a: (_ for _ in ()).throw(socket.gaierror(8, "nodename nor servname provided")))
    assert web.post("/accounts/test/folders/new", headers=ORIGIN, json={"name": "x"}).json()["error"] == \
        "Mailserver: [Errno 8] nodename nor servname provided"
