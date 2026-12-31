---
title: How the analysis works
section: analysis
order: 10
keywords: [analysis, check, re-check, provider, own check, privacy, links, DNS, trust boundary, late check]
summary: >-
  What the app checks on every message, where the results come from, and why no link is ever
  opened. Plus the difference between your provider's check and the app's own.
---

## What is checked {#was}

Every message that arrives or is uploaded is checked in the background – usually within seconds.
While that runs, the traffic light is grey (“Being checked”).

| Area | Question | Result in tab |
|---|---|---|
| Sender authentication | Does the message really come from the sender's domain? ([SPF](spf), [DKIM](dkim), [DMARC](dmarc), [ARC](arc)) | [Authentication](tab-auth) |
| Brand logo | May the domain show a verified logo? ([BIMI](bimi)) | [Authentication](tab-auth#bimi) |
| Route | Which servers did it pass, with [encryption](tls)? Anything odd? | [Route](tab-route) |
| Content | Deceptive links, dangerous attachments, fake sender names? ([tricks](phishing-tricks)) | [Indicators](tab-indicators) |
| Contacts | Is a contact confirmed as usual? | [Address book](contacts#bewertung) |

All of this together makes the [traffic light](traffic-light). How a message gets from the sender
to you in the first place is explained in [How mail travels](how-mail-travels).

## Your provider's check and the app's own {#provider-vs-eigene}

Your mail provider already checks every message on arrival and writes the result into a header line
(`Authentication-Results`). The app does two things:

1. It **reads your provider's result** – but only if it really comes from your provider. A sender
   can fake such lines too; the app trusts only those added by your provider's servers (the
   so-called trust boundary).
2. It **checks again itself** – with the sender's DNS records at the time of the check, so for
   new messages right after they arrive.

Both results appear side by side in the [Authentication](tab-auth#vergleich) tab; differences are
marked. The traffic light uses both: if your provider confirmed a message on arrival and the app's
own check fails today, it turns yellow rather than red.

### Why old messages sometimes show “fail” {#nachtraeglich}

Senders replace their signing keys regularly and change their SPF records. If the app checks a
message days or years after delivery – say during the first sync of an old mailbox – the old key is
often gone. DKIM then shows “fail” although the message was valid on arrival. The app points this
out (“Checked afterwards”, from 30 days after delivery). The traffic light then relies on your
provider's result at delivery; without one, a “fail” turns yellow instead of red – not confirmed,
but no evidence of forgery either. The app measures the age from the delivery time at your
provider, never from the date the sender writes into the message.

## Re-checking {#neu-pruefen}

In the Authentication tab, **Re-check now** repeats the whole analysis of this message at once.
That's useful when a DNS server was temporarily unreachable ([[pill:temperror]]) or a sender has just
fixed their records. For very old messages a new attempt won't fix the key problem.

## Privacy during checks {#datenschutz}

- **Links are not visited during the check.** The app only reads what's in the message. The
  only exception: [one-click unsubscribe](newsletters), after you confirm it. Even the question
  before [opening a link](views#links) only shows the target.
- **Attachments are never run** or sent anywhere.
- **Images from the internet** (often [tracking pixels](tracking)) stay blocked until you click
  “Load remote content”. The message is displayed sealed off; scripts never run.
- **DNS:** for SPF, DKIM, DMARC and BIMI the app looks up public DNS records. Every answer is stored
  with its time so a result can be explained later.
- **Brand logos** are fetched by the app itself, once per sender domain and not tied to any message
  – the sender doesn't learn whether you open their mail.
- **AI** is only asked when you trigger it ([AI & MCP](ai-mcp)).

[[details:For experts: the trust boundary]]
The trust boundary is the list of your provider's server names. The app ships it for well-known
providers; for your own servers or forwarders it can be extended per mailbox in `config.yaml`
(`trust_boundary`). It also determines the connecting IP for the SPF check: the first server outside
that boundary. Uploaded messages lack this context; there the app takes the first public server on
the route.
[[/details]]
