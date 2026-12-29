---
title: Writing mail
section: writing
order: 10
keywords: [write, send, reply, forward, as attachment, editor, formatted, HTML, plain text, quote, warning, limits, signature, attachment]
summary: >-
  New message, reply or forward – in plain text or formatted. Before sending, the app checks
  recipients and content for common mistakes and traps.
---

## Before you start {#voraussetzungen}

Writing is off until you need it:

1. An admin switches on “Write and send mail” under
   [Settings → Features](/settings?tab=features).
2. In the mailbox you switch on “Send mail from this mailbox”. That needs “Read and tidy up”
   access, because the app stores the sent message in “Sent” and marks replied messages. See
   [Mailboxes](mailboxes#senden).

Then **✎ New message** appears at the top (key [[key:n]]), and every message gets buttons for replying and forwarding on the
right of the bar at the top.
The editor opens in its own tab.

## Replying and forwarding {#antworten}

| Button | Key | Effect |
|---|---|---|
| ↩ Reply | [[key:r]] | to the sender (or to the reply-to address) |
| ↩↩ Reply all | [[key:a]] | to the sender and all recipients, without your own addresses |
| Forward ▾ → Forward | [[key:f]] | forward the text, without attachments |
| Forward ▾ → Forward with attachments | | forward text and attachments |
| Forward ▾ → Forward as attachment | | attach the original unchanged as an `.eml` |

**Forward as attachment** is the right way to send spam or phishing to a reporting service or your
IT people: every header and signature stays intact, so the recipients can check the message just as
you did.

After sending, the app stores a copy in your Sent folder and gives the original the replied or
forwarded arrow – like any other mail program.

## The editor {#editor}

- **From:** the sender address; with several mailboxes you choose here.
- **To, Cc, Bcc:** while you type, the app suggests addresses – contacts from your
  [address book](contacts) first. Choose with [[key:↑]] [[key:↓]], take with [[key:↩]]. The 👤
  button opens the address book to pick from. Every recipient becomes a small card: × removes it, a
  click on the name changes it. You can paste several addresses at once. **Red** means the address
  isn't valid; the reason is shown below. **Yellow** means: look twice; the reason is shown
  below. Either the domain looks confusingly like a known one or contains special characters. Or
  the name before the address does not fit it: it mentions another address itself, or your address
  book has it with another one. In a reply the names come from the message you answer; the mail
  always goes to the address on the card. Yellow is only a note, you can send all the same.
- **Attach files:** the button at the bottom, or drag the files into the window. Pasting works too
  ([[key:Ctrl]] + [[key:V]], Mac: [[key:⌘]] + [[key:V]]), for example for a screenshot. The limits
  for size and number are shown below the text. Whole folders can't be attached.
- **Send:** the button at the bottom (on a phone at the top) or [[key:Ctrl]] + [[key:↩]] (Mac:
  [[key:⌘]] + [[key:↩]]). If an attachment is still uploading, the app waits for it. [[key:↩]] on
  its own never sends.

If a [signature](mailboxes#senden) is set up, it's already in the text.

[[shot:compose-editor|The editor with formatting switched on and the formatting bar]]

## Plain text or formatted {#formatiert}

The **Aa Formatting** button switches this message between plain text and formatted text. Formatted,
you have: bold, italic, underline, strikethrough, heading, normal text, bulleted list, numbered
list, quote, insert and remove link, and “Remove formatting”.

| Windows/Linux | Mac | Effect (formatted only) |
|---|---|---|
| [[key:Ctrl]] + [[key:B]] | [[key:⌘]] + [[key:B]] | bold |
| [[key:Ctrl]] + [[key:I]] | [[key:⌘]] + [[key:I]] | italic |
| [[key:Ctrl]] + [[key:U]] | [[key:⌘]] + [[key:U]] | underline |
| [[key:Ctrl]] + [[key:K]] | [[key:⌘]] + [[key:K]] | insert link |

- Links may only use `https://`, `http://` or `mailto:`. Clicking a link in the editor doesn't open
  it; it lets you edit it.
- Content pasted from web pages or documents is cleaned up.
- Formatted messages always go out together with a plain-text version.
- If you switch formatting off, the app asks first and continues in plain text.

What new messages and replies start with is set under
[Settings → Appearance → Writing](/settings?tab=display): “New messages” as “Plain text” or
“Formatted (HTML)”, “Replies and forwards” “like the original message”, “always plain text” or
“always formatted”. “Write plain text in the normal font” shows the plain-text field in the same
font as the rest of the app; the message sent stays the same.

## Quoting {#zitate}

When replying and forwarding, the app quotes the original.

- Images and styles of the original are removed – so no tracking pixels end up in your reply.
- Text the message itself hides is left out of the quote: parts switched invisible, type of size 0,
  transparent type or type in the colour of its background, and parts moved out of the picture. So
  nothing you have not seen goes on under your name. The app is no browser here and does not
  recognise every way of hiding – read a quote through before you pass it on to others.
- A message with a **red traffic light** is quoted as text only, even if you write formatted.
- Very long originals are shortened; a note in the text says so.

## Warnings before sending {#warnungen}

Before sending, the app checks the message. If it finds something, **Please check:** appears with a
list. You decide: **Keep editing** or **Send anyway**.

[[shot:compose-warnings|The “Please check:” box with two warnings]]

| Warning | What's behind it |
|---|---|
| Recipient domain with special characters (punycode) | The address contains special characters – some look confusingly like familiar letters ([more](phishing-tricks#lookalike)). |
| Recipient domain looks like a known domain | A typo – or a trap, such as `examp1e.com` instead of `example.com`. |
| The reply goes to a different domain than the sender | The message you're replying to has a different reply-to address (with "Reply all" also a different address for replies to all) – a common scam trick ([more](phishing-tricks#reply-to)). |
| The mail being answered failed DMARC | The sender of the original wasn't confirmed ([DMARC](dmarc)). |
| Attachment mentioned, but nothing attached | The text says something like “attached”, but nothing is. |
| No subject | |
| Many visible recipients – use Bcc? | From 10 recipients in To and Cc, everyone sees everyone else's address. |

Depending on your [security settings](app-security#erneut-anmelden) the app may also ask you to
sign in again before sending.

## Limits {#limits}

So that a hijacked account can't become a spam cannon, there are upper limits. The defaults:

| Limit | Default |
|---|---|
| recipients per message (To, Cc, Bcc) | 50 |
| new recipients per message (you've never written to) | 10 |
| messages per hour and mailbox | 30 |
| messages per day and mailbox | 200 |
| messages per hour, all mailboxes | 60 |
| attachments per message | 20 files, 25 MB in total |

An admin sets the attachment limits under [Settings → Features](/settings?tab=features), the others
in `config.yaml` under `compose.limits`. Many providers don't accept more than 20–50 MB anyway;
attachments grow by about a third when sent.

## AI help while writing {#ki}

If an [AI provider](ai-mcp#schreibhilfe) is set up, a bar above the text offers “Suggest reply”
(short, friendly, formal), “Shorten”, “Spelling” and translation. The suggestion appears next to your
text; your text changes only when you click **Use**. Sending is always up to you.
