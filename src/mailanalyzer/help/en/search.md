---
title: Searching
section: search
order: 10
keywords: [search, filter, free text, from, to, subject, dkim, spf, dmarc, risk, tag, account, after, before, negate, relevance, sort]
summary: >-
  Free text finds words in subject, sender, recipients and body. Filters such as dmarc:fail or
  has:attachment let you search for check results and properties.
---

The search box is at the top of the mail view; [[key:/]] jumps into it. Search covers **all**
messages: every mailbox, every folder, including uploaded messages and those deleted on the server.
Only with an active [tag filter](tags-searches#filtern) it starts in the filtered view.

The app only reloads the list; an open message stays open, and the browser's back button leads to the
previous search.

## Suggestions {#vorschlaege}

While you type, the app suggests contacts, senders, [tags](tags-searches) and filters. [[key:↓]] and
[[key:↑]] choose, [[key:Enter]] accepts. With nothing chosen, Enter searches for what is in the field.

The empty field shows your recent searches. They stay in this browser only; the list is not sent to the
app. **Clear recent searches** removes them, **Stop remembering** switches this off.

## Filtering without typing {#filterfenster}

The button next to the search field opens a window with sender, recipients, subject, period, mailbox, tag
and ticks for attachment, unread and flagged. The expert view adds indicators, DKIM, SPF and DMARC.
**Apply** writes the matching filters into the search field.

Active filters appear as labels above the list; a click on **×** removes one. When a search finds
nothing, the app shows which change would bring how many messages.

## Free text {#freitext}

Just type words. The app finds what appears in the subject, sender name, sender address,
recipients, names of attachments or body; with several words, all of them must appear. Search terms are highlighted in the
list, and for hits in the body the matching passage is shown.

| Input | Finds |
|---|---|
| `invoi` | words that begin like this: “invoice”, “invoices” (from three characters on, shorter ones only as a whole word) |
| `"invoice"` | exactly this word |
| `"your invoice"` | exactly these words in a row |
| `invoice -reminder` | without words beginning with “reminder”; also with a phrase: `-"your invoice"` |
| `invoice OR reminder` | one of the two (`OR` in capitals, only between search words) |
| `müller` | also “Mueller” and the other way round; likewise `cafe` and “Café”, `strasse` and “Straße” |
| `example.com` | the domain in the text, and messages sent from or to there or a subdomain |

[[tip]]
In subject and sender, a word of four letters or more also finds longer ones that contain it: `port`
finds “airport”. In the body only the beginning of a word counts. For exactly this word, put it
in quotes.
[[/tip]]

## Filters {#filter}

Filters take the form `key:value`. Put values with spaces in quotes: `subject:"Your invoice"`.
Upper and lower case don't matter.

| Filter | Finds |
|---|---|
| `from:example.com` | sender – address or name contains the value |
| `to:me@example.org` | recipients contain the value |
| `subject:invoice` | subject contains the value |
| `dkim:fail` · `spf:softfail` · `dmarc:none` · `arc:pass` | result of the app's own check. Values: `pass`, `fail`, `softfail`, `neutral`, `none`, `temperror`, `permerror` |
| `d:example.org` | signed with [DKIM](dkim) by exactly this domain |
| `risk:high` · `risk:warn` · `risk:ok` | level of the [indicators](tab-indicators): critical, hint, clean |
| `is:suspicious` | same as `risk:high` |
| `has:attachment` | with an attachment |
| `filename:invoice` | name of an attachment contains the value |
| `is:unread` · `is:read` | unread or read – unread only while the message is in a folder |
| `is:flagged` | flagged (star) |
| `is:deleted` | deleted on the server |
| `is:upload` | uploaded by you |
| `is:unanalyzed` | not checked yet |
| `tag:phishing` | with this [tag](tags-searches) (full name) |
| `is:contact` | sender is in the [address book](contacts) |
| `contact:"Anna Berg"` | messages from a contact – name or address contains the value |
| `list:news.example.org` | a [newsletter](newsletters#uebersicht) or mailing list, by its identifier (`List-Id`) or, without one, by the sender address |
| `contact:mismatch` · `contact:changed` · `contact:ok` | contact authenticated differently than usual · signed differently · as usual ([more](contacts#bewertung)) |
| `account:anna-example-org` | from this mailbox – its ID is in the address bar when you edit the mailbox under [Mailboxes](mailboxes#bearbeiten) |
| `after:2025-01-01` | dated on or after this day |
| `before:2025-02-01` | dated before this day |

A leading `-` negates a filter: `-from:newsletter` excludes everything whose sender contains
“newsletter”.

Six filters also have German names: `von:`, `an:`, `betreff:`, `datei:` (file name), `nach:` (dated on or after) and `vor:`.
A date may also be written `01.02.2025` (day first).

An unknown value (such as `is:whatever`) or an invalid date shows up as a notice above the list. For
a typing error in the name, such as `form:anna`, the app suggests the right filter.

## Combining {#kombinieren}

Everything you enter must match. A search takes at most 20 words and phrases; filters do not
count. A few examples:

| Search | Finds |
|---|---|
| `dmarc:fail -from:newsletter` | unconfirmed senders, without newsletters |
| `risk:high has:attachment after:2025-01-01` | critical messages with attachments since the start of 2025 |
| `is:contact contact:mismatch` | messages posing as your contact but authenticated differently |
| `dkim:pass -d:example.com from:example.com` | signed, but not by the sender's own domain |
| `tag:phishing is:upload` | uploaded messages you tagged as phishing |

## Where to search {#bereich}

By default the app searches **everywhere**. When you're in a folder or a combined view, **Everywhere ▾**
appears above the list – choose just the current folder there instead.

[[shot:search-scope|Search results with the number of hits and an active filter]]

## Sorting {#sortierung}

With free text the app sorts by **Relevance**: hits in the subject count most, then the sender, then
recipients, and finally the body. Whole words come before
beginnings of words, newer messages slightly before older ones. **Relevance ▾** switches to **Date**. Without free text the list is
always sorted by date.

## Saving a search {#speichern}

A search you need often goes into the sidebar with **Save search** next to the list title. See
[Saved searches](tags-searches#gespeicherte-suchen).

[[details:For experts]]
- `after:` and `before:` refer to the message's `Date:` header.
- `d:` compares against every domain that carries a DKIM signature on the message (`d=`),
  regardless of the result.
- The result filters (`dkim:`, `spf:` …) refer to the app's own verification, not to your
  provider's headers.
- Some values also work in German, e.g. `has:anhang`, `is:ungelesen`, `is:gelöscht`.
[[/details]]
