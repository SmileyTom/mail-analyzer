# mail-analyzer

Self-hosted web mail client for **analysing** your own IMAP mailboxes – built
for postmasters and mail-security people who want to look under the hood of
their mail without disturbing their normal clients (Apple Mail, phone, …).

* **Strictly read-only sync** – folders are opened with `EXAMINE`, messages
  fetched with `BODY.PEEK[]`. No flag (not even `\Seen`) is ever changed.
* **Immutable archive** – every message is stored byte-for-byte as `.eml`
  (content-addressed by SHA-256). Raw bytes are never modified, so DKIM can be
  verified later.
* **History** – every message keeps a timeline: discovered, moved between
  folders, removed from a folder, deleted on the server, restored. Messages
  deleted on the server stay readable in the archive.
* **Analysis view** – headers in original order (auth headers highlighted),
  decoded vs. raw values, MIME structure, raw source, attachment download.
* **Safe rendering** – HTML is sanitised (nh3), shown in a sandboxed iframe with
  a CSP that blocks scripts and all remote content (tracking pixels) unless you
  click "load remote content".
* **Authentication analysis** – the provider's `Authentication-Results` side by
  side with an independent re-verification: DKIM (per signature: key size, signed
  and over-signed headers, `l=`, body-hash mismatch, DNS key snapshot), ARC, SPF
  (connecting IP derived from a configurable *trust boundary*, FCrDNS), DMARC
  (alignment, effective policy). Every DNS answer used is logged with a timestamp.
* **Route view** – Received chain as a timeline with delays, TLS and the hop
  identified as the sending server; anomalies such as timestamps running
  backwards, long delays, a `Date` header after delivery, a HELO impersonating the
  provider or a missing reverse DNS at the entry hop.
* **Indicators** – phishing/malware hints derived from the message only (no
  link is ever opened): link text showing another domain than the target, IP and
  punycode links, `user@host` tricks, URL shorteners, HTML forms with password
  fields; executable or disguised attachments (double extensions, RTL override,
  `MZ` header behind a harmless name, content-type mismatch), password-protected
  ZIPs; display names containing another address, Reply-To to a freemailer.
  Overall level `ok` / `warn` / `high`, shown in the list and searchable with
  `risk:high`.
* **BIMI** – record lookup (selector aware), VMC presence and the DMARC
  prerequisites; the logo is not fetched.
* **Compare** – select two messages and compare headers (only differences by
  default), header order, DKIM signatures, route and MIME structure side by side.
* **Statistics** – per sender (org) domain: DMARC/DKIM/SPF pass rates, DMARC
  results per month, third-party DKIM signers without alignment, indicator hits;
  filter by period and account.
* **`.eml` upload** – drag & drop foreign messages for analysis (kept apart, never
  backed up).
* **Search** – full text (Postgres FTS) plus filters such as `dmarc:fail`,
  `d:example.org`, `spf:softfail`, `has:attachment`, `is:deleted`, `after:2025-01-01`,
  negation with `-`.
* **Encrypted backup** – all messages of all folders as `.eml` in 7z archives
  (AES-256, encrypted file names, one archive per month / closed year), e.g. into
  iCloud Drive. Readable without this app.

* **Mailbox actions (opt-in per account)** – archive, mark as spam, move, trash,
  read/unread, flag; for single messages or a multi-selection, with keyboard
  shortcuts and undo. Before touching a message the server copy is re-checked
  (UIDVALIDITY + byte-identical header block), so a message moved meanwhile by
  another client is never confused with a different one. Nothing is ever
  permanently deleted.
* **Local organisation** – tags, saved searches, UI settings (layout, theme,
  density, visible tabs) editable in the app; account groups in the sidebar can
  be collapsed (Alt-click: all), sidebar and message list are resizable by
  dragging the column border (double-click resets).

> Status: phases 1–3 of the [plan](PLAN.md) and the first part of phase 4
> (indicators, BIMI, compare, statistics). OAuth2, passkey login and a release
> follow.

## Quick start (Docker)

```bash
cp config/config.example.yaml config/config.yaml   # configure accounts
cp .env.example .env                               # passwords, DB password, UI login
docker compose up -d --build
```

Open <http://127.0.0.1:8080>. Sync progress and errors are on `/status`.
The first sync of a large mailbox (tens of thousands of messages) takes a while;
the list fills up as it goes.

### Provider notes

| Preset | Host | Notes |
|---|---|---|
| `ionos` | imap.ionos.de | mailbox password |
| `webde` | imap.web.de | enable "POP3/IMAP Abruf" in WEB.DE settings first |
| `gmx` | imap.gmx.net | enable "POP3/IMAP Abruf" in GMX settings first |
| `mailcom` | imap.mail.com | full address as login; enable POP3/IMAP in the mail.com settings if access is refused |
| `gmail` | imap.gmail.com | app password (requires 2FA) |
| `icloud` | imap.mail.me.com | app-specific password from appleid.apple.com |

### Behind a reverse proxy

The container only listens on `127.0.0.1:8080`. See
[`deploy/apache/mail-analyzer.conf.example`](deploy/apache/mail-analyzer.conf.example)
for an Apache vhost. Keep `MA_AUTH_PASSWORD` set even behind the proxy – the
app processes untrusted, potentially malicious mail.

## Configuration

* `config/config.yaml` – accounts, folder include/exclude patterns, sync
  interval, deletion grace period, UI defaults (layout, theme). See the example.
* `.env` – secrets only (IMAP passwords referenced via `password_env`, DB
  password, UI login). Docker secrets work via `password_file`.

Both files are git-ignored.

If a provider rejects the login, the account is paused (no endless retries
that could lock the mailbox); the status page shows the error and a "retry"
button. Accounts removed from `config.yaml` disappear from the sidebar, their
archived messages stay searchable.

Applying changes: after editing `config.yaml` run
`docker compose restart worker web`. After editing `.env` the containers must be
recreated, because `restart` keeps the old environment:
`docker compose up -d --force-recreate worker web`.

## Write actions

Accounts are read-only by default. To enable archive/spam/move/flags for an
account set `mode: read_write` in `config.yaml`. Target folders are detected via
IMAP SPECIAL-USE (`\Archive`, `\Junk`, `\Trash`); override them with
`special_folders`. `mark_read_on_open: true` marks a message as read on the
server when you open it in the app (default: off).

Shortcuts: `e` archive · `!` spam · `Del`/`#` trash · `v` move · `u` read/unread ·
`s` flag · `x` select · `z` undo · `j`/`k` next/previous · `/` search.

## Backup

1. Generate a long password and store it in your password manager:
   `openssl rand -base64 32`
2. In `.env`: `MA_BACKUP_PASSWORD='…'`, `MA_BACKUP_DIR="/Users/<you>/Library/Mobile Documents/com~apple~CloudDocs/MailBackup"`
   and `COMPOSE_PROFILES=backup`
3. In `config.yaml`: `backup.enabled: true`
4. `docker compose up -d` – runs daily at `backup.run_at`; run once now with
   `docker compose run --rm backup mail-analyzer-backup --now`

Archives are rewritten only when their content changed. Without the password the
backup cannot be opened – not even the file names are visible.

## Search syntax

Free text searches subject, sender, recipients and body. Filters:
`from:` `to:` `subject:` `dkim:` `spf:` `dmarc:` `arc:` (pass, fail, none, softfail,
temperror, permerror …), `d:<dkim domain>`, `has:attachment`, `is:deleted`,
`is:upload`, `is:unread`, `is:flagged`, `risk:high|warn|ok` (`is:suspicious` =
`risk:high`), `tag:<name>`, `account:<id>`, `after:YYYY-MM-DD`, `before:YYYY-MM-DD`. Prefix a
filter with `-` to negate it; quote values containing spaces.

## How deletions and moves are detected

When a UID disappears from a folder, the location is marked *missing*. If the
same content (SHA-256) shows up in another folder, a **moved** event is recorded.
If not, after `deletion_grace` seconds (default 900) it is recorded as
**removed from folder** (still present elsewhere) or **deleted on server**
(gone everywhere). A UIDVALIDITY reset re-indexes the folder without producing
fake deletions.

Folders excluded via `folders.exclude` are not watched – moving a message into
an excluded folder (e.g. Trash) therefore shows up as a deletion.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
# run locally against SQLite:
MA_CONFIG=config/config.yaml .venv/bin/mail-analyzer-worker
MA_CONFIG=config/config.yaml .venv/bin/uvicorn mailanalyzer.web.app:app --reload
```

## License

MIT – see [LICENSE](LICENSE).
