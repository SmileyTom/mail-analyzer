"""Regression tests for the multi-user findings of security review 3 (phase N)."""
from __future__ import annotations

from datetime import timedelta

from mailanalyzer import tenancy
from mailanalyzer.models import Location, Outgoing, grant, utcnow

from test_multi_user import ORIGIN, two  # noqa: F401


def _share_admin_mail_with_anna(two):  # noqa: F811
    with tenancy.system(), two.app.state.factory() as s:
        mid = two.ids[1]["message"]
        grant(s, 2, mid)
        s.add(Location(message_id=mid, folder_id=two.ids[2]["folder"], uidvalidity=1, uid=99, flags=""))
        s.commit()
    return mid


# ---------------------------------------------------------------- R3-08
def test_resolve_picks_only_the_users_own_mailbox(two):  # noqa: F811
    from mailanalyzer.actions import ActionService
    mid = _share_admin_mail_with_anna(two)
    svc = ActionService(two.app.state.config, two.app.state.factory, pool=None, store=two.app.state.store)
    for uid in (1, 2):
        with tenancy.as_user(uid), two.app.state.factory() as s:
            loc = svc.resolve(s, mid, None)
            assert loc.folder.account_id == f"box{uid}"


def test_flag_after_sending_acts_as_the_sender(two):  # noqa: F811
    from mailanalyzer.outbox import Outbox
    mid = _share_admin_mail_with_anna(two)
    with tenancy.system(), two.app.state.factory() as s:
        out = Outgoing(account_id="box2", message_id=mid, envelope_from="box2@example.org", rcpt_to=["x@example.org"],
                       subject="Re", state="sent", send_after=utcnow(), ref_message_id=mid, ref_flag="answered")
        s.add(out)
        s.commit()
        oid = out.id
    seen = []

    class Actions:
        def perform(self, purpose, items):
            seen.append((tenancy.user_id(), purpose, items))

            class R:
                failed = []
            return R()
    ob = Outbox.__new__(Outbox)
    ob.factory, ob.config, ob.actions = two.app.state.factory, two.app.state.config, Actions()
    ob.flag_original(oid)
    assert seen == [(2, "answered", [(mid, None)])]


# ---------------------------------------------------------------- R3-11
def test_new_smtp_server_needs_the_password_smtp_uses():
    from mailanalyzer.web.accountsweb import server_changed
    old = {"host": "imap.example.org", "port": 993, "username": "me@example.org", "mode": "read_write",
           "send": {"enabled": True, "smtp": {"host": "smtp.example.org", "port": 587, "security": "starttls"}}}
    new = {**old, "send": {"enabled": True, "smtp": {"host": "evil.example", "port": 587, "security": "starttls"}}}
    # an own SMTP password is stored: typing the IMAP password is not enough
    assert server_changed(old, new, password="imap-pw", smtp_stored=True)
    assert not server_changed(old, new, password="", smtp_password="smtp-pw", smtp_stored=True)
    # SMTP uses the IMAP password: that one must be typed
    assert server_changed(old, new, password="", smtp_stored=False)
    assert not server_changed(old, new, password="imap-pw", smtp_stored=False)
    assert not server_changed(old, old, password="", smtp_stored=True)


# ---------------------------------------------------------------- R3-12
def test_draft_cannot_take_another_users_identity(two, monkeypatch):  # noqa: F811
    from mailanalyzer.config import SendConfig, SmtpConfig
    from mailanalyzer.models import Draft
    cfg = two.app.state.config
    monkeypatch.setattr(cfg.compose, "enabled", True)
    for acc in cfg.all_accounts:     # both users can send
        monkeypatch.setattr(acc, "send", SendConfig(enabled=True, smtp=SmtpConfig(host="smtp.example.org")))
    did = two.ids[1]["draft"]
    r = two.post(f"/compose/{did}/save", headers=ORIGIN, json={"subject": "x"})
    assert r.status_code == 200
    r = two.post(f"/compose/{did}/save", headers=ORIGIN, json={"identity": "box2|box2@example.org", "subject": "x"})
    assert r.status_code == 400
    with tenancy.system(), two.app.state.factory() as s:
        d = s.get(Draft, did)
        assert d.account_id == "box1" and d.identity == "box1@example.org"


# ---------------------------------------------------------------- R3-15
def test_known_domains_are_per_user(two):  # noqa: F811
    from mailanalyzer.compose import clear_domain_cache, known_domains
    from mailanalyzer.models import Message
    with tenancy.system(), two.app.state.factory() as s:
        for i in range(2):     # two confirmed mails from the same address on two days make a known domain
            m = Message(sha256=f"{i + 7:064x}", size=1, source="imap", from_addr=f"x{i // 2}@alice-bank.example",
                        auth_dmarc="pass", first_seen_at=utcnow() - timedelta(days=i))
            s.add(m)
            s.flush()
            grant(s, 1, m.id)
        s.commit()
    clear_domain_cache()
    with two.app.state.factory() as s:
        with tenancy.as_user(1):
            assert "alice-bank.example" in known_domains(s)
        with tenancy.as_user(2):
            assert "alice-bank.example" not in known_domains(s)


# ---------------------------------------------------------------- R3-29 / A-11
def test_reanalysis_by_another_user_keeps_the_mailbox_owners_trust_boundary(two, monkeypatch):  # noqa: F811
    from mailanalyzer.analysis import AnalysisRunner
    from mailanalyzer.models import Message
    mid = two.ids[1]["message"]
    cfg = two.app.state.config
    monkeypatch.setattr(cfg.all_accounts[0], "trust_boundary", ["*.provider.example"])
    with tenancy.system(), two.app.state.factory() as s:
        grant(s, 2, mid)         # anna uploaded the same bytes: no mailbox of hers holds it
        s.commit()
    runner = AnalysisRunner(cfg, two.app.state.factory, two.app.state.store)
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert runner.trust_for(s, s.get(Message, mid)) == ["*.provider.example"]


# ---------------------------------------------------------------- R3-29 / A-13
def test_role_change_reloads_the_configuration_everywhere(two):  # noqa: F811
    # the role decides whether the user's mailboxes may reach internal servers (_public_only)
    from mailanalyzer.appconfig import VERSION_KEY
    from mailanalyzer.models import Setting

    def version():
        with tenancy.system(), two.app.state.factory() as s:
            row = s.get(Setting, VERSION_KEY)
            return int((row.value or {}).get("v", 0)) if row else 0
    before = version()
    two.post("/settings/users/2/edit", headers=ORIGIN, data={"display_name": "Anna", "role": "admin"})
    assert version() == before + 1
    two.post("/settings/users/2/edit", headers=ORIGIN, data={"display_name": "Anna B", "role": "admin"})
    assert version() == before + 1          # only a role change counts


# ---------------------------------------------------------------- R3-29 / A-09
def test_database_refuses_own_role_and_installation_settings(two):  # noqa: F811
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    with two.app.state.factory() as s:
        if s.bind.dialect.name != "postgresql":
            pytest.skip("row-level security exists on Postgres only")
    for sql in ("UPDATE app_user SET role = 'admin' WHERE id = 2",
                "UPDATE setting SET value = '{\"level\": \"none\"}' WHERE key = 'auth'",
                "INSERT INTO setting (key, value, updated_at) VALUES ('mcp', '{\"enabled\": true}', now())"):
        with tenancy.as_user(2), two.app.state.factory() as s:
            try:
                n = s.execute(text(sql)).rowcount
                s.commit()
            except DBAPIError:
                n = 0
            assert n == 0, sql
    with tenancy.as_user(2), two.app.state.factory() as s:     # what users may do still works
        assert s.execute(text("UPDATE app_user SET display_name = 'A' WHERE id = 2")).rowcount == 1
        s.execute(text("INSERT INTO setting (key, value, updated_at) VALUES ('retry:box2', '{}', now())"))
        s.commit()
