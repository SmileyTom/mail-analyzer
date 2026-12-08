"""BUG-07: % and _ typed in a search are characters, not LIKE wildcards."""

from __future__ import annotations

from sqlalchemy import select

from mailanalyzer import search
from mailanalyzer.models import Message, MessageTag, Tag, utcnow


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


def test_umlauts_match_in_any_case(factory):
    """lower() folds umlauts in SQLite as in Postgres (tag: and from: compare lower case)."""
    with factory() as s:
        m = Message(sha256="u" * 64, size=1, source="upload", subject="Heizöl", from_addr="m@example.org",
                    from_name="Jörg Müller", first_seen_at=utcnow())
        tag = Tag(name="Ärger")
        s.add_all([m, tag])
        s.flush()
        s.add(MessageTag(message_id=m.id, tag_id=tag.id))
        s.commit()
    for q in ("tag:ärger", "tag:ÄRGER", "from:MÜLLER", "subject:HEIZÖL"):
        assert _subjects(factory, q) == ["Heizöl"], q
    assert _subjects(factory, "tag:arger") == []
