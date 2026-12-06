"""Render the PNG favicons from the same geometry as web/static/favicon.svg.

Usage (dev only, needs Pillow):  .venv/bin/python tools/make_icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "src/mailanalyzer/web/static"
RAINBOW = [(27.0, "#ff3b30"), (22.8, "#ff9500"), (18.6, "#ffd60a"),
           (14.4, "#34c759"), (10.2, "#0a84ff"), (6.0, "#bf5af2")]


def render(size: int, rounded: bool) -> Image.Image:
    ss = 8                       # supersampling for smooth edges
    S = size * ss
    k = S / 64                   # SVG viewBox is 64x64
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # vertical gradient background #26264a -> #14142b
    bg = Image.new("RGBA", (S, S))
    top, bot = (0x26, 0x26, 0x4A), (0x14, 0x14, 0x2B)
    for y in range(S):
        t = y / (S - 1)
        ImageDraw.Draw(bg).line([(0, y), (S, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bot)))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=14 * k if rounded else 0, fill=255)
    img.paste(bg, (0, 0), mask)
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    w = 4.2 * k
    for r, color in RAINBOW:      # arcs centred at (32, 40), upper half
        R = r * k + w / 2
        d.arc([32 * k - R, 40 * k - R, 32 * k + R, 40 * k + R], 180, 360, fill=color, width=round(w))
    img.paste(layer, (0, 0), Image.composite(layer, Image.new("RGBA", (S, S)), mask).split()[3])
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([11 * k, 31 * k, 53 * k, 57 * k], radius=4 * k, fill="#ffffff")
    d.line([(13 * k, 34.5 * k), (32 * k, 47.5 * k), (51 * k, 34.5 * k)], fill="#26264a",
           width=round(3.2 * k), joint="curve")
    for x, y in [(13, 34.5), (51, 34.5)]:  # round caps
        r = 1.6 * k
        d.ellipse([x * k - r, y * k - r, x * k + r, y * k + r], fill="#26264a")
    return img.resize((size, size), Image.LANCZOS)


def maskable(size: int) -> Image.Image:
    """Full-bleed icon whose drawing stays inside the safe zone (the system cuts its own shape)."""
    img = render(size, rounded=False)
    inner = img.resize((round(size * 0.72),) * 2, Image.LANCZOS)
    img.paste(Image.new("RGBA", (size, size), (0x1D, 0x1D, 0x3A, 255)), (0, 0))
    off = (size - inner.width) // 2
    img.paste(inner, (off, off))
    return img


if __name__ == "__main__":
    render(180, rounded=False).save(OUT / "apple-touch-icon.png")   # iOS rounds itself
    render(192, rounded=True).save(OUT / "icon-192.png")
    render(512, rounded=True).save(OUT / "icon-512.png")            # installable app (manifest)
    maskable(512).save(OUT / "icon-maskable-512.png")
    render(32, rounded=True).save(OUT / "favicon-32.png")
    print("written to", OUT)
