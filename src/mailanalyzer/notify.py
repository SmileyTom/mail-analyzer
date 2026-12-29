"""Notifications: tell a user at once what matters to them – and only that.

    event  ──►  rule  ──►  outbox (table ``notification``)  ──►  dispatcher (worker)  ──►  channel

* **New mail** – the user's own rule: from whom (address book / also everybody
  written to / everyone) *and* with which traffic light. Both must match, so a
  forged mail with a contact's address (red) stays silent while red is off.
  Only mail that is new in an inbox, not on the first sync, not read yet.
* **The own account** – an unusual sign-in, a refused one although the password
  was right, a changed password, factor or access key. The admin decides which
  of these are sent; the user concerned receives them and cannot switch them
  off. Never to a browser that was registered in the sign-in in question.

Channels: web push (webpush.py) and the user's Home Assistant webhook, which
only an admin sets. The web process only writes to the outbox; everything is
sent by the dispatcher thread of the worker.
"""

from __future__ import annotations

import hashlib
import http.client
import logging
import re
import ssl
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import secalerts, secretbox, tenancy, webpush
from .models import (Account, AppUser, Folder, Location, Message, Notification, PushSubscription, Setting,
                     UserSetting)

log = logging.getLogger(__name__)

PREFS_KEY = "notify"            # UserSetting: the user's rule
HA_KEY = "notify_ha"            # UserSetting: the user's Home Assistant webhook (set by an admin)
POLICY_KEY = "notify"           # Setting: the admin's choices
VAPID_KEY = "webpush"           # Setting: the installation's web push key

CIRCLES = ("known", "contacts", "all", "off")
LIGHTS = ("green", "yellow", "grey", "red")
CONTENTS = ("full", "sender", "none")
USER_EVENTS = ("risky", "stepup", "denied", "password", "factor", "token", "device_place")
FIRST_EVENTS = USER_EVENTS[:6]      # what a choice stored before "known_events" existed was made among
EVENT_TITLES = {
    "risky": "Auffällige Anmeldung",
    "stepup": "Zusätzlicher Faktor verlangt",
    "denied": "Anmeldung abgelehnt, obwohl das Passwort stimmte",
    "password": "Passwort geändert",
    "factor": "Passkey oder zweiter Faktor hinzugefügt oder entfernt",
    "token": "Neuer Zugriffsschlüssel (MCP)",
    "device_place": "Gerätepasswort aus einem anderen Land benutzt",
}

TICK_SECONDS = 2
ANALYSIS_WAIT = 90              # seconds a new mail waits for its traffic light
BUNDLE_WAIT = 3                 # seconds a matching mail waits for others arriving with it
MAIL_GAP = 30                   # at most one mail notification per user in this many seconds
FRESH_SECONDS = 3600            # older mail (worker was down, mailbox filled by an import) is not announced
MAX_ATTEMPTS = 5
KEEP_DAYS = 7
SUBJECT_MAX = 140
MAX_DEVICES = 10

# every text a notification can carry (German is the key, see i18n.py)
TEXTS = (
    "Neue Mail", "{n} neue Mails", "(kein Betreff)", "Absender nicht bestätigt", "Vorsicht, verdächtig",
    "Auffällige Anmeldung an deinem Konto", "Warst du das? Öffne die App und antworte.",
    "Anmeldung von ungewohntem Ort", "Mit zusätzlichem Faktor bestätigt.",
    "Jemand hat dein Passwort richtig eingegeben",
    "Der zweite Faktor war falsch – die Anmeldung wurde abgelehnt.",
    "Die App hat die Anmeldung abgelehnt.",
    "Dein Passwort wurde geändert", "Ein Passkey oder zweiter Faktor wurde hinzugefügt",
    "Ein Passkey oder zweiter Faktor wurde entfernt", "Ein neuer Zugriffsschlüssel wurde erstellt",
    "Warst du das nicht? Prüfe deine Sitzungen und ändere dein Passwort.",
    "Ein neues Gerät erhält jetzt deine Benachrichtigungen",
    "Warst du das nicht? Entferne es in den Einstellungen und ändere dein Passwort.",
    "Shuttle: Dateien laufen bald ab", "{n} Sendungen in Shuttle laufen bald ab.",
    "Deine Sendung an {name} läuft am {date} ab und wurde noch nicht von allen geladen.",
    "Eine deiner Sendungen läuft bald ab und wurde noch nicht von allen geladen.",
    "Die Dateien von {name} sind noch bis {date} verfügbar.",
    "Dateien in Shuttle sind nur noch kurze Zeit verfügbar.",
    "Testmeldung", "Die Benachrichtigung funktioniert.", "unbekannter Ort", "Wird noch geprüft",
)


SUBSCRIBE_ERRORS = {          # why a browser could not be registered (German, translated by the page)
    "service": "Dieser Browser nutzt einen Benachrichtigungsdienst, den die App nicht kennt. "
               "Ein Admin kann ihn unter Sicherheit ergänzen.",
    "keys": "Der Browser hat unvollständige Schlüssel geschickt. Schalte die Benachrichtigungen "
            "auf diesem Gerät aus und wieder ein.",
    "devices": "Zu viele Geräte – entferne zuerst eines, das du nicht mehr nutzt.",
}


class NotifyError(Exception):
    """Names one of the fixed texts in SUBSCRIBE_ERRORS by its key. The page shows that
    text – never the text of an exception, which could carry what a browser sent."""

    def __init__(self, key: str):
        if key not in SUBSCRIBE_ERRORS:
            raise ValueError(f"unknown notification error {key!r}")
        super().__init__(key)
        self.key = key


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(d: datetime | None) -> datetime | None:
    return d if d is None or d.tzinfo is not None else d.replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------ the user's rule
@dataclass
class Prefs:
    circle: str = "known"                  # contacts | known (contacts and everybody written to) | all | off
    lights: list[str] = field(default_factory=lambda: ["green", "yellow", "grey"])
    accounts: list[str] | None = None      # None: every mailbox of the user
    content: str = "full"                  # web push: full (sender and subject) | sender | none
    ha_content: str = "full"               # the same for Home Assistant
    push: bool = True                      # new mail by web push
    ha: bool = True                        # new mail to Home Assistant
    quiet_from: str = ""                   # "22:00" – no mail notifications from … to …
    quiet_to: str = ""
    logout_keeps: bool = False             # signing out leaves web push on that device

    def clean(self) -> "Prefs":
        self.circle = self.circle if self.circle in CIRCLES else "known"
        self.lights = [x for x in LIGHTS if x in (self.lights if isinstance(self.lights, list) else [])]
        if self.accounts is not None:
            self.accounts = sorted({str(a)[:64] for a in self.accounts if a}) if isinstance(self.accounts, list) else None
        self.content = self.content if self.content in CONTENTS else "full"
        self.ha_content = self.ha_content if self.ha_content in CONTENTS else "full"
        self.push, self.ha, self.logout_keeps = bool(self.push), bool(self.ha), bool(self.logout_keeps)
        self.quiet_from, self.quiet_to = _clock(self.quiet_from), _clock(self.quiet_to)
        if not (self.quiet_from and self.quiet_to) or self.quiet_from == self.quiet_to:
            self.quiet_from = self.quiet_to = ""
        return self


def _clock(value) -> str:
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(value or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else ""


def _prefs_from(value) -> Prefs:
    known = {k: v for k, v in (value or {}).items() if k in Prefs.__dataclass_fields__}
    try:
        return Prefs(**known).clean()
    except (TypeError, ValueError):
        return Prefs()


def prefs(s: Session) -> Prefs:
    """The current user's rule (user context)."""
    from .settings import user_value
    return _prefs_from(user_value(s, PREFS_KEY))


def save_prefs(s: Session, p: Prefs) -> None:
    from .settings import set_user_value
    set_user_value(s, PREFS_KEY, asdict(p.clean()))


def in_quiet_hours(p: Prefs, now: datetime) -> bool:
    """``now`` in the server's time zone falls into the user's quiet hours."""
    if not p.quiet_from:
        return False
    local = now.astimezone()
    minute = f"{local.hour:02d}:{local.minute:02d}"
    if p.quiet_from < p.quiet_to:
        return p.quiet_from <= minute < p.quiet_to
    return minute >= p.quiet_from or minute < p.quiet_to       # over midnight


# ------------------------------------------------------------------ the admin's choices
@dataclass
class Policy:
    user_events: list[str] = field(default_factory=lambda: list(USER_EVENTS))
    # the events the admin could choose among when this was stored: one that came later is on
    known_events: list[str] = field(default_factory=lambda: list(FIRST_EVENTS))
    hosts: list[str] = field(default_factory=list)      # further push services
    link_base: str = ""                                 # the app's address (links, sender id of web push)

    def clean(self) -> "Policy":
        chosen = self.user_events if isinstance(self.user_events, list) else []
        known = self.known_events if isinstance(self.known_events, list) else list(FIRST_EVENTS)
        self.user_events = [e for e in USER_EVENTS if e in chosen or e not in known]
        self.known_events = list(USER_EVENTS)
        self.hosts = webpush.clean_hosts(self.hosts if isinstance(self.hosts, list) else [])
        self.link_base = _base(self.link_base)
        return self


def _base(url) -> str:
    from urllib.parse import urlsplit
    u = urlsplit(str(url or ""))
    return f"{u.scheme}://{u.netloc}" if u.scheme in ("http", "https") and u.netloc else ""


def policy(s: Session) -> Policy:
    row = s.get(Setting, POLICY_KEY)
    value = dict(row.value or {}) if row is not None else {}
    known = {k: v for k, v in value.items() if k in Policy.__dataclass_fields__}
    try:
        return Policy(**known).clean()
    except (TypeError, ValueError):
        return Policy()


def save_policy(s: Session, p: Policy) -> None:
    value = asdict(p.clean())
    row = s.get(Setting, POLICY_KEY)
    if row is None:
        s.add(Setting(key=POLICY_KEY, value=value))
    else:
        row.value = value
        row.updated_at = _now()


def remember_base(s: Session, base_url: str) -> None:
    """The address the app is used under – links in Home Assistant and the sender id of web push."""
    base = _base(base_url)
    if not base:
        return
    p = policy(s)
    if p.link_base != base:
        p.link_base = base
        save_policy(s, p)


# ------------------------------------------------------------------ the installation's web push key
def vapid(s: Session, data_dir, create: bool = True):
    """The key that signs our web push requests (made on first use, stored encrypted)."""
    box = secretbox.load_key(data_dir)
    with tenancy.system():
        row = s.get(Setting, VAPID_KEY)
        if row is not None and (row.value or {}).get("private"):
            return webpush.load_private_key(secretbox.decrypt(box, row.value["private"], "webpush:vapid"))
        if not create:
            return None
        pem = webpush.new_private_key()
        value = {"private": secretbox.encrypt(box, pem, "webpush:vapid"), "created": _now().isoformat(timespec="seconds")}
        if row is None:
            s.add(Setting(key=VAPID_KEY, value=value))
        else:
            row.value = value
        s.flush()
    return webpush.load_private_key(pem)


# ------------------------------------------------------------------ browsers (web push)
def _hash(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()


def _purpose(uid: int, what: str) -> str:
    return f"push:{uid}:{what}"


def subscribe(s: Session, data_dir, uid: int, endpoint: str, p256dh: str, auth: str, label: str = "",
              session: str = "") -> PushSubscription:
    """Register (or refresh) a browser for the user. Raises NotifyError."""
    with tenancy.system():
        hosts = policy(s).hosts
    try:
        webpush.check_endpoint(endpoint, hosts)
    except webpush.WebPushError as exc:
        raise NotifyError("service") from exc
    try:
        webpush.check_keys(p256dh, auth)
    except webpush.WebPushError as exc:
        raise NotifyError("keys") from exc
    box = secretbox.load_key(data_dir)
    h = _hash(endpoint)
    with tenancy.system():
        row = s.scalar(select(PushSubscription).where(PushSubscription.endpoint_hash == h))
        if row is not None and row.owner_id != uid:
            s.delete(row)                   # the browser now belongs to another user of this installation
            s.flush()
            row = None
        new = row is None
        if new:
            count = len(s.scalars(select(PushSubscription.id).where(PushSubscription.owner_id == uid)).all())
            if count >= MAX_DEVICES:
                raise NotifyError("devices")
            row = PushSubscription(owner_id=uid, endpoint_hash=h, created_at=_now(), created_session=(session or "")[:16])
            s.add(row)
        row.endpoint = secretbox.encrypt(box, endpoint, _purpose(uid, "endpoint"))
        row.p256dh = secretbox.encrypt(box, p256dh, _purpose(uid, "p256dh"))
        row.auth = secretbox.encrypt(box, auth, _purpose(uid, "auth"))
        row.label = " ".join(str(label or "").split())[:64]
        row.fail_count, row.last_error = 0, None
        s.flush()
        if new:
            device_added(s, uid, row)
    return row


def unsubscribe(s: Session, uid: int, *, endpoint: str = "", sub_id: int | None = None) -> int:
    with tenancy.system():
        stmt = delete(PushSubscription).where(PushSubscription.owner_id == uid)
        stmt = stmt.where(PushSubscription.id == sub_id) if sub_id else stmt.where(
            PushSubscription.endpoint_hash == _hash(endpoint))
        return s.execute(stmt).rowcount or 0


def devices(s: Session, uid: int) -> list[PushSubscription]:
    with tenancy.system():
        return list(s.scalars(select(PushSubscription).where(PushSubscription.owner_id == uid)
                              .order_by(PushSubscription.id)))


def forget_user(s: Session, uid: int) -> None:
    """A user was removed or locked: nothing is sent to them any more."""
    with tenancy.system():
        s.execute(delete(PushSubscription).where(PushSubscription.owner_id == uid))
        s.execute(delete(Notification).where(Notification.owner_id == uid))


def forget_sessions(s: Session, session_ids) -> int:
    """Sign-ins were ended from elsewhere (other sessions ended, a new password, "that was not
    me", a reset): the browsers switched on in them receive nothing any more – an intruder's
    browser must not keep getting senders and subjects. Signing out oneself: see logout."""
    prefixes = sorted({str(i)[:16] for i in session_ids or () if i})
    if not prefixes:
        return 0
    with tenancy.system():
        return s.execute(delete(PushSubscription).where(PushSubscription.created_session.in_(prefixes))).rowcount or 0


def forget_other_devices(s: Session, uid: int, keep_session: str | None) -> int:
    """The user ends every other sign-in (other sessions ended, a new password, "that was not
    me"): every browser goes that was not switched on in the sign-in that stays – also one that
    was kept when its session signed out, which no ended session leads to any more (review 8,
    A8-06). The user's own devices are switched on again after the next sign-in."""
    keep = (keep_session or "")[:16]
    with tenancy.system():
        query = delete(PushSubscription).where(PushSubscription.owner_id == uid)
        if keep:
            query = query.where(PushSubscription.created_session != keep)
        return s.execute(query).rowcount or 0


# ------------------------------------------------------------------ Home Assistant webhook per user
def set_ha(s: Session, data_dir, uid: int, url: str) -> None:
    """Store (or with "" remove) the user's webhook. Raises secalerts.WebhookError."""
    with tenancy.system():
        row = s.get(UserSetting, (uid, HA_KEY))
        if not url:
            if row is not None:
                s.delete(row)
            return
        stored = secretbox.encrypt(secretbox.load_key(data_dir), secalerts.check_webhook(url), f"notify:ha:{uid}")
        if row is None:
            s.add(UserSetting(owner_id=uid, key=HA_KEY, value={"url": stored}))
        else:
            row.value, row.updated_at = {"url": stored}, _now()


def ha_url(s: Session, data_dir, uid: int) -> str:
    with tenancy.system():
        row = s.get(UserSetting, (uid, HA_KEY))
    stored = (row.value or {}).get("url") if row is not None else ""
    if not stored:
        return ""
    try:
        return secretbox.decrypt(secretbox.load_key(data_dir), stored, f"notify:ha:{uid}")
    except secretbox.SecretError:
        log.warning("the stored webhook address of user %s cannot be read", uid)
        return ""


def has_channel(s: Session, uid: int) -> bool:
    with tenancy.system():
        if s.scalar(select(PushSubscription.id).where(PushSubscription.owner_id == uid).limit(1)):
            return True
        row = s.get(UserSetting, (uid, HA_KEY))
    return bool(row is not None and (row.value or {}).get("url"))


def channels_by_user(s: Session, data_dir) -> dict[int, dict]:
    """For the admin's user list: who can be reached how."""
    out: dict[int, dict] = {}
    with tenancy.system():
        for uid in s.scalars(select(PushSubscription.owner_id)):
            out.setdefault(uid, {"push": 0, "ha": ""})["push"] += 1
        for row in s.scalars(select(UserSetting).where(UserSetting.key == HA_KEY)):
            if (row.value or {}).get("url"):
                out.setdefault(row.owner_id, {"push": 0, "ha": ""})["ha"] = secalerts.webhook_host(
                    ha_url(s, data_dir, row.owner_id)) or "?"
    return out


# ------------------------------------------------------------------ the outbox
def enqueue(s: Session, owner_id: int, kind: str, key: str, data: dict | None = None, *, urgent: bool = False,
            state: str = "ready", ref_id: int | None = None, due: datetime | None = None) -> Notification | None:
    """One row per matter (``key``); a second one for the same matter is dropped."""
    now = _now()
    with tenancy.system():
        if s.scalar(select(Notification.id).where(Notification.key == key[:96])):
            return None
        try:
            with s.begin_nested():
                row = Notification(owner_id=owner_id, kind=kind[:16], key=key[:96], data=dict(data or {}),
                                   urgent=urgent, state=state, ref_id=ref_id, created_at=now, due_at=due or now)
                s.add(row)
                s.flush()
        except IntegrityError:          # another thread was faster
            return None
    return row


def mail_arrived(s: Session, owner_id: int, message_id: int, account_id: str, internaldate: datetime | None,
                 now: datetime | None = None) -> None:
    """A mail is new in one of the user's inboxes (sync). Whether it is announced is decided
    once it is analysed. Never raises – the sync goes on."""
    try:
        now = now or _now()
        arrived = _aware(internaldate)
        if arrived is not None and (now - arrived).total_seconds() > FRESH_SECONDS:
            return
        if not has_channel(s, owner_id):
            return
        enqueue(s, owner_id, "mail", f"mail:{owner_id}:{message_id}", {"account": account_id}, state="waiting",
                ref_id=message_id, due=_now() + timedelta(seconds=ANALYSIS_WAIT))
        from . import analysis
        analysis.wake()
    except Exception:                                   # noqa: BLE001
        log.exception("queueing a mail notification")


def login_event(s: Session, ev) -> None:
    """An unusual or refused sign-in with the right password (loginrisk.alert_for): tell the user,
    if the admin wants that. Never raises."""
    try:
        if not ev.owner_id:
            return
        event = {"allowed_risky": "risky", "stepup": "stepup", "stepup_failed": "stepup", "denied": "denied"}.get(ev.outcome)
        with tenancy.system():
            wanted = event in policy(s).user_events
        if not wanted:
            return
        from .loginwatch import described
        hour = _now().strftime("%Y%m%d%H")
        # the kind of device only if the app recognised it – never text a browser wrote (K50)
        enqueue(s, ev.owner_id, "login", f"login:{ev.owner_id}:{ev.outcome}:{ev.country or ev.net or '-'}:{hour}",
                {"what": ev.outcome, "country": ev.country or "", "device": ev.device if described(ev.device) else "",
                 "exclude_session": ev.session or ""}, urgent=True)
    except Exception:                                   # noqa: BLE001
        log.exception("queueing a sign-in notification")


def account_event(s: Session, uid: int | None, what: str, session: str = "") -> None:
    """The password, a factor or an access key of the account changed. ``what``: password |
    factor_added | factor_removed | token. Never raises."""
    try:
        if not uid:
            return
        event = "factor" if what.startswith("factor") else what
        with tenancy.system():
            wanted = event in policy(s).user_events
        if not wanted:
            return
        minute = _now().strftime("%Y%m%d%H%M")
        enqueue(s, uid, "account", f"account:{uid}:{what}:{minute}",
                {"what": what, "exclude_session": (session or "")[:16]}, urgent=True)
    except Exception:                                   # noqa: BLE001
        log.exception("queueing an account notification")


def device_moved(s: Session, uid: int, token_id: int, name: str, country: str) -> None:
    """A device password was used from another country than the last time. Once per device,
    country and day. Never raises."""
    try:
        with tenancy.system():
            wanted = "device_place" in policy(s).user_events
        if not wanted:
            return
        enqueue(s, uid, "account", f"account:{uid}:device_place:{token_id}:{country}:{_now().strftime('%Y%m%d')}",
                {"what": "device_place", "name": (name or "")[:80], "country": (country or "")[:2]}, urgent=True)
    except Exception:                                   # noqa: BLE001
        log.exception("queueing a notification about a device password")


def device_added(s: Session, uid: int, sub: PushSubscription) -> None:
    """Always sent, to every channel the user had before: the channel protects itself."""
    enqueue(s, uid, "device", f"device:{uid}:{sub.id}", {"label": sub.label, "sub_id": sub.id}, urgent=True)


def test_message(s: Session, uid: int, channel: str = "") -> None:
    enqueue(s, uid, "test", f"test:{uid}:{time.time_ns()}", {"channel": channel})


# ------------------------------------------------------------------ new mail: does the rule match?
def light_of(s: Session, config, m: Message) -> str:
    """The traffic light as the user's list shows it (user context)."""
    from .analysis import PIPELINE_VERSION
    from .settings import effective_ui
    from .verdict import known_orgs, level_for_list, lookalike_sender
    if m.analysis_version < PIPELINE_VERSION:
        return "grey"
    strict = bool(getattr(effective_ui(s, config), "simple_strict", True))
    return level_for_list(m, strict, lookalike_sender(s, m) is not None, known_orgs(s))


def mail_matches(s: Session, config, m: Message, p: Prefs, account_id: str, now: datetime) -> tuple[bool, str]:
    """(announce it?, traffic light) for the current user – circle and light must both match."""
    from .contacts import find_address, norm_address
    from .verdict import sent_to
    if p.circle == "off" or not (p.push or p.ha):
        return False, ""
    if p.accounts is not None and account_id not in p.accounts:
        return False, ""
    if getattr(m, "own_sent", False):
        return False, ""
    unread = s.scalar(
        select(Location.id).join(Folder, Location.folder_id == Folder.id)
        .where(Location.message_id == m.id, Folder.special_use == "INBOX", Location.removed_at.is_(None),
               Location.missing_since.is_(None), ~Location.flags.contains("\\Seen")).limit(1))
    if unread is None:                      # read, moved or deleted in the meantime
        return False, ""
    light = light_of(s, config, m)
    if light not in p.lights:
        return False, light
    if p.circle != "all":
        addr = norm_address(m.from_addr)
        if addr is None:
            return False, light
        ca = find_address(s, addr)
        # an address that joined the address book by itself counts once the user has looked at it
        if (ca is None or ca.is_new) and not (p.circle == "known" and sent_to(s, addr)):
            return False, light
    if in_quiet_hours(p, now):
        return False, light
    return True, light


def _decide(s: Session, config, row: Notification, now: datetime) -> None:
    """A waiting mail: announce it or not (user context). Stays waiting while the analysis runs."""
    from .analysis import PIPELINE_VERSION
    m = s.get(Message, row.ref_id) if row.ref_id else None
    if m is None:
        row.state, row.error = "skipped", "gone"
        return
    if m.analysis_version < PIPELINE_VERSION and now < _aware(row.due_at):
        return
    data = dict(row.data or {})
    ok, light = mail_matches(s, config, m, prefs(s), str(data.get("account") or ""), now)
    if not ok:
        row.state, row.error = "skipped", ("rule" + (":" + light if light else ""))
        return
    acc = s.get(Account, data.get("account")) if data.get("account") else None
    data.update(light=light, from_name=(m.from_name or "")[:120], from_addr=(m.from_addr or "")[:200],
                subject=" ".join((m.subject or "").split())[:SUBJECT_MAX], account_name=(acc.name if acc else "")[:80])
    row.data, row.state, row.due_at = data, "ready", now + timedelta(seconds=BUNDLE_WAIT)


# ------------------------------------------------------------------ what a notification says
def _mail_text(rows: list[Notification], content: str, lang: str) -> dict:
    from .i18n import t
    first = dict(rows[0].data or {})
    if len(rows) == 1:
        sender = first.get("from_name") or first.get("from_addr") or ""
        note = {"yellow": t("Absender nicht bestätigt", lang), "red": t("Vorsicht, verdächtig", lang),
                "grey": t("Wird noch geprüft", lang)}.get(first.get("light"))
        if content == "full":
            title, body = sender or t("Neue Mail", lang), first.get("subject") or t("(kein Betreff)", lang)
        elif content == "sender":
            title, body = t("Neue Mail", lang), sender
        else:
            title, body = t("Neue Mail", lang), first.get("account_name") or ""
        if note:
            body = f"{note} – {body}" if body else note
        url = f"/mail?msg={rows[0].ref_id}"
    else:
        title = t("{n} neue Mails", lang, n=len(rows))
        if content == "none":
            names = sorted({(r.data or {}).get("account_name") or "" for r in rows} - {""})
        else:
            names = []
            for r in rows:
                d = r.data or {}
                name = d.get("from_name") or d.get("from_addr") or ""
                if name and name not in names:
                    names.append(name)
        body, url = ", ".join(names[:6]) + (" …" if len(names) > 6 else ""), "/mail"
    return {"title": title, "body": body, "url": url, "tag": "mail-" + re.sub(r"[^A-Za-z0-9_-]", "", str(first.get("account") or ""))[:24]}


def _drop_end_text(row: Notification, content: str, lang: str) -> dict:
    """A transfer of Shuttle ends soon: for a receiver who has not fetched all of it, for the
    sender while a receiver has fetched nothing."""
    from .i18n import t
    data = row.data or {}
    count = int(data.get("count") or 1)
    title = t("Shuttle: Dateien laufen bald ab", lang)
    if count > 1:
        return {"title": title, "body": t("{n} Sendungen in Shuttle laufen bald ab.", lang, n=count),
                "url": "/shuttle", "tag": f"dropend-{row.id}"}
    name = str(data.get("name") or "") if content != "none" else ""
    try:
        until = datetime.fromisoformat(str(data.get("until"))).astimezone()
        date = until.strftime("%d.%m." if lang == "de" else "%Y-%m-%d")
    except ValueError:
        date = ""
    if data.get("role") == "sender":
        if name and date:
            body = t("Deine Sendung an {name} läuft am {date} ab und wurde noch nicht von allen geladen.", lang,
                     name=name, date=date)
        else:
            body = t("Eine deiner Sendungen läuft bald ab und wurde noch nicht von allen geladen.", lang)
    elif name and date:
        body = t("Die Dateien von {name} sind noch bis {date} verfügbar.", lang, name=name, date=date)
    else:
        body = t("Dateien in Shuttle sind nur noch kurze Zeit verfügbar.", lang)
    return {"title": title, "body": body, "url": f"/shuttle/t/{data.get('token', '')}", "tag": f"dropend-{row.id}"}


def _text(rows: list[Notification], content: str, lang: str) -> dict:
    """Title, text, link and tag (same tag: the newer one replaces the older on the device)."""
    from . import countries
    from .i18n import t
    row = rows[0]
    data = row.data or {}
    if row.kind == "mail":
        return _mail_text(rows, content, lang)
    if row.kind == "birthday":
        from . import birthdays
        return birthdays.notification_text(data, content, lang)
    if row.kind == "drop":
        name = str(data.get("name") or "") if content != "none" else ""
        count = int(data.get("files") or 1)
        title = t("Shuttle: neue Dateien", lang) if count != 1 else t("Shuttle: neue Datei", lang)
        if not name:
            body = t("Für dich liegt etwas in Shuttle bereit.", lang)
        elif count == 1 and data.get("file") and content == "full":
            body = t("{name} hat dir „{file}“ bereitgestellt.", lang, name=name, file=str(data["file"]))
        elif count == 1:
            body = t("{name} hat dir eine Datei bereitgestellt.", lang, name=name)
        else:
            body = t("{name} hat dir {n} Dateien bereitgestellt.", lang, name=name, n=count)
        return {"title": title, "body": body, "url": f"/shuttle/t/{data.get('token', '')}", "tag": f"drop-{row.id}"}
    if row.kind == "dropend":
        return _drop_end_text(row, content, lang)
    if row.kind == "share":
        # who it is counts as "the sender": named unless notifications are to say nothing
        name = str(data.get("name") or "") if content != "none" else ""
        if data.get("what") == "accepted":
            title = t("Kontakte teilen: angenommen", lang)
            body = t("{name} teilt jetzt Kontakte mit dir.", lang, name=name) if name else t("Deine Anfrage wurde angenommen.", lang)
        else:
            title = t("Anfrage: Kontakte teilen", lang)
            body = t("{name} möchte Kontakte mit dir teilen.", lang, name=name) if name \
                else t("Jemand möchte Kontakte mit dir teilen.", lang)
        return {"title": title, "body": body, "url": "/contacts/sharing", "tag": f"share-{row.id}"}
    if row.kind == "login":
        place = " · ".join(x for x in (countries.name(data.get("country"), lang) if data.get("country") else "",
                                       data.get("device") or "") if x) or t("unbekannter Ort", lang)
        title, what = {
            "allowed_risky": ("Auffällige Anmeldung an deinem Konto", "Warst du das? Öffne die App und antworte."),
            "stepup": ("Anmeldung von ungewohntem Ort", "Mit zusätzlichem Faktor bestätigt."),
            "stepup_failed": ("Jemand hat dein Passwort richtig eingegeben",
                              "Der zweite Faktor war falsch – die Anmeldung wurde abgelehnt."),
            "denied": ("Jemand hat dein Passwort richtig eingegeben", "Die App hat die Anmeldung abgelehnt."),
        }.get(data.get("what"), ("Auffällige Anmeldung an deinem Konto", "Warst du das? Öffne die App und antworte."))
        return {"title": t(title, lang), "body": f"{place} · {t(what, lang)}", "url": "/", "tag": f"login-{row.id}"}
    if row.kind == "account" and data.get("what") == "device_place":
        hint = t("Warst du das nicht? Entferne das Gerät in den Einstellungen.", lang)
        where = " · ".join(x for x in (str(data.get("name") or ""), str(data.get("country") or "")) if x)
        return {"title": t("Ein Gerätepasswort wurde aus einem anderen Land benutzt", lang),
                "body": f"{where} · {hint}" if where else hint, "url": "/settings/devices", "tag": f"account-{row.id}"}
    if row.kind == "account":
        title = {"password": "Dein Passwort wurde geändert",
                 "factor_added": "Ein Passkey oder zweiter Faktor wurde hinzugefügt",
                 "factor_removed": "Ein Passkey oder zweiter Faktor wurde entfernt",
                 "token": "Ein neuer Zugriffsschlüssel wurde erstellt"}.get(data.get("what"), "Dein Passwort wurde geändert")
        return {"title": t(title, lang), "body": t("Warst du das nicht? Prüfe deine Sitzungen und ändere dein Passwort.", lang),
                "url": "/settings/security", "tag": f"account-{row.id}"}
    if row.kind == "device":
        hint = t("Warst du das nicht? Entferne es in den Einstellungen und ändere dein Passwort.", lang)
        return {"title": t("Ein neues Gerät erhält jetzt deine Benachrichtigungen", lang),
                "body": f"{data.get('label')} · {hint}" if data.get("label") else hint,
                "url": "/settings/notifications", "tag": f"device-{row.id}"}
    return {"title": "mail-analyzer: " + t("Testmeldung", lang), "body": t("Die Benachrichtigung funktioniert.", lang),
            "url": "/settings/notifications", "tag": "test"}


# ------------------------------------------------------------------ sending
def _post_ha(url: str, body: dict) -> str:
    """"" or the error."""
    try:
        status = secalerts.post_json(url, body)
        return "" if status < 300 else f"HTTP {status}"
    except (OSError, http.client.HTTPException, ssl.SSLError, secalerts.WebhookError) as exc:
        return (str(exc) or type(exc).__name__)[:160]


def _send_push(sub: dict, message: dict, key, subject: str, urgent: bool, hosts) -> int | str:
    """The status of the push service or the error text."""
    try:
        return webpush.send(sub["endpoint"], sub["p256dh"], sub["auth"], message, key, subject,
                            ttl=86400 if urgent else 43200, urgent=urgent,
                            topic=_topic(message.get("tag", "")) if not urgent else "", extra_hosts=hosts)
    except webpush.WebPushError as exc:
        return str(exc)[:160] or "error"


def _topic(tag: str) -> str:
    """The Topic header reaches the push service in clear text: a hash of the tag, which
    would name the mailbox (same tag, same topic – the newer message replaces the older)."""
    return webpush.b64u(hashlib.sha256(tag.encode("utf-8")).digest()[:18]) if tag else ""


def _targets(s: Session, data_dir, rows: list[Notification], p: Prefs) -> tuple[list[dict], str]:
    """The browsers and the webhook this matter goes to (system context for the keys)."""
    row = rows[0]
    uid, data = row.owner_id, row.data or {}
    want_push = want_ha = True
    if row.kind == "mail":
        want_push, want_ha = p.push, p.ha
    elif row.kind == "test" and data.get("channel"):
        want_push, want_ha = data["channel"].startswith("push"), data["channel"] == "ha"
    subs: list[dict] = []
    if want_push:
        box = secretbox.load_key(data_dir)
        for sub in devices(s, uid):
            if row.kind in ("login", "account", "device"):
                # never the browser that was registered in the sign-in in question, nor one added later
                if data.get("exclude_session") and sub.created_session == data["exclude_session"]:
                    continue
                if _aware(sub.created_at) > _aware(row.created_at) or sub.id == data.get("sub_id"):
                    continue
            if row.kind == "test" and data.get("channel", "").startswith("push:") \
                    and data["channel"] != f"push:{sub.id}":
                continue
            try:
                subs.append({"id": sub.id, "endpoint": secretbox.decrypt(box, sub.endpoint, _purpose(uid, "endpoint")),
                             "p256dh": secretbox.decrypt(box, sub.p256dh, _purpose(uid, "p256dh")),
                             "auth": secretbox.decrypt(box, sub.auth, _purpose(uid, "auth"))})
            except secretbox.SecretError:
                log.warning("push subscription %s cannot be read", sub.id)
    return subs, (ha_url(s, data_dir, uid) if want_ha else "")


def _deliver(factory, config, uid: int, ids: list[int], now: datetime) -> None:
    """Send one matter (one row, or several mails as one message) to the user's channels."""
    from .settings import effective_ui
    data_dir = config.data_dir
    with tenancy.as_user(uid), factory() as s:
        rows = [r for r in (s.get(Notification, i) for i in ids) if r is not None and r.state == "ready"]
        if not rows:
            return
        p = prefs(s)
        lang = getattr(effective_ui(s, config), "language", "de")
        subs, ha = _targets(s, data_dir, rows, p)
        with tenancy.system():
            pol = policy(s)
            key = vapid(s, data_dir) if subs else None
            s.commit()
        done = set(rows[0].done or [])
        row = rows[0]
        errors: list[str] = []
        gone: list[int] = []
        ok_subs: list[int] = []
        pending = 0
        message = _text(rows, p.content, lang)
        for sub in subs:
            name = f"push:{sub['id']}"
            if name in done:
                continue
            result = _send_push(sub, message, key, pol.link_base or "https://mail-analyzer.invalid", row.urgent, pol.hosts)
            if result in (200, 201, 202):
                done.add(name)
                ok_subs.append(sub["id"])
            elif result in (404, 410):
                gone.append(sub["id"])
            else:
                pending += 1
                errors.append(f"{name}: {result if isinstance(result, str) else 'HTTP ' + str(result)}")
        if ha and "ha" not in done:
            text = message if p.ha_content == p.content or row.kind not in ("mail", "birthday", "share", "drop", "dropend") \
                else _text(rows, p.ha_content, lang)
            first = row.data or {}
            body = {"title": text["title"], "message": text["body"], "url": (pol.link_base or "") + text["url"],
                    "kind": row.kind, "tag": text["tag"], "count": len(rows),
                    "severity": "alert" if row.urgent else "info",
                    "at": (_aware(row.created_at) or now).isoformat(timespec="seconds")}
            if row.kind == "mail":
                body.update(light=first.get("light") or "", account=first.get("account_name") or "")
            if row.kind == "login":
                body.update(country=first.get("country") or "")
            error = _post_ha(ha, body)
            if error:
                pending += 1
                errors.append(f"ha: {error}")
            else:
                done.add("ha")
        # results
        with tenancy.system():
            for sub_id in gone:
                s.execute(delete(PushSubscription).where(PushSubscription.id == sub_id))
            for sub in devices(s, uid):
                if sub.id in ok_subs:
                    sub.last_ok_at, sub.fail_count, sub.last_error = now, 0, None
                else:
                    err = next((e for e in errors if e.startswith(f"push:{sub.id}:")), None)
                    if err:
                        sub.fail_count, sub.last_error = (sub.fail_count or 0) + 1, err.partition(": ")[2][:255]
        for r in rows:
            r.done = sorted(done)
            r.attempts = (r.attempts or 0) + 1
            r.error = "; ".join(errors)[:255] or None
            if not pending:
                r.state = "sent" if done else "skipped"
                r.sent_at = now if done else None
                if not done:
                    r.error = "no channel"
            elif r.attempts >= MAX_ATTEMPTS:
                r.state = "sent" if done else "failed"
                r.sent_at = now if done else None
            else:
                r.due_at = now + timedelta(seconds=30 * 2 ** (r.attempts - 1))
        s.commit()
    if errors:
        log.warning("notification %s for user %s: %s", ids[0], uid, "; ".join(errors))


_last_mail: dict[int, float] = {}
_last_cleanup = 0.0


def tick(config, factory, now: datetime | None = None) -> int:
    """One round of the dispatcher: decide waiting mails, send what is due. Returns how many
    matters were handed to a channel attempt."""
    global _last_cleanup
    now = now or _now()
    with tenancy.system(), factory() as s:
        waiting = s.execute(select(Notification.id, Notification.owner_id)
                            .where(Notification.state == "waiting").order_by(Notification.id).limit(200)).all()
    for nid, uid in waiting:
        with tenancy.as_user(uid), factory() as s:
            row = s.get(Notification, nid)
            if row is not None and row.state == "waiting":
                try:
                    _decide(s, config, row, now)
                    s.commit()
                except Exception:                           # noqa: BLE001 – one mail must not stop the others
                    s.rollback()
                    log.exception("deciding notification %s", nid)
                    with tenancy.system(), factory() as s2:
                        bad = s2.get(Notification, nid)
                        if bad is not None:
                            bad.state, bad.error = "failed", "error"
                            s2.commit()
    with tenancy.system(), factory() as s:
        due = s.execute(select(Notification.id, Notification.owner_id, Notification.kind)
                        .where(Notification.state == "ready", Notification.due_at <= now)
                        .order_by(Notification.id).limit(200)).all()
        active = {uid for uid, in s.execute(select(AppUser.id).where(AppUser.disabled_at.is_(None)))}
    sent = 0
    mails: dict[int, list[int]] = {}
    for nid, uid, kind in due:
        if uid not in active:
            with tenancy.system(), factory() as s:
                forget_user(s, uid)
                s.commit()
            continue
        if kind == "mail":
            mails.setdefault(uid, []).append(nid)
            continue
        _deliver(factory, config, uid, [nid], now)
        sent += 1
    mono = time.monotonic()
    for uid, ids in mails.items():
        if mono - _last_mail.get(uid, -MAIL_GAP) < MAIL_GAP:
            continue                        # the next round after the gap takes them together
        _last_mail[uid] = mono
        _deliver(factory, config, uid, ids, now)
        sent += 1
    if mono - _last_cleanup > 3600:
        _last_cleanup = mono
        with tenancy.system(), factory() as s:
            s.execute(delete(Notification).where(Notification.created_at < now - timedelta(days=KEEP_DAYS)))
            s.commit()
    return sent


def loop(live, factory, stop: threading.Event) -> None:
    """The dispatcher thread of the worker."""
    log.info("notification dispatcher started")
    while not stop.wait(TICK_SECONDS):
        try:
            tick(live.get(), factory)
        except Exception:                                   # noqa: BLE001
            log.exception("notification dispatcher")
