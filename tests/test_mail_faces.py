"""The picture of a contact next to their mail: where a logo would stand, and only there."""

from __future__ import annotations

from mailanalyzer import contactphoto, tenancy
from mailanalyzer.models import Contact, ContactAddress
from test_contact_photo_web import picture
from test_compose import ORIGIN, web  # noqa: F401
from test_contacts import mail


def contact(s, name, *addresses, photo=True):
    c = Contact(name=name, source="manual")
    s.add(c)
    for a in addresses:
        c.addresses.append(ContactAddress(address=a, expect_mode="learn", deviation_count=0))
    s.flush()
    if photo:
        contactphoto.put(s, c, picture())
    s.flush()
    return c


def test_only_for_confirmed_mail_of_the_very_address(factory):
    with tenancy.as_user(tenancy.ADMIN_ID), factory() as s:
        anna = contact(s, "Anna Berg", "anna@example.org")
        contact(s, "Ohne Bild", "ohne@example.org", photo=False)
        good = mail(s)
        forged = mail(s, dmarc="fail", dkim=())                       # the address is hers, the mail is not
        late = mail(s, late=True)                                     # checked days after it came: not red
        late_fail = mail(s, late=True, dmarc="fail", dkim=())         # ... and failing within a month: red
        late_red = mail(s, late=True)
        late_red.content_risk = "high"
        late_changed = mail(s, late=True)
        late_changed.contact_check = "changed"
        late_upload = mail(s, late=True, source="upload")
        uploaded = mail(s, source="upload")
        colleague = mail(s, addr="bernd@example.org", name="Bernd")  # same domain, not her address
        plain = mail(s, addr="ohne@example.org", name="Ohne Bild")
        faces = contactphoto.faces_for(s, [good, forged, late, late_fail, late_red, late_changed, late_upload, uploaded,
                                           colleague, plain, None])
        assert set(faces) == {good.id, late.id}
        assert contactphoto.faces_for(s, [late], red={late.id}) == {}
        f = faces[good.id]
        assert (f.contact_id, f.sha, f.name, f.to) == (anna.id, anna.photo_sha, "Anna Berg", False)
        assert contactphoto.faces_for(s, [good], red={good.id}) == {}       # a look-alike sender
        good.contact_check = "mismatch"                                      # not confirmed as her mail usually is
        assert contactphoto.faces_for(s, [good]) == {}


def test_a_mail_of_ones_own_shows_whom_it_went_to(factory):
    with factory() as s:
        anna = contact(s, "Anna Berg", "anna@example.org")
        contact(s, "Bernd", "bernd@example.org")
        one, two, none = (mail(s, addr="ich@example.net", name="Ich", dmarc="fail", dkim=()) for _ in range(3))
        for m, to in ((one, "Anna Berg <Anna@Example.org>"), (two, "anna@example.org, bernd@example.org"), (none, None)):
            m.own_sent, m.to_addrs = True, to
        faces = contactphoto.faces_for(s, [one, two, none])
        assert set(faces) == {one.id} and faces[one.id].to and faces[one.id].contact_id == anna.id
        assert contactphoto.faces_for(s, [one, two, none], sent=False) == {}    # the list names the sender


def test_in_list_and_pane_and_the_switches(factory, store, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from mailanalyzer.config import AppConfig
    from mailanalyzer.settings import KEY, set_user_value
    cfg = AppConfig(data_dir=str(tmp_path))
    with factory() as s:
        anna = contact(s, "Anna Berg", "anna@example.org")
        good = mail(s, store=store)
        forged = mail(s, dmarc="fail", dkim=(), store=store)
        own = mail(s, addr="ich@example.net", name="Ich", store=store)
        own.own_sent, own.to_addrs = True, "anna@example.org"
        s.commit()
        gid, fid, oid, cid, sha = good.id, forged.id, own.id, anna.id, anna.photo_sha
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = cfg
    src = f'src="/contacts/photo/{sha}"'
    with TestClient(webapp.app) as c:
        pane = c.get(f"/messages/{gid}/pane").text
        assert src in pane and f'data-peek="{cid}"' in pane and f'href="/contacts/{cid}"' in pane
        assert src not in c.get(f"/messages/{fid}/pane").text
        assert src in c.get(f"/messages/{oid}/pane").text              # next to "An:"
        page = c.get("/mail?view=all").text
        assert page.count(src) == 1                                     # the confirmed mail, not the forged or one's own
        with c.app.state.factory() as s:
            set_user_value(s, KEY, {"contact_photos_in_list": False})
            s.commit()
        assert src not in c.get("/mail?view=all").text and src in c.get(f"/messages/{gid}/pane").text
        with c.app.state.factory() as s:
            set_user_value(s, KEY, {"contact_photos": False, "contact_photos_in_list": True})
            s.commit()
        assert src not in c.get("/mail?view=all").text and src not in c.get(f"/messages/{gid}/pane").text


def test_where_a_mail_is_written(web):
    """Suggestions, the address book and the card of a recipient carry the contact's picture."""
    with web.factory() as s:
        anna = contact(s, "Anna Berg", "anna@example.org")
        contact(s, "Ohne Bild", "ohne@example.org", photo=False)
        s.commit()
        sha = anna.photo_sha
    sugg = {x["address"]: x for x in web.get("/compose-contacts?q=example.org").json()["suggestions"]}
    assert sugg["anna@example.org"]["photo"] == sha and sugg["ohne@example.org"]["photo"] == ""
    book = {x["address"]: x["photo"] for x in web.get("/contacts.json?q=example.org").json()}
    assert book == {"anna@example.org": sha, "ohne@example.org": ""}
    asked = ["Anna <Anna@Example.org>", "ohne@example.org", "fremd@example.net", "kaputt"]
    rows = web.post("/compose-check", headers=ORIGIN, json={"addresses": asked}).json()["addresses"]
    assert [r["photo"] for r in rows] == [sha, "", "", ""]
    assert web.get(f"/contacts/photo/{sha}").headers["content-type"] == "image/jpeg"
