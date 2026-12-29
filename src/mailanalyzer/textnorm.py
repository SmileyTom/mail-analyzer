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

# Letters from other scripts (and Latin variants) that look like Latin ones:
# the part of Unicode's confusables list (UTS #39) that is used against brand
# names and host names. Accents are removed before (NFKD), mathematical,
# fullwidth and other compatibility forms are folded by NFKD as well.
_CONFUSABLE_PAIRS = {
    # Cyrillic
    "а": "a", "в": "b", "е": "e", "ё": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p",
    "с": "c", "т": "t", "у": "y", "х": "x", "ѕ": "s", "і": "i", "ї": "i", "ј": "j", "ԁ": "d",
    "ԛ": "q", "ԝ": "w", "ӏ": "l", "Ӏ": "l", "һ": "h", "ɡ": "g", "ь": "b", "Ь": "b", "г": "r",
    "ү": "y", "Ү": "y", "ѵ": "v", "Ѵ": "v", "ԍ": "g", "Ԍ": "g", "ҽ": "e", "ӕ": "ae", "ԧ": "h",
    "А": "a", "В": "b", "Е": "e", "К": "k", "М": "m", "Н": "h", "О": "o", "Р": "p", "С": "c",
    "Т": "t", "У": "y", "Х": "x", "Ѕ": "s", "І": "l", "Ј": "j", "Ԁ": "d", "Ԛ": "q", "Ԝ": "w",
    # Greek
    "α": "a", "β": "b", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t",
    "υ": "u", "χ": "x", "γ": "y", "ϲ": "c", "ϳ": "j", "ϱ": "p", "ϵ": "e",
    "Α": "a", "Β": "b", "Ε": "e", "Ζ": "z", "Η": "h", "Ι": "l", "Κ": "k", "Μ": "m", "Ν": "n",
    "Ο": "o", "Ρ": "p", "Τ": "t", "Υ": "y", "Χ": "x", "Ϲ": "c", "Ϳ": "j",
    # Armenian
    "օ": "o", "Օ": "o", "ս": "u", "Ս": "u", "ո": "n", "հ": "h", "զ": "q", "ց": "g", "ա": "w",
    "ւ": "l", "Լ": "l", "ք": "p", "ɦ": "h",
    # Cherokee (capital letters; the small ones are mapped below)
    "Ꭺ": "a", "Ᏼ": "b", "Ꮯ": "c", "Ꭰ": "d", "Ꭼ": "e", "Ꮐ": "g", "Ꮋ": "h", "Ꭻ": "j", "Ꮶ": "k",
    "Ꮮ": "l", "Ꮇ": "m", "Ꮲ": "p", "Ꮢ": "r", "Ꮪ": "s", "Ꭲ": "t", "Ꮩ": "v", "Ꮃ": "w", "Ꮤ": "w",
    "Ꮍ": "y", "Ꮓ": "z", "Ꭵ": "i",
    # Lisu
    "ꓐ": "b", "ꓑ": "p", "ꓒ": "d", "ꓓ": "d", "ꓔ": "t", "ꓖ": "g", "ꓗ": "k", "ꓙ": "j", "ꓚ": "c",
    "ꓜ": "z", "ꓝ": "f", "ꓟ": "m", "ꓠ": "n", "ꓡ": "l", "ꓢ": "s", "ꓣ": "r", "ꓦ": "v", "ꓧ": "h",
    "ꓩ": "w", "ꓫ": "x", "ꓬ": "y", "ꓮ": "a", "ꓰ": "e", "ꓲ": "l", "ꓳ": "o", "ꓴ": "u",
    # Latin variants without a decomposition
    "ɑ": "a", "ɩ": "i", "ɪ": "i", "ʟ": "l", "ᴀ": "a", "ʙ": "b", "ᴄ": "c", "ᴅ": "d", "ᴇ": "e",
    "ɢ": "g", "ʜ": "h", "ᴊ": "j", "ᴋ": "k", "ᴍ": "m", "ɴ": "n", "ᴏ": "o", "ᴘ": "p", "ʀ": "r",
    "ꜱ": "s", "ᴛ": "t", "ᴜ": "u", "ᴠ": "v", "ᴡ": "w", "ʏ": "y", "ᴢ": "z", "ƅ": "b", "ǀ": "l",
    "ł": "l", "Ł": "l", "ø": "o", "Ø": "o", "đ": "d", "Đ": "d", "ħ": "h", "ŧ": "t", "ƀ": "b",
    "ı": "i", "ȷ": "j", "ℓ": "l", "ɵ": "o", "ɔ": "c", "ʋ": "u", "ɯ": "w", "ʂ": "s", "ɾ": "r",
    "|": "l",
    # Coptic
    "ⲁ": "a", "Ⲁ": "a", "Ⲃ": "b", "ⲃ": "b", "ⲉ": "e", "Ⲉ": "e", "ⲏ": "h", "Ⲏ": "h", "ⲓ": "i", "Ⲓ": "l",
    "ⲕ": "k", "Ⲕ": "k", "Ⲙ": "m", "Ⲛ": "n", "ⲟ": "o", "Ⲟ": "o", "ⲣ": "p", "Ⲣ": "p", "ⲥ": "c",
    "Ⲥ": "c", "Ⲧ": "t", "Ⲩ": "y", "ⲭ": "x", "Ⲭ": "x", "Ⲍ": "z",
    # Canadian syllabics
    "ᗅ": "a", "ᗷ": "b", "ᑲ": "b", "ᑕ": "c", "ᗪ": "d", "ᑯ": "d", "ᕼ": "h", "ᒍ": "j", "ᒪ": "l",
    "ᗰ": "m", "ᑎ": "n", "ᑭ": "p", "ᑫ": "q", "ᔕ": "s", "ᑌ": "u", "ᐯ": "v", "ᐺ": "v", "ᗯ": "w",
    # Tifinagh, Hebrew, Arabic letters and digits
    "ⵔ": "o", "ⵏ": "l", "ⵑ": "l", "ו": "l", "ן": "l", "׀": "l", "ס": "o", "ه": "o", "ە": "o",
    "٥": "o", "۵": "o", "ا": "l", "١": "l", "۱": "l", "٧": "v", "۷": "v",
    # other Latin look-alikes
    "ꞵ": "b", "ꝺ": "d", "ꮯ": "c", "ꮃ": "w",
}
for _k, _v in list(_CONFUSABLE_PAIRS.items()):
    if "Ꭰ" <= _k <= "Ᏼ":        # Cherokee small letters look like the capitals
        _CONFUSABLE_PAIRS[_k.lower()] = _v
_CONFUSABLES = str.maketrans(_CONFUSABLE_PAIRS)
# The same with the case kept (short brand names count as written): a look-alike
# capital stays a capital ("DKВ" with a Cyrillic В is "DKB"), one that looks like
# a capital I becomes "I". Lisu letters and the small Cherokee letters look like
# capitals.
_I_LIKE = "ІӀΙⲒꓲ"


def _looks_capital(ch: str) -> bool:
    return ch.isupper() or "ꓐ" <= ch <= "꓿" or "ꭰ" <= ch <= "ꮿ"


_CONFUSABLES_CASED = str.maketrans({k: ("I" if k in _I_LIKE else v.upper()) if _looks_capital(k) else v
                                    for k, v in _CONFUSABLE_PAIRS.items()})

# Default_Ignorable_Code_Point (Unicode DerivedCoreProperties): characters that
# render as nothing – combining grapheme joiner, variation selectors, Khmer and
# Mongolian invisible vowels/selectors, Hangul fillers, tags, ... – plus format
# characters (category Cf: zero-width space, soft hyphen, direction controls).
_IGNORABLE = re.compile(
    "[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e"
    "\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufff8"
    "\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]")
# bidi overrides, embeddings and isolates: they reorder what is shown (RLO turns
# "moc.elpmaxe.www" into "www.example.com"); the marks LRM/RLM/ALM do not
BIDI_CONTROLS = re.compile("[\u202a-\u202e\u2066-\u2069]")
_WS = re.compile(r"\s+")
# full stops that browsers take as the dot of a host name (IDNA)
_DOTS = str.maketrans({"\u3002": ".", "\uff61": ".", "\ufe12": "."})


def visible(text: str | None) -> str:
    """What a reader sees: NFKC (fullwidth ``ＰａｙＰａｌ`` → ``PayPal``, ``．`` and
    ``․`` → ``.``, ``＠`` → ``@``) without invisible characters (zero-width
    space, soft hyphen, combining grapheme joiner, variation selectors,
    direction marks, …). A right-to-left override is applied first, as the
    browser does."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", apply_overrides(text)).translate(_DOTS)
    text = "".join(ch for ch in _IGNORABLE.sub("", text) if unicodedata.category(ch) != "Cf")
    return _WS.sub(" ", text).strip()


def apply_overrides(text: str) -> str:
    """Reverse what a right-to-left override (U+202E … U+202C or end) shows
    reversed – enough to read a link text the way it is rendered."""
    if "\u202e" not in text:
        return text
    out, i = [], 0
    while i < len(text):
        j = text.find("\u202e", i)
        if j < 0:
            out.append(text[i:])
            break
        out.append(text[i:j])
        k = text.find("\u202c", j + 1)
        k = len(text) if k < 0 else k
        out.append(text[j + 1:k][::-1])
        i = k + 1
    return "".join(out)


def skeleton(text: str | None, lower: bool = True) -> str:
    """``visible`` in lower case without accents and combining marks, with
    look-alike letters of other scripts mapped to Latin – for comparing
    against brand names (UTS #39 skeleton, Latin part). ``lower=False`` keeps
    the case, look-alike capitals included (short brand names written as they
    are; where a word joined with a brand name starts)."""
    text = unicodedata.normalize("NFKD", visible(text))
    text = "".join(ch for ch in text if unicodedata.category(ch) not in ("Mn", "Me", "Cf"))
    return text.translate(_CONFUSABLES).lower() if lower else text.translate(_CONFUSABLES_CASED)


def natural_key(text: str) -> list:
    """Sort key for names as people read them: "2 Work" before "10 Shop", upper and lower
    case and accents alike. Text and numbers alternate, so any two keys can be compared."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    return [int(p) if i % 2 else p for i, p in enumerate(re.split(r"([0-9]{1,18})", plain.strip()))]


def _script(ch: str) -> str:
    word = unicodedata.name(ch, "").split(" ", 1)[0]
    return "HAN" if word == "CJK" else word


# scripts that are written together (Japanese, Chinese, Korean with Latin) – UTS #39 "highly restrictive"
_EAST_ASIAN = {"LATIN", "HAN", "HIRAGANA", "KATAKANA", "HANGUL", "BOPOMOFO"}


def u_label(host: str) -> str:
    """A host name in Unicode (``xn--`` labels decoded); hosts that cannot be decoded stay."""
    try:
        return host.encode("ascii").decode("idna") if host.isascii() else host
    except (UnicodeError, ValueError):
        return host


def idn_confusion(host: str, known_orgs=()) -> tuple[str, str] | None:
    """Why a host with letters beyond ASCII can be mistaken for another one
    (UTS #39), or None for an ordinary one like bücher.de (K37):

    - ``("mixed", label)``: letters of several scripts in one label (Latin with a
      Cyrillic а),
    - ``("whole", skeleton)``: a label entirely in another script that reads as
      Latin letters (Cyrillic „раураі“),
    - ``("like", org)``: without accents and look-alikes it is a known domain
      (``known_orgs``: organisational domains, e.g. the sender's or a brand's)."""
    from .analysis.dmarccheck import org_domain
    uni = u_label(host).lower()
    if uni.isascii():
        return None
    for label in uni.split("."):
        letters = [c for c in label if c.isalpha()]
        scripts = {_script(c) for c in letters}
        if len(scripts) > 1 and not scripts <= _EAST_ASIAN:
            return "mixed", label
        flat = skeleton(label)
        if letters and "LATIN" not in scripts and flat.isascii() and re.search("[a-z]", flat):
            return "whole", flat
    flat = skeleton(uni)
    if flat.isascii() and flat != uni:
        org = org_domain(flat)
        if org in set(known_orgs):
            return "like", org
    return None


def a_label(host: str) -> str:
    """A host name as the browser sends it: Unicode labels in their ASCII form
    (``pаypal.com`` with a Cyrillic а → ``xn--pypal-4ve.com``, UTS #46). Hosts
    that cannot be converted stay as they are."""
    if host.isascii():
        return host
    try:
        import idna
        return idna.encode(host, uts46=True).decode("ascii")
    except Exception:       # idna raises several error types; any of them means "keep"
        try:
            return host.encode("idna").decode("ascii")
        except (UnicodeError, ValueError):
            return host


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
        if scheme != "file":
            # the browser skips any number of slashes after the scheme: https:host, https:/host and
            # https:///host all open "host" (WHATWG: special authority ignore slashes, SR8 B8-01)
            url = url[:len(scheme)] + "://" + url[len(scheme) + 1:].lstrip("/")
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
        # Unicode hosts in A-label form, as the browser contacts them – so a
        # Cyrillic letter is caught like any punycode host (SR5 B5-03)
        host = a_label(visible(unquote(host)).lower().rstrip(".")) or None
    if host and parts.scheme.lower() in _SPECIAL:
        host = whatwg_ipv4(host) or host
    return host, parts.scheme.lower()


def whatwg_ipv4(host: str) -> str | None:
    """A host the browser reads as an IPv4 address, dotted – also the forms
    ``3232235777``, ``0xC0A80101``, ``0300.0250.1.1`` and ``192.168.257``
    (WHATWG URL standard, IPv4 parser). None for every other host."""
    labels = host.split(".")
    if labels and labels[-1] == "":
        labels.pop()
    if not labels or len(labels) > 4 or not re.fullmatch(r"(?:0x[0-9a-f]*|\d+)", labels[-1]):
        return None
    nums = []
    for lbl in labels:
        if re.fullmatch(r"0x[0-9a-f]*", lbl):
            nums.append(int(lbl[2:] or "0", 16))
        elif re.fullmatch(r"0[0-7]+", lbl):
            nums.append(int(lbl, 8))
        elif re.fullmatch(r"\d+", lbl) and not re.fullmatch(r"0\d+", lbl):
            nums.append(int(lbl))
        else:
            return None
    if any(n > 255 for n in nums[:-1]) or nums[-1] >= 256 ** (5 - len(nums)):
        return None
    value = nums[-1]
    for i, n in enumerate(nums[:-1]):
        value += n * 256 ** (3 - i)
    return ".".join(str((value >> s) & 255) for s in (24, 16, 8, 0))
