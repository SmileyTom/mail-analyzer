"""The effective configuration: config.yaml plus what was set up in the app.

* **Accounts** – accounts from config.yaml ("managed by file") always win.
  Accounts set up in the app live in the ``account_config`` table, their
  passwords encrypted (secretbox.py). An app account whose id also exists in
  config.yaml is shadowed until it is removed from the file – that is how an
  imported account takes over.
* **Features / backup** – values saved in the app (Setting ``app_config``)
  override config.yaml, like the UI settings already do.
* **Reload without restart** – every change bumps Setting ``config_version``.
  ``Live.refresh()`` notices it (web: on requests, worker/backup: polling) and
  rebuilds the configuration.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from . import brands, secretbox, tenancy
from .config import (PROVIDER_PRESETS, AccountConfig, AppConfig, BackupConfig, ComposeConfig, ConfigError,
                     UploadConfig)
from .db import session_scope
from .models import Account, AccountRecord, AppUser, Setting, UserSetting, utcnow
from .settings import set_user_value
from .textnorm import natural_key

log = logging.getLogger("mailanalyzer.appconfig")

# stored secrets that could not be decrypted at the last load (mailbox ids, "backup"):
# the key was replaced, e.g. a database restored without its secret.key (SR5 E5-14)
UNREADABLE: set[str] = set()

OVERLAY_KEY = "app_config"
VERSION_KEY = "config_version"

# fields of config sections that may be changed in the app
EDITABLE: dict[str, tuple[str, ...]] = {
    "compose": ("enabled", "undo_seconds"),
    "upload": ("enabled",),
    "backup": ("enabled", "target_dir", "run_at", "run_on_start", "full", "full_keep_days", "full_keep_weeks",
               "full_keep_months", "check_after_run", "restore_test_after_run"),
}
SECTION_MODELS = {"compose": ComposeConfig, "upload": UploadConfig, "backup": BackupConfig}
BACKUP_SECRET = "backup_secret"
FULL_SECRET = "backup_full_secret"      # password of the full backup of the installation
FULL_PURPOSE = "backup-full"
FULL_PASSWORD_LENGTH = 64               # what the app generates
DROP_SECRET = "drop_webdav_secret"      # password of the WebDAV store of shared files
SCAN_SECRET = "drop_scan_secret"        # key for the online database of known malware (Shuttle)
# never stored in the account record (secrets / file-only settings)
NOT_STORED = {"password_env", "password_file", "source", "owner_id"}


# ------------------------------------------------------------------ helpers
def key_for(config: AppConfig) -> bytes:
    return secretbox.load_key(config.data_dir)


def _purpose(account_id: str, kind: str) -> str:
    return f"account:{account_id}:{kind}"


def version(s: Session) -> int:
    row = s.get(Setting, VERSION_KEY)
    return int((row.value or {}).get("v", 0)) if row else 0


def bump(s: Session) -> int:
    row = s.get(Setting, VERSION_KEY) or Setting(key=VERSION_KEY, value={"v": 0})
    v = int((row.value or {}).get("v", 0)) + 1
    row.value = {"v": v}
    row.updated_at = utcnow()
    s.add(row)
    return v


def overlay(s: Session) -> dict:
    row = s.get(Setting, OVERLAY_KEY)
    return dict(row.value) if row and isinstance(row.value, dict) else {}


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return (s or "konto")[:56]


def new_account_id(s: Session, config: AppConfig, username: str) -> str:
    base = slug(username)
    taken = ({a.id for a in config.all_accounts}   # ids are unique across all users
             | set(s.scalars(select(AccountRecord.id).execution_options(all_users=True)))
             | set(s.scalars(select(Account.id).execution_options(all_users=True))))
    candidate, n = base, 2
    while candidate in taken:
        candidate, n = f"{base}-{n}", n + 1
    return candidate


def _mailbox(host: str | None, username: str | None) -> tuple[str, str]:
    return (host or "").strip().lower(), (username or "").strip().lower()


def data_host(data: dict) -> str:
    """IMAP server of account data from the form or the database (the preset's if none is given)."""
    return data.get("host") or PROVIDER_PRESETS.get(data.get("preset") or "", {}).get("host") or ""


def set_up_twin(s: Session, config: AppConfig, data: dict) -> AccountRecord | AccountConfig | None:
    """A mailbox of the current user already set up with the same server and login – the
    database is asked as well as the loaded config: a double click on "Save" sends the form
    twice, and the second request may come before the config is reloaded."""
    key = _mailbox(data_host(data), data.get("username"))
    for rec in s.scalars(select(AccountRecord)):
        if _mailbox(data_host(rec.data), rec.data.get("username")) == key:
            return rec
    return next((a for a in config.accounts if _mailbox(a.host, a.username) == key), None)


def leftover_account_id(s: Session, config: AppConfig, data: dict) -> str | None:
    """A mailbox of the current user that was taken out of the app but whose mails are still
    kept, with the same server and login. Setting it up again takes its id back, so its mails
    are not fetched and listed a second time and its history and backups carry on."""
    key = _mailbox(data_host(data), data.get("username"))
    set_up = {a.id for a in config.all_accounts}
    uid = tenancy.owner_default()
    rows = [a for a in s.scalars(select(Account))
            if a.owner_id == uid and a.id not in set_up and s.get(AccountRecord, a.id) is None
            and _mailbox(a.host, a.username) == key]
    rows.sort(key=lambda a: a.last_sync_at or a.created_at, reverse=True)
    return rows[0].id if rows else None


# --------------------------------------------------------------- accounts
def account_from_record(rec: AccountRecord, key: bytes | None) -> AccountConfig:
    cfg = AccountConfig.model_validate({**rec.data, "id": rec.id, "source": "app",
                                        "owner_id": rec.owner_id or 1})
    imap = smtp = None
    if key is not None:
        try:
            imap = secretbox.decrypt(key, rec.imap_secret, _purpose(rec.id, "imap")) if rec.imap_secret else None
            smtp = secretbox.decrypt(key, rec.smtp_secret, _purpose(rec.id, "smtp")) if rec.smtp_secret else None
        except secretbox.SecretError as exc:
            log.error("[%s] %s", rec.id, exc)
            UNREADABLE.add(rec.id)
    return cfg.set_secrets(imap, smtp)


def stored_data(cfg: AccountConfig) -> dict:
    data = cfg.model_dump(mode="json", exclude=NOT_STORED | {"id"})
    data["send"].pop("password_env", None)
    data["send"].pop("password_file", None)
    return data


def save_account(s: Session, key: bytes, data: dict, imap_password: str | None,
                 smtp_password: str | None = None) -> AccountConfig:
    """Create or update an app account. ``None`` passwords keep the stored ones."""
    account_id = data["id"]
    rec = s.get(AccountRecord, account_id)
    cfg = AccountConfig.model_validate({**{k: v for k, v in data.items() if k not in NOT_STORED},
                                        "source": "app"})   # raises on bad input
    if rec is None:
        if not imap_password:
            raise ValueError("Passwort fehlt")
        rec = AccountRecord(id=account_id, created_at=utcnow())
    rec.data = stored_data(cfg)
    if imap_password:
        rec.imap_secret = secretbox.encrypt(key, imap_password, _purpose(account_id, "imap"))
    if smtp_password is not None:
        rec.smtp_secret = (secretbox.encrypt(key, smtp_password, _purpose(account_id, "smtp"))
                           if smtp_password else None)
    rec.updated_at = utcnow()
    s.add(rec)
    bump(s)
    return cfg


def delete_account(s: Session, account_id: str) -> bool:
    rec = s.get(AccountRecord, account_id)
    if rec is None:
        return False
    s.delete(rec)
    bump(s)
    return True


def import_file_account(s: Session, key: bytes, acc: AccountConfig) -> None:
    """Copy an account from config.yaml into the app, including its password
    (read from the environment/file now). It takes over once removed from the file."""
    if acc.source != "file":
        raise ValueError("nur Konten aus config.yaml können übernommen werden")
    imap = acc.password()
    smtp = acc.smtp_password() if (acc.send.password_env or acc.send.password_file) else None
    save_account(s, key, {**acc.model_dump(mode="json"), "id": acc.id}, imap,
                 smtp if smtp and smtp != imap else "")


# ------------------------------------------------------ features / backup
def save_sections(s: Session, file_cfg: AppConfig, values: dict[str, dict]) -> None:
    """Save editable section values (validated against the models). Only
    values that differ from config.yaml are kept, so later edits of the file
    still apply to everything not changed in the app."""
    data = overlay(s)
    for section, fields in values.items():
        allowed = {k: v for k, v in fields.items() if k in EDITABLE.get(section, ())}
        file_section = getattr(file_cfg, section)
        merged = {**data.get(section, {}), **allowed}
        checked = SECTION_MODELS[section].model_validate({**file_section.model_dump(), **merged})  # raises
        data[section] = {k: getattr(checked, k) for k in merged
                         if getattr(checked, k) != getattr(file_section, k)}
        if not data[section]:
            del data[section]
    row = s.get(Setting, OVERLAY_KEY) or Setting(key=OVERLAY_KEY)
    row.value = data
    row.updated_at = utcnow()
    s.add(row)
    bump(s)


def save_backup_password(s: Session, key: bytes, password: str) -> None:
    if len(password) < 16:
        raise ValueError("Backup-Passwort: mindestens 16 Zeichen")
    data = overlay(s)
    data[BACKUP_SECRET] = secretbox.encrypt(key, password, "backup")
    row = s.get(Setting, OVERLAY_KEY) or Setting(key=OVERLAY_KEY)
    row.value = data
    row.updated_at = utcnow()
    s.add(row)
    bump(s)


def save_full_backup_password(s: Session, key: bytes, password: str) -> None:
    """The password of the full backup of the installation. Kept apart from the one of the
    mailbox archives: this archive holds the app key and with it every stored password."""
    if len(password) < 16:
        raise ValueError("Passwort des Vollbackups: mindestens 16 Zeichen")
    data = overlay(s)
    data[FULL_SECRET] = secretbox.encrypt(key, password, FULL_PURPOSE)
    row = s.get(Setting, OVERLAY_KEY) or Setting(key=OVERLAY_KEY)
    row.value = data
    row.updated_at = utcnow()
    s.add(row)
    bump(s)


def has_full_backup_password(s: Session) -> bool:
    return bool(overlay(s).get(FULL_SECRET))


# A password the app made and showed, not yet confirmed as stored by the admin. Encrypted like
# the final one; it only becomes the password of the full backup once it is confirmed.
FULL_PENDING_KEY = "backup:full_pending"
FULL_PENDING_PURPOSE = "backup-full-pending"
_PW_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no l/1/O/0


def new_full_backup_password() -> str:
    import secrets
    return "".join(secrets.choice(_PW_ALPHABET) for _ in range(FULL_PASSWORD_LENGTH))


def propose_full_backup_password(s: Session, key: bytes) -> str:
    password = new_full_backup_password()
    row = s.get(Setting, FULL_PENDING_KEY) or Setting(key=FULL_PENDING_KEY)
    row.value, row.updated_at = {"password": secretbox.encrypt(key, password, FULL_PENDING_PURPOSE)}, utcnow()
    s.add(row)
    return password


def pending_full_backup_password(s: Session, key: bytes) -> str | None:
    row = s.get(Setting, FULL_PENDING_KEY)
    enc = row.value.get("password") if row is not None and isinstance(row.value, dict) else None
    if not enc:
        return None
    try:
        return secretbox.decrypt(key, enc, FULL_PENDING_PURPOSE)
    except secretbox.SecretError:
        return None


def drop_pending_full_backup_password(s: Session) -> None:
    row = s.get(Setting, FULL_PENDING_KEY)
    if row is not None:
        s.delete(row)


def confirm_full_backup_password(s: Session, key: bytes, last4: str, stored: bool) -> None:
    """The admin says the shown password is stored and proves it with its last four characters."""
    password = pending_full_backup_password(s, key)
    if password is None:
        raise ValueError("Es wartet kein erzeugtes Passwort auf Bestätigung.")
    if not stored or (last4 or "").strip() != password[-4:]:
        raise ValueError("Bitte bestätigen und die letzten 4 Zeichen des Passworts eintippen.")
    save_full_backup_password(s, key, password)
    drop_pending_full_backup_password(s)


def save_drop_password(s: Session, key: bytes, password: str | None) -> None:
    """The password of the WebDAV store of shared files (None: forget it)."""
    data = overlay(s)
    if password:
        data[DROP_SECRET] = secretbox.encrypt(key, password, "drop-webdav")
    else:
        data.pop(DROP_SECRET, None)
    row = s.get(Setting, OVERLAY_KEY) or Setting(key=OVERLAY_KEY)
    row.value = data
    row.updated_at = utcnow()
    s.add(row)
    bump(s)


def save_drop_scan_key(s: Session, key: bytes, value: str | None) -> None:
    """The key for the online database of known malware (None: forget it)."""
    data = overlay(s)
    if value:
        data[SCAN_SECRET] = secretbox.encrypt(key, value, "drop-scan")
    else:
        data.pop(SCAN_SECRET, None)
    row = s.get(Setting, OVERLAY_KEY) or Setting(key=OVERLAY_KEY)
    row.value = data
    row.updated_at = utcnow()
    s.add(row)
    bump(s)


def reset_sections(s: Session) -> None:
    data = overlay(s)
    keep = {k: v for k, v in data.items() if k in (BACKUP_SECRET, FULL_SECRET, DROP_SECRET, SCAN_SECRET)}
    row = s.get(Setting, OVERLAY_KEY)
    if row is not None:
        row.value = keep
        row.updated_at = utcnow()
    bump(s)


# ------------------------------------------------------ order of the mailboxes
ACCOUNT_ORDER = "account_order"  # UserSetting: {"ids": [account_id, …]} – the user's own order


def in_order(s: Session, accounts: list[AccountConfig]) -> list[AccountConfig]:
    """The mailboxes in the order their users chose; those without a place (new ones, or
    nothing chosen at all) follow as before: config.yaml first, then by age. Everything
    that lists mailboxes reads ``config.accounts`` and so shows the same order."""
    place: dict[tuple[int, str], int] = {}
    for row in s.scalars(select(UserSetting).where(UserSetting.key == ACCOUNT_ORDER)):
        ids = row.value.get("ids") if isinstance(row.value, dict) else None
        for i, aid in enumerate(ids if isinstance(ids, list) else []):
            place[(row.owner_id, str(aid))] = i
    return sorted(accounts, key=lambda a: place.get((a.owner_id, a.id), len(place)))


def _save_order(s: Session, ids: list[str]) -> None:
    set_user_value(s, ACCOUNT_ORDER, {"ids": ids})
    bump(s)


def move_account(s: Session, config: AppConfig, account_id: str, step: int) -> None:
    """One place up (-1) or down (1) among the current user's mailboxes; no-op at the ends."""
    ids = [a.id for a in in_order(s, config.accounts)]
    i = ids.index(account_id)
    j = i + step
    if 0 <= j < len(ids):
        ids[i], ids[j] = ids[j], ids[i]
        _save_order(s, ids)


def sort_accounts_by_name(s: Session, config: AppConfig) -> None:
    _save_order(s, [a.id for a in sorted(config.accounts, key=lambda a: (natural_key(a.display_name), a.id))])


# ----------------------------------------------------------- merge & live
def needs_key(s: Session) -> bool:
    data = overlay(s)
    return bool(s.scalar(select(AccountRecord.id).limit(1))) or any(
        k in data for k in (BACKUP_SECRET, FULL_SECRET, DROP_SECRET, SCAN_SECRET))


def effective(file_cfg: AppConfig, s: Session) -> AppConfig:
    """The configuration of the whole installation (all users' mailboxes)."""
    with tenancy.system():
        return _effective(file_cfg, s)


def _effective(file_cfg: AppConfig, s: Session) -> AppConfig:
    UNREADABLE.clear()
    key = None
    if needs_key(s):   # don't create/read the key before anything is stored
        try:
            key = key_for(file_cfg)
        except secretbox.SecretError as exc:
            log.error("%s", exc)
    file_ids = {a.id for a in file_cfg.all_accounts}
    accounts = list(file_cfg.all_accounts)
    admins = set(s.scalars(select(AppUser.id).where(AppUser.role == "admin")))
    for rec in s.scalars(select(AccountRecord).order_by(AccountRecord.created_at, AccountRecord.id)):
        if rec.id in file_ids:
            continue   # config.yaml wins
        try:
            acc = account_from_record(rec, key)
            acc._public_only = (rec.owner_id or 1) not in admins   # checked before every connection
            accounts.append(acc)
        except (ValidationError, ConfigError) as exc:
            log.error("[%s] stored account is invalid: %s", rec.id, exc)
    data = overlay(s)
    update: dict[str, Any] = {"all_accounts": in_order(s, accounts)}
    for section, model in SECTION_MODELS.items():
        if section not in data:
            continue
        current = getattr(file_cfg, section)
        try:
            update[section] = model.model_validate({**current.model_dump(), **data[section]})
        except ValidationError as exc:
            log.error("saved %s settings are invalid, using config.yaml: %s", section, exc)
    backup = update.get("backup") or file_cfg.backup.model_copy()
    if data.get(BACKUP_SECRET) and key is not None:
        try:
            backup._stored_password = secretbox.decrypt(key, data[BACKUP_SECRET], "backup")
        except secretbox.SecretError as exc:
            log.error("backup password: %s", exc)
            UNREADABLE.add("backup")
    else:
        backup._stored_password = file_cfg.backup._stored_password
    backup._full_password = None
    if data.get(FULL_SECRET) and key is not None:
        try:
            backup._full_password = secretbox.decrypt(key, data[FULL_SECRET], FULL_PURPOSE)
        except secretbox.SecretError as exc:
            log.error("password of the full backup: %s", exc)
            UNREADABLE.add("backup_full")
    update["backup"] = backup
    drop_cfg = update.get("drop") or file_cfg.drop.model_copy()
    drop_cfg._webdav_password = None
    if data.get(DROP_SECRET) and key is not None:
        try:
            drop_cfg._webdav_password = secretbox.decrypt(key, data[DROP_SECRET], "drop-webdav")
        except secretbox.SecretError as exc:
            log.error("password of the WebDAV store: %s", exc)
            UNREADABLE.add("drop")
    drop_cfg._scan_key = None
    if data.get(SCAN_SECRET) and key is not None:
        try:
            drop_cfg._scan_key = secretbox.decrypt(key, data[SCAN_SECRET], "drop-scan")
        except secretbox.SecretError as exc:
            log.error("key for the malware database: %s", exc)
            UNREADABLE.add("drop")
    update["drop"] = drop_cfg
    return file_cfg.model_copy(update=update)


def sync_accounts(s: Session, config: AppConfig) -> None:
    """An account row for every configured mailbox, with its owner – even
    before the first sync, because the per-user filter goes by these rows."""
    with tenancy.system():
        for a in config.all_accounts:
            row = s.get(Account, a.id)
            if row is None:
                s.add(Account(id=a.id, owner_id=a.owner_id, name=a.display_name, host=a.host or "",
                              username=a.username))
            elif row.owner_id != a.owner_id:
                row.owner_id = a.owner_id


class Live:
    """The current effective configuration, rebuilt when it changed."""

    def __init__(self, file_cfg: AppConfig, factory: sessionmaker[Session], check_every: float = 2.0):
        self.file_cfg = file_cfg
        self.factory = factory
        self.check_every = check_every
        self._lock = threading.Lock()
        self._checked = 0.0
        with session_scope(factory) as s:
            self._version = version(s)
            self._config = effective(file_cfg, s)
            sync_accounts(s, self._config)
            brands.load(s, self._config)
            self._key_missing = needs_key(s) and not self._key_ok()

    def get(self) -> AppConfig:
        return self._config

    def current(self) -> bool:
        """Is this the configuration as it is stored now? False for the moments between a
        change in the app and the next refresh()."""
        with session_scope(self.factory) as s:
            return version(s) == self._version

    def _key_ok(self) -> bool:
        try:
            key_for(self.file_cfg)
            return True
        except secretbox.SecretError:
            return False

    def refresh(self, force: bool = False) -> bool:
        """Rebuild if the stored version changed. True if it did."""
        now = time.monotonic()
        if not force and now - self._checked < self.check_every:
            return False
        with self._lock:
            self._checked = now
            with session_scope(self.factory) as s:
                v = version(s)
                if v == self._version and not force and not self._key_missing:
                    return False
                changed = v != self._version
                self._config = effective(self.file_cfg, s)
                sync_accounts(s, self._config)
                brands.load(s, self._config)
                self._version = v
                was_missing = self._key_missing
                self._key_missing = needs_key(s) and not self._key_ok()
                if was_missing and not self._key_missing:
                    changed = True   # e.g. the web container created secret.key meanwhile
        (log.info if changed else log.debug)("configuration reloaded (version %s, %s accounts)",
                                             v, len(self._config.accounts))
        return True


# encryption and transport checks (netchecks.py): each look-up can be switched on its own
from .config import NetChecksConfig  # noqa: E402

EDITABLE["checks"] = ("wkd", "mta_sts", "dane", "tls_rpt", "dane_resolver", "smime_roots")
SECTION_MODELS["checks"] = NetChecksConfig

# the name of the installation
from .config import SiteConfig  # noqa: E402

EDITABLE["site"] = ("name",)
SECTION_MODELS["site"] = SiteConfig

# phones and tablets keep the address book in step with the app; calendars subscribe to the birthdays
from .config import DevicesConfig  # noqa: E402

EDITABLE["devices"] = ("enabled",)
SECTION_MODELS["devices"] = DevicesConfig

# files users hand each other ("Shuttle")
from .config import DropConfig  # noqa: E402

EDITABLE["drop"] = ("enabled", "max_file_mb", "max_user_mb", "max_total_mb", "min_free_mb", "default_days", "max_days",
                    "user_mb", "preview", "block", "block_extra", "block_allow", "scan_enabled", "scan_min", "webdav_enabled", "webdav_url", "webdav_user", "webdav_folder", "webdav_trash", "cache_mb")
SECTION_MODELS["drop"] = DropConfig
