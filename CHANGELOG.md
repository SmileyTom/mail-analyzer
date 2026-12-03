# Changelog

All notable changes. Versions follow [semantic versioning](https://semver.org); container
images are published as `ghcr.io/smileytom/mail-analyzer:<version>` (and `latest`).

## Unreleased

- Several users on one installation: everyone gets their own mailboxes, mail, contacts, tags,
  searches, drafts, display, AI and MCP settings and access keys – and sees nobody else's, admins
  included. Shared database rows are filtered per user automatically; a mail that reaches two
  users is stored once. Settings → Users (admins): add users with a one-time invitation link
  (password and second factor are set by the invited person), disable, reset the login, change the
  role, delete with all data. With more than one user the login asks for the user name and needs
  password and a second factor. See "Several users" in the README.
- Admins can share an AI provider with all users (the key stays hidden) and set a daily limit per
  user for it; MCP has a switch for the installation and per-user settings.
- Backup: the mailboxes of further users go to `users/<name>/`; a user can set an own backup
  password. The first admin's archives stay where they are.
- Settings → Export & Import: tags (with their mails' Message-IDs), saved searches, contacts with
  their expectations and the display settings as one JSON file – to move to another installation
  or user. Import only adds.
- Postgres: row-level security as a second layer – the database itself refuses other users' rows
  (role `ma_rls`, migration 0015; `MA_DB_RLS=off` switches it off). The full-text search keeps
  using its index under these rules (database function `ma_fts`, migration 0016). The function itself
  only returns the calling user's mail (migration 0018).
- The database migrations (0014–0016) give all existing data to the first admin; nothing changes
  for a single user.
- Folders can be created, renamed and deleted in the app: right click (or a long press on the
  phone) on a folder or a mailbox name. Only for mailboxes with "read + tidy up"; system folders
  (inbox, sent, drafts, archive, junk, trash) are protected. Renaming takes subfolders along and keeps
  the history. Deleting needs an empty folder – or moves its mails to the trash first (Gmail: or just
  removes the label). New folders are subscribed so other mail programs show them.
- Fix: a draft deleted or sent in its own tab (e.g. on the phone) stayed in the open drafts list
  until a manual reload. Drafts and outbox lists now refresh when a draft changes in another tab
  or when you come back to them.
- Fix: deleting uploaded mails failed on Postgres when they had analysis results (foreign key).
- Security fix: the dashboard (statistics page and MCP `stats`) cached its figures without the
  user, so another user could see them for up to ten minutes. The cache is now per user.
- Security fix (Postgres): after a streamed query (e.g. the dashboard) the row-level security
  layer could keep the previous user's setting on that database connection. The per-user filter
  of the app still applied; the database layer now switches reliably.
- Security fix: a stored mailbox password or AI key is only used for the server it was entered
  for. If server, port, encryption or user name change, the password (or key) has to be typed
  again – a stolen session can no longer send it to another host. Unencrypted IMAP can no longer
  be chosen in the form.
- Security fix: when the same mail sat in mailboxes of two users, the history of one could show the
  other's mailbox and folder names ("moved to …"). The sync now only compares mailboxes of the same
  user.
- Security fix: uploads and "deleted on the server" are now per user (migration 0017). Before, a
  user who uploaded a mail another user already had saw that user's file name, and one user's
  mailbox decided what another saw as deleted. Uploading a mail that another user has from a
  mailbox now shows it under "Uploaded" and "Delete all uploads" removes it (for this user only).
- Security: users without admin rights can only connect to public addresses (own mail servers on
  mail ports, AI providers) – no probing of the internal network through the connection test.
  Admins are not limited; `MA_ALLOW_PRIVATE_HOSTS=1` lifts the limit for everybody. AI requests no
  longer follow redirects.
- Security: login hardening. Wrong second factors are limited per login attempt (5, then the
  password again) and per user (10 in 15 minutes); wrong passwords for a user name lead to a growing
  wait (up to 30 seconds) instead of a 15-minute lock that anyone knowing the name could trigger;
  failed logins in the app wait one second like the browser login does.
- Security: changing the password asks for the current one and ends the user's other logins.
- Security: a link or image on another website can no longer create drafts (`/compose` asks first)
  or force the update check.
- Fix: remote content referenced in a mail's `<style>` block (background images, fonts) is now counted,
  so "load remote content" is offered; `@import` is removed.
- Security: mail servers of users without admin rights are checked again right before every
  connection (sync, actions, sending), not only when saved, and the connection goes to the checked
  address – a name changed to point inside afterwards, or a second DNS answer, no longer reaches
  internal hosts. The same for AI providers (except a custom address with the Anthropic SDK, which
  is still checked before each request).
- Security: CSS escapes (`@\69mport`, `u\72l(`) and `image-set()` in a mail's `<style>` no longer hide
  remote content from the count, and an escaped `@import` is removed too.
- Invitation links no longer appear in the access log (`/welcome/***`).
- Mails above `max_message_mb` are marked as "headers only" (migration 0019): the view says so, DKIM,
  ARC and DMARC report "not checkable" instead of a false "fail", the contact check skips them and
  the backup manifest marks them (`headers_only=yes`). The stored copy no longer depends on the
  limit, so a moved mail is still recognised after the limit changed.
- Uploads: a zip is read member by member from the upload's temporary file instead of being unpacked
  into memory as a whole; members larger than the upload limit are skipped with a message.
- Docker Compose: a memory limit per container (`MA_MEM_LIMIT`, 1.5 GB; 2 GB in the quick start), so
  a container that runs out of memory restarts on its own instead of the database being hit.
- Fix: "Uploaded: <file>" in the mail view and the upload count under "About" follow the user's
  own uploads – a mail another user receives by IMAP no longer hides or shows someone else's
  upload.
- Fix: wrong MCP access keys no longer count towards the login lock – an AI client with an old key
  could lock the browser login out for 15 minutes. Revoked or expired keys are reported as such
  and not counted as guessing.
- The wait after a failed login no longer holds a server thread, so many failed attempts at once
  cannot slow down the rest of the app.
- Security: `X-Forwarded-For` / `X-Forwarded-Proto` only count when the request comes from a
  trusted proxy – by default loopback and private networks (`MA_TRUSTED_PROXIES`, replaces
  `MA_FORWARDED_ALLOW_IPS`). A forged header no longer gets around the login limits.
- Security: until the setup is finished, "opened on this machine" also checks the connection's
  address and that no proxy is in between – the `Host` header alone could be forged.
- Security: a successful login only clears the user's own failed attempts; failures from the same
  address against other accounts stay counted. When the counter table is full, the counters with
  the fewest failures make room first.
- Limits against running out of memory: requests with a too large body get "413" before they are
  read (uploads and attachments keep their own limits); at most two uploads are unpacked at the same
  time; mails above `max_message_mb` (mailbox setting, default 200 MB) are kept with their headers
  and a note only.
- Fix: the send limit "per hour in total" only counted the current user's mail; it now counts all.
  On Postgres parallel sends can no longer both slip under a limit.
- Fix: attachments with characters such as € or emoji in the file name could not be downloaded.
- Fix: a mail with a very deeply nested MIME structure (a trick to make it unreadable) gave an
  error page. It is now shown as text and the analysis warns about the structure.
- Fix: importing a damaged export file could break every page of that user; display settings and
  tag colours are now checked on import.
- Fix: `%` and `_` in a search (e.g. `from:a_b`) matched any character; they are now searched as typed.
- Tests: SQLite now checks foreign keys like Postgres; CI also runs the tests against Postgres.

## 1.2.1 – 2026-12-02

- MCP: a new setting lets AI programs add and remove tags (off by default). Tags are local labels;
  nothing changes on the mail server; every change is logged. The message list picks up tag changes
  made elsewhere within about 20 seconds.
- Fix: the AI features failed with newer OpenAI models ("Unsupported parameter: 'max_tokens'",
  "Function tools with reasoning_effort are not supported … use /v1/responses"). The OpenAI
  provider now uses the Responses API; other compatible servers keep chat completions and switch
  to `max_completion_tokens` automatically when they ask for it.

## 1.2.0 – 2026-12-02

- AI reply help in the editor: suggest a reply (short, friendly, formal), shorten, proofread,
  translate – shown as a suggestion to take over or discard.
- AI second opinion in the reading pane (on request): an assessment of language and content next to
  the rule-based checks; it can only make the traffic light more cautious, never greener.
- AI providers: optional pseudonymisation of addresses (local parts) and a daily request limit
  with usage per day (Settings → AI & MCP).
- "Ask your mail": an optional AI assistant (✦ Ask in the top bar) that answers questions about the
  archive with the read-only tools and lists the messages it refers to. Providers: Anthropic
  (Claude), OpenAI, Google Gemini, Mistral, local models (Ollama, LM Studio) and any other
  OpenAI-compatible endpoint – set up under Settings → AI & MCP with a connection test; keys are
  stored encrypted; per provider a level for what the assistant may see; requests only when you
  ask. With Claude, a declined request is retried on a suitable model (server-side fallback).
- BIMI brand logos in the reading pane and the message list – only for confirmed (DMARC pass,
  checked in time), green messages. Default: only with a verified mark certificate (VMC/CMC) from
  an approved BIMI authority; the logo comes from the certificate. Fetched by the app once per
  sender domain (default selector only, so no tracking), HTTPS to public addresses only, SVG
  rebuilt from an allowlist. Settings → Display; the BIMI section of the analysis shows the logo
  and the certificate check.
- AI access via the Model Context Protocol (MCP), read-only: AI programs such as Claude Desktop or
  Claude Code can search and analyse the archive (search, message details, conversation,
  statistics, domain report, mailboxes, contacts). Off by default; Settings → AI & MCP sets what
  the AI may see (metadata only up to complete messages with headers), manages access keys and
  shows a log of every call. Connect over HTTP (`/mcp`, access key) or stdio
  (`mail-analyzer mcp`).

## 1.1.0 – 2026-12-01

- Sending works with every provider; own servers get SMTP host, port and encryption in the
  mailbox form. Gmail keeps its own copy in "Sent", the app adds none.
- Setup wizard: password + passkey as protection, and a way back from the one-time code or
  passkey step; finished steps are links. `mail-analyzer-admin auth-reset` also removes
  unfinished one-time code setups.
- Mailbox form explains the access options.
- Tags update the message list and the sidebar right away.
- The message list updates itself: new mail, moves and read status from other devices show up
  within about 20 seconds, without reloading; the open message and the selection stay.
- Conversations show the time next to the date.
- About and Security open inside the settings navigation.
- Update check: a failed check is retried after an hour; "no release yet" is not shown as an error.
- Mailbox colours: a thin coloured stripe per mailbox in the message list and a dot in the sidebar.
  Pick the colour on the mailbox card (Settings → Mailboxes), spread colours automatically or
  remove them all (Settings → Display); `color:` in config.yaml sets a default. No colour by default.
- Tag colours can be changed: click the dot next to a tag in the sidebar, or use the tag list in
  Settings → Display (rename, colour, delete). Without a choice the automatic colour stays.
- The flag star sits left of the time and can be clicked in the list to flag or unflag a message
  (mailboxes with "read + tidy up"); it shows faintly on hover.
- Address book: "+ Add to contacts" in the reading pane, an address book page (several addresses
  per contact, labels, notes) and vCard import/export. For each address the app learns how its
  mail is authenticated (DMARC, aligned DKIM domain) – or you choose "DMARC must pass". A message
  that claims to be a contact but is no longer confirmed turns red; another DKIM signer with
  DMARC still passing is yellow. Late-checked and uploaded messages are never compared.
- Contacts are marked with 👤 in the list; new search filters `is:contact`, `contact:<name>`,
  `contact:mismatch`; a "Contacts" view below "All inboxes" (inboxes, or archived mail too).
- External content (images) of contacts authenticated as usual loads right away – setting
  "Always load external content from confirmed contacts" under Settings → Display, on by default.
- Address book: the message count of each address links to its mail.
- Writing: contacts come first in the address suggestions, and 👤 next to To/Cc/Bcc opens the
  address book.
- System folders (inbox, drafts, sent, archive, junk, trash) have icons and a fixed order at the
  top of each mailbox, also in the "Move to" dialog.
- Fix: actions on Gmail messages (archive, read, flag, …) were always refused with "message on the
  server does not match": Gmail re-folds header lines when asked for the header only. The safety
  check now ignores line folding and spacing, but still stops on any other difference.
- Fix: tag colours stay after the list or sidebar updates itself.
- Fix: an empty `accounts:` (all accounts commented out after moving them into the app) no longer stops
  the app from starting.

## 1.0.0 – 2026-11-30

First public release.

### Install and setup
- Ready-made image for amd64 and arm64 (Apple Silicon, Raspberry Pi 4/5) on GHCR; quick start
  with one `compose.yaml` (app + PostgreSQL, database password generated on first start).
- `mail-analyzer serve`: web UI and background services in one process
  (`--role web|worker|backup` for split setups).
- Setup wizard: use (analysis only / read mailboxes / mail client), login (password,
  one-time code, recovery codes), mailboxes with provider detection and connection test,
  encrypted backup, display. Setup token for access not via localhost.
- Mailboxes, features and backup managed in the app; passwords encrypted (AES-256-GCM);
  changes apply without restart. `config.yaml` remains supported ("managed by file").

### Analysis
- Upload `.eml`, `.mbox`, `.zip`, pasted source; mails forwarded as attachment are extracted
  byte for byte. Start page as a drop area when no mailbox is connected.
- Independent DKIM, ARC, SPF (trust boundary), DMARC, BIMI checks; route view with
  anomalies; phishing/malware indicators; compare two messages; statistics per sender domain.
- Analysis report per message (HTML, printable as PDF; without the message body).
- Statistics dashboard: traffic light per month, most common tricks, impersonated companies,
  DMARC/DKIM/SPF over time, DMARC policy of senders, DKIM key strength, TLS in transit,
  arrival heatmap, delivery time, top senders and newsletter share, storage per mailbox.

### For non-experts
- Simple view: traffic light, real sender address, detection of display names pretending to
  be well-known companies, plain-language reasons, link check page before opening, warnings
  for dangerous attachments, known senders and look-alikes. Every part configurable.

### Mail client
- Read-only IMAP sync with history (moves, deletions), immutable archive, full-text search
  with filters, tags, saved searches, conversations.
- Mailbox actions (archive, junk, trash, move, flags) with undo.
- Writing and sending (providers tested so far): drafts, undo send, outbox, pre-send warnings, limits.
- Login with password, TOTP and passkeys; re-authentication for sensitive actions.

### Operations
- Encrypted 7z backup (AES-256, readable without the app) with restore test.
- About page with diagnostics export (no passwords, addresses removed) and an optional,
  off-by-default update check.
- German and English UI.
