"""Devices: phones and tablets that keep the address book in step with the app
(CardDAV), and calendars that subscribe to the birthdays.

Both are a way into the app without the sign-in page, so they exist only while
everything fits: an admin switched them on, the installation has user accounts
and at least one mailbox, the request came over HTTPS, and the user it names
made a password for a device. Otherwise the addresses behave like any address
the app does not have.

A device password is made by the app, shown once and stored as a hash. It opens
the address book for devices and nothing else; the password of the account is
never accepted there.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import tenancy
from .models import ApiToken, AppUser, utcnow

log = logging.getLogger("mailanalyzer.devices")

CARDDAV = "carddav"
ICAL = "ical"
DROP = "drop"               # Shuttle's way in for a shortcut on a device (web/dropin.py)
SCOPES = (CARDDAV, ICAL, DROP)
MAX_PER_USER = 20
# no 0/O, 1/l/I: a password is typed on a phone once
_ALPHABET = "abcdefghijkmnopqrstuvwxyz23456789"

REASONS = {
    "off": "Der Abgleich mit Geräten ist ausgeschaltet.",
    "login": "Der Abgleich mit Geräten braucht Benutzerkonten mit Anmeldung.",
    "mailbox": "Der Abgleich mit Geräten ruht, solange kein Postfach eingerichtet ist.",
}


def why_not(config, mode: str) -> str | None:
    """Why the installation offers nothing to devices – a key of REASONS, or None when it does."""
    if not config.devices.enabled:
        return "off"
    if mode != "session":
        return "login"
    if not config.all_accounts:
        return "mailbox"
    return None


def new_contacts_on(s: Session) -> bool:
    """Whether contacts the user makes in the app, imports or is given by somebody go to
    their devices by themselves. Not chosen: no – they stay in the app until released."""
    from .models import NEW_ON_DEVICES_KEY
    from .settings import user_value
    return user_value(s, NEW_ON_DEVICES_KEY).get("new_contacts") is True


def set_new_contacts_on(s: Session, on: bool) -> None:
    from .models import NEW_ON_DEVICES_KEY
    from .settings import set_user_value
    set_user_value(s, NEW_ON_DEVICES_KEY, {"new_contacts": bool(on)})


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.strip().lower().encode()).hexdigest()


def new_secret() -> str:
    """"abcde-fghij-kmnop-qrstu": 20 characters of 33, about 100 bits."""
    groups = ["".join(secrets.choice(_ALPHABET) for _ in range(5)) for _ in range(4)]
    return "-".join(groups)


def create(s: Session, name: str, scope: str = CARDDAV) -> tuple[ApiToken, str]:
    """A password for one device of the current user. Returns it with the row; it is shown once."""
    if scope not in SCOPES:
        raise ValueError("unknown scope")
    name = " ".join((name or "").split())[:64]
    if not name:
        raise ValueError("Bitte einen Namen für das Abo angeben" if scope == ICAL else "Bitte einen Namen für das Gerät angeben")
    if len(active(s, scope)) >= MAX_PER_USER:
        raise ValueError("Zu viele Abos – entferne zuerst eines, das du nicht mehr nutzt." if scope == ICAL
                         else "Zu viele Geräte – entferne zuerst eines, das du nicht mehr nutzt.")
    secret = new_secret()
    row = ApiToken(name=name, token_hash=_hash(secret), prefix=secret[:5], scope=scope)
    s.add(row)
    s.flush()
    return row, secret


def active(s: Session, scope: str = CARDDAV) -> list[ApiToken]:
    """The current user's device passwords that work."""
    return list(s.scalars(select(ApiToken).where(ApiToken.scope == scope, ApiToken.revoked_at.is_(None))
                          .order_by(ApiToken.id)))


def revoke(s: Session, token_id: int) -> bool:
    row = s.get(ApiToken, token_id)
    if row is None or row.scope not in SCOPES or row.revoked_at is not None:
        return False
    row.revoked_at = utcnow()
    return True


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)   # SQLite drops the zone


def anybody(s: Session, scope: str = CARDDAV, username: str | None = None) -> bool:
    """Has anybody – or this user – a device password? (system context)"""
    with tenancy.system():
        stmt = select(func.count()).select_from(ApiToken).where(ApiToken.scope == scope, ApiToken.revoked_at.is_(None))
        if username is not None:
            stmt = stmt.where(ApiToken.owner_id.in_(
                select(AppUser.id).where(AppUser.username == username.lower(), AppUser.disabled_at.is_(None))))
        return bool(s.scalar(stmt))


def find(s: Session, secret: str, scope: str = CARDDAV, username: str | None = None,
         place=None) -> tuple[ApiToken, AppUser, bool] | None:
    """The device password of a request: (row, its user, first use) – or None for one that is
    unknown, taken back, of a disabled user, or not this user's. (system context)

    place() gives where the request comes from (geoip.Place); it is asked at most once a minute
    and kept with the time of the last use, for the page of the devices."""
    if not secret or len(secret) > 200:
        return None
    with tenancy.system():
        row = s.scalar(select(ApiToken).where(ApiToken.token_hash == _hash(secret), ApiToken.scope == scope))
        if row is None or row.revoked_at is not None:
            return None
        if row.expires_at and _aware(row.expires_at) < utcnow():
            return None
        user = s.get(AppUser, row.owner_id)
        if user is None or user.disabled_at is not None:
            return None
        if username is not None and user.username != username.strip().lower():
            return None
        first = row.last_used_at is None
        if first or utcnow() - _aware(row.last_used_at) > timedelta(minutes=1):
            row.last_used_at = utcnow()
            if place is not None:
                try:
                    at = place()
                    was, now_in = row.last_country, (at.country or "")[:2] or None
                    if was and now_in and was != now_in:        # not on first use: that has its own message
                        from . import notify
                        notify.device_moved(s, user.id, row.id, row.name, now_in)
                    row.last_country = now_in
                    row.last_net = (at.net or "")[:16] or None
                    row.last_org = (at.asn_org or "")[:120] or None
                except Exception:       # where it came from is a nicety, never a reason to refuse
                    log.exception("the place of a device could not be worked out")
            s.flush()
        return row, user, first
