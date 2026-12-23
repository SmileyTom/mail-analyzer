---
title: Common phishing tricks
section: knowledge
order: 100
keywords: [phishing, fraud, link, attachment, look-alike, punycode, Reply-To, display name, urgency, macro]
summary: >-
  Look-alike addresses, links with misleading text, disguised attachments, redirected replies,
  fake names and pressure: how fraudsters work – and how the app helps you.
---

## In one sentence {#kurz}

Phishing messages try to get you to click a link, open an attachment or reply – using tricks
that hide where they really come from.

## In everyday terms {#alltag}

A doorstep con artist wears a uniform that looks almost real, says they're "from the water
company" and rushes you: "It has to be done right now." Each trick on its own is harmless enough
not to stand out. Together they work.

## How it works {#wie}

### Look-alike domains {#lookalike}

[[diagram:lookalike]]

Fraudsters register addresses that look confusingly like well-known ones: the digit 1 instead of
a lower-case l, "rn" instead of "m", or letters from other alphabets such as a Cyrillic "а".
Such domains pass [DMARC](dmarc) easily – they really do belong to the fraudster.

**The app:** if a message comes from a **new** address whose domain resembles one you have
already exchanged mail with, the traffic light turns red: "New sender whose address looks
confusingly similar to …". Domains with special characters get a [[pill:warn]] when they mix
scripts (a Cyrillic “а” among Latin letters), consist entirely of another script's letters that
look Latin, or equal a known domain once accents are removed (“päypal”). An ordinary domain with
umlauts such as `bücher.example` is information only. When you write, the app also points out
recipient domains with special characters.

### Links with a fake destination {#links}

[[diagram:links]]

The visible text of a link can be anything. It says `www.example.com`, but the link goes
somewhere else entirely.

**The app:** "Displayed link ≠ real target" is [[pill:high]]. If the target belongs to the sender
or to a known newsletter service, or the link text names the sender's domain confirmed by DMARC,
it's only a [[pill:warn]] – that's usually click counting. If a mail gateway rewrote the links
(link protection), the app compares the link text with the actual target carried in the rewritten
link; if the target isn't in it, that's a [[pill:warn]]. Also reported: links to bare number addresses, targets hidden with "@", shortened links and forms
asking for a password. Before a [suspicious link opens](views#links), the app shows where it
really goes – unless you switched the question off.

### Dangerous attachments {#attachments}

An attachment called `invoice.pdf.exe` is a program, not an invoice. Other disguises: invisible
characters that flip the file extension, Office files with macros, web pages as attachments
(often fake login pages) and password-protected archives that no virus scanner can look into.

**The app:** such attachments are [[pill:high]] or [[pill:warn]]. In the simple view, attachments
with a finding are labelled "dangerous – do not open", and the app asks before downloading them.

### Replies to another address {#reply-to}

A message can say that replies should go to a different address ("Reply-To"). You think you're
writing to the company – and end up with the fraudster.

**The app:** "Reply-To leads to another domain" is a [[pill:warn]]. If the reply goes to a free
mail provider and the sender isn't confirmed, it's [[pill:high]].

### Fake display name {#display-name}

The name in front of the address can be anything – "Customer Service", your boss's name or a
completely different address. More in [Why senders can be forged](spoofing).

**The app:** in the simple view the real address is always shown below the name. If the name
claims a well-known company and the address doesn't belong to it, the traffic light is red. A
different email address in the name is [[pill:high]]. If someone poses as one of your contacts
but is authenticated differently than usual, the light is red as well.

### Pressure and urgency {#urgency}

"Your account will be locked in 24 hours", "Final reminder", "Today only": time pressure is meant
to stop you thinking.

**The app:** it doesn't judge the wording itself. If the AI second opinion is enabled, it also
looks at language and content. It can only make the traffic light more cautious, never greener.

## What you see in the app {#ergebnis}

The **Indicators** tab lists every finding with its level, area and details:

- [[pill:high]] critical – typical for fraud, rarely harmless. The traffic light turns red.
- [[pill:warn]] hint – worth a look, often harmless. The traffic light turns yellow.
- [[pill:ok]] clean – nothing found.

Below that you find all attachments and all links with their displayed text and real target. The
app never opens a link or an attachment while doing this.

[[shot:indicators-tab|The Indicators tab with findings and link targets]]

[[shot:link-check|The "Check link" page shows a link's real target]]

## What you should do {#tun}

- Banks, shops and authorities never ask for passwords, PINs or one-time codes by email.
- Go to websites yourself – via a bookmark or a search, not via the link.
- Don't open attachments you weren't expecting. Never enable macros.
- When you feel rushed: all the more reason to check calmly. If in doubt, ask through another
  channel.

## For experts {#fachleute}

[[details:For experts]]
- All indicators work offline: no URL fetching, no reputation lookups, no sandbox.
- Look-alikes: the organisational domain is compared with domains you received at least two
  messages from or wrote to (digit/letter swaps, `rn`/`m`, edit distance 1–2). In every view (list
  and open message); the switch for known senders only hides the “known” note.
- Links: text ≠ target (organisational domain), IP target, userinfo (`user@host`), punycode, URL
  shorteners, `javascript:`/`data:`/`file:`, bidi control characters in the link text, link text
  injected via CSS `content:`, forms with a password field or posting over `http`. Downgraded to
  `warn`: target in the sender's organisational domain, click tracking by mailing services, link
  text naming the sender domain confirmed by DMARC. Mail gateway link protection is unwrapped when
  the target is in the link (query or path); otherwise `warn`. Punycode/IDN: `warn` only for mixed
  scripts (UTS #39), a wholly foreign script that reads as Latin, or a skeleton equal to the
  sender's or a brand's domain – otherwise `info`.
- Attachments: executable extensions, double extensions, RTL override, `MZ` header behind a
  harmless extension, content type not matching the extension, macro formats, HTML/SVG, ZIP with
  password or executable content, many spaces before the extension.
- Sender: display name with another address (`high`) or another domain (`warn`), punycode domain,
  several/ambiguous `From`, `Reply-To` to another organisational domain (`high` for free mail
  without DMARC `pass`).
- Search: `risk:high`, `risk:warn`, `has:attachment`.
[[/details]]
