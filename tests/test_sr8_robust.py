"""Security review 8: a mail must not be able to stop the list or the worker (B8-11, B8-17)."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from mailanalyzer import compose, parsing
from mailanalyzer.analysis import PIPELINE_VERSION, AnalysisRunner
from mailanalyzer.models import Message, utcnow
from mailanalyzer.web.app import fmt_dt


def _mail(date: str = "Mon, 06 Jan 2025 10:00:00 +0100", ctype: str = "text/plain", body: str = "Hallo") -> bytes:
    return (f"From: A <a@example.org>\r\nTo: b@example.net\r\nSubject: s\r\nDate: {date}\r\n"
            f"Message-ID: <x@example.org>\r\nMIME-Version: 1.0\r\n"
            f"Content-Type: {ctype}; charset=utf-8\r\n\r\n{body}\r\n").encode()


# ------------------------------------------------------------------ B8-11 dates
@pytest.mark.parametrize("value", [
    "Fri, 31 Dec 9999 23:59:59 -2359",      # cannot be turned into UTC
    "Fri, 31 Dec 9999 23:59:59 +0000",      # cannot be shown one hour east of UTC
    "Thu, 01 Jan 2101 00:00:00 +0000",
    "Wed, 31 Dec 1969 23:59:59 +0000",
    "Mon, 01 Jan 1601 00:00:00 +0000",
])
def test_date_out_of_range_is_no_date(value):
    assert parsing._parse_date(value) is None
    assert parsing.summarize(_mail(value)).date is None


def test_date_in_range_is_kept():
    assert parsing._parse_date("Mon, 06 Jan 2025 10:00:00 +0100") == datetime(2025, 1, 6, 9, tzinfo=timezone.utc)
    assert parsing._parse_date("Thu, 01 Jan 1970 00:00:00 +0000").year == 1970
    assert parsing._parse_date("Fri, 31 Dec 2100 23:59:59 +0000").year == 2100
    assert parsing._parse_date("06 Jan 2025 10:00:00").tzinfo is timezone.utc


@pytest.mark.parametrize("dt", [datetime(9999, 12, 31, 23, 59, 59, tzinfo=timezone.utc), datetime(9999, 12, 31, 23, 59, 59),
                                datetime(1, 1, 1, tzinfo=timezone.utc), datetime(1, 1, 1)])
def test_fmt_dt_survives_the_edges(dt):
    for kw in ({}, {"short": True}, {"short": True, "with_time": True}):
        assert fmt_dt(dt, **kw)


def test_quote_head_of_a_mail_from_the_year_9999():
    assert compose._date_label({"date": ["Fri, 31 Dec 9999 23:59:59 -2359"]}, "de") == ("", "")


def test_failed_analysis_never_raises(factory, store, monkeypatch):
    with factory() as s:
        msg = Message(sha256="a" * 64, size=1, subject="s", first_seen_at=utcnow())
        s.add(msg)
        s.commit()
        mid = msg.id
    cfg = SimpleNamespace(analysis=SimpleNamespace(enabled=True, workers=1))
    runner = AnalysisRunner.__new__(AnalysisRunner)
    runner.config, runner.factory, runner.store = cfg, factory, store

    def boom(message_id):
        raise RuntimeError("module failed")
    monkeypatch.setattr(runner, "analyze_message", boom)

    # the row cannot be loaded (as with a timestamp the driver cannot read): skipped all the same
    from sqlalchemy.orm import Session
    real_get = Session.get

    def no_get(self, entity, ident, **kw):
        if entity is Message:
            raise ValueError("timestamp too large")
        return real_get(self, entity, ident, **kw)
    monkeypatch.setattr(Session, "get", no_get)
    runner._safe(mid)
    monkeypatch.setattr(Session, "get", real_get)
    with factory() as s:
        assert s.scalar(select(Message.analysis_version).where(Message.id == mid)) == PIPELINE_VERSION

    # nor does a database that is away end the thread
    def gone():
        raise RuntimeError("database away")
    monkeypatch.setattr(runner, "factory", gone)
    runner._safe(mid)


# ------------------------------------------------------------------ B8-17 HTML
def _fast(fn, *args, limit: float = 2.0):
    start = time.perf_counter()
    out = fn(*args)
    took = time.perf_counter() - start
    assert took < limit, f"{fn.__name__} took {took:.1f} s"
    return out


@pytest.mark.parametrize("piece", ["<", "<style>", "<style", "<script x", "<li", "<br ", "<head><", "</style>", "<a <"])
def test_html_of_many_openers_is_linear(piece):
    html = piece * (1_000_000 // len(piece))
    raw = _mail(ctype="text/html", body=html)
    _fast(parsing.summarize, raw)
    _fast(parsing.body_text, raw)
    _fast(compose.html_to_text, html)
    _fast(parsing.strip_tags, html)
    _fast(parsing.drop_elements, html, ("style", "script", "head"))


def test_tags_and_elements_are_removed_as_before():
    html = ('<html><head><title>T</title><STYLE type="text/css">p { color: red }</STYLE></head><body>'
            '<p>Eins <b>zwei</b></p><script>alert(1)</script><ul><li class="x">drei</li></ul>a &lt; b<br/>Ende</body></html>')
    assert compose.html_to_text(html) == "Eins zwei\n • drei\na < b\nEnde"
    text = parsing.body_text(_mail(ctype="text/html", body=html))
    assert "color" not in text and "alert" not in text
    assert text.split() == ["T", "Eins", "zwei", "drei", "a", "<", "b", "Ende"]
    assert parsing.summarize(_mail(ctype="text/html", body="<p>Hallo <i>du</i></p>")).snippet.strip() == "Hallo du"


def test_drop_elements_edges():
    d = parsing.drop_elements
    assert d("a<style>x</style>b<style>y</style >c", ("style",)) == "a b c"
    assert d("a<style>x", ("style",)) == "a<style>x"                      # never closed: left as it is
    assert d("a<script>1</script>b<style>x", ("style", "script")) == "a b<style>x"
    assert d("<styles>x</styles>", ("style",)) == "<styles>x</styles>"
    assert d("", ("style",)) == "" and d("kein HTML", ("style",)) == "kein HTML"


# ---- B8-01: a link the browser opens although it has no "//" ----------------------------------

@pytest.mark.parametrize("url", ["https:///evil.example/x", "https:/evil.example", "https:evil.example",
                                 "https:\\\\\\evil.example/", "HTTP:/\\evil.example"])
def test_host_of_a_link_without_two_slashes(url):
    from mailanalyzer.textnorm import browser_host
    assert browser_host(url)[0] == "evil.example"


def test_checks_run_on_a_link_without_two_slashes():
    from mailanalyzer.analysis.indicators import Link, check_link
    link = Link(href="https:///203.0.113.9/login", text="www.bank.example")
    titles = [f.title for f in check_link(link, set())]
    assert link.host == "203.0.113.9" and "Link auf eine IP-Adresse statt Domain" in titles
    nowhere = Link(href="https://", text="hier")
    assert [f.title for f in check_link(nowhere, set())] == ["Link ohne erkennbares Ziel"]
    assert check_link(Link(href="mailto:a@b.example"), set()) == []


# ---- B8-14: a character set Python refuses to decode with --------------------------------------

@pytest.mark.parametrize("charset", ["undefined", "utf-8\x00", "x-none"])
def test_body_with_a_charset_nobody_can_decode(charset):
    raw = (f'From: a@b.example\r\nSubject: Hallo\r\nContent-Type: text/plain; charset="{charset}"\r\n\r\n'
           "Gruesse\r\n").encode("latin-1")
    assert parsing.summarize(raw).subject == "Hallo"
    assert "Gruesse" in parsing.extract_body(raw).text


# --- B8-12, B8-13: long header fields ------------------------------------------------------
def _long(name: str, value: str) -> bytes:
    return (f"From: Anna <anna@example.org>\r\n{name}: {value}\r\nSubject: Hallo\r\n"
            "Message-ID: <lang@example.org>\r\n\r\nText\r\n").encode()


@pytest.mark.parametrize("raw", [
    _long("To", '"' * 100_000 + " <x@example.org>"),
    _long("Cc", "(" * 100_000 + " x@example.org"),
    _long("Subject", "=?utf-8?b?w6TDtsO8?= " * 5_000),
    ("From: " + "a" * 100_000 + " <anna@example.org>\r\nSubject: Hallo\r\n\r\nText\r\n").encode(),
    ("From: " + "a\r\n " * 50_000 + "<anna@example.org>\r\nSubject: Hallo\r\n\r\nText\r\n").encode(),
], ids=["to-quotes", "cc-comments", "subject-words", "from-word", "from-folded"])
def test_a_long_header_field_is_read_in_time(raw):
    summary = _fast(parsing.summarize, raw, limit=3.0)
    assert summary.subject.startswith(("Hallo", "äöü"))
    assert parsing.extract_body(raw).text.strip() == "Text"         # the body still starts where it did
    _fast(parsing.raw_headers, raw)
    _fast(parsing.parse_from, parsing.raw_from(raw))


def test_a_long_sender_line_keeps_its_address_when_it_fits():
    info = parsing.parse_from("x" * 5_000 + " <anna@example.org>")
    assert info.addr == "anna@example.org"
    two = parsing.parse_from("a@example.org " + "y" * 5_000 + " b@example.org")
    assert "2 Adressen" in two.problem


def test_three_hundred_recipients_stay_complete():
    people = ", ".join(f"person{i}@example.org" for i in range(300))
    raw = _long("To", people)
    msg = parsing._parse(raw)
    assert not any(isinstance(d, parsing.HeaderTooLong) for d in msg.defects)
    assert dict(parsing.raw_headers(raw))["To"].endswith("person299@example.org")


def test_a_cut_header_field_does_not_end_the_header_section():
    raw = ("From: Anna <anna@example.org>\r\nX-Lang: " + "z" * 9_995 + "\r\n \r\n\tmehr\r\n"
           + " " + "w" * 20_000 + "\r\nSubject: Danach\r\n\r\nText\r\n").encode()
    msg = parsing._parse(raw)
    assert any(isinstance(d, parsing.HeaderTooLong) for d in msg.defects)
    assert parsing.summarize(raw).subject == "Danach"
    assert len(str(msg["X-Lang"])) <= parsing.HEADER_MAX
