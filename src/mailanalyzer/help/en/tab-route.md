---
title: The Route tab
section: analysis
order: 40
keywords: [route, Received, hop, server, path, TLS, delay, entry, trust boundary, rDNS, HELO]
summary: >-
  Which servers the message passed, how long it took and whether it was encrypted on the way – with
  notes on anything odd.
---

Every server a message passes writes a `Received` line into it. The **Route** tab puts these lines
in chronological order – the first server at the top, your provider at the bottom. What happens
along the way is explained in [The route of a message](mail-route).

[[shot:tab-route|The Route tab with five stations, one marked “Entry at the provider”]]

## The table {#tabelle}

| Column | Content |
|---|---|
| # | order |
| Time | when the station accepted the message |
| + | seconds since the previous station |
| From | the name the delivering server gave (HELO), its name according to DNS (rDNS) and its IP; “(internal)” for private addresses |
| To | the receiving server; “Provider” marks your provider's servers |
| Protocol / TLS | transfer type and [encryption](tls) |

Above it is a summary: the number of stations, the total time, and how many public stations had no
recognisable encryption.

## Entry at the provider {#einlieferung}

The most important row is where the message reached your provider. It is marked:

- **Entry at the provider** – the server that handed the message to your provider,
- **Sender according to trust boundary** – the same server, when the app determined it from your
  provider's known server names; the [SPF check](tab-auth#spf) uses its IP.

Everything above this row was written by the sender or an intermediate server – it can be faked.
Everything below it comes from your provider.

## Route anomalies {#auffaelligkeiten}

Notes appear above the table when something doesn't add up, for example:

- a timestamp earlier than the previous station's (wrong clock or inserted line),
- long delays (queue, greylisting, another delivery attempt),
- an unusually large number of stations,
- the date in the message is well after the first arrival – or long before it,
- at the entry: no reverse DNS, an incomplete server name, a server name posing as your provider's,
  or no encryption.

Single notes are often harmless. Together with an unconfirmed sender they're worth a closer look.

## Timeline {#zeitleiste}

Below the table a bar shows where delivery time was spent: at the sender, on the way to the
provider, at the provider and into the mailbox. Recognisable causes are listed below it, such as
**greylisting** (the receiving server deliberately rejects the first attempt, the second follows
after 4–30 minutes), a queue at the sender or a late submission. The times come from the
servers' stamps; anything before the [trust boundary](mail-route#wie) is unproven.

**Raw Received headers** shows the original lines, to expand.

[[tip]]
Forwarded messages have more stations, and the forwarder's checks are in the [ARC](arc) chain. See
[ARC in the Authentication tab](tab-auth#arc).
[[/tip]]
