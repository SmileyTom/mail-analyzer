"""Statistics dashboard: security situation, authentication, mailbox overview.

Everything is derived from what the analysis already stored – no new network
lookups. Results are cached for a few minutes per filter combination because
the per-message analysis results (DKIM keys, route) can be many rows.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.parser import BytesHeaderParser
from email.policy import compat32
from statistics import median

from sqlalchemy import case, exists, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from .analysis.dmarccheck import org_domain
from . import tenancy
from .db import session_scope
from .models import AnalysisResult, Folder, Location, Message
from .storage import RawStore
from .verdict import _plain, claimed_brand

log = logging.getLogger("mailanalyzer.dashboard")

CACHE_SECONDS = 600
# key: (user, days, account) – every user gets their own figures; least recently used goes first
_cache: OrderedDict[tuple, tuple[float, "Dashboard"]] = OrderedDict()
CACHE_SIZE = 50
_cache_lock = threading.Lock()

WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
DELAY_BUCKETS = [(10, "< 10 s"), (60, "< 1 min"), (300, "< 5 min"), (3600, "< 1 h"), (None, "≥ 1 h")]
KEY_BUCKETS = ["RSA < 1024", "RSA 1024", "RSA 2048", "RSA ≥ 3072", "Ed25519", "unbekannt"]
POLICIES = ["reject", "quarantine", "none", "kein DMARC", "nicht prüfbar"]


@dataclass
class Dashboard:
    total: int = 0
    analyzed: int = 0
    days: int = 90
    # 1. security situation
    lights_by_month: list[tuple[str, Counter]] = field(default_factory=list)
    lights: Counter = field(default_factory=Counter)
    tricks: list[tuple[str, int, str]] = field(default_factory=list)     # text, messages, search query
    brands: list[tuple[str, int, list[str]]] = field(default_factory=list)  # brand, count, sender domains
    # 2. authentication
    auth_by_month: list[tuple[str, dict]] = field(default_factory=list)  # month → {dmarc,dkim,spf: pct}
    policies: Counter = field(default_factory=Counter)                   # per sender domain
    policy_messages: Counter = field(default_factory=Counter)            # per message
    weak_policy_domains: list[tuple[str, int]] = field(default_factory=list)
    keys: Counter = field(default_factory=Counter)                       # per (d, s) key
    weak_keys: list[tuple[str, str]] = field(default_factory=list)       # (d, bucket)
    tls: Counter = field(default_factory=Counter)                        # all / partly / none / unknown
    tls_versions: Counter = field(default_factory=Counter)
    # 3. mailbox overview
    heatmap: list[list[int]] = field(default_factory=lambda: [[0] * 24 for _ in range(7)])
    heat_peak: int = 0
    delay_buckets: Counter = field(default_factory=Counter)
    delay_median: float | None = None
    delay_p90: float | None = None
    top_senders: list[tuple[str, int, int]] = field(default_factory=list)   # domain, mails, newsletters
    newsletter_share: float | None = None
    storage: list[dict] = field(default_factory=list)
    generated_at: datetime | None = None
    # end-to-end encryption (per mail) and transport security (per sender domain)
    e2e: Counter = field(default_factory=Counter)
    domain_security: Counter = field(default_factory=Counter)
    domains_checked: int = 0


def _aware(d: datetime | None) -> datetime | None:
    if d is not None and d.tzinfo is None:
        return d.replace(tzinfo=timezone.utc)
    return d


def _light(auth_dmarc, risk, analysis_version, from_name, from_addr, auth_dmarc_delivery=None,
           contact_check=None, ai_verdict=None, lookalike: bool = False, known_orgs=None, **more) -> str:
    """The list's traffic light for one row – the same rule as the lists, MCP
    and the report (SR5 B5-06: the statistics had a copy of their own).
    ``more``: dmarc_via, source and the times for "checked long after delivery"."""
    from types import SimpleNamespace

    from .verdict import level_for_list
    row = {"dmarc_via": None, "source": None, "delivered_at": None, "first_seen_at": None,
           "auth_checked_at": None, "analyzed_at": None, **more}
    return level_for_list(SimpleNamespace(
        auth_dmarc=auth_dmarc, content_risk=risk, analysis_version=analysis_version, from_name=from_name,
        from_addr=from_addr, auth_dmarc_delivery=auth_dmarc_delivery, contact_check=contact_check,
        ai_verdict=ai_verdict, **row), True, lookalike, known_orgs)


def _tls_version(value: str) -> str:
    v = value.upper().replace("_", ".").replace("V", "")
    m = re.search(r"TLS\s*1\.?([0-3])", v)
    if m:
        return f"TLS 1.{m.group(1)}"
    if "SSL" in v:
        return "SSL"
    return "TLS (Version unbekannt)"


def _key_bucket(key: dict | None) -> str:
    if not key:
        return "unbekannt"
    if key.get("k") == "ed25519":
        return "Ed25519"
    bits = key.get("bits")
    if not bits:
        return "unbekannt"
    if bits < 1024:
        return "RSA < 1024"
    if bits < 2048:
        return "RSA 1024"
    if bits < 3072:
        return "RSA 2048"
    return "RSA ≥ 3072"


# only the parts of the stored results the dashboard needs (less JSON to decode)
FIELDS = {"indicators": ("findings",), "dmarc": ("from_domain", "org_domain", "effective_policy", "p"),
          "dkim": ("signatures",), "received": ("hops", "total_seconds"),
          "e2e": ("encrypted", "signed", "signature")}
CHUNK = 2000


def _latest(s: Session, module: str, ids: list[int]) -> dict[int, tuple]:
    """Newest result of ``module`` per message: {id: (status, {field: value})}."""
    cols = [AnalysisResult.result[f_] for f_ in FIELDS[module]]
    out: dict[int, tuple] = {}
    for i in range(0, len(ids), CHUNK):
        stmt = (select(AnalysisResult.message_id, AnalysisResult.status, *cols)
                .where(AnalysisResult.module == module, AnalysisResult.message_id.in_(ids[i:i + CHUNK]))
                .order_by(AnalysisResult.id))
        rows = s.execute(stmt)
        for mid, status, *values in rows:
            out[mid] = (status, dict(zip(FIELDS[module], values)))   # later rows win
    return out


def build(s: Session, days: int = 90, account: str = "", now: datetime | None = None) -> Dashboard:
    now = now or datetime.now(timezone.utc)
    d = Dashboard(days=days, generated_at=now)
    # mails dated in the future (broken Date header, e.g. year 2106) would add bogus months
    # the user's own sent copies were not delivered to them – no received mail (SR7 C8)
    base = select(Message.id).where(Message.source != "upload", Message.own_sent.is_(False),
                                    or_(Message.date.is_(None), Message.date <= now + timedelta(days=2)))
    if days > 0:
        base = base.where(Message.date >= now - timedelta(days=days))
    if account:
        base = base.where(exists(select(Location.id).join(Folder, Location.folder_id == Folder.id)
                                 .where(Location.message_id == Message.id, Folder.account_id == account)))
    ids_stmt = base

    lights_month: dict[str, Counter] = defaultdict(Counter)
    auth_month: dict[str, Counter] = defaultdict(Counter)
    brand_count: Counter = Counter()
    brand_domains: dict[str, Counter] = defaultdict(Counter)
    sender_count: Counter = Counter()
    sender_lists: Counter = Counter()
    lists = known_lists = 0
    rows = s.execute(select(Message.id, Message.date, Message.from_name, Message.from_addr, Message.auth_dkim,
                            Message.auth_spf, Message.auth_dmarc, Message.content_risk,
                            Message.analysis_version, Message.is_list, Message.auth_dmarc_delivery,
                            Message.contact_check, Message.ai_verdict, Message.dmarc_via, Message.source,
                            Message.delivered_at, Message.first_seen_at, Message.auth_checked_at,
                            Message.analyzed_at)
                     .where(Message.id.in_(ids_stmt)).execution_options(yield_per=5000))
    local_tz = datetime.now().astimezone().tzinfo
    ids: list[int] = []
    risky: list[int] = []   # current indicator status warn/high – only these have findings
    from .compose import known_domains, lookalikes
    known = known_domains(s)
    maybe_alike: dict[str, bool] = {}
    alike_rows: list[tuple[int, str, str, str | None]] = []
    for (mid, date, name, addr, dk, sp, dm, risk, av, is_list, dm_delivery, cc, ai,
         via, source, delivered, first_seen, checked, analyzed) in rows:
        ids.append(mid)
        if risk in ("warn", "high"):
            risky.append(mid)
        d.total += 1
        light = _light(dm, risk, av, name, addr, dm_delivery, cc, ai, dmarc_via=via, source=source,
                       delivered_at=delivered, first_seen_at=first_seen, auth_checked_at=checked,
                       analyzed_at=analyzed, known_orgs=known)
        d.lights[light] += 1
        date = _aware(date)
        month = date.strftime("%Y-%m") if date else None
        if month:
            lights_month[month][light] += 1
        dom = (addr or "").rpartition("@")[2].strip(">").lower()
        if known and dom and light != "red":
            aorg = org_domain(dom)
            if aorg not in maybe_alike:
                maybe_alike[aorg] = bool(lookalikes(dom, known - {aorg}))
            if maybe_alike[aorg]:
                alike_rows.append((mid, addr, light, month))
        if dm is not None:
            d.analyzed += 1
            if month:
                c = auth_month[month]
                c["n"] += 1
                c["dmarc"] += dm == "pass"
                c["dkim"] += dk == "pass"
                c["spf"] += sp == "pass"
        brand = claimed_brand(name, addr, dm == "pass")
        dom = (addr or "").rpartition("@")[2].lower().strip(">. ")
        if brand:
            brand_count[brand] += 1
            brand_domains[brand][dom] += 1
        if dom:
            org = org_domain(dom)
            sender_count[org] += 1
            if is_list:
                sender_lists[org] += 1
        if is_list is not None:
            known_lists += 1
            lists += bool(is_list)
        if date:
            loc = date.astimezone(local_tz)
            d.heatmap[loc.weekday()][loc.hour] += 1

    # look-alike senders: asked of the database only for the few rows whose domain
    # looks like a known one, after the scan (SR5 B5-06)
    if alike_rows:
        from types import SimpleNamespace

        from .verdict import SenderFacts, lookalike_sender
        facts = SenderFacts(s, {addr for _, addr, _, _ in alike_rows}, known)
        for mid, addr, light, month in alike_rows:
            if lookalike_sender(s, SimpleNamespace(id=mid, from_addr=addr), facts):
                d.lights[light] -= 1
                d.lights["red"] += 1
                if month:
                    lights_month[month][light] -= 1
                    lights_month[month]["red"] += 1
    d.lights_by_month = sorted(lights_month.items())[-12:]
    d.auth_by_month = [(m, {k: (100.0 * c[k] / c["n"] if c["n"] else 0.0) for k in ("dmarc", "dkim", "spf")}
                        | {"n": c["n"]}) for m, c in sorted(auth_month.items())[-12:]]
    d.heat_peak = max((v for row in d.heatmap for v in row), default=0)
    d.brands = [(b, n, [x for x, _ in brand_domains[b].most_common(3)]) for b, n in brand_count.most_common(10)]
    d.top_senders = [(org, n, sender_lists[org]) for org, n in sender_count.most_common(10)]
    d.newsletter_share = 100.0 * lists / known_lists if known_lists else None

    # tricks: indicator findings (one count per message and finding)
    tricks: Counter = Counter()
    for _mid, (status, result) in _latest(s, "indicators", risky).items():
        if status not in ("warn", "high") or not isinstance(result, dict):
            continue
        seen = set()
        for f in result.get("findings") or []:
            if f.get("level") in ("high", "warn") and f.get("title") not in seen:
                seen.add(f.get("title"))
                tricks[(f.get("title"), f.get("level"))] += 1
    d.tricks = [(_plain(title, level), n, level) for (title, level), n in tricks.most_common(10)]

    # DMARC policy of the sender domains
    per_domain: dict[str, str] = {}
    for _mid, (status, result) in _latest(s, "dmarc", ids).items():
        if not isinstance(result, dict) or not result.get("from_domain"):
            continue
        if status in ("temperror", "permerror") and not result.get("effective_policy"):
            pol = "nicht prüfbar"     # a DNS error or several records – no statement on the domain (K04)
        else:
            pol = "kein DMARC" if status == "none" else (result.get("effective_policy") or result.get("p") or "none")
        pol = pol if pol in POLICIES else "none"
        d.policy_messages[pol] += 1
        per_domain[result.get("org_domain") or org_domain(result["from_domain"])] = pol
    d.policies = Counter(per_domain.values())
    weak = Counter()
    for org, pol in per_domain.items():
        if pol in ("none", "kein DMARC"):
            weak[org] = sender_count.get(org, 0)
    d.weak_policy_domains = weak.most_common(8)

    # DKIM keys (per signing key d/s)
    seen_keys: dict[tuple[str, str], str] = {}
    for _mid, (_status, result) in _latest(s, "dkim", ids).items():
        for sig in (result or {}).get("signatures") or []:
            if sig.get("d") and sig.get("s"):
                seen_keys[(sig["d"].lower(), sig["s"])] = _key_bucket(sig.get("key"))
    d.keys = Counter(seen_keys.values())
    weak_doms = {dd: b for (dd, _s), b in seen_keys.items() if b in ("RSA < 1024", "RSA 1024")}
    d.weak_keys = sorted(weak_doms.items())[:12]

    # route: TLS and delivery time
    delays: list[float] = []
    for _mid, (_status, result) in _latest(s, "received", ids).items():
        if not isinstance(result, dict):
            continue
        hops = [h for h in result.get("hops") or [] if h.get("from_ip") and h.get("public_ip")]
        if not hops:
            d.tls["unknown"] += 1
        else:
            with_tls = [h for h in hops if h.get("tls")]
            d.tls["all" if len(with_tls) == len(hops) else "partly" if with_tls else "none"] += 1
            for h in with_tls:
                d.tls_versions[_tls_version(h["tls"])] += 1
        total = result.get("total_seconds")
        if isinstance(total, (int, float)) and 0 <= total < 7 * 86400:
            delays.append(float(total))
    if delays:
        delays.sort()
        d.delay_median = median(delays)
        d.delay_p90 = delays[min(len(delays) - 1, int(len(delays) * 0.9))]
        for v in delays:
            label = next(lbl for limit, lbl in DELAY_BUCKETS if limit is None or v < limit)
            d.delay_buckets[label] += 1

    _crypto_stats(s, d, ids, ids_stmt)

    # storage per account (all time, not filtered by period)
    accounts = s.execute(
        select(Folder.account_id, func.count(func.distinct(Message.id)))
        .join(Location, Location.folder_id == Folder.id).join(Message, Message.id == Location.message_id)
        .group_by(Folder.account_id)).all()
    for acc_id, count in accounts:
        sub = (select(Message.id, Message.size, Message.has_attachments)
               .join(Location, Location.message_id == Message.id).join(Folder, Folder.id == Location.folder_id)
               .where(Folder.account_id == acc_id).distinct().subquery())
        has_att = case((sub.c.has_attachments.is_(True), 1), else_=0)
        size, att, att_size = s.execute(select(
            func.coalesce(func.sum(sub.c.size), 0),
            func.coalesce(func.sum(has_att), 0),
            func.coalesce(func.sum(has_att * sub.c.size), 0))).one()
        d.storage.append({"account": acc_id, "messages": count, "bytes": int(size or 0),
                          "with_attachments": int(att or 0), "attachment_bytes": int(att_size or 0)})
    from .search import uploaded_by_me
    uploads = s.execute(select(func.count(), func.coalesce(func.sum(Message.size), 0))
                        .where(uploaded_by_me())).one()
    if uploads[0]:
        d.storage.append({"account": None, "messages": uploads[0], "bytes": int(uploads[1] or 0),
                          "with_attachments": None, "attachment_bytes": None})
    d.storage.sort(key=lambda r: -r["bytes"])
    return d


E2E_LABELS = {"encrypted": "verschlüsselt", "signed_valid": "signiert, Signatur gültig",
              "signed_other": "signiert, nicht bestätigt", "signed_invalid": "Signatur ungültig",
              "plain": "weder noch"}
DOMAIN_LABELS = {"mta_sts_enforce": "MTA-STS erzwungen", "mta_sts_testing": "MTA-STS im Testbetrieb",
                 "dane": "DANE (DNSSEC-bestätigt)", "tls_rpt": "TLS-Berichte (TLS-RPT)",
                 "none": "nichts davon"}


def _crypto_stats(s: Session, d: Dashboard, ids: list[int], ids_stmt) -> None:
    from .models import DomainTransport
    for _mid, (_status, r) in _latest(s, "e2e", ids).items():
        r = r if isinstance(r, dict) else {}
        sig = r.get("signature") if isinstance(r.get("signature"), dict) else {}
        if r.get("encrypted"):
            d.e2e["encrypted"] += 1
        if r.get("signed"):
            st = sig.get("status")
            d.e2e["signed_valid" if st == "valid" else "signed_invalid" if st == "invalid" else "signed_other"] += 1
        if not r.get("encrypted") and not r.get("signed"):
            d.e2e["plain"] += 1
    doms = {(a or "").rpartition("@")[2].strip(">").lower()
            for (a,) in s.execute(select(Message.from_addr).where(Message.id.in_(ids_stmt)).distinct())}
    doms.discard("")
    rows = []
    doms_list = sorted(doms)
    for i in range(0, len(doms_list), CHUNK):
        rows += s.execute(select(DomainTransport.mta_sts, DomainTransport.dane, DomainTransport.tls_rpt)
                          .where(DomainTransport.domain.in_(doms_list[i:i + CHUNK]))).all()
    d.domains_checked = len(rows)
    for sts, dane, rpt in rows:
        if sts in ("enforce", "testing"):
            d.domain_security["mta_sts_" + sts] += 1
        if dane == "valid":
            d.domain_security["dane"] += 1
        if rpt == "yes":
            d.domain_security["tls_rpt"] += 1
        if sts not in ("enforce", "testing") and dane != "valid" and rpt != "yes":
            d.domain_security["none"] += 1


# what the Received lines show – a hop that does not mention TLS may still have used it (K18)
TLS_LABELS = {"all": "TLS an allen Stationen erkennbar", "partly": "TLS an einigen Stationen erkennbar",
              "none": "an keiner Station TLS erkennbar", "unknown": "keine Angabe"}


def rows(d: Dashboard, search: str = "/mail?view=all&q=") -> dict:
    """Ready-made bar rows (label, value, link, css class) for the template."""
    from urllib.parse import quote
    q = lambda text: search + quote(text, safe="")  # noqa: E731
    return {
        "lights_peak": max((sum(c.values()) for _, c in d.lights_by_month), default=0),
        "trick_rows": [(text, n, None, "lv-high" if level == "high" else "lv-warn") for text, n, level in d.tricks],
        "brand_rows": [(brand, n, q("from:" + doms[0]) if doms else None, "lv-high") for brand, n, doms in d.brands],
        "policy_rows": [(p, d.policies[p], None, "pol-" + p.replace(" ", "-").replace("ü", "ue"))
                        for p in POLICIES if d.policies[p]],
        "key_rows": [(k, d.keys[k], None, "key-weak" if k in ("RSA < 1024", "RSA 1024") else "key-ok")
                     for k in KEY_BUCKETS if d.keys[k]],
        "tls_rows": [(TLS_LABELS[k], d.tls[k], None, "tls-" + k) for k in ("all", "partly", "none", "unknown")
                     if d.tls[k]],
        "delay_rows": [(lbl, d.delay_buckets[lbl], None, "neutral") for _, lbl in DELAY_BUCKETS
                       if d.delay_buckets[lbl]],
        "sender_rows": [(org, n, q("from:" + org), "neutral") for org, n, _lists in d.top_senders],
        "e2e_rows": [(E2E_LABELS[k], d.e2e[k], None, "lv-high" if k == "signed_invalid" else
                      "neutral" if k == "plain" else "tls-all") for k in E2E_LABELS if d.e2e[k]],
        "domain_rows": [(DOMAIN_LABELS[k], d.domain_security[k], None, "neutral" if k == "none" else "tls-all")
                        for k in DOMAIN_LABELS if d.domain_security[k]],
    }


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def cached(factory: sessionmaker[Session], days: int, account: str) -> Dashboard:
    key = (tenancy.user_id(), days, account)
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            _cache.move_to_end(key)
            return hit[1]
    with factory() as s:
        result = build(s, days, account)
    with _cache_lock:
        _cache[key] = (time.monotonic(), result)
        _cache.move_to_end(key)
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    return result


# ------------------------------------------------------- newsletter flag
def is_list_raw(raw: bytes) -> bool:
    end = raw.find(b"\r\n\r\n")
    if end < 0:
        end = raw.find(b"\n\n")
    head = raw if end < 0 else raw[:end + 2]
    try:
        msg = BytesHeaderParser(policy=compat32).parsebytes(head)
    except Exception:
        return False
    return bool(msg.get("List-Unsubscribe") or msg.get("List-Id"))


def backfill_lists(factory: sessionmaker[Session], store: RawStore, stop: threading.Event | None = None,
                   batch: int = 500) -> int:
    done = 0
    while not (stop and stop.is_set()):
        with session_scope(factory) as s:
            msgs = list(s.scalars(select(Message).where(Message.is_list.is_(None)).order_by(Message.id).limit(batch)))
            if not msgs:
                break
            for m in msgs:
                try:
                    m.is_list = is_list_raw(store.get(m.sha256)[:200_000])
                except Exception:
                    m.is_list = False
            done += len(msgs)
    return done


def lists_loop(factory: sessionmaker[Session], store: RawStore, stop: threading.Event) -> None:
    """Fill ``is_list`` for new and old messages – cheap, runs every few minutes."""
    while True:
        try:
            n = backfill_lists(factory, store, stop)
            if n:
                log.info("newsletter flag set for %s messages", n)
        except Exception:
            log.exception("newsletter flag backfill failed")
        if stop.wait(300):
            return
