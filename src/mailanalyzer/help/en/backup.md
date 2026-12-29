---
title: Backup
section: running
order: 20
keywords: [backup, 7z, encrypted, AES-256, backup password, restore test, verify backup, manifest, archive, restore, full backup, database, save settings]
summary: >-
  Every night the app backs up all messages of your mailboxes into encrypted 7z archives. They can be
  opened without the app too – with the backup password.
---

## How the backup works {#ueberblick}

- Once a day (03:00 by default) the app writes every message of every folder as an `.eml` file into
  **7z archives with AES-256 encryption** – the file names inside are encrypted too.
- Each mailbox gets its own folder. Finished years go into one archive per year (`2024.7z`), the
  current year into one per month (`2025-03.7z`). On 1 January the previous year's months are
  merged into a year archive.
- An archive is only rewritten when its content changed – new, moved or deleted messages. That
  saves time and cloud space.
- Every `.eml` is byte for byte as it came from the server; signatures stay verifiable.
- Messages deleted on the server stay in the backup, in the `_deleted` subfolder.
- Every user's [address book](#adressbuch) is saved as well.
- [Uploaded](upload) messages are not backed up. A mailbox can be left out with “Include in backup”
  ([Mailboxes](mailboxes#zugriff)).
- Settings, users, sign-in data and everything else from the app's database are not in these
  archives. For that there is the [full backup of the installation](#vollbackup), which an admin
  can switch on in addition.

## The address book in the backup {#adressbuch}

Next to the mailboxes each user has a folder `_contacts`. On every day on which something changed in the
[address book](contacts), in the tags of messages or in the saved searches, an archive `YYYY-MM-DD.7z` is
added. The archives of the last 30 days stay, before that the last one of each month for a year; the two
newest always stay.

| File in the archive | Content |
|---|---|
| `contacts.vcf` | all contacts as vCard with photos, for any address book program |
| `contacts.json` | the file of [Settings → Export & import](/settings?tab=transfer): contacts with tags, expected authentication and domains, plus the tags of messages and saved searches |
| `trash.json` | the [trash](contacts#papierkorb) of the address book, to look things up |

To bring it back: load `contacts.json` under Settings → Export & import, then
[import](contacts#import) `contacts.vcf` in the address book; that brings the photos. **Verify backup**
also takes the newest archive of every address book: it is tested completely and both files in it are read.

## Switching it on {#einschalten}

Easiest in the setup wizard. Later under [Settings → Backup](/settings?tab=backup) (admins
only):

- switch on **Encrypted backup of all mailboxes**,
- **Daily at** – the time,
- **Target folder (in the container)** – where the archives are written.

[[warn]]
The target folder must be one that is mounted from the container onto your computer – otherwise the
backup is lost along with the container. The assistant's “Backup” step shows how (for example a
folder in iCloud Drive or OneDrive).
[[/warn]]

## The backup password {#passwort}

**Without the backup password the backup can't be opened** – not even the file names are visible.
Keep it in your password manager.

- In the assistant, the app generates a password. Save it and type its last four characters to
  confirm.
- Change it under **Backup password**: at least 16 characters, **entered twice** (“New backup
  password” and “Repeat password”), then **Change backup password**. Save it in your password
  manager first, then enter it. It is only stored after confirmation – so no typo becomes the
  password of every archive.
- After a change, the next run rewrites all archives of the mailboxes with the new password. Of the
  [address book](#adressbuch) the newest archive gets the new password; the older ones keep the one
  they were written with.

### Your own password with several users {#eigenes-passwort}

When several people use the installation, each of them can set their own backup password under
**My backup**. The archives of their mailboxes and of their address book are then opened only by
whoever knows that password. An admin does not see it in the app. The app stores it encrypted, to be
able to write the archives every night: whoever runs the computer of the app can get it from the
database and the app key, and so can whoever has a full backup with its password. Without the password these messages are lost from
the backup. Their archives are in the backup folder under `users/<name>/`.

Their own password protects these archives, not the [full backup of the installation](#vollbackup):
when that is switched on, it holds the data of all users and can be opened with the password of the
full backup. Whether it is switched on is shown under **My backup**.

## Status and restore test {#wiederherstellungstest}

The [status page](status#backup) shows the target folder, the last and next run, the last
verification and, per mailbox, archives, messages, size and when it was last written.

- **Back up now** starts a run right away (within about 10 seconds).
- **Verify backup**: for each mailbox the app fully tests a random archive, decrypts some messages
  and compares them with the originals. It also reads the newest archive of every address book and
  verifies the newest full backup.
- **Bring originals back** fetches originals of mails that are missing in the app from the archives.
- **Restore test** reads the newest full backup in as a test ([more](#vollbackup-pruefen)).

**After every daily run the app verifies by itself** – you do not have to press the buttons. Two
switches under Settings → Backup control this, both are on:

- **Verify backups after every run**: the same verification as the button **Verify backup** –
  mailboxes, address books and, if switched on, the full backup.
- **Restore test after every run**: after that the newest [full backup](#vollbackup-pruefen) is read
  in completely as a test. That takes a few minutes and for that time needs about as much room as
  the database.

So every morning the status page shows the state of last night. If a switch is on and the result
is older than two days all the same, the status page says so. If a switch is off, it says “not
verified automatically”, and what counts is the result of the last time somebody pressed the
button. A run you start yourself with **Back up now** is not followed by a verification.

Warnings appear there when the backup service doesn't report, the last run failed, the last
successful backup is older than a day, or the verification found errors.


**The dot at the Status icon** in the menu bar shows admins the state of all backups at a glance –
mails, address books and, if switched on, the full backup:

| Dot | Meaning |
|---|---|
| green with a tick | last run without errors and not older than a day, last verification passed |
| yellow with an exclamation mark | worth a look: last run older than a day, never verified, full backup switched on but none written yet, verification or restore test older than two days although they should follow every run, originals missing in the app, or a mailbox can neither be verified nor fetched right now |
| red with a cross | something is not backed up: run failed, a mailbox or the full backup not written, verification with errors for a mailbox, an address book or the full backup, restore test failed, backup service not reporting |
| grey | backup switched off, or what is shown is out of date |

The number at the dot says how many things are not fine; hover over it to read them. With yellow
and red a click leads straight to the backup section. A full backup that is switched off is a
choice and does not colour the dot.

**The page keeps itself up to date:** the backup section reloads itself every 60 seconds, and
every 5 seconds while something runs or is asked for. Its head says what time the state is from. If
the page cannot reload for a while – you are signed out, the app restarts – it highlights that and
the dot turns grey, so that an old green does not reassure.


[[shot:backup-status|The backup section of the status page: target folder, last run, last verification, full backup with its restore test and the buttons]]

## Full backup of the installation {#vollbackup}

The archives of the mailboxes save the mails. Everything else is in the app's database: the users
and their sign-in factors, the mailboxes that are set up with their sign-in data, all settings,
tags, saved searches, address books, the keys for encrypted mail, the results of the analysis and
the history. The **full backup of the installation** saves that in addition. It is off until an
admin switches it on under [Settings → Backup](/settings?tab=backup#backup-full).

- With every backup run an archive `YYYY-MM-DD_HHMM.7z` is written into the backup folder under
  `_installation` – 7z with AES-256, the file names inside are encrypted too.
- It holds the whole database, the app key (`secret.key`, it decrypts the passwords stored in the
  app), the file `config.yaml` and the settings from the environment that are no secrets.
- It does not hold the originals of the mails (they are in the archives of the mailboxes), the files
  of [Shuttle](shuttle) and the country and network data (the app loads those again).
- Unlike the archives of the mailboxes, a full backup can only be restored with this app, in the
  setup wizard of a new installation ([After a failure](#ausfall)).

### Who can read it {#vollbackup-inhalt}

[[warn]]
The full backup holds the data of **all** users: mail texts, the sign-in data of the mailboxes,
sign-in factors, keys and, for Shuttle, file names, who took part, message texts and the keys of the files. Whoever knows
the password of the full backup can read everything in it – also the data of users with a backup
password of their own.
[[/warn]]

That is why an admin decides whether it is written, and every user sees under **My backup** whether
it is switched on.

### The password of the full backup {#vollbackup-passwort}

The full backup has a **password of its own**, apart from the one of the mailbox archives: it holds
the app key and with it all stored sign-in data.

- **Create password** makes one with 64 characters and shows it once. Store it in your password
  manager, confirm that and type its last four characters – only then it counts.
- Under **Enter a password of your own** you can set one yourself instead (at least 16 characters,
  typed twice).
- While none is set, no full backup is written; the status page says so.
- After a change, older full backups keep the password they were written with. Keep an earlier one
  as long as such archives are in the backup folder.
- If the password is lost, the full backup cannot be opened. The archives of the mailboxes are not
  affected.

### How many stay {#vollbackup-aufbewahrung}

The database changes every day, so every run writes a new full backup. What stays: the newest of
each of the last 7 days, before that the newest of each week for 4 weeks, before that the newest of
each month for 3 months. The three numbers can be set. The two newest full backups always stay,
also when the backup did not run for a while.

If you switch the full backup off, the archives already written stay where they are.
**Remove existing full backups** deletes them from the backup folder.

### Checking {#vollbackup-pruefen}

**Verify backup** on the [status page](status#backup) also takes the newest full backup: the app
tests the archive as a whole and compares every table in it with the checksum and the number of
rows the archive itself states. That shows it is readable, complete and unchanged. It is not a
restore test: whether the state can be restored into a database is not checked by this step.

That is what the **restore test** on the status page checks: the app reads the newest full backup
in completely as a trial – schema, every row, counters, the steps up to the state of this version –
into a place of its own in the database, and removes it again afterwards. Nothing changes in the
installation, and no key is written. The test takes a few minutes and needs about as much room as
the database for a while. It only takes a full backup that is on the computer.

### After a failure: restoring {#ausfall}

A full backup can be restored into a **new, empty installation** – not into one that already has
mails, mailboxes or contacts – and only into the same kind of database it comes from (PostgreSQL or
SQLite).

1. Install the app again, in the same or a newer version than the old one. An older version
   refuses the backup and names the version it needs.
2. Open the setup wizard and choose **Restore from a full backup** on the first page. If you put the installation up again with its old files (`config.yaml`), the
   wizard does not start by itself: then open `http://localhost:8080/setup?step=restore` on the
   computer the app runs on. That works while the installation is empty – no sign-in, no mails, no
   mailboxes in the app and no contacts – and from that computer only. With `MA_SETUP=off` or
   `MA_AUTH_PASSWORD` in the environment the way is closed; take them out for the restore.
3. Choose the archive from the backup folder (`_installation/YYYY-MM-DD_HHMM.7z`) and enter the
   **password of the full backup**. The app shows what it found: state, version, number of users,
   mailboxes and mails.
4. **Restore now** reads the state in. Depending on the size this takes a few minutes; meanwhile
   the app only shows a page with the progress.
5. Afterwards the app shows what comes next and the settings from the environment of the old
   installation (`.env`) that you have to set again yourself. Restart the app once.
6. Sign in with the sign-in data of the old installation.

What you should know:

- **Passkeys** only work when the app runs under the same address again. Password, one-time code
  and recovery codes always work.
- **All sessions end.** Every user signs in again.
- **Nothing is done twice.** A mail that was waiting to be sent when the backup was written is not
  sent; its draft is open again. An action in a mailbox that was still pending is not carried out later.
- **Mails deleted since then** appear under “Deleted on server” after the next synchronisation.
- **The originals of the mails** are not in the full backup. After the restore, the app knows all
  mails with text, analysis and tags; for attachments, source and a new analysis it needs the
  originals from the archives of the mailboxes – see [Bring originals back](#originale). While they
  are missing, the app leaves the existing archives unchanged and reports the mailboxes as not
  backed up.
- **Shuttle files** are not in the backup. The app removes transfers whose files are missing and
  notes that in the history.
- If the new installation runs with a key from the environment (`MA_SECRET_KEY`), it has to be the
  one of the old installation; otherwise the app refuses the backup.
- Behind a reverse proxy with a size limit the upload fails. Then open the app directly on the
  computer it runs on.

### Bring originals back {#originale}

**Bring originals back** on the [status page](status#backup) brings the originals of the mails back
from the archives of the mailboxes into the app. It is meant for the time after a full backup was
restored, or after the data folder was lost.

- Only what the app knows and lacks is fetched. What is there already stays untouched; the run can
  be repeated as often as needed.
- Every mail is compared with its checksum before it is stored. What does not match is not taken,
  and counted.
- The backup folder has to be mounted in the new installation and **be completely on the
  computer**. The run skips archives that are only in the cloud storage and names them; load the
  folder onto the computer and start it again.
- The passwords of the archives come back with the full backup, also backup passwords of users'
  own. You do not have to enter anything.
- **What the archives do not hold**, for example mails that arrived after the last backup run, is
  then looked for on the mail server by the next synchronisation of every mailbox. A mail is only
  taken if the server hands it out byte for byte as the app knew it. The status page shows how many
  came back this way.
- Uploaded mails are in no archive and on no mail server and do not come back this way.
- In the setup with separate containers the backup service needs write access to the folder of the
  originals (`data/raw`) for this; the `docker-compose.yml` that comes with the app gives it. Otherwise
  the run reports that it may not write.

## Backup folder in a cloud storage {#cloud}

If the target folder is in a folder that a cloud storage keeps in sync with your computer, the
archives also exist outside the computer. Many of these services can take files off the computer to
save space: the file stays visible in the folder, but its content is only in the cloud and is
loaded again when it is opened. The backup copes with that.

- **Backups keep running.** The app writes new and changed archives as a new file and replaces the
  old one with it. The old one does not have to be on the computer for that.
- **Only archives that are on the computer are verified.** The app does not load anything from the
  cloud. Usually these are the archives written last. If none of a mailbox's archives is on the
  computer right now, it says "Not verified" there – that is not an error, but it says nothing
  about these archives either.
- **Verifying older archives:** load the mailbox's folder onto the computer again in the cloud
  storage, then start **Verify backup**.
- **Keeping everything verifiable:** set the cloud storage to keep the backup folder on the
  computer permanently. That takes the archives' space on the disk.

Under [Settings → Backup](/settings?tab=backup) admins see a hint as soon as the app finds
archives that are not on the computer. **Understood** makes it go away.

[[details:For experts]]
The app recognises whether a file is on the computer by the fact that it takes up less room there
than its size. The folder's name plays no part in this.
[[/details]]


**Not verified does not mean unsafe.** If all archives of a mailbox are only in the cloud storage,
the verification cannot read them. The table then says “not verified” and when the mailbox was last
verified. The dot at the Status icon stays green as long as the mailbox is fetched without errors:
the last run has then seen everything there is, and the archives were tested when they were
written. If the fetching fails for a while, the dot turns yellow, because nobody knows whether
something new is in the mailbox. What the app cannot see: whether a file in the cloud storage was
damaged since it was written. To rule that out, keep the backup folder on the computer for good –
most cloud storages have a setting per folder for that.

## What's in an archive, and the manifest {#manifest}

Inside an archive, messages are sorted by folder (`INBOX/2025-03-14T10-22-05_3f9a1c2e.eml`),
deleted ones under `_deleted/`, plus a **`manifest.csv`** file. The manifest lists every message
with path, date, sender, recipients, subject, folder, Message-ID, checksum (SHA-256) and status.

- `headers_only=yes` means: the message was too large, the archive only holds its headers; the full
  message is only on the mail server.
- Values a spreadsheet would run as a formula are defused – you can open the manifest safely.
- Very long folder names are shortened and made unique with a short checksum.

In addition, each mailbox has an `_index.7z` listing which message is in which archive, and the
backup folder holds a `README.txt` with these instructions in German and English.

## Opening archives {#oeffnen}

With the backup password and a 7z program:

- **macOS:** Keka or The Unarchiver (double-click), or in Terminal `7zz x 2024.7z`,
- **Windows:** 7-Zip,
- **iPhone/iPad:** the Files app together with an app that handles 7z.

Any mail program opens the `.eml` files. Each message can be extracted without unpacking the rest.
