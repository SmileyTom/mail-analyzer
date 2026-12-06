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

Many mail programs show only the name. Fraudsters rely on that: the name sounds familiar, the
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
  light is red: "Pretends to be … – but comes from …". The app knows about 40 companies that are
  impersonated particularly often.
- A different email address inside the name is [[pill:high]]. A name mentioning another domain
  gets a [[pill:warn]].
- Several or ambiguous sender lines are [[pill:high]].
- If the message fails DMARC ([[pill:fail]]), the light is red. If the sender can't be confirmed
  at all, it is yellow with the default setting.

[[shot:traffic-light-red|Red light: the name claims a company, the address isn't theirs]]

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
  letters, invisible characters and look-alike letters from other scripts are normalised;
  a capital I for a small l or a zero for an O is caught). If the organisational domain isn't on the brand's list, the
  light is red. A DMARC-authenticated domain that merely contains the brand name
  (`brand-help.example`) turns it yellow.
- This is a heuristic for non-experts; the expert view shows the underlying data. The traffic
  light rules are in [The traffic light](traffic-light).
[[/details]]
