---
title: DKIM – the digital seal
section: knowledge
order: 40
keywords: [DKIM, signature, seal, modified, key, DomainKeys, selector, body hash, l=]
summary: >-
  The sending server seals the message digitally. If the seal checks out on arrival, the sealed
  parts weren't changed in transit, and the domain that sealed it vouches for the message.
---

## In one sentence {#kurz}

DKIM is a digital seal: if it's intact, the sealed parts weren't changed in transit, and the
sealing domain vouches for the message.

## In everyday terms {#alltag}

Important letters used to be sealed with wax. The seal told you two things: nobody had opened
the letter, and the crest pressed into the wax showed who had sealed it. Everyone knew what the
crest looked like and could compare.

## How it works {#wie}

[[diagram:dkim]]

1. The sending server computes a kind of fingerprint of the text and important header lines
   (sender, subject, date …). It signs that with a **private key**. The result is the seal,
   and it travels with the message.
2. The domain publishes the matching **public key** – the well-known crest – in DNS.
3. The recipient fetches that key and checks the seal. If it fits, the result is [[pill:pass]].

Note: the seal names the domain that sealed the message. That needn't be the domain in the
sender you see – newsletter services often seal with their own. Whether the two belong together
is checked by [DMARC](dmarc#alignment).

If anyone changes the message after sealing – a mailing list adding a footer, for instance – the
seal breaks. The seal doesn't say who sent the message last: anyone can send a sealed message
again unchanged.

## What you see in the app {#ergebnis}

In the **Authentication** tab every seal has its own card: result, sealing domain, which header
lines are sealed and how long the key is.

- [[pill:pass]] – the seal is intact.
- [[pill:fail]] – the seal doesn't fit. The app tells you if the content was changed ("body hash
  mismatch").
- [[pill:none]] – the message carries no seal.
- [[pill:neutral]] – can't be checked because only the header lines are stored.
- [[pill:temperror]] – the key couldn't be fetched from DNS at that moment.
- [[pill:permerror]] – the key is unusable (too short, for example), or the seal uses the
  obsolete algorithm rsa-sha1.

The app checks with the key that is in DNS **at the time of its check**. For old messages – say,
when a mailbox is read in for the first time – that is long after delivery. Senders replace their
keys regularly, so the seal can fail even though it was valid on delivery. The app points this
out.

The **Indicators** tab shows a [[pill:warn]] if the seal only covers the beginning of the message
or a visible header line appears twice.

[[shot:auth-dkim|A DKIM card in the Authentication tab]]

## What you should do {#tun}

A [[pill:fail]] on a message from a mailing list or a forwarding is often harmless – look at
[ARC](arc) and the [route](mail-route) then. What decides about the sender is [DMARC](dmarc).

## For experts {#fachleute}

[[details:For experts]]
- RFC 6376, Ed25519 per RFC 8463, key sizes per RFC 8301. Verified with dkimpy, minimum 1024
  bits; shorter keys give `permerror`. The statistics call RSA below 2048 bits "weak".
- Shown per signature: `d=`, `s=`, `a=`, `c=`, `i=`, `t=`/`x=`, header list `h=`, over-signed
  headers, headers present but not signed (`subject`, `to`, `date`, `reply-to`, `cc`), "From is
  not signed!", key record with fetch time, revoked keys (empty `p=`).
- `l=` counts the bytes of the body after the canonicalisation given in `c=` (RFC 6376 §3.4.4,
  §3.5). If the canonical body is longer than signed, the indicators module reports "Unsigned
  content appended" – judged on the signature that makes DMARC pass.
- `a=rsa-sha1` is neither verified nor counted, per RFC 8301 §3.1 (`permerror`); such a
  signature never contributes to DMARC.
- Duplicate visible headers (`Subject`, `To`, `Cc`, `Date`, `Reply-To`) that aren't over-signed:
  "Header twice – the shown value is not reliably signed".
- Headers only stored (large message or uploaded internet headers): `b=` is verified over the
  headers, `bh=` skipped. If that passes, `neutral`; if even that fails, `fail`.
- The "checked late" notice appears when the own check ran more than 30 days after delivery
  (delivery time at the provider, not `Date`). The traffic light then relies on your provider's
  result at delivery; without one, a DMARC `fail` turns yellow, see [DMARC](dmarc#ergebnis).
- If a key cannot be fetched because of a DNS error (timeout, SERVFAIL), the signature shows
  `temperror` instead of `fail`; the result is `temperror` when no signature passes.
- App updates don't verify DKIM again – today's keys often no longer fit old messages. Only what
  needs no key is judged again (`l=`, algorithm); the time of the check stays.
[[/details]]
