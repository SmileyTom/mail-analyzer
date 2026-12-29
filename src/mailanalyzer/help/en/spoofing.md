---
title: Why senders can be forged
section: knowledge
order: 20
keywords: [spoofing, forged, sender, display name, From, fraud, phishing, brand, impersonation]
summary: >-
  The sender of a message – name and address – is written by the sender. Protection comes only
  from checks such as DMARC and from a close look at the real address.
---

## In one sentence {#kurz}

The sender's name and address are just text anyone can type – only technical checks show
whether the message really comes from there.

## In everyday terms {#alltag}

Anyone can sign a letter "Your Bank". Even a printed letterhead with a logo can be copied. You
only find out whether the letter is genuine when you check – say, by calling the number you
already know.

## How it works {#wie}

[[diagram:spoofing]]

A sender line has two parts:

- the **display name**, such as "Your Bank". The sender picks it freely.
- the **address** in angle brackets, such as `service@example.net`.

Often only the name is shown, not the address. Fraudsters rely on that: the name sounds familiar, the
address behind it belongs to someone else entirely.

The address itself can be forged too. [DMARC](dmarc) protects against that: a domain declares
that mail in its name may only come from authorised servers ([SPF](spf)) or carry its digital
seal ([DKIM](dkim)).

Two gaps remain:

- Not every domain uses DMARC. Its address can then be faked without anyone noticing.
- Fraudsters register their own domains that look like well-known ones. Those pass DMARC without
  trouble – DMARC only checks that the message comes from *that* domain. See
  [Look-alike domains](phishing-tricks#lookalike).

## What you see in the app {#ergebnis}

- In the simple view, the **real sender address** is always shown below the name.
- If the name mentions a well-known company but the address doesn't belong to it, the traffic
  light is red: "The sender name names … – but the address belongs to …". See
  [Well-known companies in the name](#marken).
- A different email address inside the name is [[pill:high]]. A name mentioning another domain
  gets a [[pill:warn]].
- Several or ambiguous sender lines are [[pill:high]].
- If the message fails DMARC ([[pill:fail]]), the light is red. If the sender can't be confirmed
  at all, it is yellow with the default setting.

[[shot:traffic-light-red|Red light: the name claims a company, the address isn't theirs]]

## Well-known companies in the name {#marken}

The app knows about 40 companies that fraudsters pretend to be particularly often – banks, parcel
services, shops, mail providers – and for each one the domains it writes from. Subdomains count
too.

- **Red:** the display name names the company, the address belongs to none of its domains.
- **Yellow:** only the address names the company (`company-team@…`), the name joins it to another
  word ("CompanyService"), or a confirmed domain merely contains the name
  (`company-help.example`). It is also yellow when a mailbox of this app presents itself with a
  company name – usually a test message.
- **Mail providers:** anybody can create an address on their mailbox domains. If someone presents
  themselves as the provider and writes from such an ordinary address, the light is red. The
  provider itself writes from its own subdomains or from a few fixed system addresses.
- **Regional banks** have a great many domains of their own. A confirmed domain that follows
  their naming scheme gives yellow as long as the domain is still new to you.

The lists come with every update. An **admin** extends them for all users under *Settings →
Brand detection*: more domains for a company, own companies, system addresses of mail providers
and domains for which the check is switched off entirely – internal ones, say. Such an exception
only applies when DMARC confirms the sender; otherwise anybody could pose as that domain.

## What you should do {#tun}

- Always look at the address behind the name, not just the name.
- In [cautious mode](traffic-light#vorsichtig), green means the message comes from that domain.
  Whether it's the domain you expect is for you to check.
- When in doubt, get in touch through a channel you already know – not through the message.

## For experts {#fachleute}

[[details:For experts]]
- `From` (RFC 5322) is set by the sender. Envelope sender and `From` are independent; SPF checks
  only the envelope, DMARC ties the result to the `From` domain.
- DMARC returns `permerror` unless there is exactly one `From` line with an unambiguous address.
  The indicators module reports "Several From headers" and "Ambiguous sender line" (parser
  differentials) as `high`.
- Brand detection compares display name and local part the way a person reads them (fullwidth
  letters, invisible characters and look-alike letters from other scripts are normalised; a
  capital I for a small l or a zero for an O is caught). If the `From` domain is neither on the
  brand's list nor below one of its entries, the light is red. The local part is only checked
  when the name names no brand – a hit there is yellow. The sender's own address or domain in the
  display name doesn't count.
- Names with fewer than four letters and digits count only as a whole word and only in the
  display name, in any case – except built-in names that are ordinary words as well ("Ups, that
  went wrong") and the admin's own brands: those count only exactly as written.
- A domain of the brand in the display name (say "www.brand.example") counts like its name.
  Addresses on mailbox domains of mail providers in the name don't count – anybody can have such
  a mailbox.
- Mailbox domains of mail providers never count as a brand's domain – only their subdomains and
  the listed system addresses.
- Yellow instead of red only with DMARC `pass`: the organisational domain contains the brand name,
  it follows the naming scheme of regional banks, or the address is a mailbox of this app. For the
  naming scheme the note goes away once you know the domain; with lure words such as `sicherheit`
  or `login` in the domain name the scheme doesn't apply.
- Admin exceptions cover the domain and its subdomains, only with DMARC `pass`. The Indicators
  tab then shows a note. The check runs when a message is shown, so changes apply at once, also
  to messages analysed earlier.
- This is a heuristic for non-experts; the expert view shows the underlying data. The traffic
  light rules are in [The traffic light](traffic-light).
[[/details]]
