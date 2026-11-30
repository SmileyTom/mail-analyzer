"""Background worker: one thread per configured account.

Each thread keeps one IMAP connection, runs a full read-only sync, then
waits for changes via IDLE on INBOX (or plain sleeping if the server does
not support IDLE) until the next sync is due.
"""

from __future__ import annotations

import logging
import os
import signal
import ssl
import threading

from imapclient import IMAPClient
from imapclient.exceptions import LoginError

from .threads import backfill as threads_backfill
from .config import AccountConfig, AppConfig, ConfigError, load_config
from .db import init_db, make_engine, make_session_factory
from .analysis import AnalysisRunner
from .storage import RawStore
from .sync import AccountSyncer
from .worker_control import take_retry_request

log = logging.getLogger("mailanalyzer.worker")

IDLE_CHECK_SECONDS = 30
RETRY_POLL_SECONDS = 10
MAX_BACKOFF = 600


def connect(cfg: AccountConfig) -> IMAPClient:
    context = ssl.create_default_context()
    if not cfg.tls_verify:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    client = IMAPClient(cfg.host, port=cfg.port, ssl=cfg.tls == "implicit", ssl_context=context,
                        timeout=cfg.timeout)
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


def wait_for_changes(client: IMAPClient, cfg: AccountConfig, stop: threading.Event) -> None:
    caps = {c.upper() for c in client.capabilities()}
    if b"IDLE" not in caps:
        stop.wait(cfg.sync_interval)
        return
    client.select_folder("INBOX", readonly=True)  # EXAMINE – IDLE works read-only too
    client.idle()
    try:
        remaining = cfg.sync_interval
        while remaining > 0 and not stop.is_set():
            step = min(IDLE_CHECK_SECONDS, remaining)
            responses = client.idle_check(timeout=step)
            remaining -= step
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
    except Exception:
        log.exception("could not record account error")


OUTBOX_POLL_SECONDS = 2


def outbox_loop(config: AppConfig, factory, store: RawStore, stop: threading.Event) -> None:
    """Send queued mails once their undo period is over (see outbox.py)."""
    from .actions import ImapPool
    from .outbox import Outbox
    box = Outbox(config, factory, store, ImapPool(connect))
    n = box.recover()
    if n:
        log.warning("outbox: %s mail(s) were being sent when the worker stopped – marked 'uncertain'", n)
    last_cleanup = 0.0
    import time as _time
    while not stop.wait(OUTBOX_POLL_SECONDS):
        try:
            box.run_due()
            if _time.monotonic() - last_cleanup > 3600:
                box.cleanup_drafts()
                last_cleanup = _time.monotonic()
        except Exception:
            log.exception("outbox loop failed")


def start(config: AppConfig, factory, store: RawStore, stop: threading.Event) -> list[threading.Thread]:
    """Start the background threads (sync per account, threads backfill,
    analysis, outbox). Used by the worker process and by `mail-analyzer serve`."""
    threads = []

    def spawn(target, args, name):
        t = threading.Thread(target=target, args=args, name=name, daemon=True)
        t.start()
        threads.append(t)

    for acc in config.accounts:
        if not acc.enabled:
            continue
        spawn(account_loop, (acc, AccountSyncer(acc, factory, store), stop), f"acc-{acc.id}")
    if not config.accounts:
        log.info("no accounts configured – upload mode")
    elif not threads:
        log.warning("no enabled accounts configured")
    spawn(threads_backfill, (factory, store, stop), "threads")
    runner = AnalysisRunner(config, factory, store)
    spawn(runner.run_forever, (stop,), "analysis")
    if config.sending_accounts:
        spawn(outbox_loop, (config, factory, store, stop), "outbox")
    return threads


def run(config: AppConfig) -> None:
    engine = make_engine()
    init_db(engine)
    factory = make_session_factory(engine)
    store = RawStore(config.raw_dir)
    stop = threading.Event()

    def _stop(signum, _frame):
        log.info("signal %s – shutting down", signum)
        stop.set()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    threads = start(config, factory, store, stop)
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
