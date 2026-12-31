# Features in detail

* **Non-intrusive sync** – folders are opened with `EXAMINE`, messages
  fetched with `BODY.PEEK[]`; syncing never changes a flag (not even `\Seen`).
  Changes happen only through actions you trigger.
* **Immutable archive** – every message is stored byte-for-byte as `.eml`
  (content-addressed by SHA-256). Raw bytes are never modified, so DKIM can be
  checked again later – as long as the sender still publishes the key.
* **History** – every message keeps a timeline: discovered, moved between
  folders, removed from a folder, deleted on the server, restored. Messages
  deleted on the server stay readable in the archive.
* **Analysis view** – headers in original order (auth headers highlighted),
  decoded vs. raw values, MIME structure, raw source, attachment download.
* **Safe rendering** – HTML is sanitised (nh3), shown in a sandboxed iframe with
  a CSP that blocks scripts and all remote content (tracking pixels) unless you
  click "load remote content".
- **Preview of attachments** – pictures and PDF files next to the download, opened by a click or, for
  confirmed contacts, right away (setting). PDF files are drawn as pictures by a bundled PDF.js in an
  isolated frame without network; none for red messages or suspicious attachments.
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
  "Contacts" view shows only mail from your contacts. The address book lists
  contacts by initial letter, with a bar to jump to a letter, and narrows the
  list while you type. The page of a contact saves every change at once, with
  undo for removed entries. Contacts of the same domain can be merged into one
  (preview first, undo afterwards); no address gets tags it did not have.
* **Telephone numbers, postal addresses and more in the address book** –
  several telephone numbers and postal addresses per contact, given and family
  name, organisation, birthday and web pages. A contact needs no e-mail address.
  The list finds contacts by number, town or organisation and sorts by given or
  family name. The expected authentication stays a matter of the e-mail
  addresses; AI clients do not get the new fields.
* **Import and export of contacts** – vCard (2.1, 3.0, 4.0) and CSV files from
  address book programs, mail services and phones, with a preview before anything
  is saved, undo for a whole import, photos (drawn anew, small), possible
  duplicates to merge and a full vCard export.
* **Trash and backup for the address book** – deleted contacts wait 30 days and
  come back as they were; the encrypted backup also saves every user's address
  book with dated archives.
* **The address book on your devices** – phones and tablets exchange contacts
  with the app directly (CardDAV), with a password per device. Off by default;
  while it is off, or without HTTPS, its addresses do not exist. You choose which
  contacts go to the devices: per contact, for a selection, and for new ones.
* **Birthdays** – list of the next ones, optional hint and notification, and a
  calendar to subscribe to (iCalendar) with the age in the title.
* **Sharing contacts between users** – after agreeing once, users share single
  contacts or their whole address book with each other, for reading or for
  editing; notes stay private.
* **Unsubscribe from newsletters** – only for confirmed senders you know, always
  after a question that shows where the request goes: one click (RFC 8058, only with
  a DKIM signature over the header fields; HTTPS to public addresses, no redirects),
  a prepared message, or the web page. An overview lists all newsletters and
  whether messages keep coming.
* **Tags from the address book** – tags on a contact, one of its domains or a
  single address are added to new mail from there, but only if it is authenticated
  as usual: a forged message does not get them. A whole domain can be entered; new
  addresses from it join the address book by themselves after a confirmed message
  (can be switched off, at most 250 per domain) and wait there for review. Until
  then they have none of the privileges of contacts.
* **Compare** – select two messages and compare headers (only differences by
  default), header order, DKIM signatures, route and MIME structure side by side.
* **Statistics** – a dashboard: traffic light per month, most common tricks,
  impersonated companies, DMARC/DKIM/SPF over time, DMARC policy of your senders,
  DKIM key strength, TLS in transit, when mail arrives (weekday × hour), delivery
  time, top senders and newsletter share, storage per mailbox; below it the
  per-domain table (pass rates, third-party DKIM signers). Filter by period and
  account; every bar links to the matching messages.
* **End-to-end encryption (OpenPGP, S/MIME)** – reading: every message is checked for
  signatures and encryption (method, recipients' key IDs, integrity protection, protected headers
  per RFC 9788, Autocrypt and attached keys, EFAIL-style mixed parts refused); with encryption
  switched on, mail to you is decrypted only when you open it, only for you, and nothing of it is
  stored unless the admin keeps it searchable. Sending: a key per sender address is created
  automatically; mail is encrypted and signed when a key is known for every recipient (other app
  users, Autocrypt, attached keys, Web Key Directory; keys from keys.openpgp.org – optional – once
  confirmed), subject included. Fingerprints are compared in groups of four or as a QR code; a changed key stops
  automatic encryption until it is confirmed again. Keys are "compatible" (v4, readable by
  Thunderbird and GnuPG 2.2/2.4) unless the expert chooses v4 with SEIPDv2 or post-quantum v6.
  Private keys are kept encrypted – with the app's key, or in strict mode only with the user's
  password, passkey or emergency code – and can be exported with a passphrase. S/MIME
  certificates (`.p12`) can be imported for signing and decrypting.
* **Transport security** – TLS per hop in the Received chain, and for the sender domain and the
  domains of your mailboxes: MTA-STS (mode, MX match), DANE (TLSA with DNSSEC), TLS-RPT; looked up
  in the background and cached. Does not affect the traffic light.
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
  another client is never confused with a different one. Messages are
  deleted for good only by “Empty trash” (after a question; can be switched off per
  mailbox); the app keeps its copies and can put a deleted message back into the
  mailbox.
* **Local organisation** – tags with colours (never written to the server), a
  colour per mailbox that marks its messages in the combined inbox, saved searches,
  UI settings (layout, theme, density, visible tabs) editable in the app; account
  groups in the sidebar can be collapsed (Alt-click: all), sidebar and message list
  are resizable by dragging the column border (double-click resets). Mailbox
  colours are off by default:

  <img src="screenshots/list-plain.png" width="49%" alt="Combined inbox without mailbox colours"> <img src="screenshots/list-colours.png" width="49%" alt="The same inbox with a colour per mailbox">

* **Settings** – every area follows one layout: grouped rows with a short
  explanation, switches that save at once, options that depend on another one are
  greyed out while it is off, dangerous actions in a separate danger zone.
* **Languages** – German and English interface (Settings → Language). Texts
  generated by the analysis (findings, check details, route notes) follow the
  interface language.
* **Multi-selection** – Cmd-click toggles, Shift-click selects a
  range, Shift+↑/↓ extends, Cmd+A selects the page, Esc clears. With the mouse: a
  wide strip left of each message selects it, dragging along the strip selects
  several, and while something is selected a click on a row selects instead of
  opening; "All on the page" in the action bar. On phones a long press starts the
  selection.
* **Built-in help** – `?` opens it from anywhere: pages for every part of the app and
  plain-language explanations of SPF, DKIM, DMARC, ARC, BIMI, TLS, the mail route and
  typical phishing tricks, with small diagrams, screenshots, a search across all pages
  and a list of all shortcuts. German and English.
* **Explanations on hover** – technical terms in the analysis, the traffic-light
  reasons and the statistics explain themselves on hover, focus or tap: a short text,
  a small diagram, what the shown result means and a link to the matching help page.
  On by default in the simple view, off in the expert view; both, and the dotted
  underline, can be switched in Settings → Appearance. Pages without explanations load
  no extra script.
* **Themes** – colour themes from the logo's colours (rainbow, red, orange, yellow,
  green, blue, violet, trans, progress) and calm ones (graphite, high contrast), each
  light and dark; a pale mode for quieter colours; larger text. With an AI set up, a
  theme can be made from a description – only checked colours with enough contrast
  are kept, at most five own themes. The traffic-light colours never change.

  <img src="screenshots/themes.png" alt="The same message in four themes">

* **Simple view for non-experts** – a traffic light per message (red "probably
  fraud", yellow "caution", green "looks fine"), the sender address behind the name next to
  the display name ("the sender name names MusterPay – but the address belongs to
  musterpay-service.example"), reasons in plain language, links that first show where they
  really lead, dangerous attachments behind a warning, known senders marked and look-alikes of
  them flagged. Each part can be switched off; "Simple" above the message list
  switches views, the traffic light can also be shown in the expert view. Admins extend the
  built-in brand lists in the app (more domains, own brands, system addresses of mail
  providers, domains exempt from the check) – for all users, at once.
* **Writing and sending (opt-in)** – new mail, reply, reply all, forward
  (inline, with attachments, or *as attachment*: the original bytes unchanged as
  `message/rfc822`, ideal for reporting spam and phishing). Plain text or formatted (bold,
  lists, quotes, links – per user, switchable per message; sent with a plain-text version,
  cleaned on the server, quotes without images or styles), local drafts with
  autosave, "undo send" period, outbox with retries; the app stores the copy in
  the server's Sent folder and sets `\Answered`/`$Forwarded` on the original.
  Pre-send warnings for look-alike recipient domains, a diverging Reply-To,
  originals that failed DMARC and forgotten attachments; configurable sending
  limits. A "test mail" button sends to yourself so you can check DKIM/SPF/DMARC
  of your own outgoing mail. Works with every provider – presets bring the SMTP
  settings along, own servers need SMTP host and port.
* **Notifications** – each user chooses for which new mail the app speaks up: from whom (address
  book, also everybody they wrote to, or everyone) *and* with which traffic light; both must match,
  so a forged mail with a contact's address stays silent while red is off (the default). Only mail
  new in the inbox and unread, bundled when several arrive, with quiet hours and three levels of
  detail. Unusual sign-ins and changes to the own account (password, passkey, second factor, access
  key, a new device) reach the user concerned – the admin decides which, the user cannot switch them
  off, and a device registered during the sign-in in question never gets them. Channels: web push in
  the browser (text encrypted to the device after RFC 8291, the app is installable to the home
  screen) and a Home Assistant webhook per user that only an admin sets.
* **Login** – protection levels from "none" to password + one-time code (TOTP) +
  passkey (WebAuthn, Touch ID / Face ID / security keys) or passkey only, recovery
  codes, session list; configurable idle timeout and re-authentication before
  sending, mailbox actions or settings.

<img src="screenshots/settings.png" alt="Settings → Appearance: grouped rows with a short explanation, switches that save at once">

## Search syntax

Free text searches subject, sender, recipients and body. Filters:
`from:` `to:` `subject:` `dkim:` `spf:` `dmarc:` `arc:` (pass, fail, none, softfail,
temperror, permerror …), `d:<dkim domain>`, `has:attachment`, `is:deleted`,
`is:upload`, `is:unread`, `is:flagged`, `risk:high|warn|ok` (`is:suspicious` =
`risk:high`), `tag:<name>`, `is:contact`, `contact:<name>`, `contact:mismatch`, `list:<List-Id>`, `account:<id>`, `after:YYYY-MM-DD`, `before:YYYY-MM-DD`. Prefix a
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
