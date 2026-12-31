---
title: Welcome to mail-analyzer
section: start
order: 10
keywords: [start, getting started, first steps, overview, phishing, mailbox, read-only]
summary: >-
  What the app does for you, what it deliberately doesn't do, and how to get going in a few
  minutes. Your mailboxes stay untouched until you act yourself.
---

mail-analyzer checks every email: does it really come from the sender it claims, and does it
contain typical scam tricks? The app runs on your own computer or server – your mail is never
passed on to anyone.

[[shot:welcome-overview|The main window: mailboxes on the left, message list in the middle, open message on the right]]

## What the app does {#was-sie-tut}

- **Checks mail:** For every message the app verifies the sender ([SPF](spf), [DKIM](dkim),
  [DMARC](dmarc)), the [route the message took](mail-route) and the content (links, attachments,
  sender name). You see the result as a [traffic light](traffic-light) or in detail in the
  [expert view](views).
- **Reads your mailboxes:** It connects to your mailboxes over IMAP, fetches a copy of every
  message and checks it automatically – including mail you've had for years.
- **Checks single messages:** You can [upload](upload) a suspicious message without connecting a
  mailbox at all.
- **More if you want it:** tidying up (archive, junk, trash), [writing mail](compose), an
  [encrypted backup](backup) and an [AI second opinion](ai-mcp) – each switched on separately.

## What the app doesn't do {#was-sie-nicht-tut}

- **It changes nothing without you.** A new mailbox starts as “Read only”: the app fetches copies
  but doesn't even mark anything as read. Your mail program and your phone see everything as
  before. Only with “Read and tidy up” can you move messages from the app – and even then only what
  you click happens.
- **It deletes for good only when you empty the trash** and confirm the question
  ([more](actions#nie-loeschen)). “Trash” itself only moves to the trash folder. Messages that
  disappear from the server stay readable in the app.
- **It never opens links or runs attachments.** The checks work with the message alone. Images
  from the internet (often [tracking pixels](tracking)) load only when you click.
- **It doesn't talk to the outside world,** except to your mailboxes and to public DNS records
  needed for the checks. Update checks and AI providers stay off until you switch them on.

## First steps {#erste-schritte}

1. **Run the setup.** On first start a wizard walks you through language, how you want to use the
   app (“Analysis only”, “Read mailboxes” or “Mail program”), [protecting the app](app-security),
   [mailboxes](mailboxes) and the [backup](backup).
2. **Pick a view.** New to all this? Switch to **Simple** above the message list – every message
   then gets a traffic light with an explanation in plain language. See
   [Simple or expert](views).
3. **Open a message** and read the verdict at the top. What the colours mean is explained under
   [The traffic light](traffic-light).
4. **If in doubt:** don't reply, don't click links, don't open attachments. “Report” at the top of
   the message gives you a summary to pass on ([Report and compare](report-compare)).

[[tip]]
Press [[key:?]] in the mail view to come back here any time. All keys are listed under
[Keyboard shortcuts](shortcuts).
[[/tip]]

## Finding your way {#navigation}

| Top right | What's there |
|---|---|
| Mail | mailboxes, message list and reading pane |
| Address book | your [contacts](contacts) and how their mail is expected to be authenticated |
| Ask | [questions about your mail](ai-mcp#fragen) – only when an AI provider is set up |
| Statistics | an [overview](statistics) of all messages |
| Status | [sync, backup and errors](status) |
| Help | these pages |
| Settings | everything else, grouped on the left |

In a narrower window the bar shows only the icons; hover over one to see its name. On a phone these
items sit behind **⋯** at the top right.
