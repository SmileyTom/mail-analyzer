---
title: DMARC – the sender's house rules
section: knowledge
order: 50
keywords: [DMARC, alignment, policy, reject, quarantine, none, sender confirmed, house rules, forged]
summary: >-
  DMARC links SPF and DKIM to the sender you see. The domain states what should happen to mail
  that doesn't make it. It is the most important check behind the traffic light.
---

## In one sentence {#kurz}

DMARC checks whether the sender **you see** is confirmed by SPF or DKIM – and the domain says
what should happen to messages where that fails.

## In everyday terms {#alltag}

A company puts up a notice: "Letters on our letterhead are only genuine if they carry our seal
or one of our couriers delivered them. Please bin everything else." Now it's no longer enough to
have *some* seal. It has to be **this** company's seal.

## How it works {#wie}

[[diagram:dmarc]]

The domain in the visible sender publishes its rule in DNS. The recipient then checks:

1. Did [SPF](spf) pass – and does the SPF domain belong to the sender's domain?
2. Or did a [DKIM](dkim) seal pass – and does the sealing domain belong to the sender's domain?

Either one is enough. Then the result is [[pill:pass]].

### Alignment: do the domains match? {#alignment}

"Alignment" means the checked domain has to match the sender you see. A valid seal from
`newsletter-service.example.net` doesn't help a sender at `example.org`.

- **Relaxed** (default): the same main domain is enough. `mail.example.org` matches `example.org`.
- **Strict**: the domains must be exactly the same.

### The rule: none, quarantine, reject {#policy}

The domain says what should happen to mail that fails DMARC:

- **none** – just watch, deliver anyway.
- **quarantine** – put it in the spam folder.
- **reject** – don't accept it at all.

"reject" gives the best protection against forged senders.

## What you see in the app {#ergebnis}

DMARC largely decides the [traffic light](traffic-light):

- [[pill:pass]] – green is possible: "Sender confirmed: the message really comes from …".
- [[pill:fail]] – red: "Sender not confirmed". This applies whatever the domain's rule is, even
  with "none".
- [[pill:fail]], but your provider saw a pass on delivery – yellow: "Confirmed at delivery, no
  longer verifiable today." Usually the sender has changed its keys since.
- [[pill:pass]], but your provider reported "fail" on delivery – yellow: "Contradictory".
- [[pill:none]] – the domain has no rule. Yellow with the default setting: "The sender cannot be
  confirmed reliably."
- [[pill:neutral]] – only header lines stored, can't be checked.
- [[pill:permerror]] – no sender line, or more than one, or an ambiguous one.

The **Authentication** tab shows the domain's rule and whether SPF and DKIM are "aligned". The
[statistics](statistics) show what share of your mail passes DMARC and how well your senders
protect themselves.

[[shot:auth-tab|Provider vs. own check, and the DMARC section]]

[[shot:stats-auth|Statistics: DMARC share and protection level of senders]]

## What you should do {#tun}

- Red because of DMARC: the sender address is very likely forged. Don't reply, don't click
  anything.
- Yellow without DMARC: the domain doesn't protect itself. Look at the message especially
  carefully.
- Green only means the message comes from that domain. Whether it's the right domain, the address
  tells you.

## For experts {#fachleute}

[[details:For experts]]
- RFC 7489. Record at `_dmarc.<From domain>`, else `_dmarc.<organisational domain>`; the
  organisational domain comes from the Public Suffix List. If the record is found at the
  organisational domain, `sp=` applies (when set).
- Alignment per `adkim=`/`aspf=` (`r` default, `s` strict). DKIM: `d=` of a passing signature;
  SPF: the domain from `MAIL FROM` (or HELO).
- The own check builds on the app's own DKIM and SPF results. `p=`, `sp=`, `pct=` and `rua=` are
  displayed; a `fail` does not depend on `p=` or `pct=`.
- Provider result: `dmarc=` from the topmost `Authentication-Results` of a trusted authserv-id
  that was added inside the [trust boundary](mail-route#wie). Only then does it count for the
  traffic light.
- An own `fail` becomes yellow instead of red when the provider reported `dmarc=pass` at
  delivery; `Date:` plays no part. Uploaded messages have no trusted provider result, so a
  `fail` stays red there.
- Search: `dmarc:fail`, `dmarc:none` and so on.
[[/details]]
