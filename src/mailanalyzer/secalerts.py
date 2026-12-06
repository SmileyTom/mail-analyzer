"""Warnings for admins: unusual sign-ins, refusals, "that was not me", attacks
and problems with the installation's health (sign-in protection, part 2).

* One row per matter (``SecurityAlert.key``): a repeat counts up instead of
  adding rows; a worse one shows again even after "seen".
* Admins see them as a banner at the top and on the status page (each can be
  switched off), and – if an address is set – a Home Assistant webhook gets a
  short message without IP address. A sign-in never waits for the webhook.
"""

from __future__ import annotations

import http.client
import json
import logging
import re
import socket
import ssl
import threading
from datetime import datetime, timezone
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import secretbox, tenancy
from .models import SecurityAlert

log = logging.getLogger(__name__)

SEVERITIES = ("info", "warn", "alert")
KIND_TITLES = {
    "risky": "Auffällige Anmeldung",
    "stepup": "Zusätzlicher Faktor verlangt",
    "denied": "Anmeldung abgelehnt",
    "not_me": "„Das war ich nicht“",
    "attack": "Ungewöhnlich viele Fehlversuche",
    "health": "Zustand der Installation",
}
WEBHOOK_PURPOSE = "login-protection:webhook"
WEBHOOK_PATH = re.compile(r"/api/webhook/[A-Za-z0-9_-]{1,128}")
WEBHOOK_TIMEOUT = 5
BANNER_MAX = 3


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _rank(severity: str) -> int:
    return SEVERITIES.index(severity) if severity in SEVERITIES else 1


# ------------------------------------------------------------------ raising and settling
def raise_alert(s: Session, kind: str, key: str, severity: str = "warn", *, user_id: int | None = None,
                event_id: int | None = None, data: dict | None = None, now: datetime | None = None
                ) -> SecurityAlert:
    """Open (or count up) the warning ``key``. The caller commits; ``notify`` sends it on."""
    now = now or _now()
    severity = severity if severity in SEVERITIES else "warn"
    # warnings belong to the installation: raised during a sign-in (nobody logged in yet)
    # or by a user ("that was not me"), read by admins only (row security)
    with tenancy.system():
        row = s.scalar(select(SecurityAlert).where(SecurityAlert.key == key[:96]))
        if row is None:
            row = SecurityAlert(key=key[:96], kind=kind[:32], severity=severity, user_id=user_id,
                                event_id=event_id, data=dict(data or {}), count=1, created_at=now, updated_at=now)
            s.add(row)
        else:
            row.count = (row.count or 0) + 1
            row.updated_at = now
            row.data = {**(row.data or {}), **(data or {})}
            row.event_id = event_id or row.event_id
            if _rank(severity) > _rank(row.severity):
                row.severity, row.seen_at = severity, None          # worse: show it again
            if row.resolved_at is not None:
                row.resolved_at, row.seen_at = None, None
        s.flush()
        return row


def ensure(s: Session, kind: str, key: str, severity: str = "warn", *, data: dict | None = None,
           now: datetime | None = None) -> int | None:
    """A condition that is checked again and again (health.py): keep its warning open without
    counting it up on every round. Returns the id when the warning is new, came back or got
    worse – only then does it go to the webhook."""
    severity = severity if severity in SEVERITIES else "warn"
    with tenancy.system():
        row = s.scalar(select(SecurityAlert).where(SecurityAlert.key == key[:96]))
        if row is not None and row.resolved_at is None and _rank(severity) <= _rank(row.severity):
            merged = {**(row.data or {}), **(data or {})}
            if merged != (row.data or {}):
                row.data = merged
                s.flush()
            return None
    return raise_alert(s, kind, key, severity, data=data, now=now).id


def resolve(s: Session, key: str | None = None, alert_id: int | None = None) -> int:
    """Settle a warning (the user said "yes, that was me", a flow ended well, an admin clicked)."""
    n = 0
    with tenancy.system():
        stmt = select(SecurityAlert).where(SecurityAlert.resolved_at.is_(None))
        stmt = stmt.where(SecurityAlert.key == key) if key else stmt.where(SecurityAlert.id == alert_id)
        for row in s.scalars(stmt):
            row.resolved_at = _now()
            n += 1
        s.flush()       # now, in the system context – a later flush runs as the user (row security)
    return n


def mark_seen(s: Session, alert_id: int) -> None:
    """The admin put it away (admin context – row security allows admins only)."""
    row = s.get(SecurityAlert, alert_id)
    if row is not None:
        row.seen_at = _now()


def open_alerts(s: Session, banner: bool = False, limit: int = 20) -> list[SecurityAlert]:
    """Unsettled warnings (admin context); for the banner only those not put away yet."""
    stmt = select(SecurityAlert).where(SecurityAlert.resolved_at.is_(None))
    if banner:
        stmt = stmt.where(SecurityAlert.seen_at.is_(None))
    rows = list(s.scalars(stmt.order_by(SecurityAlert.updated_at.desc()).limit(200)))
    rows.sort(key=lambda r: (-_rank(r.severity), -(r.updated_at.timestamp() if r.updated_at else 0)))
    return rows[:limit]


def recent(s: Session, limit: int = 20) -> list[SecurityAlert]:
    return list(s.scalars(select(SecurityAlert).order_by(SecurityAlert.updated_at.desc()).limit(limit)))


# ------------------------------------------------------------------ Home Assistant webhook
class WebhookError(ValueError):
    pass


def check_webhook(url: str) -> str:
    """A Home Assistant webhook address (``http(s)://host[:port]/api/webhook/<id>``).
    Private addresses are fine – Home Assistant usually lives at home; the address only
    comes from an admin."""
    url = (url or "").strip()
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise WebhookError("Bitte eine Adresse mit http:// oder https:// angeben.")
    if u.username or u.password or u.query or u.fragment:
        raise WebhookError("Die Adresse darf weder Benutzername, Passwort noch Parameter enthalten.")
    if not WEBHOOK_PATH.fullmatch(u.path or ""):
        raise WebhookError("Erwartet wird eine Home-Assistant-Webhook-Adresse: …/api/webhook/<id>.")
    try:
        u.port
    except ValueError as exc:
        raise WebhookError("Ungültiger Port.") from exc
    return url


def store_webhook(data_dir, url: str) -> str:
    return secretbox.encrypt(secretbox.load_key(data_dir), check_webhook(url), WEBHOOK_PURPOSE) if url else ""


def webhook_url(data_dir, stored: str) -> str:
    if not stored:
        return ""
    try:
        return secretbox.decrypt(secretbox.load_key(data_dir), stored, WEBHOOK_PURPOSE)
    except Exception:                                   # noqa: BLE001 – a broken value means "none"
        log.warning("the stored webhook address cannot be read")
        return ""


def webhook_host(url: str) -> str:
    """For the settings page: host and port only, never the secret id."""
    u = urlsplit(url or "")
    return f"{u.scheme}://{u.netloc}/api/webhook/…" if u.hostname else ""


def post_json(url: str, payload: dict, timeout: float = WEBHOOK_TIMEOUT) -> int:
    """POST without following redirects; returns the status. Raises on network errors."""
    u = urlsplit(check_webhook(url))
    body = json.dumps(payload, ensure_ascii=False).encode()
    port = u.port or (443 if u.scheme == "https" else 80)
    if u.scheme == "https":
        ctx = ssl.create_default_context()
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        conn: http.client.HTTPConnection = http.client.HTTPSConnection(u.hostname, port, timeout=timeout,
                                                                       context=ctx)
    else:
        conn = http.client.HTTPConnection(u.hostname, port, timeout=timeout)
    try:
        conn.request("POST", u.path, body=body, headers={"Content-Type": "application/json",
                                                         "User-Agent": "mail-analyzer (alert)"})
        r = conn.getresponse()
        r.read(4096)
        return r.status
    finally:
        conn.close()


def payload(alert: SecurityAlert, base: str = "", lang: str = "de") -> dict:
    """What goes out: kind, user's display name, country, level, time, a link – never an IP."""
    from .i18n import t as translate
    data = alert.data or {}
    title = translate(KIND_TITLES.get(alert.kind, alert.kind), lang)
    parts = [str(data.get(k)) for k in ("user", "country_name", "device") if data.get(k)]
    if data.get("text"):
        args = data.get("args") if isinstance(data.get("args"), dict) else {}
        try:
            parts.append(translate(str(data["text"]), lang, **args))
        except (KeyError, IndexError, ValueError):
            parts.append(translate(str(data["text"]), lang))
    if (alert.count or 1) > 1:
        parts.append(f"{alert.count}×")
    path = str(data.get("link") or "/stats/logins")
    return {"title": f"mail-analyzer: {title}", "message": " · ".join(parts) or title,
            "url": (base.rstrip("/") + path) if base else path, "kind": alert.kind, "severity": alert.severity,
            "user": data.get("user") or "", "country": data.get("country") or "", "level": data.get("level"),
            "count": alert.count or 1, "at": (alert.updated_at or _now()).isoformat(timespec="seconds")}


def deliver(factory, data_dir, alert_id: int) -> None:
    """Send one warning to the webhook, if one is set and wants this kind (any thread)."""
    from .loginlog import load_protection
    try:
        with factory() as s, tenancy.system():
            p = load_protection(s)
            alert = s.get(SecurityAlert, alert_id)
            url = webhook_url(data_dir, p.webhook)
            if alert is None or not url or alert.kind not in p.webhook_events:
                return
            body = payload(alert, p.link_base, p.lang)
        error = ""
        try:
            status = post_json(url, body)
            if status >= 300:
                error = f"HTTP {status}"
        except (OSError, http.client.HTTPException, ssl.SSLError, socket.timeout, WebhookError) as exc:
            error = (str(exc) or type(exc).__name__)[:200]
        with factory() as s, tenancy.system():
            alert = s.get(SecurityAlert, alert_id)
            if alert is not None:
                alert.sent_at, alert.send_error = _now(), (error or None)
                s.commit()
        if error:
            log.warning("alert webhook failed: %s", error)
    except Exception:                                   # noqa: BLE001 – a warning must never break anything
        log.exception("sending an alert")


def notify(factory, data_dir, alert_id: int | None) -> None:
    """Send in the background – a sign-in never waits for Home Assistant."""
    if alert_id:
        threading.Thread(target=deliver, args=(factory, data_dir, alert_id), name="alert-webhook",
                         daemon=True).start()
