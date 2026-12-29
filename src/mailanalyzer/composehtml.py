"""Formatted mail (HTML editor).

Everything the editor sends is cleaned here with a short allowlist before it is
stored or sent – the server never trusts the browser. Sent mail always carries a
plain-text part made from the HTML (multipart/alternative), so text-only mail
programs and filters read it too.

Quoting: the original's HTML is cleaned with the same allowlist (no images, no
styles, no forms – nothing that loads from the internet when the recipient opens
the reply). Mail rated red is quoted as text only. What the mail hides from its
reader (display:none, white on white …) is left out first: see hiddentext.py.
"""
from __future__ import annotations

import html as htmllib
import re
from html.parser import HTMLParser

import nh3

from .hiddentext import visible_only
from .htmldepth import flatten

MAX_HTML = 1_000_000          # characters of formatted text in one mail
MAX_TEXT = 2_000_000          # characters of the plain-text version
_DEPTH_SHOWN = 30             # "> " and list indentation stop growing here

TAGS = {"p", "br", "div", "b", "strong", "i", "em", "u", "s", "strike", "ul", "ol", "li", "a",
        "blockquote", "h1", "h2", "h3", "small", "hr", "pre", "code"}
ATTRIBUTES = {"a": {"href"}, "blockquote": {"type"}, "ol": {"start"}}
SCHEMES = {"http", "https", "mailto"}

FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
QUOTE_STYLE = "margin:0 0 0 .8ex;border-left:2px solid #c6c6c6;padding-left:1ex;color:#444"


class HtmlTooLarge(ValueError):
    pass


def _attribute(tag: str, attr: str, value: str) -> str | None:
    v = value.strip()
    if attr == "start":                      # <ol start="²"> or a huge number (SR4 C-03)
        return v if re.fullmatch(r"[0-9]{1,6}", v) else None
    if attr == "href":                       # no relative or //host links (SR4 D4-14)
        return v if re.match(r"(?:https?:|mailto:)", v, re.I) else None
    return value


def clean(html: str | None, limit: int | None = None) -> str:
    """Only the allowed tags, links only to http(s)/mailto, no comments.
    Absurdly deep nesting is flattened first (the cleaner's time grows with the
    square of the depth); the text stays."""
    if not html:
        return ""
    limit = limit or MAX_HTML
    if len(html) > limit:
        raise HtmlTooLarge("Formatierter Text zu lang")
    out = nh3.clean(flatten(html), tags=TAGS, attributes=ATTRIBUTES, url_schemes=SCHEMES,
                    attribute_filter=_attribute,
                    clean_content_tags={"script", "style", "title", "head", "template", "noscript",
                                        "iframe", "object", "svg", "math", "textarea", "select"},
                    link_rel="noopener noreferrer", strip_comments=True).strip()
    if len(out) > limit:                     # links grow by their rel attribute (SR4 D4-04)
        raise HtmlTooLarge("Formatierter Text zu lang")
    return out


def is_empty(html: str | None) -> bool:
    return not to_text(clean(html)).strip()


# ------------------------------------------------------------------- HTML → text
class _Text(HTMLParser):
    """Linear in the size of the input: the current line is a list of pieces,
    and the output stops at ``limit`` characters (SR4 C-01, D4-03)."""
    BLOCK = {"p", "div", "h1", "h2", "h3", "ul", "ol", "pre", "hr", "blockquote"}

    def __init__(self, limit: int = MAX_TEXT) -> None:
        super().__init__(convert_charrefs=True)
        self.done: list[str] = []          # finished lines
        self.done_text: list[bool] = []    # … whether they have text besides "> "
        self.cur: list[str] = []
        self.cur_len = 0
        self.cur_text = False
        self.size = 0
        self.limit = limit
        self.quote = 0
        self.lists: list[list] = []        # [kind, counter]
        self.href: list[str | None] = []
        self.link_text: list[list] = []    # [pieces, length]
        self.pre = 0

    def _prefix(self) -> str:
        return "> " * min(self.quote, _DEPTH_SHOWN)

    def _commit(self) -> None:
        if self.size >= self.limit and not self.cur:
            return                          # full: no more empty lines either
        self.done.append("".join(self.cur))
        self.done_text.append(self.cur_text)
        self.cur, self.cur_len, self.cur_text = [], 0, False
        self.size += 1

    def _newline(self, force: bool = False) -> None:
        if force or self.cur_text:
            self._commit()

    def _blank(self) -> None:
        self._newline()
        if self.done and self.done_text[-1]:
            self._commit()

    def _write(self, text: str) -> None:
        if self.size >= self.limit:
            return
        if not self.cur_len:
            prefix = self._prefix()
            self.cur.append(prefix)
            self.cur_len += len(prefix)
            self.size += len(prefix)
        self.cur.append(text)
        self.cur_len += len(text)
        self.size += len(text)
        if not self.cur_text and text.strip(" >"):
            self.cur_text = True
        if self.link_text and self.link_text[-1][1] < 2000:
            self.link_text[-1][0].append(text)
            self.link_text[-1][1] += len(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "br":
            self._newline(force=True)
        elif tag == "blockquote":
            self._blank()
            self.quote += 1
        elif tag in ("ul", "ol"):
            self._newline()
            start = str(a.get("start") or "1")
            self.lists.append([tag, int(start) if re.fullmatch(r"[0-9]{1,6}", start) else 1])
        elif tag == "li":
            self._newline()
            indent = "  " * min(len(self.lists) - 1, _DEPTH_SHOWN) if self.lists else ""
            if self.lists and self.lists[-1][0] == "ol":
                self._write(f"{indent}{self.lists[-1][1]}. ")
                self.lists[-1][1] += 1
            else:
                self._write(f"{indent}- ")
        elif tag == "hr":
            self._newline()
            self._write("-" * 20)
            self._newline()
        elif tag == "pre":
            self._blank()
            self.pre += 1
        elif tag in self.BLOCK:
            self._blank()
        elif tag == "a":
            self.href.append(a.get("href"))
            self.link_text.append([[], 0])

    def handle_endtag(self, tag):
        if tag == "blockquote":
            self._newline()
            self.quote = max(0, self.quote - 1)
            self._commit()
        elif tag in ("ul", "ol"):
            if self.lists:
                self.lists.pop()
            self._newline()
        elif tag == "pre":
            self.pre = max(0, self.pre - 1)
            self._blank()
        elif tag in self.BLOCK:
            self._blank()
        elif tag == "a" and self.href:
            href, text = self.href.pop(), "".join(self.link_text.pop()[0])
            if href and href.rstrip("/") != text.strip().rstrip("/") and not href.startswith("mailto:"):
                self._write(f" <{href}>")

    def handle_data(self, data):
        if self.pre:
            for i, part in enumerate(data.split("\n")):
                if i:
                    self._newline(force=True)
                self._write(part)
            return
        text = re.sub(r"\s+", " ", data)
        if not self.cur_text:
            text = text.lstrip()
        if text:
            self._write(text)

    def lines(self) -> list[str]:
        return self.done + ["".join(self.cur)]


def to_text(html: str | None, limit: int = MAX_TEXT) -> str:
    """Plain-text version of (cleaned) HTML: paragraphs, "- " lists, "> " quotes, links as <url>."""
    if not html:
        return ""
    p = _Text(limit)
    p.feed(html)
    p.close()
    text = "\n".join(ln.rstrip() for ln in p.lines())
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip("\n") + "\n"


# ------------------------------------------------------------------- text → HTML
def from_text(text: str | None) -> str:
    """Plain text as HTML: paragraphs, line breaks, "> " lines as quotes."""
    out: list[str] = []
    depth = 0
    para: list[str] = []

    def flush() -> None:
        if para:
            out.append("<p>" + "<br>".join(para) + "</p>")
            para.clear()

    for line in (text or "").replace("\r\n", "\n").split("\n"):
        m = re.match(r"^((?:>\s?)*)(.*)$", line)
        level = m.group(1).count(">")
        body = m.group(2)
        if level != depth:
            flush()
            while depth < level:
                out.append('<blockquote type="cite">')
                depth += 1
            while depth > level:
                out.append("</blockquote>")
                depth -= 1
        if body.strip():
            para.append(htmllib.escape(body))
        else:
            flush()
    flush()
    out.extend("</blockquote>" for _ in range(depth))
    return "".join(out)


# ------------------------------------------------------------------- mail document
def email_document(fragment: str) -> str:
    """The HTML part of the sent mail: a small document with inline styles (mail
    programs ignore style sheets of their own choosing)."""
    body = re.sub(r"<blockquote(?: type=\"cite\")?>", f'<blockquote type="cite" style="{QUOTE_STYLE}">', fragment)
    body = body.replace("<p>", '<p style="margin:0 0 1em">')
    return ("<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"></head>\n"
            f"<body style=\"font-family:{FONT};font-size:14px;line-height:1.45\">\n{body}\n</body></html>\n")


# ------------------------------------------------------------------- quoting
def original_html(raw: bytes) -> str | None:
    """The cleaned HTML part of a received mail, or None if it has none."""
    from .parsing import extract_body
    body = extract_body(raw)
    if not body.html:
        return None
    try:
        # what the mail hides from its reader is no part of the quote (hiddentext.py)
        return clean(visible_only(body.html[:MAX_HTML])) or None
    except HtmlTooLarge:
        return None


CUT_NOTE = {"de": "[… gekürzt – die Mail ist zu lang für den Editor]",
            "en": "[… shortened – the mail is too long for the editor]"}


def _inner(raw: bytes, lang: str, text_only: bool, cut: int | None) -> str:
    """The original as HTML, or as text; ``cut`` shortens the text to that many
    characters and says so (SR4 C-05: a long original is shortened, not dropped)."""
    from .compose import original_text
    inner = None if text_only or cut is not None else original_html(raw)
    if inner is None:
        text = original_text(raw)
        if cut is not None and len(text) > cut:
            text = text[:cut].rstrip() + "\n\n" + CUT_NOTE.get(lang, CUT_NOTE["de"])
        inner = from_text(text)
    return inner


def quote(raw: bytes, lang: str, text_only: bool = False, cut: int | None = None) -> str:
    from .compose import QUOTE_HEAD, _date_label, _first, _headers
    h = _headers(raw)
    d, t = _date_label(h, lang)
    head = QUOTE_HEAD.get(lang, QUOTE_HEAD["de"]).format(date=d, time=t, who=_first(h, "from") or "?")
    inner = _inner(raw, lang, text_only, cut)
    return f"<p>{htmllib.escape(head)}</p><blockquote type=\"cite\">{inner}</blockquote>"


def forward_block(raw: bytes, lang: str, text_only: bool = False, cut: int | None = None) -> str:
    from .compose import FWD_HEAD, _first, _headers
    title, f, dt, subj, to, cc = FWD_HEAD.get(lang, FWD_HEAD["de"])
    h = _headers(raw)
    rows = [(f, _first(h, "from")), (dt, _first(h, "date")), (subj, _first(h, "subject")),
            (to, _first(h, "to")), (cc, _first(h, "cc"))]
    head = "<br>".join(f"<b>{htmllib.escape(k)}:</b> {htmllib.escape(v)}" for k, v in rows if v)
    inner = _inner(raw, lang, text_only, cut)
    return f"<p>---------- {htmllib.escape(title)} ----------<br>{head}</p>{inner}"
