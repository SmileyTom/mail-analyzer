---
title: Status and errors
section: running
order: 70
keywords: [status, synchronisation, sync, error, login rejected, retry, worker, background, backup, diagnostics, version, update]
summary: >-
  The status page shows whether your mailboxes are syncing, whether the analysis keeps up and whether
  the backup runs – and what to do about errors.
---

**Status** in the top bar opens the overview.

## At the top {#ueberblick}

- Warnings when **no sign-in** is active, or when the **Outbox** holds messages that couldn't be sent
  or whose sending is unclear ([Outbox](drafts-outbox#postausgang)).
- The number of **messages in the archive**, how many are still waiting for **analysis**, and the
  app's version.

## Mailboxes {#konten}

One card per mailbox with user name and server, the access (“read-only” or “read + tidy up”), the
number of folders and messages, and the last sync (“Last sync”). If a mailbox is switched off,
“inactive” follows its name. If something went wrong during the last sync, the error is shown on the
card, with a link to the **Mailbox settings**.

## Sync errors {#sync-fehler}

A **!** next to a mailbox in the sidebar means: the last sync failed. The message is on the
mailbox's card. Common causes:

| Message (roughly) | What to do |
|---|---|
| Login rejected | Check the password. For Gmail and iCloud use an [app password](mailboxes#app-passwort). Is IMAP enabled at your provider? Then **Retry**. |
| Mail server unreachable / timeout | Usually temporary; the app tries again on its own. If it persists, check server and port in the mailbox. |
| TLS connection failed | Encryption and port don't match – see [Mailboxes](mailboxes#hinzufuegen). |

On “Login rejected” the app **pauses** the mailbox, so your provider doesn't lock it after repeated
failed attempts. Only **Retry** on the status page starts a new attempt.

**Mailboxes no longer set up** are mailboxes that were removed from the app or from `config.yaml`
but that the app still knows – usually because they had already fetched messages. They are no longer synced; their messages stay in the app's
archive (search, “All messages”, backup), but no longer show in “All inboxes”.

**Remove for good** deletes such a mailbox completely: its folders and all messages that came or
were sent only through this mailbox. Messages that are also in another mailbox of yours, that were
sent through another one or that you uploaded stay. The mailbox's backup archives stay in the backup folder – unless you tick **Delete the
backup archives as well**. The tick is only offered while the backup service is running. Neither
can be undone.

## What runs in the background {#worker}

A background service (the “worker”) does the actual work:

- It keeps the connection to your mailboxes and usually gets new messages within seconds.
- It checks every new message – “analysis pending” shows how much is still waiting. During the first
  sync of large mailboxes this can take a while.
- It sends messages from the outbox and carries out your actions on the server.

**Recent synchronisations** lists the latest syncs with start, end, status and the changes found.

## Backup {#backup}

Admins see the target folder, the last and next run, the last verification, the full backup and the
buttons **Back up now**, **Verify backup**, **Bring originals back** and **Restore test** here. The
section fetches itself again and says what time its state is from. The dot at the Status icon in the
menu bar sums up the state of all backups. More under [Backup](backup#wiederherstellungstest).

## About, diagnostics and updates {#ueber}

[Settings → About](/about) shows version, database and data folder.

- **Download diagnostics** creates a zip file for support requests: versions, settings and recent
  errors – no passwords, no message content, addresses and account names removed.
- **Updates:** if you like, the app checks once a day for a new version. This is off by default,
  because otherwise the app never contacts the outside on its own.

[[details:Only for installations with config.yaml]]
Changes in the settings apply at once. If you also work with a `config.yaml`, changes to that file
only apply after a restart (`docker compose restart`). Changes to `.env` need
`docker compose up -d --force-recreate`.
[[/details]]
