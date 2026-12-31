<p align="center">
  <img src="src/mailanalyzer/web/static/icon-192.png" width="88" alt="">
</p>

<h1 align="center">mail-analyzer</h1>

<p align="center">
  <b>Understand your e-mail instead of guessing.</b><br>
  Who really sent it, is it genuine, where do its links lead – a traffic light for everyone,<br>
  every technical detail for those who want to look under the hood. Self-hosted.
</p>

<p align="center">
  <a href="https://github.com/SmileyTom/mail-analyzer/releases/latest"><img src="https://img.shields.io/github/v/release/SmileyTom/mail-analyzer?label=release" alt="Latest release"></a>
  <a href="https://github.com/SmileyTom/mail-analyzer/actions/workflows/ci.yml"><img src="https://github.com/SmileyTom/mail-analyzer/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/SmileyTom/mail-analyzer/pkgs/container/mail-analyzer"><img src="https://img.shields.io/badge/image-ghcr.io-blue" alt="Container image"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/SmileyTom/mail-analyzer" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#what-it-does">What it does</a> ·
  <a href="docs/FEATURES.md">All features</a> ·
  <a href="docs/SETUP.md">Setup</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center">
  <img src="docs/video/promo.webp" width="100%" alt="Short animation: a suspicious mail arrives, the traffic light turns red and names the reasons, the real sender address and where the link leads; the app's own check of DKIM, SPF and DMARC; the same view in several colour themes; started with docker compose up -d">
</p>
**The full tour with sound** (1¼ min) – also [in German](docs/ANLEITUNG.md):

https://github.com/user-attachments/assets/a51382f3-1ff2-415d-a997-48637d87ed30

mail-analyzer works alongside your usual mail apps: it reads your mailboxes without changing
anything, keeps every message byte for byte, checks it independently and explains the result. A
full mail client when you want it – tidy up, write, send – a careful observer when you don't.

## Quick start

Needs Docker (Docker Desktop on macOS/Windows, Docker Engine or Podman on Linux). Images for
Intel/AMD and ARM (Apple Silicon, Raspberry Pi 4/5 with a 64-bit OS).

```bash
mkdir mail-analyzer && cd mail-analyzer
curl -fsSLO https://raw.githubusercontent.com/SmileyTom/mail-analyzer/main/deploy/quickstart/compose.yaml
docker compose up -d
```

Open <http://localhost:8080>. A **setup wizard** asks what the app is for (only analysing uploads,
reading mailboxes, or a full mail client), sets up the login, connects your mailboxes (provider
detected from the address, connection test) and the encrypted backup.

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/setup-welcome.png" alt="Setup wizard, first step: what the app does and the choice of language"></td>
    <td width="50%"><img src="docs/screenshots/setup-profile.png" alt="Setup wizard: choose between analysis only, reading mailboxes and a full mail client"></td>
  </tr>
  <tr>
    <td colspan="2"><sub>The setup wizard – everything it sets up can be changed later under Settings.</sub></td>
  </tr>
</table>

* Update: `docker compose pull && docker compose up -d` – check the [changelog](CHANGELOG.md)
  first; some releases ask for a database backup before updating ([how](docs/SETUP.md#backup)).
* Other port: `MA_PORT=8081 docker compose up -d` · remove including all data: `docker compose down -v`

The app is only reachable from this computer. Opened from another address before the setup is
finished, it asks for the token printed in the container log (`docker compose logs app`). Set up
the login under **Settings → Security** before opening it to other devices. Building from source,
reverse proxy, configuration by file: [docs/SETUP.md](docs/SETUP.md).

## What it does

### 🚦 Spot fraud at a glance

A traffic light per message – red *probably fraud*, yellow *caution*, green *looks fine* – with
the reasons in plain language. The real sender next to the display name ("pretends to be MusterPay –
but comes from musterpay-service.example"), links that first show where they really lead, dangerous
attachments behind a warning, known senders marked and look-alikes of them flagged.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/mail-simple-dark.png">
  <img src="docs/screenshots/mail-simple-light.png" alt="Simple view: a phishing message with the red traffic light, the real sender address and the reasons in plain language">
</picture>

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/mail-indicators.png" alt="Indicators of a phishing message: the link shows www.musterpay.example.com but leads elsewhere, replies go to a freemail address"></td>
    <td width="50%"><img src="docs/screenshots/contacts.png" alt="Address book: for each contact the app remembers how its mail is normally authenticated"></td>
  </tr>
  <tr>
    <td><sub>Indicators: derived from the message only – no link is ever opened.</sub></td>
    <td><sub>Contacts remember how their mail is normally authenticated; a fake turns red.</sub></td>
  </tr>
</table>

### 🔬 Look under the hood

The provider's `Authentication-Results` side by side with an **independent re-verification** of
DKIM (key size, signed and over-signed headers, DNS key snapshot), SPF, DMARC and ARC. The
Received chain as a timeline, headers in their original order, MIME structure, raw source and a
self-contained report for tickets. Two messages can be compared side by side.

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/mail-expert-dark.png" alt="Expert view in dark mode: provider result and own re-verification of DKIM, SPF, DMARC and ARC"></td>
    <td width="50%"><img src="docs/screenshots/compare.png" alt="Comparison of a genuine and a fake parcel notification: authentication and headers side by side"></td>
  </tr>
</table>

### 📊 Statistics

Traffic light per month, the most common tricks, impersonated companies, DMARC/DKIM/SPF over
time, the DMARC policy of your senders, DKIM key strength, encryption in transit, when mail
arrives and how long it takes. Every bar links to the matching messages.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/statistics-dark.png">
  <img src="docs/screenshots/statistics-light.png" alt="Statistics dashboard: traffic light per month, most common tricks, impersonated companies, authentication over time, protection level of senders, DKIM keys, encryption in transit">
</picture>

### ✦ AI – optional, and only when you ask

**Ask your mail** answers questions about your archive – "Which messages last week pretended to
be my bank?" – and lists the messages it found. **A second opinion** looks at the language of a
message; it can only make the traffic light more cautious, never greener. **Writing help**
suggests, shortens, proofreads and translates replies. Works with cloud providers and with local
models (Ollama, LM Studio), where nothing leaves your computer. You choose what the AI may see,
addresses can be pseudonymised, and AI programs can read the archive through **MCP** – read-only, unless you
allow it to set tags.
Details: [docs/AI.md](docs/AI.md).

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/assistant.png" alt="Ask your mail: a question about impersonating messages, the answer and the two messages it refers to"></td>
    <td width="50%"><img src="docs/screenshots/mail-ai-opinion.png" alt="AI second opinion on a parcel scam, shown separately above the message"></td>
  </tr>
</table>

### 👥 Several users, kept apart

One installation, several people: everyone has their own mailboxes, contacts,
tags, searches and settings – and sees nobody else's mail, admins included. Users are invited with
a one-time link and set up their own password and second factor. On Postgres, row-level security
makes the database itself refuse other users' rows. Details: [docs/USERS.md](docs/USERS.md).

<img src="docs/screenshots/users.png" alt="Settings → Users: users with role, status, last login, mailboxes, messages and storage; adding a user creates an invitation link">

### ✉️ A mail client when you want it

Opt-in per mailbox: archive, junk, move, trash, flags – with keyboard shortcuts, undo and a check
that the server copy is still the same message. Folders can be created, renamed and deleted in the
app. Writing and sending – plain text or formatted – with drafts, "undo send", an outbox and
warnings before sending (look-alike recipient domains, a diverging Reply-To, forgotten
attachments). Forward *as attachment* keeps the original bytes – ideal for reporting phishing.
Tags and – if you like – a colour per mailbox keep the inbox of several mailboxes readable.

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/list-plain.png" alt="Combined inbox of two mailboxes without mailbox colours; tags under the messages"></td>
    <td width="50%"><img src="docs/screenshots/list-colours.png" alt="The same inbox with a colour per mailbox: a coloured edge on each message and a dot next to the mailbox name"></td>
  </tr>
  <tr>
    <td><sub>Without mailbox colours (the default) …</sub></td>
    <td><sub>… and with a colour per mailbox, set under Settings → Mailboxes.</sub></td>
  </tr>
</table>

<img src="docs/screenshots/compose.png" alt="Writing a formatted reply: toolbar for bold, italic, lists, quotes and links, the original quoted below">

<table>
  <tr>
    <td width="50%" align="center"><img src="docs/screenshots/phone-list.png" width="280" alt="Message list on a phone with traffic lights"></td>
    <td width="50%" align="center"><img src="docs/screenshots/phone-message.png" width="280" alt="Phishing message on a phone with the red traffic light"></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><sub>Works on the phone, too – add it to the home screen.</sub></td>
  </tr>
</table>

### 🔐 Encrypted mail – OpenPGP and S/MIME

Optional; the admin switches it on. Every user gets a key for each sender address without doing
anything. Mail to other users of the app and to everyone whose key is known – from Autocrypt, a
key attached to a mail or the Web Key Directory of the domain – is encrypted and signed
automatically, the subject included; keys found at keys.openpgp.org (if allowed) count once you
confirmed them. Encrypted mail to you is decrypted when you open it, only for you, and nothing of
it is stored unless the admin keeps it searchable. Fingerprints can be compared in groups of
four or as a QR code; if a confirmed key changes, the app warns and stops encrypting
automatically. New keys work with Thunderbird and GnuPG; private keys stay encrypted on the server
(in strict mode only your password, passkey or emergency code opens them) and can be exported for
another mail program. Tested with Thunderbird and Proton Mail. For every message the app also
shows TLS per hop and the transport security (MTA-STS, DANE, TLS-RPT) of the sender's domain.

<table>
  <tr>
    <td width="50%"><img src="src/mailanalyzer/help/shots/mail-encrypted.en.webp" alt="An encrypted message after opening: a lock next to the subject, a green line saying it was decrypted only for you and that the signature's key is not confirmed yet, then the text"></td>
    <td width="50%"><img src="src/mailanalyzer/help/shots/compose-encrypted.en.webp" alt="Answering an encrypted message: below the subject “Will be sent encrypted”, the choice between automatic, encrypt, sign only and no encryption, and the link to check the recipient's fingerprint"><br><br>
      <img src="src/mailanalyzer/help/shots/peer-fingerprint.en.webp" alt="Checking a key: the fingerprint in groups of four, a QR code and the button “Matches”"></td>
  </tr>
  <tr>
    <td><sub>Opening an encrypted message …</sub></td>
    <td><sub>… answering it encrypted, and checking the sender's key.</sub></td>
  </tr>
</table>

### 🎨 Help, explanations and themes

The built-in help explains every part of the app and, in plain words, what SPF, DKIM, DMARC, ARC,
BIMI and TLS are about – with small diagrams, screenshots and a search. Technical terms in the
analysis explain themselves when you hover over them (or tap them on a phone), with a link to the
matching help page; switch this on or off per view under Settings → Appearance.

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/help.png" alt="Help page about DKIM: sections on the left, search at the top, a diagram of how the seal is checked"></td>
    <td width="50%"><img src="docs/screenshots/explain.png" alt="Hovering over DMARC in the analysis shows a short explanation with a diagram, the meaning of the result and a link into the help"></td>
  </tr>
</table>

Colour themes based on the logo's colours plus a few calm ones, each light and dark, a pale mode,
larger text – and, if an AI is set up, your own theme from a description (only checked colours
with enough contrast are taken). The traffic-light colours stay the same in every theme.

<img src="docs/screenshots/themes.png" alt="The same message in four themes: standard light, rainbow dark, trans pale, violet dark">

### 🗄️ Archive and backup

Every message is stored byte for byte as `.eml` (content-addressed by SHA-256), so DKIM can be
checked again later – as long as the sender still publishes the key. Each message keeps a history – discovered, moved, deleted on the server,
restored – and stays readable after it was deleted on the server. The encrypted backup writes 7z
archives (AES-256, encrypted file names) that open without this app, for example into a cloud
folder, and can be verified with a restore test.

### 🔒 Built carefully

* **Read-only sync:** folders are opened with `EXAMINE`, messages fetched with `BODY.PEEK[]` –
  syncing never changes a flag, not even `\Seen`.
* **Safe rendering:** HTML is sanitised and shown in a sandboxed frame; scripts and remote content
  (tracking pixels) are blocked until you click "load remote content".
* **Login:** from password to one-time code and passkeys (Touch ID, Face ID, security keys),
  recovery codes, session list and re-authentication before sending or changing settings.
* **Sign-in protection:** each sign-in is compared with the user's earlier ones (country, network,
  device, time) – locally, with the free DB-IP data. Unusual ones are reported to the admins (banner,
  status page, optionally a Home Assistant webhook) and asked about later ("Was it you?"); a probable
  break-in needs a passkey or code in addition, optionally with an AI as second opinion.
* **Notifications:** new mail from the senders you choose, with the traffic lights you choose, and
  unusual sign-ins to your own account – as web push in the browser (encrypted to the device, no
  further app) or through a Home Assistant webhook per user.
* **Network limits:** users without admin rights only reach public mail servers and AI providers;
  the address is checked again right before every connection.

Also: drag & drop `.eml`, `.mbox` and `.zip` files for a one-off analysis, full-text search with
filters such as `dmarc:fail` or `risk:high`, saved searches, tags and mailbox colours, German and
English interface.
The complete list: [docs/FEATURES.md](docs/FEATURES.md).

## How it works

```mermaid
flowchart LR
  imap[(Your mailboxes<br>IMAP)] -- "EXAMINE · BODY.PEEK<br>(read-only)" --> sync[Sync]
  upload[Uploads<br>.eml .mbox .zip] --> archive
  sync --> archive[(Archive<br>.eml by SHA-256)]
  archive --> analysis[Analysis<br>DKIM · SPF · DMARC · ARC<br>route · indicators · BIMI]
  analysis --> db[(Database)]
  db --> web[Web app<br>traffic light · details · statistics]
  db --> mcp[MCP / assistant<br>read-only · tags opt-in]
  archive --> backup[Encrypted backup<br>7z · AES-256]
  web -. "actions, sending<br>(opt-in)" .-> imap
```

## Documentation

* [Guide for beginners (German)](docs/ANLEITUNG.md)
* [Setup and configuration](docs/SETUP.md) – from source, providers, reverse proxy, login,
  sending, mailbox actions, backup
* [Several users](docs/USERS.md) · [AI assistant and MCP](docs/AI.md) ·
  [All features, search syntax](docs/FEATURES.md)
* [Analysis in detail](docs/ANALYSIS.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

## Several users

Settings → Users (admins) invites further people; each sets up their own login and mailboxes. See
[docs/USERS.md](docs/USERS.md) for the roles, what belongs to whom and the database layer.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
# also against Postgres (multi-user and row-level security; the database's schema is dropped):
docker run -d --rm --name ma-test-pg -e POSTGRES_USER=mailanalyzer -e POSTGRES_PASSWORD=test \
  -e POSTGRES_DB=mailanalyzer -p 127.0.0.1:55433:5432 postgres:17-alpine
MA_TEST_PG_URL=postgresql+psycopg://mailanalyzer:test@127.0.0.1:55433/mailanalyzer .venv/bin/pytest
# run locally against SQLite (for development and one person; several users need Postgres):
MA_CONFIG=config/config.yaml .venv/bin/mail-analyzer serve      # web + background services
# or only the web UI with auto-reload:
MA_CONFIG=config/config.yaml .venv/bin/uvicorn mailanalyzer.web.app:app --reload
# screenshots for this README (fictional demo data, needs playwright):
.venv/bin/python tools/screenshots.py
# the animation at the top of this README, and the full video (same demo data, also needs ffmpeg):
.venv/bin/python tools/promo_video.py --full en de
```

<sub>All screenshots and the video show fictional demo data on `.example` domains, made with
`tools/screenshots.py` and `tools/promo_video.py`; own addresses and user names are blurred.</sub>

## License

MIT – see [LICENSE](LICENSE).

Product and company names mentioned here belong to their owners; mail-analyzer is not affiliated
with or endorsed by them.
