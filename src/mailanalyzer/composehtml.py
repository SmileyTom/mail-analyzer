"""Formatted mail (HTML editor).

Everything the editor sends is cleaned here with a short allowlist before it is
stored or sent – the server never trusts the browser. Sent mail always carries a
plain-text part made from the HTML (multipart/alternative), so text-only mail
programs and filters read it too.

Quoting: the original's HTML is cleaned with the same allowlist (no images, no
styles, no forms – nothing that loads from the internet when the recipient opens
the reply). Mail rated red is quoted as text only.
"""
from __future__ import annotations

import html as htmllib
import re
from html.parser import HTMLParser

import nh3

MAX_HTML = 1_000_000          # characters of formatted text in one mail

TAGS = {"p", "br", "div", "b", "strong", "i", "em", "u", "s", "strike", "ul", "ol", "li", "a",
        "blockquote", "h1", "h2", "h3", "small", "hr", "pre", "code"}
ATTRIBUTES = {"a": {"href"}, "blockquote": {"type"}, "ol": {"start"}}
SCHEMES = {"http", "https", "mailto"}

FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
QUOTE_STYLE = "margin:0 0 0 .8ex;border-left:2px solid #c6c6c6;padding-left:1ex;color:#444"


class HtmlTooLarge(ValueError):
    pass


def clean(html: str | None) -> str:
    """Only the allowed tags, links only to http(s)/mailto, no comments."""
    if not html:
        return ""
    if len(html) > MAX_HTML:
        raise HtmlTooLarge("Formatierter Text zu lang")
    out = nh3.clean(html, tags=TAGS, attributes=ATTRIBUTES, url_schemes=SCHEMES,
                    clean_content_tags={"script", "style", "title", "head", "template", "noscript",
                                        "iframe", "object", "svg", "math", "textarea", "select"},
                    link_rel="noopener noreferrer", strip_comments=True)
    return out.strip()


def is_empty(html: str | None) -> bool:
    return not to_text(clean(html)).strip()


# ------------------------------------------------------------------- HTML → text
class _Text(HTMLParser):
    BLOCK = {"p", "div", "h1", "h2", "h3", "ul", "ol", "pre", "hr", "blockquote"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = [""]
        self.quote = 0
        self.lists: list[list] = []      # [kind, counter]
        self.href: list[str | None] = []
        self.link_text: list[str] = []
        self.pre = 0

    def _prefix(self) -> str:
        return "> " * self.quote

    def _newline(self, force: bool = False) -> None:
        if force or self.lines[-1].strip(" >"):
            self.lines.append("")

    def _blank(self) -> None:
        self._newline()
        if len(self.lines) > 1 and self.lines[-2].strip(" >"):
            self.lines.append("")

    def _write(self, text: str) -> None:
        if not self.lines[-1]:
            self.lines[-1] = self._prefix()
        self.lines[-1] += text
        if self.link_text:
            self.link_text[-1] += text

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "br":
            self._newline(force=True)
        elif tag == "blockquote":
            self._blank()
            self.quote += 1
        elif tag in ("ul", "ol"):
            self._newline()
            start = int(a.get("start") or 1) if str(a.get("start") or "1").isdigit() else 1
            self.lists.append([tag, start])
        elif tag == "li":
            self._newline()
            indent = "  " * (len(self.lists) - 1)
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
            self.link_text.append("")

    def handle_endtag(self, tag):
        if tag == "blockquote":
            self._newline()
            self.quote = max(0, self.quote - 1)
            self.lines.append("")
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
            href, text = self.href.pop(), self.link_text.pop()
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
        if not self.lines[-1].strip(" >"):
            text = text.lstrip()
        if text:
            self._write(text)


def to_text(html: str | None) -> str:
    """Plain-text version of (cleaned) HTML: paragraphs, "- " lists, "> " quotes, links as <url>."""
    if not html:
        return ""
    p = _Text()
    p.feed(html)
    p.close()
    lines = [ln.rstrip() for ln in p.lines]
    text = "\n".join(lines)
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
        return clean(body.html[:MAX_HTML]) or None
    except HtmlTooLarge:
        return None


def quote(raw: bytes, lang: str, text_only: bool = False) -> str:
    from .compose import QUOTE_HEAD, _date_label, _first, _headers, original_text
    h = _headers(raw)
    d, t = _date_label(h, lang)
    head = QUOTE_HEAD.get(lang, QUOTE_HEAD["de"]).format(date=d, time=t, who=_first(h, "from") or "?")
    inner = None if text_only else original_html(raw)
    if inner is None:
        inner = from_text(original_text(raw))
    return f"<p>{htmllib.escape(head)}</p><blockquote type=\"cite\">{inner}</blockquote>"


def forward_block(raw: bytes, lang: str, text_only: bool = False) -> str:
    from .compose import FWD_HEAD, _first, _headers, original_text
    title, f, dt, subj, to, cc = FWD_HEAD.get(lang, FWD_HEAD["de"])
    h = _headers(raw)
    rows = [(f, _first(h, "from")), (dt, _first(h, "date")), (subj, _first(h, "subject")),
            (to, _first(h, "to")), (cc, _first(h, "cc"))]
    head = "<br>".join(f"<b>{htmllib.escape(k)}:</b> {htmllib.escape(v)}" for k, v in rows if v)
    inner = None if text_only else original_html(raw)
    if inner is None:
        inner = from_text(original_text(raw))
    return f"<p>---------- {htmllib.escape(title)} ----------<br>{head}</p>{inner}"
