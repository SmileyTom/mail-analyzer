---
title: Encrypted mail – your keys
section: running
order: 35
keywords: [encryption, encrypt, OpenPGP, PGP, key, key ring, emergency code, passkey, PRF, strict, emergency access, Autocrypt, fingerprint, post-quantum]
summary: >-
  The app creates an OpenPGP key for each of your sender addresses. Users of this app then read
  and write encrypted mail to each other – in the simple view without doing anything.
---

## In one sentence {#kurz}

With encryption switched on, each of your addresses has its own key, and mail between the users of
this app cannot be read on the way or by the mailbox provider.

## In everyday terms {#alltag}

Your public key is an open padlock you hand to everyone. Whoever writes to you locks the mail
with it. Only your private key unlocks it – and that is kept safe in your **key ring** in the app.

## In the simple view {#einfach}

There is nothing to do. When you sign in with your password the app creates your key ring and a
key for every sender address. **Settings → Encryption** then shows a single sentence with a tick.

All users of this app know your public key automatically. Other programs learn it from your mail
(Autocrypt) if the admin has switched that on.

## Your keys {#schluessel}

In the expert view you see for each sender address:

- the **fingerprint** in groups of four – your correspondent can use it to check they have the
  right key (read it out on the phone, for example),
- **Download public key** as an `.asc` file for other programs,
- **Revoke**: the key is no longer published. Old mail stays readable, new mail to you goes to a
  new key.
- **Create new key**, optionally as a **post-quantum key** (OpenPGP v6) if the admin allows it.
  Older programs cannot read it yet.

## Protecting your keys {#schutz}

The private keys are stored encrypted in the database. The **protection level** decides what
opens them:

| Protection level | Who opens the keys? | To remember | Suits |
|---|---|---|---|
| **Standard** | the app with its own key (`secret.key`) | nothing | most people, especially in the simple view |
| **Strict** | only your password, a passkey or your emergency code | keep the emergency code | anyone who does not want to show everything to the server operator |

With **Strict**, even someone with access to the server and the database cannot read your
encrypted mail. In exchange only your sign-in opens the keys – a session started without the
password (for example with a passkey that has no PRF) leaves them **locked**, and the page offers
to unlock them with password, passkey or emergency code.

[[warn]]
With **Strict**: without password, passkey and emergency code your encrypted mail is lost – the
admin can only rescue it with the [emergency access](#notfallzugang) if it was switched on for you.
[[/warn]]

To switch: **Settings → Encryption → Protect strictly** (with your password), and back with
**Switch to standard**. Both ask for a [security factor](app-security#erneut-anmelden), like all
sensitive steps.

## The emergency code {#notfall-code}

A code of 30 characters in six groups of five that opens your keys when password and passkey are
missing. It is shown **only once**: print it or store it in your password manager. A new code
makes the old one invalid. Case, spaces and hyphens do not matter when you type it.

As long as there is no emergency code with **Strict**, a notice at the top of the page reminds you.

## Passkeys as keys {#passkey}

Passkeys with **PRF** support (for example iCloud Keychain, Google Password Manager, newer security
keys) can open your keys themselves – signing in with only a passkey then also unlocks strict
protection. Confirm a passkey once for this under **Add passkey as a key**. If you remove the
passkey in the [security settings](app-security#faktoren), it loses this role as well.

## Changing your password {#passwort}

When you change your password under Settings → Security, the new password opens the keys from then
on. If an admin resets your password, a strictly protected key ring stays locked until you open it
with the emergency code or a passkey.

## For admins {#admin}

Under **Settings → Encryption → For this installation**:

| Setting | Effect |
|---|---|
| Switch encryption on | keys for all users, read and send encrypted |
| Create keys automatically | at sign-in, for every own sender address |
| Allow post-quantum keys | users of the expert view may create v6 keys |
| Key protection | Standard or Strict for new key rings |
| Users may choose strict protection | without it everyone stays on Standard |
| Allow emergency access by admins | see below; off by default |
| Encrypt automatically | when a key is known for every recipient |
| Send own key along (Autocrypt) | the recipients' programs learn the key |
| Encrypt the subject too | on the way the subject is only “...” |
| Store decrypted text for search | otherwise decrypted only when opened, not searchable |
| AI assistant and MCP may see decrypted content | otherwise encrypted mail stays closed to the AI |

`MA_ENCRYPTION=off` in the `.env` switches everything off, whatever is set here.

### Emergency access {#notfallzugang}

If allowed, an admin can switch it on **per user**. The user sees this on their page. It is set up
the next time the user unlocks their keys: the app then adds a copy of the key ring that only the
admin's key opens.

**Restore** opens a strictly protected key ring this way and puts it back to Standard. The user can
then choose Strict again and create a new emergency code. Every restore is logged.

## Backups {#sichern}

The keys live in the database. With **Standard**, a restored database also needs the file
`secret.key` from the data folder – without it the keys can no longer be opened. With **Strict**,
password, passkey or emergency code are enough.

[[details:For experts]]
- Keys: OpenPGP v4 with Ed25519/Cv25519, optionally v6 with ML-DSA-65+Ed25519 and
  ML-KEM-768+X25519 (RFC 9580 and the post-quantum draft), generated with Sequoia.
- Every private key is encrypted with AES-256-GCM under a random ring key. The ring key is wrapped
  by the app key (Standard), scrypt from password or emergency code, HKDF from a passkey's PRF
  output, and X25519 for the admin's emergency access.
- In the session the ring key is only kept encrypted with a key derived from the session cookie;
  the database knows only its hash.
- Public keys are in an internal directory every user may read; the database's row-level security
  keeps the users' key rings apart.
[[/details]]
