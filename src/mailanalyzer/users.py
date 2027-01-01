"""Managing the people who use one installation (admin area).

User 1 is the admin. Further users are invited: the admin creates them and
passes on a one-time link; whoever opens it sets password and second factor
and is logged in. All functions here run in system context.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from . import auth, tenancy
from .models import (Account, AccountRecord, Action, AiOpinion, AiProvider, AiUsage, ApiToken, AppUser,
                     AuthCredential, AuthSession, BackupState, DecryptedText, SubjectBox, Contact, ContactAddress, ContactChange, ContactDomain, ContactImport, ContactTag, ContactTrash, DavResource, Draft, DraftAttachment, ListUnsubscribe,
                     Event, Folder, HaLink, Location, LoginDaily, LoginEvent, McpCall, Message, MessageAccess,
                     MessageTag, MessageUserState, Outgoing, SavedSearch, SecurityAlert, Setting, SyncRun, Tag,
                     UserSetting, utcnow)

INVITE_DAYS = 7
ROLES = ("admin", "user")


class UserError(ValueError):
    pass


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def norm_username(name: str) -> str:
    name = (name or "").strip().lower()
    if not re.fullmatch(auth.USERNAME_RE, name):
        raise UserError("Benutzername: 2–32 Zeichen, Kleinbuchstaben, Ziffern, Punkt, Binde- oder Unterstrich")
    return name


def all_users(s: Session) -> list[AppUser]:
    with tenancy.system():
        return list(s.scalars(select(AppUser).order_by(AppUser.id)))


def can_add_users(s: Session) -> str | None:
    """Why no further user can be added yet (None = fine). With several users
    everybody logs in with password and a second factor."""
    settings = auth.load_settings(s)
    if settings is None or settings.level not in auth.MULTI_USER_LEVELS:
        return ("Zuerst unter Einstellungen → Sicherheit eine Anmeldung mit Passwort und zweitem Faktor "
                "einrichten – sie gilt dann für alle Benutzer.")
    return None


def create_user(s: Session, username: str, display_name: str = "", role: str = "user",
                view: str | None = None) -> tuple[AppUser, str]:
    """A new user and their invitation link token (shown once). ``view``: the view they
    start in ("simple" or "expert"); they can change it at any time."""
    why = can_add_users(s)
    if why:
        raise UserError(why)
    name = norm_username(username)
    if role not in ROLES:
        raise UserError("Unbekannte Rolle")
    with tenancy.system():
        if s.scalar(select(AppUser.id).where(AppUser.username == name)):
            raise UserError(f"Den Benutzernamen {name} gibt es schon")
        user = AppUser(username=name, display_name=(display_name or "").strip()[:128], role=role,
                       created_at=utcnow())
        s.add(user)
        s.flush()
        if view in ("simple", "expert"):
            s.add(UserSetting(owner_id=user.id, key="ui", value={"view": view}, updated_at=utcnow()))
        token = _invite_token(user)
        s.flush()     # another user's row: written here, not later in the admin's context
        return user, token


LOGIN_RESET_KEY = "login_reset"   # user setting: when and by whom the login was reset


def new_invite(s: Session, user: AppUser) -> str:
    """A fresh invitation link – only for users without a login: whoever opens it
    sets the password, so for an existing login it would hand over the account
    unnoticed. That is what ``reset_login`` is for (visible to the user)."""
    if user.id == tenancy.ADMIN_ID:
        raise UserError("Die Anmeldung des ersten Admins wird unter Sicherheit verwaltet")
    if has_login(s, user):
        raise UserError("Dieser Benutzer hat schon eine Anmeldung – dafür „Anmeldung zurücksetzen“ verwenden")
    return _invite_token(user)


def _invite_token(user: AppUser) -> str:
    token = secrets.token_urlsafe(32)
    user.invite_hash = _hash(token)
    user.invite_expires_at = utcnow() + timedelta(days=INVITE_DAYS)
    return token


def invited_user(s: Session, token: str) -> AppUser | None:
    """The user an invitation link belongs to, if it is still valid."""
    if not token or len(token) > 200:
        return None
    with tenancy.system():
        user = s.scalar(select(AppUser).where(AppUser.invite_hash == _hash(token)))
    if user is None or user.disabled_at is not None:
        return None
    if not user.invite_expires_at or _aware(user.invite_expires_at) < utcnow():
        return None
    return user


def finish_invite(s: Session, user: AppUser) -> None:
    user.invite_hash = None
    user.invite_expires_at = None


def has_login(s: Session, user: AppUser) -> bool:
    with tenancy.as_user(user.id):
        return bool(auth.configured_factors(s))


def set_disabled(s: Session, user: AppUser, disabled: bool) -> None:
    if user.id == tenancy.ADMIN_ID and disabled:
        raise UserError("Der erste Admin kann nicht deaktiviert werden")
    user.disabled_at = utcnow() if disabled else None
    if disabled:
        revoke_sessions(s, user)
        from . import notify
        notify.forget_user(s, user.id)      # nothing is sent to a locked user


def revoke_sessions(s: Session, user: AppUser) -> None:
    with tenancy.system():
        ended = list(s.scalars(select(AuthSession.id).where(AuthSession.owner_id == user.id,
                                                            AuthSession.revoked_at.is_(None))))
        s.execute(update(AuthSession).where(AuthSession.owner_id == user.id, AuthSession.revoked_at.is_(None))
                  .values(revoked_at=utcnow()))
    from . import notify
    notify.forget_sessions(s, ended)        # an intruder's browser gets nothing more


def revoke_access_keys(s: Session, owner_id: int | None = None) -> int:
    """Revoke the MCP access keys of a user (all keys with ``None``) – after a
    login reset whoever had taken the login over must not keep a way in
    (SR4 A4-13). Revoked, not deleted: the list still shows them."""
    with tenancy.system():
        stmt = update(ApiToken).where(ApiToken.revoked_at.is_(None)).values(revoked_at=utcnow())
        if owner_id is not None:
            stmt = stmt.where(ApiToken.owner_id == owner_id)
        return s.execute(stmt).rowcount or 0


def reset_login(s: Session, user: AppUser, by: str = "") -> str:
    """Forget the user's password, codes and passkeys and revoke the access
    keys; returns a new invitation link token for setting them up again. Mail
    and settings stay. The user is told when and by whom (invitation page and
    Settings → Security)."""
    if user.id == tenancy.ADMIN_ID:
        raise UserError("Die Anmeldung des ersten Admins wird unter Sicherheit verwaltet")
    revoke_access_keys(s, user.id)
    with tenancy.system():
        s.execute(delete(AuthCredential).where(AuthCredential.owner_id == user.id))
        s.execute(delete(HaLink).where(HaLink.user_id == user.id))     # Home Assistant links: set up again
        s.execute(delete(UserSetting).where(UserSetting.owner_id == user.id,
                                            UserSetting.key.in_((auth.USER_HANDLE_KEY, LOGIN_RESET_KEY))))
        s.add(UserSetting(owner_id=user.id, key=LOGIN_RESET_KEY, value={"at": utcnow().isoformat(), "by": by},
                          updated_at=utcnow()))
    revoke_sessions(s, user)
    return _invite_token(user)


def login_reset_info(s: Session) -> dict:
    """{"at": datetime, "by": name} of the last reset of the current user's login, or {}."""
    from .settings import user_value
    value = user_value(s, LOGIN_RESET_KEY)
    try:
        return {"at": datetime.fromisoformat(value["at"]), "by": value.get("by") or ""} if value.get("at") else {}
    except ValueError:
        return {}


def usage(s: Session) -> dict[int, dict]:
    """Per user: mailboxes, messages, last login – numbers only, no content."""
    with tenancy.system():
        accounts = dict(s.execute(select(Account.owner_id, func.count(Account.id)).group_by(Account.owner_id)).all())
        messages = dict(s.execute(select(MessageAccess.owner_id, func.count(MessageAccess.message_id))
                                  .group_by(MessageAccess.owner_id)).all())
        size = dict(s.execute(select(MessageAccess.owner_id, func.coalesce(func.sum(Message.size), 0))
                              .join(Message, Message.id == MessageAccess.message_id)
                              .group_by(MessageAccess.owner_id)).all())
    return {uid: {"accounts": accounts.get(uid, 0), "messages": messages.get(uid, 0), "size": int(size.get(uid, 0))}
            for uid in set(accounts) | set(messages) | {u.id for u in all_users(s)}}


def delete_user(s: Session, user: AppUser) -> list[str]:
    """Remove a user with everything that is theirs. Mail content another user
    also has stays; the rest is left to purge_orphans (raw files). Returns the ids of
    their Shuttle files in the store: the caller removes the pieces after the commit
    (``drop.store_for(config).remove``), else the worker's sweep does a day later."""
    if user.id == tenancy.ADMIN_ID:
        raise UserError("Der erste Admin kann nicht gelöscht werden")
    uid = user.id
    from . import sharing
    sharing.forget_user(s, uid)
    with tenancy.system():
        account_ids = list(s.scalars(select(Account.id).where(Account.owner_id == uid)))
        delete_account_data(s, account_ids)
        s.execute(delete(Event).where((Event.account_id.is_(None)) & (Event.owner_id == uid)))
        s.execute(delete(MessageTag).where(MessageTag.tag_id.in_(select(Tag.id).where(Tag.owner_id == uid))))
        for model in (ContactTag, ContactDomain, ContactAddress, ContactImport, ContactTrash, ContactChange,
                      DavResource, ListUnsubscribe):
            s.execute(delete(model).where(model.owner_id == uid))
        for model in (Tag, SavedSearch, Contact, ApiToken, McpCall, AiOpinion, AiUsage, MessageUserState,
                      MessageAccess, UserSetting, AuthCredential, AuthSession, AccountRecord, DecryptedText, SubjectBox):
            s.execute(delete(model).where(model.owner_id == uid))
        s.execute(delete(AiProvider).where(AiProvider.owner_id == uid))
        s.execute(delete(Setting).where(Setting.key == f"backup:contacts:{uid}"))     # what the address book backup last wrote
        s.execute(delete(HaLink).where(HaLink.user_id == uid))
        # sign-in history (with addresses), its warnings and trips: SQLite may hand the id to the
        # next new user, who must not inherit the questions or the "known" places
        s.execute(delete(SecurityAlert).where(SecurityAlert.user_id == uid))
        s.execute(delete(LoginEvent).where(LoginEvent.owner_id == uid))
        s.execute(delete(LoginDaily).where(LoginDaily.owner_id == uid))
        from . import notify
        notify.forget_user(s, uid)
        from . import drop
        pieces = drop.forget_user(s, uid)
        from . import avatars
        avatars.forget_user(s, uid)
        from . import loginlog
        protection = loginlog.load_protection(s)
        if any(trip.get("user") == uid for trip in protection.travel):
            protection.travel = [trip for trip in protection.travel if trip.get("user") != uid]
            loginlog.save_protection(s, protection)
        from .keystore import forget_user
        forget_user(s, uid)
        s.delete(user)
        from .appconfig import bump
        bump(s)
    # caches are keyed by user id – SQLite may give the id to the next new user
    from .compose import clear_domain_cache
    from .dashboard import clear_cache
    clear_domain_cache()
    clear_cache()
    return pieces


def delete_account_data(s: Session, account_ids: list[str]) -> None:
    """Everything that hangs on these mailboxes, and their rows (system context). Who may
    still see which mail is the caller's matter – see ``purge_account`` and ``delete_user``."""
    from .worker_control import RETRY_PREFIX
    if not account_ids:
        return
    # A sync of one of these mailboxes may be writing right now – the worker learns of the
    # removal seconds later. Holding the rows makes it wait; afterwards its write finds them
    # gone and the sync ends (sync.SyncStopped) instead of leaving rows behind.
    s.execute(select(Account.id).where(Account.id.in_(account_ids)).with_for_update()).all()
    s.execute(select(Folder.id).where(Folder.account_id.in_(account_ids)).with_for_update()).all()
    folder_ids = select(Folder.id).where(Folder.account_id.in_(account_ids))
    drafts = select(Draft.id).where(Draft.account_id.in_(account_ids))
    s.execute(delete(DraftAttachment).where(DraftAttachment.draft_id.in_(drafts)))
    for model in (Draft, Outgoing, SyncRun, Action, BackupState, ListUnsubscribe):
        s.execute(delete(model).where(model.account_id.in_(account_ids)))
    s.execute(delete(Location).where(Location.folder_id.in_(folder_ids)))
    s.execute(delete(Folder).where(Folder.account_id.in_(account_ids)))
    s.execute(delete(Event).where(Event.account_id.in_(account_ids)))
    s.execute(delete(Account).where(Account.id.in_(account_ids)))
    for aid in account_ids:
        s.execute(delete(Setting).where(Setting.key.like(f"special:{aid}:%")))
        s.execute(delete(Setting).where(Setting.key == RETRY_PREFIX + aid))


def account_holdings(s: Session, account_id: str) -> dict[str, int]:
    """What a mailbox has in the app: messages (also those gone from the server), drafts and
    queued mail, backup archives. All zero: the mailbox never fetched anything."""
    folder_ids = select(Folder.id).where(Folder.account_id == account_id)
    return {
        "messages": s.scalar(select(func.count(func.distinct(Location.message_id)))
                             .where(Location.folder_id.in_(folder_ids))) or 0,
        "folders": s.scalar(select(func.count()).select_from(Folder).where(Folder.account_id == account_id)) or 0,
        "compose": sum(s.scalar(select(func.count()).select_from(m).where(m.account_id == account_id)) or 0
                       for m in (Draft, Outgoing)),
        "archives": s.scalar(select(func.count()).select_from(BackupState)
                             .where(BackupState.account_id == account_id)) or 0,
    }


def tidy_removed_account(s: Session, account_id: str) -> bool:
    """A mailbox was taken out of the app: its last error and a pending retry are of no use
    any more. If it never fetched anything, its row goes too (True) – nothing is left of it."""
    from .worker_control import RETRY_PREFIX
    with tenancy.system():
        acc = s.get(Account, account_id)
        if acc is None:
            return False
        acc.last_error = None
        s.execute(delete(Setting).where(Setting.key == RETRY_PREFIX + account_id))
        if any(account_holdings(s, account_id).values()):
            return False
        s.flush()
        s.expunge(acc)
        delete_account_data(s, [account_id])
        return True


def purge_account(s: Session, account_id: str) -> int:
    """Remove a mailbox that is no longer set up, for good. Its owner loses the mails that
    came only through it – not those another mailbox of theirs also has, they uploaded or
    sent. Returns how many. The content itself is left to purge_orphans (as in delete_user)."""
    with tenancy.system():
        acc = s.get(Account, account_id)
        if acc is None:
            return 0
        uid = acc.owner_id
        s.expunge(acc)
        own_folders = select(Folder.id).where(Folder.account_id == account_id)
        other_accounts = select(Account.id).where(Account.owner_id == uid, Account.id != account_id)
        came = set(s.scalars(select(Location.message_id).where(Location.folder_id.in_(own_folders))))
        came |= set(s.scalars(select(Event.message_id).where(Event.account_id == account_id,
                                                             Event.message_id.is_not(None))))
        came |= set(s.scalars(select(Outgoing.message_id).where(Outgoing.account_id == account_id)))   # sent copies
        keep = set(s.scalars(select(Location.message_id).where(Location.folder_id.in_(
            select(Folder.id).where(Folder.account_id.in_(other_accounts))))))
        keep |= set(s.scalars(select(Outgoing.message_id).where(Outgoing.account_id.in_(other_accounts))))
        keep |= set(s.scalars(select(MessageUserState.message_id).where(
            MessageUserState.owner_id == uid, MessageUserState.uploaded_at.is_not(None))))
        gone = sorted(came - keep)
        tags = select(Tag.id).where(Tag.owner_id == uid)
        for i in range(0, len(gone), 500):
            part = gone[i:i + 500]
            s.execute(delete(MessageTag).where(MessageTag.message_id.in_(part), MessageTag.tag_id.in_(tags)))
            for model in (MessageUserState, AiOpinion, DecryptedText, SubjectBox, MessageAccess):
                s.execute(delete(model).where(model.owner_id == uid, model.message_id.in_(part)))
        delete_account_data(s, [account_id])
        return len(gone)


def orphaned_messages(s: Session) -> list[int]:
    """Messages nobody may see any more (after a user was deleted)."""
    with tenancy.system():
        return list(s.scalars(select(Message.id).where(*_ORPHAN).order_by(Message.id)))


_ORPHAN = (~Message.id.in_(select(MessageAccess.message_id)), ~Message.id.in_(select(Location.message_id)))
ORPHAN_BATCH = 200


def purge_orphans(factory, store, batch: int = ORPHAN_BATCH) -> int:
    """Remove the mail content nobody has any more: rows and raw file. Returns how many.

    The worker may give a message back to somebody while this runs (the same content arrives
    in another mailbox). So every batch holds its messages and looks again before it deletes,
    and a raw file goes only after its rows are gone for good – a run that breaks off leaves
    at most a file without a row, never a row without its file."""
    from .db import session_scope
    from .models import AnalysisResult
    with tenancy.system():
        with session_scope(factory) as s:
            todo = orphaned_messages(s)
        done = 0
        for i in range(0, len(todo), batch):
            part = todo[i:i + batch]
            with session_scope(factory) as s:
                # two statements: the second one sees what was committed while the first waited
                s.execute(select(Message.id).where(Message.id.in_(part)).with_for_update()).all()
                rows = s.execute(select(Message.id, Message.sha256).where(Message.id.in_(part), *_ORPHAN)).all()
                ids = [r.id for r in rows]
                if not ids:
                    continue
                for model in (AnalysisResult, Event, MessageTag, MessageUserState, AiOpinion, DecryptedText, SubjectBox):
                    s.execute(delete(model).where(model.message_id.in_(ids)))
                s.execute(update(Draft).where(Draft.ref_message_id.in_(ids)).values(ref_message_id=None))
                s.execute(delete(Message).where(Message.id.in_(ids)))
            for r in rows:      # committed
                store.path(r.sha256).unlink(missing_ok=True)
            done += len(ids)
    return done