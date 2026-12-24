"""Formatted mail: cleaning, text version, quoting, sending (HTML editor)."""
from __future__ import annotations

import email
import re
from datetime import timedelta
from email import policy

from mailanalyzer import compose, composehtml
from mailanalyzer.db import session_scope
from mailanalyzer.models import Draft, Outgoing, utcnow

from test_compose import ME, ORIGIN, compose_url, web  # noqa: F401


HTML_MAIL = (b"From: Shop <news@shop.example>\r\nTo: me@web.de\r\nSubject: Angebot\r\n"
             b"Date: Tue, 4 Mar 2025 08:00:00 +0000\r\nMessage-ID: <h1@shop.example>\r\nMIME-Version: 1.0\r\n"
             b"Content-Type: text/html; charset=utf-8\r\n\r\n"
             b"<html><head><style>p{color:red}</style></head><body><p style='color:red'>Hallo <b>Welt</b></p>"
             b"<img src='https://track.example/p.gif'><a href='javascript:alert(1)'>klick</a>"
             b"<a href='https://shop.example/x'>Shop</a><script>alert(1)</script></body></html>\r\n")


# ------------------------------------------------------------------- cleaning
def test_clean_keeps_formatting_and_drops_everything_active():
    out = composehtml.clean(
        '<p onclick="x()" style="color:red">Hi <b>fett</b> <i>k</i></p><script>alert(1)</script>'
        '<img src="https://t.example/p.gif"><a href="javascript:alert(1)">a</a><a href="https://ok.example">b</a>'
        '<iframe src="https://x"></iframe><style>p{}</style><blockquote type="cite">q</blockquote>'
        '<form action="https://x"><input name="p"></form><!-- c -->')
    assert "<b>fett</b>" in out and "<i>k</i>" in out and '<blockquote type="cite">q</blockquote>' in out
    for bad in ("script", "onclick", "style", "img", "javascript", "iframe", "form", "input", "<!--"):
        assert bad not in out
    assert 'href="https://ok.example"' in out and 'rel="noopener noreferrer"' in out


def test_clean_refuses_huge_input():
    try:
        composehtml.clean("<p>" + "x" * (composehtml.MAX_HTML + 1) + "</p>")
    except ValueError:
        return
    raise AssertionError("no error")


def test_text_version_has_lists_quotes_and_links():
    text = composehtml.to_text('<p>Hallo <b>Anna</b>,</p><ul><li>eins</li><li>zwei</li></ul>'
                               '<ol start="3"><li>drei</li></ol><p><a href="https://x.example/a">hier</a> '
                               '<a href="https://y.example">https://y.example</a></p>'
                               '<p>Am 1.1. schrieb Bob:</p><blockquote type="cite"><p>alt<br>zeile</p></blockquote>')
    assert "Hallo Anna," in text
    assert "- eins\n- zwei" in text and "3. drei" in text
    assert "hier <https://x.example/a>" in text and "https://y.example <" not in text
    assert "> alt\n> zeile" in text


def test_text_to_html_quotes_and_escapes():
    html = composehtml.from_text("Hallo <b>\n\nAm 1.1. schrieb Bob:\n> alt\n>> älter")
    assert "&lt;b&gt;" in html and html.count("<blockquote") == 2
    assert composehtml.to_text(html).splitlines()[-1] == "> > älter"


# ------------------------------------------------------------------- quoting
def test_html_quote_has_no_images_styles_or_scripts():
    q = composehtml.quote(HTML_MAIL, "de")
    assert "<b>Welt</b>" in q and '<blockquote type="cite">' in q and "schrieb" in q
    for bad in ("img", "track.example", "style", "script", "javascript"):
        assert bad not in q
    assert "https://shop.example/x" in q


def test_red_mail_is_quoted_as_text():
    q = composehtml.quote(HTML_MAIL, "de", text_only=True)
    assert "<b>" not in q and "shop.example/x" not in q.split("schrieb")[0]


# ------------------------------------------------------------------- building
def test_built_mail_has_text_and_html_parts():
    html = composehtml.clean("<p>Hallo <b>Welt</b></p>")
    built = compose.build(ME, [("", "a@example.org")], [], [], "Test", composehtml.to_text(html), html=html,
                          attachments=[("a.txt", "text/plain", b"x")])
    msg = email.message_from_bytes(built.data, policy=policy.default)
    assert msg.get_content_type() == "multipart/mixed"
    alt = next(p for p in msg.walk() if p.get_content_type() == "multipart/alternative")
    types = [p.get_content_type() for p in alt.iter_parts()]
    assert types == ["text/plain", "text/html"]
    body = alt.get_body(("html",)).get_content()
    assert "<b>Welt</b>" in body and "<!DOCTYPE html>" in body
    assert "Hallo Welt" in alt.get_body(("plain",)).get_content()


def test_plain_mail_stays_single_part():
    built = compose.build(ME, [("", "a@example.org")], [], [], "Test", "Hallo")
    assert email.message_from_bytes(built.data, policy=policy.default).get_content_type() == "text/plain"


# ------------------------------------------------------------------- web flow
def _new_draft(web, query=""):  # noqa: F811
    r = web.get(compose_url(web, query), follow_redirects=False)
    return int(r.headers["location"].rsplit("/", 1)[1])


def test_setting_decides_the_format_of_new_mail(web):  # noqa: F811
    with session_scope(web.factory) as s:
        assert s.get(Draft, _new_draft(web)).body_html is None
    r = web.post("/settings", headers={**ORIGIN, "accept": "application/json"},
                 data={"group": "writing", "compose_format": "html", "reply_format": "plain"})
    assert r.status_code == 200
    draft_id = _new_draft(web)
    with session_scope(web.factory) as s:
        assert s.get(Draft, draft_id).body_html
    assert 'class="html-editor"' in web.get(f"/compose/{draft_id}").text
    with session_scope(web.factory) as s:   # replies: "always plain text"
        assert s.get(Draft, _new_draft(web, "reply=1")).body_html is None


def test_formatted_reply_quotes_the_original(web):  # noqa: F811
    web.post("/settings", headers={**ORIGIN, "accept": "application/json"},
             data={"group": "writing", "compose_format": "plain", "reply_format": "html"})
    with session_scope(web.factory) as s:
        html = s.get(Draft, _new_draft(web, "reply=1")).body_html
    assert '<blockquote type="cite">' in html and "anbei die Rechnung." in html


def test_saved_html_is_cleaned_and_sent_with_a_text_part(web):  # noqa: F811
    draft_id = _new_draft(web)
    fields = {"identity": "test|me@web.de", "to": "office@example.org", "subject": "Formatiert",
              "body": "egal", "body_html": '<p>Hallo <b>Bob</b><img src="https://t.example/p.gif"'
                                           ' onerror="alert(1)"></p><script>alert(1)</script>'}
    assert web.post(f"/compose/{draft_id}/save", headers=ORIGIN, json=fields).status_code == 200
    with session_scope(web.factory) as s:
        d = s.get(Draft, draft_id)
        assert d.body_html == "<p>Hallo <b>Bob</b></p>" and d.body.strip() == "Hallo Bob"
    r = web.post(f"/compose/{draft_id}/send", headers=ORIGIN, json={**fields, "confirm": True})
    assert r.status_code == 200
    with session_scope(web.factory) as s:
        s.get(Outgoing, r.json()["outgoing_id"]).send_after = utcnow() - timedelta(seconds=1)
    assert web.app.state.outbox.run_due() == 1
    sent = email.message_from_bytes(web.smtp.sent[-1][2], policy=policy.default)
    assert sent.get_content_type() == "multipart/alternative"
    html = sent.get_body(("html",)).get_content()
    assert "<b>Bob</b>" in html and "script" not in html and "t.example" not in html
    assert "Hallo Bob" in sent.get_body(("plain",)).get_content()


def test_switching_back_to_plain_text_clears_the_html(web):  # noqa: F811
    draft_id = _new_draft(web)
    base = {"identity": "test|me@web.de", "to": "a@example.org", "subject": "x"}
    web.post(f"/compose/{draft_id}/save", headers=ORIGIN, json={**base, "body": "a", "body_html": "<p>a</p>"})
    web.post(f"/compose/{draft_id}/save", headers=ORIGIN, json={**base, "body": "nur Text", "body_html": ""})
    with session_scope(web.factory) as s:
        d = s.get(Draft, draft_id)
        assert d.body_html is None and d.body == "nur Text"


# ------------------------------------------------------------------- robustness (SR4)
def test_deep_nesting_is_flattened_fast_and_keeps_the_text():
    import time

    from mailanalyzer.htmldepth import flatten
    from mailanalyzer.web.sanitize import sanitize_html
    cases = {"div": "<p>Rechnung</p>" + "<div>" * 150_000 + "Ende",
             "ul": "<p>Rechnung</p>" + "<ul><li>" * 100_000 + "Ende",
             "bq": "<blockquote>" * 40_000 + "Ende" + "<br>" * 50_000}
    for name, html in cases.items():
        t0 = time.monotonic()
        out = composehtml.clean(html)
        shown = sanitize_html(html, {})[0]
        text = composehtml.to_text(out)
        assert time.monotonic() - t0 < 15, name
        assert "Ende" in out and "Ende" in shown and "Ende" in text, name
    # ordinary mail comes out of the cleaner the same, even long mail without end tags
    for html in ("<p>a" * 2000, "<ul>" + "<li>a" * 2000 + "</ul>", "<table>" + "<tr><td>x" * 2000 + "</table>",
                 "<div><p>a</p></div>" * 2000, "<dl>" + "<dt>a<dd>b" * 500 + "</dl>"):
        assert composehtml.clean(flatten(html), limit=10**7) == composehtml.clean(html, limit=10**7)
        assert sanitize_html(flatten(html), {})[0] == sanitize_html(html, {})[0]


def test_list_start_and_relative_links_are_dropped():
    out = composehtml.clean('<ol start="²"><li>a</li></ol><ol start="99999999"><li>b</li></ol>'
                            '<ol start="3"><li>c</li></ol><a href="/x">rel</a><a href="//evil.example/">pr</a>'
                            '<a href="https://ok.example/">ok</a>')
    assert 'start="²"' not in out and "99999999" not in out and 'start="3"' in out
    assert 'href="/x"' not in out and "evil.example" not in out and 'href="https://ok.example/"' in out
    assert "3. c" in composehtml.to_text(out)


def test_text_version_is_linear_and_bounded():
    import time
    html = "<blockquote>" * 5_000 + "x<br>" * 200_000
    t0 = time.monotonic()
    text = composehtml.to_text(html)
    assert time.monotonic() - t0 < 10
    assert len(text) <= composehtml.MAX_TEXT + 1000
    assert text.splitlines()[0].count("> ") == 30          # "> " stops growing


def test_long_original_is_quoted_shortened_not_dropped(web, monkeypatch):  # noqa: F811
    web.post("/settings", headers={**ORIGIN, "accept": "application/json"},
             data={"group": "writing", "compose_format": "plain", "reply_format": "html"})
    monkeypatch.setattr(composehtml, "MAX_HTML", 8000)
    monkeypatch.setattr(compose, "original_text", lambda raw: "Zeile\n" * 5000)
    with session_scope(web.factory) as s:
        html = s.get(Draft, _new_draft(web, "reply=1")).body_html
    assert '<blockquote type="cite">' in html and "gekürzt" in html


def test_stale_editor_cannot_overwrite_a_newer_draft(web):  # noqa: F811
    draft_id = _new_draft(web)
    page = web.get(f"/compose/{draft_id}").text
    version = re.search(r'data-version="(\d+)"', page).group(1)
    base = {"identity": "test|me@web.de", "to": "a@example.org", "subject": "x"}
    r = web.post(f"/compose/{draft_id}/save", headers=ORIGIN, json={**base, "body": "neu", "version": version})
    assert r.status_code == 200 and r.json()["version"] != version
    r = web.post(f"/compose/{draft_id}/save", headers=ORIGIN, json={**base, "body": "alt", "version": version})
    assert r.status_code == 409 and r.json()["stale"]
    with session_scope(web.factory) as s:
        assert s.get(Draft, draft_id).body == "neu"


def test_text_part_always_follows_the_formatted_one(web):  # noqa: F811
    draft_id = _new_draft(web)
    base = {"identity": "test|me@web.de", "to": "a@example.org", "subject": "x"}
    web.post(f"/compose/{draft_id}/save", headers=ORIGIN, json={**base, "body_html": "<p>Echt</p>", "body": "x"})
    web.post(f"/compose/{draft_id}/save", headers=ORIGIN, json={"body": "Anderer Text"})
    with session_scope(web.factory) as s:
        assert s.get(Draft, draft_id).body.strip() == "Echt"


def test_oversized_stored_draft_opens_as_text(web):  # noqa: F811
    draft_id = _new_draft(web)
    with session_scope(web.factory) as s:
        d = s.get(Draft, draft_id)
        d.body_html, d.body = "<p>" + "x" * (composehtml.MAX_HTML + 10) + "</p>", "Text bleibt"
    r = web.get(f"/compose/{draft_id}")
    assert r.status_code == 200 and "Text bleibt" in r.text


def test_red_in_the_view_is_quoted_as_text(web, monkeypatch):  # noqa: F811
    """The quote follows the view's verdict (look-alike sender included), not only the list colour."""
    from types import SimpleNamespace

    from mailanalyzer import verdict as verdict_mod
    web.post("/settings", headers={**ORIGIN, "accept": "application/json"},
             data={"group": "writing", "compose_format": "plain", "reply_format": "html"})
    seen = []
    real = composehtml.quote
    monkeypatch.setattr(composehtml, "quote", lambda raw, lang, text_only=False, cut=None:
                        seen.append(text_only) or real(raw, lang, text_only, cut))
    monkeypatch.setattr(verdict_mod, "verdict", lambda *a, **k: SimpleNamespace(level="red"))
    _new_draft(web, "reply=1")
    monkeypatch.setattr(verdict_mod, "verdict", lambda *a, **k: SimpleNamespace(level="yellow"))
    _new_draft(web, "reply=1")
    assert seen == [True, False]


def test_outbox_follows_a_changed_configuration(web, monkeypatch):  # noqa: F811
    """Undo period and flagging of the original use the current settings (SR4 C-02)."""
    from mailanalyzer.web.app import apply_config
    box = web.app.state.outbox
    cfg = web.app.state.config
    new = cfg.model_copy(update={"compose": cfg.compose.model_copy(update={"undo_seconds": 3})})
    apply_config(web.app, new)
    assert box.config is new and box.actions.config is new
    draft_id = _new_draft(web)
    fields = {"identity": "test|me@web.de", "to": "a@example.org", "subject": "x", "body": "y", "confirm": True}
    now = utcnow()
    monkeypatch.setattr(box, "clock", lambda: now)      # a slow machine must not eat into the 3 seconds
    r = web.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields)
    assert r.status_code == 200 and r.json()["undo_seconds"] == 3
