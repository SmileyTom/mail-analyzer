---
title: Tidying up – archive, junk, trash
section: tidy
order: 10
keywords: [archive, junk, spam, trash, move, read, unread, flag, star, undo, delete, folder, UID, server, Gmail]
summary: >-
  Archive messages, mark them as junk, move them to the trash, move and flag them – directly on the
  server, with undo. Nothing is deleted for good unless you empty the trash.
---

Tidying up only works in mailboxes with **“Read and tidy up”** access
([Mailboxes](mailboxes#zugriff)). With “Read only” the buttons in the open message are greyed out;
hovering over them shows “Mailbox is read-only”.

## The actions {#aktionen}

You'll find them as buttons in the bar at the top of the open message, in the
[action bar](selection#aktionsleiste) for several messages, and as keys. The bar at the top stays in
the same place for every message – even when the verdict is longer – and stays visible while you
scroll. In a narrow window the buttons show only their icon; hover over one to see its name. In the
[simple view](views) on a phone there are only **Archive** and **Trash**, large and with their names;
reply, forward, move, flag, “Mark as junk” and everything else are in the menu **⋯** next to them.

| Button | Key | Effect |
|---|---|---|
| Archive | [[key:e]] | to the archive folder |
| Junk | [[key:!]] | to the junk folder |
| Trash | [[key:#]] or [[key:Del]] / [[key:⌫]] | to the trash folder |
| Move … | [[key:v]] | to a folder of your choice; typing filters the folder list |
| Read / Unread | [[key:u]] | toggle the read status |
| ☆ Flag / ★ Flagged | [[key:s]] | toggle the flag (star) |

You can also click the star directly in the list.

[[shot:actions-toolbar|The buttons in the open message, with the “Undo” notice at the bottom]]

## What happens on the server {#server}

Every action changes the mailbox on the server. Your mail program, your provider's webmail and your
phone see the change straight away. The app records every action in its log and in the message's
[history](tab-structure#verlauf).

The app finds the folders for archive, junk and trash by itself: from the server's markers or from
common names such as “Archive” or “Archiv”. If a folder is missing, it asks whether to create it –
or you pick an existing one with “Choose existing folder …”. Then the action runs.

[[details:Gmail]]
In Gmail, archiving means: the message loses the “Inbox” label and stays in “All Mail”. That is
exactly what the app does.
[[/details]]

## Undo {#rueckgaengig}

After every action a short notice with **Undo** appears at the bottom. Or press [[key:z]] – it
undoes the last action, even after the notice has gone.

## Safety check before every action {#uid-pruefung}

Before the app touches a message on the server, it checks that the stored number (the “UID”) still
holds exactly this message – every header, byte for byte. If another device has moved the message
in the meantime, the app stops instead of hitting a different message by mistake. You'll see
“failed” with a reason; after the next sync it works again.

## Emptying the trash {#nie-loeschen}

“Trash” only moves a message to the trash folder. The app deletes messages from the mail server for
good only with **Empty trash …**: the button stands above the list when you open the trash of a
mailbox, and in the menu when you right-click the folder (on a phone: long-press). The question names
the mailbox and the number of messages.

[[warn]]
On the mail server this can't be undone; the messages disappear from other mail programs too. Copies
stay in the app under [Deleted on server](#geloescht).
[[/warn]]

- **If it takes longer,** it keeps running in the background; you can leave the page.
- **Left in place** is what arrived after the question was opened, what on the server is not exactly
  the copy in the app, and what the app has not stored completely (messages above 200 MB unless set
  otherwise). Subfolders of the trash are not touched.
- **Switch it off** per mailbox: Settings → Mailboxes → Edit → “Allow emptying the trash”.

Many providers also empty the trash on their own, independently of the app.

## “Deleted on server” {#geloescht}

When a message disappears from the server – because you deleted it elsewhere or emptied the trash –
the app keeps its copy. You'll find it under **Deleted on server** in the sidebar and with
`is:deleted` in [search](search). The message then says “Deleted on the server on … – only kept in
the archive.”

### Restoring {#wiederherstellen}

**Restore …** puts the stored copy back on the mail server, with its old date and marked as read. The
button is in the open message, next to the note “Deleted on the server”; under **Deleted on server**
you can also select several messages and restore them together.

- **Folder:** suggested is the one the message was in before the trash or junk folder, otherwise the
  inbox. You can choose another one in the question.
- **No duplicates:** the app first looks whether the message is still in the target folder, in the
  last known folder or in the trash. From the trash it only moves it back.
- **It isn't possible** if the mailbox is “Read only”, switched off or no longer set up, or if the app
  has stored only the headers. The message then names the reason.

If a message is still in the trash you don't need this: just move it back from there.

[[details:How the app notices moves and deletions]]
When a message is missing from a folder, the app waits a while (15 minutes by default). If the same
content shows up in another folder, the message counts as moved; otherwise as removed from the
folder or deleted on the server. Folders the mailbox skips (“Skip folders”) aren't watched – a
message moved there therefore looks deleted.
[[/details]]

## Managing folders {#ordner}

Right-click (on a phone: long-press) a folder or a mailbox name:

| Menu item | Effect |
|---|---|
| New folder … / New subfolder … | creates the folder on the server |
| Rename … | renames it; subfolders move along |
| Delete … | deletes the folder on the server |

System folders such as the inbox or the trash can't be renamed or deleted.

[[warn]]
Deleting a folder can't be undone. If messages are still inside, the app asks and moves them to the
trash first. In Gmail you can instead remove only the label – the messages stay in “All Mail”.
[[/warn]]
