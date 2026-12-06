"""What a user should know about their sign-ins (Review 7, F2).

* Failed attempts against an existing user (wrong password, wrong code) are
  counted per user. At the next complete sign-in they become a notice
  "N failed attempts since your last visit, the last one from …" that stays
  until the user puts it away.
* Each sign-in is compared with the addresses and devices this user signed in
  from before: sessions from a new address or a new kind of device are marked
  in Settings → Security → Sessions.
* Addresses are only classified locally (home network, private network such as
  Tailscale, external) – never looked up anywhere (no geo services).

Everything is stored in the user's own settings (row-level security applies).
"""

from __future__ import annotations

import ipaddress
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from . import tenancy
from .settings import set_user_value, user_value

FAIL_KEY = "login_failures"
SEEN_KEY = "login_seen"
MAX_IPS = 30
MAX_AGENTS = 15
MAX_SESSIONS = 40
NOTICE_COOKIE = "ma_notice"

_CGNAT = ipaddress.ip_network("100.64.0.0/10")      # Tailscale and carrier-grade NAT


def ip_kind(ip: str | None) -> str:
    """home | private | external | "" (unknown) – no request leaves the app."""
    try:
        addr = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return ""
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped
    if addr.version == 4 and addr in _CGNAT:
        return "private"
    if addr.is_loopback or addr.is_link_local or addr.is_private:
        return "home"
    return "external" if addr.is_global else ""


_OS = (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows"),
       ("Mac OS X", "Mac"), ("Macintosh", "Mac"), ("CrOS", "ChromeOS"), ("Linux", "Linux"))
_BROWSER = (("Home Assistant", "Home Assistant"), ("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
            ("FxiOS", "Firefox"), ("CriOS", "Chrome"), ("Chrome/", "Chrome"), ("Safari/", "Safari"),
            ("curl/", "curl"))


_OS_NAMES = {name for _, name in _OS}
_BROWSER_NAMES = {name for _, name in _BROWSER}


def described(kind: str | None) -> bool:
    """True for a kind built from the tables above ("iPhone/Safari", "/curl"); False
    for the raw text device_kind falls back to – that text comes from the browser."""
    os_, sep, browser = (kind or "").partition("/")
    return bool(sep and (os_ or browser) and (not os_ or os_ in _OS_NAMES)
                and (not browser or browser in _BROWSER_NAMES))


def device_kind(user_agent: str | None) -> str:
    """A coarse kind of device ("iPhone/Safari"): browser updates must not count as a new device."""
    ua = user_agent or ""
    os_ = next((name for token, name in _OS if token in ua), "")
    browser = next((name for token, name in _BROWSER if token in ua), "")
    if not os_ and not browser:
        return re.sub(r"[^A-Za-z0-9 ./_-]", "", ua)[:40]
    return f"{os_}/{browser}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_failure(s: Session, uid: int, ip: str, factor: str) -> None:
    """A wrong password or code for this (existing) user."""
    with tenancy.as_user(uid):
        value = user_value(s, FAIL_KEY)
        count = int(value.get("count") or 0) + 1
        value.update({"count": min(count, 1_000_000), "last_at": _now(), "last_ip": (ip or "")[:64],
                      "last_factor": factor[:16]})
        value.setdefault("first_at", value["last_at"])
        set_user_value(s, FAIL_KEY, value)
        s.flush()


def on_login(s: Session, uid: int, session_id: str, ip: str, user_agent: str, remember: bool = True) -> bool:
    """After a complete sign-in: mark new address/device, turn counted failures into a
    notice. Returns True if a notice is waiting for the user. An unusual sign-in
    (``remember=False``, loginrisk) is marked but its address and device are not
    remembered as known."""
    with tenancy.as_user(uid):
        seen = user_value(s, SEEN_KEY)
        ips = [x for x in seen.get("ips") or [] if isinstance(x, str)]
        agents = [x for x in seen.get("agents") or [] if isinstance(x, str)]
        sessions = seen.get("sessions") if isinstance(seen.get("sessions"), dict) else {}
        kind = device_kind(user_agent)
        first = not ips and not agents                      # the very first sign-in is not "new"
        sessions[session_id[:16]] = {"new_ip": not first and ip not in ips,
                                     "new_device": not first and kind not in agents}
        sessions = dict(list(sessions.items())[-MAX_SESSIONS:])
        if remember:
            ips = ([ip] + [x for x in ips if x != ip])[:MAX_IPS] if ip else ips
            agents = ([kind] + [x for x in agents if x != kind])[:MAX_AGENTS] if kind else agents
        set_user_value(s, SEEN_KEY, {"ips": ips, "agents": agents, "sessions": sessions})
        fails = user_value(s, FAIL_KEY)
        notice = fails.get("notice") if isinstance(fails.get("notice"), dict) else None
        if int(fails.get("count") or 0) > 0:
            prev = int(notice.get("count") or 0) if notice else 0
            notice = {"count": prev + int(fails["count"]), "last_at": fails.get("last_at"),
                      "last_ip": fails.get("last_ip"), "first_at": (notice or {}).get("first_at")
                      or fails.get("first_at")}
            set_user_value(s, FAIL_KEY, {"notice": notice})
        s.flush()
        return notice is not None


def session_marks(s: Session, uid: int) -> dict[str, dict]:
    """Session id (first 16 characters) → {"new_ip", "new_device"}."""
    with tenancy.as_user(uid):
        sessions = user_value(s, SEEN_KEY).get("sessions")
    return sessions if isinstance(sessions, dict) else {}


def notice(s: Session, uid: int) -> dict | None:
    with tenancy.as_user(uid):
        value = user_value(s, FAIL_KEY).get("notice")
    if not isinstance(value, dict) or not value.get("count"):
        return None
    out = dict(value)
    for k in ("last_at", "first_at"):
        try:
            out[k] = datetime.fromisoformat(value[k]) if value.get(k) else None
        except (TypeError, ValueError):
            out[k] = None
    out["kind"] = ip_kind(value.get("last_ip"))
    return out


def dismiss(s: Session, uid: int) -> None:
    with tenancy.as_user(uid):
        value = user_value(s, FAIL_KEY)
        value.pop("notice", None)
        set_user_value(s, FAIL_KEY, value or None)
        s.flush()
