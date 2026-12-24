"""Free text of the search: beginnings of words, phrases, exclusion, OR and senders.

The same searches must find the same mail on SQLite and – with MA_TEST_PG_URL –
on Postgres, where the index and the database function ma_search answer them."""

from __future__ import annotations

import os
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from mailanalyzer import search, tenancy
from mailanalyzer.db import init_db, make_engine, make_session_factory
from mailanalyzer.models import AppUser, DecryptedText, Folder, Location, Message, grant, utcnow

from test_web_actions import web  # noqa: F401  (fixture)

PG_URL = os.environ.get("MA_TEST_PG_URL")

MAILS = {   # name: subject, sender name, sender, body
    "bill": ("Ihre Rechnung", "Stadtwerke", "service@stadtwerke.example", "Guten Tag"),
    "bills": ("Alle Rechnungen", "Anna Berg", "anna@berg.example", "Die Rechnung kommt an ihre neue Anschrift"),
    "yearly": ("Jahresabrechnung", "Hausverwaltung", "info@haus.example", "Anbei"),
    "reminder": ("Mahnung", "Stadtwerke", "service@mail.stadtwerke.example", "Ihre\n  Rechnung ist offen, E-Mail genügt"),
    "other": ("Einladung", "Verein", "verein@notstadtwerke.example", "Feier am 24.12.2026, it's fun: 100% C:\\temp foo_bar"),
}

CASES = {
    "rechnung": "bill bills reminder",
    "RECHN": "bill bills reminder",
    "rechnungen": "bills",
    '"rechnung"': "bill bills reminder",
    '"rechnunge"': "",
    '"ihre rechnung"': "bill reminder",
    "„ihre rechnung“": "bill reminder",
    '"rechnung ihre"': "",
    "ihre rechnung": "bill bills reminder",
    "re": "",                                       # under three characters: whole words
    "rechnung -mahnung": "bill bills",
    '-"ihre rechnung"': "bills yearly other",
    "-rechnung": "yearly other",
    'rechnung -"ihre rechnung"': "bills",
    "mahnung OR einladung": "reminder other",
    "ihre anna OR feier": "bills other",            # side by side binds closer than OR
    "OR mahnung OR": "reminder",
    "anna AND berg": "bills",
    "stadtwerke.example": "bill reminder",          # the domain and those below it, not "notstadtwerke"
    "@stadtwerke.example": "bill",
    "service@stadtwerke.example": "bill",
    "service@stadt": "bill",
    "-stadtwerke.example": "bills yearly other",
    "stadtwerke.example rechnung -mahnung": "bill",
    "stadtwerke.example OR feier": "bill reminder other",
    "e-mail": "reminder",
    "it's": "other",
    "100%": "other",
    "%": "",
    "foo_bar": "other",
    '"foo bar"': "other",
    "einladung - feier": "other",
    "feier & | ! :* ( '": "other",
    "\\ ' feier\\": "other",
    "from:stadtwerke rechnung": "bill reminder",
    "von:stadtwerke betreff:mahnung": "reminder",
    '-von:"anna berg" rechnung': "bill reminder",
    "subject:'ihre rechnung'": "bill",
}


@pytest.fixture(params=["sqlite"] + (["postgres"] if PG_URL else []))
def db(request, tmp_path):
    if request.param == "postgres":
        from tests.test_multi_user import _fresh_postgres
        _fresh_postgres(PG_URL)
    engine = make_engine(PG_URL if request.param == "postgres" else f"sqlite:///{tmp_path}/t.db")
    init_db(engine)
    factory = make_session_factory(engine)
    with factory() as s:
        s.add(AppUser(id=2, username="anna", role="user", created_at=utcnow()))
        for i, (name, (subject, who, addr, body)) in enumerate(MAILS.items()):
            m = Message(sha256=str(i) * 64, size=1, source="imap", message_id=name, subject=subject, from_name=who,
                        from_addr=addr, to_addrs="ich@example.org", body_text=body, first_seen_at=utcnow())
            s.add(m)
            s.flush()
            grant(s, 1, m.id)
        s.commit()
    yield factory
    engine.dispose()


def _found(factory, q: str, user: int = 1, **kw) -> str:
    with tenancy.as_user(user), factory() as s:
        stmt, _ = search.apply(select(Message.message_id), q, s.get_bind().dialect.name, **kw)
        hits = set(s.scalars(stmt).all())
    return " ".join(n for n in MAILS if n in hits)


@pytest.mark.real_access
def test_the_same_hits_on_every_database(db):
    assert {q: _found(db, q) for q in CASES} == CASES
    assert not any(_found(db, q, user=2) for q in CASES)          # nothing of somebody else's mail


@pytest.mark.real_access
def test_without_the_text_it_does_not_decide(db):
    """MCP below level "body": neither hits nor exclusions may tell what the text contains."""
    assert _found(db, "rechnung", body=False) == "bill bills"
    assert _found(db, "stadtwerke -rechnung", body=False) == "reminder"
    assert _found(db, "feier OR mahnung", body=False) == "reminder"
    assert _found(db, "stadtwerke.example", body=False) == "bill reminder"


@pytest.mark.real_access
def test_decrypted_text_follows_the_same_rules(db):
    with tenancy.as_user(1), db() as s:
        mid = s.scalar(select(Message.id).where(Message.message_id == "yearly"))
        s.add(DecryptedText(owner_id=1, message_id=mid, subject="Geheimer Plan", body_text="Treffen um acht",
                            created_at=utcnow()))
        s.commit()
    for q, expected in (("geheim", "yearly"), ('"geheimer plan" treffen', "yearly"), ('"plan geheimer"', ""),
                        ("-geheim", "bill bills reminder other"), ("hausverwaltung -treffen", ""),
                        ("treffen OR mahnung", "yearly reminder"), ("haus.example -geheim", "")):
        assert _found(db, q, decrypted_for=1) == expected, q
    assert _found(db, "geheim") == ""


@pytest.mark.real_access
def test_relevance_whole_words_before_beginnings_and_text(db):
    with tenancy.as_user(1), db() as s:
        stmt, pq = search.apply(select(Message.message_id), "rechnung", s.get_bind().dialect.name)
        assert s.scalars(stmt.order_by(search.rank(pq).desc())).all() == ["bill", "bills", "reminder"]
        # newer mail wins between equal hits only
        for name, days in (("bill", 900), ("bills", 1)):
            s.execute(text("UPDATE message SET date = :d WHERE message_id = :n").execution_options(all_users=True),
                      {"d": utcnow() - timedelta(days=days), "n": name})
        stmt, pq = search.apply(select(Message.message_id), '"rechnung" OR "rechnungen"', s.get_bind().dialect.name)
        assert s.scalars(stmt.order_by(search.rank(pq).desc())).all()[0] == "bills"
        assert search.rank(search.parse("-rechnung is:read")) is None
        s.rollback()


@pytest.mark.skipif(not PG_URL, reason="needs MA_TEST_PG_URL")
@pytest.mark.real_access
@pytest.mark.parametrize("db", ["postgres"], indirect=True)
def test_the_function_is_limited_to_the_caller(db):
    call = text("SELECT count(*) FROM ma_search('''rechnung'':*')")
    with db() as s:
        assert s.execute(call).scalar() == 3                       # system: all
        assert s.execute(text("SELECT has_function_privilege('ma_rls', 'ma_search(text, text[])', 'EXECUTE')")).scalar()
        assert not s.execute(
            text("SELECT has_function_privilege('public', 'ma_search(text, text[])', 'EXECUTE')")).scalar()
    for user, n in ((1, 3), (2, 0)):
        with tenancy.as_user(user), db() as s:
            assert s.execute(call).scalar() == n


def test_unread_counts_only_mail_in_a_folder(factory, as_admin):
    from mailanalyzer.models import Account
    with factory() as s:
        s.add(Account(id="box", name="Box", host="h", username="u"))
        s.flush()
        f = Folder(account_id="box", name="INBOX")
        s.add(f)
        s.flush()
        for i, (name, flags) in enumerate((("new", []), ("seen", ["\\Seen"]), ("gone", None))):
            m = Message(sha256=str(i) * 64, size=1, source="imap", subject=name, first_seen_at=utcnow())
            s.add(m)
            s.flush()
            if flags is not None:
                s.add(Location(message_id=m.id, folder_id=f.id, uidvalidity=1, uid=i + 1, flags=" ".join(flags),
                               first_seen_at=utcnow()))
        s.commit()
        for q, expected in (("is:unread", ["new"]), ("is:read", ["seen"])):
            assert s.scalars(search.apply(select(Message.subject), q, "sqlite")[0]).all() == [expected[0]], q


def test_filters_in_german_and_typing_errors():
    p = search.parse
    assert p("von:anna an:x@y.de betreff:a nach:2025-01-01 -vor:01.02.2025").filters == [
        ("from", "anna", False), ("to", "x@y.de", False), ("subject", "a", False), ("after", "2025-01-01", False),
        ("before", "01.02.2025", True)]
    assert search._date("01.02.2025") == search._date("2025-02-01") and search._date("31.02.2025") is None
    assert p('rechnung form:"Anna Berg" is:read').hints == [('from:"Anna Berg"', 'rechnung from:"Anna Berg" is:read')]
    assert p("-dikm:fail").hints == [("-dkim:fail", "-dkim:fail")]
    assert p("Absender:anna").hints == [("from:anna", "from:anna")]
    for plain in ("https://example.org/a", "re:hallo", "foo:bar", "12:30", '"form:anna"', "from:anna"):
        assert p(plain).hints == [], plain
    assert p("from:a OR from:b").errors and p("rechnung OR from:b").errors
    assert not p("rechnung OR mahnung from:b").errors


@pytest.mark.parametrize("q", ["", '"', "-", '-"', "OR", "from:", 'from:"', "„", "'", "::", '""', "-:", "\\", '"\\'])
def test_unfinished_input_is_no_error(factory, q):
    with factory() as s:
        stmt, pq = search.apply(select(Message.id), q, "sqlite")
        search.rank(pq)
        assert s.scalars(stmt).all() == []


def test_marks_hits_only():
    from mailanalyzer.web.app import _highlight

    def mark(t, q):
        return str(_highlight(t, search.terms(search.parse(q))))
    assert mark("Medien und die Dienste", "die") == "Medien und <mark>die</mark> <mark>Die</mark>nste"
    assert mark("Alle Rechnungen", "rechnung") == "Alle <mark>Rechnung</mark>en"
    assert mark("Alle Rechnungen", '"rechnung"') == "Alle Rechnungen"
    assert mark("Ihre\n Rechnung <b>", '"ihre rechnung"') == "<mark>Ihre\n Rechnung</mark> &lt;b&gt;"
    assert mark("info@firma.example", "firma.example") == "info@<mark>firma.example</mark>"
    assert mark("nichts", "-nichts") == "nichts"


def test_page_offers_the_filter_and_names_the_pages_by_order(web, factory):  # noqa: F811
    with factory() as s:
        for i in range(120):
            s.add(Message(sha256=f"{i:064d}", size=1, source="upload", subject=f"Rechnung {i}", date=utcnow(),
                          first_seen_at=utcnow()))
        s.commit()
    page = web.get("/mail", params={"q": "form:anna", "view": "all"}).text
    assert "Meintest du" in page and 'q=from%3Aanna"' in page
    page = web.get("/mail", params={"q": "rechn", "view": "all", "page": 1}).text
    assert "← Zurück" in page and "Neuere" not in page and "<mark>Rechn</mark>ung" in page
    page = web.get("/mail", params={"q": "rechn", "view": "all", "page": 1, "order": "date"}).text
    assert "← Neuere" in page and "← Zurück" not in page
