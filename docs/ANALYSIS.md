# Analysis in detail

For the technically curious: what mail-analyzer checks, where the results come from and where
the limits are. The UI shows everything in the **expert view** (tabs *Indicators*,
*Authentication*, *Route*, *Headers*, *Structure*, *Raw*, *History*); the **simple view**
condenses the same results into a traffic light.

## Input

| Source | Notes |
|---|---|
| IMAP sync | read-only (`EXAMINE`, `BODY.PEEK[]`), messages stored byte for byte (SHA-256 addressed) |
| Upload `.eml` | drag & drop anywhere in the window, several at once |
| Upload `.mbox` | split at `From ` lines; `>From` quoting (mboxrd) is undone |
| Upload `.zip` | `.eml`/`.mbox` inside; limits against zip bombs (uncompressed size, member count), no nested zips, no encrypted zips |
| Pasted source | `⌘V`/`Ctrl+V` outside input fields or the "paste source" box. Copy & paste may change line breaks/whitespace – DKIM can then fail on a genuine message |
| Attached messages | `message/rfc822` parts and `*.eml` attachments of an uploaded or synced message ("forward as attachment") are extracted **byte for byte** (raw MIME slicing, base64/QP decoded) – signatures still verify |
| Outlook `.msg` | not supported (no MIT-compatible parser; a message rebuilt from `.msg` cannot be DKIM-verified). Users get instructions to save `.eml` or paste the internet headers |

Uploads are kept apart from mailbox mail (`is:upload`), never backed up and deleted after a
configurable number of days (default 30 without mailboxes).

## Modules

| Module | What it does |
|---|---|
| `received` | parses the Received chain into hops (HELO, rDNS, IP, TLS, protocol, delay); anomalies such as timestamps running backwards, long delays, a `Date` after delivery, a HELO pretending to be the provider, missing rDNS at the entry hop |
| `auth_results` | the provider's `Authentication-Results` / `ARC-Authentication-Results`, trusted only if the authserv-id belongs to the account's trust boundary |
| `dkim` | independent verification of every signature (dkimpy): key size, signed/over-signed headers, `l=`, body hash mismatch, DNS key snapshot; late verification is flagged (rotated keys) |
| `arc` | ARC chain validation |
| `spf` | re-evaluation with the connecting IP taken from the first hop outside the **trust boundary** (provider MTA host patterns, per preset, extendable per account), FCrDNS |
| `dmarc` | alignment (relaxed/strict) of SPF and DKIM with the From domain, effective policy incl. `sp=`, organisational domain via the Public Suffix List |
| `indicators` | no network access: links (text ≠ target, IP links, `user@host`, punycode, shorteners, dangerous schemes), forms with password fields, display names containing another address or domain, Reply-To to another (free-mail) domain, multiple From; attachments (executables, double extensions, RTL override, `MZ` header behind a harmless name, content-type mismatch, macros, HTML/SVG, password-protected or executable-containing archives) |
| `bimi` | record lookup (selector aware), VMC presence, DMARC prerequisites; the logo is not fetched |

Every DNS answer used is stored with a timestamp, so a result can be explained later even if
the DNS changed.

## Simple view (traffic light)

* **red** – an indicator of level `high`, DMARC `fail`, a display name (or local part)
  claiming a well-known company (about 40 brands frequently abused in DE/EU phishing) while
  the organisational domain is not one of the brand's, or a new sender whose domain is a
  look-alike of a domain the user corresponded with.
* **yellow** – `warn` indicators; with the default "cautious" threshold also any message
  whose sender is not DMARC-authenticated.
* **green** – authenticated sender, nothing found.

A DMARC `fail` of a message that was checked more than three days after it arrived
counts as yellow ("cannot be confirmed any more"), not red: senders rotate DKIM keys and
change SPF records, so a late re-verification fails without the message being forged.

Brand check: an authenticated (DMARC pass) domain that contains the brand name counts as the
brand – regional banks use many own domains (`sparkasse-koelnbonn.de`). This is a heuristic
for non-experts; the expert view shows the underlying data.

Links in the simple view point to a check page first (`/go`), which shows the real target,
punycode decoding and the link findings. Only URLs that occur in the message are offered.

## Report

*Report* at the top of a message produces a self-contained HTML file (print → PDF): verdict,
key headers, authentication results incl. DKIM signatures, route, indicators, links (target
and displayed text), attachments with SHA-256, full header block. **The message body is not
included**, so the report can be passed on or attached when reporting spam and phishing. The original `.eml`
is available via *.eml*; "forward as attachment" sends it unchanged.

## Search

Full text (PostgreSQL FTS) plus filters, e.g. `dmarc:fail`, `dkim:fail`, `spf:softfail`,
`d:example.org` (DKIM d=), `risk:high`, `has:attachment`, `is:upload`, `is:deleted`,
`after:2025-01-01`, negation with `-`. See the built-in help (`?`).

## Limits

* Results describe the message **as stored**. Forwarders, mailing lists and security
  gateways change messages; DKIM `fail` after such a hop is common and not proof of forgery –
  check ARC and the route.
* SPF depends on the trust boundary. For mail that reached the mailbox via a forwarder you
  trust, add the forwarder's hosts to the account's `trust_boundary`.
* Uploaded messages have no provider context; the SPF/route view uses the first public hop.
* Indicators are heuristics without URL reputation or sandboxing. Nothing is fetched from
  links or attachments.
