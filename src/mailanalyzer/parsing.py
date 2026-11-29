"""Parsing helpers for raw RFC 5322 messages.

Mail in the wild is often malformed – and for an analysis tool the
malformed ones are the interesting ones. Every function here therefore
degrades gracefully instead of raising.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email import message_from_bytes, policy
from email.header import decode_header, make_header
from email.message import EmailMessage, Message
from email.utils import getaddresses, parseaddr, parsedate_to_datetime

_WS = re.compile(r"\s+")


def _decode(value: object) -> str:
    if value is None:
        return ""
    try:
        return str(make_header(decode_header(str(value))))
    except Exception:
        return str(value)


def _parse(raw: bytes) -> Message:
    # policy.default gives us nice header objects but can raise on garbage;
    # compat32 almost never raises.
    try:
        return message_from_bytes(raw, policy=policy.default)
    except Exception:
        return message_from_bytes(raw, policy=policy.compat32)


def _header(msg: Message, name: str) -> str:
    try:
        value = msg.get(name)
    except Exception:
        value = None
    if value is None:
        return ""
    return _WS.sub(" ", _decode(value)).strip()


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
    return dt


@dataclass
class Summary:
    subject: str = ""
    from_name: str = ""
    from_addr: str = ""
    to_addrs: str = ""
    message_id: str = ""
    date: datetime | None = None
    has_attachments: bool = False
    snippet: str = ""


def clean_text(value: str) -> str:
    """Remove NUL bytes – Postgres text columns cannot store them."""
    return value.replace("\x00", "") if value and "\x00" in value else value


def summarize(raw: bytes) -> Summary:
    msg = _parse(raw)
    s = Summary()
    s.subject = _header(msg, "Subject")[:2000]
    name, addr = parseaddr(_header(msg, "From"))
    s.from_name, s.from_addr = name[:500], addr.lower()[:500]
    tos = getaddresses([_header(msg, "To"), _header(msg, "Cc")])
    s.to_addrs = ", ".join(a for _, a in tos if a)[:4000]
    s.message_id = _header(msg, "Message-ID")[:990]
    s.date = _parse_date(_header(msg, "Date"))
    parts = mime_parts(msg)
    s.has_attachments = any(p.is_attachment for p in parts)
    text = next((p for p in parts if p.content_type == "text/plain" and not p.is_attachment), None)
    if text is not None:
        s.snippet = _WS.sub(" ", text.text())[:300]
    else:
        html = next((p for p in parts if p.content_type == "text/html" and not p.is_attachment), None)
        if html is not None:
            s.snippet = _WS.sub(" ", re.sub(r"<[^>]+>", " ", html.text()))[:300]
    for name in ("subject", "from_name", "from_addr", "to_addrs", "message_id", "snippet"):
        setattr(s, name, clean_text(getattr(s, name)))
    return s


def raw_headers(raw: bytes) -> list[tuple[str, str]]:
    """All header fields in original order, unfolded but not decoded.

    The raw form matters for analysis (encoded words, odd folding,
    duplicates), so it is shown as-is next to a decoded value.
    """
    m = re.search(rb"\r?\n\r?\n", raw)
    head = raw if m is None else raw[: m.start()]
    text = head.decode("utf-8", errors="replace")
    fields: list[tuple[str, str]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        if line[:1] in (" ", "\t") and fields:
            name, value = fields[-1]
            fields[-1] = (name, value + " " + line.strip())
        elif ":" in line:
            name, value = line.split(":", 1)
            fields.append((name.strip(), value.strip()))
        else:
            fields.append(("(malformed)", line))
    return fields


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
            except (LookupError, UnicodeDecodeError):
                continue
        return data.decode("utf-8", errors="replace")


def _build_part(msg: Message, path: str) -> Part:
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
    if msg.is_multipart():
        payload = msg.get_payload()
        if isinstance(payload, list):
            for i, child in enumerate(payload, 1):
                part.children.append(_build_part(child, f"{path}.{i}" if path else str(i)))
    return part


def mime_tree(msg_or_raw: Message | bytes) -> Part:
    msg = _parse(msg_or_raw) if isinstance(msg_or_raw, bytes) else msg_or_raw
    return _build_part(msg, "")


def mime_parts(msg_or_raw: Message | bytes) -> list[Part]:
    """Flattened list of leaf parts (depth-first)."""
    out: list[Part] = []

    def walk(p: Part) -> None:
        if p.children:
            for c in p.children:
                walk(c)
        elif not p.content_type.startswith("multipart/"):
            out.append(p)

    walk(mime_tree(msg_or_raw))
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
        attachments=[p for p in parts if p.is_attachment],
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
        text = re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", body.html, flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        import html as _html
        text = _html.unescape(text)
    else:
        text = ""
    return clean_text(_WS.sub(" ", text).strip()[:limit])
