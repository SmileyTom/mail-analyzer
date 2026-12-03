"""Text and URL normalisation for comparisons – read things the way a person
(or a browser) does.

Phishing mails hide what they are with characters that look the same but
compare differently: fullwidth letters and dots, zero-width spaces, soft
hyphens, Cyrillic letters in a Latin brand name, or a backslash in a URL that
the browser treats as a slash. Every check that compares names, link texts or
hosts runs on these normalised forms.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import SplitResult, unquote, urlsplit

# Letters from other scripts that look like Latin ones (a practical subset of
# Unicode's confusables list, UTS #39: the ones used against brand names).
_CONFUSABLES = str.maketrans({
    # Cyrillic
    "а": "a", "в": "b", "е": "e", "ё": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p",
    "с": "c", "т": "t", "у": "y", "х": "x", "ѕ": "s", "і": "i", "ї": "i", "ј": "j", "ԁ": "d",
    "ԛ": "q", "ԝ": "w", "ӏ": "l", "һ": "h", "ɡ": "g", "ո": "n", "ս": "u",
    "А": "a", "В": "b", "Е": "e", "К": "k", "М": "m", "Н": "h", "О": "o", "Р": "p", "С": "c",
    "Т": "t", "У": "y", "Х": "x", "Ѕ": "s", "І": "i", "Ј": "j", "Ԁ": "d", "Ԛ": "q", "Ԝ": "w",
    # Greek
    "α": "a", "β": "b", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t",
    "υ": "u", "χ": "x", "Α": "a", "Β": "b", "Ε": "e", "Ζ": "z", "Η": "h", "Ι": "i", "Κ": "k",
    "Μ": "m", "Ν": "n", "Ο": "o", "Ρ": "p", "Τ": "t", "Υ": "y", "Χ": "x",
    # look-alike digits and signs
    "ı": "i", "ℓ": "l",
})
_WS = re.compile(r"\s+")


def visible(text: str | None) -> str:
    """What a reader sees: NFKC (fullwidth ``ＰａｙＰａｌ`` → ``PayPal``, ``．`` and
    ``․`` → ``.``, ``＠`` → ``@``) without invisible format characters
    (zero-width space, soft hyphen, direction marks, …)."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return _WS.sub(" ", text).strip()


def skeleton(text: str | None) -> str:
    """``visible`` in lower case with look-alike letters of other scripts
    mapped to Latin – for comparing against brand names."""
    return visible(text).translate(_CONFUSABLES).lower()


_C0_EDGE = re.compile(r"^[\x00-\x20]+|[\x00-\x20]+$")
_TAB_NL = re.compile(r"[\t\r\n]")
_SPECIAL = ("http", "https", "ftp", "ws", "wss", "file")


def browser_split(url: str) -> SplitResult | None:
    """Split a URL as a browser would (WHATWG): spaces and control characters
    at the ends and tab/CR/LF anywhere are dropped, and in http(s) URLs a
    backslash is a slash – ``https://evil.example\\www.bank.example/`` opens
    evil.example."""
    url = _TAB_NL.sub("", _C0_EDGE.sub("", url or ""))
    scheme = url.split(":", 1)[0].lower() if ":" in url else ""
    if scheme in _SPECIAL:
        url = url.replace("\\", "/")
    try:
        return urlsplit(url)
    except ValueError:
        return None


def browser_host(url: str) -> tuple[str | None, str]:
    """(host, scheme) the browser would contact; host lower case, percent
    decoded, without a trailing dot."""
    parts = browser_split(url)
    if parts is None:
        return None, ""
    try:
        host = parts.hostname
    except ValueError:
        host = None
    if host:
        host = visible(unquote(host)).lower().rstrip(".") or None
    return host, parts.scheme.lower()
