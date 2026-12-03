"""Statistics dashboard (security situation, authentication, mailbox overview)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from mailanalyzer import dashboard
from mailanalyzer.models import Account, AnalysisResult, Folder, Location, Message

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)


def add(s, mid, *, frm, name=None, dmarc="pass", dkim="pass", spf="pass", risk="ok", is_list=False,
        size=1000, att=False, minutes=0, results=None):
    m = Message(id=mid, sha256=f"{mid:064x}", size=size, source="imap", from_addr=frm, from_name=name,
                auth_dmarc=dmarc, auth_dkim=dkim, auth_spf=spf, content_risk=risk, analysis_version=9,
                is_list=is_list, has_attachments=att, date=NOW - timedelta(days=1, minutes=minutes),
                first_seen_at=NOW)
    s.add(m)
    s.flush()      # the mail first: analysis results refer to it
    s.add(Location(message_id=mid, folder_id=1, uidvalidity=1, uid=mid))
    for module, (status, result) in (results or {}).items():
        s.add(AnalysisResult(message_id=mid, module=module, status=status, result=result))


@pytest.fixture
def seeded(factory):
    with factory() as s:
        s.add(Account(id="privat", name="Privat", host="imap.example", username="me@example.org"))
        s.add(Folder(id=1, account_id="privat", name="INBOX"))
        tls_hop = {"from_ip": "192.0.2.1", "public_ip": True, "tls": "TLS1_3"}
        add(s, 1, frm="news@shop.example", is_list=True, att=True, size=5000, results={
            "dmarc": ("pass", {"from_domain": "shop.example", "org_domain": "shop.example", "effective_policy": "reject"}),
            "dkim": ("pass", {"signatures": [{"d": "shop.example", "s": "s1", "key": {"k": "ed25519", "bits": 256}}]}),
            "received": ("ok", {"hops": [tls_hop], "total_seconds": 4}),
            "indicators": ("ok", {"findings": []})})
        add(s, 2, frm="konto@paypa1-service.top", name="PayPal Service", dmarc="fail", risk="high", minutes=60,
            results={
                "dmarc": ("fail", {"from_domain": "paypa1-service.top", "org_domain": "paypa1-service.top",
                                   "effective_policy": "none"}),
                "dkim": ("fail", {"signatures": [{"d": "paypa1-service.top", "s": "x", "key": {"k": "rsa", "bits": 1024}}]}),
                "received": ("ok", {"hops": [{"from_ip": "198.51.100.9", "public_ip": True, "tls": None}],
                                    "total_seconds": 400}),
                "indicators": ("high", {"findings": [
                    {"level": "high", "title": "Angezeigter Link ≠ echtes Ziel"},
                    {"level": "high", "title": "Angezeigter Link ≠ echtes Ziel"},   # counted once per mail
                    {"level": "warn", "title": "URL-Kürzer verschleiert das Ziel"}]})})
        add(s, 3, frm="info@verein.example", dmarc="none", dkim="none", risk="warn", results={
            "dmarc": ("none", {"from_domain": "verein.example", "org_domain": "verein.example"})})
        s.commit()
    return factory


def test_dashboard_numbers(seeded):
    with seeded() as s:
        d = dashboard.build(s, 90, now=NOW)
    assert d.total == 3 and d.lights == {"green": 1, "red": 1, "yellow": 1}
    assert [b for b, _, _ in d.brands] == ["PayPal"]
    assert d.tricks[0][1] == 1 and "Link zeigt eine andere Adresse" in d.tricks[0][0]
    assert d.policies == {"reject": 1, "none": 1, "kein DMARC": 1}
    assert dict(d.weak_policy_domains).keys() == {"paypa1-service.top", "verein.example"}
    assert d.keys == {"Ed25519": 1, "RSA 1024": 1} and d.weak_keys == [("paypa1-service.top", "RSA 1024")]
    assert d.tls == {"all": 1, "none": 1} and d.tls_versions == {"TLS 1.3": 1}
    assert d.delay_median == 202 and d.delay_buckets == {"< 10 s": 1, "< 1 h": 1}
    assert d.newsletter_share == pytest.approx(100 / 3)
    month = NOW.strftime("%Y-%m")
    assert d.auth_by_month[0][0] == month and round(d.auth_by_month[0][1]["dmarc"]) == 33
    assert sum(map(sum, d.heatmap)) == 3
    acc = next(r for r in d.storage if r["account"] == "privat")
    assert acc["messages"] == 3 and acc["bytes"] == 7000 and acc["with_attachments"] == 1
    assert acc["attachment_bytes"] == 5000
    rows = dashboard.rows(d)
    assert rows["brand_rows"][0][2].endswith("from%3Apaypa1-service.top")
    assert rows["key_rows"][0][3] in ("key-ok", "key-weak")
    # period filter and account filter
    with seeded() as s:
        assert dashboard.build(s, 90, account="other", now=NOW).total == 0
        assert dashboard.build(s, 0, now=NOW + timedelta(days=400)).total == 3


def test_newsletter_flag_backfill(factory, store):
    raw = b"From: a@b.example\r\nList-Unsubscribe: <mailto:u@b.example>\r\nSubject: x\r\n\r\nhi\r\n"
    plain = b"From: a@b.example\r\nSubject: y\r\n\r\nhi\r\n"
    with factory() as s:
        for i, r in enumerate((raw, plain), 1):
            s.add(Message(id=i, sha256=store.put(r), size=len(r), source="imap", first_seen_at=NOW))
        s.commit()
    assert dashboard.backfill_lists(factory, store) == 2
    with factory() as s:
        assert [s.get(Message, i).is_list for i in (1, 2)] == [True, False]


def test_stats_page_shows_dashboard(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from mailanalyzer.config import AppConfig
    from mailanalyzer.web import app as webapp
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.delenv("MA_AUTH_PASSWORD", raising=False)
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    with TestClient(webapp.app) as c:
        page = c.get("/stats").text
    for title in ("Sicherheitslage", "Ampel pro Monat", "Häufigste Tricks", "Vorgetäuschte Firmen",
                  "Schutzniveau der Absender", "DKIM-Schlüssel", "Verschlüsselung beim Transport",
                  "Wann kommen Mails?", "Zustelldauer", "Größte Absender", "Speicher", "Absender-Domains im Detail"):
        assert title in page, title
