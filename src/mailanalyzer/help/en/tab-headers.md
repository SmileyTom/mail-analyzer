---
title: The Headers tab
section: analysis
order: 50
keywords: [headers, From, Reply-To, Return-Path, Message-ID, order, decoded, Authentication-Results]
summary: >-
  Every header line of the message in its original order, the important ones first. Encoded values
  are shown readably alongside.
---

Headers are the details above the actual message: sender, recipients, subject, date, but also the
traces left by servers and the check results. The **Headers** tab shows them in two parts.

## Key headers {#wichtige}

At the top are the header lines that usually matter for judging a message, already decoded:
`From`, `Sender`, `Reply-To`, `Return-Path`, `To`, `Cc`, `Date`, `Message-ID`, the check results
(`Authentication-Results`, `Received-SPF`), the DKIM signatures, newsletter unsubscribe details
(`List-Unsubscribe`) and – if present – the IP of the sender's computer (`X-Originating-IP`).

If `Reply-To` or `Return-Path` differs from `From`, that isn't automatically fraud, but it's worth a
look (see [reply-to](phishing-tricks#reply-to)).

## All headers {#alle}

Below that are **all** header lines in their original order, numbered. At the top is what was added
last – usually by your provider – at the bottom what the sender wrote.

- Check headers (`Authentication-Results`, `DKIM-Signature`, `ARC-…`, `Received-SPF`) are
  highlighted.
- Encoded values (such as accented characters in the subject, `=?UTF-8?…?=`) appear below with
  **→** in readable form.

[[tip]]
The order of the header lines is a kind of fingerprint of the sending system. To compare a message
with a genuine one from the same sender, use [Compare](report-compare#vergleich) – it also tells you
whether the order matches.
[[/tip]]

To see the header lines without any processing, open the [Raw](tab-structure#rohdaten) tab.
