"""The look-alike check loads what it needs for a whole page at once (verdict.SenderFacts):
same answers as asking for every sender on its own, with a fixed number of queries."""

from __future__ import annotations

import os
import random
from datetime import timedelta

import pytest
from sqlalchemy import event, func, or_, select

from mailanalyzer import tenancy
from mailanalyzer.analysis.dmarccheck import org_domain
from mailanalyzer.compose import clear_domain_cache, known_addresses, known_domains, lookalikes
from mailanalyzer.contacts import find_address
from mailanalyzer.db import init_db, make_engine, make_session_factory
from mailanalyzer.models import Account, AppUser, Contact, ContactAddress, Message, Outgoing, grant, utcnow
from mailanalyzer.verdict import (_day, arrived, _domain, dmarc_ok_sql, is_known_sender, lookalike_ids, lookalike_sender,
                                  same_brand, verdict)

from test_web import client  # noqa: F401  (fixture)

PG_URL = os.environ.get("MA_TEST_PG_URL")
DOMAINS = ["shop.example", "sh0p.example", "shop.test", "mail.shop.example", "news.sh0p.example", "paketdienst.example",
           "paketdiemst.example", "paketdlenst.example", "amazon.de", "amazon.com", "arnazon.de", "bank-nord.example",
           "bank-nord.test", "bamk-nord.example", "a.b.bank-nord.example", "other.example", "sh_p.example"]


@pytest.fixture(params=["sqlite", pytest.param("postgres", marks=pytest.mark.skipif(
    not PG_URL, reason="needs MA_TEST_PG_URL"))])
def db(request, tmp_path):
    if request.param == "postgres":
        from tests.test_multi_user import _fresh_postgres
        _fresh_postgres(PG_URL)
        engine = make_engine(PG_URL)
    else:
        engine = make_engine(f"sqlite:///{tmp_path}/facts.db")
    init_db(engine)
    clear_domain_cache()
    yield make_session_factory(engine)
    clear_domain_cache()
    engine.dispose()


def _mail(n, addr, days_ago, **more):
    at = utcnow() - timedelta(days=days_ago)
    row = {"source": "imap", "auth_dmarc": "pass", "auth_dkim": "pass", "auth_spf": "pass", "content_risk": "ok",
           "analysis_version": 99, "date": at, "first_seen_at": at, **more}
    return Message(sha256=f"{n:064x}", size=1, from_addr=addr, from_name="Jemand", **row)


def _sent(s, *rcpts):
    s.add(Account(id="test", name="test", host="h", username="u", owner_id=1))
    s.flush()
    s.add(Outgoing(account_id="test", state="sent", rcpt_to=list(rcpts), envelope_from="me@example.org",
                   message_id=s.scalar(select(func.min(Message.id))), header_message_id="<1@example.org>",
                   send_after=utcnow()))


def _one_by_one(s, m) -> str | None:
    """The rule as it is written down, one question to the database at a time."""
    sender = (m.from_addr or "").lower()
    domain = _domain(sender)
    if not domain:
        return None
    org, known = org_domain(domain), known_domains(s)
    if not lookalikes(domain, known - {org}):
        return None
    sent = sender in known_addresses(s, [sender], received=False)
    if sent or find_address(s, sender) is not None:
        return None
    days = s.scalar(select(func.count(func.distinct(_day()))).where(
        func.lower(Message.from_addr) == sender, Message.source == "imap", dmarc_ok_sql(), Message.id < m.id))

    def first(d):
        d = d.replace("_", "\\_")
        return s.scalar(select(func.min(func.coalesce(Message.delivered_at, Message.first_seen_at))).where(
            Message.source == "imap", dmarc_ok_sql(),
            or_(func.lower(Message.from_addr).like("%@" + d, escape="\\"),
                func.lower(Message.from_addr).like("%." + d, escape="\\"))))
    for k in lookalikes(domain, known - {org}, same_name_ok=org in known or days >= 2):
        a, b = first(k), first(org)
        if not same_brand(org, k) and a is not None and (b is None or a < b):
            return k
    return None


@pytest.mark.parametrize("seed", range(4))
def test_same_answers_as_one_by_one(db, seed):
    rnd = random.Random(seed)
    with tenancy.system(), db() as s:
        for n in range(250):
            addr = f"{rnd.choice(['info', 'Service', 'a.b'])}@{rnd.choice(DOMAINS)}"
            at = rnd.uniform(0, 60)
            s.add(_mail(n, rnd.choice([addr] * 30 + [None, "ohne-adresse", "zwei@at@shop.example"]), at,
                        source=rnd.choice(["imap"] * 5 + ["upload"]),
                        auth_dmarc=rnd.choice(["pass"] * 5 + ["fail", None]),
                        auth_dmarc_delivery=rnd.choice([None, None, "pass", "fail"]),
                        delivered_at=rnd.choice([None, utcnow() - timedelta(days=at + 1)])))
        c = Contact(name="Kontakt", owner_id=1)
        s.add(c)
        s.flush()
        s.add(ContactAddress(contact_id=c.id, address="info@sh0p.example"))
        _sent(s, "Service@bamk-nord.example", "info@other.example")
        s.commit()
    with tenancy.as_user(1), db() as s:
        msgs = list(s.scalars(select(Message).order_by(Message.id)))
        expected = {m.id: _one_by_one(s, m) for m in msgs}
        assert any(expected.values()) and not all(expected.values())
        assert lookalike_ids(s, msgs) == {i for i, k in expected.items() if k}
        for m in msgs[::7]:
            assert lookalike_sender(s, m) == expected[m.id]
            if find_address(s, m.from_addr) is None:
                v = verdict(s, m, [], pending=False)
                assert v.lookalike == expected[m.id]
                assert v.known_sender == (not v.lookalike and is_known_sender(s, m.from_addr, arrived(m)))


def test_queries_do_not_grow_with_the_senders(db):
    with tenancy.system(), db() as s:
        for n, days in enumerate((40, 30)):
            s.add(_mail(n, "info@paketdienst.example", days))
        s.add_all(_mail(10 + n, f"x{n}@paketdienst{chr(97 + n % 26)}.example", 1) for n in range(60))
        s.commit()
    with tenancy.as_user(1), db() as s:
        msgs = list(s.scalars(select(Message).order_by(Message.id)))
        known_domains(s)
        counts, seen = [], []
        event.listen(s.get_bind(), "before_cursor_execute", lambda *a: seen.append(a[2]))
        for part in (msgs[2:5], msgs[2:]):
            seen.clear()
            assert lookalike_ids(s, part) == {m.id for m in part}
            counts.append(len(seen))
        assert counts[0] == counts[1] <= 4
        seen.clear()
        assert lookalike_ids(s, msgs[:2]) == set() and not seen      # nothing looks alike: nothing asked


@pytest.mark.real_access
def test_other_users_mail_does_not_count(db):
    with tenancy.system(), db() as s:
        s.add(AppUser(id=2, username="anna", role="user", created_at=utcnow()))
        mine = [_mail(1, "info@shop.example", 30), _mail(2, "info@shop.example", 20), _mail(3, "info@sh0p.example", 1)]
        anna = [_mail(4, "info@sh0p.example", 50), _mail(5, "info@sh0p.example", 40), _mail(6, "info@shop.example", 1)]
        s.add_all(mine + anna)
        s.flush()
        for uid, mails in ((1, mine), (2, anna)):
            for m in mails:
                grant(s, uid, m.id)
        s.commit()
        red = {1: mine[2].id, 2: anna[2].id}
    for uid in (1, 2, 1):       # each time only the own mail decides which of the two is the older one
        with tenancy.as_user(uid), db() as s:
            assert lookalike_ids(s, list(s.scalars(select(Message)))) == {red[uid]}


def test_a_page_checks_its_senders_once(client, monkeypatch):  # noqa: F811
    from mailanalyzer import verdict as rules
    made = []
    facts = rules.SenderFacts

    class Counted(facts):
        def __init__(self, *a, **k):
            made.append(1)
            super().__init__(*a, **k)
    monkeypatch.setattr(rules, "SenderFacts", Counted)
    assert client.get("/mail?view=all").status_code == 200
    assert len(made) == 1
    made.clear()
    with tenancy.as_user(1), client.app.state.factory() as s:
        mid = s.scalar(select(func.max(Message.id)))
    assert client.get(f"/messages/{mid}/pane").status_code == 200
    assert len(made) == 1
