---
title: ARC – seals for forwarded mail
section: knowledge
order: 60
keywords: [ARC, forwarding, mailing list, distribution list, chain, seal, cv]
summary: >-
  Forwarders and mailing lists change messages, which breaks the DKIM seal. With ARC, every
  stop in between confirms what it found when the message arrived.
---

## In one sentence {#kurz}

ARC is a chain of confirmations: every stop in between records how the message arrived and seals
that record.

## In everyday terms {#alltag}

A letter goes through a company's mail room. They open it, stamp it "received" and pass it on to
the right department. The original seal is now broken. But the mail room has noted "arrived
sealed" – and sealed that note itself.

## How it works {#wie}

[[diagram:arc]]

Mailing lists, forwarding services and security filters often change messages: they add a
footer, tweak the subject or rewrite links. After that the [DKIM](dkim) seal no longer fits, and
[SPF](spf) fails too, because a different server is sending.

With ARC, every stop in between records:

1. what the checks showed when the message reached it,
2. what the message looked like at that point,
3. and it seals both with its own key.

That builds a numbered chain. The recipient can check whether the chain is intact.

But ARC only tells you what the stop in between claims. That's worth something only if you trust
that stop.

## What you see in the app {#ergebnis}

In the **Authentication** tab, ARC appears in the comparison next to your provider's result. If
the message carries an ARC chain, a separate section shows every link of the chain.

- [[pill:pass]] – the chain is intact.
- [[pill:fail]] – the chain is damaged or incomplete.
- [[pill:none]] – the message carries no ARC chain.
- [[pill:neutral]] – can't be checked because only the header lines are stored.

The traffic light doesn't judge the ARC chain. It's extra information for a closer look.

[[shot:auth-arc|The ARC section in the Authentication tab]]

## What you should do {#tun}

If DKIM fails on a message from a mailing list or forwarding, look at ARC. A [[pill:pass]] from
a stop you know suggests the message was genuine to begin with.

## For experts {#fachleute}

[[details:For experts]]
- RFC 8617. Per instance `i=`: `ARC-Authentication-Results` (AAR), `ARC-Message-Signature` (AMS,
  DKIM-like over headers and body) and `ARC-Seal` (AS, over the chain so far).
- Shown: `cv=` (`pass`/`fail`/`none`) of the chain validation (dkimpy `arc_verify`) and the
  checked fields per instance. If a hop already reported `cv=fail`, the chain is broken and the
  result is `fail` (RFC 8617 §5.2); `none` only means "no ARC headers".
- The app does not judge whether the sealing domains are trustworthy; the chain feeds neither
  DMARC nor the traffic light. One exception: if your own provider added no
  `Authentication-Results` inside the trust boundary but an `ARC-Authentication-Results`, that
  counts as its result at delivery (see [DMARC](dmarc#fachleute)).
- If mail reaches you through your own trusted forwarder, it is often better to add its hosts to
  the account's trust boundary, see [Route](mail-route#fachleute).
[[/details]]
