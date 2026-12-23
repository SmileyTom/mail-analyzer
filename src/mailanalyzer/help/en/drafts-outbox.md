---
title: Drafts and outbox
section: writing
order: 20
keywords: [draft, drafts, autosave, undo, outbox, sent, failed, unclear, test mail, send again]
summary: >-
  The app saves drafts continuously and keeps them to itself. After sending there's a short window
  to take a message back; the outbox shows what happened to each one.
---

## Drafts {#entwuerfe}

While you write, the app saves the draft every few seconds. Drafts live **only in the app**, not in
your mailbox's Drafts folder – so your phone doesn't see them.

- **Drafts** in the sidebar lists every open draft; a click opens it in the editor.
- **Delete draft** to the right of the buttons in the editor discards it.

### One draft, two windows {#versionen}

Every save gets a new version number. If you have the same draft open in two windows and save in
the older one, the app refuses: “This draft has been saved elsewhere in the meantime … Please reload
the page.” That way an old window never overwrites a newer state. Reload the page and carry on
there.

## Undo after sending {#rueckgaengig}

After **Send**, the app sends the message on its own. **You don't have to wait**: close the window or
go back to the message list. A short period runs first (10 seconds by default): if you click
**Undo** in that time – in the editor or in the outbox – nothing goes out and you can keep editing.
After that the message is on its way. An admin sets the period under [Settings → Features](/settings?tab=features) (0 switches it off).

## Outbox {#postausgang}

The **Outbox** in the sidebar shows every message you sent, with its state. Until it has really been
sent it is listed only here; after that it also appears in “Sent” within seconds. If sending failed
or is unclear, a note stands above the message list until you have sent the message again or hidden
it.

| Status | Meaning | What you can do |
|---|---|---|
| waiting | The message is waiting for the undo period to end or for another attempt. | Undo |
| being sent | The app is transferring it right now. | |
| sent | Your provider's server accepted it. | |
| failed | Sending didn't work, even after several attempts. The reason is shown below. | Send again, Open draft, Hide |
| cancelled | You took the message back. | Open draft, Hide |
| unclear | see below | Send again, It arrived, Hide |

The **Sent folder** column says whether the copy was stored in “Sent”. If that failed, **Store
again** stores it afterwards.

The app retries temporary errors several times by itself. If something doesn't get through at all,
the [status page](status) shows a notice too.

### “unclear” {#unklar}

The connection to the server broke off while the message was being transferred. The app can't know
whether it arrived – so it **never resends such messages automatically**, to avoid anyone getting
the message twice. Check the Sent folder in your webmail or ask the recipient, then click **It
arrived** or **Send again**.

## Test mail {#testmail}

Under [Settings → Mailboxes](/settings?tab=accounts) every mailbox that may send has a **Test mail**
button. It sends a message to your own address. Once it has arrived in the inbox, the outbox shows
“Arrived – view analysis” with the results for [DKIM](dkim), [SPF](spf) and [DMARC](dmarc). That
way you see how your own mail looks to others.
