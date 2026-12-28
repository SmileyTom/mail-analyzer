"""Files Shuttle does not take: programs, scripts, shortcuts, disk images, documents with macros.

Two checks. The name of a file is held against a list of patterns – defaults that come with
the app, plus what an admin adds, minus what an admin allows. And the first bytes of a file
are held against the marks of programs, so that giving a program another name does not help.
Archives are taken and not opened.
"""

from __future__ import annotations

import fnmatch
import re
import struct
import unicodedata

DEFAULTS = (
    # programs and installers
    "*.exe", "*.scr", "*.com", "*.pif", "*.msi", "*.msp", "*.msix", "*.appx", "*.dll", "*.sys", "*.cpl", "*.gadget",
    "*.application", "*.jar", "*.apk", "*.app", "*.pkg", "*.dmg", "*.deb", "*.rpm", "*.appimage", "*.run", "*.elf",
    # scripts
    "*.bat", "*.cmd", "*.ps1", "*.psm1", "*.vbs", "*.vbe", "*.js", "*.jse", "*.wsf", "*.wsh", "*.hta", "*.reg",
    "*.sh", "*.command", "*.scpt", "*.workflow", "*.chm", "*.py", "*.pyw", "*.wsc", "*.sct", "*.msc", "*.jnlp",
    "*.inf", "*.mobileconfig",
    # shortcuts
    "*.lnk", "*.url", "*.scf", "*.desktop", "*.library-ms", "*.settingcontent-ms",
    # disk images
    "*.iso", "*.img", "*.vhd", "*.vhdx",
    # documents with macros
    "*.docm", "*.dotm", "*.xlsm", "*.xltm", "*.xlam", "*.pptm", "*.potm", "*.ppam", "*.ppsm", "*.sldm",
    "*.xll", "*.xlsb",
)
MAX_PATTERNS = 300
_PATTERN = re.compile(r"[^\s/\\\x00-\x1f]{1,80}")


def clean(text) -> list[str]:
    """Patterns as an admin typed them (one a line, or separated by blanks and commas):
    lower case, each once. Raises ValueError for one that is none."""
    words = text if isinstance(text, (list, tuple)) else re.split(r"[\s,;]+", str(text or ""))
    out: list[str] = []
    for word in words:
        word = str(word).strip().lower()
        if not word:
            continue
        if not _PATTERN.fullmatch(word) or not word.strip("*?."):
            raise ValueError("Das ist kein Muster für Dateinamen: {pattern}".replace("{pattern}", word[:80]))
        if word not in out:
            out.append(word)
    if len(out) > MAX_PATTERNS:
        raise ValueError("Das sind zu viele Muster.")
    return out


def patterns(config) -> list[str]:
    """The patterns in force: the defaults without what the admin allows, plus what the admin adds."""
    d = config.drop
    if not d.block:
        return []
    allowed = set(d.block_allow)
    out = [p for p in DEFAULTS if p not in allowed]
    return out + [p for p in d.block_extra if p not in out]


def match(config, name: str) -> str | None:
    """The pattern that keeps a file of this name out, or None."""
    # "bild.exe." runs like "bild.exe"; so do the same letters in another width ("ｅｘｅ") and a
    # name with a stream behind it ("bild.exe::$DATA") (SR8b G8-01)
    name = unicodedata.normalize("NFKC", name or "").strip().lower().rstrip(". ")
    names = {name, name.split(":", 1)[0].rstrip(". ")}
    return next((p for p in patterns(config) if any(fnmatch.fnmatchcase(n, p) for n in names if n)), None)


_MACHO = (b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe")


def content(head: bytes) -> str | None:
    """What kind of program the first bytes of a file are, or None. ``head``: as much of the
    start of the file as there is (the first piece)."""
    if head[:4] == b"\x7fELF":
        return "Linux"
    if head[:4] in _MACHO:
        return "macOS"
    if head[:4] == b"\xca\xfe\xba\xbe" and len(head) >= 8:
        # the same mark: a program for several kinds of Mac (a small count follows) or a Java class
        return "macOS" if struct.unpack(">I", head[4:8])[0] < 40 else "Java"
    if head[:2] == b"MZ" and len(head) >= 64:
        at = struct.unpack("<I", head[60:64])[0]
        if at + 4 <= len(head) and head[at:at + 4] == b"PE\x00\x00":
            return "Windows"
    if head[:8] == b"L\x00\x00\x00\x01\x14\x02\x00":
        return "Windows-Verknüpfung"
    return None
