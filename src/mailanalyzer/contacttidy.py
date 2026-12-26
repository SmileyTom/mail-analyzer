"""Tidying the address book: what the app suggests, and what the user wants left as it is.

Three kinds of suggestions exist – contacts that share a domain, possible duplicates, and
names that could be split into given and family name. Each can be answered with "leave
it": the suggestion is then not made again and no longer counted. A suggestion that
changes (another contact joins the group, the name is edited) is a new one.

What was left is kept per user as short fingerprints in a setting of theirs; fingerprints
of suggestions that no longer exist are dropped whenever one is added.
"""

from __future__ import annotations

import hashlib

from sqlalchemy.orm import Session

from . import contactedit as ce
from . import contactimport as ci
from .settings import set_user_value, user_value

KEY = "contact_tidy"
KINDS = ("domains", "duplicates", "names")
MAX_KEPT = 5000          # fingerprints per kind


def _mark(*parts) -> str:
    return hashlib.sha256("\x1f".join(str(p) for p in parts).encode()).hexdigest()[:16]


def domain_mark(group: dict) -> str:
    """A mailbox provider is left as a whole – its customers have nothing to do with each
    other, whoever joins. Any other domain: as long as the same contacts share it."""
    return _mark("d", group["domain"]) if group.get("freemail") else _mark("d", group["domain"], *sorted(group["ids"]))


def duplicate_mark(group: dict) -> str:
    return _mark("p", group["why"], *sorted(group["ids"]))


def name_mark(contact) -> str:
    return _mark("n", contact.id, contact.name)


def _kept(s: Session) -> dict[str, set[str]]:
    value = user_value(s, KEY)
    return {k: {x for x in value.get(k, []) if isinstance(x, str)} if isinstance(value.get(k), list) else set()
            for k in KINDS}


def _all(s: Session) -> dict[str, list[tuple[str, object]]]:
    return {"domains": [(domain_mark(g), g) for g in ce.same_domain(s)],
            "duplicates": [(duplicate_mark(g), g) for g in ci.duplicates(s)],
            "names": [(name_mark(row[0]), row) for row in ci.name_suggestions(s)]}


def suggestions(s: Session) -> tuple[dict[str, list], dict[str, int]]:
    """(what is still suggested per kind – each item with its mark –, how many were left per kind)."""
    kept, found = _kept(s), _all(s)
    still = {k: [(mark, item) for mark, item in found[k] if mark not in kept[k]] for k in KINDS}
    return still, {k: len(found[k]) - len(still[k]) for k in KINDS}


def open_domains(s: Session) -> list[dict]:
    """Only the domains several contacts share and that are still suggested (for a contact's page)."""
    kept = _kept(s)["domains"]
    return [g for g in ce.same_domain(s) if domain_mark(g) not in kept]


def count(s: Session) -> int:
    return sum(len(v) for v in suggestions(s)[0].values())


def leave(s: Session, kind: str, marks) -> int:
    """Leave suggestions as they are. Only marks of suggestions that exist are taken."""
    if kind not in KINDS:
        return 0
    kept, found = _kept(s), _all(s)
    current = {k: {mark for mark, _ in found[k]} for k in KINDS}
    new = {m for m in marks if m in current[kind]} - kept[kind]
    kept[kind] |= new
    set_user_value(s, KEY, {k: sorted(kept[k] & current[k])[:MAX_KEPT] for k in KINDS})
    return len(new)


def suggest_again(s: Session, kind: str) -> None:
    if kind in KINDS:
        kept = _kept(s)
        kept[kind] = set()
        set_user_value(s, KEY, {k: sorted(kept[k]) for k in KINDS})
