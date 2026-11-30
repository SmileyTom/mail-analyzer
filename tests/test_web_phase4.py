from __future__ import annotations

from sqlalchemy import select

from mailanalyzer.db import session_scope
from mailanalyzer.models import Account, Setting

from test_web_actions import ORIGIN, web  # noqa: F401  (fixture)


def test_sidebar_hides_unconfigured_accounts_and_status_lists_them(web, factory):  # noqa: F811
    with session_scope(factory) as s:
        s.add(Account(id="gone", name="Altes Konto", host="h", username="u"))
    page = web.get("/mail?view=inbox").text
    assert 'data-account="test"' in page and "Altes Konto" not in page
    status = web.get("/status").text
    assert "Nicht mehr konfigurierte Konten" in status and "Altes Konto" in status


def test_folded_accounts_from_cookie(web):  # noqa: F811
    web.cookies.set("ma_fold", "test,other")
    page = web.get("/mail?view=inbox").text
    assert 'acc-group folded" data-account="test"' in page
    # the account of the open folder is never folded
    folder = page.split('href="/mail?folder=')[1].split('"')[0]
    page = web.get(f"/mail?folder={folder}").text
    assert page.count("acc-group folded") == 1
    # app.js stores the list URL-encoded ("test%2Cother")
    web.cookies.set("ma_fold", "test%2Cother")
    page = web.get(f"/mail?folder={folder}").text
    assert page.count("acc-group folded") == 1


def test_retry_button_writes_request(web, factory):  # noqa: F811
    with session_scope(factory) as s:
        s.get(Account, "test").last_error = "Anmeldung abgelehnt (x). …"
    assert "Erneut versuchen" in web.get("/status").text
    r = web.post("/accounts/test/retry", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303
    with factory() as s:
        assert s.get(Setting, "retry:test") is not None
    assert "Erneuter Versuch angefordert" in web.get("/status").text
    assert web.post("/accounts/nope/retry", headers=ORIGIN).status_code == 404


def test_compare_stats_and_indicators_tab(web):  # noqa: F811
    r = web.get("/compare?a=1&b=2")
    assert r.status_code == 200 and "Header-Reihenfolge" in r.text and "Test message 2" in r.text
    assert web.get("/compare?a=1&b=999").status_code == 404
    r = web.get("/stats?days=0&min=1")
    assert r.status_code == 200 and "Absender-Domains" in r.text
    assert web.get("/stats?days=5&sort=x&group=y").status_code == 200  # bad params fall back
    assert "Analyse steht noch aus" in web.get("/messages/1/pane?tab=indicators").text
    assert "Vergleichen" in web.get("/mail?view=inbox").text


def test_help_page(web):  # noqa: F811
    r = web.get("/help")
    assert r.status_code == 200 and "Tastaturkürzel" in r.text and "<kbd>e</kbd>" in r.text
    assert 'href="/help"' in web.get("/mail?view=inbox").text


def test_search_covers_uploads_unless_narrowed(web, factory):  # noqa: F811
    from mailanalyzer.models import Message, utcnow
    with factory() as s:
        s.add(Message(sha256="f" * 64, size=10, source="upload", subject="Hochgeladene Rechnung",
                      from_addr="x@upload.example", first_seen_at=utcnow()))
        s.commit()
    # default view is "Alle Posteingänge": the search still covers everything
    page = web.get("/mail", params={"q": "Rechnung"}).text
    assert "Hochgeladene Rechnung" in page and "scope-bar" in page
    # narrowed to the inbox view: uploads are not in any inbox
    page = web.get("/mail", params={"q": "Rechnung", "scope": "here"}).text
    assert "Hochgeladene Rechnung" not in page
    assert 'name="scope" value="here"' in page   # next search keeps the scope
    # no scope bar where the view already is "all"
    assert "scope-bar" not in web.get("/mail", params={"q": "Rechnung", "view": "all"}).text
