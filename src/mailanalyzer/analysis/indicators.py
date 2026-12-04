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
from dataclasses import dataclass, field
from email.utils import getaddresses
from html.parser import HTMLParser

from ..parsing import MAX_DEPTH, MAX_PARTS, extract_body, mime_parts, parse_from
from ..textnorm import BIDI_CONTROLS, browser_host, browser_split, visible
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
_DOMAIN_IN_TEXT = re.compile(
    r"(?:https?://)?((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,24}|xn--[a-z0-9-]{2,59}))"
    r"\.?(?=[/:\s?#]|$)", re.I)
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
_CSS_CONTENT = re.compile(r"""content\s*:\s*((?:(?:"(?:[^"\\\n]|\\.){0,300}"|'(?:[^'\\\n]|\\.){0,300}'"""
                          r"""|attr\(\s*[\w-]{1,60}\s*\))\s*){1,20})""", re.I | re.S)
_CSS_PIECE = re.compile(r""""((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|attr\(\s*([\w-]+)\s*\)""", re.I | re.S)
_CSS_ESCAPE = re.compile(r"\\(?:([0-9a-f]{1,6})\s?|(\n)|(.))", re.I | re.S)
_EMAIL = re.compile(r"[\w.+-]+@([\w-]+\.)+[\w-]{2,}", re.I)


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
    findings: list[str] = field(default_factory=list)
    attrs: dict = field(default_factory=dict)       # attributes of <a> (CSS attr() can show them)


_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


def css_content(html: str) -> list[tuple[str, list[str]]]:
    """Text that CSS ``content:`` puts on the page: (decoded strings joined,
    names of attributes shown with attr()) per declaration."""
    out = []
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
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[Link] = []
        self.forms: list[str] = []
        self.password_fields = 0
        self._href: str | None = None
        self._text: list[str] = []
        self._attrs: dict = {}
        self._rtl: list[str] = []       # open elements inside the link and whether they turn text around

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "a" and a.get("href"):
            self._flush()
            self._href, self._text, self._attrs, self._rtl = a["href"].strip(), [], a, []
        elif self._href is not None and tag not in _VOID:
            # <bdo dir=rtl> shows its text reversed, display:none not at all (SR4 B4-03)
            hidden = "hidden" in a or re.search(r"display\s*:\s*none|visibility\s*:\s*hidden",
                                                a.get("style", ""), re.I)
            self._rtl.append("hidden" if hidden else
                             "rtl" if tag == "bdo" and a.get("dir", "").lower() == "rtl" else "")
        elif tag == "img" and self._href is not None and a.get("alt"):
            self._text.append(" " + a["alt"] + " ")   # shown when images are blocked
        elif tag == "area" and a.get("href"):
            self.links.append(Link(a["href"].strip(), a.get("alt", ""), "html"))
        elif tag == "form":
            self.forms.append(a.get("action", "").strip())
        elif tag == "input" and a.get("type", "").lower() == "password":
            self.password_fields += 1

    def handle_endtag(self, tag):
        if tag == "a":
            self._flush()
        elif self._href is not None and self._rtl and tag not in _VOID:
            self._rtl.pop()

    def handle_data(self, data):
        if self._href is not None and "hidden" not in self._rtl:
            self._text.append(data[::-1] if "rtl" in self._rtl else data)

    def _flush(self):
        if self._href is not None and len(self.links) < MAX_LINKS:
            self.links.append(Link(self._href, " ".join("".join(self._text).split()), "html",
                                   attrs={k: v[:500] for k, v in list(self._attrs.items())[:30]}))
        self._href, self._text, self._attrs, self._rtl = None, [], {}, []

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


def _idna(host: str) -> str:
    try:
        return host.encode("ascii").decode("idna")
    except (UnicodeError, ValueError):
        return host


def _ext(name: str) -> list[str]:
    base = name.lower().strip().rstrip(". ")
    return base.split(".")[1:] if "." in base else []


def check_link(link: Link, sender_orgs: set[str]) -> list[Finding]:
    out: list[Finding] = []
    href = link.href
    low = href.lower().replace("\t", "").replace("\n", "")
    if low.startswith(("mailto:", "tel:", "#", "cid:")):
        return out
    if low.startswith(("javascript:", "vbscript:", "data:", "file:")):
        out.append(Finding("high", "link", "Gefährliches Link-Schema", href[:200]))
        return out
    host, scheme = _host(href)
    link.host = host
    if not host:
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
    if any(lbl.startswith("xn--") for lbl in host.split(".")):
        out.append(Finding("warn", "link", "Internationalisierte Domain (Punycode)",
                           f"{host} = {_idna(host)} – auf Verwechslung mit bekannten Marken prüfen"))
    if host in SHORTENERS:
        out.append(Finding("warn", "link", "URL-Kürzer verschleiert das Ziel", href[:200]))
    if scheme == "http" and link.source == "form":
        out.append(Finding("high", "form", "Formular sendet unverschlüsselt (http)", href[:200]))
    if link.text and BIDI_CONTROLS.search(link.text):
        out.append(Finding("warn", "link", "Richtungszeichen im Linktext",
                           f"angezeigt: {visible(link.text)[:120]} · Ziel: {host}"))
    # visible text shows another domain than the real target
    shown_host = shown_domain(link.text or "")
    if shown_host and org_domain(shown_host) != org_domain(host):
        target_org = org_domain(host)
        if target_org in sender_orgs:
            level, hint = "warn", " (Ziel gehört zur Absender-Domain, vermutlich Klick-Tracking)"
        elif target_org in ESP_TRACKING:
            level, hint = "warn", " (Klick-Tracking eines Versanddienstleisters)"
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
                      or host.startswith("www.")
                      or text.lower().rstrip("/") == host
                      or re.fullmatch(r"(?:https?://)?" + re.escape(host) + r"(?:[/:?#]\S*)?", text, re.I))
    if not looks_like_url or "." not in host:
        return None
    if _PSL.publicsuffix(host, accept_unknown=False) is None:
        return None
    return host


def _domain_in_name(name: str) -> str | None:
    """A domain anywhere in a display name ("bank.example Kundenservice"), if
    its public suffix exists."""
    for m in _DOMAIN_IN_TEXT.finditer(_EMAIL.sub(" ", name)):
        host = m.group(1).lower().rstrip(".")
        if _PSL.publicsuffix(host, accept_unknown=False) is not None and _PSL.privatesuffix(host):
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
        out.append(Finding("high", "sender", "Absenderzeile mehrdeutig",
                           f"{sender.problem}: {(ctx.first('From') or '')[:300]}"))
    orgs = {org_domain(domain)} if domain else set()
    dkim = ctx.results.get("dkim")
    for d in (dkim.data.get("domains", []) if dkim else []):
        orgs.add(org_domain(d))
    if name:
        m = _EMAIL.search(name)
        if m and m.group(0).lower() != addr.lower():
            out.append(Finding("high", "sender", "Anzeigename enthält eine andere E-Mail-Adresse",
                               f"„{name}“ – tatsächlicher Absender {addr}"))
        else:
            shown = shown_domain(name) or _domain_in_name(name)
            if shown and domain and org_domain(shown) != org_domain(domain):
                out.append(Finding("warn", "sender", "Anzeigename nennt eine fremde Domain",
                                   f"„{name}“ – Absender-Domain {domain}"))
    if domain and any(lbl.startswith("xn--") for lbl in domain.split(".")):
        out.append(Finding("warn", "sender", "Absender-Domain in Punycode", f"{domain} = {_idna(domain)}"))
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
        body = extract_body(ctx.raw)
        links: list[Link] = []
        forms: list[str] = []
        password_fields = 0
        if body.html:
            p = _LinkParser()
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
            findings += check_link(Link(action, "", "form"), sender_orgs) if action else []
        seen: set[tuple[str, str]] = set()
        for link in links[:MAX_LINKS]:
            for f in check_link(link, sender_orgs):
                key = (f.title, f.detail)
                if key not in seen:
                    seen.add(key)
                    findings.append(f)
                    link.findings.append(f.title)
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
                                "findings": [f.title for f in att_findings]})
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
                       "findings": l.findings} for l in links[:200]],
            "link_count": len(links),
            "link_domains": top,
            "attachments": attachments,
            "forms": forms,
        })

