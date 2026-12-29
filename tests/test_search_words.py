"""Free text of the search: beginnings of words, phrases, exclusion, OR and senders.

The same searches must find the same mail on SQLite and – with MA_TEST_PG_URL –
on Postgres, where the index and the database function ma_search answer them."""

from __future__ import annotations

import os
from datetime import timedelta

import pytest
from types import SimpleNamespace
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
    "rechnung": "bill bills yearly reminder",       # "Jahresabrechnung": part of a word of the subject
    "RECHN": "bill bills yearly reminder",
    "stadtwerke": "bill reminder other",
    "rechnungen": "bills",
    '"rechnung"': "bill bills reminder",
    '"rechnunge"': "",
    '"ihre rechnung"': "bill reminder",
    "„ihre rechnung“": "bill reminder",
    '"rechnung ihre"': "",
    "ihre rechnung": "bill bills reminder",
    "re": "",                                       # under three characters: whole words
    "rechnung -mahnung": "bill bills yearly",
    '-"ihre rechnung"': "bills yearly other",
    "-rechnung": "other",
    'rechnung -"ihre rechnung"': "bills yearly",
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
    '-von:"anna berg" rechnung': "bill yearly reminder",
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
    assert _found(db, "rechnung", body=False) == "bill bills yearly"
    assert _found(db, "stadtwerke -rechnung", body=False) == "reminder other"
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
        assert s.scalars(stmt.order_by(search.rank(pq).desc())).all() == ["bill", "bills", "yearly", "reminder"]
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
@pytest.mark.parametrize("function,signature", [("ma_search", "text, text[]"), ("ma_find", "tsquery, text[]")])
def test_the_function_is_limited_to_the_caller(db, function, signature):
    call = text(f"SELECT count(*) FROM {function}('''rechnung'':*')")
    with db() as s:
        assert s.execute(call).scalar() == 3                       # system: all
        assert s.execute(text("SELECT has_function_privilege('ma_rls', '%s(%s)', 'EXECUTE')" % (function, signature))).scalar()
        assert not s.execute(
            text("SELECT has_function_privilege('public', '%s(%s)', 'EXECUTE')" % (function, signature))).scalar()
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
    assert mark("Müller, Mueller, Mu\u0308ller", "mueller") == "<mark>Müller</mark>, <mark>Mueller</mark>, <mark>Mu\u0308ller</mark>"
    assert mark("Café Straße", "cafe strasse") == "<mark>Café</mark> <mark>Straße</mark>"
    inside = search.terms(search.parse("rechnung"))
    assert str(_highlight("Jahresabrechnung", inside, True)) == "Jahresab<mark>rechnung</mark>"
    assert str(_highlight("Jahresabrechnung", inside)) == "Jahresabrechnung"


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


# ---------------------------------------------------------------- index of migration 0040
SPELLED = {   # name: subject, sender name, sender, recipients, attachments, body
    "umlaut": ("Größe für Herrn Müller", "Jörg", "joerg@laden.example", "info@ziel.example, chef@sub.ziel.example",
               "Angebot_März-2025.pdf\nfoto.jpg", "Grüne Äpfel aus dem Café, Hauptstraße 5"),
    "written": ("Groesse fuer Mueller", "Joerg", "x@anders.example", "ich@example.org", "", "Gruene Aepfel im Cafe, Hauptstrasse"),
    "apart": ("Mu\u0308ller", "Zoe\u0308", "y@anders.example", "ich@example.org", None, "nichts, a.ziel.example@post.example"),
}
SPELLED_CASES = {
    "müller": "umlaut written apart", "MUELLER": "umlaut written apart", "größe": "umlaut written", "groesse": "umlaut written",
    '"grüne äpfel"': "umlaut written", '"gruene aepfel"': "umlaut written", "gru": "umlaut written", "cafe": "umlaut written",
    "café": "umlaut written", "hauptstrasse": "umlaut written", "hauptstraße": "umlaut written", "zoe": "apart",
    '-"grüne äpfel"': "apart", "straße": "",                                       # inside a word of the text only
    "märz": "umlaut", "angebot": "umlaut", "Angebot_März-2025.pdf": "umlaut", "foto.jpg": "umlaut",
    "filename:maerz": "umlaut", "datei:foto": "umlaut", "-filename:foto": "written apart", "filename:laden": "",
    "betreff:mueller": "umlaut written apart", "von:joerg": "umlaut written",
    "ziel.example": "umlaut", "sub.ziel.example": "umlaut", "chef@sub.ziel.example": "umlaut", "@ziel.example": "umlaut",
    "chef": "umlaut", "laden": "umlaut",
}


@pytest.mark.real_access
def test_spellings_names_of_attachments_and_recipients(db):
    with db() as s:
        for i, (name, (subject, who, addr, to, files, body)) in enumerate(SPELLED.items()):
            m = Message(sha256=f"{i + 10:064d}", size=1, source="imap", message_id=name, subject=subject, from_name=who,
                        from_addr=addr, to_addrs=to, attachment_names=files, has_attachments=bool(files), body_text=body,
                        first_seen_at=utcnow())
            s.add(m)
            s.flush()
            grant(s, 1, m.id)
        s.commit()
    with tenancy.as_user(1), db() as s:
        got = {}
        for q in SPELLED_CASES:
            hits = set(s.scalars(search.apply(select(Message.message_id), q, search.backend(s))[0]).all())
            got[q] = " ".join(n for n in SPELLED if n in hits)
        assert got == SPELLED_CASES


@pytest.mark.skipif(not PG_URL, reason="needs MA_TEST_PG_URL")
@pytest.mark.real_access
@pytest.mark.parametrize("db", ["postgres"], indirect=True)
def test_an_archive_moves_to_the_new_index(db, tmp_path):
    """Until the new index is built the old one answers; an interrupted attempt is repeated."""
    from mailanalyzer import searchindex
    from mailanalyzer.migrations.versions import __path__ as versions
    from mailanalyzer.storage import RawStore
    import importlib.util
    import threading
    spec = importlib.util.spec_from_file_location("m0040", f"{list(versions)[0]}/0040_search_index.py")
    m0040 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m0040)
    engine = db.kw["bind"]

    def indexes():
        with engine.connect() as c:
            return set(c.execute(text("SELECT indexname FROM pg_indexes WHERE indexname IN "
                                      "('ix_message_fts', 'ix_message_words')")).scalars())
    assert indexes() == {"ix_message_words"}                 # a new database has it at once
    store = RawStore(tmp_path / "raw")
    raw = (b"Subject: x\r\nContent-Type: application/pdf\r\n"
           b"Content-Disposition: attachment; filename*=utf-8''Pru%CC%88fung.pdf\r\n\r\nx")
    with db() as s:
        s.execute(text("DROP INDEX ix_message_words"))
        s.execute(text(m0040.OLD_INDEX))
        first, second = s.scalars(select(Message).order_by(Message.id).limit(2)).all()
        first.sha256, first.has_attachments, second.has_attachments = store.put(raw), True, True    # the second file is gone
        s.commit()
    search._ready.discard(engine)
    with tenancy.as_user(1), db() as s:
        assert search.backend(s) == "postgresql-old"
        for q in ("rechnung", '"ihre rechnung"', "stadtwerke.example", "-rechnung", "service@stadt"):
            assert s.scalars(search.apply(select(Message.id), q, "postgresql-old")[0]).all(), q
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:      # as after an interruption
        c.execute(text(m0040.NEW_INDEX))
        c.execute(text("UPDATE pg_index SET indisvalid = false WHERE indexrelid = 'ix_message_words'::regclass"))
    with db() as s:
        assert search.backend(s) == "postgresql-old"
    searchindex.loop(db, store, threading.Event())
    assert indexes() == {"ix_message_words"}
    with tenancy.as_user(1), db() as s:
        assert search.backend(s) == "postgresql"
        assert s.scalars(search.apply(select(Message.attachment_names), "prüfung", "postgresql")[0]).all() == ["Prüfung.pdf"]
        assert s.scalar(select(Message.attachment_names).where(Message.has_attachments, Message.attachment_names == "")) == ""


@pytest.mark.skipif(not PG_URL, reason="needs MA_TEST_PG_URL")
@pytest.mark.parametrize("db", ["postgres"], indirect=True)
def test_app_and_database_fold_alike(db):
    words = ["Müller", "MÜLLER", "Mu\u0308ller", "Straße", "GRÖSSE", "Café", "Cafe\u0301", "ÇÑ", "Zoë", "naïve", "Ærø", "Привет", "ẞ"]
    with db() as s:
        for w in words:
            assert s.scalar(text("SELECT lower(ma_fold(:w))"), {"w": w}) == search.fold(w), w


def test_a_search_takes_twenty_words():
    """C8-01: a hundred words were a hundred conditions on every mail."""
    from mailanalyzer import search
    many = search.parse(" ".join(f"wort{i}" for i in range(100)) + ' -"nicht das" from:anna@example.org')
    assert len(many.text) == search.MAX_WORDS
    assert many.errors == [search.TOO_MANY_WORDS]
    assert many.filters == [("from", "anna@example.org", False)]         # filters still count
    assert not search.parse(" ".join(f"wort{i}" for i in range(20))).errors


@pytest.mark.skipif(not PG_URL, reason="needs MA_TEST_PG_URL")
def test_postgres_ends_a_statement_of_the_web_process():
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError
    from mailanalyzer.db import make_engine
    from mailanalyzer.web import app as webapp
    engine = make_engine(PG_URL, statement_seconds=1)
    try:
        with engine.connect() as c, pytest.raises(OperationalError) as caught:
            c.execute(text("SELECT pg_sleep(3)"))
    finally:
        engine.dispose()
    request = SimpleNamespace(url=SimpleNamespace(path="/x"), headers={"accept": "application/json"},
                              cookies={}, state=SimpleNamespace(), app=webapp.app)
    assert webapp._too_long(request, caught.value).status_code == 503
