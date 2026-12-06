"""Fictional brands for the demo instance (screenshots and help pictures).

The demo shows how the app flags a mail that pretends to be a well-known company
– without naming a real one: example data never uses real brands. The demo's web
server runs through this file, which adds the fictional names to the brand check
first:

    python tools/demo_brands.py serve --role web --host 127.0.0.1 --port 8099
"""

from __future__ import annotations

import re
import sys

DEMO_BRANDS: dict[str, tuple[str, ...]] = {
    "MusterPay": ("musterpay.example",),
    "Blitzpaket": ("blitzpaket.example",),
    "MusterKauf": ("musterkauf.example",),
}


def register() -> None:
    """Add the fictional brands to the brand check of this process."""
    from mailanalyzer import verdict
    for name, domains in DEMO_BRANDS.items():
        verdict.BRANDS[name] = domains
        verdict._BRAND_RE[name] = verdict._brand_rx(name)
        key = re.sub(r"[^a-z0-9]", "", verdict.skeleton(name))
        if len(key) >= 4:
            verdict._WORD_KEYS[name] = key
    verdict.claimed_brand.cache_clear()
    verdict.brand_lookalike.cache_clear()


if __name__ == "__main__":
    register()
    from mailanalyzer.cli import main
    main(sys.argv[1:])
