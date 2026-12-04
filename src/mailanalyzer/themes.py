"""Colour themes: the built-in palettes and themes a user describes and an AI
turns into colours. A custom theme is only a handful of checked colour values –
never CSS – and the traffic-light colours are not part of it."""
from __future__ import annotations

import hashlib
import json
import re

# id, label, swatch colours (for the picker)
PALETTES: list[tuple[str, str, list[str]]] = [
    ("standard", "Standard", ["#0a64d8"]),
    ("rainbow", "Regenbogen", ["#ff3b30", "#ff9500", "#ffd60a", "#34c759", "#0a84ff", "#bf5af2"]),
    ("red", "Rot", ["#ff3b30"]),
    ("orange", "Orange", ["#ff9500"]),
    ("yellow", "Gelb", ["#ffd60a"]),
    ("green", "Grün", ["#34c759"]),
    ("blue", "Blau", ["#0a84ff"]),
    ("violet", "Violett", ["#bf5af2"]),
    ("trans", "Trans", ["#5bcefa", "#f5a9b8", "#ffffff"]),
    ("progress", "Progress", ["#000000", "#784f17", "#5bcefa", "#f5a9b8", "#ff3b30", "#ffd60a", "#0a84ff"]),
    ("graphite", "Graphit", ["#48484f"]),
    ("contrast", "Hoher Kontrast", ["#000000", "#ffffff"]),
]
PALETTE_IDS = {p[0] for p in PALETTES}
MAX_CUSTOM = 5

# the variables a custom theme may set, per brightness
KEYS = ("accent", "tint", "bg", "bg2", "line", "fg")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def valid_palette(value: str, custom: list[dict]) -> bool:
    if value in PALETTE_IDS:
        return True
    return value.startswith("custom:") and any(t.get("id") == value[7:] for t in custom)


# ------------------------------------------------------------------ contrast
def _lum(hex_: str) -> float:
    r, g, b = (int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _mix(a: str, b: str, t: float) -> str:
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


def _until(color: str, against: str, target: float, towards: str) -> str:
    """Moves ``color`` towards black or white until it reaches the contrast."""
    for step in range(0, 21):
        c = _mix(color, towards, step / 20)
        if contrast(c, against) >= target:
            return c
    return towards


def checked(raw: dict, dark: bool) -> dict:
    """Clean colour values for one brightness: only known keys and #rrggbb,
    missing ones from the default, text and accent nudged to WCAG AA."""
    base = ({"accent": "#4c9bff", "tint": "#808080", "bg": "#1c1c1e", "bg2": "#242426", "line": "#3a3a3c",
             "fg": "#f2f2f7"} if dark else
            {"accent": "#0a64d8", "tint": "#808080", "bg": "#ffffff", "bg2": "#f5f5f7", "line": "#d2d2d7",
             "fg": "#1d1d1f"})
    out = dict(base)
    for k in KEYS:
        v = raw.get(k) if isinstance(raw, dict) else None
        if isinstance(v, str) and _HEX.match(v.strip()):
            out[k] = v.strip().lower()
    # a light theme keeps light surfaces and a dark one dark surfaces
    if dark and _lum(out["bg"]) > 0.08:
        out["bg"] = _mix(out["bg"], "#000000", 0.8)
    if not dark and _lum(out["bg"]) < 0.75:
        out["bg"] = _mix(out["bg"], "#ffffff", 0.85)
    if contrast(out["bg2"], out["bg"]) > 1.6:
        out["bg2"] = _mix(out["bg"], out["bg2"], 0.35)
    out["fg"] = _until(out["fg"], out["bg"], 7.0, "#ffffff" if dark else "#000000")
    out["accent"] = _until(out["accent"], out["bg"], 4.5, "#ffffff" if dark else "#000000")
    if not dark:   # white text on accent fills (buttons)
        out["accent"] = _until(out["accent"], "#ffffff", 4.5, "#000000")
    out["line"] = out["line"] if 1.15 <= contrast(out["line"], out["bg"]) <= 3.5 else \
        _mix(out["bg"], out["fg"], 0.2)
    return out


def _stable(raw: dict, dark: bool) -> dict:
    """checked() until nothing changes – so a saved theme keeps its values and id."""
    v = checked(raw, dark)
    for _ in range(8):
        again = checked(v, dark)
        if again == v:
            break
        v = again
    return v


def make(name: str, light: dict, dark: dict) -> dict:
    name = " ".join(str(name or "").split())[:40] or "Eigenes Thema"
    theme = {"name": name, "light": _stable(light, False), "dark": _stable(dark, True)}
    theme["id"] = hashlib.sha256(json.dumps(theme, sort_keys=True).encode()).hexdigest()[:8]
    return theme


def clean_list(items) -> list[dict]:
    """Stored custom themes, checked again (the database is not trusted blindly)."""
    out = []
    for t in items if isinstance(items, list) else []:
        if isinstance(t, dict):
            m = make(t.get("name", ""), t.get("light", {}), t.get("dark", {}))
            if not any(x["id"] == m["id"] for x in out):
                out.append(m)
    return out[:MAX_CUSTOM]


def _block(v: dict) -> str:
    return (f"--accent-src: {v['accent']}; --tint: {v['tint']}; --base-bg: {v['bg']}; --base-bg2: {v['bg2']}; "
            f"--base-bg3: {_mix(v['bg2'], v['fg'], 0.06)}; --base-line: {v['line']}; --fg: {v['fg']}; "
            f"--muted: {_mix(v['fg'], v['bg'], 0.42)}; --tint-amt: 0%;")


def css(theme: dict) -> str:
    """The stylesheet for one custom theme (served from /theme.css, not inline)."""
    sel = f'html[data-palette="custom:{theme["id"]}"]'
    light, dark = _block(theme["light"]), _block(theme["dark"])
    return (f"{sel} {{ {light} }}\n"
            f"html.theme-dark{sel[4:]} {{ {dark} }}\n"
            f"@media (prefers-color-scheme: dark) {{ html.theme-system{sel[4:]} {{ {dark} }} }}\n")


# ------------------------------------------------------------------ AI
AI_SYSTEM = (
    "You design colour themes for a calm, functional mail app. Answer with JSON only, no prose: "
    '{"name": "<2-4 words>", "light": {"accent": "#rrggbb", "tint": "#rrggbb", "bg": "#rrggbb", '
    '"bg2": "#rrggbb", "line": "#rrggbb", "fg": "#rrggbb"}, "dark": {same keys}}. '
    "accent: links, buttons and selection. tint: a colour that faintly tints surfaces. bg: page background, "
    "bg2: sidebars and cards (slightly different from bg), line: borders, fg: text. Light theme: very light "
    "backgrounds and dark text; dark theme: very dark backgrounds and light text. Keep it quiet and readable; "
    "never use red, yellow or green as the accent (they are reserved for warnings). The name is in {lang}.")


def parse_ai(text: str) -> dict:
    """The AI's answer → a checked theme. Anything but the colour values is ignored."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("no theme in the answer")
    data = json.loads(m.group(0))
    if not isinstance(data, dict):
        raise ValueError("no theme in the answer")
    return make(data.get("name", ""), data.get("light") or {}, data.get("dark") or {})
