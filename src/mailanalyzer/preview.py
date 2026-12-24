"""Which attachments can be shown in the app, decided by their first bytes.

Pictures the browser shows itself (never SVG, which can hold scripts), and PDF
files. The name and the type the sender claims do not count. The size a picture
unpacks to is read from its head, so that a small file cannot fill the memory.
"""

from __future__ import annotations

import struct

MAX_IMAGE = 20_000_000
MAX_PIXELS = 50_000_000
MAX_PDF = 25_000_000       # as far as the check of attachments reads
PDF = "application/pdf"


def _png(d: bytes):
    return struct.unpack(">II", d[16:24]) if d[12:16] == b"IHDR" and len(d) >= 24 else None


def _gif(d: bytes):
    return struct.unpack("<HH", d[6:10]) if len(d) >= 10 else None


def _jpeg(d: bytes):
    i = 2
    while i + 9 <= len(d):
        if d[i] != 0xFF:
            return None
        marker = d[i + 1]
        if marker == 0xFF:                              # fill byte
            i += 1
        elif marker == 0x01 or 0xD0 <= marker <= 0xD7:  # without a length
            i += 2
        elif 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", d[i + 5:i + 9])
            return w, h
        elif marker in (0xD9, 0xDA):
            return None
        else:
            i += 2 + struct.unpack(">H", d[i + 2:i + 4])[0]
    return None


def _webp(d: bytes):
    if len(d) < 30:
        return None
    kind = d[12:16]
    if kind == b"VP8X":
        return int.from_bytes(d[24:27], "little") + 1, int.from_bytes(d[27:30], "little") + 1
    if kind == b"VP8 " and d[23:26] == b"\x9d\x01\x2a":
        w, h = struct.unpack("<HH", d[26:30])
        return w & 0x3FFF, h & 0x3FFF
    if kind == b"VP8L" and d[20] == 0x2F:
        bits = int.from_bytes(d[21:25], "little")
        return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
    return None


def kind_of(data: bytes) -> str | None:
    """The media type to show ``data`` as, None if the app does not show it."""
    if data[:5] == b"%PDF-":
        return PDF if len(data) <= MAX_PDF else None
    for start, mime, size in ((b"\x89PNG\r\n\x1a\n", "image/png", _png), (b"\xff\xd8\xff", "image/jpeg", _jpeg),
                              (b"GIF87a", "image/gif", _gif), (b"GIF89a", "image/gif", _gif),
                              (b"RIFF", "image/webp", _webp)):
        if data.startswith(start) and (mime != "image/webp" or data[8:12] == b"WEBP"):
            wh = size(data) if len(data) <= MAX_IMAGE else None
            return mime if wh and min(wh) > 0 and wh[0] * wh[1] <= MAX_PIXELS else None
    return None
