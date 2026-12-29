"""Phishing/malware indicators: sender, links, attachments.

No network access – everything is derived from the message itself, so the
module is cheap and safe to run on every mail. Each finding has a level:

* ``high`` – typical for phishing/malware, rarely legitimate
* ``warn`` – worth a look, often legitimate (tracking links, archives)
* ``info`` – context only, does not raise the overall level

The overall status is ``high`` / ``warn`` / ``ok``.
"""

from __future__ import annotations

import io
import ipaddress
import re
import zipfile
from functools import lru_cache
from dataclasses import dataclass, field
from email.utils import getaddresses
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote

from .. import brands
from ..parsing import MAX_DEPTH, MAX_PARTS, extract_body, mime_parts, parse_from
from ..textnorm import BIDI_CONTROLS, a_label, browser_host, browser_split, idn_confusion, skeleton, u_label, visible
from .base import AnalysisContext, Module, ModuleResult
from .dmarccheck import _PSL, org_domain

MAX_LINKS = 500

DANGEROUS_EXT = {
    "exe", "scr", "com", "pif", "bat", "cmd", "js", "jse", "vbs", "vbe", "wsf", "wsh", "ps1",
    "psm1", "hta", "lnk", "msi", "msp", "jar", "cpl", "reg", "iso", "img", "vhd", "vhdx", "one",
    "appx", "msix", "appxbundle", "dll", "sys", "inf", "scf", "application", "gadget", "xll",
}
RISKY_EXT = {
    "html": "HTML-Anhang (HTML-Smuggling, gefälschte Login-Seiten)",
    "htm": "HTML-Anhang (HTML-Smuggling, gefälschte Login-Seiten)",
    "shtml": "HTML-Anhang", "xhtml": "HTML-Anhang", "svg": "SVG kann Skripte/Links enthalten",
    "docm": "Office-Datei mit Makros", "xlsm": "Office-Datei mit Makros",
    "pptm": "Office-Datei mit Makros", "dotm": "Office-Vorlage mit Makros",
    "xlam": "Excel-Add-in mit Makros", "xlsb": "Excel-Binärdatei (Makros möglich)",
    "chm": "Kompilierte Hilfe (kann Code ausführen)", "url": "Internet-Verknüpfung",
    "zip": "Archiv", "rar": "Archiv", "7z": "Archiv", "gz": "Archiv", "tgz": "Archiv",
    "ace": "Archiv", "cab": "Archiv", "arj": "Archiv", "xz": "Archiv", "bz2": "Archiv",
}
DOC_EXT = {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "rtf", "jpg", "jpeg", "png",
           "gif", "csv", "odt", "ods", "zip", "mp3", "mp4", "wav"}
# declared content type -> plausible extensions
TYPE_EXT = {
    "application/pdf": {"pdf"},
    "image/jpeg": {"jpg", "jpeg", "jfif"},
    "image/png": {"png"},
    "image/gif": {"gif"},
    "application/msword": {"doc", "dot"},
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": {"docx"},
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {"xlsx"},
    "application/vnd.ms-excel": {"xls", "xlsx", "csv", "xlsb", "xlsm"},
    "application/zip": {"zip"},
    "text/calendar": {"ics"},
}
SHORTENERS = {
    "bit.ly", "t.co", "tinyurl.com", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly", "cutt.ly",
    "shorturl.at", "rb.gy", "t.ly", "tiny.cc", "lnkd.in", "s.id", "v.gd", "bl.ink", "short.io",
    "qrco.de", "urlz.fr", "shorturl.gg", "x.gd",
}
BIDI = re.compile("[‪-‮⁦-⁩‎‏]")
# a host name in text, in any script ("pаypal.cоm" with Cyrillic letters is read
# as a domain, as the reader does); followed by anything that is no part of a
# name, so "(paypal.com)" and "„paypal.com“" count (SR5 B5-02, B5-05)
_DOMAIN_IN_TEXT = re.compile(
    r"(?:https?://)?((?:[^\W_](?:[\w-]{0,61}[^\W_])?\.)+(?:[^\W\d_]{2,24}|xn--[a-z0-9-]{2,59}))"
    r"\.?(?![\w-])", re.I)
# click-tracking/redirect domains of newsletter services (organisational domains)
ESP_TRACKING = {
    "sendibm1.com", "sendibm2.com", "sendibm3.com", "sendibm4.com", "sendinblue.com", "brevo.com",
    "brevosend.com", "list-manage.com", "mcsv.net", "mailchimp.com", "sendgrid.net", "mailgun.org",
    "mandrillapp.com", "hubspotlinks.com", "hubspotemail.net", "hs-sites.com", "campaign-statistics.com",
    "klaviyo.com", "klclick.com", "klclick1.com", "klclick2.com", "klclick3.com", "exct.net",
    "exacttarget.com", "rs6.net", "createsend.com", "createsend1.com", "cmail19.com", "cmail20.com",
    "mjt.lu", "mailjet.com", "sendfox.com", "convertkit-mail.com", "ck.page", "substack.com",
    "beehiiv.com", "mlsend.com", "mailerlite.com", "getresponse.com", "gr8.com", "awstrack.me",
    "salesforce.com", "pardot.com", "marketo.com", "mktoweb.com", "constantcontact.com",
    "sevn.ly", "emarsys.net", "inxmail.com", "cleverreach.com", "rapidmail.de", "newsletter2go.com",
    "sparkpostmail.com", "sparkpostmail1.com", "sparkpostmail2.com", "contactpigeon.com",
    "e.customeriomail.com", "customeriomail.com", "sailthru.com", "braze.com", "iterable.com",
}
_URL_IN_TEXT = re.compile(r"\bhttps?://[^\s<>\"')\]]+", re.I)
# content: 'a' "b" attr(x) … – strings with escapes, concatenated (SR4 B4-03)
_CSS_CONTENT = re.compile(r"""(?:content|quotes|list-style(?:-type)?)\s*:\s*((?:(?:"(?:[^"\\\n]|\\.){0,300}"|'(?:[^'\\\n]|\\.){0,300}'"""
                          r"""|attr\(\s*[\w-]{1,60}\s*\))\s*){1,20})""", re.I | re.S)
_CSS_PIECE = re.compile(r""""((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|attr\(\s*([\w-]+)\s*\)""", re.I | re.S)
_CSS_ESCAPE = re.compile(r"\\(?:([0-9a-f]{1,6})\s?|(\n)|(.))", re.I | re.S)
_EMAIL = re.compile(r"[\w.+-]+@([\w-]+\.)+[\w-]{2,}", re.I)
_CSS_COMMENT = re.compile(r"/\*.*?(?:\*/|$)", re.S)
# CSS that hides text, shows it elsewhere or turns it around – a link text
# under such a rule is not what the reader sees (SR5 B5-02)
_HIDING = (r"display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse)|opacity\s*:\s*0*(?:\.0*)?\s*(?:[;!}]|$)"
           r"|font-size\s*:\s*0*(?:\.0*)?(?:px|pt|em|rem|%)?\s*(?:[;!}]|$)|color\s*:\s*transparent"
           r"|color\s*:\s*rgba\([^)]*,\s*0*(?:\.0*)?\s*\)")
_INLINE_HIDDEN = re.compile(_HIDING, re.I)
_INLINE_RTL = re.compile(r"unicode-bidi\s*:\s*(?:bidi-override|isolate-override)", re.I)
_RISKY_RULE = re.compile(_HIDING + r"|text-indent\s*:\s*-|(?:left|top|right|bottom|margin[\w-]*)\s*:\s*-"
                         r"|clip(?:-path)?\s*:|(?:max-)?(?:width|height)\s*:\s*0*(?:\.0*)?(?:px|em|%)?\s*(?:[;!}]|$)"
                         r"|transform\s*:|unicode-bidi|direction\s*:\s*rtl|writing-mode|position\s*:\s*(?:absolute|fixed)",
                         re.I)
_STYLE_BLOCKS = re.compile(r"<style[^>]*>(.*?)(?:</style>|$)", re.I | re.S)
_BLOCK_TAGS = {"p", "div", "br", "li", "ul", "ol", "td", "th", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6",
               "blockquote", "hr", "pre", "center", "section", "article", "header", "footer", "dd", "dt"}


def risky_targets(html: str) -> tuple[set[str], bool, bool]:
    """Names that ``<style>`` rules hiding, moving or reordering text apply to:
    ``.cls``, ``#id`` and bare tag names of the last part of each selector;
    whether any selector could apply to every element (``*``, ``[attr]``); and
    whether a rule turns text around (``unicode-bidi``, ``direction:rtl``)."""
    from ..web.sanitize import css_unescape
    names: set[str] = set()
    everything = turns = False
    budget = 5000                       # selectors looked at; more and every element counts
    for block in _STYLE_BLOCKS.findall(html[:3_000_000]):
        css = css_unescape(_CSS_COMMENT.sub("", block))
        # linear: each "}" ends a rule, its selector is what stands before "{"
        # (a regex over the whole block takes quadratic time on brace-less text)
        for chunk in css.split("}"):
            selectors, brace, decls = chunk.rpartition("{")
            if not brace:
                continue
            if not _RISKY_RULE.search(decls):
                continue
            turns = turns or bool(re.search(r"unicode-bidi|direction\s*:\s*rtl|writing-mode", decls, re.I))
            for sel in selectors.split(",", budget):
                budget -= 1
                if budget <= 0:
                    return names, True, True
                last = re.split(r"[\s>+~]+", sel.strip())[-1] if sel.strip() else ""
                if "::" in last or re.search(r":(?:before|after|marker)\b", last, re.I):
                    continue                    # generated content, see css_content
                last = re.sub(r":[\w-]+(?:\([^)]*\))?", "", last)
                if not last or last.startswith(("*", "[")) or "[" in last and not re.search(r"[.#]", last):
                    everything = True
                names.update("." + n.lower() for n in re.findall(r"\.([\w-]+)", last))
                names.update("#" + n.lower() for n in re.findall(r"#([\w-]+)", last))
                tag = re.match(r"[a-z][\w-]*", last, re.I)
                if tag:
                    names.add(tag.group(0).lower())
    return names, everything, turns


@dataclass
class Finding:
    level: str
    area: str       # sender | link | attachment | form
    title: str
    detail: str = ""

    def as_dict(self) -> dict:
        return {"level": self.level, "area": self.area, "title": self.title, "detail": self.detail}


@dataclass
class Link:
    href: str
    text: str = ""
    source: str = "html"   # html | text | form
    host: str | None = None
    original: str | None = None     # the target behind a mail gateway's link protection (K38)
    findings: list[str] = field(default_factory=list)
    levels: list[str] = field(default_factory=list)  # level of each finding (high | warn)
    attrs: dict = field(default_factory=dict)       # attributes of <a> (CSS attr() can show them)
    # other ways the reader may see the text: without the parts a <style> rule may
    # hide, with those parts turned around, together with the text right next to
    # the link (SR5 B5-02); each is compared with the target as well
    variants: list[str] = field(default_factory=list)
    before: str = field(default="", repr=False)        # text right before the link, no space between


_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


def css_content(html: str) -> list[tuple[str, list[str]]]:
    """Text that CSS ``content:`` puts on the page: (decoded strings joined,
    names of attributes shown with attr()) per declaration."""
    out = []
    html = _CSS_COMMENT.sub("", html)     # content: "pay"/**/"pal.com" (SR5 B5-02)
    for m in _CSS_CONTENT.finditer(html):
        text, attrs = [], []
        for p in _CSS_PIECE.finditer(m.group(1)):
            if p.group(3):
                attrs.append(p.group(3).lower())
            else:
                text.append(_css_unescape(p.group(1) if p.group(1) is not None else p.group(2)))
        out.append(("".join(text), attrs))
        if len(out) >= 200:
            break
    return out


def _css_unescape(s: str) -> str:
    def one(m):
        if m.group(1):
            n = int(m.group(1), 16)
            return chr(n) if 0 < n <= 0x10FFFF and not 0xD800 <= n <= 0xDFFF else "\ufffd"
        return "" if m.group(2) else m.group(3)
    return _CSS_ESCAPE.sub(one, s)


class _LinkParser(HTMLParser):
    def __init__(self, risky: tuple[set[str], bool, bool] = (set(), False, False)) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[Link] = []
        self.forms: list[str] = []
        self.password_fields = 0
        self._risky, self._all_risky, self._css_turns = risky
        self._href: str | None = None
        self._text: list[tuple[str, bool, bool]] = []   # (text, a rule may hide it, … turn it around)
        self._attrs: dict = {}
        self._open: list[tuple[str, bool, bool]] = []   # elements inside the link: state, suspect, suspect rtl
        self._outside_suspect = False                    # the <a> itself
        self._tail = ""                                  # text right before the link (no space between)
        self._before = ""
        self._last: Link | None = None                   # the link just closed, waiting for the text after it

    def _suspect(self, tag: str, a: dict) -> bool:
        if self._all_risky:
            return True
        names = {tag} | {"." + c.lower() for c in a.get("class", "").split()}
        if a.get("id"):
            names.add("#" + a["id"].strip().lower())
        return bool(names & self._risky) or bool(_RISKY_RULE.search(a.get("style", "")))

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag in _BLOCK_TAGS or tag == "img":
            self._tail, self._last = "", None
        if tag == "a" and a.get("href"):
            before = self._tail
            self._flush()
            self._href, self._text, self._attrs, self._open = a["href"].strip(), [], a, []
            self._before = before
            self._outside_suspect = self._suspect(tag, a)
        elif self._href is not None and tag not in _VOID:
            # <bdo dir=rtl> shows its text reversed, display:none not at all (SR4 B4-03), and so do
            # inline opacity:0, font-size:0, transparent text and a CSS bidi override (SR5 B5-02)
            style = a.get("style", "")
            hidden = "hidden" in a or _INLINE_HIDDEN.search(style)
            rtl_dir = a.get("dir", "").lower() == "rtl" or re.search(r"direction\s*:\s*rtl", style, re.I)
            rtl = (tag == "bdo" and a.get("dir", "").lower() == "rtl") or bool(_INLINE_RTL.search(style) and rtl_dir)
            suspect = self._suspect(tag, a)
            turn = suspect and (self._css_turns or bool(re.search(r"rtl|bidi", style, re.I)))
            self._open.append(("hidden" if hidden else "rtl" if rtl else "", suspect, turn))
        elif tag == "img" and self._href is not None and a.get("alt"):
            self._text.append((" " + a["alt"] + " ", False, False))   # shown when images are blocked
        elif tag == "area" and a.get("href"):
            self.links.append(Link(a["href"].strip(), a.get("alt", ""), "html"))
        elif tag == "form":
            self.forms.append(a.get("action", "").strip())
        elif tag == "input" and a.get("type", "").lower() == "password":
            self.password_fields += 1

    def handle_endtag(self, tag):
        if tag == "a":
            self._flush()
        elif self._href is not None and self._open and tag not in _VOID:
            self._open.pop()
        if tag in _BLOCK_TAGS:
            self._tail, self._last = "", None

    def handle_data(self, data):
        if self._href is None:
            if self._last is not None and data and not data[0].isspace():
                after = data.split(None, 1)[0][:200]
                self._last.variants.append(" ".join((self._last.before + self._last.text + after).split()))
            self._last = None
            self._tail = "" if not data or data[-1].isspace() else (self._tail + data).split()[-1][-200:]
            return
        states = [o[0] for o in self._open]
        if "hidden" in states:
            return
        suspect = self._outside_suspect or any(o[1] for o in self._open)
        turn = any(o[2] for o in self._open)
        self._text.append((data[::-1] if "rtl" in states else data, suspect, turn))

    def _flush(self):
        if self._href is not None and len(self.links) < MAX_LINKS:
            text = " ".join("".join(t for t, _, _ in self._text).split())
            link = Link(self._href, text, "html", attrs={k: v[:500] for k, v in list(self._attrs.items())[:30]})
            if any(s for _, s, _ in self._text):
                kept = " ".join("".join(t for t, s, _ in self._text if not s).split())
                turned = " ".join("".join(t[::-1] if r else t for t, _, r in self._text).split())
                link.variants += [v for v in (kept, turned) if v and v != text]
            link.before = self._before
            if self._before:
                link.variants.append(" ".join((self._before + text).split()))
            self.links.append(link)
            self._last = link
        self._href, self._text, self._attrs, self._open = None, [], {}, []
        self._before, self._tail, self._outside_suspect = "", "", False

    def close(self):
        super().close()
        self._flush()


def _host(url: str) -> tuple[str | None, str]:
    return browser_host(url)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return False


def _ext(name: str) -> list[str]:
    base = name.lower().strip().rstrip(". ")
    return base.split(".")[1:] if "." in base else []


@lru_cache(maxsize=1)
def brand_orgs() -> frozenset[str]:
    """Organisational domains of the brands the traffic light knows (built-in and the admin's)."""
    return frozenset(org_domain(d) for domains in brands.current().brands.values() for d in domains)


brands.on_change(brand_orgs.cache_clear)


def idn_finding(host: str, known_orgs, area: str, risky_title: str, plain_title: str) -> Finding:
    """A host with letters beyond ASCII: a hint only if it can be mistaken for
    another one (mixed scripts, a whole other script read as Latin, a known
    domain without accents) – bücher.de on its own is just information (K37, UTS #39)."""
    shown = f"{a_label(host)} = {u_label(host)}"
    why = idn_confusion(host, known_orgs)
    if why is None:
        return Finding("info", area, plain_title, shown)
    kind, what = why
    reason = {"mixed": f"Schriften gemischt in „{what}“", "whole": f"liest sich wie „{what}“",
              "like": f"sieht aus wie {what}"}[kind]
    return Finding("warn", area, risky_title, f"{shown} – {reason}")


def _idn(host: str) -> bool:
    return not host.isascii() or any(lbl.startswith("xn--") for lbl in host.split("."))


# Link protection of mail gateways rewrites every link to pass through its scan
# service; the original target travels in the query or the path. The services
# are named only here, never in the interface. Gateways that carry just an ID
# (and at most the domain as a hint) are known too: their target is not readable.
def _q(parts, key: str) -> str | None:
    values = parse_qs(parts.query).get(key)
    return values[0] if values else None


def _pp_v2(value: str | None) -> str | None:
    return unquote(value.replace("-", "%").replace("_", "/")) if value else None


_GATEWAYS: list[tuple[re.Pattern, object]] = [
    (re.compile(r"(?:[a-z0-9-]+\.)*safelinks\.protection\.outlook\.com"), lambda p, h: _q(p, "url")),
    (re.compile(r"urldefense\.com"), lambda p, h: (m.group(1) if (m := re.search(r"/v3/__(.+?)__;", h)) else None)),
    (re.compile(r"urldefense(?:\.proofpoint)?\.(?:com|us)"),
     lambda p, h: _pp_v2(_q(p, "u")) if "/v2/" in p.path else _q(p, "u")),
    (re.compile(r"linkprotect\.cudasvc\.com"), lambda p, h: _q(p, "a")),
    (re.compile(r"(?:[a-z0-9-]+\.)*trendmicro\.(?:com|eu)"),
     lambda p, h: _q(p, "url") if "/clicktime/" in p.path else None),
    (re.compile(r"clicktime\.symantec\.com"), lambda p, h: _q(p, "u")),
    (re.compile(r"secure-web\.cisco\.com"),
     lambda p, h: unquote(m.group(1)) if (m := re.match(r"/[^/]+/(https?(?::|%3A).+)", p.path, re.I)) else None),
    (re.compile(r"protect(?:-[a-z0-9]+)?\.mimecast\.com"), lambda p, h: None),
    (re.compile(r"(?:[a-z0-9-]+\.)*protection\.sophos\.com"), lambda p, h: None),
]


def unwrap_protection(href: str) -> tuple[bool, str | None]:
    """(the link goes through a mail gateway's link protection, the original URL
    or None when the gateway does not carry it) – nested protections unwrapped."""
    gateway, current = False, href
    for _ in range(3):
        parts = browser_split(current)
        host = (parts.hostname or "").lower() if parts else ""
        rule = next((get for rx, get in _GATEWAYS if rx.fullmatch(host)), None) if host else None
        if rule is None:
            break
        gateway = True
        try:
            original = rule(parts, current)
        except (ValueError, UnicodeError):
            original = None
        if not original or not re.match(r"https?://", original, re.I):
            return True, None
        current = original
    return gateway, (current if gateway else None)


def check_link(link: Link, sender_orgs: set[str], confirmed: frozenset[str] = frozenset()) -> list[Finding]:
    """``confirmed``: the organisational domain of the sender when DMARC passed."""
    out: list[Finding] = []
    href = link.href
    low = href.lower().replace("\t", "").replace("\n", "")
    if low.startswith(("mailto:", "tel:", "#", "cid:")):
        return out
    if low.startswith(("javascript:", "vbscript:", "data:", "file:")):
        out.append(Finding("high", "link", "Gefährliches Link-Schema", href[:200]))
        return out
    gateway, original = unwrap_protection(href)
    if original:            # every check runs on the target the gateway forwards to (K38)
        href = link.original = original
    host, scheme = _host(href)
    link.host = host
    if not host:
        if scheme in ("http", "https"):     # a web link nobody can say the target of
            out.append(Finding("warn", "link", "Link ohne erkennbares Ziel", href[:200]))
        return out
    if _is_ip(host):
        out.append(Finding("high", "link", "Link auf eine IP-Adresse statt Domain", href[:200]))
    parts = browser_split(href)
    try:
        userinfo = parts.username if parts else None
    except ValueError:
        userinfo = None
    if userinfo:
        out.append(Finding("high", "link", "Link mit „user@“-Teil (verschleiert das echte Ziel)",
                           f"{href[:200]} → Ziel ist {host}"))
    if _idn(host):
        out.append(idn_finding(host, set(sender_orgs) | brand_orgs(), "link",
                               "Internationalisierte Domain (Punycode)", "Domain mit Sonderzeichen"))
    if host in SHORTENERS:
        out.append(Finding("warn", "link", "URL-Kürzer verschleiert das Ziel", href[:200]))
    if scheme == "http" and link.source == "form":
        out.append(Finding("high", "form", "Formular sendet unverschlüsselt (http)", href[:200]))
    if link.text and BIDI_CONTROLS.search(link.text):
        out.append(Finding("warn", "link", "Richtungszeichen im Linktext",
                           f"angezeigt: {visible(link.text)[:120]} · Ziel: {host}"))
    # visible text shows another domain than the real target – in any of the
    # ways the reader may see it (SR5 B5-02)
    shown_host = None
    for text in [link.text or ""] + link.variants[:4]:
        shown_host = shown_domain(text)
        if shown_host and org_domain(shown_host) != org_domain(host):
            break
    if shown_host and org_domain(shown_host) != org_domain(host):
        target_org = org_domain(host)
        if gateway and not original:
            level, hint = "warn", " (Link-Schutz eines Mail-Gateways – das eigentliche Ziel steht nicht im Link)"
        elif target_org in sender_orgs:
            level, hint = "warn", " (Ziel gehört zur Absender-Domain, vermutlich Klick-Tracking)"
        elif target_org in ESP_TRACKING:
            level, hint = "warn", " (Klick-Tracking eines Versanddienstleisters)"
        elif org_domain(shown_host) in confirmed:
            # the text names the sender's own, confirmed domain: no disguise of who
            # writes, the target is most likely a counting service (K39)
            level, hint = "warn", " (Linktext nennt die bestätigte Absender-Domain, vermutlich Klick-Tracking)"
        else:
            level, hint = "high", ""
        out.append(Finding(level, "link", "Angezeigter Link ≠ echtes Ziel",
                           f"angezeigt: {shown_host} · Ziel: {host}{hint}"))
    return out


def shown_domain(text: str) -> str | None:
    """The domain a link text pretends to point to, or None. Only text that
    looks like an address counts: "https://…", "www.…" or the whole text being
    a host name – and the TLD must exist (so "Nebenwirkungen. Das" is no domain)."""
    # an address in the text is no link target, but the text may show one
    # besides it ("www.bank.example (Hilfe: support@bank.example)") (SR4 B4-03)
    text = _EMAIL.sub(" ", visible(text)).strip()
    if not text:
        return None
    m = _DOMAIN_IN_TEXT.search(text)
    if not m:
        return None
    host = m.group(1).lower().rstrip(".")
    looks_like_url = (text[:m.start(1)].lower().endswith(("http://", "https://"))
                      or skeleton(host).startswith("www.")
                      or text.lower().rstrip("/") == host
                      or re.fullmatch(r"(?:https?://)?" + re.escape(host) + r"(?:[/:?#]\S*)?", text, re.I))
    if not looks_like_url or "." not in host:
        return None
    return _real_domain(host)


def _real_domain(host: str) -> str | None:
    """``host`` in A-label form if its ending exists – or if it looks like an
    existing one to a reader ("paypal.cоm" with a Cyrillic о) (SR5 B5-05)."""
    ascii_host = a_label(host)
    if _PSL.publicsuffix(ascii_host, accept_unknown=False) is not None:
        return ascii_host
    looks = skeleton(host)
    if looks != host and looks.isascii() and _PSL.publicsuffix(looks, accept_unknown=False) is not None:
        return ascii_host
    return None


def _domain_in_name(name: str) -> str | None:
    """A domain anywhere in a display name ("bank.example Kundenservice"), if
    its public suffix exists."""
    for m in _DOMAIN_IN_TEXT.finditer(_EMAIL.sub(" ", name)):
        host = _real_domain(m.group(1).lower().rstrip("."))
        if host and (_PSL.privatesuffix(host) or _PSL.privatesuffix(skeleton(host))):
            return host
    return None


def check_attachment(name: str | None, ctype: str, payload: bytes | None) -> list[Finding]:
    out: list[Finding] = []
    label = name or f"(ohne Namen, {ctype})"
    if name and BIDI.search(name):
        visible = BIDI.sub("", name)
        out.append(Finding("high", "attachment", "Unsichtbare Richtungszeichen im Dateinamen",
                           f"„{visible}“ – die angezeigte Endung ist gefälscht"))
    exts = _ext(BIDI.sub("", name)) if name else []
    last = exts[-1] if exts else ""
    if last in DANGEROUS_EXT:
        out.append(Finding("high", "attachment", f"Ausführbarer Dateityp .{last}", label))
        if len(exts) >= 2 and exts[-2] in DOC_EXT:
            out.append(Finding("high", "attachment", "Doppelte Endung", f"{label} – tarnt sich als .{exts[-2]}"))
    elif last in RISKY_EXT:
        level = "info" if RISKY_EXT[last] == "Archiv" else "warn"
        out.append(Finding(level, "attachment", RISKY_EXT[last], label))
    if name and re.search(r"\s{5,}\S", name):
        out.append(Finding("warn", "attachment", "Viele Leerzeichen im Dateinamen (versteckt die Endung)", label))
    if last and ctype in TYPE_EXT and last not in TYPE_EXT[ctype] and last not in DANGEROUS_EXT:
        out.append(Finding("warn", "attachment", "Dateiendung passt nicht zum Content-Type",
                           f"{label}: deklariert als {ctype}"))
    if payload and (last == "zip" or ctype in ("application/zip", "application/x-zip-compressed")):
        out.extend(_inspect_zip(label, payload))
    if payload and payload[:2] == b"MZ" and last not in DANGEROUS_EXT:
        out.append(Finding("high", "attachment", "Windows-Programm mit harmloser Endung", label))
    return out


def _inspect_zip(label: str, payload: bytes) -> list[Finding]:
    out: list[Finding] = []
    try:
        zf = zipfile.ZipFile(io.BytesIO(payload))
        infos = zf.infolist()[:2000]
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError):
        return [Finding("info", "attachment", "Archiv nicht lesbar", label)]
    encrypted = [i for i in infos if i.flag_bits & 0x1]
    if encrypted:
        out.append(Finding("warn", "attachment", "Passwortgeschütztes Archiv (Virenscanner sehen nichts)",
                           f"{label}: {len(encrypted)} verschlüsselte Datei(en)"))
    bad = [i.filename for i in infos if _ext(i.filename.rsplit("/", 1)[-1])[-1:]
           and _ext(i.filename.rsplit("/", 1)[-1])[-1] in DANGEROUS_EXT]
    if bad:
        out.append(Finding("high", "attachment", "Archiv enthält ausführbare Dateien",
                           f"{label}: {', '.join(bad[:8])}{' …' if len(bad) > 8 else ''}"))
    nested = [i.filename for i in infos if _ext(i.filename)[-1:] and _ext(i.filename)[-1] in RISKY_EXT
              and RISKY_EXT[_ext(i.filename)[-1]] != "Archiv"]
    if nested:
        out.append(Finding("warn", "attachment", "Archiv enthält riskante Dateien",
                           f"{label}: {', '.join(nested[:8])}"))
    return out


def check_sender(ctx: AnalysisContext) -> tuple[list[Finding], set[str]]:
    out: list[Finding] = []
    sender = parse_from(ctx.first("From"))
    name, addr = visible(sender.name), sender.addr
    domain = addr.rpartition("@")[2].rstrip(".") if addr else ""
    if sender.problem and len(ctx.values("From")) <= 1:
        # no address at all ("root") is incomplete, several are ambiguous (K40)
        title, level = (("Keine vollständige Absenderadresse", "warn") if sender.incomplete
                        else ("Absenderzeile mehrdeutig", "high"))
        out.append(Finding(level, "sender", title, f"{sender.problem}: {(ctx.first('From') or '')[:300]}"))
    orgs = {org_domain(domain)} if domain else set()
    dkim = ctx.results.get("dkim")
    for d in (dkim.data.get("domains", []) if dkim else []):
        orgs.add(org_domain(d))
    if name and addr:      # without an address the name is the whole line – reported above (K40)
        m = _EMAIL.search(name)
        if m and m.group(0).lower() != addr.lower():
            out.append(Finding("high", "sender", "Anzeigename enthält eine andere E-Mail-Adresse",
                               f"„{name}“ – tatsächlicher Absender {addr}"))
        else:
            shown = shown_domain(name) or _domain_in_name(name)
            if shown and domain and org_domain(shown) != org_domain(domain):
                out.append(Finding("warn", "sender", "Anzeigename nennt eine fremde Domain",
                                   f"„{name}“ – Absender-Domain {domain}"))
    if domain and _idn(domain):
        out.append(idn_finding(domain, brand_orgs(), "sender", "Absender-Domain in Punycode",
                               "Absender-Domain mit Sonderzeichen"))
    reply = [a for _, a in getaddresses(ctx.values("Reply-To")) if "@" in a]
    dmarc = ctx.results.get("dmarc")
    dmarc_pass = bool(dmarc and dmarc.status == "pass")
    for r in reply:
        rd = r.rpartition("@")[2].lower().rstrip(">.")
        if domain and org_domain(rd) != org_domain(domain):
            freemail = org_domain(rd) in FREEMAIL
            # classic fraud: spoofed/unauthenticated sender, answers go to a freemailer
            level = "high" if freemail and not dmarc_pass else "warn"
            out.append(Finding(level, "sender",
                               "Reply-To führt zu anderer Domain" + (" (Freemail)" if freemail else ""),
                               f"Antworten gehen an {r}, nicht an {domain}"
                               + ("" if dmarc_pass else " · DMARC nicht bestanden")))
    if len(ctx.values("From")) > 1:
        out.append(Finding("high", "sender", "Mehrere From-Header", " | ".join(ctx.values("From"))))
    out += check_signed_scope(ctx)
    return out, orgs


# headers a reader sees; a second, unsigned copy on top replaces what is shown
_SHOWN_HEADERS = ("subject", "to", "cc", "date", "reply-to")


def check_signed_scope(ctx: AnalysisContext) -> list[Finding]:
    """A valid DKIM signature only vouches for what it covers: a body longer
    than l= or a shown header added twice (not over-signed) is unsigned content."""
    out: list[Finding] = []
    dkim = ctx.results.get("dkim")
    passed = [s for s in (dkim.data.get("signatures", []) if dkim else []) if s.get("result") == "pass"]
    if not passed:
        return out
    # the signature that makes DMARC pass decides: another valid signature of some
    # other domain vouches for nothing about the From domain (SR4 B4-04)
    dmarc = ctx.results.get("dmarc")
    aligned = {d.lower() for d in ((dmarc.data.get("dkim_aligned_domains") or []) if dmarc else [])}
    passed = [s for s in passed if (s.get("d") or "").lower() in aligned] or passed
    if all(s.get("l_warning") for s in passed):
        out.append(Finding("warn", "sender", "Nicht signierter Inhalt angehängt (DKIM l=)",
                           ", ".join(f"{s.get('d')}: l={s.get('l')}" for s in passed)))
    for name in _SHOWN_HEADERS:
        values = ctx.values(name)
        if len(values) > 1 and not any(s.get("h", []).count(name) > len(values) for s in passed):
            out.append(Finding("warn", "sender", "Kopfzeile doppelt – angezeigter Wert nicht sicher signiert",
                               f"{name.title()}: " + " | ".join(v[:120] for v in values)))
    return out


FREEMAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com",
            "gmx.de", "gmx.net", "gmx.at", "gmx.ch", "web.de", "t-online.de", "aol.com", "icloud.com",
            "me.com", "mail.com", "proton.me", "protonmail.com", "yandex.ru", "mail.ru", "zoho.com",
            "freenet.de", "posteo.de", "outlook.de", "hotmail.de", "yahoo.de"}


def _css_link_text(html: str, links: list[Link], sender_orgs: set[str]) -> list[Finding]:
    """Link text put in by CSS (``a::after{content:…}``) with escapes, string
    concatenation or ``attr()``: compared with where the links really go."""
    targets = {org_domain(h) for h in (_host(l.href)[0] for l in links) if h}
    for text, attrs in css_content(html):
        candidates = [text] + [l.attrs.get(a, "") for l in links for a in attrs]
        for c in candidates:
            shown = shown_domain(c) if c else None
            if not shown:
                continue
            org = org_domain(shown)
            level = "warn" if org in targets or org in sender_orgs or not targets else "high"
            return [Finding(level, "link", "Linktext per CSS eingeblendet",
                            f"zeigt {shown} – der Text steht nicht im Link selbst"
                            + (f" · Ziel: {', '.join(sorted(targets))[:200]}" if level == "high" else ""))]
    return []


def _plain_links(text: str) -> list[Link]:
    return [Link(u.rstrip(".,;:"), "", "text") for u in _URL_IN_TEXT.findall(text)[:MAX_LINKS]]


class IndicatorsModule(Module):
    name = "indicators"
    title = "Auffälligkeiten"
    version = 2

    def run(self, ctx: AnalysisContext) -> ModuleResult:
        findings, sender_orgs = check_sender(ctx)
        dmarc = ctx.results.get("dmarc")
        confirmed = frozenset({org_domain(dmarc.data["from_domain"])}
                              if dmarc and dmarc.status == "pass" and dmarc.data.get("from_domain") else ())
        e2e = ctx.results.get("e2e")     # invalid signature, EFAIL pattern … (e2e.py)
        for f in ((e2e.data or {}).get("findings") or [])[:10] if e2e else []:
            if isinstance(f, dict) and f.get("level") in ("warn", "info") and f.get("title"):
                findings.append(Finding(f["level"], "crypto", str(f["title"])[:200], str(f.get("detail") or "")[:300]))
        body = extract_body(ctx.raw)
        links: list[Link] = []
        forms: list[str] = []
        password_fields = 0
        if body.html:
            p = _LinkParser(risky_targets(body.html))
            try:
                p.feed(body.html[:3_000_000])
                p.close()
            except Exception:  # broken HTML must not stop the analysis
                pass
            links, forms, password_fields = p.links, p.forms, p.password_fields
            findings += _css_link_text(body.html[:3_000_000], links, sender_orgs)
        if body.text:
            known = {l.href for l in links}
            links += [l for l in _plain_links(body.text) if l.href not in known]
        for action in forms:
            findings.append(Finding("high" if password_fields else "warn", "form",
                                    "Formular in der Mail" + (" mit Passwortfeld" if password_fields else ""),
                                    f"sendet an {action or '(leer)'}"))
            findings += check_link(Link(action, "", "form"), sender_orgs, confirmed) if action else []
        seen: set[tuple[str, str]] = set()
        for link in links[:MAX_LINKS]:
            for f in check_link(link, sender_orgs, confirmed):
                key = (f.title, f.detail)
                if key not in seen:
                    seen.add(key)
                    findings.append(f)
                if f.level != "info" and f.title not in link.findings:
                    link.findings.append(f.title)
                    link.levels.append(f.level)
        attachments = []
        parts = mime_parts(ctx.raw)
        if any(p.too_deep for p in parts):
            findings.append(Finding("warn", "structure", "Übermäßig verschachtelte MIME-Struktur",
                                    f"> {MAX_DEPTH}"))
        if any(p.too_many for p in parts):
            findings.append(Finding("warn", "structure", "Ungewöhnlich viele MIME-Teile",
                                    f"> {MAX_PARTS}"))
        for part in parts:
            if not part.is_attachment:
                continue
            payload = part.payload() if part.size <= 30_000_000 else None
            att_findings = check_attachment(part.filename, part.content_type, payload)
            findings += att_findings
            attachments.append({"name": part.filename, "type": part.content_type, "size": part.size,
                                "findings": [f.title for f in att_findings], "path": part.path,
                                "level": "high" if any(f.level == "high" for f in att_findings) else
                                         "warn" if any(f.level == "warn" for f in att_findings) else "info"})
        domains: dict[str, int] = {}
        for link in links:
            if link.host:
                domains[link.host] = domains.get(link.host, 0) + 1
        top = sorted(domains.items(), key=lambda kv: -kv[1])[:25]
        level = "high" if any(f.level == "high" for f in findings) else \
            "warn" if any(f.level == "warn" for f in findings) else "ok"
        counts = {lv: sum(1 for f in findings if f.level == lv) for lv in ("high", "warn", "info")}
        summary = ("keine Auffälligkeiten" if level == "ok" else
                   ", ".join(f"{n} {lbl}" for lv, lbl in (("high", "kritisch"), ("warn", "Hinweis(e)"))
                             if (n := counts[lv])))
        summary += f" · {len(links)} Links, {len(attachments)} Anhänge"
        order = {"high": 0, "warn": 1, "info": 2}
        findings.sort(key=lambda f: (order[f.level], f.area))
        return ModuleResult(level, summary, {
            "findings": [f.as_dict() for f in findings],
            "links": [{"href": l.href[:500], "text": l.text[:200], "host": l.host, "source": l.source,
                       "findings": l.findings, "levels": l.levels,
                       **({"original": l.original[:500]} if l.original else {})}
                      for l in links[:200]],
            "link_count": len(links),
            "link_domains": top,
            "attachments": attachments,
            "forms": forms,
        })

