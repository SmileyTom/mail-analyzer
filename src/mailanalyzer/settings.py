"""UI preferences: config.yaml defaults, overridden by values saved in the app."""

from __future__ import annotations

from pydantic import ValidationError
from sqlalchemy.orm import Session

from .config import ALL_TABS, AppConfig, ComposeLimits, UIConfig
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


LIMITS_KEY = "compose_limits"
# limits that may be changed on the settings page (the rest only in config.yaml)
EDITABLE_LIMITS = ("max_attachment_mb", "max_attachments")


def compose_limits(s: Session, config: AppConfig) -> ComposeLimits:
    """config.yaml limits, with the attachment limits saved in the app on top."""
    row = s.get(Setting, LIMITS_KEY)
    overrides = {k: v for k, v in (row.value or {}).items() if k in EDITABLE_LIMITS} if row else {}
    try:
        return ComposeLimits.model_validate({**config.compose.limits.model_dump(), **overrides})
    except ValidationError:
        return config.compose.limits


def save_compose_limits(s: Session, config: AppConfig, values: dict) -> ComposeLimits:
    values = {k: v for k, v in values.items() if k in EDITABLE_LIMITS}
    limits = ComposeLimits.model_validate({**config.compose.limits.model_dump(), **values})  # raises
    row = s.get(Setting, LIMITS_KEY) or Setting(key=LIMITS_KEY)
    row.value = {k: getattr(limits, k) for k in EDITABLE_LIMITS}
    row.updated_at = utcnow()
    s.add(row)
    return limits


def reset_compose_limits(s: Session) -> None:
    row = s.get(Setting, LIMITS_KEY)
    if row is not None:
        s.delete(row)


UPLOAD_KEY = "upload"


def upload_retention(s: Session, config: AppConfig) -> int:
    """Days after which uploaded mails are deleted (0 = keep). Saved in the
    app on top of config.yaml."""
    row = s.get(Setting, UPLOAD_KEY)
    if row and isinstance(row.value, dict) and isinstance(row.value.get("retention_days"), int):
        return max(0, row.value["retention_days"])
    return config.upload.retention_days


def save_upload_retention(s: Session, days) -> int:
    try:
        days = int(str(days).strip() or 0)
    except ValueError:
        raise ValueError("Aufbewahrung: ganze Zahl von Tagen angeben (0 = nicht löschen)")
    if not 0 <= days <= 36500:
        raise ValueError("Aufbewahrung: 0 bis 36500 Tage")
    row = s.get(Setting, UPLOAD_KEY) or Setting(key=UPLOAD_KEY)
    row.value = {"retention_days": days}
    row.updated_at = utcnow()
    s.add(row)
    return days


def reset_upload_retention(s: Session) -> None:
    row = s.get(Setting, UPLOAD_KEY)
    if row is not None:
        s.delete(row)
