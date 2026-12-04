"""Colour themes: the built-in palettes and themes a user describes and an AI
turns into colours. A custom theme is only a handful of checked colour values –
never CSS – and the traffic-light colours are not part of it."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata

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


ON_ACCENT = {False: "#ffffff", True: "#141416"}     # text on accent fills (app.css --on-accent)
PALE_GREY = {False: "#6e6e73", True: "#8e8e93"}     # app.css --pale-grey
PALE = 0.45                                         # how far "pale" mixes the accent with grey
ACCENT_BG = {False: 0.16, True: 0.22}               # app.css --accent-bg: accent share over the page
# the fixed status colours of app.css (text), per brightness
STATUS = {False: {"err": "#c0262d", "good-text": "#17702f", "warn": "#8a5a00"},
          True: {"err": "#ff6961", "good-text": "#32d74b", "warn": "#f0c060"}}


def _hue_sat(hex_: str) -> tuple[float, float]:
    import colorsys
    r, g, b = (int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, _l, s = colorsys.rgb_to_hls(r, g, b)
    return h * 360, s


def traffic_hue(hex_: str) -> bool:
    """Red, yellow/orange-yellow or green: reserved for the traffic light and
    warnings, so never an accent (SR6 E6-02)."""
    h, s = _hue_sat(hex_)
    if s < 0.3:
        return False
    return h < 22 or h >= 340 or 40 <= h < 70 or 85 <= h < 165


def accent_bg(v: dict, dark: bool) -> str:
    return _mix(v["bg"], v["accent"], ACCENT_BG[dark])


def pale_accent(accent: str, dark: bool) -> str:
    return _mix(accent, PALE_GREY[dark], PALE)


def _until(color: str, against: str | list[str], target: float, towards: str) -> str:
    """Moves ``color`` towards black or white until it reaches the contrast
    against every colour in ``against``."""
    against = [against] if isinstance(against, str) else against
    for step in range(0, 21):
        c = _mix(color, towards, step / 20)
        if all(contrast(c, a) >= target for a in against):
            return c
    return towards


def _bg3(v: dict) -> str:
    return _mix(v["bg2"], v["fg"], 0.06)


def _muted(v: dict) -> str:
    """Secondary text: between text and background, but readable on every surface."""
    return _until(_mix(v["fg"], v["bg"], 0.42), [v["bg"], v["bg2"], _bg3(v)], 4.5, v["fg"])


def status(v: dict, dark: bool) -> dict:
    """The red, green and amber text colours of app.css, moved just far enough
    that they stay readable on this theme's surfaces (the hue stays)."""
    towards = "#ffffff" if dark else "#000000"
    return {k: _until(c, _surfaces(v, dark), 4.5, towards) for k, c in STATUS[dark].items()}


def _surfaces(out: dict, dark: bool) -> list[str]:
    """Every background text is drawn on: page, sidebar/cards, bg3 and the
    tint of selected rows and active entries (also with "pale")."""
    return [out["bg"], out["bg2"], _bg3(out), accent_bg(out, dark),
            _mix(out["bg"], pale_accent(out["accent"], dark), ACCENT_BG[dark])]


def _accent_ok(c: str, out: dict, dark: bool) -> bool:
    """Every place the accent is drawn: links on the surfaces, button text on it
    (also in "pale"), and the accent text on its own tint (active entries)."""
    plain = [out["bg"], out["bg2"], _bg3(out)]
    for a in (c, pale_accent(c, dark)):
        ab = _mix(out["bg"], a, ACCENT_BG[dark])
        if any(contrast(a, s) < 4.5 for s in plain) or contrast(ON_ACCENT[dark], a) < 4.5:
            return False
        if contrast(_mix(out["fg"], a, 0.7), ab) < 4.5:
            return False
    return True


def _fg_ok(fg: str, surfaces: list[str]) -> bool:
    """Text 7:1 on the plain surfaces and 4.5:1 on the accent tint, and the
    secondary text of selected rows (72 % text over the tint) 4.5:1."""
    return all(contrast(fg, s) >= 7 for s in surfaces[:3]) and \
        all(contrast(fg, s) >= 4.5 and contrast(_mix(s, fg, 0.72), s) >= 4.5 for s in surfaces[3:])


def checked(raw: dict, dark: bool) -> dict:
    """Clean colour values for one brightness: only known keys and #rrggbb,
    missing ones from the default, text and accent nudged to WCAG AA on every
    surface they are drawn on (SR5 E5-10, SR6 E6-02)."""
    base = ({"accent": "#4c9bff", "tint": "#808080", "bg": "#1c1c1e", "bg2": "#242426", "line": "#3a3a3c",
             "fg": "#f2f2f7"} if dark else
            {"accent": "#0a64d8", "tint": "#808080", "bg": "#ffffff", "bg2": "#f5f5f7", "line": "#d2d2d7",
             "fg": "#1d1d1f"})
    out = dict(base)
    for k in KEYS:
        v = raw.get(k) if isinstance(raw, dict) else None
        if isinstance(v, str) and _HEX.match(v.strip()):
            out[k] = v.strip().lower()
    # red, yellow and green belong to the traffic light – never the accent
    if traffic_hue(out["accent"]):
        out["accent"] = base["accent"]
    # a light theme keeps light surfaces and a dark one dark surfaces
    if dark and _lum(out["bg"]) > 0.08:
        out["bg"] = _mix(out["bg"], "#000000", 0.8)
    if not dark and _lum(out["bg"]) < 0.75:
        out["bg"] = _mix(out["bg"], "#ffffff", 0.85)
    if contrast(out["bg2"], out["bg"]) > 1.6:
        out["bg2"] = _mix(out["bg"], out["bg2"], 0.35)
    for _ in range(10):                      # sidebars and cards as dark / light as the page
        if dark and _lum(out["bg2"]) > 0.08:
            out["bg2"] = _mix(out["bg2"], "#000000", 0.25)
        elif not dark and _lum(out["bg2"]) < 0.75:
            out["bg2"] = _mix(out["bg2"], "#ffffff", 0.25)
        else:
            break
    towards = "#ffffff" if dark else "#000000"
    away = "#000000" if dark else "#ffffff"
    for _ in range(10):
        # the text on all surfaces including the accent tint, then the accent
        # (which needs the text for its active entries); until both hold – if
        # even white / black text is not enough, the surfaces move away from it
        surfaces = _surfaces(out, dark)
        if not _fg_ok(out["fg"], surfaces):
            out["fg"] = next((f for f in (_mix(out["fg"], towards, i / 20) for i in range(21))
                              if _fg_ok(f, surfaces)), towards)
        if not _accent_ok(out["accent"], out, dark):
            out["accent"] = next((a for a in (_mix(out["accent"], towards, i / 20) for i in range(21))
                                  if _accent_ok(a, out, dark)), towards)
        if _fg_ok(out["fg"], _surfaces(out, dark)) and _accent_ok(out["accent"], out, dark):
            break
        out["bg"], out["bg2"] = _mix(out["bg"], away, 0.3), _mix(out["bg2"], away, 0.3)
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


_ID = re.compile(r"^[0-9a-f]{8}$")


def make(name: str, light: dict, dark: dict, theme_id: str | None = None) -> dict:
    """A checked theme. A stored theme keeps its id (``theme_id``), so the
    user's choice stays when the checks get stricter."""
    name = "".join(c for c in str(name or "")[:200] if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co", "Cn"))
    name = " ".join(name.split())[:40] or "Eigenes Thema"      # SR5 A5-08, SR6 A6-04
    theme = {"name": name, "light": _stable(light, False), "dark": _stable(dark, True)}
    if isinstance(theme_id, str) and _ID.match(theme_id):
        theme["id"] = theme_id
    else:
        theme["id"] = hashlib.sha256(json.dumps(theme, sort_keys=True).encode()).hexdigest()[:8]
    return theme


def clean_list(items) -> list[dict]:
    """Stored custom themes, checked again (the database is not trusted blindly)."""
    out: list[dict] = []
    seen: set[str] = set()
    # only a few entries are looked at: an imported list of 100 000 themes must
    # not cost minutes of checking (SR5 A5-01, D5-02)
    for t in (items[:MAX_CUSTOM * 4] if isinstance(items, list) else []):
        if isinstance(t, dict):
            light, dark = t.get("light"), t.get("dark")
            m = make(t.get("name", ""), light if isinstance(light, dict) else {},
                     dark if isinstance(dark, dict) else {}, t.get("id"))
            if m["id"] not in seen:
                seen.add(m["id"])
                out.append(m)
                if len(out) == MAX_CUSTOM:
                    break
    return out


def _block(v: dict, dark: bool) -> str:
    st = status(v, dark)
    return (f"--accent-src: {v['accent']}; --tint: {v['tint']}; --base-bg: {v['bg']}; --base-bg2: {v['bg2']}; "
            f"--base-bg3: {_bg3(v)}; --base-line: {v['line']}; --fg: {v['fg']}; "
            f"--muted: {_muted(v)}; --tint-amt: 0%; "
            f"--err: {st['err']}; --good-text: {st['good-text']}; --warn: {st['warn']};")


def css(theme: dict) -> str:
    """The stylesheet for one custom theme (served from /theme.css, not inline)."""
    sel = f'html[data-palette="custom:{theme["id"]}"]'
    light, dark = _block(theme["light"], False), _block(theme["dark"], True)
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
    from .assistant import json_object
    data = json_object(text)
    if data is None:
        raise ValueError("no theme in the answer")
    light, dark = data.get("light"), data.get("dark")
    return make(data.get("name", ""), light if isinstance(light, dict) else {},
                dark if isinstance(dark, dict) else {})
