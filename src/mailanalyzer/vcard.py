"""Minimal vCard (3.0/4.0) reading and writing – names, e-mail addresses, notes.

Enough for Apple Contacts, Outlook, Thunderbird and Google exports; other
fields are ignored.
"""

from __future__ import annotations

import quopri
import re


def _unfold(text: str) -> list[str]:
    # parts collected per logical line and joined once: appending to a growing
    # string was quadratic for long folded lines (SR6 D6-06)
    parts: list[list[str]] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line[:1] in (" ", "\t") and parts:
            parts[-1].append(line[1:])
        else:
            parts.append([line])
    return ["".join(p) for p in parts]


def _unescape(v: str) -> str:
    return re.sub(r"\\([nN,;\\])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), v)


def _escape(v: str) -> str:
    # every kind of line break as \n: a bare CR would start a new line (and card) on import (SR4 D4-06)
    v = v.replace("\r\n", "\n").replace("\r", "\n")
    return v.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def _value(params: str, value: str) -> str:
    if "QUOTED-PRINTABLE" in params.upper():
        value = quopri.decodestring(value.encode("latin-1", "replace")).decode("utf-8", "replace")
    return _unescape(value).strip()


_LABELS = {"home": "privat", "work": "Arbeit", "internet": None, "pref": None, "other": None}


def _label(params: str) -> str | None:
    for t in re.findall(r"TYPE=([^;:]+)", params, re.I):
        for part in t.split(","):
            lab = _LABELS.get(part.strip().strip('"').lower(), part.strip().strip('"'))
            if lab:
                return lab[:64]
    return None


def parse(text: str) -> list[tuple[str, str | None, list[tuple[str, str | None]]]]:
    """[(name, notes, [(address, label)])]"""
    if "BEGIN:VCARD" not in text.upper():
        raise ValueError("Keine vCard-Datei (.vcf)")
    out = []
    card: dict | None = None
    for line in _unfold(text):
        if ":" not in line:
            continue
        head, value = line.split(":", 1)
        name, _, params = head.partition(";")
        name = name.split(".")[-1].upper()   # "item1.EMAIL" (Apple)
        if name == "BEGIN" and value.strip().upper() == "VCARD":
            card = {"fn": "", "n": "", "note": None, "email": []}
        elif card is None:
            continue
        elif name == "END":
            display = card["fn"] or " ".join(p for p in reversed(card["n"].split(";")[:2]) if p).strip()
            if card["email"]:
                out.append((display, card["note"], card["email"]))
            card = None
        elif name == "FN":
            card["fn"] = _value(params, value)
        elif name == "N":
            card["n"] = _value(params, value.replace("\\;", "\0")).replace("\0", ";")
        elif name == "NOTE":
            card["note"] = _value(params, value)[:4000] or None
        elif name == "EMAIL":
            addr = _value(params, value).removeprefix("mailto:")
            if addr:
                card["email"].append((addr, _label(params)))
    return out


def dump(cards: list[tuple[str, str | None, list[tuple[str, str | None]]]]) -> str:
    lines = []
    for name, notes, addrs in cards:
        lines += ["BEGIN:VCARD", "VERSION:3.0", f"FN:{_escape(name)}", f"N:{_escape(name)};;;;"]
        for addr, label in addrs:
            t = {"privat": "HOME", "Arbeit": "WORK"}.get(label or "", "INTERNET")
            lines.append(f"EMAIL;TYPE={t}:{_escape(addr)}")
        if notes:
            lines.append(f"NOTE:{_escape(notes)}")
        lines.append("END:VCARD")
    return "\r\n".join(lines) + "\r\n"
