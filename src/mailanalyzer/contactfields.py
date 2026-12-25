"""Address book: what a contact holds besides its e-mail addresses.

Telephone numbers, postal addresses, web pages, the parts of the name and the
birthday – how they are cleaned when they come in, compared and shown. No
database access here; ``contactedit`` and the imports build on it.
"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import urlsplit

MAX_PHONES = 30
MAX_POSTALS = 10
MAX_URLS = 10

NAME_PARTS = {"given_name": 128, "family_name": 128, "prefix": 64, "suffix": 64, "nickname": 128,
              "organization": 256, "job_title": 128}
POSTAL_PARTS = {"street": 256, "extended": 256, "postal_code": 32, "city": 128, "region": 128, "country": 128}

# offered for the label of a number or an address; any other text is fine too
PHONE_LABELS = ("mobil", "privat", "Arbeit", "Fax")
POSTAL_LABELS = ("privat", "Arbeit")

_PHONE_OK = re.compile(r"[0-9+()\-/. *#x]+", re.I)
_BIRTHDAY = re.compile(r"(\d{4})-(\d{2})-(\d{2})|--(\d{2})-?(\d{2})|(\d{2})-(\d{2})")


def clean(value, limit: int) -> str | None:
    """One line of text: no control characters, spaces put together, cut to ``limit``."""
    if not isinstance(value, str):
        return None
    text = " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())
    return text[:limit].strip() or None


# ------------------------------------------------------------------ telephone
def phone_norm(number: str) -> str:
    """"+49 (0) 89 / 12 34-5" → "+498912345": digits, with "+" in front when the number
    is international ("00" counts as "+"). National numbers stay national – the app does
    not guess a country."""
    text = number.strip()
    plus = text.startswith("+") or text.startswith("00")
    if text.startswith("00"):
        text = text[2:]
    if plus:
        text = re.sub(r"\(\s*0\s*\)", "", text)      # "+49 (0) 89": the zero is not dialled
    text = re.split(r"x", text, maxsplit=1, flags=re.I)[0]      # "… x 12": the extension is not part of the line
    digits = re.sub(r"\D", "", text) if plus else re.sub(r"[^\d*#]", "", text)
    return ("+" if plus else "") + digits[:31]


def phone(value) -> tuple[str, str] | None:
    """(as typed, normalised), or None when it is not a telephone number."""
    text = clean(value, 65)
    if text is None or len(text) > 64 or not _PHONE_OK.fullmatch(text):
        return None
    norm = phone_norm(text)
    if not 3 <= sum(ch.isdigit() for ch in norm) <= 20:      # the longest numbers have 15 digits
        return None
    return text, norm


def same_number(a: str, b: str) -> bool:
    """Whether two normalised numbers are the same line: equal, or one is the other
    without its country code ("+49891234" and "0891234")."""
    if a == b:
        return True
    if a.startswith("+") == b.startswith("+"):
        return False
    inter, national = (a, b) if a.startswith("+") else (b, a)
    rest = national.lstrip("0")
    return national.startswith("0") and len(rest) >= 6 and inter.endswith(rest) and len(inter) - len(rest) <= 4


# ------------------------------------------------------------------ web pages
def url(value) -> str | None:
    """An http(s) address, with "https://" put in front of a bare host name."""
    text = clean(value, 1024)
    if text is None or " " in text:
        return None
    if "://" not in text:
        text = "https://" + text
    if len(text) > 1024:
        return None
    try:
        parts = urlsplit(text)
        host = parts.hostname or ""
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or "." not in host or parts.username or parts.password:
        return None
    return text


# ------------------------------------------------------------------- birthday
def birthday(value) -> str | None:
    """"17.5.1980", "17.05.", "1980-05-17", "5/17/1980" (only with ``/``) → "1980-05-17";
    without a year "--05-17". None when it is no date; "" stays "" (field emptied)."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return ""
    year = month = day = None
    m = _BIRTHDAY.fullmatch(text)
    if m:
        year, month, day = (m.group(1), m.group(2), m.group(3)) if m.group(1) else \
            (None, m.group(4) or m.group(6), m.group(5) or m.group(7))
    elif (m := re.fullmatch(r"(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4}|\d{2})?", text)):
        day, month, year = m.groups()
    elif (m := re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?", text)):
        month, day, year = m.groups()
    elif (m := re.fullmatch(r"(\d{4})(\d{2})(\d{2})", text)):
        year, month, day = m.groups()
    else:
        return None
    if year and len(year) == 2:      # "84" is 1984, "07" is 2007: the latest year that is not in the future
        now = date.today().year
        year = str(now - (now - int(year)) % 100)
    try:
        # 2000 is a leap year: 29 February without a year is a date
        when = date(int(year) if year else 2000, int(month), int(day))
    except ValueError:
        return None
    if year and not (when.year >= 1850 and when <= date.today()):
        return None
    return when.isoformat() if year else f"--{when.month:02d}-{when.day:02d}"


def birthday_parts(stored: str | None) -> tuple[int | None, int, int] | None:
    """(year or None, month, day) of a stored birthday."""
    m = _BIRTHDAY.fullmatch(stored or "")
    if not m:
        return None
    if m.group(1):
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    return None, int(m.group(4) or m.group(6)), int(m.group(5) or m.group(7))


def birthday_text(stored: str | None, lang: str = "de") -> str:
    """As people write it: "17.05.1980" / "17.05." or, in English, "1980-05-17" / "05-17"."""
    parts = birthday_parts(stored)
    if parts is None:
        return ""
    year, month, day = parts
    if lang == "de":
        return f"{day:02d}.{month:02d}." + (str(year) if year else "")
    return (f"{year}-" if year else "") + f"{month:02d}-{day:02d}"


# ----------------------------------------------------------------------- name
def composed(given: str | None, family: str | None, organization: str | None = None) -> str:
    """The name the app shows when nobody typed one: "Anna Berg", else the organisation."""
    person = " ".join(p for p in (given, family) if p)
    return person or (organization or "")


def family_first(name: str, given: str | None, family: str | None) -> str:
    """"Berg, Anna" where the parts are known; else the name as it is."""
    return f"{family}, {given}" if family and given else name


def sort_name(name: str, given: str | None, family: str | None, organization: str | None, by: str) -> str:
    """What the list sorts by. ``by`` is "given" or "family". Without a stored family
    name the contact stays under its name: the app does not guess which word of
    "Stadtwerke Musterstadt" a family name would be."""
    if by == "family" and family:
        return f"{family} {given or ''}".strip()
    return name


# --------------------------------------------------------------------- postal
def postal_lines(p, lang: str = "de") -> list[str]:
    """A postal address as it is written on an envelope."""
    town = " ".join(x for x in (p.postal_code, p.city) if x)
    return [x for x in (p.extended, p.street, town, p.region, p.country) if x]


def postal_empty(values: dict) -> bool:
    return not any(isinstance(values.get(k), str) and values[k].strip() for k in POSTAL_PARTS)
