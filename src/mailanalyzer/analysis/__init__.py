"""Analysis pipeline.

``REGISTRY`` defines the modules and their order. ``PIPELINE_VERSION`` is
bumped whenever results should be recomputed for all messages (the
background runner picks up every message with a lower version).
"""

from __future__ import annotations

import json
import logging
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from ..config import AppConfig
from ..db import session_scope
from ..models import AnalysisResult, Event, Folder, Location, Message, utcnow
from ..parsing import body_text, raw_headers
from ..storage import RawStore
from .authresults import AuthResultsModule
from .base import AnalysisContext, Module, ModuleResult
from .dkimcheck import ArcModule, DkimModule
from .dmarccheck import DmarcModule
from .dns import DnsClient, RecordingDns
from .received import ReceivedModule
from .spfcheck import SpfModule

log = logging.getLogger(__name__)

PIPELINE_VERSION = 1
REGISTRY: list[Module] = [ReceivedModule(), AuthResultsModule(), DkimModule(), ArcModule(),
                          SpfModule(), DmarcModule()]
MODULES = {m.name: m for m in REGISTRY}


def _json_safe(data):
    return json.loads(json.dumps(data, default=str).replace("\\u0000", ""))


def analyze_raw(raw: bytes, dns_client: DnsClient, modules: list[str], trust_boundary: list[str],
                message_date: datetime | None = None, now: datetime | None = None
                ) -> tuple[dict[str, ModuleResult], list[dict]]:
    if b"\r\n" not in raw[:4096]:
        # .eml files saved on macOS/Linux often have bare LF; DKIM needs CRLF.
        raw = raw.replace(b"\n", b"\r\n")
    ctx = AnalysisContext(raw=raw, headers=raw_headers(raw), dns=RecordingDns(dns_client),
                          now=now or utcnow(), message_date=_aware(message_date),
                          trust_boundary=trust_boundary)
    for module in REGISTRY:
        if module.name not in modules:
            continue
        try:
            res = module.run(ctx)
        except Exception as exc:  # one broken module must not stop the others
            res = ModuleResult("error", f"{type(exc).__name__}: {exc}",
                               {"traceback": traceback.format_exc(limit=5)})
        ctx.results[module.name] = res
    return ctx.results, ctx.dns.log


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def store_results(s: Session, msg: Message, results: dict[str, ModuleResult], dns_log: list[dict],
                  now: datetime) -> None:
    for name, res in results.items():
        s.add(AnalysisResult(message_id=msg.id, module=name, module_version=MODULES[name].version,
                             status=res.status, summary=(res.summary or "")[:500],
                             result=_json_safe(res.data), created_at=now))
    s.add(AnalysisResult(message_id=msg.id, module="dns", module_version=1, status="info",
                         summary=f"{len(dns_log)} Abfragen", result={"lookups": _json_safe(dns_log)},
                         created_at=now))
    get = lambda n: results[n].status if n in results else None  # noqa: E731
    msg.auth_dkim, msg.auth_spf, msg.auth_dmarc, msg.auth_arc = get("dkim"), get("spf"), get("dmarc"), get("arc")
    domains = results["dkim"].data.get("domains", []) if "dkim" in results else []
    msg.dkim_domains = f" {' '.join(domains)} " if domains else None
    msg.analysis_version = PIPELINE_VERSION
    msg.analyzed_at = now


def latest_results(s: Session, message_id: int) -> dict[str, AnalysisResult]:
    rows = s.scalars(select(AnalysisResult).where(AnalysisResult.message_id == message_id)
                     .order_by(AnalysisResult.id))
    out: dict[str, AnalysisResult] = {}
    for r in rows:
        out[r.module] = r  # later rows overwrite earlier ones
    return out


class AnalysisRunner:
    def __init__(self, config: AppConfig, factory: sessionmaker[Session], store: RawStore,
                 dns_client: DnsClient | None = None):
        self.config = config
        self.factory = factory
        self.store = store
        self.dns = dns_client or DnsClient(timeout=config.analysis.dns_timeout)

    def trust_for(self, s: Session, msg: Message) -> list[str]:
        account_ids = s.scalars(select(Folder.account_id).join(Location, Location.folder_id == Folder.id)
                                .where(Location.message_id == msg.id).distinct()).all()
        trust: list[str] = []
        for acc_id in account_ids:
            acc = self.config.account(acc_id)
            if acc and acc.trust_boundary:
                trust.extend(p for p in acc.trust_boundary if p not in trust)
        return trust

    def analyze_message(self, message_id: int) -> None:
        with session_scope(self.factory) as s:
            msg = s.get(Message, message_id)
            if msg is None:
                return
            now = utcnow()
            try:
                raw = self.store.get(msg.sha256)
            except FileNotFoundError:
                s.add(AnalysisResult(message_id=msg.id, module="pipeline", status="error",
                                     summary="Rohdatei fehlt im Archiv", created_at=now))
                msg.analysis_version = PIPELINE_VERSION
                return
            if msg.body_text is None:
                msg.body_text = body_text(raw)
            results, dns_log = analyze_raw(raw, self.dns, self.config.analysis.modules,
                                           self.trust_for(s, msg), msg.date, now)
            store_results(s, msg, results, dns_log, now)

    def pending(self, limit: int = 50) -> list[int]:
        with self.factory() as s:
            return list(s.scalars(select(Message.id)
                                  .where(Message.analysis_version < PIPELINE_VERSION)
                                  .order_by(Message.id.desc()).limit(limit)))

    def _safe(self, message_id: int) -> None:
        try:
            self.analyze_message(message_id)
        except Exception:
            log.exception("analysis of message %s failed", message_id)
            with session_scope(self.factory) as s:
                msg = s.get(Message, message_id)
                if msg is not None:  # don't retry forever
                    s.add(AnalysisResult(message_id=message_id, module="pipeline", status="error",
                                         summary="Analyse fehlgeschlagen, siehe Worker-Log",
                                         created_at=utcnow()))
                    msg.analysis_version = PIPELINE_VERSION

    def cleanup_uploads(self) -> int:
        days = self.config.upload.retention_days
        if days <= 0:
            return 0
        cutoff = utcnow() - timedelta(days=days)
        removed = 0
        with session_scope(self.factory) as s:
            old = s.scalars(select(Message).where(Message.source == "upload",
                                                  Message.first_seen_at < cutoff)).all()
            for msg in old:
                if s.scalar(select(Location.id).where(Location.message_id == msg.id).limit(1)):
                    msg.source = "imap"  # also arrived via IMAP meanwhile – keep it
                    continue
                s.execute(delete(AnalysisResult).where(AnalysisResult.message_id == msg.id))
                s.execute(delete(Event).where(Event.message_id == msg.id))
                sha = msg.sha256
                s.delete(msg)
                s.flush()
                if not s.scalar(select(Message.id).where(Message.sha256 == sha)):
                    self.store.path(sha).unlink(missing_ok=True)
                removed += 1
        return removed

    def run_forever(self, stop: threading.Event) -> None:
        if not self.config.analysis.enabled:
            return
        log.info("analysis runner started (%s workers)", self.config.analysis.workers)
        last_cleanup = datetime.min.replace(tzinfo=timezone.utc)
        with ThreadPoolExecutor(max_workers=self.config.analysis.workers,
                                thread_name_prefix="analysis") as pool:
            while not stop.is_set():
                if utcnow() - last_cleanup > timedelta(hours=1):
                    try:
                        n = self.cleanup_uploads()
                        if n:
                            log.info("removed %s expired uploads", n)
                    except Exception:
                        log.exception("upload cleanup failed")
                    last_cleanup = utcnow()
                ids = self.pending()
                if not ids:
                    stop.wait(10)
                    continue
                list(pool.map(self._safe, ids))
