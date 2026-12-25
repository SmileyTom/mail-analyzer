"""Contacts from a CSV file, as address book programs export them.

There is no standard for the columns. The file is read by what its headings
say – in German or English, whatever program wrote them – not by a fixed list:
"Mobiltelefon", "Mobile Phone" and "Phone 1 - Value" are all telephone numbers.
Columns nobody can place are reported back, so the preview can name them.

Gives ``vcard.Card`` objects, like the vCard reader does.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata

from . import contactfields as cf
from .vcard import MAX_CARDS, MAX_NOTE, Card, decode

MAX_COLUMNS = 400
MAX_FIELD = 100_000
MAX_CELL_VALUES = 100       # values in one cell, and addresses of one row

# "E-mail 1 - Value", "Phone 2 - Type", "Address 1 - Street": numbered groups of columns
_NUMBERED = re.compile(r"(e-?mail|phone|address|website|organization) (\d+) - (.+)")
_WORK = ("geschaftlich", "business", "work", "firma", "company", "dienstlich", "buro", "office", "arbeit")
_HOME = ("privat", "home", "personal")
_OTHER = ("weitere", "other", "sonstige", "andere")


def _norm(text: str) -> str:
    """"Straße (geschäftlich) 2" → "strasse geschaftlich 2"."""
    text = unicodedata.normalize("NFKD", text.replace("ß", "ss").casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^a-z0-9/\-]+", " ", text).split())


def _has(head: str, *words: str) -> bool:
    return any(w in head for w in words)


def _where(head: str) -> str | None:
    """The label a heading gives: "Arbeit", "privat" or None."""
    if _has(head, *_WORK):
        return "Arbeit"
    if _has(head, *_HOME):
        return "privat"
    return None


_PHONE = re.compile(r"telefon|phone\b|\bmobil|\bhandy\b|fax\b|\bpager\b|\bisdn\b|\btelex\b|\btel\b|\bcell\b"
                    r"|\bruckmeldung\b|\bcallback\b|\blandline\b|\bfestnetz")
_MAIL = re.compile(r"\be-?mail\b|\bmail\b|\bmailadresse\b|\be-mail-adresse\b|\bemail-adresse\b")
# a postal column is one whose heading has only these words: what it is, where, and which line
_POSTAL = {"strasse": "street", "street": "street", "address": "street", "adresse": "street", "anschrift": "street",
           "ort": "city", "stadt": "city", "city": "city", "wohnort": "city",
           "postleitzahl": "postal_code", "plz": "postal_code", "zip": "postal_code", "postal": "postal_code",
           "postcode": "postal_code",
           "land": "country", "country": "country", "land/region": "country", "country/region": "country",
           "region": "region", "bundesland": "region", "kanton": "region", "state": "region", "province": "region",
           "bundesland/kanton": "region", "state/province": "region",
           "postfach": "extended", "box": "extended"}
_POSTAL_FILL = {"code", "po", "2", "3", "1", "zip/postal", "-", "/"}


def _column(heading: str) -> tuple | None:
    """What a column holds: (kind, …) or None when nobody can tell.

    ("name", part) · ("email", n) · ("phone", label, n) · ("postal", group, part) ·
    ("url",) · ("birthday",) · ("notes",) · ("categories",) · ("numbered", kind, n, attribute) ·
    ("ignored",) for what belongs to another column (the type of an address, how a name is spoken)
    """
    head = _norm(heading)
    if not head:
        return None
    m = _NUMBERED.fullmatch(head)
    if m:
        return ("numbered", m.group(1).replace("-", ""), int(m.group(2)), m.group(3))
    if _has(head, "yomi", "phonetic", "phonetisch"):
        return ("ignored",)
    # ---- e-mail ("E-Mail-Adresse", "E-Mail 2: Adresse", "E-mail Address", "Email") ----
    if _MAIL.search(head.replace("email", "e-mail")) and not _has(head, "mailing"):
        if _has(head, "typ", "type", "angezeigter", "display", "name", "opt"):
            return ("ignored",)
        n = re.search(r"\b(\d)\b", head)
        return ("email", int(n.group(1)) if n else 1)
    # ---- telephone ----
    if _PHONE.search(head) and not _has(head, "horbehinderte", "tty"):
        if _has(head, "mobil", "handy", "cell"):
            label = "mobil"
        elif "fax" in head:
            label = "Fax privat" if _has(head, *_HOME) else "Fax"
        else:
            label = _where(head)
            if label is None and not re.fullmatch(r"(telefon|phone|tel|telefonnummer|phone number)( \d)?", head):
                label = cf.clean(heading, 64)            # "Autotelefon", "Assistant's Phone": the heading says it best
        n = re.search(r"\b(\d)\b", head)
        return ("phone", label, int(n.group(1)) if n else 1)
    # ---- postal address ----
    words = head.replace("(", " ").replace(")", " ").replace(":", " ").split()
    place = [w for w in words if w not in _WORK and w not in _HOME and w not in _OTHER and w not in _POSTAL_FILL]
    if place and all(w in _POSTAL for w in place):
        group = _where(head) or ("weitere" if _has(head, *_OTHER) else "")
        kinds = [_POSTAL[w] for w in place]
        part = "country" if "country" in kinds and "region" in kinds else kinds[0]     # "Land/Region" is the country
        if "extended" in kinds:
            part = "extended"                    # "Home Address PO Box"
        if "code" in words and part != "postal_code":
            return None                          # "Country Code" is no part of an address
        if part == "street" and re.search(r"\b[23]\b", head):
            part = "extended"
        return ("postal", group, part)
    # ---- name and the rest ----
    if _has(head, "middle name", "zweiter vorname", "weitere vornamen", "additional name", "vorname 2", "zweitname"):
        return ("name", "middle")
    if _has(head, "vorname", "first name", "given name"):
        return ("name", "given")
    if _has(head, "nachname", "last name", "family name", "surname", "familienname"):
        return ("name", "family")
    if head in ("title", "titel"):
        return ("name", "title")                 # a form of address or a job title: the other columns decide
    if head in ("anrede", "name prefix", "prefix", "namensprafix"):
        return ("name", "prefix")
    if head in ("suffix", "name suffix", "namenssuffix", "namenszusatz"):
        return ("name", "suffix")
    if _has(head, "spitzname", "nickname"):
        return ("name", "nickname")
    if head in ("firma", "company", "organisation", "organization", "organization name", "unternehmen",
                "company name", "firmenname"):
        return ("name", "organization")
    if head in ("position", "job title", "organization title", "beruf", "funktion"):
        return ("name", "job_title")
    if head in ("name", "display name", "angezeigter name", "anzeigename", "full name", "file as", "speichern unter"):
        return ("name", "full")
    if _has(head, "geburtstag", "birthday", "geburtsdatum", "date of birth"):
        return ("birthday",)
    if head in ("notizen", "notes", "notiz", "bemerkungen", "note"):
        return ("notes",)
    if _has(head, "webseite", "web page", "website", "homepage") or head == "url":
        return ("url",)
    if head in ("kategorien", "categories", "labels", "gruppen", "group membership"):
        return ("categories",)
    return None


def _rows(text: str) -> list[list[str]]:
    first = text[:20_000].split("\n", 1)[0]
    delimiter = max(",;\t", key=first.count)
    csv.field_size_limit(MAX_FIELD)
    out: list[list[str]] = []
    try:
        for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter):
            if not any(c.strip() for c in row[:MAX_COLUMNS]):
                continue
            out.append(row[:MAX_COLUMNS])
            if len(out) > MAX_CARDS + 1:
                raise ValueError("Zu viele Kontakte in der Datei (höchstens 10 000)")
    except csv.Error as exc:
        raise ValueError("Die CSV-Datei lässt sich nicht lesen") from exc
    return out


def _split(value: str) -> list[str]:
    """Several values in one cell: "a@x.example ::: b@x.example"."""
    return [v.strip() for v in value.split(":::") if v.strip()]


def parse(data: str | bytes) -> tuple[list[Card], list[str]]:
    """(cards, headings of the columns that hold something but were not taken)."""
    text = decode(data) if isinstance(data, bytes) else data
    rows = _rows(text.lstrip("\ufeff"))
    if len(rows) < 1 or len(rows[0]) < 2:
        raise ValueError("Keine CSV-Datei mit Kontakten")
    headings = [h.strip() for h in rows[0]][:MAX_COLUMNS]
    columns = [_column(h) for h in headings]
    # "Title" next to a column for the job title is the form of address, alone it is the job title
    has_job = any(c == ("name", "job_title") for c in columns)
    columns = [("name", "prefix" if has_job else "job_title") if c == ("name", "title") else c for c in columns]
    if not any(c and c[0] in ("name", "email", "phone", "numbered") for c in columns):
        raise ValueError("Keine CSV-Datei mit Kontakten")
    used = [False] * len(headings)
    cards = []
    for row in rows[1:]:
        card = _card(columns, row, used)
        if not card.empty():
            cards.append(card)
    left = [h for h, c, u in zip(headings, columns, used) if c is None and u and h]
    return cards, left


def _card(columns: list, row: list[str], used: list[bool]) -> Card:
    card, parts = Card(), {}
    postals: dict[str, dict] = {}
    numbered: dict[tuple[str, int], dict] = {}
    emails: list[tuple[int, str]] = []
    phones: list[tuple[int, str, str | None]] = []
    for i, (col, raw) in enumerate(zip(columns, row)):
        value = raw.strip()
        if not value:
            continue
        if col is None:
            used[i] = True              # holds something the app has no place for: named in the preview
            continue
        kind = col[0]
        if kind == "ignored":
            continue
        if kind == "name":
            parts.setdefault(col[1], value)      # two columns for the same thing: the first that holds something
        elif kind == "email":
            emails += [(col[1], v) for v in _split(value)[:MAX_CELL_VALUES]]
        elif kind == "phone":
            phones += [(col[2], v, col[1]) for v in _split(value)[:MAX_CELL_VALUES]]
        elif kind == "postal":
            entry = postals.setdefault(col[1], {})
            entry[col[2]] = f"{entry[col[2]]}, {value}" if entry.get(col[2]) else value
        elif kind == "url":
            card.urls += [(v, None) for v in _split(value)][:cf.MAX_URLS]
        elif kind == "birthday":
            card.birthday = "" if re.fullmatch(r"[0.\-/ ]+", value) else cf.birthday(value.split(" ")[0].split("T")[0]) or ""
        elif kind == "notes":
            card.notes = value[:MAX_NOTE]
        elif kind == "categories":
            card.categories = [c for c in (cf.clean(x.lstrip("* "), 64) for x in re.split(r"[;,]|:::", value)) if c][:50]
        elif kind == "numbered":
            numbered.setdefault((col[1], col[2]), {})[col[3]] = value
    card.given = " ".join(x for x in (parts.get("given"), parts.get("middle")) if x)[:128]
    card.family = parts.get("family", "")[:128]
    for key in ("prefix", "suffix", "nickname", "organization", "job_title"):
        setattr(card, key, cf.clean(parts.get(key, ""), cf.NAME_PARTS[key]) or "")
    card.name = cf.clean(parts.get("full", ""), 256) or ""
    card.emails = [(v, None) for _, v in sorted(emails, key=lambda x: x[0])][:MAX_CELL_VALUES]
    card.phones = [(v, label) for _, v, label in phones][:cf.MAX_PHONES]
    for group, entry in postals.items():
        found = {k: cf.clean(entry.get(k, ""), n) for k, n in cf.POSTAL_PARTS.items()}
        if not cf.postal_empty(found):
            card.postals.append({**found, "label": {"weitere": "weitere"}.get(group, group) or None})
    for (kind, _), entry in sorted(numbered.items(), key=lambda x: (x[0][0], x[0][1])):
        _numbered(card, kind, entry)
    card.postals = card.postals[:cf.MAX_POSTALS]
    return card


def _own_label(text: str | None) -> str | None:
    """"* Home", "Work", "Mobile" → the app's words; any other word stays."""
    text = (text or "").lstrip("* ").strip()
    known = {"home": "privat", "work": "Arbeit", "mobile": "mobil", "cell": "mobil", "other": None, "main": "Zentrale",
             "home fax": "Fax privat", "work fax": "Fax", "privat": "privat", "arbeit": "Arbeit", "mobil": "mobil"}
    return known.get(text.casefold(), cf.clean(text, 64)) if text else None


def _numbered(card: Card, kind: str, entry: dict) -> None:
    label = _own_label(entry.get("label") or entry.get("type"))
    values = _split(entry.get("value", ""))[:MAX_CELL_VALUES]
    if kind == "email":
        card.emails += [(v, label) for v in values]
    elif kind == "phone":
        card.phones += [(v, label) for v in values]
    elif kind == "website":
        card.urls += [(v, label) for v in values]
    elif kind == "organization":
        card.organization = card.organization or cf.clean(entry.get("name", ""), 256) or ""
        card.job_title = card.job_title or cf.clean(entry.get("title", ""), 128) or ""
    elif kind == "address":
        found = {"street": entry.get("street", ""), "city": entry.get("city", ""), "region": entry.get("region", ""),
                 "postal_code": entry.get("postal code", ""), "country": entry.get("country", ""),
                 "extended": ", ".join(x for x in (entry.get("po box"), entry.get("extended address")) if x)}
        found = {k: cf.clean(v.replace("\n", ", "), cf.POSTAL_PARTS[k]) for k, v in found.items()}
        if cf.postal_empty(found) and entry.get("formatted"):
            found["street"] = cf.clean(entry["formatted"].replace("\n", ", "), 256)
        if not cf.postal_empty(found):
            card.postals.append({**found, "label": label})
