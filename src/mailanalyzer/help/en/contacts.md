---
title: Address book and contacts
section: contacts
order: 10
keywords: [address book, contact, contacts, known, expectation, learn, DMARC must pass, vCard, vcf, import, export, mismatch]
summary: >-
  Contacts remember how their mail is normally authenticated. If someone later poses as your
  contact without being authenticated that way, the message turns red.
---

The **Address book** is in the top bar. Contacts live only in the app, not on the mail server.

[[shot:contacts-book|The address book: contacts by initial letter, and a contact with two addresses and their expectation]]

## Adding contacts {#anlegen}

- **From a message:** in the open message, click **+ Add to contacts** below the sender. If the
  message is confirmed, the app remembers right away how it was authenticated. Otherwise it learns
  this from the next confirmed message from that address.
- **By hand:** in the address book via **Add contact**.

A contact can have several addresses, each with a label (“home, work …”), plus a note. The list is
sorted by initial letter; the search field narrows it down as you type. “Messages from” shows all
messages from a contact.

## Expected authentication {#erwartung}

For each address you decide what the app expects of its mail:

| Setting | Meaning |
|---|---|
| Learn automatically | With the next confirmed message the app learns how this address is authenticated: [DMARC](dmarc) passed and which domain signed. It then shows “Learned: …”. |
| DMARC must pass | Every message from this address must pass DMARC; who signs doesn't matter. |
| No expectation | The address is in the address book but isn't compared. |

“Learn automatically” is the default and right for most senders. “DMARC must pass” is more robust
for senders who change their mailing service often.

## How contacts affect the rating {#bewertung}

Every new message from a contact is compared with its expectation. Next to the contact the message
then shows:

| Result | Traffic light | Meaning |
|---|---|---|
| ✓ authenticated as usual | green (if nothing else stands out) | everything as always |
| signed differently than usual | [yellow](traffic-light#gelb) | The sender is confirmed, but a different domain signed – often a new mailing service, rarely an attack. |
| ⚠ authenticated differently than usual | [red](traffic-light#rot) | Mail from this address used to arrive confirmed; this one doesn't. Someone is probably posing as your contact. |

In the message list, 👤 marks senders from the address book, in red on a deviation. In the address
book the address shows “⚠ differed last time”.

Use [search](search#filter) to find such cases: `contact:mismatch` or `contact:changed`.

[[details:When no comparison is made]]
Uploaded messages and messages checked long after delivery are neither compared nor learned from:
with old mail, a key change at the sender can cause a “fail” without anything being forged. For
very large messages stored with headers only, a missing DKIM result doesn't count as a deviation.
[[/details]]

## More benefits {#vorteile}

- **👤 Contacts** in the sidebar shows only mail from your contacts.
- When [writing](compose#editor), contacts come first in the suggestions.
- Images from the internet can be loaded straight away for **confirmed** contacts (“Always load
  external content from confirmed contacts” under [Appearance](/settings?tab=display)).
- A known sender who isn't in your address book yet is marked “✓ known” in the simple view if you've
  written to them before or received confirmed mail from them on at least two different days.

## Import and export (vCard) {#vcard}

At the bottom of the address book:

- **Import vCard file (.vcf):** for vCard files as exported by, for example, Apple Contacts, Outlook,
  Thunderbird and Google Contacts.
  Existing addresses are skipped; new ones get “Learn automatically” and are matched against
  confirmed messages you already have. At most 5 MB per file.
- **Export all as vCard** downloads all contacts as one `.vcf` file.

The vCard doesn't carry the expectations. For that there's
[Settings → Export & import](/settings?tab=transfer), which brings contacts including their
expectations into another installation.

Deleting a contact only removes the entry – the messages stay.
