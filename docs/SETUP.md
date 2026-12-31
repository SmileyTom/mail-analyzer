# Setup and configuration

The [quick start](../README.md#quick-start) is enough for most installations. This page covers
the setup from source, reverse proxies, the login, sending, mailbox actions and the backup.

## Quick start details

The ready-made image runs two containers (app + PostgreSQL); the database password is generated on
the first start, everything is kept in Docker volumes. `MA_SETUP=off` skips the setup wizard
(installations managed by `config.yaml`). Settings → About can show a notice when a new version is
out (off by default).

Without mailboxes the app runs in **upload mode** (analysis only). Everything the wizard sets up
can be changed later under **Settings**, where the wizard can also be run again.

<img src="screenshots/setup-profile.png" alt="Setup wizard: choose between analysis only, reading mailboxes and a full mail client">

Under **Settings → Mailboxes** each mailbox is a card with its access level and an optional
colour (none by default); the colour marks its messages in the combined inbox. It can also be set
in `config.yaml` (`color: "#34c759"`). The arrows on the cards set the order of the mailboxes, in the
sidebar and everywhere else; “Sort by name” sorts them all at once. Every user has their own order.

<img src="screenshots/settings-mailboxes.png" alt="Settings → Mailboxes: one card per mailbox with access level, sending and a colour">

## Built from source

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

The containers of the app run without special rights and with a read-only file system
(`no-new-privileges`, `cap_drop: ALL`, `read_only` in both compose files). They write only to the
mounted folders – data, Shuttle, backup – and to `/tmp`, a volume on disk for uploads and for a
backup while it is packed. If you mount further folders, add them as volumes as before.

The image installs the versions named in `requirements/*.txt`, each compared with its checksum.
After a change of the dependencies in `pyproject.toml` run `tools/lock.sh` (needs
[uv](https://docs.astral.sh/uv/)); `tools/lock.sh --upgrade` takes the newest versions.

### Provider notes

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
setup is finished, only the machine the app runs on gets in without the setup token
from the container log (`localhost`, with Docker through the published port); a request
through a proxy or from another machine needs the token, even with `Host: localhost`.

Keep the published port bound to `127.0.0.1`. With Docker Desktop every connection
through the published port arrives from the Docker network's gateway and counts as
local – bound to all interfaces, another machine in the network would be treated
like the machine the app runs on.

### Real client addresses

The login limits, the session list (Settings → Security → Sessions) and the notice about
failed sign-ins work with the client's address. Check it there after signing in from your
phone over mobile data: the session should show your public mobile address marked
"external". If every session shows the same private address, the address is lost on the way:

* **Docker Desktop (macOS, Windows)** replaces the sender address of every connection to a
  published port with its own gateway. A reverse proxy *inside* Docker therefore never sees
  the real client. Run the proxy that accepts the outside connections natively on the host
  (or on Linux, where Docker keeps the address). If that proxy forwards to another proxy in
  a container, pass the address on with the **PROXY protocol** (HAProxy `send-proxy-v2`,
  Apache `RemoteIPProxyProtocol On`, nginx `proxy_protocol`) and let the inner proxy set
  `X-Forwarded-For` from it – never from a header the client sent (Apache `mod_remoteip`
  drops a client's own `X-Forwarded-For` when `RemoteIPProxyProtocol` is on).
* **`MA_TRUSTED_PROXIES`**: list only the address the app sees its proxy connect from (with
  Docker Desktop and Compose, for example, `192.168.65.1,172.20.0.1` – the Docker Desktop
  gateway and the Compose network's gateway). Every other sender's `X-Forwarded-For` is ignored.
* **NAT loopback**: at home, opening the app under its public name often goes out to the
  router and back in; the router then replaces your address with its own (for example
  `192.168.1.1`). The app shows such sessions as "home network". If you want to see the
  device's own address, give the public name a local answer in your home DNS (split DNS).
* **`MA_LOGIN_MAX_PER_IP`** (default 50, 5–1000): failed sign-ins from one address before it
  has to wait. Many people share one address behind a router or a mobile carrier, so it is
  higher than the limit per user name (10). A lock-out that repeats within a day lasts twice as
  long as the one before (15 min, 30 min, 1 h … up to a day). A browser that signed in as that
  user before is not kept out by these address limits.
* **`MA_ADMIN_NETWORKS`** (off by default): the security area, the user administration and
  admin settings only from these networks, for example `192.168.1.0/24,100.64.0.0/10` (home
  network and the VPN range). Everybody can still sign in and read mail from anywhere. A value
  that cannot be read locks these areas instead of opening them. From elsewhere an admin also
  cannot change the installation's AI and MCP settings and sees only the own sign-ins.
* **`MA_STATEMENT_SECONDS`** (60; PostgreSQL only): the database ends a statement of the web
  process that runs longer, so that one request cannot keep a connection and a processor for
  minutes. `0` switches the limit off. Worker and backup are not limited.

Slow clients that send a request byte by byte (Slowloris) are the proxy's job:
keep its read timeouts on – with Apache `mod_reqtimeout` (`RequestReadTimeout`,
enabled by default), with nginx `client_header_timeout` and `client_body_timeout`.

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

At level "none" the app only answers to `localhost`, `127.0.0.1` and `[::1]` –
otherwise any web page could reach it through DNS rebinding (its own name
pointed at this machine). To open it without a login under another name or IP
address, list those in `MA_ALLOWED_HOSTS` (comma-separated, e.g.
`MA_ALLOWED_HOSTS=nas.home.example,192.168.1.10`). With a login the name does not
matter.

Locked out? On the server:

```
docker compose exec web mail-analyzer-admin auth-status
docker compose exec web mail-analyzer-admin auth-reset            # new password, level "password"
docker compose exec web mail-analyzer-admin auth-reset --disable  # switch protection off
docker compose exec web mail-analyzer-admin auth-logout-all
```

With several users `auth-reset` never lowers the protection level and `--disable` is refused:
it removes the login of one user (`--user NAME`, default the first admin) and prints a one-time
link to set password and second factor up again.

Optionally, users can also sign in through a small Home Assistant app that hands over a signed
one-time token (off by default; one factor by default, so the own second factor is still asked).
Format, settings and caveats: [HOME_ASSISTANT.md](HOME_ASSISTANT.md).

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

## Write actions

Accounts are read-only by default. To enable archive/spam/move/flags for an
account set `mode: read_write` in `config.yaml`. Target folders are detected via
IMAP SPECIAL-USE (`\Archive`, `\Junk`, `\Trash`), then by common names
(`Archive`, `Archiv`, `Spam`, `Trash`, `Papierkorb` …); Gmail archives to
"All Mail". If no folder is found, the UI offers to create it on the server.
Override them with `special_folders`. `mark_read_on_open: true` marks a message as read on the
server when you open it in the app (default: off). `empty_trash: false` removes "Empty trash"
from the app, which deletes the messages there for good (default: on).

Shortcuts: `e` archive · `!` spam · `Del`/`#` trash · `v` move · `u` read/unread ·
`s` flag · `x` select · `z` undo · `j`/`k` next/previous · `/` search ·
`n` new · `r` reply · `a` reply all · `f` forward (when sending is set up).

**Folders:** right click (long press on the phone) on a folder or mailbox name to create, rename or
delete folders on the server. System folders are protected; a folder must be empty before it is
deleted, or its mails are moved to the trash first.

## Backup

The backup has two parts, both encrypted 7z archives in the backup folder:

- the **mailbox archives** save the mails, byte for byte (below);
- the **full backup of the installation** saves everything else: the database – settings, users and
  their sign-in factors, mailboxes with their passwords, contacts, tags, keys, analysis results – and
  `data/secret.key`, which decrypts the passwords stored in the app. It is off until an admin
  switches it on under Settings → Backup, because it holds the data of all users, and it has a
  password of its own. See [Full backup](#full-backup-of-the-installation).

Without the full backup the database and `data/secret.key` are in no backup.

### By hand

A database dump works at any time, also in addition to the full backup:

```bash
docker compose exec -T db pg_dump -U mailanalyzer -d mailanalyzer -Fc > mail-analyzer-db.dump
cp data/secret.key secret.key.copy
```

Restore: `docker compose exec -T db pg_restore -U mailanalyzer -d mailanalyzer --clean --if-exists < mail-analyzer-db.dump`
and put `secret.key` back into `data/`, then start the app.

A dump does not hold the database role (`ma_rls`) that keeps users apart as a second layer below the
app. On a database server where the app has never run, `pg_restore` therefore reports about 120 errors
(`role "ma_rls" does not exist`); the data is complete all the same. The app makes the role and its
rights again at its next start and logs that it did. If the database user may not create roles, the
status page shows a warning, and only the separation by the app itself is at work until the role exists.

### Mailbox archives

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
encrypted with it, and only who knows it opens them; an admin does not see it in
the app, but whoever runs the computer of the app can get it from the database and
the app key. That protects these
archives, not the full backup of the installation: if an admin switched it on,
it holds the data of all users and opens with its own password.

The status page shows the target folder, the last and next run and warnings
(service not reporting, failed run, suspicious path). **Back up now** starts a
run, **Verify backup** is a restore test: per account one random archive is
tested completely and a few messages are decrypted and compared with the
originals (SHA-256).

### Full backup of the installation

Switch it on under Settings → Backup → **Full backup of the installation**, and set its password
there: **Create password** makes one with 64 characters; store it in your password manager and
confirm it. From then on every backup run writes `_installation/YYYY-MM-DD_HHMM.7z` into the backup
folder. Kept are the newest of each of the last 7 days, 4 weeks and 3 months (adjustable).

What it holds: the whole database, `data/secret.key`, `config.yaml` and the settings from the
environment that are no secrets. What it does not hold: the originals of the mails (they are in the
mailbox archives), the Shuttle files, the country and network data.

On the status page **Verify backup** also checks the newest full backup (readable, complete,
unchanged), and **Restore test** reads it in completely as a trial, into a place of its own in the
database that is removed again.

**After a failure**

1. Install the app anew – the same or a newer version – and mount the backup folder as before.
2. Open the setup wizard, choose **Restore from a full backup**, upload the archive and enter the
   password of the full backup. Behind a reverse proxy with a size limit, open the app directly on
   the computer it runs on (`http://localhost:8080`). With a `config.yaml` in place the wizard does
   not open by itself: open `http://localhost:8080/setup?step=restore` there – possible while the
   installation is empty, from that computer only, and not with `MA_SETUP=off` or `MA_AUTH_PASSWORD`.
3. After the restore the app shows the settings of the old environment (`.env`) to set again.
   Restart once (`docker compose restart`) and sign in with the old sign-in data.
4. On the status page, **Bring originals back** puts the originals of the mails back from the
   mailbox archives. The backup folder has to lie completely on the computer: archives a cloud
   storage keeps only online are skipped and named. What the archives do not hold is then fetched
   again from the mail server by the next synchronisation.

In the setup with separate containers the backup service has write access to `data/raw` for step 4
(see `docker-compose.yml`); the rest of `data/` stays read-only for it.
