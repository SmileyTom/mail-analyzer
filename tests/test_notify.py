"""Notifications: the user's rule for new mail (circle and traffic light), bundling,
quiet hours, the outbox and its channels, web push encryption and the checks on
what a browser hands in."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select

from fake_imap import FakeIMAP, make_raw
from mailanalyzer import notify, tenancy, webpush
from mailanalyzer.analysis import PIPELINE_VERSION
from mailanalyzer.config import AccountConfig, AppConfig
from mailanalyzer.models import (Account, AppUser, Contact, ContactAddress, Location, Message, Notification,
                                 PushSubscription)
from mailanalyzer.sync import AccountSyncer

FRESH = datetime(2025, 1, 1, 0, 10, tzinfo=timezone.utc)      # the fake server stores mail at 2025-01-01 00:00
HOOK = "http://homeassistant.local:8123/api/webhook/abc-123"


@pytest.fixture
def config(tmp_path):
    return AppConfig(data_dir=str(tmp_path))


@pytest.fixture
def sent(monkeypatch):
    """What left through the two channels."""
    out = {"ha": [], "push": []}
    monkeypatch.setattr(notify, "_post_ha", lambda url, body: out["ha"].append((url, body)) or "")

    def push(sub, message, key, subject, urgent, hosts):
        out["push"].append((sub["id"], message, urgent))
        return 201
    monkeypatch.setattr(notify, "_send_push", push)
    notify._last_mail.clear()
    return out


@pytest.fixture
def inbox(syncer, factory, clock, config, sent):
    """A mailbox after its first sync, with a Home Assistant webhook for the admin."""
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    clock.now = FRESH
    syncer.run(imap)
    with factory() as s:
        notify.set_ha(s, config.data_dir, 1, HOOK)
        s.commit()
    return imap


def rows(factory):
    with factory() as s:
        return list(s.scalars(select(Notification).order_by(Notification.id)))


def analysed(factory, subject: str, dmarc: str = "pass", risk: str | None = None) -> int:
    """Pretend the analysis ran: the mail gets its traffic light."""
    with factory() as s:
        m = s.scalar(select(Message).where(Message.subject == subject))
        m.analysis_version, m.auth_dmarc, m.content_risk = PIPELINE_VERSION, dmarc, risk
        m.analyzed_at = m.auth_checked_at = m.delivered_at
        s.commit()
        return m.id


def contact(factory, address: str) -> None:
    with factory() as s:
        c = Contact(owner_id=1, name="Bekannt")
        s.add(c)
        s.flush()
        s.add(ContactAddress(owner_id=1, contact_id=c.id, address=address, expect_mode="off"))
        s.commit()


def run(config, factory, seconds: int = 10) -> None:
    """Decide, then send what is due a little later (mail waits a moment for others)."""
    now = datetime.now(timezone.utc)
    notify.tick(config, factory, now)
    notify._last_mail.clear()
    notify.tick(config, factory, now + timedelta(seconds=seconds))


def arrive(inbox, syncer, n: int, flags: tuple = (), subject: str | None = None) -> str:
    inbox.add("INBOX", make_raw(n, subject), flags)
    syncer.run(inbox)
    return subject or f"Test message {n}"


# ------------------------------------------------------------------ what counts as new mail
def test_first_sync_announces_nothing(inbox, factory):
    assert rows(factory) == []


def test_new_mail_in_the_inbox_waits_for_its_traffic_light(inbox, syncer, factory, config, sent):
    arrive(inbox, syncer, 2)
    (row,) = rows(factory)
    assert (row.kind, row.state, row.owner_id) == ("mail", "waiting", 1)
    notify.tick(config, factory)            # not analysed yet: nothing is decided, nothing sent
    assert rows(factory)[0].state == "waiting" and sent["ha"] == []


def test_read_old_or_filed_mail_is_not_announced(inbox, syncer, factory, clock):
    arrive(inbox, syncer, 2, flags=(b"\\Seen",))                 # read on another device already
    inbox.add("Archiv", make_raw(3))                             # filed by a server rule
    syncer.run(inbox)
    clock.now = FRESH + timedelta(hours=3)                       # the worker was down: old news
    arrive(inbox, syncer, 4)
    assert rows(factory) == []


def test_without_a_channel_nothing_is_queued(syncer, factory, clock):
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    clock.now = FRESH
    syncer.run(imap)
    arrive(imap, syncer, 2)
    assert rows(factory) == []


# ------------------------------------------------------------------ the rule: circle and light
def test_default_rule_known_senders_only(inbox, syncer, factory, config, sent):
    known, stranger = arrive(inbox, syncer, 2), arrive(inbox, syncer, 3)
    contact(factory, "sender2@example.org")
    analysed(factory, known)
    analysed(factory, stranger)
    run(config, factory)
    assert [r.state for r in rows(factory)] == ["sent", "skipped"]
    (url, body), = sent["ha"]
    assert url == HOOK and body["title"] == "Sender 2" and body["message"] == known
    assert body["kind"] == "mail" and body["light"] == "green" and body["url"].endswith("/mail?msg=2")


def test_forged_contact_mail_stays_silent_while_red_is_off(inbox, syncer, factory, config, sent):
    """Circle AND light: the contact's address alone is not enough."""
    subject = arrive(inbox, syncer, 2)
    contact(factory, "sender2@example.org")
    analysed(factory, subject, dmarc="fail", risk="high")
    run(config, factory)
    (row,) = rows(factory)
    assert row.state == "skipped" and row.error == "rule:red" and sent["ha"] == []


def test_red_can_be_chosen_and_is_named(inbox, syncer, factory, config, sent):
    subject = arrive(inbox, syncer, 2)
    with tenancy.as_user(1), factory() as s:
        notify.save_prefs(s, notify.Prefs(circle="all", lights=["red"]))
        s.commit()
    analysed(factory, subject, dmarc="fail", risk="high")
    run(config, factory)
    assert sent["ha"][0][1]["message"] == f"Vorsicht, verdächtig – {subject}"


def test_whole_inbox_and_off(inbox, syncer, factory, config, sent):
    with tenancy.as_user(1), factory() as s:
        notify.save_prefs(s, notify.Prefs(circle="all"))
        s.commit()
    analysed(factory, arrive(inbox, syncer, 2))
    run(config, factory)
    assert len(sent["ha"]) == 1
    with tenancy.as_user(1), factory() as s:
        notify.save_prefs(s, notify.Prefs(circle="off"))
        s.commit()
    analysed(factory, arrive(inbox, syncer, 3))
    run(config, factory)
    assert len(sent["ha"]) == 1 and rows(factory)[-1].state == "skipped"


def test_mail_read_before_the_decision_is_dropped(inbox, syncer, factory, config, sent):
    subject = arrive(inbox, syncer, 2)
    contact(factory, "sender2@example.org")
    mid = analysed(factory, subject)
    with factory() as s:
        loc = s.scalar(select(Location).where(Location.message_id == mid))
        loc.flags = "\\Seen"
        s.commit()
    run(config, factory)
    assert rows(factory)[0].state == "skipped" and sent["ha"] == []


def test_unanalysed_mail_is_decided_as_grey_after_the_wait(inbox, syncer, factory, config, sent):
    arrive(inbox, syncer, 2)
    contact(factory, "sender2@example.org")
    late = datetime.now(timezone.utc) + timedelta(seconds=notify.ANALYSIS_WAIT + 5)
    notify.tick(config, factory, late)
    notify.tick(config, factory, late + timedelta(seconds=10))
    assert sent["ha"][0][1]["light"] == "grey"


def test_quiet_hours_drop_mail_but_not_security(inbox, syncer, factory, config, sent, monkeypatch):
    monkeypatch.setattr(notify, "in_quiet_hours", lambda p, now: True)
    subject = arrive(inbox, syncer, 2)
    contact(factory, "sender2@example.org")
    analysed(factory, subject)
    with factory() as s:
        notify.account_event(s, 1, "password")
        s.commit()
    run(config, factory)
    assert [(r.kind, r.state) for r in rows(factory)] == [("mail", "skipped"), ("account", "sent")]
    assert sent["ha"][0][1]["title"] == "Dein Passwort wurde geändert" and sent["ha"][0][1]["severity"] == "alert"


def test_quiet_hours_clock():
    p = notify.Prefs(quiet_from="22:00", quiet_to="7:00").clean()
    assert p.quiet_to == "07:00"
    local = datetime.now().astimezone().replace(hour=23, minute=30)
    assert notify.in_quiet_hours(p, local) and notify.in_quiet_hours(p, local.replace(hour=6, minute=59))
    assert not notify.in_quiet_hours(p, local.replace(hour=7, minute=0))
    day = notify.Prefs(quiet_from="12:00", quiet_to="13:00").clean()
    assert notify.in_quiet_hours(day, local.replace(hour=12, minute=30)) and not notify.in_quiet_hours(day, local)
    assert notify.Prefs(quiet_from="25:00", quiet_to="07:00").clean().quiet_from == ""


# ------------------------------------------------------------------ bundling and content
def test_several_mails_become_one_message(inbox, syncer, factory, config, sent):
    with tenancy.as_user(1), factory() as s:
        notify.save_prefs(s, notify.Prefs(circle="all"))
        s.commit()
    for n in (2, 3, 4):
        analysed(factory, arrive(inbox, syncer, n))
    run(config, factory)
    (_, body), = sent["ha"]
    assert body["title"] == "3 neue Mails" and body["count"] == 3
    assert body["message"] == "Sender 2, Sender 3, Sender 4" and body["url"].endswith("/mail")
    assert all(r.state == "sent" for r in rows(factory))


def test_gap_between_two_mail_messages(inbox, syncer, factory, config, sent):
    with tenancy.as_user(1), factory() as s:
        notify.save_prefs(s, notify.Prefs(circle="all"))
        s.commit()
    analysed(factory, arrive(inbox, syncer, 2))
    run(config, factory)
    analysed(factory, arrive(inbox, syncer, 3))
    now = datetime.now(timezone.utc)
    notify.tick(config, factory, now)
    notify.tick(config, factory, now + timedelta(seconds=10))      # within MAIL_GAP: held back
    assert len(sent["ha"]) == 1 and rows(factory)[-1].state == "ready"
    notify._last_mail.clear()
    notify.tick(config, factory, now + timedelta(seconds=40))
    assert len(sent["ha"]) == 2


@pytest.mark.parametrize("content,title,message", [
    ("full", "Sender 2", "Test message 2"), ("sender", "Neue Mail", "Sender 2"), ("none", "Neue Mail", "me@gmx.de")])
def test_content_levels(inbox, syncer, factory, config, sent, content, title, message):
    with tenancy.as_user(1), factory() as s:
        notify.save_prefs(s, notify.Prefs(circle="all", ha_content=content))
        s.commit()
    analysed(factory, arrive(inbox, syncer, 2))
    run(config, factory)
    body = sent["ha"][0][1]
    assert (body["title"], body["message"]) == (title, message)


def test_unconfirmed_sender_is_named(inbox, syncer, factory, config, sent):
    with tenancy.as_user(1), factory() as s:
        notify.save_prefs(s, notify.Prefs(circle="all"))
        s.commit()
    analysed(factory, arrive(inbox, syncer, 2), dmarc="none")
    run(config, factory)
    assert sent["ha"][0][1]["light"] == "yellow"
    assert sent["ha"][0][1]["message"].startswith("Absender nicht bestätigt – ")


# ------------------------------------------------------------------ web push devices
def _keys() -> tuple[ec.EllipticCurvePrivateKey, str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    return key, webpush.public_key_b64(key), webpush.b64u(b"0123456789abcdef")


def _device(factory, config, uid: int = 1, name: str = "a", session: str = "") -> int:
    _, p256dh, auth = _keys()
    with factory() as s:
        sub = notify.subscribe(s, config.data_dir, uid, f"https://fcm.googleapis.com/fcm/send/{name}", p256dh, auth,
                               f"Gerät {name}", session)
        s.commit()
        return sub.id


def test_subscription_is_stored_encrypted_and_announced_to_older_devices(factory, config, sent):
    first = _device(factory, config, name="a")
    run(config, factory)
    assert sent["push"] == []                                   # the new device itself is not told
    second = _device(factory, config, name="b")
    run(config, factory)
    (sub_id, message, urgent), = sent["push"]
    assert sub_id == first and urgent and "neues Gerät" in message["title"] and "Gerät b" in message["body"]
    with factory() as s:
        row = s.get(PushSubscription, second)
        assert "fcm.googleapis.com" not in row.endpoint and row.endpoint.startswith("v1:")


@pytest.mark.parametrize("endpoint", [
    "http://fcm.googleapis.com/fcm/send/x", "https://evil.example/push", "https://fcm.googleapis.com.evil.example/x",
    "https://192.168.1.1/x", "https://fcm.googleapis.com:8443/x", "https://user@fcm.googleapis.com/x", "ftp://x", ""])
def test_only_known_push_services(factory, config, endpoint):
    _, p256dh, auth = _keys()
    with factory() as s, pytest.raises(notify.NotifyError):
        notify.subscribe(s, config.data_dir, 1, endpoint, p256dh, auth)


def test_admin_can_add_a_push_service(factory, config):
    _, p256dh, auth = _keys()
    with factory() as s:
        notify.save_policy(s, notify.Policy(hosts=["Push.Example.org", "kein host", "10.0.0.1/x"]))
        s.commit()
        assert notify.policy(s).hosts == ["push.example.org"]
        notify.subscribe(s, config.data_dir, 1, "https://eu.push.example.org/send/1", p256dh, auth)


def test_bad_keys_are_refused(factory, config):
    with factory() as s, pytest.raises(notify.NotifyError):
        notify.subscribe(s, config.data_dir, 1, "https://fcm.googleapis.com/fcm/send/x", "AAAA", "BBBB")


def test_gone_subscription_is_removed_and_failures_retry(factory, config, monkeypatch):
    notify._last_mail.clear()
    a, b = _device(factory, config, name="a"), _device(factory, config, name="b")
    with factory() as s:
        s.execute(Notification.__table__.delete())
        notify.test_message(s, 1)
        s.commit()
    answers = {a: 410, b: 500}
    monkeypatch.setattr(notify, "_send_push", lambda sub, *rest: answers[sub["id"]])
    now = datetime.now(timezone.utc)
    notify.tick(config, factory, now)
    with factory() as s:
        assert s.get(PushSubscription, a) is None
        assert s.get(PushSubscription, b).fail_count == 1
    (row,) = rows(factory)
    assert row.state == "ready" and row.attempts == 1 and row.due_at.replace(tzinfo=timezone.utc) > now
    answers[b] = 201
    notify.tick(config, factory, now + timedelta(minutes=2))
    (row,) = rows(factory)
    assert row.state == "sent" and row.done == [f"push:{b}"]
    with factory() as s:
        assert s.get(PushSubscription, b).fail_count == 0


def test_after_five_failures_it_is_given_up(factory, config, monkeypatch):
    _device(factory, config)
    with factory() as s:
        s.execute(Notification.__table__.delete())
        notify.test_message(s, 1)
        s.commit()
    monkeypatch.setattr(notify, "_send_push", lambda *a: "timed out")
    now = datetime.now(timezone.utc)
    for i in range(notify.MAX_ATTEMPTS):
        notify.tick(config, factory, now + timedelta(hours=i))
    (row,) = rows(factory)
    assert row.state == "failed" and row.attempts == notify.MAX_ATTEMPTS and "timed out" in row.error


# ------------------------------------------------------------------ the own account
class _Event:
    def __init__(self, outcome, session="s" * 16, owner_id=1):
        self.owner_id, self.outcome, self.session = owner_id, outcome, session
        self.country, self.net, self.device = "ES", "isp", "iPhone/Safari"


def test_sign_in_event_never_reaches_the_device_of_that_session(factory, config, sent):
    old = _device(factory, config, name="old", session="a" * 16)
    _device(factory, config, name="thief", session="s" * 16)
    with factory() as s:
        s.execute(Notification.__table__.delete())
        notify.login_event(s, _Event("allowed_risky"))
        s.commit()
    run(config, factory)
    (sub_id, message, urgent), = sent["push"]
    assert sub_id == old and urgent and message["title"] == "Auffällige Anmeldung an deinem Konto"
    assert "Spanien" in message["body"] and "iPhone/Safari" in message["body"]


def test_device_added_after_the_event_gets_nothing(factory, config, sent):
    with factory() as s:
        notify.set_ha(s, config.data_dir, 1, HOOK)
        notify.login_event(s, _Event("denied"))
        s.commit()
    _device(factory, config, name="later")
    run(config, factory)
    assert [m["title"] for _, m, _ in sent["push"]] == []
    assert sent["ha"][0][1]["title"] == "Jemand hat dein Passwort richtig eingegeben"
    assert sent["ha"][0][1]["country"] == "ES" and "ip" not in sent["ha"][0][1]


def test_admin_decides_which_account_events_are_sent(factory, config, sent):
    with factory() as s:
        notify.set_ha(s, config.data_dir, 1, HOOK)
        notify.save_policy(s, notify.Policy(user_events=["password"]))
        s.commit()
        notify.login_event(s, _Event("allowed_risky"))
        notify.account_event(s, 1, "token")
        notify.account_event(s, 1, "factor_added")
        notify.account_event(s, 1, "password")
        s.commit()
    assert [r.kind for r in rows(factory)] == ["account"]


def test_repeated_attempts_in_one_hour_are_one_message(factory, config):
    with factory() as s:
        notify.set_ha(s, config.data_dir, 1, HOOK)
        for _ in range(5):
            notify.login_event(s, _Event("denied"))
        s.commit()
    assert len(rows(factory)) == 1


def _second_user(factory) -> int:
    with factory() as s:
        user = AppUser(username="anna", display_name="Anna", role="user")
        s.add(user)
        s.commit()
        return user.id


def test_locked_user_gets_nothing(factory, config, sent):
    from mailanalyzer import users
    uid = _second_user(factory)
    _device(factory, config, uid=uid)
    with factory() as s:
        notify.test_message(s, uid)
        users.set_disabled(s, s.get(AppUser, uid), True)
        s.commit()
        assert notify.devices(s, uid) == [] and not s.scalars(select(Notification)).all()


def test_users_are_kept_apart(factory, config, sent):
    uid = _second_user(factory)
    mine, theirs = _device(factory, config, uid=1, name="mine"), _device(factory, config, uid=uid, name="theirs")
    with tenancy.as_user(1), factory() as s:
        assert [d.id for d in s.scalars(select(PushSubscription))] == [mine]
        assert all(n.owner_id == 1 for n in s.scalars(select(Notification)))
        assert notify.unsubscribe(s, 1, sub_id=theirs) == 0
    with factory() as s:
        notify.test_message(s, uid)
        s.commit()
    run(config, factory)
    assert {sub_id for sub_id, _, _ in sent["push"]} == {theirs}


def test_a_browser_changes_hands(factory, config):
    """The same browser registers for another user: the first one loses it."""
    uid = _second_user(factory)
    _device(factory, config, uid=1, name="shared")
    _device(factory, config, uid=uid, name="shared")
    with factory() as s:
        assert notify.devices(s, 1) == [] and len(notify.devices(s, uid)) == 1


# ------------------------------------------------------------------ Home Assistant webhook per user
def test_webhook_is_checked_and_stored_encrypted(factory, config):
    from mailanalyzer import secalerts
    from mailanalyzer.models import UserSetting
    with factory() as s:
        with pytest.raises(secalerts.WebhookError):
            notify.set_ha(s, config.data_dir, 1, "http://192.168.1.1/admin")
        notify.set_ha(s, config.data_dir, 1, HOOK)
        s.commit()
        stored = s.get(UserSetting, (1, notify.HA_KEY)).value["url"]
        assert "abc-123" not in stored and notify.ha_url(s, config.data_dir, 1) == HOOK
        assert notify.channels_by_user(s, config.data_dir) == {1: {"push": 0, "ha": "http://homeassistant.local:8123/api/webhook/…"}}
        notify.set_ha(s, config.data_dir, 1, "")
        s.commit()
        assert notify.ha_url(s, config.data_dir, 1) == "" and not notify.has_channel(s, 1)


# ------------------------------------------------------------------ web push on the wire
def test_rfc8291_test_vector():
    def private(text):
        return ec.derive_private_key(int.from_bytes(webpush.unb64u(text), "big"), ec.SECP256R1())
    body = webpush.encrypt(
        b"When I grow up, I want to be a watermelon",
        "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
        "BTBZMqHH6r4Tts7J_aSIgg", salt=webpush.unb64u("DGv6ra1nlYgDCS1FRnbzlw"),
        sender_key=private("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"))
    assert webpush.b64u(body) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK"
        "6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_each_message_is_encrypted_freshly_and_only_the_browser_reads_it():
    key, p256dh, auth = _keys()
    one, two = webpush.encrypt(b"Hallo", p256dh, auth), webpush.encrypt(b"Hallo", p256dh, auth)
    assert one != two and b"Hallo" not in one
    assert webpush.decrypt(one, key, auth) == b"Hallo"
    other, _, _ = _keys()
    with pytest.raises(Exception):
        webpush.decrypt(one, other, auth)


def test_vapid_token_names_the_push_service_and_is_signed():
    import base64
    import json
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    key = webpush.load_private_key(webpush.new_private_key())
    header = webpush.vapid_header(key, "https://fcm.googleapis.com/fcm/send/abc", "https://mail.example.org", now=1000)
    token, public = header.removeprefix("vapid t=").split(", k=")
    assert public == webpush.public_key_b64(key)
    head, claims, signature = token.split(".")
    data = json.loads(base64.urlsafe_b64decode(claims + "=="))
    assert data == {"aud": "https://fcm.googleapis.com", "exp": 1000 + 12 * 3600, "sub": "https://mail.example.org"}
    raw = webpush.unb64u(signature)
    der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    key.public_key().verify(der, f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))


def test_send_refuses_internal_addresses_and_long_messages(monkeypatch):
    key, p256dh, auth = _keys()
    monkeypatch.setattr(webpush.netguard, "public_ip", lambda host, port: (_ for _ in ()).throw(
        webpush.netguard.PrivateTarget("intern")))
    with pytest.raises(webpush.WebPushError):
        webpush.send("https://fcm.googleapis.com/x", p256dh, auth, {"title": "x"}, key, "https://a.example")
    with pytest.raises(webpush.WebPushError):
        webpush.send("https://fcm.googleapis.com/x", p256dh, auth, {"title": "x" * 5000}, key, "https://a.example")


def test_vapid_key_is_made_once_and_stored_encrypted(factory, config):
    from mailanalyzer.models import Setting
    with factory() as s:
        first = notify.vapid(s, config.data_dir)
        s.commit()
        assert "PRIVATE KEY" not in s.get(Setting, notify.VAPID_KEY).value["private"]
        assert webpush.public_key_b64(notify.vapid(s, config.data_dir)) == webpush.public_key_b64(first)
