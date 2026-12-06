"""The in-app help: Markdown pages per language (see README.md), rendered once
and kept in memory, a search index and the short texts for the hover overlay."""
from __future__ import annotations

import html
import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml
from markdown_it import MarkdownIt

ROOT = Path(__file__).parent
LANGS = ("de", "en")

# section id → label (German key for _()), in the order of the navigation
SECTIONS = [
    ("start", "Erste Schritte"),
    ("reading", "Mails lesen"),
    ("tidy", "Aufräumen"),
    ("writing", "Schreiben & Senden"),
    ("search", "Suchen"),
    ("contacts", "Adressbuch"),
    ("analysis", "Analyse verstehen"),
    ("knowledge", "E-Mail-Sicherheit einfach erklärt"),
    ("running", "Einrichtung & Betrieb"),
    ("keys", "Tastaturkürzel"),
]
PILLS = {"pass", "fail", "softfail", "neutral", "none", "temperror", "permerror", "policy", "high", "warn", "ok",
         "info", "red", "yellow", "green", "grey"}
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")


@dataclass
class Page:
    id: str
    lang: str
    title: str
    section: str
    order: int
    summary: str
    keywords: list[str]
    html: str
    headings: list[tuple[str, str, int]] = field(default_factory=list)   # (anchor, text, level) of h2/h3
    text: str = ""                                                   # plain text for the search
    links: list[str] = field(default_factory=list)                   # help links "page#anchor"
    shots: list[str] = field(default_factory=list)
    diagrams: list[str] = field(default_factory=list)


def slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower().replace("ß", "ss"))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:60] or "abschnitt"


_SVG_TAGS = {"svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text", "tspan",
             "title", "desc"}
_SVG_ATTRS = {"aria-label", "aria-hidden", "class", "cx", "cy", "d", "fill", "fill-opacity", "font-family",
              "font-size", "font-weight", "font-style", "height", "opacity", "points", "r", "role", "rx", "ry",
              "stroke", "stroke-dasharray", "stroke-linecap", "stroke-linejoin", "stroke-opacity", "stroke-width",
              "text-anchor", "text-decoration", "transform", "viewBox", "width", "x", "x1", "x2", "y", "y1", "y2",
              "dx", "dy"}


def _svg_allowed(svg: str) -> bool:
    """Only plain drawing elements and attributes – no scripts, styles, links,
    foreign content or event handlers, whatever a file contains (SR5)."""
    return _svg_tree(svg) is not None


def _svg_tree(svg: str):
    """The checked element tree, or None. DOCTYPE/entities, processing
    instructions and CDATA are refused outright: the parser would hide them
    from the check (SR6 D6-08)."""
    import xml.etree.ElementTree as ET
    body = re.sub(r"^\s*<\?xml[^>]*\?>", "", svg)
    if "<!DOCTYPE" in body.upper() or "<!ENTITY" in body.upper() or "<?" in body or "<![CDATA[" in body:
        return None
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return None
    for el in root.iter():
        if not isinstance(el.tag, str) or el.tag.rpartition("}")[2] not in _SVG_TAGS:
            return None
        if any(a.rpartition("}")[2] not in _SVG_ATTRS or "url(" in v.lower() for a, v in el.attrib.items()):
            return None
    return root


def diagram_svg(name: str, lang: str) -> str:
    """A diagram as inline SVG (our own files; nothing from outside)."""
    if not _ID.match(name):
        return ""
    for p in (ROOT / "diagrams" / f"{name}.{lang}.svg", ROOT / "diagrams" / f"{name}.de.svg",
              ROOT / "diagrams" / f"{name}.svg"):
        if p.is_file():
            root = _svg_tree(p.read_text(encoding="utf-8"))
            if root is None:
                return ""
            # what goes into the page is the checked tree itself, written anew –
            # never the file text the check looked at (SR6 D6-08)
            import xml.etree.ElementTree as ET
            ET.register_namespace("", "http://www.w3.org/2000/svg")
            root.attrib.pop("class", None)
            return ET.tostring(root, encoding="unicode").replace(
                "<svg ", '<svg class="diagram" aria-hidden="true" focusable="false" ', 1)
    return ""


def shot_file(name: str, lang: str = "de") -> Path | None:
    """A screenshot in the page language, else in German, else without language."""
    if not _ID.match(name):
        return None
    for p in (ROOT / "shots" / f"{name}.{lang}.webp", ROOT / "shots" / f"{name}.de.webp",
              ROOT / "shots" / f"{name}.webp"):
        if p.is_file():
            return p
    return None


SHOT_SCALE = 1.5     # screenshots are saved at 1.5 pixels per CSS pixel (tools/help_shots.py)


def webp_size(path: Path) -> tuple[int, int] | None:
    """Width and height of a WebP picture, read from its header (no image library needed)."""
    head = path.read_bytes()[:30]
    if len(head) < 30 or head[:4] != b"RIFF" or head[8:12] != b"WEBP":
        return None
    kind = head[12:16]
    if kind == b"VP8X":
        return 1 + int.from_bytes(head[24:27], "little"), 1 + int.from_bytes(head[27:30], "little")
    if kind == b"VP8 ":
        return int.from_bytes(head[26:28], "little") & 0x3FFF, int.from_bytes(head[28:30], "little") & 0x3FFF
    if kind == b"VP8L":
        bits = int.from_bytes(head[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    return None


_BLOCK = re.compile(r"^[ \t]*\[\[(details:[^\]\n]*|/details|tip|/tip|warn|/warn)\]\][ \t]*$", re.M)


def _split_markers(src: str) -> str:
    """Block markers on their own, surrounded by blank lines, as placeholders."""
    src = re.sub(r"^([ \t]*\[\[(?:tip|warn|details:[^\]\n]*)\]\])[ \t]*(\S.*)$", r"\1\n\2", src, flags=re.M)
    src = re.sub(r"^(.*\S)[ \t]*(\[\[/(?:tip|warn|details)\]\])[ \t]*$", r"\1\n\2", src, flags=re.M)
    return _BLOCK.sub(lambda m: f"\n\nMABLOCK{{{m.group(1)}}}\n\n", src)


def _open_block(kind: str, lang: str) -> str:
    if kind.startswith("details:"):
        return f'<details class="expert"><summary>{html.escape(kind[8:].strip())}</summary>'
    if kind in ("/details",):
        return "</details>"
    if kind in ("tip", "warn"):
        label = {"tip": ("Tipp", "Tip"), "warn": ("Achtung", "Warning")}[kind][0 if lang == "de" else 1]
        return f'<div class="hint {kind}"><strong class="hint-label">{label}</strong>'
    return "</div>"


_md = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False}).enable("table")


def render(src: str, lang: str) -> tuple[str, list[tuple[str, str, int]], list[str], list[str], list[str]]:
    out = _md.render(_split_markers(src))
    out = re.sub(r"<p>MABLOCK\{([^}]*)\}</p>", lambda m: _open_block(html.unescape(m.group(1)), lang), out)
    headings: list[tuple[str, str, int]] = []
    seen: set[str] = set()

    def head(m: re.Match) -> str:
        level, inner = m.group(1), m.group(2)
        fixed = re.search(r"\s*\{#([a-z0-9-]+)\}\s*$", inner)
        if fixed:
            inner = inner[:fixed.start()]
        text = re.sub(r"<[^>]+>", "", html.unescape(inner)).strip()
        anchor = fixed.group(1) if fixed else slug(text)
        while anchor in seen:
            anchor += "-2"
        seen.add(anchor)
        if level in ("2", "3"):
            headings.append((anchor, text, int(level)))
        return (f'<h{level} id="{anchor}">{inner}<a class="anchor" href="#{anchor}" '
                f'aria-label="#">#</a></h{level}>')
    out = re.sub(r"<h([1-4])>(.*?)</h\1>", head, out, flags=re.S)
    links: list[str] = []

    def link(m: re.Match) -> str:
        href = html.unescape(m.group(1))
        if re.match(r"^[a-z0-9][a-z0-9-]*(#[a-z0-9-]+)?$", href):
            links.append(href)
            return f'href="/help/{href}"'
        if href.startswith(("http://", "https://")):
            return f'href="{html.escape(href)}" target="_blank" rel="noopener noreferrer"'
        return m.group(0)
    out = re.sub(r'href="([^"]*)"', link, out)
    shots: list[str] = []
    diagrams: list[str] = []

    def inline(m: re.Match) -> str:
        kind, _, arg = m.group(1).partition(":")
        arg = html.unescape(arg)
        if kind == "pill":
            v = arg.strip().lower()
            return f'<span class="st s-{v}">{html.escape(v)}</span>' if v in PILLS else html.escape(arg)
        if kind == "key":
            return f"<kbd>{html.escape(arg)}</kbd>"
        if kind == "diagram":
            diagrams.append(arg)
            svg = diagram_svg(arg, lang)
            return f'<figure class="help-diagram">{svg}</figure>' if svg else ""
        if kind == "shot":
            name, _, caption = arg.partition("|")
            name = name.strip()
            shots.append(name)
            f = shot_file(name, lang)
            if f is None:
                return ""
            cap = html.escape(caption.strip())
            size = webp_size(f)
            dims = f' width="{round(size[0] / SHOT_SCALE)}" height="{round(size[1] / SHOT_SCALE)}"' if size else ""
            from .. import __version__        # a new release brings new pictures (SR5)
            return (f'<figure class="shot"><img src="/help/shots/{f.name}?v={__version__}"{dims} alt="{cap}" loading="lazy" '
                    f'decoding="async"><figcaption>{cap}</figcaption></figure>')
        return m.group(0)
    out = re.sub(r"\[\[((?:pill|key|diagram|shot):[^\]]*)\]\]", inline, out)
    # a figure alone in a paragraph: no <p> around it
    out = re.sub(r"<p>\s*(<figure.*?</figure>)\s*</p>", r"\1", out, flags=re.S)
    return out, headings, links, shots, diagrams


def _parse(path: Path, lang: str) -> Page:
    raw = path.read_text(encoding="utf-8")
    meta: dict = {}
    body = raw
    m = re.match(r"^---\n(.*?)\n---\n", raw, re.S)
    if m:
        meta = yaml.safe_load(m.group(1)) or {}
        body = raw[m.end():]
    page_html, headings, links, shots, diagrams = render(body, lang)
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<svg.*?</svg>", " ", page_html, flags=re.S)))
    return Page(id=path.stem, lang=lang, title=str(meta.get("title") or path.stem),
                section=str(meta.get("section") or "start"), order=int(meta.get("order") or 100),
                summary=str(meta.get("summary") or "").strip(),
                keywords=[str(k) for k in (meta.get("keywords") or [])],
                html=page_html, headings=headings, text=html.unescape(text).strip(),
                links=links, shots=shots, diagrams=diagrams)


@lru_cache(maxsize=None)
def pages(lang: str) -> dict[str, Page]:
    """All pages of a language (German ones fill gaps in English)."""
    lang = lang if lang in LANGS else "de"
    out: dict[str, Page] = {}
    for base in (["de"] if lang == "de" else ["de", lang]):
        for p in sorted((ROOT / base).glob("*.md")):
            if _ID.match(p.stem):
                out[p.stem] = _parse(p, base)
    return out


def nav(lang: str) -> list[tuple[str, str, list[Page]]]:
    all_ = pages(lang)
    out = []
    for sid, label in SECTIONS:
        items = sorted((p for p in all_.values() if p.section == sid), key=lambda p: (p.order, p.title))
        if items:
            out.append((sid, label, items))
    return out


@lru_cache(maxsize=None)
def index_json(lang: str) -> str:
    """The search index the help page loads when the search field is used."""
    from ..i18n import t as translate
    labels = {sid: translate(label, lang) for sid, label in SECTIONS}     # in the page language (SR5)
    items = [{"id": p.id, "t": p.title, "s": labels.get(p.section, p.section), "sec": p.section, "sum": p.summary,
              "k": p.keywords, "h": [[a, t] for a, t, _ in p.headings], "x": p.text[:6000]}
             for p in pages(lang).values()]
    return json.dumps(items, ensure_ascii=False, separators=(",", ":"))


@lru_cache(maxsize=None)
def terms(lang: str) -> dict:
    """Short explanations for the overlay: key → title, text, diagram (SVG), results, link."""
    lang = lang if lang in LANGS else "de"
    out: dict = {}
    for base in (["de"] if lang == "de" else ["de", lang]):
        f = ROOT / base / "terms.yaml"
        if f.is_file():
            for key, v in (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).items():
                if isinstance(v, dict) and _ID.match(str(key)):
                    out[str(key)] = v
    result = {}
    for key, v in out.items():
        more = str(v.get("more") or "")
        result[key] = {
            "title": str(v.get("title") or key),
            "text": " ".join(str(v.get("text") or "").split()),
            "results": {str(k).lower(): " ".join(str(x).split()) for k, x in (v.get("results") or {}).items()},
            "more": ("/help/" + more) if re.match(r"^[a-z0-9-]+(#[a-z0-9-]+)?$", more) else "",
            "svg": diagram_svg(str(v["diagram"]), lang) if v.get("diagram") else "",
        }
    return result


@lru_cache(maxsize=None)
def terms_json(lang: str) -> str:
    return json.dumps(terms(lang), ensure_ascii=False, separators=(",", ":"))


# Which explanation belongs to a traffic-light reason or a finding (German source texts, as stored)
TEXT_TERMS = {
    "Der Absendername nennt {brand} – die Adresse gehört aber zu {domain}, keiner bekannten Domain von {brand}.":
        "brand-impersonation",
    "Nennt sich {brand}, kommt aber von {domain} – gehört diese Domain wirklich zu {brand}?": "brand-impersonation",
    "Widersprüchlich: Dein Provider hat den Absender bei der Zustellung nicht bestätigt.": "dmarc-conflict",
    "Absender bestätigt: Die Mail kommt wirklich von {org}.": "dmarc",
    "Bei der Zustellung bestätigt, heute nicht mehr prüfbar.": "provider-check",
    "Absender nicht bestätigt: Die Mail stammt nicht von einem Server, den {org} dafür freigegeben hat.": "dmarc",
    "Der Absender lässt sich nicht sicher bestätigen.": "dmarc-policy",
    "Gibt sich als dein Kontakt {name} aus, ist aber anders bestätigt als sonst.": "contact-check",
    "Mail von deinem Kontakt {name}, aber anders signiert als sonst.": "contact-check",
    "Kontakt {name}: bestätigt wie gewohnt.": "contact-check",
    "Absender steht in deinem Adressbuch: {name}.": "contact-check",
    "Die KI-Zweitmeinung rät zur Vorsicht.": "ai-opinion",
    "Du hast dieser Adresse schon geschrieben oder an mindestens zwei Tagen bestätigte Mails von ihr bekommen.": "known-sender",
    "Neuer Absender, dessen Adresse {similar} zum Verwechseln ähnlich sieht.": "lookalike",
    "Link auf eine IP-Adresse statt Domain": "ip-link",
    "Link mit „user@“-Teil (verschleiert das echte Ziel)": "link-mismatch",
    "Internationalisierte Domain (Punycode)": "punycode",
    "URL-Kürzer verschleiert das Ziel": "url-shortener",
    "Formular sendet unverschlüsselt (http)": "password-form",
    "Doppelte Endung": "double-extension",
    "Viele Leerzeichen im Dateinamen (versteckt die Endung)": "double-extension",
    "Unsichtbare Richtungszeichen im Dateinamen": "double-extension",
    "Windows-Programm mit harmloser Endung": "double-extension",
    "Dateiendung passt nicht zum Content-Type": "attachment",
    "Passwortgeschütztes Archiv (Virenscanner sehen nichts)": "encrypted-archive",
    "Archiv enthält ausführbare Dateien": "attachment",
    "Archiv enthält riskante Dateien": "attachment",
    "Absenderzeile mehrdeutig": "multiple-from",
    "Keine vollständige Absenderadresse": "incomplete-from",
    "Mehrere From-Header": "multiple-from",
    "Anzeigename enthält eine andere E-Mail-Adresse": "display-name",
    "Anzeigename nennt eine fremde Domain": "display-name",
    "Absender-Domain in Punycode": "punycode",
    "Absender-Domain mit Sonderzeichen": "punycode",
    "Domain mit Sonderzeichen": "punycode",
    "Nicht signierter Inhalt angehängt (DKIM l=)": "dkim-l",
    "Kopfzeile doppelt – angezeigter Wert nicht sicher signiert": "duplicate-header",
    "Angezeigter Link ≠ echtes Ziel": "link-mismatch",
    "Richtungszeichen im Linktext": "link-mismatch",
    "Linktext per CSS eingeblendet": "link-mismatch",
    "Formular in der Mail mit Passwortfeld": "password-form",
    "Formular in der Mail": "password-form",
    "Reply-To führt zu anderer Domain (Freemail)": "reply-to",
    "Reply-To führt zu anderer Domain": "reply-to",
    "Office-Datei mit Makros": "macro",
    "HTML-Anhang (HTML-Smuggling, gefälschte Login-Seiten)": "html-attachment",
}


def term_for(text: str) -> str:
    """The explanation key for a stored reason or finding text, or ''."""
    key = TEXT_TERMS.get(text or "", "")
    if not key and (text or "").startswith(("Ausführbarer Dateityp", "Archiv enthält riskante")):
        key = "attachment"
    return key if key in terms("de") else ""


def term_link(key: str) -> str:
    """The help page (and anchor) behind an explanation key."""
    t = terms("de").get(key)
    return t["more"] if t else ""
