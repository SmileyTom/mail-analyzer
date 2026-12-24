"""Links in mails: when the app asks before one opens (Settings → Links in mails)."""

from __future__ import annotations

import re
from html import unescape
from urllib.parse import quote

import pytest

from mailanalyzer import tenancy
from mailanalyzer.config import UIConfig
from mailanalyzer.db import session_scope
from mailanalyzer.models import Contact, ContactAddress, Message
from mailanalyzer.settings import KEY, effective_ui, save_ui, set_user_value
from mailanalyzer.web.sanitize import render_plain, sanitize_html

from test_simple_view import ORIGIN, PHISH, client, upload  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("as_admin")

LONG = "https://shop.example/" + "a" * 600
LINKS = {
    "ok": "https://shop.example/a?b=1&c=2", "mail": "mailto:hilfe@shop.example", "short": "https://bit.ly/abc",
    "puny": "https://xn--pple-43d.example/", "own": "http://testserver/settings",
    "relative": "/settings", "long": LONG,
}
MAIL = ("From: Shop <news@shop.example>\r\nTo: me@example.net\r\nSubject: Hallo\r\nMessage-ID: <l1@shop.example>\r\n"
        "Date: Mon, 03 Mar 2025 10:00:00 +0000\r\nMIME-Version: 1.0\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
        '<p id="top">Hallo</p><a href="#top" target="_top">hoch</a>\r\n'
        + "\r\n".join(f'<a class="k" href="{u.replace("&", "&amp;")}" target="_top">{k}</a>' for k, u in LINKS.items())
        ).encode()


def _ui(c, **values):
    with session_scope(c.app.state.factory) as s:
        save_ui(s, c.app.state.config, UIConfig(**{"view": "simple", **values}).model_dump())


def _msg(c, mid, **values):
    with session_scope(c.app.state.factory) as s:
        m = s.get(Message, mid)
        for k, v in values.items():
            setattr(m, k, v)


def _direct(c, mid) -> set[str]:
    """The links that open without a question; checks that all others lead to /go."""
    r = c.get(f"/messages/{mid}/body")
    assert "allow-popups allow-popups-to-escape-sandbox" in r.headers["content-security-policy"]
    assert '<base target="_self">' in r.text
    out = set()
    for tag, href in re.findall(r'(<a [^>]*?href="([^"]*)"[^>]*>)', r.text):
        href = unescape(href)
        if href.startswith("#"):
            assert "target" not in tag
        elif href.startswith("/go?"):
            assert "target" not in tag
        else:
            assert 'target="_blank"' in tag and 'rel="noopener noreferrer"' in tag and tag.count("target=") == 1
            out.add(next(k for k, u in LINKS.items() if u == href))
    return out


def _contact(c, **values):
    """The sender is in the address book."""
    with session_scope(c.app.state.factory) as s:
        k = Contact(name="Shop", source="manual")
        k.addresses.append(ContactAddress(address="news@shop.example", expect_mode="learn", deviation_count=0, **values))
        s.add(k)


@pytest.fixture
def mid(client):  # noqa: F811
    i = upload(client, MAIL)
    _contact(client)
    _msg(client, i, auth_dmarc="pass", contact_check="ok")
    return i


def test_asks_for_all_links_but_not_for_confirmed_contacts(client, mid):  # noqa: F811
    _ui(client)
    assert _direct(client, mid) == {"ok", "mail"}
    for state in (None, "changed", "mismatch"):          # in the address book is not enough
        _msg(client, mid, contact_check=state)
        assert _direct(client, mid) == set()
    _msg(client, mid, contact_check="ok")
    _ui(client, link_contacts_direct=False)
    assert _direct(client, mid) == set()


def test_an_address_that_joined_by_itself_has_to_be_looked_at_first(client):  # noqa: F811
    i = upload(client, MAIL)
    _contact(client, auto_added=True)
    _msg(client, i, auth_dmarc="pass", contact_check="ok")
    _ui(client)
    assert _direct(client, i) == set()


def test_only_suspicious(client, mid):  # noqa: F811
    _msg(client, mid, contact_check=None)
    _ui(client, link_confirm="suspicious", link_contacts_direct=False)
    assert _direct(client, mid) == {"ok", "mail"}
    _msg(client, mid, analysis_version=0)                # not checked yet
    assert _direct(client, mid) == set()


def test_red_light_always_asks_unless_off(client):  # noqa: F811
    red = upload(client, PHISH.replace(b"</p>", b'<a href="https://shop.example/a?b=1&amp;c=2">Info</a></p>'))
    _msg(client, red, contact_check="ok")
    for values in ({}, {"link_confirm": "suspicious"}):
        _ui(client, **values)
        assert client.get(f"/messages/{red}/body").text.count('href="/go?') == 2
    _ui(client, link_confirm="off")
    assert '/go?' not in client.get(f"/messages/{red}/body").text


def test_off_opens_everything_that_is_a_web_or_mail_address(client, mid):  # noqa: F811
    _ui(client, link_confirm="off")
    assert _direct(client, mid) == set(LINKS) - {"relative"}


def test_same_address_under_a_misleading_text(client):  # noqa: F811
    u = "https://shop.example/a"
    raw = MAIL.split(b"\r\n\r\n")[0] + (f'\r\n\r\n<a href="{u}">Info</a> <a href="{u}">www.andere-bank.de</a>').encode()
    i = upload(client, raw)
    _ui(client, link_confirm="suspicious")
    assert client.get(f"/messages/{i}/body").text.count('href="/go?') == 2
    r = client.get(f"/go?m={i}&u={quote(u, safe='')}", headers={"accept": "application/json"}).json()
    assert r["openable"] and any("andere-bank.de" in p for p in r["problems"])


def test_expert_view_links_off_by_default(client, mid):  # noqa: F811
    _ui(client, view="expert", link_confirm="off")
    r = client.get(f"/messages/{mid}/body")
    assert "allow-popups" not in r.headers["content-security-policy"] and "/go?" not in r.text
    pane = client.get(f"/messages/{mid}/pane").text
    assert "data-links-off" in pane and "allow-popups" not in pane
    _ui(client, view="expert", expert_links_off=False)
    assert _direct(client, mid) == {"ok", "mail"}
    pane = client.get(f"/messages/{mid}/pane").text
    assert "data-links-off" not in pane and "allow-popups-to-escape-sandbox" in pane


def test_decrypted_mail_asks(client, mid, monkeypatch):  # noqa: F811
    from mailanalyzer.web import e2eview
    _ui(client, link_confirm="suspicious")
    monkeypatch.setattr(e2eview, "display_raw", lambda s, r, m, raw, *a: (raw, e2eview.Opened("open", raw)))
    assert _direct(client, mid) == set()


def test_info_for_the_dialog(client, mid):  # noqa: F811
    _ui(client)

    def info(u):
        return client.get(f"/go?m={mid}&u={quote(u, safe='')}", headers={"accept": "application/json"}).json()
    assert info(LINKS["ok"]) == {"url": LINKS["ok"], "host": "shop.example", "mail": False, "problems": [], "openable": True}
    assert info(LINKS["mail"])["host"] == "hilfe@shop.example" and info(LINKS["mail"])["mail"]
    assert "xn--" in info(LINKS["puny"])["problems"][0]
    assert info(LINKS["short"])["problems"]
    assert not info(LINKS["relative"])["openable"]
    other = info("https://elsewhere.example/")            # no open redirect
    assert not other["openable"] and "steht nicht in der Mail" in other["problems"][-1]
    _ui(client, language="en")
    assert "is not in the message" in info("https://elsewhere.example/")["problems"][-1]


def test_plain_text_links():
    page = render_plain('Siehe https://a.example/x?y=1&z=2. Und https://b.example/"x', "/go?u=", lambda u: "a.example" in u)
    assert ('<a target="_blank" rel="noopener noreferrer" href="https://a.example/x?y=1&amp;z=2">'
            'https://a.example/x?y=1&amp;z=2</a>.') in page
    assert 'href="/go?u=https%3A%2F%2Fb.example%2F"' in page
    page = render_plain("Mehr: <https://a.example/x> & <b>", "/go?u=")
    assert 'Mehr: &lt;<a href="/go?u=https%3A%2F%2Fa.example%2Fx">https://a.example/x</a>&gt; &amp; &lt;b&gt;</pre>' in page


def test_nothing_but_web_and_mail_addresses_is_direct():
    html = ('<a href="javascript:alert(1)">a</a><a href="data:text/html,x">b</a><a href="//evil.example">c</a>'
            '<a href="settings">d</a><a title="x href=&quot;https://" href="https://ok.example">e</a>')
    out = sanitize_html(html, {}, "/go?u=", lambda u: True)[0]
    assert out.count('target="_blank"') == 1 and 'target="_blank" href="https://ok.example"' in out
    assert 'href="/go?u=%2F%2Fevil.example"' in out and 'href="/go?u=settings"' in out
    assert "javascript:" not in out and "data:" not in out


@pytest.mark.parametrize("old, new", [(True, "all"), (False, "suspicious")])
def test_setting_of_older_versions(client, old, new):  # noqa: F811
    assert UIConfig(simple_link_confirm=old).link_confirm == new
    with session_scope(client.app.state.factory) as s:
        set_user_value(s, KEY, {"view": "simple", "simple_link_confirm": old})
    with session_scope(client.app.state.factory) as s:
        ui = effective_ui(s, client.app.state.config)
        assert ui.view == "simple" and ui.link_confirm == new and ui.link_contacts_direct and ui.expert_links_off


def test_settings_form(client):  # noqa: F811
    client.post("/settings", headers=ORIGIN, data={"group": "view", "view": "simple", "link_confirm": "suspicious",
                                                   "expert_links_off": "on"})
    with tenancy.as_user(1), session_scope(client.app.state.factory) as s:
        ui = effective_ui(s, client.app.state.config)
    assert ui.link_confirm == "suspicious" and not ui.link_contacts_direct and ui.expert_links_off
    page = client.get("/settings?tab=display").text
    assert 'id="links"' in page and '<option value="suspicious" selected>' in page
    r = client.post("/settings", headers={**ORIGIN, "accept": "application/json"}, data={"group": "view", "link_confirm": "x"})
    assert not r.json().get("ok")
