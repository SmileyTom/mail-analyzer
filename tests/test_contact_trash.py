"""Address book: the trash, several contacts at once, and the backup of the address book."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from mailanalyzer import contactedit as ce
from mailanalyzer import contactphoto, contacts as cs, contacttrash as trash, tenancy, vcard
from mailanalyzer.backup import BackupRunner, thin_out
from mailanalyzer.config import AppConfig, BackupConfig
from mailanalyzer.models import AppUser, Contact, ContactAddress, ContactPhoto, ContactTrash, Tag, utcnow
from test_contact_edit import person
from test_contact_import import picture
from test_contacts import ORIGIN, client, mail  # noqa: F401

pytestmark = pytest.mark.usefixtures("as_admin")
HAS_7Z = bool(shutil.which("7zz") or shutil.which("7z"))
PW = "test-backup-passwort-1234"


def full(s, store=None):
    """A contact with everything a contact can have."""
    if store is not None:
        mail(s, addr="anna@firma.example", store=store)
    c = person(s, "Anna Berg", "anna@firma.example", "a2@firma.example", tag=["Kunde"], notes="Notiz", domains=["firma.example"])
    cs.set_tags(s, c.addresses[0], ["Wichtig"])
    c.addresses[0].label = "Arbeit"
    for data in ({"op": "add_phone", "value": {"number": "+49 89 1234567", "label": "mobil"}},
                 {"op": "add_postal", "value": {"street": "Weg 2", "city": "Ulm", "label": "privat"}},
                 {"op": "add_url", "value": "firma.example"}, {"op": "birthday", "value": "17.05.1980"},
                 {"op": "part", "field": "family_name", "value": "Berg"}):
        ce.apply(s, c, data)
    contactphoto.put(s, c, picture())
    s.commit()
    return c


def shape(s, c) -> dict:
    s.expire_all()
    c = s.get(Contact, c.id) if not isinstance(c, int) else s.get(Contact, c)
    return {"name": c.name, "notes": c.notes, "family": c.family_name, "birthday": c.birthday, "uid": c.uid,
            "tags": sorted(t.tag.name for t in c.tags), "photo": c.photo_sha,
            "addresses": sorted((a.address, a.label, a.expect_mode, a.expect_dmarc, sorted(t.tag.name for t in a.tags))
                                for a in c.addresses),
            "domains": sorted((d.domain, d.include_sub) for d in c.domains),
            "phones": [(p.number, p.number_norm, p.label) for p in c.phones],
            "postals": [(p.street, p.city, p.label) for p in c.postals], "urls": [u.url for u in c.urls]}


def test_a_deleted_contact_comes_back_as_it_was(factory):
    with factory() as s:
        c = full(s)
        before = shape(s, c)
        row = trash.put(s, c)
        s.commit()
        assert s.scalars(select(Contact)).all() == [] and s.scalars(select(ContactAddress)).all() == []
        assert s.scalar(select(ContactPhoto)) is None and s.scalars(select(Tag.name)).all() == []     # unused tags go
        assert (row.name, row.summary, row.source) == ("Anna Berg", "anna@firma.example · +49 89 1234567", "app")
        assert trash.count(s) == 1 and trash.days_left(row) == 30
        back, left = trash.restore(s, row)
        s.commit()
        assert left == [] and shape(s, back) == before and s.scalars(select(ContactTrash)).all() == []
        assert contactphoto.get(s, s.get(Contact, back.id)) is not None


def test_what_belongs_to_somebody_else_by_now_stays_there(factory):
    with factory() as s:
        c = full(s)
        row = trash.put(s, c)
        s.commit()
        other = person(s, "Neu", "anna@firma.example", domains=["firma.example"])
        twin = Contact(name="Zwilling", source="manual", uid=row.uid)
        s.add(twin)
        s.commit()
        back, left = trash.restore(s, row)
        s.commit()
        assert left == ["anna@firma.example", "@firma.example"]
        assert [a.address for a in back.addresses] == ["a2@firma.example"] and back.domains == []
        assert back.uid != twin.uid and len(back.phones) == 1 and other.id != back.id


def test_the_trash_empties_itself_after_thirty_days(factory):
    with factory() as s:
        rows = [trash.put(s, person(s, f"P{i}", f"p{i}@example.org")) for i in range(3)]
        rows[0].deleted_at = utcnow() - timedelta(days=31)
        rows[1].deleted_at = utcnow() - timedelta(days=29, hours=23)
        s.commit()
        assert trash.days_left(rows[1]) == 1 and trash.days_left(rows[0]) == 0 and trash.count(s) == 2
        assert [r.name for r in trash.rows(s)] == ["P2", "P1"]          # looking at it removes what is over its time
        s.commit()
        with tenancy.system():
            s.add(AppUser(id=2, username="zwei", role="user", created_at=utcnow()))
            s.add(ContactTrash(owner_id=2, uid="x", name="Fremd", data={}, deleted_at=utcnow() - timedelta(days=40)))
            s.commit()
            assert trash.purge(s) == 1                                   # the worker: everybody's
            s.commit()
            assert sorted(r.name for r in s.scalars(select(ContactTrash))) == ["P1", "P2"]


# --------------------------------------------------------------------- pages
def test_delete_restore_and_empty_in_the_browser(client):
    st = client.app.state.store
    with client.app.state.factory() as s:
        c = full(s, st)
        cid, before = c.id, shape(s, c)
        person(s, "Bernd", "bernd@example.org")
        s.commit()
    page = client.get(f"/contacts/{cid}").text
    assert "Er liegt danach 30 Tage unter „Zuletzt gelöscht“" in page
    r = client.post(f"/contacts/{cid}/delete", headers=ORIGIN, follow_redirects=False)
    assert "deleted=1" in r.headers["location"] and "trashed=" in r.headers["location"]
    page = client.get(r.headers["location"]).text
    assert "Gelöscht: 1." in page and "Zuletzt gelöscht" in page and ">Anna Berg</a>" not in page
    assert client.get("/contacts.json?q=anna").json() == []              # gone from everything that reads contacts
    page = client.get("/contacts/trash").text
    assert "Anna Berg" in page and "Tage übrig: 30" in page and "anna@firma.example · +49 89 1234567" in page
    with client.app.state.factory() as s:
        tid = s.scalar(select(ContactTrash.id))
    r = client.post("/contacts/trash", headers=ORIGIN, follow_redirects=False,
                    data={"action": "restore", "id": str(tid), "back": "contact"})
    new_id = int(r.headers["location"].split("/contacts/")[1].split("?")[0])
    with client.app.state.factory() as s:
        assert shape(s, new_id) == before
    assert client.get("/contacts.json?q=anna").json()[0]["address"] == "a2@firma.example"

    # nothing chosen, and an action that does not exist
    for data in ({"action": "restore"}, {"action": "nonsense", "id": "1"}):
        assert "error=" in client.post("/contacts/trash", headers=ORIGIN, follow_redirects=False, data=data).headers["location"]
    client.post(f"/contacts/{new_id}/delete", headers=ORIGIN)
    with client.app.state.factory() as s:
        tid = s.scalar(select(ContactTrash.id))
    r = client.post("/contacts/trash", headers=ORIGIN, follow_redirects=False, data={"action": "delete", "id": str(tid)})
    assert "emptied=1" in r.headers["location"] and "Der Papierkorb ist leer." in client.get("/contacts/trash").text


def test_several_contacts_at_once(client):
    with client.app.state.factory() as s:
        ids = [person(s, f"Person {i}", f"p{i}@example.org").id for i in range(4)]
        ce.apply(s, s.get(Contact, ids[0]), {"op": "add_phone", "value": "030 1112223"})
        s.commit()
    page = client.get("/contacts").text
    assert 'class="ab-check"' in page and "data-ab-select" in page and 'action="/contacts/bulk"' in page
    chosen = [str(ids[0]), str(ids[1])]
    assert "error=" in client.post("/contacts/bulk", headers=ORIGIN, follow_redirects=False,
                                   data={"action": "delete"}).headers["location"]
    r = client.post("/contacts/bulk", headers=ORIGIN, follow_redirects=False, data={"action": "tag", "id": chosen, "tags": "Verein"})
    assert "saved=1" in r.headers["location"]
    r = client.post("/contacts/bulk", headers=ORIGIN, data={"action": "export", "id": chosen})
    cards = vcard.parse(r.text)
    assert sorted(c.shown for c in cards) == ["Person 0", "Person 1"] and r.headers["content-type"].startswith("text/vcard")
    assert [n for n, _ in next(c for c in cards if c.shown == "Person 0").phones] == ["030 1112223"]
    r = client.post("/contacts/bulk", headers=ORIGIN, follow_redirects=False, data={"action": "delete", "id": chosen + ["999999"]})
    assert "deleted=2" in r.headers["location"]
    page = client.get(r.headers["location"]).text
    assert "Gelöscht: 2." in page and 'href="/contacts/trash"' in page
    with client.app.state.factory() as s:
        assert sorted(c.name for c in s.scalars(select(Contact))) == ["Person 2", "Person 3"]
        assert sorted(t.name for t in s.scalars(select(ContactTrash))) == ["Person 0", "Person 1"]
    r = client.post("/contacts/trash", headers=ORIGIN, follow_redirects=False, data={"action": "restore_all"})
    assert "restored=2" in r.headers["location"]
    with client.app.state.factory() as s:
        back = s.scalar(select(Contact).where(Contact.name == "Person 0"))
        assert [t.tag.name for t in back.tags] == ["Verein"] and len(s.scalars(select(Contact)).all()) == 4
    for i in ids[2:]:
        client.post(f"/contacts/{i}/delete", headers=ORIGIN)
    assert "emptied=2" in client.post("/contacts/trash", headers=ORIGIN, follow_redirects=False,
                                      data={"action": "empty"}).headers["location"]


def test_a_removed_user_leaves_no_trash_behind(factory):
    from mailanalyzer import users
    from mailanalyzer.models import ContactImport, ContactPhone, Setting
    with factory() as s:
        with tenancy.system():
            user = AppUser(id=2, username="zwei", role="user", created_at=utcnow())
            s.add(user)
            s.add(Setting(key="backup:contacts:2", value={"hash": "x"}))
            s.commit()
        with tenancy.as_user(2):
            c = person(s, "Geheim von Zwei", "geheim@example.org")
            ce.add_phone(c, "030 1112223")
            keep = person(s, "Bleibt bis zum Ende", "b@example.org")
            ce.add_phone(keep, "030 4445556")
            s.add(ContactImport(filename="x.vcf", stats={}, undo={}))
            trash.put(s, c)
            s.commit()
        users.delete_user(s, user)
        s.commit()
        with tenancy.system():
            for model in (ContactTrash, Contact, ContactAddress, ContactPhone, ContactImport):
                assert s.scalars(select(model)).all() == [], model.__name__
            assert s.get(Setting, "backup:contacts:2") is None


def test_all_means_what_the_list_shows_and_limits_are_said_in_words(client):
    from mailanalyzer.web import contactsweb
    script = (contactsweb.__file__.rsplit("/", 1)[0] + "/static/app.js")
    text = open(script).read()
    # the handler for every other list must leave the address book list alone
    assert '!ev.target.closest(".ab-bulk")' in text
    many = [str(i) for i in range(1, contactsweb.MAX_BULK + 2)]
    r = client.post("/contacts/bulk", headers=ORIGIN, follow_redirects=False, data={"action": "delete", "id": many})
    assert r.status_code == 303 and "es=" in r.headers["location"]
    with client.app.state.factory() as s:
        c = person(s, "Voll", "voll@example.org", tag=[f"T{i}" for i in range(20)])
        s.commit()
        cid = c.id
    r = client.post("/contacts/bulk", headers=ORIGIN, follow_redirects=False, data={"action": "tag", "id": str(cid), "tags": "Neu"})
    assert "es=" in r.headers["location"]           # said, not dropped in silence
    # the form without scripts cannot delete a contact by the way: the last entry stays, with a message
    r = client.post("/contacts", headers=ORIGIN, follow_redirects=False, data={"id": str(cid), "name": "Voll"})
    assert "es=" in r.headers["location"]
    with client.app.state.factory() as s:
        assert [a.address for a in s.get(Contact, cid).addresses] == ["voll@example.org"]
        assert s.scalars(select(ContactTrash)).all() == []


def test_another_users_trash_is_out_of_reach(client):
    with client.app.state.factory() as s:
        with tenancy.system():
            s.add(AppUser(id=2, username="zwei", role="user", created_at=utcnow()))
            s.add(ContactTrash(id=77, owner_id=2, uid="x", name="Fremder Kontakt", data={"contact": {"name": "Fremder Kontakt"}}))
        s.commit()
    assert "Fremder Kontakt" not in client.get("/contacts/trash").text
    for action in ("restore", "delete"):
        client.post("/contacts/trash", headers=ORIGIN, data={"action": action, "id": "77"})
    client.post("/contacts/trash", headers=ORIGIN, data={"action": "empty"})
    with tenancy.system(), client.app.state.factory() as s:
        assert s.get(ContactTrash, 77) is not None and s.scalars(select(Contact)).all() == []


# -------------------------------------------------------------------- backup
def test_old_archives_of_the_address_book_thin_out(tmp_path):
    today = date(2026, 12, 25)
    days = [today - timedelta(days=n) for n in (0, 1, 29, 30, 31, 45, 60, 61, 200, 365, 366, 500)]
    for d in days:
        (tmp_path / f"{d.isoformat()}.7z").write_bytes(b"x")
    (tmp_path / "notizen.7z").write_bytes(b"x")                          # not one of ours
    assert thin_out(tmp_path, today) == 5
    left = sorted(p.name for p in tmp_path.glob("*.7z"))
    # the last 30 days; before that the last archive of each month, for a year
    assert left == ["2025-12-25.7z", "2026-06-08.7z", "2026-10-26.7z", "2026-11-25.7z", "2026-11-26.7z",
                    "2026-12-24.7z", "2026-12-25.7z", "notizen.7z"]
    # an address book nobody touched for years: the state before today's change stays
    old = tmp_path / "alt"
    old.mkdir()
    for name in ("2024-01-05.7z", "2025-10-01.7z", "2026-12-25.7z"):
        (old / name).write_bytes(b"x")
    assert thin_out(old, today) == 1 and sorted(p.name for p in old.glob("*.7z")) == ["2025-10-01.7z", "2026-12-25.7z"]


@pytest.mark.skipif(not HAS_7Z, reason="7-Zip not installed")
def test_the_address_book_goes_into_the_backup(factory, store, tmp_path, monkeypatch):
    monkeypatch.setenv("MA_BACKUP_PASSWORD", PW)
    with factory() as s:
        c = full(s)
        gone = person(s, "Gelöscht", "weg@example.org")
        trash.put(s, gone)
        with tenancy.system():
            s.add(AppUser(id=2, username="zwei", role="user", created_at=utcnow()))
            s.commit()
        with tenancy.as_user(2):
            s.add(Contact(name="Kontakt von Zwei", source="manual", owner_id=2))
        s.commit()
        uid = c.uid
    cfg = AppConfig(data_dir=str(tmp_path), backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "bk")))
    now = [datetime(2026, 6, 1, 3, 0, tzinfo=timezone.utc)]
    with tenancy.system():
        runner = BackupRunner(cfg, factory, store, clock=lambda: now[0])
        stats = runner.run()
        assert stats["written"] == 2 and stats["contacts"] == 2 and not stats["failed"]
        own = tmp_path / "bk" / "_contacts"
        other = tmp_path / "bk" / "users" / "zwei" / "_contacts"
        archive = next(own.glob("*.7z"))
        assert archive.name.startswith("2026-06-0") and len(list(other.glob("*.7z"))) == 1
        exe = shutil.which("7zz") or shutil.which("7z")
        assert subprocess.run([exe, "l", "-pwrong", str(archive)], capture_output=True).returncode != 0

        def member(path, name):
            return subprocess.run([exe, "x", f"-p{PW}", "-so", str(path), name], capture_output=True, check=True).stdout
        (card,) = vcard.parse(member(archive, "contacts.vcf"))
        assert card.uid == uid and card.photo and card.phones == [("+49 89 1234567", "mobil")] and card.postals
        data = json.loads(member(archive, "contacts.json"))
        gone = json.loads(member(archive, "trash.json"))
        assert [x["name"] for x in data["contacts"]] == ["Anna Berg"] and [x["name"] for x in gone["trash"]] == ["Gelöscht"]
        assert "trash" not in data
        assert data["contacts"][0]["addresses"][0]["expect_mode"] == "manual" and "Kontakt von Zwei" not in json.dumps(data)
        assert "Kontakt von Zwei" in member(next(other.glob("*.7z")), "contacts.vcf").decode()
        assert any("_contacts" in p.read_text() for p in (tmp_path / "bk").glob("*.txt"))
        # nothing changed: nothing written, on whatever day
        now[0] += timedelta(days=1)
        assert runner.run()["written"] == 0 and len(list(own.glob("*.7z"))) == 1
        with tenancy.as_user(1), factory() as s:
            ce.apply(s, s.scalar(select(Contact).where(Contact.uid == uid)), {"op": "notes", "value": "anders"})
            s.commit()
        stats = runner.run()
        assert stats["written"] == 1 and len(list(own.glob("*.7z"))) == 2 and len(list(other.glob("*.7z"))) == 1


def test_several_contacts_lose_a_tag_wherever_it_hangs(client):
    """"Tag entfernen" takes the tag from the contact, its addresses and its domains; other tags
    and contacts that were not selected keep theirs, and a tag nobody has any more is gone."""
    with client.app.state.factory() as s:
        a = person(s, "Anna", "anna@example.org", tag=["Verein", "Familie"])
        b = person(s, "Bernd", "bernd@example.org")
        cs.set_tags(s, b.addresses[0], ["verein"])
        cs.set_tags(s, cs.add_domain(s, b, "bernd.example"), ["Verein", "Arbeit"])
        c = person(s, "Clara", "clara@example.org", tag=["Familie"])
        d = person(s, "Dora", "dora@example.org", tag=["Verein"])
        s.commit()
        ids = [str(x.id) for x in (a, b, c)]
        other = d.id
    page = client.get("/contacts").text
    assert 'name="action" value="untag" data-no-confirm' in page
    r = client.post("/contacts/bulk", headers=ORIGIN, follow_redirects=False, data={"action": "untag", "id": ids})
    assert "error=" in r.headers["location"]                    # no name given
    r = client.post("/contacts/bulk", headers=ORIGIN, follow_redirects=False, data={"action": "untag", "id": ids, "tags": " VEREIN "})
    assert "untagged=2" in r.headers["location"]                # Clara never had it
    assert "Tag entfernt bei 2 Kontakten." in client.get(r.headers["location"]).text
    with client.app.state.factory() as s:
        def names(x):
            return sorted(t.tag.name for t in x.tags)
        a, b, c = (s.get(Contact, int(i)) for i in ids)
        assert names(a) == ["Familie"] and names(b.addresses[0]) == [] and names(b.domains[0]) == ["Arbeit"]
        assert names(c) == ["Familie"] and names(s.get(Contact, other)) == ["Verein"]
    r = client.post("/contacts/bulk", headers=ORIGIN, follow_redirects=False, data={"action": "untag", "id": ids, "tags": "Gibtsnicht"})
    assert "untagged=0" in r.headers["location"]
    assert "Keiner der ausgewählten Kontakte hat dieses Tag." in client.get(r.headers["location"]).text
    with client.app.state.factory() as s:
        assert s.scalar(select(Tag).where(Tag.name == "Gibtsnicht")) is None      # asking makes no tag
    r = client.post("/contacts/bulk", headers=ORIGIN, follow_redirects=False, data={"action": "untag", "id": [str(other)], "tags": "Verein"})
    assert "untagged=1" in r.headers["location"]
    with client.app.state.factory() as s:
        assert s.scalar(select(Tag).where(Tag.name == "Verein")) is None          # nobody has it any more
