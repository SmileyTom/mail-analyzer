---
title: Tags and saved searches
section: tidy
order: 20
keywords: [tag, filter, tag filter, label, keyword, colour, saved search, save search, sidebar, local]
summary: >-
  Tags are labels that live only in the app – the server never sees them. Saved searches put a
  search into the sidebar.
---

## Tags {#tags}

Tags are your own labels, such as “phishing”, “invoice” or “done”. They exist only in the app and
are **never written to the mail server**.

- **Add:** type into the **+ Tag** field in the open message and press [[key:↩]]. Existing tags are
  suggested; a new name creates a new tag.
- **Automatically:** tags on a [contact or a domain](contacts#tags) are given to new messages from there
  if they are confirmed.
- **Remove:** click the × on the tag in the message.
- **Find:** the sidebar lists the tags of the [current view](#seitenleiste). For every message with a
  tag, open “All messages” and click the tag there, or search for `tag:"name"`
  (see [Search](search#filter)).
- **Colour:** click the coloured dot before the tag in the sidebar. Choose a colour, your own
  colour or “Automatic”.
- **Rename and delete:** under [Settings → Appearance → Tags](/settings?tab=display). Deleting
  removes the tag from all messages and from the address book; the messages themselves stay.

### Tagging several messages at once {#mehrere}

[Select](selection) messages and click **Tag …** in the bar at the bottom, or press [[key:t]]. Without
a selection, [[key:t]] applies to the open message.

- A **tick** means all selected messages carry the tag, a **dash** only some of them. A click on the
  dash gives the tag to all, another click takes it off all.
- **With the keyboard:** type the first letters and press [[key:↩]]. That adds the tag with this name,
  otherwise the first match, and closes the choice. If none matches, a new tag is created.
- **New tag:** type its name and click **New tag:**.
- **Made a mistake?** **Undo** in the message at the bottom, or [[key:z]], restores what was there
  before: messages that already had the tag keep it.

This also works in “Read only” mailboxes, because tags stay in the app. A
[conversation row](mail-list#unterhaltungen) stands for its messages in that folder; the top of the
tag choice says how many messages it is about.

### Tags in the sidebar {#seitenleiste}

The sidebar lists only tags that occur in the open folder or view, with the number of their messages
there. A click filters the view, a second one removes the filter. “All messages” lists every tag; a
search lists the tags of its results.

To see every tag everywhere, switch off “Show only the tags of the current view” under
[Settings → Appearance → Sidebar](/settings?tab=display#seitenleiste). The numbers then count all
messages, and a click shows every message with the tag.

### Filtering a view by tags {#filtern}

Use the row above the list to choose several tags at once, or messages without a tag. The filter
applies to the current folder or a view such as “All inboxes”:

- **Tags ▾** opens all tags with the number of their messages in this view. Tick one or more; the
  list changes at once. **Without a tag** shows messages that have no tag yet.
- **Quicker:** click a tag in the message list or in the open message. Only that tag then applies; a
  second click removes the filter. On a phone this works in the open message; in the list, tapping
  opens the message.
- **Several tags:** “any of them” shows messages with at least one of the tags, “all” only those that
  carry all of them.
- **Removing:** × on a tag takes it out, **Reset** removes the whole filter.

A search applies on top of the filter and then starts in the filtered view; **Everywhere** is one
click away. “Save search” remembers the search only, not the filter.

Opening another folder ends the filter. To take it along, set “Tag filter when changing folders” to
“keep it” under [Settings → Appearance → Message list](/settings?tab=display). A saved search in the
sidebar always starts without the filter.

With grouped [conversations](mail-list#unterhaltungen), only the matching messages count. Archive,
move and trash then act on those only.

### Many tags {#viele-tags}

To keep the sidebar tidy:

- The most used tags come first; tags with the same number by name.
- From 11 tags on, the sidebar shows the first 8; **Show all …** unfolds the rest, **Show fewer**
  folds it again. Above them, **A–Z** sorts by name and **Most used** by number of messages again.
- From 12 tags on, a **Find tag …** field sits above them: typing filters the list (case and
  accents don't matter), [[key:↩]] opens the first match, [[key:Esc]] clears the field.
- Under “All messages”, a tag no message carries any more stands pale at the end.
- A click on the heading **Tags** folds the whole group.

The browser remembers the order, “show all” and what is folded.

[[tip]]
An AI program may set tags if you allow it under [AI & MCP](ai-mcp#mcp). Every change is logged
there.
[[/tip]]

## Saved searches {#gespeicherte-suchen}

If you often search for the same thing – say all `dmarc:fail` messages from last month – save the
search:

1. Enter the search and run it.
2. Click **Save search** next to the list title.
3. Give it a name.

The search then appears under **Saved searches** in the sidebar. A click runs it again; the × next
to it deletes the entry (the messages are untouched).

If you don't need the “Saved searches” or “Tags” group in the sidebar, hide it with a right-click
on its heading ([more](mail-list#ausblenden)).

## Taking them to another installation {#export}

Under [Settings → Export & import](/settings?tab=transfer) you download tags, saved searches,
contacts and your appearance settings as one file. When you import it into another installation,
tags find their messages again by Message-ID once the messages have been fetched from the server.
Importing only adds: anything already there stays as it is.
