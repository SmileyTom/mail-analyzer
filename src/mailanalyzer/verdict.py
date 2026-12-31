"""Plain-language verdict for the simple view ("traffic light").

Built on top of the analysis results – nothing is checked twice:

* **red** – probably fraud (critical indicator, failed DMARC, a display name
  that pretends to be a well-known company or another address)
* **yellow** – caution (hints, sender not authenticated, new sender that
  looks like a known one, …)
* **green** – nothing suspicious and the sender is authenticated
* **grey** – not analysed yet

``level_for_list`` works on the message row alone (cheap, for the list);
``verdict`` adds the findings, known senders and explanations for the pane.
"""

from __future__ import annotations

import re
from functools import cached_property, lru_cache
from datetime import datetime, timezone
from dataclasses import dataclass, field

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from .analysis.dmarccheck import org_domain
from . import brands, textnorm
from .help import term_for
from .models import Message
from .textnorm import skeleton

# The brand tables – built-in plus the admin's additions – live in brands.py (K57).
# In longer names I/l/1 and o/0 are taken for each other ("PayPaI", "Amaz0n");
# short ones (O2, UPS) would match ordinary text that way.
_ALIKE = {"l": "[l1i]", "i": "[il1]", "o": "[o0]"}
SHORT = 4       # names with fewer letters and digits: whole word, only in the display name (K30)
# short names that are ordinary words as well ("Ups, …", "Start-ups", "o2"): only
# exactly as written. The other built-in short names in any case ("Gmx-Support",
# "DhL"); short names of the admin's own brands as written.
WORDLIKE = frozenset({"UPS", "O2"})


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", skeleton(name))


def _brand_rx(name: str, exact: bool = False) -> re.Pattern:
    """Brand name as a reader takes it: in the skeleton form, with up to two
    separators between letters ("Pay Pal", "P.a.y.P.a.l", "Pay·Pal", "Pay⠀Pal"
    with a Braille blank) (SR4 B4-02, SR5 B5-04). Every character that is no
    Latin letter or digit after the skeleton separates – punctuation, symbols,
    spaces of any kind. A short name only as a whole word, without separators;
    with ``exact`` as written, against the skeleton that keeps the case –
    "Ups, …" is no parcel service (K30)."""
    if len(_key(name)) < SHORT:
        if exact:
            return re.compile(r"(?<![A-Za-z0-9])" + re.escape(skeleton(name, lower=False)) + r"(?![A-Za-z0-9])")
        return re.compile(r"(?<![a-z0-9])" + re.escape(skeleton(name)) + r"(?![a-z0-9])")
    letters = [c for c in skeleton(name) if not c.isspace()]
    fuzzy = sum(c.isalpha() for c in letters) >= 4
    parts = [(_ALIKE.get(c) if fuzzy else None) or re.escape(c) for c in letters]
    return re.compile(r"(?<![a-z0-9])" + r"[^a-z0-9]{0,2}".join(parts) + r"(?![a-z0-9])")


# words that phishers join to a brand name ("PayPalService", "AmazonKonto");
# a plain word that merely contains a brand ("Amazonas") does not count
_AFFIX = {"service", "services", "support", "security", "secure", "sicherheit", "kundenservice",
          "kundendienst", "konto", "account", "accounts", "team", "help", "hilfe", "info", "online", "login",
          "verify", "verification", "billing", "payment", "payments", "pay", "mail", "notice", "notification",
          "alert", "alerts", "update", "my", "mein", "center", "centre", "id", "de", "com", "inc", "official"}


class _Index:
    """The patterns of the current brand names (rebuilt when the tables change)."""

    def __init__(self, names, custom=()):
        self.short = {n for n in names if len(_key(n)) < SHORT}
        self.exact = {n for n in self.short if n in WORDLIKE or n in custom}
        self.rx = {n: _brand_rx(n, n in self.exact) for n in names}
        # a domain of the brand in the display name names the brand ("www.ups.com", "gmx.de")
        self.domains = {n: re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(d) for d in sorted(ds)) +
                                      r")(?![a-z0-9])") for n, ds in names.items() if ds}
        self.words = {n: k for n in names if len(k := _key(n)) >= SHORT}


_index: _Index | None = None


def _idx() -> _Index:
    global _index
    if _index is None:
        _index = _Index(brands.current().brands, brands.current().custom)
    return _index


def _brand_in_word(name: str | None, addr: str | None) -> str | None:
    """A brand name (four letters or more) joined to another word as a new
    word starts – "PayPalService", "SicherheitAmazon", "paypal-konto" is caught
    by the brand pattern already (SR5 B5-04)."""
    raw = f"{_strip_own(name, addr)} {(addr or '').split('@')[0]}"
    # the case from one skeleton, the letters from the other: a Cyrillic "І"
    # is a capital I for the case and an l for the name ("РауРаІ™")
    text, lowered = skeleton(raw, lower=False), skeleton(raw)
    if len(lowered) != len(text):
        lowered = text.lower()
    for m in re.finditer(r"[A-Za-z0-9]+", text):
        word, low = m.group(), lowered[m.start():m.end()]
        for brand, key in _idx().words.items():
            i = low.find(key)
            if i < 0 or low == key:
                continue
            before, after = word[:i], word[i + len(key):]
            joined_after = after and (after[0].isupper() or after[0].isdigit() or after.lower() in _AFFIX)
            joined_before = before and ((word[i].isupper() and before[-1].islower()) or before[-1].isdigit()
                                        or before.lower() in _AFFIX)
            if joined_after or joined_before:
                return brand
    return None

# technical finding title → plain-language explanation
PLAIN: dict[str, str] = {
    "Angezeigter Link ≠ echtes Ziel": "Ein Link zeigt eine andere Adresse an, als er tatsächlich öffnet – ein typischer Trick, um auf gefälschte Seiten zu locken.",
    "Link auf eine IP-Adresse statt Domain": "Ein Link führt zu einer bloßen Zahlenadresse statt zu einem Firmennamen – bei seriösen Firmen ist das unüblich.",
    "Link mit „user@“-Teil (verschleiert das echte Ziel)": "Ein Link ist so gebaut, dass er auf den ersten Blick wie eine bekannte Adresse aussieht, aber woanders hinführt.",
    "URL-Kürzer verschleiert das Ziel": "Ein Link ist gekürzt – wohin er führt, sieht man erst nach dem Klick.",
    "Internationalisierte Domain (Punycode)": "Ein Link enthält Sonderzeichen, die bekannten Buchstaben zum Verwechseln ähnlich sehen.",
    "Gefährliches Link-Schema": "Ein Link würde etwas anderes als eine Webseite öffnen.",
    "Formular in der Mail mit Passwortfeld": "Die Mail enthält ein Formular, das nach einem Passwort fragt. Seriöse Firmen fragen nicht per E-Mail nach Passwörtern.",
    "Formular in der Mail": "Die Mail enthält ein Eingabeformular – Daten bitte nie direkt in eine Mail eingeben.",
    "Formular sendet unverschlüsselt (http)": "Eingaben würden unverschlüsselt übertragen.",
    "Anzeigename enthält eine andere E-Mail-Adresse": "Der angezeigte Name enthält eine E-Mail-Adresse – die Mail kommt aber von einer ganz anderen Adresse.",
    "Anzeigename nennt eine fremde Domain": "Der angezeigte Name nennt eine Internetadresse, von der die Mail gar nicht kommt.",
    "Absender-Domain in Punycode": "Die Absenderadresse enthält Sonderzeichen, die bekannten Buchstaben zum Verwechseln ähnlich sehen.",
    "Reply-To führt zu anderer Domain (Freemail)": "Antworten würden an eine private Freemail-Adresse gehen, nicht an den angeblichen Absender – typisch für Betrug.",
    "Reply-To führt zu anderer Domain": "Antworten würden an eine andere Adresse gehen als die des Absenders.",
    "Mehrere From-Header": "Die Mail hat mehrere Absenderzeilen – das ist nicht zulässig und ein Zeichen für eine Fälschung.",
    "Richtungszeichen im Linktext": "Ein Linktext enthält unsichtbare Zeichen, die die Schreibrichtung umdrehen – so lässt sich eine andere Adresse vortäuschen.",
    "Linktext per CSS eingeblendet": "Ein Link bekommt seinen sichtbaren Text erst über die Gestaltung – so lässt sich ein harmloses Ziel vortäuschen.",
    "Absenderzeile mehrdeutig": "Die Absenderzeile ist so gebaut, dass Programme verschiedene Absender lesen – ein Zeichen für eine Fälschung.",
    "Keine vollständige Absenderadresse": "Die Absenderzeile enthält keine vollständige Adresse (mit @Domain) – woher die Mail kommt, lässt sich nicht prüfen.",
    "Nicht signierter Inhalt angehängt (DKIM l=)": "Die Signatur deckt nur den Anfang der Mail ab – der Rest kann von jemand anderem angehängt worden sein.",
    "Kopfzeile doppelt – angezeigter Wert nicht sicher signiert": "Eine Kopfzeile (etwa der Betreff) steht doppelt in der Mail – die angezeigte ist nicht sicher vom Absender.",
    "Doppelte Endung": "Ein Anhang tarnt sich mit einer doppelten Endung als harmlose Datei. Nicht öffnen!",
    "Windows-Programm mit harmloser Endung": "Ein Anhang ist in Wahrheit ein Programm. Nicht öffnen!",
    "Unsichtbare Richtungszeichen im Dateinamen": "Der Name eines Anhangs ist manipuliert, um die echte Dateiart zu verstecken. Nicht öffnen!",
    "Archiv enthält ausführbare Dateien": "Ein Archiv im Anhang enthält Programme. Nicht öffnen!",
    "Passwortgeschütztes Archiv (Virenscanner sehen nichts)": "Ein Anhang ist ein Archiv mit Passwort – so umgehen Betrüger Virenscanner.",
    "Office-Datei mit Makros": "Ein Office-Anhang enthält Makros (kleine Programme). Makros nie aktivieren!",
    "HTML-Anhang (HTML-Smuggling, gefälschte Login-Seiten)": "Ein Anhang ist eine Webseite – oft eine gefälschte Anmeldeseite.",
}
# the same finding as a hint only (yellow): the usual harmless cause comes first (K39)
PLAIN_WARN: dict[str, str] = {
    "Angezeigter Link ≠ echtes Ziel": "Ein Link zeigt eine andere Adresse an, als er öffnet – meist harmlos (Klick-Zählung oder Link-Schutz), aber prüfe das Ziel, bevor du etwas eingibst.",
}
PREFIX_PLAIN = [
    ("Ausführbarer Dateityp", "Ein Anhang ist ein Programm. Nicht öffnen!"),
    ("Archiv enthält riskante", "Ein Archiv im Anhang enthält riskante Dateien."),
]

HEADLINES = {
    "red": "Wahrscheinlich Betrug",
    "yellow": "Vorsicht",
    "green": "Unauffällig",
    "grey": "Wird noch geprüft",
    "own": "Von dir gesendet",
}


@dataclass
class Reason:
    level: str          # red | yellow | green | info
    text: str           # German text with {placeholders} (translated in the template)
    detail: str = ""
    params: dict = field(default_factory=dict)
    help: str = ""      # key of the overlay explanation, if there is one


@dataclass
class Verdict:
    level: str
    headline: str
    reasons: list[Reason] = field(default_factory=list)
    impersonates: str | None = None     # brand the display name claims
    sender: str = ""                     # real address
    sender_domain: str = ""
    known_sender: bool = False
    lookalike: str | None = None        # the older known domain the sender can be mistaken for
    contact: object | None = None       # ContactAddress of the sender, if in the address book


def _domain(addr: str | None) -> str:
    return (addr or "").rpartition("@")[2].lower().strip(">. ") if addr and "@" in addr else ""


_ADDRESS = re.compile(r"[^\s<>\"'(),;]+@([^\s<>\"'(),;]+)")


def _strip_own(name: str | None, addr: str | None) -> str:
    """The display name without the sender's own address and domain – a name
    like "max@gmx.example" names no brand (K55) – and without addresses on the
    mailbox domains of mail providers: "anna@gmx.de über Kleinanzeigen" names a
    mailbox anybody can have, not the provider (K29)."""
    text = name or ""
    if addr and "@" in addr:
        for part in (addr, addr.rpartition("@")[2]):
            text = re.sub(re.escape(part), " ", text, flags=re.I)
    return _ADDRESS.sub(lambda m: " " if m.group(1).lower().rstrip(".") in brands.USER_DOMAINS else m.group(0),
                        text)


def _named(name: str | None, addr: str | None) -> list[tuple[str, str]]:
    """The brands the display name names ("name") – or, if it names none, the
    local part of the address ("local")."""
    idx = _idx()
    shown = _strip_own(name, addr)
    low, cased = skeleton(shown), skeleton(shown, lower=False)
    out = [(b, "name") for b, rx in idx.rx.items()
           if rx.search(cased if b in idx.exact else low) or (b in idx.domains and idx.domains[b].search(low))]
    if not out:
        local = skeleton((addr or "").split("@")[0])
        out = [(b, "local") for b, rx in idx.rx.items() if b not in idx.short and rx.search(local)]
    return out


def belongs(brand: str, addr: str) -> bool:
    """The address may write as ``brand``: one of its domains or a subdomain – the
    user domain of a mailbox provider itself only with a system address (K29)."""
    low = (addr or "").lower()
    domain = _domain(low)
    domains = brands.current().brands.get(brand, ())
    if domain in brands.USER_DOMAINS:
        return low in brands.current().system and brands.in_domains(domain, domains)
    return brands.in_domains(domain, domains)


def _pattern_ok(brand: str, org: str) -> bool:
    """A domain in the naming scheme of a brand with many own domains – never
    with a lure word next to the name ("sparkasse-sicherheit.de", K33)."""
    rx = brands.PATTERNS.get(brand)
    if not rx or not rx.fullmatch(org):
        return False
    label = org.split(".")[0]
    return not any(w in label for w in brands.LURE_WORDS)


def _contains_brand(brand: str, org: str) -> bool:
    key = re.sub(r"[^a-z0-9]", "", brand.lower())
    return bool(key) and key in re.sub(r"[^a-z0-9]", "", org.split(".")[0])


@dataclass(frozen=True)
class BrandHit:
    brand: str
    kind: str       # claimed | local | own | lookalike | pattern | joined


@lru_cache(maxsize=20_000)   # senders repeat a lot (statistics over many messages)
def brand_check(name: str | None, addr: str | None, ok: bool = False) -> BrandHit | None:
    """The one brand rule for the reading pane, the list, the statistics, MCP and
    the report. Names are compared as a reader sees them: fullwidth, invisible and
    look-alike letters of other scripts do not hide the brand. ``ok``: DMARC passed.

    - ``claimed`` (red): the display name names a brand, the address belongs to
      none of its domains;
    - ``local`` (yellow): only the address names it ("paypal-team@…", K30);
    - ``own`` (yellow): the address is a confirmed mailbox of this app – a test
      message or a report of a mail program (K31);
    - ``lookalike`` (yellow): a confirmed domain that merely contains the name;
    - ``pattern`` (yellow while the domain is new to you): a confirmed domain in
      the naming scheme of regional banks (K33);
    - ``joined`` (yellow): the name joined into a longer word ("PayPalService").

    A sender domain the admin exempted is not checked – only when it is confirmed."""
    domain = _domain(addr)
    if not domain or (ok and brands.exempt(domain)):
        return None
    org = org_domain(domain)
    named = _named(name, addr)
    if named:
        if any(belongs(b, addr) for b, _ in named):
            return None
        brand, where = named[0]
        if ok and addr.lower() in brands.current().own:
            return BrandHit(brand, "own")
        # on a provider's user domain anybody can have an address: its name is no excuse (K29)
        if ok and domain not in brands.USER_DOMAINS:
            if _pattern_ok(brand, org):
                return BrandHit(brand, "pattern")
            if _contains_brand(brand, org):
                return BrandHit(brand, "lookalike")
        return BrandHit(brand, "claimed" if where == "name" else "local")
    brand = _brand_in_word(name, addr)
    if brand and not belongs(brand, addr) and (domain in brands.USER_DOMAINS
                                               or not (_pattern_ok(brand, org) or _contains_brand(brand, org))):
        return BrandHit(brand, "joined")
    return None


def claimed_brand(name: str | None, addr: str | None, dmarc_pass: bool = False) -> str | None:
    """The brand a display name pretends to be (red), see ``brand_check``."""
    hit = brand_check(name, addr, dmarc_pass)
    return hit.brand if hit and hit.kind == "claimed" else None


def brand_lookalike(name: str | None, addr: str | None, dmarc_pass: bool = False) -> str | None:
    """The brand named by a confirmed sender whose domain only contains the name."""
    hit = brand_check(name, addr, dmarc_pass)
    return hit.brand if hit and hit.kind == "lookalike" else None


def brand_in_name(name: str | None, addr: str | None) -> str | None:
    """A brand joined into a longer word of the name or local part (caution)."""
    hit = brand_check(name, addr, False)
    return hit.brand if hit and hit.kind == "joined" else None


def brand_domains(brand: str) -> str:
    """Some domains the app knows for ``brand``, for an explanation."""
    domains = brands.current().brands.get(brand, ())
    return ", ".join(domains[:4]) + (" …" if len(domains) > 4 else "")


def _brands_changed() -> None:
    global _index
    _index = None
    brand_check.cache_clear()


brands.on_change(_brands_changed)


# A message checked long after it arrived can fail DKIM/DMARC only because the
# sender rotated its keys or changed SPF meanwhile. The traffic light therefore
# also looks at the result of the user's own provider at delivery; the age is
# taken from the delivery time (IMAP INTERNALDATE), never from Date:, which the
# sender writes.
LATE_DAYS = 3
# "checked long after delivery": the DKIM notice "checked late" and the traffic light (K05)
RECHECK_DAYS = 30


def late_days(date: datetime | None, analyzed_at: datetime | None) -> int:
    """Days between arrival and our check (0 = checked in time)."""
    if date is None or analyzed_at is None:
        return 0
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    if analyzed_at.tzinfo is None:
        analyzed_at = analyzed_at.replace(tzinfo=timezone.utc)
    days = (analyzed_at - date).days
    return days if days >= LATE_DAYS else 0


def _checked_at(m) -> datetime | None:
    """When DKIM was verified – analyzed_at also moves with upgrades that keep it (F1-30)."""
    return getattr(m, "auth_checked_at", None) or getattr(m, "analyzed_at", None)


def _arrived(m) -> datetime | None:
    """Delivery time at the provider (or when the app first saw the mail) – never Date:."""
    return getattr(m, "delivered_at", None) or getattr(m, "first_seen_at", None)


arrived = _arrived


def _utc(at: datetime) -> datetime:
    return at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at


def checked_late(m: Message) -> bool:
    """Our own check ran days after delivery (key rotation possible): too late to
    learn a contact or show a logo. The delivery time comes from the provider,
    never from Date:."""
    return bool(late_days(_arrived(m), _checked_at(m)))


def checked_long_after(m: Message) -> int:
    """Days between delivery and our DKIM check when that was more than
    RECHECK_DAYS, else 0. Never for uploads: when they arrived is not known."""
    if getattr(m, "source", None) == "upload" and not getattr(m, "delivered_at", None):
        return 0
    days = late_days(_arrived(m), _checked_at(m))
    return days if days > RECHECK_DAYS else 0


def late_fail(m: Message) -> bool:
    """DMARC fails, but our check ran long after delivery and the provider left no
    result to compare with: the sender may have rotated its keys since – not
    confirmed, but no evidence of forgery either (K05)."""
    return m.auth_dmarc == "fail" and m.auth_dmarc_delivery is None and bool(checked_long_after(m))


def hard_fail(auth_dmarc: str | None, auth_dmarc_delivery: str | None) -> bool:
    """DMARC fails today and the provider did not confirm it at delivery – or the
    provider said fail and our own check cannot say otherwise (no record or a DNS
    error today, headers only)."""
    return ((auth_dmarc == "fail" and auth_dmarc_delivery != "pass")
            or (auth_dmarc_delivery == "fail" and auth_dmarc != "pass"))


def dmarc_conflict(auth_dmarc: str | None, auth_dmarc_delivery: str | None) -> bool:
    """Our own check passes, but the provider's trusted Authentication-Results
    said fail at delivery (SR4 B4-01). Never green, the provider saw the
    connection itself."""
    return auth_dmarc == "pass" and auth_dmarc_delivery == "fail"


def delivered_only(auth_dmarc: str | None, auth_dmarc_delivery: str | None) -> bool:
    """The provider confirmed the sender at delivery, our own check does not
    (fail, no record or a DNS error today)."""
    return auth_dmarc_delivery == "pass" and auth_dmarc in ("fail", "none", "temperror")


def dmarc_ok(auth_dmarc: str | None, auth_dmarc_delivery: str | None, via: str | None = None) -> bool:
    """The sender is confirmed: DMARC passes and the provider did not say fail. A
    pass on SPF alone with a guessed connecting IP (no trust boundary) counts only
    when the provider confirmed it (K08)."""
    return (auth_dmarc == "pass" and auth_dmarc_delivery != "fail"
            and (via != "spf_guess" or auth_dmarc_delivery == "pass"))


def dmarc_ok_sql():
    """dmarc_ok() as a WHERE clause."""
    return ((Message.auth_dmarc == "pass")
            & or_(Message.auth_dmarc_delivery.is_(None), Message.auth_dmarc_delivery != "fail")
            & or_(Message.dmarc_via.is_(None), Message.dmarc_via != "spf_guess",
                  Message.auth_dmarc_delivery == "pass"))


def level_for_list(m: Message, strict: bool = True, lookalike: bool = False,
                   known_orgs: set[str] | None = None) -> str:
    """``lookalike``: the sender looks like an older known domain (from
    lookalike_ids – it needs the database). ``known_orgs``: the organisational
    domains you know (compose.known_domains); a regional bank's domain in the
    naming scheme is a hint until it is one of them (K33). Made by known_orgs(), they also
    know the names in the address book: a contact's name with somebody else's address, or a
    known domain in front of a foreign one, is yellow (Known.sender_hint)."""
    if m.analysis_version == 0 and not (m.auth_dmarc or m.content_risk):
        return "grey"
    if getattr(m, "own_sent", False):
        # the user's own copy: not delivered, the sender checks do not apply (SR7 C8)
        return {"high": "red", "warn": "yellow"}.get(m.content_risk or "", "own")
    ok = dmarc_ok(m.auth_dmarc, m.auth_dmarc_delivery, getattr(m, "dmarc_via", None))
    late = late_fail(m)
    hit = brand_check(m.from_name, m.from_addr, ok)
    if (m.content_risk == "high" or (hard_fail(m.auth_dmarc, m.auth_dmarc_delivery) and not late)
            or m.contact_check == "mismatch" or lookalike or (hit and hit.kind == "claimed")):
        return "red"
    if (m.content_risk == "warn" or m.contact_check == "changed" or m.ai_verdict in ("caution", "suspicious")
            or (hit and (hit.kind != "pattern" or org_domain(_domain(m.from_addr)) not in (known_orgs or ())))
            or dmarc_conflict(m.auth_dmarc, m.auth_dmarc_delivery)
            or delivered_only(m.auth_dmarc, m.auth_dmarc_delivery) or late
            or (strict and not ok)
            or (isinstance(known_orgs, Known) and known_orgs.sender_hint(m))):
        return "yellow"
    return "green" if checked_now(m.analysis_version) else "grey"


def checked_now(version) -> bool:
    """A result of an older analysis is not trusted to be green: until the
    background re-analysis has run it shows grey, like the reading pane (SR6 E6-04)."""
    from .analysis import PIPELINE_VERSION
    return (version or 0) >= PIPELINE_VERSION


def _plain(title: str, level: str = "high") -> str:
    if level == "warn" and title in PLAIN_WARN:
        return PLAIN_WARN[title]
    if title in PLAIN:
        return PLAIN[title]
    for prefix, text in PREFIX_PLAIN:
        if title.startswith(prefix):
            return text
    return title


def _day():
    """The day a mail arrived (provider's date, else when it was first seen)."""
    return func.date(func.coalesce(Message.delivered_at, Message.first_seen_at))


class SenderFacts:
    """What the look-alike check asks the database, for the senders ``addrs`` of one
    page or one mail. Everything is loaded when it is first needed and in one query
    each, however many senders there are. Made anew for every page, never kept: the
    session's user decides which mail counts."""

    def __init__(self, s: Session, addrs, known: set[str] | None = None):
        from .compose import known_domains
        self.s = s
        self.addrs = {a.lower() for a in addrs if a}
        self.known = known_domains(s) if known is None else known
        self._alike: dict[tuple[str, bool], list[str]] = {}

    def lookalikes(self, domain: str, same_name_ok: bool = False) -> list[str]:
        """compose.lookalikes among the known domains, compared once per domain."""
        from .compose import lookalikes
        key = (domain, same_name_ok)
        if key not in self._alike:
            self._alike[key] = lookalikes(domain, self.known - {org_domain(domain)}, same_name_ok)
        return self._alike[key]

    @cached_property
    def contacts(self) -> set[str]:
        from .contacts import vouching_addresses
        return vouching_addresses(self.s)

    def is_contact(self, addr: str) -> bool:
        from .contacts import norm_address
        return norm_address(addr) in self.contacts

    @cached_property
    def written_to(self) -> set[str]:
        """Those of the senders I sent mail to."""
        if len(self.addrs) == 1:
            from .compose import known_addresses
            return known_addresses(self.s, list(self.addrs), received=False)
        from .models import Outgoing
        return {a.lower() for rcpts in self.s.scalars(select(Outgoing.rcpt_to).where(Outgoing.state == "sent"))
                for a in rcpts or []} & self.addrs

    @cached_property
    def _days(self) -> dict[str, list[datetime]]:
        """{sender: when the first confirmed mail of each day came in}"""
        out: dict[str, list[datetime]] = {}
        low, addrs = func.lower(Message.from_addr), sorted(self.addrs)
        for i in range(0, len(addrs), 1000):
            for addr, first in self.s.execute(
                    select(low, func.min(func.coalesce(Message.delivered_at, Message.first_seen_at)))
                    .where(low.in_(addrs[i:i + 1000]), Message.source == "imap", dmarc_ok_sql())
                    .group_by(low, _day())):
                if first is not None:
                    out.setdefault(addr, []).append(_utc(first))
        return out

    def known_sender(self, addr: str, before: datetime | None = None) -> bool:
        """See is_known_sender. ``before``: when the mail being judged came in."""
        low = addr.lower()
        limit = _utc(before) if before is not None else None
        return low in self.written_to or sum(
            limit is None or first < limit for first in self._days.get(low, ())) >= 2

    @cached_property
    def _first_mail(self) -> dict[str, datetime]:
        """{domain: when the first confirmed mail from it or a subdomain came in}"""
        out: dict[str, datetime] = {}
        low = func.lower(Message.from_addr)
        for addr, at in self.s.execute(
                select(low, func.min(func.coalesce(Message.delivered_at, Message.first_seen_at)))
                .where(Message.source == "imap", Message.from_addr.is_not(None), dmarc_ok_sql()).group_by(low)):
            if at is None:
                continue
            domain = addr.rpartition("@")[2]
            while domain:
                if domain not in out or at < out[domain]:
                    out[domain] = at
                domain = domain.partition(".")[2]
        return out

    def older(self, original: str, org: str) -> bool:
        """Mail from ``original`` came in before the first mail from ``org``."""
        a, b = self._first_mail.get(original), self._first_mail.get(org)
        return a is not None and (b is None or a < b)


def is_known_sender(s: Session, addr: str | None, before: datetime | None = None) -> bool:
    """I wrote to this address, or mail from it came in before on at least two
    different days. Only mail that really came from there counts: synced from a
    mailbox (an upload can claim any sender), DMARC-authenticated without the
    provider contradicting it, and older than the mail being judged – so a second
    mail of a look-alike campaign does not vouch for the first (SR6 B6-02). "Older" is
    the time of arrival (``arrived``), not the order in which the app read the mails: the
    first retrieval takes the inbox before the archive (D8-10)."""
    return bool(addr) and SenderFacts(s, [addr], known=set()).known_sender(addr, before)


def first_contact(s: Session, m: Message, own: set[str] = frozenset()) -> str | None:
    """A neutral note for the open mail – it never changes the traffic light:

    * ``new``    – the app has no earlier mail from this address,
    * ``domain`` – the same, but earlier confirmed mail from the sender's domain.

    None for contacts, addresses I wrote to, own and uploaded mail. "Earlier" goes
    by the delivery, not by the number: the first import runs newest first. In
    user context only the user's own mail counts."""
    addr = (m.from_addr or "").lower()
    domain = _domain(addr)
    if not domain or m.source != "imap" or m.own_sent or addr in own:
        return None
    from .contacts import find_address
    low, at, mine = func.lower(Message.from_addr), func.coalesce(Message.delivered_at, Message.first_seen_at), _arrived(m)
    earlier = and_(Message.id != m.id, or_(at < mine, and_(at == mine, Message.id < m.id)))
    if s.scalar(select(Message.id).where(low == addr, earlier).limit(1)):
        return None
    if find_address(s, addr) is not None or sent_to(s, addr):
        return None
    # the domain vouches for nothing on a forged mail, nor where anybody can have an address
    org = org_domain(domain)
    if brands.freemail(domain) or not dmarc_ok(
            m.auth_dmarc, m.auth_dmarc_delivery, m.dmarc_via):
        return "new"
    from .compose import known_domains
    if org in known_domains(s) and s.scalar(select(Message.id).where(
            from_domain(org), Message.source == "imap", dmarc_ok_sql(), earlier).limit(1)):
        return "domain"
    return "new"


def from_domain(domain: str, sub: bool = True, column=None):
    """WHERE: the sender's address is at ``domain`` (or, with ``sub``, below it)."""
    from .search import ESC
    low = func.lower(Message.from_addr) if column is None else column
    d = domain.replace(ESC, ESC + ESC).replace("%", ESC + "%").replace("_", ESC + "_")
    at = low.like(f"%@{d}", escape=ESC)
    return or_(at, low.like(f"%.{d}", escape=ESC)) if sub else at


def sent_to(s: Session, low: str) -> bool:
    from .compose import known_addresses
    return low in known_addresses(s, [low], received=False)


def lookalike_sender(s: Session, m: Message, facts: SenderFacts | None = None) -> str | None:
    """The older known domain that the sender of ``m`` can be mistaken for – one
    rule for the reading pane, the lists, the statistics, MCP and the report
    (SR5 B5-06: it was red in the simple pane only). Contacts and addresses I
    wrote to never count. ``facts``: loaded for several mails at once."""
    sender = (m.from_addr or "").lower()
    domain = _domain(sender)
    if not domain:
        return None
    facts = facts or SenderFacts(s, [sender])
    org = org_domain(domain)
    if not facts.lookalikes(domain) or facts.is_contact(sender) or sender in facts.written_to:
        return None
    same_name_ok = org in facts.known or facts.known_sender(sender, arrived(m))
    return next((k for k in facts.lookalikes(domain, same_name_ok)
                 if not same_brand(org, k) and facts.older(k, org)), None)


def similar_domain(s: Session, domain: str) -> str | None:
    """An older known domain that ``domain`` can be mistaken for (when it is entered
    in the address book)."""
    facts, org = SenderFacts(s, ()), org_domain(domain)
    return next((k for k in facts.lookalikes(domain, org in facts.known)
                 if not same_brand(org, k) and facts.older(k, org)), None)


def same_brand(a: str, b: str) -> bool:
    """Two domains of one brand (amazon.de and amazon.com) are no look-alikes of each other (K36)."""
    return any(brands.in_domains(a, ds) and brands.in_domains(b, ds) for ds in brands.current().brands.values())


def lookalike_ids(s: Session, msgs) -> set[int]:
    """The messages among ``msgs`` whose sender is a look-alike (for lists and
    counts). Domains are compared once each; the database is asked only for the
    senders that look like a known domain, for all of them together."""
    facts = SenderFacts(s, ())
    if not facts.known:
        return set()
    alike = [m for m in msgs if (domain := _domain((m.from_addr or "").lower())) and facts.lookalikes(domain)]
    facts.addrs = {m.from_addr.lower() for m in alike}
    return {m.id for m in alike if lookalike_sender(s, m, facts)}


_BRAND_TEXTS = {
    # K35: what the name says and where the address belongs – no claim about intent
    "claimed": ("red", "Der Absendername nennt {brand} – die Adresse gehört aber zu {domain}, keiner bekannten "
                       "Domain von {brand}.",
                "Domains, die die App für {brand} kennt: {domains}."),
    "local": ("yellow", "Die Absenderadresse nennt {brand} – sie gehört aber zu {domain}, keiner bekannten Domain "
                        "von {brand}.",
              "Domains, die die App für {brand} kennt: {domains}."),
    "own": ("yellow", "Der Absendername nennt {brand}, die Mail kommt aber von einem Postfach dieser App ({sender}).",
            "Meist ist das eine Testnachricht oder eine Meldung eines Mailprogramms. Bestätigt ist die Adresse, "
            "nicht der Name."),
    "lookalike": ("yellow", "Nennt sich {brand}, kommt aber von {domain} – gehört diese Domain wirklich zu {brand}?",
                  "Die Domain ist bestätigt, gehört aber nicht zu den Domains, die die App für {brand} kennt "
                  "({domains}). Eine Domain mit dem Namen einer Marke kann jeder registrieren."),
    "pattern": ("yellow", "Nennt sich {brand}, kommt von {domain} – die Domain passt zum Namensschema, ist dir aber "
                          "noch nicht bekannt.",
                "Regionale Banken haben viele eigene Domains; die App erkennt sie am Namen. Ob {domain} zu deiner "
                "Bank gehört, zeigt deren Webseite. Nach bestätigten Mails an zwei Tagen gilt die Domain als bekannt."),
    "joined": ("yellow", "Der Name enthält „{brand}“ – die Mail kommt aber von {domain}.",
               "Domains, die die App für {brand} kennt: {domains}. Ein Name wie „{brand}Service“ ist ein "
               "beliebter Trick."),
}


def _brand_reason(hit: BrandHit, domain: str, sender: str) -> Reason:
    level, text, detail = _BRAND_TEXTS[hit.kind]
    return Reason(level, text, detail, {"brand": hit.brand, "domain": domain or "?", "sender": sender,
                                        "domains": brand_domains(hit.brand)}, help="brand-impersonation")


_TITLES = frozenset(("dr", "prof", "dipl", "ing", "med", "mag", "herr", "frau", "mr", "mrs", "ms", "sir"))


def name_words(name: str | None) -> frozenset[str]:
    """The words of a name as they are compared with the names in the address book: as a reader
    sees them (no invisible characters, look-alike letters of other scripts and accents as
    their plain Latin letter), without titles, whatever their order. Empty for what is no
    full name – fewer than two words."""
    if not name or len(name) > 200:
        return frozenset()
    text = name.lower() if name.isascii() else textnorm.skeleton(name)
    words = frozenset(re.findall(r"[^\W\d_]{2,}", text)) - _TITLES
    return words if 2 <= len(words) <= 12 else frozenset()


def name_key(name: str | None) -> str:
    return " ".join(sorted(name_words(name)))


class Known(set):
    """The organisational domains you know (two days of confirmed mail or written to) – and,
    for the same lists, what your address book says about a sender's *name*. One object, made
    once per page and handed to level_for_list(), so that the lists, the reading pane, the
    statistics and the notifications follow one rule. Everything about the address book is
    loaded when a mail first asks for it, in one query each."""

    def __init__(self, domains=(), s: Session | None = None):
        super().__init__(domains)
        self._s = s

    @cached_property
    def _book(self) -> dict:
        """names: {name_key: [(contact id, name)]} of contacts with an address the user has seen;
        addrs: {address: contact id}; orgs/domains: per contact; own: the user's own addresses."""
        from .models import AccountRecord, Contact, ContactAddress, ContactDomain
        s = self._s
        from .contacts import unconfirmed_shared
        pending = unconfirmed_shared(s)
        addrs: dict[str, int] = {}
        seen: set[int] = set()
        orgs: dict[int, set[str]] = {}
        for address, cid, auto, reviewed in s.execute(select(
                ContactAddress.address, ContactAddress.contact_id, ContactAddress.auto_added, ContactAddress.reviewed_at)):
            if address not in pending:      # put there by somebody else, not yet confirmed: as if unknown
                addrs[address] = cid
            if not (auto and reviewed is None):
                seen.add(cid)
            orgs.setdefault(cid, set()).add(org_domain(_domain(address)))
        domains: dict[int, list[tuple[str, bool]]] = {}
        for cid, domain, sub in s.execute(select(ContactDomain.contact_id, ContactDomain.domain, ContactDomain.include_sub)):
            domains.setdefault(cid, []).append((domain, bool(sub)))
        # names: by one of their words -> [(all words, contact id, name)]; a sender carries a
        # contact's name when all of its words are among the sender's ("Anna Berg via Liste")
        names: dict[str, list[tuple[frozenset, int, str]]] = {}
        if seen:
            for cid, name, given, family in s.execute(select(Contact.id, Contact.name, Contact.given_name, Contact.family_name)):
                if cid not in seen:
                    continue
                for words in {name_words(name), name_words(f"{given} {family}") if given and family else frozenset()}:
                    if words:
                        names.setdefault(min(words), []).append((words, cid, name))
        own: set[str] = set()
        for data in s.scalars(select(AccountRecord.data)):
            data = data if isinstance(data, dict) else {}
            if "@" in str(data.get("username") or ""):
                own.add(str(data["username"]).strip().lower())
            own |= {str(i.get("address") or "").strip().lower() for i in data.get("identities") or [] if isinstance(i, dict)}
        return {"names": names, "addrs": addrs, "orgs": orgs, "domains": domains, "own": own,
                "all_orgs": frozenset(o for group in orgs.values() for o in group if o)}

    @cached_property
    def _brand_domains(self) -> frozenset[str]:
        return frozenset(d for ds in brands.current().brands.values() for d in ds)

    def sender_hint(self, m) -> tuple[str, str] | None:
        """What makes the sender of ``m`` worth a second look although nothing is wrong with the
        mail itself: ("name", contact's name) – it carries the name of one of your contacts but
        comes from an address that is not theirs; ("domain", known domain) – its domain begins
        like a domain you know and belongs to somebody else. None for contacts, for addresses
        you wrote to and for your own."""
        if self._s is None or getattr(m, "own_sent", False):
            return None
        sender = (m.from_addr or "").strip().lower()
        domain = _domain(sender)
        if not domain or len(sender) > 254:
            return None
        words = name_words(getattr(m, "from_name", None))
        book = self._book if words or domain.count(".") >= 3 else None
        same = [(cid, name) for w in words for ws, cid, name in book["names"].get(w, ()) if ws <= words] if words else []
        nested = self._nested(domain) if domain.count(".") >= 3 else None
        if not nested and not same:
            return None                       # nearly every mail ends here
        if sender in book["addrs"] or sender in book["own"] or sent_to(self._s, sender):
            return None
        if same:
            org = org_domain(domain)
            ok = dmarc_ok(getattr(m, "auth_dmarc", None), getattr(m, "auth_dmarc_delivery", None),
                          getattr(m, "dmarc_via", None))
            for cid, name in same:
                if any(domain == d or (sub and domain.endswith("." + d)) for d, sub in book["domains"].get(cid, ())):
                    return None               # the contact's own domain
                if ok and org in book["orgs"].get(cid, ()) and not brands.freemail(domain):
                    return None               # another mailbox at the contact's own, confirmed domain
            return ("name", same[0][1])
        return ("domain", nested) if nested else None

    def _nested(self, domain: str) -> str | None:
        """The domain you know – from mail, from your address book, or as a brand's – that
        ``domain`` carries in front of its own: "bank.example.fremd.example" belongs to
        fremd.example, whatever stands before it."""
        org = org_domain(domain)
        if domain == org or not domain.endswith("." + org):
            return None
        labels = domain[:-len(org) - 1].split(".")[-8:]
        for size in range(len(labels), 1, -1):
            for start in range(len(labels) - size + 1):
                cand = ".".join(labels[start:start + size])
                if cand != org and (cand in self or cand in self._brand_domains or cand in self._book["all_orgs"]) \
                        and not same_brand(org, cand):
                    return cand
        return None


def known_orgs(s: Session) -> Known:
    """The organisational domains you know (two days of confirmed mail or written to), with what
    the address book says about sender names (Known)."""
    from .compose import known_domains
    return Known(known_domains(s), s)


def _own_verdict(v: Verdict, findings: list[dict]) -> Verdict:
    """A copy of the user's own sent mail: the sender checks (DMARC, brands, contacts,
    look-alikes) are about who delivered a mail – this one was not delivered to the
    user. Warnings about its content still count (SR7 C8)."""
    v.reasons.append(Reason("info", "Von dir gesendet – das ist deine eigene Kopie.",
                            "Sie wurde dir nicht zugestellt: Die Prüfung des Absender-Servers (DKIM, SPF, DMARC) "
                            "trifft auf sie nicht zu. Oft legt der Provider die Kopie ab, bevor er die Mail "
                            "signiert.", help="traffic-light"))
    seen: set[str] = set()
    for f in findings:
        if f.get("level") not in ("high", "warn"):      # the same findings as content_risk of the list
            continue
        text = _plain(f.get("title", ""), f["level"])
        if text in seen:
            continue
        seen.add(text)
        v.reasons.append(Reason("red" if f["level"] == "high" else "yellow", text, "{detail}",
                                {"detail": f.get("detail", "")} if f.get("detail") else {},
                                help=term_for(f.get("title", ""))))
    levels = {r.level for r in v.reasons}
    v.level = "red" if "red" in levels else "yellow" if "yellow" in levels else "own"
    v.headline = HEADLINES[v.level]
    order = {"red": 0, "yellow": 1, "green": 2, "info": 3}
    v.reasons.sort(key=lambda r: order[r.level])
    return v


# how DMARC passed – the detail line of "sender confirmed" (K03)
_VIA_DETAIL = {
    "dkim": "DMARC bestanden – die Mail trägt ein gültiges Siegel (DKIM) von {org}.",
    "spf": "DMARC bestanden – der einliefernde Server ist von {org} freigegeben (SPF).",
    "both": "DMARC bestanden – gültiges Siegel (DKIM) und freigegebener Server (SPF).",
}


def _dmarc_reasons(reasons: list[Reason], m: Message, org: str, pending: bool, strict: bool) -> None:
    """What the sender check says. The colour follows level_for_list()."""
    dmarc, delivery = m.auth_dmarc, m.auth_dmarc_delivery
    via = getattr(m, "dmarc_via", None)
    params = {"org": org or "?", "dmarc": dmarc or "–"}
    upload = getattr(m, "source", None) == "upload" and not getattr(m, "delivered_at", None)
    if dmarc_conflict(dmarc, delivery):
        reasons.append(Reason("yellow", "Widersprüchlich: Dein Provider hat den Absender bei der Zustellung nicht bestätigt.",
                              "Das Prüfergebnis deines Providers lautet DMARC „fail“, die eigene Prüfung ergibt „pass“. "
                              "Der Provider hat die Verbindung selbst gesehen – im Zweifel gilt der Absender als nicht bestätigt."))
    elif dmarc_ok(dmarc, delivery, via):
        reasons.append(Reason("green", "Absender bestätigt: Die Mail stammt von {org}.",
                              _VIA_DETAIL.get(via or "", "DMARC bestanden – die Absender-Domain hat die Mail bestätigt."),
                              params))
    elif dmarc == "pass":
        # passed on SPF alone, the connecting IP only guessed (K08)
        reasons.append(Reason("yellow" if strict else "info",
                              "Absender nicht sicher bestätigt: Der einliefernde Server lässt sich nicht sicher bestimmen.",
                              "Bei hochgeladenen Mails kann jede Received-Zeile vom Absender stammen; deshalb bestätigt "
                              "hier nur ein gültiges Siegel (DKIM) den Absender." if upload else
                              "Für dieses Postfach passt keine Vertrauensgrenze zum Weg der Mail; die Angabe zum "
                              "einliefernden Server kann vom Absender stammen. Nur ein gültiges Siegel (DKIM) "
                              "bestätigt den Absender hier sicher.", params))
    elif delivered_only(dmarc, delivery):
        days = checked_long_after(m)
        if days:
            reasons.append(Reason("yellow", "Bei der Zustellung bestätigt, heute nicht mehr prüfbar.",
                                  "Laut deinem Provider hat die Mail DMARC bei der Zustellung bestanden; die eigene Prüfung lief erst "
                                  "{days} Tage danach und ergibt „{dmarc}“. Absender wechseln ihre Schlüssel und "
                                  "Einträge regelmäßig – das ist kein Beweis für eine Fälschung.",
                                  {**params, "days": days}))
        else:
            reasons.append(Reason("yellow", "Bei der Zustellung bestätigt, die eigene Prüfung weicht ab.",
                                  "Laut deinem Provider hat die Mail DMARC bei der Zustellung bestanden, die eigene Prüfung ergibt "
                                  "„{dmarc}“. Das kann an einer vorübergehenden DNS-Störung liegen; der Provider hat "
                                  "die Verbindung selbst gesehen.", params))
    elif late_fail(m):
        reasons.append(Reason("yellow", "Erst lange nach der Zustellung geprüft – der Absender kann seine Schlüssel "
                                        "inzwischen gewechselt haben. Nicht bestätigt.",
                              "DMARC nicht bestanden, geprüft {days} Tage nach der Zustellung. Dein Provider hat kein "
                              "Prüfergebnis hinterlassen, mit dem sich das vergleichen ließe.",
                              {**params, "days": checked_long_after(m)}))
    elif dmarc == "fail":
        enforced = getattr(m, "dmarc_policy", None) in ("quarantine", "reject")
        detail = ("DMARC nicht bestanden – {org} verlangt, solche Mails abzuweisen. Die Absenderadresse ist sehr "
                  "wahrscheinlich gefälscht." if enforced else
                  "DMARC nicht bestanden – die Absenderadresse kann gefälscht sein. Echte Mails scheitern selten, "
                  "etwa nach einer Weiterleitung oder wenn die Domain ihre Versanddienste noch nicht eingetragen hat.")
        reasons.append(Reason("red", "Absender nicht bestätigt: Weder ein gültiges Siegel noch ein freigegebener "
                                     "Server bestätigt {org}.", detail, params))
        if upload and any(org_domain(d) == org for d in (m.dkim_domains or "").split()):
            # a signature of the sender failed, and when the mail arrived is not known (F3-08)
            reasons.append(Reason("info", "Hochgeladen: Wann die Mail ankam, ist nicht bekannt – war sie schon älter, "
                                          "kann ein Schlüsselwechsel des Absenders die Ursache sein."))
    elif delivery == "fail":
        reasons.append(Reason("red", "Absender nicht bestätigt: Dein Provider hat bei der Zustellung DMARC „fail“ festgestellt.",
                              "Die eigene Prüfung kann das heute nicht klären („{dmarc}“). Der Provider hat die "
                              "Verbindung selbst gesehen.", params))
    elif dmarc == "temperror" and not pending:
        reasons.append(Reason("yellow" if strict else "info", "Nicht prüfbar: Das DNS des Absenders hat nicht geantwortet.",
                              "Ein DNS-Fehler verhinderte die Prüfung (DMARC „temperror“). „Jetzt neu prüfen“ versucht "
                              "es erneut."))
    elif not pending and strict:
        reasons.append(Reason("yellow", "Der Absender lässt sich nicht sicher bestätigen.",
                              "Die Domain veröffentlicht keine DMARC-Regel, oder die Prüfung war nicht möglich."))


def verdict(s: Session, m: Message, findings: list[dict], pending: bool, strict: bool = True,
            known_senders: bool = True) -> Verdict:
    sender = m.from_addr or ""
    domain = _domain(sender)
    org = org_domain(domain) if domain else ""
    v = Verdict(level="green", headline="", sender=sender, sender_domain=domain)
    reasons = v.reasons

    if getattr(m, "own_sent", False):
        return _own_verdict(v, findings)
    ok = dmarc_ok(m.auth_dmarc, m.auth_dmarc_delivery, getattr(m, "dmarc_via", None))
    hit = brand_check(m.from_name, m.from_addr, ok)
    known = known_orgs(s)
    if hit and not (hit.kind == "pattern" and org in known):
        reasons.append(_brand_reason(hit, domain, sender))
        if hit.kind == "claimed":
            v.impersonates = hit.brand

    _dmarc_reasons(reasons, m, org, pending, strict)

    seen: set[str] = set()
    from .analysis.e2e import GOOD as SIGNED_GOOD
    for f in findings:
        if f.get("area") == "crypto" and f.get("level") == "info" and f.get("title") == SIGNED_GOOD:
            # a confirmed S/MIME or OpenPGP signature: shown, but it never turns a warning green
            reasons.append(Reason("green", "Digital signiert: Der Inhalt ist unverändert und stammt vom Inhaber der Absenderadresse.",
                                  "Die Signatur ersetzt die Prüfung des Absender-Servers (DMARC) nicht.", help="e2e"))
            continue
        if f.get("level") not in ("high", "warn"):
            continue
        text = _plain(f.get("title", ""), f["level"])
        if text in seen:
            continue
        seen.add(text)
        reasons.append(Reason("red" if f["level"] == "high" else "yellow", text, "{detail}",
                              {"detail": f.get("detail", "")} if f.get("detail") else {},
                              help=term_for(f.get("title", ""))))

    from .contacts import describe, find_address
    ca = find_address(s, sender)
    if ca is not None:
        v.contact = ca
        name = ca.contact.name or ca.address
        if m.contact_check == "mismatch":
            reasons.append(Reason("red", "Gibt sich als dein Kontakt {name} aus, ist aber anders bestätigt als sonst.",
                                  "Erwartet: {expected}. Diese Mail: DMARC {dmarc}.",
                                  {"name": name, "expected": describe(ca), "dmarc": m.auth_dmarc or "–"}))
        elif m.contact_check == "changed" and dmarc_conflict(m.auth_dmarc, m.auth_dmarc_delivery):
            # the own check passes, the provider's does not (K07)
            reasons.append(Reason("yellow", "Mail von deinem Kontakt {name}, aber dein Provider hat den Absender bei "
                                            "der Zustellung nicht bestätigt.",
                                  "Erwartet: {expected}. Die eigene Prüfung besteht, die deines Providers nicht – im "
                                  "Zweifel gilt der Absender als nicht bestätigt.",
                                  {"name": name, "expected": describe(ca)}))
        elif m.contact_check == "changed":
            reasons.append(Reason("yellow", "Mail von deinem Kontakt {name}, aber anders signiert als sonst.",
                                  "Erwartet: {expected}. Der Absender ist trotzdem bestätigt (DMARC bestanden) – "
                                  "oft ein neuer Versanddienst, selten ein Angriff.",
                                  {"name": name, "expected": describe(ca)}))
        elif m.contact_check == "ok":
            reasons.append(Reason("green", "Kontakt {name}: bestätigt wie gewohnt.", "", {"name": name}))
        else:
            reasons.append(Reason("info", "Absender steht in deinem Adressbuch: {name}.", "", {"name": name}))
        if ca.contact.shared_from:
            # in the address book because somebody shares it – the user did not enter it themselves
            from .sharing import owner_name
            unvouched = ca.contact.share_confirmed_at is None
            reasons.append(Reason("info", "Den Kontakt {name} teilt {owner} mit dir.",
                                  "Auch was die App von dieser Adresse erwartet, kann von {owner} stammen. "
                                  "Im Adressbuch blendest du den Kontakt aus oder beendest das Teilen."
                                  + (" Solange du den Kontakt dort nicht bestätigt hast, prüft die App seine "
                                     "Adressen wie die eines Absenders, der nicht im Adressbuch steht." if unvouched else ""),
                                  {"name": name, "owner": owner_name(s, ca.contact)}, help="contact-share"))
    if m.ai_verdict in ("caution", "suspicious"):
        reasons.append(Reason("yellow", "Die KI-Zweitmeinung rät zur Vorsicht.",
                              "Eine zusätzliche Einschätzung durch die KI – kann sich irren. Details im Kasten darunter."))
    unvouched = ca is not None and bool(ca.contact.shared_from) and ca.contact.share_confirmed_at is None
    if sender and (ca is None or unvouched):
        # mail from it that came in before does not make a look-alike of an older
        # known domain trustworthy – it may be the same campaign (SR6 B6-02). Checked
        # in every view, like the lists (SR5 B5-06); the switch only hides the note
        # "known sender".
        facts = SenderFacts(s, [sender])
        v.lookalike = similar = lookalike_sender(s, m, facts)
        v.known_sender = not similar and facts.known_sender(sender, arrived(m))
        if similar:
            reasons.append(Reason("red", "Neuer Absender, dessen Adresse {similar} zum Verwechseln ähnlich sieht.",
                                  "{domain} ≠ {similar}", {"similar": similar, "domain": domain}))
        elif v.known_sender and known_senders:
            reasons.append(Reason("info", "Du hast dieser Adresse schon geschrieben oder an mindestens zwei Tagen bestätigte Mails von ihr bekommen."))
        hint = known.sender_hint(m)
        if hint and hint[0] == "name":
            reasons.append(Reason(
                "yellow", "Der Absender nennt sich wie dein Kontakt {name}, schreibt aber von {sender} – einer "
                          "Adresse, die nicht zu diesem Kontakt gehört.",
                "Geprüft ist die Adresse, nicht der Name: Einen Namen kann jeder Absender frei eintragen. Gehört "
                "die Adresse zu {name}, füge sie im Adressbuch dem Kontakt hinzu. Bist du unsicher, frag auf einem "
                "anderen Weg nach.", {"name": hint[1], "sender": sender}, help="sender-name-contact"))
        elif hint:
            reasons.append(Reason(
                "yellow", "Die Domain des Absenders trägt {known} im Namen, gehört aber zu {org}.",
                "Wem eine Domain gehört, bestimmt ihr Ende: {domain} gehört dem Inhaber von {org}. Was davor "
                "steht, kann dieser frei wählen – auch den Namen einer anderen Domain.",
                {"known": hint[1], "org": org, "domain": domain}, help="sender-domain-nested"))

    levels = {r.level for r in reasons}
    if pending and not levels & {"red", "yellow"}:
        v.level = "grey"
    elif "red" in levels:
        v.level = "red"
    elif "yellow" in levels:
        v.level = "yellow"
    else:
        v.level = "green"
    v.headline = HEADLINES[v.level]
    order = {"red": 0, "yellow": 1, "green": 2, "info": 3}
    reasons.sort(key=lambda r: order[r.level])
    return v
