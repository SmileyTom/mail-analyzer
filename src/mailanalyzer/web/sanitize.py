"""Turn untrusted mail HTML into something safe to display.

Defence in depth – each layer alone should be enough:

1. nh3 (ammonia) strips scripts, event handlers, forms, iframes, objects …
2. The result is served with a CSP that forbids scripts and, unless the
   user explicitly allows it, any remote request (tracking pixels, CSS).
3. The page is shown in an ``<iframe sandbox>`` without ``allow-scripts``
   and without ``allow-popups`` – links are visible (hover) but inert.
   Where links may be used they are rewritten to ``/go``, which shows the real
   target before anything is opened; only those the caller lets through
   (``direct``) keep their address and open in a new tab.
"""

from __future__ import annotations

import html as html_lib
import re
from collections.abc import Callable
from urllib.parse import quote

import nh3

from ..htmldepth import flatten

ALLOWED_TAGS = {
    "a", "abbr", "address", "b", "big", "blockquote", "br", "caption", "center", "cite",
    "code", "col", "colgroup", "dd", "del", "div", "dl", "dt", "em", "font", "h1", "h2",
    "h3", "h4", "h5", "h6", "hr", "i", "img", "ins", "kbd", "li", "ol", "p", "pre", "q",
    "s", "small", "span", "strike", "strong", "style", "sub", "sup", "table", "tbody",
    "td", "tfoot", "th", "thead", "tr", "tt", "u", "ul",
}
COMMON_ATTRS = {
    "align", "background", "bgcolor", "border", "cellpadding", "cellspacing", "class",
    "color", "colspan", "dir", "face", "height", "id", "lang", "rowspan", "size", "style",
    "title", "valign", "width",
}
ALLOWED_ATTRS = {
    "*": COMMON_ATTRS,
    "a": {"href", "name", "target"},
    "img": {"src", "alt"},
}
REMOTE_PREFIXES = ("http:", "https:", "//")

FRAME_STYLE = (
    "body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;"
    "font-size:14px;margin:16px;overflow-wrap:anywhere;color:#1d1d1f;background:#fff}"
    "img{max-width:100%;height:auto}pre.plain{white-space:pre-wrap;font:13px/1.45 ui-monospace,"
    "SFMono-Regular,Menlo,monospace}"
)


def _never(_url: str) -> bool:
    return False


def sanitize_html(html: str, inline_images: dict[str, str], go_prefix: str | None = None,
                  direct: Callable[[str], bool] = _never) -> tuple[str, int]:
    """Return (clean_html, number_of_remote_references). With ``go_prefix``
    links point to the link check page instead of their target, except those
    ``direct`` accepts and jumps within the mail (``#…``)."""
    remote = 0

    def attribute_filter(tag: str, attr: str, value: str) -> str | None:
        nonlocal remote
        v = value.strip()
        low = v.lower()
        if attr in ("src", "background"):
            if low.startswith("cid:"):
                return inline_images.get(v[4:].strip("<>"))
            if low.startswith(REMOTE_PREFIXES):
                remote += 1
                return v
            if low.startswith("data:image/"):
                return v
            return None
        if attr == "href" and low.startswith(("data:", "cid:")):
            return None
        if attr == "href" and go_prefix:
            return v if v.startswith("#") or (_OPENABLE.match(v) and direct(v)) else go_prefix + quote(v, safe="")
        if attr == "target" and go_prefix:
            return None                 # set below, by where the link leads
        if attr == "style" and "url(" in low:
            remote += 1  # CSP blocks it unless remote content is allowed
        return value

    cleaned = nh3.clean(
        flatten(html),          # absurd nesting costs the cleaner quadratic time (SR4 D4-02)
        tags=ALLOWED_TAGS,
        clean_content_tags={"script"},
        attributes=ALLOWED_ATTRS,
        attribute_filter=attribute_filter,
        url_schemes={"http", "https", "mailto", "cid", "data"},
        link_rel="noopener noreferrer",
        strip_comments=True,
    )
    # <style> blocks can load remote content too (tracking via background images, fonts, @import):
    # count it so the "load remote content" choice is offered. @import is dropped altogether.
    def style_block(m: re.Match) -> str:
        nonlocal remote
        imports = 0

        def at_rule(r: re.Match) -> str:
            nonlocal imports
            if css_unescape(r.group(1)).lower() != "import":
                return r.group(0)
            imports += 1
            return ""
        css = _AT_RULE.sub(at_rule, m.group(2))
        # escapes (u\72l, @\69mport) are decoded before counting – the browser decodes them too
        remote += len(_CSS_REMOTE.findall(css_unescape(css))) + imports
        return m.group(1) + css + m.group(3)
    cleaned = _STYLE_BLOCK.sub(style_block, cleaned)
    if go_prefix:
        cleaned = _DIRECT_LINK.sub(r'\1target="_blank" \2', cleaned)
    return cleaned, remote


# what may open without the check page at all; relative addresses would lead into the app
_OPENABLE = re.compile(r"https?://|mailto:", re.I)
# <a …> in the cleaner's output (attributes always quoted) that leads out of the mail
_DIRECT_LINK = re.compile(r'(<a(?: [^\s"=<>]+="[^"]*")*? )(href="(?:https?://|mailto:))', re.I)


_STYLE_BLOCK = re.compile(r"(<style[^>]*>)(.*?)(</style>)", re.I | re.S)
# an at-rule up to its end; the name may be written with CSS escapes (@\69mport)
_AT_RULE = re.compile(r"@((?:\\[0-9a-fA-F]{1,6}\s?|\\[^\n0-9a-fA-F]|[-\w])+)[^;{}]*;?")
_CSS_REMOTE = re.compile(r"(?:url|image-set|image|src)\(\s*['\"]?\s*(?:https?:)?//", re.I)
_CSS_ESCAPE = re.compile(r"\\([0-9a-fA-F]{1,6})\s?|\\(.)", re.S)


def _escaped_char(m: re.Match) -> str:
    if m.group(1) is None:
        return m.group(2)
    cp = int(m.group(1), 16)
    return chr(cp) if 0 < cp <= 0x10FFFF and not 0xD800 <= cp <= 0xDFFF else "\ufffd"


def css_unescape(css: str) -> str:
    """CSS as the browser reads it: ``\\72`` → ``r``, ``\\(`` → ``(``."""
    return _CSS_ESCAPE.sub(_escaped_char, css)


# A mail of plain text has no colours of its own: in the dark design it is shown dark. A mail
# in HTML brings its colours along and keeps its white page (F8-22).
_DARK = "html{color-scheme:dark}body{background:#1c1c1e;color:#f2f2f7}a{color:#6cb0ff}"
PLAIN_DARK = {"dark": _DARK, "system": "@media (prefers-color-scheme: dark){" + _DARK + "}"}


def render_frame(body_html: str, same_frame: bool = False, extra_style: str = "") -> str:
    target = "_self" if same_frame else "_blank"
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        "<meta name=\"referrer\" content=\"no-referrer\">"
        f"<base target=\"{target}\">"
        f"<style>{FRAME_STYLE}{extra_style}</style></head><body>{body_html}</body></html>"
    )


_URL = re.compile(r"\bhttps?://[^\s<>\"'()]+", re.I)


def render_plain(text: str, go_prefix: str | None = None, direct: Callable[[str], bool] = _never,
                 theme: str = "") -> str:
    """``theme``: the brightness the user chose ("dark", "system" or anything else for light)."""
    dark = PLAIN_DARK.get(theme, "")
    if go_prefix is None:
        return render_frame(f"<pre class=\"plain\">{html_lib.escape(text)}</pre>", extra_style=dark)
    out, pos = [], 0
    for m in _URL.finditer(text):       # in the text itself: escaped, "<https://…>" would end in "&gt;"
        url = m.group(0).rstrip(".,;:")
        shown = html_lib.escape(url)
        attrs = (f'target="_blank" rel="noopener noreferrer" href="{shown}"' if direct(url)
                 else f'href="{html_lib.escape(go_prefix + quote(url, safe=""))}"')
        out += [html_lib.escape(text[pos:m.start()]), f"<a {attrs}>{shown}</a>"]
        pos = m.start() + len(url)
    body = "".join(out) + html_lib.escape(text[pos:])
    return render_frame(f"<pre class=\"plain\">{body}</pre>", same_frame=True, extra_style=dark)


def frame_csp(allow_remote: bool, links: bool = False) -> str:
    """``links``: links may open a new tab (the frame itself stays without scripts)."""
    img = "data: http: https:" if allow_remote else "data:"
    style = "'unsafe-inline' http: https:" if allow_remote else "'unsafe-inline'"
    font = "data: http: https:" if allow_remote else "data:"
    return (
        f"default-src 'none'; img-src {img}; style-src {style}; font-src {font}; "
        "form-action 'none'; base-uri 'none'; frame-ancestors 'self'; "
        "sandbox allow-same-origin" + (" allow-popups allow-popups-to-escape-sandbox" if links else "")
    )


def content_disposition(name: str, inline: bool = False) -> str:
    """Content-Disposition for a file name from a mail (RFC 6266): an ASCII
    ``filename`` for old clients plus the full name as ``filename*``. Header
    values must be Latin-1 – a "€" or emoji in the raw name gave HTTP 500."""
    name = re.sub(r"[\x00-\x1f\x7f]", "", name or "").strip()[:200] or "download"
    plain = re.sub(r'[^\x20-\x7e]|["\\;]', "_", name)
    value = f'{"inline" if inline else "attachment"}; filename="{plain}"'
    if plain != name:
        value += f"; filename*=UTF-8''{quote(name, safe='')}"
    return value
