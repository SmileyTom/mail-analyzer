"""`mail-analyzer` command line.

    mail-analyzer serve                 web UI + background services in one process
    mail-analyzer serve --role web      only the web UI      (split setup, see docker-compose.yml)
    mail-analyzer serve --role worker   only sync/analysis/outbox
    mail-analyzer serve --role backup   only the backup scheduler

The single-process mode is what the ready-made image runs by default: one app
container next to Postgres, nothing else to configure.
"""

from __future__ import annotations

import argparse
import logging
import os
import threading

log = logging.getLogger("mailanalyzer.serve")


def _logging() -> None:
    logging.basicConfig(level=os.environ.get("MA_LOG_LEVEL", "INFO").upper(),
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")


def _backup_thread(config, factory, store, stop: threading.Event) -> threading.Thread | None:
    """Backup scheduler as a thread – only if enabled and usable. A broken
    backup setup must not take the rest of the app down."""
    from . import backup
    from .config import ConfigError
    if not config.backup.enabled:
        return None
    try:
        config.backup.password()
        backup.seven_zip()
    except (ConfigError, RuntimeError) as exc:
        log.error("backup not started: %s", exc)
        return None
    runner = backup.BackupRunner(config, factory, store)
    t = threading.Thread(target=backup.serve, name="backup", daemon=True,
                         args=(runner, config.backup.run_at, stop),
                         kwargs={"run_now": config.backup.run_on_start})
    t.start()
    return t


def serve(role: str, host: str, port: int) -> None:
    from .config import ConfigError, load_config
    _logging()
    if role == "worker":
        from .worker import main as worker_main
        return worker_main()
    if role == "backup":
        from .backup import main as backup_main
        return backup_main()

    import uvicorn
    try:
        config = load_config()
    except ConfigError as exc:
        log.error("%s", exc)
        raise SystemExit(2)
    threads: list[threading.Thread] = []
    stop = threading.Event()
    if role == "all":
        from .db import init_db, make_engine, make_session_factory
        from .storage import RawStore
        from .worker import start
        engine = make_engine()
        init_db(engine)
        factory = make_session_factory(engine)
        store = RawStore(config.raw_dir)
        threads = start(config, factory, store, stop)
        t = _backup_thread(config, factory, store, stop)
        if t:
            threads.append(t)
        log.info("background services started (%s threads)", len(threads))
    from .web.app import app
    app.state.config = config
    # Behind a reverse proxy the client address comes from X-Forwarded-For.
    # MA_FORWARDED_ALLOW_IPS narrows which proxies are trusted (default: any,
    # the port is only published on 127.0.0.1).
    uvicorn.run(app, host=host, port=port, proxy_headers=True,
                forwarded_allow_ips=os.environ.get("MA_FORWARDED_ALLOW_IPS", "*"),
                log_level=os.environ.get("MA_LOG_LEVEL", "info").lower())
    stop.set()  # uvicorn returned: SIGTERM/SIGINT
    for t in threads:
        t.join(timeout=30)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="mail-analyzer")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("serve", help="start the app")
    p.add_argument("--role", choices=["all", "web", "worker", "backup"],
                   default=os.environ.get("MA_ROLE", "all"))
    p.add_argument("--host", default=os.environ.get("MA_HOST", "0.0.0.0"))
    p.add_argument("--port", type=int, default=int(os.environ.get("MA_PORT_INTERNAL", "8080")))
    args = parser.parse_args(argv)
    if args.command == "serve":
        serve(args.role, args.host, args.port)


if __name__ == "__main__":
    main()
