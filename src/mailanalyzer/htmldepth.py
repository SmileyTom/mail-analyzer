"""Flatten absurdly deep HTML before it is cleaned.

The HTML cleaner (nh3/html5ever) needs time that grows with the square of the
nesting depth: one 1 MB mail of 200 000 nested ``<div>`` took a minute of CPU
per view. Real mail is rarely nested deeper than a few dozen levels. Tags below
``MAX_DEPTH`` are dropped – their text stays, only that deep formatting is lost.

One linear pass with a regular expression; it only removes tags, never text.
Elements that HTML closes by itself (``<p>`` before ``<p>``, ``<li>`` before
``<li>`` …) are closed here too, so long old-style mail without end tags is not
mistaken for deep nesting.
"""
from __future__ import annotations

import re

MAX_DEPTH = 256

_TOKEN = re.compile(r"<!--.*?(?:-->|\Z)|<(/?)([a-zA-Z][a-zA-Z0-9:-]{0,40})\b[^>]*>", re.S)
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source",
         "track", "wbr", "basefont", "bgsound", "frame", "keygen"}
# Elements HTML closes by itself when another one starts: start tag → (elements it
# closes, elements that stop the search). Looked for near the top of the stack only.
_LIST_STOP = {"ul", "ol", "menu", "dl", "table", "td", "th", "caption", "blockquote", "object", "template"}
_P_STOP = {"table", "td", "th", "caption", "button", "object", "template", "applet", "marquee"}
_CLOSES: dict[str, tuple[set, set]] = {
    "li": ({"li"}, _LIST_STOP),
    "dt": ({"dt", "dd"}, _LIST_STOP),
    "dd": ({"dt", "dd"}, _LIST_STOP),
    "tr": ({"tr", "td", "th"}, {"table", "thead", "tbody", "tfoot"}),
    "td": ({"td", "th"}, {"tr", "table"}),
    "th": ({"td", "th"}, {"tr", "table"}),
    "thead": ({"thead", "tbody", "tfoot", "tr", "td", "th"}, {"table"}),
    "tbody": ({"thead", "tbody", "tfoot", "tr", "td", "th"}, {"table"}),
    "tfoot": ({"thead", "tbody", "tfoot", "tr", "td", "th"}, {"table"}),
    "option": ({"option"}, {"select", "optgroup", "datalist"}),
    "optgroup": ({"optgroup", "option"}, {"select"}),
}
# block elements end an open paragraph
_CLOSES_P = {"p", "div", "ul", "ol", "dl", "blockquote", "table", "h1", "h2", "h3", "h4", "h5", "h6", "pre",
             "form", "address", "article", "aside", "center", "details", "dialog", "dir", "fieldset",
             "figcaption", "figure", "footer", "header", "main", "menu", "nav", "section", "summary", "listing"}
_NEAR = 16


def flatten(html: str, max_depth: int = MAX_DEPTH) -> str:
    """``html`` with tags below ``max_depth`` levels removed (text kept). Returns
    the string unchanged when it is not that deep."""
    if not html or html.count("<") <= max_depth:
        return html
    stack: list[tuple[str, bool]] = []      # (tag, kept)
    counts: dict[str, int] = {}
    kept_depth = 0
    out: list[str] = []
    pos = 0
    changed = False

    def pop() -> bool:
        nonlocal kept_depth
        name, kept = stack.pop()
        counts[name] -= 1
        if kept:
            kept_depth -= 1
        return kept

    for m in _TOKEN.finditer(html):
        name = m.group(2)
        if name is None:                    # comment: no tags inside
            continue
        name = name.lower()
        if name in _VOID or m.group(0).endswith("/>"):
            continue
        if not m.group(1):                  # start tag
            rules = []
            if name in _CLOSES:
                rules.append(_CLOSES[name])
            if name in _CLOSES_P:
                rules.append(({"p"}, _P_STOP))
            for targets, stops in rules:
                if not any(counts.get(x) for x in targets):
                    continue
                cut = None
                for i in range(len(stack) - 1, max(-1, len(stack) - 1 - _NEAR), -1):
                    if stack[i][0] in targets:
                        cut = i             # the deepest one before a stop
                    elif stack[i][0] in stops:
                        break
                if cut is not None:
                    while len(stack) > cut:
                        pop()
            keep = kept_depth < max_depth
            stack.append((name, keep))
            counts[name] = counts.get(name, 0) + 1
            if keep:
                kept_depth += 1
            else:
                out.append(html[pos:m.start()])
                pos = m.end()
                changed = True
        else:                               # end tag
            if not counts.get(name):
                continue                    # stray: the parser ignores it as well
            kept = True
            while stack:
                top = stack[-1][0]
                kept = pop()
                if top == name:
                    break
            if not kept:
                out.append(html[pos:m.start()])
                pos = m.end()
                changed = True
    if not changed:
        return html
    out.append(html[pos:])
    return "".join(out)
