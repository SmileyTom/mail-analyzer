---
title: The route of a message
section: knowledge
order: 90
keywords: [route, Received, hop, stop, trust boundary, HELO, rDNS, PTR, provider]
summary: >-
  Every stop stamps the message. You can only trust the stamps from your provider's incoming
  server onwards – everything before that is in the sender's hands.
---

## In one sentence {#kurz}

The route shows every stop a message made, but only the stamps from the point it entered your
provider are reliable.

## In everyday terms {#alltag}

A parcel carries a label from every sorting centre. You can believe the label from your own post
office – you deal with them directly. The earlier labels could have been stuck on by the sender
beforehand to fake where the parcel came from.

## How it works {#wie}

[[diagram:mail-route]]

Every server the message passes through adds a stamp ("Received") **on top**: whom it got the
message from, when and how. So the oldest stamp is at the very bottom.

The **trust boundary** is your provider's incoming server. It saw the connection itself and
noted which address the message really came from. Everything below was written by some other
server – or by the sender.

That means:

- your provider's stamps: reliable.
- the stamps before that: the sender's claims, impossible to verify.

Your provider's check results ("Authentication-Results") also count only if they sit above this
boundary. Below it they could be forged.

## What you see in the app {#ergebnis}

The **Route** tab lists the stops in a table, oldest first: time, wait, from whom, to whom and
encryption.

- Your provider's servers carry the label "Provider".
- "Entry at the provider" marks the stop where the message arrived from outside.
- "Sender according to trust boundary" marks the server the app checked for [SPF](spf).
- Notes above the table point out anomalies, for example: timestamps running backwards, a stop
  pretending to be your provider's server, the message date lying after the first stamp, a
  server without a reverse name in DNS.

For uploaded messages the app doesn't know your provider. It then uses the topmost stamp with a
public address. That line can be forged; that is why for uploaded messages only a valid seal
([DKIM](dkim)) confirms the sender, SPF alone does not.

[[shot:route-tab|The Route tab with the provider entry marked]]

## What you should do {#tun}

Usually nothing. The interesting stop is "Entry at the provider": does the server named there
fit the claimed sender? Notes below the summary are a reason to look more closely – but no proof
on their own.

## For experts {#fachleute}

[[details:For experts]]
- Trust boundary: host patterns of the provider preset (glob, e.g. `*.example.net`), extendable
  per account (`trust_boundary`). A hop counts as internal if the connecting IP is private or
  the rDNS name logged by the provider matches a pattern – never the HELO, which the client
  chooses freely.
- Some providers write an IP address or an internal name without a dot into their topmost
  stamps (`by 2002:a05:…`, `by p00-icloudmta-…`). Such hops at the very top count as internal
  when they themselves came from inside (local delivery, private IP, rDNS matching a pattern, or
  an internal name that is exactly the server of the hop below).
- Connecting IP for SPF: `Received-SPF`/`Authentication-Results` inside the boundary, else the
  first hop from outside; without a matching boundary, the topmost public IP ("heuristic", a
  guess) – a DMARC `pass` through SPF alone then does not count as confirmed.
- Detected anomalies: timestamps more than 60 s backwards, delays over 1 h, more than 15 hops,
  `Date` more than 15 min after the first Received or more than 24 h before it. At the entry hop:
  HELO is an IP, HELO without a dot, HELO matching the provider pattern with a foreign rDNS, no
  rDNS logged, HELO and rDNS in different organisational domains, no recognisable TLS.
- rDNS (PTR) with FCrDNS check is shown in the SPF section of the Authentication tab.
- Mail via your own forwarder: add its hosts to the account's trust boundary, or the forwarder
  will be checked as the sender.
[[/details]]
