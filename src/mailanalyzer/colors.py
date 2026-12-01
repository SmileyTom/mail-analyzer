"""Colours for mailboxes and tags.

One palette for both, chosen to stay distinguishable in the light and the
dark design. Colours are stored as ``#rrggbb``; the page applies them via
``data-*`` attributes and JavaScript (inline styles are blocked by the CSP).
"""

from __future__ import annotations

import re

PALETTE = [
    "#0a84ff",  # blue
    "#34c759",  # green
    "#ff9500",  # orange
    "#ff3b30",  # red
    "#bf5af2",  # purple
    "#ffd60a",  # yellow
    "#64d2ff",  # light blue
    "#ff375f",  # pink
    "#5e5ce6",  # indigo
    "#00c7be",  # mint
    "#a2845e",  # brown
    "#8e8e93",  # grey
]
# automatic tag colours: the first eight, as before
TAG_AUTO = PALETTE[:8]

_HEX = re.compile(r"#[0-9a-f]{6}")


def norm_color(value) -> str | None:
    """``#rrggbb`` (lower case) or None for "no colour"; ValueError otherwise."""
    v = str(value or "").strip().lower()
    if not v or v == "none":
        return None
    if re.fullmatch(r"[0-9a-f]{6}", v):
        v = "#" + v
    if not _HEX.fullmatch(v):
        raise ValueError("Farbe muss als #rrggbb angegeben werden")
    return v


ACCOUNT_COLORS = "account_colors"  # Setting: {account_id: "#rrggbb" | ""}


def account_colors(s, config) -> dict[str, str]:
    """Effective colour per mailbox: set in the app, else ``color:`` from config.yaml."""
    from .models import Setting
    row = s.get(Setting, ACCOUNT_COLORS)
    override = row.value if row is not None and isinstance(row.value, dict) else {}
    out = {}
    for a in config.accounts:
        c = override[a.id] if a.id in override else a.color
        if c:
            out[a.id] = c
    return out
