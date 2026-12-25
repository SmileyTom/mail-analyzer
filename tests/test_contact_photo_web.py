"""Address book: a photo for a contact, put there and removed in the app."""

from __future__ import annotations

import io

from PIL import Image
from sqlalchemy import select

from mailanalyzer import sharing, tenancy
from mailanalyzer.models import Contact, ContactPhoto
from test_dav import sign_in
from test_multi_user import ORIGIN, two  # noqa: F401


def picture(size=(900, 600), fmt="PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(out, fmt)
    return out.getvalue()


def test_upload_replace_and_remove(two):  # noqa: F811
    sign_in(two, 1)
    with tenancy.as_user(1), two.app.state.factory() as s:
        c = Contact(name="Mit Bild", source="manual")
        s.add(c)
        s.commit()
        cid = c.id
    page = two.get(f"/contacts/{cid}").text
    assert "Foto hinzufügen" in page and "Foto entfernen" not in page
    r = two.post(f"/contacts/{cid}/photo", headers=ORIGIN, files={"file": ("bild.png", picture(), "image/png")},
                 follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/contacts/{cid}?saved=1"
    with tenancy.as_user(1), two.app.state.factory() as s:
        row = s.scalar(select(ContactPhoto).where(ContactPhoto.contact_id == cid))
        first = s.get(Contact, cid).photo_sha
        assert row.sha256 == first and row.data[:2] == b"\xff\xd8"           # drawn anew as JPEG
        assert Image.open(io.BytesIO(row.data)).size == (512, 341) and Image.open(io.BytesIO(row.thumb)).size == (96, 96)
    page = two.get(f"/contacts/{cid}").text
    assert f"/contacts/photo/{first}" in page and "Foto ändern" in page and "Foto entfernen" in page
    assert two.get(f"/contacts/photo/{first}").headers["content-type"] == "image/jpeg"
    # what is no picture changes nothing
    for bad in (b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"", b"x" * 5_000_001):
        r = two.post(f"/contacts/{cid}/photo", headers=ORIGIN, files={"file": ("x.png", bad, "image/png")}, follow_redirects=False)
        assert r.status_code in (303, 400, 422) and "saved" not in r.headers.get("location", "")
    assert "kann die App nicht lesen" in two.get(f"/contacts/{cid}?photo=bad").text
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert s.get(Contact, cid).photo_sha == first
    two.post(f"/contacts/{cid}/photo", headers=ORIGIN, files={"file": ("b.jpg", picture((300, 300), "JPEG"), "image/jpeg")})
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert s.get(Contact, cid).photo_sha != first
        assert len(s.scalars(select(ContactPhoto).where(ContactPhoto.contact_id == cid)).all()) == 1
    # not somebody else's contact
    sign_in(two, 2)
    assert two.post(f"/contacts/{cid}/photo", headers=ORIGIN, files={"file": ("b.png", picture(), "image/png")}).status_code == 404
    assert two.post(f"/contacts/{cid}/photo/remove", headers=ORIGIN).status_code == 404
    sign_in(two, 1)
    two.post(f"/contacts/{cid}/photo/remove", headers=ORIGIN)
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert s.get(Contact, cid).photo_sha is None and s.scalar(select(ContactPhoto).where(ContactPhoto.contact_id == cid)) is None


def test_a_shared_photo_follows_and_a_reader_cannot_change_it(two):  # noqa: F811
    with tenancy.as_user(1), two.app.state.factory() as s:
        for row in s.scalars(select(Contact)).all():
            s.delete(row)
        sharing.ask(s, 2)
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        sharing.accept(s, 1)
        s.commit()
    with tenancy.as_user(1), two.app.state.factory() as s:
        c = Contact(name="Geteilt", source="manual")
        s.add(c)
        s.flush()
        sharing.share(s, 2, c, "read")
        s.commit()
        cid = c.id
    sign_in(two, 1)
    two.post(f"/contacts/{cid}/photo", headers=ORIGIN, files={"file": ("bild.png", picture(), "image/png")})
    with tenancy.as_user(1), two.app.state.factory() as s:
        sha = s.get(Contact, cid).photo_sha
    with tenancy.as_user(2), two.app.state.factory() as s:
        copy = s.scalar(select(Contact).where(Contact.name == "Geteilt"))
        assert copy.photo_sha == sha and sha
        copy_id = copy.id
    sign_in(two, 2)
    assert two.get(f"/contacts/photo/{sha}").status_code == 200
    assert "Foto ändern" not in two.get(f"/contacts/{copy_id}").text
    r = two.post(f"/contacts/{copy_id}/photo/remove", headers=ORIGIN, follow_redirects=False)
    assert "es=" in r.headers["location"]
    r = two.post(f"/contacts/{copy_id}/photo", headers=ORIGIN, files={"file": ("b.png", picture((50, 50)), "image/png")}, follow_redirects=False)
    assert "es=" in r.headers["location"]
    for uid in (1, 2):
        with tenancy.as_user(uid), two.app.state.factory() as s:
            assert s.scalar(select(Contact.photo_sha).where(Contact.name == "Geteilt")) == sha
    sign_in(two, 1)
    two.post(f"/contacts/{cid}/photo/remove", headers=ORIGIN)
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert s.scalar(select(Contact.photo_sha).where(Contact.name == "Geteilt")) is None
