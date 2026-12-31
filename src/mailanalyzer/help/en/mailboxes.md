---
title: Connecting mailboxes
section: running
order: 10
keywords: [mailbox, account, IMAP, add, app password, read only, read and tidy up, send, SMTP, colour, signature, skip folders, test connection]
summary: >-
  Add mailboxes under Settings → Mailboxes. For each one you decide whether the app only reads or may
  also tidy up and send.
---

## Adding a mailbox {#hinzufuegen}

1. Open [Settings → Mailboxes](/settings?tab=accounts) and click **＋ Add mailbox**. This works with
   any provider that offers IMAP.
2. Choose the **Provider**. For well-known providers the app fills in server, port and encryption
   itself and shows a note on what to watch out for. For all others, choose “Other provider” and
   enter the **IMAP server**, **Port** and **Encryption** – your provider's help pages list the
   values. If the app knows no provider for your address, it chooses “Other provider” by itself as
   soon as you have entered the address.
3. Under **Sign-in**, enter the e-mail address (or user name) and password. The **Name in the
   sidebar** is up to you, for example “Personal”.
4. **Test connection** checks the login before you save. If it fails, the app says why – user name or
   password, server name, encryption or reachability – and shows in brackets what the server reported.
5. **Save.** The app starts syncing right away; no restart needed.

The password is stored encrypted in the database.

[[shot:mailbox-form|The “Add mailbox” form with provider, login and access]]

### Enabling IMAP and app passwords {#app-passwort}

- With some providers, IMAP access is switched off at first. Switch it on in your provider's
  webmail, usually under Settings → POP3/IMAP.
- For **Gmail** and **iCloud** you need an **app password**. Create it there – at
  Google in your Google Account under Security → 2-Step Verification → App passwords, at Apple at
  account.apple.com – and enter it instead of the normal password. Other providers also require an
  app password once two-factor login is on.

If the server rejects the login, the app pauses the mailbox so your provider doesn't lock it after
many failed attempts. After fixing it, click **Retry** on the [status page](status#sync-fehler).

## Access: read only or tidy up too {#zugriff}

| Access | What the app may do |
|---|---|
| **Read only** (default) | fetch copies and check them. Nothing changes in the mailbox – not even “read”. Good for trying the app and for pure analysis. |
| **Read and tidy up** | also [archive, junk, trash, move and flag](actions). The changes show up in your other mail programs too. Required for sending. |

More switches:

- **Mark as read when opened** – like a normal mail program. Only with “Read and tidy up”.
- **Allow emptying the trash** – shows “Empty trash …” in the trash
  ([more](actions#nie-loeschen)). Only with “Read and tidy up”.
- **Active (synchronise)** – off: the mailbox stays set up and its messages stay visible, but no new
  ones arrive.
- **Include in backup** – adds the mailbox to the [backup](backup).
- **Skip folders** – one per line, `*` as wildcard (e.g. `Spam*`). The app doesn't fetch or watch
  skipped folders.

## Sending {#senden}

To send from a mailbox, switch on **Send mail from this mailbox** and add:

- **SMTP server**, port and encryption (prefilled for well-known providers),
- **SMTP password, if different** – empty means: the same as above,
- **Sender name** – how you appear to recipients,
- **Signature** – added automatically below new messages.

Sending needs “Read and tidy up” and must also be switched on under
[Settings → Features](/settings?tab=features). After that, the mailbox card shows the
[Test mail](drafts-outbox#testmail) button.

## Colours {#farben}

On each mailbox card, choose a colour or “custom colour” under **Colour**. Messages from that mailbox
then get a coloured stripe in the list – handy in “All inboxes”. Under
[Appearance → Colours](/settings?tab=display), “Assign colours automatically” spreads colours over
all mailboxes, and “No colour for any mailbox” removes them again.

## Order {#reihenfolge}

With several mailboxes, the arrows **↑** and **↓** at the top of each card set their order; **Sort
by name** above the cards arranges them all at once. The order also applies to the sidebar of the
message list. For new messages, the first mailbox that can send is preselected as the sender.

## Editing and removing {#bearbeiten}

**Edit** on the card opens the same form. **Remove mailbox** takes it out of the app; messages
already fetched stay in the app's archive (search, “All messages”). The mailbox is then listed on
the [Status](status) page under “Mailboxes no longer set up”, where it can be removed for good
together with its messages. A mailbox the app has nothing of yet – no folders, messages, drafts or
backup archives – disappears completely at once.

If you set up a removed mailbox again later – same server, same user name –, the app carries on
with the old one: its messages are not fetched again and do not show up twice in the list; history,
colour and backup carry on. A mailbox that is already set up cannot be added a second time.

[[details:Mailboxes from config.yaml]]
Mailboxes can also be defined in a configuration file; their card then shows “config.yaml”. As long
as a mailbox is listed there, the file applies. **Copy into the app** copies it, password included,
into the app; afterwards you can remove it from `config.yaml` and `.env`.
[[/details]]

[[tip]]
Users without admin rights can only connect to mail servers on the public internet on the usual
mail ports. A server in your own network is set up by an admin.
[[/tip]]
