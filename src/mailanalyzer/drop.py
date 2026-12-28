"""Files the users of one installation hand each other (shown as "Shuttle").

A file does not travel as a mail attachment: it lies encrypted in the store
(dropstore.py) until its time is over, and whoever it was sent to fetches it
from the app.

Who sees what follows the rule of shared contacts: nobody reads another user's
rows. A transfer and its files are the sender's rows (``DropTransfer``,
``DropFile``). Everybody it concerns – the sender too – has a ``DropItem`` of
their own with a copy of what lists show. The line between users is crossed on
purpose in a few places only, each in system context: writing the receivers'
rows when a transfer is sent, changed or removed; reading the sender's file
row for a receiver who has an item for it (``open_file``); the names of the
other users; and the totals of the installation.

The key of a file is random and stored wrapped with the app key (secretbox),
like the passwords of the mailboxes: the store alone – a disk, later a cloud
folder – holds nothing readable, not even names.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import threading
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from . import dropblock, dropremote, dropscan, dropstore, dropview, secretbox, tenancy
from .dropstore import CHUNK, DirStore, StoreError
from .dropremote import LoginRefused, RemoteError
from .models import AppUser, Draft, DropFile, DropItem, DropLog, DropTransfer, Setting, UserSetting, utcnow

log = logging.getLogger(__name__)

MB = 1024 * 1024
MAX_FILES = 200                 # in one transfer
MAX_BUILDING = 20               # unfinished transfers of one user
MAX_RECIPIENTS = 50
MAX_NOTE = 2000
BUILD_HOURS = 24                # an unfinished transfer is kept this long
ORPHAN_SECONDS = 24 * 3600      # pieces nothing points to, before they are swept
PURGE_SECONDS = 3600
DAY_CHOICES = (1, 3, 7, 14, 30, 60, 90, 180, 365)
REMOTE_KEY = "drop_remote"      # Setting: how the WebDAV store did last (for admins)
INSTALL_KEY = "drop_install"    # Setting: what in a WebDAV store is this installation's (see install())
OFFLOAD_SECONDS = 20            # how often the worker looks for files to copy to the store
REFUSED_SECONDS = 6 * 3600      # a refused login is tried again by itself only this rarely
SWEEP_SECONDS = 600             # … and for leftovers in the store
PARALLEL = 4                    # objects on their way to the store at one time
READ_STEP = timedelta(hours=1)  # "last fetched" is written down at most this often
MUTED_KEY = "drop_muted"        # UserSetting: senders whose transfers arrive without a notification
LOG_SHOWN = 50

REASONS = {
    "off": "Shuttle ist ausgeschaltet.",
    "login": "Shuttle braucht Benutzerkonten mit Anmeldung.",
    "mailbox": "Shuttle ruht, solange kein Postfach eingerichtet ist.",
}
REMOTE_DOWN = "Die Datei liegt im Cloud-Speicher, und der ist gerade nicht erreichbar. Versuch es später noch einmal."
STORE_REASONS = {
    "gone": "Der Speicher für Shuttle ist gerade nicht erreichbar. Vorhandene Dateien sind wieder da, sobald er angeschlossen ist.",
    "unwritable": "In den Speicher für Shuttle kann nicht geschrieben werden.",
}


class DropError(ValueError):
    pass


class NotFound(DropError):
    def __init__(self) -> None:
        super().__init__("Nicht gefunden")


class Refused(DropError):
    """Shuttle does not take this file; ``params`` fill the text (what pattern, what kind)."""

    def __init__(self, text: str, **params) -> None:
        super().__init__(text)
        self.params = params


class Blocked(DropError):
    """Nobody gets this file any more: an online database knows it as malware."""

    def __init__(self) -> None:
        super().__init__(BLOCKED)


BLOCKED = "Diese Datei ist gesperrt: Eine Online-Datenbank kennt sie als Schadsoftware."
NAME_REFUSED = "Dateien dieser Art nimmt Shuttle nicht an (Muster {pattern})."
CONTENT_REFUSED = ("Programme nimmt Shuttle nicht an. Diese Datei ist ihrem Inhalt nach eines, "
                   "auch wenn ihr Name etwas anderes sagt.")


def message(exc: Exception, lang: str) -> str:
    """What an error says to the user, in their language."""
    from .i18n import t
    params = {k: (t(v, lang) if k == "kind" else v) for k, v in getattr(exc, "params", {}).items()}
    return t(str(exc), lang, **params)


@dataclass(frozen=True)
class Opened:
    """A file somebody may read, with all it takes to read it without the database."""
    token: str
    name: str
    mime: str
    size: int
    key: bytes
    store_id: str
    chunk_size: int
    chunks: int
    place: str = "local"


# ------------------------------------------------------------------ helpers
def why_not(config, mode: str) -> str | None:
    """Why the installation offers no Shuttle – a key of REASONS, or None when it does."""
    if not config.drop.enabled:
        return "off"
    if mode != "session":
        return "login"
    if not config.all_accounts:
        return "mailbox"
    return None


def store_for(config) -> DirStore:
    return DirStore(config.drop_dir)


def remote_for(config):
    """The WebDAV store of the settings, or None. (Tests put their own in here.)"""
    return dropremote.from_config(config.drop)


def cached_bytes(s: Session) -> int:
    """Bytes of all users' files that lie in the directory."""
    with tenancy.system():
        return int(s.scalar(select(func.coalesce(func.sum(DropFile.size), 0)).where(DropFile.place != "remote")) or 0)


def make_room(s: Session, config, store: DirStore, need: int) -> None:
    """With a WebDAV store, the directory holds at most ``cache_mb``: files that are in the
    store too leave it, those not fetched for longest first. Files still on their way to the
    store stay – if they fill the directory, the newcomer has to wait."""
    limit = config.drop.cache_mb * MB
    if need > limit:
        raise DropError("Die Datei ist größer als der Zwischenspeicher von Shuttle.")
    used = cached_bytes(s)
    if used + need <= limit:
        return
    with tenancy.system():
        rows = s.scalars(select(DropFile).where(DropFile.place == "both")
                         .order_by(func.coalesce(DropFile.read_at, DropFile.created_at), DropFile.id)).all()
        for f in rows:
            store.evict(f.store_id)        # the pieces; the small pictures of the file stay
            f.place = "remote"
            used -= f.size
            if used + need <= limit:
                s.flush()
                return
        s.flush()
    raise DropError("Der Zwischenspeicher von Shuttle ist gerade voll, weil noch Dateien in den Cloud-Speicher "
                    "übertragen werden. Versuch es in ein paar Minuten noch einmal.")


def store_state(s: Session, store: DirStore) -> str | None:
    """None, or why the store cannot be used right now (a key of STORE_REASONS)."""
    with tenancy.system():
        have = bool(s.scalar(select(func.count()).select_from(DropFile).where(DropFile.received > 0)))
    return store.state(have)


def _me() -> int:
    return tenancy.owner_default()


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _token() -> str:
    return secrets.token_urlsafe(16)


def _key(config) -> bytes:
    return secretbox.load_key(config.data_dir)


def _wrap(config, token: str, key: bytes) -> str:
    return secretbox.encrypt(_key(config), base64.b64encode(key).decode(), f"drop:{token}")


def _unwrap(config, token: str, box: str) -> bytes:
    try:
        return base64.b64decode(secretbox.decrypt(_key(config), box, f"drop:{token}"))
    except secretbox.SecretError as exc:
        raise DropError("Die Datei lässt sich nicht mehr entschlüsseln.") from exc


def clean_name(name: str) -> str:
    """The file's name as it is kept: no path, no control characters, not endless."""
    name = unicodedata.normalize("NFC", str(name or "")).replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if ch.isprintable() and unicodedata.category(ch) not in ("Cf", "Zl", "Zp"))
    name = name.strip().strip(".").strip()
    if len(name) > 200:
        stem, dot, ext = name.rpartition(".")
        name = (stem[:200 - len(ext) - 1] + "." + ext) if dot and 0 < len(ext) <= 12 else name[:200]
    return name or "Datei"


def _labels(s: Session, ids: list[int]) -> dict[int, str]:
    """Names of active users (the other users' rows: system context)."""
    if not ids:
        return {}
    with tenancy.system():
        rows = s.scalars(select(AppUser).where(AppUser.id.in_(ids), AppUser.disabled_at.is_(None))).all()
        return {u.id: (u.label or "")[:120] for u in rows}


def peers(s: Session) -> list[dict]:
    """The other users of the installation: whom a file can be sent to."""
    me = _me()
    with tenancy.system():
        users = list(s.scalars(select(AppUser).where(AppUser.id != me, AppUser.disabled_at.is_(None))
                               .order_by(func.lower(AppUser.display_name), AppUser.username)))
        return [{"id": u.id, "name": (u.label or "")[:120], "avatar": u.avatar} for u in users]


def _note(s: Session, owner_id: int, what: str, token: str = "", file_name: str = "", size: int = 0,
          peer_name: str = "") -> None:
    s.add(DropLog(owner_id=owner_id, what=what, token=token, file_name=file_name[:255], size=size,
                  peer_name=peer_name[:120]))


# ------------------------------------------------------------------- limits
def limit_for(config, uid: int) -> int:
    """Bytes a user may have given out at one time."""
    return int(config.drop.user_mb.get(uid, config.drop.max_user_mb)) * MB


def used(s: Session) -> int:
    """Bytes of my files that lie in the store or are on their way there."""
    return int(s.scalar(select(func.coalesce(func.sum(DropFile.size), 0)).where(DropFile.owner_id == _me())) or 0)


def used_total(s: Session) -> int:
    with tenancy.system():
        return int(s.scalar(select(func.coalesce(func.sum(DropFile.size), 0))) or 0)


def limits(s: Session, config) -> dict:
    d = config.drop
    return {"max_file": d.max_file_mb * MB, "max_user": limit_for(config, _me()), "used": used(s),
            "default_days": d.default_days, "max_days": d.max_days,
            # the usual steps up to the longest term, and always that term and the usual one themselves
            "days": sorted({n for n in DAY_CHOICES if n <= d.max_days} | {d.max_days, d.default_days}),
            "blocked": dropblock.patterns(config),
            "chunk": CHUNK, "max_files": MAX_FILES}


def _days(config, days) -> int:
    try:
        days = int(days) if days not in (None, "") else config.drop.default_days
    except (TypeError, ValueError):
        raise DropError("Die Frist ist keine Zahl von Tagen.") from None
    if not 1 <= days <= config.drop.max_days:
        raise DropError("Die Frist liegt außerhalb dessen, was hier erlaubt ist.")
    return days


# ------------------------------------------------------- building a transfer
def create(s: Session, config, recipients: list, note: str = "", days=None) -> DropTransfer:
    me = _me()
    try:
        ids = sorted({int(r) for r in recipients or []})
    except (TypeError, ValueError):
        raise DropError("Empfänger nicht gefunden") from None
    if not ids:
        raise DropError("Bitte wähle mindestens einen Empfänger.")
    if me in ids or len(ids) > MAX_RECIPIENTS or set(_labels(s, ids)) != set(ids):
        raise DropError("Empfänger nicht gefunden")
    _one_at_a_time(s)
    building = s.scalar(select(func.count()).select_from(DropTransfer).where(
        DropTransfer.owner_id == me, DropTransfer.state == "building")) or 0
    if building >= MAX_BUILDING:
        raise DropError("Du hast zu viele angefangene Sendungen. Schließe eine ab oder verwirf sie.")
    row = DropTransfer(token=_token(), recipients=ids, note=str(note or "").strip()[:MAX_NOTE],
                       days=_days(config, days))
    s.add(row)
    s.flush()
    return row


def building(s: Session, token: str) -> DropTransfer:
    """My transfer that is still being put together."""
    row = s.scalar(select(DropTransfer).where(DropTransfer.token == token, DropTransfer.owner_id == _me(),
                                              DropTransfer.state == "building"))
    if row is None:
        raise NotFound()
    return row


def _one_at_a_time(s: Session) -> None:
    """Until the end of the transaction nobody else passes here: what is counted before a row
    is written (room, number of files and transfers) cannot be passed by requests at the same
    moment (SR8b G8-03). PostgreSQL only; SQLite writes one at a time anyway."""
    if s.get_bind().dialect.name == "postgresql":
        s.execute(text("SELECT pg_advisory_xact_lock(1397250124)"))


def add_file(s: Session, config, store: DirStore, transfer: DropTransfer, name: str, size) -> DropFile:
    d = config.drop
    try:
        size = int(size)
    except (TypeError, ValueError):
        raise DropError("Die Größe der Datei fehlt.") from None
    if size <= 0:
        raise DropError("Die Datei ist leer.")
    pattern = dropblock.match(config, clean_name(name))
    if pattern:
        raise Refused(NAME_REFUSED, pattern=pattern)
    if size > d.max_file_mb * MB:
        raise DropError("Die Datei ist größer, als hier für eine Datei erlaubt ist.")
    _one_at_a_time(s)
    s.refresh(transfer)
    if len(transfer.files) >= MAX_FILES:
        raise DropError("So viele Dateien passen nicht in eine Sendung.")
    if used(s) + size > limit_for(config, transfer.owner_id):
        raise DropError("Dafür reicht dein Platz in Shuttle nicht. Lösche eine ältere Sendung oder warte, bis eine abläuft.")
    if used_total(s) + size > d.max_total_mb * MB:
        raise DropError("Shuttle ist auf dieser Installation gerade voll.")
    why = store_state(s, store)
    if why is not None:
        raise DropError(STORE_REASONS[why])
    if d.remote:
        make_room(s, config, store, size)
    free = store.free()         # None: the system cannot tell here – then the limits above are what holds
    if free is not None and free - size < d.min_free_mb * MB:
        raise DropError("Auf dem Speicher für Shuttle ist zu wenig Platz frei.")
    token = _token()
    row = DropFile(transfer=transfer, token=token, store_id=new_store_id(s), name=clean_name(name), size=size,
                   key_box=_wrap(config, token, dropstore.new_key()), chunk_size=CHUNK,
                   chunks=(size + CHUNK - 1) // CHUNK)
    s.add(row)
    s.flush()
    return row


def my_file(s: Session, token: str, uploading: bool = True) -> DropFile:
    """A file of mine in a transfer I am still putting together."""
    row = s.scalar(select(DropFile).join(DropTransfer).where(
        DropFile.token == token, DropFile.owner_id == _me(), DropTransfer.state == "building"))
    if row is None or (uploading and row.state != "uploading"):
        raise NotFound()
    return row


def put_chunk(s: Session, config, store: DirStore, file: DropFile, index: int, data: bytes,
              sha256: str | None = None) -> int:
    """Takes piece ``index``. Pieces come in order; one that is already there is simply
    acknowledged, so a sender who did not hear the answer can send it again."""
    if index < 0 or index >= file.chunks:
        raise DropError("Dieses Stück gehört nicht zur Datei.")
    if index < file.received:
        return file.received
    if index != file.received:
        raise DropError("Die Stücke müssen der Reihe nach kommen.")
    want = min(file.chunk_size, file.size - index * file.chunk_size)
    if len(data) != want:
        raise DropError("Das Stück hat nicht die erwartete Größe.")
    if sha256 and hashlib.sha256(data).hexdigest() != sha256.strip().lower():
        raise DropError("Das Stück ist beschädigt angekommen. Bitte noch einmal senden.")
    if index == 0 and config.drop.block:
        kind = dropblock.content(data[:1 << 20])
        if kind:        # before anything of it is stored
            raise Refused(CONTENT_REFUSED, kind=kind)
    key = _unwrap(config, file.token, file.key_box)
    try:
        store.put(file.store_id, index, dropstore.seal(key, file.token, index, file.chunks, data))
    except OSError as exc:
        log.warning("shuttle: a piece could not be stored: %s", exc)
        raise DropError(STORE_REASONS["gone"]) from exc
    file.received = index + 1
    return file.received


def finish_file(s: Session, file: DropFile, config=None, store: DirStore | None = None) -> None:
    if file.received != file.chunks:
        raise DropError("Die Datei ist noch nicht vollständig angekommen.")
    file.state = "ready"
    if config is not None and store is not None:
        look(config, store, file)


THUMB, VIEW = -1, -2        # what a sealed picture is bound to, in place of the number of pieces


def look(config, store: DirStore, file: DropFile) -> None:
    """What kind of file this is, by its first bytes – and, for a picture, a small one of it.
    Never in the way of the upload: a file the app cannot read is a file to download."""
    try:
        key = _unwrap(config, file.token, file.key_box)
        head = next(dropstore.read(store, key, file.token, file.store_id, file.size, file.chunk_size, file.chunks,
                                   0, 63), b"")
        file.mime = dropview.sniff(head)
        if not config.drop.preview or not dropview.wants_picture(file.mime, file.size):
            return
        raw = b"".join(dropstore.read(store, key, file.token, file.store_id, file.size, file.chunk_size, file.chunks))
        small, shown = dropview.render(raw, file.mime)
        for name, bound, data in (("thumb", THUMB, small), ("view", VIEW, shown)):
            if data:
                store.put_extra(file.store_id, name, dropstore.seal(key, file.token, file.chunks, bound, data))
        file.has_thumb, file.has_view = bool(small), bool(shown)
    except Exception:       # noqa: BLE001
        log.exception("shuttle: looking at a file")


def picture(s: Session, config, store: DirStore, token: str, file_token: str, which: str) -> bytes:
    """The small picture ("thumb") of a file of a transfer I have an item for, or the picture
    shown instead of it ("view"). They lie in the directory, never in the WebDAV store."""
    mine = item(s, token)
    column, bound = (DropFile.has_thumb, THUMB) if which == "thumb" else (DropFile.has_view, VIEW)
    with tenancy.system():
        row = s.execute(select(column, DropFile.token, DropFile.key_box, DropFile.chunks, DropFile.store_id,
                               DropFile.scan).join(DropTransfer).where(
            DropFile.transfer_id == mine.transfer_id, DropFile.token == file_token, DropFile.state == "ready",
            DropTransfer.state == "ready")).first()
    if row is not None and row.scan == "bad":
        raise Blocked()                 # as the file itself (SR8b G8-02)
    sealed = store.get_extra(row.store_id, "thumb" if which == "thumb" else "view") if row is not None and row[0] else None
    if sealed is None:
        raise NotFound()
    try:
        return dropstore.unseal(_unwrap(config, row.token, row.key_box), row.token, row.chunks, bound, sealed)
    except StoreError:
        raise NotFound() from None


def files_of(s: Session, config, token: str) -> list[Opened]:
    """Every file of a transfer I have an item for (for "all of them as one archive")."""
    mine = item(s, token)
    return [open_file(s, config, token, f["token"]) for f in (mine.summary or {}).get("files", [])
            if not f.get("blocked")]


def drop_file(s: Session, file: DropFile) -> list[str]:
    """Takes a file out of a transfer that is still being put together. Returns what to
    remove from the store once this is committed."""
    ids = [file.store_id]
    file.transfer.files.remove(file)
    return ids


def send(s: Session, config, transfer: DropTransfer, tell: bool = True) -> DropItem:
    """The transfer is complete: from now on its receivers see it, and its time runs.
    ``tell``: with a notification for each receiver (not where a mail of its own tells them)."""
    if not transfer.files:
        raise DropError("Die Sendung enthält noch keine Datei.")
    if any(f.state != "ready" for f in transfer.files):
        raise DropError("Noch sind nicht alle Dateien vollständig hochgeladen.")
    me = transfer.owner_id
    names = _labels(s, [me, *transfer.recipients])
    to = [uid for uid in transfer.recipients if uid in names]
    if not to:
        raise DropError("Empfänger nicht gefunden")
    now = utcnow()
    transfer.state, transfer.sent_at = "ready", now
    transfer.expires_at = now + timedelta(days=transfer.days)
    show = config.drop.preview
    files = [{"token": f.token, "name": f.name, "size": f.size, "mime": f.mime, "thumb": bool(f.has_thumb),
              "view": dropview.view_kind(f.mime, f.size, bool(f.has_view)) if show else ""}
             for f in transfer.files]
    summary = {"files": files, "note": transfer.note, "to": [{"id": uid, "name": names[uid]} for uid in to],
               "from": names.get(me, "")}
    mine = DropItem(owner_id=me, transfer_id=transfer.id, token=transfer.token, role="sender", summary=summary,
                    expires_at=transfer.expires_at)
    s.add(mine)
    total = sum(f.size for f in transfer.files)
    label = files[0]["name"] if len(files) == 1 else ""
    _note(s, me, "sent", transfer.token, label, total, ", ".join(names[uid] for uid in to))
    with tenancy.system():
        for uid in to:
            s.add(DropItem(owner_id=uid, transfer_id=transfer.id, token=transfer.token, role="recipient",
                           peer_id=me, peer_name=names.get(me, ""), summary=summary,
                           expires_at=transfer.expires_at))
            _note(s, uid, "received", transfer.token, label, total, names.get(me, ""))
        s.flush()
        quiet = {uid for uid, value in s.execute(select(UserSetting.owner_id, UserSetting.value).where(
            UserSetting.key == MUTED_KEY, UserSetting.owner_id.in_(to))).all() if me in ((value or {}).get("ids") or [])}
    if tell:
        _tell(s, [uid for uid in to if uid not in quiet], transfer.token, names.get(me, ""), len(files), label)
    return mine


def _tell(s: Session, to: list[int], token: str, sender: str, count: int, label: str) -> None:
    """A notification for each receiver. Never in the way of the transfer itself."""
    from . import notify
    for uid in to:
        try:
            notify.enqueue(s, uid, "drop", f"drop:{token}:{uid}",
                           {"name": sender, "files": count, "file": label[:120], "token": token})
        except Exception:       # noqa: BLE001 – the files are there, the notification is a courtesy
            log.exception("notification about shared files")


def muted(s: Session) -> list[int]:
    """Senders whose transfers reach me without a notification."""
    row = s.get(UserSetting, (_me(), MUTED_KEY))
    return [int(x) for x in ((row.value or {}).get("ids") or [])] if row is not None else []


def mute(s: Session, peer_id: int, on: bool = True) -> list[int]:
    from .settings import set_user_value
    ids = set(muted(s))
    if on:
        if peer_id not in _labels(s, [peer_id]) or peer_id == _me():
            raise NotFound()
        ids.add(peer_id)
    else:
        ids.discard(peer_id)
    set_user_value(s, MUTED_KEY, {"ids": sorted(ids)} if ids else None)
    return sorted(ids)


def set_mail(s: Session, token: str, msgid: str) -> None:
    """The mail that tells the receivers about a transfer: remembered with everybody's item,
    so the app shows the files right under that mail."""
    msgid = (msgid or "").strip()[:998]
    row = s.scalar(select(DropTransfer).where(DropTransfer.token == token, DropTransfer.owner_id == _me()))
    if row is None or not msgid:
        return
    row.mail_id = msgid
    with tenancy.system():
        s.execute(update(DropItem).where(DropItem.transfer_id == row.id).values(mail_id=msgid))


def for_mail(s: Session, msgid: str | None, now: datetime | None = None) -> DropItem | None:
    """My item for the transfer a mail is about – found by what the app wrote down when the
    mail was sent, never by anything the mail says about itself beyond its Message-ID."""
    bare = (msgid or "").strip().strip("<>")
    if not bare:
        return None
    return s.scalar(select(DropItem).where(DropItem.owner_id == _me(), DropItem.mail_id.in_([bare, f"<{bare}>"]),
                                           DropItem.hidden.is_(False), DropItem.expires_at > (now or utcnow()))
                    .order_by(DropItem.id.desc()))


def mail_text(lang: str, sender: str, files: list[dict], note: str, until: datetime, url: str, fmt_size,
              site: str = "") -> tuple[str, str]:
    """Subject and text of the mail that tells the receivers about a transfer."""
    from .i18n import t
    count = len(files)
    subject = (t("Shuttle: {name}", lang, name=files[0]["name"]) if count == 1
               else t("Shuttle: {n} Dateien", lang, n=count))
    lines = [note.strip(), ""] if note.strip() else []
    total = fmt_size(sum(int(f.get("size") or 0) for f in files))
    lines.append(t("{name} hat dir eine Datei über Shuttle bereitgestellt:", lang, name=sender) if count == 1
                 else t("{name} hat dir {n} Dateien über Shuttle bereitgestellt ({size}):", lang, name=sender,
                        n=count, size=total))
    lines += [f"  - {f['name']} ({fmt_size(int(f.get('size') or 0))})" for f in files[:50]]
    if count > 50:
        lines.append("  - …")
    when = _aware(until).astimezone().strftime("%d.%m.%Y" if lang == "de" else "%Y-%m-%d")
    lines += ["", t("Verfügbar bis: {date}", lang, date=when), t("Öffnen: {url}", lang, url=url), "",
              t("Der Link führt zu {site} und verlangt deine Anmeldung dort. Die Dateien liegen nicht in dieser Mail.",
                lang, site=site or "mail-analyzer")]
    return subject, "\n".join(lines) + "\n"


def card(s: Session, config, msg, now: datetime | None = None) -> dict | None:
    """What the reading view shows under a mail that is about a transfer: my item for it.
    Only where the mail fits what the app wrote down – its Message-ID, and its sender is the
    user who sent the transfer (for the sender: their own sent copy)."""
    if msg is None or not config.drop.enabled:
        return None
    mine = for_mail(s, getattr(msg, "message_id", None), now)
    if mine is None:
        return None
    if mine.role == "sender":
        if not getattr(msg, "own_sent", False):
            return None
    elif mine.peer_id is None or user_of(config, getattr(msg, "from_addr", "") or "") != mine.peer_id:
        return None
    summary = mine.summary or {}
    left = _aware(mine.expires_at) - (now or utcnow())
    return {"token": mine.token, "role": mine.role, "from": summary.get("from", ""), "files": summary.get("files", []),
            "expires": mine.expires_at, "days_left": time_left(left)[0],
            "hours_left": time_left(left)[1], "preview": config.drop.preview}


def time_left(left: timedelta) -> tuple[int, int]:
    """(days, hours) still to go, rounded: seven days chosen a second ago are seven, not six (SR8b K8-02)."""
    seconds = max(left.total_seconds(), 0)
    return int(seconds / 86400 + 0.5), int(seconds / 3600 + 0.5)


def waiting(s: Session, now: datetime | None = None) -> int:
    """How many transfers lie ready for me that I have not fetched anything of yet."""
    return int(s.scalar(select(func.count()).select_from(DropItem).where(
        DropItem.owner_id == _me(), DropItem.role == "recipient", DropItem.hidden.is_(False),
        DropItem.first_loaded_at.is_(None), DropItem.expires_at > (now or utcnow()))) or 0)


def history(s: Session, most: int = LOG_SHOWN) -> list[DropLog]:
    return list(s.scalars(select(DropLog).where(DropLog.owner_id == _me()).order_by(DropLog.id.desc()).limit(most)))


def draft_tokens(s: Session) -> set[str]:
    """The transfers that hold the files of a mail being written (of every user: system context)."""
    with tenancy.system():
        return {x for x in s.scalars(select(Draft.drop_token).where(Draft.drop_token.is_not(None))) if x}


def unfinished(s: Session) -> list[DropTransfer]:
    """What I started and did not send (the page was closed while files were on their way).
    Not the files of a mail I am writing: those belong to the draft."""
    drafts = draft_tokens(s)
    return [row for row in s.scalars(select(DropTransfer).where(DropTransfer.owner_id == _me(),
                                                                DropTransfer.state == "building")
                                     .order_by(DropTransfer.id.desc()))
            if row.token not in drafts and row.recipients]       # without receivers: the one the form fills


def address_of(config, uid: int) -> str | None:
    """The address a user gets mail about a transfer at: that of their first mailbox."""
    for acc in config.all_accounts:
        if acc.owner_id == uid and acc.enabled and acc.identities:
            return acc.identities[0].address
    return None


def user_of(config, address: str) -> int | None:
    """Whose mailbox an address is – a user of this installation, or nobody's."""
    address = (address or "").strip().lower()
    for acc in config.all_accounts:
        if acc.enabled and any(i.address.lower() == address for i in acc.identities):
            return acc.owner_id
    return None


# ------------------------------------------------------ from the mail editor
PREFS_KEY = "drop_prefs"
MODES = ("always", "large", "never")


REMIND_DAYS = 2                 # how long before the end a user is reminded, unless they chose
REMIND_MAX = 7


def _prefs_of(value) -> dict:
    value = value or {}
    mode = value.get("mode")
    days = value.get("remind_days")
    return {"mode": mode if mode in MODES else "always", "names": value.get("names") is not False,
            "remind": value.get("remind") is not False,
            "remind_days": days if isinstance(days, int) and not isinstance(days, bool) and 1 <= days <= REMIND_MAX
            else REMIND_DAYS}


_PREFS_DEFAULT = _prefs_of(None)


def prefs(s: Session) -> dict:
    """How I want the files of my mails to travel. ``mode``: always by Shuttle where that is
    possible | only what is too large for a mail | never by itself. ``names``: whether the
    mail about the files lists their names. ``remind``, ``remind_days``: whether I am told
    before a transfer ends, and how many days before."""
    row = s.get(UserSetting, (_me(), PREFS_KEY))
    return _prefs_of(row.value if row is not None else None)


def set_prefs(s: Session, mode: str | None = None, names: bool | None = None, remind: bool | None = None,
              remind_days=None) -> dict:
    from .settings import set_user_value
    now = prefs(s)
    if mode is not None:
        if mode not in MODES:
            raise DropError("Diese Auswahl gibt es nicht.")
        now["mode"] = mode
    if names is not None:
        now["names"] = bool(names)
    if remind is not None:
        now["remind"] = bool(remind)
    if remind_days is not None:
        try:
            days = int(remind_days)
        except (TypeError, ValueError):
            days = 0
        if not 1 <= days <= REMIND_MAX:
            raise DropError("Diese Auswahl gibt es nicht.")
        now["remind_days"] = days
    set_user_value(s, PREFS_KEY, None if now == _PREFS_DEFAULT else now)
    return now


def users_for(config, addresses: list[str]) -> list[int] | None:
    """The users behind the recipients of a mail, without me. None when one of the addresses
    is nobody's mailbox here, or when nobody else is among them: then files cannot go by
    Shuttle."""
    me, ids = _me(), set()
    for address in addresses:
        uid = user_of(config, address)
        if uid is None:
            return None
        ids.add(uid)
    ids.discard(me)
    return sorted(ids) if ids and len(ids) <= MAX_RECIPIENTS else None


def form_transfer(s: Session) -> DropTransfer | None:
    """The transfer my Shuttle page fills, if there is one."""
    drafts = draft_tokens(s)
    return next((t for t in s.scalars(select(DropTransfer).where(
        DropTransfer.owner_id == _me(), DropTransfer.state == "building").order_by(DropTransfer.id.desc()))
        if not t.recipients and t.token not in drafts), None)


def open_form(s: Session, config) -> DropTransfer:
    """The transfer the Shuttle page uploads into while its form is still being filled in:
    one per user, without receivers yet (they are named when it is sent). What is left in it
    from a page that was closed in the middle of an upload goes; complete files stay."""
    row = form_transfer(s)
    if row is None:
        return for_draft(s, config, None, make=True)
    row.created_at = utcnow()           # in use: a day from now, not from when it was first opened
    return row


def address(s: Session, config, transfer: DropTransfer, recipients, note: str = "", days=None) -> None:
    """Who gets a transfer, the sentence that goes with it and its term – named when it is sent."""
    me = _me()
    try:
        ids = sorted({int(r) for r in recipients or []})
    except (TypeError, ValueError):
        raise DropError("Empfänger nicht gefunden") from None
    if not ids:
        raise DropError("Bitte wähle mindestens einen Empfänger.")
    if me in ids or len(ids) > MAX_RECIPIENTS or set(_labels(s, ids)) != set(ids):
        raise DropError("Empfänger nicht gefunden")
    transfer.recipients, transfer.note, transfer.days = ids, str(note or "").strip()[:MAX_NOTE], _days(config, days)


def for_draft(s: Session, config, token: str | None, make: bool = False) -> DropTransfer | None:
    """The transfer that holds the files of a mail being written."""
    if token:
        row = s.scalar(select(DropTransfer).where(DropTransfer.token == token, DropTransfer.owner_id == _me(),
                                                  DropTransfer.state == "building"))
        if row is not None:
            return row
    if not make:
        return None
    _one_at_a_time(s)
    building = s.scalar(select(func.count()).select_from(DropTransfer).where(
        DropTransfer.owner_id == _me(), DropTransfer.state == "building")) or 0
    if building >= MAX_BUILDING:
        raise DropError("Du hast zu viele angefangene Sendungen. Schließe eine ab oder verwirf sie.")
    row = DropTransfer(token=_token(), recipients=[], note="", days=config.drop.default_days)
    s.add(row)
    s.flush()
    return row


def take(s: Session, config, store: DirStore, transfer: DropTransfer, name: str, data: bytes) -> DropFile:
    """A file the app already holds (an attachment of a draft) becomes a file of a transfer."""
    file = add_file(s, config, store, transfer, name, len(data))
    for index in range(file.chunks):
        put_chunk(s, config, store, file, index, data[index * CHUNK:(index + 1) * CHUNK])
    finish_file(s, file, config, store)
    return file


def content(config, store: DirStore, file: DropFile) -> bytes:
    """A whole file of mine, in memory – only for small ones (a file that goes back into a mail)."""
    key = _unwrap(config, file.token, file.key_box)
    try:
        return b"".join(dropstore.read(store, key, file.token, file.store_id, file.size, file.chunk_size,
                                       file.chunks, 0, None, get=source(config, store, file)))
    except (StoreError, OSError) as exc:
        raise DropError(REMOTE_DOWN) from exc


def release(s: Session, config, transfer: DropTransfer, recipients: list[int], days) -> DropItem:
    """The mail the files belong to is sent: the transfer goes to the users among its
    recipients. No notification of its own – the mail is what tells them."""
    if set(_labels(s, recipients)) != set(recipients) or not recipients or _me() in recipients:
        raise DropError("Empfänger nicht gefunden")
    transfer.recipients, transfer.days = sorted(recipients), _days(config, days)
    return send(s, config, transfer, tell=False)


def recall(s: Session, token: str) -> bool:
    """Sending the mail was undone: the transfer is one being put together again, and nobody
    sees it any more."""
    row = s.scalar(select(DropTransfer).where(DropTransfer.token == token, DropTransfer.owner_id == _me(),
                                              DropTransfer.state == "ready"))
    if row is None:
        return False
    with tenancy.system():
        s.execute(delete(DropItem).where(DropItem.transfer_id == row.id))
        s.execute(delete(DropLog).where(DropLog.token == token, DropLog.what.in_(("sent", "received"))))
    row.state, row.sent_at, row.expires_at, row.mail_id, row.recipients = "building", None, None, None, []
    return True


def mail_block(lang: str, files: list[dict], until: datetime, url: str, fmt_size, site: str = "",
               names: bool = True) -> tuple[str, str]:
    """What a mail from the editor says about the files that travel by Shuttle: as text and as
    formatted text (for a mail written with formatting)."""
    from html import escape

    from .i18n import t
    count, total = len(files), fmt_size(sum(int(f.get("size") or 0) for f in files))
    head = (t("Zu dieser Mail gehört eine Datei, bereitgestellt über Shuttle:", lang) if count == 1
            else t("Zu dieser Mail gehören {n} Dateien ({size}), bereitgestellt über Shuttle:", lang, n=count, size=total))
    if not names:
        head = (t("Zu dieser Mail gehört eine Datei ({size}), bereitgestellt über Shuttle.", lang, size=total) if count == 1
                else t("Zu dieser Mail gehören {n} Dateien ({size}), bereitgestellt über Shuttle.", lang, n=count, size=total))
    listed = [f"{f['name']} ({fmt_size(int(f.get('size') or 0))})" for f in files[:50]] if names else []
    if names and count > 50:
        listed.append("…")
    when = t("Verfügbar bis: {date}", lang,
             date=_aware(until).astimezone().strftime("%d.%m.%Y" if lang == "de" else "%Y-%m-%d"))
    foot = t("Der Link führt zu {site} und verlangt deine Anmeldung dort. Die Dateien liegen nicht in dieser Mail.",
             lang, site=site or "mail-analyzer")
    text = "\n".join(["", "– – –", head, *[f"  - {x}" for x in listed], "", when, t("Öffnen: {url}", lang, url=url), "", foot]) + "\n"
    html = ("<hr><p>" + escape(head) + "</p>"
            + ("<ul>" + "".join(f"<li>{escape(x)}</li>" for x in listed) + "</ul>" if listed else "")
            + f'<p>{escape(when)}<br><a href="{escape(url, quote=True)}">{escape(url)}</a></p><p>{escape(foot)}</p>')
    return text, html


# ------------------------------------------------------------------ reading
def items(s: Session, role: str | None = None, now: datetime | None = None) -> list[DropItem]:
    """What I sent and what I got that is still there, newest first."""
    stmt = select(DropItem).where(DropItem.owner_id == _me(), DropItem.hidden.is_(False),
                                  DropItem.expires_at > (now or utcnow()))
    if role in ("sender", "recipient"):
        stmt = stmt.where(DropItem.role == role)
    return list(s.scalars(stmt.order_by(DropItem.created_at.desc(), DropItem.id.desc())))


# ------------------------------------------------------------ conversations
# A conversation is the set of people of a transfer – its sender and all its receivers. The same
# set is the same conversation, whoever sent. Nothing of it is stored: it follows from my own
# items. Only which groups I have been in is remembered, so a group stays in my list when its
# last transfer is over its time.
GROUPS_KEY = "drop_groups"
MAX_GROUPS = 40


def parties(row: DropItem) -> tuple[int, ...]:
    """The others of a transfer, seen from the owner of this item."""
    ids = set()
    for p in (row.summary or {}).get("to", []):
        try:
            ids.add(int(p.get("id")))
        except (TypeError, ValueError):
            pass
    if row.role == "recipient" and row.peer_id:
        ids.add(row.peer_id)
    ids.discard(row.owner_id)
    return tuple(sorted(ids))


def conv_key(ids) -> str:
    return "-".join(str(i) for i in ids)


def conv_ids(key: str) -> tuple[int, ...] | None:
    """The people a key names, None for what is no key."""
    parts = (key or "").split("-")
    if not parts or len(parts) > MAX_RECIPIENTS or not all(p.isdigit() and len(p) < 10 for p in parts):
        return None
    ids = tuple(sorted({int(p) for p in parts}))
    return ids if len(ids) == len(parts) and _me() not in ids else None


def groups(s: Session) -> list[tuple[int, ...]]:
    row = s.get(UserSetting, (_me(), GROUPS_KEY))
    out = []
    for g in ((row.value or {}).get("groups") or []) if row is not None else []:
        try:
            ids = tuple(sorted({int(i) for i in g}))
        except (TypeError, ValueError):
            continue
        if len(ids) > 1:
            out.append(ids)
    return out


def _save_groups(s: Session, found: list[tuple[int, ...]]) -> None:
    from .settings import set_user_value
    found = found[-MAX_GROUPS:]
    set_user_value(s, GROUPS_KEY, {"groups": [list(g) for g in found]} if found else None)


def forget_group(s: Session, key: str) -> None:
    """A group leaves my list (it comes back with the next transfer in it)."""
    ids = conv_ids(key)
    if ids is None or len(ids) < 2:
        raise NotFound()
    _save_groups(s, [g for g in groups(s) if g != ids])


def conversations(s: Session, rows: list[DropItem] | None = None) -> list[dict]:
    """My conversations: every other user (also with nothing in it), and the groups I have
    been in – what is in each, the newest at the end. Those with something in them come first,
    the one with the newest transfer at the top."""
    rows = items(s) if rows is None else rows
    people = {p["id"]: p["name"] for p in peers(s)}
    named: dict[int, str] = dict(people)
    by: dict[tuple[int, ...], list[DropItem]] = {}
    for r in rows:
        by.setdefault(parties(r), []).append(r)
        for p in (r.summary or {}).get("to", []):       # somebody who is no user any more keeps the name they had
            if p.get("id") is not None:
                named.setdefault(int(p["id"]), str(p.get("name") or ""))
        if r.peer_id:
            named.setdefault(r.peer_id, r.peer_name or "")
    known = groups(s)
    live = [k for k in by if len(k) > 1]
    if any(k not in known for k in live):
        known = known + [k for k in live if k not in known]
        _save_groups(s, known)
    keys = [(uid,) for uid in people]
    keys += [g for g in known if g in by or all(i in people for i in g)]
    keys += [k for k in by if k and k not in keys]
    out = []
    for k in keys:
        mine = sorted(by.get(k, []), key=lambda r: (_aware(r.created_at), r.id))
        out.append({"key": conv_key(k), "ids": k, "names": [named.get(i) or "?" for i in k], "group": len(k) > 1,
                    "rows": mine, "last": mine[-1] if mine else None,
                    "new": sum(1 for r in mine if r.role == "recipient" and r.first_loaded_at is None),
                    "open": all(i in people for i in k)})       # whether something can be sent into it
    out.sort(key=lambda c: (0, -_aware(c["last"].created_at).timestamp()) if c["last"] else (1, 0))
    return out


def item(s: Session, token: str, now: datetime | None = None) -> DropItem:
    row = s.scalar(select(DropItem).where(DropItem.owner_id == _me(), DropItem.token == token,
                                          DropItem.hidden.is_(False), DropItem.expires_at > (now or utcnow())))
    if row is None:
        raise NotFound()
    return row


def receipts(s: Session, mine: DropItem) -> dict[int, tuple[datetime | None, int]]:
    """For the sender, per receiver: when they first fetched a file, and how many of the files
    that can be fetched they have fetched so far."""
    if mine.role != "sender":
        return {}
    names = {f.get("name") for f in (mine.summary or {}).get("files", []) if not f.get("blocked")}
    with tenancy.system():
        rows = s.execute(select(DropItem.owner_id, DropItem.first_loaded_at, DropItem.token).where(
            DropItem.transfer_id == mine.transfer_id, DropItem.role == "recipient")).all()
        got: dict[tuple[int, str], set[str]] = {}
        tokens = [r.token for r in rows if r.first_loaded_at is not None]
        if tokens:
            for owner, token, name in s.execute(select(DropLog.owner_id, DropLog.token, DropLog.file_name).where(
                    DropLog.what == "loaded", DropLog.token.in_(tokens))).all():
                got.setdefault((owner, token), set()).add(name)
    return {r.owner_id: (r.first_loaded_at, len(got.get((r.owner_id, r.token), set()) & names)) for r in rows}


def open_file(s: Session, config, token: str, file_token: str) -> Opened:
    """A file of a transfer I have an item for – mine, or one sent to me."""
    mine = item(s, token)
    with tenancy.system():
        row = s.execute(select(DropFile.token, DropFile.name, DropFile.mime, DropFile.size, DropFile.key_box,
                               DropFile.store_id, DropFile.chunk_size, DropFile.chunks, DropFile.place,
                               DropFile.read_at, DropFile.id, DropFile.scan)
                        .join(DropTransfer).where(
            DropFile.transfer_id == mine.transfer_id, DropFile.token == file_token, DropFile.state == "ready",
            DropTransfer.state == "ready")).first()
        now = utcnow()
        if row is not None and (row.read_at is None or now - _aware(row.read_at) > READ_STEP):
            s.execute(update(DropFile).where(DropFile.id == row.id).values(read_at=now))    # what is fetched stays near
    if row is None:
        raise NotFound()
    if row.scan == "bad":
        raise Blocked()
    return Opened(token=row.token, name=row.name, mime=row.mime, size=row.size,
                  key=_unwrap(config, row.token, row.key_box), store_id=row.store_id, chunk_size=row.chunk_size,
                  chunks=row.chunks, place=row.place)


def source(config, store: DirStore, f) -> "callable":
    """Where the sealed pieces of a file come from: the directory while they are there, else
    the WebDAV store. ``f``: an ``Opened`` or a ``DropFile``."""
    remote = remote_for(config) if f.place != "local" else None

    def get(index: int) -> bytes:
        if f.place != "remote" and (remote is None or store.has(f.store_id, index)):
            return store.get(f.store_id, index)
        if remote is None:
            raise StoreError("the store that holds this file is not set up")
        number, offset, length = dropremote.where(f.size, f.chunk_size, index)
        try:
            data = remote.get(dropremote.object_name(f.store_id, number), offset, length)
        except RemoteError as exc:
            raise StoreError(str(exc)) from exc
        if len(data) != length:
            raise StoreError(f"piece {index} came back with the wrong length")
        return data
    return get


def read(config, store: DirStore, opened: Opened, start: int = 0, end: int | None = None):
    """The bytes of a file somebody may read."""
    return dropstore.read(store, opened.key, opened.token, opened.store_id, opened.size, opened.chunk_size,
                          opened.chunks, start, end, get=source(config, store, opened))


def loaded(s: Session, token: str, opened: Opened) -> None:
    """Written down once somebody starts to fetch a file: for them, and – the first time a
    receiver does – for the sender."""
    mine = item(s, token)
    me = _me()
    first = mine.first_loaded_at is None
    if first:
        mine.first_loaded_at = utcnow()
    again = s.scalar(select(func.count()).select_from(DropLog).where(
        DropLog.owner_id == me, DropLog.what == "loaded", DropLog.token == token, DropLog.file_name == opened.name))
    if not again:       # a player fetches a film in many requests: one line, not hundreds
        _note(s, me, "loaded", token, opened.name, opened.size, mine.peer_name)
    if first and mine.role == "recipient" and mine.peer_id is not None:
        who = _labels(s, [me]).get(me, "")
        with tenancy.system():
            _note(s, mine.peer_id, "fetched", token, opened.name, opened.size, who)
            s.flush()


# -------------------------------------------------- changing and removing
def _remove(s: Session, transfer: DropTransfer, what: str | None) -> list[str]:
    """Deletes a transfer with everything about it (system context). ``what`` is written
    into the record of everybody who still saw it."""
    ids = [f.store_id for f in transfer.files]
    total = sum(f.size for f in transfer.files)
    label = transfer.files[0].name if len(transfer.files) == 1 else ""
    if what and transfer.state == "ready":
        for uid, role, peer, hidden in s.execute(select(DropItem.owner_id, DropItem.role, DropItem.peer_name,
                                                         DropItem.hidden)
                                                  .where(DropItem.transfer_id == transfer.id)).all():
            if hidden:
                continue
            _note(s, uid, "removed" if (what == "withdrawn" and role == "sender") else what, transfer.token,
                  label, total, peer)
    s.execute(delete(DropItem).where(DropItem.transfer_id == transfer.id))
    s.delete(transfer)
    s.flush()
    return ids


def remove(s: Session, token: str) -> list[str]:
    """The sender takes a transfer back, or throws away one that is not sent yet: it is gone
    for everybody at once. Returns what to remove from the store after the commit."""
    row = s.scalar(select(DropTransfer).where(DropTransfer.token == token, DropTransfer.owner_id == _me()))
    if row is None:
        raise NotFound()
    with tenancy.system():
        return _remove(s, row, "withdrawn")


def hide(s: Session, token: str) -> None:
    """A receiver puts a transfer away: gone for them, untouched for everybody else."""
    mine = item(s, token)
    if mine.role != "recipient":
        raise DropError("Eine eigene Sendung löschst du für alle, nicht nur für dich.")
    mine.hidden = True
    files = (mine.summary or {}).get("files") or []
    _note(s, _me(), "removed", token, files[0]["name"] if len(files) == 1 else "",
          sum(int(f.get("size") or 0) for f in files), mine.peer_name)


def extend(s: Session, config, token: str, days) -> datetime:
    """The sender gives a transfer more time – never more than the longest term, counted
    from the day it was sent."""
    days = _days(config, days)
    row = s.scalar(select(DropTransfer).where(DropTransfer.token == token, DropTransfer.owner_id == _me(),
                                              DropTransfer.state == "ready"))
    if row is None or row.expires_at is None or _aware(row.expires_at) <= utcnow():
        raise NotFound()
    until = min(utcnow() + timedelta(days=days), _aware(row.sent_at) + timedelta(days=config.drop.max_days))
    if until <= _aware(row.expires_at):
        raise DropError("Länger als jetzt geht es nicht: Die längste Frist ist erreicht.")
    row.expires_at = until
    with tenancy.system():
        s.execute(update(DropItem).where(DropItem.transfer_id == row.id).values(expires_at=until, reminded_at=None))
    return until


def _fetched_all(s: Session, row: DropItem) -> bool:
    """Whether a receiver has fetched every file of a transfer that can be fetched."""
    names = {f.get("name") for f in (row.summary or {}).get("files", []) if not f.get("blocked")}
    if not names:
        return True
    if row.first_loaded_at is None:
        return False
    got = set(s.scalars(select(DropLog.file_name).where(DropLog.owner_id == row.owner_id, DropLog.what == "loaded",
                                                        DropLog.token == row.token)).all())
    return names <= got


def remind(s: Session, now: datetime | None = None) -> int:
    """System context: tells users that a transfer ends soon – a receiver who has not fetched
    all of it, the sender while a receiver has fetched nothing. Each in their own time (their
    setting, their quiet hours), once per transfer; several at once as one message. Nothing
    where the whole term is no longer than the time a user wants to be told ahead.
    Returns how many transfers were announced."""
    from . import notify
    now = now or utcnow()
    rows = s.execute(select(DropItem, DropTransfer.sent_at).join(DropTransfer, DropTransfer.id == DropItem.transfer_id)
                     .where(DropTransfer.state == "ready", DropItem.hidden.is_(False), DropItem.reminded_at.is_(None),
                            DropItem.expires_at > now, DropItem.expires_at <= now + timedelta(days=REMIND_MAX))
                     .order_by(DropItem.expires_at)).all()
    if not rows:
        return 0
    owners = {r.owner_id for r, _ in rows}
    settings: dict[int, dict] = {uid: {} for uid in owners}
    for uid, key, value in s.execute(select(UserSetting.owner_id, UserSetting.key, UserSetting.value).where(
            UserSetting.owner_id.in_(owners), UserSetting.key.in_((PREFS_KEY, MUTED_KEY, notify.PREFS_KEY)))).all():
        settings[uid][key] = value
    due: dict[int, list[DropItem]] = {}
    for row, sent_at in rows:
        mine = settings[row.owner_id]
        p = _prefs_of(mine.get(PREFS_KEY))
        lead = timedelta(days=p["remind_days"])
        until = _aware(row.expires_at)
        if not p["remind"] or until - lead > now:
            continue
        if sent_at is None or until - _aware(sent_at) <= lead:
            continue        # it would come right after the files did
        if notify.in_quiet_hours(notify._prefs_from(mine.get(notify.PREFS_KEY)), now):
            continue        # later, when the user wants to be told things
        if row.role == "recipient":
            if row.peer_id in ((mine.get(MUTED_KEY) or {}).get("ids") or []) or _fetched_all(s, row):
                row.reminded_at = now       # settled: nothing to say about this one
                continue
        else:
            waiting_for = s.scalar(select(func.count()).select_from(DropItem).where(
                DropItem.transfer_id == row.transfer_id, DropItem.role == "recipient",
                DropItem.first_loaded_at.is_(None)))
            if not waiting_for:
                row.reminded_at = now
                continue
        due.setdefault(row.owner_id, []).append(row)
    told = 0
    for uid, items_ in due.items():
        first = items_[0]
        summary = first.summary or {}
        if first.role == "recipient":
            name = first.peer_name or summary.get("from", "")
        else:
            name = ", ".join(p.get("name", "") for p in summary.get("to", []))
        try:
            notify.enqueue(s, uid, "dropend", f"dropend:{first.token}:{uid}:{_aware(first.expires_at):%Y%m%d}",
                           {"role": first.role, "name": name[:120], "token": first.token, "count": len(items_),
                            "until": _aware(first.expires_at).isoformat(timespec="minutes")})
        except Exception:       # noqa: BLE001 – a courtesy; the next round tries again
            log.exception("reminder about a transfer that ends")
            continue
        for row in items_:
            row.reminded_at = now
        told += len(items_)
    return told


# ------------------------------------------------------- the worker's part
def purge(s: Session, store: DirStore, now: datetime | None = None) -> list[str]:
    """System context: removes what is over its time and what was never finished. Returns
    what to remove from the store after the commit."""
    now = now or utcnow()
    ids: list[str] = []
    for row in s.scalars(select(DropTransfer).where(DropTransfer.state == "ready",
                                                    DropTransfer.expires_at <= now)).all():
        ids += _remove(s, row, "expired")
    drafts = draft_tokens(s)        # the files of a mail being written live as long as its draft
    for row in s.scalars(select(DropTransfer).where(DropTransfer.state == "building",
                                                    DropTransfer.created_at <= now - timedelta(hours=BUILD_HOURS))).all():
        if row.token not in drafts:
            ids += _remove(s, row, None)
    return ids


def after_restore(s: Session, store: DirStore) -> int:
    """System context, after a full backup was read in: the database knows transfers whose
    files were not part of the backup. A transfer stays if every piece of every file is there
    – in the directory, or in the WebDAV store, where the pieces may have outlived the old
    installation. Every other one is removed like one that ended, with "lost" in the record of
    everybody it concerned. Returns how many went."""
    gone = 0
    for row in s.scalars(select(DropTransfer)).all():
        there = all(f.place in ("both", "remote") or all(store.has(f.store_id, i) for i in range(f.chunks))
                    for f in row.files if f.state == "ready")
        if row.state == "building" or not there or not row.files:
            _remove(s, row, "lost")
            gone += 1
    s.flush()
    install(s, fresh=True)          # the installation the backup came from may still run: a tag of our own
    return gone


def sweep(s: Session, store: DirStore) -> int:
    """System context: pieces in the store that no file points to any more (a removal that
    was interrupted). Only what has lain untouched for a day – an upload may be running."""
    known = set(s.scalars(select(DropFile.store_id)).all())
    n = 0
    for store_id in list(store.ids(older_than=ORPHAN_SECONDS)):
        if store_id not in known:
            store.remove(store_id)
            n += 1
    return n


def hash_pending(s: Session, config, store: DirStore, most: int = 5) -> int:
    """System context: the SHA-256 of complete files that do not have one yet."""
    n = 0
    for f in s.scalars(select(DropFile).where(DropFile.state == "ready", DropFile.sha256.is_(None),
                                              DropFile.place != "remote")
                       .order_by(DropFile.id).limit(most)).all():
        try:
            h = hashlib.sha256()
            for part in dropstore.read(store, _unwrap(config, f.token, f.key_box), f.token, f.store_id, f.size,
                                       f.chunk_size, f.chunks, get=source(config, store, f)):
                h.update(part)
        except (StoreError, DropError) as exc:
            log.warning("shuttle: file %s cannot be read: %s", f.id, exc)
            continue
        f.sha256 = h.hexdigest()
        n += 1
    return n


# ------------------------------------------- the online database of known malware
SCAN_KEY = "drop_scan"          # Setting: how asking went last, and how often it was asked today
SCAN_PER_DAY = 450              # the free access allows 500 questions a day
SCAN_WAIT = {"key": 6 * 3600, "quota": 3600, "down": 600}      # seconds until the next try after an error
SCAN_ERRORS = {"key": "Die Online-Datenbank lehnt den Schlüssel ab.",
               "quota": "Die Online-Datenbank nimmt gerade keine Abfragen mehr an (Grenze erreicht).",
               "down": "Die Online-Datenbank ist gerade nicht erreichbar."}
_scan_pause: dict = {}


def scan_status(s: Session) -> dict:
    row = s.get(Setting, SCAN_KEY)
    return dict(row.value or {}) if row is not None else {}


def _scan_note(s: Session, **values) -> None:
    row = s.get(Setting, SCAN_KEY)
    if row is None:
        row = Setting(key=SCAN_KEY, value={})
        s.add(row)
    row.value = {**(row.value or {}), **values, "at": utcnow().isoformat()}
    row.updated_at = utcnow()


def scan_one(s: Session, config, lookup=None, now: float | None = None) -> str | None:
    """System context: asks the online database about the next complete file of a sent transfer
    that was not asked about yet – by its checksum, nothing else. A file enough programs call
    malware is blocked for everybody. Returns what came of it, None when there was nothing to
    do (nothing waits, switched off, or a pause after an error)."""
    d = config.drop
    if not d.scan:
        return None
    key = d.scan_key()
    mark = hashlib.sha256(key.encode()).hexdigest()
    now = time.monotonic() if now is None else now
    if _scan_pause.get("mark") == mark and now < _scan_pause["until"]:
        return None
    _scan_pause.clear()
    f = s.scalar(select(DropFile).join(DropTransfer).where(
        DropFile.state == "ready", DropFile.sha256.is_not(None), DropFile.scan == "",
        DropTransfer.state == "ready").order_by(DropFile.id))
    if f is None:
        return None
    today, status = utcnow().date().isoformat(), scan_status(s)
    asked = int(status.get("count") or 0) if status.get("day") == today else 0
    if asked >= SCAN_PER_DAY:
        return None
    try:
        found = (lookup or dropscan.lookup)(key, f.sha256)
    except dropscan.ScanError as exc:
        log.warning("shuttle: the malware database: %s", exc)
        _scan_pause.update(mark=mark, until=now + SCAN_WAIT.get(exc.kind, 600))
        _scan_note(s, ok=False, error=SCAN_ERRORS.get(exc.kind, SCAN_ERRORS["down"]), day=today, count=asked + 1)
        return exc.kind
    f.scan_at = utcnow()
    f.scan_bad, f.scan_total = int(found.get("bad") or 0), int(found.get("total") or 0)
    f.scan = "unknown" if not found.get("known") else "bad" if f.scan_bad >= d.scan_min else "known"
    _scan_note(s, ok=True, error="", day=today, count=asked + 1)
    if f.scan == "bad":
        _block(s, f)
    return f.scan


def _block(s: Session, f: DropFile) -> None:
    """Everybody who has the transfer sees that the file is blocked, and why."""
    log.warning("shuttle: file %s blocked (%d of %d programs call it malware)", f.id, f.scan_bad, f.scan_total)
    for item_row in s.scalars(select(DropItem).where(DropItem.transfer_id == f.transfer_id)).all():
        summary = dict(item_row.summary or {})
        summary["files"] = [{**x, "blocked": [f.scan_bad, f.scan_total], "view": "", "thumb": False}
                            if x.get("token") == f.token else x for x in summary.get("files", [])]
        item_row.summary = summary
        _note(s, item_row.owner_id, "blocked", item_row.token, f.name, f.size, item_row.peer_name or "")


def blocked(s: Session) -> list[dict]:
    """For admins: the files that are blocked – who sent them, when, what the database said.
    No names of files."""
    with tenancy.system():
        rows = s.execute(select(DropFile.owner_id, DropFile.scan_at, DropFile.scan_bad, DropFile.scan_total, DropFile.size)
                         .where(DropFile.scan == "bad").order_by(DropFile.scan_at.desc()).limit(50)).all()
    names = _labels(s, sorted({r.owner_id for r in rows}))
    return [{"from": names.get(r.owner_id, ""), "at": r.scan_at, "bad": r.scan_bad, "total": r.scan_total, "size": r.size}
            for r in rows]


def forget_user(s: Session, uid: int) -> list[str]:
    """System context: a user is deleted – their transfers go, and what they were sent."""
    ids: list[str] = []
    for row in s.scalars(select(DropTransfer).where(DropTransfer.owner_id == uid)).all():
        ids += _remove(s, row, "withdrawn")
    s.execute(delete(DropItem).where(DropItem.owner_id == uid))
    s.execute(delete(DropLog).where(DropLog.owner_id == uid))
    return ids


def overview(s: Session, config, store: DirStore) -> dict:
    """For admins: how much lies in Shuttle, by user – amounts only, no names of files."""
    with tenancy.system():
        per = {uid: (int(size or 0), n) for uid, size, n in s.execute(
            select(DropFile.owner_id, func.sum(DropFile.size), func.count()).group_by(DropFile.owner_id)).all()}
        users = list(s.scalars(select(AppUser).where(AppUser.disabled_at.is_(None))
                               .order_by(func.lower(AppUser.display_name), AppUser.username)))
        rows = [{"id": u.id, "name": u.label, "bytes": per.get(u.id, (0, 0))[0], "files": per.get(u.id, (0, 0))[1],
                 "limit": limit_for(config, u.id)} for u in users]
    state = store_state(s, store)
    free = store.free() if state is None else None
    with tenancy.system():
        places = dict(s.execute(select(DropFile.place, func.sum(DropFile.size)).group_by(DropFile.place)).all())
    remote = {"on": config.drop.remote, "waiting": int(places.get("local") or 0) if config.drop.remote else 0,
              "cached": int((places.get("local") or 0) + (places.get("both") or 0)),
              "stored": int((places.get("both") or 0) + (places.get("remote") or 0)),
              "cache_limit": config.drop.cache_mb * MB, **{k: v for k, v in remote_status(s).items()
                                                            if k in ("ok", "error", "at", "objects")}}
    return {"remote": remote, "free_known": dropstore.free_space_known(store.root), "users": rows, "bytes": sum(v[0] for v in per.values()), "files": sum(v[1] for v in per.values()),
            "limit": config.drop.max_total_mb * MB, "free": free, "state": state,
            "reason": STORE_REASONS.get(state or "", ""), "dir": str(store.root),
            "scan": {**scan_status(s), "on": config.drop.scan}, "blocked": blocked(s)}


def offload_one(s: Session, config, store: DirStore, remote) -> bool:
    """System context: copies the next complete file of a sent transfer to the WebDAV store.
    True when one was copied. Raises RemoteError when the store does not take it."""
    f = s.scalar(select(DropFile).join(DropTransfer).where(
        DropFile.state == "ready", DropFile.place == "local", DropTransfer.state == "ready").order_by(DropFile.id))
    if f is None:
        return False
    store_id, size, chunk, chunks = f.store_id, f.size, f.chunk_size, f.chunks

    def send(number: int) -> None:
        span = range(number * dropremote.PIECES, min((number + 1) * dropremote.PIECES, chunks))

        def parts():        # piece by piece: an object of 64 MiB never lies in memory as a whole
            for i in span:
                piece = store.get(store_id, i)
                if len(piece) != dropremote.sealed_len(size, chunk, i):
                    raise StoreError(f"piece {i} has the wrong length")
                yield piece
        remote.put(dropremote.object_name(store_id, number), parts(),
                   sum(dropremote.sealed_len(size, chunk, i) for i in span))

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        list(pool.map(send, range(dropremote.objects(chunks))))
    # still there? it may have been removed while it was on its way – then the sweep takes the objects
    if s.execute(update(DropFile).where(DropFile.id == f.id, DropFile.place == "local").values(place="both")).rowcount:
        s.flush()
    return True


def install(s: Session, fresh: bool = False) -> dict:
    """What in a WebDAV store belongs to this installation: {"tag", "before"}. Every file
    made from now on has a store id that starts with ``tag``; ``before`` are the ids of the
    files that existed when the tag was made. Two installations that use the same folder
    leave each other's objects alone that way (SR8b G8-07). ``fresh``: a new tag, as after a
    full backup was read in – the installation it came from may still run."""
    with tenancy.system():
        row = s.get(Setting, INSTALL_KEY)
        value = dict(row.value or {}) if row is not None else {}
        if not fresh and len(str(value.get("tag") or "")) == 8:
            return value
        value = {"tag": secrets.token_hex(4), "before": sorted(s.scalars(select(DropFile.store_id)).all())}
        if row is not None:
            row.value, row.updated_at = value, utcnow()
            s.flush()
            return value
        try:
            with s.begin_nested():
                s.add(Setting(key=INSTALL_KEY, value=value))
                s.flush()
        except Exception:           # another process made it at the same moment: theirs holds
            row = s.get(Setting, INSTALL_KEY)
            if row is None:
                raise
            value = dict(row.value or {})
        return value


def new_store_id(s: Session) -> str:
    return install(s)["tag"] + secrets.token_hex(12)


def sweep_remote(s: Session, remote) -> tuple[int, int]:
    """System context: objects in the WebDAV store that no file points to are deleted there
    (a file that was removed, or whose time was over). Only objects this installation put
    there are touched: their name carries its tag, or they are of a file from before there
    were tags. Returns (objects that belong to files, objects deleted)."""
    known = set(s.scalars(select(DropFile.store_id)).all())
    mine = install(s)
    tag, before = mine["tag"], set(mine.get("before") or ())
    kept = gone = 0
    for name in remote.names():
        m = dropremote.NAME.fullmatch(name)
        if m is None:
            continue
        if m.group(1) in known:
            kept += 1
        elif m.group(1).startswith(tag) or m.group(1) in before:
            remote.delete(name)
            gone += 1
    if before - known:              # their objects are gone now: no need to remember them
        row = s.get(Setting, INSTALL_KEY)
        row.value, row.updated_at = {"tag": tag, "before": sorted(before & known)}, utcnow()
    return kept, gone


def remote_status(s: Session) -> dict:
    row = s.get(Setting, REMOTE_KEY)
    return dict(row.value or {}) if row is not None else {}


def _status(s: Session, **values) -> None:
    row = s.get(Setting, REMOTE_KEY)
    if row is None:
        row = Setting(key=REMOTE_KEY, value={})
        s.add(row)
    row.value = {**(row.value or {}), **values, "at": utcnow().isoformat()}
    row.updated_at = utcnow()


def tidy(s: Session, config, store: DirStore) -> tuple[list[str], int]:
    """One round of the worker (system context)."""
    if store_state(s, store) is not None:
        return [], 0        # the disk is not there: nothing is removed, nothing forgotten
    try:
        with s.begin_nested():
            remind(s)
    except Exception:       # noqa: BLE001 – never in the way of tidying
        log.exception("reminders about transfers that end")
    return purge(s, store), hash_pending(s, config, store)


_refused: dict = {}


def _login_mark(config) -> str:
    d = config.drop
    return hashlib.sha256("\0".join((d.webdav_url, d.webdav_user, d.webdav_password() or "")).encode()).hexdigest()


def round_remote(config, factory, store: DirStore, with_sweep: bool, stop: threading.Event | None = None) -> int:
    """The worker's work with the WebDAV store: copy what waits (one file per transaction, so
    each one counts as soon as it is there), now and then sweep. Returns files copied."""
    from .db import session_scope
    if not config.drop.remote:
        return 0
    remote = remote_for(config)
    mark = _login_mark(config)
    if _refused.get("mark") == mark and time.monotonic() - _refused["at"] < REFUSED_SECONDS:
        with tenancy.system(), session_scope(factory) as s:
            if remote_status(s).get("ok") is not True:      # "check the connection" worked: go on
                return 0
    _refused.clear()
    copied = 0
    try:
        with tenancy.system(), session_scope(factory) as s:
            if store_state(s, store) is not None:
                return 0
        remote.ensure()
        while stop is None or not stop.is_set():
            with tenancy.system(), session_scope(factory) as s:
                if not offload_one(s, config, store, remote):
                    break
            copied += 1
        values: dict = {"ok": True, "error": ""}
        if with_sweep:
            with tenancy.system(), session_scope(factory) as s:
                kept, gone = sweep_remote(s, remote)
            values.update(objects=kept, swept_at=utcnow().isoformat())
            if gone:
                log.info("shuttle: %d leftover objects deleted in the WebDAV store", gone)
        with tenancy.system(), session_scope(factory) as s:
            if copied or with_sweep or remote_status(s).get("ok") is not True:
                _status(s, **values)
    except (RemoteError, StoreError, OSError) as exc:
        log.warning("shuttle: the WebDAV store: %s", exc)
        if isinstance(exc, LoginRefused):
            # not again every few seconds: only with other login data, after a check that
            # worked, or after a long while
            _refused.update(mark=mark, at=time.monotonic())
            log.warning("shuttle: the login is not tried again until the settings change or a check works")
        with tenancy.system(), session_scope(factory) as s:
            _status(s, ok=False, error=str(exc)[:300])
    return copied


def loop(live, factory, stop: threading.Event) -> None:
    """Worker: every few seconds, files that wait are copied to the WebDAV store (if there is
    one); every ten minutes leftovers there are swept; once an hour what is over its time goes."""
    from .db import session_scope
    import time
    last_tidy = last_sweep = 0.0
    while not stop.is_set():
        try:
            config = live.get()
            store = store_for(config)
            now = time.monotonic()
            if now - last_tidy >= PURGE_SECONDS or not last_tidy:
                last_tidy = now
                with tenancy.system(), session_scope(factory) as s:
                    ids, hashed = tidy(s, config, store)
                for store_id in ids:        # after the commit: a file is never gone while a row points to it
                    store.remove(store_id)
                with tenancy.system(), session_scope(factory) as s:
                    swept = sweep(s, store) if store_state(s, store) is None else 0
                if ids or swept:
                    log.info("shuttle: %d files removed, %d leftovers swept", len(ids), swept)
                last_sweep = 0.0            # what was removed should leave the WebDAV store soon
            with_sweep = now - last_sweep >= SWEEP_SECONDS or not last_sweep
            if with_sweep:
                last_sweep = now
            if config.drop.scan:
                # one file a round: its checksum (it is read once for that), then the question
                with tenancy.system(), session_scope(factory) as s:
                    if store_state(s, store) is None:
                        hash_pending(s, config, store, most=1)
                with tenancy.system(), session_scope(factory) as s:
                    scan_one(s, config)
            round_remote(config, factory, store, with_sweep, stop)
        except Exception:
            log.exception("tidying shuttle failed")
        stop.wait(OFFLOAD_SECONDS)
