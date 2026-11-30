"""UI preferences: config.yaml defaults, overridden by values saved in the app."""

from __future__ import annotations

from pydantic import ValidationError
from sqlalchemy.orm import Session

from .config import ALL_TABS, AppConfig, UIConfig
from .models import Setting, utcnow

KEY = "ui"
KNOWN_TABS = "_known_tabs"
# tabs that existed before saved settings remembered which tabs they knew
LEGACY_TABS = ["message", "auth", "route", "headers", "mime", "raw", "history"]


def effective_ui(s: Session, config: AppConfig) -> UIConfig:
    row = s.get(Setting, KEY)
    overrides = dict(row.value) if row and isinstance(row.value, dict) else {}
    known = overrides.pop(KNOWN_TABS, LEGACY_TABS)
    if "visible_tabs" in overrides and isinstance(overrides["visible_tabs"], list):
        # tabs added in a newer version are shown until the user hides them
        overrides["visible_tabs"] = overrides["visible_tabs"] + [t for t in ALL_TABS if t not in known]
    try:
        return UIConfig.model_validate({**config.ui.model_dump(), **overrides})
    except ValidationError:
        return config.ui  # stale/invalid saved values must never break the UI


def save_ui(s: Session, config: AppConfig, values: dict) -> UIConfig:
    ui = UIConfig.model_validate({**config.ui.model_dump(), **values})  # raises on bad input
    row = s.get(Setting, KEY) or Setting(key=KEY)
    row.value = {**ui.model_dump(), KNOWN_TABS: list(ALL_TABS)}
    row.updated_at = utcnow()
    s.add(row)
    return ui


def reset_ui(s: Session) -> None:
    row = s.get(Setting, KEY)
    if row is not None:
        s.delete(row)
