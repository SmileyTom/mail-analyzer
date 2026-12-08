---
title: Tags and saved searches
section: tidy
order: 20
keywords: [tag, label, keyword, colour, saved search, save search, sidebar, local]
summary: >-
  Tags are labels that live only in the app – the server never sees them. Saved searches put a
  search into the sidebar.
---

## Tags {#tags}

Tags are your own labels, such as “phishing”, “invoice” or “done”. They exist only in the app and
are **never written to the mail server**.

- **Add:** type into the **+ Tag** field in the open message and press [[key:↩]]. Existing tags are
  suggested; a new name creates a new tag.
- **Remove:** click the × on the tag in the message.
- **Find:** tags are listed in the sidebar with the number of their messages. A click shows every
  message with that tag – that's the search `tag:"name"` (see [Search](search#filter)).
- **Colour:** click the coloured dot before the tag in the sidebar. Choose a colour, your own
  colour or “Automatic”.
- **Rename and delete:** under [Settings → Appearance → Tags](/settings?tab=display). Deleting
  removes the tag from all messages; the messages themselves stay.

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
