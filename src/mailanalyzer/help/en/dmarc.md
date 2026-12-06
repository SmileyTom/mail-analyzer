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

- [[pill:pass]] – green is possible: "Sender confirmed: the message comes from …". Below it you
  see what confirmed it: a valid seal ([DKIM](dkim)), an authorised server ([SPF](spf)) or both.
- [[pill:fail]] – red: "Sender not confirmed", even when the domain only asks for "none". The
  wording follows the rule: if the domain asks for such mail to be rejected, the address is very
  likely forged. With "none" it may be forged – genuine mail fails only occasionally, for example
  after forwarding.
- [[pill:fail]], but your provider saw a pass on delivery – yellow: "Confirmed at delivery". If
  the own check ran long afterwards, the sender has usually changed its keys; if it ran right
  away, a DNS problem is a common cause.
- [[pill:fail]], checked long after delivery, and your provider left no result – yellow:
  "Checked long after delivery … Not confirmed."
- [[pill:pass]], but your provider reported "fail" on delivery – yellow: "Contradictory".
- [[pill:pass]] through SPF only, while the app does not reliably know the delivering server
  (uploaded message, no matching [trust boundary](mail-route#wie)) – yellow at most: "Sender not
  reliably confirmed".
- [[pill:none]] – the domain has no rule. Yellow with the default setting: "The sender cannot be
  confirmed reliably."
- [[pill:temperror]] – the sender's DNS did not answer. Yellow with the default setting: "Not
  checkable". "Check again now" tries again.
- [[pill:neutral]] – only header lines stored, can't be checked.
- [[pill:permerror]] – no sender line, or more than one, or an ambiguous one, or the domain has
  several DMARC records.

The **Authentication** tab shows the domain's rule and whether SPF and DKIM are "aligned". The
[statistics](statistics) show what share of your mail passes DMARC and how well your senders
protect themselves.

[[shot:auth-tab|Provider vs. own check, and the DMARC section]]

[[shot:stats-auth|Statistics: DMARC share and protection level of senders]]

## What you should do {#tun}

- Red because of DMARC: the sender address may be forged – very likely so for a domain that asks
  for rejection. Don't reply, don't click anything. If you expect the message, ask the sender
  through another channel.
- Yellow without DMARC: the domain doesn't protect itself, or the check was not possible. Look at
  the message especially carefully.
- Green only means the message comes from that domain. Whether it's the right domain, the address
  tells you.

## For experts {#fachleute}

[[details:For experts]]
- RFC 7489 with parts of RFC 9989 (DMARCbis, 2026). Record at `_dmarc.<From domain>`, else
  `_dmarc.<organisational domain>`; the app still takes the organisational domain from the Public
  Suffix List, not from the DNS tree walk of RFC 9989 – the results differ only rarely. If the
  record is found at the organisational domain, `sp=` applies (when set); if the subdomain does
  not exist (NXDOMAIN or no answer for A, AAAA and MX), `np=` applies (when set).
- Test mode: `t=y` (RFC 9989) and `pct=0` count as "test only"; the policy is shown but not
  counted as enforced.
- Alignment per `adkim=`/`aspf=` (`r` default, `s` strict). DKIM: `d=` of a passing signature;
  SPF: the domain from `MAIL FROM` (or HELO).
- The own check builds on the app's own DKIM and SPF results. `p=`, `sp=`, `pct=` and `rua=` are
  displayed; a `fail` does not depend on `p=` or `pct=`, only its wording does:
  `quarantine`/`reject` (not with `pct=0` or `t=y`) says "very likely forged", otherwise "may be
  forged".
- DNS errors (timeout, SERVFAIL) at `_dmarc` or for the key of an aligned signature give
  `temperror`, not "no record" or `fail`. Several records at one domain: `permerror`, no falling
  back to the organisational domain.
- Passed through SPF only, with the connecting IP taken from the topmost `Received` without a
  matching trust boundary (a guess): counts only together with a provider `pass`.
- Provider result: `dmarc=` from the `Authentication-Results` of trusted authserv-ids added inside
  the [trust boundary](mail-route#wie); per method the topmost counts. The pattern
  `*.example.net` also covers the bare authserv-id `example.net`. Without such a header, an
  `ARC-Authentication-Results` of the provider inside the boundary counts.
- An own `fail`, `none` or `temperror` becomes yellow instead of red when the provider reported
  `dmarc=pass` at delivery; a provider `fail` with an own `none`/`temperror` is red. Without a
  provider result a `fail` becomes yellow when DKIM was checked more than 30 days after delivery
  (time at the provider, not `Date:`). Uploaded messages have neither a provider result nor a
  known delivery time; a `fail` stays red there.
- Search: `dmarc:fail`, `dmarc:none` and so on.
[[/details]]
