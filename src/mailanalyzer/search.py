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
    is:contact           sender is in the address book
    contact:"Anna Berg"  mail from this contact (name or address)
    contact:mismatch     contact, but authenticated differently than usual (also: changed, ok)
    account:gmx  after:2025-01-01  before:2025-02-01
    -dkim:pass           negate any filter with a leading "-"
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import Select, and_, case, exists, func, literal, not_, or_, select

from . import tenancy
from .models import Contact, ContactAddress, Folder, Location, Message, MessageTag, MessageUserState, Tag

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


KNOWN = {"from", "to", "subject", "d", "has", "is", "account", "after", "before", "tag", "risk", "contact",
         *AUTH_FIELDS}


MAX_QUERY = 1000      # characters of a search; NUL cannot be stored or compared in Postgres


def parse(q: str) -> ParsedQuery:
    out = ParsedQuery()
    q = (q or "").replace("\x00", "")[:MAX_QUERY]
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



def _mine(column):
    return exists(select(MessageUserState.message_id).where(
        MessageUserState.message_id == Message.id, MessageUserState.owner_id == tenancy.owner_default(),
        column.is_not(None)))


def uploaded_by_me():
    """The current user uploaded the mail (the content may be shared)."""
    return _mine(MessageUserState.uploaded_at)


def deleted_for_me():
    """Gone from every one of the current user's mailboxes."""
    return _mine(MessageUserState.deleted_on_server_at)


ESC = "\\"


def contains_pattern(value: str) -> str:
    """LIKE pattern for "contains value": % and _ typed by the user are plain
    characters, not wildcards (use with ``escape=ESC``)."""
    v = value.replace(ESC, ESC + ESC).replace("%", ESC + "%").replace("_", ESC + "_")
    return f"%{v}%"


def _condition(key: str, value: str, pq: ParsedQuery):
    v = value.lower()
    like = contains_pattern(value)
    if key == "from":
        return or_(Message.from_addr.ilike(like, escape=ESC), Message.from_name.ilike(like, escape=ESC))
    if key == "to":
        return Message.to_addrs.ilike(like, escape=ESC)
    if key == "subject":
        return Message.subject.ilike(like, escape=ESC)
    if key in AUTH_FIELDS:
        return AUTH_FIELDS[key] == v
    if key == "d":
        return Message.dkim_domains.ilike(contains_pattern(f" {v} "), escape=ESC)
    if key == "has" and v in ("attachment", "anhang"):
        return Message.has_attachments.is_(True)
    if key == "is":
        if v in ("deleted", "gelöscht"):
            return deleted_for_me()
        if v == "upload":
            return uploaded_by_me()
        if v == "unanalyzed":
            return Message.analysis_version == 0
        if v in ("contact", "kontakt"):
            return func.lower(Message.from_addr).in_(select(ContactAddress.address))
        if v in ("suspicious", "verdächtig", "verdaechtig"):
            return Message.content_risk == "high"
        if v in ("unread", "ungelesen", "read", "gelesen", "flagged", "markiert"):
            flag = "\\Flagged" if v in ("flagged", "markiert") else "\\Seen"
            has = exists(select(Location.id).where(Location.message_id == Message.id,
                                                   Location.removed_at.is_(None),
                                                   Location.flags.contains(flag)))
            return not_(has) if v in ("unread", "ungelesen") else has
    if key == "contact":
        if v in ("mismatch", "abweichend", "changed", "ok"):
            return Message.contact_check == {"abweichend": "mismatch"}.get(v, v)
        return func.lower(Message.from_addr).in_(
            select(ContactAddress.address).join(Contact, Contact.id == ContactAddress.contact_id)
            .where(or_(func.lower(Contact.name).like(contains_pattern(v), escape=ESC),
                        ContactAddress.address.like(contains_pattern(v), escape=ESC))))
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


def terms(pq: ParsedQuery) -> list[str]:
    """Free-text words to rank and highlight (negated words excluded)."""
    out = []
    for t in pq.text:
        t = t.strip()
        if t and not t.startswith("-") and t.upper() not in ("OR", "AND") and len(t) >= 2:
            out.append(t.lower())
    return out[:10]


# Where a word is found matters: subject and sender count more than the body.
RANK_WEIGHTS = ((Message.subject, 8), (Message.from_name, 5), (Message.from_addr, 5),
                (Message.to_addrs, 2), (Message.body_text, 1))


def rank(pq: ParsedQuery, body: bool = True):
    """Relevance score (higher = better) or None without free text. Works the
    same on Postgres and SQLite; only evaluated for rows that already match."""
    words = terms(pq)
    if not words:
        return None
    score = literal(0)
    for w in words:
        pat = contains_pattern(w)
        for col, weight in RANK_WEIGHTS:
            if col is Message.body_text and not body:
                continue
            score = score + case((col.ilike(pat, escape=ESC), weight), else_=0)
        # whole subject equals the search: best hit
        score = score + case((func.lower(Message.subject) == w, 10), else_=0)
    return score


HEADER_COLUMNS = (Message.subject, Message.from_addr, Message.from_name, Message.to_addrs)


def apply(stmt: Select, q: str, dialect: str, body: bool = True,
          decrypted_for: int | None = None) -> tuple[Select, ParsedQuery]:
    """``body=False``: free text only in subject, sender and recipients – for
    callers that may not see the message text (MCP/assistant below level
    "body"): the number of hits would otherwise tell what the text contains.
    ``decrypted_for``: also search the stored decrypted text of encrypted
    mail of this user (admin setting, see keystore.store_decrypted)."""
    pq = parse(q)
    conds = []
    for key, value, neg in pq.filters:
        c = _condition(key, value, pq)
        if c is not None:
            conds.append(not_(c) if neg else c)
    if pq.text:
        text = " ".join(pq.text)
        text_conds = []
        if dialect == "postgresql" and body:
            # index search in the database function ma_fts (migration 0016): under row-level
            # security the index could not be used directly; the ids are filtered as usual
            text_conds.append(Message.id.in_(select(func.ma_fts(text))))
        else:
            for word in pq.text:
                w = contains_pattern(word)
                cols = HEADER_COLUMNS + ((Message.body_text,) if body else ())
                text_conds.append(or_(*(col.ilike(w, escape=ESC) for col in cols)))
        words = [w for w in pq.text if w.strip() and not w.startswith("-") and w.upper() not in ("OR", "AND")]
        if decrypted_for and words:
            from .models import DecryptedText
            dec = select(DecryptedText.message_id).where(DecryptedText.owner_id == decrypted_for, *(
                or_(DecryptedText.subject.ilike(contains_pattern(w), escape=ESC),
                    DecryptedText.body_text.ilike(contains_pattern(w), escape=ESC)) for w in words))
            conds.append(or_(and_(*text_conds), Message.id.in_(dec)))
        else:
            conds.extend(text_conds)
    if conds:
        stmt = stmt.where(and_(*conds))
    return stmt, pq
