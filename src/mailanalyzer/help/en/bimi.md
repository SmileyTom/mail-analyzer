---
title: BIMI – the brand logo
section: knowledge
order: 70
keywords: [BIMI, logo, brand, VMC, CMC, mark certificate, certificate, Brand Indicators]
summary: >-
  With BIMI a company can have its logo shown next to its messages. The logo alone proves
  nothing – a verified mark certificate (VMC) is what gives it weight.
---

## In one sentence {#kurz}

BIMI lets a company show its logo next to its messages – but only when the message provably
comes from it, and the logo only carries weight with a verified mark certificate.

## In everyday terms {#alltag}

Anyone can print a logo on an envelope. A stamp handed out by an independent body after
checking that the brand really belongs to that company is something else. Whether the company is
reputable, the stamp doesn't say. The mark certificate (VMC) is that kind of stamp.

## How it works {#wie}

[[diagram:bimi]]

1. The domain publishes in DNS where its logo is – and, if it has one, where its mark
   certificate is.
2. It needs a strict [DMARC rule](dmarc#policy): "quarantine" or "reject" for all mail.
3. The individual message has to pass [DMARC](dmarc).
4. Only then may a mail program show the logo.

**Without a certificate**, anyone running a domain with a strict DMARC rule can publish any
logo – including another company's. **With a certificate**, a certification authority has
checked that logo and domain belong to the same brand – not that the company is trustworthy.

Even then: the logo confirms the domain. Whether it's the domain you expect, the address tells
you.

## What you see in the app {#ergebnis}

The logo appears next to the sender. Hover over it to see "verified mark certificate of …" or
"without certificate".

The app shows a logo only if

- the message passes DMARC and your provider doesn't contradict it,
- the traffic light is green and – for contacts – the message is confirmed as usual,
- the message was checked in time and wasn't uploaded.

If the sender has a photo in your address book, the
[contact's picture](contacts#bild-an-mail) stands in this place.

By default it shows only logos **with** a mark certificate. Under
[Appearance](/settings?tab=display) you can turn logos off or allow logos without a certificate.

The BIMI section in the **Authentication** tab shows:

- [[pill:pass]] – the requirements are met, a logo may be shown.
- [[pill:fail]] – there is a BIMI record, but the DMARC rule is too weak or this message fails
  DMARC.
- [[pill:neutral]] – a record without a logo (the domain explicitly wants none).
- [[pill:none]] – the domain doesn't use BIMI.

[[shot:bimi-logo|A brand logo next to the sender, with a note about the certificate]]

## What you should do {#tun}

Never rely on a logo alone. A logo with a certificate is a good sign, but it doesn't replace a
look at the sender address.

## For experts {#fachleute}

[[details:For experts]]
- Record `<selector>._bimi.<domain>` (fallback: organisational domain), tags `l=` (SVG) and `a=`
  (PEM with VMC/CMC). Neither `l=` nor `a=`: opt-out (`neutral`).
- Module requirements: `p=quarantine` or `reject` without test mode (`pct=100`, no `t=y`), and
  DMARC `pass` for this message; for a subdomain the policy DMARC applies to it counts (`sp=` of
  the organisational domain). A certificate isn't needed for `pass`; the summary says "with
  VMC/CMC" or "without certificate".
- The analysis honours a `BIMI-Selector` header. The logo itself is only fetched with the
  `default` selector – a per-recipient selector would turn the logo into a tracking pixel.
- Fetched by the server, never by the browser: once per domain, HTTPS only, no private addresses,
  32 KB limit (SVG), re-checked after 7 days.
- With a certificate, the logo comes from the certificate itself (logotype extension, RFC 3709).
  The chain must end at a recognised BIMI root; the certificate must be valid, carry the BIMI
  key usage (`1.3.6.1.5.5.7.3.31`) and name the domain. Revocation (CRL, OCSP) is not checked.
- A `BIMI-Location` header should come from the provider; the sender can set one just as well.
  The app only shows it and does not use it.
- Every SVG is rebuilt from an allowlist (SVG Tiny PS): no scripts, no external references.
[[/details]]
