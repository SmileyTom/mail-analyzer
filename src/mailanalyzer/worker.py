"""Background worker: one thread per configured account.

Each thread keeps one IMAP connection, runs a full read-only sync, then
waits for changes via IDLE on INBOX (or plain sleeping if the server does
not support IDLE) until the next sync is due.
"""

from __future__ import annotations

import logging
import os
import signal
import socket
import ssl
import threading
import time
from typing import Callable

from imapclient import IMAPClient, imap4, tls
from imapclient.exceptions import LoginError

from . import netguard
from .threads import backfill as threads_backfill
from .config import AccountConfig, AppConfig, ConfigError, load_config
from .db import init_db, make_engine, make_session_factory
from .analysis import AnalysisRunner
from .appconfig import Live
from .storage import RawStore
from .sync import AccountSyncer, SyncStopped
from .worker_control import take_retry_request

log = logging.getLogger("mailanalyzer.worker")

WAKE_CHECK_SECONDS = 2   # how soon a waiting account notices a request to sync or to stop
RETRY_POLL_SECONDS = 10
MAX_BACKOFF = 600


class _PinnedTLS(tls.IMAP4_TLS):
    def __init__(self, address: str, host: str, port: int, ssl_context, timeout):
        self._address = address
        super().__init__(host, port, ssl_context, timeout)

    def _create_socket(self, timeout=None):
        sock = socket.create_connection((self._address, self.port), timeout=timeout or self._timeout)
        return tls.wrap_socket(sock, self.ssl_context, self.host)    # certificate checked for the name


class _PinnedPlain(imap4.IMAP4WithTimeout):
    def __init__(self, address: str, host: str, port: int, timeout):
        self._address = address
        super().__init__(host, port, timeout)

    def _create_socket(self, timeout=None):
        return socket.create_connection((self._address, self.port), timeout or self._timeout)


class PinnedIMAPClient(IMAPClient):
    """Connects to ``address`` (an IP checked by netguard) and speaks to ``host``
    (TLS name, STARTTLS)."""

    def __init__(self, host: str, address: str, **kw):
        self._address = address
        super().__init__(host, **kw)

    def _create_IMAP4(self):
        timeout = getattr(self._timeout, "connect", None)
        if self.ssl:
            return _PinnedTLS(self._address, self.host, self.port, self.ssl_context, timeout)
        return _PinnedPlain(self._address, self.host, self.port, timeout)


def connect(cfg: AccountConfig) -> IMAPClient:
    context = ssl.create_default_context()
    if not cfg.tls_verify:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    address = netguard.mail_address(cfg.host, cfg.port, cfg._public_only)
    kw = dict(port=cfg.port, ssl=cfg.tls == "implicit", ssl_context=context, timeout=cfg.timeout)
    client = (IMAPClient(cfg.host, **kw) if address == cfg.host
              else PinnedIMAPClient(cfg.host, address, **kw))
    if cfg.tls == "starttls":
        client.starttls(context)
    elif cfg.tls == "none":
        log.warning("[%s] plaintext IMAP connection (tls: none)", cfg.id)
    client.normalise_times = False  # keep timezone-aware INTERNALDATE
    client.login(cfg.username, cfg.password())
    caps = {c.upper() for c in client.capabilities()}
    if b"ENABLE" in caps and b"CONDSTORE" in caps:
        try:
            client.enable("CONDSTORE")
        except Exception:  # not fatal, we fall back to full flag fetches
            log.debug("[%s] ENABLE CONDSTORE failed", cfg.id)
    return client


_wakes: dict[str, threading.Event] = {}


def _wake_event(account_id: str) -> threading.Event:
    return _wakes.setdefault(account_id, threading.Event())


def wake_account(account_id: str) -> None:
    """Sync this mailbox now, e.g. so that a mail just sent appears in its Sent folder."""
    _wake_event(account_id).set()


def wait_for_changes(client: IMAPClient, cfg: AccountConfig, stop: threading.Event) -> None:
    caps = {c.upper() for c in client.capabilities()}
    wake = _wake_event(cfg.id)
    if b"IDLE" not in caps:
        end = time.monotonic() + cfg.sync_interval
        while not stop.is_set() and (left := end - time.monotonic()) > 0:
            if wake.wait(min(WAKE_CHECK_SECONDS, left)):
                wake.clear()
                return
        return
    client.select_folder("INBOX", readonly=True)  # EXAMINE – IDLE works read-only too
    client.idle()
    try:
        remaining = cfg.sync_interval
        while remaining > 0 and not stop.is_set():
            step = min(WAKE_CHECK_SECONDS, remaining)
            responses = client.idle_check(timeout=step)
            remaining -= step
            if wake.is_set():
                wake.clear()
                log.debug("[%s] sync requested", cfg.id)
                return
            if any(isinstance(r, tuple) and len(r) > 1 and r[1] in (b"EXISTS", b"EXPUNGE", b"FETCH")
                   for r in responses):
                log.debug("[%s] IDLE: change in INBOX", cfg.id)
                return
    finally:
        client.idle_done()


def account_loop(cfg: AccountConfig, syncer: AccountSyncer, stop: threading.Event) -> None:
    backoff = 5
    while not stop.is_set():
        client = None
        try:
            log.info("[%s] connecting to %s:%s", cfg.id, cfg.host, cfg.port)
            client = connect(cfg)
            while not stop.is_set():
                syncer.run(client)
                backoff = 5  # only a successful sync resets the retry delay
                wait_for_changes(client, cfg, stop)
        except SyncStopped:
            log.info("[%s] sync stopped", cfg.id)
            return
        except ConfigError as exc:
            log.error("[%s] %s – account disabled until restart", cfg.id, exc)
            _record_error(syncer, f"Konfiguration: {exc}")
            return
        except LoginError as exc:
            # Wrong credentials are not transient. Retrying would only risk a
            # lockout by the provider (GMX/mail.com lock after failed logins).
            msg = (f"Anmeldung abgelehnt ({exc}). Passwort/App-Passwort und IMAP-Freigabe "
                   "beim Provider prüfen. Konto pausiert – „Erneut versuchen“ auf der "
                   "Statusseite oder Worker neu starten.")
            log.error("[%s] %s", cfg.id, msg)
            _record_error(syncer, msg)
            take_retry_request(syncer.factory, cfg.id)  # drop stale requests
            if not _wait_for_retry(cfg, syncer, stop):
                return
            log.info("[%s] retry requested from the web UI", cfg.id)
            backoff = 5
        except Exception as exc:
            log.warning("[%s] %s: %s – retry in %ss", cfg.id, type(exc).__name__, exc, backoff)
            stop.wait(backoff)
            backoff = min(backoff * 2, MAX_BACKOFF)
        finally:
            if client is not None:
                try:
                    client.logout()
                except Exception:
                    pass


def _wait_for_retry(cfg: AccountConfig, syncer: AccountSyncer, stop: threading.Event) -> bool:
    """Block until the user asks for a retry (True) or the worker stops (False)."""
    while not stop.wait(RETRY_POLL_SECONDS):
        try:
            if take_retry_request(syncer.factory, cfg.id):
                return True
        except Exception:
            log.exception("[%s] could not check for retry request", cfg.id)
    return False


def _record_error(syncer: AccountSyncer, message: str) -> None:
    """Show the problem on the status page."""
    try:
        from .db import session_scope
        from .models import Account
        with session_scope(syncer.factory) as s:
            syncer._ensure_account(s)
            s.get(Account, syncer.cfg.id).last_error = message
    except SyncStopped:
        pass        # the mailbox is gone: nothing to show the problem on
    except Exception:
        log.exception("could not record account error")


OUTBOX_POLL_SECONDS = 2


def outbox_loop(config_of: Callable[[], AppConfig], factory, store: RawStore, stop: threading.Event) -> None:
    """Send queued mails once their undo period is over (see outbox.py)."""
    from .actions import ImapPool
    from .outbox import Outbox
    pool = ImapPool(connect)
    box = Outbox(config_of(), factory, store, pool, on_sent=wake_account)
    n = box.recover()
    if n:
        log.warning("outbox: %s mail(s) were being sent when the worker stopped – marked 'uncertain'", n)
    last_cleanup = 0.0
    while not stop.wait(OUTBOX_POLL_SECONDS):
        try:
            current = config_of()
            if current is not box.config:   # configuration changed
                box.config = current
                pool.forget_all()
            if current.sending_accounts:
                box.run_due()
            if time.monotonic() - last_cleanup > 3600:
                box.cleanup_drafts()
                last_cleanup = time.monotonic()
        except Exception:
            log.exception("outbox loop failed")


RELOAD_SECONDS = 5


def _fingerprint(acc: AccountConfig) -> tuple:
    try:
        secret = acc.password()
    except ConfigError:
        secret = None
    return (acc.model_dump_json(), secret, acc._smtp_password)


class Supervisor:
    """Runs the background services and adapts them when the configuration
    changes in the app: account threads are started, stopped or restarted
    (new password, server, …) without restarting the process."""

    def __init__(self, live: Live, factory, store: RawStore, stop: threading.Event,
                 services: bool = True, backup: bool = False):
        self.live, self.factory, self.store, self.stop = live, factory, store, stop
        self.services, self.backup = services, backup
        self.accounts: dict[str, tuple[tuple, threading.Event, threading.Thread]] = {}
        self.backup_job: tuple[tuple, threading.Event, threading.Thread] | None = None
        self.runner: AnalysisRunner | None = None
        self.threads: list[threading.Thread] = []

    def _spawn(self, target, args, name, kwargs=None) -> threading.Thread:
        t = threading.Thread(target=target, args=args, kwargs=kwargs or {}, name=name, daemon=True)
        t.start()
        return t

    def start(self) -> list[threading.Thread]:
        config = self.live.get()
        if self.services:
            self.threads.append(self._spawn(threads_backfill, (self.factory, self.store, self.stop), "threads"))
            from .dashboard import lists_loop
            self.threads.append(self._spawn(lists_loop, (self.factory, self.store, self.stop), "lists"))
            from .searchindex import loop as search_index_loop
            self.threads.append(self._spawn(search_index_loop, (self.factory, self.store, self.stop), "searchindex"))
            from .bimilogo import refresh_loop as bimi_loop
            self.threads.append(self._spawn(bimi_loop, (self.live, self.factory, self.stop), "bimi"))
            from .netchecks import refresh_loop as checks_loop
            self.threads.append(self._spawn(checks_loop, (self.live, self.factory, self.stop), "netchecks"))
            from .secwatch import loop as secwatch_loop
            self.threads.append(self._spawn(secwatch_loop, (self.live, self.factory, self.stop), "secwatch"))
            self.runner = AnalysisRunner(config, self.factory, self.store)
            self.threads.append(self._spawn(self.runner.run_forever, (self.stop,), "analysis"))
            self.threads.append(self._spawn(outbox_loop, (self.live.get, self.factory, self.store, self.stop),
                                            "outbox"))
            from .contacttrash import loop as trash_loop
            self.threads.append(self._spawn(trash_loop, (self.factory, self.stop), "contact-trash"))
            from .birthdays import loop as birthday_loop
            self.threads.append(self._spawn(birthday_loop, (self.live, self.factory, self.stop), "birthdays"))
            from .drop import loop as drop_loop
            self.threads.append(self._spawn(drop_loop, (self.live, self.factory, self.stop), "shuttle"))
            from .notify import loop as notify_loop
            self.threads.append(self._spawn(notify_loop, (self.live, self.factory, self.stop), "notify"))
        self.apply(config)
        self.threads.append(self._spawn(self._watch, (), "config-watch"))
        return self.threads

    def _watch(self) -> None:
        while not self.stop.wait(RELOAD_SECONDS):
            try:
                if self.live.refresh():
                    self.apply(self.live.get())
            except Exception:
                log.exception("configuration reload failed")
        self.shutdown()

    def apply(self, config: AppConfig) -> None:
        if self.runner is not None:
            self.runner.config = config
        if self.services:
            self._apply_accounts(config)
        if self.backup:
            self._apply_backup(config)

    def _apply_accounts(self, config: AppConfig) -> None:
        wanted = {a.id: a for a in config.accounts if a.enabled}
        for acc_id, (fp, ev, thread) in list(self.accounts.items()):
            acc = wanted.get(acc_id)
            if acc is None or _fingerprint(acc) != fp:
                log.info("[%s] %s – stopping sync", acc_id, "removed/disabled" if acc is None else "changed")
                ev.set()
                thread.join(timeout=90)
                del self.accounts[acc_id]
        for acc_id, acc in wanted.items():
            if acc_id in self.accounts:
                continue
            ev = threading.Event()
            syncer = AccountSyncer(acc, self.factory, self.store, stop=ev, create_account=False)
            thread = self._spawn(account_loop, (acc, syncer, ev), f"acc-{acc_id}")
            self.accounts[acc_id] = (_fingerprint(acc), ev, thread)
        if not config.accounts:
            log.info("no accounts configured – upload mode")

    def _apply_backup(self, config: AppConfig) -> None:
        from . import backup
        bcfg = config.backup
        reason = None
        try:
            if bcfg.enabled and not bcfg.password():
                reason = "Kein Backup-Passwort gesetzt"
            elif bcfg.enabled and not backup.seven_zip():
                reason = "7-Zip (7z) nicht gefunden"
        except (ConfigError, RuntimeError) as exc:
            reason = str(exc)[:300] or type(exc).__name__
        if reason:
            log.error("backup not started: %s", reason)
        usable = bcfg.enabled and reason is None
        if bcfg.enabled:
            try:  # the status page shows why the service is not running
                backup.update_setting(self.factory, backup.STATUS_KEY, not_started=reason)
            except Exception:  # noqa: BLE001 – the status note must never stop the worker
                log.exception("could not store the backup start state")
        fp = (bcfg.model_dump_json(), bcfg._stored_password) if usable else None
        again = getattr(self, "_backup_applied", False)     # not the start of the process: a setting
        self._backup_applied = True                         # changed, a run asked for right after is kept
        if self.backup_job and self.backup_job[0] != fp:
            self.backup_job[1].set()
            self.backup_job[2].join(timeout=60)
            self.backup_job = None
        if usable and self.backup_job is None:
            ev = threading.Event()
            runner = backup.BackupRunner(config, self.factory, self.store, live=self.live.get,
                                         settled=self.live.current)
            thread = self._spawn(backup.serve, (runner, bcfg.run_at, ev), "backup",
                                 {"run_now": bcfg.run_on_start, "keep_request": again})
            self.backup_job = (fp, ev, thread)
            log.info("backup scheduler running (daily at %s)", bcfg.run_at)

    def shutdown(self) -> None:
        for _, ev, _ in self.accounts.values():
            ev.set()
        if self.backup_job:
            self.backup_job[1].set()
        for _, _, thread in list(self.accounts.values()):
            thread.join(timeout=30)
        if self.backup_job:
            self.backup_job[2].join(timeout=30)


def start(live: Live, factory, store: RawStore, stop: threading.Event,
          backup: bool = False) -> list[threading.Thread]:
    """Start the background services (sync per account, threads backfill,
    analysis, outbox; optionally the backup scheduler). Used by the worker
    process and by `mail-analyzer serve`."""
    return Supervisor(live, factory, store, stop, services=True, backup=backup).start()


def run(file_config: AppConfig) -> None:
    engine = make_engine()
    init_db(engine)
    factory = make_session_factory(engine)
    live = Live(file_config, factory)
    store = RawStore(live.get().raw_dir)
    stop = threading.Event()

    def _stop(signum, _frame):
        log.info("signal %s – shutting down", signum)
        stop.set()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    threads = start(live, factory, store, stop)
    stop.wait()
    for t in threads:
        t.join(timeout=30)


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("MA_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    try:
        config = load_config()
    except ConfigError as exc:
        log.error("%s", exc)
        raise SystemExit(2)
    run(config)


if __name__ == "__main__":
    main()
