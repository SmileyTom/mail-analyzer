"""The user's own order of the mailboxes: arrows and "sort by name" in the settings. Every list
of mailboxes follows it, new ones come last, and nobody changes the order of another user."""

from __future__ import annotations

import re

import pytest

from mailanalyzer import appconfig, tenancy
from mailanalyzer.db import session_scope
from mailanalyzer.models import UserSetting
from mailanalyzer.textnorm import natural_key
from mailanalyzer.web.composeweb import identities

from test_app_accounts import FORM, client  # noqa: F401  (fixture)
from test_multi_user import _login, two  # noqa: F401  (fixture)
from test_web_actions import ORIGIN

pytestmark = pytest.mark.real_access
JSON = {**ORIGIN, "accept": "application/json"}


def _add(c, address: str, name: str = "") -> None:
    assert c.post("/settings/accounts/save", headers=ORIGIN,
                  data={**FORM, "username": address, "name": name}).status_code == 200


def _order(c) -> list[str]:
    return [a.id for a in c.app.state.config.accounts]


def _move(c, **data):
    return c.post("/settings/accounts/order", headers=JSON, data=data)


def test_natural_key():
    names = ["10 Shop", "privat", "2 Arbeit", "Ärzte", "1 Web", "Zoo", "", "2", "9" * 5000]
    assert sorted(names, key=natural_key)[:5] == ["", "1 Web", "2", "2 Arbeit", "10 Shop"]
    assert sorted(["Zoo", "Ärzte", "privat"], key=natural_key) == ["Ärzte", "privat", "Zoo"]


def test_arrows_and_new_mailboxes(client):  # noqa: F811
    _add(client, "a@web.de"); _add(client, "b@web.de")
    assert _order(client) == ["filebox", "a-web-de", "b-web-de"]        # nothing chosen: as before
    assert _move(client, up="b-web-de").json()["ok"]
    assert _order(client) == ["filebox", "b-web-de", "a-web-de"]
    _move(client, down="filebox")                                        # also one from config.yaml
    assert _order(client) == ["b-web-de", "filebox", "a-web-de"]
    assert _move(client, up="b-web-de").json()["ok"] and _move(client, down="a-web-de").json()["ok"]
    assert _order(client) == ["b-web-de", "filebox", "a-web-de"]        # the ends
    _add(client, "0@web.de")
    assert _order(client)[-1] == "0-web-de"                              # new ones last
    client.post("/settings/accounts/filebox/delete", headers=ORIGIN)
    client.post("/settings/accounts/b-web-de/delete", headers=ORIGIN)
    assert _move(client, up="0-web-de").json()["ok"]
    assert [i for i in _order(client) if i != "filebox"] == ["0-web-de", "a-web-de"]
    assert _move(client, up="gibtsnicht").status_code == 404 and _move(client).status_code == 404


def test_sort_by_name_applies_everywhere(client):  # noqa: F811
    _add(client, "a@web.de", "10 Shop"); _add(client, "b@web.de", "2 Arbeit"); _add(client, "c@web.de", "1 Web")
    r = client.post("/settings/accounts/order", headers=ORIGIN, data={"sort": "name"}, follow_redirects=False)
    assert r.status_code == 303                                          # works without JavaScript too
    want = ["c-web-de", "b-web-de", "a-web-de"]
    config = client.app.state.config
    assert _order(client)[:3] == want
    assert re.findall(r'name="up" value="([^"]+)"', client.get("/settings").text)[:3] == want
    for page in ("/mail", "/settings/notifications", "/status"):
        text = client.get(page).text
        places = [text.index(n) for n in ("1 Web", "2 Arbeit", "10 Shop")]
        assert places == sorted(places), page
    assert [i["account"] for i in identities(config.model_copy(update={
        "compose": config.compose.model_copy(update={"enabled": True})}))][:3] == want


def test_no_field_hides_the_address_of_a_form(client):  # noqa: F811
    """app.js sends autosave forms to ``form.action`` – a field of that name would replace it."""
    _add(client, "a@web.de")
    forms = re.findall(r'<form[^>]*class="autosave.*?</form>', client.get("/settings").text, re.S)
    assert any("/settings/accounts/order" in f for f in forms)
    assert not [f for f in forms if 'name="action"' in f]


@pytest.mark.parametrize("value", [None, [], {}, {"ids": None}, {"ids": "x"}, {"ids": [None, 3, {"a": 1}, "weg"]}])
def test_a_damaged_order_is_ignored(client, value):  # noqa: F811
    _add(client, "a@web.de")
    with session_scope(client.app.state.factory) as s:
        s.add(UserSetting(owner_id=1, key=appconfig.ACCOUNT_ORDER, value=value))
        appconfig.bump(s)
    client.app.state.live.refresh(force=True)
    assert [a.id for a in client.app.state.live.get().accounts] == ["filebox", "a-web-de"]


def test_every_user_has_their_own_order(two):  # noqa: F811
    with tenancy.system(), two.app.state.factory() as s:
        before = [a.id for a in two.app.state.config.all_accounts]
        assert s.get(UserSetting, (2, appconfig.ACCOUNT_ORDER)) is None
    assert _move(two, up="box2").status_code == 404                      # anna's mailbox, asked by the admin
    _login(two, 2, two.secrets[2])
    assert _move(two, sort="name").status_code == 200
    with tenancy.system(), two.app.state.factory() as s:
        assert s.get(UserSetting, (2, appconfig.ACCOUNT_ORDER)).value == {"ids": ["box2"]}
        assert s.get(UserSetting, (1, appconfig.ACCOUNT_ORDER)) is None
        assert [a.id for a in two.app.state.config.all_accounts if a.owner_id == 1] == [i for i in before if i != "box2"]
