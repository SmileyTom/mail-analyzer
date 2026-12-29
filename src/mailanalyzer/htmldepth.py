"""Flatten absurdly deep HTML before it is cleaned.

The HTML cleaner (nh3/html5ever) needs time that grows with the square of the
nesting depth: one 1 MB mail of 200 000 nested ``<div>`` took a minute of CPU
per view. Real mail is rarely nested deeper than a few dozen levels. Tags below
``MAX_DEPTH`` are dropped – their text stays, only that deep formatting is lost.

An estimate of the depth alone can be fooled: wherever the estimate and the
real parser read the markup differently (``<!-->``, ``<div/>``, an end tag the
parser ignores …), the nesting slips through (SR5 C5-01). So the markup is not
only measured but written again from what was understood:

- tokens follow the HTML5 tokenizer (comments incl. ``<!-->`` and ``--!>``,
  quoted attributes, raw text of ``<style>``/``<textarea>``/…); comments and
  doctypes are left out (the cleaner drops them anyway);
- a ``<`` that is not a tag is written as ``&lt;``, also every ``<`` inside
  raw text – so the parser sees exactly the tags written here;
- every element that is closed here, by its end tag or implicitly, gets an
  explicit end tag, and an end tag the parser would ignore is left out.

The parser then cannot nest deeper than this model. One linear pass; it only
removes tags, never text.
"""
from __future__ import annotations

import re
from bisect import bisect_right

MAX_DEPTH = 256
MAX_PENDING = 6         # formatting elements reopened after an implicit close
MAX_REOPEN = 8          # elements reopened when a formatting element ends inside them
MAX_REOPEN_TAG = 2000   # a longer start tag is reopened without its attributes (SR6 C6-02)
PASS_THROUGH = 16_384   # inputs this small with few "<" go to the cleaner unchanged
# the parser lowercases ASCII letters only – "Ä" or the Kelvin sign stay as they are;
# str.lower() would turn </xÄ> into </xä>, an end tag the parser ignores (SR6 C6-01)
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def _ascii_ci(name: str) -> str:
    """A regex for ``name`` that ignores ASCII case only (re.I also folds "ſ", "K" …)."""
    return "".join(f"[{c}{c.upper()}]" if "a" <= c <= "z" else re.escape(c) for c in name)

_S = r"[\t\n\f\r ]"
_VALUE = r"""(?:"[^"]*+(?:"|\Z)|'[^']*+(?:'|\Z)|[^\t\n\f\r >]*+)"""
_ATTR = rf"(?:=|[^\t\n\f\r />=])[^\t\n\f\r />=]*+(?:{_S}*+={_S}*+{_VALUE})?+"
_TOKEN = re.compile(
    r"<!--(?:>|->|.*?(?:--!?>|\Z))"                      # comment; <!--> and <!---> are complete
    r"|<[!?][^>]*+(?:>|\Z)"                              # doctype, CDATA, bogus comment
    r"|</(?![a-zA-Z])[^>]*+(?:>|\Z)"                     # </> and </3…> – ignored by the parser
    rf"|<(/?)([a-zA-Z][^\t\n\f\r />]*+)((?:(?:{_S}|/(?!>))++|{_ATTR})*+)(/?)(>|\Z)",
    re.S)

_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source",
         "track", "wbr", "basefont", "bgsound", "frame", "keygen"}
_RAW = {"style", "script", "xmp", "iframe", "noembed", "noframes", "noscript", "title", "textarea"}
_SPECIAL = {
    "address", "applet", "area", "article", "aside", "base", "basefont", "bgsound", "blockquote", "body", "br",
    "button", "caption", "center", "col", "colgroup", "dd", "details", "dir", "div", "dl", "dt", "embed",
    "fieldset", "figcaption", "figure", "footer", "form", "frame", "frameset", "h1", "h2", "h3", "h4", "h5", "h6",
    "head", "header", "hgroup", "hr", "html", "iframe", "img", "input", "keygen", "li", "link", "listing", "main",
    "marquee", "menu", "meta", "nav", "noembed", "noframes", "noscript", "object", "ol", "p", "param",
    "plaintext", "pre", "script", "search", "section", "select", "source", "style", "summary", "table", "tbody",
    "td", "template", "textarea", "tfoot", "th", "thead", "title", "tr", "track", "ul", "wbr", "xmp",
    "mi", "mo", "mn", "ms", "mtext", "annotation-xml", "foreignobject", "desc"}
_SCOPE = {"applet", "caption", "html", "table", "td", "th", "marquee", "object", "template",
          "mi", "mo", "mn", "ms", "mtext", "annotation-xml", "foreignobject", "desc"}
_SETS = {
    "special": _SPECIAL,
    "list": _SPECIAL - {"address", "div", "p"},          # where <li>/<dd>/<dt> stop looking
    "scope": _SCOPE,
    "button": _SCOPE | {"button"},
    "listitem": _SCOPE | {"ol", "ul"},
    "table": {"html", "table", "template"},
}
# special only inside <math>/<svg>; elsewhere ordinary unknown elements (SR6 C6-03)
_FOREIGN_ONLY = {"mi", "mo", "mn", "ms", "mtext", "annotation-xml", "foreignobject", "desc"}
_FORMATTING = {"a", "b", "big", "code", "em", "font", "i", "nobr", "s", "small", "strike", "strong", "tt", "u"}
_MARKERS = {"applet", "marquee", "object", "template", "td", "th", "caption"}
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
# start tags that close an open <p> (when it is in button scope)
_CLOSES_P = {"address", "article", "aside", "blockquote", "center", "details", "dialog", "dir", "div", "dl",
             "fieldset", "figcaption", "figure", "footer", "header", "hgroup", "main", "menu", "nav", "ol", "p",
             "search", "section", "summary", "ul", "pre", "listing", "form", "li", "dd", "dt", "plaintext",
             "table", "xmp"} | _HEADINGS
_TABLE_PARTS = {"tbody", "thead", "tfoot"}


class _Model:
    """The stack of open elements, with the positions of each name and of each
    kind of scope boundary, so every lookup is O(1)."""

    def __init__(self, max_depth: int, budget: int = 0):
        self.max_depth = max_depth
        self.budget = budget          # bytes that reopened start tags may add in all (SR6 C6-02)
        self.stack: list[tuple[str, bool, str]] = []       # (name, kept, start tag as written)
        self.pos: dict[str, list[int]] = {}
        self.sets: dict[str, list[int]] = {k: [] for k in _SETS}
        self.kept = 0
        self.pending: list[tuple[str, str]] = []           # formatting elements to reopen
        self.out: list[str] = []

    # -- lookups
    def top(self, name: str) -> int:
        p = self.pos.get(name)
        return p[-1] if p else -1

    def top_set(self, kind: str) -> int:
        p = self.sets[kind]
        return p[-1] if p else -1

    def lowest_above(self, names, floor: int) -> int:
        """The lowest position of any of ``names`` above ``floor`` (or -1)."""
        best = -1
        for n in names:
            p = self.pos.get(n)
            if p:
                i = bisect_right(p, floor)
                if i < len(p) and (best < 0 or p[i] < best):
                    best = p[i]
        return best

    # -- changes
    def foreign(self) -> bool:
        return self.top("svg") >= 0 or self.top("math") >= 0

    def special(self, name: str) -> bool:
        return name in _SPECIAL and (name not in _FOREIGN_ONLY or self.foreign())

    def push(self, name: str, tag: str) -> None:
        keep = self.kept < self.max_depth
        idx = len(self.stack)
        plain = name in _FOREIGN_ONLY and not self.foreign()
        self.stack.append((name, keep, tag))
        self.pos.setdefault(name, []).append(idx)
        for kind, names in _SETS.items():
            if name in names and not plain:
                self.sets[kind].append(idx)
        if keep:
            self.kept += 1
            self.out.append(tag)
        if name in _MARKERS:
            self.pending.clear()

    def pop_to(self, idx: int, own: str | None = None, remember: bool = True) -> None:
        """Close everything down to and including position ``idx``. Formatting
        elements closed on the way (not by their own end tag) are reopened later,
        as the parser does."""
        closed: list[tuple[str, str]] = []
        while len(self.stack) > idx:
            name, keep, tag = self.stack.pop()
            i = len(self.stack)
            self.pos[name].pop()
            for kind in _SETS:
                if self.sets[kind] and self.sets[kind][-1] == i:
                    self.sets[kind].pop()
            if keep is not False:
                self.kept -= 1
            if keep:
                self.out.append(f"</{name}>")
            if name in _MARKERS:
                self.pending.clear()
                closed.clear()
            elif keep is not None and remember and name in _FORMATTING and not (i == idx and name == own):
                closed.append((name, tag))
        # reopened outermost first, as the parser does (SR6 C6-03: innermost first swapped colours)
        self.pending.extend(reversed(closed))
        del self.pending[:-MAX_PENDING]

    def reopen_tag(self, name: str, tag: str) -> str | None:
        """The start tag to write again – shortened when long, none once the
        budget is spent (then the text stays, only that formatting goes)."""
        if len(tag) > MAX_REOPEN_TAG:
            tag = f"<{name}>"
        if len(tag) > self.budget:
            return None
        self.budget -= len(tag)
        return tag

    def reconstruct(self) -> None:
        if self.pending:
            todo, self.pending = self.pending, []
            for name, tag in todo:
                tag = self.reopen_tag(name, tag)
                if tag is None:
                    break
                self.push(name, tag)

    def emit(self, text: str) -> None:
        self.out.append(text)


def _start(m: _Model, name: str, tag: str, self_closing: bool) -> None:
    # elements the parser closes before this one starts
    if name in ("li", "dd", "dt"):
        i = m.top_set("list")
        if i >= 0 and (m.stack[i][0] == "li" if name == "li" else m.stack[i][0] in ("dd", "dt")):
            m.pop_to(i)
    if name in _CLOSES_P or name == "hr":
        i = m.top("p")
        if i >= 0 and i > m.top_set("button"):
            m.pop_to(i)
    if name in _HEADINGS and m.stack and m.stack[-1][0] in _HEADINGS:
        m.pop_to(len(m.stack) - 1)
    if name in {"tr", "td", "th"} | _TABLE_PARTS:
        if name == "tr":
            names, floor = ("tr", "td", "th"), max(m.top("table"), m.top("template"),
                                                   *(m.top(n) for n in _TABLE_PARTS))
        elif name in ("td", "th"):
            names, floor = ("td", "th"), max(m.top("tr"), m.top("table"), m.top("template"))
        else:
            names, floor = ("tr", "td", "th") + tuple(_TABLE_PARTS), max(m.top("table"), m.top("template"))
        i = m.lowest_above(names, floor)
        if i >= 0:
            m.pop_to(i)
    if name == "table":                           # <table> directly in a table closes that one
        i = m.top("table")
        if i >= 0 and i > max(m.top("td"), m.top("th"), m.top("caption")):
            m.pop_to(i)
    if name in ("option", "optgroup") and m.stack and m.stack[-1][0] == "option":
        m.pop_to(len(m.stack) - 1)
    if name == "optgroup" and m.stack and m.stack[-1][0] == "optgroup":
        m.pop_to(len(m.stack) - 1)
    if name == "button":
        i = m.top("button")
        if i >= 0 and i >= m.top_set("scope"):
            m.pop_to(i)
    if name in ("a", "nobr") and m.top(name) >= 0:
        _end(m, name)                             # a second <a> closes the first one
    if not m.special(name) or name in ("applet", "marquee", "object") or name in _VOID:
        m.reconstruct()
    if name in _VOID or self_closing:
        if m.kept < m.max_depth:
            m.emit(tag)
            # an explicit end, so that a parser that opens it anyway (foreign
            # content, <div/>) closes it again; </br> would be read as <br>
            if name != "br" and (self_closing or m.top("svg") >= 0 or m.top("math") >= 0):
                m.emit(f"</{name}>")
        return
    m.push(name, tag)


def _end(m: _Model, name: str) -> None:
    if name == "br":
        _start(m, "br", "<br>", False)
        return
    if name in ("body", "html"):
        return
    if name in _FORMATTING:
        for k in range(len(m.pending) - 1, -1, -1):
            if m.pending[k][0] == name:
                del m.pending[k]
                return
        i = m.top(name)
        if i < 0 or m.stack[i][1] is None:
            return
        if i < m.top_set("scope"):               # not in scope (<font><table><td>…</font>): ignored
            return
        if i >= m.top_set("special"):
            m.pop_to(i, own=name)
            return
        # across a block (<b>a<div>b</b> c</div>): the parser's adoption agency ends the
        # formatting inside the block and keeps the block. The end tag is written as it
        # stands and the parser does that work; here the element stays on the stack,
        # silent (counted for the depth, never closed or reopened) – an overestimate,
        # so the limit still holds (SR6 C6-03: closing and reopening the block drew it
        # twice, and deep cases dropped the end tag)
        if m.stack[i][1]:
            m.emit(f"</{name}>")
        n_, _keep, tag_ = m.stack[i]
        m.stack[i] = (n_, None if _keep else False, tag_)
        return
    i = m.top(name)
    if name == "p":
        if i >= 0 and i > m.top_set("button"):
            m.pop_to(i, own=name)
        elif m.kept < m.max_depth:
            m.emit("<p></p>")                    # the parser inserts an empty paragraph
        return
    if name in _HEADINGS:
        i = max(m.top(h) for h in _HEADINGS)
        if i >= 0 and i >= m.top_set("scope"):
            m.pop_to(i, own=m.stack[i][0])
        return
    if i < 0:
        return
    if name == "li":
        ok = i >= m.top_set("listitem")
    elif name in {"table", "tr", "td", "th", "caption"} | _TABLE_PARTS:
        ok = i >= m.top_set("table")
    elif m.special(name):
        ok = i >= m.top_set("scope")
    else:                                         # "any other end tag": not across a special element
        ok = i >= m.top_set("special")
    if ok:
        m.pop_to(i, own=name)


def flatten(html: str, max_depth: int = MAX_DEPTH, always: bool = False) -> str:
    """``html`` written again with at most ``max_depth`` levels of nesting (text
    kept). Returned unchanged when it cannot be that deep – unless ``always``: then
    the caller gets the rewritten form in any case (an end tag for every element)."""
    # Few "<" cannot nest deeply – but the cleaner itself reopens formatting with all
    # its attributes after every implied close, so only small inputs skip the rewrite
    if not html or (not always and html.count("<") <= max_depth and len(html) <= PASS_THROUGH):
        return html
    m = _Model(max_depth, budget=len(html) + 65_536)
    pos = 0
    n = len(html)
    while pos < n:
        t = _TOKEN.search(html, pos)
        start = t.start() if t else n
        if start > pos:
            text = html[pos:start]
            if text.strip():
                m.reconstruct()
            m.emit(text.replace("<", "&lt;"))
        if not t:
            break
        pos = t.end()
        name = t.group(2)
        if name is None or t.group(5) != ">":     # comment, doctype, bogus – or a tag cut off at the end
            continue
        name = name.translate(_ASCII_LOWER)
        if t.group(1):
            _end(m, name)
            continue
        _start(m, name, t.group(0), bool(t.group(4)))
        if name in _RAW or name == "plaintext":
            if name == "plaintext":
                end = n
            else:
                e = re.compile(rf"</{_ascii_ci(name)}(?=[\t\n\f\r />])").search(html, pos)
                end = e.start() if e else n
            raw = html[pos:end]
            if m.foreign() or name in ("noscript", "title", "textarea") or not m.stack \
                    or m.stack[-1][0] != name or not m.stack[-1][1]:
                # a parser may read it as markup after all (<style> inside <svg>, <noscript>
                # without scripting, a dropped element): no markup in it – "<!--" goes,
                # every other "<" becomes "&lt;" (the same character in <title>/<textarea>)
                raw = raw.replace("<!--", "").replace("<", "&lt;")
            # elsewhere raw text stays as written: "a < b" in <xmp>, "<" in CSS (SR6 C6-03)
            m.emit(raw)
            pos = end
    return "".join(m.out)
