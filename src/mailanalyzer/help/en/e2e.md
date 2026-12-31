---
title: S/MIME and OpenPGP – end to end
section: knowledge
order: 82
keywords: [S/MIME, OpenPGP, PGP, GnuPG, encrypted, signed, signature, certificate, Autocrypt, WKD, EFAIL, header protection]
summary: >-
  End-to-end encrypted mail can only be read by someone who has the recipient's key; signed mail
  shows that the
  content is unchanged. The app recognises both, checks signatures and warns about weak
  methods.
---

## In one sentence {#kurz}

Encryption protects the content all the way; a signature confirms it comes unchanged from the
owner of the key.

## An everyday picture {#alltag}

[TLS](tls) is the armoured van between two stations – inside each station the letter lies
open. End-to-end encryption is a safe only the recipient can open. A signature is a seal with
the sender's personal stamp.

## How it works {#wie}

There are two common methods that do not talk to each other:

- **S/MIME** uses certificates issued by a certificate authority – much like websites. The
  certificate travels inside every signed message.
- **OpenPGP** uses keys people create themselves. Who owns a key has to be learned another way,
  for example from the domain's Web Key Directory (WKD).

To encrypt, the message is wrapped for each recipient with their public key. To sign, the
sender computes a checksum of the content and signs it with their private key.

## What you see in the app {#ergebnis}

- Next to the subject: 🔒 **encrypted**, ✓ **signed** (valid and confirmed), **signed, not
  confirmed** or ✗ **signature invalid**.
- The **Encryption** tab shows the method, recipients (key IDs or certificate serial numbers),
  algorithms, signature status and notes.
- The [statistics](statistics) count encrypted and signed messages.

[[shot:tab-crypto|The Encryption tab: encrypted to two recipients, hidden subject and the sender's Autocrypt key]]

The analysis only sees for whom and how the message was encrypted – it does not read the content.
With [encryption](encryption) switched on, the app decrypts a mail to you only when you open it,
and only for you ([reading encrypted mail](encryption#lesen)).

### When is a signature confirmed? {#bestaetigt}

- **S/MIME:** the signature matches, the certificate leads to a known certificate authority,
  was valid at delivery, is issued for e-mail and names the sender address.
- **OpenPGP:** the signature matches, and the key comes from the sender domain's Web Key
  Directory and is certified for the sender address. A key that only came with the message
  (Autocrypt header, attachment) proves nothing – anyone can attach one.

### Notes {#hinweise}

- **Weak methods:** RSA below 2048 bits, 3DES, SHA-1, OpenPGP without integrity protection.
- **EFAIL pattern:** an encrypted part between unencrypted HTML parts. Attackers use this to
  send decrypted text out through a link.
- **Only partly protected:** one part is signed, another is not – often a mailing list footer.
- **Subject visible:** the subject of an encrypted message is not encrypted.

## Header protection {#kopfzeilen}

Normally subject and sender are not protected. With RFC 9788 they are repeated inside the
signed or encrypted part; outside there is often just “...” or “[...]”. If the protected sender differs
from the visible one, the app warns.

## And the traffic light? {#ampel}

An **invalid** signature, or a signer who is not the sender, turns the light yellow. A
**valid** signature shows up as a good reason but never changes the colour: it does not replace
the check of the sending server ([DMARC](dmarc)).

## What you should do {#tun}

Usually nothing. If a signature is invalid, ask the sender through another channel. With an
EFAIL pattern, do not decrypt the message in a mail program that loads external content.

## For experts {#fachleute}

[[details:For experts]]
- Recognised: PGP/MIME (RFC 3156), inline PGP, `Autocrypt:`, attached keys, S/MIME (RFC 8551)
  `multipart/signed` and `application/pkcs7-mime` with `signed-data`, `enveloped-data`,
  `authEnveloped-data`.
- OpenPGP signatures v4 and v6 (RFC 9580): RSA, ECDSA P-256/384/521, EdDSA/Ed25519.
  Post-quantum methods (RFC 9980) are named but not checked.
- S/MIME chains are checked against the system's root certificates, optionally with own roots
  (Settings › Features); the reference time is the delivery.
- The signature covers the exact text of the MIME part; it is checked on the original bytes.
- WKD look-up (can be switched off, off on new installations): advanced and direct method,
  HTTPS only, no redirects, result cached for a week.
[[/details]]
