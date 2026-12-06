---
title: TLS – encryption in transit
section: knowledge
order: 80
keywords: [TLS, encryption, transport, STARTTLS, ESMTPS, eavesdropping, MTA-STS, DANE]
summary: >-
  TLS encrypts the connection between two servers so nobody listening on the line can read along.
  The app shows what the servers wrote about it into the message – nothing more.
---

## In one sentence {#kurz}

TLS encrypts the link between two servers, but says nothing about whether the sender is genuine.

## In everyday terms {#alltag}

Anyone who handles a postcard can read it. A letter in a locked security van, not so much. TLS is
the security van – but only between two depots. Inside each depot the letter is unloaded and lies
there in the open.

## How it works {#wie}

[[diagram:tls]]

When two servers connect, they agree on encryption. After that, nobody merely listening on the
line can read along. Protection against an attacker who actively steps in only comes when the
receiver requires it with [MTA-STS or DANE](mta-sts).

TLS does **not**:

- confirm the sender. Fraudsters encrypt too.
- protect the message on the servers themselves, where it is stored readable.
- prove that every stop encrypted the next leg. You only have each stop's own word for it.

## What you see in the app {#ergebnis}

The app only reads what the servers wrote into their stamps ("Received"):

- In the **Route** tab, the "Protocol / TLS" column shows the TLS version for each stop, if it
  was recorded.
- The summary above the route counts internet stops without recognisable TLS.
- If the message reached your provider without recognisable TLS, a note says so.
- The [statistics](statistics) show under "Encryption in transit" for how many messages TLS was
  recognisable at all, at some or at no stops.

- The **Encryption** tab rates every stop (good, outdated, no recognisable TLS) and shows whether the sender
  domain and the domains of your mailboxes use [MTA-STS, DANE and TLS-RPT](mta-sts).

TLS doesn't affect the traffic light. The app doesn't check the servers' certificates.
End-to-end encryption (S/MIME, OpenPGP) is explained on [S/MIME and OpenPGP](e2e).

[[shot:tab-crypto-transport|TLS per station in the Encryption tab]]

[[shot:stats-tls|The statistics card "Encryption in transit"]]

## What you should do {#tun}

For the question "genuine or fraud?" there's nothing to do here. Missing TLS at one stop points
to outdated technology, not to forgery.

## For experts {#fachleute}

[[details:For experts]]
- TLS version and cipher are read from the `Received` header text (e.g. `TLSv1.3`, `cipher=…`),
  and protocols `ESMTPS`/`ESMTPSA` (RFC 3848) count as "TLS (according to protocol)".
- Only hops with a public IP are counted; internal relays don't.
- Anything below the [trust boundary](mail-route#wie) comes from the sender and is unproven.
- Outdated means SSLv3, TLS 1.0 or 1.1. `TLS-Required: No` (RFC 8689) is shown.
- MTA-STS, DANE and TLS-RPT are looked up per domain (can be switched off), see
  [here](mta-sts#fachleute).
- Not checked: certificate chains of the servers involved.
[[/details]]
