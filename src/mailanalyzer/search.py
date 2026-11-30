"""Search query parsing.

Free text is matched with Postgres full-text search (SQLite: LIKE).
Filters use ``key:value``; quote values with spaces: ``subject:"Ihre Rechnung"``.

    from:paypal.com  to:me@x.de  subject:rechnung
    dkim:fail  spf:softfail  dmarc:fail  arc:pass      (also: none, temperror, ...)
    d:example.org        signed by DKIM domain
    has:attachment  is:deleted  is:upload  is:unanalyzed  is:unread  is:flagged
    risk:high  risk:warn  risk:ok     Auffälligkeiten (Links, Anhänge, Absender)
    is:suspicious        same as risk:high
    tag:phishing         local tag
    account:gmx  after:2025-01-01  before:2025-02-01
    -dkim:pass           negate any filter with a leading "-"
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import Select, and_, exists, func, literal_column, not_, or_, select

from .models import Folder, Location, Message, MessageTag, Tag

FTS_DOCUMENT = (
    "coalesce(message.subject, '') || ' ' || coalesce(message.from_name, '') || ' ' || "
    "coalesce(message.from_addr, '') || ' ' || coalesce(message.to_addrs, '') || ' ' || "
    "coalesce(message.body_text, '')"
)
AUTH_FIELDS = {"dkim": Message.auth_dkim, "spf": Message.auth_spf, "dmarc": Message.auth_dmarc,
               "arc": Message.auth_arc}
HELP = __doc__


@dataclass
class ParsedQuery:
    text: list[str] = field(default_factory=list)
    filters: list[tuple[str, str, bool]] = field(default_factory=list)  # key, value, negated
    errors: list[str] = field(default_factory=list)


KNOWN = {"from", "to", "subject", "d", "has", "is", "account", "after", "before", "tag", "risk",
         *AUTH_FIELDS}


def parse(q: str) -> ParsedQuery:
    out = ParsedQuery()
    try:
        tokens = shlex.split(q)
    except ValueError:
        tokens = q.split()
    for tok in tokens:
        neg = tok.startswith("-") and ":" in tok
        body = tok[1:] if neg else tok
        key, sep, value = body.partition(":")
        if sep and key.lower() in KNOWN and value:
            out.filters.append((key.lower(), value, neg))
        else:
            out.text.append(tok)
    return out


def _date(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _condition(key: str, value: str, pq: ParsedQuery):
    v = value.lower()
    like = f"%{value}%"
    if key == "from":
        return or_(Message.from_addr.ilike(like), Message.from_name.ilike(like))
    if key == "to":
        return Message.to_addrs.ilike(like)
    if key == "subject":
        return Message.subject.ilike(like)
    if key in AUTH_FIELDS:
        return AUTH_FIELDS[key] == v
    if key == "d":
        return Message.dkim_domains.ilike(f"% {v} %")
    if key == "has" and v in ("attachment", "anhang"):
        return Message.has_attachments.is_(True)
    if key == "is":
        if v in ("deleted", "gelöscht"):
            return Message.deleted_on_server_at.is_not(None)
        if v == "upload":
            return Message.source == "upload"
        if v == "unanalyzed":
            return Message.analysis_version == 0
        if v in ("suspicious", "verdächtig", "verdaechtig"):
            return Message.content_risk == "high"
        if v in ("unread", "ungelesen", "read", "gelesen", "flagged", "markiert"):
            flag = "\\Flagged" if v in ("flagged", "markiert") else "\\Seen"
            has = exists(select(Location.id).where(Location.message_id == Message.id,
                                                   Location.removed_at.is_(None),
                                                   Location.flags.contains(flag)))
            return not_(has) if v in ("unread", "ungelesen") else has
    if key == "risk" and v in ("high", "warn", "ok"):
        return Message.content_risk == v
    if key == "tag":
        return exists(select(MessageTag.message_id).join(Tag, Tag.id == MessageTag.tag_id)
                      .where(MessageTag.message_id == Message.id, func.lower(Tag.name) == v))
    if key == "account":
        return exists(select(Location.id).join(Folder, Location.folder_id == Folder.id)
                      .where(Location.message_id == Message.id, Folder.account_id == v))
    if key in ("after", "before"):
        d = _date(value)
        if d is None:
            pq.errors.append(f"Ungültiges Datum: {value}")
            return None
        return Message.date >= d if key == "after" else Message.date < d
    pq.errors.append(f"Unbekannter Filter: {key}:{value}")
    return None


def apply(stmt: Select, q: str, dialect: str) -> tuple[Select, ParsedQuery]:
    pq = parse(q)
    conds = []
    for key, value, neg in pq.filters:
        c = _condition(key, value, pq)
        if c is not None:
            conds.append(not_(c) if neg else c)
    if pq.text:
        text = " ".join(pq.text)
        if dialect == "postgresql":
            doc = func.to_tsvector(literal_column("'simple'"), literal_column(FTS_DOCUMENT))
            conds.append(doc.op("@@")(func.websearch_to_tsquery(literal_column("'simple'"), text)))
        else:
            for word in pq.text:
                w = f"%{word}%"
                conds.append(or_(Message.subject.ilike(w), Message.from_addr.ilike(w),
                                 Message.from_name.ilike(w), Message.to_addrs.ilike(w),
                                 Message.body_text.ilike(w)))
    if conds:
        stmt = stmt.where(and_(*conds))
    return stmt, pq
