"""Sending with OpenPGP (stage 3): find the recipients' keys, encrypt or sign
a built mail, add the Autocrypt header.

Keys of recipients, best first:

* ``app``       – another user of this app (internal key directory),
* ``autocrypt`` – learned from the newest mail of that address the user
  received *with a passing DMARC check or a DKIM signature of the sender's own
  domain* (Autocrypt header; a header
  in an unauthenticated mail could be planted by anyone),
* ``attached``  – the same, from a public key attached to such a mail
  (application/pgp-keys, as Proton, Mailvelope and Outlook add-ins send it) when
  exactly one attached key names the address (Review 7, B8),
* ``wkd``       – the Web Key Directory of the domain (peer_key, fetched by
  the domain checks),
* ``keyserver`` – keys.openpgp.org, only if the admin switched it on and only
  while writing, for recipients without any other key (peer_key).

Trust (``RecipientKey.trust``): ``app`` and ``domain`` (WKD) count as confirmed;
a fingerprint the user compared over a second channel is ``confirmed``;
Autocrypt and keyserver keys are ``unconfirmed`` until then. A key that differs
from the confirmed fingerprint is ``changed``. Automatic encryption skips
``changed`` keys and unconfirmed keyserver keys – "Encrypt" still uses them.

Format: PGP/MIME (RFC 3156). The inner entity carries the protected header
fields (RFC 9788, ``hp="cipher"`` and the older ``protected-headers="v1"``);
outside, the subject becomes "..." when the admin keeps subjects protected. RFC 9788
suggests "[...]", but Proton shows the protected subject only behind "..." (as
Thunderbird writes it); reading knows both.
Every encrypted mail is also encrypted to the sender's own key so the copy in
"Sent" stays readable. Bcc recipients are never written into the protected
headers.
"""

from __future__ import annotations

import base64
import logging
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import keystore, pgpcrypt
from .models import Message, PeerKey

log = logging.getLogger("mailanalyzer.keys")

HIDDEN_SUBJECT = "..."            # not RFC 9788's "[...]": Proton shows the real subject only behind "..."
PROTECTED = ("from", "to", "cc", "reply-to", "subject", "date", "message-id", "in-reply-to", "references")
CONTENT = ("content-type", "content-transfer-encoding", "mime-version")
MAX_LEARN = 5                 # newest mails of an address checked for an Autocrypt header
MODES = ("auto", "encrypt", "sign", "smime", "off")   # smime: signed with the own S/MIME certificate


class CryptoError(ValueError):
    """Shown to the writer; the mail is not sent."""


@dataclass
class RecipientKey:
    address: str
    data: bytes
    fingerprint: str
    source: str               # app | autocrypt | attached | wkd | keyserver
    prefer_encrypt: bool = False
    trust: str = ""           # app | domain | confirmed | unconfirmed | changed (see the module text)
    extra: list[bytes] = field(default_factory=list)   # the owner's keys of other programs (app keys, B1)

    @property
    def auto_ok(self) -> bool:
        """May be used for automatic encryption without asking."""
        return self.trust in ("app", "domain", "confirmed") or (
            self.trust == "unconfirmed" and self.source in ("autocrypt", "attached"))


@dataclass
class Plan:
    """What happens with a mail: ``action`` is encrypt | sign | plain."""
    action: str
    possible: bool                                  # every recipient has a key and the sender too
    missing: list[str] = field(default_factory=list)
    keys: dict[str, RecipientKey] = field(default_factory=dict)
    reason: str = ""                                # why not (German, translated in the UI)
    locked: bool = False
    enforced: bool = False                          # "without encryption" asked for, not allowed


# ------------------------------------------------------------------ keys of recipients
def _usable(data: bytes) -> str | None:
    """Fingerprint of a certificate one can encrypt to (not revoked, has an encryption key)."""
    try:
        info = pgpcrypt.info(data)
        if info.revoked:
            return None
        pgpcrypt.encrypt(b"x", [data], armor=False)
        return info.fingerprint
    except pgpcrypt.PgpError:
        return None


def authenticated_sender(s: Session, msg: Message, address: str) -> bool:
    """The mail really comes from the domain of ``address``: DMARC passed, or a DKIM
    signature passed whose domain is aligned with it (relaxed, as DMARC). A DKIM
    signature of any other domain proves nothing about the From address (SR7 C2)."""
    if msg.auth_dmarc == "pass":
        return True
    if msg.auth_dkim != "pass":
        return False
    from .analysis.dmarccheck import aligned
    from .models import AnalysisResult
    data = s.scalar(select(AnalysisResult.result).where(AnalysisResult.message_id == msg.id,
                                                        AnalysisResult.module == "dkim")
                    .order_by(AnalysisResult.id.desc()).limit(1))
    passed = data.get("pass_domains") if isinstance(data, dict) else None
    domain = address.rpartition("@")[2]
    return bool(domain) and any(isinstance(d, str) and aligned(d, domain, "r") for d in passed or [])


def _authenticated_mails(s: Session, address: str, limit: int, own_sent: bool = True):
    q = select(Message).where(Message.from_addr == address,
                              or_(Message.auth_dmarc == "pass", Message.auth_dkim == "pass"))
    if not own_sent:
        q = q.where(Message.own_sent.is_(False))
    rows = s.scalars(q.order_by(Message.date.desc().nulls_last(), Message.id.desc()).limit(limit * 4))
    return [m for m in rows if authenticated_sender(s, m, address)][:limit]


def _offered(raw: bytes, address: str) -> RecipientKey | None:
    """The key a mail offers for its sender: Autocrypt header, else an attached key."""
    from .analysis.e2e import attached_key_of, parse_autocrypt, walk
    from .parsing import raw_headers
    for name, value in raw_headers(raw):
        if name.lower() != "autocrypt":
            continue
        ac = parse_autocrypt(value)
        if ac is None or ac["addr"] != address:
            continue
        fpr = _usable(ac["keydata"])
        if fpr:
            return RecipientKey(address, ac["keydata"], fpr, "autocrypt", ac["prefer_encrypt"])
    try:
        att = attached_key_of(walk(raw if b"\r\n" in raw[:4096] else raw.replace(b"\n", b"\r\n")), address)
    except Exception:                     # noqa: BLE001 – a broken mail offers no key
        att = None
    fpr = _usable(att[0]) if att else None
    if fpr:
        return RecipientKey(address, att[0], fpr, "attached", False)
    return None


def _learned(s: Session, store, address: str) -> RecipientKey | None:
    for msg in _authenticated_mails(s, address, MAX_LEARN):
        try:
            raw = store.get(msg.sha256)
        except (FileNotFoundError, OSError):
            continue
        # the newest authenticated mail without a key ends the search (Autocrypt: key no longer offered)
        return _offered(raw, address)
    return None


def other_own_keys(s: Session, store, address: str, known: set[str]) -> list[tuple[RecipientKey, Message]]:
    """Keys offered in authenticated mails *from the user's own address* that are not
    the app's (``known``: fingerprints of the app keys and of the keys already marked
    "also mine"): the user writes from another program with its own key – mail
    encrypted only to the app key is unreadable there (R7-B1). Newest first."""
    out: dict[str, tuple[RecipientKey, Message]] = {}
    known = {f.lower() for f in known}
    for msg in _authenticated_mails(s, address, MAX_LEARN * 2, own_sent=False):
        try:
            raw = store.get(msg.sha256)
        except (FileNotFoundError, OSError):
            continue
        key = _offered(raw, address)
        if key is not None and key.fingerprint.lower() not in known and key.fingerprint not in out:
            out[key.fingerprint] = (key, msg)
    return list(out.values())[:3]


PEER_SOURCES = ("wkd", "keyserver")             # peer_key rows, best first
_TRUST = {"app": "app", "wkd": "domain", "autocrypt": "unconfirmed", "attached": "unconfirmed",
          "keyserver": "unconfirmed"}


def _candidates(s: Session, store, addr: str, directory: dict):
    """Usable keys of one address, best source first (computed one after the other)."""
    rows = directory.get(addr, [])
    for row in rows:                        # newest first; a later one only matters to a confirmed fingerprint
        if not row.extra and _usable(row.public_data):
            # the owner's keys of other programs go along, never alone (B1)
            extra = [r.public_data for r in rows if r.extra and _usable(r.public_data)]
            yield RecipientKey(addr, row.public_data, row.fingerprint, "app", True, extra=extra)
    learned = _learned(s, store, addr)
    if learned is not None:
        yield learned
    rows = s.execute(select(PeerKey.source, PeerKey.key_data).where(PeerKey.address == addr,
                                                                   PeerKey.status == "ok",
                                                                   PeerKey.source.in_(PEER_SOURCES))).all()
    for source in PEER_SOURCES:
        for src, data in rows:
            fpr = _usable(data) if src == source and data else None
            if fpr:
                yield RecipientKey(addr, data, fpr, source, False)


def find_keys(s: Session, store, addresses: list[str],
              confirmed: dict[str, str] | None = None) -> dict[str, RecipientKey | None]:
    """The key to use per address. ``confirmed``: address → fingerprint the user compared;
    a key with that fingerprint wins, another one is marked "changed". That holds for the
    app's own directory too: what the user compared weighs more than an entry another user
    of the installation made (review 8, C8-06) – such a key is no longer used unasked."""
    out: dict[str, RecipientKey | None] = {}
    confirmed = confirmed or {}
    wanted = [keystore.norm_address(a) for a in addresses if a]
    directory = keystore.directory_lookup(s, wanted)
    for addr in wanted:
        if addr in out:
            continue
        sure = (confirmed.get(addr) or "").lower()
        first = None
        for cand in _candidates(s, store, addr, directory):
            cand.trust = _TRUST.get(cand.source, "unconfirmed")
            if not sure:
                first = cand
                break
            if cand.fingerprint.lower() == sure:
                if cand.source != "app":
                    cand.trust = "confirmed"
                first = cand
                break
            if first is None:
                first = cand
                first.trust = "changed"             # not used unasked: see RecipientKey.auto_ok
        out[addr] = first
    return out


# ------------------------------------------------------------------ keys.openpgp.org
KS_HIT = timedelta(days=1)          # a found key is asked again after a day …
KS_MISS = timedelta(hours=1)        # … nothing found or not reachable after an hour
KS_PER_REQUEST = 3                  # addresses per check while writing
KS_PER_HOUR = 30                    # look-ups per user and hour
_ks_use: dict[int, list[float]] = {}
_ks_lock = threading.Lock()


def keyserver_lookup(s: Session, uid: int, addresses: list[str], fetch=None,
                     now: datetime | None = None) -> dict[str, str]:
    """Ask keys.openpgp.org for addresses without any other key (the caller checks the
    admin switch). Cached in peer_key for everybody. Returns address → ok | none | later."""
    from . import netchecks
    return _peer_lookup(s, uid, addresses, "keyserver", lambda a: netchecks.fetch_keyserver(a, fetch),
                        _ks_use, now)


WKD_HIT = timedelta(days=7)         # as the background refresh (netchecks.REFRESH)
_wkd_use: dict[int, list[float]] = {}


def wkd_lookup(s: Session, uid: int, addresses: list[str], fetch=None,
               now: datetime | None = None) -> dict[str, str]:
    """The Web Key Directory of the recipients' domains, while writing, for addresses
    without an app, Autocrypt or attached key (R7-B4; the caller checks the admin
    switch "checks.wkd"). Short time limits; cached in peer_key like the background
    refresh of senders' keys."""
    from . import netchecks
    fetcher = fetch or netchecks.wkd_quick
    return _peer_lookup(s, uid, addresses, "wkd", lambda a: netchecks.fetch_wkd(a, fetcher), _wkd_use, now,
                        hit=WKD_HIT)


def _allowed(use: dict[int, list[float]], uid: int) -> bool:
    now = time.monotonic()
    with _ks_lock:
        used = [t for t in use.get(uid, []) if now - t < 3600]
        if len(used) >= KS_PER_HOUR:
            use[uid] = used
            return False
        use[uid] = used + [now]
        return True


def _peer_lookup(s: Session, uid: int, addresses: list[str], source: str, fetch_one, use: dict,
                 now: datetime | None, hit: timedelta = KS_HIT, miss: timedelta = KS_MISS) -> dict[str, str]:
    from . import netchecks, tenancy
    now = now or datetime.now(timezone.utc)
    out: dict[str, str] = {}
    fetched = 0
    wanted = list(dict.fromkeys(keystore.norm_address(a) for a in addresses if a and "@" in a))
    for addr in wanted:
        if len(addr) > 320:
            continue
        row = s.scalar(select(PeerKey).where(PeerKey.address == addr, PeerKey.source == source))
        if row is not None:
            age = now - netchecks._aware(row.fetched_at)
            if age < (hit if row.status == "ok" else miss):
                out[addr] = "ok" if row.status == "ok" else ("none" if row.status == "none" else "later")
                continue
        if fetched >= KS_PER_REQUEST or not _allowed(use, uid):
            out[addr] = "later"
            continue
        fetched += 1
        res = fetch_one(addr)
        if res.status == "ok" and not _usable(res.key or b""):
            res = netchecks.KeyResult("none", error="kein Schlüssel zum Verschlüsseln")
        s.flush()                            # the user's own pending changes: still as that user
        with tenancy.system():
            try:
                with s.begin_nested():
                    if row is None:
                        row = PeerKey(address=addr, source=source, first_seen_at=now)
                        s.add(row)
                    row.status, row.key_data, row.fingerprint = res.status, res.key, res.fingerprint
                    row.error, row.fetched_at = (res.error or None) and res.error[:255], now
            except IntegrityError:           # looked up at the same moment by another request
                pass
        out[addr] = "ok" if res.status == "ok" else ("none" if res.status == "none" else "later")
        if res.status == "error":
            log.info("%s %s: %s", source, addr.rpartition("@")[2], res.error)
    return out


NOT_ALLOWED = "Ohne Verschlüsselung senden ist hier nicht erlaubt – die Mail wird verschlüsselt."
AUTO_OFF = "Für diese Absenderadresse ist automatisches Verschlüsseln abgeschaltet."
KEY_CHANGED = ("Ein Empfänger hat einen anderen Schlüssel als den, den du bestätigt hast – "
               "automatisch wird erst nach erneutem Bestätigen verschlüsselt.")
UNCONFIRMED = ("Ein Schlüssel stammt von keys.openpgp.org und ist unbestätigt – "
               "automatisch wird erst nach dem Bestätigen verschlüsselt.")


def plan(s: Session, store, policy: keystore.EncryptionPolicy, mode: str, sender: str,
         rcpts: list[str], has_bcc: bool, own_key: bool, unlocked: bool, own_smime: bool = False,
         auto_off: bool = False, confirmed: dict[str, str] | None = None) -> Plan:
    """What the send button will do (also shown while writing).

    ``auto_off``: the writer switched automatic encryption off for the sender address
    (only passed while the admin allows it). When the admin does not allow sending
    without encryption, "off", "sign only" and "S/MIME signature" still apply – but not
    when the mail would have been encrypted automatically: then it is encrypted.
    ``confirmed``: the writer's confirmed fingerprints (address → fingerprint)."""
    mode = mode if mode in MODES else "auto"
    if not policy.enabled:
        return Plan("plain", False, reason="Verschlüsselung ist nicht eingeschaltet.")
    if mode in ("off", "sign", "smime") and not policy.allow_plain_per_mail:
        auto = plan(s, store, policy, "auto", sender, rcpts, has_bcc, own_key, unlocked, own_smime, auto_off,
                    confirmed)
        if auto.action == "encrypt":
            auto.enforced, auto.reason = True, NOT_ALLOWED
            return auto
    if mode == "off":
        if not own_key:
            return Plan("plain", False)
        keys = find_keys(s, store, rcpts, confirmed)   # can it be encrypted after all? (one click while writing)
        missing = [a for a, k in keys.items() if k is None]
        good = {a: k for a, k in keys.items() if k is not None}
        return Plan("plain", not missing and bool(good), missing, good)
    if mode == "smime":
        return Plan("smime", own_smime, locked=not unlocked,
                    reason="" if own_smime else "Für deine Absenderadresse gibt es kein gültiges S/MIME-Zertifikat.")
    if not own_key:
        return Plan("plain", False, reason="Für deine Absenderadresse gibt es noch keinen Schlüssel.")
    if mode == "sign":
        return Plan("sign", True, locked=not unlocked)
    keys = find_keys(s, store, rcpts, confirmed)
    missing = [a for a, k in keys.items() if k is None]
    good = {a: k for a, k in keys.items() if k is not None}
    possible = not missing and bool(good)
    doubtful = [a for a, k in good.items() if not k.auto_ok]
    if mode == "encrypt":
        return Plan("encrypt", possible, missing, good,
                    "" if possible else "Für diese Empfänger fehlt ein Schlüssel.", locked=not unlocked)
    # auto: encrypt when every recipient has a key – but not when Bcc recipients would be
    # revealed (their key ids are visible in the encrypted mail)
    if possible and policy.auto_encrypt and not has_bcc and not auto_off and not doubtful:
        return Plan("encrypt", True, [], good, locked=not unlocked)
    changed = any(good[a].trust == "changed" for a in doubtful)
    reason = ("Mit Blindkopie wird nicht automatisch verschlüsselt." if possible and has_bcc else
              AUTO_OFF if possible and auto_off and policy.auto_encrypt else
              KEY_CHANGED if possible and changed and policy.auto_encrypt else
              UNCONFIRMED if possible and doubtful and policy.auto_encrypt else
              "Nicht alle Empfänger haben einen Schlüssel." if missing else "")
    return Plan("plain", possible, missing, good, reason)


# ------------------------------------------------------------------ building
def _split(data: bytes) -> tuple[list[bytes], bytes]:
    end = data.find(b"\r\n\r\n")
    head, body = data[:end], data[end + 4:]
    fields: list[bytes] = []
    for line in head.split(b"\r\n"):
        if line[:1] in (b" ", b"\t") and fields:
            fields[-1] += b"\r\n" + line
        else:
            fields.append(line)
    return fields, body


def _name(field_: bytes) -> str:
    return field_.split(b":", 1)[0].strip().lower().decode("latin-1", "replace")


def _with_params(content_type: bytes, params: str) -> bytes:
    return content_type.rstrip() + b";\r\n " + params.encode()


def _inner(fields: list[bytes], body: bytes, hp: str) -> bytes:
    """The cryptographic payload: content header fields plus protected copies (RFC 9788)."""
    content = [f for f in fields if _name(f) in ("content-type", "content-transfer-encoding")]
    content = [(_with_params(f, f'hp="{hp}"; protected-headers="v1"') if _name(f) == "content-type" else f)
               for f in content]
    protected = [f for f in fields if _name(f) in PROTECTED]
    return b"\r\n".join(content + protected) + b"\r\n\r\n" + body


def autocrypt_header(address: str, public: bytes, mutual: bool) -> bytes:
    data = base64.b64encode(public).decode()
    lines = [data[i:i + 72] for i in range(0, len(data), 72)]
    value = f"addr={address}; " + ("prefer-encrypt=mutual; " if mutual else "") + "keydata="
    return ("Autocrypt: " + value + "\r\n " + "\r\n ".join(lines)).encode()


def add_header(data: bytes, header: bytes) -> bytes:
    end = data.find(b"\r\n\r\n")
    return data[:end] + b"\r\n" + header + data[end:]


def _outer(fields: list[bytes], protect_subject: bool) -> list[bytes]:
    out = []
    for f in fields:
        name = _name(f)
        if name in CONTENT:
            continue
        if name == "subject" and protect_subject:
            out.append(b"Subject: " + HIDDEN_SUBJECT.encode())
            continue
        out.append(f)
    return out


def encrypt_mail(data: bytes, recipients: list[bytes], own_public: bytes, own_secret: bytes,
                 protect_subject: bool) -> bytes:
    """PGP/MIME encrypted and signed mail from a built (unencrypted) one."""
    fields, body = _split(data)
    inner = _inner(fields, body, "cipher")
    armored = pgpcrypt.encrypt(inner, recipients + [own_public], signer=own_secret, armor=True)
    boundary = "=_ma_enc_" + secrets.token_hex(12)
    head = _outer(fields, protect_subject) + [
        b"MIME-Version: 1.0",
        f'Content-Type: multipart/encrypted;\r\n protocol="application/pgp-encrypted";\r\n boundary="{boundary}"'
        .encode()]
    parts = (f"This is an OpenPGP/MIME encrypted message (RFC 4880 and 3156)\r\n"
             f"--{boundary}\r\nContent-Type: application/pgp-encrypted\r\n"
             f"Content-Description: PGP/MIME version identification\r\n\r\nVersion: 1\r\n\r\n"
             f"--{boundary}\r\nContent-Type: application/octet-stream; name=\"encrypted.asc\"\r\n"
             f"Content-Description: OpenPGP encrypted message\r\n"
             f"Content-Disposition: inline; filename=\"encrypted.asc\"\r\n\r\n").encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    return b"\r\n".join(head) + b"\r\n\r\n" + parts + armored.rstrip(b"\r\n").replace(b"\r\n", b"\n") \
        .replace(b"\n", b"\r\n") + tail


def sign_mail(data: bytes, own_secret: bytes) -> bytes:
    """PGP/MIME signed (not encrypted) mail; the subject stays readable."""
    fields, body = _split(data)
    signed = _inner(fields, body, "clear")
    sig = pgpcrypt.sign_detached(signed, own_secret, armor=True).replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    boundary = "=_ma_sig_" + secrets.token_hex(12)
    head = _outer(fields, False) + [
        b"MIME-Version: 1.0",
        (f'Content-Type: multipart/signed; micalg=pgp-sha512;\r\n protocol="application/pgp-signature";'
         f'\r\n boundary="{boundary}"').encode()]
    return (b"\r\n".join(head) + b"\r\n\r\n" + f"--{boundary}\r\n".encode() + signed +
            f"\r\n--{boundary}\r\nContent-Type: application/pgp-signature; name=\"signature.asc\"\r\n"
            f"Content-Disposition: attachment; filename=\"signature.asc\"\r\n\r\n".encode() +
            sig.rstrip(b"\r\n") + f"\r\n--{boundary}--\r\n".encode())


def smime_sign_mail(data: bytes, public: bytes, secret: bytes) -> bytes:
    """S/MIME signed (multipart/signed, RFC 8551) with the user's own certificate."""
    from . import smimecrypt
    fields, body = _split(data)
    return smimecrypt.signed_mail(_outer(fields, False), _inner(fields, body, "clear"), public, secret)


def own_smime(s: Session, uid: int, address: str):
    """The user's valid S/MIME certificate for an address (newest first)."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    for k in keystore.active_keys(s, uid, address, kind="smime"):
        exp = k.expires_at
        if exp is not None and exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp is None or exp > now:
            return k
    return None


def own_key(s: Session, uid: int, address: str):
    keys = keystore.active_keys(s, uid, address)
    return keys[0] if keys else None
