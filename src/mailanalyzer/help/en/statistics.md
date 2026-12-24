---
title: Statistics
section: analysis
order: 80
keywords: [statistics, dashboard, traffic light per month, tricks, companies, DMARC, DKIM, SPF, sender domains, delivery time, storage]
summary: >-
  Statistics sum up all check results: how much fraud arrives, which companies are impersonated and
  how well your senders are protected.
---

**Statistics** in the top bar opens the overview. It uses the results of the app's own check (not
the provider's headers); uploaded messages are not counted.

## Filters {#filter}

At the top you choose:

| Field | Effect |
|---|---|
| Period | 7 days, 30 days, 90 days, 1 year or all |
| Mailbox | all or a specific one |
| Grouping | group senders by organisational domain (`example.com`) or by exact domain (`news.example.com`) |
| min. … messages | hide domains with only a few messages |
| Sort by | count, DMARC fail, without DMARC or findings |

Then **Apply**. Below are the key figures: messages, sender domains and the shares with DMARC pass,
fail and without DMARC.

[[shot:stats-dashboard|Statistics with the traffic light per month, “Most common tricks” and “Impersonated companies”]]

## The sections {#bereiche}

**Security situation**

- **Traffic light per month** – how many messages were red, yellow and green.
- **Most common tricks** – which [findings](tab-indicators) occurred how often.
- **Impersonated companies** – messages whose display name names a well-known company but that
  don't come from its domains.

**Authentication**

- **DMARC, DKIM and SPF over time** – the share of “pass” over time.
- **Protection level of senders** – which [DMARC policy](dmarc#policy) your senders publish;
  “reject” protects best. Frequent senders without protection are named.
- **DKIM keys** – key lengths; RSA below 2048 bits is considered weak.
- **Encryption in transit** – for how many messages [TLS](tls) was recognisable at the stops.

**Mailboxes**

- **When does mail arrive?** – weekday × time of day.
- **Delivery time** – typical, and the maximum for 9 out of 10 messages, according to the stations
  of the [route](tab-route).
- **Top senders** – with the share of newsletters and mailing lists; the
  [overview](newsletters#uebersicht) shows them one by one, with the button to unsubscribe.
- **Storage** – space per mailbox, independent of the period.

[[tip]]
The bars are links: a click shows the matching messages in the message list.
[[/tip]]

## Sender domains in detail {#domains}

At the very bottom is a table per sender domain with the shares of DMARC, DKIM and SPF, the
findings and the **third-party DKIM signers**: domains that sign messages but don't belong to the
sender domain – typical for sending services. Above it, a chart shows the DMARC results per month.
