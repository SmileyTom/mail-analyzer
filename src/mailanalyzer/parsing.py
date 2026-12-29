"""Parsing helpers for raw RFC 5322 messages.

Mail in the wild is often malformed – and for an analysis tool the
malformed ones are the interesting ones. Every function here therefore
degrades gracefully instead of raising.
"""

from __future__ import annotations

import base64
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email import message_from_bytes, policy
from email.errors import MessageDefect
from email.parser import BytesParser
from email.header import decode_header, make_header
from email.message import EmailMessage, Message
from email.utils import getaddresses, parsedate_to_datetime

_WS = re.compile(r"\s+")
# Tags without "<" inside: a run of "<" is given up at the next one, so the time stays
# linear in the size of the text (SR8 B8-17; "<[^>]+>" needed quadratic time).
_TAG = re.compile(r"<[^<>]+>")


def strip_tags(value: str, repl: str = " ") -> str:
    """HTML without its tags. Linear in the size of the input."""
    return _TAG.sub(repl, value)


def drop_elements(value: str, names: tuple[str, ...], repl: str = " ") -> str:
    """HTML without the named elements and what they contain (style, script …).

    Linear in the size of the input: an element that is never closed is searched
    for its end once, not once for every time it is opened."""
    opener = re.compile(r"<(%s)\b[^<>]*>" % "|".join(names), re.I)
    closers = {n: re.compile(r"</%s\s*>" % n, re.I) for n in names}
    out: list[str] = []
    pos = scan = 0
    unclosed: set[str] = set()
    while len(unclosed) < len(names):
        m = opener.search(value, scan)
        if m is None:
            break
        name = m.group(1).lower()
        end = None if name in unclosed else closers[name].search(value, m.end())
        if end is None:
            unclosed.add(name)
            scan = m.end()
            continue
        out += (value[pos:m.start()], repl)
        pos = scan = end.end()
    out.append(value[pos:])
    return "".join(out)


def _decode(value: object) -> str:
    if value is None:
        return ""
    try:
        return str(make_header(decode_header(str(value))))
    except Exception:
        return str(value)


MAX_DEPTH = 100     # MIME levels shown and analysed; real mail rarely has more than 5


class TooDeep(MessageDefect):
    """The MIME structure is nested deeper than we (or Python) follow."""


class TooManyParts(MessageDefect):
    """More boundary lines than MAX_PARTS: the rest was left out."""


MAX_PARTS = 2000    # boundary lines parsed; Python's parser needs ~0.2 ms per part (200,000 parts: minutes)
_BOUNDARY_LINE = re.compile(rb"\n--")


def _cap_parts(raw: bytes) -> tuple[bytes, bool]:
    """``raw`` up to the MAX_PARTS-th boundary line (a cheap count: every line
    starting with ``--``)."""
    if raw.count(b"\n--") <= MAX_PARTS:
        return raw, False
    for i, m in enumerate(_BOUNDARY_LINE.finditer(raw), 1):
        if i > MAX_PARTS:
            return raw[:m.start()], True
    return raw, False


class HeaderTooLong(MessageDefect):
    """A header field longer than HEADER_MAX: read up to there."""


# One header field as it is read, unfolded. Python's parser and the address functions need
# time that grows with the square of the length for some input (a To of 20,000 quotation
# marks: seconds, 100,000: minutes, with the whole process standing still – B8-12, B8-13).
# 10,000 characters hold about 300 recipients; the original file keeps every byte.
HEADER_MAX = 10_000


def _cap_headers(raw: bytes) -> tuple[bytes, bool]:
    """``raw`` with every header field cut after HEADER_MAX bytes – first cut, then parse."""
    m = _HEADER_END.search(raw)
    end = len(raw) if m is None else m.start()
    if end <= HEADER_MAX:
        return raw, False
    out, size, cut = [], 0, False
    for line in raw[:end].splitlines(keepends=True):
        if line[:1] not in (b" ", b"\t"):
            size = 0                                    # a new field
        room = HEADER_MAX - size
        if len(line) > room:
            cut = True
            text = line.rstrip(b"\r\n")
            kept = text[:max(room, 0)]
            if not kept.strip():                        # nothing left of this line: an empty one
                continue                                # would end the header section
            line = kept + line[len(text):]
        size += len(line)
        out.append(line)
    return b"".join(out) + raw[end:], cut


def _parse(raw: bytes) -> Message:
    raw, long_header = _cap_headers(raw)
    raw, capped = _cap_parts(raw)
    msg = _parse_all(raw)
    if capped:
        msg.defects.append(TooManyParts(f"more than {MAX_PARTS} MIME parts"))
    if long_header:
        msg.defects.append(HeaderTooLong(f"a header field longer than {HEADER_MAX} bytes"))
    return msg


def _parse_all(raw: bytes) -> Message:
    # policy.default gives us nice header objects but can raise on garbage;
    # compat32 almost never raises.
    try:
        return message_from_bytes(raw, policy=policy.default)
    except RecursionError:
        return _flat(raw)
    except Exception:
        try:
            return message_from_bytes(raw, policy=policy.compat32)
        except RecursionError:
            return _flat(raw)


def _flat(raw: bytes) -> Message:
    """Python's parser recurses per MIME level and gives up at about 1,000 –
    a trick to make a mail unreadable. Keep the headers and show the rest as
    plain text, so the mail can still be read and analysed."""
    msg = BytesParser(policy=policy.compat32).parsebytes(raw, headersonly=True)
    end = raw.find(b"\r\n\r\n")
    body = raw[end + 4:] if end >= 0 else raw[raw.find(b"\n\n") + 2:] if b"\n\n" in raw else b""
    for name in ("Content-Type", "Content-Transfer-Encoding", "Content-Disposition"):
        del msg[name]
    msg["Content-Type"] = "text/plain; charset=utf-8"
    msg.set_payload(body.decode("utf-8", errors="replace"))
    msg.defects.append(TooDeep("MIME structure nested too deeply"))
    return msg


def _header(msg: Message, name: str) -> str:
    try:
        value = msg.get(name)
    except Exception:
        value = None
    if value is None:
        return ""
    return _WS.sub(" ", _decode(value)).strip()


_ENCODED_WORD = re.compile(r"=\?[^?\s]+\?[qQbB]\?[^?\s]*\?=")
_ADDR_SPEC = re.compile(r"^[^\s@<>\"(),;:\[\]\\]+@[^\s@<>\"(),;:\[\]\\]+$")
_ADDR_TOKEN = re.compile(r"[^\s@<>\"(),;:\[\]\\]+@[^\s@<>\"(),;:\[\]\\]+")
_ADDR_RUN = re.compile(r"[^\s<>\"(),;:\[\]\\]+")


def _addr_tokens(text: str) -> list[str]:
    """What ``_ADDR_TOKEN.findall`` finds, in time that grows with the length: the expression
    alone tries every start in a long word without an @ and reads to its end each time (B8-12)."""
    out = []
    for run in _ADDR_RUN.findall(text):
        if "@" in run:
            out.extend(_ADDR_TOKEN.findall(run))
    return out


@dataclass
class FromInfo:
    name: str = ""          # display name, decoded
    addr: str = ""          # the address a mail server would use (lower case)
    problem: str = ""       # why the header is not clear-cut ("" = fine)

    @property
    def incomplete(self) -> bool:
        """No complete address at all – nothing to check, but no second sender either."""
        return self.problem in (NO_SENDER, NO_DOMAIN)


NO_SENDER = "kein Absender"
NO_DOMAIN = "keine vollständige Absenderadresse (ohne Domain)"


def parse_from(value: str | None) -> FromInfo:
    """Read a From header value the way receiving servers do – once, for
    display, DMARC, indicators and BIMI alike.

    The raw value is parsed *before* RFC 2047 decoding: an encoded word can
    only be a display name, never an address. Decoding first would turn
    ``=?utf-8?q?service=40bank.example?= attacker@evil.example`` into a
    "sender" at bank.example while DMARC checks evil.example.
    """
    raw = (value or "").strip()
    if not raw:
        return FromInfo(problem=NO_SENDER)
    pairs = getaddresses([raw])
    addrs = [(n, a) for n, a in pairs if a]
    if len(addrs) == 1 and _ADDR_SPEC.match(addrs[0][1]) and "=?" not in addrs[0][1]:
        name, addr = addrs[0]
        info = FromInfo(name=decode_header_value(name), addr=addr.lower())
    else:
        # not a clean single address: take the one real address token outside encoded words
        plain = _ENCODED_WORD.sub(" ", raw)
        tokens = [t.strip("<>") for t in _addr_tokens(plain)]
        if not tokens:      # "root", "Max Mustermann": nothing to check, but no second sender either (K40)
            return FromInfo(name=decode_header_value(raw)[:500], addr="", problem=NO_DOMAIN)
        if len({t.lower() for t in tokens}) != 1:
            return FromInfo(name=decode_header_value(raw)[:500], addr="",
                            problem=f"{len(tokens)} Adressen in der Absenderzeile")
        addr = tokens[0]
        rest = raw.replace(f"<{addr}>", " ").replace(addr, " ")
        info = FromInfo(name=decode_header_value(rest).strip(' "'), addr=addr.lower(),
                        problem="Absenderzeile nicht nach Standard aufgebaut")
    # an encoded word that decodes to an address pretends to be the sender
    def addrs_in(text: str) -> set[str]:
        return {t.lower().strip("<>") for t in _addr_tokens(text)}
    hidden = addrs_in(decode_header_value(raw)) - addrs_in(_ENCODED_WORD.sub(" ", raw))
    if hidden - {info.addr}:
        info.problem = "Absenderzeile enthält eine kodierte zweite Adresse"
    return info


def raw_from(raw: bytes) -> str:
    """The first From header, unfolded but not decoded."""
    return next((v for n, v in raw_headers(raw) if n.lower() == "from"), "")


def _parse_date(value: str) -> datetime | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
    except Exception:
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        year = dt.astimezone(timezone.utc).year
    except (OverflowError, ValueError):
        return None
    # A Date header is whatever the sender wrote. Far outside this range it cannot be
    # shown in local time, nor read back from every database (SR8 B8-11): no date then.
    return dt if _YEARS[0] <= year <= _YEARS[1] else None


_YEARS = (1970, 2100)


@dataclass
class Summary:
    subject: str = ""
    from_name: str = ""
    from_addr: str = ""
    to_addrs: str = ""
    message_id: str = ""
    date: datetime | None = None
    has_attachments: bool = False
    attachment_names: str = ""
    snippet: str = ""


def clean_text(value: str) -> str:
    """Remove NUL bytes – Postgres text columns cannot store them."""
    return value.replace("\x00", "") if value and "\x00" in value else value


def attachment_names(parts: list) -> str:
    """The file names of the attachments, one per line."""
    names = (_WS.sub(" ", clean_text(p.filename)).strip()[:300] for p in parts
             if p.is_attachment and p.filename and not is_signature_part(p))
    # macOS writes "ü" as two characters
    return "\n".join(unicodedata.normalize("NFC", n) for n in names if n)[:4000]


def summarize(raw: bytes) -> Summary:
    msg = _parse(raw)
    s = Summary()
    s.subject = _header(msg, "Subject")[:2000]
    sender = parse_from(raw_from(raw))
    s.from_name, s.from_addr = sender.name[:500], sender.addr[:500]
    tos = getaddresses([_header(msg, "To"), _header(msg, "Cc")])
    s.to_addrs = ", ".join(a for _, a in tos if a)[:4000]
    s.message_id = _header(msg, "Message-ID")[:990]
    s.date = _parse_date(_header(msg, "Date"))
    parts = mime_parts(msg, raw)
    s.has_attachments = any(p.is_attachment and not is_signature_part(p) for p in parts)
    s.attachment_names = attachment_names(parts)
    text = next((p for p in parts if p.content_type == "text/plain" and not p.is_attachment), None)
    if text is not None:
        s.snippet = _WS.sub(" ", text.text())[:300]
    else:
        html = next((p for p in parts if p.content_type == "text/html" and not p.is_attachment), None)
        if html is not None:
            s.snippet = _WS.sub(" ", strip_tags(html.text()))[:300]
    for name in ("subject", "from_name", "from_addr", "to_addrs", "message_id", "snippet"):
        setattr(s, name, clean_text(getattr(s, name)))
    return s


_EOL = rb"(?:\r\n|\r(?!\n)|\n)"
_HEADER_END = re.compile(_EOL + _EOL)


def header_block(raw: bytes) -> bytes:
    """The header part of a message: up to the first empty line, whatever the
    line ends are (CRLF, LF, CR, or mixed – mail parsers accept all of them)."""
    m = _HEADER_END.search(raw)
    return raw if m is None else raw[: m.start()]


def parsed_header_text(raw: bytes) -> str:
    """The header section as the mail parser reads it, rebuilt from the parsed
    fields. Ends where the parser starts the body – also without an empty line
    or with a separator line of blanks, NUL or form feed (SR4 B4-08)."""
    from email.parser import BytesParser
    from email.policy import compat32
    msg = BytesParser(policy=compat32).parsebytes(header_block(raw), headersonly=True)
    lines = []
    for name, value in msg.raw_items():
        value = value.encode("ascii", "surrogateescape").decode("utf-8", "replace") \
            if isinstance(value, str) else str(value)
        lines.append(f"{name}: {value.lstrip(' ')}".replace("\r\n", "\n").replace("\r", "\n").rstrip("\n"))
    return "\n".join(lines)


def has_body(raw: bytes) -> bool:
    """False for a header block alone (e.g. "internet headers" pasted from Outlook)."""
    m = _HEADER_END.search(raw)
    return bool(m and raw[m.end():].strip())


def raw_headers(raw: bytes) -> list[tuple[str, str]]:
    """All header fields in original order, unfolded but not decoded.

    The raw form matters for analysis (encoded words, odd folding,
    duplicates), so it is shown as-is next to a decoded value.
    """
    # the fields the mail parser reads – the same header section as
    # parsed_header_text, so a line the parser takes as body text never shows
    # up as a header (SR5 B5-07)
    from email.parser import BytesParser
    from email.policy import compat32
    msg = BytesParser(policy=compat32).parsebytes(header_block(raw), headersonly=True)
    fields: list[tuple[str, str]] = []
    for name, value in msg.raw_items():
        value = value.encode("ascii", "surrogateescape").decode("utf-8", "replace") \
            if isinstance(value, str) else str(value)
        # no reader of these values gets more than the mail parser itself (HEADER_MAX)
        fields.append((name.strip(), _FOLD.sub(" ", value[:HEADER_MAX]).strip()))
    return fields


_FOLD = re.compile(r"(?:[ \t]*(?:\r\n|\r|\n)[ \t]*)+")


def decode_header_value(value: str) -> str:
    return _WS.sub(" ", _decode(value)).strip()


@dataclass
class Part:
    path: str
    content_type: str
    filename: str | None
    disposition: str | None
    charset: str | None
    content_id: str | None
    size: int
    is_attachment: bool
    _msg: Message = field(repr=False)
    children: list["Part"] = field(default_factory=list)
    too_deep: bool = False      # (root only) parts below MAX_DEPTH were left out
    too_many: bool = False      # (root only) parts after MAX_PARTS were left out

    def payload(self) -> bytes:
        try:
            data = self._msg.get_payload(decode=True)
        except Exception:
            data = None
        return data or b""

    def text(self) -> str:
        data = self.payload()
        for cs in (self.charset, "utf-8", "latin-1"):
            if not cs:
                continue
            try:
                return data.decode(cs)
            except (LookupError, ValueError):      # ValueError: UnicodeError (codec "undefined"), a NUL in the name
                continue
        return data.decode("utf-8", errors="replace")


def _build_part(msg: Message, path: str, depth: int = 0, root: Part | None = None) -> Part:
    ctype = (msg.get_content_type() or "application/octet-stream").lower()
    try:
        filename = msg.get_filename()
    except Exception:
        filename = None
    try:
        disposition = msg.get_content_disposition()
    except Exception:
        disposition = None
    cid = (msg.get("Content-ID") or "").strip().strip("<>") or None
    payload_size = 0
    if not msg.is_multipart():
        try:
            payload_size = len(msg.get_payload(decode=True) or b"")
        except Exception:
            payload_size = 0
    is_attachment = disposition == "attachment" or (
        bool(filename) and not ctype.startswith("multipart/") and disposition != "inline"
    )
    part = Part(
        path=path,
        content_type=ctype,
        filename=_decode(filename) if filename else None,
        disposition=disposition,
        charset=msg.get_content_charset(),
        content_id=cid,
        size=payload_size,
        is_attachment=is_attachment,
        _msg=msg,
    )
    root = root or part
    if any(isinstance(d, TooDeep) for d in getattr(msg, "defects", ())):
        root.too_deep = True
    if any(isinstance(d, TooManyParts) for d in getattr(msg, "defects", ())):
        root.too_many = True
    if msg.is_multipart():
        payload = msg.get_payload()
        if isinstance(payload, list):
            if depth >= MAX_DEPTH:
                root.too_deep = True
                return part
            for i, child in enumerate(payload, 1):
                part.children.append(_build_part(child, f"{path}.{i}" if path else str(i), depth + 1, root))
    return part


def mime_tree(msg_or_raw: Message | bytes, raw: bytes | None = None) -> Part:
    """Part tree; ``raw`` (when a parsed message is given) allows the plain text
    fallback for a structure deeper than MAX_DEPTH."""
    if isinstance(msg_or_raw, bytes):
        raw, msg = msg_or_raw, _parse(msg_or_raw)
    else:
        msg = msg_or_raw
    tree = _build_part(msg, "")
    if tree.too_deep and raw is not None and tree.children:
        tree = _build_part(_flat(raw), "")
    return tree


# the signature of a signed mail (PGP/MIME, S/MIME): shown in the "Encryption" tab,
# not listed as an attachment (SR7 D1)
SIGNATURE_TYPES = {"application/pgp-signature", "application/pkcs7-signature",
                   "application/x-pkcs7-signature"}


def is_signature_part(p) -> bool:
    return p.content_type in SIGNATURE_TYPES


def mime_parts(msg_or_raw: Message | bytes, raw: bytes | None = None) -> list[Part]:
    """Flattened list of leaf parts (depth-first)."""
    out: list[Part] = []

    def walk(p: Part) -> None:
        if p.children:
            for c in p.children:
                walk(c)
        elif not p.content_type.startswith("multipart/"):
            out.append(p)

    tree = mime_tree(msg_or_raw, raw)
    walk(tree)
    if tree.too_many and out:
        out[0].too_many = True        # the root's note travels with the first leaf
    return out


@dataclass
class Body:
    html: str | None
    text: str | None
    inline_images: dict[str, str]  # content-id -> data: URI
    attachments: list[Part]


def extract_body(raw: bytes) -> Body:
    parts = mime_parts(raw)
    html = next((p for p in parts if p.content_type == "text/html" and not p.is_attachment), None)
    text = next((p for p in parts if p.content_type == "text/plain" and not p.is_attachment), None)
    inline: dict[str, str] = {}
    for p in parts:
        if p.content_id and p.content_type.startswith("image/") and p.size <= 5_000_000:
            b64 = base64.b64encode(p.payload()).decode("ascii")
            inline[p.content_id] = f"data:{p.content_type};base64,{b64}"
    return Body(
        html=html.text() if html else None,
        text=text.text() if text else None,
        inline_images=inline,
        attachments=[p for p in parts if p.is_attachment and not is_signature_part(p)],
    )


def as_email_message(raw: bytes) -> EmailMessage | Message:
    return _parse(raw)


def body_text(raw: bytes, limit: int = 100_000) -> str:
    """Plain text of the message body for full-text search."""
    try:
        body = extract_body(raw)
    except Exception:
        return ""
    if body.text:
        text = body.text
    elif body.html:
        text = strip_tags(drop_elements(body.html, ("style", "script")))
        import html as _html
        text = _html.unescape(text)
    else:
        text = ""
    return clean_text(_WS.sub(" ", text).strip()[:limit])
