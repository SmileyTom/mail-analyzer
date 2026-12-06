"""Turn uploaded files into individual raw messages.

Supported: .eml (also pasted source), .mbox, .zip with .eml/.mbox inside.
Outlook .msg is recognised and rejected with a hint (no MIT-compatible
parser; a reconstructed message would also break DKIM).

Messages attached to a mail (message/rfc822 or *.eml attachments, the usual
"forward as attachment" of a suspicious message) can be extracted byte for byte
with ``attached_messages`` so their signatures still verify.
"""

from __future__ import annotations

import base64
import binascii
import io
import quopri
import re
import zipfile
import zlib
from dataclasses import dataclass, field
from typing import BinaryIO, Iterator
from email.parser import BytesHeaderParser
from email.policy import compat32

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"   # Outlook .msg (OLE compound file)
ZIP_MAGIC = b"PK\x03\x04"
MAX_MESSAGES = 10_000            # per upload
MAX_ZIP_MEMBERS = 10_000

MSG_HINT = ("Dateien im Format .msg werden nicht unterstützt. Leite die Mail als Anlage an dich selbst weiter "
            "und speichere die Anlage als .eml – oder kopiere die Kopfzeilen der Mail und füge sie hier ein "
            "(nur Header). Schritt für Schritt: Hilfe → „Mails hochladen“.")

_HEADER_LINE = re.compile(rb"^[!-9;-~]+:[ \t]?")
_LEADING = b"\xef\xbb\xbf \t\r\n"


@dataclass
class Item:
    name: str
    raw: bytes


@dataclass
class Result:
    items: list[Item] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def clean(raw: bytes) -> bytes:
    """Drop a byte-order mark and blank lines in front of the headers (pasted
    text often starts with them); the message itself stays untouched."""
    return raw.lstrip(_LEADING)


def looks_like_mail(raw: bytes) -> bool:
    head = clean(raw)[:4096]
    lines = head.splitlines()
    if not lines or not _HEADER_LINE.match(lines[0]):
        return False
    names = {ln.split(b":", 1)[0].strip().lower() for ln in lines[:200] if _HEADER_LINE.match(ln)}
    return bool(names & {b"from", b"received", b"subject", b"message-id", b"date", b"to",
                         b"return-path", b"dkim-signature", b"authentication-results"})


def split_mbox(data: bytes) -> list[bytes]:
    """Messages of an mbox file. A "From " line after a blank line (or at the
    start) begins a message; ">From " quoting (mboxrd) is undone."""
    out: list[bytes] = []
    current: list[bytes] | None = None
    prev_blank = True
    for line in data.splitlines(keepends=True):
        if line.startswith(b"From ") and prev_blank:
            if current is not None:
                out.append(_finish(current))
            current = []
            prev_blank = False
            continue
        if current is not None:
            m = re.match(rb"^>(>*From )", line)
            current.append(line[1:] if m else line)
        prev_blank = line.strip() == b""
    if current is not None:
        out.append(_finish(current))
    return [m for m in out if m.strip()]


def _finish(lines: list[bytes]) -> bytes:
    # the blank line in front of the next "From " belongs to the separator
    if lines and lines[-1].strip() == b"":
        lines = lines[:-1]
    return b"".join(lines)


def split_upload(name: str, data: bytes, max_total: int, _nested: bool = False) -> Result:
    """Raw messages contained in one uploaded file."""
    res = Result()
    for x in iter_upload(name, data, max_total, _nested):
        (res.items.append if isinstance(x, Item) else res.errors.append)(x)
    return res


def iter_upload(name: str, data: bytes | BinaryIO, max_total: int, _nested: bool = False,
                max_member: int | None = None) -> Iterator[Item | str]:
    """The mails of one uploaded file, one after the other (an Item), and what
    went wrong (a str). ``data`` may be an open file: a zip is then read from
    it member by member instead of holding the whole archive in memory."""
    label = name or "Datei"
    if not isinstance(data, (bytes, bytearray)):
        head = data.read(len(ZIP_MAGIC))
        data.seek(0)
        if head == ZIP_MAGIC and not _nested:
            yield from _iter_zip(label, data, max_total, max_member)
            return
        data = data.read(max_total + 1)
    if data.startswith(OLE_MAGIC) or label.lower().endswith(".msg"):
        yield f"{label}: {MSG_HINT}"
        return
    if data.startswith(ZIP_MAGIC):
        if _nested:
            yield f"{label}: Zip im Zip wird nicht entpackt"
            return
        yield from _iter_zip(label, io.BytesIO(data), max_total, max_member)
        return
    stripped = clean(data)
    if stripped.startswith(b"From ") and not looks_like_mail(stripped):
        msgs = split_mbox(stripped)
        good = [m for m in msgs if looks_like_mail(m)]
        if not good:
            yield f"{label}: keine E-Mails im mbox gefunden"
        for i, m in enumerate(good[:MAX_MESSAGES], 1):
            yield Item(f"{label} #{i}", clean(m))
        if len(good) > MAX_MESSAGES:
            yield f"{label}: nur die ersten {MAX_MESSAGES} Mails übernommen"
        return
    if not looks_like_mail(stripped):
        yield f"{label}: keine E-Mail erkannt (erwartet .eml, .mbox oder .zip)"
        return
    yield Item(label, stripped)


def _iter_zip(label: str, fh: BinaryIO, max_total: int, max_member: int | None) -> Iterator[Item | str]:
    try:
        zf = zipfile.ZipFile(fh)
    except zipfile.BadZipFile:
        yield f"{label}: beschädigte Zip-Datei"
        return
    members = [i for i in zf.infolist()
               if not i.is_dir() and not i.filename.startswith("__MACOSX/")
               and not i.filename.rsplit("/", 1)[-1].startswith(".")]
    if len(members) > MAX_ZIP_MEMBERS:
        yield f"{label}: zu viele Dateien im Zip (höchstens {MAX_ZIP_MEMBERS})"
        return
    total = count = 0
    found = False
    for info in members:
        total += info.file_size
        if total > max_total:   # zip bomb / far too large
            yield f"{label}: entpackt größer als {max_total // (1024 * 1024)} MB – Rest übersprungen"
            return
        if info.flag_bits & 0x1:
            yield f"{label}: verschlüsselte Zip-Dateien werden nicht unterstützt"
            return
        member = f"{label}/{info.filename}"
        if max_member is not None and info.file_size > max_member:
            yield f"{member}: größer als {max_member // (1024 * 1024)} MB"
            found = True
            continue
        try:
            with zf.open(info) as fh_member:   # one member in memory at a time
                content = fh_member.read(max_total + 1)
        except (zipfile.BadZipFile, zlib.error, EOFError, OSError, NotImplementedError, RuntimeError):
            # damaged or unsupported member: report it, go on with the others
            yield f"{member}: beschädigt oder nicht lesbar – übersprungen"
            found = True
            continue
        for x in iter_upload(member, content, max_total, _nested=True):
            found = True
            if isinstance(x, Item):
                count += 1
                if count > MAX_MESSAGES:
                    yield f"{label}: nur die ersten {MAX_MESSAGES} Mails übernommen"
                    return
            yield x
        del content
    if not found:
        yield f"{label}: keine E-Mails im Zip gefunden"


# ------------------------------------------------------------ attached mails
MAX_ATTACHED = 50      # attached mails imported in one go ("analyse attached mails")
_SPLIT = re.compile(rb"\r?\n\r?\n")


def _split_head(raw: bytes) -> tuple[bytes, bytes]:
    m = _SPLIT.search(raw)
    if not m:
        return raw, b""
    return raw[:m.start()], raw[m.end():]


def _decode(body: bytes, cte: str) -> bytes | None:
    cte = cte.strip().lower()
    try:
        if cte == "base64":
            return base64.b64decode(re.sub(rb"[^A-Za-z0-9+/=]", b"", body))
        if cte == "quoted-printable":
            return quopri.decodestring(body)
    except (binascii.Error, ValueError):
        return None
    return body


def _parts(body: bytes, boundary: bytes) -> list[bytes]:
    delim = re.compile(rb"(?:^|\r?\n)--" + re.escape(boundary) + rb"(--)?[ \t]*(?=\r?\n|$)")
    out: list[bytes] = []
    pos = None
    for m in delim.finditer(body):
        if pos is not None:
            out.append(body[pos:m.start()])
        if m.group(1):          # closing delimiter
            return out
        nl = body.find(b"\n", m.end())
        pos = len(body) if nl < 0 else nl + 1
    if pos is not None and pos < len(body):
        out.append(body[pos:])   # missing closing delimiter: take the rest
    return out


def attached_messages(raw: bytes, _depth: int = 0) -> list[tuple[str, bytes]]:
    """(name, raw bytes) of every mail attached to ``raw`` – message/rfc822
    parts and *.eml attachments, not descending into the attached mails."""
    if _depth > 20:
        return []
    head, body = _split_head(raw)
    msg = BytesHeaderParser(policy=compat32).parsebytes(head + b"\n\n")
    ctype = msg.get_content_type()
    out: list[tuple[str, bytes]] = []
    if ctype.startswith("multipart/"):
        boundary = msg.get_param("boundary")
        if not boundary:
            return out
        b = boundary.encode("utf-8", "surrogateescape") if isinstance(boundary, str) else bytes(boundary)
        for part in _parts(body, b):
            phead, pbody = _split_head(part)
            pmsg = BytesHeaderParser(policy=compat32).parsebytes(phead + b"\n\n")
            ptype = pmsg.get_content_type()
            try:
                fname = pmsg.get_filename() or ""
            except Exception:
                fname = ""
            if ptype.startswith("multipart/"):
                out.extend(attached_messages(part, _depth + 1))
            elif ptype == "message/rfc822" or fname.lower().endswith(".eml"):
                data = _decode(pbody, pmsg.get("Content-Transfer-Encoding", "7bit"))
                if data and looks_like_mail(data):
                    out.append((fname or "angehängte Mail.eml", clean(data)))
    return out


def count_attached(raw: bytes) -> int:
    if not re.search(rb"(?i)message/rfc822|\.eml", raw):   # cheap pre-check
        return 0
    return len(attached_messages(raw))
