"""How usual is a sign-in? (sign-in protection, part 2 and 3)

A sign-in whose first factor was right is compared with the user's trusted
sign-ins of the last 90 days (loginlog) and gets a level:

* 0 usual – nothing happens;
* 1 unusual – allowed; the admin is told, the user asked later "was it you?";
* 2 very likely a break-in – a further factor is demanded; without one the
  admin's rule decides (refuse by default – indistinguishable from a wrong
  password).

Signals (help: login-protection#stufen) – strong: a country new for the user
and not allowed in this installation, data centre/VPN or Tor, impossible
travel, many wrong passwords just before; medium: country new for the user but
allowed, network new, kind of device new; weak: unusual hour. Level 2 needs two
strong or a strong and a medium signal; level 1 one strong, two medium, or a
medium and a weak one.

Home network and Tailscale are trusted. As long as a user has no trusted
sign-in the app is still learning (level 0). Sign-ins of level 1 and 2 only
count as known once the user said "yes, that was me" (or passed a further
factor). The question is put only to a session whose network and kind of device
the user has had for a week or longer (or the home network), so that an intruder
who got in from a fresh network cannot answer it for the user.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from . import countries, geoip, loginlog, secalerts, tenancy
from .loginwatch import FAIL_KEY, SEEN_KEY, device_kind
from .models import AppUser, AuthSession, LoginEvent
from .settings import user_value

log = logging.getLogger(__name__)

STRONG = ("country_foreign", "hosting", "tor", "travel", "guessed")
MEDIUM = ("country_new", "network_new", "device_new")
WEAK = ("hour_unusual",)
REASON_LABELS = {
    "country_foreign": "Land neu und nicht erlaubt",
    "country_new": "Land neu für diesen Benutzer",
    "hosting": "Rechenzentrum, Cloud oder VPN",
    "tor": "Tor",
    "travel": "unmögliche Reise",
    "guessed": "viele falsche Passwörter kurz davor",
    "network_new": "Netz neu",
    "device_new": "Gerät neu",
    "hour_unusual": "ungewöhnliche Uhrzeit",
    "ai": "KI hält sie für verdächtig",
}
SUCCESS = ("ok", "stepup", "allowed_risky")
STRONG_FACTORS = ("passkey", "totp")
KNOWN_DAYS = 90
TRAVEL_WINDOW = timedelta(hours=4)      # another continent within this time: hardly by plane
GUESSED_AFTER = 10                      # wrong passwords since the last sign-in, within a day
HOURS_NEEDED = 20                       # sign-ins before the hour of day says anything
QUESTIONS_MAX = 3
SETTLED_DAYS = 7                        # so long a network and device must be known to answer "was it you?"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def level_of(reasons) -> int:
    strong = sum(1 for r in reasons if r in STRONG or r == "ai")
    medium = sum(1 for r in reasons if r in MEDIUM)
    weak = sum(1 for r in reasons if r in WEAK)
    if strong >= 2 or (strong and medium):
        return 2
    if strong or medium >= 2 or (medium and weak):
        return 1
    return 0


def _trusted():
    """Sign-ins that teach the app: usual ones, confirmed ones, and those with a further factor."""
    return (LoginEvent.outcome.in_(SUCCESS),
            or_(LoginEvent.confirmed.is_(None), LoginEvent.confirmed == "yes"),
            or_(LoginEvent.risk == 0, LoginEvent.confirmed == "yes", LoginEvent.outcome == "stepup"))


@dataclass
class Known:
    countries: set = field(default_factory=set)
    asns: set = field(default_factory=set)
    devices: set = field(default_factory=set)
    hours: list = field(default_factory=list)
    last: tuple | None = None                  # (country, time) of the latest trusted sign-in with a country
    count: int = 0


def known(s: Session, uid: int, data_dir, now: datetime | None = None) -> Known:
    """What is usual for this user: trusted sign-ins of 90 days and the addresses/devices
    remembered before 1.8.0 (``login_seen``)."""
    now = now or _now()
    k = Known()
    with tenancy.as_user(uid):
        rows = s.execute(select(LoginEvent.country, LoginEvent.asn, LoginEvent.device, LoginEvent.at)
                         .where(LoginEvent.owner_id == uid, LoginEvent.at >= now - timedelta(days=KNOWN_DAYS),
                                *_trusted())
                         .order_by(LoginEvent.at.desc()).limit(2000)).all()
        seen = user_value(s, SEEN_KEY)
    for country, asn, device, at in rows:
        k.count += 1
        if country:
            k.countries.add(country)
            if k.last is None:
                k.last = (country, _aware(at))
        if asn:
            k.asns.add(asn)
        k.devices.add(device or "")
        if at is not None:
            k.hours.append(_aware(at).hour)
    for ip in [x for x in seen.get("ips") or [] if isinstance(x, str)][:30]:
        k.count += 1
        place = geoip.lookup(data_dir, ip)
        if place.country:
            k.countries.add(place.country)
        if place.asn:
            k.asns.add(place.asn)
    for agent in [x for x in seen.get("agents") or [] if isinstance(x, str)][:15]:
        k.devices.add(agent)
    return k


def allowed_countries(s: Session, p: loginlog.Protection, uid: int, now: datetime | None = None) -> set[str]:
    """The admin's list, the user's trips, and every country somebody of this installation
    signed in from (trusted) in the last 90 days."""
    now = now or _now()
    out = set(p.countries) | p.trips_for(uid, now.date())
    with tenancy.system():          # all users of the installation (only country codes leave this query)
        out |= {c for c in s.scalars(select(LoginEvent.country).distinct()
                                     .where(LoginEvent.at >= now - timedelta(days=KNOWN_DAYS),
                                            LoginEvent.country != "", *_trusted())) if c}
    return out


@dataclass
class Assessment:
    level: int = 0
    reasons: list = field(default_factory=list)
    place: geoip.Place = field(default_factory=geoip.Place)
    device: str = ""
    learning: bool = False
    ai: dict | None = None
    known: Known | None = field(default=None, repr=False, compare=False)   # for the AI; never in the flow
    failed_before: int = 0

    def as_flow(self) -> dict:
        return {"level": self.level, "reasons": list(self.reasons), "ai": self.ai, "learning": self.learning}

    @classmethod
    def from_flow(cls, value) -> "Assessment":
        if not isinstance(value, dict):
            return cls()
        reasons = [r for r in value.get("reasons") or [] if isinstance(r, str)][:12]
        try:
            level = max(0, min(int(value.get("level") or 0), 2))
        except (TypeError, ValueError):
            level = 0
        ai = value.get("ai") if isinstance(value.get("ai"), dict) else None
        return cls(level=level, reasons=reasons, ai=ai, learning=bool(value.get("learning")))


def assess(s: Session, data_dir, uid: int, ip: str, user_agent: str, now: datetime | None = None,
           protection: loginlog.Protection | None = None, place: geoip.Place | None = None) -> Assessment:
    """Rate a sign-in of ``uid`` whose first factor was right. Never raises."""
    now = now or _now()
    p = protection or loginlog.load_protection(s)
    a = Assessment(place=place or geoip.lookup(data_dir, ip), device=device_kind(user_agent))
    if not p.risk or a.place.net in ("home", "tailnet"):
        return a
    try:
        k = known(s, uid, data_dir, now)
        a.known = k
        if not k.count:
            a.learning = True
            return a
        reasons: list[str] = []
        country, asn, net = a.place.country, a.place.asn, a.place.net
        if country and country not in k.countries:
            reasons.append("country_new" if country in allowed_countries(s, p, uid, now) else "country_foreign")
        if net in ("hosting", "tor") and asn not in k.asns:
            reasons.append(net)
        elif asn and asn not in k.asns and not (country and country not in k.countries):
            reasons.append("network_new")          # a new country brings a new network anyway
        if (k.last and country and k.last[0] != country and k.last[1] is not None
                and now - k.last[1] < TRAVEL_WINDOW
                and countries.continent(k.last[0]) != countries.continent(country)):
            reasons.append("travel")
        if k.devices and a.device not in k.devices:
            reasons.append("device_new")
        with tenancy.as_user(uid):
            fails = user_value(s, FAIL_KEY)
        a.failed_before = int(fails.get("count") or 0)
        last = _stamp(fails.get("last_at"))
        if int(fails.get("count") or 0) >= GUESSED_AFTER and last and now - last < timedelta(days=1):
            reasons.append("guessed")
        if len(k.hours) >= HOURS_NEEDED:
            near = {(now.hour + d) % 24 for d in (-1, 0, 1)}
            if not any(h in near for h in k.hours):
                reasons.append("hour_unusual")
        a.reasons, a.level = reasons, level_of(reasons)
    except Exception:                                   # noqa: BLE001 – rating must never break a sign-in
        log.exception("rating a sign-in")
    return a


def _stamp(value) -> datetime | None:
    try:
        return _aware(datetime.fromisoformat(value)) if value else None
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ level 2: a further factor
def plan_step_up(s: Session, uid: int, paths: list[list[str]], done: list[str]) -> tuple[str, list]:
    """What level 2 needs after the factors ``done``:

    * ("covered", []) – every way on asks a passkey or code anyway (or one was used);
    * ("stepup", paths) – the own further factor in addition;
    * ("none", []) – the user has none: the admin's rule decides.
    """
    from . import auth
    if set(done) & set(STRONG_FACTORS):
        return "covered", []
    rest = [p for p in paths if p[:len(done)] == done and len(p) > len(done)]
    if rest and all(set(p[len(done):]) & set(STRONG_FACTORS) for p in rest):
        return "covered", []
    with tenancy.as_user(uid):
        have = auth.configured_factors(s)
    extra = [[*done, f] for f in STRONG_FACTORS if f in have]
    return ("stepup", extra) if extra else ("none", [])


def outcome_of(level: int, done) -> str:
    if level <= 0:
        return "ok"
    if level >= 2 and set(done or ()) & {"passkey", "totp", "recovery"}:
        return "stepup"
    return "allowed_risky"


# ------------------------------------------------------------------ telling the admin
def _display_name(s: Session, uid: int | None) -> str:
    if not uid:
        return ""
    with tenancy.system():
        user = s.get(AppUser, uid)
    return (user.label or user.username) if user is not None else ""


def alert_for(s: Session, ev: LoginEvent, now: datetime | None = None) -> int | None:
    """The warning that belongs to a recorded sign-in (or None for a usual one)."""
    now = now or _now()
    day = now.date().isoformat()
    who = ev.owner_id or 0
    where = ev.country or ev.net or "?"
    data = {"user": _display_name(s, ev.owner_id), "country": ev.country,
            "country_name": countries.name(ev.country, "de") if ev.country else "", "device": ev.device,
            "net": ev.net, "level": ev.risk, "reasons": list(ev.reasons or []), "outcome": ev.outcome,
            "uid": ev.owner_id, "link": "/stats/logins"}
    if ev.outcome == "denied":
        kind, key, severity = "denied", f"denied:{who}:{day}", "alert"
        data["text"] = "Abgelehnt, obwohl das Passwort stimmte."
    elif ev.outcome == "stepup_failed":
        kind, key, severity = "stepup", f"flow:{ev.session}", "warn"
        data["text"] = "Passwort richtig, zweiter Faktor falsch."
    elif ev.outcome == "stepup":
        kind, key, severity = "stepup", f"stepup:{who}:{where}:{day}", "info"
        data["text"] = "Mit zusätzlichem Faktor bestätigt."
    elif ev.outcome == "allowed_risky":
        kind, key = "risky", f"risky:{who}:{where}:{day}"
        severity = "alert" if ev.risk >= 2 else "warn"
        data["text"] = ("Sehr verdächtig, ohne weiteren Faktor zugelassen." if ev.risk >= 2
                        else "Zugelassen; der Benutzer wird später gefragt.")
    else:
        return None
    from . import notify
    notify.login_event(s, ev)           # the user concerned, if the admin wants that
    return secalerts.raise_alert(s, kind, key, severity, user_id=ev.owner_id, event_id=ev.id, data=data,
                                 now=now).id


def settle_flow(s: Session, uid: int, flow_sid: str) -> None:
    """The same sign-in attempt got through after a wrong code: it was a typo, not an intruder."""
    if not flow_sid:
        return
    with tenancy.as_user(uid):
        s.execute(update(LoginEvent).where(LoginEvent.owner_id == uid, LoginEvent.session == flow_sid[:16],
                                           LoginEvent.outcome == "stepup_failed", LoginEvent.confirmed.is_(None))
                  .values(confirmed="yes", confirmed_at=_now(), ask=False))
    secalerts.resolve(s, key=f"flow:{flow_sid[:16]}")


# ------------------------------------------------------------------ "was it you?"
def questions(s: Session, uid: int, keep_days: int = 90) -> list[LoginEvent]:
    """Unanswered unusual sign-ins of the current user, newest first (user context)."""
    since = _now() - timedelta(days=keep_days)
    return list(s.scalars(select(LoginEvent).where(LoginEvent.owner_id == uid, LoginEvent.ask.is_(True),
                                                   LoginEvent.confirmed.is_(None), LoginEvent.at >= since)
                          .order_by(LoginEvent.at.desc()).limit(QUESTIONS_MAX)))


def may_ask(s: Session, session_id: str | None, about: LoginEvent | None = None) -> bool:
    """Only a session that started with a usual sign-in may answer – otherwise an
    intruder could simply click "yes". Usual here means more than level 0: a single new
    network or device is level 0 too, so the network and the kind of device of this session
    must have been known for a while before the sign-in asked about (review 8, A8-03).
    Without ``about``: whether this session may answer anything at all."""
    mine = loginlog.event_of_session(s, session_id)
    if mine is None or mine.risk != 0 or mine.outcome != "ok":
        return False
    if mine.net in ("home", "tailnet"):
        return True
    before = min(_aware(mine.at), _aware(about.at)) if about is not None else _aware(mine.at)
    query = select(LoginEvent.id).where(
        LoginEvent.owner_id == mine.owner_id, LoginEvent.id != mine.id, LoginEvent.device == mine.device,
        LoginEvent.at <= before - timedelta(days=SETTLED_DAYS),
        LoginEvent.at >= before - timedelta(days=KNOWN_DAYS), *_trusted())
    if mine.asn:
        query = query.where(LoginEvent.asn == mine.asn)
    else:
        query = query.where(LoginEvent.asn.is_(None), LoginEvent.net == mine.net, LoginEvent.country == mine.country)
    return s.scalar(query.limit(1)) is not None


def end_login_sessions(s: Session, owner_id: int, session_prefix: str, keep: str | None = None) -> int:
    """End the sessions a sign-in started (an admin may do this for anybody)."""
    if not session_prefix or len(session_prefix) < 16:
        return 0
    with tenancy.system():
        query = select(AuthSession.id).where(AuthSession.owner_id == owner_id, AuthSession.revoked_at.is_(None),
                                             AuthSession.id.like(session_prefix[:16] + "%"))
        if keep:
            query = query.where(AuthSession.id != keep)
        ended = list(s.scalars(query))
        if not ended:
            return 0
        s.execute(update(AuthSession).where(AuthSession.id.in_(ended)).values(revoked_at=_now()))
    from . import notify
    notify.forget_sessions(s, ended)        # web push switched on in that sign-in ends with it
    return len(ended)


def end_event_sessions(s: Session, event_id: int) -> int:
    """An admin ends the sessions of a warned sign-in (of any user)."""
    with tenancy.system():
        ev = s.get(LoginEvent, event_id)
        owner, prefix = (ev.owner_id, ev.session) if ev is not None else (None, "")
    return end_login_sessions(s, owner, prefix) if owner and prefix else 0


def answer(s: Session, uid: int, event_id: int, yes: bool, current_session: str | None,
           end_others: bool = False) -> dict | None:
    """The user's answer (user context). Similar unanswered sign-ins (same country, network
    and device) get the same answer. Returns what happened, or None if not allowed."""
    from . import auth
    ev = s.get(LoginEvent, event_id)
    if ev is None or ev.owner_id != uid or not ev.ask or ev.confirmed is not None:
        return None
    if not may_ask(s, current_session, ev):
        return None
    similar = list(s.scalars(select(LoginEvent).where(
        LoginEvent.owner_id == uid, LoginEvent.ask.is_(True), LoginEvent.confirmed.is_(None),
        LoginEvent.country == ev.country, LoginEvent.net == ev.net, LoginEvent.device == ev.device)))
    now = _now()
    ended = 0
    for row in similar or [ev]:
        row.confirmed, row.confirmed_at = ("yes" if yes else "no"), now
        if yes:
            continue
        ended += end_login_sessions(s, uid, row.session, keep=current_session)
    if yes:
        for row in similar or [ev]:
            day = row.at.date().isoformat() if row.at else ""
            where = row.country or row.net or "?"
            for key in (f"risky:{uid}:{where}:{day}", f"stepup:{uid}:{where}:{day}", f"flow:{row.session}"):
                secalerts.resolve(s, key=key)
        return {"yes": True, "count": len(similar)}
    if end_others:
        with tenancy.as_user(uid):
            ended += auth.revoke_all(s, except_id=current_session)
    data = {"user": _display_name(s, uid), "country": ev.country,
            "country_name": countries.name(ev.country, "de") if ev.country else "", "device": ev.device,
            "uid": uid, "text": "Der Benutzer sagt: Das war ich nicht. Jemand kennt das Passwort.",
            "link": "/stats/logins"}
    alert = secalerts.raise_alert(s, "not_me", f"notme:{uid}:{ev.id}", "alert", user_id=uid, event_id=ev.id,
                                  data=data, now=now)
    return {"yes": False, "count": len(similar), "ended": ended, "alert": alert.id}


# ------------------------------------------------------------------ refused with the right password
def refused(factory, data_dir, uid: int, outcome: str, factor: str, ip: str, user_agent: str,
            rating: Assessment, session: str = "", via: str = "") -> None:
    """Record a refusal although the first factor was right ("denied") or a wrong further
    factor after a right password ("stepup_failed"), warn the admin and ask the user
    later. Its own transaction; never raises – the answer looks like any failure."""
    alert_id = None
    try:
        with factory() as s:
            ask = True
            if outcome == "stepup_failed" and session:
                with tenancy.system():          # one question per sign-in attempt, not per typo
                    ask = s.scalar(select(LoginEvent.id).where(LoginEvent.session == session[:16],
                                                               LoginEvent.outcome == "stepup_failed")
                                   .limit(1)) is None
            ev = loginlog.record(s, data_dir, owner_id=uid or None, outcome=outcome, factor=factor, ip=ip,
                                 user_agent=user_agent, via=via, session=session, risk=rating.level,
                                 reasons=rating.reasons, ai=rating.ai, ask=ask and bool(uid))
            if ev is not None and ask and uid:
                alert_id = alert_for(s, ev)
            s.commit()
    except Exception:                                   # noqa: BLE001 – the refusal itself must not fail
        log.exception("recording a refused sign-in")
    if alert_id:
        secalerts.notify(factory, data_dir, alert_id)
