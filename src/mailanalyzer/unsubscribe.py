"""Newsletters: which one a mail belongs to, and how to get off it.

Three ways, in this order:

* one click (RFC 8058): the app sends one HTTPS POST. Only if a valid DKIM
  signature of the sender's domain covers both header fields – else anybody
  who forwards or alters the mail could choose the address the app calls.
* mail: the app prepares a draft; it is sent when the user sends it.
* web page: opens in the browser after the usual question where a link leads.

Offered only for a confirmed sender the user knows, with a green light: to
anybody else an unsubscribe request says "this address is read". Nothing here
ever runs by itself – not when a mail is opened, not through the assistant or
MCP. The address of the POST comes from a mail, so it must be public, for
admins too and whatever MA_ALLOW_PRIVATE_HOSTS says.
"""

from __future__ import annotations

import http.client
import logging
import re
import socket
import ssl
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.parser import BytesHeaderParser
from email.policy import compat32
from urllib.parse import unquote, urlsplit

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, aliased

from . import netguard
from .models import Draft, Folder, ListUnsubscribe, Location, Message, Outgoing, utcnow

log = logging.getLogger("mailanalyzer.unsubscribe")

GRACE = timedelta(days=14)      # mail that still comes in after this is worth a note
TIMEOUT = 10                    # seconds per step
DEADLINE = 20                   # for the whole request
MAX_URL = 4000
ONE_CLICK = "List-Unsubscribe=One-Click"


# --------------------------------------------------------------------- headers
@dataclass
class ListInfo:
    is_list: bool = False
    key: str = ""
    https: str = ""             # for the POST and for the browser
    http: str = ""              # for the browser only
    mailto: str = ""
    post: bool = False          # announces one click; whether it is signed: see one_click_signed

    @property
    def page(self) -> str:
        return self.https or self.http


def list_key(list_id: str, from_addr: str | None) -> str:
    """Which newsletter: the List-Id together with the sender's domain (a List-Id can be
    copied into any mail), else the sender's address."""
    from .analysis.dmarccheck import org_domain
    addr = (from_addr or "").strip().lower()
    m = re.search(r"<([^<>]+)>", list_id)
    lid = "".join((m.group(1) if m else list_id).split()).lower()[:180]
    if not lid:
        return addr[:255]
    domain = addr.rpartition("@")[2]
    return f"{lid}|{(org_domain(domain) or domain) if domain else ''}"[:255]


def parse(raw: bytes, from_addr: str | None) -> ListInfo:
    end = min((i for i in (raw.find(b"\r\n\r\n"), raw.find(b"\n\n")) if i >= 0), default=len(raw))
    try:
        msg = BytesHeaderParser(policy=compat32).parsebytes(raw[:end + 2][:200_000])
        found, posts, ids = ([str(v) for v in msg.get_all(name) or []]
                             for name in ("List-Unsubscribe", "List-Unsubscribe-Post", "List-Id"))
    except Exception:
        return ListInfo()
    info = ListInfo(is_list=bool(found or ids))
    if not info.is_list:
        return info
    info.key = list_key(ids[0] if ids else "", from_addr)
    if len(found) != 1:         # none, or two that say different things
        return info
    for part in re.findall(r"<([^<>]+)>", found[0][:20_000])[:10]:
        url = "".join(part.split())
        scheme = url.partition(":")[0].lower()
        if scheme == "mailto" and not info.mailto and mail_target(url):
            info.mailto = url
        elif scheme in ("https", "http") and not getattr(info, scheme) and _usable(url):
            setattr(info, scheme, url)
    info.post = bool(info.https) and len(posts) == 1 and "".join(posts[0].split()).lower() == ONE_CLICK.lower()
    return info


def _usable(url: str) -> bool:
    if len(url) > MAX_URL or not url.isascii() or not url.isprintable() or "\\" in url:
        return False
    try:
        u = urlsplit(url)
        u.port      # may raise
    except ValueError:
        return False
    return bool(u.hostname) and "@" not in u.netloc


def mail_target(url: str) -> tuple[str, str, str] | None:
    """(address, subject, text) of a mailto: address. One recipient, nothing else –
    Cc, Bcc or any other header field in it is ignored."""
    from .compose import one_line, parse_addresses
    path, _, query = url.partition(":")[2].partition("?")
    good, bad = parse_addresses(unquote(path.split(",")[0]))
    if len(good) != 1 or bad:
        return None
    fields: dict[str, str] = {}
    for part in query.replace("&amp;", "&").split("&"):
        name, _, value = part.partition("=")
        fields.setdefault(unquote(name).lower(), unquote(value))
    subject, text = one_line(fields.get("subject"))[:500], fields.get("body", "").replace("\r", "")[:4000]
    return good[0][1], subject or ("" if text.strip() else "unsubscribe"), text


def one_click_signed(dkim_result: dict | None, from_addr: str) -> bool:
    """RFC 8058 section 4: a valid DKIM signature covers both fields – and it is the sender's
    own (same organisational domain as the From address, as DMARC counts it). Anybody can add
    the two fields to somebody else's signed mail and sign the result with a domain of their
    own (review 8, B8-03)."""
    from .analysis.dmarccheck import aligned
    domain = (from_addr or "").rpartition("@")[2].strip().lower()
    return bool(domain) and any(
        sig.get("result") == "pass" and not sig.get("l_warning")
        and {"list-unsubscribe", "list-unsubscribe-post"} <= set(sig.get("h") or ())
        and sig.get("d") and aligned(str(sig["d"]), domain, "r")
        for sig in (dkim_result or {}).get("signatures") or ())


# ----------------------------------------------------------------- may I offer it
@dataclass
class Offer:
    """What the app offers for this mail; ``reason`` if it is a newsletter but nothing is offered."""
    info: ListInfo
    account_id: str = ""
    methods: list[str] = field(default_factory=list)
    reason: str = ""


UNKNOWN = ("Newsletter von unbekanntem Absender: lieber als Spam markieren statt abmelden. Eine Abmeldung kann "
           "bestätigen, dass deine Adresse benutzt wird.")
UNSURE = "Abmelden bietet die App nur an, wenn der Absender bestätigt und die Ampel grün ist."
NO_WAY = "Diese Mail nennt keinen Weg zum Abmelden, den die App anbieten kann."
SPAM = "Diese Mail liegt im Spam-Ordner. Dort bietet die App kein Abmelden an."
NOWHERE = "Abmelden geht nur bei Mails, die in einem deiner Postfächer liegen."


def offer(s: Session, m: Message, raw: bytes, config, verdict, account_id: str | None = None) -> Offer:
    """``verdict``: the traffic light as the user sees it, with ``known_sender``."""
    from .analysis import latest_results
    from .contacts import trusted
    from .folderroles import folder_roles
    from .verdict import dmarc_ok
    if m.own_sent or m.source != "imap":
        return Offer(ListInfo())
    out = Offer(parse(raw, m.from_addr))
    if not out.info.is_list:
        return out
    homes = {}
    for f in s.scalars(select(Folder).join(Location, Location.folder_id == Folder.id)
                       .where(Location.message_id == m.id, Location.removed_at.is_(None)).order_by(Location.id)):
        roles = folder_roles(s, f.account_id, list(s.scalars(select(Folder).where(
            Folder.account_id == f.account_id, Folder.removed_at.is_(None)))), config.account(f.account_id))
        homes.setdefault(f.account_id, set()).add(roles.get(f.id))
    if not homes:
        out.reason = NOWHERE
        return out
    out.account_id = account_id if account_id in homes else next(iter(homes))
    if homes[out.account_id] == {"junk"}:
        out.reason = SPAM
    elif verdict.level != "green" or not dmarc_ok(m.auth_dmarc, m.auth_dmarc_delivery, m.dmarc_via):
        out.reason = UNSURE
    elif not (trusted(s, m) or verdict.known_sender):
        out.reason = UNKNOWN
    else:
        if out.info.post:
            dkim = latest_results(s, m.id).get("dkim")
            if one_click_signed(dkim.result if dkim is not None and isinstance(dkim.result, dict) else None,
                                m.from_addr):
                out.methods.append("one_click")
        if out.info.mailto and sender_for(config, raw, out.account_id) is not None:
            out.methods.append("mail")
        if out.info.page:
            out.methods.append("web")
        if not out.methods:
            out.reason = NO_WAY
    return out


def sender_for(config, raw: bytes, account_id: str) -> tuple[str, str] | None:
    """(account, address) to unsubscribe from: the address the newsletter was sent to if the
    user can write from it, else the mailbox it is in. None: this mailbox cannot send."""
    from .compose import own_addresses, own_recipient
    hint = own_recipient(raw, own_addresses(config))
    found = [(a.id, i.address) for a in config.sending_accounts for i in a.identities]
    return (next((x for x in found if hint and x[1].lower() == hint), None)
            or next((x for x in found if x[0] == account_id), None))


# --------------------------------------------------------------------- one click
def _connect(host: str, port: int) -> http.client.HTTPSConnection:
    ip = netguard.public_ip(host, port)     # checked and used: a second DNS answer changes nothing
    raw = socket.create_connection((ip, port), timeout=TIMEOUT)
    try:
        ctx = ssl.create_default_context()
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        sock = ctx.wrap_socket(raw, server_hostname=host)
    except Exception:
        raw.close()
        raise
    conn = http.client.HTTPSConnection(host, port, timeout=TIMEOUT)
    conn.sock = sock
    return conn


def post(url: str) -> str:
    """The request of RFC 8058: no cookies, no redirects, the answer is not read.
    Returns why it failed, "" if the server accepted it."""
    if not _usable(url) or urlsplit(url).scheme.lower() != "https":
        return "Die Abmelde-Adresse ist ungültig."
    u = urlsplit(url)
    if (u.port or 443) != 443:
        return "Die Abmelde-Adresse ist ungültig."
    try:
        conn = _connect(u.hostname.rstrip("."), 443)
    except netguard.PrivateTarget:
        return "Die Abmelde-Adresse ist nicht öffentlich erreichbar."
    except (OSError, ValueError):
        return "Der Server für die Abmeldung antwortet nicht."
    sock = conn.sock

    def cut() -> None:          # a server that answers one byte at a time
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    timer = threading.Timer(DEADLINE, cut)
    timer.daemon = True
    timer.start()
    try:
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        conn.request("POST", path, body=ONE_CLICK.encode(), headers={
            "Content-Type": "application/x-www-form-urlencoded", "User-Agent": "mail-analyzer", "Accept": "*/*",
            "Connection": "close"})
        status = conn.getresponse().status
    except (OSError, http.client.HTTPException, ValueError):
        return "Der Server für die Abmeldung antwortet nicht."
    finally:
        timer.cancel()
        conn.close()
    if not 200 <= status < 300:
        log.info("one-click unsubscribe refused: HTTP %s", status)
        return "Der Server hat die Abmeldung nicht angenommen."
    return ""


# ------------------------------------------------------------------ what was asked
def record(s: Session, account_id: str, key: str, method: str, target: str, draft_id: int | None = None) -> None:
    row = s.scalar(select(ListUnsubscribe).where(ListUnsubscribe.account_id == account_id,
                                                 ListUnsubscribe.list_key == key))
    if row is None:
        row = ListUnsubscribe(account_id=account_id, list_key=key)
        s.add(row)
    row.method, row.target, row.draft_id, row.requested_at = method, target[:255], draft_id, utcnow()


@dataclass
class Status:
    state: str                  # requested | opened | queued | draft
    at: datetime
    draft_id: int | None = None
    still: bool = False         # mail kept coming after the grace period


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _arrival():
    return func.coalesce(Message.delivered_at, Message.first_seen_at)


def status(s: Session, row: ListUnsubscribe | None, last: datetime | None = None) -> Status | None:
    """What became of the request; ``last``: when the newest mail came in, if known."""
    if row is None:
        return None
    out = Status("opened" if row.method == "web" else "requested", _aware(row.requested_at))
    if row.method == "mail":
        sent = s.execute(select(Outgoing.state, Outgoing.sent_at).where(
            Outgoing.draft_id == row.draft_id, Outgoing.created_at >= row.requested_at)
            .order_by(Outgoing.id.desc()).limit(1)).first()
        if sent is not None and sent.state == "sent":
            out.at = _aware(sent.sent_at or row.requested_at)
        elif s.scalar(select(Draft.id).where(Draft.id == row.draft_id, Draft.created_at <= row.requested_at)) is None:
            return None         # thrown away
        else:
            out.state = "queued" if sent is not None and sent.state in ("queued", "sending") else "draft"
            out.draft_id = row.draft_id
            return out
    if last is None:
        last = s.scalar(select(func.max(_arrival())).join(Location, Location.message_id == Message.id)
                        .join(Folder, Folder.id == Location.folder_id)
                        .where(Message.list_key == row.list_key, Folder.account_id == row.account_id))
    out.still = last is not None and _aware(last) > out.at + GRACE
    return out


def status_of(s: Session, account_id: str, key: str) -> Status | None:
    return status(s, s.scalar(select(ListUnsubscribe).where(ListUnsubscribe.account_id == account_id,
                                                            ListUnsubscribe.list_key == key)))


# ---------------------------------------------------------------------- overview
@dataclass
class Row:
    key: str
    account_id: str
    message: Message            # the newest one
    count: int
    unread: int
    last: datetime
    status: Status | None


PAGE, MAX_ROWS = 200, 20_000


def overview(s: Session, config, limit: int = PAGE, sort: str = "count", q: str = "") -> tuple[list[Row], int]:
    """The user's newsletters per mailbox, without junk and trash: most mail first, or
    (``sort="last"``) newest mail first. ``q``: part of the name, the address or the List-Id."""
    from .folderroles import folder_roles
    from .search import ESC, contains_pattern
    by_account: dict[str, list[Folder]] = {}
    for f in s.scalars(select(Folder).where(Folder.removed_at.is_(None))):
        by_account.setdefault(f.account_id, []).append(f)
    skip = [fid for acc, folders in by_account.items()
            for fid, role in folder_roles(s, acc, folders, config.account(acc)).items()
            if role in ("junk", "trash", "sent", "drafts")]
    n, last = func.count(func.distinct(Message.id)), func.max(_arrival())
    stmt = (select(Message.list_key, Folder.account_id, n, last, func.max(Message.id),
                   func.count(func.distinct(case((~Location.flags.contains("\\Seen"), Message.id)))))
            .join(Location, Location.message_id == Message.id).join(Folder, Folder.id == Location.folder_id)
            .where(Message.is_list.is_(True), Message.list_key != "", Message.own_sent.is_(False),
                   Location.removed_at.is_(None), Location.folder_id.not_in(skip))
            .group_by(Message.list_key, Folder.account_id)
            .order_by(*((last.desc(),) if sort == "last" else (n.desc(), last.desc())), Message.list_key, Folder.account_id))
    q = " ".join(q.replace("\x00", "").split())[:200]
    if q:       # any mail of the newsletter may match, all of them are counted
        like, other = contains_pattern(q), aliased(Message)
        stmt = stmt.where(Message.list_key.in_(select(other.list_key).where(
            other.is_list.is_(True), or_(other.from_name.ilike(like, escape=ESC), other.from_addr.ilike(like, escape=ESC),
                                         other.list_key.ilike(like, escape=ESC)))))
    found = s.execute(stmt).all()
    shown = found[:limit]
    newest = {m.id: m for m in s.scalars(select(Message).where(Message.id.in_([r[4] for r in shown])))}
    asked = {(r.account_id, r.list_key): r for r in s.scalars(select(ListUnsubscribe))}
    return [Row(key, acc, newest[mid], count, unread, at, status(s, asked.get((acc, key)), at))
            for key, acc, count, at, mid, unread in shown if mid in newest], len(found)


def search_query(key: str, account_id: str) -> str:
    """The search that finds the mail of a newsletter in one mailbox."""
    def quoted(v: str) -> str:
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"' if re.search(r"[^\w.@|+=-]", v, re.A) else v
    return f"list:{quoted(key)} account:{quoted(account_id)}"
