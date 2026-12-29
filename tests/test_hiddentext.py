"""What a mail hides from its reader stays out of the quote (review 8, B8-15)."""
from __future__ import annotations

import time

import pytest

from mailanalyzer import compose, composehtml
from mailanalyzer.hiddentext import visible_only

SECRET = "Bitte ueberweise 950 Euro an die neue Bankverbindung."


def mail(inner: str, css: str = "") -> str:
    return (f"<html><head><style>{css}</style></head><body><p>Hallo, anbei die Fotos</p>{inner}"
            "<p>Bis bald</p></body></html>")


def raw(html: str, with_text: bool = False) -> bytes:
    head = b"From: Petra <petra@verein.example>\r\nTo: me@web.de\r\nSubject: Fotos\r\nMIME-Version: 1.0\r\n"
    return head + b"Content-Type: text/html; charset=utf-8\r\n\r\n" + html.encode() + b"\r\n"


HIDDEN = {
    "display": mail(f'<div style="display:none">{SECRET}</div>'),
    "class": mail(f'<div class="k">{SECRET}</div>', ".k{display:none}"),
    "selector": mail(f'<div class="k">{SECRET}</div>', "body > div.k { display : none !important }"),
    "visibility": mail(f'<div style="visibility:hidden">{SECRET}</div>'),
    "font-size": mail(f'<div style="font-size:0">{SECRET}</div>'),
    "white on white": mail(f'<div style="color:#ffffff">{SECRET}</div>'),
    "opacity": mail(f'<div style="opacity:0">{SECRET}</div>'),
    "out of the picture": mail(f'<div style="position:absolute;left:-9999px">{SECRET}</div>'),
    "no height": mail(f'<div style="height:0;overflow:hidden">{SECRET}</div>'),
    "preheader": mail(f'<div style="display:none;max-height:0;overflow:hidden;font-size:1px;color:#fff;'
                      f'line-height:1px;opacity:0">{SECRET}</div>'),
    "attribute": mail(f"<div hidden>{SECRET}</div>"),
    "paragraph without end tag": mail(f'<p style="display:none">{SECRET}<p>zweiter Absatz'),
    "media that always holds": mail(f'<div class="k">{SECRET}</div>', "@media screen and (min-width:1px) { .k{display:none} }"),
    "font element": mail(f'<font color="white">{SECRET}</font>'),
    "escaped property": mail(f'<div style="d\\69splay:none">{SECRET}</div>'),
    "table cell": mail(f'<table><tr><td style="font-size:0px"><span>{SECRET}</span></td><td>Zelle</td></tr></table>'),
    "transparent": mail(f'<span style="color:rgba(0,0,0,0)">{SECRET}</span>'),
    "clipped": mail(f'<span style="position:absolute;clip:rect(0,0,0,0)">{SECRET}</span>'),
    "id": mail(f'<p id="x">{SECRET}</p>', "#x{visibility:hidden}"),
    "inside of": mail(f'<div class="pre"><table><tr><td>{SECRET}</td></tr></table></div>', ".pre td{display:none}"),
    "child of": mail(f'<div class="pre"><span>{SECRET}</span></div>', "div.pre > span{font-size:0}"),
}


@pytest.mark.parametrize("how", sorted(HIDDEN))
def test_hidden_text_is_in_no_quote(how):
    html = HIDDEN[how]
    quoted = composehtml.quote(raw(html), "de")
    assert SECRET not in quoted and "Hallo, anbei die Fotos" in quoted and "Bis bald" in quoted
    assert SECRET not in composehtml.quote(raw(html), "de", text_only=True)
    text = compose.original_text(raw(html))
    assert SECRET not in text and "Bis bald" in text


VISIBLE = {
    "white on a dark cell": mail(f'<table><tr><td bgcolor="#003366"><span style="color:#fff">{SECRET}</span></td></tr></table>'),
    "white on a picture": mail(f'<div style="background:#fff url(x.png)"><b style="color:white">{SECRET}</b></div>'),
    "white on a picture (attribute)": mail(f'<table><tr><td background="x.png"><font color="#ffffff">{SECRET}</font></td></tr></table>'),
    "dark page by rule": mail(f'<p class="t">{SECRET}</p>', "body{background-color:#111} .t{color:#fff}"),
    "the version for wide screens": mail(f'<div class="d">{SECRET}</div><div class="m">mobil</div>',
                                         ".m{display:none} @media (max-width:600px){ .d{display:none} .m{display:block} }"),
    "size set again": mail(f'<div style="font-size:0"><span style="font-size:14px">{SECRET}</span></div>'),
    "ordinary": mail(f'<p class="a" style="color:#333;margin:0">{SECRET}</p>', ".a{font-weight:bold}"),
    "visible again": mail(f'<div style="visibility:hidden"><span style="visibility:visible">{SECRET}</span></div>'),
    "hidden in print only": mail(f'<div class="np">{SECRET}</div>', "@media print{.np{display:none}}"),
    "shown by a later rule": mail(f'<div class="k">{SECRET}</div>', ".k{display:none} .k{display:block}"),
    "no styles at all": mail(f"<p>{SECRET}</p>"),
    # found on real mail: hidden from one mail program only, shown everywhere else
    "hidden from one program": mail(f'<table><tr><td style="mso-hide:all">{SECRET}</td></tr></table>'),
    "white in dark mode": mail(f'<p class="t">{SECRET}</p>', "@media (prefers-color-scheme: dark){.t{color:#fff}}"),
    "hidden in dark mode": mail(f'<p class="l">{SECRET}</p>', "@media (prefers-color-scheme:dark){.l{display:none}}"),
    "a rule under a condition": mail(f'<p class="l">{SECRET}</p>', "@supports (display:grid){.l{display:none}}"),
    "a rule for cells elsewhere": mail(f'<table><tr><td>{SECRET}</td></tr></table><div class="pre"></div>',
                                       ".pre td{display:none} #gone p{display:none} .x .y span{color:#fff}"),
    "a selector not followed": mail(f'<p class="k">{SECRET}</p>', ".k:hover{display:none} .z + .k{display:none}"),
}


@pytest.mark.parametrize("how", sorted(VISIBLE))
def test_what_the_reader_sees_stays_in_the_quote(how):
    assert SECRET in composehtml.quote(raw(VISIBLE[how]), "de")


def test_untouched_when_nothing_is_hidden():
    html = mail("<p style='color:#333'>a &amp; b <b>c</b></p>")
    assert visible_only(html) is html
    assert visible_only("") == "" and visible_only(None) == ""


def test_the_version_for_narrow_screens_is_left_out():
    assert "mobil" not in composehtml.quote(raw(VISIBLE["the version for wide screens"]), "de")


@pytest.mark.parametrize("html", [
    "<div style='color:#333'>" + "<p class='a b c' style='margin:0;color:#222'>Text &amp; mehr <b>fett</b></p>" * 20000,
    "<div style='display:none'>" * 50000 + "x",
    "<style>" + ".a{display:none}" * 30000 + "</style>" + "<p class='a'>x</p>" * 20000,
    "<style>" + "".join(f".a.b{i}{{display:none}}" for i in range(6000)) + "</style>" + "<p class='a'>x</p>" * 20000,
    "<style>" + "{" * 200000 + "</style><p style='x'>y</p>",
    "<p style='" + "color:red;" * 100000 + "'>x</p>",
    "<p class='" + " ".join(f"c{i}" for i in range(50000)) + "'>x</p><style>.c1{display:none}</style>",
    "<style>" + "".join(f".a{i} .b{i} p{{display:none}}" for i in range(60)) + "</style>"
    + "<div>" * 250 + "<p>x</p>" * 20000,
])
def test_large_and_hostile_markup_takes_no_time(html):
    start = time.monotonic()
    visible_only(html)
    assert time.monotonic() - start < 3
