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

- **the sender isn't confirmed:** neither a valid seal ([DKIM](dkim)) nor an authorised server
  ([SPF](spf)) confirms the sender's domain ([DMARC](dmarc) failed), and your provider didn't
  confirm it on arrival either. The sender address may then be [forged](spoofing) – very likely
  so if the domain asks for such mail to be rejected.
- **the message poses as a well-known company:** the display name names a bank, a parcel service
  or an online shop, but the message comes from an entirely different domain (“The sender name
  names … – but the address belongs to …”). See [Well-known companies in the name](spoofing#marken).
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
  wasn't possible (for example because the sender's DNS did not answer). This also affects many
  genuine but poorly configured senders (see [cautious mode](#vorsichtig)).
- **Sender not reliably confirmed:** DMARC passes through SPF only, and the app does not reliably
  know the server that delivered the message – for uploaded messages or without a matching
  [trust boundary](mail-route#wie). That line may come from the sender; only a valid seal
  confirms it then.
- **Hints in the content,** such as shortened links or a newsletter service's click tracking.
- **The domain merely contains a company name,** like `bank-help.example` – confirmed, but does it
  really belong to the company?
- **The sender uses the name of one of your contacts but writes from another address.** Every sender
  enters the name themselves; only the address is checked. The rule applies to names of at least two
  words and to contacts with an address you have seen; additions around the name (“Anna Berg via …”)
  change nothing. It does not apply to addresses you have written
  to, to your own, to the contact's domains and to another mailbox at the contact's own, confirmed
  domain (not at providers where anybody gets a mailbox). If the address belongs to the contact, add it
  in the [address book](contacts).
- **The sender's domain carries another domain in its name but belongs to somebody else,** like
  `bank.example.fremd.example`. Who a domain belongs to is decided by its end – here `fremd.example`. The rule
  applies to domains you know (confirmed mail on two days, or you wrote there), to the domains of your
  contacts and to the domains of well-known companies.
- **Confirmed at delivery.** Your provider confirmed the message when it arrived; the own check
  does not come to the same result. If it ran long afterwards, that is normal – senders change
  their keys regularly; if it ran right away, a DNS problem is a common cause.
- **Checked long after delivery.** DMARC fails, but the own check ran more than 30 days after
  delivery and your provider left no result. The sender may have changed its keys since – not
  confirmed, but no evidence of forgery either.
- **Contradictory:** the app's own check is happy, but your provider did not confirm the sender on
  arrival. The provider saw the connection itself, so when in doubt the sender counts as
  unconfirmed.
- **Your contact signed differently than usual** – often a new mailing service, rarely an attack.
- **The [AI second opinion](ai-mcp#zweitmeinung) advises caution.**

**What to do:** Look closely. Are you expecting this message? Does the sender address fit?
Does a link really go where it should? If in doubt, ask the sender through another channel.

## Green – Looks fine {#gruen}

Green means: the app found nothing suspicious. In [cautious mode](#vorsichtig) (the default) the
sender is also confirmed ([DMARC](dmarc) passed): the message comes from the domain it claims.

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
book, and whether you've written to this address before or received confirmed mail from it on
at least two different days (“✓ known”). Below the name you always see the **sender address** – the address behind the
display name. Whether it is genuine is what the sender confirmation tells you.

**First contact:** a line below the sender says when the app has no earlier message from this address.
New does not mean suspicious, so the note does not change the traffic light. It helps you look more
closely when a message acts as if you knew each other. If you have received confirmed messages from the
same domain before, and this one is confirmed too, the note says so – except for the big free mail
domains, where anybody can get an address. It does not appear for contacts and for addresses you have
written to.

## Cautious mode {#vorsichtig}

The switch “Cautious: senders without confirmation (DMARC) yellow instead of green” is on by
default. Without it, an unconfirmed message turns green as long as nothing else stands out. Leave
it on if you set up the traffic light for someone else.

[[details:For experts: how the colour is decided]]
- Red for: an indicator of level “critical”, DMARC `fail` without a `pass` from your own provider
  on delivery (except when checked late, see below), a provider `fail` with an own
  `none`/`temperror`, a brand name in the display name or the local part of the address with a
  foreign organisational domain, a contact deviation “mismatch”, a new sender with a look-alike
  domain (in the list and in the open message; the switch “Mark known senders” only hides the
  “known” note).
- Yellow for: an indicator of level “hint”, contact “changed”, AI verdict “caution” or
  “suspicious”, a confirmed domain that merely contains the brand name, own check `pass` against
  provider `fail`, an own `fail`/`none`/`temperror` against provider `pass`, DMARC `fail` without a
  provider result when DKIM was checked more than 30 days after delivery, and in cautious mode
  every message without confirmed DMARC – including a `pass` through SPF alone on a guessed
  connecting IP (no matching trust boundary).
- The age of a message is measured from its delivery time at the provider, never from the `Date:`
  header, which the sender writes; the time of the check is the last DKIM check, not a later
  analysis update.
- The list and the open message use the same rules.
- The AI can only make the light more cautious, never greener.
[[/details]]

[[warn]]
The traffic light is an aid, not a guarantee. It checks the technology and typical tricks – it
won't always spot a cleverly worded scam sent from a genuine, hacked account.
[[/warn]]
