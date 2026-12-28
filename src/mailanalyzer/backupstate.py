"""The state of all backups in one value: mails of the mailboxes, address books, full backup.

For the dot at the Status icon in the menu bar (admins) and the head of the backup section of
the status page. It reads what the backup service wrote into the database and opens no archive.

==========  ==================================================================================
``green``   the last run was without errors and is not older than a day; the last check passed;
            the full backup was written, if it is switched on
``yellow``  worth a look: the last run is older than a day; never checked; originals are missing
            in the app; a mailbox that cannot be checked right now and cannot be fetched either
``red``     something is not backed up: the run failed, a mailbox or the full backup was not
            written, the check found errors, the backup service is silent, the full backup is
            switched on without a password
``grey``    the backup is switched off for the installation
==========  ==================================================================================

A mailbox whose archives lie only in a cloud storage cannot be read by the check. It is no
problem as long as the mailbox is fetched without errors: then the last run has seen everything
there is, and the archives were tested when they were written. If the fetching fails, nobody
knows whether something new lies in the mailbox – that is worth a look.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import backup, fullbackup
from .models import Account, BackupState, Setting

RUN_OLD = timedelta(hours=26)
SERVICE_SILENT = timedelta(minutes=10)
FULL_OLD = timedelta(hours=50)
CHECK_OLD = timedelta(hours=50)         # checks follow each nightly run: two days without one is a sign
FETCH_FAILING = timedelta(hours=1)      # an error that long: not a hiccup any more
ORDER = {"green": 0, "yellow": 1, "red": 2}

# what can be wrong, as fixed German sentences (translated by the page)
TEXTS = {
    "silent": "Der Backup-Dienst meldet sich nicht",
    "not_started": "Der Backup-Dienst ist nicht gestartet",
    "run_failed": "Der letzte Backup-Lauf ist fehlgeschlagen",
    "mailbox_failed": "{n} Postfächer wurden beim letzten Lauf nicht gesichert",
    "originals": "Bei {n} Postfächern fehlen Originale in der App",
    "run_old": "Der letzte Backup-Lauf ohne Fehler ist älter als einen Tag",
    "never_run": "Es gab noch keinen Backup-Lauf",
    "check_failed": "Die letzte Prüfung hat bei {n} Postfächern Fehler gefunden",
    "never_checked": "Das Backup wurde noch nie geprüft",
    "check_old": "Die letzte Prüfung ist älter als 2 Tage",
    "check_error": "Die letzte Prüfung konnte nicht laufen",
    "books_failed": "Die letzte Prüfung hat bei {n} Adressbüchern Fehler gefunden",
    "unfetched": "{n} Postfächer lassen sich gerade weder prüfen noch abrufen",
    "full_no_password": "Für das Vollbackup ist noch kein Passwort gesetzt",
    "full_failed": "Das Vollbackup wurde beim letzten Lauf nicht geschrieben",
    "full_old": "Das letzte Vollbackup ist älter als 2 Tage",
    "full_never": "Das Vollbackup ist eingeschaltet, aber es wurde noch keines geschrieben",
    "full_check": "Die Prüfung des Vollbackups hat einen Fehler gefunden",
    "full_test": "Der Wiederherstellungstest des Vollbackups ist fehlgeschlagen",
    "full_test_old": "Der letzte Wiederherstellungstest ist älter als 2 Tage",
    "full_never_tested": "Das Vollbackup wurde noch nie zur Probe eingespielt",
}


def _ts(value) -> datetime | None:
    if not value:
        return None
    try:
        out = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return out if out.tzinfo else out.replace(tzinfo=timezone.utc)


def _setting(s: Session, key: str) -> dict:
    row = s.get(Setting, key)
    return dict(row.value) if row is not None and isinstance(row.value, dict) else {}


def fetch_failing(s: Session, account_ids, now: datetime) -> set[str]:
    """Mailboxes whose fetching has been failing for a while (system context)."""
    out = set()
    for acc in s.scalars(select(Account).where(Account.id.in_(list(account_ids)), Account.last_error.is_not(None))):
        since = _ts(acc.last_sync_at) or _ts(acc.created_at)
        if since is None or now - since > FETCH_FAILING:
            out.add(acc.id)
    return out


def summary(s: Session, config, now: datetime | None = None) -> dict:
    """``color``, ``count`` (things that are not green), ``problems`` [(level, text, args)],
    ``parts`` (one line each for mails, address books, full backup) and ``running``.
    System context: it looks at the mailboxes of all users."""
    now = now or datetime.now(timezone.utc)
    bcfg = config.backup
    if not bcfg.enabled:
        return {"color": "grey", "count": 0, "problems": [], "running": False, "enabled": False,
                "parts": {"mails": None, "contacts": None, "full": None}}
    status, verify = _setting(s, backup.STATUS_KEY), _setting(s, backup.VERIFY_KEY)
    full = _setting(s, fullbackup.STATUS_KEY)
    refill = _setting(s, backup.REFILL_KEY)
    problems: list[tuple[str, str, dict]] = []

    def add(level: str, key: str, **args) -> None:
        problems.append((level, TEXTS[key], args))

    # ---- the service and the last run
    beat = _ts(status.get("heartbeat_at"))
    if status.get("not_started"):
        add("red", "not_started")
    elif beat is None or now - beat > SERVICE_SILENT:
        add("red", "silent")
    failed = dict((status.get("stats") or {}).get("failed") or {})
    full_failed = failed.pop(fullbackup.DIR, None)
    failed.pop(backup.CONTACTS_DIR, None)
    lacking = {a for a, why in failed.items() if why == backup.MISSING_ORIGINALS}
    others = {a for a in failed if a not in lacking}
    last_ok = _ts(status.get("last_success_at"))
    finished = _ts(status.get("finished_at"))
    if others:
        add("red", "mailbox_failed", n=len(others))
    elif status.get("ok") is False and not failed and not full_failed:
        add("red", "run_failed")
    if lacking:
        add("yellow", "originals", n=len(lacking))
    if finished is None:
        add("yellow", "never_run")
    elif not others and (last_ok is None or now - last_ok > RUN_OLD) and status.get("ok") is not False:
        add("yellow", "run_old")

    # ---- the last check
    rows = verify.get("accounts") or []
    bad = [a for a in rows if not a.get("ok") and not a.get("skipped")]
    skipped = [a["account"] for a in rows if a.get("skipped")]
    bad_books = [b for b in verify.get("contacts") or [] if not b.get("ok") and not b.get("skipped")]
    checked_at = _ts(verify.get("at"))
    auto_check = bool(getattr(bcfg, "check_after_run", False))
    if bad:
        add("red", "check_failed", n=len(bad))
    if bad_books:
        add("red", "books_failed", n=len(bad_books))
    if checked_at and verify.get("ok") is False and not bad and not bad_books and not rows \
            and verify.get("error") == "Die Prüfung konnte nicht laufen":
        add("red", "check_error")
    if not verify.get("at") and s.scalar(select(BackupState.id).limit(1)) is not None:
        add("yellow", "never_checked")
    elif auto_check and checked_at and now - checked_at > CHECK_OLD:
        add("yellow", "check_old")      # the check that follows each run did not happen
    if skipped:
        stuck = fetch_failing(s, skipped, now)
        if stuck:
            add("yellow", "unfetched", n=len(stuck))

    # ---- the full backup, if an admin switched it on
    last_full = _ts((full.get("last") or {}).get("at"))
    if bcfg.full:
        if not bcfg.full_password():
            add("red", "full_no_password")
        elif full_failed:
            add("red", "full_failed")
        elif last_full is not None and now - last_full > FULL_OLD:
            add("red", "full_old")
        elif last_full is None and finished is not None and bcfg.enabled:
            add("yellow", "full_never")     # before the first run "never_run" says it already
        check = full.get("check") or {}
        if check.get("at") and not check.get("ok") and not check.get("skipped"):
            add("red", "full_check")
        test = full.get("restore_test") or {}
        tested_at = _ts(test.get("at"))
        if test.get("at") and not test.get("running") and not test.get("ok") and not test.get("skipped"):
            add("red", "full_test")
        if getattr(bcfg, "restore_test_after_run", False) and bcfg.full_password() and not test.get("running"):
            if tested_at and now - tested_at > CHECK_OLD:
                add("yellow", "full_test_old")
            elif not tested_at and last_full is not None and now - last_full > CHECK_OLD:
                add("yellow", "full_never_tested")

    color = max((p[0] for p in problems), key=ORDER.get, default="green")
    request = _setting(s, backup.REQUEST_KEY)
    running = bool(status.get("running") or request.get("kind") or refill.get("running")
                   or (full.get("restore_test") or {}).get("running"))
    saved = len({b.account_id for b in s.scalars(select(BackupState))})
    books = s.scalar(select(Setting.key).where(Setting.key.like(backup.CONTACTS_STATE + "%")).limit(1)) is not None
    n_books = len(list(s.scalars(select(Setting.key).where(Setting.key.like(backup.CONTACTS_STATE + "%"))))) if books else 0
    return {"color": color, "count": len(problems), "problems": problems, "running": running, "enabled": True,
            "parts": {"mails": {"mailboxes": saved, "at": last_ok},
                      "contacts": {"books": n_books},
                      "full": {"on": bool(bcfg.full), "at": last_full}}}
