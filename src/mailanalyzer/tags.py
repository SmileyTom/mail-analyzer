"""Local tags by name, and what becomes of one that nobody uses any more."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .colors import TAG_AUTO, norm_color
from .models import ContactTag, MessageTag, Tag


def clean_name(value) -> str:
    return " ".join(value.split())[:64] if isinstance(value, str) else ""


def named(s: Session, raw_name, color=None) -> Tag | None:
    """The user's tag with this name, made if there is none yet (None: no name)."""
    name = clean_name(raw_name)
    if not name:
        return None
    tag = s.scalar(select(Tag).where(func.lower(Tag.name) == name.lower()))
    if tag is None:
        count = s.scalar(select(func.count()).select_from(Tag)) or 0
        try:
            color = norm_color(color) if isinstance(color, str) else None
        except ValueError:
            color = None
        tag = Tag(name=name, color=color or TAG_AUTO[count % len(TAG_AUTO)])
        s.add(tag)
        s.flush()
    return tag


def drop_if_unused(s: Session, tag: Tag | None) -> None:
    """Unused tags disappear. One in the address book is in use, also without mail."""
    s.flush()
    if tag is not None and not any(
            s.scalar(select(col).where(where).limit(1)) is not None
            for col, where in ((MessageTag.message_id, MessageTag.tag_id == tag.id),
                               (ContactTag.id, ContactTag.tag_id == tag.id))):
        s.delete(tag)
