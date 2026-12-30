---
title: Tracking and remote content
section: knowledge
order: 110
keywords: [tracking, pixel, web beacon, remote content, images, privacy, newsletter, click tracking, preview, attachment, PDF]
summary: >-
  Many messages load images from the internet when opened, telling the sender that and when you
  read them. The app blocks this by default.
---

## In one sentence {#kurz}

Remote content such as tracking pixels tells the sender you opened the message – so the app only
loads it when you want it to.

## In everyday terms {#alltag}

Imagine a letter with a tiny slip inside: "When you read this, please call this number." Your
letterbox would make that call automatically – and the sender would know when you read the
letter and roughly where you are. That's exactly how a tracking pixel works.

## How it works {#wie}

[[diagram:tracking]]

Many messages contain images that aren't inside the message but are loaded from the sender's
server when you open it. A **tracking pixel** is such an image – a single dot, invisible. When
it loads, the server learns:

- that and when the message was opened, and how often,
- your IP address, so roughly where you are,
- often which program you use.

For fraudsters that means: this address is live, worth another try.

Links are often routed through a counting server too (click tracking). That's common in
newsletters.

## What you see in the app {#ergebnis}

- Remote content is **blocked**. Above the message you see how many items were blocked, with a
  "Load remote content" button. It loads them for this view only.
- Default exception: contacts whose mail is authenticated as usual. You can change that, or
  allow remote content in general, under [Appearance](/settings?tab=display).
- The message is shown in isolation: no scripts run, remote fonts and style sheets are blocked.
- The **Indicators** tab reports a mailing service's click tracking as [[pill:warn]].
- Brand logos ([BIMI](bimi)) are fetched by the app itself, once per domain – never by your
  browser when you open a message, and never for domains it knows only from uploaded messages.

[[shot:remote-blocked|Notice above the message: remote content blocked]]

## Preview of attachments {#vorschau}

Next to pictures (PNG, JPEG, GIF, WebP) and PDF files there is **Preview**. One click shows the file large,
over the whole page. With the arrows at the edge, the arrow keys or by swiping you leaf through all
attachments of the message that can be shown; **Download** at the top fetches the file, **×** or Esc closes.
In a PDF you turn the pages with the arrows above the page.

[[shot:attachment-previews|Attachments of a message: below them the row of small pictures]]

- **The sender learns nothing about it:** the attachment is part of the message and already in the app.
- For contacts whose mail is authenticated as usual, the first pictures and PDF files appear by themselves
  as small pictures in a row above the text. A click on one opens it large. You can switch that off under
  [Appearance](/settings?tab=display).
- Links, scripts and forms in a PDF do nothing in the preview.
- There is no preview with a red light, for suspicious attachments and for very large files.
- A preview is not a check: a PDF that looks harmless can still be a forged invoice.

## What you should do {#tun}

Load remote content only for senders you trust. Never for suspicious messages – loading it
alone tells the fraudster that your address is being read.

## For experts {#fachleute}

[[details:For experts]]
- HTML is sanitised with nh3 (no scripts, event handlers, forms, iframes) and served with a CSP
  that forbids scripts and – unless allowed – every remote request; it is displayed in an
  `iframe sandbox` without `allow-scripts`, referrer policy `no-referrer`.
- Counted: `src`/`background` with `http(s)://`, `url(…)` in `style` attributes and `<style>`
  blocks (CSS escapes included); `@import` is removed. `cid:` and `data:image/` images stay
  allowed – they are part of the message.
- The analysis never fetches links and never runs attachments.
- Preview: the first bytes decide, not the name or the declared type; never SVG. Pictures up to 20 MB and
  50 megapixels, PDF up to 25 MB. PDFs are read by PDF.js in the browser, in an
  `iframe sandbox="allow-scripts"` without an origin and with a CSP without network access and without `eval`.
[[/details]]
