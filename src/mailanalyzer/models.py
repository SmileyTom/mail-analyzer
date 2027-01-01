"""Database models.

Content and location are kept apart:

* ``Message``  – one unique mail content, identified by the SHA-256 of its
  raw bytes. The raw .eml lives in the RawStore, never in the database.
* ``Location`` – where a message sits on an IMAP server
  (account / folder / UIDVALIDITY / UID). A message can have several.
* ``Event``    – append-only history (discovered, moved, deleted, ...).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    event,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
    true,
)
from sqlalchemy import and_, false, insert, or_, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, with_loader_criteria

from . import tenancy


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


def _strip_nul(value):
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, dict):
        return {_strip_nul(k): _strip_nul(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_strip_nul(v) for v in value]
    return value


@event.listens_for(Base, "before_insert", propagate=True)
@event.listens_for(Base, "before_update", propagate=True)
def _no_nul_bytes(mapper, connection, target) -> None:
    """Postgres rejects NUL (0x00) in text/json. Mail headers from the wild
    sometimes contain them; strip them from every string/JSON attribute."""
    for attr in mapper.column_attrs:
        value = getattr(target, attr.key, None)
        if isinstance(value, (str, dict, list)):
            cleaned = _strip_nul(value)
            if cleaned != value:
                setattr(target, attr.key, cleaned)


class Account(Base):
    __tablename__ = "account"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    host: Mapped[str] = mapped_column(String(255))
    username: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)

    folders: Mapped[list["Folder"]] = relationship(back_populates="account")


class Folder(Base):
    __tablename__ = "folder"
    __table_args__ = (UniqueConstraint("account_id", "name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("account.id"), index=True)
    name: Mapped[str] = mapped_column(String(1024))
    delimiter: Mapped[str | None] = mapped_column(String(8))
    special_use: Mapped[str | None] = mapped_column(String(32))  # \Junk, \Sent, ...
    selectable: Mapped[bool] = mapped_column(Boolean, default=True)
    uidvalidity: Mapped[int | None] = mapped_column(BigInteger)
    uidnext: Mapped[int | None] = mapped_column(BigInteger)
    highestmodseq: Mapped[int | None] = mapped_column(BigInteger)
    message_count: Mapped[int | None] = mapped_column(Integer)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    account: Mapped[Account] = relationship(back_populates="folders")


class Message(Base):
    __tablename__ = "message"
    # every question "mail from this address" compares lower case (0036)
    __table_args__ = (Index("ix_message_from_addr_lower", text("lower(from_addr)")),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    size: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(16), default="imap")  # imap | upload | sent
    message_id: Mapped[str | None] = mapped_column(String(998), index=True)
    subject: Mapped[str | None] = mapped_column(Text)
    from_name: Mapped[str | None] = mapped_column(String(512))
    from_addr: Mapped[str | None] = mapped_column(String(512), index=True)
    to_addrs: Mapped[str | None] = mapped_column(Text)
    date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    has_attachments: Mapped[bool] = mapped_column(Boolean, default=False)
    # file names, one per line, for the search (None: stored before 0040 and not read yet, see searchindex)
    attachment_names: Mapped[str | None] = mapped_column(Text)
    # too large: only the headers are stored (sync max_message_mb), the full mail stays on the server
    truncated: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # a copy of the user's own sent mail (stored when sending, or in a Sent folder from
    # an own address): never delivered, DKIM/SPF/DMARC do not apply (SR7 C8)
    own_sent: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    snippet: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # (upload_name / deleted_on_server_at are per user since 0017: see MessageUserState)
    # Plain text of the body (truncated) for full-text search.
    body_text: Mapped[str | None] = mapped_column(Text)
    # List-Unsubscribe / List-Id present (newsletter, mailing list); filled in the background
    is_list: Mapped[bool | None] = mapped_column(Boolean)
    # which newsletter or list (unsubscribe.list_key); filled together with is_list
    list_key: Mapped[str | None] = mapped_column(String(255), index=True)
    # Summary of the latest analysis – for list badges and search filters.
    # Values: pass | fail | none | neutral | softfail | temperror | permerror | error
    auth_dkim: Mapped[str | None] = mapped_column(String(16), index=True)
    auth_spf: Mapped[str | None] = mapped_column(String(16), index=True)
    auth_dmarc: Mapped[str | None] = mapped_column(String(16), index=True)
    auth_arc: Mapped[str | None] = mapped_column(String(16))
    # DMARC as the user's own provider saw it at delivery (trusted authserv-id only)
    auth_dmarc_delivery: Mapped[str | None] = mapped_column(String(16))
    # the policy the sender domain enforces: none | quarantine | reject ("none" also while
    # it only tests, pct=0 / t=y) – for the wording of a DMARC fail (K02)
    dmarc_policy: Mapped[str | None] = mapped_column(String(16))
    # how DMARC passed: dkim | spf | both | spf_guess (SPF on a connecting IP that was only
    # guessed, no trust boundary – never confirms the sender alone, K08)
    dmarc_via: Mapped[str | None] = mapped_column(String(16))
    # when DKIM was last verified (the keys of that day); analysed_at also moves with
    # upgrades that keep the DKIM result (F1-30)
    auth_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # when the provider stored the mail (IMAP INTERNALDATE) – unlike Date:, not set by the sender
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Space separated, with leading/trailing space: " example.org mail.example.com "
    dkim_domains: Mapped[str | None] = mapped_column(String(1024))
    # ok | warn | high – overall level of the "indicators" module
    content_risk: Mapped[str | None] = mapped_column(String(8), index=True)
    # conversation: SHA-1 of the root Message-ID ("" = no ID, None = not computed yet)
    thread_key: Mapped[str | None] = mapped_column(String(40), index=True)
    # Pipeline version this message was analysed with (0 = pending).
    analysis_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0", index=True)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    locations: Mapped[list["Location"]] = relationship(back_populates="message")
    events: Mapped[list["Event"]] = relationship(
        back_populates="message", order_by="Event.id"
    )
    # The current user's view of the message (contact check, AI verdict). The
    # per-user filter leaves exactly that user's row; in system context use
    # MessageUserState directly.
    user_state: Mapped["MessageUserState | None"] = relationship(
        uselist=False, lazy="selectin", cascade="save-update, merge")

    def _mine(self) -> "MessageUserState | None":
        """This user's state row. In system context there is no "this user":
        the relationship would hold some user's row – refuse instead of
        reading or changing another user's state."""
        if tenancy.user_id() is None:
            raise RuntimeError("per-user state of a message in system context – use state_of(s, owner, id)")
        return self.user_state

    def _state(self) -> "MessageUserState":
        if self._mine() is None:
            self.user_state = MessageUserState(message_id=self.id, owner_id=tenancy.owner_default())
        return self.user_state

    # Sender is a contact with an expected authentication (contacts.py):
    # ok | changed (other DKIM signer, still confirmed) | mismatch (not confirmed any more)
    @hybrid_property
    def contact_check(self) -> str | None:
        st = self._mine()
        return st.contact_check if st is not None else None

    @contact_check.inplace.setter
    def _contact_check_set(self, value: str | None) -> None:
        if value is not None or self._mine() is not None:
            self._state().contact_check = value

    @contact_check.inplace.expression
    @classmethod
    def _contact_check_expr(cls):
        return (select(MessageUserState.contact_check).where(MessageUserState.message_id == cls.id)
                .limit(1).scalar_subquery())

    # AI second opinion asked for by the user: ok | caution | suspicious (never makes the light greener)
    @hybrid_property
    def ai_verdict(self) -> str | None:
        st = self._mine()
        return st.ai_verdict if st is not None else None

    @ai_verdict.inplace.setter
    def _ai_verdict_set(self, value: str | None) -> None:
        if value is not None or self._mine() is not None:
            self._state().ai_verdict = value

    @ai_verdict.inplace.expression
    @classmethod
    def _ai_verdict_expr(cls):
        return (select(MessageUserState.ai_verdict).where(MessageUserState.message_id == cls.id)
                .limit(1).scalar_subquery())

    # The current user's upload of this mail and whether it is gone from all of
    # their mailboxes (read-only here: system code writes them with state_of()).
    @property
    def uploaded_at(self) -> datetime | None:
        st = self._mine()
        return st.uploaded_at if st is not None else None

    @property
    def upload_name(self) -> str | None:
        st = self._mine()
        return st.upload_name if st is not None else None

    @property
    def deleted_on_server_at(self) -> datetime | None:
        st = self._mine()
        return st.deleted_on_server_at if st is not None else None


class Location(Base):
    __tablename__ = "location"
    __table_args__ = (
        UniqueConstraint("folder_id", "uidvalidity", "uid"),
        Index("ix_location_active", "folder_id", "removed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("message.id"), index=True)
    folder_id: Mapped[int] = mapped_column(ForeignKey("folder.id"), index=True)
    uidvalidity: Mapped[int] = mapped_column(BigInteger)
    uid: Mapped[int] = mapped_column(BigInteger)
    flags: Mapped[str] = mapped_column(String(1024), default="")
    internaldate: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Set when the UID vanished from the server; cleared if it reappears.
    missing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set once the disappearance was resolved (moved / deleted). Final.
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # False until the appearance was recorded as an event.
    announced: Mapped[bool] = mapped_column(Boolean, default=False)

    message: Mapped[Message] = relationship(back_populates="locations")
    folder: Mapped[Folder] = relationship()

    @property
    def is_seen(self) -> bool:
        return "\\Seen" in self.flags.split()


class Event(Base):
    __tablename__ = "event"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int | None] = mapped_column(ForeignKey("message.id"), index=True)
    account_id: Mapped[str | None] = mapped_column(String(64), index=True)
    # discovered | added_to_folder | moved | removed_from_folder |
    # deleted_on_server | restored | uploaded | folder_reset
    type: Mapped[str] = mapped_column(String(32), index=True)
    folder_from: Mapped[str | None] = mapped_column(String(1024))
    folder_to: Mapped[str | None] = mapped_column(String(1024))
    details: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # events without account (uploads): whose they are
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)

    message: Mapped[Message | None] = relationship(back_populates="events")


class AnalysisResult(Base):
    """Output of one analysis module for one message. Re-runs add rows;
    the newest row (highest id) per module is the current one."""

    __tablename__ = "analysis_result"
    __table_args__ = (Index("ix_analysis_msg_module", "message_id", "module"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("message.id"))
    module: Mapped[str] = mapped_column(String(32))
    module_version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(16))  # pass|fail|neutral|none|info|error ...
    summary: Mapped[str | None] = mapped_column(String(512))
    result: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BackupState(Base):
    """Which archive was written for which account/period, and from what content."""

    __tablename__ = "backup_state"
    __table_args__ = (UniqueConstraint("account_id", "period"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[str] = mapped_column(String(64))
    period: Mapped[str] = mapped_column(String(7))  # "2024" or "2025-03"
    content_hash: Mapped[str] = mapped_column(String(64))
    archive_name: Mapped[str] = mapped_column(String(255))
    message_count: Mapped[int] = mapped_column(Integer)
    archive_size: Mapped[int | None] = mapped_column(BigInteger)
    written_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Action(Base):
    """A change the user made on the server (move, flags). Doubles as audit log.

    One row per message; a multi-select action shares a ``batch_id`` so the
    whole batch can be undone at once.
    """

    __tablename__ = "action"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[str] = mapped_column(String(32), index=True)
    account_id: Mapped[str] = mapped_column(String(64), index=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("message.id"), index=True)
    # move | add_flag | remove_flag | delete (empty the trash) | append (restore)
    kind: Mapped[str] = mapped_column(String(16))
    # archive | junk | trash | move | seen | unseen | flag | unflag | undo | empty_trash | restore
    purpose: Mapped[str] = mapped_column(String(16))
    flag: Mapped[str | None] = mapped_column(String(32))
    source_folder: Mapped[str] = mapped_column(String(1024))
    source_uidvalidity: Mapped[int] = mapped_column(BigInteger)
    source_uid: Mapped[int] = mapped_column(BigInteger)
    target_folder: Mapped[str | None] = mapped_column(String(1024))
    result_uid: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|done|failed|undone
    error: Mapped[str | None] = mapped_column(Text)
    undo_of: Mapped[int | None] = mapped_column(ForeignKey("action.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Tag(Base):
    """Local label – never written to the server."""

    __tablename__ = "tag"
    __table_args__ = (UniqueConstraint("owner_id", "name", name="uq_tag_owner_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    name: Mapped[str] = mapped_column(String(64))
    color: Mapped[str] = mapped_column(String(16), default="#0a84ff")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MessageTag(Base):
    __tablename__ = "message_tag"

    message_id: Mapped[int] = mapped_column(ForeignKey("message.id"), primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tag.id"), primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SavedSearch(Base):
    __tablename__ = "saved_search"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    name: Mapped[str] = mapped_column(String(128))
    query: Mapped[str] = mapped_column(String(1024))
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Setting(Base):
    """System-wide values (configuration overlay, backup status …). Values
    of one user live in UserSetting."""

    __tablename__ = "setting"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AccountRecord(Base):
    """A mailbox set up in the app (accounts from config.yaml are not stored
    here). Passwords are encrypted, see secretbox.py."""

    __tablename__ = "account_config"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)              # AccountConfig without secrets
    imap_secret: Mapped[str | None] = mapped_column(Text)
    smtp_secret: Mapped[str | None] = mapped_column(Text)  # only if it differs from IMAP
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SyncRun(Base):
    __tablename__ = "sync_run"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[str] = mapped_column(String(64), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="running")  # running|ok|error
    stats: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)


class AuthCredential(Base):
    """Login factors: password hash, TOTP secrets, passkeys, recovery codes."""

    __tablename__ = "auth_credential"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    kind: Mapped[str] = mapped_column(String(16), index=True)  # password | totp | passkey | recovery
    name: Mapped[str] = mapped_column(String(64), default="")
    data: Mapped[dict | None] = mapped_column(JSON)
    pending: Mapped[bool] = mapped_column(Boolean, default=False)  # TOTP not confirmed yet
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthSession(Base):
    """A browser session. ``id`` is the SHA-256 of the cookie token. auth_at is
    None while the login is still in progress."""

    __tablename__ = "auth_session"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    auth_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    flow: Mapped[dict | None] = mapped_column(JSON)  # running login/re-auth: factors done, challenge
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # who logged in – None while the login is still running
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)
    # how the login happened: None = own factors, "ha" = through Home Assistant (never "fresh")
    via: Mapped[str | None] = mapped_column(String(16))
    # the user's key-ring key, sealed with a key derived from the cookie token (keystore.py):
    # without the browser's cookie the database cannot open it
    key_box: Mapped[str | None] = mapped_column(Text)


class Draft(Base):
    """A mail being written (local only, never stored on the server)."""

    __tablename__ = "draft"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[str] = mapped_column(String(64), index=True)
    identity: Mapped[str] = mapped_column(String(512))
    to_addrs: Mapped[str] = mapped_column(Text, default="")
    cc_addrs: Mapped[str] = mapped_column(Text, default="")
    bcc_addrs: Mapped[str] = mapped_column(Text, default="")
    subject: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    body_html: Mapped[str | None] = mapped_column(Text)   # cleaned formatted text; None = plain text
    # new | reply | reply_all | forward | forward_attachments | forward_attachment
    mode: Mapped[str] = mapped_column(String(24), default="new")
    ref_message_id: Mapped[int | None] = mapped_column(ForeignKey("message.id"))
    in_reply_to: Mapped[str | None] = mapped_column(String(998))
    references: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(16), default="editing")  # editing | queued
    # OpenPGP: auto (encrypt when every recipient has a key) | encrypt | sign | off
    crypto: Mapped[str] = mapped_column(String(8), default="auto", server_default="auto")
    # how the files of this mail travel: "" (as the user's setting says) | attach | shuttle
    via: Mapped[str] = mapped_column(String(8), default="", server_default="")
    drop_token: Mapped[str | None] = mapped_column(String(32))    # the transfer with the files that go by Shuttle
    drop_days: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DraftAttachment(Base):
    __tablename__ = "draft_attachment"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("draft.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(128), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Outgoing(Base):
    """Outbox: one row per mail to send.

    state: queued → sending → sent | failed | cancelled | uncertain.
    ``uncertain`` = the connection broke after DATA; the mail may or may not
    have been delivered – never retried automatically.
    """

    __tablename__ = "outgoing"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="mail")  # mail | test
    draft_id: Mapped[int | None] = mapped_column(Integer)
    message_id: Mapped[int] = mapped_column(ForeignKey("message.id"))   # stored copy (with Bcc)
    header_message_id: Mapped[str | None] = mapped_column(String(998), index=True)
    envelope_from: Mapped[str] = mapped_column(String(512))
    rcpt_to: Mapped[list] = mapped_column(JSON)
    subject: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    send_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    smtp_response: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # copy in the server's Sent folder: pending | done | failed | skipped
    append_state: Mapped[str] = mapped_column(String(16), default="pending")
    append_error: Mapped[str | None] = mapped_column(Text)
    # the mail that was answered/forwarded – gets \Answered / $Forwarded
    ref_message_id: Mapped[int | None] = mapped_column(Integer)
    ref_flag: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Contact(Base):
    """Address book entry (local, never written to a server)."""

    __tablename__ = "contact"
    __table_args__ = (UniqueConstraint("owner_id", "uid", name="uq_contact_owner_uid"),
                      UniqueConstraint("owner_id", "dav_name", name="uq_contact_owner_dav_name"),
                      # one copy of a shared contact per address book (NULL: a contact of one's own)
                      Index("uq_contact_shared_copy", "owner_id", "shared_from", unique=True))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(256), default="")
    notes: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(16), default="manual")  # mail | manual | import
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # ``name`` is what the app shows; the parts are for sorting and for other programs (vCard N)
    given_name: Mapped[str | None] = mapped_column(String(128))
    family_name: Mapped[str | None] = mapped_column(String(128))
    prefix: Mapped[str | None] = mapped_column(String(64))             # "Dr."
    suffix: Mapped[str | None] = mapped_column(String(64))             # "jr."
    nickname: Mapped[str | None] = mapped_column(String(128))
    organization: Mapped[str | None] = mapped_column(String(256))
    job_title: Mapped[str | None] = mapped_column(String(128))
    birthday: Mapped[str | None] = mapped_column(String(10))           # "1980-05-17", without a year "--05-17"
    uid: Mapped[str] = mapped_column(String(64), default=lambda: str(uuid.uuid4()))   # stays, for vCard and devices
    # vCard lines the app does not know, kept as they came; loaded only where they are needed
    extra: Mapped[list | None] = mapped_column(JSON, deferred=True)
    photo_sha: Mapped[str | None] = mapped_column(String(64))          # set while the contact has a photo (ContactPhoto)
    # for devices (CardDAV): the name of the card, which stays, and a count of its changes
    dav_name: Mapped[str] = mapped_column(String(255), default=lambda ctx: dav_name_for(
        ctx.get_current_parameters().get("uid") or ""))
    rev: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # e-mail addresses a device took away, with what the app knew about them: they come back
    # as they were when the address is entered again (dav.py)
    dropped: Mapped[dict | None] = mapped_column(JSON, deferred=True)
    # a contact another user shares with this one: the app keeps this copy in step with theirs
    # (sharing.py). shared_level: read | write.
    shared_from: Mapped[int | None] = mapped_column(Integer, index=True)
    shared_owner: Mapped[int | None] = mapped_column(Integer)
    shared_level: Mapped[str | None] = mapped_column(String(8))
    shared_rev: Mapped[int | None] = mapped_column(Integer)     # the owner's rev this copy was last made from
    # When this user said "I know this contact". Until then the addresses of a contact somebody
    # else put into the address book take no warning away: they are checked like those of a
    # sender who is not in it (SR8b H8-02). Empty again when the owner adds an address.
    share_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # the birthday is in the list, the hint, the notification and the calendar (birthdays.py)
    birthday_in_calendar: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # Whether phones and tablets are given the contact. Each user's own, also for a contact
    # somebody shares. Left open when a contact is made, it follows what the user chose for
    # new contacts (see _note_card_changes); the contacts that were there before stay on.
    on_devices: Mapped[bool] = mapped_column(Boolean, server_default=true())

    addresses: Mapped[list["ContactAddress"]] = relationship(
        back_populates="contact", cascade="all, delete-orphan", order_by="ContactAddress.id")
    phones: Mapped[list["ContactPhone"]] = relationship(
        back_populates="contact", cascade="all, delete-orphan", order_by="ContactPhone.position, ContactPhone.id")
    postals: Mapped[list["ContactPostal"]] = relationship(
        back_populates="contact", cascade="all, delete-orphan", order_by="ContactPostal.position, ContactPostal.id")
    urls: Mapped[list["ContactUrl"]] = relationship(
        back_populates="contact", cascade="all, delete-orphan", order_by="ContactUrl.id")
    domains: Mapped[list["ContactDomain"]] = relationship(
        back_populates="contact", cascade="all, delete-orphan", order_by="ContactDomain.domain")
    tags: Mapped[list["ContactTag"]] = relationship(cascade="all, delete-orphan", order_by="ContactTag.id")


class ContactPhone(Base):
    """A telephone number of a contact."""

    __tablename__ = "contact_phone"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    number: Mapped[str] = mapped_column(String(64))                    # as typed
    number_norm: Mapped[str] = mapped_column(String(32), index=True)   # digits, "+" in front: to search and compare
    label: Mapped[str | None] = mapped_column(String(64))
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    contact: Mapped[Contact] = relationship(back_populates="phones")


class ContactPostal(Base):
    """A postal address of a contact."""

    __tablename__ = "contact_postal"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    label: Mapped[str | None] = mapped_column(String(64))
    street: Mapped[str | None] = mapped_column(String(256))
    extended: Mapped[str | None] = mapped_column(String(256))          # c/o, floor
    postal_code: Mapped[str | None] = mapped_column(String(32))
    city: Mapped[str | None] = mapped_column(String(128))
    region: Mapped[str | None] = mapped_column(String(128))
    country: Mapped[str | None] = mapped_column(String(128))
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    contact: Mapped[Contact] = relationship(back_populates="postals")


class ContactUrl(Base):
    """A web page of a contact."""

    __tablename__ = "contact_url"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    url: Mapped[str] = mapped_column(String(1024))
    label: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    contact: Mapped[Contact] = relationship(back_populates="urls")


class ContactPhoto(Base):
    """The photo of a contact, as the app made it from what came in: a JPEG of at most
    512 × 512, a small one for lists and – where what came in was larger – one of at most
    1024 × 1024 for the card of the contact. Apart from the contact, so that lists never load it."""

    __tablename__ = "contact_photo"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id", ondelete="CASCADE"), unique=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    sha256: Mapped[str] = mapped_column(String(64), index=True)         # of ``data``: the address of the picture
    data: Mapped[bytes] = mapped_column(LargeBinary)
    thumb: Mapped[bytes] = mapped_column(LargeBinary)
    large: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)   # only the card of a contact shows it
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ContactImport(Base):
    """One import into the address book and what it takes to undo it."""

    __tablename__ = "contact_import"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    filename: Mapped[str] = mapped_column(String(255), default="")
    stats: Mapped[dict | None] = mapped_column(JSON)                    # {"new": n, "added": n, …}
    undo: Mapped[dict | None] = mapped_column(JSON, deferred=True)      # contactimport.undo
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def dav_name_for(uid: str) -> str:
    """The name a card has for devices: its UID where that is harmless in an address, else a new one."""
    import re
    return (uid if re.fullmatch(r"[A-Za-z0-9._-]{1,200}", uid) else str(uuid.uuid4())) + ".vcf"


class ContactChange(Base):
    """What changed in an address book, in order: devices ask "what is new since …?"."""

    __tablename__ = "contact_change"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    dav_name: Mapped[str] = mapped_column(String(255))
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DavResource(Base):
    """A card a device keeps in the address book that is not a contact (a group of cards):
    stored and handed out as it came, never shown or read by the app."""

    __tablename__ = "dav_resource"
    __table_args__ = (UniqueConstraint("owner_id", "name", name="uq_dav_resource_owner_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    name: Mapped[str] = mapped_column(String(255))
    etag: Mapped[str] = mapped_column(String(64))
    data: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ShareLink(Base):
    """Two users may share contacts with each other once one asked and the other agreed.
    Each of them has a row of their own about the other (``owner_id`` about ``peer_id``)."""

    __tablename__ = "share_link"
    __table_args__ = (UniqueConstraint("owner_id", "peer_id", name="uq_share_link_owner_peer"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    peer_id: Mapped[int] = mapped_column(Integer, index=True)
    # asked (I asked) | invited (they asked me) | accepted | declined (I said no) | refused (they said no)
    # | ended (I ended it) | left (they ended it)
    state: Mapped[str] = mapped_column(String(12))
    # tags the other one gives along with a contact become tags of mine – unless I switch that off
    take_tags: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ContactShare(Base):
    """A user shares one contact, or the whole address book (``contact_id`` empty), with another."""

    __tablename__ = "contact_share"
    __table_args__ = (UniqueConstraint("owner_id", "grantee_id", "contact_id", name="uq_contact_share"),
                      # NULLs are distinct in a unique constraint: the whole address book once per pair
                      Index("uq_contact_share_book", "owner_id", "grantee_id", unique=True,
                            sqlite_where=text("contact_id IS NULL"), postgresql_where=text("contact_id IS NULL")))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    grantee_id: Mapped[int] = mapped_column(Integer, index=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contact.id", ondelete="CASCADE"), index=True)
    level: Mapped[str] = mapped_column(String(8), default="read")           # read | write
    with_tags: Mapped[bool] = mapped_column(Boolean, default=False)
    with_expectation: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ShareSkip(Base):
    """A shared contact its receiver does not want in their address book."""

    __tablename__ = "share_skip"
    __table_args__ = (UniqueConstraint("owner_id", "source_id", name="uq_share_skip"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    source_id: Mapped[int] = mapped_column(Integer, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ContactTrash(Base):
    """A deleted contact with everything it had. It left the tables of the address book
    when it was deleted; from here it comes back as it was, or is gone after 30 days."""

    __tablename__ = "contact_trash"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    uid: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(256), default="")
    summary: Mapped[str | None] = mapped_column(String(512))          # first address and number, for the list
    source: Mapped[str] = mapped_column(String(16), default="app")    # app | device | share
    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    data: Mapped[dict] = mapped_column(JSON, deferred=True)           # contacttrash.dump


class ContactDomain(Base):
    """A domain of a contact: confirmed mail from any address there gets the tags of
    the contact, and new addresses may join the address book on their own."""

    __tablename__ = "contact_domain"
    __table_args__ = (UniqueConstraint("owner_id", "domain", name="uq_contact_domain_owner_domain"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    domain: Mapped[str] = mapped_column(String(255))                 # lower case, punycode
    include_sub: Mapped[bool] = mapped_column(Boolean, default=True)
    auto_add: Mapped[bool] = mapped_column(Boolean, default=False)   # new addresses join the address book
    skipped: Mapped[list | None] = mapped_column(JSON)               # removed by the user: never added again
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    contact: Mapped[Contact] = relationship(back_populates="domains")
    tags: Mapped[list["ContactTag"]] = relationship(cascade="all, delete-orphan", order_by="ContactTag.id")


class ContactTag(Base):
    """A tag that confirmed mail gets by itself: of a contact, one of its domains or
    one of its addresses (exactly one of the three is set)."""

    __tablename__ = "contact_tag"
    __table_args__ = (UniqueConstraint("tag_id", "contact_id"), UniqueConstraint("tag_id", "domain_id"),
                      UniqueConstraint("tag_id", "address_id"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tag.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contact.id", ondelete="CASCADE"), index=True)
    domain_id: Mapped[int | None] = mapped_column(ForeignKey("contact_domain.id", ondelete="CASCADE"), index=True)
    address_id: Mapped[int | None] = mapped_column(ForeignKey("contact_address.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    tag: Mapped[Tag] = relationship(lazy="joined", innerjoin=True)


class ContactAddress(Base):
    """One address of a contact and how mail from it is normally authenticated."""

    __tablename__ = "contact_address"
    __table_args__ = (UniqueConstraint("owner_id", "address", name="uq_contact_address_owner_address"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    address: Mapped[str] = mapped_column(String(512))  # lower case
    label: Mapped[str | None] = mapped_column(String(64))
    # learn: take it from the next confirmed mail | learned | manual (DMARC must pass) | off
    expect_mode: Mapped[str] = mapped_column(String(16), default="learn")
    expect_dmarc: Mapped[str | None] = mapped_column(String(16))     # "pass" or None
    expect_dkim: Mapped[list | None] = mapped_column(JSON)            # aligned DKIM domains
    expect_spf: Mapped[str | None] = mapped_column(String(255))       # aligned SPF domain
    learned_from_message_id: Mapped[int | None] = mapped_column(Integer)
    learned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_result: Mapped[str | None] = mapped_column(String(16))      # ok | changed | mismatch
    deviation_count: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=utcnow)
    # joined the address book by itself (ContactDomain.auto_add); until the user has looked at
    # it, mail from it has none of the privileges of contacts (contacts.trusted)
    auto_added: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # mail also gets the tags of the contact and of the domain, not only its own
    inherit_tags: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    contact: Mapped[Contact] = relationship(back_populates="addresses")
    tags: Mapped[list["ContactTag"]] = relationship(cascade="all, delete-orphan", order_by="ContactTag.id")

    @property
    def is_new(self) -> bool:
        return bool(self.auto_added) and self.reviewed_at is None


class ListUnsubscribe(Base):
    """The user asked to be taken off a newsletter: the last request per newsletter and
    mailbox. The app knows that it asked, never that the sender complied."""

    __tablename__ = "list_unsubscribe"
    __table_args__ = (UniqueConstraint("owner_id", "account_id", "list_key", name="uq_list_unsubscribe"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    account_id: Mapped[str] = mapped_column(String(64), index=True)
    list_key: Mapped[str] = mapped_column(String(255))
    method: Mapped[str] = mapped_column(String(16))              # one_click | mail | web
    target: Mapped[str | None] = mapped_column(String(255))      # host or address it went to
    draft_id: Mapped[int | None] = mapped_column(Integer)        # mail: counts once the draft was sent
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ApiToken(Base):
    """Access key for the MCP endpoint. Only a hash is stored; the key itself
    is shown once when it is created."""

    __tablename__ = "api_token"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefix: Mapped[str] = mapped_column(String(16))      # first characters, to recognise it
    scope: Mapped[str] = mapped_column(String(16), default="mcp")
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # where a device password was last used from (devices.find): country, kind of network, operator
    last_country: Mapped[str | None] = mapped_column(String(2))
    last_net: Mapped[str | None] = mapped_column(String(16))
    last_org: Mapped[str | None] = mapped_column(String(120))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class McpCall(Base):
    """Log of MCP tool calls (no content, only tool, arguments and outcome)."""

    __tablename__ = "mcp_call"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    caller: Mapped[str] = mapped_column(String(64))
    token_id: Mapped[int | None] = mapped_column(Integer)
    tool: Mapped[str] = mapped_column(String(64))
    arguments: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16))
    result_count: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String(500))


class BimiLogo(Base):
    """BIMI logo of a sender domain, fetched in the background (bimilogo.py)."""

    __tablename__ = "bimi_logo"

    domain: Mapped[str] = mapped_column(String(255), primary_key=True)  # From domain, lower case
    status: Mapped[str] = mapped_column(String(16))          # ok | none | error
    source: Mapped[str | None] = mapped_column(String(8))    # vmc | self
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    svg: Mapped[str | None] = mapped_column(Text)            # cleaned SVG
    issuer: Mapped[str | None] = mapped_column(String(255))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    record_domain: Mapped[str | None] = mapped_column(String(255))
    checked_mode: Mapped[str | None] = mapped_column(String(8))   # setting the check ran with
    error: Mapped[str | None] = mapped_column(String(255))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AiProvider(Base):
    """An AI provider for the in-app assistant. The API key is encrypted
    (secretbox, purpose "ai:<id>")."""

    __tablename__ = "ai_provider"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))           # anthropic | openai | gemini | mistral | ollama | compatible
    name: Mapped[str] = mapped_column(String(64))
    base_url: Mapped[str | None] = mapped_column(String(512))
    model: Mapped[str] = mapped_column(String(128))
    api_key: Mapped[str | None] = mapped_column(Text)        # encrypted
    level: Mapped[str] = mapped_column(String(8), default="meta")   # what the assistant may see
    pseudonymize: Mapped[bool] = mapped_column(Boolean, default=False)  # hide address local parts
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    # set by the admin: other users may use it (they never see the key)
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AiOpinion(Base):
    """AI second opinion on one message (asked for by the user)."""

    __tablename__ = "ai_opinion"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    message_id: Mapped[int] = mapped_column(ForeignKey("message.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    provider: Mapped[str] = mapped_column(String(160))     # name · model
    verdict: Mapped[str] = mapped_column(String(16))       # ok | caution | suspicious
    summary: Mapped[str] = mapped_column(Text)
    reasons: Mapped[list | None] = mapped_column(JSON)
    level: Mapped[str] = mapped_column(String(8))          # what the model was shown


class AiUsage(Base):
    """Requests per day and provider (for the daily limit and the overview)."""

    __tablename__ = "ai_usage"

    day: Mapped[str] = mapped_column(String(10), primary_key=True)          # YYYY-MM-DD (UTC)
    provider_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, primary_key=True, default=tenancy.owner_default)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    chars_in: Mapped[int] = mapped_column(BigInteger, default=0)
    chars_out: Mapped[int] = mapped_column(BigInteger, default=0)


# ---------------------------------------------------------------- multi-user
class AppUser(Base):
    """A person using the app. User 1 is the admin and owns everything from
    single-user times; most installations never get a second one."""

    __tablename__ = "app_user"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)        # lower case, login name
    display_name: Mapped[str] = mapped_column(String(128), default="")
    role: Mapped[str] = mapped_column(String(8), default="user")          # admin | user
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # one-time setup link (only the SHA-256 is stored)
    invite_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    invite_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # the profile picture (avatars.py): "b:<key>" one that comes with the app, "u:<sha256>" an own
    # one (user_avatar), nothing: the initials
    avatar: Mapped[str | None] = mapped_column(String(80))

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def label(self) -> str:
        return self.display_name or self.username


class UserAvatar(Base):
    """A user's own profile picture, as the app drew it from the file that came in. Every
    user may see it (next to the name, in Shuttle), so it is not limited to its owner; only
    the owner and the system write it (Postgres: migration 0053)."""

    __tablename__ = "user_avatar"

    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), index=True)         # of ``data``: the address of the picture
    data: Mapped[bytes] = mapped_column(LargeBinary)                    # WebP, 256 × 256, moving if the file moved
    still: Mapped[bytes] = mapped_column(LargeBinary)                   # WebP, 256 × 256, never moving
    thumb: Mapped[bytes] = mapped_column(LargeBinary)                   # WebP, 96 × 96, never moving
    animated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class HaLink(Base):
    """A Home Assistant user (its id, opaque text) linked to a user of this
    app by an admin – the only way a Home Assistant login finds a user."""

    __tablename__ = "ha_link"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ha_user_id: Mapped[str] = mapped_column(String(128), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    note: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class HaLoginNonce(Base):
    """Nonce of a Home Assistant login token already used (no replay)."""

    __tablename__ = "ha_login_nonce"

    nonce: Mapped[str] = mapped_column(String(128), primary_key=True)
    used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class MessageAccess(Base):
    """Which user may see which message. Filled where messages come in (sync
    of the user's account, upload, sending). Kept when the mail is deleted on
    the server, so the history stays visible to its owner."""

    __tablename__ = "message_access"

    owner_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("message.id"), primary_key=True, index=True)


class MessageUserState(Base):
    """Per-user results for a message: contact check and AI verdict."""

    __tablename__ = "message_user_state"

    owner_id: Mapped[int] = mapped_column(Integer, primary_key=True, default=tenancy.owner_default)
    message_id: Mapped[int] = mapped_column(ForeignKey("message.id"), primary_key=True, index=True)
    contact_check: Mapped[str | None] = mapped_column(String(16), index=True)
    ai_verdict: Mapped[str | None] = mapped_column(String(16))
    # the tags of the sender's contact were decided: a tag the user takes off stays off
    tags_done: Mapped[bool | None] = mapped_column(Boolean)
    # this user uploaded the mail (and as which file) – the content is shared, the upload is not
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    upload_name: Mapped[str | None] = mapped_column(String(512))
    # gone from every one of this user's mailboxes
    deleted_on_server_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


def state_of(s, owner_id: int, message_id: int) -> MessageUserState:
    """A user's state row for a message, created when missing (any context)."""
    with tenancy.system():
        st = s.get(MessageUserState, (owner_id, message_id))
        if st is None:
            st = MessageUserState(owner_id=owner_id, message_id=message_id)
            s.add(st)
    return st


class UserSetting(Base):
    """Preferences of one user (view, colours, MCP, AI limit …)."""

    __tablename__ = "user_setting"

    owner_id: Mapped[int] = mapped_column(Integer, primary_key=True, default=tenancy.owner_default)
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


def add_message(s: Session, msg: "Message", owner_id: int) -> None:
    """Store new mail content and make it visible to its first user. The
    content row itself belongs to nobody (it is shared by SHA-256), so it is
    written outside the user context – with row-level security a user could
    not insert a row they cannot see yet."""
    with tenancy.system():
        s.add(msg)
        s.flush()
        grant(s, owner_id, msg.id)
        s.flush()


def grant(s: Session, owner_id: int, message_id: int) -> None:
    """Make a message visible to a user (idempotent). Only the app grants
    access – after a sync, an upload of the same bytes or a sent mail – never
    a user's own statement: with row-level security the database refuses
    inserts into message_access for users (SR4 A4-03). So only this one
    statement runs as the system."""
    if s.get(MessageAccess, (owner_id, message_id), execution_options={"all_users": True}) is None:
        s.execute(insert(MessageAccess).values(owner_id=owner_id, message_id=message_id)
                  .execution_options(all_users=True))


def owners_of(s: Session, message_id: int) -> list[int]:
    """Users who can see a message (system context)."""
    return list(s.scalars(select(MessageAccess.owner_id).where(MessageAccess.message_id == message_id)
                          .execution_options(all_users=True)))


def set_state(s: Session, owner_id: int, message_id: int, **values) -> None:
    """Write a user's contact check / AI verdict for a message."""
    row = s.get(MessageUserState, (owner_id, message_id))
    if row is None:
        if all(v is None for v in values.values()):
            return
        row = MessageUserState(owner_id=owner_id, message_id=message_id)
        s.add(row)
    for k, v in values.items():
        setattr(row, k, v)


def account_owner(s: Session, account_id: str | None) -> int | None:
    if not account_id:
        return None
    acc = s.get(Account, account_id)
    return acc.owner_id if acc is not None else None


# ------------------------------------------------- OpenPGP keys of the users (keystore.py)
class Keyring(Base):
    """A user's key ring: the key-ring key (32 random bytes) that encrypts the
    user's private keys, stored wrapped – with the app key (protection
    "standard") or only with the user's own secrets (protection "strict":
    password, passkey, emergency code, optionally an admin's escrow key)."""

    __tablename__ = "keyring"

    owner_id: Mapped[int] = mapped_column(Integer, primary_key=True, default=tenancy.owner_default)
    mode: Mapped[str] = mapped_column(String(8), default="standard")      # standard | strict
    std_box: Mapped[str | None] = mapped_column(Text)                     # secretbox, standard only
    wraps: Mapped[list | None] = mapped_column(JSON)                      # strict: [{kind, id, salt, box …}]
    prf_salt: Mapped[str | None] = mapped_column(String(64))              # passkey PRF input (base64url)
    escrow_pub: Mapped[str | None] = mapped_column(String(64))            # admins: X25519 public key
    escrow_box: Mapped[str | None] = mapped_column(Text)                  # its private key, under the ring key
    recovery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UserKey(Base):
    """An OpenPGP key (kind "pgp") or an S/MIME certificate (kind "smime") of a
    user for one of their addresses. The private part is encrypted with the
    user's key-ring key."""

    __tablename__ = "user_key"
    __table_args__ = (UniqueConstraint("owner_id", "fingerprint"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    address: Mapped[str] = mapped_column(String(320), index=True)          # lower case
    fingerprint: Mapped[str] = mapped_column(String(64))                   # lower-case hex
    algorithm: Mapped[str] = mapped_column(String(32), default="")         # cv25519 | pq | imported …
    public_data: Mapped[bytes] = mapped_column(LargeBinary)                # OpenPGP certificate | PEM chain
    secret_box: Mapped[bytes] = mapped_column(LargeBinary)                 # nonce + AES-GCM(ring key, TSK | PKCS#8)
    source: Mapped[str] = mapped_column(String(16), default="generated")   # generated | imported
    kind: Mapped[str] = mapped_column(String(8), default="pgp")            # pgp | smime
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class KeyDirectory(Base):
    """Public keys of the users' addresses for everybody in this app (so app
    users can write to each other encrypted). Written by the system only."""

    __tablename__ = "key_directory"
    __table_args__ = (UniqueConstraint("address", "fingerprint"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    address: Mapped[str] = mapped_column(String(320), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    owner_id: Mapped[int] = mapped_column(Integer, index=True)
    public_data: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # the owner's key from another mail program ("also mine"): used together with the
    # app key, never alone (Review 7, B1)
    extra: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class DecryptedText(Base):
    """Decrypted subject and text of an encrypted mail for one user's search –
    only with the admin setting "store decrypted text for search" and never
    for a key ring under strict protection (web/e2eview.py)."""

    __tablename__ = "decrypted_text"

    owner_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    message_id: Mapped[int] = mapped_column(ForeignKey("message.id", ondelete="CASCADE"), primary_key=True)
    subject: Mapped[str | None] = mapped_column(Text)
    body_text: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SubjectBox(Base):
    """The protected subject of an encrypted mail for one user's mail list, sealed with the
    user's ring key (keystore.seal_subject) – readable only while that ring is open, under
    either protection. ``state`` says why there is none: the list does not try such a mail
    again on every view."""

    __tablename__ = "subject_box"

    owner_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    message_id: Mapped[int] = mapped_column(ForeignKey("message.id", ondelete="CASCADE"), primary_key=True)
    box: Mapped[bytes | None] = mapped_column(LargeBinary)
    state: Mapped[str] = mapped_column(String(8), default="ok")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# Models whose rows belong to a user directly (column owner_id).
OWNED = (Account, AccountRecord, Tag, SavedSearch, AuthCredential, AuthSession, Contact, ContactAddress,
         ContactDomain, ContactTag, ContactPhone, ContactPostal, ContactUrl, ContactPhoto, ContactImport, ContactTrash, ContactChange, DavResource, ShareLink, ContactShare, ShareSkip,
         ListUnsubscribe,
         ApiToken, McpCall, AiOpinion, AiUsage, MessageAccess, MessageUserState, UserSetting, Keyring, UserKey,
         DecryptedText, SubjectBox)
# Rows reached through an account the user owns.
BY_ACCOUNT = (Folder, SyncRun, Action, BackupState, Draft, Outgoing)
# Shared by everyone on purpose: system values, content-derived caches.
GLOBAL = ("Setting", "BimiLogo",
          # login through Home Assistant: used before anybody is logged in; links are
          # managed by admins only (Postgres: admins only, migration 0025)
          "HaLink", "HaLoginNonce",
          # public keys of the users' addresses: readable by all users, written by the system
          "KeyDirectory")


def _owned_accounts(uid: int):
    return select(Account.id).where(Account.owner_id == uid)


def _visible_messages(uid: int):
    return select(MessageAccess.message_id).where(MessageAccess.owner_id == uid)


def _criteria(uid: int) -> list:
    opts = [with_loader_criteria(m, lambda cls: cls.owner_id == uid, include_aliases=True)
            for m in OWNED if m is not AuthSession]
    opts += [
        with_loader_criteria(AuthSession, lambda cls: cls.owner_id == uid, include_aliases=True),
        with_loader_criteria(AiProvider, lambda cls: or_(cls.owner_id == uid, cls.shared.is_(True)),
                             include_aliases=True),
        with_loader_criteria(AppUser, lambda cls: cls.id == uid, include_aliases=True),
        with_loader_criteria(Message, lambda cls: cls.id.in_(
            select(MessageAccess.message_id).where(MessageAccess.owner_id == uid)), include_aliases=True),
        with_loader_criteria(AnalysisResult, lambda cls: cls.message_id.in_(
            select(MessageAccess.message_id).where(MessageAccess.owner_id == uid)), include_aliases=True),
        with_loader_criteria(Location, lambda cls: cls.folder_id.in_(
            select(Folder.id).where(Folder.account_id.in_(
                select(Account.id).where(Account.owner_id == uid)))), include_aliases=True),
        with_loader_criteria(Event, lambda cls: or_(
            cls.account_id.in_(select(Account.id).where(Account.owner_id == uid)),
            and_(cls.account_id.is_(None), cls.owner_id == uid)), include_aliases=True),
        with_loader_criteria(MessageTag, lambda cls: cls.tag_id.in_(
            select(Tag.id).where(Tag.owner_id == uid)), include_aliases=True),
        with_loader_criteria(DraftAttachment, lambda cls: cls.draft_id.in_(
            select(Draft.id).where(Draft.account_id.in_(
                select(Account.id).where(Account.owner_id == uid)))), include_aliases=True),
    ]
    opts += [with_loader_criteria(m, lambda cls: cls.account_id.in_(
        select(Account.id).where(Account.owner_id == uid)), include_aliases=True) for m in BY_ACCOUNT]
    return opts


_USER_STATE = Message.user_state.property


@event.listens_for(Session, "do_orm_execute")
def _limit_to_user(state) -> None:
    """Every ORM statement in user context only sees that user's rows."""
    uid = tenancy.user_id()
    if uid is None:
        # No "this user" in system context: Message.user_state would fetch the rows of all users
        # and keep one of them. Its load finds nothing there; _mine() refuses the access anyway.
        if state.is_relationship_load and _USER_STATE in getattr(state.loader_strategy_path, "path", ()):
            state.statement = state.statement.where(false())
        return
    if state.execution_options.get("all_users"):
        return
    if state.is_select or state.is_update or state.is_delete:
        state.statement = state.statement.options(*_criteria(uid))


# What of a contact devices see. A change of anything else (what the app learned about an
# address, when it last saw mail from it) is no change for them.
_CARD_FIELDS = {
    "Contact": {"name", "given_name", "family_name", "prefix", "suffix", "nickname", "organization", "job_title",
                "birthday", "notes", "extra", "photo_sha", "uid", "dav_name", "shared_level", "on_devices"},
    "ContactAddress": {"address", "label", "auto_added", "reviewed_at"},
    "ContactPhone": {"number", "label", "position"},
    "ContactPostal": {"label", "street", "extended", "postal_code", "city", "region", "country", "position"},
    "ContactUrl": {"url", "label"},
}


class SharedReadOnly(Exception):
    """A contact somebody else shares for reading only was about to be changed."""


# of a contact shared for reading its receiver may still change what is theirs alone
_OWN_FIELDS = {"notes", "extra", "dav_name", "uid", "on_devices"}
NEW_ON_DEVICES_KEY = "devices"      # user setting: {"new_contacts": true} – new contacts go to the devices


def _new_on_devices(session, owner) -> bool:
    """What the user chose for new contacts. Not chosen: they stay in the app until released."""
    with session.no_autoflush:
        row = session.get(UserSetting, (owner, NEW_ON_DEVICES_KEY)) if owner else None
    return bool(row is not None and isinstance(row.value, dict) and row.value.get("new_contacts") is True)
_SHARED_EXPECTATION = ("expect_mode", "expect_dmarc", "expect_dkim", "expect_spf")


def _only_own_fields(obj) -> bool:
    state = sa_inspect(obj)
    return not any(state.attrs[name].history.has_changes() for name in _CARD_FIELDS["Contact"] - _OWN_FIELDS)


def _card_changed(obj) -> bool:
    state = sa_inspect(obj)
    return any(state.attrs[name].history.has_changes() for name in _CARD_FIELDS[type(obj).__name__])


@event.listens_for(Session, "before_flush")
def _note_card_changes(session, flush_context, instances) -> None:
    """Every change of a contact that devices can see counts its ``rev`` up and is written
    to the change log – here, once, whatever code made the change."""
    gone = {id(o) for o in session.deleted if isinstance(o, Contact)}
    fresh = {id(o) for o in session.new if isinstance(o, Contact)}
    touched: dict[int, Contact] = {}
    busy = session.info.get("sharing_busy")          # sharing itself writes the copies
    carry: set = session.info.setdefault("share_touched", set())

    def touch(contact) -> None:
        if contact is not None and id(contact) not in gone and id(contact) not in fresh:
            touched[id(contact)] = contact
            children.add(id(contact))
            if not busy and contact.shared_level == "read":
                raise SharedReadOnly(contact.name)

    def parent(obj):
        if obj.contact is not None:
            return obj.contact
        return session.get(Contact, obj.contact_id) if obj.contact_id else None

    def left(contact, obj) -> None:
        """An e-mail address was taken out of a contact, here and now: only this takes it out of
        the contact of somebody who shares it for writing – never its mere absence."""
        if not busy and contact is not None and contact.id and type(obj).__name__ == "ContactAddress" and obj.address:
            carry.add(("unaddr", contact.id, obj.address))
    children: set[int] = set()       # contacts of which more than their own fields changed
    new_contacts = [o for o in session.new if isinstance(o, Contact)]
    for obj in new_contacts:
        if not obj.uid:
            obj.uid = str(uuid.uuid4())
        if not obj.dav_name:
            obj.dav_name = dav_name_for(obj.uid)
    if new_contacts:
        # the name of a card is unique in its address book – among contacts and among the cards
        # devices keep there. One that is taken (a device chose it before) gets a new one.
        taken: set[tuple[int, str]] = set()
        names = sorted({o.dav_name for o in new_contacts})
        with session.no_autoflush:
            for i in range(0, len(names), 500):
                part = names[i:i + 500]
                for model, col in ((Contact, Contact.dav_name), (DavResource, DavResource.name)):
                    taken |= set(session.execute(select(model.owner_id, col).where(col.in_(part))
                                                 .execution_options(all_users=True)).all())
        chosen: dict = {}
        for obj in new_contacts:
            owner = obj.owner_id or tenancy.owner_default()
            if obj.on_devices is None:
                if owner not in chosen:
                    chosen[owner] = _new_on_devices(session, owner)
                obj.on_devices = chosen[owner]
            if (owner, obj.dav_name) in taken:
                obj.dav_name = dav_name_for("")
            taken.add((owner, obj.dav_name))
            session.add(ContactChange(owner_id=owner, dav_name=obj.dav_name, deleted=False))
    for obj in list(session.new):
        if not isinstance(obj, Contact) and type(obj).__name__ in _CARD_FIELDS:
            touch(parent(obj))
    for obj in list(session.dirty):
        name = type(obj).__name__
        if name == "Contact":
            if _card_changed(obj):
                if not busy and obj.shared_level == "read" and not _only_own_fields(obj):
                    raise SharedReadOnly(obj.name)
                touched[id(obj)] = obj      # (not touch(): a change of the contact itself, judged above)
        elif name in _CARD_FIELDS:
            if name == "ContactAddress" and not busy and obj.contact is not None and any(
                    sa_inspect(obj).attrs[k].history.has_changes() for k in _SHARED_EXPECTATION):
                carry.add(("expect", obj.contact))   # what the app expects of an address is shared too
            moved = sa_inspect(obj).attrs.contact.history      # taken out of a contact, or given to another
            if moved.has_changes():
                for old in moved.deleted or ():
                    touch(old)
                    left(old, obj)
                if obj.contact_id:          # the column still names the contact it leaves
                    old = session.get(Contact, obj.contact_id)
                    touch(old)
                    if obj.contact is not old:
                        left(old, obj)
            if moved.has_changes() or _card_changed(obj):
                touch(parent(obj))
    for obj in list(session.deleted):
        if isinstance(obj, Contact):
            if obj.dav_name:
                session.add(ContactChange(owner_id=obj.owner_id, dav_name=obj.dav_name, deleted=True))
            if not busy:
                carry.add(("gone", obj.id, obj.owner_id, obj.shared_from, obj.shared_owner,
                           # a device only puts the copy away, whatever it may do (SR8b H8-03)
                           "read" if session.info.get("share_hide_only") else obj.shared_level))
        elif type(obj).__name__ in _CARD_FIELDS:
            touch(parent(obj))
            left(parent(obj), obj)
    for contact in touched.values():
        contact.rev = (contact.rev or 1) + 1
        session.add(ContactChange(owner_id=contact.owner_id, dav_name=contact.dav_name, deleted=False))
        # A copy with write access is carried back to its owner only for what is shared: the
        # receiver's own note is theirs, and must not write anything back.
        if not busy and not (contact.shared_from and contact in session.dirty and _only_own_fields(contact)
                             and id(contact) not in children):
            carry.add(("contact", contact))
    if not busy:
        for obj in new_contacts:
            carry.add(("contact", obj))
        # Tags can be shared along with a contact. A tag given or taken shows in the list of
        # tags of the contact or of one of its addresses – the rows themselves do not know their
        # contact yet (new) or are not marked as deleted yet (taken away) at this point.
        for obj in list(session.dirty):
            if type(obj).__name__ in ("Contact", "ContactAddress") and sa_inspect(obj).attrs.tags.history.has_changes():
                whose = obj if isinstance(obj, Contact) else obj.contact
                if whose is not None:
                    carry.add(("tags", whose))


@event.listens_for(Session, "before_commit")
def _share_on_commit(session) -> None:
    """What changed in contacts that are shared is carried to the other users' copies –
    here, once per commit, whatever code made the change (sharing.py)."""
    if session.info.get("sharing_busy"):
        return
    # a commit writes what is still pending only after this hook: write it now, so that
    # changes nobody flushed before (a photo, a form saved in one go) are seen here
    session.flush()
    work = session.info.get("share_touched")
    if not work:
        return
    session.info["share_touched"] = set()
    from . import sharing
    session.info["sharing_busy"] = True
    try:
        sharing.propagate(session, work)
    finally:
        session.info["sharing_busy"] = False


@event.listens_for(Session, "after_rollback")
def _share_forget(session) -> None:
    session.info.pop("share_touched", None)


@event.listens_for(Session, "transient_to_pending")
def _stamp_owner(session, obj) -> None:
    """A new row belongs to the user who added it – decided at ``s.add()``,
    not at the later flush, which may run after the user context has ended
    (``with session_scope() as s, as_user(uid):`` commits outside the user)."""
    if "owner_id" in type(obj).__dict__ and getattr(obj, "owner_id", None) is None:
        uid = tenancy.user_id()
        if uid is not None:
            obj.owner_id = uid


# ------------------------------------------------- encryption and transport (netchecks.py)
class DomainTransport(Base):
    """Transport security of a mail domain (MTA-STS, DANE, TLS-RPT), looked up in
    the background and cached – public facts about the domain, shared by everyone."""

    __tablename__ = "domain_transport"

    domain: Mapped[str] = mapped_column(String(255), primary_key=True)     # lower case
    mta_sts: Mapped[str | None] = mapped_column(String(16))     # enforce | testing | none | missing | error
    dane: Mapped[str | None] = mapped_column(String(16))        # valid | insecure | missing | unchecked | error
    tls_rpt: Mapped[str | None] = mapped_column(String(16))     # yes | missing | error
    details: Mapped[dict | None] = mapped_column(JSON)          # policy, MX hosts, TLSA counts, errors
    checks: Mapped[str | None] = mapped_column(String(64))      # which look-ups were switched on
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PeerKey(Base):
    """A public OpenPGP key of a mail address from the Web Key Directory of its
    domain (public data, shared by everyone). Used to check signatures."""

    __tablename__ = "peer_key"
    __table_args__ = (UniqueConstraint("address", "source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    address: Mapped[str] = mapped_column(String(320), index=True)   # lower case
    source: Mapped[str] = mapped_column(String(16))                 # wkd
    status: Mapped[str] = mapped_column(String(16))                 # ok | none | error
    fingerprint: Mapped[str | None] = mapped_column(String(64))
    key_data: Mapped[bytes | None] = mapped_column(LargeBinary)
    error: Mapped[str | None] = mapped_column(String(255))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


GLOBAL = GLOBAL + ("DomainTransport", "PeerKey")


# ------------------------------------------------- sign-in history and alerts (loginlog.py)
class LoginEvent(Base):
    """One sign-in or failed attempt: where from (looked up locally, see geoip.py),
    which kind of device, how unusual it was for this user. Rows of unknown user
    names have no owner – only the system (admin statistics) sees them."""

    __tablename__ = "login_event"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    # ok | failed | stepup | stepup_failed | denied | allowed_risky
    outcome: Mapped[str] = mapped_column(String(16))
    factor: Mapped[str] = mapped_column(String(16), default="")       # the factor that failed / the last one
    via: Mapped[str] = mapped_column(String(8), default="")           # "" own factors | ha
    ip: Mapped[str] = mapped_column(String(64), default="")
    ip_kind: Mapped[str] = mapped_column(String(8), default="")       # home | private | external | ""
    country: Mapped[str] = mapped_column(String(2), default="")       # ISO 3166 alpha-2, "" unknown
    asn: Mapped[int | None] = mapped_column(Integer)
    asn_org: Mapped[str] = mapped_column(String(128), default="")
    net: Mapped[str] = mapped_column(String(8), default="")           # home | tailnet | isp | hosting | relay | tor | unknown
    device: Mapped[str] = mapped_column(String(48), default="")       # coarse kind ("iPhone/Safari"), never the raw agent
    risk: Mapped[int] = mapped_column(SmallInteger, default=0)        # 0 usual | 1 unusual | 2 probably a break-in
    reasons: Mapped[list | None] = mapped_column(JSON)                # signal codes
    ai: Mapped[dict | None] = mapped_column(JSON)                     # second opinion: verdict, why, provider
    session: Mapped[str] = mapped_column(String(16), default="", index=True)   # first characters of the session id
    ask: Mapped[bool] = mapped_column(Boolean, default=False)         # "was it you?" still to be asked
    confirmed: Mapped[str | None] = mapped_column(String(4))          # yes | no
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginDaily(Base):
    """Sign-ins per day – kept longer than the single events, for the charts.
    owner_id 0: attempts with a user name nobody has."""

    __tablename__ = "login_daily"

    day: Mapped[object] = mapped_column(Date, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, primary_key=True, default=0)
    outcome: Mapped[str] = mapped_column(String(16), primary_key=True)
    net: Mapped[str] = mapped_column(String(8), primary_key=True, default="")
    country: Mapped[str] = mapped_column(String(2), primary_key=True, default="")
    count: Mapped[int] = mapped_column(Integer, default=0)


class SecurityAlert(Base):
    """Something the admins should know: an unusual or refused sign-in, "that
    was not me", many attacks, a health problem. One row per ``key`` – a
    repeated problem updates its row instead of adding new ones. Only admins
    (and the system) can read them (Postgres: migration 0032)."""

    __tablename__ = "security_alert"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(96), unique=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    severity: Mapped[str] = mapped_column(String(8), default="warn")    # info | warn | urgent
    user_id: Mapped[int | None] = mapped_column(Integer)                # the user it is about
    event_id: Mapped[int | None] = mapped_column(Integer)
    data: Mapped[dict | None] = mapped_column(JSON)
    count: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))       # an admin put it away
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))   # the cause is gone
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))       # webhook delivered
    send_error: Mapped[str | None] = mapped_column(String(255))


OWNED = OWNED + (LoginEvent, LoginDaily)
GLOBAL = GLOBAL + ("SecurityAlert",)
# profile pictures: seen by every user, written by their owner (avatars.py)
GLOBAL = GLOBAL + ("UserAvatar",)


# ------------------------------------------------- notifications (notify.py, webpush.py)
class Notification(Base):
    """Something a user should hear about now: new mail, an unusual sign-in, a change
    to the account. The web process only writes rows; the worker sends them
    (web push, the user's Home Assistant webhook) and removes them after a week."""

    __tablename__ = "notification"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(16))                 # mail | login | account | device | test
    key: Mapped[str] = mapped_column(String(96), unique=True)    # one row per matter
    ref_id: Mapped[int | None] = mapped_column(Integer, index=True)   # mail: the message
    data: Mapped[dict | None] = mapped_column(JSON)
    urgent: Mapped[bool] = mapped_column(Boolean, default=False)
    # waiting (mail not analysed yet) | ready | sent | skipped (rule, quiet hours, no channel) | failed
    state: Mapped[str] = mapped_column(String(8), default="ready", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[list | None] = mapped_column(JSON)               # channels that got it ("ha", "push:7")
    error: Mapped[str | None] = mapped_column(String(255))


class PushSubscription(Base):
    """A browser that receives web push for a user. Address and keys come from the
    browser and are stored encrypted (secretbox); the hash finds a known address."""

    __tablename__ = "push_subscription"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True)
    endpoint_hash: Mapped[str] = mapped_column(String(64), unique=True)
    endpoint: Mapped[str] = mapped_column(Text)
    p256dh: Mapped[str] = mapped_column(Text)
    auth: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_session: Mapped[str] = mapped_column(String(16), default="")   # as LoginEvent.session
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fail_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(255))


OWNED = OWNED + (Notification, PushSubscription)


# ------------------------------------------------ files users hand each other (drop.py)
class DropTransfer(Base):
    """Files one user hands to others ("Shuttle"): what belongs together and until when.
    The sender's row; every user it concerns has a ``DropItem`` of their own."""

    __tablename__ = "drop_transfer"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    token: Mapped[str] = mapped_column(String(32), unique=True)           # its name in addresses
    state: Mapped[str] = mapped_column(String(8), default="building", index=True)   # building | ready
    recipients: Mapped[list] = mapped_column(JSON, default=list)          # user ids
    note: Mapped[str] = mapped_column(Text, default="")
    days: Mapped[int] = mapped_column(Integer, default=7)                 # asked for while it is built
    mail_id: Mapped[str | None] = mapped_column(String(998))              # Message-ID of the mail about it
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)

    files: Mapped[list["DropFile"]] = relationship(back_populates="transfer", order_by="DropFile.id",
                                                   cascade="all, delete-orphan", passive_deletes=True)


class DropFile(Base):
    """One file of a transfer. Its content lies outside the database in encrypted pieces
    (dropstore.py); the key of the file is here, wrapped with the app key."""

    __tablename__ = "drop_file"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    transfer_id: Mapped[int] = mapped_column(ForeignKey("drop_transfer.id", ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(String(32), unique=True)
    store_id: Mapped[str] = mapped_column(String(32), unique=True)        # the name of its pieces in the store
    name: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(127), default="application/octet-stream")   # by content, not by name
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))                # of the whole file, once it was read
    key_box: Mapped[str] = mapped_column(Text)
    chunk_size: Mapped[int] = mapped_column(Integer)
    chunks: Mapped[int] = mapped_column(Integer)
    received: Mapped[int] = mapped_column(Integer, default=0)             # pieces that arrived, in order
    state: Mapped[str] = mapped_column(String(10), default="uploading")   # uploading | ready
    # where the pieces lie: local (the directory only) | both (also in the WebDAV store) | remote (only there)
    place: Mapped[str] = mapped_column(String(8), default="local", server_default="local", index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))   # last fetched: what stays in the directory
    # whether a small JPEG of the file was made, and one to show instead of a picture the browser
    # cannot read. Both lie sealed next to the pieces in the directory and stay there as long as
    # the file exists – also when its pieces only lie in the WebDAV store.
    has_thumb: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    has_view: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # what an online database of known malware says about the checksum of the file (only where an admin
    # switched that on): "" not asked | unknown | known | bad – then nobody gets the file any more
    scan: Mapped[str] = mapped_column(String(8), default="", server_default="", index=True)
    scan_bad: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    scan_total: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    scan_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    transfer: Mapped[DropTransfer] = relationship(back_populates="files")


class DropItem(Base):
    """What one user sees of a transfer – the sender's and each receiver's own row, with a
    copy of what lists show. Nobody reads another user's rows (as with shared contacts)."""

    __tablename__ = "drop_item"
    __table_args__ = (UniqueConstraint("owner_id", "transfer_id", name="uq_drop_item_owner_transfer"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    transfer_id: Mapped[int] = mapped_column(ForeignKey("drop_transfer.id", ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(String(32), index=True)            # the transfer's
    mail_id: Mapped[str | None] = mapped_column(String(998), index=True)  # Message-ID of the mail about it
    role: Mapped[str] = mapped_column(String(10))                         # sender | recipient
    peer_id: Mapped[int | None] = mapped_column(Integer)                  # receiver's row: who sent it
    peer_name: Mapped[str] = mapped_column(String(120), default="")
    summary: Mapped[dict] = mapped_column(JSON, default=dict)             # files, note, receivers (names)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    first_loaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))   # told that it ends soon
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DropLog(Base):
    """A user's record of what happened to shared files: sent, received, loaded, removed."""

    __tablename__ = "drop_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True, default=tenancy.owner_default)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    # sent | received | loaded (by me) | fetched (by a receiver) | removed | withdrawn (by the sender) | expired
    what: Mapped[str] = mapped_column(String(10))
    token: Mapped[str] = mapped_column(String(32), default="")
    file_name: Mapped[str] = mapped_column(String(255), default="")
    size: Mapped[int] = mapped_column(BigInteger, default=0)
    peer_name: Mapped[str] = mapped_column(String(120), default="")


OWNED = OWNED + (DropTransfer, DropFile, DropItem, DropLog)
