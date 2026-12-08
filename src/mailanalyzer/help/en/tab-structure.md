---
title: Structure, Raw and History tabs
section: analysis
order: 60
keywords: [structure, MIME, parts, attachment, raw, source, eml, history, events, locations, UID, SHA-256]
summary: >-
  How the message is built, its complete source and everything the app knows about its path through
  your folders.
---

## Structure {#struktur}

A message often consists of several parts: a plain-text version, an HTML version, embedded images
and attachments. The **Structure** tab shows this as a tree. Each part lists its type, file name,
character set and size; single parts can be saved with “download”.

That helps when something doesn't fit – an attachment whose type doesn't match its extension, or
an HTML version that shows something completely different from the text version.

[[warn]]
Downloaded parts are the original data. Don't open attachments from suspicious messages.
[[/warn]]

## Raw {#rohdaten}

The complete source of the message, exactly as it came from the server. Very large messages are
truncated to 2 MB on screen; “show all” opens the full text. **Download .eml** in the **⋯** menu at
the top of the message saves the original file – byte for byte, so others can verify the signatures too.

## History {#verlauf}

The **History** tab tells the message's story in the app:

- **Events** – when the app found the message, when it was moved, removed from a folder, deleted
  on the server or restored, and which [actions](actions) you took.
- **Locations** – which mailboxes and folders the message is or was in, with UID, flags, first
  appearance and status (“present”, “missing since …”, “removed …”).
- At the very bottom, the **SHA-256** checksum of the original file. The app uses it to recognise
  the same message in different folders.
