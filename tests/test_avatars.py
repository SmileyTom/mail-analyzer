"""Profile pictures: the ones that come with the app, own ones drawn anew, and who gets them."""

from __future__ import annotations

import io
import re

import pytest
from PIL import Image
from sqlalchemy import select, update

from mailanalyzer import avatars, tenancy, users
from mailanalyzer.models import AppUser, UserAvatar
from test_dav import sign_in
from test_login_risk import single  # noqa: F401
from test_multi_user import ORIGIN, PG_URL, two  # noqa: F401
from test_web_actions import web  # noqa: F401


def picture(size=(900, 600), fmt="PNG", colour=(200, 30, 30), mode="RGB", **save) -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, colour).save(out, fmt, **save)
    return out.getvalue()


def moving(frames=4, size=(120, 80), fmt="GIF") -> bytes:
    pics = [Image.new("RGB", size, (60 * i % 256, 200 - 30 * i % 256, 40)) for i in range(frames)]
    out = io.BytesIO()
    pics[0].save(out, fmt, save_all=True, append_images=pics[1:], duration=120, loop=0)
    return out.getvalue()


# ------------------------------------------------ the pictures that come along
def test_the_list_matches_the_drawings_and_the_files():
    from tools import make_avatars as drawn
    assert [(k, drawn.PICTURES[k][0], drawn.moves(k)) for k, _, _ in avatars.BUILTIN] == list(avatars.BUILTIN)
    assert {k for k, _, _ in avatars.BUILTIN} == set(drawn.PICTURES)
    on_disk = {p.name: p.read_text(encoding="utf-8") for p in avatars.STATIC_DIR.glob("*")}
    assert on_disk == drawn.files(), "run tools/make_avatars.py"


def test_the_drawings_carry_nothing_that_runs_or_loads():
    for path in avatars.STATIC_DIR.glob("*.svg"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"<script|<style|<foreignObject|<image|<use|href=|url\(|\son\w+=|style=", text), path.name
        assert ("<animate" in text) == (path.name.replace(".svg", "") in
                                        {k for k, _, m in avatars.BUILTIN if m}), path.name


def test_white_letters_read_on_every_colour():
    def lum(c: str) -> float:
        parts = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = [p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    for c in avatars.COLORS:
        assert 1.05 / (lum(c) + 0.05) >= 4.5, c
    assert len(set(avatars.COLORS)) == len(avatars.COLORS)
    assert avatars.color(3) == avatars.color(3 + len(avatars.COLORS)) != avatars.color(4)


def test_the_stylesheet_has_the_same_colours():
    css = (avatars.STATIC_DIR.parent / "app.css").read_text(encoding="utf-8")
    assert re.findall(r"^\.av-t(\d+) \{ background: (#[0-9a-f]{6}); \}$", css, re.M) == [
        (str(i), c) for i, c in enumerate(avatars.COLORS)]


def test_names_and_reasons_have_an_english_form():
    from mailanalyzer import i18n
    for text in [name for _, name, _ in avatars.BUILTIN] + list(avatars.ERRORS.values()):
        assert text in i18n.EN, text


def test_initials():
    assert avatars.initials("Anna Berg") == "AB"
    assert avatars.initials("anna.berg") == "AB"
    assert avatars.initials("tom") == "T"
    assert avatars.initials("Anna Maria von Berg") == "AM"
    assert avatars.initials("") == "?" and avatars.initials(None) == "?"


# ------------------------------------------------------------ drawing anew
def test_a_photo_becomes_three_small_webp_pictures():
    made = avatars.render(picture())
    for data, side in ((made.data, 256), (made.still, 256), (made.thumb, 96)):
        img = Image.open(io.BytesIO(data))
        assert img.format == "WEBP" and img.size == (side, side) and getattr(img, "n_frames", 1) == 1
    assert not made.animated and made.still == made.data and len(made.sha256) == 64


def test_what_a_camera_wrote_into_the_file_is_gone():
    exif = Image.Exif()
    exif[0x010F] = "Kamera-Hersteller-XYZ"
    raw = picture(fmt="JPEG", exif=exif)
    assert b"Kamera-Hersteller-XYZ" in raw
    made = avatars.render(raw)
    for data in (made.data, made.still, made.thumb):
        assert b"Kamera-Hersteller-XYZ" not in data and not Image.open(io.BytesIO(data)).getexif()


def test_transparent_becomes_white():
    made = avatars.render(picture(mode="RGBA", colour=(0, 0, 0, 0)))
    r, g, b = Image.open(io.BytesIO(made.data)).convert("RGB").getpixel((128, 128))
    assert min(r, g, b) > 245


@pytest.mark.parametrize("fmt", ["GIF", "WEBP", "PNG"])
def test_a_moving_picture_keeps_moving(fmt):
    made = avatars.render(moving(fmt=fmt))
    img = Image.open(io.BytesIO(made.data))
    assert made.animated and img.format == "WEBP" and img.n_frames == 4 and img.size == (256, 256)
    assert Image.open(io.BytesIO(made.still)).n_frames == 1 and Image.open(io.BytesIO(made.thumb)).n_frames == 1
    assert len(made.data) <= avatars.MAX_OUT


@pytest.mark.parametrize("raw, text", [
    (b"", "kein Bild"), (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "kein Bild"), (b"GIF89a" + b"\0" * 40, "kein Bild"),
    (b"x" * (avatars.MAX_BYTES + 1), "zu groß"),
])
def test_what_is_no_picture_or_too_large_is_refused(raw, text):
    with pytest.raises(avatars.AvatarError, match=text) as caught:
        avatars.render(raw)
    assert avatars.ERRORS[caught.value.code] == str(caught.value)


def test_too_many_frames_or_points_are_refused(monkeypatch):
    with pytest.raises(avatars.AvatarError, match="Einzelbilder"):
        avatars.render(moving(frames=avatars.MAX_FRAMES + 1, size=(8, 8)))
    monkeypatch.setattr(avatars, "MAX_PIXELS_FRAME", 100)
    with pytest.raises(avatars.AvatarError, match="Bildpunkte"):
        avatars.render(moving(size=(20, 20)))
    monkeypatch.setattr(avatars, "MAX_PIXELS_OTHER", 100)
    with pytest.raises(avatars.AvatarError, match="Bildpunkte"):
        avatars.render(picture(size=(20, 20)))


def test_a_moving_picture_that_stays_too_large_is_refused(monkeypatch):
    monkeypatch.setattr(avatars, "MAX_OUT", 50)
    with pytest.raises(avatars.AvatarError, match="zu aufwendig"):
        avatars.render(moving())


# ------------------------------------------------------- what a user has
def test_choosing_uploading_and_going_back(factory):
    with factory() as s:
        user = s.get(AppUser, 1)
        assert avatars.view_of(user)["kind"] == "initials"
        avatars.set_builtin(s, user, "ampel")
        s.commit()
        v = avatars.view_of(user, lambda path: "/static/" + path + "?v=1")
        assert (v["kind"], v["src"], v["still"], v["thumb"], v["animated"]) == (
            "builtin", "/static/avatars/ampel.svg?v=1", "/static/avatars/ampel.still.svg?v=1",
            "/static/avatars/ampel.still.svg?v=1", True)
        assert avatars.view(1, "x", "b:maja")["src"] == avatars.view(1, "x", "b:maja")["still"] == "/static/avatars/maja.svg"
        with pytest.raises(avatars.AvatarError):
            avatars.set_builtin(s, user, "../app.css")
        made = avatars.set_upload(s, user, picture())
        s.commit()
        assert user.avatar == "u:" + made.sha256 and s.get(UserAvatar, 1).thumb == made.thumb
        v = avatars.view_of(user)
        assert v["kind"] == "upload" and v["thumb"] == f"/avatar/u/{made.sha256}?s=thumb"
        again = avatars.set_upload(s, user, picture(colour=(10, 10, 200)))
        s.commit()
        assert again.sha256 != made.sha256 and len(s.scalars(select(UserAvatar)).all()) == 1
        assert avatars.find(s, made.sha256) is None and avatars.find(s, again.sha256) is not None
        avatars.set_builtin(s, user, "maja")           # the own picture goes
        s.commit()
        assert s.get(UserAvatar, 1) is None
        avatars.set_upload(s, user, picture())
        avatars.clear(s, user)
        s.commit()
        assert user.avatar is None and s.get(UserAvatar, 1) is None


def test_what_is_stored_wrong_shows_the_initials():
    for bad in ("b:gibt-es-nicht", "u:kurz", "x:1", "b:", ""):
        v = avatars.view(7, "Anna Berg", bad)
        assert (v["kind"], v["initials"], v["color"], v["src"]) == ("initials", "AB", avatars.color(7), "")


def test_a_removed_user_leaves_no_picture(two):  # noqa: F811
    with two.app.state.factory() as s:
        with tenancy.as_user(2):
            sha = avatars.set_upload(s, s.get(AppUser, 2), picture()).sha256
            s.commit()
        users.delete_user(s, s.get(AppUser, 2))
        s.commit()
        assert avatars.find(s, sha) is None and s.scalars(select(UserAvatar)).all() == []


# ------------------------------------------------------------- who gets it
def test_every_signed_in_user_gets_a_picture_and_nobody_else(two):  # noqa: F811
    with tenancy.as_user(1), two.app.state.factory() as s:
        sha = avatars.set_upload(s, s.get(AppUser, 1), moving()).sha256
        s.commit()
    for uid in (1, 2):                                  # the other user sees it too: it stands next to the name
        sign_in(two, uid)
        r = two.get(f"/avatar/u/{sha}")
        assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
        assert "immutable" in r.headers["cache-control"] and "private" in r.headers["cache-control"]
        assert r.headers["content-security-policy"] == "default-src 'none'"
        sizes = {part: Image.open(io.BytesIO(two.get(f"/avatar/u/{sha}?s={part}").content)) for part in ("full", "still", "thumb")}
        assert sizes["full"].n_frames == 4 and sizes["still"].n_frames == 1 and sizes["thumb"].size == (96, 96)
        assert two.get(f"/avatar/u/{sha}?s=anders").content == r.content
        assert two.get("/avatar/u/" + "0" * 64).status_code == 404
        assert two.get("/avatar/u/nicht-so").status_code == 404
    two.cookies.clear()
    r = two.get(f"/avatar/u/{sha}", follow_redirects=False)
    assert r.status_code in (303, 401) and r.content[:4] != b"RIFF"
    assert two.get("/static/avatars/maja.svg").status_code == 200       # the ones that come along are static files


def test_only_the_owner_writes_a_picture(two):  # noqa: F811
    """Postgres: the database itself keeps a user from changing somebody else's picture."""
    if not PG_URL or two.app.state.factory.kw["bind"].dialect.name != "postgresql":
        pytest.skip("needs Postgres with row security")
    with tenancy.as_user(1), two.app.state.factory() as s:
        avatars.set_upload(s, s.get(AppUser, 1), picture())
        s.commit()
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert s.scalar(select(UserAvatar.user_id)) == 1                     # read: yes
        changed = s.execute(update(UserAvatar).where(UserAvatar.user_id == 1).values(animated=True)).rowcount
        s.commit()
        assert changed == 0
        made = avatars.set_upload(s, s.get(AppUser, 2), picture(colour=(1, 2, 3)))       # the own one: yes
        s.commit()
        assert s.get(UserAvatar, 2).sha256 == made.sha256


# ------------------------------------------------------------ the profile page
def _mine(c, uid: int) -> str | None:
    with tenancy.as_user(uid), c.app.state.factory() as s:
        return s.get(AppUser, uid).avatar


def test_profile_page_chooses_uploads_and_goes_back(two):  # noqa: F811
    sign_in(two, 2)
    page = two.get("/settings/profile").text
    assert 'class="av av-t2 av-xl"' in page and ">A</span>" in page            # Anna: initials on her colour
    assert page.count('class="pf-pick') == len(avatars.BUILTIN) and "Kein Bild, meine" not in page
    assert 'class="av av-t2 av-nav"' in page and 'href="/settings/profile" class="me-link on"' in page
    r = two.post("/settings/profile/avatar", headers=ORIGIN, data={"choice": "maja-post"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/settings/profile?saved=1"
    assert _mine(two, 2) == "b:maja-post"
    page = two.get("/settings/profile?saved=1").text
    assert "Gespeichert" in page and "Kein Bild, meine" in page
    # where the picture is the subject it moves, unless the device asks for less motion; in the menu it stands still
    assert re.search(r'<picture class="av av-xl"><source media="\(prefers-reduced-motion: reduce\)" '
                     r'srcset="/static/avatars/maja-post\.still\.svg\?v=\w+"><img src="/static/avatars/maja-post\.svg\?v=', page)
    assert re.search(r'<img class="av av-nav" src="/static/avatars/maja-post\.still\.svg\?v=', page)
    assert re.search(r'value="maja-post" class="pf-pick on" aria-pressed="true"', page)
    # an own picture
    r = two.post("/settings/profile/avatar", headers=ORIGIN, files={"file": ("ich.gif", moving(), "image/gif")},
                 follow_redirects=False)
    assert r.headers["location"] == "/settings/profile?saved=1"
    sha = _mine(two, 2)[2:]
    page = two.get("/settings/profile").text
    assert f'srcset="/avatar/u/{sha}?s=still"><img src="/avatar/u/{sha}?s=full"' in page
    assert f'<img class="av av-nav" src="/avatar/u/{sha}?s=thumb"' in page and "pf-pick on" not in page
    # what is no picture changes nothing and says why
    for bad, code in ((b"<svg xmlns='http://www.w3.org/2000/svg'/>", "unreadable"), (b"x" * (avatars.MAX_BYTES + 1), "large")):
        r = two.post("/settings/profile/avatar", headers=ORIGIN, files={"file": ("x.png", bad, "image/png")}, follow_redirects=False)
        assert r.headers["location"].startswith(f"/settings/profile?error={code}") and _mine(two, 2) == "u:" + sha
    assert "Das Bild ist zu groß" in two.get("/settings/profile?error=large").text
    assert "<script>" not in two.get("/settings/profile?error=<script>").text
    r = two.post("/settings/profile/avatar", headers=ORIGIN, data={"choice": "gibt-es-nicht"}, follow_redirects=False)
    assert r.headers["location"].startswith("/settings/profile?error=unknown") and _mine(two, 2) == "u:" + sha
    two.post("/settings/profile/avatar", headers=ORIGIN, data={"choice": "none"})
    assert _mine(two, 2) is None
    with two.app.state.factory() as s:
        assert s.scalars(select(UserAvatar)).all() == []
    # the other user was never touched
    assert _mine(two, 1) is None


def test_everybody_sets_their_own_display_name(two):  # noqa: F811
    sign_in(two, 2)
    r = two.post("/settings/profile/name", headers=ORIGIN, data={"display_name": "  Anna   Berg "}, follow_redirects=False)
    assert r.headers["location"] == "/settings/profile?saved=1"
    page = two.get("/settings/profile").text
    assert 'value="Anna Berg"' in page and ">AB</span>" in page
    two.post("/settings/profile/name", headers=ORIGIN, data={"display_name": ""})
    with tenancy.as_user(2), two.app.state.factory() as s:
        me = s.get(AppUser, 2)
        assert me.display_name == "" and me.label == me.username and me.role == "user"
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert s.get(AppUser, 1).display_name != "Anna Berg"


def test_the_profile_needs_a_sign_in_and_a_request_from_the_app(two):  # noqa: F811
    sign_in(two, 1)
    assert two.post("/settings/profile/avatar", data={"choice": "maja"}, headers={"origin": "https://evil.example"}).status_code == 403
    two.cookies.clear()
    assert two.get("/settings/profile", follow_redirects=False).status_code in (303, 401)
    r = two.post("/settings/profile/avatar", headers=ORIGIN, data={"choice": "maja"}, follow_redirects=False)
    assert r.status_code in (303, 401) and _mine(two, 1) is None


def test_without_sign_in_protection_there_is_no_profile(web):  # noqa: F811
    assert web.get("/settings/profile").status_code == 404
    assert web.post("/settings/profile/avatar", headers=ORIGIN, data={"choice": "maja"}).status_code == 404
    page = web.get("/settings").text
    assert "/settings/profile" not in page


# ------------------------------------------------------------ the login page
def _own_theme(c, uid: int) -> str:
    from mailanalyzer import themes
    from mailanalyzer.settings import effective_ui, save_ui
    theme = themes.make("Meer", {"accent": "#0b5cad"}, {"accent": "#7fb8ff"})
    with tenancy.as_user(uid), c.app.state.factory() as s:
        ui = effective_ui(s, c.app.state.config)
        save_ui(s, c.app.state.config, {**ui.model_dump(), "custom_themes": [theme], "palette": "custom:" + theme["id"]})
        s.commit()
    return theme["id"]


def test_the_login_page_shows_the_picture_after_the_first_factor(two):  # noqa: F811
    from test_multi_user import NAMES, PASSWORD
    with tenancy.as_user(2), two.app.state.factory() as s:
        sha = avatars.set_upload(s, s.get(AppUser, 2), moving()).sha256
        s.commit()
    with tenancy.as_user(1), two.app.state.factory() as s:
        avatars.set_upload(s, s.get(AppUser, 1), picture())
        s.commit()
    theme = _own_theme(two, 2)
    two.cookies.clear()
    page = two.get("/login").text
    assert "login-who" not in page and "/login/avatar" not in page and "theme.css" not in page
    assert two.get("/login/avatar").status_code == 404
    assert two.get("/login/theme.css").text == ""
    # a wrong password: still nobody
    two.post("/login/password", headers=ORIGIN, data={"username": NAMES[2], "password": "falsch-falsch", "next": "/"})
    assert "login-who" not in two.get("/login").text and two.get("/login/avatar").status_code == 404
    r = two.post("/login/password", headers=ORIGIN, follow_redirects=False,
                 data={"username": NAMES[2], "password": PASSWORD[2], "next": "/"})
    assert r.status_code == 303 and "error" not in r.headers["location"]
    page = two.get("/login").text
    mark = sha[:12]
    assert '<div class="login-who"><picture class="av av-login">' in page and "<strong>Anna</strong>" in page
    assert f'srcset="/login/avatar?s=still&amp;v={mark}"><img src="/login/avatar?s=full&amp;v={mark}"' in page
    assert "Einmalcode" in page                                         # the second step is still to come
    got = two.get("/login/avatar?s=full")
    assert got.status_code == 200 and "no-store" in got.headers["cache-control"]
    with two.app.state.factory() as s:
        assert got.content == s.get(UserAvatar, 2).data                 # hers, not the admin's
    assert Image.open(io.BytesIO(two.get("/login/avatar?s=still").content)).n_frames == 1
    # her own colour theme, which the ordinary address would not hand out yet
    assert f'data-palette="custom:{theme}"' in page and re.search(r'href="/login/theme\.css\?v=\w{12}"', page)
    assert "--accent" in two.get("/login/theme.css").text
    assert two.get("/theme.css", follow_redirects=False).status_code != 200
    # nothing else opens with half a sign-in
    assert two.get(f"/avatar/u/{sha}", follow_redirects=False).status_code != 200
    assert two.get("/settings/profile", follow_redirects=False).status_code != 200
    # another browser gets nothing
    from fastapi.testclient import TestClient
    assert TestClient(two.app).get("/login/avatar").status_code == 404
    # a picture that comes with the app is a static file
    with tenancy.as_user(2), two.app.state.factory() as s:
        avatars.set_builtin(s, s.get(AppUser, 2), "ampel")
        s.commit()
    page = two.get("/login").text
    assert re.search(r'srcset="/static/avatars/ampel\.still\.svg\?v=\w+"><img src="/static/avatars/ampel\.svg\?v=', page)
    assert two.get("/login/avatar").status_code == 404
    # starting over forgets who it was
    two.post("/login/restart", headers=ORIGIN, data={"next": "/"})
    assert "login-who" not in two.get("/login").text and two.get("/login/avatar").status_code == 404


def test_one_user_alone_shows_no_picture_before_the_password(single):  # noqa: F811
    with tenancy.as_user(1), single.app.state.factory() as s:
        avatars.set_upload(s, s.get(AppUser, 1), picture())
        s.commit()
    theme = _own_theme(single, 1)
    page = single.get("/login").text
    assert "login-who" not in page and "/login/avatar" not in page
    assert single.get("/login/avatar").status_code == 404
    # the colours were there before the password all along (the page knows its only user): now the own theme too
    assert f'data-palette="custom:{theme}"' in page and "--accent" in single.get("/login/theme.css").text


def test_a_refused_sign_in_shows_no_picture(single, monkeypatch):  # noqa: F811
    from sqlalchemy import delete
    from mailanalyzer.models import AuthCredential
    from mailanalyzer.web import app as webapp
    from test_login_risk import TOR, WINDOWS, _from, _password
    with single.app.state.factory() as s:
        with tenancy.as_user(1):
            avatars.set_upload(s, s.get(AppUser, 1), picture())
            s.execute(delete(AuthCredential).where(AuthCredential.kind == "totp"))       # no further factor
        s.commit()
    _from(monkeypatch, TOR)
    single.headers["user-agent"] = WINDOWS
    wrong = single.get(_password(single, "falsch-falsch-falsch").headers["location"]).text
    webapp._failures.clear()
    refused = _password(single)                      # the right password, refused for its risk
    page = single.get(refused.headers["location"]).text
    assert page == wrong and "login-who" not in page
    assert single.get("/login/avatar").status_code == 404


def test_signing_in_again_for_something_sensitive_shows_the_picture(two):  # noqa: F811
    sign_in(two, 1)
    with tenancy.as_user(1), two.app.state.factory() as s:
        avatars.set_builtin(s, s.get(AppUser, 1), "maja")
        s.commit()
    page = two.get("/login?reauth=security&next=/settings/security").text
    assert "Erneut anmelden" in page and 'class="login-who"' in page and "/static/avatars/maja.svg" in page


# -------------------------------------------------------------------- Shuttle
def test_shuttle_shows_pictures_next_to_the_names(two):  # noqa: F811
    from test_drop import JSON, limits, upload
    limits(two)
    with two.app.state.factory() as s:
        carl, _ = users.create_user(s, "carl", "Carl")
        dora, _ = users.create_user(s, "dora", "Dora Engel")
        s.commit()
        cid, did = carl.id, dora.id
        with tenancy.as_user(2):                # each as its owner: the database lets nobody else write it
            avatars.set_builtin(s, s.get(AppUser, 2), "ampel")                 # a moving one
            s.commit()
        with tenancy.as_user(cid):
            sha = avatars.set_upload(s, s.get(AppUser, cid), moving()).sha256  # an own, moving one
            s.commit()
    upload(two, 1, [2], {"an-anna.txt": b"eins"})
    upload(two, 1, [2, cid], {"an-zwei.txt": b"zwei"})
    upload(two, 1, [2, cid, did], {"an-drei.txt": b"drei"})
    upload(two, 2, [1, cid], {"von-anna.txt": b"vier"})
    sign_in(two, 1)
    page = two.get("/shuttle").text
    ampel = r'<img class="av{}" src="/static/avatars/ampel\.still\.svg\?v=\w+" alt=""'
    own = f'<img class="av{{}}" src="/avatar/u/{sha}?s=thumb" alt=""'
    dora_initials = f'<span class="av av-t{did % len(avatars.COLORS)}{{}}" aria-hidden="true">DE</span>'

    def link(key: str) -> str:
        return re.search(rf'<a class="sh-conv[^"]*" href="/shuttle\?c={key}".*?</a>', page, re.S).group(0)
    # one person: the picture they chose, their own picture, or their initials on their colour
    assert re.search(ampel.format(""), link("2")) and "av-stack" not in link("2")
    assert own.format("") in link(str(cid)) and dora_initials.format("") in link(str(did))
    # a group: two pictures, and how many more
    pair, trio = link(f"2-{cid}"), link(f"2-{cid}-{did}")
    assert '<span class="av-stack" aria-hidden="true">' in pair and re.search(ampel.format(""), pair) and own.format("") in pair
    assert "av-more" not in pair and '<span class="av-more">+1</span>' in trio and dora_initials.format("") not in trio
    # whom to send to, and whom to mute
    assert re.search(r'<label class="sh-peer"><input type="checkbox" value="2"> ' + ampel.format(" av-s"), page)
    assert re.search(r"<li>" + ampel.format("") + r"[^>]*> <strong>Anna</strong>", page)
    # in lists nothing moves, and the old circles are gone
    assert "ampel.svg" not in page and "s=full" not in page and "sh-av" not in page
    # inside a group every transfer of the others shows who sent it; between two people that is clear anyway
    group = two.get(f"/shuttle?c=2-{cid}").text
    head = group.split('class="sh-thread-head"')[1].split("</header>")[0]
    assert "av-stack" in head and re.search(ampel.format(""), head)
    theirs = re.search(r'<article class="sh-card sh-bubble them.*?</header>', group, re.S).group(0)
    assert re.search(ampel.format(" av-s") + r'[^>]*> <strong class="sh-who">Anna</strong>', theirs)
    mine = re.search(r'<article class="sh-card sh-bubble me.*?</header>', group, re.S).group(0)
    assert 'class="av' not in mine
    single_conv = two.get("/shuttle?c=2").text.split('class="sh-msgs"')[1].split("</section>")[0]
    assert 'class="av' not in single_conv
    # the other side sees the admin's initials (nothing chosen)
    sign_in(two, 2)
    assert '<span class="av av-t1" aria-hidden="true">A</span>' in two.get("/shuttle").text
    # somebody who is no user any more keeps the name – and gets initials, not the picture they had
    with two.app.state.factory() as s:
        users.delete_user(s, s.get(AppUser, cid))
        s.commit()
    sign_in(two, 1)
    page = two.get(f"/shuttle?c=2-{cid}").text
    assert "Anna, Carl" in page and sha not in page
    assert f'<span class="av av-t{cid % len(avatars.COLORS)}" aria-hidden="true">C</span>' in page
    assert two.get(f"/avatar/u/{sha}").status_code == 404
    assert two.get("/drop/api/state", headers=JSON).status_code == 200


def test_pictures_where_users_are_listed(two):  # noqa: F811
    sign_in(two, 1)
    with tenancy.as_user(2), two.app.state.factory() as s:
        avatars.set_builtin(s, s.get(AppUser, 2), "eule")
        s.commit()
    owl = r'<img class="av av-s" src="/static/avatars/eule\.svg\?v=\w+" alt=""[^>]*> '
    users_page = two.get("/settings/users").text
    assert re.search(owl + "<strong>Anna</strong>", users_page)
    assert '<span class="av av-t1 av-s" aria-hidden="true">A</span> <strong>admin</strong>' in users_page
    assert re.search(r"<h2>" + owl + "Anna", two.get("/contacts/sharing").text)


# ------------------------------------------------------ taking it along
def test_the_picture_travels_with_the_export_and_never_overwrites(two):  # noqa: F811
    from mailanalyzer import transfer
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert "profile" not in transfer.export_data(s)                      # initials: nothing to take along
        avatars.set_builtin(s, s.get(AppUser, 1), "kaffee")
        s.commit()
        chosen = transfer.export_data(s)
        assert chosen["profile"] == {"builtin": "kaffee"}
        made = avatars.set_upload(s, s.get(AppUser, 1), moving())
        s.commit()
        own = transfer.export_data(s)
        assert set(own["profile"]) == {"picture"}
    with tenancy.as_user(2), two.app.state.factory() as s:
        anna = s.get(AppUser, 2)
        assert transfer.import_data(s, chosen)["picture"] is True and anna.avatar == "b:kaffee"
        s.commit()
        assert transfer.import_data(s, own)["picture"] is False and anna.avatar == "b:kaffee"     # she has one: it stays
        avatars.clear(s, anna)
        s.commit()
        assert transfer.import_data(s, own)["picture"] is True
        s.commit()
        row = s.get(UserAvatar, 2)
        assert anna.avatar == "u:" + row.sha256 and row.animated and Image.open(io.BytesIO(row.data)).n_frames == 4
        assert row.user_id == 2 and s.get(UserAvatar, 1).sha256 == made.sha256                    # drawn anew, as hers
        avatars.clear(s, anna)
        s.commit()
        # what is no picture, no known key or too much is left out; the rest of the import still counts
        for bad in ({"builtin": "../x"}, {"picture": "kein base64 !!"}, {"picture": "QUJD"}, {"picture": "A" * 8_000_000},
                    {"picture": 5}, "text", None, []):
            stats = transfer.import_data(s, {**chosen, "profile": bad})
            assert stats["picture"] is False and anna.avatar is None, bad
        assert transfer.import_data(s, {k: v for k, v in chosen.items() if k != "profile"})["picture"] is False


def test_the_address_book_keeps_the_picture_in_the_menu_bar(two):  # noqa: F811
    """Its own macro for a contact's photo was called `avatar` too and took the place of the
    user's picture in the menu bar, on the address book pages only."""
    sign_in(two, 2)
    assert 'class="av av-t2 av-nav"' in two.get("/contacts").text


def test_no_page_names_something_of_its_own_like_a_helper_of_every_page():
    """What a page imports or defines at its top is also seen by base.html."""
    from pathlib import Path

    from mailanalyzer.web.app import templates

    taken = set(templates.env.globals)
    folder = Path(templates.env.loader.searchpath[0])
    for page in sorted(folder.glob("*.html")):
        text = page.read_text(encoding="utf-8")
        names = set(re.findall(r"{%-?\s*macro\s+(\w+)", text))
        for line in re.findall(r"{%-?\s*from\s+\S+\s+import\s+(.*?)\s*-?%}", text):
            for part in line.replace("with context", "").split(","):
                names.add(part.split(" as ")[-1].strip())
        assert not names & taken, (page.name, sorted(names & taken))
