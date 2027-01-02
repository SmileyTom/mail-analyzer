"""Writing mail: addresses, reply/forward fields, MIME building, pre-send checks.

Messages are plain text only (UTF-8, quoted-printable). Forwarding "as
attachment" embeds the original bytes unchanged as message/rfc822, so all
headers and DKIM signatures survive (reporting spam/phishing).
"""

from __future__ import annotations

import html as _html
import re
import unicodedata
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime
from email import policy
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, getaddresses, make_msgid, parsedate_to_datetime

from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from .config import AppConfig, ComposeConfig, Identity
from .models import Message, Outgoing
from .parsing import decode_header_value, drop_elements, extract_body, raw_headers, strip_tags
from .search import ESC, contains_pattern

REPLY_MODES = ("reply", "reply_all")
FORWARD_MODES = ("forward", "forward_attachments", "forward_attachment")

_PREFIX = re.compile(r"^\s*((re|aw|antw|sv|wg|fwd?|wtr|tr)(\[\d+\])?\s*:\s*)+", re.I)
_ADDR = re.compile(r"^[^@\s<>()\[\]\\,;:\"]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}$")


class ComposeError(ValueError):
    pass


# ----------------------------------------------------------------- addresses
def parse_addresses(text: str) -> tuple[list[tuple[str, str]], list[str]]:
    """'Max <a@b.de>, c@d.de' → ([(name, addr)], errors). Internationalised
    domains are converted to punycode; non-ASCII local parts are rejected."""
    text = (text or "").replace("\n", " ").replace("\r", " ")
    out: list[tuple[str, str]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for token in split_addresses(text):
        parsed = getaddresses([token])
        name, addr = parsed[0] if len(parsed) == 1 else ("", "")
        addr = addr.strip()
        if not addr:
            errors.append(token)
            continue
        local, _, domain = addr.rpartition("@")
        try:
            domain = domain.encode("idna").decode("ascii") if domain else ""
        except UnicodeError:
            errors.append(addr or name)
            continue
        addr = f"{local}@{domain}" if local else addr
        if not _ADDR.match(addr) or not local.isascii():
            errors.append(addr or name)
            continue
        if addr.lower() in seen:
            continue
        seen.add(addr.lower())
        out.append((name.strip(), addr))
    return out, errors


def split_addresses(text: str) -> list[str]:
    """Split on , and ; outside quotes and <…>."""
    out, cur, quoted, angle = [], [], False, False
    for ch in text:
        if ch == '"' and not angle:
            quoted = not quoted
        elif ch == "<" and not quoted:
            angle = True
        elif ch == ">" and not quoted:
            angle = False
        if ch in ",;" and not quoted and not angle:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur).strip())
    return [t for t in out if t]


def one_line(text: str | None) -> str:
    """Header text on one line: control characters and every kind of line
    break (also \\x0b, \\x85, U+2028) become spaces – the mail library refuses
    them, and they would never be meant."""
    text = "".join(" " if unicodedata.category(ch) in ("Cc", "Zl", "Zp") else ch for ch in text or "")
    return " ".join(text.split())


def _display_name(name: str) -> str:
    # a typed "=?utf-8?q?…?=" would be decoded by the mail library (into a line break, say)
    return one_line(name).replace("=?", "= ?")


def format_addresses(items: list[tuple[str, str]]) -> str:
    return ", ".join(str(Address(display_name=_display_name(n), addr_spec=a)) if n else a for n, a in items)


def own_addresses(config: AppConfig) -> set[str]:
    out = set()
    for a in config.accounts:
        if "@" in a.username:
            out.add(a.username.lower())
        out |= {i.address.lower() for i in a.identities}
    return out


def strip_prefixes(subject: str) -> str:
    return _PREFIX.sub("", subject or "").strip()


def reply_subject(subject: str) -> str:
    return "Re: " + strip_prefixes(subject)


def forward_subject(subject: str) -> str:
    return "Fwd: " + strip_prefixes(subject)


# --------------------------------------------------------------------- body
def html_to_text(value: str) -> str:
    value = drop_elements(value, ("style", "script", "head"))
    value = re.sub(r"(?i)<br\s*/?>", "\n", value)
    value = re.sub(r"(?i)</(p|div|li|tr|h[1-6]|blockquote|table)>", "\n", value)
    value = re.sub(r"(?i)<li\b[^<>]*>", "• ", value)
    value = strip_tags(value, "")
    value = _html.unescape(value).replace("\xa0", " ")
    value = re.sub(r"[ \t]+\n", "\n", value)
    return re.sub(r"\n{3,}", "\n\n", value).strip()


def original_text(raw: bytes) -> str:
    body = extract_body(raw)
    if body.text and body.text.strip():
        return body.text.replace("\r\n", "\n").strip()
    if body.html:
        from .hiddentext import visible_only
        return html_to_text(visible_only(body.html))
    return ""


def _headers(raw: bytes) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for name, value in raw_headers(raw):
        out.setdefault(name.lower(), []).append(value)
    return out


def _first(h: dict[str, list[str]], name: str) -> str:
    return decode_header_value(h.get(name, [""])[0]) if h.get(name) else ""


def _date_label(h: dict[str, list[str]], lang: str) -> tuple[str, str]:
    try:
        dt = parsedate_to_datetime(_first(h, "date")).astimezone()
    except (TypeError, ValueError, IndexError, OverflowError, OSError):
        return "", ""
    return (dt.strftime("%d.%m.%Y") if lang == "de" else dt.strftime("%Y-%m-%d")), dt.strftime("%H:%M")


QUOTE_HEAD = {"de": "Am {date} um {time} schrieb {who}:", "en": "On {date} at {time}, {who} wrote:"}
FWD_HEAD = {"de": ("Weitergeleitete Nachricht", "Von", "Datum", "Betreff", "An", "Kopie"),
            "en": ("Forwarded message", "From", "Date", "Subject", "To", "Cc")}


def quote(raw: bytes, lang: str) -> str:
    h = _headers(raw)
    d, t = _date_label(h, lang)
    who = _first(h, "from") or "?"
    head = QUOTE_HEAD.get(lang, QUOTE_HEAD["de"]).format(date=d, time=t, who=who)
    lines = original_text(raw).split("\n")
    return head + "\n" + "\n".join(("> " + ln) if ln.strip() else ">" for ln in lines)


def forward_block(raw: bytes, lang: str) -> str:
    title, f, dt, subj, to, cc = FWD_HEAD.get(lang, FWD_HEAD["de"])
    h = _headers(raw)
    rows = [(f, _first(h, "from")), (dt, _first(h, "date")), (subj, _first(h, "subject")),
            (to, _first(h, "to")), (cc, _first(h, "cc"))]
    head = "\n".join(f"{k}: {v}" for k, v in rows if v)
    return f"---------- {title} ----------\n{head}\n\n{original_text(raw)}"


def _message_ids(value: str) -> list[str]:
    return re.findall(r"<[^<>\s]+>", value or "")


@dataclass
class Prefill:
    to: str = ""
    cc: str = ""
    subject: str = ""
    body: str = ""
    in_reply_to: str | None = None
    references: str | None = None
    identity_hint: str | None = None
    attachments: list[tuple[str, str, bytes]] = field(default_factory=list)
    body_html: str | None = None     # set when the draft starts formatted (HTML editor)


def own_recipient(raw: bytes, own: set[str]) -> str | None:
    """Which of the user's own addresses the mail was sent to."""
    h = _headers(raw)
    return next((a.lower() for name in ("delivered-to", "x-original-to", "to", "cc")
                 for _, a in getaddresses(h.get(name, [])) if a.lower() in own), None)


def reply_prefill(raw: bytes, mode: str, own: set[str], lang: str) -> Prefill:
    h = _headers(raw)

    def addrs(name: str) -> list[tuple[str, str]]:
        return [(decode_header_value(n), a) for n, a in getaddresses(h.get(name, [])) if "@" in a]

    sender = addrs("from")
    from_me = bool(sender) and sender[0][1].lower() in own
    if from_me:  # answering a mail I sent myself: write to its recipients again
        to = addrs("to")
        cc = addrs("cc") if mode == "reply_all" else []
    elif mode == "reply_all" and addrs("mail-followup-to"):
        to, cc = addrs("mail-followup-to"), []
    else:
        to = addrs("reply-to") or sender
        cc = (addrs("to") + addrs("cc")) if mode == "reply_all" else []
    seen = {a.lower() for _, a in to}
    cc_clean = []
    for n, a in cc:
        if a.lower() not in own and a.lower() not in seen:
            seen.add(a.lower())
            cc_clean.append((n, a))
    to = [(n, a) for n, a in to if a.lower() not in own] or to
    msgid = (h.get("message-id") or [""])[0].strip()
    refs = _message_ids(" ".join(h.get("references", []))) or _message_ids(" ".join(h.get("in-reply-to", [])))
    if msgid and msgid not in refs:
        refs.append(msgid)
    hint = own_recipient(raw, own)
    if from_me:
        hint = sender[0][1].lower()
    return Prefill(to=format_addresses(to), cc=format_addresses(cc_clean),
                   subject=reply_subject(_first(h, "subject")),
                   body="\n\n" + quote(raw, lang), in_reply_to=msgid or None,
                   references=" ".join(refs[-20:]) or None, identity_hint=hint)


def forward_prefill(raw: bytes, mode: str, lang: str) -> Prefill:
    h = _headers(raw)
    p = Prefill(subject=forward_subject(_first(h, "subject")))
    if mode == "forward_attachment":
        p.body = "\n"
        return p
    p.body = "\n\n" + forward_block(raw, lang)
    if mode == "forward_attachments":
        for part in extract_body(raw).attachments:
            p.attachments.append((part.filename or "attachment.bin", part.content_type, part.payload()))
    return p


# ------------------------------------------------------------------- build
@dataclass
class Built:
    data: bytes            # stored + appended copy (with Bcc)
    msgid: str
    envelope_from: str
    rcpts: list[str]
    subject: str


def remove_header(raw: bytes, name: str) -> bytes:
    """Drop a header (incl. continuation lines) from the header block."""
    end = raw.find(b"\r\n\r\n")
    if end < 0:
        return raw
    lines = raw[:end].split(b"\r\n")
    out, skip = [], False
    target = name.lower().encode() + b":"
    for ln in lines:
        if ln[:1] in (b" ", b"\t"):
            if not skip:
                out.append(ln)
            continue
        skip = ln.lower().startswith(target)
        if not skip:
            out.append(ln)
    return b"\r\n".join(out) + raw[end:]


def build(identity: Identity, to: list[tuple[str, str]], cc: list[tuple[str, str]],
          bcc: list[tuple[str, str]], subject: str, body: str, *, in_reply_to: str | None = None,
          references: str | None = None, attachments: list[tuple[str, str, bytes]] = (),
          forward_raw: bytes | None = None, x_mailer: str = "", now: datetime | None = None,
          html: str | None = None) -> Built:
    """``html``: cleaned formatted text (composehtml.clean); sent as multipart/alternative
    next to ``body`` (the plain-text version)."""
    subject = one_line(subject)
    domain = identity.address.rpartition("@")[2]
    msg = EmailMessage(policy=policy.SMTP)
    msg["From"] = Address(display_name=_display_name(identity.name or ""), addr_spec=identity.address)
    if to:
        msg["To"] = format_addresses(to)
    if cc:
        msg["Cc"] = format_addresses(cc)
    if bcc:
        msg["Bcc"] = format_addresses(bcc)
    if identity.reply_to:
        msg["Reply-To"] = identity.reply_to
    msg["Subject"] = subject or ""
    msg["Date"] = format_datetime((now or datetime.now()).astimezone())
    msgid = make_msgid(idstring=secrets.token_hex(6), domain=domain)
    msg["Message-ID"] = msgid
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
    if references:
        msg["References"] = references
    if x_mailer:
        msg["X-Mailer"] = x_mailer
    text = (body or "").replace("\r\n", "\n")
    if not text.endswith("\n"):
        text += "\n"
    msg.set_content(text, subtype="plain", charset="utf-8", cte="quoted-printable")
    if html:
        from .composehtml import email_document
        msg.add_alternative(email_document(html), subtype="html", charset="utf-8", cte="quoted-printable")
    for name, ctype, data in attachments:
        maintype, _, subtype = (ctype or "application/octet-stream").partition("/")
        if maintype in ("multipart", "message") or not subtype:
            maintype, subtype = "application", "octet-stream"
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=_safe(name))
    token = None
    if forward_raw is not None:
        token = "MA-FORWARD-" + secrets.token_hex(12)
        msg.add_attachment(token, subtype="plain")
        msg.set_boundary("=_ma_" + secrets.token_hex(16))
    data = msg.as_bytes(policy=policy.SMTP)
    if forward_raw is not None:
        data = _splice_rfc822(data, token.encode(), forward_raw, msg.get_boundary().encode())
    rcpts = [a for _, a in to + cc + bcc]
    return Built(data=data, msgid=msgid, envelope_from=identity.address, rcpts=rcpts, subject=subject or "")


def _safe(name: str) -> str:
    return re.sub(r'["\\\r\n]', "_", name)


def _splice_rfc822(data: bytes, token: bytes, raw: bytes, boundary: bytes) -> bytes:
    """Replace the placeholder part by the original message, byte for byte."""
    raw = re.sub(rb"\r?\n", b"\r\n", raw).rstrip(b"\r\n")
    if b"--" + boundary in raw:
        raise ComposeError("Original enthält die MIME-Grenze – bitte erneut versuchen")
    idx = data.index(token)
    start = data.rindex(b"--" + boundary + b"\r\n", 0, idx) + len(boundary) + 4
    end = idx + len(token)
    cte = b"7bit" if raw.isascii() else b"8bit"
    head = (b"Content-Type: message/rfc822\r\n"
            b"Content-Disposition: attachment; filename=\"original.eml\"\r\n"
            b"Content-Transfer-Encoding: " + cte + b"\r\n\r\n")
    return data[:start] + head + raw + data[end:]


# --------------------------------------------------------------- contacts
_NOREPLY = re.compile(r"(no-?reply|do-?not-?reply|mailer-daemon|postmaster@|bounce)", re.I)


def suggestions(s: Session, q: str, limit: int = 10) -> list[dict]:
    q = (q or "").strip().lower()
    if len(q) < 2:
        return []
    like = contains_pattern(q)
    score: dict[str, dict] = {}
    # contacts first – they rank above everything else and are marked
    from .models import Contact, ContactAddress
    for name, addr, label, photo in s.execute(
            select(Contact.name, ContactAddress.address, ContactAddress.label, Contact.photo_sha)
            .join(ContactAddress, ContactAddress.contact_id == Contact.id)
            .where(func.lower(Contact.name).like(like, escape=ESC) | ContactAddress.address.like(like, escape=ESC))
            .limit(limit)):
        score[addr] = {"address": addr, "name": name or "", "score": 1_000_000, "contact": True,
                       "label": label or "", "photo": photo or ""}
    rows = s.execute(
        select(func.lower(Message.from_addr), func.max(Message.from_name), func.count())
        .where(Message.from_addr.is_not(None),
               func.lower(Message.from_addr).like(like, escape=ESC) | func.lower(Message.from_name).like(like, escape=ESC))
        .group_by(func.lower(Message.from_addr))
        .order_by(func.count().desc()).limit(limit * 3)).all()
    for addr, name, n in rows:
        if addr and not _NOREPLY.search(addr):
            if addr in score:
                score[addr]["score"] += n
            else:
                score[addr] = {"address": addr, "name": name or "", "score": n}
    # addresses I wrote to count much more
    for (rcpts,) in s.execute(select(Outgoing.rcpt_to).where(
            Outgoing.state == "sent", func.lower(cast(Outgoing.rcpt_to, String)).like(like, escape=ESC))
            .order_by(Outgoing.id.desc()).limit(200)):
        for a in rcpts or []:
            a = a.lower()
            if q in a:
                entry = score.setdefault(a, {"address": a, "name": "", "score": 0})
                entry["score"] += 10
    return sorted(score.values(), key=lambda e: -e["score"])[:limit]


def known_addresses(s: Session, addrs: list[str], received: bool = True) -> set[str]:
    """Addresses I already received mail from (synced from a mailbox – an uploaded
    file can claim any sender) or sent mail to (only these with ``received=False``)."""
    low = [a.lower() for a in addrs]
    known = set(s.scalars(select(func.lower(Message.from_addr)).where(func.lower(Message.from_addr).in_(low),
                                                                      Message.source == "imap"))) \
        if received else set()
    for a in set(low) - known:
        hit = s.scalar(select(Outgoing.id).where(Outgoing.state == "sent",
                                                 func.lower(cast(Outgoing.rcpt_to, String)).like(contains_pattern(f'"{a}"'), escape=ESC))
                       .limit(1))
        if hit:
            known.add(a)
    return known


# per user: the domains come from the user's own mail and sent messages
_DOMAIN_CACHE: dict[int | None, tuple[float, set[str]]] = {}


def clear_domain_cache() -> None:
    _DOMAIN_CACHE.clear()


def known_domains(s: Session) -> set[str]:
    from . import tenancy
    from .analysis.dmarccheck import org_domain
    uid = tenancy.user_id()
    hit = _DOMAIN_CACHE.get(uid)
    if hit and time.monotonic() - hit[0] < 600:
        return hit[1]
    from .verdict import dmarc_ok_sql
    out: set[str] = set()
    # confirmed mail from a mailbox on two different days – not any two mails (SR6 B6-02)
    day = func.date(func.coalesce(Message.delivered_at, Message.first_seen_at))
    for (addr,) in s.execute(select(func.lower(Message.from_addr))
                             .where(Message.from_addr.is_not(None), Message.source == "imap", dmarc_ok_sql())
                             .group_by(func.lower(Message.from_addr))
                             .having(func.count(func.distinct(day)) >= 2).limit(20000)):
        if addr and "@" in addr:
            out.add(org_domain(addr.rpartition("@")[2]))
    for (rcpts,) in s.execute(select(Outgoing.rcpt_to).where(Outgoing.state == "sent").limit(5000)):
        for a in rcpts or []:
            if "@" in a:
                out.add(org_domain(a.rpartition("@")[2].lower()))
    if len(_DOMAIN_CACHE) > 1000:
        _DOMAIN_CACHE.clear()
    _DOMAIN_CACHE[uid] = (time.monotonic(), out)
    return out


def _distance(a: str, b: str) -> int:
    if abs(len(a) - len(b)) > 2:
        return 3
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


_CONFUSABLE = str.maketrans({"0": "o", "1": "l", "i": "l", "5": "s", "3": "e"})


def lookalike_of(domain: str, known: set[str], same_name_ok: bool = False) -> str | None:
    """A known domain that ``domain`` can be mistaken for. ``same_name_ok``: the
    same name with another ending (shop.de / shop.com) does not count."""
    found = lookalikes(domain, known, same_name_ok)
    return found[0] if found else None


def lookalikes(domain: str, known: set[str], same_name_ok: bool = False) -> list[str]:
    from .analysis.dmarccheck import org_domain
    org = org_domain(domain.lower())
    if org in known:
        return []
    out = []
    label = org.split(".")[0]
    for k in sorted(known):
        if k == org:
            continue
        kl = k.split(".")[0]
        if len(kl) < 4 or (same_name_ok and label == kl):
            continue
        same_shape = label.replace("rn", "m").translate(_CONFUSABLE) == kl.replace("rn", "m").translate(_CONFUSABLE)
        if same_shape or (label == kl and org != k) or _distance(label, kl) <= (1 if len(kl) < 7 else 2):
            out.append(k)
    return out


_ATTACH_WORDS = re.compile(r"\b(anhang|anhänge|angehängt|anbei|beigefügt|im anhang|attached|attachment|"
                           r"attachments|enclosed)\b", re.I)


def domain_warning(address: str, known: set[str]) -> dict | None:
    """Special characters or a likeness to a known domain: {code, text, detail}."""
    d = address.rpartition("@")[2].lower()
    if any(lbl.startswith("xn--") for lbl in d.split(".")):
        try:
            shown = d.encode("ascii").decode("idna")
        except UnicodeError:
            shown = d
        return {"code": "punycode", "text": "Empfänger-Domain mit Sonderzeichen (Punycode)",
                "detail": f"{address} = {shown}"}
    similar = lookalike_of(d, known)
    if similar:
        return {"code": "lookalike", "text": "Empfänger-Domain ähnelt einer bekannten Domain",
                "detail": f"{address} ↔ {similar}"}
    return None


def address_problem(token: str) -> str:
    """Why an entry is not a usable address, in words the writer can act on; "" = it is one."""
    good, bad = parse_addresses(token)
    if len(good) == 1 and not bad:
        return ""
    m = re.search(r"<([^<>]*)>\s*$", token)
    addr = (m.group(1) if m else token).strip()
    local, at, domain = addr.rpartition("@")
    if not at:
        return "Das @ fehlt."
    if not local:
        return "Vor dem @ fehlt der Name."
    if "@" in local:
        return "Es darf nur ein @ vorkommen."
    if re.search(r"\s", addr):
        return "Eine Adresse darf keine Leerzeichen enthalten."
    if not local.isascii():
        return "Umlaute und andere Sonderzeichen vor dem @ werden nicht unterstützt."
    if "." not in domain.strip("."):
        return "Die Endung fehlt, zum Beispiel .de oder .com."
    return "Diese Adresse ist ungültig."


ADDRESS_PROBLEMS = ("Das @ fehlt.", "Vor dem @ fehlt der Name.", "Es darf nur ein @ vorkommen.",
                    "Eine Adresse darf keine Leerzeichen enthalten.",
                    "Umlaute und andere Sonderzeichen vor dem @ werden nicht unterstützt.",
                    "Die Endung fehlt, zum Beispiel .de oder .com.", "Diese Adresse ist ungültig.")


_NAME_ADDR = re.compile(r"[^\s<>\"'(),;:]+@[^\s<>\"'(),;:]+\.[^\s<>\"'(),;:]+")


def _name_key(name: str) -> tuple:
    """"Sommer, Petra" and "petra sommer" are the same name."""
    return tuple(sorted(w for w in re.split(r"[\s,;.]+", (name or "").casefold()) if w))


def name_warning(name: str, address: str, book: dict) -> dict | None:
    """The name before an address is whatever the mail answered to said (review 8, B8-16): a
    note if it names another address, or if the address book has this name with other
    addresses only. ``book``: _name_key -> addresses (see check_addresses)."""
    name, address = " ".join((name or "").split()), address.lower()
    if not name:
        return None
    other = next((m.group(0) for m in _NAME_ADDR.finditer(name) if m.group(0).strip(".").lower() != address), None)
    if other:
        return {"code": "name_address", "text": "Der Name nennt eine andere Adresse",
                "detail": f"{other.strip('.')} ≠ {address}"}
    theirs = book.get(_name_key(name))
    if theirs and address not in theirs:
        return {"code": "name_contact", "text": "Im Adressbuch hat dieser Name eine andere Adresse",
                "detail": f"{sorted(theirs)[0]} ≠ {address}"}
    return None


def _names_in_book(s: Session) -> dict:
    from .models import Contact, ContactAddress
    book: dict = {}
    for name, address in s.execute(select(Contact.name, ContactAddress.address)
                                   .join(ContactAddress, ContactAddress.contact_id == Contact.id)
                                   .where(Contact.name != "").limit(20000)):
        key = _name_key(name)
        if key:
            book.setdefault(key, set()).add((address or "").lower())
    return book


def check_addresses(s: Session, cfg: ComposeConfig, tokens: list[str]) -> list[dict]:
    """While writing: is each entry a usable address, does its domain look like a known one,
    and does the name before it belong to it? Notes only – nothing here has to be confirmed."""
    known = known_domains(s) if cfg.warnings.lookalike_domain else None
    book = None
    out = []
    for token in tokens:
        problem, warning, address = address_problem(token), None, None
        if not problem:
            name, address = parse_addresses(token)[0][0]
            if known is not None:
                warning = domain_warning(address, known)
            if warning is None and name:
                if book is None:
                    book = _names_in_book(s)
                warning = name_warning(name, address, book)
        out.append({"text": token, "problem": problem, "warning": warning, "address": address})
    return out


def warnings(s: Session, cfg: ComposeConfig, *, rcpts: list[str], to_cc_count: int, subject: str,
             body: str, has_attachments: bool, mode: str, ref: Message | None,
             ref_raw: bytes | None) -> list[dict]:
    """Non-blocking checks before sending: [{code, text, detail}]."""
    w = cfg.warnings
    out: list[dict] = []
    if w.lookalike_domain:
        known = known_domains(s)
        out += [w for w in (domain_warning(a, known) for a in rcpts) if w]
    if mode in REPLY_MODES and ref_raw is not None:
        h = _headers(ref_raw)
        from_addr = next((a for _, a in getaddresses(h.get("from", [])) if "@" in a), "")
        reply_to = [a for _, a in getaddresses(h.get("reply-to", [])) if "@" in a]
        if w.reply_to_differs and from_addr:
            from .analysis.dmarccheck import org_domain
            fd = org_domain(from_addr.rpartition("@")[2].lower())
            for r in reply_to:
                if r.lower() in [x.lower() for x in rcpts] and org_domain(r.rpartition("@")[2].lower()) != fd:
                    out.append({"code": "reply_to", "text": "Antwort geht an eine andere Domain als der Absender",
                                "detail": f"Reply-To {r} · From {from_addr}"})
            # "reply to all" follows Mail-Followup-To alone (reply_prefill), a field hardly any
            # signature covers: the same notice as for Reply-To (review 8, B8-04)
            if mode == "reply_all":
                for r in [a for _, a in getaddresses(h.get("mail-followup-to", [])) if "@" in a]:
                    if r.lower() in [x.lower() for x in rcpts] and org_domain(r.rpartition("@")[2].lower()) != fd:
                        out.append({"code": "reply_to",
                                    "text": "Antwort geht an eine andere Domain als der Absender",
                                    "detail": f"Mail-Followup-To {r} · From {from_addr}"})
        if w.original_failed_dmarc and ref is not None and ref.auth_dmarc == "fail":
            out.append({"code": "dmarc_fail", "text": "Die beantwortete Mail hat DMARC nicht bestanden",
                        "detail": ref.from_addr or ""})
    if w.missing_attachment and not has_attachments and mode != "forward_attachment":
        own_text = "\n".join(ln for ln in (body or "").split("\n") if not ln.startswith(">"))
        own_text = own_text.split("---------- ")[0]
        m = _ATTACH_WORDS.search(own_text)
        if m:
            out.append({"code": "attachment", "text": "Anhang erwähnt, aber nichts angehängt",
                        "detail": f"„{m.group(0)}“"})
    if w.empty_subject and not (subject or "").strip():
        out.append({"code": "subject", "text": "Kein Betreff", "detail": ""})
    if w.many_visible_recipients and to_cc_count >= w.many_visible_recipients:
        out.append({"code": "visible", "text": "Viele sichtbare Empfänger – Bcc verwenden?",
                    "detail": str(to_cc_count)})
    return out
