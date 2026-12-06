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
| `dkim` | independent verification of every signature (dkimpy): key size, signed/over-signed headers, `l=` against the canonicalised body, body hash mismatch, DNS key snapshot; `rsa-sha1` is not verified or counted (RFC 8301); late verification is flagged (rotated keys); upgrades keep the verification of back then |
| `arc` | ARC chain validation; a chain in which a hop already reported `cv=fail` is `fail` (RFC 8617 §5.2) |
| `spf` | re-evaluation with the connecting IP taken from the first hop outside the **trust boundary** (provider MTA host patterns, per preset, extendable per account), FCrDNS |
| `dmarc` | alignment (relaxed/strict) of SPF and DKIM with the From domain, effective policy incl. `sp=` and `np=` (RFC 9989, subdomain that does not exist), test mode `t=y`/`pct=0`, organisational domain via the Public Suffix List (not yet the RFC 9989 tree walk) |
| `indicators` | no network access: links (text ≠ target – also behind a mail gateway's link protection when the target is in the link, IP links, `user@host`, confusable IDN per UTS #39 – an ordinary umlaut domain is info only, shorteners, dangerous schemes), forms with password fields, display names containing another address or domain, Reply-To to another (free-mail) domain, multiple or ambiguous From, a From without a complete address (hint); attachments (executables, double extensions, RTL override, `MZ` header behind a harmless name, content-type mismatch, macros, HTML/SVG, password-protected or executable-containing archives) |
| `bimi` | record lookup (selector aware), VMC presence, DMARC prerequisites; the check itself fetches nothing – the logo is loaded separately, once per domain and only with the `default` selector, verified (VMC chain), rebuilt from an SVG allowlist and shown only on green, DMARC-authenticated mail |

Every DNS answer used is stored with a timestamp, so a result can be explained later even if
the DNS changed.

## Simple view (traffic light)

* **red** – an indicator of level `high`, DMARC `fail`, a display name naming a well-known
  company (about 40 brands frequently abused in DE/EU phishing) while the sender domain is not
  one of the brand's, or a new sender whose domain is a
  look-alike of a domain the user corresponded with.
* **yellow** – `warn` indicators; with the default "cautious" threshold also any message
  whose sender is not DMARC-authenticated.
* **green** – nothing found; with the "cautious" threshold also an authenticated sender.

A DMARC `fail` is red unless the user's own provider confirmed DMARC at delivery
(`Authentication-Results` of a trusted authserv-id, added inside the trust boundary): then it
is yellow ("confirmed at delivery") – senders rotate DKIM keys and change SPF records, so a late
re-verification fails without the message being forged. The same holds for an own `none` or
`temperror` (DNS error). Without a provider result a `fail` is yellow when DKIM was checked more
than 30 days after delivery (delivery time from the provider). The wording of a red `fail`
follows the policy the domain enforces: "very likely forged" for `quarantine`/`reject`, "may be
forged" for `none` or a domain still testing. The `Date:` header plays no part: the sender
writes it. Uploaded messages have no trusted delivery result and no known delivery time, so a
`fail` stays red, with a note that an old message may fail because of a key change.

A DMARC `pass` that rests on SPF alone, with the connecting IP guessed from the topmost public
`Received` header (no matching trust boundary – uploads, a forwarded `.eml`), does not confirm
the sender: that header may be the sender's own. Only a valid aligned DKIM signature or the
provider's result does.

Brand check (`brands.py`, `verdict.brand_check`): names are compared as a reader sees them
(fullwidth letters, invisible characters and look-alike letters of other scripts are
normalised). A display name naming a brand from a domain that is neither one of the brand's nor
below one is red. The local part is only looked at when the name names no brand; a hit there is
yellow. Names shorter than four letters and digits match only as a whole word and only in the
display name, in any case – except built-in ones that are ordinary words as well
(`verdict.WORDLIKE`) and the admin's own brands, which match only as written. Look-alike capitals
of other scripts stay capitals for that comparison. A domain of the brand inside the display name
counts like its name. The sender's own address or domain inside the display name doesn't count,
nor does an address on a mailbox provider's user domain.

Mailbox domains of mail providers, where anybody can have an address, are never a brand domain:
only their subdomains and a short list of system addresses are. With DMARC `pass` some cases are
yellow instead of red: a domain that merely contains the brand name (`<brand>-hilfe.example`) –
exactly what phishers register; a domain in the naming scheme of regional banks with many own
domains (`sparkasse-<place>.de`, `vr-bank-….de`), as long as the organisational domain is not
known to the user (and never with a lure word such as `sicherheit` in it); a mailbox of this app
presenting itself with a brand name (usually a test message).

The built-in tables ship with the releases. Admins lay an overlay over them under *Settings →
Brand detection* (setting `brand_lists`): more domains per brand, built-in domains or brands
switched off, own brands, more system addresses, and sender domains exempt from the check –
only when DMARC passes, for the domain and its subdomains. The check runs when a message is
shown, so changes apply at once. Each change is recorded (time, admin, what changed); the page
shows the last one. This is a heuristic for
non-experts; the expert view shows the underlying data.

Links in the simple view point to a check page first (`/go`), which shows the real target,
punycode decoding, the target behind a gateway's link protection and the link findings. Only URLs that
occur in the message are offered.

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
* Uploaded messages have no provider context; the SPF/route view uses the first public hop,
  which only DKIM can back up.
* Indicators are heuristics without URL reputation or sandboxing. Nothing is fetched from
  links or attachments.
