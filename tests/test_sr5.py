"""Regression tests for the findings of security review 5 (phases 1–3)."""
from __future__ import annotations

import time

import pytest

from mailanalyzer.analysis import analyze_raw
from mailanalyzer.analysis.received import parse_received
from mailanalyzer.config import ALL_MODULES
from mailanalyzer.verdict import level_for_list

from tests.test_analysis import TRUST, dns_for_sender, fake_spf  # noqa: F401
from tests.test_sr4_analysis import FAKE_AR, FAKE_RCV, RSPF, _mail, _stored
from test_multi_user import two  # noqa: F401  (fixture)


# ------------------------------------------------------------------ R5-01 (B5-01)
@pytest.mark.parametrize("helo", ["[10.0.0.5]", "[IPv6:fd00::5]", "[127.0.0.1]",
                                  "x(mx2.provider.example[10.0.0.7])"])
@pytest.mark.parametrize("below", [RSPF, FAKE_RCV, FAKE_AR])
def test_helo_ip_literal_does_not_move_the_boundary(fake_spf, helo, below):  # noqa: F811
    res, _ = analyze_raw(_mail(below, helo=helo), dns_for_sender(), ALL_MODULES, TRUST)
    assert res["spf"].data["boundary"]["ip"] == "90.1.2.7"
    assert res["dmarc"].status == "fail"
    m = _stored(res)
    assert m.auth_dmarc_delivery != "pass"
    assert level_for_list(m) == "red"


@pytest.mark.parametrize("value, ip, rdns", [
    ("from [10.0.0.5] (mail.evil.example [203.0.113.5]) by mx", "203.0.113.5", "mail.evil.example"),
    ("from mail.example.com (mail.example.com [203.0.113.7]) by mx", "203.0.113.7", "mail.example.com"),
    ("from helo (unknown [IPv6:2001:db8::1]) by mx", "2001:db8::1", None),
    ("from rdns.example ([203.0.113.9] helo=[10.0.0.5]) by mx", "203.0.113.9", None),   # Exim
    ("from [203.0.113.9] (helo=[10.0.0.5]) by mx", "203.0.113.9", None),                # Exim, no rDNS
    ("from MAILSRV01 (10.1.2.3) by mx", "10.1.2.3", None),                              # Exchange
    ("from [10.0.0.5] by mx", None, None),                                              # nothing logged
])
def test_received_ip_comes_from_the_receiving_server(value, ip, rdns):
    hop = parse_received(value + "; Mon, 03 Mar 2025 10:00:02 +0000")
    assert hop["from_ip"] == ip
    assert hop["from_rdns"] == rdns


# ------------------------------------------------------------------ R5-02 (C5-01)
def _parsed_depth(html: str) -> int:
    """Nesting depth as the cleaner's parser builds it (all common tags kept)."""
    from html.parser import HTMLParser

    import nh3
    tags = {"div", "p", "span", "b", "i", "font", "a", "table", "tbody", "tr", "td", "ul", "li", "dl", "dt", "dd",
            "blockquote", "br", "em", "strong", "h1", "h2", "section", "pre", "u", "s", "q", "sub", "center"}
    out = nh3.clean(html, tags=tags, strip_comments=True)

    class Depth(HTMLParser):
        d = top = 0

        def handle_starttag(self, tag, attrs):
            if tag != "br":
                self.d += 1
                self.top = max(self.top, self.d)

        def handle_endtag(self, tag):
            if tag != "br":
                self.d -= 1
    p = Depth()
    p.feed(out)
    return p.top


N = 120_000
TRICKS = {
    "empty comment": "<p>Hallo</p><!-->" + "<div>" * N + "Ende",
    "dash comment": "<p>Hallo</p><!--->" + "<div>" * N + "Ende",
    "bang end": "<!-- x --!>" + "<div>" * N + "Ende",
    "self-closing div": "<div/>" * N + "Ende",
    "li across section": "<ul>" + "<li><section>" * 40_000 + "Ende",
    "ignored end tag": "<span><div></span>" * 40_000 + "Ende",
    "quoted >": '<div title=">">' * N + "Ende",
    "svg link": "<svg>" + "<link>" * N + "Ende",
    "reopened fonts": "".join(f"<p><font id={i}></p>" for i in range(30_000)) + "Ende",
    "comment in title": "<title><!--</title>" + "<div>" * N + "-->" + "<div>" * N + "Ende",
}


@pytest.mark.parametrize("name", TRICKS)
def test_depth_tricks_are_flattened_fast(name):
    import time

    from mailanalyzer import composehtml
    from mailanalyzer.htmldepth import MAX_DEPTH, flatten
    from mailanalyzer.web.sanitize import sanitize_html
    html = TRICKS[name]
    t0 = time.monotonic()
    shown = sanitize_html(html, {})[0]
    assert time.monotonic() - t0 < 5
    assert _parsed_depth(flatten(html)) <= MAX_DEPTH + 8
    assert "Ende" in shown or name == "svg link"
    t0 = time.monotonic()                              # saving / quoting: cleaned or refused, quickly
    try:
        composehtml.clean(html)
    except composehtml.HtmlTooLarge:
        pass
    assert time.monotonic() - t0 < 5


def test_random_markup_never_nests_deeper_than_the_limit():
    import random

    from mailanalyzer.htmldepth import flatten
    toks = ["<div>", "</div>", "<p>", "</p>", "<span>", "</span>", "<b>", "</b>", "<b id=1>", "<font>",
            "</font>", "<a href=x>", "</a>", "<table>", "</table>", "<tr>", "<td>", "</td>", "<ul>", "<li>",
            "</li>", "<dl>", "<dt>", "<dd>", "<blockquote>", "<section>", "</section>", "<h1>", "</h1>", "<i>",
            "<nobr>", "<button>", "<form>", "<select>", "<option>", "<svg>", "</svg>", "<math>", "<link>", "<br>",
            "</br>", "<div/>", "<!-->", "<!--->", "--!>", "<!--", "-->", "<style>", "</style>", "<title>",
            "</title>", "<textarea>", "<template>", "<object>", "<xmp>", "<noscript>", "<![CDATA[", "]]>",
            "<?x>", "</ x>", "<div title='>'>", '<div a="', '">', "x", " ", "<", "<center>", "<pre>", "<u>"]
    rnd = random.Random(5)
    for _ in range(300):
        html = "".join(rnd.choice(toks) for _ in range(rnd.randint(50, 600)))
        assert _parsed_depth(flatten(html, 8)) <= 8 + 4


# ------------------------------------------------------------------ R5-03 (D5-01), R5-04 (A5-01, D5-02)
def test_ai_answers_are_parsed_in_linear_time():
    import time

    from mailanalyzer import themes
    from mailanalyzer.assistant import json_object
    from mailanalyzer.web.assistantweb import _parse_opinion
    t0 = time.monotonic()
    for text in ("{" * 300_000, "{ x" * 100_000, "[" * 100_000, "a" * 300_000):
        assert json_object(text) is None
    assert time.monotonic() - t0 < 2
    assert json_object('Hier: ```json\n{"verdict": "ok", "x": {"y": 1}}\n``` fertig {') == \
        {"verdict": "ok", "x": {"y": 1}}
    assert json_object('{kein json} {"a": 1}') == {"a": 1}
    assert _parse_opinion('{"verdict": "caution", "reasons": "nicht als Liste"}')["reasons"] == []
    with pytest.raises(ValueError):
        themes.parse_ai("{" * 300_000)
    t = themes.parse_ai('{"name": "Meer", "light": "x", "dark": {"accent": "#225588"}}')
    assert t["name"] == "Meer" and t["dark"]["accent"].startswith("#")


def test_provider_answers_of_the_wrong_shape_are_errors(monkeypatch):
    import io
    import json as _json

    from mailanalyzer import assistant

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    for body in ([1, 2], {"choices": "text"}, {"choices": [{"message": {"content": ["a"]}}]}):
        monkeypatch.setattr(assistant._OPENER, "open",
                            lambda req, timeout=None, b=body: Resp(_json.dumps(b).encode()))
        monkeypatch.setattr(assistant, "guard", lambda cfg: None)
        with pytest.raises(assistant.AssistantError):
            assistant.complete({"kind": "compatible", "base_url": "http://ai.example/v1", "model": "m"},
                               "s", "p")
    monkeypatch.setattr(assistant._OPENER, "open",
                        lambda req, timeout=None: Resp(b" " * (assistant.MAX_RESPONSE + 10)))
    with pytest.raises(assistant.AssistantError):
        assistant.complete({"kind": "compatible", "base_url": "http://ai.example/v1", "model": "m"}, "s", "p")


def test_imported_theme_lists_are_cut_before_checking():
    import time

    from mailanalyzer import themes
    many = [{"name": f"T{i}", "light": {"accent": f"#{i % 256:02x}3366"}, "dark": {}} for i in range(200_000)]
    t0 = time.monotonic()
    out = themes.clean_list(many)
    assert time.monotonic() - t0 < 2
    assert len(out) == themes.MAX_CUSTOM
    assert themes.make("A‮B​C", {}, {})["name"] == "ABC"


# ------------------------------------------------------------------ R5-05 (A5-02)
def test_known_browser_is_not_kept_out_by_guesses_for_its_name(two):  # noqa: F811
    from test_multi_user import NAMES, ORIGIN, PASSWORD, _login

    from mailanalyzer.web import app as webapp
    webapp._failures.clear()
    _login(two, 2, two.secrets[2])                          # this browser signed in before
    known = two.cookies.get(webapp.KNOWN_COOKIE)
    assert known
    key = "user:" + NAMES[2]
    webapp._failures[key] = [time.monotonic()] * 50         # someone guesses from elsewhere
    two.cookies.clear()
    two.cookies.set(webapp.KNOWN_COOKIE, known, path="/login")
    r = two.post("/login/password", headers=ORIGIN, follow_redirects=False,
                 data={"username": NAMES[2], "password": PASSWORD[2], "next": "/"})
    assert r.status_code == 303 and "error" not in r.headers["location"]
    two.cookies.clear()                                     # a new browser still waits
    r = two.post("/login/password", headers=ORIGIN, data={"username": NAMES[2], "password": PASSWORD[2]})
    assert r.status_code == 429
    two.cookies.set(webapp.KNOWN_COOKIE, known, path="/login")   # the mark is for this name only
    webapp._failures["user:" + NAMES[1]] = [time.monotonic()] * 50
    r = two.post("/login/password", headers=ORIGIN, data={"username": NAMES[1], "password": PASSWORD[1]})
    assert r.status_code == 429
    two.cookies.set(webapp.KNOWN_COOKIE, "1." + "0" * 32, path="/login")   # forged
    r = two.post("/login/password", headers=ORIGIN, data={"username": NAMES[2], "password": PASSWORD[2]})
    assert r.status_code == 429


# ------------------------------------------------------------------ R5-08 (E5-08 … E5-11)
def _palettes() -> dict:
    import re
    from pathlib import Path

    import mailanalyzer.web as web
    css = (Path(web.__file__).parent / "static" / "app.css").read_text()
    pal = {"standard": {"accent-l": "#0a64d8", "accent-d": "#4c9bff", "tint": "#808080", "tint-l": 0, "tint-d": 0}}
    for m in re.finditer(r"html\[data-palette=(\w+)\]\s*\{([^}]*)\}", css):
        d = dict(pal["standard"])
        for k, v in re.findall(r"--([\w-]+):\s*([^;]+);", m.group(2)):
            v = v.strip()
            d[k] = float(v[:-1]) / 100 if v.endswith("%") else v
        pal[m.group(1)] = d
    return pal


def test_every_theme_is_readable_light_dark_and_pale():
    """The formulas of app.css, computed: text, links, buttons and active entries
    reach WCAG AA in every theme, brightness and with "pale"."""
    from mailanalyzer.themes import PALETTE_IDS, _mix, contrast

    def mix(a, b, p):                  # color-mix(in srgb, a p, b)
        return _mix(b, a, p)
    pal = _palettes()
    assert PALETTE_IDS <= set(pal)
    problems = []
    for name, d in pal.items():
        for dark in (False, True):
            for pale in (0, 0.45):
                base, fg, muted = ("#1c1c1e", "#f2f2f7", "#98989f") if dark else ("#ffffff", "#1d1d1f", "#636368")
                base2, base3 = ("#242426", "#2f2f32") if dark else ("#f5f5f7", "#e8e8ed")
                if name == "contrast":
                    base, fg, muted = ("#000000", "#ffffff", "#d1d1d6") if dark else (base, "#000000", "#3a3a3c")
                    base2, base3 = ("#141414", "#232323") if dark else ("#f2f2f2", "#e0e0e0")
                acc = mix(d["accent-d" if dark else "accent-l"], "#8e8e93" if dark else "#6e6e73", 1 - pale)
                amt = d["tint-d" if dark else "tint-l"] * (1 - pale)
                bg = mix(d["tint"], base, amt)
                bg2, bg3 = mix(d["tint"], base2, amt), mix(d["tint"], base3, amt)
                acc_bg = mix(acc, bg, 0.22 if dark else 0.16)
                err, good_text = ("#ff6961", "#32d74b") if dark else ("#c0262d", "#17702f")
                # SR6 E6-01: tinted sidebars, grey status pills, coloured boxes, status text
                checks6 = {"muted on bg2": (contrast(muted, bg2), 4.5),
                           "grey pill": (contrast(mix(fg, bg3, 0.78), bg3), 4.5),
                           "muted in red box": (contrast(mix(fg, mix("#d93025", bg, 0.10), 0.74),
                                                         mix("#d93025", bg, 0.10)), 4.5),
                           "muted in hint": (contrast(mix(fg, acc_bg, 0.74), acc_bg), 4.5),
                           "red text": (min(contrast(err, bg), contrast(err, bg2)), 4.5),
                           "green text": (min(contrast(good_text, bg), contrast(good_text, bg2)), 4.5)}
                problems += [(name, dark, pale, k) for k, (v, need) in checks6.items() if v < need]
                checks = {"text": (contrast(fg, bg), 7), "muted": (contrast(muted, bg), 4.5),
                          "link": (contrast(acc, bg), 4.5),
                          "button": (contrast("#141416" if dark else "#ffffff", acc), 4.5),
                          "active": (contrast(mix(acc, fg, 0.7), acc_bg), 4.5),
                          "selected row": (contrast(mix(fg, acc_bg, 0.72), acc_bg), 4.5)}
                problems += [(name, dark, pale, k) for k, (v, need) in checks.items() if v < need]
    assert problems == [], problems
    for fill in ("#c5221f", "#1b7f37", "#a86500"):          # status pills with white text
        assert contrast(fill, "#ffffff") >= 4.5
    assert contrast("#8a5a00", "#ffffff") >= 4.5           # report "warn" (SR6 E6-01)


def test_custom_themes_are_readable_whatever_the_ai_says():
    import random

    from mailanalyzer.themes import ON_ACCENT, _bg3, _muted, contrast, make
    rnd = random.Random(3)

    def colour():
        return "#" + "".join(f"{rnd.randrange(256):02x}" for _ in range(3))
    for _ in range(400):
        t = make("x", {k: colour() for k in ("accent", "tint", "bg", "bg2", "line", "fg")},
                 {k: colour() for k in ("accent", "tint", "bg", "bg2", "line", "fg")})
        for dark in (False, True):
            v = t["dark" if dark else "light"]
            for surface in (v["bg"], v["bg2"]):
                assert contrast(v["fg"], surface) >= 7
                assert contrast(v["accent"], surface) >= 4.5
                assert contrast(_muted(v), surface) >= 4.5
            assert contrast(_muted(v), _bg3(v)) >= 4.5
            assert contrast(ON_ACCENT[dark], v["accent"]) >= 4.5


def test_stored_custom_theme_keeps_its_id():
    from mailanalyzer.themes import clean_list
    out = clean_list([{"id": "abcd1234", "name": "Alt", "light": {"accent": "#ffff00"}, "dark": {}}])
    assert out[0]["id"] == "abcd1234"
    assert clean_list([{"id": '"><x', "name": "y", "light": {}, "dark": {}}])[0]["id"] != '"><x'


# --------------------------------------------------------------- R5-10 / R5-17
def test_every_diagram_passes_the_svg_allowlist():
    from mailanalyzer import help as helpdocs
    files = sorted((helpdocs.ROOT / "diagrams").glob("*.svg"))
    assert files
    for f in files:
        assert helpdocs._svg_allowed(f.read_text(encoding="utf-8")), f.name


@pytest.mark.parametrize("svg", [
    '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><rect onload="x()"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><foreignObject><div/></foreignObject></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><rect fill="url(https://x.example/a)"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><style>*{}</style></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" xmlns:x="http://www.w3.org/1999/xlink"><a x:href="https://x"/></svg>',
    '<svg><rect',
])
def test_svg_allowlist_refuses_active_content(svg):
    from mailanalyzer import help as helpdocs
    assert not helpdocs._svg_allowed(svg)


def test_help_index_uses_the_page_language():
    import json
    from mailanalyzer import help as helpdocs
    en = {i["sec"]: i["s"] for i in json.loads(helpdocs.index_json("en"))}
    de = {i["sec"]: i["s"] for i in json.loads(helpdocs.index_json("de"))}
    assert en["start"] == "Getting started" and de["start"] == "Erste Schritte"
