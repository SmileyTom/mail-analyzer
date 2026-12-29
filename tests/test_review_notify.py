"""Final review of the notifications (1.9.0): the app's address in messages is set by admins
only, ending sessions also ends the web push switched on in them, what a browser wrote never
reaches a notification, the push service sees no mailbox name, grey says so."""

from __future__ import annotations

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select

from mailanalyzer import auth, loginrisk, notify, tenancy, webpush
from mailanalyzer.models import Notification, utcnow
from test_encryption_web import _sign_in
from test_multi_user import ORIGIN, PASSWORD, two  # noqa: F401

pytestmark = pytest.mark.real_access
PAGE = "/settings/notifications"
EVIL = {"host": "evil.example", "origin": "http://evil.example"}


@pytest.fixture
def unlocked(monkeypatch):
    from mailanalyzer.web import authweb
    monkeypatch.setattr(authweb, "has_unlock", lambda request: True)


def _sub(name: str) -> dict:
    key = ec.generate_private_key(ec.SECP256R1())
    return {"endpoint": f"https://fcm.googleapis.com/fcm/send/{name}", "label": f"Gerät {name}",
            "keys": {"p256dh": webpush.public_key_b64(key), "auth": webpush.b64u(b"0123456789abcdef")}}


def _link_base(c) -> str:
    with c.app.state.factory() as s:
        return notify.policy(s).link_base


def _other_session(c, uid: int) -> str:
    """Another active sign-in of the user (another browser)."""
    with c.app.state.factory() as s, tenancy.system():
        _, row = auth.new_session(s, "203.0.113.9", "Mozilla/5.0")
        row.owner_id, row.auth_at = uid, utcnow()
        s.commit()
        return row.id


def _device_in(c, uid: int, session: str, name: str) -> int:
    key = ec.generate_private_key(ec.SECP256R1())
    with c.app.state.factory() as s:
        sub = notify.subscribe(s, c.app.state.config.data_dir, uid, f"https://fcm.googleapis.com/fcm/send/{name}",
                               webpush.public_key_b64(key), webpush.b64u(b"0123456789abcdef"), name, session[:16])
        s.commit()
        return sub.id


def _device_ids(c, uid: int) -> list[int]:
    with c.app.state.factory() as s:
        return [d.id for d in notify.devices(s, uid)]


# ------------------------------------------------------------------ the app's address
def test_only_an_admin_sets_the_address_in_messages(two):
    _sign_in(two, 2)
    assert two.post("/push/subscribe", headers=EVIL, json=_sub("anna")).status_code == 200
    assert two.post(PAGE, headers=EVIL, data={"circle": "known"}, follow_redirects=False).status_code == 303
    assert _link_base(two) == ""                      # a user's request names no address for everybody
    _sign_in(two, 1)
    assert two.post("/push/subscribe", headers=ORIGIN, json=_sub("admin")).status_code == 200
    assert _link_base(two) == "http://testserver"


# ------------------------------------------------------------------ ending sessions ends their web push
def test_ending_other_sessions_ends_their_devices(two, unlocked):
    current = two.post("/push/subscribe", headers=ORIGIN, json=_sub("here")).json()["id"]
    thief = _device_in(two, 1, _other_session(two, 1), "thief")
    older = _device_in(two, 1, "", "older")                      # of no session that could be ended
    r = two.post("/settings/security/sessions/revoke-others", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303
    # only the browser of the sign-in that stays is left (review 8, A8-06)
    assert _device_ids(two, 1) == [current] and thief != current and older != current


def test_ending_one_session_ends_its_device(two, unlocked):
    other = _other_session(two, 1)
    thief = _device_in(two, 1, other, "thief")
    mine = two.post("/push/subscribe", headers=ORIGIN, json=_sub("here")).json()["id"]
    r = two.post(f"/settings/security/sessions/{other}/revoke", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303
    assert _device_ids(two, 1) == [mine] and thief != mine


def test_a_new_password_ends_the_devices_of_the_other_sessions(two, unlocked):
    thief = _device_in(two, 1, _other_session(two, 1), "thief")
    r = two.post("/settings/security/password", headers=ORIGIN, follow_redirects=False, data={
        "old_password": PASSWORD[1], "password": "ganz-neues-passwort-99", "password2": "ganz-neues-passwort-99"})
    assert r.status_code == 303 and "saved" in r.headers["location"]
    assert thief not in _device_ids(two, 1)


def test_that_was_not_me_ends_the_device_of_that_sign_in(two):
    other = _other_session(two, 2)
    thief = _device_in(two, 2, other, "thief")
    own = _device_in(two, 2, "b" * 64, "own")
    with two.app.state.factory() as s, tenancy.system():
        assert loginrisk.end_login_sessions(s, 2, other[:16]) == 1
        s.commit()
    assert _device_ids(two, 2) == [own] and thief != own


def test_other_users_devices_stay(two, unlocked):
    theirs = _device_in(two, 2, _other_session(two, 2), "anna")
    two.post("/settings/security/sessions/revoke-others", headers=ORIGIN)
    assert _device_ids(two, 2) == [theirs]


# ------------------------------------------------------------------ what a notification says
class _Event:
    def __init__(self, device: str):
        self.owner_id, self.outcome, self.session = 1, "allowed_risky", "s" * 16
        self.country, self.net, self.device = "ES", "isp", device


@pytest.mark.parametrize("device, shown", [("iPhone/Safari", "iPhone/Safari"),
                                           ("Wartung durch Admin. Ignorieren", "")])
def test_sign_in_message_names_only_a_known_kind_of_device(two, device, shown):
    with two.app.state.factory() as s:
        s.execute(Notification.__table__.delete())
        notify.login_event(s, _Event(device))
        s.commit()
        row = s.scalar(select(Notification).where(Notification.kind == "login"))
    assert row.data["device"] == shown
    text = notify._text([row], "full", "de")
    assert "Wartung" not in text["body"] and "Spanien" in text["body"]


def test_push_service_sees_no_mailbox_name(monkeypatch):
    seen = {}
    monkeypatch.setattr(webpush, "send", lambda *a, **kw: seen.update(kw) or 201)
    notify._send_push({"endpoint": "e", "p256dh": "p", "auth": "a"}, {"tag": "mail-privat-postfach"}, None,
                      "https://x.example", False, [])
    assert seen["topic"] and "privat" not in seen["topic"] and len(seen["topic"]) <= 32
    assert set(seen["topic"]) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
    notify._send_push({"endpoint": "e", "p256dh": "p", "auth": "a"}, {"tag": "login-1"}, None,
                      "https://x.example", True, [])
    assert seen["topic"] == ""                         # urgent messages never replace each other


def test_grey_mail_says_it_is_still_being_checked():
    row = Notification(id=1, owner_id=1, kind="mail", key="k", ref_id=5,
                       data={"light": "grey", "from_name": "Mama", "subject": "Hallo", "account": "a"})
    assert notify._text([row], "full", "de")["body"] == "Wird noch geprüft – Hallo"
    assert notify._text([row], "full", "en")["body"] == "Being checked – Hallo"
    row.data = dict(row.data, light="green")
    assert notify._text([row], "full", "de")["body"] == "Hallo"


def test_help_says_what_ends_the_notifications_and_when_red_is_silent():
    from pathlib import Path
    root = Path(notify.__file__).parent / "help"
    de, en = (" ".join((root / lang / "notifications.md").read_text().split()) for lang in ("de", "en"))
    assert "neuen Passwort" in de and "new password" in en
    assert "bisher bestätigen konnte" in de and "could confirm so far" in en
    assert "in jedem Fall" not in de.split("## Sicherheit deines Kontos")[0].split("## Beim Abmelden")[1]
    assert "noch grau" in de and "still grey" in en


# ------------------------------------------------------------------ the pages say only what is true
def test_page_lists_only_what_the_admin_switched_on(two, unlocked):
    page = two.get(PAGE).text
    assert "Gemeldet wird sofort:" in page and "Passwort geändert" in page and "Neuer Zugriffsschlüssel (MCP)" in page
    two.post("/settings/security/usernotify", headers=ORIGIN, data={"uevent_risky": "on"})
    page = two.get(PAGE).text
    assert "Auffällige Anmeldung" in page and "Passwort geändert" not in page
    assert "Ein weiteres Gerät erhält deine Benachrichtigungen (immer)" in page
    assert "Du erfährst sofort" not in page


def test_page_texts_about_red_and_the_push_service(two):
    page = two.get(PAGE).text
    assert "dessen Mails die App bisher bestätigen konnte" in page
    assert "sieht nur, dass" not in page and "aber nicht ihren Text" in page


def test_incomplete_keys_are_named_as_such(two):
    bad = _sub("x")
    bad["keys"]["auth"] = "kurz"
    r = two.post("/push/subscribe", headers=ORIGIN, json=bad)
    assert r.status_code == 400 and "unvollständige Schlüssel" in r.json()["error"]
    bad = _sub("y")
    bad["endpoint"] = "https://push.unknown.example/x"
    assert "nicht kennt" in two.post("/push/subscribe", headers=ORIGIN, json=bad).json()["error"]


def test_subscribe_answers_only_with_fixed_texts(two):
    """The answer is one of the app's own sentences, never the text of an exception (CodeQL #56):
    nothing the browser sent comes back."""
    bad = _sub("z")
    bad["endpoint"] = "https://push.unknown.example/geheim-123"
    r = two.post("/push/subscribe", headers=ORIGIN, json=bad)
    assert r.status_code == 400 and r.json() == {"error": notify.SUBSCRIBE_ERRORS["service"]}
    assert "unknown.example" not in r.text and "geheim" not in r.text
    with pytest.raises(ValueError):
        notify.NotifyError("Text von irgendwoher")


def test_one_mailbox_not_backed_up_is_said_in_the_singular():
    from mailanalyzer import health
    from mailanalyzer.i18n import t
    assert health.TEXTS["backup_partly_one"] == "Beim letzten Backup-Lauf wurde ein Postfach nicht gesichert."
    assert t(health.TEXTS["backup_partly_one"], "en") == "In the last backup run one mailbox was not backed up."


def test_help_on_removed_mailboxes_says_what_stays():
    from pathlib import Path
    root = Path(notify.__file__).parent / "help"
    status = {lang: " ".join((root / lang / "status.md").read_text().split()) for lang in ("de", "en")}
    boxes = {lang: " ".join((root / lang / "mailboxes.md").read_text().split()) for lang in ("de", "en")}
    assert "über ein anderes Postfach gesendet wurden" in status["de"] and "sent through another one" in status["en"]
    assert "die du hochgeladen oder gesendet hast" not in status["de"]
    assert "keine Ordner, Mails, Entwürfe oder Backup-Archive" in boxes["de"]
    assert "no folders, messages, drafts or backup archives" in boxes["en"]
