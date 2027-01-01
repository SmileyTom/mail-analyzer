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

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from ..config import AppConfig
from ..db import session_scope
from .. import tenancy
from ..models import (AiOpinion, AnalysisResult, DecryptedText, SubjectBox, Draft, Event, Folder, Location, Message,
                      MessageAccess, MessageTag, MessageUserState, Tag, utcnow)
from ..parsing import body_text, has_body, raw_headers
from ..storage import RawStore
from .authresults import AuthResultsModule
from .base import AnalysisContext, Module, ModuleResult
from .bimi import BimiModule
from .dkimcheck import ArcModule, DkimModule
from .dmarccheck import DmarcModule
from .dns import DnsClient, RecordingDns
from .e2e import E2eModule
from .indicators import IndicatorsModule
from .received import ReceivedModule
from .spfcheck import SpfModule
from .transport import TransportModule

log = logging.getLogger(__name__)

PIPELINE_VERSION = 9
# e2e before indicators: an invalid signature becomes a finding (traffic light)
REGISTRY: list[Module] = [ReceivedModule(), AuthResultsModule(), DkimModule(), ArcModule(),
                          SpfModule(), DmarcModule(), E2eModule(), IndicatorsModule(), BimiModule(),
                          TransportModule()]
MODULES = {m.name: m for m in REGISTRY}
# Pipeline version in which a module was added or changed. Messages analysed
# with an older version only get these modules re-run (cheap upgrade instead
# of re-verifying DKIM/SPF for the whole archive).
# Version 4 (review 3): one From parser, the provider's result at delivery.
# DKIM and SPF are deliberately not checked again for old mail (rotated keys
# and changed records would turn them into "fail"); DMARC re-uses their results.
# Version 5 (review 4): the HELO never moves the trust boundary, DKIM l= and
# duplicate headers judged on the aligned signature, Unicode look-alikes. SPF
# runs again only to find the connecting IP – the old result is kept when the
# IP is the same (see SpfModule).
# Version 6 (review 5): the connecting IP is the one the receiving server
# logged, never an IP literal the client gave as HELO.
# Version 7 (review 6): no client text in the hop comment (HELO notes, ident)
# yields the IP; a provider hop without a readable IP ends the boundary search.
# Version 8: S/MIME and OpenPGP (e2e), transport security and delivery time per
# route section (transport); indicators take over the warnings of e2e.
# Version 9 (domain review): the provider's result of a bare authserv-id
# (web.de) and behind hops without a domain name (Gmail, iCloud), several
# result headers merged; DNS errors are temperror; a guessed connecting IP is
# marked (SPF keeps its old result when the IP is the same); DMARC records the
# enforced policy and how it passed, np= for subdomains that do not exist.
# DKIM and ARC keep the verification of back then (see DkimModule._reread):
# l= measured on the canonical body, rsa-sha1 no longer counts, a chain dkimpy
# reported as ended is "fail"; BIMI sees t=y as test mode and the policy of a
# subdomain. Route: provider hops below the entry are marked as the sender's,
# webmail over HTTPS counts as TLS; transport says "without recognisable TLS".
# e2e: a compressed signed OpenPGP message is unpacked and no longer taken for
# encrypted; the protected subject goes with its hint.
MODULE_SINCE = {"received": 9, "auth_results": 9, "dkim": 9, "arc": 9, "spf": 9, "dmarc": 9,
                "indicators": 9, "bimi": 9, "e2e": 9, "transport": 9}


def modules_for_upgrade(from_version: int, configured: list[str]) -> list[str]:
    if from_version <= 0:
        return list(configured)
    return [m for m in configured if MODULE_SINCE.get(m, 1) > from_version]


def _json_safe(data):
    return json.loads(json.dumps(data, default=str).replace("\\u0000", ""))


def analyze_raw(raw: bytes, dns_client: DnsClient, modules: list[str], trust_boundary: list[str],
                message_date: datetime | None = None, now: datetime | None = None,
                prior: dict[str, ModuleResult] | None = None, truncated: bool = False,
                previous: dict[str, ModuleResult] | None = None, arrived_at: datetime | None = None,
                peer_keys: list[bytes] | None = None, smime_roots: str | None = None
                ) -> tuple[dict[str, ModuleResult], list[dict]]:
    """Run ``modules``. ``prior`` are stored results of modules that are not
    re-run, so later modules can still use them (e.g. BIMI needs DMARC);
    ``previous`` the stored results of modules that run again (upgrade)."""
    if b"\r\n" not in raw[:4096]:
        # .eml files saved on macOS/Linux often have bare LF; DKIM needs CRLF.
        raw = raw.replace(b"\n", b"\r\n")
    ctx = AnalysisContext(raw=raw, headers=raw_headers(raw), dns=RecordingDns(dns_client),
                          now=now or utcnow(), message_date=_aware(message_date), arrived_at=_aware(arrived_at),
                          trust_boundary=trust_boundary, truncated=truncated, previous=previous or {},
                          peer_keys=list(peer_keys or []), smime_roots=smime_roots or None)
    ctx.results.update(prior or {})
    for module in REGISTRY:
        if module.name not in modules:
            continue
        try:
            res = module.run(ctx)
        except Exception as exc:  # one broken module must not stop the others
            res = ModuleResult("error", f"{type(exc).__name__}: {exc}",
                               {"traceback": traceback.format_exc(limit=5)})
        ctx.results[module.name] = res
    return {k: v for k, v in ctx.results.items() if k in modules}, ctx.dns.log


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def store_results(s: Session, msg: Message, results: dict[str, ModuleResult], dns_log: list[dict],
                  now: datetime, earlier_dns: list[dict] | None = None) -> None:
    """``earlier_dns``: lookups of modules that were not re-run (partial upgrade),
    so the DNS tab keeps showing the complete picture."""
    dns_log = list(earlier_dns or []) + list(dns_log)
    # the new rows replace the stored ones of the same modules: every reader takes the newest
    # (latest_results), older ones would only pile up with every pipeline upgrade (migration 0035)
    s.execute(delete(AnalysisResult).where(AnalysisResult.message_id == msg.id,
                                           AnalysisResult.module.in_([*results, "dns"])))
    for name, res in results.items():
        s.add(AnalysisResult(message_id=msg.id, module=name, module_version=MODULES[name].version,
                             status=res.status, summary=(res.summary or "")[:500],
                             result=_json_safe(res.data), created_at=now))
    s.add(AnalysisResult(message_id=msg.id, module="dns", module_version=1, status="info",
                         summary=f"{len(dns_log)} Abfragen", result={"lookups": _json_safe(dns_log)},
                         created_at=now))
    # only touch the summary columns of modules that actually ran
    for name, attr in (("dkim", "auth_dkim"), ("spf", "auth_spf"), ("dmarc", "auth_dmarc"),
                       ("arc", "auth_arc"), ("indicators", "content_risk")):
        if name in results:
            setattr(msg, attr, results[name].status)
    if "auth_results" in results:
        view = results["auth_results"].data.get("provider") or {}
        msg.auth_dmarc_delivery = view.get("dmarc") if view.get("trusted") else None
    if "dmarc" in results:
        d = results["dmarc"].data
        msg.dmarc_policy = d.get("enforced_policy")
        msg.dmarc_via = d.get("via") if results["dmarc"].status == "pass" else None
    if "dkim" in results:
        domains = results["dkim"].data.get("domains", [])
        msg.dkim_domains = f" {' '.join(domains)} " if domains else None
        if not results["dkim"].data.get("kept"):
            msg.auth_checked_at = now   # the keys of today – an upgrade that keeps DKIM leaves it
    msg.analysis_version = PIPELINE_VERSION
    msg.analyzed_at = now


def latest_results(s: Session, message_id: int) -> dict[str, AnalysisResult]:
    rows = s.scalars(select(AnalysisResult).where(AnalysisResult.message_id == message_id)
                     .order_by(AnalysisResult.id))
    out: dict[str, AnalysisResult] = {}
    for r in rows:
        out[r.module] = r  # later rows overwrite earlier ones
    return out


def sender_keys(s: Session, addr: str | None) -> list[bytes]:
    """OpenPGP keys of the sender from the Web Key Directory (netchecks.py) – they count as
    confirmed. Keys from keys.openpgp.org (also in peer_key) do not: never returned here."""
    from ..models import PeerKey
    addr = (addr or "").strip().lower()
    if not addr or "@" not in addr:
        return []
    return [k for k in s.scalars(select(PeerKey.key_data).where(
        PeerKey.address == addr, PeerKey.status == "ok", PeerKey.source == "wkd").limit(5)) if k]


_WAKE = threading.Event()


def wake() -> None:
    """New mail was stored: the runner looks for work now instead of at its next round
    (a notification waits for the traffic light)."""
    _WAKE.set()


class AnalysisRunner:
    def __init__(self, config: AppConfig, factory: sessionmaker[Session], store: RawStore,
                 dns_client: DnsClient | None = None):
        self.config = config
        self.factory = factory
        self.store = store
        self.dns = dns_client or DnsClient(timeout=config.analysis.dns_timeout)

    def trust_for(self, s: Session, msg: Message) -> list[str]:
        """Trust boundaries of every mailbox the message is in – of all users:
        the results are stored once for everybody, so a re-analysis started by
        a user who only uploaded the mail must not drop the mailbox owner's."""
        with tenancy.system():
            account_ids = s.scalars(select(Folder.account_id).join(Location, Location.folder_id == Folder.id)
                                    .where(Location.message_id == msg.id).distinct()).all()
            accounts = [self.config.account(a) for a in account_ids]
        trust: list[str] = []
        for acc in accounts:
            if acc and acc.trust_boundary:
                trust.extend(p for p in acc.trust_boundary if p not in trust)
        return trust

    def analyze_message(self, message_id: int, full: bool = False) -> None:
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
            configured = self.config.analysis.modules
            modules = configured if full else modules_for_upgrade(msg.analysis_version, configured)
            prior: dict[str, ModuleResult] = {}
            previous: dict[str, ModuleResult] = {}
            earlier_dns: list[dict] = []
            if not full:
                # an upgrade – even one that runs every module keeps what must not be checked
                # again (DKIM with today's keys, SPF for the same IP): the modules get ``previous``
                stored = latest_results(s, msg.id)
                prior = {k: ModuleResult(r.status, r.summary or "", r.result or {})
                         for k, r in stored.items() if k in MODULES and k not in modules}
                previous = {k: ModuleResult(r.status, r.summary or "", r.result or {})
                            for k, r in stored.items() if k in MODULES and k in modules}
                if "dns" in stored and stored["dns"].result:
                    earlier_dns = stored["dns"].result.get("lookups", [])
            # an upload of the headers alone (Outlook "internet headers") is checked like a mail
            # stored with its headers only: DKIM covers the missing body, so it is not checkable
            headers_only = msg.source == "upload" and not has_body(raw)
            results, dns_log = analyze_raw(raw, self.dns, modules, self.trust_for(s, msg), msg.date,
                                           now, prior, truncated=bool(msg.truncated) or headers_only,
                                           previous=previous,
                                           arrived_at=msg.delivered_at or msg.first_seen_at,
                                           peer_keys=sender_keys(s, msg.from_addr),
                                           smime_roots=self.config.checks.smime_roots)
            store_results(s, msg, results, dns_log, now, earlier_dns)
            s.flush()
            from ..contacts import check_message
            check_message(s, msg, config=self.config)   # sender in the address book: learn / compare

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
            self._give_up(message_id)

    def _give_up(self, message_id: int) -> None:
        """Mark a mail whose analysis failed, so that it is not tried forever.

        Never raises: one mail that cannot even be read back from the database must
        not end the analysis of all others (SR8 B8-11)."""
        try:
            with session_scope(self.factory) as s:
                msg = s.get(Message, message_id)
                if msg is not None:
                    s.add(AnalysisResult(message_id=message_id, module="pipeline", status="error",
                                         summary="Analyse fehlgeschlagen, siehe Worker-Log",
                                         created_at=utcnow()))
                    msg.analysis_version = PIPELINE_VERSION
            return
        except Exception:
            log.exception("could not mark message %s as failed", message_id)
        try:        # without loading the row
            with session_scope(self.factory) as s:
                s.execute(update(Message).where(Message.id == message_id)
                          .values(analysis_version=PIPELINE_VERSION))
        except Exception:
            log.exception("could not skip message %s", message_id)

    def cleanup_uploads(self, everything: bool = False) -> int:
        """Remove uploads older than the retention period – or all of them.

        An upload belongs to the user who made it (MessageUserState.uploaded_at).
        Removing it takes away that user's traces; a mail that is also in one of
        the user's mailboxes only loses its upload mark. The content goes when
        no user has it any more. In user context only that user's uploads."""
        from ..settings import upload_retention
        removed = 0
        with session_scope(self.factory) as s:
            stmt = select(MessageUserState.owner_id, MessageUserState.message_id).where(
                MessageUserState.uploaded_at.is_not(None))
            if not everything:
                days = upload_retention(s, self.config)
                if days <= 0:
                    return 0
                stmt = stmt.where(MessageUserState.uploaded_at < utcnow() - timedelta(days=days))
            uploads = s.execute(stmt).all()
        for owner, mid in uploads:
            with tenancy.as_user(owner), session_scope(self.factory) as s:
                if s.scalar(select(Location.id).where(Location.message_id == mid).limit(1)):
                    # also in (or archived from) one of the user's mailboxes: keep it there
                    s.execute(update(MessageUserState).where(
                        MessageUserState.owner_id == owner, MessageUserState.message_id == mid)
                        .values(uploaded_at=None, upload_name=None))
                    continue
                own_tags = select(Tag.id).where(Tag.owner_id == owner)
                s.execute(delete(MessageTag).where(MessageTag.message_id == mid, MessageTag.tag_id.in_(own_tags)))
                s.execute(delete(Event).where(Event.message_id == mid, Event.account_id.is_(None),
                                              Event.owner_id == owner))
                for model in (MessageUserState, AiOpinion, MessageAccess, DecryptedText, SubjectBox):
                    s.execute(delete(model).where(model.message_id == mid, model.owner_id == owner))
            removed += 1
            with tenancy.system(), session_scope(self.factory) as s:
                if s.scalar(select(MessageAccess.owner_id).where(MessageAccess.message_id == mid).limit(1)):
                    continue                            # another user still has the mail
                msg = s.get(Message, mid)
                if msg is None:
                    continue
                # nobody has it any more: remove the content with everything attached to it
                for model in (AnalysisResult, Event, MessageTag, MessageUserState, AiOpinion, Location,
                              DecryptedText, SubjectBox):
                    s.execute(delete(model).where(model.message_id == mid))
                s.execute(update(Draft).where(Draft.ref_message_id == mid).values(ref_message_id=None))
                sha = msg.sha256
                s.delete(msg)
                s.flush()
                gone = not s.scalar(select(Message.id).where(Message.sha256 == sha))
            if gone:
                self.store.path(sha).unlink(missing_ok=True)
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
                try:
                    ids = self.pending()
                except Exception:               # database away: wait, then try again
                    log.exception("analysis: reading the queue failed")
                    ids = []
                if not ids:
                    for _ in range(10):         # up to 10 s, less when new mail came in (wake())
                        if stop.is_set() or _WAKE.is_set():
                            break
                        _WAKE.wait(1)
                    _WAKE.clear()
                    continue
                try:
                    list(pool.map(self._safe, ids))
                except Exception:               # _safe does not raise; this thread must not end
                    log.exception("analysis round failed")
                    stop.wait(5)
