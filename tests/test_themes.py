"""Colour themes: palettes, pale and font size on <html>, custom themes from the AI
(only checked colour values), the traffic-light colours untouched."""
from __future__ import annotations

from mailanalyzer import themes
from mailanalyzer.config import UIConfig

from test_contacts import client  # noqa: F401

ORIGIN = {"origin": "http://testserver"}


def _display(client, **extra):  # noqa: F811
    data = {"group": "display", "layout": "three_column", "theme": "light", "density": "comfortable",
            "page_size": "100", "visible_tabs": ["message"], "explain_simple": "on", "help_marks": "on", **extra}
    r = client.post("/settings", headers={**ORIGIN, "accept": "application/json"}, data=data)
    assert r.status_code == 200 and r.json()["ok"], r.text


def test_palette_pale_and_font_size_are_set_on_the_page(client):  # noqa: F811
    _display(client, palette="rainbow", pale="on", font_size="large")
    page = client.get("/mail").text
    assert 'class="theme-light pale font-l' in page and 'data-palette="rainbow"' in page
    _display(client, palette="does-not-exist")          # unknown: back to the default, nothing breaks
    assert 'data-palette="standard"' in client.get("/mail").text


def test_custom_theme_is_checked_and_served_as_stylesheet(client, monkeypatch):  # noqa: F811
    client.post("/settings/ai/providers", headers=ORIGIN, data={"kind": "ollama", "level": "meta", "model": "m"})
    seen = []

    def fake_complete(cfg, system, prompt, max_tokens=4000, learn=None):
        seen.append(prompt)
        return ('Hier: {"name": "Meer </style><script>", "light": {"accent": "#ffffff", "bg": "#000000", '
                '"fg": "#eeeeee", "evil": "red;}body{display:none"}, "dark": {"accent": "#101010"}}')
    monkeypatch.setattr("mailanalyzer.assistant.complete", fake_complete)
    r = client.post("/settings/theme/ai", headers=ORIGIN, json={"description": "ruhiges Meer"}).json()
    assert r["ok"] and seen == ["<description>ruhiges Meer</description>"]       # nothing but the description
    t = r["theme"]
    assert set(t["light"]) == set(themes.KEYS) and "evil" not in t["light"]
    assert themes.contrast(t["light"]["fg"], t["light"]["bg"]) >= 7          # unreadable values are fixed
    assert themes.contrast(t["light"]["accent"], "#ffffff") >= 4.5
    assert themes.contrast(t["dark"]["accent"], t["dark"]["bg"]) >= 4.5
    assert client.post("/settings/theme/custom", headers=ORIGIN, json={"theme": t}).json()["ok"]
    page = client.get("/settings?tab=display").text
    css = client.get("/theme.css").text
    import hashlib
    assert f'data-palette="custom:{t["id"]}"' in page           # the URL changes with the colours (SR6 E6-03)
    assert f'/theme.css?v={hashlib.sha256(css.encode()).hexdigest()[:12]}' in page
    assert "<" not in css and "display:none" not in css
    for var in ("--good:", "--bad:", "--caution:", "--neutral:"):   # the traffic light is never themed
        assert var not in css
    # other display changes keep the saved theme
    _display(client, palette=f"custom:{t['id']}")
    assert f'data-palette="custom:{t["id"]}"' in client.get("/mail").text
    r = client.post(f"/settings/theme/custom/{t['id']}/delete", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and 'data-palette="standard"' in client.get("/mail").text


def test_stored_themes_are_checked_again():
    bad = {"name": "x", "light": {"accent": "url(javascript:1)", "bg": "#fff"}, "dark": {}}
    ui = UIConfig(custom_themes=[bad] * 9)
    assert len(ui.custom_themes) == 1 and ui.custom_themes[0]["light"]["accent"].startswith("#")


def test_explanations_follow_the_view():
    assert UIConfig(view="simple").explain and not UIConfig(view="expert").explain
    assert UIConfig(view="expert", explain_expert=True).explain
