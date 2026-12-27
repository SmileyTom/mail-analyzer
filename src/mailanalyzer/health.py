"""Notices for admins about attacks, the setup and the health of the installation
(sign-in protection, part 4).

Each check owns one warning key: while the condition holds the warning stays
open (once – not counted up on every round, see ``secalerts.ensure``); when it
clears, the warning is settled by itself. An admin can put a warning away
("Gesehen"); it comes back only when it gets worse or returns after clearing.

* worker (``worker_checks``, every five minutes in ``secwatch``): many failed
  sign-ins, distributed guessing, password spraying, mailboxes that have not
  synchronised for a day, backups, free space, old geo data;
* web (``web_checks``, at most once a minute, in the background): does the
  worker still report, does a proxy forward requests without being trusted,
  do requests from outside come without HTTPS.

Texts are fixed German sentences with ``{placeholders}`` (``data["args"]``), so
the page and the webhook can translate them. Never an IP address.
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from . import geoip, loginlog, secalerts, tenancy
from .models import Account, LoginDaily, LoginEvent, Setting

log = logging.getLogger(__name__)

HEARTBEAT_KEY = "secwatch:heartbeat"
WORKER_SILENT = timedelta(minutes=15)
SYNC_FAILING = timedelta(hours=24)
BACKUP_OLD = timedelta(days=2)
DISK_FREE_SHARE = 0.05          # little space: under 5 % of the disk …
DISK_FREE_ENOUGH = 10 * 2**30   # … but 10 GiB are enough on any disk …
DISK_FREE_LOW = 2**30           # … and under 1 GiB is little on every disk (then urgent)
GEO_OLD = timedelta(days=60)
SYNC_NAMES = 3                  # mailboxes a notice names; the rest is counted
ATTACK_MIN = 500                # failed sign-ins a day before "many" …
ATTACK_FACTOR = 10              # … and ten times the average of the last 30 days
DISTRIBUTED_IPS = 20            # addresses against one user within an hour
SPRAY_USERS = 5                 # users from one address within an hour (at least 3, at most all)
WEB_EVERY = 60.0
PROXY_QUIET = 3600.0            # a sign that no longer comes settles its warning after an hour
HTTP_QUIET = 24 * 3600.0

TEXTS = {
    "volume": "Heute {n} Fehlversuche – sonst etwa {avg} am Tag.",
    "distributed": "Von {ips} verschiedenen Adressen innerhalb einer Stunde gegen diesen Benutzer (verteiltes Raten).",
    "spray": "Eine Adresse hat innerhalb einer Stunde {users} Benutzer durchprobiert (Password Spraying).",
    "sync_one": "Das Postfach „{name}“ synchronisiert seit über 24 Stunden nicht.",
    "sync_many": "{n} Postfächer synchronisieren seit über 24 Stunden nicht: {names}.",
    "sync_more": "{n} Postfächer synchronisieren seit über 24 Stunden nicht: {names} und {more} weitere.",
    "backup_failed": "Der letzte Backup-Lauf ist fehlgeschlagen.",
    "backup_partly": "Beim letzten Backup-Lauf wurden {n} Postfächer nicht gesichert.",
    "backup_partly_one": "Beim letzten Backup-Lauf wurde ein Postfach nicht gesichert.",
    "backup_old": "Das letzte erfolgreiche Backup ist älter als 2 Tage.",
    "backup_full_failed": "Das Vollbackup der Installation wurde beim letzten Backup-Lauf nicht geschrieben.",
    "backup_full_old": "Das letzte Vollbackup der Installation ist älter als 2 Tage.",
    "disk": "Im Datenverzeichnis sind nur noch {gib} GiB frei ({pct} %).",
    "geo": "Die Länder- und Netzdaten sind älter als 60 Tage – der Download klappt nicht.",
    "rls": "In der Datenbank fehlt die Rolle oder fehlen ihre Rechte, mit denen sie die Benutzer zusätzlich voneinander "
           "trennt – etwa nach dem Einspielen eines Datenbank-Dumps. Die Trennung durch die App selbst wirkt weiter.",
    "worker": "Der Hintergrunddienst meldet sich seit über 15 Minuten nicht – Abruf, Senden und Prüfungen stehen.",
    "proxy": "Ein Proxy leitet Anfragen weiter, ist aber nicht als vertrauenswürdig eingetragen (MA_TRUSTED_PROXIES). "
             "Dann sehen alle Anfragen gleich aus, und die Bremsen treffen alle.",
    "http": "Anfragen von außen kommen ohne HTTPS an (oder der Proxy meldet X-Forwarded-Proto nicht).",
}


BACKUP_FAILED_BECAUSE = "Der letzte Backup-Lauf ist fehlgeschlagen: "


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value):
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if isinstance(value, datetime) and value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value if isinstance(value, datetime) else None


def _data(text: str, link: str, **args) -> dict:
    return {"text": TEXTS[text], "args": {k: v for k, v in args.items() if v is not None}, "link": link}


class _Round:
    """One round of checks: open or settle warnings, remember new ones for the webhook."""

    def __init__(self, s, now: datetime):
        self.s, self.now, self.new = s, now, []

    def hold(self, kind: str, key: str, data: dict, severity: str = "warn") -> None:
        alert_id = secalerts.ensure(self.s, kind, key, severity, data=data, now=self.now)
        if alert_id:
            self.new.append(alert_id)

    def clear(self, key: str) -> None:
        secalerts.resolve(self.s, key=key)


# ------------------------------------------------------------------ worker side
def beat(factory, now: datetime | None = None) -> None:
    """The worker's sign of life (read by the web app)."""
    with tenancy.system(), factory() as s:
        row = s.get(Setting, HEARTBEAT_KEY) or Setting(key=HEARTBEAT_KEY)
        row.value = {"at": (now or _now()).isoformat()}
        row.updated_at = now or _now()
        s.add(row)
        s.commit()


def attack_checks(r: _Round) -> None:
    s, now = r.s, r.now
    today = now.date()
    failed_today = s.scalar(select(func.coalesce(func.sum(LoginDaily.count), 0)).where(
        LoginDaily.day == today, LoginDaily.outcome == "failed")) or 0
    before = s.scalar(select(func.coalesce(func.sum(LoginDaily.count), 0)).where(
        LoginDaily.day >= today - timedelta(days=30), LoginDaily.day < today, LoginDaily.outcome == "failed")) or 0
    avg = before / 30
    if failed_today > max(ATTACK_MIN, ATTACK_FACTOR * avg):
        r.hold("attack", f"attack:volume:{today.isoformat()}",
               _data("volume", "/stats/logins", n=int(failed_today), avg=int(round(avg))))
    hour = now - timedelta(hours=1)
    recent = (LoginEvent.outcome == "failed", LoginEvent.at >= hour, LoginEvent.owner_id.is_not(None))
    for uid, ips in s.execute(select(LoginEvent.owner_id, func.count(func.distinct(LoginEvent.ip)))
                              .where(*recent).group_by(LoginEvent.owner_id)):
        if ips >= DISTRIBUTED_IPS:
            r.hold("attack", f"attack:distributed:{uid}:{today.isoformat()}",
                   {**_data("distributed", "/stats/logins", ips=int(ips)), "uid": uid,
                    "user": _name(s, uid)})
    from .models import AppUser
    users = s.scalar(select(func.count()).select_from(AppUser).where(AppUser.disabled_at.is_(None))) or 0
    need = max(3, min(SPRAY_USERS, users))
    if users >= 3:
        rows = s.execute(select(LoginEvent.ip, func.count(func.distinct(LoginEvent.owner_id)))
                         .where(*recent).group_by(LoginEvent.ip)).all()
        worst = max((n for _ip, n in rows), default=0)
        if worst >= need:
            r.hold("attack", f"attack:spray:{today.isoformat()}", _data("spray", "/stats/logins", users=int(worst)))


def _name(s, uid) -> str:
    from .models import AppUser
    user = s.get(AppUser, uid)
    return (user.label or user.username) if user is not None else ""


def sync_check(r: _Round, config) -> None:
    """Mailboxes that should synchronise and have not for a day. A mailbox that was removed
    or switched off keeps its last error in the database – it is not meant to synchronise."""
    s, now = r.s, r.now
    wanted = {a.id: a for a in getattr(config, "all_accounts", None) or [] if getattr(a, "enabled", True)}
    failing = []
    for acc in s.scalars(select(Account).where(Account.last_error.is_not(None)).order_by(Account.id)):
        since = _aware(acc.last_sync_at) or _aware(acc.created_at)
        if acc.id in wanted and since is not None and now - since > SYNC_FAILING:
            failing.append(acc)
    if not failing:
        r.clear("health:sync")
        return
    names = [str(getattr(wanted[a.id], "display_name", "") or a.name or a.id)[:60] for a in failing]
    link = f"/status#acc-{failing[0].id}"
    if len(failing) == 1:
        data = _data("sync_one", link, name=names[0])
    elif len(failing) <= SYNC_NAMES:
        data = _data("sync_many", link, n=len(failing), names=", ".join(names))
    else:
        data = _data("sync_more", link, n=len(failing), names=", ".join(names[:SYNC_NAMES]),
                     more=len(failing) - SYNC_NAMES)
    owners = sorted({n for n in (_name(s, a.owner_id) for a in failing) if n})
    r.hold("health", "health:sync", {**data, "user": ", ".join(owners)[:120]})


def backup_check(r: _Round, config) -> None:
    from .backup import STATUS_KEY
    s, now = r.s, r.now
    if not getattr(getattr(config, "backup", None), "enabled", False):
        r.clear("health:backup")
        return
    row = s.get(Setting, STATUS_KEY)
    status = dict(row.value) if row is not None and row.value else {}
    last_ok = _aware(status.get("last_success_at"))
    failed = dict((status.get("stats") or {}).get("failed") or {})
    # the full backup of the installation has a notice of its own: it is no mailbox
    from . import fullbackup
    full_failed = failed.pop(fullbackup.DIR, None)
    full_row = s.get(Setting, fullbackup.STATUS_KEY)
    full_at = _aware(((full_row.value or {}).get("last") or {}).get("at")) if full_row is not None else None
    if not getattr(config.backup, "full", False):
        r.clear("health:backup_full")
    elif full_failed:
        r.hold("health", "health:backup_full", _data("backup_full_failed", "/status#backup"))
    elif full_at is not None and now - full_at > BACKUP_OLD:
        r.hold("health", "health:backup_full", _data("backup_full_old", "/status#backup"))
    else:
        r.clear("health:backup_full")
    if status.get("ok") is False and (failed or not full_failed):
        data = _data("backup_failed", "/status#backup")
        reason = str(status.get("error") or "").strip()
        if failed:      # the others were saved; which and why is on the status page, one line each
            data = (_data("backup_partly", "/status#backup", n=len(failed)) if len(failed) > 1
                    else _data("backup_partly_one", "/status#backup"))
        elif reason:    # the reason is a text of its own – the page and the webhook translate both parts
            data["text"] = BACKUP_FAILED_BECAUSE + reason[:200]
        r.hold("health", "health:backup", data)
    elif last_ok is not None and now - last_ok > BACKUP_OLD:
        r.hold("health", "health:backup", _data("backup_old", "/status#backup"))
    else:
        r.clear("health:backup")


def disk_check(r: _Round, data_dir) -> None:
    try:
        usage = shutil.disk_usage(data_dir)
    except OSError:
        return
    if not usage.total:
        return
    limit = max(DISK_FREE_LOW, min(DISK_FREE_SHARE * usage.total, DISK_FREE_ENOUGH))
    if usage.free < limit:
        r.hold("health", "health:disk", _data("disk", "/status", gib=round(usage.free / 2**30, 1),
                                              pct=round(usage.free / usage.total * 100, 1)),
               "alert" if usage.free < DISK_FREE_LOW else "warn")
    else:
        r.clear("health:disk")


def geo_check(r: _Round, data_dir, protection) -> None:
    built = (geoip.installed(data_dir).get("country") or {}).get("built") if protection.geo else None
    if built is not None and r.now - built > GEO_OLD:
        r.hold("health", "health:geo", _data("geo", "/settings/security#protection"), "info")
    else:
        r.clear("health:geo")


def rls_check(r: _Round) -> None:
    """PostgreSQL: the rules that keep users apart below the app only work through a role of
    their own. Every start sets it up again if it is missing (db.ensure_rls); this is for the
    case that the database user may not do that."""
    from .db import rls_state
    if rls_state(r.s.connection()) in ("no_role", "no_rights"):
        r.hold("health", "health:rls", _data("rls", "/status"))
    else:
        r.clear("health:rls")


def worker_checks(config, factory, now: datetime | None = None) -> list[int]:
    """Every five minutes in the worker. Returns the warnings that are new (for the webhook)."""
    now = now or _now()
    with tenancy.system(), factory() as s:
        protection = loginlog.load_protection(s)
        r = _Round(s, now)
        for check in (lambda: attack_checks(r), lambda: sync_check(r, config), lambda: backup_check(r, config),
                      lambda: disk_check(r, config.data_dir), lambda: geo_check(r, config.data_dir, protection),
                      lambda: rls_check(r)):
            try:
                check()
                s.commit()
            except Exception:                           # noqa: BLE001 – one broken check stops no other
                s.rollback()
                log.exception("health check failed")
    for alert_id in r.new:
        secalerts.notify(factory, config.data_dir, alert_id)
    return r.new


# ------------------------------------------------------------------ web side
_signs: dict[str, float] = {}               # "proxy" / "http" → last seen (monotonic)
_proxy_peers: dict[str, set] = {}           # untrusted peer → forwarded clients seen (a few)
_web_last = [0.0]
_web_lock = threading.Lock()


def saw_untrusted_proxy(peer: str, forwarded: str) -> None:
    """proxy.py: a peer that is not trusted names forwarded clients. Anybody can send the
    header once; a proxy forwards many different clients – three are enough as a sign."""
    seen = _proxy_peers.setdefault(peer, set())
    if len(_proxy_peers) > 64:
        _proxy_peers.clear()
    if len(seen) < 3:
        seen.add(forwarded[:64])
    if len(seen) >= 3:
        _signs["proxy"] = time.monotonic()


def saw_plain_http_from_outside() -> None:
    _signs["http"] = time.monotonic()


def web_checks(factory, data_dir, now: datetime | None = None) -> list[int]:
    now = now or _now()
    mono = time.monotonic()
    with tenancy.system(), factory() as s:
        r = _Round(s, now)
        row = s.get(Setting, HEARTBEAT_KEY)
        at = _aware((row.value or {}).get("at")) if row is not None else None
        if at is not None and now - at > WORKER_SILENT:            # never reported: no worker meant to run
            r.hold("health", "health:worker", _data("worker", "/status"), "alert")
        else:
            r.clear("health:worker")
        for sign, quiet in (("proxy", PROXY_QUIET), ("http", HTTP_QUIET)):
            last = _signs.get(sign)
            if last is not None and mono - last < quiet:
                r.hold("health", f"health:{sign}", _data(sign, "/help/login-protection"))
            else:
                r.clear(f"health:{sign}")
        s.commit()
    for alert_id in r.new:
        secalerts.notify(factory, data_dir, alert_id)
    return r.new


def maybe_web_checks(app) -> None:
    """At most once a minute per process, in the background: a page is never slower for it."""
    with _web_lock:
        if time.monotonic() - _web_last[0] < WEB_EVERY:
            return
        _web_last[0] = time.monotonic()

    def run():
        try:
            web_checks(app.state.factory, app.state.config.data_dir)
        except Exception:                               # noqa: BLE001
            log.exception("health checks (web)")
    threading.Thread(target=run, name="health-web", daemon=True).start()
