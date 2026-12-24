"""Which domains may send in the name of a well-known company (brand detection).

The built-in tables come with the releases: brands with their organisational
domains, the user domains of mailbox providers, a few system addresses on
those, and name patterns of regional banks. The admin lays additions and
exceptions over them in the app (Setting ``brand_lists``, K57) – never a copy,
so that updates of the built-in tables still arrive:

* more domains for a brand (an organisational domain or an exact subdomain),
* built-in domains of a brand switched off, built-in brands switched off,
* own brands (name and domains),
* more system addresses on user domains of mailbox providers,
* sender domains without brand detection (only for a confirmed sender).

The check runs when a message is shown, so a change applies at once to the
list, the message, the statistics, MCP and the report. Every process (web,
worker) loads the tables with its configuration (``appconfig.Live``).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Callable

log = logging.getLogger("mailanalyzer.brands")

SETTING_KEY = "brand_lists"

# Companies that phishing mails like to pretend to be: name in the display
# name → domains that may send as them (subdomains count).
BUILTIN: dict[str, tuple[str, ...]] = {
    "PayPal": ("paypal.com", "paypal.de", "paypal-communication.com"),
    "Amazon": ("amazon.de", "amazon.com", "amazon.co.uk", "amazon.fr", "amazon.it", "amazon.es",
               "amazon.nl", "amazon.at", "amazon.pl", "amazon.se", "amazon.com.be", "amazon.ca",
               "amazon.co.jp", "amazonses.com", "amazonaws.com", "aws.com", "primevideo.com",
               "audible.de", "audible.com"),
    "Apple": ("apple.com", "icloud.com", "me.com"),
    "Microsoft": ("microsoft.com", "outlook.com", "office.com", "live.com", "microsoftonline.com",
                  "microsoftadvertising.com", "microsoftrewards.com"),
    "Google": ("google.com", "google.de", "gmail.com", "youtube.com"),
    "Netflix": ("netflix.com",),
    "Sparkasse": ("sparkasse.de", "s-payment.com", "sparkasse-online.de", "f-i.de", "haspa.de"),
    "Volksbank": ("vr.de", "volksbank.de", "fiduciagad.de", "atruvia.de", "vbpur.de", "volksbank-pur.de"),
    "Postbank": ("postbank.de",),
    "Commerzbank": ("commerzbank.de", "commerzbank.com"),
    "Deutsche Bank": ("db.com", "deutsche-bank.de"),
    "DKB": ("dkb.de",),
    "N26": ("n26.com",),
    "comdirect": ("comdirect.de",),
    "Consorsbank": ("consorsbank.de",),
    "Klarna": ("klarna.com", "klarna.de"),
    "DHL": ("dhl.de", "dhl.com", "deutschepost.de"),
    "Deutsche Post": ("deutschepost.de", "dhl.de"),
    "DPD": ("dpd.de", "dpd.com"),
    "Hermes": ("myhermes.de", "hermesworld.com", "hermes-europe.eu", "hermes.com"),
    "UPS": ("ups.com", "upsemail.com"),
    "FedEx": ("fedex.com",),
    "eBay": ("ebay.de", "ebay.com", "ebay.at", "ebay.ch", "ebay.be", "ebay.pl", "ebay.co.uk", "ebay.fr",
             "ebay.it", "ebay.es", "ebay.nl", "ebay.com.hk", "ebay-kleinanzeigen.de", "kleinanzeigen.de"),
    "Telekom": ("telekom.de", "t-online.de", "telekom.com", "email-telekom.de"),
    "Vodafone": ("vodafone.de", "vodafone.com"),
    "O2": ("o2online.de", "telefonica.de"),
    "1&1": ("1und1.de", "1and1.com", "ionos.de"),
    "GMX": ("gmx.net", "gmx.de", "gmx.at", "gmx.ch", "gmxnet.de"),
    "WEB.DE": ("web.de",),
    "Booking.com": ("booking.com",),
    "Zalando": ("zalando.de", "zalando.com"),
    "Check24": ("check24.de",),
    "ELSTER": ("elster.de",),
    "Bundesagentur für Arbeit": ("arbeitsagentur.de",),
    "Instagram": ("instagram.com", "facebookmail.com"),
    "Facebook": ("facebook.com", "facebookmail.com", "meta.com"),
    "WhatsApp": ("whatsapp.com",),
}

# Mailbox domains of the providers' users (K29): anybody can have an address
# there, so the bare domain never counts as a brand domain – only its
# subdomains (info.<provider>) and the system addresses below.
USER_DOMAINS: frozenset[str] = frozenset({
    "gmail.com", "googlemail.com", "outlook.com", "outlook.de", "hotmail.com", "hotmail.de", "live.com",
    "live.de", "msn.com", "icloud.com", "me.com", "mac.com", "gmx.de", "gmx.net", "gmx.at", "gmx.ch",
    "web.de", "t-online.de", "yahoo.com", "yahoo.de", "aol.com", "mail.com",
})

# addresses on user domains that the provider itself writes from (archive evaluation 06.12.)
BUILTIN_SYSTEM: frozenset[str] = frozenset({
    "keineantwortadresse@web.de", "kundencenter@web.de", "kundenmanagement@web.de", "neu@web.de",
    "mailer-daemon@web.de", "mailer-daemon@gmx.net", "mailer-daemon@gmx.de",
})

# Brands with many own domains (regional banks): an authenticated domain of this
# form names the brand – a hint while the domain is new to you (K33). Not editable
# in the app (a regular expression is easy to get wrong); single domains are.
PATTERNS: dict[str, re.Pattern] = {
    "Sparkasse": re.compile(r"(?:[a-z0-9-]+-)?(?:sparkasse|ksk|kreissparkasse|stadtsparkasse)[a-z0-9-]*\.de"
                            r"|spk-[a-z0-9-]+\.de"),
    "Volksbank": re.compile(r"(?:[a-z0-9-]+-)?(?:vr|vrbank|volksbank|raiffeisenbank|raiba)(?:-[a-z0-9-]+)?\.de"
                            r"|(?:vb|voba)-[a-z0-9-]+\.de"),
}
# words phishers put next to a bank name ("sparkasse-sicherheit.de"): never a bank's own domain
LURE_WORDS = ("sicherheit", "sicher", "security", "secure", "verify", "verifizierung", "verification",
              "legitimation", "update", "aktualisierung", "service", "support", "hilfe", "help", "login",
              "konto", "account", "kundenservice", "alert", "warnung", "freischaltung", "pushtan")


@dataclass(frozen=True)
class Tables:
    """The effective lists: built-in plus the admin's overlay."""
    brands: dict[str, tuple[str, ...]]
    system: frozenset[str]
    exempt: tuple[str, ...] = ()
    own: frozenset[str] = frozenset()                                 # addresses of the app's mailboxes
    added: dict[str, tuple[str, ...]] = field(default_factory=dict)   # for the admin view
    off: dict[str, tuple[str, ...]] = field(default_factory=dict)
    disabled: tuple[str, ...] = ()
    custom: tuple[str, ...] = ()


EMPTY: dict = {"add": {}, "off": {}, "disabled": [], "custom": {}, "system": [], "exempt": []}

_DOMAIN = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")
_ADDRESS = re.compile(r"[^\s@<>\"(),;:\[\]\\]+@[^\s@<>\"(),;:\[\]\\]+")


def build(overlay: dict | None, own: frozenset[str] = frozenset()) -> Tables:
    o = {**EMPTY, **(overlay or {})}
    disabled = tuple(b for b in o["disabled"] if b in BUILTIN)
    brands: dict[str, tuple[str, ...]] = {}
    added: dict[str, tuple[str, ...]] = {}
    off: dict[str, tuple[str, ...]] = {}
    for name, domains in BUILTIN.items():
        if name in disabled:
            continue
        gone = tuple(d for d in o["off"].get(name, []) if d in domains)
        extra = tuple(d for d in o["add"].get(name, []) if d not in domains)
        brands[name] = tuple(d for d in domains if d not in gone) + extra
        if gone:
            off[name] = gone
        if extra:
            added[name] = extra
    custom = []
    for name, domains in o["custom"].items():
        if name in BUILTIN or not domains:
            continue
        brands[name] = tuple(domains)
        custom.append(name)
    return Tables(brands=brands, system=BUILTIN_SYSTEM | frozenset(o["system"]), exempt=tuple(o["exempt"]),
                  own=own, added=added, off=off, disabled=disabled, custom=tuple(custom))


_current = build(None)
_listeners: list[Callable[[], None]] = []


def current() -> Tables:
    return _current


def on_change(fn: Callable[[], None]) -> Callable[[], None]:
    """Register a cache that depends on the tables (cleared on every change)."""
    _listeners.append(fn)
    return fn


def use(tables: Tables) -> None:
    global _current
    if tables == _current:
        return
    _current = tables
    for fn in _listeners:
        fn()


def stored(s) -> dict:
    from .models import Setting
    row = s.get(Setting, SETTING_KEY)
    return {**EMPTY, **row.value} if row and isinstance(row.value, dict) else dict(EMPTY)


def load(s, config=None) -> Tables:
    """Read the admin's overlay (and the app's own addresses) and use them."""
    own: frozenset[str] = frozenset()
    if config is not None:
        try:    # every mailbox of the app – not only those of the user of a request
            own = frozenset({a.username.lower() for a in config.all_accounts if "@" in (a.username or "")}
                            | {i.address.lower() for a in config.all_accounts for i in a.identities})
        except Exception:       # a broken account entry must not stop the brand check
            log.exception("own addresses for the brand check")
    try:
        tables = build(stored(s), own)
    except Exception:
        log.exception("brand lists unreadable – using the built-in lists")
        tables = build(None, own)
    use(tables)
    return tables


def freemail(domain: str) -> bool:
    """Anybody can get an address there: the domain says nothing about who writes."""
    from .analysis.dmarccheck import org_domain
    from .analysis.indicators import FREEMAIL
    domain = domain.lower().rstrip(".")
    return bool({domain, org_domain(domain)} & (USER_DOMAINS | FREEMAIL))


def in_domains(domain: str, domains) -> bool:
    """``domain`` is one of ``domains`` or a subdomain of one."""
    return any(domain == d or domain.endswith("." + d) for d in domains)


def exempt(domain: str) -> bool:
    return bool(domain) and in_domains(domain, _current.exempt)


# ------------------------------------------------------------------ editing
# A form error is (German text with {placeholders}, values) – translated when shown.
Error = tuple[str, dict]


def _lines(text: str) -> list[str]:
    return [ln.strip() for ln in (text or "").replace("\r", "").split("\n") if ln.strip() and not ln.strip().startswith("#")]


def _domains(value: str, errors: list[Error], brand: str = "") -> list[str]:
    out = []
    where = "{brand}: " if brand else ""
    for d in re.split(r"[,\s]+", value.strip().lower()):
        d = d.strip().rstrip(".")
        if d.startswith("*."):
            d = d[2:]
        if not d:
            continue
        if not _DOMAIN.fullmatch(d):
            errors.append((where + "„{d}“ ist keine gültige Domain", {"brand": brand, "d": d}))
        elif d in USER_DOMAINS and brand:
            errors.append((where + "„{d}“ ist eine Postfach-Domain für Nutzer – dafür eine Systemadresse eintragen",
                           {"brand": brand, "d": d}))
        elif d in USER_DOMAINS:
            errors.append(("„{d}“ ist eine Postfach-Domain für Nutzer – dort kann jeder eine Adresse anlegen", {"d": d}))
        elif d not in out:
            out.append(d)
    return out


def _brand_lines(text: str, errors: list[Error], known: bool) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in _lines(text):
        name, sep, rest = line.partition(":")
        name = name.strip()
        if not sep or not name:
            errors.append(("„{line}“: Format „Marke: domain1, domain2“", {"line": line}))
            continue
        if known and name not in BUILTIN:
            errors.append(("„{name}“ ist keine eingebaute Marke", {"name": name}))
            continue
        if not known and name in BUILTIN:
            errors.append(("„{name}“ ist schon eingebaut – Domains dort ergänzen", {"name": name}))
            continue
        out.setdefault(name, [])
        out[name] += [d for d in _domains(rest, errors, name) if d not in out[name]]
    return out


def parse_form(form: dict) -> tuple[dict, list[Error]]:
    """The admin form (one entry per line) as an overlay, plus what is wrong with it."""
    errors: list[Error] = []
    add = _brand_lines(form.get("add", ""), errors, known=True)
    off = _brand_lines(form.get("off", ""), errors, known=True)
    for name, domains in off.items():
        for d in domains:
            if d not in BUILTIN[name]:
                errors.append(("{brand}: „{d}“ ist keine eingebaute Domain der Marke", {"brand": name, "d": d}))
    custom = _brand_lines(form.get("custom", ""), errors, known=False)
    for name, domains in custom.items():
        if len(re.sub(r"[^a-z0-9]", "", name.lower())) < 2:
            errors.append(("„{name}“: der Name ist zu kurz", {"name": name}))
        elif not domains:
            errors.append(("„{name}“: mindestens eine Domain angeben", {"name": name}))
    disabled = []
    for name in _lines(form.get("disabled", "")):
        if name not in BUILTIN:
            errors.append(("„{name}“ ist keine eingebaute Marke", {"name": name}))
        elif name not in disabled:
            disabled.append(name)
    system = []
    for a in _lines(form.get("system", "")):
        a = a.lower()
        if not _ADDRESS.fullmatch(a):
            errors.append(("„{a}“ ist keine gültige Adresse", {"a": a}))
        elif a.rpartition("@")[2] not in USER_DOMAINS:
            errors.append(("„{a}“: Systemadressen gibt es nur auf Postfach-Domains für Nutzer", {"a": a}))
        elif a not in system:
            system.append(a)
    exempt_ = []
    for line in _lines(form.get("exempt", "")):
        exempt_ += [d for d in _domains(line, errors) if d not in exempt_]
    overlay = {"add": add, "off": {k: v for k, v in off.items() if v}, "disabled": disabled,
               "custom": custom, "system": system, "exempt": exempt_}
    return overlay, errors


def form_text(overlay: dict) -> dict[str, str]:
    """The stored overlay as the admin form shows it."""
    o = {**EMPTY, **(overlay or {})}

    def brand_lines(d: dict) -> str:
        return "\n".join(f"{k}: {', '.join(v)}" for k, v in d.items() if v)
    return {"add": brand_lines(o["add"]), "off": brand_lines(o["off"]), "custom": brand_lines(o["custom"]),
            "disabled": "\n".join(o["disabled"]), "system": "\n".join(o["system"]),
            "exempt": "\n".join(o["exempt"])}


def save(s, overlay: dict, by: str) -> None:
    """Store the overlay, note who changed what, and let every process reload."""
    from .appconfig import bump
    from .models import Event, Setting, utcnow
    before = stored(s)
    row = s.get(Setting, SETTING_KEY) or Setting(key=SETTING_KEY, value={})
    row.value = overlay
    row.updated_at = utcnow()
    s.add(row)
    changes = {k: {"before": before.get(k), "after": overlay.get(k)} for k in EMPTY if before.get(k) != overlay.get(k)}
    s.add(Event(type="brand_lists", details={"by": by, "changes": changes}))
    bump(s)
    log.info("brand lists changed by %s: %s", by, ", ".join(changes) or "nothing")
