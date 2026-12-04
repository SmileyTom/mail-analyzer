---
title: How an email travels
section: knowledge
order: 10
keywords: [server, envelope, letterhead, Return-Path, From, DNS, delivery, sender, Received, SMTP]
summary: >-
  An email passes through several servers on its way to you. Like a letter, it has an envelope
  for the postal service and a letterhead for the reader – and the sender writes both.
---

## In one sentence {#kurz}

An email hops from server to server until it reaches your mailbox – and the sender shown at the
top is whatever the sender chose to write there.

## In everyday terms {#alltag}

Think of a letter. You drop it off at your post office. They take it to the post office in the
recipient's town, which puts it in the letterbox.

The **envelope** says where the letter is going and where to return it if it can't be delivered.
The **letterhead** says who wrote it. Nobody checks the letterhead. You could put "Tax Office"
at the top of any letter.

Email works the same way. That's why extra checks exist. The following articles explain them.

## How it works {#wie}

[[diagram:how-mail-travels]]

1. The sender's mail program hands the message to their provider's **outgoing server**.
2. That server looks up in **DNS** which server accepts mail for the recipient's address. DNS is
   the internet's public phone book. Every domain – the part after the @ – publishes its
   details there.
3. The outgoing server delivers the message to the recipient's **incoming server**. Sometimes
   there are more stops in between.
4. Each stop stamps a line on top of the message: when, from whom, to whom. These stamps are
   called "Received" (more in [The route of a message](mail-route)).
5. The message lands in the mailbox. Your mail program – or this app – picks it up from there.

A message carries two sender details:

- **Envelope** (Return-Path): the return address for error reports. You normally don't see it.
- **Letterhead** (From): the sender your mail program displays.

They may differ – for newsletters that's normal. DNS also tells you which servers may send for a
domain ([SPF](spf)), which key checks its seal ([DKIM](dkim)) and what its house rules are
([DMARC](dmarc)).

## What you see in the app {#ergebnis}

- At the top of every message you see how many stamps ("Received") and how many digital seals
  ("DKIM signatures") it carries.
- In the **Headers** tab, "Key headers" lists `From` (letterhead) and `Return-Path` (envelope),
  among others.
- The **Route** tab shows each stop of the journey, oldest first.
- In the **Authentication** tab, "DNS lookups" lists every answer from the DNS phone book with
  its time. That way a result can still be explained later.

[[shot:headers-tab|The Headers tab: From and Return-Path shown separately]]

## What you should do {#tun}

Nothing in particular. Just remember: the sender you see is only text at first. Whether it's
true is what the checks tell you – above all [DMARC](dmarc).

## For experts {#fachleute}

[[details:For experts]]
- Transport via SMTP (RFC 5321). `MAIL FROM` (envelope sender) and `RCPT TO` exist only in the
  protocol; the delivering server writes the envelope sender into the message as `Return-Path`.
  Bounces use an empty envelope sender (`<>`).
- Message format RFC 5322: `From`, `Sender`, `Reply-To`, `Date` and `Message-ID` are written by
  the sender and not checked in transit.
- Delivery via MX records; every hop prepends a `Received` header (trace field).
- The app stores each message byte for byte (SHA-256 addressed) and analyses that copy. Every DNS
  answer a check uses is stored with a timestamp (Authentication tab → DNS lookups).
- Uploaded messages have no provider context, see [Route](mail-route#fachleute).
[[/details]]
