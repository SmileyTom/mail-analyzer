---
title: The traffic light
section: start
order: 20
keywords: [traffic light, red, yellow, green, grey, verdict, fraud, caution, looks fine, simple view, suspicious]
summary: >-
  In the simple view every message gets a colour: red for probable fraud, yellow for caution,
  green for looks fine. Here's when each colour appears and what to do about it.
---

The traffic light sums up every check on a message in a single colour. You see it as a dot in the
message list and at the top of the open message – there with the reasons in plain language.
“Learn more” under each reason expands the details.

[[shot:traffic-light-verdict|An open message in the simple view: red verdict with its reasons]]

The traffic light belongs to the [simple view](views#einfach). In the expert view you can add it
under [Settings → Appearance](/settings?tab=display) with “Show the traffic light in the expert
view as well”.

## Red – Probably fraud {#rot}

Red means: at least one strong sign of forgery or fraud. That is the case when

- **the sender isn't confirmed:** the message didn't come from a server the sender's domain
  authorised ([DMARC](dmarc) failed), and your provider didn't confirm it on arrival either. The
  sender address is then very likely [forged](spoofing).
- **the message poses as a well-known company:** the display name names a bank, a parcel service
  or an online shop, but the message comes from an entirely different domain (“Pretends to be … –
  but comes from …”). See [display name](phishing-tricks#display-name).
- **the content check finds something critical:** a link that shows one address and opens
  another, a form asking for a password, an attachment that is really a program, and similar
  tricks ([Indicators](tab-indicators)).
- **the message claims to be from your contact but is authenticated differently than usual:**
  mail from this address used to arrive confirmed, this one doesn't
  ([Address book](contacts#bewertung)).
- **a new sender looks deceptively like a known address,** say `examp1e.com` instead of
  `example.com` ([look-alike domains](phishing-tricks#lookalike)).

**What to do:** Don't reply, don't click links, don't open attachments, don't enter any data.
Move the message to junk or trash. If you're unsure whether the company really wrote to you, open
its website yourself from a bookmark or call them – never via links or numbers in the message.

## Yellow – Caution {#gelb}

Yellow means: something is unusual, but it isn't clear proof of fraud. Typical reasons:

- **The sender can't be confirmed reliably.** The domain publishes no DMARC policy, or the check
  wasn't possible. This also affects many genuine but poorly configured senders (see
  [cautious mode](#vorsichtig)).
- **Hints in the content,** such as shortened links or a newsletter service's click tracking.
- **The domain merely contains a company name,** like `bank-help.example` – confirmed, but does it
  really belong to the company?
- **Confirmed on delivery, can no longer be verified today.** Your provider confirmed the message
  when it arrived; re-checking it today fails. Senders change their keys regularly – for older mail
  this is normal.
- **Contradictory:** the app's own check is happy, but your provider did not confirm the sender on
  arrival. The provider saw the connection itself, so when in doubt the sender counts as
  unconfirmed.
- **Your contact signed differently than usual** – often a new mailing service, rarely an attack.
- **The [AI second opinion](ai-mcp#zweitmeinung) advises caution.**

**What to do:** Look closely. Are you expecting this message? Does the real sender address fit?
Does a link really go where it should? If in doubt, ask the sender through another channel.

## Green – Looks fine {#gruen}

Green means: the sender is confirmed (DMARC passed) and the app found nothing suspicious. The
message really comes from the domain it claims.

**What to do:** Read as usual. But green only tells you *who* sent the message – not whether the
content is true. A genuine but hacked sender can still send nonsense. Never give away passwords,
PINs or one-time codes by email.

## Grey – Being checked {#grau}

The check is still running in the background, usually for just a few seconds. The light stays grey
only as long as no red or yellow reason has turned up.

## Grey with arrow – Sent by you {#gesendet}

Your own sent mail – sent from the app, or in the "Sent" folder with one of your sender addresses –
never gets a red or yellow light because of its sender. It was not delivered to you, so there is
nothing for DKIM, SPF and DMARC to check. Many providers even store the copy before signing the
mail – our own check would then say "DMARC failed" although everything is fine. Findings in the
content (links, attachments) still show. These mails do not count in the statistics.

## Additional notes {#hinweise}

Alongside the reasons the verdict shows neutral information: whether the sender is in your address
book, and whether you've received confirmed mail from this address before or written to it
(“✓ known”). Below the name you always see the **real sender address**.

## Cautious mode {#vorsichtig}

The switch “Cautious: senders without confirmation (DMARC) yellow instead of green” is on by
default. Without it, an unconfirmed message turns green as long as nothing else stands out. Leave
it on if you set up the traffic light for someone else.

[[details:For experts: how the colour is decided]]
- Red for: an indicator of level “critical”, DMARC `fail` without a `pass` from your own provider
  on delivery, a brand name in the display name or the local part of the address with a foreign
  organisational domain, a contact deviation “mismatch”, a new sender with a look-alike domain
  (only in the open message and only with “Mark known senders”).
- Yellow for: an indicator of level “hint”, contact “changed”, AI verdict “caution” or
  “suspicious”, a confirmed domain that merely contains the brand name, own check `pass` against
  provider `fail`, DMARC `fail` against provider `pass`, and in cautious mode every message without
  confirmed DMARC.
- The age of a message is measured from its delivery time at the provider, never from the `Date:`
  header, which the sender writes.
- The list uses a quick rating without the comparison against known domains; the light in the open
  message can therefore be stricter.
- The AI can only make the light more cautious, never greener.
[[/details]]

[[warn]]
The traffic light is an aid, not a guarantee. It checks the technology and typical tricks – it
won't always spot a cleverly worded scam sent from a genuine, hacked account.
[[/warn]]
