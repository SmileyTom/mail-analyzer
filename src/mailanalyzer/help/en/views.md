---
title: Simple or expert
section: start
order: 30
keywords: [view, simple, expert, tabs, layout, technical details, switch]
summary: >-
  The simple view shows a traffic light and explanations, the expert view every check result in
  its own tab. You can switch at any time and choose which tabs appear.
---

The same checks, two ways of showing them. Switch with the **Simple** button above the message list
or under [Settings → Appearance](/settings?tab=display) in the “View” section.

## Simple view {#einfach}

For a quick, safe look:

- a [traffic light](traffic-light) in the list and at the top of the message,
- the **real sender address** below the name – and a warning when the message poses as a
  well-known company,
- reasons in plain language,
- **links open only after a check page** that shows where they really lead; addresses with
  look-alike characters are flagged,
- dangerous attachments are shown in red and ask before downloading,
- known senders are marked “✓ known”, imitators are flagged.

Each of these parts can be switched off separately in the settings. The technical tabs are hidden
at first; “Show technical details ›” below the message reveals them (switch “Show technical tabs
only on request”).

## Expert view {#experte}

For every detail. Above the message the check results appear as small badges
([[pill:pass]] [[pill:fail]] …), below them the tabs:

| Tab | Content |
|---|---|
| Message | the message itself, attachments, tags |
| Indicators | links, attachments, sender – see [Indicators](tab-indicators) |
| Authentication | DKIM, SPF, DMARC, ARC, BIMI – see [Authentication](tab-auth) |
| Route | the path through the servers – see [Route](tab-route) |
| Encryption | end-to-end (OpenPGP, S/MIME), signatures, transport security of the domain – see [S/MIME and OpenPGP](e2e) |
| Headers | every header line – see [Headers](tab-headers) |
| Structure, Raw, History | structure, source, events – see [Structure, raw and history](tab-structure) |

The tabs deliberately carry the technical terms that mail programs, providers and experts use –
so they can be found again in guides and error messages. Hovering over a tab shows a short
explanation:

- **Route** – which servers the mail passed, hop by hop, with time and encryption of each leg
  (from the `Received` lines).
- **Headers** – every header line of the mail as it arrived, with explanations.
- **Structure** – how the mail is put together from parts (MIME): text, HTML, images, attachments.
- **Raw** – the complete source, exactly as the server delivered it.
- **History** – what happened to the mail in the app: fetched, moved, tagged, checked.

In the list the expert view can show DKIM/SPF/DMARC badges next to every message (“DKIM/SPF/DMARC
badges in the list”).

[[shot:views-expert-tabs|Expert view: badges and tabs above an open message]]

## Which tabs appear {#reiter}

Under [Settings → Appearance → Visible tabs](/settings?tab=display) you show or hide tabs.
“Message” is always there.

## Layout {#layout}

Also under Appearance:

- **Layout:** “3 columns (like Apple Mail)” or “List on top, preview below”.
- **Density:** “normal” or “compact” (more messages at once).
- **Column width:** drag the divider between the columns; double-click resets it.

More options for the look of the app are under [Appearance](appearance).
