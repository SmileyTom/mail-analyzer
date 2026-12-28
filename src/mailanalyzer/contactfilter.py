"""Filters of the contact list: each one is off, "with" or "without", and all that are switched
on apply together.

The choice travels in the address of the page as ``f``: names separated by commas, a leading
``-`` for "without" – ``f=phone,-dev,tag:12``. The older ``tag=12`` and ``dev=on|off`` still work.

==========  ==============================================================
``tag:<id>``  the contact, one of its domains or addresses carries the tag
``dev``       on the user's devices (only while devices are switched on)
``phone``     has a telephone number
``mail``      has an e-mail address
``post``      has a postal address
``bday``      has a birthday
``photo``     has a photo
``out``       shared by me with somebody (alone, or with the whole address book)
``in``        shared with me by somebody
``to:<uid>``  shared by me with this user
==========  ==============================================================

A filter that would change nothing or leave nothing with the current choice is ``faded``: the
page shows it pale and it cannot be clicked.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode

FIELDS = ("phone", "mail", "post", "bday", "photo")
LABELS = {"dev": "Auf meinen Geräten", "phone": "Telefonnummer", "mail": "E-Mail-Adresse", "post": "Postanschrift",
          "bday": "Geburtstag", "photo": "Foto", "out": "Von mir freigegeben", "in": "Für mich freigegeben"}
ICONS = {"dev": "device", "phone": "phone", "mail": "mail", "post": "home", "bday": "cake", "photo": "person",
         "out": "users", "in": "users"}
FIRST = ("dev", "phone", "out", "in")          # shown at once; the others wait behind "more filters"
MAX_FILTERS = 12


def _valid(key: str) -> bool:
    if key in LABELS:
        return True
    kind, _, num = key.partition(":")
    return kind in ("tag", "to") and num.isdigit() and len(num) < 10


def parse(f: str = "", tag: str = "", dev: str = "") -> dict[str, bool]:
    """The choice: filter -> True ("with") or False ("without"), in the order given. Unknown
    names are dropped; a filter named twice counts once, the last word wins."""
    sel: dict[str, bool] = {}
    for part in (f or "").split(","):
        part = part.strip()
        want = not part.startswith("-")
        key = part.lstrip("-")
        if _valid(key):
            sel.pop(key, None)
            sel[key] = want
    if tag.isdigit() and len(tag) < 10:
        sel.setdefault(f"tag:{int(tag)}", True)
    if dev in ("on", "off"):
        sel.setdefault("dev", dev == "on")
    return dict(list(sel.items())[:MAX_FILTERS])


def encode(sel: dict[str, bool]) -> str:
    return ",".join(key if want else "-" + key for key, want in sel.items())


def step(sel: dict[str, bool], key: str) -> dict[str, bool]:
    """One click on a filter: off -> with -> without -> off."""
    out = dict(sel)
    if key not in out:
        out[key] = True
    elif out[key]:
        out[key] = False
    else:
        del out[key]
    return out


def link(sel: dict[str, bool], q: str = "") -> str:
    query = {k: v for k, v in (("q", q), ("f", encode(sel))) if v}
    return "/contacts" + ("?" + urlencode(query) if query else "")


@dataclass
class Shares:
    """What the current user shares: with the whole address book (user -> level) and contact by
    contact (contact -> user -> level)."""
    book: dict[int, str]
    single: dict[int, dict[int, str]]

    def people(self, contact) -> dict[int, str]:
        """Whom this contact is shared with, and how. A share of the contact alone goes before
        the one of the whole address book."""
        if contact.shared_from:             # somebody else's contact is not mine to share
            return {}
        return {**self.book, **self.single.get(contact.id, {})}


def facts(contact, shares: Shares, tag_ids: set[int]) -> set[str]:
    """The filters that hold for a contact."""
    out = {f"tag:{t}" for t in tag_ids}
    if contact.on_devices:
        out.add("dev")
    if contact.phones:
        out.add("phone")
    if contact.addresses:
        out.add("mail")
    if contact.postals:
        out.add("post")
    if contact.birthday:
        out.add("bday")
    if contact.photo_sha:
        out.add("photo")
    if contact.shared_from:
        out.add("in")
    people = shares.people(contact)
    if people:
        out.add("out")
        out |= {f"to:{uid}" for uid in people}
    return out


def keep(found: set[str], sel: dict[str, bool]) -> bool:
    return all((key in found) == want for key, want in sel.items())


@dataclass
class Chip:
    key: str
    label: str
    state: str          # "" | "with" | "without"
    count: int          # contacts left if it were switched to "with" (for one that is on: shown now)
    faded: bool
    href: str           # the next state
    icon: str = ""
    color: str = ""     # of a tag
    first: bool = True  # shown at once, not behind "more filters"
    face: dict | None = None
    every: bool = False  # pale because all the contacts shown have it (else: none has)


def chips(offered: list[tuple[str, str, dict]], all_facts: list[set[str]], sel: dict[str, bool], q: str = "") -> list[Chip]:
    """The filters to show. ``offered``: (key, label, extras) in display order; ``all_facts``:
    the facts of every contact before the filters (after the search)."""
    out = []
    for key, label, extra in offered:
        rest = {k: v for k, v in sel.items() if k != key}
        pool = [f for f in all_facts if keep(f, rest)]          # what the other filters leave
        have = sum(1 for f in pool if key in f)
        state = "" if key not in sel else ("with" if sel[key] else "without")
        # pale: switching it on would change nothing, or leave nothing – either way round
        faded = not state and (have == 0 or have == len(pool))
        out.append(Chip(key=key, label=label, state=state, faded=faded, every=faded and have > 0, href=link(step(sel, key), q),
                        count=len(pool) - have if state == "without" else have,
                        first=extra.get("first", key in FIRST) or bool(state), icon=extra.get("icon", ICONS.get(key, "")),
                        color=extra.get("color", ""), face=extra.get("face")))
    return out
