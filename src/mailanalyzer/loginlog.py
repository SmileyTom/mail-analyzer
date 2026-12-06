"""Sign-in history: what happened, where from, and what the people see of it.

* Every sign-in and every failed attempt becomes a ``LoginEvent`` (country and
  network looked up locally, geoip.py; the kind of device, never the raw
  browser text) and counts in ``LoginDaily`` for the charts. Failed attempts
  are stored one by one only up to ``MAX_FAILED_ROWS`` a day – a distributed
  attack fills the counters, not the database.
* The admin's rules for the whole installation (``Protection``) and each
  user's own switch for the notice about failed attempts live here too.
* Failed attempts are fended off quietly: users in the simple view never see
  them, experts only while their switch is on (statistics show them anyway).

Writing happens in system context (the sign-in runs before anybody is logged
in); reading as the user, or – for the admin statistics – for everybody.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import countries, geoip
from .loginwatch import device_kind, ip_kind
from .models import AppUser, AuthCredential, LoginDaily, LoginEvent, SecurityAlert, Setting
from .settings import set_user_value, user_value

log = logging.getLogger(__name__)

FAILED = ("failed", "stepup_failed", "denied")
OUTCOMES = ("ok", "failed", "stepup", "stepup_failed", "denied", "allowed_risky")
MAX_FAILED_ROWS = 1000          # single failed attempts kept per day; the rest only counts
DAILY_KEEP_DAYS = 400           # counts for the charts: a bit more than a year
PREFS_KEY = "loginwatch_prefs"
POLICY_KEY = "login_protection"
ALERT_EVENTS = ("risky", "stepup", "denied", "not_me", "attack", "health")

_fail_rows_lock = threading.Lock()
_fail_rows: dict[str, int] = {}


# ------------------------------------------------------------------ the admin's rules
@dataclass
class Protection:
    """Sign-in protection of the installation (Settings → Security, admins)."""
    risk: bool = True                     # compare sign-ins with the user's history
    geo: bool = True                      # download the geo data (monthly) and the Tor list (daily)
    retention_days: int = 90              # single events; daily counts stay longer
    countries: list[str] = field(default_factory=list)      # always usual, besides the learned ones
    travel: list[dict] = field(default_factory=list)        # {"user": id or 0, "country": "ES", "until": "YYYY-MM-DD"}
    without_factor: str = "deny"          # level 2 and no further factor: deny | allow
    ai_provider: int | None = None        # second opinion (an admin's AI provider), None = off
    ai_cloud_ok: bool = False             # the admin confirmed sending features to a cloud provider
    alert_banner: bool = True             # banner at the top for admins
    alert_status: bool = True             # notes on the status page
    webhook: str = ""                     # Home Assistant webhook URL, encrypted (secretbox)
    webhook_events: list[str] = field(default_factory=lambda: list(ALERT_EVENTS))
    link_base: str = ""                   # the app's address as the admin uses it (links in the webhook)
    lang: str = "de"                      # language of the webhook messages

    def clean(self) -> "Protection":
        self.retention_days = max(7, min(int(self.retention_days or 90), 730))
        self.countries = sorted({c.upper() for c in self.countries if isinstance(c, str) and countries.valid(c)})
        trips = []
        for t in self.travel if isinstance(self.travel, list) else []:
            if not isinstance(t, dict) or not countries.valid(str(t.get("country") or "")):
                continue
            try:
                until = date.fromisoformat(str(t.get("until")))
            except ValueError:
                continue
            trips.append({"user": int(t.get("user") or 0), "country": str(t["country"]).upper(),
                          "until": until.isoformat()})
        self.travel = trips[:50]
        if self.without_factor not in ("deny", "allow"):
            self.without_factor = "deny"
        self.webhook_events = [e for e in self.webhook_events if e in ALERT_EVENTS]
        base = urlsplit(str(self.link_base or ""))
        self.link_base = f"{base.scheme}://{base.netloc}" if base.scheme in ("http", "https") and base.netloc else ""
        self.lang = self.lang if self.lang in ("de", "en") else "de"
        if self.ai_provider is not None:
            try:
                self.ai_provider = int(self.ai_provider)
            except (TypeError, ValueError):
                self.ai_provider = None
        return self

    def trips_for(self, uid: int, today: date) -> set[str]:
        return {t["country"] for t in self.travel
                if t.get("user") in (0, uid) and t.get("until", "") >= today.isoformat()}


def load_protection(s: Session) -> Protection:
    row = s.get(Setting, POLICY_KEY)
    value = dict(row.value or {}) if row is not None else {}
    known = {k: v for k, v in value.items() if k in Protection.__dataclass_fields__}
    try:
        return Protection(**known).clean()
    except (TypeError, ValueError):
        return Protection()


def save_protection(s: Session, p: Protection) -> None:
    value = asdict(p.clean())
    row = s.get(Setting, POLICY_KEY)
    if row is None:
        s.add(Setting(key=POLICY_KEY, value=value))
    else:
        row.value = value
        row.updated_at = datetime.now(timezone.utc)


# ------------------------------------------------------------------ a user's own switch
def prefs(s: Session) -> dict:
    """The current user's choices (user context)."""
    value = user_value(s, PREFS_KEY)
    return {"notify_failed": value.get("notify_failed", True) is not False}


def save_prefs(s: Session, notify_failed: bool) -> None:
    set_user_value(s, PREFS_KEY, {"notify_failed": bool(notify_failed)})


def wants_failure_notice(s: Session, uid: int, config) -> bool:
    """Only experts with the switch on hear about fended-off attempts."""
    from . import tenancy
    from .settings import effective_ui
    with tenancy.as_user(uid):
        if effective_ui(s, config).view != "expert":
            return False
        return prefs(s)["notify_failed"]


# ------------------------------------------------------------------ recording
def _detail_allowed(day: str) -> bool:
    with _fail_rows_lock:
        n = _fail_rows.get(day, 0)
        if len(_fail_rows) > 3:
            for k in sorted(_fail_rows)[:-2]:
                _fail_rows.pop(k, None)
        if n >= MAX_FAILED_ROWS:
            return False
        _fail_rows[day] = n + 1
        return True


def _count(s: Session, day: date, owner: int, outcome: str, net: str, country: str) -> None:
    table = LoginDaily.__table__
    name = s.get_bind().dialect.name
    if name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as dialect_insert
    else:
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
    stmt = dialect_insert(table).values(day=day, owner_id=owner, outcome=outcome, net=net[:8],
                                        country=country[:2], count=1)
    stmt = stmt.on_conflict_do_update(index_elements=["day", "owner_id", "outcome", "net", "country"],
                                      set_={"count": table.c.count + 1})
    s.execute(stmt)


def record(s: Session, data_dir: str | Path, *, owner_id: int | None, outcome: str, factor: str = "",
           ip: str = "", user_agent: str = "", via: str = "", session: str = "", risk: int = 0,
           reasons: list | None = None, ai: dict | None = None, ask: bool = False,
           place: geoip.Place | None = None, now: datetime | None = None) -> LoginEvent | None:
    """Store a sign-in or a failed attempt (system context; the caller commits).
    Returns the event row, or None when only the counter went up."""
    from . import tenancy
    now = now or datetime.now(timezone.utc)
    place = place or geoip.lookup(data_dir, ip)
    outcome = outcome if outcome in OUTCOMES else "failed"
    with tenancy.system():          # before anybody is logged in; unknown names have no owner
        _count(s, now.date(), owner_id or 0, outcome, place.net, place.country)
        if outcome in FAILED and outcome != "denied" and not _detail_allowed(now.date().isoformat()):
            return None
        return _add_event(s, owner_id, now, outcome, factor, via, ip, place, user_agent, risk, reasons, ai,
                          session, ask)


def _add_event(s: Session, owner_id, now, outcome, factor, via, ip, place, user_agent, risk, reasons, ai,
               session, ask) -> LoginEvent:
    ev = LoginEvent(owner_id=owner_id or None, at=now, outcome=outcome, factor=(factor or "")[:16],
                    via=(via or "")[:8], ip=(ip or "")[:64], ip_kind=ip_kind(ip), country=place.country,
                    asn=place.asn, asn_org=place.asn_org[:128], net=place.net,
                    device=device_kind(user_agent)[:48], risk=max(0, min(int(risk or 0), 2)),
                    reasons=list(reasons) if reasons else None, ai=ai or None, session=(session or "")[:16],
                    ask=bool(ask))
    s.add(ev)
    s.flush()
    return ev


def safely(factory, data_dir, **kwargs) -> None:
    """``record`` in its own transaction – for the failure path, where nothing may break the answer."""
    try:
        with factory() as s:
            record(s, data_dir, **kwargs)
            s.commit()
    except Exception:                                   # noqa: BLE001 – the sign-in answer must not fail
        log.exception("recording a sign-in event")


def event_of_session(s: Session, session_id: str | None) -> LoginEvent | None:
    """The sign-in that started this session (user context: only the own ones)."""
    if not session_id:
        return None
    return s.scalar(select(LoginEvent).where(LoginEvent.session == session_id[:16])
                    .order_by(LoginEvent.id.desc()).limit(1))


# ------------------------------------------------------------------ keeping it small
def cleanup(s: Session, keep_days: int, now: datetime | None = None) -> int:
    """Drop single events and settled warnings after the retention period, counts after about
    a year (system context)."""
    now = now or datetime.now(timezone.utc)
    n = s.execute(delete(LoginEvent).where(LoginEvent.at < now - timedelta(days=keep_days))).rowcount or 0
    s.execute(delete(LoginDaily).where(LoginDaily.day < (now - timedelta(days=DAILY_KEEP_DAYS)).date()))
    s.execute(delete(SecurityAlert).where(SecurityAlert.resolved_at.is_not(None),
                                          SecurityAlert.updated_at < now - timedelta(days=keep_days)))
    return n


# ------------------------------------------------------------------ statistics
def _scope(stmt, everyone: bool):
    """The one place that reads every user's sign-ins: admin statistics (the caller checked the role)."""
    return stmt.execution_options(all_users=True) if everyone else stmt


@dataclass
class LoginStats:
    days: int
    per_day: list[tuple[date, dict]]                 # day → {"ok", "failed", "blocked"}
    totals: dict
    failed_by_net: dict
    countries: list[tuple[str, int, int]]            # code, ok, failed
    networks: list[tuple[str, int, int]]             # organisation, ok, failed
    users: list[dict]                                # admins only
    recent: list[LoginEvent]
    unknown_names: int


def build(s: Session, days: int = 30, everyone: bool = False, today: date | None = None) -> LoginStats:
    """Sign-in statistics: the own (user context) or, for admins, everybody's."""
    today = today or datetime.now(timezone.utc).date()
    since = today - timedelta(days=days - 1)
    rows = s.execute(_scope(select(LoginDaily.day, LoginDaily.outcome, LoginDaily.net, LoginDaily.owner_id,
                                   func.sum(LoginDaily.count))
                            .where(LoginDaily.day >= since)
                            .group_by(LoginDaily.day, LoginDaily.outcome, LoginDaily.net, LoginDaily.owner_id),
                            everyone)).all()
    per: dict[date, dict] = {since + timedelta(days=i): {"ok": 0, "failed": 0, "blocked": 0} for i in range(days)}
    totals = {"ok": 0, "failed": 0, "blocked": 0, "risky": 0}
    by_net: dict[str, int] = {}
    unknown = 0
    for day, outcome, net, owner, n in rows:
        n = int(n or 0)
        bucket = "ok" if outcome in ("ok", "stepup", "allowed_risky") else (
            "blocked" if outcome == "denied" else "failed")
        if day in per:
            per[day][bucket] += n
        totals[bucket] += n
        if outcome == "allowed_risky":
            totals["risky"] += n
        if bucket != "ok":
            by_net[net or "unknown"] = by_net.get(net or "unknown", 0) + n
        if owner == 0:
            unknown += n
    crow = s.execute(_scope(select(LoginDaily.country, LoginDaily.outcome, func.sum(LoginDaily.count))
                            .where(LoginDaily.day >= since, LoginDaily.country != "")
                            .group_by(LoginDaily.country, LoginDaily.outcome), everyone)).all()
    cmap: dict[str, list[int]] = {}
    for code, outcome, n in crow:
        entry = cmap.setdefault(code, [0, 0])
        entry[0 if outcome in ("ok", "stepup", "allowed_risky") else 1] += int(n or 0)
    since_dt = datetime.combine(since, datetime.min.time(), timezone.utc)
    nrow = s.execute(_scope(select(LoginEvent.asn_org, LoginEvent.outcome, func.count())
                            .where(LoginEvent.at >= since_dt, LoginEvent.asn_org != "")
                            .group_by(LoginEvent.asn_org, LoginEvent.outcome), everyone)).all()
    nmap: dict[str, list[int]] = {}
    for org, outcome, n in nrow:
        entry = nmap.setdefault(org, [0, 0])
        entry[0 if outcome in ("ok", "stepup", "allowed_risky") else 1] += int(n or 0)
    recent = list(s.scalars(_scope(select(LoginEvent).where(LoginEvent.at >= since_dt)
                                   .order_by(LoginEvent.at.desc(), LoginEvent.id.desc()).limit(60), everyone)))
    users = _users(s, since, since_dt) if everyone else []
    return LoginStats(days=days, per_day=sorted(per.items()), totals=totals, failed_by_net=by_net,
                      countries=sorted(((c, v[0], v[1]) for c, v in cmap.items()), key=lambda x: -(x[1] + x[2])),
                      networks=sorted(((o, v[0], v[1]) for o, v in nmap.items()), key=lambda x: -(x[1] + x[2]))[:12],
                      users=users, recent=recent, unknown_names=unknown)


def _users(s: Session, since: date, since_dt: datetime) -> list[dict]:
    """Per user: sign-ins, failed attempts, last sign-in, countries, further factor (admins)."""
    people = list(s.scalars(_scope(select(AppUser).order_by(AppUser.id), True)))
    counts = s.execute(_scope(select(LoginDaily.owner_id, LoginDaily.outcome, func.sum(LoginDaily.count))
                              .where(LoginDaily.day >= since).group_by(LoginDaily.owner_id, LoginDaily.outcome),
                              True)).all()
    per: dict[int, dict] = {}
    for owner, outcome, n in counts:
        entry = per.setdefault(owner, {"ok": 0, "failed": 0})
        entry["ok" if outcome in ("ok", "stepup", "allowed_risky") else "failed"] += int(n or 0)
    last = dict(s.execute(_scope(select(LoginEvent.owner_id, func.max(LoginEvent.at))
                                 .where(LoginEvent.outcome.in_(("ok", "stepup", "allowed_risky")))
                                 .group_by(LoginEvent.owner_id), True)).all())
    seen = s.execute(_scope(select(LoginEvent.owner_id, LoginEvent.country).distinct()
                            .where(LoginEvent.at >= since_dt, LoginEvent.country != "",
                                   LoginEvent.outcome.in_(("ok", "stepup", "allowed_risky"))), True)).all()
    places: dict[int, set] = {}
    for owner, code in seen:
        places.setdefault(owner, set()).add(code)
    factors = s.execute(_scope(select(AuthCredential.owner_id, AuthCredential.kind).distinct()
                               .where(AuthCredential.pending.is_(False),
                                      AuthCredential.kind.in_(("totp", "passkey"))), True)).all()
    second: dict[int, set] = {}
    for owner, kind in factors:
        second.setdefault(owner, set()).add(kind)
    return [{"id": u.id, "name": u.label or u.username, "ok": per.get(u.id, {}).get("ok", 0),
             "failed": per.get(u.id, {}).get("failed", 0), "last": last.get(u.id),
             "countries": sorted(places.get(u.id, set())), "factors": sorted(second.get(u.id, set())),
             "disabled": u.disabled_at is not None} for u in people]


def country_label(code: str, lang: str = "de") -> str:
    return countries.name(code, lang) if code else ""
