"""The installation's own name (Settings → Features → Name of the app)."""

from __future__ import annotations

import html
import re

import pytest
from pydantic import ValidationError

from mailanalyzer.config import SiteConfig

from test_multi_user import two  # noqa: F401  (fixture)
from test_settings_page import JSON, client  # noqa: F401  (fixture)

FEATURES = {"group": "features", "upload_enabled": "on", "undo_seconds": "10"}


def _shown(c) -> tuple[str, str, str]:
    page = c.get("/settings").text
    return (html.unescape(re.search(r'class="brand-name">([^<]*)<', page).group(1)),
            html.unescape(re.search(r"<title>([^<]*)</title>", page).group(1)),
            c.get("/manifest.webmanifest").json()["name"])


def test_name_is_shown_everywhere_and_can_be_taken_back(client):  # noqa: F811
    assert _shown(client) == ("mail-analyzer", "Einstellungen – mail-analyzer", "mail-analyzer")
    name = "post.example.org"
    assert client.post("/settings", headers=JSON, data={**FEATURES, "app_name": f"  {name} "}).json()["ok"]
    assert _shown(client) == (name, f"Einstellungen – {name}", name)
    for path in ("/mail", "/status", "/help"):
        assert f"– {name}</title>" in client.get(path).text
    # a request without the field (an older open page) leaves the name alone
    assert client.post("/settings", headers=JSON, data=FEATURES).json()["ok"]
    assert _shown(client)[0] == name
    assert client.post("/settings", headers=JSON, data={**FEATURES, "app_name": ""}).json()["ok"]
    assert _shown(client)[0] == "mail-analyzer"


def test_name_is_text_not_markup(client):  # noqa: F811
    name = "</title><b>A & B</b>"
    assert client.post("/settings", headers=JSON, data={**FEATURES, "app_name": name}).json()["ok"]
    page = client.get("/settings").text
    assert name not in page and _shown(client)[0] == name and _shown(client)[1].endswith(name)


def test_limits():
    assert SiteConfig(name="a\u202eb\n c\x00").name == "a b c"
    with pytest.raises(ValidationError, match="40 Zeichen"):
        SiteConfig(name="x" * 41)


def test_too_long_is_said(client):  # noqa: F811
    r = client.post("/settings", headers=JSON, data={**FEATURES, "app_name": "x" * 41})
    assert r.status_code == 422 and "40 Zeichen" in r.json()["error"]


@pytest.mark.real_access
def test_only_admins_name_the_app_and_all_see_it(two):  # noqa: F811
    from test_encryption_web import _sign_in
    _sign_in(two, 2)
    r = two.post("/settings", headers=JSON, data={**FEATURES, "app_name": "Annas App"}, follow_redirects=False)
    assert r.status_code == 403
    _sign_in(two, 1)
    assert two.post("/settings", headers=JSON, data={**FEATURES, "app_name": "Familie"}).json()["ok"]
    _sign_in(two, 2)
    assert _shown(two)[0] == "Familie"
    two.cookies.clear()                                         # on the sign-in page too
    assert "– Familie</title>" in two.get("/login").text
