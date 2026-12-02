"""Database models.

Content and location are kept apart:

* ``Message``  – one unique mail content, identified by the SHA-256 of its
  raw bytes. The raw .eml lives in the RawStore, never in the database.
* ``Location`` – where a message sits on an IMAP server
  (account / folder / UIDVALIDITY / UID). A message can have several.
* ``Event``    – append-only history (discovered, moved, deleted, ...).
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    event,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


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
    snippet: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Set when the message no longer exists in any folder on any server.
    deleted_on_server_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Original file name for uploaded .eml files.
    upload_name: Mapped[str | None] = mapped_column(String(512))
    # Plain text of the body (truncated) for full-text search.
    body_text: Mapped[str | None] = mapped_column(Text)
    # List-Unsubscribe / List-Id present (newsletter, mailing list); filled in the background
    is_list: Mapped[bool | None] = mapped_column(Boolean)
    # Summary of the latest analysis – for list badges and search filters.
    # Values: pass | fail | none | neutral | softfail | temperror | permerror | error
    auth_dkim: Mapped[str | None] = mapped_column(String(16), index=True)
    auth_spf: Mapped[str | None] = mapped_column(String(16), index=True)
    auth_dmarc: Mapped[str | None] = mapped_column(String(16), index=True)
    auth_arc: Mapped[str | None] = mapped_column(String(16))
    # Space separated, with leading/trailing space: " example.org mail.example.com "
    dkim_domains: Mapped[str | None] = mapped_column(String(1024))
    # ok | warn | high – overall level of the "indicators" module
    content_risk: Mapped[str | None] = mapped_column(String(8), index=True)
    # conversation: SHA-1 of the root Message-ID ("" = no ID, None = not computed yet)
    thread_key: Mapped[str | None] = mapped_column(String(40), index=True)
    # Pipeline version this message was analysed with (0 = pending).
    analysis_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0", index=True)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Sender is a contact with an expected authentication (contacts.py):
    # ok | changed (other DKIM signer, still confirmed) | mismatch (not confirmed any more)
    contact_check: Mapped[str | None] = mapped_column(String(16), index=True)
    # AI second opinion asked for by the user: ok | caution | suspicious (never makes the light greener)
    ai_verdict: Mapped[str | None] = mapped_column(String(16))

    locations: Mapped[list["Location"]] = relationship(back_populates="message")
    events: Mapped[list["Event"]] = relationship(
        back_populates="message", order_by="Event.id"
    )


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
    # move | add_flag | remove_flag
    kind: Mapped[str] = mapped_column(String(16))
    # archive | junk | trash | move | seen | unseen | flag | unflag | undo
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

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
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
    name: Mapped[str] = mapped_column(String(128))
    query: Mapped[str] = mapped_column(String(1024))
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Setting(Base):
    """UI preferences changed in the app (override config.yaml defaults)."""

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
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)  # reserved: multi-user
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
    # new | reply | reply_all | forward | forward_attachments | forward_attachment
    mode: Mapped[str] = mapped_column(String(24), default="new")
    ref_message_id: Mapped[int | None] = mapped_column(ForeignKey("message.id"))
    in_reply_to: Mapped[str | None] = mapped_column(String(998))
    references: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(16), default="editing")  # editing | queued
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

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(256), default="")
    notes: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(16), default="manual")  # mail | manual | import
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)  # reserved: multi-user
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    addresses: Mapped[list["ContactAddress"]] = relationship(
        back_populates="contact", cascade="all, delete-orphan", order_by="ContactAddress.id")


class ContactAddress(Base):
    """One address of a contact and how mail from it is normally authenticated."""

    __tablename__ = "contact_address"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id", ondelete="CASCADE"), index=True)
    address: Mapped[str] = mapped_column(String(512), unique=True)  # lower case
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

    contact: Mapped[Contact] = relationship(back_populates="addresses")


class ApiToken(Base):
    """Access key for the MCP endpoint. Only a hash is stored; the key itself
    is shown once when it is created."""

    __tablename__ = "api_token"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefix: Mapped[str] = mapped_column(String(16))      # first characters, to recognise it
    scope: Mapped[str] = mapped_column(String(16), default="mcp")
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)  # reserved: multi-user
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class McpCall(Base):
    """Log of MCP tool calls (no content, only tool, arguments and outcome)."""

    __tablename__ = "mcp_call"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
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
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)  # reserved: multi-user
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AiOpinion(Base):
    """AI second opinion on one message (asked for by the user)."""

    __tablename__ = "ai_opinion"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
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
    requests: Mapped[int] = mapped_column(Integer, default=0)
    chars_in: Mapped[int] = mapped_column(BigInteger, default=0)
    chars_out: Mapped[int] = mapped_column(BigInteger, default=0)
