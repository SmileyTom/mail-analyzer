"""The page around a search: active filters, number of hits, ways out of an empty
result, suggestions while typing and the filter form."""

from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta, timezone

import pytest

from mailanalyzer import i18n, search
from mailanalyzer.models import AppUser, Contact, ContactAddress, Message, Tag, grant, utcnow
from mailanalyzer.web import searchweb

from test_web_actions import web  # noqa: F401  (fixture)


@pytest.fixture
def mails(web, factory):  # noqa: F811
    with factory() as s:
        for i, (subject, name, addr, day) in enumerate((
                ("Rechnung Mai", "Anna Berg", "anna@berg.example", 1), ("Rechnung Juni", "Anna Berg", "anna@berg.example", 40),
                ("Mahnung", "Stadtwerke", "rechnung@stadt.example", 2))):
            s.add(Message(sha256=f"{i:064d}", size=1, source="upload", subject=subject, from_name=name, from_addr=addr,
                          date=datetime(2025, 6, 30, tzinfo=timezone.utc) - timedelta(days=day), first_seen_at=utcnow()))
        c = Contact(name="Anna Berg")
        s.add_all([c, Tag(name="Wichtig & eilig")])
        s.flush()
        s.add(ContactAddress(contact_id=c.id, address="anna@berg.example"))
        s.commit()
    return web


def _page(web, q, **kw) -> str:  # noqa: F811
    r = web.get("/mail", params={"q": q, "view": "all", **kw})
    assert r.status_code == 200
    return html.unescape(r.text)


# ---------------------------------------------------------------- parts of a search
@pytest.mark.parametrize("q,part,rest", [
    ('rechnung from:"Anna Berg" is:unread', 1, "rechnung is:unread"), ("from:a", 0, ""), ("a OR b", 1, "a"),
    ("a OR b", 0, "b"), ('-"a  b"  c:d', 0, "c:d"), ("a OR b OR c", 1, "a OR c"), ("x a OR b", 2, "x a")])
def test_a_part_can_be_taken_out(q, part, rest):
    assert search.without(q, search.parse(q).parts[part]) == rest


def test_filters_are_written_into_the_search():
    w = search.with_filters
    assert w("rechnung", {"from": "Anna Berg", "has:attachment": "1"}) == 'rechnung from:"Anna Berg" has:attachment'
    assert w('von:x "ihre rechnung" from:y', {"from": "z"}) == '"ihre rechnung" from:y'.join(["from:z ", ""])
    assert w("a from:x b", {"from": ""}) == "a b"
    assert w("a von:x b", {"from": "x"}) == "a von:x b"                       # unchanged: as it was typed
    assert w("is:ungelesen is:markiert", {"is:unread": "", "is:flagged": "1"}) == "is:markiert"
    assert w("-from:x", {"from": "y"}) == "-from:x from:y"
    for odd in ('say "hi"', "back\\slash", "it's", "„x“", 'a"', "x" * 50):
        assert search.parse(w("", {"tag": odd})).filters == [("tag", odd, False)]


def test_the_form_reads_and_writes_the_same_days():
    q = searchweb.form_query("", {"since": "2025-01-01", "until": "2025-01-31"})
    assert q == "after:2025-01-01 before:2025-02-01"                          # up to and including the last day
    v = searchweb.form_values(q)
    assert (v["since"], v["until"]) == ("2025-01-01", "2025-01-31")
    assert searchweb.form_query("nach:01.02.2025 x", {"since": "2025-02-01", "until": ""}) == "nach:01.02.2025 x"
    assert searchweb.form_query("before:9999-12-31", {"until": "9999-12-31", "since": "quatsch"}) == ""
    assert searchweb.form_query("dkim:fail x", {"from": ""}) == "dkim:fail x"   # simple view: not sent, not touched


# ---------------------------------------------------------------- page
def test_hits_and_active_filters(mails):
    page = _page(mails, "rechnung von:anna -has:attachment")
    assert "„rechnung“" in page and "· 2 Mails</span>" in page
    chips = re.findall(r'class="filter-chip tf-link" href="([^"]*)".*?class="tf-name">([^<]*)<', page)
    assert [c[1] for c in chips] == ["Von: anna", "Nicht: Mit Anhang"]
    assert "q=rechnung+-has" in chips[0][0] and "q=rechnung+von%3Aanna" in chips[1][0]
    assert "· 1 Mail</span>" in _page(mails, "mahnung")
    assert 'class="hits' not in html.unescape(mails.get("/mail?view=all").text)
    # found by the address only: the row says so
    assert "Stadtwerke <<mark>rechnung</mark>@stadt.example>" in _page(mails, "rechnung")


def test_markup_in_a_search_stays_text(mails):
    raw = mails.get("/mail", params={"q": 'from:"<b>x</b>" <i>y', "view": "all"}).text
    assert "<b>x" not in raw and "<i>y" not in raw


def test_nothing_found_names_what_would_help(mails):
    page = _page(mails, "rechnung from:stadt after:2025-06-29")
    ways = dict(re.findall(r'<li><a class="tf-link" href="[^"]*">([^<]*)</a> <span class="muted">([^<]*)<', page))
    assert ways == {"Ohne „Ab: 29.06.2025“": "1 Mail", "Ohne „Von: stadt“": "1 Mail"}
    page = _page(mails, "mahnung", view="inbox", scope="here")
    assert re.search(r'scope=all[^"]*">Überall suchen</a> <span class="muted">1 Mail<', page)
    page = _page(mails, "gibtesnicht")
    assert "Prüfe die Schreibweise" in page and 'class="ways"' not in page


# ---------------------------------------------------------------- suggestions
def _suggest(web, t, longer=""):  # noqa: F811
    return web.get("/mail/suggest", params={"t": t, "longer": longer}).json()["suggestions"]


def test_suggestions(mails):
    got = [(s["kind"], s["insert"]) for s in _suggest(mails, "ann")]
    assert got[:2] == [("contact", 'contact:"Anna Berg"'), ("sender", "from:anna@berg.example")]
    both = _suggest(mails, "berg", "anna berg")
    assert both[0]["insert"] == 'contact:"Anna Berg"' and both[0]["both"]
    assert [s["insert"] for s in _suggest(mails, "tag:wich")] == ['tag:"Wichtig & eilig"']
    assert [s["insert"] for s in _suggest(mails, "von:stadt")] == ["from:rechnung@stadt.example"]
    assert [s["insert"] for s in _suggest(mails, "to:stadt")] == ["to:rechnung@stadt.example"]
    assert "is:unread" in [s["insert"] for s in _suggest(mails, "unge")]
    assert "from:" in [s["insert"] for s in _suggest(mails, "von")]
    assert {"insert": "dkim:fail", "kind": "filter", "text": "dkim:fail", "detail": "", "open": False} in _suggest(mails, "dkim:f")
    assert [s["insert"] for s in _suggest(mails, "-is:unr")] == ["-is:unread"]
    assert len(_suggest(mails, "")) == searchweb.STARTERS
    assert _suggest(mails, "%") == [] and _suggest(mails, "http://x") == []


def test_every_suggestion_is_a_valid_search(mails, factory, as_admin):
    today = date(2025, 6, 30)
    with factory() as s:
        for t in ("", "a", "is:", "has:", "after:", "risk:", "contact:", "account:", "dmarc:", "arc:", "mahn", "anna"):
            for row in searchweb.suggest(s, t, "", True, {"test": "Test"}, today):
                if not row.get("open"):
                    pq = search.apply(search.select(Message.id), row["insert"], "sqlite")[1]
                    assert pq.filters and not (pq.errors or pq.hints or pq.alternatives), row


@pytest.mark.real_access
def test_suggestions_are_the_users_own(factory):
    from mailanalyzer import tenancy
    with factory() as s:
        s.add(AppUser(id=2, username="bob", role="user", created_at=utcnow()))
        s.add(Tag(owner_id=2, name="geheimtag"))
        s.add(Contact(owner_id=2, name="Geheimkontakt"))
        m = Message(sha256="9" * 64, size=1, source="imap", from_addr="geheim@x.example", from_name="Geheim",
                    first_seen_at=utcnow())
        s.add(m)
        s.flush()
        grant(s, 2, m.id)
        s.commit()
    for user, n in ((1, 0), (2, 3)):
        with tenancy.as_user(user), factory() as s:
            assert len(searchweb.suggest(s, "geheim", "", True, {}, date.today())) == n


# ---------------------------------------------------------------- filter form
def test_filter_form(mails):
    form = html.unescape(mails.get("/mail/filter", params={"q": 'rechnung from:"Anna Berg" is:ungelesen tag:weg dkim:fail'}).text)
    assert 'name="from" value="Anna Berg"' in form and 'name="unread" value="1" checked' in form
    assert '<option value="weg" selected>' in form and '<option value="fail" selected>' in form     # also unknown ones
    q = mails.get("/mail/query", params={"q": "rechnung from:x", "from": "", "tag": "Wichtig & eilig", "flagged": "1"}).json()["q"]
    assert q == 'rechnung tag:"Wichtig & eilig" is:flagged'


def test_simple_view_has_no_technical_fields(mails, monkeypatch):
    from mailanalyzer.web import app as webapp
    real = webapp.effective_ui
    monkeypatch.setattr(webapp, "effective_ui", lambda *a: real(*a).model_copy(update={"view": "simple"}))
    assert 'name="dkim"' not in mails.get("/mail/filter").text
    assert _suggest(mails, "dkim") == []


def test_texts_are_translated():
    texts = {*searchweb.LABELS.values(), *searchweb.WHOLE.values(), *searchweb.DATES, "Überall suchen", "Ohne Tag-Filter",
             "Ohne „{part}“", *(o[1] for o in searchweb.OFFERS)} - {"DKIM", "SPF", "DMARC", "ARC"}
    assert sorted(t for t in texts if t not in i18n.EN) == []
