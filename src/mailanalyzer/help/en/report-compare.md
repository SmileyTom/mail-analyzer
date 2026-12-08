---
title: Report and comparison
section: analysis
order: 70
keywords: [report, PDF, print, report abuse, share, compare, comparison, two messages, header order]
summary: >-
  The report sums up a message's analysis for passing on – without its content. The comparison puts
  two messages side by side.
---

## Report {#bericht}

**Report** in the **⋯** menu (More actions) at the top right of an open message opens a summary in a new tab. It contains:

- the [traffic light](traffic-light) verdict,
- the sender and key headers,
- the [authentication](tab-auth) results with every DKIM signature,
- the [route](tab-route) of the message,
- the [findings](tab-indicators), every link with its visible text and target,
- the attachments with checksum,
- all headers.

**The message text is not included.** So you can pass the report on to your bank, your IT team or
a reporting office without revealing anything personal.

- Save it as a PDF with your browser's **Print**.
- **Save the report as an HTML file** in the same menu downloads it as a file.

[[tip]]
Anyone who needs to check the message themselves needs the original: use
[Forward as attachment](compose#antworten) or **Download .eml** in the **⋯** menu.
[[/tip]]

## Comparing two messages {#vergleich}

Select exactly two messages in the list and click **Compare** in the
[action bar](selection#vergleichen). The page shows both side by side:

| Section | What you see |
|---|---|
| Authentication | DKIM, SPF, DMARC, ARC and findings of both messages, own check and provider each |
| DKIM signatures | who signed with which key |
| Headers | equal, different or only in one message – “differences only” is preselected |
| Header order | identical or different – a typical fingerprint of the sending system |
| Route | the stations of both messages |
| MIME parts | the structure |

[[shot:compare-view|Comparing two messages with “differences only”]]

This quickly tells you whether a suspicious invoice really comes from the same system as last
month's genuine one: a fake usually differs in signature, route and the order of the headers.
