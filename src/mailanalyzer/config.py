"""Configuration loading.

The configuration lives in a YAML file (default: ``/config/config.yaml``,
override with ``MA_CONFIG``). Secrets are never written into the YAML file
directly; each account references an environment variable or a file
(e.g. a Docker secret) that holds its password.
"""

from __future__ import annotations

import fnmatch
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

# Well-known IMAP endpoints. A preset only fills in host/port; anything set
# explicitly in the config wins.
PROVIDER_PRESETS: dict[str, dict] = {
    "ionos": {"host": "imap.ionos.de", "port": 993,
              "trust_boundary": ["*.kundenserver.de", "*.perfora.net", "*.ionos.de", "*.ionos.com",
                                 "*.1and1.com", "*.1and1.de", "*.einsundeins.com", "*.server.lan"]},
    "webde": {"host": "imap.web.de", "port": 993,
              "trust_boundary": ["*.web.de", "*.webde.de", "*.gmx.net", "*.gmx.de", "*.gmx.com",
                                 "*.ui-portal.de", "*.server.lan"]},
    "gmx": {"host": "imap.gmx.net", "port": 993,
            "trust_boundary": ["*.gmx.net", "*.gmx.de", "*.gmx.com", "*.web.de", "*.webde.de",
                               "*.ui-portal.de", "*.server.lan"]},
    # mail.com runs on the same platform as GMX/WEB.DE; the login is the full
    # address, also for alias domains (email.com, usa.com, …).
    "mailcom": {"host": "imap.mail.com", "port": 993,
                "trust_boundary": ["*.mail.com", "*.gmx.net", "*.gmx.com", "*.web.de",
                                   "*.ui-portal.de", "*.server.lan"]},
    "gmail": {"host": "imap.gmail.com", "port": 993,
              "trust_boundary": ["*.google.com", "*.gmail.com", "*.googlemail.com"]},
    "icloud": {"host": "imap.mail.me.com", "port": 993,
               "trust_boundary": ["*.icloud.com", "*.me.com", "*.mac.com", "*.apple.com"]},
}


# SMTP submission endpoints of the presets. Any other server works with
# send.smtp (host/port/security). "saves_sent": the provider files mail sent
# via SMTP in its Sent folder itself – the app then does not add a second copy.
SMTP_PRESETS: dict[str, dict] = {
    "webde": {"host": "smtp.web.de", "port": 587, "security": "starttls"},
    "gmx": {"host": "mail.gmx.net", "port": 587, "security": "starttls"},
    "mailcom": {"host": "smtp.mail.com", "port": 587, "security": "starttls"},
    "ionos": {"host": "smtp.ionos.de", "port": 465, "security": "tls"},
    "icloud": {"host": "smtp.mail.me.com", "port": 587, "security": "starttls"},
    "gmail": {"host": "smtp.gmail.com", "port": 465, "security": "tls", "saves_sent": True},
}


class ConfigError(Exception):
    pass


class FolderFilter(BaseModel):
    include: list[str] = Field(default_factory=lambda: ["*"])
    exclude: list[str] = Field(default_factory=list)

    def matches(self, name: str) -> bool:
        if not any(fnmatch.fnmatchcase(name, p) for p in self.include):
            return False
        return not any(fnmatch.fnmatchcase(name, p) for p in self.exclude)


class SmtpConfig(BaseModel):
    host: str
    port: int = 587
    # tls = TLS from the start (465), starttls = upgrade (587). There is no
    # plaintext option for real servers.
    security: Literal["tls", "starttls"] = "starttls"
    tls_verify: bool = True
    timeout: int = 60


class SendConfig(BaseModel):
    enabled: bool = False
    smtp: SmtpConfig | None = None          # default: from the preset
    username: str | None = None             # default: the IMAP username
    password_env: str | None = None         # default: the IMAP password
    password_file: str | None = None
    save_sent: bool = True                  # the app stores a copy in the Sent folder
    experimental: bool = False              # no longer needed (kept so old configs stay valid)


class Identity(BaseModel):
    address: str
    name: str = ""
    reply_to: str | None = None
    signature: str = ""

    @field_validator("address", "reply_to")
    @classmethod
    def _addr(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not re.fullmatch(r"[^@\s<>,;\"]+@[^@\s<>,;\"]+\.[^@\s<>,;\"]+", v):
            raise ValueError(f"invalid e-mail address: {v!r}")
        return v


class AccountConfig(BaseModel):
    id: str
    name: str | None = None
    preset: Literal["ionos", "webde", "gmx", "mailcom", "gmail", "icloud"] | None = None
    host: str | None = None
    port: int = 993
    # implicit = TLS from the start (993), starttls = upgrade (143),
    # none = plaintext – only for local test servers.
    tls: Literal["implicit", "starttls", "none"] = "implicit"
    tls_verify: bool = True
    username: str
    password_env: str | None = None
    password_file: str | None = None
    # read_only: never changes anything on the server (default).
    # read_write: enables actions (archive, spam, move, trash, flags).
    mode: Literal["read_only", "read_write"] = "read_only"
    # Target folders for actions. Default: detected via IMAP SPECIAL-USE
    # (\\Archive, \\Junk, \\Trash). Override with the exact folder name.
    special_folders: dict[Literal["archive", "junk", "trash", "sent"], str] = Field(default_factory=dict)
    # Mark a message as read on the server when it is opened in the app.
    mark_read_on_open: bool = False
    # "Empty trash" in the app: deletes the mails there for good on the server (read_write only).
    empty_trash: bool = True
    enabled: bool = True
    # user the mailbox belongs to (accounts in config.yaml: the admin)
    owner_id: int = 1
    folders: FolderFilter = Field(default_factory=FolderFilter)
    # Seconds between full folder scans (IDLE on INBOX triggers earlier syncs).
    sync_interval: int = 300
    # How long a vanished message may stay "missing" before we record it as
    # deleted. Gives moves between folders time to show up in the target.
    deletion_grace: int = 900
    # Larger mails are kept with their headers only (the whole mail would be held in memory).
    max_message_mb: int = 200
    timeout: int = 60
    # Hostname patterns of the provider's own MTAs. The first hop received
    # from a host outside this list is treated as the sending server (SPF).
    # Defaults come from the preset; add forwarders you trust (e.g. "*.web.de").
    trust_boundary: list[str] | None = None
    include_in_backup: bool = True
    # Sending (phase 5): SMTP submission and the sender addresses allowed.
    send: SendConfig = Field(default_factory=SendConfig)
    identities: list[Identity] = Field(default_factory=list)
    # "file": from config.yaml (password via env/file). "app": set up in the
    # app, passwords stored encrypted in the database (see appconfig.py).
    source: Literal["file", "app"] = "file"
    # Stripe in the message list and dot in the sidebar ("#rrggbb"); none by default.
    color: str | None = None
    _imap_password: str | None = PrivateAttr(default=None)
    # mailbox of a user without admin rights: only public mail servers (netguard)
    _public_only: bool = PrivateAttr(default=False)
    _smtp_password: str | None = PrivateAttr(default=None)

    @field_validator("color")
    @classmethod
    def _color(cls, v):
        from .colors import norm_color
        return norm_color(v)

    @field_validator("id")
    @classmethod
    def _slug(cls, v: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", v):
            raise ValueError("account id must be lowercase letters, digits, '-' or '_'")
        return v

    @model_validator(mode="after")
    def _apply_preset(self) -> "AccountConfig":
        if self.preset and not self.host:
            self.host = PROVIDER_PRESETS[self.preset]["host"]
            self.port = PROVIDER_PRESETS[self.preset]["port"]
        if self.trust_boundary is None:
            self.trust_boundary = list(PROVIDER_PRESETS.get(self.preset or "", {})
                                       .get("trust_boundary", []))
        if not self.host:
            raise ValueError(f"account {self.id!r}: either 'host' or 'preset' is required")
        if self.source == "file" and not (self.password_env or self.password_file):
            raise ValueError(f"account {self.id!r}: set 'password_env' or 'password_file'")
        if self.send.enabled:
            preset = SMTP_PRESETS.get(self.preset or "")
            if self.send.smtp is None:
                if preset is None:
                    raise ValueError(f"account {self.id!r}: send.smtp (host/port) is required without a preset")
                self.send.smtp = SmtpConfig(host=preset["host"], port=preset["port"],
                                            security=preset["security"])
            if preset and preset.get("saves_sent") and "save_sent" not in self.send.model_fields_set:
                self.send.save_sent = False   # avoid a duplicate in "Sent"
            if self.mode != "read_write":
                raise ValueError(f"account {self.id!r}: send.enabled needs mode: read_write "
                                 "(Sent folder copy, \\Answered flag)")
        if not self.identities and "@" in self.username:
            self.identities = [Identity(address=self.username)]
        return self

    @property
    def can_send(self) -> bool:
        return self.enabled and self.send.enabled

    def set_secrets(self, imap: str | None, smtp: str | None = None) -> "AccountConfig":
        self._imap_password, self._smtp_password = imap, smtp
        return self

    def smtp_password(self) -> str:
        if self._smtp_password:
            return self._smtp_password
        if self.source == "app":
            return self.password()
        if self.send.password_file or self.send.password_env:
            return _secret(self.id, self.send.password_env, self.send.password_file)
        return self.password()

    def identity(self, address: str) -> "Identity | None":
        address = (address or "").strip().lower()
        return next((i for i in self.identities if i.address.lower() == address), None)

    @property
    def display_name(self) -> str:
        return self.name or self.username

    def password(self) -> str:
        if self.source == "app":
            if not self._imap_password:
                raise ConfigError(f"account {self.id!r}: no password stored in the app")
            return self._imap_password
        return _secret(self.id, self.password_env, self.password_file)


def _secret(account_id: str, env: str | None, file: str | None) -> str:
    if file:
        p = Path(file)
        if not p.is_file():
            raise ConfigError(f"account {account_id!r}: password file {p} not found")
        return p.read_text().strip()
    value = os.environ.get(env or "")
    if not value:
        raise ConfigError(f"account {account_id!r}: environment variable {env} is empty")
    return value


ALL_TABS = ["message", "indicators", "auth", "route", "crypto", "headers", "mime", "raw", "history"]
# entries of the left sidebar a user may hide (Settings → Display → Sidebar); the
# mailboxes themselves only fold
SIDEBAR_ITEMS = ["inbox", "contacts", "newsletters", "shuttle", "all", "deleted", "uploads", "drafts", "outbox", "searches", "tags"]


def migrate_ui(data: dict) -> dict:
    """Settings saved by an older version. The link question was on or off until 1.10; with
    "off" links did not open at all – it becomes "only suspicious ones", never less than that."""
    if "simple_link_confirm" not in data:
        return data
    data = dict(data)
    asked = data.pop("simple_link_confirm")
    if "link_confirm" not in data:
        data["link_confirm"] = "suspicious" if asked in (False, "false", "off", "no", 0) else "all"
    return data


class UIConfig(BaseModel):
    # Defaults; changes made on the settings page are stored in the database
    # and override these values.
    layout: Literal["three_column", "preview_below"] = "three_column"
    theme: Literal["system", "light", "dark"] = "system"
    density: Literal["comfortable", "compact"] = "comfortable"
    page_size: int = Field(100, ge=10, le=500)
    block_remote_content: bool = True
    # ...except for contacts whose mail is authenticated as expected (contacts.py)
    contact_remote_content: bool = True
    # show pictures and PDF files of such contacts right away (at most a few; see previewweb.py)
    contact_preview: bool = True
    # BIMI brand logos: off | vmc (only with a verified mark certificate) | any
    bimi_logos: Literal["off", "vmc", "any"] = "vmc"
    bimi_in_list: bool = True         # also in the message list (always in the reading pane)
    # the picture of a contact next to their mail, under the conditions of a logo (contactphoto.faces_for)
    contact_photos: bool = True
    contact_photos_in_list: bool = True
    list_badges: bool = True          # DKIM/SPF/DMARC pills in the message list
    visible_tabs: list[str] = Field(default_factory=lambda: list(ALL_TABS))
    # sidebar entries the user hid – stored as the hidden ones, so that entries a later
    # version brings are shown until the user hides them
    sidebar_hidden: list[str] = Field(default_factory=list)
    # tags in the sidebar: those of the open folder or view, with their number there ("All
    # messages": every tag); off: always every tag with its total
    sidebar_tags_view: bool = True
    language: Literal["de", "en"] = "de"
    threads: bool = False             # group the message list by conversation
    # the tag filter above the list when another folder or view is opened
    tag_filter: Literal["clear", "keep"] = "clear"
    # Simple view for non-experts: traffic light, real sender, plain language.
    view: Literal["expert", "simple"] = "expert"
    simple_traffic_light: bool = True   # traffic light in list and message
    simple_explanations: bool = True    # reasons in plain language
    simple_known_senders: bool = True   # mark known senders / look-alikes of known ones
    simple_hide_tabs: bool = True       # technical tabs only on request
    simple_strict: bool = True          # unauthenticated sender (no DMARC pass) → yellow
    light_in_expert: bool = False       # traffic light also in the expert view
    # Links in mails: show the real target and ask before one is opened – for all links,
    # only for suspicious ones (and those the app could not check), or never
    link_confirm: Literal["all", "suspicious", "off"] = "all"
    link_contacts_direct: bool = True   # "all", but not for contacts authenticated as expected
    expert_links_off: bool = True       # expert view: links cannot be clicked
    # Writing: plain text or formatted (HTML editor); replies like the original or fixed
    compose_format: Literal["plain", "html"] = "plain"
    compose_prose: bool = False          # plain text in the normal font while writing (not in the mail)
    reply_format: Literal["original", "plain", "html"] = "original"
    # Look: colour theme (themes.py), calmer colours, larger text
    custom_themes: list[dict] = Field(default_factory=list)     # before palette: it is checked against them
    palette: str = "standard"
    pale: bool = False
    font_size: Literal["normal", "large"] = "normal"
    # Explanations: overlay on hover for marked terms, per view; the markers themselves
    explain_simple: bool = True
    explain_expert: bool = False
    help_marks: bool = True
    shortcuts: bool = True       # keys of one character (n, e, # …); off for speech input and the like
    color_icons: bool = True     # star, lock, warning … in their colour; off: all in the colour of the text

    @model_validator(mode="before")
    @classmethod
    def _old_names(cls, data):
        return migrate_ui(data) if isinstance(data, dict) else data

    @field_validator("custom_themes")
    @classmethod
    def _custom(cls, v: list[dict]) -> list[dict]:
        from .themes import clean_list
        return clean_list(v)

    @field_validator("palette")
    @classmethod
    def _palette(cls, v: str, info) -> str:
        from .themes import valid_palette
        # an unknown or deleted theme falls back instead of breaking the settings
        return v if valid_palette(v, info.data.get("custom_themes") or []) else "standard"

    @property
    def explain(self) -> bool:
        """Overlay explanations in the current view."""
        return self.explain_simple if self.view == "simple" else self.explain_expert

    @field_validator("visible_tabs")
    @classmethod
    def _tabs(cls, v: list[str]) -> list[str]:
        v = [t for t in ALL_TABS if t in v]
        return v if "message" in v else ["message"] + v

    @field_validator("sidebar_hidden")
    @classmethod
    def _sidebar(cls, v: list[str]) -> list[str]:
        # only known entries, in their fixed order, each once (unknown ones are dropped)
        wanted = set(v)
        return [k for k in SIDEBAR_ITEMS if k in wanted]


ALL_MODULES = ["received", "auth_results", "dkim", "arc", "spf", "dmarc", "e2e", "indicators", "bimi", "transport"]


class AnalysisConfig(BaseModel):
    enabled: bool = True
    modules: list[str] = Field(default_factory=lambda: list(ALL_MODULES))
    workers: int = 4          # parallel messages in the background analysis
    dns_timeout: float = 5.0

    @field_validator("modules")
    @classmethod
    def _known(cls, v: list[str]) -> list[str]:
        unknown = set(v) - set(ALL_MODULES)
        if unknown:
            raise ValueError(f"unknown analysis modules: {', '.join(sorted(unknown))}")
        return v


class ComposeLimits(BaseModel):
    max_recipients: int = Field(50, ge=1, le=10_000)          # To + Cc + Bcc per mail
    max_attachment_mb: float = Field(25, gt=0, le=500)         # sum per mail
    max_attachments: int = Field(20, ge=0, le=500)
    per_hour: int = Field(30, ge=1, le=100_000)                # per account
    per_day: int = Field(200, ge=1, le=1_000_000)              # per account
    global_per_hour: int = Field(60, ge=1, le=100_000)         # all accounts
    max_new_recipients_per_mail: int = Field(10, ge=0, le=10_000)  # 0 = no limit


class ComposeRetry(BaseModel):
    attempts: int = Field(5, ge=1, le=50)
    backoff_minutes: list[float] = Field(default_factory=lambda: [1, 5, 15, 60])


class ComposeWarnings(BaseModel):
    lookalike_domain: bool = True
    reply_to_differs: bool = True
    original_failed_dmarc: bool = True
    missing_attachment: bool = True
    empty_subject: bool = True
    many_visible_recipients: int = Field(10, ge=0)  # 0 = off


class ComposeConfig(BaseModel):
    enabled: bool = False
    undo_seconds: int = Field(10, ge=0, le=600)
    draft_autosave_seconds: int = Field(5, ge=1, le=600)
    draft_retention_days: int = Field(0, ge=0)   # 0 = keep drafts
    x_mailer: str = ""                           # empty = no X-Mailer header
    limits: ComposeLimits = Field(default_factory=ComposeLimits)
    retry: ComposeRetry = Field(default_factory=ComposeRetry)
    warnings: ComposeWarnings = Field(default_factory=ComposeWarnings)


class UploadConfig(BaseModel):
    enabled: bool = True
    max_size_mb: int = 50
    retention_days: int = 0   # 0 = keep forever


class BackupConfig(BaseModel):
    enabled: bool = False
    target_dir: str = "/backup"
    password_env: str | None = "MA_BACKUP_PASSWORD"
    password_file: str | None = None
    run_at: str = "03:00"     # daily, local time (HH:MM)
    run_on_start: bool = False
    compression_level: int = Field(5, ge=0, le=9)
    # full backup of the installation (fullbackup.py): database, app key, what was set outside.
    # It holds the data of all users, so an admin switches it on; it has a password of its own.
    full: bool = False
    full_keep_days: int = Field(7, ge=1, le=90)       # the newest of each of the last days
    full_keep_weeks: int = Field(4, ge=0, le=52)      # before that the newest of each week
    full_keep_months: int = Field(3, ge=0, le=36)     # before that the newest of each month
    # after each scheduled run: check what was written (mailboxes, address books, full backup) and
    # read the newest full backup in for a test. So the state on the status page is never older
    # than the last night, without anybody pressing a button.
    check_after_run: bool = True
    restore_test_after_run: bool = True
    _stored_password: str | None = PrivateAttr(default=None)   # set in the app (encrypted in the DB)
    _full_password: str | None = PrivateAttr(default=None)     # the full backup's, set in the app only

    @field_validator("run_at")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
            raise ValueError("run_at must be HH:MM")
        return v

    def password(self) -> str:
        if self._stored_password:
            value = self._stored_password
            if len(value) < 16:
                raise ConfigError("backup password shorter than 16 characters")
            return value
        if self.password_file:
            p = Path(self.password_file)
            if not p.is_file():
                raise ConfigError(f"backup password file {p} not found")
            value = p.read_text().strip()
        else:
            value = os.environ.get(self.password_env or "", "")
        if len(value) < 16:
            raise ConfigError("backup password missing or shorter than 16 characters")
        return value

    def full_password(self) -> str | None:
        """The password of the full backup, or None while none is set."""
        return self._full_password or None


class NetChecksConfig(BaseModel):
    """Look-ups the server makes for encryption and transport security
    (netchecks.py). Recognising S/MIME and OpenPGP in a mail is always on;
    each request to the outside can be switched off on its own."""
    wkd: bool = False               # OpenPGP key of the sender (Web Key Directory, HTTPS)
    mta_sts: bool = True            # MTA-STS record and policy (DNS + HTTPS)
    dane: bool = True               # TLSA records of the MX hosts (DNS, needs a validating resolver)
    tls_rpt: bool = True            # TLS reporting record (DNS)
    dane_resolver: str = ""         # IP of a DNSSEC-validating resolver; empty: DANE "not checkable"
    smime_roots: str = ""           # PEM file with additional S/MIME root certificates

    @field_validator("dane_resolver")
    @classmethod
    def _resolver(cls, v: str) -> str:
        v = (v or "").strip()
        if v:
            import ipaddress
            try:
                ipaddress.ip_address(v)
            except ValueError:
                raise ValueError("DANE-Resolver: IP-Adresse angeben") from None
        return v

    @field_validator("smime_roots")
    @classmethod
    def _roots(cls, v: str) -> str:
        v = (v or "").strip()
        if len(v) > 500 or "\x00" in v:
            raise ValueError("S/MIME-Wurzeln: ungültiger Pfad")
        return v


APP_NAME = "mail-analyzer"


class SiteConfig(BaseModel):
    """How this installation calls itself: top left, in the browser tab and on a phone's
    home screen. Empty = mail-analyzer. The product keeps its name everywhere else (help,
    authenticator apps, passkeys)."""
    name: str = ""

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        import unicodedata
        # one line of visible text: no control characters, none that turn the direction of writing
        v = " ".join("".join(c if unicodedata.category(c)[0] != "C" else " " for c in v).split())
        if len(v) > 40:
            raise ValueError("Name der App: höchstens 40 Zeichen.")
        return v

    @property
    def shown(self) -> str:
        return self.name or APP_NAME


class DevicesConfig(BaseModel):
    """Phones and tablets keep the address book in step with the app (CardDAV), and
    calendars subscribe to the birthdays. Off until an admin switches it on: while it
    is off these addresses do not exist."""
    enabled: bool = False


class DropConfig(BaseModel):
    """Users of one installation hand each other files that do not travel as mail
    attachments (shown as "Shuttle"). The files lie encrypted in a directory of their
    own and are removed when their time is over."""
    enabled: bool = True
    # where the encrypted pieces lie; empty: MA_DROP_STORE, else <data_dir>/drop
    dir: str = ""
    max_file_mb: int = Field(2048, ge=1, le=1_048_576)        # one file
    max_user_mb: int = Field(5120, ge=1, le=10_485_760)       # everything a user has given out
    max_total_mb: int = Field(20480, ge=1, le=104_857_600)    # the installation
    min_free_mb: int = Field(5120, ge=0, le=104_857_600)      # stays free where the files lie
    default_days: int = Field(7, ge=1, le=365)
    max_days: int = Field(30, ge=1, le=365)
    # pictures, films and PDF files are shown in the app; off: every file is only a download,
    # and the app reads no file to make a small picture of it
    preview: bool = True
    # files Shuttle does not take: by the name (defaults of the app, without block_allow, plus
    # block_extra) and by the content (programs, whatever they are called)
    block: bool = True
    block_extra: list[str] = Field(default_factory=list)
    block_allow: list[str] = Field(default_factory=list)
    # asking an online database of known malware about the checksum of each file (nothing else
    # leaves the installation); a file that scan_min programs or more call malware is blocked
    scan_enabled: bool = False
    scan_min: int = Field(3, ge=1, le=50)
    user_mb: dict[int, int] = Field(default_factory=dict)     # a user's own limit instead of max_user_mb
    # A WebDAV store takes the files; the directory above then only keeps the newest ones
    # (up to cache_mb), so most downloads still come from the own disk.
    webdav_enabled: bool = False
    webdav_url: str = ""                                      # https://…
    webdav_user: str = ""
    webdav_folder: str = "mail-analyzer-shuttle"
    webdav_trash: str = ""                                    # the store's own trash folder, if it has one
    cache_mb: int = Field(10240, ge=16, le=10_485_760)
    _webdav_password: str | None = PrivateAttr(default=None)   # set in the app (encrypted in the DB)
    _scan_key: str | None = PrivateAttr(default=None)          # likewise

    @field_validator("block_extra", "block_allow", mode="before")
    @classmethod
    def _patterns(cls, v) -> list[str]:
        from .dropblock import clean
        return clean(v or [])

    def scan_key(self) -> str:
        return self._scan_key or os.environ.get("MA_DROP_SCAN_KEY", "")

    @property
    def scan(self) -> bool:
        """Whether files are checked against the online database (switched on, with a key)."""
        return bool(self.scan_enabled and self.scan_key())

    @field_validator("webdav_url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = (v or "").strip().rstrip("/")
        if not v:
            return ""
        from urllib.parse import urlsplit
        u = urlsplit(v)
        local = u.hostname in ("127.0.0.1", "localhost", "::1")
        if not u.hostname or u.username or u.query or u.fragment or not (u.scheme == "https" or (u.scheme == "http" and local)):
            raise ValueError("Die Adresse des WebDAV-Speichers muss mit https:// beginnen.")
        return v

    @field_validator("webdav_folder", "webdav_trash")
    @classmethod
    def _folder(cls, v: str) -> str:
        v = "/".join(p for p in (v or "").strip().replace("\\", "/").split("/") if p)
        if any(p in (".", "..") for p in v.split("/")) or any(ord(c) < 32 for c in v) or len(v) > 200:
            raise ValueError("Der Ordner im WebDAV-Speicher ist so nicht möglich.")
        return v

    def webdav_password(self) -> str:
        return self._webdav_password or os.environ.get("MA_DROP_WEBDAV_PASSWORD", "")

    @property
    def remote(self) -> bool:
        """Whether files go to the WebDAV store (switched on and complete)."""
        return bool(self.webdav_enabled and self.webdav_url and self.webdav_user and self.webdav_folder
                    and self.webdav_password())

    @model_validator(mode="after")
    def _fits(self) -> "DropConfig":
        if any(v < 1 or v > self.max_total_mb for v in self.user_mb.values()):
            raise ValueError("Die Grenze eines Benutzers muss zwischen 1 MB und der Grenze für alle liegen.")
        if self.default_days > self.max_days:
            raise ValueError("Die übliche Frist darf nicht länger sein als die längste.")
        if self.max_file_mb > self.max_user_mb or self.max_user_mb > self.max_total_mb:
            raise ValueError("Die Grenzen müssen aufsteigen: je Datei, je Benutzer, gesamt.")
        return self


class AppConfig(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    data_dir: str = "/data"
    # every mailbox of the installation ("accounts:" in config.yaml); code
    # reads ``accounts``, which in a user's context lists only that user's
    all_accounts: list[AccountConfig] = Field(default_factory=list, alias="accounts")
    ui: UIConfig = Field(default_factory=UIConfig)
    analysis: AnalysisConfig = Field(default_factory=AnalysisConfig)
    upload: UploadConfig = Field(default_factory=UploadConfig)
    backup: BackupConfig = Field(default_factory=BackupConfig)
    compose: ComposeConfig = Field(default_factory=ComposeConfig)
    devices: DevicesConfig = Field(default_factory=DevicesConfig)
    drop: DropConfig = Field(default_factory=DropConfig)
    checks: NetChecksConfig = Field(default_factory=NetChecksConfig)
    site: SiteConfig = Field(default_factory=SiteConfig)

    @model_validator(mode="after")
    def _unique_ids(self) -> "AppConfig":
        ids = [a.id for a in self.all_accounts]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"duplicate account ids: {', '.join(sorted(dupes))}")
        return self

    @property
    def accounts(self) -> list[AccountConfig]:
        """The mailboxes of the current user (all of them in system context)."""
        from . import tenancy
        uid = tenancy.user_id()
        if uid is None:
            return self.all_accounts
        return [a for a in self.all_accounts if a.owner_id == uid]

    @property
    def raw_dir(self) -> Path:
        return Path(self.data_dir) / "raw"

    @property
    def drop_dir(self) -> Path:
        """Where the encrypted pieces of shared files lie (its own mount in the containers)."""
        return Path(os.environ.get("MA_DROP_STORE") or self.drop.dir or (Path(self.data_dir) / "drop"))

    def account(self, account_id: str) -> AccountConfig | None:
        return next((a for a in self.accounts if a.id == account_id), None)

    @property
    def sending_accounts(self) -> list[AccountConfig]:
        return [a for a in self.accounts if a.can_send] if self.compose.enabled else []


# Without a config file the app starts in upload mode: no accounts, uploads
# are deleted after 30 days (privacy default for "analysis only" installs).
DEFAULT_UPLOAD_RETENTION_DAYS = 30


def default_config() -> AppConfig:
    return AppConfig(data_dir=os.environ.get("MA_DATA_DIR", "/data"),
                     upload=UploadConfig(retention_days=DEFAULT_UPLOAD_RETENTION_DAYS))


def load_config(path: str | os.PathLike | None = None) -> AppConfig:
    """Read config.yaml. A missing file is fine (defaults, see default_config)
    unless MA_CONFIG_REQUIRED=1 – useful for installs managed by file."""
    path = Path(path or os.environ.get("MA_CONFIG", "/config/config.yaml"))
    if not path.is_file():
        if os.environ.get("MA_CONFIG_REQUIRED", "").lower() in ("1", "true", "yes"):
            raise ConfigError(f"config file not found: {path}")
        import logging
        logging.getLogger("mailanalyzer.config").info(
            "no config file at %s – starting without accounts (upload mode)", path)
        return default_config()
    data = yaml.safe_load(path.read_text()) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"invalid config {path}: expected sections like 'accounts:' at the top level")
    # an empty section ("accounts:" with everything below commented out) means "nothing configured"
    data = {k: v for k, v in data.items() if v is not None}
    try:
        return AppConfig.model_validate(data)
    except ValueError as exc:  # pydantic.ValidationError is a ValueError
        raise ConfigError(f"invalid config {path}:\n{exc}") from exc


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    return load_config()
