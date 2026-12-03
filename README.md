# mail-analyzer

**Understand your e-mail instead of guessing.** A self-hosted app that shows who
really sent a message, whether it is genuine and where its links lead – with a
simple traffic light for everyone and every technical detail for those who want
to look under the hood. Works alongside your usual mail apps – a full mail
client when you want it (tidy up, write, send), a careful observer when you don't.

![Simple view: a phishing message with the traffic light, the real sender address and plain-language reasons](docs/screenshots/mail-simple.png)

<details>
<summary>More screenshots: statistics dashboard, expert view</summary>

![Statistics dashboard: traffic light per month, most common tricks, impersonated companies, authentication, DKIM keys, TLS, arrival heatmap, delivery time, top senders](docs/screenshots/statistics.png)

![Expert view in dark mode: provider result and own re-verification side by side](docs/screenshots/mail-expert-dark.png)

</details>

<sub>Screenshots show fictional demo data (`tools/demo_data.py`).</sub>

* **Non-intrusive sync** – folders are opened with `EXAMINE`, messages
  fetched with `BODY.PEEK[]`; syncing never changes a flag (not even `\Seen`).
  Changes happen only through actions you trigger.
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
  prerequisites. Brand logos are shown only where it is safe: for confirmed, unremarkable messages;
  by default only with a mark certificate (VMC/CMC) whose chain leads to an approved BIMI
  authority (DigiCert, GlobalSign, SSL.com), the logo taken from the certificate itself. The app
  fetches logos itself, once per sender domain and with the default selector only (no tracking),
  over HTTPS to public addresses only, and rebuilds every SVG from an allowlist. Settings →
  Display: off / with certificate only / also without certificate; in the list or not.
* **Address book with expected authentication** – add a sender from a message
  and the app remembers how its mail is normally authenticated (DMARC, DKIM
  signer). A later message that claims to be that contact but is not confirmed
  any more turns red. Contacts come first when writing; vCard import/export; a
  "Contacts" view shows only mail from your contacts.
* **Compare** – select two messages and compare headers (only differences by
  default), header order, DKIM signatures, route and MIME structure side by side.
* **Statistics** – a dashboard: traffic light per month, most common tricks,
  impersonated companies, DMARC/DKIM/SPF over time, DMARC policy of your senders,
  DKIM key strength, TLS in transit, when mail arrives (weekday × hour), delivery
  time, top senders and newsletter share, storage per mailbox; below it the
  per-domain table (pass rates, third-party DKIM signers). Filter by period and
  account; every bar links to the matching messages.
* **Report** – per message a self-contained HTML report (prints as PDF) for tickets and
  reporting, without the message body.
* **Upload & analyse** – drag & drop `.eml`, `.mbox` or `.zip` files anywhere in
  the window or paste the message source (⌘V). Mails *forwarded as attachment*
  can be extracted and analysed byte for byte. Without any
  mailbox configured the app is a pure analysis tool whose start page is one big
  drop area; uploads are deleted automatically after a configurable number of
  days. Kept apart from mailbox mail, never backed up. Outlook `.msg` is not
  supported (save as `.eml` instead).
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
* **Languages** – German and English interface (Settings → Language). Texts
  generated by the analysis itself are German.
* **Multi-selection like Apple Mail** – Cmd-click toggles, Shift-click selects a
  range, Shift+↑/↓ extends, Cmd+A selects the page, Esc clears. Built-in help
  page with all shortcuts (`?`).

* **Simple view for non-experts** – a traffic light per message (red "probably
  fraud", yellow "caution", green "looks fine"), the real sender address next to
  the display name ("pretends to be PayPal – but comes from paypa1-service.top"),
  reasons in plain language, links that first show where they really lead,
  dangerous attachments behind a warning, known senders marked and look-alikes of
  them flagged. Each part can be switched off; "Simple" above the message list
  switches views, the traffic light can also be shown in the expert view.
* **Writing and sending (opt-in)** – new mail, reply, reply all, forward
  (inline, with attachments, or *as attachment*: the original bytes unchanged as
  `message/rfc822`, ideal for reporting spam and phishing). Plain text, local drafts with
  autosave, "undo send" period, outbox with retries; the app stores the copy in
  the server's Sent folder and sets `\Answered`/`$Forwarded` on the original.
  Pre-send warnings for look-alike recipient domains, a diverging Reply-To,
  originals that failed DMARC and forgotten attachments; configurable sending
  limits. A "test mail" button sends to yourself so you can check DKIM/SPF/DMARC
  of your own outgoing mail. Works with every provider – presets bring the SMTP
  settings along, own servers need SMTP host and port.
* **Login** – protection levels from "none" to password + one-time code (TOTP) +
  passkey (WebAuthn, Touch ID / Face ID / security keys) or passkey only, recovery
  codes, session list; configurable idle timeout and re-authentication before
  sending, mailbox actions or settings.

**Documentation:** [Guide for beginners (German)](docs/ANLEITUNG.md) ·
[Analysis in detail](docs/ANALYSIS.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

## Quick start – ready-made image

Needs Docker (Docker Desktop on macOS/Windows, Docker Engine or Podman on Linux).
Images exist for Intel/AMD and ARM (Apple Silicon, Raspberry Pi 4/5 with a
64-bit OS).

```bash
mkdir mail-analyzer && cd mail-analyzer
curl -fsSLO https://raw.githubusercontent.com/SmileyTom/mail-analyzer/main/deploy/quickstart/compose.yaml
docker compose up -d
```

Open <http://localhost:8080>: a **setup wizard** asks what the app is for (only
analysing uploads, reading mailboxes, or a full mail client), sets up the login
(password, optionally a one-time code), connects mailboxes (provider detected
from the address, connection test) and the encrypted backup. Two containers
(app + PostgreSQL), the database password is generated on the first start,
everything is kept in Docker volumes.

Opened from another address than `localhost` (e.g. another computer), the
unfinished setup asks for the token printed in the container log
(`docker compose logs app`), so nobody else on the network can take over a fresh
install. `MA_SETUP=off` skips the wizard (installs managed by `config.yaml`).

* Update: `docker compose pull && docker compose up -d` (Settings → About can show a notice
  when a new version is out – off by default)
* Other port: `MA_PORT=8081 docker compose up -d`
* Remove including all data: `docker compose down -v`

Without mailboxes the app runs in **upload mode** (analysis only). Everything
the wizard sets up can be changed later under **Settings**, where the wizard can
also be run again.

The app is only reachable from this computer. Before opening it to other
devices, set up the login under **Settings → Security**.

## Advanced setup – mailboxes, built from source

```bash
cp config/config.example.yaml config/config.yaml   # configure accounts
cp .env.example .env                               # passwords, DB password, UI login
docker compose up -d --build
```

Open <http://127.0.0.1:8080>. Sync progress and errors are on `/status`.
The first sync of a large mailbox (tens of thousands of messages) takes a while;
the list fills up as it goes. This setup runs web UI, worker and backup in
separate containers (`mail-analyzer serve --role web|worker|backup`); the
ready-made image runs everything in one process (`mail-analyzer serve`).

### Provider notes

| Preset | Host | Notes |
|---|---|---|
Presets fill in server, port and the provider's mail servers (trust boundary);
any other IMAP server works with `host`/`port`. Many providers require IMAP to be
enabled in their webmail first; some require an app password instead of the
normal one (usually when two-factor authentication is on).

| Preset | IMAP host |
|---|---|
| `gmail` | imap.gmail.com |
| `gmx` | imap.gmx.net |
| `icloud` | imap.mail.me.com |
| `ionos` | imap.ionos.de |
| `mailcom` | imap.mail.com |
| `webde` | imap.web.de |

### Behind a reverse proxy

The container only listens on `127.0.0.1:8080`. See
[`deploy/apache/mail-analyzer.conf.example`](deploy/apache/mail-analyzer.conf.example)
for an Apache vhost. Protect the app even behind the proxy – it processes
untrusted, potentially malicious mail: set up the login under **Settings →
Security** (until then `MA_AUTH_PASSWORD` acts as HTTP Basic login).
Passkeys need HTTPS (or `localhost`) and are bound to the host name the app is
opened under; the Apache example forwards `Host` and `X-Forwarded-Proto` as
required.

The client address for the login limits comes from `X-Forwarded-For` – but only
when the request arrives from a trusted proxy. Default: loopback and private
networks, which covers a proxy on the same machine (with Docker it shows up as
the Docker network's gateway). Set `MA_TRUSTED_PROXIES` to a comma-separated
list of addresses or networks to narrow it (e.g. `172.17.0.1`), `*` to trust
every sender (old behaviour) or an empty value to ignore the header. Until the
setup is finished, a request that comes through a proxy needs the setup token
from the container log, even if the proxy sends `Host: localhost`.

## Login

Settings → Security: first set up the factors (password, one-time code via any
authenticator app, passkeys, recovery codes), then choose the protection level:

| Level | Sign-in |
|---|---|
| none | – |
| password | password |
| password + one-time code | password → TOTP |
| password + passkey or one-time code | password → passkey *or* TOTP (recommended) |
| password + one-time code + passkey | password → TOTP → passkey (or passkey before TOTP) |
| password + passkey | password → passkey |
| passkey only | passkey with user verification; optional fallback password → TOTP |

Also there: idle timeout (default 12 h), maximum session length, and how old the
last sign-in may be before sending (default 120 min), mailbox actions, settings
or security settings (default 15 min) require signing in again.

Locked out? On the server:

```
docker compose exec web mail-analyzer-admin auth-status
docker compose exec web mail-analyzer-admin auth-reset            # new password, level "password"
docker compose exec web mail-analyzer-admin auth-reset --disable  # switch protection off
docker compose exec web mail-analyzer-admin auth-logout-all
```

## Several users

One installation can serve several people, each with their own mailboxes.
Everyone only sees their own mail, contacts, tags, searches, drafts, AI
settings and access keys – admins included: they manage the installation, not
the other users' mail. A mail that reaches two users is stored once and shown
to both.

1. Settings → Security: set up password and a second factor (one-time code or
   passkey) and choose a level with both. With more than one user only these
   levels are allowed.
2. Settings → Users: add a user (role *user* or *admin*). You get an
   invitation link, valid for 7 days and usable once – pass it on through a
   confidential channel.
3. The invited person opens the link, sets a password and a second factor,
   gets recovery codes and then adds their own mailboxes.

The login then asks for the user name. Admins can disable a user, create a new
invitation link, reset a login (password and factors are removed, mail and
settings stay) or delete a user with all their data.

What belongs to whom:

| | per user | installation (admins) |
|---|---|---|
| Mailboxes, mail, tags, searches, contacts, drafts | ✓ | |
| Display settings | ✓ | |
| MCP: on/off, level, tagging, access keys | ✓ | MCP switch for everyone |
| AI providers and daily limit | ✓ | share a provider (key stays hidden), limit per user for shared providers |
| Backup | own password (optional) | schedule, folder, installation password |
| Features, protection level, users, diagnostics | | ✓ |

With Postgres there is a second layer below the app: row-level security
policies make the database itself refuse other users' rows, also for a
forgotten filter or raw SQL. Requests for a user run as the restricted role
`ma_rls` (created by the migration; the database user needs the right to create
roles, as the default Postgres container user has); background work runs as
before. `MA_DB_RLS=off` switches this layer off, should it ever get in the way.

Users without admin rights can only connect to public internet addresses:
their own mail servers (on the usual mail ports 25, 143, 465, 587, 993) and AI
providers. A local server – Ollama, a mail server at home – is set up by an
admin, who can share an AI provider with everyone. The address is checked
again before every connection, and the connection goes to the address that was
checked. `MA_ALLOW_PRIVATE_HOSTS=1` lifts this limit for all users.

For the stdio MCP server, choose the user with `mail-analyzer mcp --user <name>`
(or `MA_MCP_USER`); without it the first admin's mail is used.

**Moving data:** Settings → Export & Import writes tags (with the Message-IDs
of their mails), saved searches, contacts with their expectations and the
display settings to a JSON file. Importing it in another installation or as
another user only adds what is missing. The mail itself comes again from the
mail server; tags find their mails by Message-ID.

## Sending

Disabled by default. Enable it with `compose.enabled: true` and per account:

```yaml
accounts:
  - id: private
    preset: <preset>          # SMTP host/port come from the preset
    username: me@example.org
    password_env: IMAP_PASSWORD_PRIVATE
    mode: read_write          # needed for the Sent copy and the replied flag
    send:
      enabled: true
    identities:               # allowed sender addresses (default: username)
      - address: me@example.org
        name: "Max Mustermann"
```

Every preset can send; for other servers set `send.smtp` (host, port,
`security: starttls|tls`). Providers that file sent mail themselves (Gmail) get
no second copy from the app (`send.save_sent`). Messages are queued, sent by the worker after `compose.undo_seconds`
(default 10), then appended to the Sent folder. Temporary SMTP errors are
retried (`compose.retry`); if the connection breaks *during* the transfer the
message is marked "unclear" and never resent automatically. All limits and
pre-send warnings are configurable under `compose` (see the example config); the
attachment limits can also be changed in the app under Settings.

## Configuration

Two ways, which can be combined:

* **In the app** (Settings): mailboxes with a connection test, features
  (upload, sending), backup. Changes apply without restart. Passwords are stored
  encrypted (AES-256-GCM) in the database with a key in `data/secret.key`
  (created on first start) or from `MA_SECRET_KEY` (32 bytes, base64 – e.g. a
  Docker secret). This protects passwords in database dumps, not against
  someone who can read the whole data directory. **Back up `secret.key`
  together with the database** – without it the stored passwords have to be
  entered again.
* **By file** (for automated installs): `config/config.yaml` – accounts, folder
  patterns, sync interval, UI defaults (see the example) – and `.env` with the
  secrets (IMAP passwords via `password_env`, DB password, UI login; Docker
  secrets via `password_file`). Both files are git-ignored. Accounts from the
  file always win and are marked "config.yaml" in the settings; values for
  features and backup saved in the app override the file. "Move into the app"
  copies a file account including its password into the app – after removing
  it from `config.yaml` and `.env` the app copy takes over.
  `MA_CONFIG_REQUIRED=1` makes a missing `config.yaml` an error.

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
IMAP SPECIAL-USE (`\Archive`, `\Junk`, `\Trash`), then by common names
(`Archive`, `Archiv`, `Spam`, `Trash`, `Papierkorb` …); Gmail archives to
"All Mail". If no folder is found, the UI offers to create it on the server.
Override them with `special_folders`. `mark_read_on_open: true` marks a message as read on the
server when you open it in the app (default: off).

Shortcuts: `e` archive · `!` spam · `Del`/`#` trash · `v` move · `u` read/unread ·
`s` flag · `x` select · `z` undo · `j`/`k` next/previous · `/` search ·
`n` new · `r` reply · `a` reply all · `f` forward (when sending is set up).


**Folders:** right click (long press on the phone) on a folder or mailbox name to create, rename or
delete folders on the server. System folders are protected; a folder must be empty before it is
deleted, or its mails are moved to the trash first.
## Backup

1. Generate a long password and store it in your password manager:
   `openssl rand -base64 32`
2. In `.env`: `MA_BACKUP_PASSWORD='…'`, `MA_BACKUP_DIR="/Users/<you>/Library/Mobile Documents/com~apple~CloudDocs/MailBackup"`
   and `COMPOSE_PROFILES=backup`. Quote the path and do **not** escape spaces or `~`
   with backslashes – Docker would create a folder with a backslash in its name.
3. In `config.yaml`: `backup.enabled: true`
4. `docker compose up -d` – runs daily at `backup.run_at`; run once now with
   `docker compose run --rm backup mail-analyzer-backup --now`

Archives are rewritten only when their content changed. Without the password the
backup cannot be opened – not even the file names are visible.

With several users, the mailboxes of further users go to `users/<name>/<account>`
in the backup folder (the first admin's stay at the top level). A user can set
an own backup password under Settings → Backup; their archives are then
encrypted with it, and only who knows it can open them.

The status page shows the target folder, the last and next run and warnings
(service not reporting, failed run, suspicious path). **Back up now** starts a
run, **Verify backup** is a restore test: per account one random archive is
tested completely and a few messages are decrypted and compared with the
originals (SHA-256).

## Ask your mail (AI assistant, optional)

**✦ Ask** in the top bar answers questions about your mail – "Which messages last week pretended to
be my bank?" – and lists the messages it found. It uses the same read-only tools as the MCP server
below and only sends requests when you ask a question. Set up a provider under **Settings → AI &
MCP**, like a mailbox, with a connection test that lists the available models:

* Anthropic (Claude, default model `claude-opus-5-5`)
* OpenAI, Mistral, and any other OpenAI-compatible endpoint (gateways, vLLM, llama.cpp server)
* Google Gemini
* local models via Ollama or LM Studio – nothing leaves your computer

API keys are stored encrypted. Per provider you choose what the assistant may see (the same levels
as for MCP) and whether address local parts are pseudonymised (`anna.berg@…` becomes `p1@…`, the
domain stays). A daily limit caps the number of AI requests; usage per day is shown. Every lookup
is logged. AI answers can be wrong – the traffic light and the app's own checks stay authoritative.

With a provider set up, two more buttons appear – both only act when clicked:

* **Writing:** suggest a reply (short, friendly, formal), shorten, fix spelling, translate. The
  suggestion appears next to the text; nothing changes until you take it over, and you still send
  yourself.
* **Reading:** "Get AI second opinion" – the AI looks at language and content in addition to the
  rule-based checks. Its assessment is shown separately and can only make the traffic light more
  cautious (green → yellow), never greener.

## AI access (MCP, read-only)

An AI program that speaks the [Model Context Protocol](https://modelcontextprotocol.io) – Claude
Desktop, Claude Code or any other MCP client – can search and analyse the archive. It can only
read: nothing is sent, moved, deleted or changed. Off by default; switch it on under
**Settings → AI & MCP** and choose what the AI may see:

| Level | What the AI gets |
|---|---|
| metadata (default) | sender, subject, date, traffic light, DKIM/SPF/DMARC, findings, attachment names |
| headers | plus the complete header section |
| text | plus the message text |
| full | plus the raw message (.eml) |

Tools: `search_messages` (the search syntax below), `get_message`, `get_raw_message`, `get_thread`,
`stats`, `domain_report`, `list_mailboxes`, `list_contacts`. Every call is logged on the settings
page (tool and arguments, no content). Mail content is handed over as untrusted data.

Optionally the AI may also tag messages: with "Allow adding and removing tags" switched on, the
tools `list_tags`, `add_tag` and `remove_tag` appear (one message or up to 200 at once). Tags are
local labels in the app – nothing changes on the mail server – and every change is logged.

Two ways to connect:

* **HTTP** – create an access key on the settings page (shown once), then
  `claude mcp add --transport http mail-analyzer http://localhost:8080/mcp --header "Authorization: Bearer <key>"`.
  Keys can be revoked at any time; at most 120 calls per minute and key.
* **stdio via Docker** – for clients that start a local command:
  `docker compose exec -T app mail-analyzer mcp` (service `web` in the advanced setup).

What the AI requests goes to the provider of the AI program; with a local model it stays on your
computer.

## Search syntax

Free text searches subject, sender, recipients and body. Filters:
`from:` `to:` `subject:` `dkim:` `spf:` `dmarc:` `arc:` (pass, fail, none, softfail,
temperror, permerror …), `d:<dkim domain>`, `has:attachment`, `is:deleted`,
`is:upload`, `is:unread`, `is:flagged`, `risk:high|warn|ok` (`is:suspicious` =
`risk:high`), `tag:<name>`, `is:contact`, `contact:<name>`, `contact:mismatch`, `account:<id>`, `after:YYYY-MM-DD`, `before:YYYY-MM-DD`. Prefix a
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
# also against Postgres (multi-user and row-level security; the database's schema is dropped):
docker run -d --rm --name ma-test-pg -e POSTGRES_USER=mailanalyzer -e POSTGRES_PASSWORD=test \
  -e POSTGRES_DB=mailanalyzer -p 127.0.0.1:55433:5432 postgres:17-alpine
MA_TEST_PG_URL=postgresql+psycopg://mailanalyzer:test@127.0.0.1:55433/mailanalyzer .venv/bin/pytest
# run locally against SQLite:
MA_CONFIG=config/config.yaml .venv/bin/mail-analyzer serve      # web + background services
# or only the web UI with auto-reload:
MA_CONFIG=config/config.yaml .venv/bin/uvicorn mailanalyzer.web.app:app --reload
```

## License

MIT – see [LICENSE](LICENSE).
