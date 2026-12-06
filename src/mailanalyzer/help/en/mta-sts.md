---
title: MTA-STS, DANE and TLS-RPT
section: knowledge
order: 84
keywords: [MTA-STS, DANE, TLSA, DNSSEC, TLS-RPT, REQUIRETLS, TLS-Required, transport, enforce encryption]
summary: >-
  With MTA-STS and DANE a domain declares that mail to it may only be delivered encrypted.
  TLS-RPT collects reports about problems with that. The app looks this up for sender domains
  and the domains of your mailboxes.
---

## In one sentence {#kurz}

MTA-STS and DANE stop an attacker from simply switching off encryption between two mail
servers.

## An everyday picture {#alltag}

[TLS](tls) between mail servers is usually optional: if the other side does not offer
encryption, the message just travels in the clear. An attacker on the line can suppress the
offer. MTA-STS and DANE are a sign on the door: “Deliveries by armoured van only.”

## How it works {#wie}

- **MTA-STS** (RFC 8461): the domain publishes a DNS record `_mta-sts` and a policy on a web
  page: which mail servers are valid and whether TLS is required (`enforce`), only monitored
  (`testing`) or off (`none`).
- **REQUIRETLS / TLS-Required** (RFC 8689): the sender demands TLS all the way – or, with
  `TLS-Required: No`, explicitly allows delivery without it.

### DANE {#dane}

The domain puts the fingerprint of its server certificate into DNS (TLSA record, RFC 7672). It
only counts if the DNS answer is signed with DNSSEC.

### TLS-RPT {#tls-rpt}

The domain names an address where other servers send reports about failed encrypted deliveries
(RFC 8460).

Important: these rules apply to mail **to** the domain. For a sender domain they show how
seriously it takes encryption – they say nothing about whether a single message is genuine.

## What you see in the app {#ergebnis}

- The **Encryption** tab shows for every station whether it used TLS and whether the version
  is outdated (TLS 1.0/1.1, SSLv3).
- Below that, the checks of the **sender domain** and of the **domains of your mailboxes**:
  MTA-STS mode and whether the mail servers match the policy, DANE, TLS-RPT. For an address at a
  mail provider this is the provider's domain – it applies to every mailbox there and shows how
  well mail to you is protected on its way.
- The [statistics](statistics) count sender domains with MTA-STS, DANE and TLS-RPT.

[[shot:tab-crypto-transport|In the Encryption tab: TLS per station and the checks of the sender domain]]

If the sender domain requires TLS for mail it receives and this message passed a station
without recognisable TLS, a note says so. The rule does not apply to the domain's own outgoing mail –
the note is only a hint. These checks do not affect the traffic light.

### DANE “not checkable” {#nicht-pruefbar}

Only a DNS server that checks DNSSEC itself (a validating resolver) can confirm a TLSA record.
Without one in the settings the app shows “not checkable” instead of “missing”.

## Settings {#einstellungen}

Under **Settings › Features › Check encryption** every look-up can be switched off on its own.
The app asks once per domain and checks again after a week; it loads web pages over HTTPS only,
without redirects and only from public addresses.

## For experts {#fachleute}

[[details:For experts]]
- MTA-STS: TXT `_mta-sts.<domain>` with `v=STSv1`, policy from
  `https://mta-sts.<domain>/.well-known/mta-sts.txt` (at most 64 KB), MX names matched against
  the `mx:` patterns (`*.` stands for exactly one label).
- DANE: MX of the domain (up to three), TLSA `_25._tcp.<mx>` through the configured resolver
  with the DO bit; only an answer with the AD bit set counts. TLSA without AD: “without DNSSEC
  – does not count”.
- TLS-RPT: TXT `_smtp._tls.<domain>` with `v=TLSRPTv1`.
- Hop ratings come from the `Received` headers; below the [trust boundary](mail-route#wie)
  they were written by the sender and are unproven.
[[/details]]
