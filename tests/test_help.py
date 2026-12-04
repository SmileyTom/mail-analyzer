"""The help center: pages in both languages, links and anchors, search index, overlay texts."""
import json

import pytest
from test_compose import web  # noqa: F401,F811

from mailanalyzer import help as helpdocs


@pytest.mark.parametrize("lang", ["de", "en"])
def test_every_page_exists_in_both_languages(lang):
    de = {p.stem for p in (helpdocs.ROOT / "de").glob("*.md")}
    own = {p.stem for p in (helpdocs.ROOT / lang).glob("*.md")}
    assert own == de
    sections = {sid for sid, _ in helpdocs.SECTIONS}
    for page in helpdocs.pages(lang).values():
        assert page.lang == lang, f"{page.id} falls back to German"
        assert page.section in sections, page.id
        assert page.title and page.summary, page.id


def test_anchors_are_the_same_in_both_languages():
    de, en = helpdocs.pages("de"), helpdocs.pages("en")
    for pid, page in de.items():
        assert {a for a, _, _ in page.headings} == {a for a, _, _ in en[pid].headings}, pid


@pytest.mark.parametrize("lang", ["de", "en"])
def test_help_links_and_anchors_resolve(lang):
    pages = helpdocs.pages(lang)
    for page in pages.values():
        for link in page.links:
            pid, _, anchor = link.partition("#")
            assert pid in pages, f"{page.id} → {link}"
            if anchor:
                assert f'id="{anchor}"' in pages[pid].html, f"{page.id} → {link}"


@pytest.mark.parametrize("lang", ["de", "en"])
def test_diagrams_exist_and_are_inert(lang):
    for page in helpdocs.pages(lang).values():
        for name in page.diagrams:
            svg = helpdocs.diagram_svg(name, lang)
            assert svg.startswith("<svg"), f"{page.id}: diagram {name}"
            assert "<script" not in svg and " on" not in svg.split(">", 1)[0] and "style=" not in svg


@pytest.mark.parametrize("lang", ["de", "en"])
def test_overlay_terms_point_into_the_help(lang):
    pages = helpdocs.pages(lang)
    terms = helpdocs.terms(lang)
    assert len(terms) >= 30
    for key, t in terms.items():
        assert t["title"] and t["text"], key
        assert t["more"].startswith("/help/"), key
        pid, _, anchor = t["more"][6:].partition("#")
        assert pid in pages, f"{key} → {t['more']}"
        if anchor:
            assert f'id="{anchor}"' in pages[pid].html, f"{key} → {t['more']}"


def test_markers_are_rendered():
    out = helpdocs.render("[[tip]]\nGut **so**.\n[[/tip]]\n\n[[details:Mehr]]\nText\n[[/details]]\n\n"
                          "Ergebnis [[pill:pass]], Taste [[key:⌘]], [DKIM](dkim#kurz), <b>roh</b>\n\n"
                          "## Titel {#fest}\n", "de")[0]
    assert '<div class="hint tip">' in out and "<strong>so</strong>" in out
    assert '<details class="expert"><summary>Mehr</summary>' in out and "</details>" in out
    assert '<span class="st s-pass">pass</span>' in out and "<kbd>⌘</kbd>" in out
    assert 'href="/help/dkim#kurz"' in out and 'id="fest"' in out
    assert "<b>" not in out                      # raw HTML stays text


def test_help_routes(web):  # noqa: F811
    client = web
    page = client.get("/help")
    assert page.status_code == 200 and "help-cards" in page.text and "/static/help.js" in page.text
    dkim = client.get("/help/dkim")
    assert dkim.status_code == 200 and 'aria-current="page"' in dkim.text and "<svg class=\"diagram\"" in dkim.text
    assert client.get("/help/does-not-exist").status_code == 404
    assert client.get("/help/../config").status_code == 404
    index = client.get("/help/index.json").json()
    assert any(i["id"] == "dmarc" for i in index)
    terms = client.get("/help/terms.json").json()
    assert "dkim" in terms and terms["dkim"]["more"].startswith("/help/")
    assert client.get("/help/shots/nope.webp").status_code == 404
    shot = helpdocs.shot_file("welcome-overview", "de")
    if shot:                                    # pictures are optional; when there, served and shown
        r = client.get(f"/help/shots/{shot.name}")
        assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
        assert f'src="/help/shots/{shot.name}?v=' in client.get("/help/welcome").text
    assert client.get("/help/shots/..%2Fde%2Fdkim.md").status_code == 404


def test_help_page_is_not_on_other_pages(web):  # noqa: F811
    client = web
    assert "/static/help.js" not in client.get("/settings").text
    assert json.loads(helpdocs.index_json("en"))[0]["t"]


# ------------------------------------------------------------------ explanations in the app
import re  # noqa: E402

from test_contacts import client as contacts_client, mail  # noqa: E402,F401

ORIGIN = {"origin": "http://testserver"}
SRC = helpdocs.ROOT.parent / "web" / "templates"


def test_every_key_used_in_the_app_has_an_explanation():
    terms = helpdocs.terms("de")
    used = set()
    for f in SRC.glob("*.html"):
        used |= set(re.findall(r'(?:help_link|hx|hx_attrs)\("([a-z0-9-]+)"', f.read_text(encoding="utf-8")))
    assert used and used <= set(terms), used - set(terms)
    assert set(helpdocs.TEXT_TERMS.values()) <= set(terms)


def _display(c, **extra):
    data = {"group": "display", "layout": "three_column", "theme": "light", "density": "comfortable",
            "page_size": "100", "visible_tabs": ["message", "auth"], **extra}
    assert c.post("/settings", headers={**ORIGIN, "accept": "application/json"}, data=data).json()["ok"]


def test_overlay_follows_the_settings(contacts_client):  # noqa: F811
    c = contacts_client
    with c.app.state.factory() as s:
        mid = mail(s, dmarc="fail", dkim=(), store=c.app.state.store).id
        s.commit()

    def head():
        return c.get("/mail").text.split("<body", 1)[0]
    # expert view (the default): explanations off, the "?" links lead into the help
    assert "/static/explain.js" not in head() and " explain" not in head()
    pane = c.get(f"/messages/{mid}/pane?tab=auth").text
    assert 'class="help-link" href="/help/dmarc"' in pane and "data-help=" not in pane
    # simple view: explanations on by default – script, marked terms and "?" with the overlay
    c.post("/settings/view", headers=ORIGIN, data={"back": "/mail"})
    assert " explain" in head() and "/static/explain.js" in head()
    pane = c.get(f"/messages/{mid}/pane").text
    assert 'data-help="traffic-light"' in pane
    # explanations switched off by the user
    _display(c, help_marks="on")
    assert "/static/explain.js" not in head()
    assert "data-help=" not in c.get(f"/messages/{mid}/pane").text
    # markers off as well: nothing at all
    _display(c)
    assert 'class="help-link"' not in c.get(f"/messages/{mid}/pane").text
