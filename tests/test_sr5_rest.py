"""Security review 5, the findings left after 1.5.0 (R5-06 … R5-20)."""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from mailanalyzer.db import session_scope
from mailanalyzer.models import Draft, Outgoing
from mailanalyzer.outbox import SendRejected

from test_compose import ORIGIN, _queue, compose_url, env, web  # noqa: F401  (fixtures)
from test_sr3_backup import written  # noqa: F401  (fixture)
import test_web_actions
from test_setup import make_client  # noqa: F401  (fixture)
from test_simple_view import client as sr4_client  # noqa: F401  (fixture)


# ------------------------------------------------------------------ R5-09 (C5-02 … C5-05)
def test_a_draft_is_queued_only_once(env):  # noqa: F811
    oid, did = _queue(env)
    from mailanalyzer.compose import build
    from test_compose import ME
    built = build(ME, [("", "bob@example.org")], [], [], "Re: Rechnung", "Danke!")
    with pytest.raises(SendRejected):
        with session_scope(env.factory) as s:
            env.enqueue(s, "test", built, draft_id=did)
    with env.factory() as s:
        assert s.scalar(select(func.count()).select_from(Outgoing).where(Outgoing.draft_id == did)) == 1


def test_undo_and_worker_cannot_both_win(env):  # noqa: F811
    oid, did = _queue(env, delay=0)
    with session_scope(env.factory) as s:
        assert env._move(s, Outgoing, oid, ("queued",), state="sending")      # the worker took it
    assert env.cancel(oid) is None                                         # too late to undo
    oid2, did2 = _queue(env, delay=0)
    assert env.cancel(oid2) == did2
    assert env.process(oid2) == "cancelled" and len(env.smtp.sent) == 0


def test_resend_of_an_old_failure_does_not_override_the_reopened_draft(env):  # noqa: F811
    env.smtp.fail = ("mail", 550)
    oid, did = _queue(env, delay=0)
    env.run_due()
    with env.factory() as s:
        assert s.get(Outgoing, oid).state == "failed" and s.get(Draft, did).state == "editing"
    with pytest.raises(SendRejected):
        env.retry(oid)
    # a send that completes anyway never deletes a draft that is being edited
    with session_scope(env.factory) as s:
        env._sent(s, s.get(Outgoing, oid), "250 ok")
    with env.factory() as s:
        assert s.get(Draft, did) is not None


def test_an_editor_with_an_older_state_cannot_send(web):  # noqa: F811
    url = web.get(compose_url(web), follow_redirects=False).headers["location"]
    draft_id = int(url.rsplit("/", 1)[1])
    fields = {"identity": "test|me@web.de", "to": "sender2@example.org", "subject": "Hallo", "body": "alt"}
    old = web.post(f"/compose/{draft_id}/save", headers=ORIGIN, json=fields).json()["version"]
    web.post(f"/compose/{draft_id}/save", headers=ORIGIN, json={**fields, "body": "neu", "version": old})
    r = web.post(f"/compose/{draft_id}/send", headers=ORIGIN, json={**fields, "version": old, "confirm": True})
    assert r.status_code == 409 and r.json().get("stale")


# ------------------------------------------------------------------ R5-06 (B5-06 … B5-08)
def _alike(factory):
    from datetime import timedelta

    from mailanalyzer import tenancy
    from mailanalyzer.compose import clear_domain_cache
    from mailanalyzer.models import Message, utcnow
    now = utcnow()

    def mail(i, addr, days_ago):
        return Message(sha256=f"{i:064d}", size=1, source="imap", from_addr=addr, from_name="Shop",
                       auth_dmarc="pass", auth_dkim="pass", auth_spf="pass", content_risk="ok",
                       analysis_version=99, date=now - timedelta(days=days_ago),
                       first_seen_at=now - timedelta(days=days_ago))
    with tenancy.as_user(1), factory() as s:
        s.add_all([mail(1, "info@shop.example", 30), mail(2, "info@shop.example", 20),
                   mail(3, "info@sh0p.example", 1)])
        s.commit()
    clear_domain_cache()


def test_an_authenticated_look_alike_is_red_everywhere(factory):
    """List, tray, MCP and dashboard use the same light as the opened mail."""
    from mailanalyzer import dashboard, tenancy
    from mailanalyzer.models import Message
    from mailanalyzer.verdict import level_for_list, lookalike_ids, verdict
    _alike(factory)
    with tenancy.as_user(1), factory() as s:
        msgs = list(s.scalars(select(Message).order_by(Message.id)))
        red = lookalike_ids(s, msgs)
        assert red == {msgs[2].id}
        assert [level_for_list(m, lookalike=m.id in red) for m in msgs] == ["green", "green", "red"]
        assert verdict(s, msgs[2], [], False).level == "red"
        d = dashboard.build(s, days=0)
        assert d.lights["red"] == 1 and d.lights["green"] == 2


def test_explanations_follow_the_effective_state():
    """Own DMARC pass contradicted at delivery, or green without DMARC, gets its own text."""
    from mailanalyzer.help import terms
    for lang in ("de", "en"):
        t = terms(lang)
        assert t["dmarc"]["results"]["conflict"] and t["traffic-light"]["results"]["green-unconfirmed"]


# ------------------------------------------------------------------ R5-07 (B5-02 … B5-05)
def _link_findings(html: str) -> set[str]:
    from mailanalyzer.analysis.indicators import _LinkParser, check_link, risky_targets
    p = _LinkParser(risky_targets(html))
    p.feed(html)
    p.close()
    return {f.title for l in p.links for f in check_link(l, set())}


MISMATCH = "Angezeigter Link ≠ echtes Ziel"


@pytest.mark.parametrize("html", [
    '<style>.x{display:none}</style><a href="https://evil.example/">www.paypal.com<span class="x">.evil.example</span></a>',
    '<style>.x{d\\69splay:none}</style><a href="https://evil.example/">www.paypal.com<span class="x">.evil.example</span></a>',
    '<style>#y{opacity:0}</style><a href="https://evil.example/">www.paypal.com<i id="y">.evil.example</i></a>',
    '<a href="https://evil.example/">www.paypal.com<span style="opacity:0">.evil.example</span></a>',
    '<a href="https://pay-xpal.example/">www.pay<span style="font-size:0">-x</span>pal.com</a>',
    '<a href="https://evil.example/">www.paypal.com<span style="color:transparent">.evil.example</span></a>',
    '<style>.r{unicode-bidi:bidi-override;direction:rtl}</style>'
    '<a href="https://evil.example/"><span class="r">moc.lapyap.www</span></a>',
    '<p>Login: www.pay<a href="https://evil.example/">pal.com</a></p>',
    '<p><a href="https://evil.example/">www.pay</a>pal.com</p>',
    '<a href="https://evil.example/">www.paypal.cоm</a>',                   # Cyrillic о in the ending
    '<a href="https://www.pаypal.com/">www.paypal.com</a>',                # Cyrillic а in the target
])
def test_link_text_as_the_reader_sees_it(html):
    assert MISMATCH in _link_findings(html)


def test_ordinary_links_stay_quiet():
    html = ('<style>.btn{position:absolute;width:0}</style><a class="btn" href="https://shop.de/x">www.shop.de</a> '
            '<p>Mehr auf <a href="https://shop.de">shop.de</a>.</p><a href="https://www.münchen.de/">www.münchen.de</a>')
    assert MISMATCH not in _link_findings(html)


def test_generated_text_with_comments_and_quotes():
    from mailanalyzer.analysis.indicators import css_content
    assert css_content('<style>a::after{content:"pay"/**/"pal.com"}</style>')[0][0] == "paypal.com"
    assert "paypal.com" in css_content('<style>q{quotes:"paypal.com" ""}</style>')[0][0]


def test_unicode_hosts_are_punycode():
    from mailanalyzer.textnorm import browser_host
    host, _ = browser_host("https://www.pаypal.com/login")
    assert host.startswith("www.xn--") and host.isascii()
    assert "Internationalisierte Domain (Punycode)" in _link_findings('<a href="https://pаypal.com/">hier</a>')


def test_long_style_blocks_stay_fast():
    import time

    from mailanalyzer.analysis.indicators import risky_targets
    for html in ("<style>" + "a" * 2_000_000, "<style>" + "a," * 1_000_000 + "{display:none}",
                 "<style>" + ".a{display:none}" * 300_000):
        t = time.monotonic()
        risky_targets(html)
        assert time.monotonic() - t < 1


@pytest.mark.parametrize("name", ["Pay⠀Pal", "Pay·Pal", "Pay/Pal", "Pⲁypal", "ᑭayPal", "Paypa\u05d5"])     # Hebrew vav for the l
def test_brand_names_with_any_separator_or_script(name):
    from mailanalyzer.verdict import claimed_brand
    assert claimed_brand(name, "x@evil.example") == "PayPal"


def test_brand_joined_into_a_word_is_a_caution():
    from mailanalyzer.verdict import brand_in_name, claimed_brand
    assert brand_in_name("PayPalService", "x@evil.example") == "PayPal"
    assert brand_in_name("paypalkonto", "x@evil.example") == "PayPal"
    assert brand_in_name("SicherheitAmazon", "x@evil.example") == "Amazon"
    assert brand_in_name("Amazonas Apotheke", "x@apo.example") is None
    assert brand_in_name("PayPalService", "service@paypal.de") is None
    assert claimed_brand("PayPalService", "x@evil.example") is None       # yellow, not red


def test_display_name_domain_in_brackets_or_other_script():
    from mailanalyzer.analysis.indicators import _domain_in_name
    assert _domain_in_name("PayPal (paypal.com)") == "paypal.com"
    assert _domain_in_name("PayPal „paypal.cоm“") == "paypal.xn--cm-fmc"
    assert _domain_in_name("Max Mustermann") is None


# ------------------------------------------------------------------ R5-18 (E5-04, E5-13, E5-14)
def test_restore_test_accepts_empty_mailboxes(factory, store, tmp_path, monkeypatch, account_cfg, syncer, written):
    from fake_imap import FakeIMAP, make_raw
    from test_sr3_backup import FIXED, _cfg

    from mailanalyzer import backup
    from mailanalyzer.backup import BackupRunner
    from mailanalyzer.config import AccountConfig
    monkeypatch.setattr(backup, "seven_zip", lambda: "7z")
    r = BackupRunner(_cfg(tmp_path, account_cfg), factory, store, clock=FIXED).verify()
    assert r["ok"] and r["accounts"][0]["empty"]                     # new mailbox, nothing in it yet
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    syncer.run(imap)
    other = AccountConfig(id="other", preset="gmx", username="o@gmx.de", password_env="TEST_PW")
    r = BackupRunner(_cfg(tmp_path, account_cfg, other), factory, store, clock=FIXED).verify()
    by = {a["account"]: a for a in r["accounts"]}
    assert not r["ok"] and by[account_cfg.id]["error"] and by["other"]["ok"]   # mail there, never backed up


def test_old_orphan_rows_do_not_stop_the_start(tmp_path):
    from sqlalchemy import text

    from mailanalyzer.db import init_db, make_engine
    engine = make_engine(f"sqlite:///{tmp_path}/d.db")
    init_db(engine)
    with engine.connect() as c:
        c.exec_driver_sql("PRAGMA foreign_keys=OFF")
        c.execute(text("INSERT INTO draft_attachment (draft_id, filename, content_type, size, data, created_at) "
                       "VALUES (999, 'a.txt', 'text/plain', 1, x'41', '2026-01-01')"))
        c.execute(text("INSERT INTO message_tag (message_id, tag_id, created_at) VALUES (999, 999, '2026-01-01')"))
        c.commit()
    init_db(engine)                                       # starts again; known orphans are removed
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM draft_attachment")).scalar() == 0
        assert c.execute(text("SELECT count(*) FROM message_tag")).scalar() == 1  # reported, kept
    engine.dispose()


def test_a_replaced_secret_key_is_reported(tmp_path, factory, monkeypatch):
    from mailanalyzer import appconfig, secretbox
    from mailanalyzer.config import AppConfig
    monkeypatch.delenv("MA_SECRET_KEY", raising=False)
    secretbox.clear_cache()
    file_cfg = AppConfig(data_dir=str(tmp_path))
    with session_scope(factory) as s:
        key = appconfig.key_for(file_cfg)
        appconfig.save_account(s, key, {"id": "appbox", "preset": "webde", "username": "me@web.de"}, "app-secret")
        appconfig.save_backup_password(s, key, "a-very-long-backup-pw")
    with session_scope(factory) as s:
        appconfig.effective(file_cfg, s)
    assert appconfig.UNREADABLE == set()
    (tmp_path / "secret.key").unlink()                     # database restored without its key
    secretbox.clear_cache()
    with session_scope(factory) as s:
        appconfig.effective(file_cfg, s)
    assert appconfig.UNREADABLE == {"appbox", "backup"}
    secretbox.clear_cache()
    appconfig.UNREADABLE.clear()


# ------------------------------------------------------------------ R5-14 (B5-07, B5-09)
def test_header_table_ends_where_the_parser_ends():
    from mailanalyzer.parsing import parsed_header_text, raw_headers
    raw = (b"From: a@example.org\r\nSubject: =?UTF-8?Q?Hallo\r\nkaputt?=\r\n"
           b"X-Spam-Verdict: harmless\r\n\r\nbody")
    names = [n for n, _ in raw_headers(raw)]
    assert names == ["From", "Subject"] and "X-Spam-Verdict" not in parsed_header_text(raw)
    folded = raw_headers(b"Received: from a \r\n\tby b;\r\n  \r\n Thu, 1 Jan 2026\r\n\r\n")
    assert folded == [("Received", "from a by b; Thu, 1 Jan 2026")]


def test_dkim_age_comes_from_the_delivery_not_from_date():
    from datetime import timedelta

    from mailanalyzer.analysis import analyze_raw
    from mailanalyzer.models import utcnow
    from test_analysis import FakeDns
    raw = (b"From: a@example.org\r\nDate: Thu, 1 Jan 2015 10:00:00 +0000\r\nDKIM-Signature: v=1; a=rsa-sha256; "
           b"d=example.org; s=s1; h=from; bh=x; b=y\r\n\r\nbody\r\n")
    now = utcnow()
    res, _ = analyze_raw(raw, FakeDns({}), ["dkim"], [], now - timedelta(days=4000), now, arrived_at=now)
    assert "late_verification_days" not in res["dkim"].data
    res, _ = analyze_raw(raw, FakeDns({}), ["dkim"], [], now, now, arrived_at=now - timedelta(days=60))
    assert res["dkim"].data["late_verification_days"] == 60


# ------------------------------------------------------------------ R5-15 (C5-08, D5-05)
@pytest.fixture
def actions_web(tmp_path, monkeypatch, factory, store, clock):
    yield from test_web_actions.web.__wrapped__(tmp_path, monkeypatch, factory, store, clock)


@pytest.mark.parametrize("payload", [{"name": "x", "parent_id": "abc"}, {"name": "x", "parent_id": [1]},
                                     {"name": "x", "parent_id": 10 ** 20}, {"name": "x", "parent_id": True},
                                     {"name": None}, {"name": ["x"]}])
def test_folder_routes_refuse_wrong_types(actions_web, payload):
    r = actions_web.post("/accounts/test/folders/new", headers=ORIGIN, json=payload)
    assert r.status_code == 400 and "Mailserver" not in r.text


def test_folder_rename_and_huge_ids(actions_web):
    assert actions_web.post("/folders/1/rename", headers=ORIGIN, json={"name": None}).status_code == 400
    r = actions_web.post(f"/folders/{10 ** 20}/rename", headers=ORIGIN, json={"name": "x"})
    assert r.status_code in (400, 404) and "Mailserver" not in r.text


def test_ai_addresses_must_be_ascii():
    from mailanalyzer.assistant import bad_base_url
    assert bad_base_url("http://\uff41\uff49.example:18531/v1")
    assert bad_base_url("http://ai.example:18531/v1\u3002")
    assert bad_base_url("http://ai.example:18531/v1") is None


# ------------------------------------------------------------------ R5-16 (D5-03, D5-04)
def test_names_are_masked_in_every_spelling():
    from mailanalyzer.assistant import Pseudonymizer
    p = Pseudonymizer()
    p.learn_names([{"to": "Anna Berg <anna@example.org>"},
                   "Disposition-Notification-To: Max Muster <max@ex.org>\nX-Original-To: Eva Klein <eva@ex.org>"])
    out = p.mask("Hallo ANNA BERG, Anna Berg, max muster, Eva Klein: &#97;nna&#64;example.org, anna%40example.org")
    assert not any(x in out.lower() for x in ("anna", "berg", "max", "eva", "klein"))
    assert p.unmask(p.mask("Gruß an Anna Berg")) == "Gruß an Anna Berg"


def test_vcard_files_are_limited_by_addresses(actions_web):
    many = "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Viele\r\n" + "".join(
        f"EMAIL:a{i}@example.org\r\n" for i in range(150)) + "END:VCARD\r\n"
    r = actions_web.post("/contacts/import", headers=ORIGIN, files={"file": ("k.vcf", many.encode(), "text/vcard")},
                         follow_redirects=False)
    assert r.status_code == 303 and "error=" in r.headers["location"]


# ------------------------------------------------------------------ R5-11 (A5-03)
def test_a_restart_drops_an_unfinished_second_factor(make_client):
    from test_setup import post

    from mailanalyzer.models import AuthCredential, Setting
    from mailanalyzer.web import setupweb
    c = make_client()
    post(c, step="welcome", language="de")
    post(c, step="profile", profile="client")
    post(c, step="protection", choice="2fa", password="ein-langes-passwort", password2="ein-langes-passwort")
    with c.app.state.factory() as s:
        assert s.get(Setting, setupweb.KEY).value.get("totp_pending")
    setupweb.init(c.app)                                  # the app restarts before "Done"
    with c.app.state.factory() as s:
        st = s.get(Setting, setupweb.KEY).value
        assert st["done"] and not st.get("second") and not st.get("totp_pending")
        assert not s.query(AuthCredential).filter_by(pending=True).count()


# ------------------------------------------------------------------ R5-12 (A5-04, E5-03)
def test_signed_errors_stay_with_their_page_and_time(sr4_client, monkeypatch):
    from mailanalyzer.web import app as webapp
    r = sr4_client.post("/contacts", headers=ORIGIN, data={"name": "X", "new_address": "kein-adresse"})
    signed = str(r.url)
    assert "es=" in signed and "gültige E-Mail-Adresse" in r.text
    other_page = signed.replace("/contacts", "/settings", 1)
    assert "gültige E-Mail-Adresse" not in sr4_client.get(other_page).text      # another page
    assert "gültige E-Mail-Adresse" in sr4_client.get(signed).text
    monkeypatch.setattr(webapp, "ERROR_TTL", -1)
    page = sr4_client.get(signed)
    assert page.status_code == 200 and "gültige E-Mail-Adresse" not in page.text   # expired


def test_login_next_drops_error_texts():
    from mailanalyzer.web.authweb import safe_next
    assert safe_next("/contacts?error=Bitte+Passwort+senden&es=1.abc&view=x") == "/contacts?view=x"
    assert safe_next("/contacts?error=x") == "/contacts"


# ------------------------------------------------------------------ R5-19 (E5-01 … E5-16, B5-10)
def test_missing_original_offers_no_dead_actions(sr4_client):
    from test_sr4_backup import mail
    with sr4_client.app.state.factory() as s:
        m = mail(s, store=sr4_client.app.state.store)
        s.commit()
        mid, sha = m.id, m.sha256
    sr4_client.app.state.store.path(sha).unlink()
    pane = sr4_client.get(f"/messages/{mid}/pane").text
    assert f"/messages/{mid}/report" not in pane and "/compose?reply=" not in pane and "body-frame" not in pane
    r = sr4_client.get(f"/messages/{mid}/raw", headers={"accept-language": "en"})
    assert r.status_code == 404 and "<html" in r.text


def test_click_tracking_hints_in_english():
    from mailanalyzer.i18n import analysis
    out = analysis("angezeigt: a.example · Ziel: b.example (Klick-Tracking eines Versanddienstleisters)", "en")
    assert out == "shown: a.example · target: b.example (click tracking of a mailing service)"


def test_attachment_wording_follows_the_level():
    from mailanalyzer.web.app import _risky_attachments
    out = _risky_attachments([
        {"name": "tabelle.html", "findings": ["HTML-Anhang"], "path": "2", "level": "warn"},
        {"name": "rechnung.exe", "findings": ["Ausführbarer Dateityp .exe"], "path": "3", "level": "high"},
        {"name": "notiz.txt", "findings": [], "path": "4", "level": "info"},
        {"name": "alt.pdf.exe", "findings": ["Doppelte Endung"]},                 # an older result without levels
    ])
    assert out == {"path:2": "warn", "path:3": "high", "name:alt.pdf.exe": "high"}


def test_backup_password_form_stays_on_its_tab(sr4_client):
    r = sr4_client.post("/settings", headers=ORIGIN, data={"group": "backup_password", "backup_password": "a",
                                                          "backup_password2": "b"}, follow_redirects=False)
    assert "tab=backup" in r.headers.get("location", "")
