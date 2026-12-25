"""Address book: birthdays – the list of the next ones, the hint in the app, the
notification, and the calendar other programs subscribe to.

A birthday is stored at the contact as "YYYY-MM-DD", or "--MM-DD" without a year.
People born on 29 February are shown on 28 February in other years.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import contactfields as cf
from . import tenancy
from .models import AppUser, Contact

log = logging.getLogger(__name__)

PREFS_KEY = "birthdays"
SENT_KEY = "birthdays_sent"
OFF = -1
MAX_DAYS = 30                   # how far ahead a hint or a notification may look
TITLES = ("paren", "turns")     # "Anna Berg (43)" | "Anna Berg wird 43"
CHECK_SECONDS = 300             # the worker looks for birthdays to announce
YEARS_BACK, YEARS_AHEAD = 1, 2  # the calendar: last year, this one and the two after it
MAX_AGE = 130                   # beyond this the year is a typing mistake: no age is shown


@dataclass
class Prefs:
    hint: int = OFF             # in the app: OFF | 0 (only on the day) | n days before
    notify: int = OFF           # notification: the same
    notify_time: str = "08:00"  # not before this time of the day (server time, like the quiet hours)
    title: str = "paren"        # how the calendar names an entry

    def clean(self) -> "Prefs":
        self.hint, self.notify = _days(self.hint), _days(self.notify)
        m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(self.notify_time or "").strip())
        self.notify_time = f"{int(m.group(1)):02d}:{m.group(2)}" if m else "08:00"
        self.title = self.title if self.title in TITLES else "paren"
        return self


def _days(value) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return OFF
    return n if 0 <= n <= MAX_DAYS else OFF


def prefs(s: Session) -> Prefs:
    from .settings import user_value
    known = {k: v for k, v in user_value(s, PREFS_KEY).items() if k in Prefs.__dataclass_fields__}
    try:
        return Prefs(**known).clean()
    except (TypeError, ValueError):
        return Prefs()


def save_prefs(s: Session, p: Prefs) -> None:
    from .settings import set_user_value
    set_user_value(s, PREFS_KEY, asdict(p.clean()))


# ------------------------------------------------------------------- the days
def day_in(year: int, month: int, day: int) -> date:
    """The birthday in ``year``; 29 February falls on the 28th in other years."""
    if month == 2 and day == 29 and not _leap(year):
        return date(year, 2, 28)
    return date(year, month, day)


def _leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def next_day(month: int, day: int, today: date) -> date:
    this = day_in(today.year, month, day)
    return this if this >= today else day_in(today.year + 1, month, day)


def age_on(born: int | None, when: date) -> int | None:
    """The age reached on that birthday – None without a year, or with one that cannot be right."""
    if born is None:
        return None
    age = when.year - born
    return age if 0 < age <= MAX_AGE else None


@dataclass
class Entry:
    contact_id: int
    name: str
    when: date                  # the next birthday
    age: int | None             # the age reached then
    days: int                   # from today
    shown: bool                 # the contact's switch "show in the birthday calendar"
    month: int
    day: int
    born: int | None
    uid: str
    shared: bool


def entries(s: Session, today: date, *, hidden: bool = False) -> list[Entry]:
    """The current user's contacts with a birthday, the next one first. ``hidden``: also those
    whose switch is off (for the list, where it is set)."""
    stmt = select(Contact.id, Contact.name, Contact.birthday, Contact.birthday_in_calendar, Contact.uid,
                  Contact.shared_from).where(Contact.birthday.is_not(None))
    if not hidden:
        stmt = stmt.where(Contact.birthday_in_calendar.is_(True))
    out = []
    for cid, name, stored, shown, uid, shared_from in s.execute(stmt):
        parts = cf.birthday_parts(stored)
        if parts is None:
            continue
        born, month, day = parts
        try:
            when = next_day(month, day, today)
        except ValueError:
            continue
        out.append(Entry(cid, name or "", when, age_on(born, when), (when - today).days, bool(shown), month, day,
                         born, uid or "", shared_from is not None))
    out.sort(key=lambda e: (e.when, e.name.casefold(), e.contact_id))
    return out


def hint(s: Session, today: date, p: Prefs | None = None) -> list[Entry]:
    """What the app points out today: the birthdays within the days the user chose."""
    p = p or prefs(s)
    if p.hint == OFF:
        return []
    return [e for e in entries(s, today) if e.days <= p.hint]


def local_today(now: datetime | None = None) -> date:
    """Today on the server's clock – the one the quiet hours use, too."""
    return (now or datetime.now(timezone.utc)).astimezone().date()


def when_text(days: int, when: date, lang: str) -> str:
    from .i18n import t
    if days == 0:
        return t("heute", lang)
    if days == 1:
        return t("morgen", lang)
    if days <= MAX_DAYS:
        return t("in {n} Tagen", lang, n=days)
    return date_text(when, lang)


def date_text(when: date, lang: str, year: bool = False) -> str:
    if lang == "en":
        return when.strftime("%d %b %Y" if year else "%d %b").lstrip("0")
    return f"{when.day:02d}.{when.month:02d}." + (str(when.year) if year else "")


def title(name: str, age: int | None, style: str, lang: str) -> str:
    """How an entry is called in the calendar."""
    from .i18n import t
    if style == "turns":
        return t("{name} wird {age}", lang, name=name, age=age) if age is not None \
            else t("{name} hat Geburtstag", lang, name=name)
    return f"{name} ({age})" if age is not None else name


# ---------------------------------------------------------------- the calendar
def _esc(text: str) -> str:
    text = re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", " ", text or "")
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Lines of at most 75 bytes; what is longer goes on in a line that starts with a blank."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    out, start, limit = [], 0, 75
    while start < len(raw):
        end = min(start + limit, len(raw))
        while end < len(raw) and (raw[end] & 0xC0) == 0x80:     # never inside a character
            end -= 1
        out.append(raw[start:end].decode("utf-8"))
        start, limit = end, 74
    return "\r\n ".join(out)


def calendar(s: Session, today: date, lang: str = "de", style: str | None = None) -> str:
    """The current user's birthdays as an iCalendar file. With a year of birth: one all-day
    entry per year, so that its title can carry the age. Without: one entry that comes back
    every year. Nothing but name and day – no numbers, addresses or notes."""
    from .i18n import t
    style = style or prefs(s).title
    stamp = "20000101T000000Z"      # fixed: an entry that did not change is the same at every fetch
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//mail-analyzer//birthdays//EN", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", "X-WR-CALNAME:" + _esc(t("Geburtstage", lang)),
             "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H"]

    def event(uid: str, start: date, summary: str, rule: str = "") -> None:
        lines.extend(["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{start:%Y%m%d}",
                      f"DTEND;VALUE=DATE:{start + timedelta(days=1):%Y%m%d}"])
        if rule:
            lines.append("RRULE:" + rule)
        lines.extend(["SUMMARY:" + _esc(summary), "TRANSP:TRANSPARENT", "END:VEVENT"])

    for e in sorted(entries(s, today), key=lambda e: (e.month, e.day, e.name.casefold(), e.contact_id)):
        key = f"{re.sub(r'[^A-Za-z0-9-]', '', e.uid)[:64]}-{e.contact_id}"
        first = today.year - YEARS_BACK
        if e.born is None:
            # the last day of February is the 29th in leap years and the 28th in the others
            rule = "FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=-1" if (e.month, e.day) == (2, 29) else "FREQ=YEARLY"
            event(f"{key}@birthdays.mail-analyzer", day_in(2000, e.month, e.day), title(e.name, None, style, lang), rule)
            continue
        for year in range(first, today.year + YEARS_AHEAD + 1):
            if year < e.born:
                continue
            when = day_in(year, e.month, e.day)
            event(f"{key}-{year}@birthdays.mail-analyzer", when, title(e.name, age_on(e.born, when), style, lang))
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


# ------------------------------------------------------------ the notification
def announce(factory, config, now: datetime | None = None) -> int:
    """Worker: queue a notification for every birthday that is due for one – once per birthday.
    Returns how many were queued."""
    from . import notify
    from .settings import set_user_value, user_value
    now = now or datetime.now(timezone.utc)
    local = now.astimezone()
    today, minute = local.date(), f"{local.hour:02d}:{local.minute:02d}"
    with tenancy.system(), factory() as s:
        users = list(s.scalars(select(AppUser.id).where(AppUser.disabled_at.is_(None))))
    queued = 0
    for uid in users:
        try:
            with tenancy.as_user(uid), factory() as s:
                p = prefs(s)
                if p.notify == OFF or notify.in_quiet_hours(notify.prefs(s), now):
                    continue
                if not notify.has_channel(s, uid):
                    continue
                sent = {k: v for k, v in user_value(s, SENT_KEY).items()
                        if isinstance(v, str) and v >= today.isoformat()}      # what is over is forgotten
                before = dict(sent)
                for e in entries(s, today):
                    if e.days > p.notify or sent.get(str(e.contact_id)) == e.when.isoformat():
                        continue
                    # due from the chosen time on the first day – and for all of the days after it,
                    # so that quiet hours over midnight only delay it
                    if e.days == p.notify and minute < p.notify_time:
                        continue
                    row = notify.enqueue(s, uid, "birthday", f"bday-{uid}-{e.contact_id}-{e.when.isoformat()}",
                                         {"contact_id": e.contact_id, "name": e.name[:120], "age": e.age,
                                          "date": e.when.isoformat()}, ref_id=e.contact_id)
                    sent[str(e.contact_id)] = e.when.isoformat()
                    queued += 1 if row is not None else 0
                if sent != before:
                    set_user_value(s, SENT_KEY, sent or None)
                    s.commit()
        except Exception:       # noqa: BLE001 – one user's trouble must not keep the others waiting
            log.exception("announcing birthdays of user %s", uid)
    return queued


def notification_text(data: dict, content: str, lang: str, today: date | None = None) -> dict:
    """Title and text of a birthday notification, by the user's rule for what a notification
    may say: everything, the name only, or nothing."""
    from .i18n import t
    try:
        when = date.fromisoformat(str(data.get("date")))
    except ValueError:
        when = today or local_today()
    days = (when - (today or local_today())).days
    head = {0: t("Geburtstag heute", lang), 1: t("Geburtstag morgen", lang)}.get(days) \
        or (t("Geburtstag in {n} Tagen", lang, n=days) if days > 1 else t("Geburtstag", lang))
    name, age = str(data.get("name") or ""), data.get("age")
    if content == "full":
        body = title(name, age if isinstance(age, int) else None, "turns" if isinstance(age, int) else "paren", lang)
    elif content == "sender":
        body = name
    else:
        body = ""
    return {"title": head, "body": body, "url": "/contacts/birthdays", "tag": f"bday-{data.get('contact_id')}"}


def loop(live, factory, stop: threading.Event) -> None:
    """The worker thread: looks every few minutes whether a birthday is to be announced."""
    while not stop.wait(CHECK_SECONDS):
        started = time.monotonic()
        try:
            n = announce(factory, live.get())
            if n:
                log.info("birthdays: %d notifications queued in %.1fs", n, time.monotonic() - started)
        except Exception:       # noqa: BLE001
            log.exception("announcing birthdays")
