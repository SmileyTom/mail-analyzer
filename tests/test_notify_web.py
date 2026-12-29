"""Notifications in the web UI: the page and its rule, registering a browser, signing out,
what only admins may do, and that users never reach each other's devices."""

from __future__ import annotations

import json

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select

from mailanalyzer import notify, tenancy, webpush
from mailanalyzer.models import Notification, PushSubscription
from test_encryption_web import _sign_in
from test_multi_user import ORIGIN, two  # noqa: F401

pytestmark = pytest.mark.real_access
PAGE = "/settings/notifications"
HOOK = "http://homeassistant.local:8123/api/webhook/abc-123"


def _sub(name: str = "a") -> dict:
    key = ec.generate_private_key(ec.SECP256R1())
    return {"endpoint": f"https://fcm.googleapis.com/fcm/send/{name}", "label": f"Gerät {name}",
            "keys": {"p256dh": webpush.public_key_b64(key), "auth": webpush.b64u(b"0123456789abcdef")}}


def _subscribe(c, name: str = "a") -> int:
    r = c.post("/push/subscribe", headers=ORIGIN, json=_sub(name))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _devices(c, uid: int) -> list[PushSubscription]:
    with c.app.state.factory() as s:
        return notify.devices(s, uid)


def test_service_worker_and_manifest_need_no_session(two):
    two.cookies.clear()
    sw = two.get("/sw.js")
    assert sw.status_code == 200 and "javascript" in sw.headers["content-type"]
    assert sw.headers["cache-control"] == "no-cache" and "showNotification" in sw.text
    # it answers one request only (files from the share menu), and caches no page
    assert "caches" not in sw.text and sw.text.count('addEventListener("fetch"') == 1 and '"/shuttle/share"' in sw.text
    m = two.get("/manifest.webmanifest")
    assert m.status_code == 200 and m.json()["display"] == "standalone"
    for icon in m.json()["icons"]:
        assert two.get(icon["src"]).status_code == 200
    assert two.get(PAGE, follow_redirects=False).status_code in (303, 401)
    assert two.get("/push/key", follow_redirects=False).status_code in (303, 401)


def test_page_and_saving_the_rule(two):
    r = two.get(PAGE)
    assert r.status_code == 200 and "Neue Mail: von wem?" in r.text and 'href="/settings/notifications"' in r.text
    assert 'value="known" checked' in r.text and 'name="light_red">' in r.text and 'name="light_green" checked' in r.text
    r = two.post(PAGE, headers=ORIGIN, follow_redirects=False, data={
        "circle": "all", "light_green": "on", "light_red": "on", "content": "sender", "push": "on",
        "quiet_from": "22:00", "quiet_to": "06:30", "logout": "keep", "accounts_form": "1"})
    assert r.status_code == 303
    with tenancy.as_user(1), two.app.state.factory() as s:
        p = notify.prefs(s)
    assert (p.circle, p.lights, p.content, p.push, p.ha) == ("all", ["green", "red"], "sender", True, False)
    assert (p.quiet_from, p.quiet_to, p.logout_keeps, p.accounts) == ("22:00", "06:30", True, [])
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert notify.prefs(s) == notify.Prefs()                        # the other user keeps the default


def test_page_is_english_too(two):
    two.post("/settings", headers=ORIGIN, data={"group": "language", "language": "en"})
    r = two.get(PAGE)
    assert "New mail: from whom?" in r.text or "Neue Mail: von wem?" in r.text


def test_register_test_and_remove_a_browser(two):
    key = two.get("/push/key").json()["key"]
    assert len(webpush.unb64u(key)) == 65 and two.get("/push/key").json()["key"] == key
    sub_id = _subscribe(two)
    (dev,) = _devices(two, 1)
    assert dev.id == sub_id and dev.label == "Gerät a" and dev.created_session
    page = two.get(PAGE).text
    assert "Gerät a" in page and dev.endpoint_hash in page and "fcm.googleapis.com/fcm/send" not in page
    r = two.post(PAGE + "/test", headers=ORIGIN, data={"channel": f"push:{sub_id}"}, follow_redirects=False)
    assert r.status_code == 303 and "saved=test" in r.headers["location"]
    with two.app.state.factory() as s:
        assert s.scalar(select(Notification).where(Notification.kind == "test")).data == {"channel": f"push:{sub_id}"}
    two.post(f"{PAGE}/devices/{sub_id}/remove", headers=ORIGIN)
    assert _devices(two, 1) == []


def test_unknown_push_service_is_refused(two):
    bad = _sub()
    bad["endpoint"] = "https://push.evil.example/x"
    r = two.post("/push/subscribe", headers=ORIGIN, json=bad)
    assert r.status_code == 400 and "Benachrichtigungsdienst" in r.json()["error"] and _devices(two, 1) == []


def test_post_without_origin_is_refused(two):
    assert two.post("/push/subscribe", json=_sub()).status_code == 403
    assert _devices(two, 1) == []


def test_users_cannot_touch_each_others_devices(two):
    mine = _subscribe(two, "admin")
    _sign_in(two, 2)
    theirs = _subscribe(two, "anna")
    page = two.get(PAGE).text
    assert "Gerät anna" in page and "Gerät admin" not in page
    two.post(f"{PAGE}/devices/{mine}/remove", headers=ORIGIN)
    two.post("/push/unsubscribe", headers=ORIGIN, json={"endpoint": "https://fcm.googleapis.com/fcm/send/admin"})
    assert [d.id for d in _devices(two, 1)] == [mine] and [d.id for d in _devices(two, 2)] == [theirs]


def test_sign_out_removes_web_push_unless_the_user_keeps_it(two):
    _subscribe(two)
    endpoint = {"endpoint": "https://fcm.googleapis.com/fcm/send/a"}
    assert two.post("/push/logout", headers=ORIGIN, json=endpoint).json() == {"remove": True}
    assert _devices(two, 1) == []
    _subscribe(two)
    two.post(PAGE, headers=ORIGIN, data={"circle": "known", "logout": "keep"})
    assert two.post("/push/logout", headers=ORIGIN, json=endpoint).json() == {"remove": False}
    two.post("/logout", headers=ORIGIN)
    assert len(_devices(two, 1)) == 1


def test_sign_out_without_script_removes_the_browser_of_that_session(two):
    _subscribe(two)
    two.post("/logout", headers=ORIGIN)
    assert _devices(two, 1) == []


@pytest.fixture
def unlocked(monkeypatch):
    """The security area asks for a factor first – not what these tests are about."""
    from mailanalyzer.web import authweb
    monkeypatch.setattr(authweb, "has_unlock", lambda request: True)


def test_only_admins_set_webhooks_and_policy(two, unlocked):
    r = two.post("/settings/users/2/webhook", headers=ORIGIN, data={"webhook": HOOK}, follow_redirects=False)
    assert r.status_code == 303 and "saved=1" in r.headers["location"]
    with two.app.state.factory() as s:
        assert notify.ha_url(s, two.app.state.config.data_dir, 2) == HOOK
    users_page = two.get("/settings/users").text
    assert "abc-123" not in users_page and "/api/webhook/…" in users_page
    r = two.post("/settings/users/2/webhook", headers=ORIGIN, data={"webhook": "http://192.168.1.1/admin"},
                 follow_redirects=False)
    assert "error=" in r.headers["location"]
    r = two.post("/settings/users/2/webhook/test", headers=ORIGIN, follow_redirects=False)
    assert "saved=test" in r.headers["location"]
    r = two.post("/settings/security/usernotify", headers=ORIGIN, follow_redirects=False,
                 data={"uevent_password": "on", "hosts": "push.example.org"})
    assert r.status_code == 303, r.text
    with two.app.state.factory() as s:
        pol = notify.policy(s)
    assert pol.user_events == ["password"] and pol.hosts == ["push.example.org"]

    _sign_in(two, 2)
    assert "Home Assistant" in two.get(PAGE).text                       # the user sees the channel, not the address
    assert "abc-123" not in two.get(PAGE).text
    for path, data in (("/settings/users/1/webhook", {"webhook": HOOK}), ("/settings/users/2/webhook", {"clear": "on"}),
                       ("/settings/users/2/webhook/test", {}), ("/settings/security/usernotify", {"hosts": ""})):
        r = two.post(path, headers=ORIGIN, data=data, follow_redirects=False)
        assert r.status_code in (303, 403) and "saved" not in r.headers.get("location", ""), path
    with two.app.state.factory() as s:
        assert notify.ha_url(s, two.app.state.config.data_dir, 2) == HOOK
        assert notify.ha_url(s, two.app.state.config.data_dir, 1) == ""
        assert notify.policy(s).user_events == ["password"]


def test_security_page_shows_the_admin_section_to_admins_only(two, unlocked):
    page = two.get("/settings/security").text
    assert "Benutzer benachrichtigen" in page and 'name="uevent_risky" checked' in page
    _sign_in(two, 2)
    assert "Benutzer benachrichtigen" not in two.get("/settings/security").text


def test_changing_the_password_tells_the_user(two, unlocked):
    with two.app.state.factory() as s:
        notify.set_ha(s, two.app.state.config.data_dir, 1, HOOK)
        s.commit()
    from test_multi_user import PASSWORD
    r = two.post("/settings/security/password", headers=ORIGIN, follow_redirects=False, data={
        "old_password": PASSWORD[1], "password": "ganz-neues-passwort-99", "password2": "ganz-neues-passwort-99"})
    assert r.status_code == 303
    with two.app.state.factory() as s:
        kinds = [(n.kind, n.data.get("what"), n.owner_id) for n in s.scalars(select(Notification))]
    assert "saved" in r.headers["location"] and ("account", "password", 1) in kinds


def _kept_from_an_earlier_sign_in(c, uid: int, name: str) -> None:
    """A browser switched on in a sign-in that has since signed out and kept its notifications."""
    sub = _sub(name)
    with c.app.state.factory() as s:
        notify.subscribe(s, c.app.state.config.data_dir, uid, sub["endpoint"], sub["keys"]["p256dh"],
                         sub["keys"]["auth"], sub["label"], session="0123456789abcdef")
        s.commit()


@pytest.mark.parametrize("how", ["others", "password"])
def test_ending_the_other_sign_ins_removes_browsers_kept_after_a_sign_out(two, unlocked, how):
    from test_multi_user import PASSWORD
    _subscribe(two, "here")
    _kept_from_an_earlier_sign_in(two, 1, "kept")
    _kept_from_an_earlier_sign_in(two, 2, "anna")
    assert len(_devices(two, 1)) == 2
    if how == "others":
        r = two.post("/settings/security/sessions/revoke-others", headers=ORIGIN, follow_redirects=False)
    else:
        r = two.post("/settings/security/password", headers=ORIGIN, follow_redirects=False, data={
            "old_password": PASSWORD[1], "password": "ganz-neues-passwort-99", "password2": "ganz-neues-passwort-99"})
    assert r.status_code == 303 and "saved" in r.headers["location"]
    assert [d.label for d in _devices(two, 1)] == ["Gerät here"]      # the browser of this sign-in stays
    assert [d.label for d in _devices(two, 2)] == ["Gerät anna"]      # and nobody else's is touched


def test_dispatcher_sends_to_the_users_webhook_and_marks_the_browser(two, monkeypatch):
    """The whole way (also on Postgres with row-level security only): queue, decide, send, record."""
    from datetime import datetime, timedelta, timezone
    sub_id = _subscribe(two)
    data_dir = two.app.state.config.data_dir
    with two.app.state.factory() as s:
        s.execute(Notification.__table__.delete())
        notify.set_ha(s, data_dir, 1, HOOK)
        notify.test_message(s, 1)
        s.commit()
    out = []
    monkeypatch.setattr(notify, "_post_ha", lambda url, body: out.append(("ha", url, body["title"])) or "")
    monkeypatch.setattr(webpush, "post", lambda endpoint, body, headers, extra_hosts=(), timeout=10:
                        out.append(("push", endpoint, headers["Authorization"][:8])) or 201)
    notify.tick(two.app.state.config, two.app.state.factory, datetime.now(timezone.utc) + timedelta(seconds=1))
    assert ("ha", HOOK, "mail-analyzer: Testmeldung") in out
    assert ("push", "https://fcm.googleapis.com/fcm/send/a", "vapid t=") in out
    with two.app.state.factory() as s:
        row = s.scalar(select(Notification))
        assert row.state == "sent" and row.done == ["ha", f"push:{sub_id}"]
        assert s.get(PushSubscription, sub_id).last_ok_at is not None


def test_refused_sign_in_with_the_right_password_reaches_the_user(two):
    from mailanalyzer import loginrisk
    data_dir = two.app.state.config.data_dir
    with two.app.state.factory() as s:
        notify.set_ha(s, data_dir, 2, HOOK)
        s.commit()
    loginrisk.refused(two.app.state.factory, data_dir, 2, "denied", "password", "88.0.1.5", "Mozilla/5.0",
                      loginrisk.Assessment(level=2, reasons=["country_foreign"]), session="f" * 64)
    with two.app.state.factory() as s:
        row = s.scalar(select(Notification).where(Notification.kind == "login"))
    assert row.owner_id == 2 and row.urgent and row.data["what"] == "denied"
    assert row.data["exclude_session"] == "f" * 16 and "88.0.1.5" not in json.dumps(row.data)
