---
title: Shuttle – handing files to other users
section: writing
order: 30
keywords: [Shuttle, file, files, share, send, large file, photo, video, attachment, too large, link, term, expire, encrypted, store, drag, upload]
summary: >-
  With Shuttle you hand files to other users of this installation without attaching them to a mail.
  The files lie encrypted with the app and disappear when their time is over.
---

A mail is a poor way to move large files: mailboxes take only a few megabytes, and an attachment grows by
a third on its way. With Shuttle the file stays with the app. The recipient only gets word that something
is waiting, and fetches it there.

Shuttle works between the users of one installation. To addresses outside you send a mail as usual.

## Sending files {#senden}

Open **Shuttle** in the sidebar.

1. Under **Quick sharing**, choose the files, or drag them anywhere into the window.
2. Choose who gets them.
3. Choose how long they are available and, if you like, add a sentence.
4. **Send.**

The files are uploaded in pieces. If the connection breaks, the app goes on where it was. Keep the page
open until everything is uploaded. On a phone or tablet the upload stops as soon as you leave the app.

If one of your mailboxes can send, the app writes the recipients a mail with a link from there. It then
sits with your sent mail like any other. Otherwise the recipients see the files in Shuttle and get a
[notification](notifications), if they set one up.

What you started but did not send is listed under **Started**. There you send it after all or discard it.
After 24 hours the app discards it by itself.

## Getting files {#bekommen}

You learn in three ways that something is waiting for you:

- **Mail:** opened in the app, the files are right under the mail. In another mail program it contains a
  link to the app. If you are not signed in there, you sign in first and then arrive at the transfer.
- **Sidebar:** next to **Shuttle** you see how many transfers you have not fetched yet.
- **Notification**, if you set one up.

A click on a file fetches it. The sender then sees that you got it.

The app shows the files only under a mail it wrote itself for this transfer and that comes from the sender
of the transfer. A mail that merely looks like it gets no files shown.

## Term {#frist}

Every transfer has a term. When it is over, the app deletes the files; the mail stays, and its link then
leads to the note that the transfer is no longer there. Whoever sent it can extend the term, at most to the
longest term an admin has set.

If an attachment should stay with the mail for good, send it as an ordinary attachment.

## Removing and deleting {#loeschen}

- **Remove for me** (recipient): the transfer disappears for you. It stays with the sender and with other
  recipients.
- **Delete for everybody** (sender): the files are gone for everybody at once. This cannot be taken back.

## Turning off a sender's notifications {#stumm}

Under a received transfer you turn off being notified when this sender sends something. Their transfers
still arrive, only without a notification. You turn it back on in the same place.

## Space {#platz}

Under **Quick sharing** you see how much of your space is used and how large one file may be. What counts
is what you have sent and what is not over its time yet. An admin sets the limits.

## History {#verlauf}

At the bottom of the page, **History** lists what happened to your transfers: sent, received, fetched,
removed, over its time. Only you see your history.

## How the files are stored {#speicher}

- Every file is cut into pieces and encrypted with a random key of its own (AES-256-GCM). The store holds
  only these pieces under random names: no file name, no content.
- The key of the file lies in the app's database, wrapped with the app's key (`secret.key`). Whoever gets
  hold of the store alone can read nothing. Whoever has the database and the app's key together can.
- The app reads a file only for the sender and the recipients of the transfer. Admins see how much space
  each user takes up, but no file names and no content.
- Files in Shuttle are not in the [backup](backup). They are meant for the way, not for keeping.

## For admins {#admin}

Under [Settings → Shuttle](/settings/shuttle):

- **Offer Shuttle:** switched off, there is no Shuttle for anybody; its addresses answer like any address
  the app does not know. Shuttle also exists only with user accounts and when at least one mailbox is set
  up.
- **Limits:** largest file, space per user, space in total, and how much has to stay free in the store.
  Single users can get a limit of their own.
- **Term:** the usual and the longest one.
- **Address in mails:** the link in the mail starts with the address an admin last set for it. It has to
  be reachable from elsewhere, too.

**Location of the store.** The files lie in a folder of their own. With Docker you set it with
`MA_DROP_DIR` in the file `.env`, for example on a disk of its own. Do not use a folder that a cloud
service syncs: what that service moves to the cloud, the app can no longer read.

**Free space.** If the store lies on another drive of the computer than the app, the app may not be told
that drive's free space. The settings then say so, and “Free space that has to stay” is not checked;
“Space in total” and the size of the drive apply.

**When the store is missing.** If the disk is not connected, Shuttle says so. It then takes nothing and
deletes nothing; the lists stay visible. As soon as the store is back, everything goes on.
