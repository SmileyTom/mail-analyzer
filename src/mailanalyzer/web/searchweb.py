"""What the mail page shows around a search: the active filters, the filter form,
suggestions while typing and ways out when nothing is found.

Texts are German originals; the page translates them."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import search
from ..models import Contact, ContactAddress, Message, Tag

LABELS = {"from": "Von", "to": "An", "subject": "Betreff", "filename": "Dateiname", "after": "Ab", "before": "Vor", "account": "Postfach",
          "tag": "Tag", "contact": "Kontakt", "list": "Newsletter", "d": "Signiert von", "risk": "Auffälligkeiten",
          "has": "Hat", "is": "Ist", "dkim": "DKIM", "spf": "SPF", "dmarc": "DMARC", "arc": "ARC"}
# filters that a text of their own describes
WHOLE = {("has", "attachment"): "Mit Anhang", ("is", "unread"): "Ungelesen", ("is", "read"): "Gelesen",
         ("is", "flagged"): "Markiert", ("is", "deleted"): "Auf Server gelöscht", ("is", "upload"): "Hochgeladen",
         ("is", "unanalyzed"): "Noch nicht geprüft", ("is", "contact"): "Aus dem Adressbuch",
         ("is", "suspicious"): "Kritische Auffälligkeiten", ("risk", "high"): "Kritische Auffälligkeiten",
         ("risk", "warn"): "Auffälligkeiten mit Hinweis", ("risk", "ok"): "Ohne Auffälligkeiten",
         ("contact", "mismatch"): "Kontakt abweichend bestätigt", ("contact", "changed"): "Kontakt anders signiert",
         ("contact", "ok"): "Kontakt wie gewohnt bestätigt"}

RESULTS = ("pass", "fail", "softfail", "neutral", "none", "temperror", "permerror")
# offered while typing: filter, what it finds, only for the expert view
OFFERS = [("from:", "Absender", False), ("to:", "Empfänger", False), ("subject:", "Betreff", False),
          ("has:attachment", "Mit Anhang", False), ("is:unread", "Ungelesen", False), ("is:flagged", "Markiert", False),
          ("after:", "Datum ab", False), ("before:", "Datum vor", False), ("tag:", "Tag", False),
          ("contact:", "Kontakt", False), ("filename:", "Name eines Anhangs", False), ("account:", "Postfach", False), ("is:read", "Gelesen", False),
          ("is:contact", "Aus dem Adressbuch", False), ("is:deleted", "Auf Server gelöscht", False),
          ("is:upload", "Hochgeladen", False), ("risk:high", "Kritische Auffälligkeiten", False),
          ("risk:warn", "Auffälligkeiten mit Hinweis", True), ("risk:ok", "Ohne Auffälligkeiten", True),
          ("dkim:", "Ergebnis der DKIM-Prüfung", True), ("spf:", "Ergebnis der SPF-Prüfung", True),
          ("dmarc:", "Ergebnis der DMARC-Prüfung", True), ("arc:", "Ergebnis der ARC-Prüfung", True),
          ("d:", "Signiert von dieser Domain", True), ("is:unanalyzed", "Noch nicht geprüft", True)]
STARTERS = 6           # offered before anything is typed
OFFERS_MAX = 5
DATES = ("Letzte 7 Tage", "Letzte 30 Tage", "Dieses Jahr", "Letztes Jahr")

# fields of the filter form: name, filter
FORM = {"from": "from", "to": "to", "subject": "subject", "filename": "filename", "since": "after", "until": "before", "account": "account",
        "tag": "tag", "attachment": "has:attachment", "unread": "is:unread", "flagged": "is:flagged"}
FORM_EXPERT = {"risk": "risk", "dkim": "dkim", "spf": "spf", "dmarc": "dmarc"}
COUNT_MAX = 1000       # hits counted for a way out


def _label(part: search.Part, accounts: dict[str, str]) -> dict:
    """{"text", "value"}: the text is translated, the value is not."""
    whole = WHOLE.get((part.key, search.canonical(part.value)))
    if whole:
        return {"text": whole, "value": "", "negated": part.negated}
    value = accounts.get(part.value.lower(), part.value) if part.key == "account" else part.value
    day = search._date(part.value) if part.key in ("after", "before") else None
    return {"text": LABELS.get(part.key, ""), "value": value, "negated": part.negated, "day": day}


def chips(q: str, accounts: dict[str, str]) -> list[dict]:
    """The filters of the search, each with the search without it."""
    return [{**_label(p, accounts), "rest": search.without(q, p)} for p in search.parse(q).parts if p.key]


def words(q: str) -> str:
    """The free text of a search, for its title."""
    parsed = search.parse(q)
    for part in reversed([p for p in parsed.parts if p.key]):
        q = search.without(q, part)
    return q


def ways_out(q: str, accounts: dict[str, str], count, here: bool, tags) -> list[dict]:
    """Nothing found: what would find something, with the number of mails.
    ``count(q, everywhere, with_tags)`` counts."""
    out = []
    if here:
        out.append({"text": "Überall suchen", "value": "", "q": q, "everywhere": True, "tags": True,
                    "n": count(q, True, True)})
    if tags:
        out.append({"text": "Ohne Tag-Filter", "value": "", "q": q, "everywhere": False, "tags": False,
                    "n": count(q, False, False)})
    parts = search.parse(q).parts
    if len(parts) > 1:
        for p in parts[:5]:
            rest = search.without(q, p)
            out.append({"text": "Ohne „{part}“", "part": _label(p, accounts) if p.key else
                        {"text": "", "value": p.value, "negated": p.negated},
                        "q": rest, "everywhere": False, "tags": True, "n": count(rest, False, True)})
    return [w for w in out if w["n"]]


# ---------------------------------------------------------------- filter form
def _day(text: str, days: int = 0) -> str:
    """The day as the date field wants it (ISO), moved by some days."""
    d = search._date(text) if text else None
    try:
        return (d.date() + timedelta(days=days)).isoformat() if d else ""
    except OverflowError:
        return ""


def form_values(q: str) -> dict[str, str]:
    names = {**FORM, **FORM_EXPERT}
    got = search.filter_values(q, names.values())
    out = {field: got[name] for field, name in names.items()}
    out["since"], out["until"] = _day(out["since"]), _day(out["until"], -1)      # before: names the day after
    return out


def form_query(q: str, fields: dict[str, str]) -> str:
    """The search with the fields of the form; a field that is not sent stays as it is."""
    names = {**FORM, **FORM_EXPERT}
    wanted = {name: str(fields[field])[:200] for field, name in names.items() if field in fields}
    now = search.filter_values(q, names.values())
    for name, shift in (("after", 0), ("before", 1)):
        if name in wanted:
            day = _day(wanted[name], shift)
            # untouched: keep what was typed, also "01.02.2025"
            wanted[name] = now[name] if now[name] and _day(now[name]) == day else day
    return search.with_filters(q, wanted)


# ---------------------------------------------------------------- suggestions
def _periods(today: date) -> list[tuple[str, str]]:
    return list(zip((f"after:{today - timedelta(days=7)}", f"after:{today - timedelta(days=30)}",
                     f"after:{today.year}-01-01", f"after:{today.year - 1}-01-01 before:{today.year}-01-01"), DATES))


def _people(s: Session, typed: str, limit: int = 5) -> list[dict]:
    like = search.contains_pattern(typed.lower())
    names = s.scalars(select(Contact.name).where(or_(
        func.lower(Contact.name).like(like, escape=search.ESC),
        Contact.id.in_(select(ContactAddress.contact_id).where(ContactAddress.address.like(like, escape=search.ESC)))))
        .order_by(Contact.name).limit(3)).all()
    out = [{"kind": "contact", "insert": search.filter_text("contact", n), "text": n, "detail": "Kontakt"}
           for n in names if n]
    addr = func.lower(Message.from_addr)
    rows = s.execute(select(addr, func.max(Message.from_name)).where(Message.from_addr != "", or_(
        addr.like(like, escape=search.ESC), func.lower(Message.from_name).like(like, escape=search.ESC)))
        .group_by(addr).order_by(func.count().desc(), addr).limit(limit)).all()
    return out + [{"kind": "sender", "insert": search.filter_text("from", a), "text": name or a,
                   "detail": a if name else "Absender", "plain": bool(name)} for a, name in rows]


def suggest(s: Session, typed: str, longer: str, expert: bool, accounts: dict[str, str], today: date) -> list[dict]:
    """Suggestions for the word at the cursor. ``longer``: this word with the one
    before it – "anna berg" is one person, not two words.
    kind, insert (replaces the word, or both with "both"), text, detail, open (a value is still missing)."""
    typed, neg = (typed[1:], "-") if typed.startswith("-") else (typed, "")
    typed = typed[:100].strip()
    key, colon, value = typed.partition(":")
    key = search.ALIASES.get(key.lower(), key.lower())
    value = value.strip('"„“”').strip()
    offers = [o for o in OFFERS if expert or not o[2]]

    def offer(insert, text):
        return {"kind": "filter", "insert": insert, "text": insert, "detail": text, "open": insert.endswith(":")}

    if not typed:
        out = [offer(i, t) for i, t, _ in offers[:STARTERS]]
    elif colon and key in search.KNOWN:
        low = value.lower()
        if key in ("from", "to", "contact") and len(value) >= 2:
            out = [p for p in _people(s, value, 8) if (p["kind"] == "contact") == (key == "contact")]
            if key == "to":
                out = [{**p, "insert": "to:" + p["insert"].partition(":")[2]} for p in out]
        elif key == "tag":
            out = _tags(s, low)
        elif key == "account":
            out = [{"kind": "filter", "insert": search.filter_text("account", i), "text": name, "detail": "Postfach"}
                   for i, name in accounts.items() if low in name.lower() or low in i]
        elif key in ("after", "before"):
            out = [{"kind": "filter", "insert": i, "text": i, "detail": t} for i, t in _periods(today)
                   if key == "after" and i[6:].startswith(low)]
        elif key in search.AUTH_FIELDS:
            out = [offer(f"{key}:{r}", "") for r in RESULTS if r.startswith(low)]
        else:
            out = [offer(i, t) for i, t, _ in offers if i.startswith(f"{key}:") and not i.endswith(":")
                   and i.partition(":")[2].startswith(low)]
    elif colon:
        out = []
    else:
        low, out = typed.lower(), []
        if len(typed) >= 2 and not neg:
            people = _people(s, longer) if longer else []
            out = [{**p, "both": True} for p in people] or _people(s, typed)
            out += _tags(s, low)[:3]
        # by its name (also the German one) or by a word of what it finds
        german = [k + ":" for a, k in search.ALIASES.items() if a.startswith(low)]
        out += [offer(i, t) for i, t, _ in offers if i.startswith(low) or i in german
                or (len(low) >= 3 and any(w.startswith(low) for w in t.lower().split()))][:OFFERS_MAX]
    return [{**o, "insert": neg + o["insert"]} for o in out if not (neg and " " in o["insert"] and '"' not in o["insert"])
            ][:12]


def _tags(s: Session, low: str) -> list[dict]:
    names = s.scalars(select(Tag.name).where(func.lower(Tag.name).like(search.contains_pattern(low), escape=search.ESC))
                      .order_by(func.lower(Tag.name)).limit(8)).all()
    return [{"kind": "tag", "insert": search.filter_text("tag", n), "text": n, "detail": "Tag"} for n in names]
