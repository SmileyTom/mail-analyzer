"""Drafts and outbox live in the mail layout; top navigation and icons."""
from __future__ import annotations

from test_compose import ORIGIN, compose_url, web  # noqa: F401


def test_drafts_and_outbox_are_views_of_the_mail_page(web):  # noqa: F811
    r = web.get("/drafts", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/mail?view=drafts"
    assert web.get("/outbox", follow_redirects=False).headers["location"] == "/mail?view=outbox"
    url = web.get(compose_url(web, "reply=1"), follow_redirects=False).headers["location"]
    draft_id = int(url.rsplit("/", 1)[1])
    page = web.get("/mail?view=drafts").text
    assert 'class="sidebar"' in page and f"draft={draft_id}" in page and "Re: Rechnung" in page
    pane = web.get(f"/mail?view=drafts&draft={draft_id}").text
    assert f'href="/compose/{draft_id}"' in pane and f'action="/compose/{draft_id}/delete"' in pane
    # deleting from the view leads back to it
    r = web.post(f"/compose/{draft_id}/delete", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/mail?view=drafts"
    assert f"draft={draft_id}" not in web.get("/mail?view=drafts").text
    # a search from these views searches all mail
    assert "Rechnung" in web.get("/mail?view=drafts&q=Rechnung").text


def test_outbox_entry_shows_its_actions(web):  # noqa: F811
    url = web.get(compose_url(web, "reply=1"), follow_redirects=False).headers["location"]
    draft_id = int(url.rsplit("/", 1)[1])
    fields = {"identity": "test|me@web.de", "to": "office@example.org", "cc": "", "bcc": "",
              "subject": "Re: Rechnung", "body": "Danke!\n", "confirm": True}
    oid = web.post(f"/compose/{draft_id}/send", headers=ORIGIN, json=fields).json()["outgoing_id"]
    page = web.get("/mail?view=outbox").text
    assert f"out={oid}" in page and "wartet" in page
    pane = web.get(f"/mail?view=outbox&out={oid}").text
    assert f'action="/outbox/{oid}/cancel"' in pane and "office@example.org" in pane


def test_top_navigation_marks_the_current_page(web):  # noqa: F811
    assert 'href="/status" class="on" aria-current="page"' in web.get("/status").text
    page = web.get("/mail").text
    assert 'href="/" class="on"' in page and 'href="/status" class="on"' not in page
    assert '<symbol id="i-lock"' in page          # icons come from one sprite
