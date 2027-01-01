---
title: Encrypted mail – your keys
section: running
order: 35
keywords: [encryption, encrypt, OpenPGP, PGP, key, key ring, emergency code, passkey, PRF, strict, emergency access, Autocrypt, fingerprint, post-quantum, S/MIME, import, export, Thunderbird, Web Key Directory, WKD, keyserver, keys.openpgp.org, confirm, Apple Mail, iPhone]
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

[[shot:encryption-ready|Settings → Encryption in the simple view: set up, with the note where encrypted mail can be read]]

All users of this app know your public key automatically. Other programs learn it from your mail
(Autocrypt) if the admin has switched that on.

## Reading encrypted mail {#lesen}

When you open an encrypted mail, the app decrypts it at that moment – only for you and only in
your session. Above the text you then see **🔒 Decrypted** and, if the mail is signed, whether
the signature matches and whether the sender's key is confirmed (users of this app and keys from
the Web Key Directory count as confirmed).

- Nothing of it is stored; the encrypted mail stays unchanged in the archive and the backup. Only
  if the admin switched on **Store decrypted text for search** does the app keep subject and text
  for your search – never with strict protection. The second exception is one you switch on
  yourself: the [subject in the mail list](#betreff-liste).
- A decrypted mail never loads **content from outside** (images, fonts).
- A protected subject ([RFC 9788](e2e#hinweise)) replaces the “...” (or “[...]”) that was visible on the way.

[[shot:mail-encrypted|A decrypted mail: the lock next to the subject, above the text “Decrypted” and the state of the signature]]

The app does **not** decrypt when that would be dangerous: mail without integrity protection, PGP
text inside HTML, and an encrypted part placed between other parts – that is how
[EFAIL attacks](e2e#hinweise) send decrypted text out through a link.

Other notices above the text:

| Notice | Meaning |
|---|---|
| Unlock your keys | strict protection, not yet unlocked in this session |
| No keys are set up for you yet | set up encryption (Settings → Encryption) |
| encrypted for a key you do not have here | the mail went to another key, e.g. from another program |
| encrypted with S/MIME | reading it needs your [S/MIME certificate](#smime) |

### The subject in the mail list {#betreff-liste}

If an encrypted mail shows only “...” as its subject on the way, the mail list says **Encrypted
subject** until you open the mail. With **Settings › Encryption › Mail list › Show protected
subjects in the mail list** the subject is in the list already. The switch is off until you
switch it on.

- The app then decrypts such mail as soon as it appears in a list – not only when you open it.
  The list appears at once, the subjects follow shortly after.
- The subject can then be read on the screen, also by somebody looking over your shoulder. On the
  way it stays protected.
- Only the subject is stored, sealed with the key of your key ring – not the text and no
  attachments. It can be read only while your key ring is open; with strict protection that is
  only while you are signed in and have unlocked it.
- Search does not find this subject, and the AI assistant, MCP and notifications still see only
  “...”.
- The app does not decrypt mail over 5 MB for this by itself: such mail shows its subject in the
  list after you opened it once.
- If you switch it off again, the app deletes the stored subjects.

The admin can lock this for everybody (**Users may show protected subjects in the mail list**).

## Sending encrypted {#senden}

While you write, the line below the subject says what happens when you send:

| Shown | Meaning |
|---|---|
| 🔒 Will be sent encrypted | a key is known for every recipient |
| 🔓 Not every recipient has a key | the mail goes out readable, as before |
| ⚠ Cannot send encrypted | you chose “Encrypt”, but a key is missing – the mail is **not** sent until you choose **Send without encryption** or remove the recipient |
| 🔓 … unconfirmed / different key | a key is there, but automatic encryption waits until you [confirm](#bestaetigen) it – **Encrypt after all** encrypts this one mail anyway |
| sending without encryption is not allowed here | the admin does not allow unencrypted mail when a key is known for every recipient ([exceptions](#ausnahmen)) |

[[shot:compose-encrypted|Answering an encrypted mail: “Will be sent encrypted”, below it the way to the fingerprint]]

In the simple view the app decides by itself: if every recipient has a key the mail is encrypted,
otherwise not. In the expert view you choose next to it **Encrypt automatically**, **Encrypt**,
**Sign only** or **Do not encrypt**. A reply to an encrypted mail is set to “Encrypt” by itself.

Where the app knows the recipients' keys from, in this order:

1. **Users of this app** – always, across all their mailboxes.
2. **Autocrypt or an attached key** – from the newest mail of that address that passed its DMARC
   check or carries a valid DKIM signature of *its own* domain: the key in the "Autocrypt" header or –
   as many OpenPGP programs and extensions do – an attached public key, when exactly one
   attached key matches the address. A key from an unchecked mail could have been planted by anyone;
   a DKIM signature of *another* domain proves nothing about the sender.
3. The **Web Key Directory** of the recipient's domain – if the admin switched on "Fetch OpenPGP keys
   via WKD": while writing for recipients without any of the keys above (the domain learns that
   someone writes to that address) and in the background for senders of signed mail.
4. **keys.openpgp.org** – only if the admin switched the look-up on, only while writing and only
   for recipients without any of the keys above. The recipient's address is sent to
   keys.openpgp.org. The service only hands out a key whose owner confirmed the address by mail;
   here a hit still counts as **unconfirmed**. If the service cannot be reached, the app checks
   again later.

Good to know:

- Every encrypted mail is also encrypted to your own key – the copy in “Sent” stays readable for
  you.
- Encrypted mail is always **signed** too: the recipient sees that it comes from you, unchanged.
- If the admin set it so, the **subject** shows only as “...” on the way to anyone who cannot
  decrypt the mail ([RFC 9788](e2e#hinweise)). Sender, recipients and date stay visible – otherwise
  the mail would not arrive.
- With a **blind copy (Bcc)** the mail is not encrypted automatically: the encrypted mail would
  show for how many and which keys it is encrypted. If you choose “Encrypt” explicitly, the blind
  copy is still never written into the protected part – the compose window points out that every
  recipient sees the number of keys.
- **Drafts** are kept unencrypted in the app's database, as before. Encryption happens when you
  send.
- With strict protection and locked keys the app asks you to unlock them before sending.

### Hidden subject and spam filters {#spam}

Some providers file a mail as spam when **both** apply: only encrypted content **and** a hidden
subject. This happens whatever mail program it was written with.
With a readable subject, or unencrypted, the same mail arrives in the inbox. Whether it then lands
in the spam folder also depends on the recipient's mailbox.

What helps:

- The recipient adds you as a contact or safe sender.
- The admin switches “Encrypt the subject too” off – the subject is then readable on the way, the
  text stays encrypted.

### Sending without encryption – and exceptions {#ausnahmen}

Some recipients have a key but also read their mail on a device without OpenPGP (a mail app
without OpenPGP on their phone, for example). There are two ways for that, which the admin can allow one by one:

- **Per mail:** “Send without encryption” below the subject (expert view: “Do not encrypt” or
  “Sign only”).
- **Per sender address:** in the expert view, **Settings → Encryption → Automatic encryption per
  sender address** switches automatic encryption off for single own addresses. Reading, signing
  and “Encrypt” per mail stay.

If the admin does not allow it, mail is always encrypted as soon as a key is known for every
recipient – for admins too. Saved exceptions stay but do not apply then.

### Confirming keys {#bestaetigen}

A key is only as good as the certainty that it really belongs to the recipient. The app tells
apart:

| Level | Source | Automatic encryption |
|---|---|---|
| confirmed automatically | users of this app | yes |
| confirmed by the domain | Web Key Directory | yes |
| unconfirmed | Autocrypt or an attached key | yes (that is how Autocrypt is meant) |
| unconfirmed | keys.openpgp.org | only after you confirm it |
| confirmed by you | you compared the fingerprint | yes |
| ⚠ different key from the confirmed one | the key changed | only after you confirm it again |

A key of the app gets into the directory of the other users only once the mailbox of the address
has signed in at its server at least once, and never for an address another user already has a key
for. If you compared the fingerprint of a user of this app, your comparison also holds against the
directory: if another key stands there later, the app encrypts automatically only after you confirm
it again.

**How to confirm a key:** while writing, in the **Encryption** tab of a mail or at the contact in
the address book, choose **Check fingerprint**. The app shows the fingerprint in groups of four
and as a QR code. Ask the person for their fingerprint over a second channel – phone, in person,
messenger, not by mail. If all groups match, choose **Matches**. The confirmation is yours alone:
when the person signs with this key, the app shows "signed" with a tick for you. The traffic
light stays the same for all users.

[[shot:peer-fingerprint|Checking a fingerprint: groups of four, QR code and “Matches”]]

Where the other person finds their fingerprint:

- **Thunderbird:** Account settings → End-to-end encryption → Key properties
- **Proton Mail:** Settings → Encryption and keys
- **This app:** Settings → Encryption → Your keys

If the key of a confirmed address changes later, the app warns and stops encrypting
automatically until you have compared the new fingerprint. It may be a new key of the
recipient – or a planted one.

## Your keys {#schluessel}

In the expert view you see for each sender address:

- the **fingerprint** in groups of four – your correspondent can use it to check they have the
  right key (read it out on the phone, for example),
- **Download public key** as an `.asc` file for other programs,
- **Withdraw**: the key is no longer published. Old mail stays readable, new mail to you goes to a
  new key.
- **Create a further key** – unfold it and choose the kind (see below); for an address without a
  key the choice is shown right away.

[[shot:encryption-keys|A key in the expert view: fingerprint, download, withdraw and the actions to unfold]]

### Which kind of key? {#schluesselarten}

A key tells everyone who writes to you which encryption they may use. Hence the choice – when in
doubt, the first one:

| Kind | What it does | When to choose it? |
|---|---|---|
| **Compatible** (recommended, default) | Every OpenPGP program can write to you encrypted, and you can read that mail in other programs too – after exporting the key, say. | Whenever you're not sure. |
| **v4 with SEIPDv2** | Programs with RFC 9580 support encrypt to you with AEAD, all others as before. **If you also read your mail in another program**, it must be able to read SEIPDv2, otherwise such mail appears empty there. | Only if you read your mail only here or in programs that support SEIPDv2. |
| **Modern: post-quantum (v6)** | Whoever writes to you needs a program for version 6 keys. | To try it out, or for partners that explicitly support it – if the admin allows it. |

Technically "Compatible" and "v4 with SEIPDv2" are the same key (Ed25519/Cv25519, OpenPGP v4).
They only differ in what they announce: "Compatible" asks for the proven method SEIPDv1, which every
program can read. Both are secure; SEIPDv2 additionally protects with AEAD.

Keys the app made up to version 1.6 announce SEIPDv2. At your next sign-in or unlock the app
switches them to "Compatible" – fingerprint and key stay the same, only the self-signature is
issued again (in the directory for the other users too). If you already gave the public key to
someone, send it again afterwards.

## Importing existing keys {#import}

In the expert view, **Settings → Encryption → Import an existing key** lets you bring a key you
already use:

- An **OpenPGP key** from Thunderbird, GnuPG or another program (`.asc`, `.gpg`) – the *private*
  key, exported for one of your sender addresses. If it has a passphrase, enter it too. The app
  then reads mail that went to this key, and the other users of this app encrypt to it.
- An **S/MIME certificate** with its private key (`.p12`, `.pfx`), as exported by browsers,
  Outlook or Apple Mail, with the password of the file.

The private key is encrypted in your key ring like your other keys. The passphrase of an imported
OpenPGP key is stored with it inside the ring – it is then protected as well as your protection
level.

## Exporting your private key {#export}

To read encrypted mail in Thunderbird as well, or to keep your own copy of your keys, you can
export the **private** key – in the expert view under **Settings → Encryption → Your keys → Export
private key**, if the admin allows it.

- You choose a **passphrase** (at least 12 characters, entered twice). It protects the file; without
  it the key cannot be used. The app never exports a key unprotected.
- The app **suggests a random passphrase** (five groups of four, about 100 bits) – “Put into both
  fields” fills it in. Best take it and keep it in a password manager. The app refuses your
  **sign-in password**: whoever got the file could otherwise open your account as well.
- Why so long? For OpenPGP keys that Thunderbird and GnuPG read, the format prescribes a method
  that graphics cards try out quickly. A short or well-known passphrase does not hold for long
  then – a random one does.
- First the app asks for your **security factor**; with strict protection the keys must be
  unlocked. Every export is written to the access log, and the key shows “last exported on …”.
- OpenPGP comes as an `.asc` file, S/MIME as a `.p12` file. An imported key that already had its
  own passphrase keeps it.

**Importing it into Thunderbird (OpenPGP):** Account settings → End-to-end encryption → **Add
key** → **Import an existing OpenPGP key** → choose the file → enter the passphrase → select the
key for the account. **S/MIME:** Settings → Privacy & Security → Manage certificates → Your
certificates → Import.

Whoever has the file *and* the passphrase can read your encrypted mail and sign in your name –
keep them apart, the passphrase in a password manager.

## Another program with a key of its own {#anderes-programm}

If you also write from the same address with Thunderbird, Proton or another program that has a key
**of its own**, that program cannot read mail encrypted only to the app's key – not even your own
sent mail. The app notices this: when a mail from your address (DKIM or DMARC passed) offers a
different key, **Settings → Encryption → Your keys** shows a notice at the address with three ways:

| Way | What happens |
|---|---|
| **Export the app key** (recommended) | You [export the private key](#export) of the app and import it in the other program. Both then use the same key – simple and without side effects. |
| **This key is mine too – use it as well** | Mail to this address is encrypted to **both** keys – by you and by the other users of the app. First you compare the fingerprint in the other program and confirm with your security factor. The private part stays in the other program; the app only knows the public one. |
| **Not my key – hide** | The notice disappears for this key. |

The further key is never used alone, only together with the app's. **Stop using** at the key line
takes it out again. By default none of this is active.

## Only readable in the app? {#nur-in-der-app}

To read an encrypted mail a mail program needs OpenPGP; without it the mail shows up as an
attachment. In this app you can read it on any device with a browser – if it is encrypted to your
key here. A quiet line above such mail says so; **Do not show again** hides it, and **Settings →
Appearance → Hints** brings it back.

To read the same mail in another mail program as well, [export your private key](#export).

## S/MIME {#smime}

With an imported S/MIME certificate the app

- **reads** S/MIME-encrypted mail to you (when you open it, as with OpenPGP; an encrypted part
  between other parts is not opened),
- **signs** on request: choose **Sign with S/MIME** while writing. The certificate is sent along;
  the recipient sees that the mail comes from you, unchanged.

Encrypted **sending** uses OpenPGP – the app does not offer S/MIME encryption to others. An
expired certificate is no longer used for signing; old mail stays readable. **Stop using** takes a
certificate out of use without deleting it.

## Web Key Directory {#wkd}

The Web Key Directory (WKD) is a fixed place on your domain's web server where other mail programs
find your public key by themselves. If you run your domain's web server yourself, the expert view
shows for every key under **Publish in the Web Key Directory** the two possible addresses and the
matching file to download. Put it at one of the addresses (the “direct” one is usually enough).

If your address is on a mailbox provider's domain, you cannot put anything there yourself – some
providers publish keys themselves, otherwise Autocrypt helps.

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
| Users may send a mail without encryption | off: always encrypted when a key is known for every recipient – for admins too ([exceptions](#ausnahmen)) |
| … switch automatic encryption off per sender address | exceptions per own address |
| Look up missing keys at keys.openpgp.org | off by default; the recipient's address is sent to keys.openpgp.org |
| Users may export their private keys | with their own passphrase, after the security factor ([export](#export)) |
| Send own key along (Autocrypt) | the recipients' programs learn the key |
| Encrypt the subject too | on the way the subject is only “...” ([spam at some providers](#spam)) |
| Store decrypted text for search | otherwise no text is stored, encrypted mail cannot be searched |
| AI assistant and MCP may see decrypted content | otherwise encrypted mail stays closed to the AI |
| Users may show protected subjects in the mail list | whoever switches it on sees the [subject in the list](#betreff-liste); off: only in the opened mail |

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
  ML-KEM-768+X25519 (RFC 9580 and RFC 9980), generated with Sequoia.
- Every private key is encrypted with AES-256-GCM under a random ring key. The ring key is wrapped
  by the app key (Standard), scrypt from password or emergency code, HKDF from a passkey's PRF
  output, and X25519 for the admin's emergency access.
- In the session the ring key is only kept encrypted with a key derived from the session cookie;
  the database knows only its hash.
- Public keys are in an internal directory every user may read; the database's row-level security
  keeps the users' key rings apart.
[[/details]]
