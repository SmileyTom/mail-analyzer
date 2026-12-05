"""Who may send without encryption (review 7, part A): the admin decides whether
a single mail may go out unencrypted although every recipient has a key, and
whether users may switch automatic encryption off for an own sender address.
Enforced by the server, not only hidden in the page."""

from __future__ import annotations

from email import message_from_bytes, policy

import pytest

from mailanalyzer import cryptosend, keystore, tenancy
from test_e2e_send import _crypto, _draft, _sent, send  # noqa: F401
from test_encryption_web import PAGE, _enable, _post, _security_unlocked  # noqa: F401
from test_multi_user import ORIGIN, two  # noqa: F401

pytestmark = pytest.mark.real_access


def _type(c, outgoing_id: int) -> str:
    return message_from_bytes(_sent(c, outgoing_id), policy=policy.default).get_content_type()


def _send(c, draft_id: int, fields: dict) -> str:
    r = c.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields)
    assert r.status_code == 200, r.text
    return _type(c, r.json()["outgoing_id"])


def _auto(c, *on: str, json: bool = True):
    data = {"address": ["box1@example.org"], "auto": list(on)}
    headers = {**ORIGIN, "Accept": "application/json"} if json else ORIGIN
    return c.post(PAGE + "/auto", headers=headers, data=data, follow_redirects=False)


def test_plain_per_mail_is_allowed_by_default(send):
    c = send
    draft_id, fields = _draft(c)
    j = _crypto(c, draft_id, {**fields, "crypto": "off"})
    assert j["action"] == "plain" and j["possible"] and j["may_plain"] and not j["enforced"]
    assert _send(c, draft_id, {**fields, "crypto": "off"}) == "text/plain"


def test_admin_forbids_plain_when_every_key_is_known(send):
    c = send
    _enable(c, allow_plain_per_mail="", allow_plain_per_mailbox="on")
    draft_id, fields = _draft(c)
    for mode in ("off", "sign"):
        j = _crypto(c, draft_id, {**fields, "crypto": mode})
        assert j["action"] == "encrypt" and j["enforced"] and not j["may_plain"]
        assert j["reason"] == cryptosend.NOT_ALLOWED
    assert _send(c, draft_id, {**fields, "crypto": "off"}) == "multipart/encrypted"   # the server decides
    # a recipient without a key: nothing to enforce – "off" and "sign only" still work
    draft_id, fields = _draft(c, to="fremd@example.net")
    assert _crypto(c, draft_id, {**fields, "crypto": "off"})["action"] == "plain"
    assert _crypto(c, draft_id, {**fields, "crypto": "sign"})["action"] == "sign"
    # a Bcc keeps automatic encryption off, so it is not enforced either
    draft_id, fields = _draft(c, bcc="box2@example.org", to="box1@example.org")
    assert _crypto(c, draft_id, {**fields, "crypto": "off"})["action"] == "plain"


def test_switch_automatic_encryption_off_for_an_address(send):
    c = send
    page = c.get(PAGE).text
    assert "Automatisch verschlüsseln je Absenderadresse" in page and 'name="auto" value="box1@example.org"' in page
    r = _auto(c)                                                    # box1 switched off
    assert r.status_code == 200 and r.json() == {"ok": True}
    with c.app.state.factory() as s:
        assert keystore.user_prefs(s, 1)["no_auto"] == ["box1@example.org"]
        assert keystore.user_prefs(s, 2)["no_auto"] == []           # only the own choice
    draft_id, fields = _draft(c)
    j = _crypto(c, draft_id, fields)
    assert j["action"] == "plain" and j["possible"] and j["reason"] == cryptosend.AUTO_OFF
    assert _send(c, draft_id, fields) == "text/plain"
    draft_id, fields = _draft(c)                                    # one mail encrypted on purpose
    assert _send(c, draft_id, {**fields, "crypto": "encrypt"}) == "multipart/encrypted"
    # the admin takes the permission back: the saved exception stays but does not count
    _enable(c, allow_plain_per_mailbox="")
    draft_id, fields = _draft(c)
    assert _crypto(c, draft_id, fields)["action"] == "encrypt"
    page = c.get(PAGE).text
    assert "Ausnahmen erlaubt der Admin zurzeit nicht" in page
    r = _auto(c, "box1@example.org")                               # switching it on again is fine
    assert r.status_code == 200
    r = _auto(c)                                                    # a new exception is refused
    assert r.status_code == 400 and "Admin" in r.json()["error"]
    with c.app.state.factory() as s:
        assert keystore.user_prefs(s, 1)["no_auto"] == []


def test_only_own_addresses_and_no_page_in_simple_view(send):
    c = send
    r = c.post(PAGE + "/auto", headers={**ORIGIN, "Accept": "application/json"},
               data={"address": ["box2@example.org", "fremd@example.net"], "auto": []})
    assert r.status_code == 200
    with c.app.state.factory() as s:
        assert keystore.user_prefs(s, 1)["no_auto"] == []           # not the own addresses: ignored
    r = _auto(c, json=False)
    assert r.status_code == 303 and r.headers["location"].endswith("saved=1#auto")
    with c.app.state.factory() as s:
        with tenancy.as_user(1):
            from mailanalyzer.settings import set_user_value
            set_user_value(s, "ui", {"view": "simple"})
            s.commit()
    assert 'id="auto"' not in c.get(PAGE).text


def test_policy_switches_are_saved(send):
    c = send
    _enable(c, keyserver="on", allow_secret_export="")
    with c.app.state.factory() as s:
        p = keystore.load_policy(s)
    assert p.keyserver and not p.allow_secret_export and p.allow_plain_per_mail and p.allow_plain_per_mailbox
    page = c.get(PAGE).text
    for name in ("allow_plain_per_mail", "allow_plain_per_mailbox", "keyserver", "allow_secret_export"):
        assert f'name="{name}"' in page
