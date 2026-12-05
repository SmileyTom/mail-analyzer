"""Which folders are system folders (inbox, drafts, sent, archive, junk, trash).

Used for the icons in the sidebar and the "Move to" dialog and for their
fixed order. Recognised in this order: the folder set in the mailbox
settings or chosen in the app, the server's SPECIAL-USE flag, then a list
of common names (for servers without SPECIAL-USE).
"""

from __future__ import annotations

from sqlalchemy import select

from .actions import FOLDER_NAME_HINTS, SPECIAL_PREFIX
from .models import Folder, Setting
from .outbox import SENT_NAMES

ROLES = ("inbox", "drafts", "sent", "archive", "junk", "trash")
FLAG_ROLES = {"INBOX": "inbox", "\\Drafts": "drafts", "\\Sent": "sent", "\\Archive": "archive",
              "\\Junk": "junk", "\\Trash": "trash"}
NAME_HINTS = {
    "drafts": {"drafts", "draft", "entwürfe", "entwurf", "brouillons", "borradores"},
    "sent": SENT_NAMES,
    **FOLDER_NAME_HINTS,
}
_PURPOSE_ROLE = {"archive": "archive", "junk": "junk", "trash": "trash", "sent": "sent"}


def _leaf(f: Folder) -> str:
    if f.delimiter and f.delimiter in f.name:
        return f.name.rsplit(f.delimiter, 1)[1]
    return f.name


def _depth(f: Folder) -> int:
    return f.name.count(f.delimiter) if f.delimiter else 0


def _under_inbox(f: Folder) -> bool:
    return bool(f.delimiter) and f.name.upper().startswith("INBOX" + f.delimiter)


def folder_roles(s, account_id: str, folders: list[Folder], acc_cfg=None) -> dict[int, str]:
    """{folder id: role} for the folders of one mailbox; each role at most once."""
    chosen: dict[str, str] = {}  # folder name -> role
    if acc_cfg is not None:
        for purpose, name in (acc_cfg.special_folders or {}).items():
            chosen.setdefault(name, _PURPOSE_ROLE[purpose])
    rows = s.scalars(select(Setting).where(Setting.key.like(SPECIAL_PREFIX + account_id + ":%")))
    for row in rows:
        purpose = row.key.rsplit(":", 1)[1]
        if purpose in _PURPOSE_ROLE and isinstance(row.value, dict) and row.value.get("name"):
            chosen.setdefault(row.value["name"], _PURPOSE_ROLE[purpose])
    out: dict[int, str] = {}
    taken: set[str] = set()

    def give(f: Folder, role: str) -> None:
        if f.id not in out and role not in taken:
            out[f.id] = role
            taken.add(role)

    for f in folders:
        if f.name in chosen:
            give(f, chosen[f.name])
    for f in folders:
        role = FLAG_ROLES.get(f.special_use or "")
        if role:
            give(f, role)
    # names: top level, or directly below INBOX (Dovecot-style "INBOX.Sent")
    for f in sorted(folders, key=lambda f: (_depth(f), f.name)):
        if _depth(f) > 1 or (_depth(f) == 1 and not _under_inbox(f)):
            continue
        leaf = _leaf(f).casefold()
        for role, names in NAME_HINTS.items():
            if leaf in names:
                give(f, role)
                break
    return out


def sort_key(f: Folder, role: str | None):
    """INBOX and its sub-folders first, then the other system folders in a
    fixed order, then everything else alphabetically."""
    if role == "inbox":
        return (0, "")
    if role:
        return (1, f"{ROLES.index(role):02d}")
    if _under_inbox(f):
        return (0, f.name.lower())
    return (2, f.name.lower())


def own_addresses(acc_cfg) -> set[str]:
    """The mailbox's own sender addresses: its user name, if it is one, and its identities."""
    out = {i.address.strip().lower() for i in getattr(acc_cfg, "identities", None) or [] if i.address}
    user = (getattr(acc_cfg, "username", "") or "").strip().lower()
    if "@" in user:
        out.add(user)
    return out


def mark_own_sent(s, account_id: str, acc_cfg) -> int:
    """Mail in the mailbox's Sent folder from one of its own addresses is the user's
    own copy (often stored by the provider before signing it): never delivered, so
    DKIM, SPF and DMARC do not apply (SR7 C8). Marked once; returns how many."""
    from sqlalchemy import func, update

    from .models import Location, Message
    own = own_addresses(acc_cfg)
    if not own:
        return 0
    folders = list(s.scalars(select(Folder).where(Folder.account_id == account_id)))
    sent = [fid for fid, role in folder_roles(s, account_id, folders, acc_cfg).items() if role == "sent"]
    if not sent:
        return 0
    res = s.execute(update(Message)
                    .where(Message.own_sent.is_(False), func.lower(Message.from_addr).in_(sorted(own)),
                           Message.id.in_(select(Location.message_id).where(Location.folder_id.in_(sent))))
                    .values(own_sent=True).execution_options(synchronize_session=False))
    return res.rowcount or 0
