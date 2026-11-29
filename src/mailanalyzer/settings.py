"""UI preferences: config.yaml defaults, overridden by values saved in the app."""

from __future__ import annotations

from pydantic import ValidationError
from sqlalchemy.orm import Session

from .config import AppConfig, UIConfig
from .models import Setting, utcnow

KEY = "ui"


def effective_ui(s: Session, config: AppConfig) -> UIConfig:
    row = s.get(Setting, KEY)
    overrides = row.value if row and isinstance(row.value, dict) else {}
    try:
        return UIConfig.model_validate({**config.ui.model_dump(), **overrides})
    except ValidationError:
        return config.ui  # stale/invalid saved values must never break the UI


def save_ui(s: Session, config: AppConfig, values: dict) -> UIConfig:
    ui = UIConfig.model_validate({**config.ui.model_dump(), **values})  # raises on bad input
    row = s.get(Setting, KEY) or Setting(key=KEY)
    row.value = ui.model_dump()
    row.updated_at = utcnow()
    s.add(row)
    return ui


def reset_ui(s: Session) -> None:
    row = s.get(Setting, KEY)
    if row is not None:
        s.delete(row)
