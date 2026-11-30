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
from pydantic import BaseModel, Field, field_validator, model_validator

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


class ConfigError(Exception):
    pass


class FolderFilter(BaseModel):
    include: list[str] = Field(default_factory=lambda: ["*"])
    exclude: list[str] = Field(default_factory=list)

    def matches(self, name: str) -> bool:
        if not any(fnmatch.fnmatchcase(name, p) for p in self.include):
            return False
        return not any(fnmatch.fnmatchcase(name, p) for p in self.exclude)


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
    special_folders: dict[Literal["archive", "junk", "trash"], str] = Field(default_factory=dict)
    # Mark a message as read on the server when it is opened in the app.
    mark_read_on_open: bool = False
    enabled: bool = True
    folders: FolderFilter = Field(default_factory=FolderFilter)
    # Seconds between full folder scans (IDLE on INBOX triggers earlier syncs).
    sync_interval: int = 300
    # How long a vanished message may stay "missing" before we record it as
    # deleted. Gives moves between folders time to show up in the target.
    deletion_grace: int = 900
    timeout: int = 60
    # Hostname patterns of the provider's own MTAs. The first hop received
    # from a host outside this list is treated as the sending server (SPF).
    # Defaults come from the preset; add forwarders you trust (e.g. "*.web.de").
    trust_boundary: list[str] | None = None
    include_in_backup: bool = True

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
        if not (self.password_env or self.password_file):
            raise ValueError(f"account {self.id!r}: set 'password_env' or 'password_file'")
        return self

    @property
    def display_name(self) -> str:
        return self.name or self.username

    def password(self) -> str:
        if self.password_file:
            p = Path(self.password_file)
            if not p.is_file():
                raise ConfigError(f"account {self.id!r}: password file {p} not found")
            return p.read_text().strip()
        value = os.environ.get(self.password_env or "")
        if not value:
            raise ConfigError(
                f"account {self.id!r}: environment variable {self.password_env} is empty"
            )
        return value


ALL_TABS = ["message", "indicators", "auth", "route", "headers", "mime", "raw", "history"]


class UIConfig(BaseModel):
    # Defaults; changes made on the settings page are stored in the database
    # and override these values.
    layout: Literal["three_column", "preview_below"] = "three_column"
    theme: Literal["system", "light", "dark"] = "system"
    density: Literal["comfortable", "compact"] = "comfortable"
    page_size: int = Field(100, ge=10, le=500)
    block_remote_content: bool = True
    list_badges: bool = True          # DKIM/SPF/DMARC pills in the message list
    visible_tabs: list[str] = Field(default_factory=lambda: list(ALL_TABS))
    language: Literal["de", "en"] = "de"
    threads: bool = False             # group the message list by conversation

    @field_validator("visible_tabs")
    @classmethod
    def _tabs(cls, v: list[str]) -> list[str]:
        v = [t for t in ALL_TABS if t in v]
        return v if "message" in v else ["message"] + v


ALL_MODULES = ["received", "auth_results", "dkim", "arc", "spf", "dmarc", "indicators", "bimi"]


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

    @field_validator("run_at")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
            raise ValueError("run_at must be HH:MM")
        return v

    def password(self) -> str:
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


class AppConfig(BaseModel):
    data_dir: str = "/data"
    accounts: list[AccountConfig] = Field(default_factory=list)
    ui: UIConfig = Field(default_factory=UIConfig)
    analysis: AnalysisConfig = Field(default_factory=AnalysisConfig)
    upload: UploadConfig = Field(default_factory=UploadConfig)
    backup: BackupConfig = Field(default_factory=BackupConfig)

    @model_validator(mode="after")
    def _unique_ids(self) -> "AppConfig":
        ids = [a.id for a in self.accounts]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"duplicate account ids: {', '.join(sorted(dupes))}")
        return self

    @property
    def raw_dir(self) -> Path:
        return Path(self.data_dir) / "raw"

    def account(self, account_id: str) -> AccountConfig | None:
        return next((a for a in self.accounts if a.id == account_id), None)


def load_config(path: str | os.PathLike | None = None) -> AppConfig:
    path = Path(path or os.environ.get("MA_CONFIG", "/config/config.yaml"))
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    data = yaml.safe_load(path.read_text()) or {}
    try:
        return AppConfig.model_validate(data)
    except ValueError as exc:  # pydantic.ValidationError is a ValueError
        raise ConfigError(f"invalid config {path}:\n{exc}") from exc


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    return load_config()
