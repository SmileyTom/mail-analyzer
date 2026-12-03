"""BUG-07: % and _ typed in a search are characters, not LIKE wildcards."""

from __future__ import annotations

from sqlalchemy import select

from mailanalyzer import search
from mailanalyzer.models import Message, utcnow


def _subjects(factory, q: str) -> list[str]:
    with factory() as s:
        stmt, _ = search.apply(select(Message.subject), q, "sqlite")
        return sorted(s.scalars(stmt).all())


def test_wildcards_are_plain_characters(factory):
    with factory() as s:
        for i, (subject, sender) in enumerate((("100% sicher", "a_b@example.org"), ("1000 Euro", "axb@example.org"),
                                               ("Pfad C:\\temp", "c@example.org"))):
            s.add(Message(sha256=str(i) * 64, size=1, source="upload", subject=subject, from_addr=sender,
                          first_seen_at=utcnow()))
        s.commit()
    assert _subjects(factory, "from:_") == ["100% sicher"]
    assert _subjects(factory, "from:a_b") == ["100% sicher"]
    assert _subjects(factory, "subject:100%") == ["100% sicher"]
    assert _subjects(factory, "%") == ["100% sicher"]
    assert _subjects(factory, "subject:c:\\") == ["Pfad C:\\temp"]
    assert search.contains_pattern("a%b_c\\") == "%a\\%b\\_c\\\\%"
