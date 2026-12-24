"""Search query parsing.

Free text finds words by their beginning, from three characters on: ``rechn``
finds "Rechnung". All words must appear.

    "ihre rechnung"      exactly these words in this order
    -wort  -"foo bar"    without this word or phrase
    rechnung OR mahnung  one of them (upper case; words side by side bind closer than OR)
    example.org          also finds mail sent from this domain or address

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
    list:news.example.org  newsletter, by its List-Id or, without one, the sender address
    contact:mismatch     contact, but authenticated differently than usual (also: changed, ok)
    account:gmx  after:2025-01-01  before:2025-02-01     (also 01.02.2025)
    von: an: betreff: nach: vor:     German names of from: to: subject: after: before:
    -dkim:pass           negate any filter with a leading "-"
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import Select, Text, and_, case, cast, exists, func, literal, not_, or_, select, union
from sqlalchemy.dialects.postgresql import ARRAY

from . import tenancy
from .models import (Contact, ContactAddress, DecryptedText, Folder, Location, Message, MessageTag, MessageUserState,
                     Tag, utcnow)

FTS_DOCUMENT = (
    "coalesce(message.subject, '') || ' ' || coalesce(message.from_name, '') || ' ' || "
    "coalesce(message.from_addr, '') || ' ' || coalesce(message.to_addrs, '') || ' ' || "
    "coalesce(message.body_text, '')"
)
AUTH_FIELDS = {"dkim": Message.auth_dkim, "spf": Message.auth_spf, "dmarc": Message.auth_dmarc,
               "arc": Message.auth_arc}
HELP = __doc__


# Where a word begins and ends in a text – written so that Python (SQLite) and Postgres read it
# the same way, and as the Postgres parser splits words: an address or a domain is one word,
# so "firma" does not begin inside "info@firma.de".
_BEGIN = r"(?:^|_|[^\w.@]|(?:^|\W|_)\.)"
_END = r"(?=$|_|[^\w.@]|\.(?:$|\W|_))"
_BETWEEN = r"(?:\W|_)+"
PREFIX_FROM = 3       # characters from which a word also finds longer ones
MAX_TERM = 500        # characters; Postgres refuses words over 2047 bytes


@dataclass(frozen=True)
class Term:
    """A word or a phrase of the free text."""

    text: str
    exact: bool = False       # in quotes: exactly these words
    negated: bool = False

    @property
    def pieces(self) -> list[str]:
        return re.findall(r"[^\W_]+", self.text)

    @property
    def prefix(self) -> bool:
        return not self.exact and len(self.text) >= PREFIX_FROM

    @property
    def address(self) -> bool:
        """Looks like a domain or an address: also searched in the senders."""
        return bool(re.fullmatch(r"[^\s@]*@[^\s@]+|[\w-]+(\.[\w-]+)*\.[^\W\d_]{2,}", self.text))

    @property
    def begun_address(self) -> bool:
        return self.address and len(self.pieces) > 1 and "@" in self.text[1:] and "." not in self.text.split("@")[-1]

    def pattern(self, whole: bool | None = None) -> str:
        """Regular expression for a hit; ``whole``: whole words only."""
        whole = not self.prefix if whole is None else whole
        return "(?i)" + _BEGIN + _BETWEEN.join(map(re.escape, self.pieces)) + (_END if whole else "")

    @property
    def tsquery(self) -> str:
        """Operand for to_tsquery; in quotes Postgres splits it like the mail."""
        return "'" + self.text.replace("\\", "\\\\").replace("'", "''") + "'" + (":*" if self.prefix else "")


@dataclass(frozen=True)
class Part:
    """A filter or a term and where it stands in the search."""

    start: int
    end: int
    key: str = ""             # empty: free text
    value: str = ""
    negated: bool = False


@dataclass
class ParsedQuery:
    # free text: one of the alternatives (OR), all terms of it
    alternatives: list[list[Term]] = field(default_factory=list)
    filters: list[tuple[str, str, bool]] = field(default_factory=list)  # key, value, negated
    errors: list[str] = field(default_factory=list)
    hints: list[tuple[str, str]] = field(default_factory=list)  # probably meant: filter, whole search
    parts: list[Part] = field(default_factory=list)

    @property
    def text(self) -> list[Term]:
        return [t for alt in self.alternatives for t in alt]


KNOWN = {"from", "to", "subject", "d", "has", "is", "account", "after", "before", "tag", "risk", "contact", "list",
         *AUTH_FIELDS}
ALIASES = {"von": "from", "an": "to", "betreff": "subject", "nach": "after", "vor": "before"}
# not filters, but what somebody may try
MEANT = {"absender": "from", "sender": "from", "empfänger": "to", "recipient": "to", "kontakt": "contact",
         "konto": "account", "postfach": "account", "mailbox": "account", "risiko": "risk"}


MAX_QUERY = 1000      # characters of a search; NUL cannot be stored or compared in Postgres

_KEY = re.compile(r"([^\W\d_]+):(?=\S)")


def _quoted(q: str, i: int, single: bool = False) -> tuple[str, int] | None:
    """The quoted text that begins at ``i`` and the position after it, or None
    when no quote opens there or it is never closed."""
    m = None
    if q[i:i + 1] == '"':
        m = re.compile(r'"((?:[^"\\]|\\.)*)"', re.S).match(q, i)
        if m:
            return re.sub(r'\\(["\\])', r"\1", m.group(1)), m.end()
    elif q[i:i + 1] in ("„", "“", "”"):
        m = re.compile(r'.([^“”"]*)[“”"]', re.S).match(q, i)
    elif single and q[i:i + 1] == "'":
        m = re.compile(r"'([^']*)'(?=\s|$)").match(q, i)
    return (m.group(1), m.end()) if m else None


def _meant(key: str, value: str) -> str | None:
    """The filter somebody probably meant by an unknown one."""
    key = key.lower()
    if len(key) < 3 or value.startswith("//"):       # "re:", "https://…"
        return None
    names = [k for k in (*KNOWN, *ALIASES) if len(k) >= 3]
    return MEANT.get(key) or next(iter(difflib.get_close_matches(key, sorted(names), 1, 0.75)), None)


def parse(q: str) -> ParsedQuery:
    out = ParsedQuery()
    q = (q or "").replace("\x00", "")[:MAX_QUERY]
    alts: list[list[Term]] = [[]]
    i, last, or_after_filter = 0, "", False
    while i < len(q):
        if q[i].isspace():
            i += 1
            continue
        start = i
        neg = q[i] == "-" and i + 1 < len(q) and not q[i + 1].isspace()
        i += neg
        phrase = _quoted(q, i)
        if phrase:
            text, i = phrase
            key = None
        else:
            key = _KEY.match(q, i)
            value = _quoted(q, key.end(), single=True) if key else None
            if value is None:
                end = re.compile(r"\S+").match(q, i).end()
                value = (q[key.end():end] if key else "", end)
            text = (key.group(0) + value[0]) if key else q[i:value[1]]
            i = value[1]
        name = key.group(1).lower() if key else ""
        name = ALIASES.get(name, name)
        if name in KNOWN and value[0]:
            out.filters.append((name, value[0], neg))
            out.parts.append(Part(start, i, name, value[0], neg))
            or_after_filter = or_after_filter or last == "or"
            last = "filter"
            continue
        if not phrase and not neg and text in ("OR", "AND"):
            if text == "OR":
                or_after_filter = or_after_filter or last == "filter"
                alts.append([])
                last = "or"
            continue
        meant = _meant(name, value[0]) if key else None
        if meant:
            new = q[start:key.start()] + meant + q[key.end(1):i]
            out.hints.append((new, q[:start] + new + q[i:]))
        out.parts.append(Part(start, i, "", text.strip(), neg))
        alts[-1].append(Term(text.strip()[:MAX_TERM], exact=bool(phrase), negated=neg))
        last = "word"
    # punctuation alone ("Müller - Angebot") is no word; it counts only when nothing else was typed
    words = [[t for t in alt if t.pieces] for alt in alts]
    if not any(words):
        words = [[t for t in alt if t.text and not t.negated] for alt in alts] if not out.filters else []
    out.alternatives = [alt for alt in words if alt]
    if or_after_filter:
        out.errors.append("OR verbindet nur Suchwörter, keine Filter.")
    return out


def _date(value: str) -> datetime | None:
    german = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", value, re.ASCII)
    try:
        if german:
            return datetime(int(german[3]), int(german[2]), int(german[1]), tzinfo=timezone.utc)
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
            if v not in ("unread", "ungelesen"):
                return has
            # a mail that is in no folder any more (deleted, uploaded) is not waiting to be read
            return and_(not_(has), exists(select(Location.id).where(Location.message_id == Message.id,
                                                                     Location.removed_at.is_(None))))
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
    if key == "list":       # the List-Id alone, or the whole key as the newsletter overview links it
        return or_(Message.list_key == v, Message.list_key.startswith(v + "|", autoescape=True))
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


MAX_TAGS = 50


@dataclass(frozen=True)
class TagFilter:
    """The tag filter above the message list: tags by number (a renamed tag keeps
    its filter), "none" for mails without a tag; any of them, or all of them."""

    ids: tuple[int, ...] = ()
    untagged: bool = False
    all: bool = False

    @classmethod
    def parse(cls, tags, match="") -> TagFilter:
        """From the address or a request: ``tags=3,7,none&match=all`` – anything else is ignored."""
        parts = [p.strip() for p in tags[:1000].split(",")] if isinstance(tags, str) else []
        ids = tuple(dict.fromkeys(int(p) for p in parts if re.fullmatch(r"[0-9]{1,9}", p)))[:MAX_TAGS]
        untagged = "none" in parts
        # "all of them" needs two tags, and no mail has a tag and none at once
        return cls(ids, untagged, match == "all" and len(ids) > 1 and not untagged)

    def __bool__(self) -> bool:
        return bool(self.ids or self.untagged)

    @property
    def tags(self) -> str:
        return ",".join([str(i) for i in self.ids] + (["none"] if self.untagged else []))

    @property
    def params(self) -> dict:
        return {"tags": self.tags or None, "match": "all" if self.all else None}

    def without(self, part: int | str) -> TagFilter:
        ids = tuple(i for i in self.ids if i != part)
        return TagFilter(ids, self.untagged and part != "none", self.all and len(ids) > 1)

    def condition(self):
        """SQL condition on Message; only the current user's own tags count."""
        own = select(Tag.id).where(Tag.owner_id == tenancy.owner_default())

        def tagged(*conds):
            # "IN (…) IS TRUE" instead of EXISTS: Postgres then looks the ids up in a hash. An
            # EXISTS it turned into a join that took 3 s for an inbox on an archive of 90,000 mails.
            return Message.id.in_(select(MessageTag.message_id).where(
                MessageTag.tag_id.in_(own), *conds)).is_(True)
        if self.all:
            return and_(*(tagged(MessageTag.tag_id == i) for i in self.ids))
        conds = [tagged(MessageTag.tag_id.in_(self.ids))] if self.ids else []
        if self.untagged:
            conds.append(not_(tagged()))
        return or_(*conds)


# German values of has: and is:, and spellings that mean the same
VALUES = {"anhang": "attachment", "gelöscht": "deleted", "kontakt": "contact", "verdächtig": "suspicious",
          "verdaechtig": "suspicious", "ungelesen": "unread", "gelesen": "read", "markiert": "flagged",
          "abweichend": "mismatch"}


def canonical(value: str) -> str:
    return VALUES.get(value.lower(), value.lower())


def filter_text(key: str, value: str) -> str:
    """``key:value`` as it is typed, in quotes where needed."""
    if re.search(r"[\s\"'\\„“”]", value):
        value = '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return f"{key}:{value}"


def without(q: str, part: Part) -> str:
    """The search without one of its parts; an OR left alone goes too."""
    before, after = q[:part.start].rstrip(), q[part.end:].lstrip()
    before = re.sub(r"(^|\s+)OR$", "", before) if not after or after.startswith("OR ") else before
    after = re.sub(r"^OR\s+", "", after) if not before else after
    return f"{before} {after}".strip()


def _first(parts: list[Part], name: str) -> Part | None:
    """The first filter of that name; "is:unread" names one with its value."""
    key, _, value = name.partition(":")
    return next((p for p in parts if p.key == key and not p.negated and (not value or canonical(p.value) == value)),
                None)


def filter_values(q: str, names) -> dict[str, str]:
    """What the search says for these filters, for the filter form."""
    parts = parse(q).parts
    return {n: p.value if (p := _first(parts, n)) else "" for n in names}


def with_filters(q: str, wanted: dict[str, str]) -> str:
    """The search with these filters set or (empty value) taken out. Everything
    else stays as it was typed; of several filters of a kind the first counts."""
    q = (q or "").replace("\x00", "")[:MAX_QUERY]
    parts, edits, added = parse(q).parts, [], []
    for name, value in wanted.items():
        key, _, fixed = name.partition(":")
        old = _first(parts, name)
        value = " ".join(value.replace("\x00", "").split())
        text = filter_text(key, fixed or value) if value else ""
        if old is None:
            added += [text] if text else []
        elif not text or not (fixed or old.value == value):
            edits.append((old, text))
    for old, text in sorted(edits, key=lambda e: -e[0].start):
        q = q[:old.start] + text + q[old.end:] if text else without(q, old)
    return " ".join([q.strip(), *added]).strip()


def tag_query(name: str) -> str:
    """The search for one tag; quotes and backslashes in the name are escaped."""
    return 'tag:"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def terms(pq: ParsedQuery) -> list[Term]:
    """Free-text terms to rank and highlight (negated ones excluded)."""
    return [t for t in dict.fromkeys(pq.text) if not t.negated and len(t.text) >= 2 and t.pieces][:10]


def highlight_pattern(words: list[Term]) -> re.Pattern | None:
    """Finds the terms in a text for display; unlike the search also inside addresses."""
    parts = [r"(?<![^\W_])" + _BETWEEN.join(map(re.escape, t.pieces)) + ("" if t.prefix else r"(?![^\W_])")
             for t in sorted(words, key=lambda t: len(t.text), reverse=True)]
    return re.compile("|".join(parts), re.I) if parts else None


def rank(pq: ParsedQuery):
    """Relevance score (higher = better) or None without free text. Subject and
    sender decide, whole words before beginnings; the message text is not read
    again (that took most of the time), newer mail wins a little."""
    words = terms(pq)
    if not words:
        return None
    score = literal(0)
    for t in words:
        pat = contains_pattern(t.text)
        for col, whole, begins in ((Message.subject, 8, 6), (Message.from_name, 5, 4)):
            # the cheap comparison first: the regular expressions only run on its hits
            score = score + case((col.ilike(pat, escape=ESC), case(
                (col.regexp_match(t.pattern(whole=True)), whole),
                (col.regexp_match(t.pattern()), begins), else_=0)), else_=0)
        for col, weight in ((Message.from_addr, 5), (Message.to_addrs, 2)):
            score = score + case((col.ilike(pat, escape=ESC), weight), else_=0)
        # whole subject equals the search: best hit
        score = score + case((func.lower(Message.subject) == t.text.lower(), 10), else_=0)
    now = utcnow()
    return score + case((Message.date >= now - timedelta(days=30), 2),
                        (Message.date >= now - timedelta(days=365), 1), else_=0)


HEADER_COLUMNS = (Message.subject, Message.from_name, Message.from_addr, Message.to_addrs)


def _document(*columns):
    doc = func.coalesce(columns[0], "")
    for col in columns[1:]:
        doc = doc + " " + func.coalesce(col, "")
    return doc


def _from_address(value: str):
    """Mail from this address or domain (or one below it)."""
    addr, v = func.lower(func.coalesce(Message.from_addr, "")), value.lower()
    inside = contains_pattern(v)
    pats = [inside] if v.startswith("@") else [inside[1:], "%@" + inside[1:], "%." + inside[1:]]
    return or_(*(addr.like(p, escape=ESC) for p in pats))


def _any_of(pq: ParsedQuery, one) -> object:
    """The free text as a condition; ``one(term)`` is the condition of a term."""
    return or_(*(and_(*(not_(one(t)) if t.negated else one(t) for t in alt)) for alt in pq.alternatives))


def _in_text(doc):
    """Condition of a term by looking at the text itself (without the index)."""
    def one(t: Term):
        if not t.pieces:
            return or_(*(func.coalesce(c, "").ilike(contains_pattern(t.text), escape=ESC) for c in HEADER_COLUMNS))
        hit = doc.regexp_match(t.pattern())
        return or_(hit, _from_address(t.text)) if t.address else hit
    return one


def _in_index(pq: ParsedQuery):
    """The free text as a condition for the database function ma_search
    (migration 0039): under row-level security the index could not be used
    directly; the ids are filtered as usual."""
    def found(query: str, patterns: list[str] = ()):
        return select(func.ma_search(query, cast(list(patterns) or None, ARRAY(Text))))

    def one(t: Term):
        if not t.pieces:
            return _in_text(None)(t)
        phrase = len(t.pieces) > 1 and (t.exact or t.negated) and not t.address
        if t.begun_address:       # "info@firm": no word of its own yet, but the beginning of one
            hits = found(f"'{t.pieces[0]}':*", [t.pattern()])
        else:
            hits = found(t.tsquery, [t.pattern()] if phrase else [])
        if t.address:
            hits = union(hits, select(Message.id).where(_from_address(t.text)).correlate(None))
        return Message.id.in_(hits)

    def simple(t: Term) -> bool:
        return bool(t.pieces) and not t.address and (len(t.pieces) == 1 or not (t.exact or t.negated))

    if all(all(map(simple, alt)) and any(not t.negated for t in alt) for alt in pq.alternatives):
        return Message.id.in_(found(" | ".join(
            "(" + " & ".join(("!" if t.negated else "") + t.tsquery for t in alt) + ")" for alt in pq.alternatives)))
    conds = []
    for alt in pq.alternatives:
        together = [t for t in alt if t.pieces and not t.address and not t.negated]
        parts = [Message.id.in_(found(" & ".join(t.tsquery for t in together),
                                      [t.pattern() for t in together if t.exact and len(t.pieces) > 1]))
                 ] if together else []
        parts += [not_(one(t)) if t.negated else one(t) for t in alt if t not in together]
        conds.append(and_(*parts))
    return or_(*conds)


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
    if pq.alternatives:
        columns = HEADER_COLUMNS + ((Message.body_text,) if body else ())
        text = _in_index(pq) if dialect == "postgresql" and body else _any_of(pq, _in_text(_document(*columns)))
        if decrypted_for:
            # an encrypted mail is judged by all of its text, so that an excluded word counts there too
            mine = DecryptedText.owner_id == decrypted_for
            doc = _document(*columns, DecryptedText.subject, DecryptedText.body_text)
            hits = (select(DecryptedText.message_id).join(Message, Message.id == DecryptedText.message_id)
                    .where(mine, _any_of(pq, _in_text(doc))).correlate(None))
            text = or_(and_(text, Message.id.not_in(select(DecryptedText.message_id).where(mine))),
                       Message.id.in_(hits))
        conds.append(text)
    if conds:
        stmt = stmt.where(and_(*conds))
    return stmt, pq
