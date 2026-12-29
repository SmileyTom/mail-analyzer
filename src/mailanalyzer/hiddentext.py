"""What a mail hides from its reader stays out of the quote (review 8, B8-15).

Quoting keeps the elements and drops ``style``, ``class`` and ``hidden`` – and
with them whatever kept a text out of sight. A sentence the reader never saw
("please transfer …") would stand in the reply as an ordinary paragraph and go
out under the user's name. ``visible_only`` therefore removes, before the HTML
is cleaned or turned into text, what the mail itself hides:

* whole elements: ``display:none``, ``opacity:0``, the attribute ``hidden``, no height or width with ``overflow:hidden``, moved far
  out of the picture, clipped away;
* text: ``visibility:hidden``, font size 0, transparent, or in the colour of
  its background.

The rules come from the ``style`` attribute and from ``<style>`` blocks
(selectors of tags, classes and ids, also "inside of", in the order they are
written). Rules inside ``@media`` count only where the condition holds at
every usual width – a version for narrow screens is not "hidden".

This is no browser: text hidden by a selector it does not follow (attributes,
``:nth-child`` …), by a picture as background or by an element laid over it
stays in the quote. And it is one pass in linear time, never raising: if the
markup cannot be read, the text is returned as it came.
"""
from __future__ import annotations

import logging
import re
from html.parser import HTMLParser

from .htmldepth import flatten

log = logging.getLogger(__name__)

MAX_CSS = 500_000            # characters of <style> looked at
MAX_RULES = 5000
MAX_PER_KEY = 60
MAX_STEPS = 2_000_000
FAR = 500.0                  # px out of the picture
TINY = 1.0                   # px: a font this small is not read

_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source",
         "track", "wbr"}
# their content never reaches a quote (composehtml.clean drops it as well)
_DROPPED = {"script", "style", "head", "title", "template", "noscript", "iframe", "object", "svg", "math",
            "textarea", "select"}
_WATCHED = {"display", "visibility", "opacity", "font-size", "font", "color", "background", "background-color",
            "background-image",
            "mso-hide", "height", "max-height", "width", "max-width", "overflow", "overflow-x", "overflow-y",
            "position", "left", "top", "right", "bottom", "margin-left", "margin-top", "text-indent", "clip",
            "clip-path"}
_STYLE_BLOCKS = re.compile(r"<style[^>]*>(.*?)(?:</style>|$)", re.I | re.S)
_CSS_COMMENT = re.compile(r"/\*.*?(?:\*/|$)", re.S)
_COMPOUND = re.compile(r"^([a-z][a-z0-9]*|\*)?((?:[.#][\w-]+)*)$", re.I)
_LENGTH = re.compile(r"^(-?(?:\d+\.?\d*|\.\d+))\s*(px|pt|em|rem|ex|ch|%|vw|vh|in|cm|mm)?$")
_WIDTH_COND = re.compile(r"(min|max)-(?:device-)?width\s*:\s*(\d+\.?\d*)\s*(px|em|rem)?", re.I)
_RGB = re.compile(r"^rgba?\(\s*(\d+\.?\d*)(%?)\s*[, ]\s*(\d+\.?\d*)%?\s*[, ]\s*(\d+\.?\d*)%?\s*(?:[,/]\s*(\d*\.?\d+)(%?)\s*)?\)$")
_NAMED = {"white": (255, 255, 255), "black": (0, 0, 0), "snow": (255, 250, 250), "ivory": (255, 255, 240),
          "ghostwhite": (248, 248, 255), "whitesmoke": (245, 245, 245), "floralwhite": (255, 250, 240),
          "red": (255, 0, 0), "blue": (0, 0, 255), "green": (0, 128, 0), "gray": (128, 128, 128),
          "grey": (128, 128, 128), "silver": (192, 192, 192), "yellow": (255, 255, 0), "navy": (0, 0, 128)}
_TRANSPARENT = "transparent"
_SIZE_WORDS = {"xx-small", "x-small", "small", "medium", "large", "x-large", "xx-large", "xxx-large",
               "smaller", "larger"}


# ----------------------------------------------------------------------------- values
def _decls(style: str) -> dict[str, str]:
    """``a:b; c:d !important`` → {a: b, c: d} for the properties that can hide something."""
    out: dict[str, str] = {}
    for part in style.split(";"):
        name, colon, value = part.partition(":")
        name = name.strip().lower()
        if colon and name in _WATCHED:
            out[name] = value.replace("!important", "").strip().lower()
    return out


def _px(value: str | None) -> float | None:
    """A length in px (em and the like roughly, by 16 px); None: not a plain length."""
    m = _LENGTH.match(value or "")
    if not m:
        return None
    n, unit = float(m.group(1)), m.group(2) or "px"
    return n * {"px": 1.0, "pt": 4 / 3, "in": 96.0, "cm": 37.8, "mm": 3.78}.get(unit, 16.0 if unit != "%" else 1.0)


def _colour(value: str | None):
    """(r, g, b), ``_TRANSPARENT``, or None when it cannot be told (a name not known here, a
    picture, a gradient, a variable)."""
    v = (value or "").strip().lower()
    if not v:
        return None
    if v == _TRANSPARENT:
        return _TRANSPARENT
    if v in _NAMED:
        return _NAMED[v]
    if v.startswith("#"):
        h = v[1:]
        if len(h) in (3, 4) and all(c in "0123456789abcdef" for c in h):
            if len(h) == 4 and h[3] == "0":
                return _TRANSPARENT
            return tuple(int(c * 2, 16) for c in h[:3])
        if len(h) in (6, 8) and all(c in "0123456789abcdef" for c in h):
            if len(h) == 8 and h[6:] == "00":
                return _TRANSPARENT
            return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return None
    m = _RGB.match(v)
    if m:
        if m.group(5) is not None and float(m.group(5)) <= 0.02:
            return _TRANSPARENT
        scale = 2.55 if m.group(2) else 1.0
        return tuple(min(255, int(float(m.group(i)) * scale)) for i in (1, 3, 4))
    return None


def _background(d: dict[str, str]):
    """The colour an element paints behind its text; "?" when it paints something that is
    no plain colour; None when it paints nothing."""
    if d.get("background-image", "none") not in ("none", "initial", "unset"):
        return "?"
    if "background-color" in d:
        c = _colour(d["background-color"])
        return None if c == _TRANSPARENT else (c or "?")
    v = d.get("background")
    if v is None or v in ("none", _TRANSPARENT, "inherit", "initial", "unset"):
        return None
    if "url(" in v or "gradient(" in v or "var(" in v:
        return "?"                                   # a picture, a gradient
    c = _colour(v) or next((c for c in map(_colour, v.split()) if c), None)
    return None if c == _TRANSPARENT else (c or "?")


def _same(a, b) -> bool:
    return isinstance(a, tuple) and isinstance(b, tuple) and max(abs(x - y) for x, y in zip(a, b)) <= 12


def _gone(d: dict[str, str]) -> bool:
    """The element and everything in it is out of sight; nothing inside can undo that."""
    if d.get("display") == "none":                   # not mso-hide: that hides from one mail program only
        return True
    opacity = _px(d.get("opacity", "").rstrip("%")) if "opacity" in d else None
    if opacity is not None and opacity <= (2.0 if d["opacity"].endswith("%") else 0.02):
        return True
    cut = any(d.get(k) in ("hidden", "clip") for k in ("overflow", "overflow-x", "overflow-y"))
    if cut and any((n := _px(d.get(k))) is not None and n <= 0 for k in ("height", "max-height", "width", "max-width")):
        return True
    if (n := _px(d.get("text-indent"))) is not None and n <= -FAR:
        return True
    if d.get("position") in ("absolute", "fixed"):
        if any((n := _px(d.get(k))) is not None and n <= -FAR
               for k in ("left", "top", "right", "bottom", "margin-left", "margin-top")):
            return True
        if re.match(r"rect\(\s*[01](?:px)?[\s,]+[01](?:px)?[\s,]+[01](?:px)?[\s,]+[01](?:px)?\s*\)", d.get("clip", "")):
            return True
    return bool(re.match(r"(?:inset\(\s*(?:50|100)%|circle\(\s*0)", d.get("clip-path", "")))


def _font_size(d: dict[str, str]) -> str | None:
    """"zero", "fine", or None when the element takes the size of what it is in."""
    v = d.get("font-size")
    if v is None and "font" in d:                    # the shorthand: "0/0 a", "italic 12px/1.4 serif"
        v = next((w.split("/")[0] for w in d["font"].split()
                  if w.split("/")[0] in _SIZE_WORDS or _LENGTH.match(w.split("/")[0])), None)
    if v is None:
        return None
    if v in _SIZE_WORDS:
        return "fine"
    m = _LENGTH.match(v)
    if not m:
        return None
    n, unit = float(m.group(1)), m.group(2) or "px"
    if n <= 0:
        return "zero"
    if unit in ("em", "%", "ex", "ch"):
        return None                                  # a share of the surrounding size: zero stays zero
    return "zero" if (_px(v) or 0) <= TINY else "fine"


# ----------------------------------------------------------------------------- <style>
_MEDIA_WORDS = re.compile(r"\b(?:only|screen|all|and)\b|[\s,]")


def _everywhere(prelude: str) -> bool:
    """Does this at-rule hold on every screen (so that what it hides is hidden)? Only a plain
    ``@media screen`` or a width every screen has – a rule for dark mode, for print, for one
    mail program or behind any other condition is not followed."""
    p = prelude.strip().lower()
    if not p.startswith("@media"):
        return False
    rest = p[len("@media"):]
    for whole, kind, n, unit in re.findall(r"(\(\s*(min|max)-(?:device-)?width\s*:\s*(\d+\.?\d*)\s*(px|em|rem)?\s*\))", rest):
        px = float(n) * (1.0 if unit in ("", "px") else 16.0)
        if (kind == "max" and px < 2000) or (kind == "min" and px > 320):
            return False
        rest = rest.replace(whole, " ")
    return not _MEDIA_WORDS.sub("", rest)


class _Rules:
    """Rules of the ``<style>`` blocks that can hide something, found by the last part of
    their selector."""

    def __init__(self, html: str) -> None:
        self.by_key: dict[str, list] = {}
        self.count = 0
        self.steps = 0                               # looking at the elements around: bounded (MAX_STEPS)
        css = " ".join(_STYLE_BLOCKS.findall(html[:3_000_000]))[:MAX_CSS]
        if not css.strip():
            return
        from .web.sanitize import css_unescape
        css = css_unescape(_CSS_COMMENT.sub("", css))
        skipping = False                             # inside an at-rule that does not always hold
        for chunk in css.split("}"):                 # linear: every "}" ends a rule (or an at-rule)
            head, brace, body = chunk.rpartition("{")
            if not brace:
                skipping = False                     # the "}" that ends an at-rule
                continue
            outer, brace2, selectors = head.rpartition("{")
            if brace2 or head.lstrip().startswith("@"):
                prelude = outer if brace2 else head
                if prelude.lstrip().startswith("@"):
                    skipping = not _everywhere(prelude)
                if not brace2:
                    continue                         # "@font-face { … }": no selector
            if skipping:
                continue
            decls = _decls(body)
            if not decls:
                continue
            for sel in selectors.split(","):
                self._add(sel, decls)
                if self.count >= MAX_RULES:
                    return

    @staticmethod
    def _compound(part: str):
        """(tag, id, classes) of ``div.a#b``; None for what is not followed (``:hover``, ``[x]``)."""
        m = _COMPOUND.match(part)
        if not m or not part:
            return None
        tag = (m.group(1) or "").lower()
        names = re.findall(r"([.#])([\w-]+)", m.group(2))
        return ("" if tag == "*" else tag, next((n for kind, n in names if kind == "#"), ""),
                frozenset(n for kind, n in names if kind == "."))

    def _add(self, selector: str, decls: dict[str, str]) -> None:
        selector = selector.strip()
        if not selector or "+" in selector or "~" in selector:
            return                                   # neighbours: not followed
        parts = [self._compound(p) for p in re.split(r"[\s>]+", selector) if p]
        if not parts or None in parts or len(parts) > 8:
            return
        tag, ident, classes = parts[-1]
        key = "#" + ident if ident else "." + min(classes) if classes else tag
        if not key:
            return                                   # "*": a mail that hides everything shows nothing anyway
        above = tuple(p for p in reversed(parts[:-1]) if any(p))      # nearest first; "*" asks nothing
        self.count += 1
        rules = self.by_key.setdefault(key, [])
        for i, (n, rtag, rid, rclasses, rabove, rdecls) in enumerate(rules):
            if (rtag, rid, rclasses, rabove) == (tag, ident, classes, above):   # the same selector again
                rules[i] = (n, rtag, rid, rclasses, rabove, {**rdecls, **decls})
                return
        if len(rules) < MAX_PER_KEY:                 # more than that under one name is no real mail
            rules.append((self.count, tag, ident, classes, above, decls))

    def _inside(self, above: tuple, stack: list) -> bool:
        """Is the element inside elements matching ``above`` (nearest first)? ">" counts as
        "somewhere inside": a rule may so reach a little further than in a browser."""
        i = len(stack) - 1
        for tag, ident, classes in above:
            while i > 0:
                f = stack[i]
                i -= 1
                self.steps += 1
                if (not tag or f.tag == tag) and (not ident or f.ident == ident) and classes <= f.classes:
                    break
            else:
                return False
        return True

    def for_element(self, tag: str, ident: str, classes: frozenset, stack: list) -> dict[str, str]:
        if not self.by_key:
            return {}
        found = []
        for key in [tag, "#" + ident, *("." + c for c in sorted(classes)[:30])]:
            for rule in self.by_key.get(key, ()):
                _, rtag, rid, rclasses, above, _ = rule
                if (not rtag or rtag == tag) and (not rid or rid == ident) and rclasses <= classes:
                    if above and (self.steps > MAX_STEPS or not self._inside(above, stack)):
                        continue
                    found.append(rule)
        out: dict[str, str] = {}
        for rule in sorted({r[0]: r for r in found}.values(), key=lambda r: r[0]):
            out.update(rule[5])
        return out


# ----------------------------------------------------------------------------- the pass
_NONE: frozenset = frozenset()


class _Frame:
    __slots__ = ("tag", "gone", "unseen", "size", "colour", "behind", "ident", "classes")

    def __init__(self, tag, gone, unseen, size, colour, behind, ident="", classes=_NONE):
        self.tag, self.gone, self.unseen, self.size, self.colour, self.behind = tag, gone, unseen, size, colour, behind
        self.ident, self.classes = ident, classes


class _Visible(HTMLParser):
    def __init__(self, rules: _Rules) -> None:
        super().__init__(convert_charrefs=False)
        self.rules = rules
        self.out: list[str] = []
        self.removed = False
        # a page: black on white
        self.stack = [_Frame("", False, False, "fine", (0, 0, 0), (255, 255, 255))]

    def _text_hidden(self) -> bool:
        top = self.stack[-1]
        return (top.gone or top.unseen or top.size == "zero" or top.colour == _TRANSPARENT
                or _same(top.colour, top.behind))

    def handle_starttag(self, tag, attrs):
        top = self.stack[-1]
        if top.gone:
            if tag not in _VOID:
                self.stack.append(_Frame(tag, True, True, top.size, top.colour, top.behind))
            return
        a = {k: (v or "") for k, v in attrs}
        d: dict[str, str] = {}
        if a.get("bgcolor"):
            d["background-color"] = a["bgcolor"].strip().lower()
        if a.get("background"):                      # a picture behind the cell
            d["background-image"] = "url()"
        if tag == "font" and a.get("color"):
            d["color"] = a["color"].strip().lower()
        if tag == "body" and a.get("text"):
            d["color"] = a["text"].strip().lower()
        ident, classes = a.get("id", ""), frozenset(a.get("class", "").split()[:60])
        d.update(self.rules.for_element(tag, ident, classes, self.stack))
        if a.get("style"):
            style = a["style"]
            if "\\" in style:
                from .web.sanitize import css_unescape
                style = css_unescape(style)
            d.update(_decls(_CSS_COMMENT.sub("", style)))
        hides = "hidden" in a or _gone(d)
        gone = hides or tag in _DROPPED
        visibility = d.get("visibility")
        unseen = (visibility in ("hidden", "collapse")) if visibility in ("hidden", "collapse", "visible") else top.unseen
        size = _font_size(d) or top.size
        colour = top.colour
        if "color" in d:
            c = _colour(d["color"])
            colour = top.colour if d["color"] in ("inherit", "unset") else (c if c is not None else "?")
        behind = _background(d) or top.behind
        if hides:
            self.removed = True
        if not gone:
            self.out.append(self.get_starttag_text() or "")
        if tag not in _VOID:
            self.stack.append(_Frame(tag, gone, unseen, size, colour, behind, ident, classes))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)             # "<div/>" opens a div; a void element pushes nothing

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                gone = self.stack[i].gone
                del self.stack[i:]
                if not gone:
                    self.out.append(f"</{tag}>")
                return
        # an end tag without its element: a browser ignores it

    def _text(self, raw: str, blank: bool) -> None:
        if self._text_hidden():
            self.removed = self.removed or not blank
            if blank and not self.stack[-1].gone:
                self.out.append(raw)                 # spaces and line breaks between visible things stay
            return
        self.out.append(raw)

    def handle_data(self, data):
        self._text(data, not data.strip())

    def handle_entityref(self, name):
        self._text(f"&{name};", False)

    def handle_charref(self, name):
        self._text(f"&#{name};", False)

    # comments, doctype, processing instructions: nothing a quote needs


def visible_only(html: str | None) -> str:
    """``html`` without what the mail hides from its reader. Never raises."""
    if not html:
        return html or ""
    try:
        rules = _Rules(html)
        if not rules.by_key and not re.search(r"style\s*=|hidden|bgcolor|<font|text\s*=", html, re.I):
            return html                              # nothing here could hide anything
        parser = _Visible(rules)
        # written again with an end tag for every element: the levels below are the browser's
        parser.feed(flatten(html, always=True))
        parser.close()
        return "".join(parser.out) if parser.removed else html
    except Exception:                                # noqa: BLE001 – a quote must never fail over this
        log.exception("looking for hidden text")
        return html
