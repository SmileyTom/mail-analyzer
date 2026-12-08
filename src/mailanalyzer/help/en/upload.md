---
title: Uploading and checking messages
section: reading
order: 30
keywords: [upload, eml, mbox, zip, source, paste, drag and drop, uploaded, msg, Outlook]
summary: >-
  You can check a suspicious message without connecting a mailbox: drop the file on the window or
  paste its source. Uploaded messages are kept apart under “Uploaded”.
---

## Dropping a file on the window {#ziehen}

Drag one or more files anywhere onto the mail view. The app accepts

- `.eml` – a single message,
- `.mbox` – many messages in one file,
- `.zip` – containing `.eml` or `.mbox` files.

Instead of dragging, you can use **Upload message** in the top bar.

If you don't need uploads, hide **Uploaded** in the [sidebar](mail-list#ausblenden): the button
and dropping files go away too. Messages already uploaded stay. Without a connected mailbox,
“Uploaded” is the main view and can't be hidden.

[[shot:upload-dropstart|The drop area under “Uploaded” with “Drop a message here” and “Paste message source”]]

Outlook `.msg` files are not supported – save the message as `.eml` instead.

## Getting a message as a file {#datei}

| Program | How |
|---|---|
| Apple Mail | drag the message from the list straight onto the window – or File → Save As … → “Raw Message Source” |
| Thunderbird | drag the message onto the window – or File → Save As → File |
| Outlook (new) and on the web | open the message → “…” → Save as or Download |
| Outlook (classic) | forward the message to yourself as an attachment and save the attachment – or copy File → Properties → “Internet headers” and paste them (headers only) |
| Gmail | open the message → ⋮ → “Show original” → “Download original” |
| your provider's webmail | open “Source” or “View message source” in the message, copy everything and paste it |

## Pasting the source {#einfuegen}

If you've copied the source, just press [[key:⌘]] + [[key:V]] (Windows/Linux: [[key:Ctrl]] +
[[key:V]]) anywhere in the mail view – not inside an input field. Or open **Paste message source**
under “Uploaded” and click **Analyse**.

[[warn]]
Copying sometimes loses line breaks or spaces. [DKIM](dkim) then fails even though the message is
genuine. For a reliable result, save the message as a file.
[[/warn]]

## A suspicious message forwarded to you {#weitergeleitet}

If someone forwarded a suspicious message to you **as an attachment**, upload the forward. The app
then offers “Analyse attached message” and checks the attached message byte for byte – its
signatures can still be verified. A message forwarded inline (in the text) can't be checked this
way: the original headers are missing.

## Under “Uploaded” {#hochgeladen}

- Uploaded messages appear under **Uploaded** in the sidebar, kept apart from your mailboxes. Use
  `is:upload` to find them in [search](search).
- They are not backed up and – depending on the setting – are deleted automatically after a number
  of days. An admin sets this under [Settings → Features](/settings?tab=features), where all
  uploaded messages can also be deleted at once.
- An uploaded message has no verdict from your provider. The check therefore relies entirely on the
  app's [own verification](analysis-overview#provider-vs-eigene), and the traffic light is stricter
  with old messages.
- If you upload headers only, DKIM can't be verified (DKIM covers the text too). SPF alone does
  not confirm the sender here: which server delivered the message is stated in a Received line
  that may also come from the sender. For uploaded messages only a valid seal (DKIM) confirms the
  sender.

The messages stay on your computer. For the checks the app looks up public DNS records; the
operator of the sender domain can see that its records were looked up. Web fetches (MTA-STS
policy, brand logo, key from the Web Key Directory) are not made for senders the app knows only
from uploaded messages.
