"""Sender-domain statistics: authentication results per From domain."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from .analysis.dmarccheck import org_domain
from .models import Folder, Location, Message

DMARC_BUCKETS = ("pass", "fail", "none", "other", "pending")


@lru_cache(maxsize=50_000)
def _org(domain: str) -> str:
    return org_domain(domain)


def _bucket(status: str | None) -> str:
    if status is None:
        return "pending"
    return status if status in ("pass", "fail", "none") else "other"


@dataclass
class DomainStats:
    domain: str
    total: int = 0
    dmarc: Counter = field(default_factory=Counter)
    dkim_pass: int = 0
    spf_pass: int = 0
    risk_high: int = 0
    foreign_signers: Counter = field(default_factory=Counter)
    subdomains: set = field(default_factory=set)
    last_seen: datetime | None = None

    @property
    def analyzed(self) -> int:
        return self.total - self.dmarc["pending"]

    def pct(self, n: int) -> float:
        return 100.0 * n / self.analyzed if self.analyzed else 0.0

    @property
    def fail_rate(self) -> float:
        return self.pct(self.dmarc["fail"])


@dataclass
class Report:
    domains: list[DomainStats]
    months: list[tuple[str, Counter]]
    totals: Counter
    total: int
    domain_count: int


def build(s: Session, days: int = 90, account: str = "", group: str = "org", min_count: int = 3,
          sort: str = "count", now: datetime | None = None) -> Report:
    now = now or datetime.now(timezone.utc)
    stmt = select(Message.from_addr, Message.auth_dkim, Message.auth_spf, Message.auth_dmarc,
                  Message.dkim_domains, Message.date, Message.content_risk
                  ).where(Message.source != "upload",
                          or_(Message.date.is_(None), Message.date <= now + timedelta(days=2)))
    if days > 0:
        stmt = stmt.where(Message.date >= now - timedelta(days=days))
    if account:
        stmt = stmt.where(exists(select(Location.id).join(Folder, Location.folder_id == Folder.id)
                                 .where(Location.message_id == Message.id, Folder.account_id == account)))
    by_domain: dict[str, DomainStats] = {}
    months: dict[str, Counter] = defaultdict(Counter)
    totals: Counter = Counter()
    total = 0
    for from_addr, dk, sp, dm, dkim_domains, date, risk in s.execute(stmt.execution_options(yield_per=5000)):
        total += 1
        dom = (from_addr or "").rpartition("@")[2].lower().strip(">. ") or "(ohne Absender)"
        key = _org(dom) if group == "org" and "." in dom else dom
        st = by_domain.get(key)
        if st is None:
            st = by_domain[key] = DomainStats(key)
        st.total += 1
        b = _bucket(dm)
        st.dmarc[b] += 1
        totals[b] += 1
        st.dkim_pass += dk == "pass"
        st.spf_pass += sp == "pass"
        st.risk_high += risk == "high"
        if dom != key:
            st.subdomains.add(dom)
        if dkim_domains:
            org = _org(dom) if "." in dom else dom
            for d in dkim_domains.split():
                if _org(d) != org:
                    st.foreign_signers[d] += 1
        if date is not None:
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            if st.last_seen is None or date > st.last_seen:
                st.last_seen = date
            months[date.strftime("%Y-%m")][b] += 1
    rows = [d for d in by_domain.values() if d.total >= min_count]
    if sort == "fail":
        rows.sort(key=lambda d: (-d.dmarc["fail"], -d.total))
    elif sort == "none":
        rows.sort(key=lambda d: (-d.dmarc["none"], -d.total))
    elif sort == "risk":
        rows.sort(key=lambda d: (-d.risk_high, -d.total))
    else:
        rows.sort(key=lambda d: (-d.total, d.domain))
    month_list = sorted(months.items())[-24:]
    return Report(rows[:500], month_list, totals, total, len(by_domain))
