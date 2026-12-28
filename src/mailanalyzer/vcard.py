"""vCard reading (2.1, 3.0, 4.0) and writing (3.0) for the address book.

Reads what address book programs and phones export: names, e-mail addresses,
telephone numbers, postal addresses, web pages, birthday, note, categories and
photo. Whatever the app has no field for is kept as it came (``Card.extra``) and
written out again, so nothing a device knows is lost on the way through the app.

No database access here: ``parse`` gives ``Card`` objects, ``dump`` takes them.
"""

from __future__ import annotations

import base64
import binascii
import quopri
import re
from dataclasses import dataclass, field

from . import contactfields as cf

MAX_CARDS = 10_000
MAX_FILE_ADDRESSES = 10_000
MAX_CARD_ADDRESSES = 100
TOO_MANY_ADDRESSES = "Zu viele Adressen in der Datei (höchstens 10 000, 100 pro Kontakt)"
MAX_LINES_PER_CARD = 2_000
MAX_EXTRA = 64_000          # characters of unknown lines kept per card
MAX_PHOTO = 5_000_000       # bytes of a photo taken from a card
MAX_NOTE = 20_000
MAX_HEAD = 2_000            # characters of a line before its colon (name and parameters)

# what the app calls the kinds of numbers and addresses (German is the source language)
_TYPE_LABELS = {"home": "privat", "work": "Arbeit", "cell": "mobil", "mobile": "mobil", "iphone": "mobil",
                "fax": "Fax", "main": "Zentrale", "pager": "Pager", "car": "Auto"}
_LABEL_TYPES = {"privat": "HOME", "arbeit": "WORK", "mobil": "CELL", "fax": "FAX", "home": "HOME", "work": "WORK",
                "mobile": "CELL", "geschäftlich": "WORK", "pager": "PAGER"}
_NO_LABEL = {"internet", "pref", "voice", "other", "x400", "msg", "text", "video", "postal", "parcel", "dom", "intl",
             "jpeg", "png", "gif", "b", "base64", "quoted-printable", "uri"}
_KNOWN = {"BEGIN", "END", "VERSION", "PRODID", "REV", "FN", "N", "NICKNAME", "ORG", "TITLE", "EMAIL", "TEL", "ADR",
          "URL", "BDAY", "NOTE", "CATEGORIES", "PHOTO", "UID", "KIND", "X-ADDRESSBOOKSERVER-KIND", "X-ABLABEL",
          "LABEL"}          # LABEL (2.1): the postal address once more, as text for an envelope
_TAKEN = {"EMAIL", "TEL", "ADR", "URL"}      # lines that may carry a group ("item1.") with more about them


@dataclass
class Card:
    uid: str = ""
    name: str = ""                          # FN
    given: str = ""
    family: str = ""
    prefix: str = ""
    suffix: str = ""
    nickname: str = ""
    organization: str = ""
    job_title: str = ""
    birthday: str = ""                      # as contactfields.birthday stores it
    notes: str = ""
    emails: list[tuple[str, str | None]] = field(default_factory=list)       # (address, label)
    phones: list[tuple[str, str | None]] = field(default_factory=list)       # (number, label)
    postals: list[dict] = field(default_factory=list)                         # contactfields.POSTAL_PARTS + label
    urls: list[tuple[str, str | None]] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    photo: tuple[str, bytes] | None = None  # (mime type as the card names it, bytes) – not checked here
    # the card has a PHOTO line, readable here or not (an address, too large); says nothing about the contact
    photo_named: bool = field(default=False, compare=False)
    extra: list[str] = field(default_factory=list)                            # unknown lines, unfolded
    group: bool = False                     # a list of other cards, not a person

    @property
    def shown(self) -> str:
        return self.name or cf.composed(self.given, self.family, self.organization) or \
            (self.emails[0][0] if self.emails else "") or (self.phones[0][0] if self.phones else "")

    def empty(self) -> bool:
        return not (self.shown or self.postals)


# ------------------------------------------------------------------- reading
def decode(raw: bytes) -> str:
    """The text of a file: UTF-8 or UTF-16 where it says so or is valid, else the
    Windows encoding older programs write."""
    if raw[:3] == b"\xef\xbb\xbf":
        return raw[3:].decode("utf-8", "replace")
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def _unfold(text: str) -> list[str]:
    """Logical lines: folded lines put together (a following line that begins with a
    space or tab), and the soft line breaks of quoted-printable values (2.1)."""
    # parts collected per logical line and joined once: appending to a growing
    # string was quadratic for long folded lines (SR6 D6-06). Whether a line is
    # quoted-printable is looked up once, where it begins; empty lines take no room.
    out: list[list[str]] = []
    soft = qp = False
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if soft and out:
            out[-1].append(line)
        elif line[:1] in (" ", "\t") and out:
            out[-1].append(line[1:])
        elif line:
            out.append([line])
            qp = "QUOTED-PRINTABLE" in line[:MAX_HEAD].split(":", 1)[0].upper()
        else:
            soft = False
            continue
        soft = qp and line.endswith("=")
        if soft:
            out[-1][-1] = out[-1][-1][:-1]
    return ["".join(parts) for parts in out]


def _split_head(line: str) -> tuple[str, str] | None:
    """"name;params" and "value", cut at the first colon outside quotes. A line whose
    part before the colon is longer than any real one is no property."""
    cut = line.find(":")
    if cut < 0 or cut > MAX_HEAD:
        return None
    if '"' in line[:cut]:
        quoted, cut = False, -1
        for i, ch in enumerate(line[:MAX_HEAD + 1]):
            if ch == '"':
                quoted = not quoted
            elif ch == ":" and not quoted:
                cut = i
                break
        if cut < 0:
            return None
    return line[:cut], line[cut + 1:]


def _params(text: str) -> dict:
    """{"type": [lower-case types], "encoding": …, "charset": …, other names: value}."""
    out: dict = {"type": []}
    for part in re.findall(r'(?:[^;"]|"[^"]*")+', text):
        name, sep, value = part.partition("=")
        name, value = name.strip().lower(), value.strip().strip('"')
        if not sep:                                   # 2.1: "TEL;WORK;VOICE"
            if name in ("quoted-printable", "base64", "b"):
                out["encoding"] = name
            else:
                out["type"].append(name)
        elif name == "type":
            out["type"] += [t.strip().strip('"').lower() for t in value.split(",") if t.strip()]
        else:
            out[name] = value
    return out


def _unescape(v: str) -> str:
    return re.sub(r"\\([nN,;:\\])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), v)


def _text(params: dict, value: str) -> str:
    if params.get("encoding", "").lower() == "quoted-printable":
        data = quopri.decodestring(value.encode("latin-1", "replace"))
        charset = params.get("charset", "")
        try:
            value = data.decode(charset) if charset else data.decode("utf-8")
        except (UnicodeError, LookupError):
            value = data.decode("cp1252", "replace")
    return value


def _one(params: dict, value: str) -> str:
    return _unescape(_text(params, value)).replace("\r\n", "\n").replace("\r", "\n").strip()


def _parts(params: dict, value: str, sep: str = ";") -> list[str]:
    """The fields of a structured value (N, ADR, ORG): cut at ``;`` that is not escaped –
    or, with ``sep``, the entries of a list cut at ``,``."""
    fields, start, text = [], 0, _text(params, value)
    i = text.find(sep)
    while i >= 0:
        back = 0                        # an even number of backslashes before it: the semicolon separates
        while i - back > start and text[i - back - 1] == "\\":
            back += 1
        if back % 2 == 0:
            fields.append(text[start:i])
            start = i + 1
        i = text.find(sep, i + 1)
    fields.append(text[start:])
    return [" ".join(_unescape(f).replace("\n", ", ").split()) for f in fields]


def _apple(label: str) -> str:
    """"_$!<Home>!$_" → "Home"."""
    m = re.fullmatch(r"_\$!<(.*)>!\$_", label.strip())
    return m.group(1) if m else label.strip()


def _label(params: dict, own: str | None = None) -> str | None:
    """The label of a number or address: the one a program wrote next to it, else from
    the types ("cell" before "fax" before "work"/"home")."""
    if own:
        text = _apple(own)
        if text.lower() in _NO_LABEL:
            return None
        return (_TYPE_LABELS.get(text.lower()) or text)[:64] or None
    types = [t for t in params["type"] if t not in _NO_LABEL]
    for wanted in ("cell", "mobile", "iphone"):
        if wanted in types:
            return "mobil"
    if "fax" in types:
        return "Fax privat" if "home" in types else "Fax"
    for t in types:
        if t in _TYPE_LABELS:
            return _TYPE_LABELS[t]
    if not types:
        return None
    return (types[0][2:] if types[0].startswith("x-") else types[0])[:64] or None


def _birthday(params: dict, value: str) -> str:
    text = _one(params, value).split("T")[0].strip()
    m = re.fullmatch(r"(\d{4})-?(\d{2})-?(\d{2})", text)
    # no year: 4.0 writes "--0517", one family of programs a year that stands for "none"
    if m and (m.group(1) == params.get("x-apple-omit-year") or m.group(1) in ("1604", "0000", "0001")):
        text = f"--{m.group(2)}-{m.group(3)}"
    return cf.birthday(text) or ""


def _photo(params: dict, value: str) -> tuple[str, bytes] | None:
    data, kind = value.strip(), ""
    if data[:5].lower() == "data:":                           # 4.0: data:image/jpeg;base64,…
        head, _, data = data[5:].partition(",")
        if "base64" not in head.lower():
            return None
        kind = head.split(";")[0].strip().lower()
    elif params.get("encoding", "").lower() not in ("b", "base64") or params.get("value", "").lower() == "uri":
        return None                                           # an address somewhere else: the app fetches nothing
    else:
        kind = next((t for t in params["type"] if t in ("jpeg", "jpg", "png", "gif", "webp", "heic")), "")
        kind = params.get("mediatype", "") or (f"image/{kind}" if kind else "")
    if len(data) > MAX_PHOTO * 4 // 3 + 16:
        return None
    try:
        raw = base64.b64decode(re.sub(r"\s+", "", data), validate=False)
    except (binascii.Error, ValueError):
        return None
    return (kind, raw) if raw and len(raw) <= MAX_PHOTO else None


def parse(text: str | bytes) -> list[Card]:
    """All cards of a file. Raises ValueError when it is no vCard file or too large."""
    if isinstance(text, bytes):
        text = decode(text)
    if "BEGIN:VCARD" not in text.upper():
        raise ValueError("Keine vCard-Datei (.vcf)")
    cards: list[Card] = []
    addresses = 0
    card: Card | None = None
    props: list[tuple[str, str, dict, str, str]] = []         # (group, name, params, value, raw line)
    for line in _unfold(text):
        cut = _split_head(line)
        if cut is None:
            continue
        head, value = cut
        name, _, rest = head.partition(";")
        group, _, name = name.rpartition(".")
        name = name.strip().upper()
        if name == "BEGIN" and value.strip().upper() == "VCARD":
            card, props = Card(), []
        elif card is None:
            continue
        elif name == "END":
            _fill(card, props)
            if not card.empty():
                cards.append(card)
                addresses += len(card.emails)
                if len(cards) > MAX_CARDS:
                    raise ValueError("Zu viele Kontakte in der Datei (höchstens 10 000)")
                if addresses > MAX_FILE_ADDRESSES:       # addresses, not cards, make pages long (SR5 D5-03)
                    raise ValueError(TOO_MANY_ADDRESSES)
            card = None
        elif len(props) < MAX_LINES_PER_CARD:
            props.append((group.lower(), name, _params(rest), value, line))
    return cards


def _fill(card: Card, props: list) -> None:
    labels = {g: _one(p, v) for g, n, p, v, _ in props if n == "X-ABLABEL" and g}
    taken = {g for g, n, _, _, _ in props if g and n in _TAKEN}
    extra = 0
    for group, name, params, value, raw in props:
        own = labels.get(group) if group else None
        if name == "FN":
            card.name = card.name or cf.clean(_one(params, value), 256) or ""
        elif name == "N":
            parts = (_parts(params, value) + [""] * 5)[:5]
            card.family, card.given, middle, card.prefix, card.suffix = (p[:128] for p in parts)
            if middle:
                card.given = f"{card.given} {middle}".strip()[:128]
        elif name == "NICKNAME":
            card.nickname = cf.clean(_one(params, value), 128) or ""
        elif name == "ORG":
            card.organization = cf.clean(_parts(params, value)[0], 256) or ""
        elif name == "TITLE":
            card.job_title = cf.clean(_one(params, value), 128) or ""
        elif name == "EMAIL":
            address = _one(params, value)
            address = address[7:] if address.lower().startswith("mailto:") else address
            if address:
                if len(card.emails) >= MAX_CARD_ADDRESSES:
                    raise ValueError(TOO_MANY_ADDRESSES)
                card.emails.append((address, _label(params, own)))
        elif name == "TEL":
            number = _one(params, value)
            number = number[4:] if number.lower().startswith("tel:") else number
            if number and len(card.phones) < cf.MAX_PHONES:
                card.phones.append((number, _label(params, own)))
        elif name == "ADR":
            parts = (_parts(params, value) + [""] * 7)[:7]
            box, extended, street, city, region, code, country = parts
            found = {"street": street, "extended": ", ".join(p for p in (box, extended) if p), "postal_code": code,
                     "city": city, "region": region, "country": country}
            found = {k: cf.clean(v, cf.POSTAL_PARTS[k]) for k, v in found.items()}
            if not cf.postal_empty(found) and len(card.postals) < cf.MAX_POSTALS:
                card.postals.append({**found, "label": _label(params, own)})
        elif name == "URL":
            address = _one(params, value)
            if address and len(card.urls) < cf.MAX_URLS:
                card.urls.append((address, _label(params, own)))
        elif name == "BDAY":
            card.birthday = card.birthday or _birthday(params, value)
        elif name == "NOTE":
            note = _one(params, value)
            card.notes = (f"{card.notes}\n{note}" if card.notes else note)[:MAX_NOTE]
        elif name == "CATEGORIES":
            card.categories += [c for c in (cf.clean(x, 64) for x in _parts(params, value, ",")) if c][:50]
        elif name == "PHOTO":
            card.photo = card.photo or _photo(params, value)
            card.photo_named = True
        elif name == "UID":
            card.uid = (cf.clean(_one(params, value), 255) or "")
        elif name in ("KIND", "X-ADDRESSBOOKSERVER-KIND"):
            card.group = _one(params, value).lower() == "group"
        elif (name not in _KNOWN or (name == "X-ABLABEL" and group)) and group not in taken \
                and extra + len(raw) <= MAX_EXTRA:
            # what belongs to a line the app took over (its label, the format of an address) goes with
            # it: written out again it could land at another line. The rest stays as it came
            card.extra.append(raw)
            extra += len(raw)
    if card.name == "" and not (card.given or card.family):
        card.name = card.organization


# ------------------------------------------------------------------- writing
def _escape(v: str) -> str:
    # every kind of line break as \n: a bare CR would start a new line (and card) on import (SR4 D4-06)
    v = v.replace("\r\n", "\n").replace("\r", "\n")
    return v.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def _fold(line: str) -> str:
    """Lines of at most 75 bytes, continued with a space (never inside a character)."""
    data = line.encode("utf-8")
    if len(data) <= 75:
        return line
    out, start, limit = [], 0, 75
    while start < len(data):
        end = min(start + limit, len(data))
        while end < len(data) and (data[end] & 0xC0) == 0x80:
            end -= 1
        out.append(data[start:end].decode("utf-8"))
        start, limit = end, 74
    return "\r\n ".join(out)


def _safe_extra(line: str) -> bool:
    """A kept line goes out again only if it cannot end the card or start another one."""
    cut = _split_head(line)
    if cut is None or "\n" in line or "\r" in line or line[:1].isspace():
        return False
    name = cut[0].split(";")[0].rpartition(".")[2].strip().upper()
    return bool(re.fullmatch(r"[A-Z0-9-]+", name)) and (name not in _KNOWN or name == "X-ABLABEL")


def dump(cards: list[Card], *, photos: bool = True) -> str:
    out: list[str] = []
    for c in cards:
        lines = ["BEGIN:VCARD", "VERSION:3.0", "PRODID:-//mail-analyzer//address book//EN"]
        if c.uid:
            lines.append(f"UID:{_escape(c.uid)}")
        if c.group:
            lines.append("X-ADDRESSBOOKSERVER-KIND:group")
        lines.append(f"FN:{_escape(c.shown)}")
        lines.append("N:" + ";".join(_escape(x) for x in (c.family, c.given, "", c.prefix, c.suffix)))
        if c.nickname:
            lines.append(f"NICKNAME:{_escape(c.nickname)}")
        if c.organization:
            lines.append(f"ORG:{_escape(c.organization)}")
        if c.job_title:
            lines.append(f"TITLE:{_escape(c.job_title)}")
        # own groups count on from the ones in the kept lines
        item = max([int(n) for x in c.extra for n in re.findall(r"^item(\d{1,6})\.", x, re.I)], default=0)

        def labelled(prop: str, value: str, label: str | None, base: str = "") -> None:
            nonlocal item
            known = _LABEL_TYPES.get((label or "").lower())
            types = ",".join(t for t in (base, known) if t)
            if label and not known:               # an own word: written next to the line, as phones understand it
                item += 1
                lines.append(f"item{item}.{prop}{';TYPE=' + types if types else ''}:{value}")
                lines.append(f"item{item}.X-ABLabel:{_escape(label)}")
            else:
                lines.append(f"{prop}{';TYPE=' + types if types else ''}:{value}")
        for address, label in c.emails:
            labelled("EMAIL", _escape(address), label, "INTERNET")
        for number, label in c.phones:
            if (label or "").lower() == "fax privat":
                lines.append(f"TEL;TYPE=HOME,FAX:{_escape(number)}")
            else:
                labelled("TEL", _escape(number), label)
        for p in c.postals:
            value = ";".join(_escape(p.get(k) or "") for k in ("", "extended", "street", "city", "region", "postal_code", "country"))
            labelled("ADR", value, p.get("label"))
        for address, label in c.urls:
            labelled("URL", _escape(address), label)
        parts = cf.birthday_parts(c.birthday)
        if parts:
            year, month, day = parts
            lines.append(f"BDAY:{year:04d}-{month:02d}-{day:02d}" if year
                         else f"BDAY;X-APPLE-OMIT-YEAR=1604:1604-{month:02d}-{day:02d}")
        if c.notes:
            lines.append(f"NOTE:{_escape(c.notes)}")
        if c.categories:
            lines.append("CATEGORIES:" + ",".join(_escape(x) for x in c.categories))
        if photos and c.photo:
            kind = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}.get(c.photo[0], "JPEG")
            lines.append(f"PHOTO;ENCODING=b;TYPE={kind}:" + base64.b64encode(c.photo[1]).decode("ascii"))
        kept = [x for x in c.extra if _safe_extra(x)]
        # a kept quoted-printable line goes out in one piece: folded, its "=" would read as a soft break
        out += [_fold(x) for x in lines] + [x if "QUOTED-PRINTABLE" in x[:MAX_HEAD].upper() else _fold(x) for x in kept]
        out.append("END:VCARD")
    return "\r\n".join(out) + ("\r\n" if out else "")
