"""Background care for the sign-in protection (worker): the geo data (monthly)
and the Tor list (daily), removing old sign-in events, the worker's sign of life and the checks for
attacks and the health of the installation (health.py).
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from . import geoip, health, loginlog

log = logging.getLogger(__name__)

EVERY_SECONDS = 300
CLEANUP_SECONDS = 6 * 3600

_last_cleanup = [0.0]


def run_once(config, factory, now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    with factory() as s:
        protection = loginlog.load_protection(s)
    try:
        geoip.refresh(config.data_dir, factory, now=now, enabled=protection.geo)
    except Exception:                                   # noqa: BLE001 – the next round tries again
        log.exception("geo data refresh failed")
    try:
        health.beat(factory, now)
        health.worker_checks(config, factory, now)
    except Exception:                                   # noqa: BLE001
        log.exception("health checks failed")
    if time.monotonic() - _last_cleanup[0] > CLEANUP_SECONDS:
        _last_cleanup[0] = time.monotonic()
        with factory() as s:
            n = loginlog.cleanup(s, protection.retention_days, now)
            s.commit()
        if n:
            log.info("removed %s old sign-in events", n)


def loop(live, factory, stop) -> None:
    """Every five minutes – cheap when nothing is due."""
    while True:
        try:
            run_once(live.get(), factory)
        except Exception:                               # noqa: BLE001
            log.exception("sign-in protection care failed")
        if stop.wait(EVERY_SECONDS):
            return
