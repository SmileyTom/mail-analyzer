"""Draws the profile pictures that come with the app (web/static/avatars).

Usage (dev only):  python3 tools/make_avatars.py [--sheet DIR]

Every picture is 64 x 64, fills the square (the page cuts it round) and moves only with SMIL:
no stylesheet and no script inside, so it runs as an <img> under the app's content security
policy. A moving picture gets a still twin, <key>.still.svg – the same file without what moves
it. ``--sheet DIR`` also writes a page with all of them into DIR. The list of pictures is
repeated in avatars.BUILTIN (tests/test_avatars.py keeps the two the same).
"""
from __future__ import annotations

import math
import pathlib
import re
import sys

OUT = pathlib.Path(__file__).resolve().parent.parent / "src/mailanalyzer/web/static/avatars"
INK = "#26264a"
TAN, TAN2, BLACK, WHITE, PINK = "#a9693b", "#7c4b29", "#2a2522", "#f4efe6", "#f28b9b"   # Maja as on the Shuttle stage


def eye(x, y, r=2.4, c=INK):
    return (f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/>'
            f'<circle cx="{x + r * .35:.2f}" cy="{y - r * .35:.2f}" r="{r * .35:.2f}" fill="#fff"/>')


def smile(x, y, w=8, d=3, c=INK, sw=1.8):
    return (f'<path d="M{x - w / 2} {y} q{w / 2} {d} {w} 0" fill="none" stroke="{c}" stroke-width="{sw}" '
            f'stroke-linecap="round"/>')


def bg(c):
    return f'<rect width="64" height="64" fill="{c}"/>'


# ------------------------------------------------------------------ Maja
def maja_head(tongue=False, mouth=True):
    """Front view: tan head, white blaze and muzzle, long hanging ears."""
    out = [
        # ears, behind the head
        f'<path d="M17 20 q-9 6 -7 27 q1 7 7 5 q6 -8 6 -27z" fill="{TAN2}"/>',
        f'<path d="M47 20 q9 6 7 27 q-1 7 -7 5 q-6 -8 -6 -27z" fill="{TAN2}"/>',
        f'<ellipse cx="32" cy="29" rx="16" ry="17" fill="{TAN}"/>',
        f'<path d="M30 12.5 q2 -1 4 0 q1 10 3 15 q7 3 7 12 a12 10 0 0 1 -24 0 q0 -9 7 -12 q2 -5 3 -15z" fill="{WHITE}"/>',
        f'<ellipse cx="32" cy="37.5" rx="4.6" ry="3.3" fill="{BLACK}"/>',
        f'<ellipse cx="30.6" cy="36.4" rx="1.3" ry=".7" fill="#fff" opacity=".5"/>',
        eye(24, 27, 2.7, "#3b2314"), eye(40, 27, 2.7, "#3b2314"),
        f'<path d="M20.5 22.5 q3.5 -2 6 -.5 M43.5 22.5 q-3.5 -2 -6 -.5" fill="none" stroke="{TAN2}" stroke-width="1.4" stroke-linecap="round"/>',
    ]
    if mouth:
        if tongue:
            out.append(f'<path d="M29.5 44.5 h5 v3 a2.5 2.5 0 0 1 -5 0z" fill="{PINK}"/>')
        out.append(f'<path d="M32 40.8 v3 M32 43.8 q-3.5 3.5 -7 .8 M32 43.8 q3.5 3.5 7 .8" fill="none" stroke="{BLACK}" '
                   f'stroke-width="1.5" stroke-linecap="round"/>')
    return "".join(out)


def maja_chest():
    return (f'<path d="M19 44 q13 10 26 0 l5 20 h-36z" fill="{WHITE}"/>'
            f'<path d="M14 64 l3 -12 q-6 2 -9 12z M50 64 l-3 -12 q6 2 9 12z" fill="{BLACK}"/>'
            f'<path d="M20.5 51 q11.5 7 23 0 l.8 3.6 q-12.3 7 -24.6 0z" fill="#1e3a5f"/>'
            f'<circle cx="32" cy="58.6" r="2.4" fill="#f59e0b"/>')


def santa_hat(dx=0, dy=0):
    return (f'<g transform="translate({dx} {dy})"><path d="M18 15 Q23 -3 40 2 Q53 7 55 24 Q50 14 46 15z" fill="#dc2626"/>'
            f'<rect x="14.5" y="12" width="35" height="7.5" rx="3.75" fill="#fff"/>'
            f'<circle cx="55" cy="25" r="4.2" fill="#fff"/></g>')


def z(x, y, s, begin):
    return (f'<path d="M{x} {y} h{s} l-{s} {s * 1.2:.1f} h{s}" fill="none" stroke="#5b6b8c" stroke-width="{max(1.2, s / 3.2):.1f}" '
            f'stroke-linecap="round" stroke-linejoin="round" opacity=".9">'
            f'<animate attributeName="opacity" values="0;.9;.9;0" keyTimes="0;.2;.7;1" dur="3s" begin="{begin}s" '
            f'repeatCount="indefinite"/></path>')


def scallop(cx, cy, r, n, rr, fill):
    return "".join(f'<circle cx="{cx + r * math.cos(2 * math.pi * i / n):.2f}" cy="{cy + r * math.sin(2 * math.pi * i / n):.2f}" '
                   f'r="{rr}" fill="{fill}"/>' for i in range(n))


def keys():
    out = []
    for row, y in enumerate((45.5, 50.5)):
        for i in range(8):
            out.append(f'<rect x="{11.5 + i * 5.3 + row * 1.2:.1f}" y="{y}" width="3.8" height="3.4" rx=".8" fill="#d1d5db"/>')
    return "".join(out)


def stars(points):
    return "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#fff" opacity=".85"/>' for x, y, r in points)


BEAM = "#4a2c17"

# name: (label, animated, svg body)
PICTURES: dict[str, tuple[str, str]] = {
    # ------------------------------------------------------------ mail and security
    "brief-brille": ("Brief mit Brille", bg("#cfe8ff") + (
        f'<rect x="9" y="14" width="46" height="38" rx="4" fill="#fff" stroke="{INK}" stroke-width="2"/>'
        f'<path d="M10 17 L32 31 L54 17" fill="none" stroke="{INK}" stroke-width="2" stroke-linejoin="round"/>'
        f'<circle cx="24" cy="38" r="5.5" fill="#e0f2fe" stroke="{INK}" stroke-width="2"/>'
        f'<circle cx="40" cy="38" r="5.5" fill="#e0f2fe" stroke="{INK}" stroke-width="2"/>'
        f'<path d="M29.5 38 h5" stroke="{INK}" stroke-width="2"/>'
        + eye(24, 38.5, 1.8) + eye(40, 38.5, 1.8) + smile(32, 46.5, 8, 2.5))),
    "ampel": ("Ampel", bg("#33415c") + (
        '<rect x="29" y="52" width="6" height="12" fill="#1b2233"/>'
        '<rect x="20" y="5" width="24" height="50" rx="9" fill="#1b2233" stroke="#0c0f18" stroke-width="2"/>'
        '<circle cx="32" cy="16" r="6.5" fill="#ff5a4f" opacity=".18"><animate attributeName="opacity" calcMode="discrete" '
        'values=".18;.18;1" keyTimes="0;.4;.7" dur="5s" repeatCount="indefinite"/></circle>'
        '<circle cx="32" cy="30" r="6.5" fill="#ffc93c" opacity=".18"><animate attributeName="opacity" calcMode="discrete" '
        'values=".18;1;.18" keyTimes="0;.4;.7" dur="5s" repeatCount="indefinite"/></circle>'
        '<circle cx="32" cy="44" r="6.5" fill="#3ddc84"><animate attributeName="opacity" calcMode="discrete" '
        'values="1;.18;.18" keyTimes="0;.4;.7" dur="5s" repeatCount="indefinite"/></circle>')),
    "eule": ("Postmaster-Eule", bg("#3b2f5c") + stars([(8, 10, 1), (55, 14, 1.2), (50, 50, .9), (10, 46, 1)]) + (
        '<path d="M17 20 l2 -10 l8 7z M47 20 l-2 -10 l-8 7z" fill="#8a5a3a"/>'
        '<ellipse cx="32" cy="37" rx="18" ry="21" fill="#a9744f"/>'
        '<ellipse cx="32" cy="45" rx="11" ry="12" fill="#e8cfa8"/>'
        '<path d="M27 42 q2.5 2 5 0 M32 42 q2.5 2 5 0 M29.5 47 q2.5 2 5 0" fill="none" stroke="#a9744f" stroke-width="1.3"/>'
        '<circle cx="24" cy="30" r="8" fill="#fff"/><circle cx="40" cy="30" r="8" fill="#fff"/>'
        + eye(25, 30, 3.6) + eye(39, 30, 3.6) +
        '<path d="M29 35 h6 l-3 5z" fill="#f5a623"/>'
        '<path d="M16 19 q16 -15 32 0z" fill="#1e3a8a"/><rect x="13" y="17.5" width="38" height="4" rx="2" fill="#172554"/>'
        '<rect x="28.5" y="10.5" width="7" height="5" rx=".8" fill="#fde68a"/>'
        '<path d="M28.5 10.8 l3.5 2.6 l3.5 -2.6" fill="none" stroke="#1e3a8a" stroke-width=".8"/>')),
    "taube": ("Brieftaube", bg("#bfe3f5") + (
        '<ellipse cx="14" cy="14" rx="9" ry="4" fill="#fff" opacity=".8"/><ellipse cx="50" cy="52" rx="10" ry="4" fill="#fff" opacity=".8"/>'
        '<path d="M17 34 l-12 -5 l3 11z" fill="#dfe5ea"/>'
        '<ellipse cx="30" cy="36" rx="15" ry="10" fill="#f4f6f8"/>'
        '<circle cx="44" cy="27" r="7.5" fill="#f4f6f8"/>'
        '<path d="M50.5 25 l6.5 2.5 l-6.5 2.5z" fill="#f5a623"/>' + eye(45.5, 25.5, 1.8) +
        f'<rect x="24" y="45" width="13" height="9" rx="1" fill="#fff" stroke="{INK}" stroke-width="1.3"/>'
        f'<path d="M24 45.5 l6.5 4.5 l6.5 -4.5" fill="none" stroke="{INK}" stroke-width="1.3"/>'
        '<path d="M22 35 q6 -22 20 -6 q-8 8 -20 6z" fill="#cfd8df"><animateTransform attributeName="transform" type="rotate" '
        'values="0 24 35;-32 24 35;0 24 35" dur=".7s" repeatCount="indefinite"/></path>')),
    "fisch": ("Fisch am Haken", bg("#0e7490") + (
        '<path d="M0 10 q8 -4 16 0 t16 0 t16 0 t16 0 V0 H0z" fill="#22d3ee" opacity=".35"/>'
        '<path d="M26 0 V30 a6.5 6.5 0 0 1 -13 0" fill="none" stroke="#e5e7eb" stroke-width="2.6" stroke-linecap="round"/>'
        '<path d="M13 30 l-2.5 3.5 l5 0z" fill="#e5e7eb"/>'
        '<path d="M52 43 l9 -8 v16z" fill="#ea580c"/>'
        '<ellipse cx="42" cy="43" rx="14" ry="9" fill="#fb923c"/>'
        '<path d="M40 35 q5 -6 9 0z" fill="#ea580c"/>'
        '<path d="M44 40 q3 3 0 6" fill="none" stroke="#ea580c" stroke-width="1.5"/>'
        '<circle cx="34" cy="40.5" r="3.6" fill="#fff"/>' + eye(33.2, 40.2, 1.9) +
        f'<path d="M30.5 36 l7 1.2" stroke="{INK}" stroke-width="1.6" stroke-linecap="round"/>'
        f'<path d="M30 47 q2.5 -1.2 4.5 .3" fill="none" stroke="{INK}" stroke-width="1.5" stroke-linecap="round"/>'
        '<circle cx="23" cy="44" r="1.6" fill="none" stroke="#a5f3fc" stroke-width="1"/>'
        '<circle cx="20" cy="50" r="1" fill="none" stroke="#a5f3fc" stroke-width="1"/>')),
    "schloss": ("Schloss", bg("#fde68a") + (
        '<path d="M22 30 V21 a10 10 0 0 1 20 0 V30" fill="none" stroke="#6b7280" stroke-width="5.5"/>'
        '<rect x="13" y="28" width="38" height="29" rx="7" fill="#f59e0b" stroke="#b45309" stroke-width="2"/>'
        + eye(25.5, 40, 2.6) + eye(38.5, 40, 2.6) + smile(32, 46.5, 10, 4))),
    "schluessel": ("Schlüssel", bg("#c7f9cc") + (
        '<g stroke="#b45309" stroke-width="1.8" fill="#fbbf24"><rect x="29" y="33" width="6" height="25" rx="1.5"/>'
        '<rect x="35" y="44" width="7" height="4.5" rx="1"/><rect x="35" y="52" width="5" height="4.5" rx="1"/>'
        '<circle cx="32" cy="21" r="14"/></g>'
        + eye(27, 19.5, 2.3) + eye(37, 19.5, 2.3) + smile(32, 25.5, 9, 3.5))),
    "siegel": ("Wachssiegel", bg("#f5e6c8") + (
        '<path d="M8 20 h48 M8 28 h48 M8 36 h48 M8 44 h48" stroke="#e3cfa3" stroke-width="1.5"/>'
        + scallop(32, 32, 16.5, 13, 5.2, "#b91c1c") +
        '<circle cx="32" cy="32" r="17" fill="#b91c1c"/><circle cx="32" cy="32" r="12.5" fill="#dc2626"/>'
        '<path d="M25 32.5 l5 5 l10 -11" fill="none" stroke="#fee2e2" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>'
        '<ellipse cx="25" cy="24" rx="4" ry="2" fill="#fff" opacity=".25" transform="rotate(-35 25 24)"/>')),
    "geist": ("Mailer-Daemon", bg("#312e81") + stars([(9, 12, 1), (54, 10, 1.1), (56, 44, .9), (7, 50, .9)]) + (
        '<g><animateTransform attributeName="transform" type="translate" values="0 1.5;0 -2.5;0 1.5" dur="2.6s" '
        'repeatCount="indefinite" calcMode="spline" keySplines=".4 0 .6 1;.4 0 .6 1"/>'
        '<path d="M21 16 l3 -8 l4 6z M43 16 l-3 -8 l-4 6z" fill="#f87171"/>'
        '<path d="M16 54 V28 a16 16 0 0 1 32 0 V54 l-5.3 -5 l-5.4 5 l-5.3 -5 l-5.3 5 l-5.4 -5z" fill="#f8fafc"/>'
        f'<ellipse cx="26" cy="27" rx="2.6" ry="3.6" fill="{INK}"/><ellipse cx="38" cy="27" rx="2.6" ry="3.6" fill="{INK}"/>'
        f'<ellipse cx="32" cy="34" rx="2" ry="1.6" fill="{INK}"/>'
        f'<g transform="rotate(-8 32 43)"><rect x="24.5" y="38.5" width="15" height="10" rx="1" fill="#fde68a" stroke="{INK}" stroke-width="1.3"/>'
        f'<path d="M24.5 39 l7.5 5 l7.5 -5" fill="none" stroke="{INK}" stroke-width="1.3"/></g>'
        '<path d="M43 44 l6 -3 M43 47.5 l6 0" stroke="#f87171" stroke-width="1.6" stroke-linecap="round"/></g>')),
    "at": ("@-Figur", bg("#fecdd3") + (
        '<path d="M41.5 23.5 V35 a5 5 0 0 0 10 0 V32 a19.5 19.5 0 1 0 -8.5 16" fill="none" stroke="#be123c" stroke-width="4.6" '
        'stroke-linecap="round"/><circle cx="32" cy="32" r="9.5" fill="#fff1f2" stroke="#be123c" stroke-width="4.6"/>'
        + eye(28.6, 30.5, 1.8) + eye(35.4, 30.5, 1.8) + smile(32, 34.8, 6, 2.2, sw=1.5))),
    "roboter": ("Roboter", bg("#d1fae5") + (
        '<path d="M32 8 V17" stroke="#475569" stroke-width="2.5"/><circle cx="32" cy="7" r="3.5" fill="#ef4444"/>'
        '<rect x="8" y="24" width="6" height="11" rx="2" fill="#64748b"/><rect x="50" y="24" width="6" height="11" rx="2" fill="#64748b"/>'
        '<rect x="22" y="45" width="20" height="19" rx="4" fill="#64748b"/>'
        '<rect x="13" y="16" width="38" height="29" rx="8" fill="#94a3b8" stroke="#475569" stroke-width="2"/>'
        '<ellipse cx="24" cy="28" rx="5.5" ry="5.5" fill="#22d3ee" stroke="#0e7490" stroke-width="1.5">'
        '<animate attributeName="ry" values="5.5;5.5;.6;5.5" keyTimes="0;.9;.95;1" dur="4s" repeatCount="indefinite"/></ellipse>'
        '<ellipse cx="40" cy="28" rx="5.5" ry="5.5" fill="#22d3ee" stroke="#0e7490" stroke-width="1.5">'
        '<animate attributeName="ry" values="5.5;5.5;.6;5.5" keyTimes="0;.9;.95;1" dur="4s" repeatCount="indefinite"/></ellipse>'
        '<rect x="23" y="36.5" width="18" height="4.5" rx="1.5" fill="#f8fafc" stroke="#475569" stroke-width="1.3"/>'
        '<path d="M27.5 36.5 v4.5 M32 36.5 v4.5 M36.5 36.5 v4.5" stroke="#475569" stroke-width="1.1"/>')),
    "eingabe": ("Eingabezeile", bg("#0f172a") + (
        '<rect x="7" y="11" width="50" height="42" rx="6" fill="#111827" stroke="#334155" stroke-width="2"/>'
        '<path d="M7 22 h50" stroke="#334155" stroke-width="2"/>'
        '<circle cx="14" cy="16.5" r="2" fill="#ef4444"/><circle cx="20.5" cy="16.5" r="2" fill="#f59e0b"/><circle cx="27" cy="16.5" r="2" fill="#22c55e"/>'
        '<path d="M15 30 l9 6.5 l-9 6.5" fill="none" stroke="#22c55e" stroke-width="3.8" stroke-linecap="round" stroke-linejoin="round"/>'
        '<rect x="29" y="40" width="12" height="4" rx="1" fill="#22c55e"><animate attributeName="opacity" calcMode="discrete" '
        'values="1;0" keyTimes="0;.55" dur="1.1s" repeatCount="indefinite"/></rect>')),
    "ente": ("Gummiente", bg("#bae6fd") + (
        '<ellipse cx="29" cy="43" rx="19" ry="13" fill="#facc15"/><path d="M10 40 l-5 -7 l9 2z" fill="#facc15"/>'
        '<circle cx="40" cy="24" r="11.5" fill="#facc15"/>'
        '<ellipse cx="52.5" cy="27" rx="6.5" ry="3.4" fill="#f97316"/><path d="M47 27.5 h11.5" stroke="#c2410c" stroke-width="1"/>'
        + eye(43, 21, 2.4) +
        '<path d="M18 41 q9 -9 18 0 q-9 8 -18 0z" fill="#eab308"/>'
        '<path d="M0 55 q8 -5 16 0 t16 0 t16 0 t16 0 V64 H0z" fill="#38bdf8"/>')),
    "katze": ("Katze auf der Tastatur", bg("#e9d5ff") + (
        '<path d="M19 20 l2 -15 l10 9z M45 20 l-2 -15 l-10 9z" fill="#9ca3af"/>'
        '<path d="M21.5 16 l1 -7 l5 4.5z M42.5 16 l-1 -7 l-5 4.5z" fill="#f9a8d4"/>'
        '<path d="M15 30 l-6 2 l5 2 l-5 4 l8 0z M49 30 l6 2 l-5 2 l5 4 l-8 0z" fill="#9ca3af"/>'
        '<circle cx="32" cy="26" r="15" fill="#9ca3af"/>'
        '<path d="M32 12 v6 M27 13 l1.5 5 M37 13 l-1.5 5" stroke="#6b7280" stroke-width="1.6" stroke-linecap="round"/>'
        '<ellipse cx="32" cy="32" rx="7" ry="5" fill="#e5e7eb"/>'
        '<ellipse cx="25.5" cy="25" rx="3" ry="3.6" fill="#a3e635"/><ellipse cx="38.5" cy="25" rx="3" ry="3.6" fill="#a3e635"/>'
        f'<ellipse cx="25.5" cy="25" rx="1" ry="3" fill="{INK}"/><ellipse cx="38.5" cy="25" rx="1" ry="3" fill="{INK}"/>'
        '<path d="M30.3 29.5 h3.4 l-1.7 2z" fill="#f472b6"/>'
        f'<path d="M32 31.5 v1.5 q-2 2 -4 .5 M32 33 q2 2 4 .5" fill="none" stroke="{INK}" stroke-width="1.1" stroke-linecap="round"/>'
        '<path d="M24 31 l-9 -1 M24 33 l-9 2 M40 31 l9 -1 M40 33 l9 2" stroke="#f3f4f6" stroke-width="1" stroke-linecap="round"/>'
        '<rect x="7" y="42" width="50" height="16" rx="3.5" fill="#374151"/>' + keys() +
        '<ellipse cx="21" cy="43" rx="5.5" ry="3.8" fill="#d1d5db"/><ellipse cx="43" cy="43" rx="5.5" ry="3.8" fill="#d1d5db"/>')),
    "kaffee": ("Kaffeetasse", bg("#fed7aa") + (
        '<ellipse cx="31" cy="57" rx="22" ry="3.5" fill="#fdba74"/>'
        f'<path d="M45 34 h3.5 a6 6 0 0 1 0 12 h-4" fill="none" stroke="{INK}" stroke-width="2.6"/>'
        f'<path d="M15 30 H45 V45 a10 10 0 0 1 -10 10 H25 a10 10 0 0 1 -10 -10z" fill="#fff" stroke="{INK}" stroke-width="2"/>'
        f'<ellipse cx="30" cy="30" rx="15" ry="3.4" fill="#7c4a2d" stroke="{INK}" stroke-width="2"/>'
        + eye(25, 41, 2.2) + eye(35, 41, 2.2) + smile(30, 46, 8, 3) +
        '<g fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round">'
        '<path d="M24 24 q-3.5 -4 0 -8 q3.5 -4 0 -8" opacity=".85"><animate attributeName="opacity" values="0;.9;0" dur="2.4s" repeatCount="indefinite"/>'
        '<animateTransform attributeName="transform" type="translate" values="0 3;0 -3" dur="2.4s" repeatCount="indefinite"/></path>'
        '<path d="M36 24 q-3.5 -4 0 -8 q3.5 -4 0 -8" opacity=".85"><animate attributeName="opacity" values="0;.9;0" dur="2.4s" begin="1.2s" repeatCount="indefinite"/>'
        '<animateTransform attributeName="transform" type="translate" values="0 3;0 -3" dur="2.4s" begin="1.2s" repeatCount="indefinite"/></path></g>')),
    "rakete": ("Rakete", bg("#1e1b4b") + stars([(10, 12, 1.1), (52, 8, .9), (56, 30, 1.2), (8, 40, .9), (20, 56, 1), (46, 56, .8)]) + (
        '<g transform="rotate(38 32 32)">'
        '<path d="M26 44 q6 16 12 0z" fill="#f59e0b"><animate attributeName="d" values="M26 44 q6 16 12 0z;M26 44 q6 22 12 0z;M26 44 q6 16 12 0z" '
        'dur=".35s" repeatCount="indefinite"/></path>'
        '<path d="M29 44 q3 8 6 0z" fill="#fde68a"/>'
        '<path d="M22 32 l-8 13 l8 -2z M42 32 l8 13 l-8 -2z" fill="#ef4444"/>'
        '<path d="M32 6 q10 12 10 34 H22 q0 -22 10 -34z" fill="#f1f5f9"/>'
        '<path d="M32 6 q4.5 5 7 12 h-14 q2.5 -7 7 -12z" fill="#ef4444"/>'
        '<circle cx="32" cy="27" r="5" fill="#38bdf8" stroke="#475569" stroke-width="2"/>'
        '<rect x="25" y="40" width="14" height="4" rx="1" fill="#64748b"/></g>')),
    "triebwagen": ("Triebwagen", bg("#c8e6f0") + (
        '<ellipse cx="13" cy="15" rx="8" ry="3" fill="#fff" opacity=".8"/>'
        '<rect y="54" width="64" height="10" fill="#a3b18a"/>'
        '<path d="M0 9 H64" stroke="#475569" stroke-width="1.3"/>'
        '<path d="M25 22 L32 10 L39 22 M27.5 10 H36.5" fill="none" stroke="#475569" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>'
        '<rect x="20" y="19.5" width="24" height="3.5" rx="1.5" fill="#94a3b8"/>'
        '<rect x="12" y="45" width="40" height="4" fill="#475569"/>'
        '<rect x="7" y="22" width="50" height="24" rx="8" fill="#f8fafc" stroke="#334155" stroke-width="1.7"/>'
        '<rect x="7.9" y="37" width="48.2" height="4.2" fill="#2563eb"/>'
        '<g fill="#7dd3fc" stroke="#334155" stroke-width="1.1"><rect x="12" y="27" width="8.5" height="8" rx="1.6"/>'
        '<rect x="23" y="27" width="8.5" height="8" rx="1.6"/><rect x="34" y="27" width="8.5" height="8" rx="1.6"/>'
        '<path d="M45.5 27 h4.5 q3.5 .5 4 4 v4 h-8.5z"/></g>'
        '<circle cx="53.6" cy="43.2" r="1.4" fill="#fde047"/>'
        '<g fill="#1f2937"><circle cx="17" cy="50.5" r="3.4"/><circle cx="25.5" cy="50.5" r="3.4"/>'
        '<circle cx="38.5" cy="50.5" r="3.4"/><circle cx="47" cy="50.5" r="3.4"/></g>'
        '<g fill="#94a3b8"><circle cx="17" cy="50.5" r="1.1"/><circle cx="25.5" cy="50.5" r="1.1"/>'
        '<circle cx="38.5" cy="50.5" r="1.1"/><circle cx="47" cy="50.5" r="1.1"/></g>'
        '<path d="M0 54.6 H64" stroke="#64748b" stroke-width="1.8"/>'
        '<path d="M4 57 h5 M16 57 h5 M28 57 h5 M40 57 h5 M52 57 h5" stroke="#7c6a55" stroke-width="2"/>')),
    # ------------------------------------------------------------ Maja
    "maja": ("Maja", bg("#a7d8c9") + maja_chest() + maja_head(tongue=True)),
    "maja-muetze": ("Maja mit Mütze", bg("#1f6f50") + stars([(7, 30, 1.2), (57, 44, 1.1), (9, 54, .9), (10, 8, 1), (58, 8, .9)])
                    + f'<g transform="translate(0 5)">{maja_chest()}{maja_head()}</g>' + santa_hat(0, 4)),
    "maja-schlaeft": ("Maja schläft", bg("#fbe4c9") + (
        '<ellipse cx="32" cy="45" rx="29" ry="14" fill="#3d5a80"/>'
        '<ellipse cx="32" cy="42" rx="24" ry="10" fill="#f2b84b"/>'
        '<path d="M12 42 q20 -6 40 0" fill="none" stroke="#2f6f5e" stroke-width="3"/>'
        f'<ellipse cx="36" cy="36" rx="18" ry="10" fill="{WHITE}"/>'
        f'<path d="M24 31 q12 -9 26 -1 q3 5 -2 9 q-12 -5 -24 -8z" fill="{BLACK}"/>'
        f'<path d="M52 38 q6 2 4 8 q-5 1 -7 -4z" fill="{TAN}"/>'
        f'<ellipse cx="20" cy="39" rx="10" ry="7.5" fill="{TAN}"/>'
        f'<path d="M10.5 41 q-1 -6 6 -7 q4 2 3 8 q-5 4 -9 -1z" fill="{WHITE}"/>'
        f'<ellipse cx="11.6" cy="40" rx="2.4" ry="2" fill="{BLACK}"/>'
        f'<path d="M17.5 37.5 q2 1.6 4 0" fill="none" stroke="{BLACK}" stroke-width="1.4" stroke-linecap="round"/>'
        f'<ellipse cx="26" cy="41.5" rx="4.6" ry="8" fill="{TAN2}" transform="rotate(-18 26 41.5)"/>'
        '<path d="M3 46 a29 14 0 0 0 58 0 v3 a29 13 0 0 1 -58 0z" fill="#2f4a6d"/>'
        + z(30, 20, 4, 0) + z(38, 12, 5.5, .6) + z(48, 3, 7, 1.2))),
    "maja-spuernase": ("Maja schnuppert", bg("#c7e59f") + (
        f'<path d="M10 36 L36 42 L40 64 H4z" fill="{WHITE}"/><path d="M4 64 L9 38 L19 41 L15 64z" fill="{BLACK}"/>'
        f'<path d="M12.5 36.5 L35 42.5" stroke="#1e3a5f" stroke-width="5" stroke-linecap="round"/>'
        '<circle cx="24" cy="45" r="2.4" fill="#f59e0b"/>'
        f'<g transform="rotate(-14 26 28)"><circle cx="26" cy="27" r="13.5" fill="{TAN}"/>'
        f'<path d="M31 18.5 L52 23 q5 1.5 5 6 v2.5 q0 5 -6 5 L30 40z" fill="{WHITE}"/>'
        f'<path d="M31 18.5 L46 21.7 L37 25 L30 27z" fill="{TAN}"/>'
        f'<ellipse cx="55.5" cy="26.5" rx="3.6" ry="3.2" fill="{BLACK}"/>'
        f'<path d="M37 35.5 L52 34.5" stroke="{BLACK}" stroke-width="1.3" stroke-linecap="round"/>'
        + eye(32.5, 24.5, 2.5, "#3b2314") +
        f'<path d="M19 17 q-9 5 -7 25 q2 8 8 4 q6 -10 6 -27z" fill="{TAN2}"/></g>'
        '<path d="M57 10 q2 -3 0 -6 M61 14 q3 -2 2 -6 M52 9 q0 -3 -2 -5" fill="none" stroke="#5b8a3a" stroke-width="1.6" stroke-linecap="round"/>')),
    "maja-post": ("Maja bringt Post", bg("#ffd6a5") + maja_chest() + (
        '<g><animateTransform attributeName="transform" type="rotate" values="-5 32 50;5 32 50;-5 32 50" dur="2.8s" '
        'repeatCount="indefinite" calcMode="spline" keySplines=".4 0 .6 1;.4 0 .6 1"/>' + maja_head(mouth=False) +
        f'<rect x="20.5" y="40.5" width="23" height="14" rx="1.5" fill="#fff" stroke="{INK}" stroke-width="1.6"/>'
        f'<path d="M21 41 l11 7.5 l11 -7.5" fill="none" stroke="{INK}" stroke-width="1.6" stroke-linejoin="round"/>'
        '<circle cx="39.5" cy="50.5" r="1.8" fill="#dc2626"/></g>')),
    # ------------------------------------------------------------ others
    "fachwerkhaus": ("Fachwerkhaus", bg("#bfe3f5") + (
        '<ellipse cx="50" cy="12" rx="8" ry="3.5" fill="#fff" opacity=".8"/>'
        '<rect y="55" width="64" height="9" fill="#86c06c"/>'
        '<rect x="41" y="10" width="6" height="12" fill="#9a3412"/><rect x="40" y="9" width="8" height="2.5" fill="#7c2d12"/>'
        '<path d="M13 31 L32 11 L51 31 V56 H13z" fill="#fbf3df"/>'
        f'<g fill="none" stroke="{BEAM}" stroke-width="2.3" stroke-linecap="square">'
        '<path d="M14 31 H50 M14 43 H50 M14 56 H50 M14 31 V56 M26 31 V56 M38 31 V56 M50 31 V56"/>'
        '<path d="M32 14 V31 M32 21 L23 31 M32 21 L41 31"/>'
        '<path d="M26 31 L38 43 M38 31 L26 43"/>'
        '<path d="M14 56 L21 43 M50 56 L43 43"/></g>'
        f'<rect x="16.8" y="34" width="6.4" height="6.5" fill="#7dd3fc" stroke="{BEAM}" stroke-width="1.2"/>'
        f'<rect x="40.8" y="34" width="6.4" height="6.5" fill="#7dd3fc" stroke="{BEAM}" stroke-width="1.2"/>'
        f'<path d="M20 34 v6.5 M44 34 v6.5" stroke="{BEAM}" stroke-width="1"/>'
        '<rect x="16.3" y="40.3" width="7.4" height="1.8" fill="#15803d"/><rect x="40.3" y="40.3" width="7.4" height="1.8" fill="#15803d"/>'
        '<circle cx="18" cy="40.3" r="1" fill="#ef4444"/><circle cx="21.8" cy="40.3" r="1" fill="#ef4444"/>'
        '<circle cx="42" cy="40.3" r="1" fill="#ef4444"/><circle cx="45.8" cy="40.3" r="1" fill="#ef4444"/>'
        f'<path d="M28.5 56 V48 a3.5 3.5 0 0 1 7 0 V56z" fill="#7c4a2d" stroke="{BEAM}" stroke-width="1.2"/>'
        '<circle cx="33.8" cy="51.5" r=".8" fill="#fbbf24"/>'
        '<path d="M9 33 L32 9 L55 33" fill="none" stroke="#b4532a" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"/>')),
    "pinguin": ("Pinguin mit Mütze", bg("#dbeafe") + (
        '<ellipse cx="24" cy="59" rx="7" ry="3.2" fill="#f97316"/><ellipse cx="40" cy="59" rx="7" ry="3.2" fill="#f97316"/>'
        '<ellipse cx="32" cy="39" rx="17" ry="21" fill="#1f2937"/>'
        '<ellipse cx="14.5" cy="42" rx="3.5" ry="9" fill="#1f2937" transform="rotate(14 14.5 42)"/>'
        '<ellipse cx="49.5" cy="42" rx="3.5" ry="9" fill="#1f2937" transform="rotate(-14 49.5 42)"/>'
        '<ellipse cx="32" cy="44" rx="11" ry="14.5" fill="#fff"/>'
        '<circle cx="26" cy="29" r="4.6" fill="#fff"/><circle cx="38" cy="29" r="4.6" fill="#fff"/>'
        + eye(26.6, 29.4, 2.2) + eye(37.4, 29.4, 2.2) +
        '<path d="M28 34 h8 l-4 5z" fill="#f97316"/>'
        '<path d="M20 20 L33 1 L44 20z" fill="#dc2626"/><rect x="17" y="17.5" width="30" height="6" rx="3" fill="#fff"/>'
        '<circle cx="33" cy="2.5" r="3.4" fill="#fff"/>')),
    "diskette": ("Diskette", bg("#ddd6fe") + (
        '<path d="M11 11 H47 L53 17 V53 H11z" fill="#3b82f6" stroke="#1e3a8a" stroke-width="2" stroke-linejoin="round"/>'
        '<rect x="21" y="11.5" width="21" height="13" fill="#cbd5e1"/><rect x="34" y="13.5" width="5" height="9" fill="#64748b"/>'
        '<rect x="17" y="31" width="30" height="22" fill="#fff"/>'
        + eye(26.5, 40, 2.3) + eye(37.5, 40, 2.3) + smile(32, 45.5, 9, 3.5))),
    "kaefer": ("Käfer", bg("#d9f99d") + (
        f'<path d="M19 30 l-9 -4 M18 38 l-10 1 M20 46 l-9 5 M45 30 l9 -4 M46 38 l10 1 M44 46 l9 5 M28 12 q-3 -6 -8 -6 M36 12 q3 -6 8 -6" '
        f'fill="none" stroke="{INK}" stroke-width="2.2" stroke-linecap="round"/>'
        f'<circle cx="32" cy="18" r="8.5" fill="{INK}"/>'
        '<ellipse cx="32" cy="38" rx="14.5" ry="17" fill="#ef4444"/>'
        f'<path d="M32 21 V55" stroke="{INK}" stroke-width="2"/>'
        f'<circle cx="25" cy="32" r="3" fill="{INK}"/><circle cx="39" cy="32" r="3" fill="{INK}"/>'
        f'<circle cx="24" cy="44" r="2.6" fill="{INK}"/><circle cx="40" cy="44" r="2.6" fill="{INK}"/>'
        '<circle cx="28.8" cy="16.5" r="2.4" fill="#fff"/><circle cx="35.2" cy="16.5" r="2.4" fill="#fff"/>'
        f'<circle cx="29.2" cy="16.8" r="1.1" fill="{INK}"/><circle cx="34.8" cy="16.8" r="1.1" fill="{INK}"/>')),
    "server": ("Server", bg("#e2e8f0") + (
        '<g fill="#334155" stroke="#0f172a" stroke-width="1.6"><rect x="11" y="9" width="42" height="14" rx="3.5"/>'
        '<rect x="11" y="25" width="42" height="14" rx="3.5"/><rect x="11" y="41" width="42" height="14" rx="3.5"/></g>'
        '<path d="M32 16 h16 M32 48 h16" stroke="#64748b" stroke-width="2.2" stroke-linecap="round"/>'
        '<circle cx="18" cy="16" r="2.3" fill="#22c55e"><animate attributeName="opacity" calcMode="discrete" values="1;.25;1;1;.25" '
        'keyTimes="0;.2;.3;.7;.85" dur="1.9s" repeatCount="indefinite"/></circle>'
        '<circle cx="25" cy="16" r="2.3" fill="#f59e0b"><animate attributeName="opacity" calcMode="discrete" values="1;.25" '
        'keyTimes="0;.5" dur="1.3s" repeatCount="indefinite"/></circle>'
        '<circle cx="18" cy="48" r="2.3" fill="#22c55e"><animate attributeName="opacity" calcMode="discrete" values=".25;1;.25;1" '
        'keyTimes="0;.15;.5;.6" dur="2.3s" repeatCount="indefinite"/></circle>'
        '<circle cx="25" cy="48" r="2.3" fill="#22c55e"/>'
        '<circle cx="25" cy="31" r="2.6" fill="#7dd3fc"/><circle cx="39" cy="31" r="2.6" fill="#7dd3fc"/>'
        '<path d="M28 34.5 q4 2.5 8 0" fill="none" stroke="#7dd3fc" stroke-width="1.6" stroke-linecap="round"/>')),
    "briefkasten": ("Briefkasten", bg("#fef3c7") + (
        '<rect x="28" y="44" width="7" height="20" fill="#92400e"/>'
        '<rect x="47" y="17" width="2.8" height="16" fill="#7f1d1d"/><rect x="47" y="17" width="9" height="6" fill="#dc2626"/>'
        '<path d="M10 46 V29 a13 13 0 0 1 13 -13 H41 a13 13 0 0 1 13 13 V46z" fill="#2563eb"/>'
        '<path d="M10 46 V29 a13 13 0 0 1 26 0 V46z" fill="#1d4ed8" stroke="#1e3a8a" stroke-width="1.6"/>'
        '<rect x="15" y="26" width="16" height="3" rx="1.5" fill="#0f172a"/>'
        '<path d="M19 26 l1 -5 h9 l1 5z" fill="#fff" stroke="#0f172a" stroke-width="1"/>'
        '<circle cx="18.5" cy="35" r="2.1" fill="#fff"/><circle cx="27.5" cy="35" r="2.1" fill="#fff"/>'
        + smile(23, 40, 8, 3, "#fff"))),
    "dose": ("Blechdose", bg("#fbcfe8") + (
        '<ellipse cx="32" cy="52" rx="17" ry="5" fill="#9ca3af"/><rect x="15" y="16" width="34" height="36" fill="#d1d5db"/>'
        '<rect x="15" y="24" width="34" height="21" fill="#f472b6"/>'
        '<path d="M15 24 h34 M15 45 h34" stroke="#9ca3af" stroke-width="1.2"/>'
        '<ellipse cx="32" cy="16" rx="17" ry="5" fill="#e5e7eb" stroke="#9ca3af" stroke-width="1.4"/>'
        '<ellipse cx="32" cy="16" rx="11" ry="2.8" fill="none" stroke="#9ca3af" stroke-width="1"/>'
        '<ellipse cx="38" cy="15.5" rx="3" ry="1.3" fill="#9ca3af"/>'
        + eye(26, 32.5, 2.3) + eye(38, 32.5, 2.3) +
        f'<path d="M22.5 28 l6 2 M41.5 28 l-6 2" stroke="{INK}" stroke-width="1.7" stroke-linecap="round"/>'
        + smile(32, 40.5, 9, -3))),
}

GROUPS = [("Post und Sicherheit", ["brief-brille", "ampel", "eule", "taube", "fisch", "schloss", "schluessel", "siegel", "geist",
                                    "briefkasten", "dose"]),
          ("Technik", ["at", "roboter", "eingabe", "server", "diskette", "kaefer", "rakete", "triebwagen"]),
          ("Maja", ["maja", "maja-muetze", "maja-schlaeft", "maja-spuernase", "maja-post"]),
          ("Allerlei", ["fachwerkhaus", "ente", "katze", "kaffee", "pinguin"])]


SHEET_CSS = (
    "body{font:15px/1.4 system-ui,sans-serif;margin:24px;background:#f4f4f8;color:#26264a}"
    "h1{font-size:22px;margin:0 0 4px}h2{font-size:15px;margin:22px 0 8px}p{margin:0}"
    ".grid{display:flex;flex-wrap:wrap;gap:14px}"
    "figure{margin:0;width:118px;text-align:center;background:#fff;border-radius:12px;padding:10px 6px 8px}"
    ".big{width:96px;height:96px;border-radius:50%;display:block;margin:0 auto 6px}"
    ".pair{display:flex;justify-content:center;gap:8px}.nav{width:28px;height:28px;border-radius:50%}"
    ".nav.sq{border-radius:6px}figcaption{font-size:12px;margin-top:5px}b{color:#be123c;font-weight:600}\n")


def moves(name: str) -> bool:
    return "<animate" in PICTURES[name][1]


def files() -> dict[str, str]:
    """File name → content, for every picture and the still twins of the moving ones."""
    out = {}
    for name, (label, body) in PICTURES.items():
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="256" height="256"><title>{label}</title>{body}</svg>\n'
        out[f"{name}.svg"] = svg
        if moves(name):
            out[f"{name}.still.svg"] = re.sub(r"<animate(Transform)?\b[^>]*/>", "", svg)
    return out


def sheet(folder: pathlib.Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files().items():
        (folder / name).write_text(text, encoding="utf-8")
    rows = []
    for title, names in GROUPS:
        cells = "".join(
            f'<figure><img class="big" src="{n}.svg" alt=""><span class="pair"><img class="nav" src="{n}.svg" alt="">'
            f'<img class="nav sq" src="{n}.svg" alt=""></span><figcaption>{PICTURES[n][0]}'
            f'{" <b>bewegt</b>" if moves(n) else ""}</figcaption></figure>' for n in names)
        rows.append(f'<h2>{title}</h2><div class="grid">{cells}</div>')
    (folder / "musterbogen.html").write_text(
        '<!doctype html><html lang="de"><meta charset="utf-8"><title>Profilbilder – Musterbogen</title>'
        '<link rel="stylesheet" href="musterbogen.css"><body><h1>Profilbilder – Musterbogen</h1>'
        f'<p>{len(PICTURES)} Bilder. Groß wie auf der Profilseite, klein wie in der Menüleiste (rund) und als Quadrat.</p>'
        + "".join(rows) + "</body></html>\n", encoding="utf-8")
    (folder / "musterbogen.css").write_text(SHEET_CSS, encoding="utf-8")


def main() -> None:
    missing = set(PICTURES) - {n for _, ns in GROUPS for n in ns}
    assert not missing, missing
    OUT.mkdir(parents=True, exist_ok=True)
    wanted = files()
    for old in OUT.glob("*.svg"):
        if old.name not in wanted:
            old.unlink()
    for name, text in wanted.items():
        (OUT / name).write_text(text, encoding="utf-8")
    if "--sheet" in sys.argv:
        sheet(pathlib.Path(sys.argv[sys.argv.index("--sheet") + 1]))
    print(len(PICTURES), "pictures,", len(wanted), "files")


if __name__ == "__main__":
    main()
