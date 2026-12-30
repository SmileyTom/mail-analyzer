---
title: Message list and sidebar
section: reading
order: 10
keywords: [list, sidebar, mailbox, folder, inbox, conversations, threads, density, phone, swipe, columns]
summary: >-
  Mailboxes and folders on the left, messages in the middle, the open message on the right. How to
  find your way around – on a phone too.
---

## The sidebar {#seitenleiste}

At the top are combined views, below them your mailboxes with their folders.

| Entry | What it shows |
|---|---|
| All inboxes | the inboxes of all mailboxes together |
| 👤 Contacts | only mail from senders in your [address book](contacts); at the top you choose “Inboxes” or “archived too” |
| Newsletters | opens the [overview of your newsletters](newsletters#uebersicht) |
| All messages | everything, from every folder |
| Deleted on server | messages that no longer exist on the server – the app keeps a copy ([more](actions#geloescht)) |
| Uploaded | messages you [uploaded](upload) for checking |
| Drafts, Outbox | when writing is switched on ([more](drafts-outbox)) |
| Saved searches, Tags | see [Tags and saved searches](tags-searches) |

[[shot:mail-list-sidebar|Sidebar with combined views, two mailboxes, saved searches and tags]]

Clicking a mailbox name folds or unfolds it; folded, it shows the number of unread messages in its
inbox. [[key:⌥]]-click folds or unfolds all of them at once. “Saved searches” and “Tags” fold the
same way with a click on their heading; folded, it shows how many there are. The browser remembers
what is folded.

Signs next to a mailbox:

- 🔒 – the mailbox is “Read only”; actions such as archiving are off there.
- **!** – the last sync failed. Details are on the [status page](status#sync-fehler).
- a coloured dot – the [mailbox colour](mailboxes#farben), which also marks its messages in the
  list.

Right-clicking (on a phone: long-pressing) a folder or mailbox name opens a menu to
[create, rename and delete folders](actions#ordner).

### Hiding entries {#ausblenden}

Hide what you don't need: right-click (on a phone: long-press) an entry above the mailboxes or the
heading “Saved searches” or “Tags” → **Hide in the sidebar**. Show it again – and see everything at
a glance – under [Settings → Appearance → Sidebar](/settings?tab=display#seitenleiste).

- The choice applies to your user; other users set their own.
- Hidden views can still be reached through the [search](search) and links.
- Without **Uploaded**, the “Upload message” button and dropping files on the window go away too
  ([more](upload#ziehen)).
- Mailboxes can't be hidden, only folded.

## The message list {#liste}

Each row shows sender, date, subject and the start of the text. Unread messages are bold. Small
signs help you keep track:

- the [traffic light](traffic-light) before the sender (in the simple view),
- 👤 for senders in the address book, red on a deviation,
- 📎 attachment, ⚠ critical indicator, “deleted” for messages deleted on the server,
- ★ for flagged messages – clicking the star flags without opening the message,
- your tags below the subject – a click on one [filters the view](tags-searches#filtern).

New messages appear by themselves: the page checks every 20 seconds and keeps the open message,
your selection and the scroll position. At the bottom, “← Newer” and “Older →” turn the page,
in a search by relevance “← Back” and “Next →”.

Opening a message does not mark it as read – unless you switch that on for the mailbox (“Mark as
read when opened”, see [Mailboxes](mailboxes#zugriff)).

## Conversations {#unterhaltungen}

The **Conversations** button above the list groups replies under the first message of a thread
(permanently also under [Settings → Appearance](/settings?tab=display)). The number next to the
sender tells you how many messages of the conversation are in this view.

- In the reading pane, “Conversation” lists every message of the thread – from other folders too.
- If you select a conversation row and archive it, that applies to **all** its messages in this
  folder – with an active [tag filter](tags-searches#filtern) only to the matching ones.
- The same goes for archive, junk, trash, move, unread and flag in the open message when it is a
  conversation row in the list. If you open another message of the thread through “Conversation”,
  the buttons act on that one only.

## Density and columns {#dichte}

“compact” under Appearance → Density shows more rows at once; “Messages per page” sets how many
messages a page holds. Drag the column dividers to make columns wider or narrower; double-click
resets them. See also [Appearance](appearance#layout).

## On a phone {#handy}

On narrow screens the app shows one column at a time:

- **☰** at the top left opens the mailboxes – or swipe right from the left edge. Swipe left to close
  them again.
- Tap a message to open it. **‹ Back** or swiping right takes you back to the list.
- **Long-press a message** to start [selecting](selection#handy).
- **Long-press a folder** to open the folder menu.
- The menu items at the top (Address book, Statistics, Settings …) are behind **⋯**.
- **Writing and replying** open in the same tab. After sending you are back in the list.

On screens of medium width – a tablet held upright, a window with strong zoom – the app shows two
columns, list and message. There too the mailboxes open with **☰**.
