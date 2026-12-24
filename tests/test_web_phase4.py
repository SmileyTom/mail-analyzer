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
    assert "Nicht mehr eingerichtete Postfächer" in status and "Altes Konto" in status


def test_folded_accounts_from_cookie(web):  # noqa: F811
    web.cookies.set("ma_fold", "test,other")
    page = web.get("/mail?view=inbox").text
    assert 'acc-group fold-group folded" data-account="test"' in page
    # the account of the open folder is never folded
    folder = page.split('href="/mail?folder=')[1].split('"')[0]
    page = web.get(f"/mail?folder={folder}").text
    assert page.count("acc-group fold-group folded") == 1
    # app.js stores the list URL-encoded ("test%2Cother")
    web.cookies.set("ma_fold", "test%2Cother")
    page = web.get(f"/mail?folder={folder}").text
    assert page.count("acc-group fold-group folded") == 1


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
    assert r.status_code == 200 and "Tastaturkürzel" in r.text and "/help/shortcuts" in r.text
    assert "<kbd>e</kbd>" in web.get("/help/shortcuts").text
    assert 'href="/help"' in web.get("/mail?view=inbox").text


def test_search_covers_uploads_unless_narrowed(web, factory):  # noqa: F811
    from mailanalyzer.models import Message, utcnow
    with factory() as s:
        s.add(Message(sha256="f" * 64, size=10, source="upload", subject="Hochgeladene Rechnung",
                      from_addr="x@upload.example", first_seen_at=utcnow()))
        s.commit()
    # default view is "Alle Posteingänge": the search still covers everything
    page = web.get("/mail", params={"q": "Rechnung"}).text
    assert "Hochgeladene <mark>Rechnung</mark>" in page and "Suchen in: Überall" in page
    # narrowed to the inbox view: uploads are not in any inbox
    page = web.get("/mail", params={"q": "Rechnung", "scope": "here"}).text
    assert "Hochgeladene" not in page
    assert 'name="scope" value="here"' in page   # next search keeps the scope
    # sidebar highlight follows the list: "All messages" while searching everywhere
    page = web.get("/mail", params={"q": "Rechnung"}).text
    assert 'nav active" href="/mail?view=all"' in page and 'nav active" href="/mail?view=inbox"' not in page
    page = web.get("/mail", params={"q": "Rechnung", "scope": "here"}).text
    assert 'nav active" href="/mail?view=inbox"' in page
    # no choice where the view already is "all"
    assert "Suchen in" not in web.get("/mail", params={"q": "Rechnung", "view": "all"}).text


def test_backup_section_warnings_and_requests(web, factory, monkeypatch):  # noqa: F811
    from mailanalyzer.backup import REQUEST_KEY, STATUS_KEY, get_setting, update_setting
    from mailanalyzer.models import utcnow
    from mailanalyzer.web import app as webapp
    monkeypatch.setattr(webapp.app.state.config.backup, "enabled", True)
    monkeypatch.setenv("MA_BACKUP_DIR", "/Users/x/Library/Mobile\\ Documents/com\\~apple\\~CloudDocs/B")
    page = web.get("/status").text
    assert "meldet sich nicht" in page and "Backslash" in page
    update_setting(factory, STATUS_KEY, heartbeat_at=utcnow().isoformat(), ok=False, error="7z kaputt",
                   finished_at=utcnow().isoformat())
    monkeypatch.setenv("MA_BACKUP_DIR", "/Users/x/Library/Mobile Documents/com~apple~CloudDocs/B")
    page = web.get("/status").text
    assert "meldet sich nicht" not in page and "Backslash" not in page
    assert "fehlgeschlagen: 7z kaputt" in page and "liegt in einem Cloud-Ordner" in page
    r = web.post("/backup/request", headers=ORIGIN, data={"kind": "verify"}, follow_redirects=False)
    assert r.status_code == 303 and get_setting(factory, REQUEST_KEY)["kind"] == "verify"
    assert "Angefordert" in web.get("/status").text
    assert web.post("/backup/request", headers=ORIGIN, data={"kind": "rm"}).status_code == 400


def test_search_relevance_order_and_highlight(web, factory):  # noqa: F811
    from mailanalyzer.models import Message, utcnow
    from datetime import timedelta
    now = utcnow()
    with factory() as s:
        # newer mail mentions the word only in the body, older one in the subject
        s.add(Message(sha256="a" * 64, size=1, source="upload", subject="Allgemeines", date=now,
                      snippet="Hallo", body_text="Lorem ipsum " * 30 + "die Steuererklärung liegt bei",
                      first_seen_at=now))
        s.add(Message(sha256="b" * 64, size=1, source="upload", subject="Steuererklärung 2025",
                      date=now - timedelta(days=30), first_seen_at=now))
        s.commit()
    page = web.get("/mail", params={"q": "steuererklärung"}).text
    # subject hit ranks above the newer body-only hit
    assert page.index("<mark>Steuererklärung</mark> 2025") < page.index("Allgemeines")
    # the body passage with the word is shown instead of the plain snippet
    assert "die <mark>Steuererklärung</mark> liegt bei" in page
    assert "Relevanz" in page
    by_date = web.get("/mail", params={"q": "steuererklärung", "order": "date"}).text
    assert by_date.index("Allgemeines") < by_date.index("<mark>Steuererklärung</mark> 2025")
    assert 'name="order" value="date"' in by_date
    # HTML in mail data stays escaped
    with factory() as s:
        s.add(Message(sha256="c" * 64, size=1, source="upload", subject="<b>x</b> steuererklärung",
                      first_seen_at=now))
        s.commit()
    page = web.get("/mail", params={"q": "steuererklärung"}).text
    assert "&lt;b&gt;x&lt;/b&gt; <mark>steuererklärung</mark>" in page


def test_backup_folder_in_a_cloud_folder_is_recognised():
    from mailanalyzer.web.app import in_cloud_folder
    for path in ("/Users/x/Library/Mobile Documents/com~apple~CloudDocs/B",
                 "/Users/x/Library/CloudStorage/OneDrive-Persönlich/B", "C:\\Users\\x\\OneDrive\\MailBackup",
                 "/home/x/Dropbox/backup", "/Users/x/Nextcloud/Mail"):
        assert in_cloud_folder(path), path
    for path in ("/Users/x/MailBackup", "", "/srv/backup", "D:/Sicherung"):
        assert not in_cloud_folder(path), path
