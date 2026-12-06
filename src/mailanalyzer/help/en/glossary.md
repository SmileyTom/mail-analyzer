---
title: Glossary
section: knowledge
order: 120
keywords: [glossary, terms, dictionary, A-Z, definitions, jargon]
summary: >-
  The key terms of email security from A to Z, each in a sentence or two – with a link to the
  full article.
---

The key terms from A to Z. Follow the link to read the full article.

- **Alignment** – The domain checked by SPF or DKIM has to match the sender you see.
  → [DMARC](dmarc#alignment)
- **ARC** – A chain of seals with which forwarders and mailing lists confirm how a message
  reached them. → [ARC](arc)
- **Attachment** – A file sent along with a message. Programs, macros and password-protected
  archives are typical hiding places for malware. → [Phishing tricks](phishing-tricks#attachments)
- **Authentication-Results** – The header in which a receiving server records its check results.
  Only your own provider's is reliable. → [Route](mail-route#wie)
- **BIMI** – A way for companies to have their logo shown next to their messages. → [BIMI](bimi)
- **Display name** – The freely chosen name in front of the address, such as "Customer Service".
  → [Phishing tricks](phishing-tricks#display-name)
- **DKIM** – A digital seal showing that the sealed parts weren't changed in transit and that
  this domain vouches for the message. → [DKIM](dkim)
- **DMARC** – A domain's house rule: the sender you see must be confirmed by SPF or DKIM.
  → [DMARC](dmarc)
- **DNS** – The internet's public phone book. Domains publish their servers, keys and rules
  there. → [How an email travels](how-mail-travels#wie)
- **Domain** – The part of an email address after the @, such as `example.org`.
  → [How an email travels](how-mail-travels)
- **Headers** – The technical lines at the start of every message: sender, recipients, date,
  stamps, check results. → [How an email travels](how-mail-travels)
- **HELO** – The name a server introduces itself with when delivering. It can be chosen freely.
  → [Route](mail-route#fachleute)
- **Hop** – One stop on a message's route. → [Route](mail-route)
- **IP address** – A computer's street number on the internet. → [SPF](spf#wie)
- **Look-alike domain** – A domain that looks confusingly like a well-known one.
  → [Phishing tricks](phishing-tricks#lookalike)
- **Macro** – A small program inside an Office file. Never enable macros from emails.
  → [Phishing tricks](phishing-tricks#attachments)
- **Phishing** – Fraudulent messages after passwords, money or personal data.
  → [Phishing tricks](phishing-tricks)
- **Policy** – A domain's DMARC rule: none, quarantine or reject. → [DMARC](dmarc#policy)
- **Provider** – The company running your mailbox. Its incoming server is the trust boundary.
  → [Route](mail-route#wie)
- **PTR / reverse DNS** – The name registered in DNS for an IP address. Mail servers without one
  are unusual. → [Route](mail-route#fachleute)
- **Punycode** – The technical spelling of domains with special characters (starts with `xn--`).
  Abused for look-alikes. → [Phishing tricks](phishing-tricks#lookalike)
- **Received** – The stamp every stop puts on top of a message. → [Route](mail-route)
- **Remote content** – Images and other parts loaded from the internet when a message is opened.
  → [Tracking](tracking)
- **Reply-To** – An address replies should go to when it differs from the sender.
  → [Phishing tricks](phishing-tricks#reply-to)
- **Return-Path** – The return address on the message's "envelope". SPF checks its domain.
  → [How an email travels](how-mail-travels#wie)
- **Selector** – The name under which a domain stores a particular DKIM key in DNS.
  → [DKIM](dkim#fachleute)
- **Sender (From)** – The sender your mail program shows. The sender writes it in.
  → [Spoofing](spoofing)
- **SPF** – The public list of servers allowed to send for a domain. → [SPF](spf)
- **Spoofing** – Forging a sender. → [Spoofing](spoofing)
- **TLS** – Encryption of the connection between two servers. → [TLS](tls)
- **Tracking pixel** – An invisible image that tells the sender a message was opened.
  → [Tracking](tracking)
- **Trust boundary** – The point from which information is reliable: your provider's incoming
  server. → [Route](mail-route#wie)
- **URL shortener** – A service that makes long links short and hides the target on the way.
  → [Phishing tricks](phishing-tricks#links)
- **VMC** – A mark certificate: an authority confirms that a logo belongs to the brand behind the
  domain. → [BIMI](bimi)
