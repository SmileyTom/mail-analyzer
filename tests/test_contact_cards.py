"""The address book as cards, what an address is called, and the logo of a mail as a photo."""

from __future__ import annotations

from sqlalchemy import select

from mailanalyzer import bimilogo, contactphoto
from mailanalyzer import contactedit as ce
from mailanalyzer.models import BimiLogo, Contact, ContactAddress, ContactPhoto, ContactPostal, utcnow
from test_contacts import ORIGIN, client, mail  # noqa: F401

LOGO = ('<svg xmlns="http://www.w3.org/2000/svg" version="1.2" baseProfile="tiny-ps" viewBox="0 0 100 100"><title>F</title>'
        '<rect width="100" height="100" fill="#0a3d91"/><circle cx="50" cy="50" r="30" fill="#ffd400"/></svg>')
TEXT_ONLY = ('<svg xmlns="http://www.w3.org/2000/svg" version="1.2" baseProfile="tiny-ps" viewBox="0 0 100 100"><title>F</title>'
             '<text x="5" y="50" font-size="20">Firma</text></svg>')


def book(client):  # noqa: F811
    with client.app.state.factory() as s:
        for c in s.scalars(select(Contact)).all():
            s.delete(c)
        s.flush()
        a = Contact(name="Anna Berg", organization="Beispiel GmbH", job_title="Einkauf", source="manual")
        s.add(a)
        a.addresses.append(ContactAddress(address="anna@firma.example", label="Büro Nord", expect_mode="manual",
                                          expect_dmarc="pass", deviation_count=0))
        a.addresses.append(ContactAddress(address="anna@privat.example", expect_mode="manual", expect_dmarc="pass",
                                          deviation_count=0))
        ce.add_phone(a, "+49 89 1234567", "mobil")
        a.postals.append(ContactPostal(street="Weg 1", postal_code="80331", city="München", position=0))
        b = Contact(name="Bernd Tal", source="manual")
        s.add(b)
        ce.add_phone(b, "030 5550123")
        s.commit()
        return a.id, b.id


def test_what_an_address_is_called_is_no_capsule(client):  # noqa: F811
    book(client)
    page = client.get("/contacts").text
    assert '<span class="ab-what">Büro Nord</span>' in page and '<span class="ab-label">Büro Nord</span>' not in page
    assert '<span class="ab-label">mobil</span>' in page          # the kind of a number stays one


def test_list_is_the_default_and_cards_are_one_click_away(client):  # noqa: F811
    a, b = book(client)
    page = client.get("/contacts").text
    assert 'data-ab-layout="list" aria-pressed="true"' in page and 'data-ab-layout="cards" aria-pressed="false"' in page
    assert "ab-cards" not in page and "s-box ab-list" in page
    assert client.post("/contacts/view", headers=ORIGIN, json={"layout": "nonsense"}).json()["layout"] == "list"
    assert client.post("/contacts/view", headers=ORIGIN, json={"layout": "cards"}).json() == {
        "ok": True, "sort": "given", "show": "given", "layout": "cards"}
    assert client.post("/contacts/view", headers=ORIGIN, json={"sort": "family"}).json()["layout"] == "cards"   # each on its own
    page = client.get("/contacts").text
    assert 'class="ab-list ab-cards' in page and 'data-ab-layout="cards" aria-pressed="true"' in page
    card = page[page.index(f'value="{a}"'):page.index(f'value="{b}"')]
    for shown in ("Anna Berg", "Beispiel GmbH · Einkauf", "+49 89 1234567", "anna@firma.example", "80331 München", "tel:+49891234567"):
        assert shown in card, shown
    for left_out in ("anna@privat.example", "Büro Nord", "DMARC", "ab-count"):       # those are for the list
        assert left_out not in card, left_out
    assert card.count(f'href="/contacts/{a}"') == 1
    # search, letters and the selection work on the same elements as in the list
    assert 'class="ab-check"' in card and "data-ab-text=" in page and 'class="ab-letter"' in page
    other = page[page.index(f'value="{b}"'):]
    assert "030 5550123" in other and "ab-card-org" not in other[:other.index("ab-none")]


def _logo(s, domain="firma.example"):
    s.add(BimiLogo(domain=domain, status="ok", source="vmc", sha256=bimilogo.sha(LOGO.encode()), svg=LOGO,
                   fetched_at=utcnow(), checked_mode="vmc"))
    s.flush()


def test_the_logo_of_a_mail_becomes_the_photo_of_the_new_contact(client, monkeypatch):  # noqa: F811
    with client.app.state.factory() as s:
        for c in s.scalars(select(Contact)).all():
            s.delete(c)
        _logo(s)
        first, second = mail(s, addr="info@firma.example", name="Firma", dkim=("firma.example",)), \
            mail(s, addr="zweite@firma.example", name="Firma Zwei", dkim=("firma.example",))
        plain = mail(s, addr="hans@ohne.example", name="Hans", dkim=("ohne.example",))
        s.commit()
        ids = first.id, second.id, plain.id
    r = client.post(f"/messages/{ids[0]}/contact", headers=ORIGIN, json={})
    assert r.status_code == 200
    cid = r.json()["contact_id"]
    with client.app.state.factory() as s:
        c = s.get(Contact, cid)
        assert c.photo_sha and s.scalar(select(ContactPhoto.contact_id).where(ContactPhoto.contact_id == cid)) == cid
        sha = c.photo_sha
    picture = client.get(f"/contacts/photo/{sha}?s=full")
    assert picture.headers["content-type"] == "image/jpeg"
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(picture.content))
    assert im.size == (512, 512) and im.getpixel((256, 256))[2] < 80 < im.getpixel((256, 256))[0]     # the yellow circle
    # an address added to a contact that exists: its photo is the user's business
    with client.app.state.factory() as s:
        contactphoto.remove(s, s.get(Contact, cid))
        s.commit()
    r = client.post(f"/messages/{ids[1]}/contact", headers=ORIGIN, json={"contact_id": cid})
    assert r.status_code == 200 and r.json()["contact_id"] == cid
    # a mail without logo: a contact without photo
    other = client.post(f"/messages/{ids[2]}/contact", headers=ORIGIN, json={}).json()["contact_id"]
    with client.app.state.factory() as s:
        assert s.get(Contact, cid).photo_sha is None and s.get(Contact, other).photo_sha is None


def test_a_logo_that_cannot_be_drawn_leaves_a_contact_without_photo(client):  # noqa: F811
    with client.app.state.factory() as s:
        c = Contact(name="Firma", source="manual")
        s.add(c)
        s.flush()
        assert contactphoto.put_logo(s, c, TEXT_ONLY) is None          # nothing but text: no fonts, an empty picture
        with_text = LOGO.replace("</svg>", '<text x="5" y="90" font-size="12">Firma</text></svg>')
        assert contactphoto.put_logo(s, c, with_text) is None           # it would lack its lettering: rather none
        assert contactphoto.put_logo(s, c, LOGO.replace("</svg>", "<path d='M0 0'/>" * 5000 + "</svg>")) is None   # too large
        flat = LOGO.replace("#ffd400", "#0a3d91")
        assert contactphoto.put_logo(s, c, flat) is None                # one colour all over
        red_green = LOGO.replace("#0a3d91", "#d00000").replace("#ffd400", "#006a00")
        assert contactphoto.put_logo(s, c, red_green) is not None       # equally bright, but two colours
        contactphoto.remove(s, c)
        assert contactphoto.put_logo(s, c, "<svg") is None
        assert contactphoto.put_logo(s, c, b"\xff\xfe") is None
        assert c.photo_sha is None
        assert contactphoto.put_logo(s, c, LOGO.encode()) is not None and c.photo_sha


def test_no_logo_where_logos_are_off_or_the_address_is_known_or_the_lookup_fails(client, monkeypatch):  # noqa: F811
    from mailanalyzer.settings import KEY, set_user_value
    with client.app.state.factory() as s:
        for c in s.scalars(select(Contact)).all():
            s.delete(c)
        _logo(s)
        ids = [mail(s, addr=f"{n}@firma.example", name=n, dkim=("firma.example",)).id for n in ("eins", "zwei", "drei")]
        known = Contact(name="Schon da", source="manual")
        s.add(known)
        known.addresses.append(ContactAddress(address="zwei@firma.example", expect_mode="learn", deviation_count=0))
        s.commit()
        kid = known.id
    assert client.post(f"/messages/{ids[1]}/contact", headers=ORIGIN, json={}).json()["contact_id"] == kid
    monkeypatch.setattr(bimilogo, "logos_for", lambda *a, **k: 1 / 0)
    broken = client.post(f"/messages/{ids[0]}/contact", headers=ORIGIN, json={})
    assert broken.status_code == 200                                   # the contact is what was asked for
    monkeypatch.undo()
    with client.app.state.factory() as s:
        set_user_value(s, KEY, {"bimi_logos": "off"})
        s.commit()
    off = client.post(f"/messages/{ids[2]}/contact", headers=ORIGIN, json={}).json()["contact_id"]
    with client.app.state.factory() as s:
        assert [s.get(Contact, i).photo_sha for i in (kid, broken.json()["contact_id"], off)] == [None, None, None]


def test_markers_on_a_card(client):  # noqa: F811
    a, b = book(client)
    from mailanalyzer import contacts as cs
    with client.app.state.factory() as s:
        cs.set_tags(s, s.get(Contact, a), ["Verein"])
        s.get(Contact, a).addresses[0].last_result = "mismatch"
        whole = Contact(name="Ganze Firma", source="manual")
        s.add(whole)
        s.flush()
        cs.add_domain(s, whole, "ganz.example")
        s.commit()
        wid = whole.id
    client.post("/contacts/view", headers=ORIGIN, json={"layout": "cards"})
    page = client.get("/contacts").text
    card = page[page.index(f'value="{a}"'):page.index(f'value="{b}"')]
    assert "Verein" in card and "zuletzt abweichend" in card and 'class="ab-row ab-card bad"' not in card
    assert "@ganz.example" in page[page.index(f'value="{wid}"'):]
