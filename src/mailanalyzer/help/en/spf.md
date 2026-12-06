---
title: SPF – the list of authorised servers
section: knowledge
order: 30
keywords: [SPF, Sender Policy Framework, server, IP address, authorised, softfail, Return-Path, envelope]
summary: >-
  A domain publishes which servers may send mail on its behalf. The receiving side checks
  whether the delivering server is on that list.
---

## In one sentence {#kurz}

SPF is a domain's public list of the servers allowed to send mail in its name.

## In everyday terms {#alltag}

A company leaves a list of its couriers at the reception desk. When a courier turns up with a
parcel "from the company", reception checks the list. Not on it? Then be careful.

One catch: reception only checks the sender on the **envelope**, not the letterhead.

## How it works {#wie}

[[diagram:spf]]

1. The domain publishes in DNS which servers may send for it.
2. A server delivers a message to the recipient. The recipient sees that server's **IP
   address** – its street number on the internet.
3. The recipient takes the domain from the return address (Return-Path, see
   [How an email travels](how-mail-travels#wie)) and looks up its list.
4. If the IP address is on it, the result is [[pill:pass]].

SPF has two weaknesses. It checks the return address, not the sender you see. And when a message
is forwarded, suddenly a server that isn't on the list sends it on. [DMARC](dmarc) together with
[DKIM](dkim) solves both.

## What you see in the app {#ergebnis}

The **Authentication** tab shows two results side by side: your provider's at delivery and the
app's **own check**. Below that, the SPF section shows which server was checked, for which
domain and against which record.

- [[pill:pass]] – the server is on the list.
- [[pill:fail]] – the domain says explicitly: this server must not send.
- [[pill:softfail]] – probably not allowed, but the domain doesn't want a hard rejection.
- [[pill:neutral]] – the domain makes no statement.
- [[pill:none]] – there is no list, or the delivering server couldn't be determined.
- [[pill:temperror]] – DNS didn't answer at that moment.
- [[pill:permerror]] – the domain's list is broken.

The traffic light doesn't use SPF on its own, only through [DMARC](dmarc).

[[shot:auth-spf|The SPF section in the Authentication tab]]

## What you should do {#tun}

An SPF result alone says little about the sender you see. Look at DMARC. A [[pill:fail]] on a
forwarded message is often harmless.

## For experts {#fachleute}

[[details:For experts]]
- RFC 7208. The app evaluates `check_host(IP, domain, sender)` with the domain from `MAIL FROM`
  (scope `mfrom`); with an empty envelope sender, `postmaster@<HELO>` (scope `helo`).
- The connecting IP is taken, in this order, from: `client-ip` of the provider's `Received-SPF`,
  `policy.iprev`/`smtp.remote-ip` from its `Authentication-Results` (both only when added inside
  the [trust boundary](mail-route#wie)), else the first hop from outside the trust boundary,
  and without a matching boundary the topmost Received header with a public IP ("heuristic").
  The method is shown under "Connecting IP". This guessed IP may come from the sender: an SPF
  `pass` on it does not confirm the sender for [DMARC](dmarc) alone.
- `MAIL FROM` comes from `Return-Path`, else from `Received-SPF`/`Authentication-Results`.
- Evaluated against the DNS at the time of the check (pyspf; results cached for 1 h, `temperror`
  for 10 min).
  When a message is re-analysed after an update and the connecting IP is unchanged, the old
  result is kept – changed records would otherwise produce a false `fail`.
- Also shown: rDNS (PTR) and whether it is forward-confirmed (FCrDNS).
- Typical `permerror` causes: more than 10 DNS lookups, several `v=spf1` records, syntax errors.
[[/details]]
