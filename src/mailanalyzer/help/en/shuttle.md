---
title: Shuttle – handing files to other users
section: writing
order: 30
keywords: [Shuttle, file, files, share, send, large file, photo, video, attachment, too large, link, time limit, expire, encrypted, store, drag, upload]
summary: >-
  With Shuttle you hand files to other users of this installation without attaching them to a mail.
  The files are stored encrypted by the app and disappear when they expire.
---

A mail is a poor way to move large files: mailboxes take only a few megabytes, and an attachment grows by
a third on its way. With Shuttle the file stays with the app. The recipient only gets word that something
is waiting, and downloads it there.

Shuttle works between the users of one installation. To addresses outside you send a mail as usual.

## Conversations {#unterhaltungen}

The page **Shuttle** shows your conversations on the left and, on the right, what is in the chosen one.

- **People:** Every other user is in the list, even when there is nothing between you right now.
- **Groups:** If you send to several people at once, that makes a group. It stays in your list also when its
  last transfer has expired. When it is empty you can remove it from the list; it comes back with the
  next transfer. Whoever gets a transfer sent to several people sees it in the same group.
- **In the conversation:** Every transfer is a box, yours on the right, received ones on the left, the newest at
  the bottom. What has expired or was deleted disappears here, too.
- **New transfer to several people:** tick the people, **Open**. If the group exists already, you land there.

The gear at the top right opens your settings for Shuttle: how the files of your mails travel, from whom
you get notifications, and the history.

The number next to a conversation says how many transfers there you have not downloaded yet. On a phone you
first see the list and, after tapping, the conversation.

The page looks by itself whether something new is there – also when you come back to it. To have it look
at once, use **Refresh** (the round arrow) or, on a phone, pull the page down at its top.

## Sending files {#senden}

Open **Shuttle** in the menu bar at the top or in the sidebar of the mail page.

1. Open the conversation with the person or group that is to get the files.
2. Choose the files at the bottom, or drag them anywhere into the window. The upload starts at once.
   Meanwhile choose how long they stay available, and add a sentence if you like. You can
   add more files at any time.
3. **Send.** If you press it while files are still going up, the transfer goes out by itself as soon as
   everything is there.

Files are uploaded in pieces. If the connection breaks, the app goes on where it was. Keep the page open
until everything is uploaded. On phones and tablets the upload stops as soon as you leave the app.

If one of your mailboxes can send, the app writes the recipients a mail with a link from there. It then
sits with your sent mail like any other. Otherwise the recipients see the files in Shuttle and get a
[notification](notifications), if they set one up.

What you uploaded but did not send yet waits in the form, also when you close the page in between. After
24 hours the app discards it by itself.

## When writing a mail {#mail}

When a mail goes only to users of this installation, its files can travel by Shuttle instead of as
attachments. As soon as you attach files, the choice **As attachment** or **By Shuttle** appears below them,
together with the time limit.

- **By Shuttle:** The mail holds your text and below it a note with a link. The files are in Shuttle and
  show right under the mail in the recipient's app. The choice holds for all files of the mail together.
- **As attachment:** The files travel in the mail, as usual, and stay with it for good.
- **Too large for a mail:** The app offers to send by Shuttle instead of refusing the file.

If one of the recipients is not a user of this installation, or one of them is in Bcc, the files go as
ordinary attachments: in Shuttle all recipients of a transfer see each other. If they
are too large for that, send them in a mail of their own, only to the users here.

If you undo sending right away, the files disappear for the recipients and wait with the draft again.
Whoever had Shuttle open in those seconds may already have seen or downloaded them. If you delete the
draft, the app deletes its files too.

What happens without your doing you set on the page **Shuttle** in its settings (the cogwheel) under **When writing a mail**: always by
Shuttle, only for files that are too large for a mail, or never by itself. There you also decide whether the
mail gives the names of the files. Without the names it only gives their number and size.

## Getting files {#bekommen}

You learn in three ways that something is waiting for you:

- **Mail:** opened in the app, the files are right under the mail. In another mail program it contains a
  link to the app. If you are not signed in there, you sign in first and then arrive at the transfer.
- **Menu bar and sidebar:** at **Shuttle** you see how many transfers you have not downloaded yet.
- **Notification**, if you set one up.

A click on a file downloads it. The sender then sees that you got it, and with several files how many of them.

The app shows the files only under a mail it wrote itself for this transfer and whose sender address
belongs to the sender of the transfer. A mail that merely looks like it gets no files shown.

## Viewing, and downloading everything at once {#ansehen}

The app shows pictures, videos and PDF files itself: click the small picture or **View**.

- **Pictures:** large, to leaf through all pictures and videos of the transfer, with the arrow keys, the
  arrows at the edge or by swiping. Photos in HEIC, as phones take them, are shown as JPEG; **Download**
  gives you the unchanged file.
- **HEIC as JPG:** If your device does not read HEIC, **download as JPG** gives you the photo as a JPEG in
  full size. **… with photos as JPG** next to the ZIP puts all HEIC photos into the archive that way. The
  app converts while you download; the file in Shuttle stays as it is.
- **Videos:** play in the browser, and you can jump within them. What the browser does not play you download.
- **PDF:** page by page as a picture. Links and forms in it do nothing.
- **Everything else** you download. **Download all as ZIP** gets all files of a transfer at once.

The app reads the kind of a file from its content, not from its name. What only claims to be a picture is
not shown. Viewing a file counts as having downloaded it for the sender.

## What Shuttle does not take {#abgelehnt}

Shuttle refuses the common kinds of programs, scripts, shortcuts, disk images and documents with macros – by
the name of the file. The message names the pattern that applied, for example `*.exe`. The most widespread
kinds of programs Shuttle also tells by the beginning of their content: such a program that calls itself
`holiday.jpg` is refused as well. Archives such as ZIP are taken and not opened.

The list protects against mistakes. It is no virus protection: a document with macros under another name, or
a script that is not on the list, gets through.

An admin decides which patterns apply.

If an admin switched on the check against an online database of known malware, the app asks it about the
checksums of the files after sending – in the background, each file once and at most 450 a day. So a file
may already have been downloaded before the answer is there. The file itself, its name and the people involved do not leave the app.
If the database knows a file as malware, it is blocked for everybody, and the reason is shown with the file.
If nothing is shown, that does not mean "checked and clean": the database simply does not know most files of
your own.

## Term {#frist}

Every transfer has a time limit. When it has expired, the app deletes the files; the mail stays, and its link then
leads to the note that the transfer is no longer there. Whoever sent it can extend the time limit, at most to the
longest time limit an admin has set.

If an attachment should stay with the mail for good, send it as an ordinary attachment.

## Removing and deleting {#loeschen}

- **Remove for me** (recipient): the transfer disappears for you. It stays with the sender and with other
  recipients.
- **Delete for everybody** (sender): the files are gone for everybody at once. This cannot be taken back.

## Turning off a sender's notifications {#stumm}

Under a received transfer you turn off being notified when this sender sends something. Their transfers
still arrive, only without a notification. You turn it back on in the same place.

## Sharing from other apps (Android) {#teilen}

Once the app is installed on an Android device (in the browser: **Install app** or **Add to Home screen**),
it appears in the share menu of the device. That way photos, videos and other files go to Shuttle straight
from the gallery or the file manager:

1. Select files, tap **Share**, choose the app.
2. Shuttle opens. Choose who the files are for – then they are uploaded.
3. **Send**.

- The same limits and rules apply as for files you choose on the page.
- The shared files wait in the device until you have chosen a conversation, for a day at most. **Discard**
  takes them away at once; signing out deletes them as well. They wait for you only: if somebody
  else signs in on the same device, they are not offered but removed.
- If the app was installed before, it can take a day or longer until the device shows the entry in the
  share menu. Open the app once in the meantime.
- Files can be shared, not plain text and not links.

## Sharing from other apps (iPhone and iPad) {#kurzbefehl}

On an iPhone or iPad a shortcut hands files from the share menu to Shuttle and sends them, without you
opening the app. Required: an admin has switched [devices](devices) on.

Set it up once, best on the device itself:

1. Under [Settings → Devices](/settings/devices#shuttle), enter a name at **Add a shortcut** and choose
   **Create password**.
2. Tap **Copy the code**. The set-up code is visible only now.
3. Tap **Get the shortcut**, open the file and add the shortcut. While you add it, it asks once for the
   set-up code – paste it there.

Then share:

1. Select photos, videos or other files, tap **Share**, choose **Shuttle**.
2. Choose who the files are for.
3. The shortcut uploads the files and sends them. At the end it says what was sent to whom.

- The first time, the device asks whether the shortcut may hand files to the address of your installation.
- The files keep the name they have on the device.
- A file may be 2 GB at most; apart from that the same limits and rules apply as on the page.
- The set-up code is the address and a password of its own. That password can upload files, read the names
  of the users and of your groups, and send transfers. It cannot read transfers, download files or open the app.
- If a device is lost, remove the entry under [Settings → Devices](/settings/devices#shuttle). From then on
  the shortcut can send nothing.

## Reminder before files expire {#erinnerung}

Before files expire, the app reminds you with a [notification](notifications), if you have set one up:

- as a **recipient**, while you have not downloaded every file of the transfer,
- as the **sender**, while a recipient has downloaded nothing yet. You can then extend the time limit.

Behind the gear, under **Reminder before files expire**, you turn the reminder off and choose how long before
it comes: 1 to 7 days, 2 unless you change it. From that moment the time left is highlighted at the
transfer, with or without a notification.

- One reminder per transfer; one more after it was given more time.
- Several transfers that are due together come as one message.
- Nothing comes during your quiet hours; the reminder follows after them.
- For senders whose notifications you turned off there is no reminder either.
- There is no reminder for a transfer whose whole time limit is no longer than the time you chose.

## Space {#platz}

Below the field for sending you see how much of your space is used and how large one file may be. Every file
you have uploaded counts until it has expired or was deleted – also in a transfer you have not sent yet. An admin sets the limits.

## History {#verlauf}

In the **settings for Shuttle** (the cogwheel on the page), **History** lists what happened to your transfers: sent, received, downloaded,
removed, expired. Only you see your history.

## How the files are stored {#speicher}

- Every file is cut into pieces and encrypted with a random key of its own (AES-256-GCM). The store holds
  only these pieces under random names: no file name, no content.
- The key of the file is in the app's database, wrapped with the app's key (`secret.key`). Whoever gets
  hold of the store alone can read nothing. Whoever has the database and the app's key together can.
- The app reads a file only for the sender and the recipients of the transfer. Admins see how much space
  each user takes up, but no file names and no content.
- If an admin set up a cloud store, the same encrypted pieces are stored there. The provider of the store sees
  neither names nor content, only how many pieces there are and how large they are. The keys do not leave
  the app.
- Files in Shuttle are not in the [backup](backup). They are meant for handing over, not for keeping.

## For admins {#admin}

Under [Settings → Shuttle](/settings/shuttle):

- **Offer Shuttle:** switched off, there is no Shuttle for anybody; its addresses answer like any address
  the app does not know. Shuttle also exists only with user accounts and when at least one mailbox is set
  up.
- **Limits:** largest file, space per user, space in total, and how much has to stay free in the store.
  Single users can get a limit of their own.
- **Term:** the usual and the longest one.
- **Preview:** whether the app shows pictures, videos and PDF files and makes a small picture of pictures.
  Switched off, every file is only a download.
- **Photos in HEIC:** preview and "download as JPG" exist for them only when the app is built with the extra
  for it: with Docker `MA_HEIC=1` in the file `.env` and a new build, otherwise `pip install "mail-analyzer[heic]"`.
  For licence reasons it is not included by default. Without it,
  HEIC photos are downloads like any other file.
- **Unwanted files:** the built-in list of patterns, what is refused in addition and what is taken anyway.
  The check can be switched off there altogether.
- **Known malware:** the check of the checksums against an online database, off until you enter an access
  key of your own. There you see which files were blocked (who, when, how many reports), not their names.
- **Address in mails:** the link in the mail starts with the address an admin last set for it. It has to
  be reachable from elsewhere, too.

**Location of the store.** The files are stored in a folder of their own. With Docker you set it with
`MA_DROP_DIR` in the file `.env`, for example on a disk of its own. Do not use a folder that a cloud
service syncs: what that service moves to the cloud, the app can no longer read.

**Cloud store (WebDAV).** Instead of keeping everything on its own computer, Shuttle can put the files into
a store that speaks WebDAV. That is an open protocol that many online storage services and self-run servers offer.

- Enter address, user name, password and a folder and switch on **Put files into a WebDAV store**. If the
  provider offers passwords for single applications, use one.
- **Check the connection** writes a small sample, reads it and deletes it again. If the store keeps what
  was deleted in a trash folder, the check usually finds it and enters it. The app then deletes its own
  pieces there, too, so that what has expired takes up no more space.
- New files first arrive on the app's computer and are available at once. In the background the app copies
  them to the store. Uploading there can take a while, depending on the connection.
- The **local cache** keeps the newest and most recently used files on the computer, up to the size
  set. When a new file needs room, what has gone unused for longest and is already in the store gives
  way. The app fetches such files from the store when they are needed.
- A file cannot be larger than the local cache. If it is full of files that are still on their way to the
  store, a new one has to wait a little.
- If the store cannot be reached, what is in the local cache stays available. The settings show whether
  the store was all right last time.
- In the folder the app only touches what it put there itself: its pieces carry a mark of this
  installation. Other files stay untouched, the pieces of a second installation in the same folder too.
  A folder of its own for each installation is still easier to oversee.
- If you switch the WebDAV store off, the app no longer tidies up there. What is still there stays,
  encrypted; delete the folder by hand then.

**Free space.** If the store is on another drive of the computer than the app, the app may not be told
that drive's free space. The settings then say so, and “Free space that has to stay” is not checked;
“Space in total” and the size of the drive apply.

**When the store is missing.** If the disk is not connected, Shuttle says so. It then takes nothing and
deletes nothing; the lists stay visible. As soon as the store is back, everything goes on.
