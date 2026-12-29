# Security

mail-analyzer processes untrusted and possibly malicious e-mail and, depending on the setup,
holds credentials for your mailboxes. Please read this before exposing it beyond your own
computer.

## Reporting a vulnerability

Please **do not open a public issue**. Use GitHub's private reporting instead:
*Security → Report a vulnerability* on <https://github.com/SmileyTom/mail-analyzer>.
Include the version (*Settings → About*), steps to reproduce and, if possible, a sample
message (remove personal data). You will get an answer as soon as possible; fixes are
released as a new version and mentioned in the CHANGELOG.

## Threat model

**Protected against**

* *Malicious message content*: HTML is sanitised (nh3), rendered in a sandboxed iframe
  without scripts, with a CSP that blocks scripts and – unless the user allows it – any
  remote content (tracking pixels). Links are inert in the expert view and go through a check
  page in the simple view.
* *Malicious attachments*: executed or opened never. A preview exists only for pictures (PNG, JPEG,
  GIF, WebP – recognised by their first bytes, never SVG, with limits for file size and pixels) and
  PDF files, not for red messages or suspicious attachments; everything else is a download. PDF
  files are read in the browser, not on the server, by a bundled PDF.js in a sandboxed iframe
  without an origin (`allow-scripts` only): no cookies, no access to the app, a CSP without any
  network access and without `eval`. Pages are drawn as pictures – links, scripts and forms in the
  file do nothing. By default previews open by themselves for confirmed contacts (can be switched off).
* *Other people on the network / other websites*: the quick start publishes the port on
  `127.0.0.1` only. CSRF protection via `Sec-Fetch-Site`/Origin, `SameSite=Lax` session
  cookies, strict CSP and `X-Frame-Options`. A fresh, not yet set-up instance only accepts
  requests via `localhost` or with the setup token from the log – this also blocks DNS
  rebinding.
* *Account takeover of the app*: optional login with password (scrypt), TOTP and passkeys
  (WebAuthn), recovery codes, rate limiting, configurable idle timeout and re-authentication
  for sending, settings, security and mailbox actions.
* *Leaked database dumps*: mailbox and backup passwords set up in the app are encrypted
  (AES-256-GCM) with a key outside the database (`data/secret.key` or `MA_SECRET_KEY`).
* *Several users on one installation*: every database query of the app is limited to the
  current user's rows; on Postgres row-level security policies enforce the same in the
  database (a forgotten filter or raw SQL cannot reach other users' rows). Users without
  admin rights can only connect to public addresses (own mail servers, AI providers), and
  stored passwords and keys only go to the server they were entered for.
* *Accidental changes to mailboxes*: accounts are read-only unless explicitly switched to
  read-write; actions re-verify the message on the server before touching it. Messages are
  deleted permanently only by “Empty trash” after a question that names the mailbox and the number,
  only those the app holds a complete copy of, and it can be switched off per mailbox.

**Not protected against**

* Someone with access to the **host or the Docker volumes** (database *and* `secret.key`):
  they can read all mail and decrypt stored passwords. Use full-disk encryption and protect
  your user account.
* A compromised browser or operating system on the client.
* **SQL injection** – row-level security is a second layer against mistakes in the app's own
  filtering, not against an attacker who can run arbitrary SQL: requests switch to the
  restricted role with `SET ROLE`, which such SQL could undo. (The app builds its queries with
  SQLAlchemy and bound parameters.)
* Content you choose to open: "open anyway" on a link or a downloaded attachment leaves the
  app's protection.

## Recommendations

* Keep the default `127.0.0.1` binding. For access from other devices use a VPN (e.g.
  WireGuard, Tailscale) or a reverse proxy with TLS – **never expose the app directly to the
  internet**, and set up the login (password + one-time code or passkey) first.
* Behind a reverse proxy on another machine, set `MA_TRUSTED_PROXIES` to that proxy's
  address; the default trusts every private network, so another device in the LAN that
  reaches the port directly could pass a forged client address to the login limits.
* Make sure the app sees real client addresses (sign in over mobile data and look at
  Settings → Security → Sessions). Docker Desktop hides them behind its gateway; run the
  outside-facing proxy natively and pass the address on with the PROXY protocol – see
  [Real client addresses](docs/SETUP.md#real-client-addresses).
* Optionally keep the security area and the administration to your own networks with
  `MA_ADMIN_NETWORKS` (for example home network and Tailscale). After each sign-in the app
  tells you about failed attempts since your last visit and marks sessions from a new address
  or device.
* Use app passwords where providers offer them (Gmail, iCloud) and read-only mode unless you
  need actions or sending.
* Back up `data/secret.key` together with the database; keep the backup password in a
  password manager.
* Update regularly: `docker compose pull && docker compose up -d`.
* Outside connections: your mail servers and DNS (for the analysis); by default also HTTPS
  requests to sender domains for their MTA-STS policy and BIMI logo (Settings → Features and
  → Display), and for the sign-in protection a monthly download of the free country and
  network databases (download.db-ip.com) and a daily one of the public list of Tor exits
  (check.torproject.org; Settings → Security). When you unsubscribe from a newsletter with one click, the app sends one HTTPS
  request to the address in the message: only after your confirmation, only if a valid DKIM
  signature covers it, only to public addresses, without following redirects. Off by default: the update check (GitHub API), the WKD keys of senders, and –
  while writing, for recipients without a key – keys.openpgp.org (the recipient's address is
  sent there).

## How it is tested

* Automated tests run against SQLite and against Postgres with row-level security switched on,
  so a missing tenant check fails a test instead of showing another user's mail.
* The app goes through repeated security reviews. The latest ones ran end to end against
  isolated, running instances: hostile mail (forged authentication results, look-alike
  domains, malformed MIME and HTML), several users with different roles, a real mail server in
  the test setup, and backup and restore.
* Problems found are fixed before the next release; the fixes are listed in the
  [changelog](CHANGELOG.md).

## Supported versions

Security fixes are made for the latest release.
