---
title: Backup
section: running
order: 20
keywords: [backup, 7z, encrypted, AES-256, backup password, restore test, verify backup, manifest, archive, restore]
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
- [Uploaded](upload) messages are not backed up. A mailbox can be left out with “Include in backup”
  ([Mailboxes](mailboxes#zugriff)).

## Switching it on {#einschalten}

Easiest in the setup assistant. Later under [Settings → Backup](/settings?tab=backup) (admins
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
- After a change, the next run rewrites all archives with the new password.

### Your own password with several users {#eigenes-passwort}

When several people use the installation, each of them can set their own backup password under
**My backup**. Their archives can then only be opened by whoever knows that password – not even the
admin. Without the password these messages are lost from the backup. Their archives are in the
backup folder under `users/<name>/`.

## Status and restore test {#wiederherstellungstest}

The [status page](status#backup) shows the target folder, the last and next run, the last
verification and, per mailbox, archives, messages, size and when it was last written.

- **Back up now** starts a run right away (within about 10 seconds).
- **Verify backup** is a real restore test: for each mailbox the app fully tests a random archive,
  decrypts some messages and compares them with the originals.

Warnings appear there when the backup service doesn't report, the last run failed, the last
successful backup is older than a day, or the verification found errors.

[[shot:backup-status|The backup section of the status page with last run, last verification and the buttons]]

## Backup folder in a cloud storage {#cloud}

If the target folder lies in a folder that a cloud storage keeps in sync with your computer, the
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
