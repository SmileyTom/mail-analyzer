---
title: Address book and contacts
section: contacts
order: 10
keywords: [telephone, phone number, postal address, birthday, organisation, family name, sorting, automatic tags, whole domain, new addresses, review, address book, contact, contacts, known, expectation, learn, DMARC must pass, vCard, vcf, import, export, mismatch]
summary: >-
  The address book holds names, e-mail addresses, telephone numbers and postal addresses. For every
  e-mail address it remembers how its mail is normally authenticated. If someone later poses as your
  contact without being authenticated that way, the message turns red.
---

The **Address book** is in the top bar. Contacts live only in the app, not on the mail server.

[[shot:contacts-book|The address book: contacts by initial letter, with telephone number, e-mail address and its expectation]]

## Adding contacts {#anlegen}

- **From a message:** in the open message, click **+ Add to contacts** below the sender. If the
  message is confirmed, the app remembers right away how it was authenticated. Otherwise it learns
  this from the next confirmed message from that address.
- **By hand:** in the address book via **Add contact**. One of these is enough: name, e-mail address,
  domain or telephone number. A contact does not need an e-mail address.

A contact can have several e-mail addresses, each with a label (“home, work …”), plus
[telephone numbers, postal addresses and more details](#angaben), a note and [tags](#tags). You can also
enter a [whole domain](#domains).

## The list {#liste}

The list is sorted by initial letter. The bar of letters jumps to a letter; on the phone it is at the right
edge. Below the name are the organisation and the first telephone number; a click on the number calls it
on a phone.

- **Search:** the search field narrows the list down as you type. It finds names, e-mail addresses,
  telephone numbers, towns, postal codes, streets and organisations. A number is found however it is
  written: `089 1234` also finds `+49 89 1234`.
- **Sort by** given name or family name. A contact without a family name entered stays under its name;
  the app does not guess which word the family name would be.
- **Show as** “given name family name” or “family name, given name”. The second form applies to contacts
  that have both a given name and a family name entered.

Both settings apply only to you and are saved at once.

## Editing a contact {#bearbeiten}

Click the contact in the address book. **Every change is saved at once**; the top of the page then says
“Saved ✓”. New addresses and domains are added when you press Enter or click **Add address** or
**Add domain**.

Remove an entry with the trash icon. **Undo** in the notice takes the last step back. **Authentication
and more** holds the settings you rarely need.

## Telephone, postal address and more details {#angaben}

[[shot:contacts-details|The page of a contact: telephone numbers with labels and a postal address]]

| Detail | What you can enter |
|---|---|
| Name | This is how the app shows the contact. From a given name, family name or organisation the app puts it together by itself as long as you have not chosen a name of your own. If only an address or a number stands there so far, the composed name replaces it. |
| Given name, family name, organisation | For sorting and for other programs. **More details** holds job title, title, name suffix and nickname. |
| Birthday | With a year (`1980-05-17`) or without (`05-17`). The app does not accept a date in the future. |
| Web page | One or more addresses; the app adds `https://`. |
| Telephone | Up to 30 numbers, each with a label (“mobile, home …”). The handset calls the number on a phone. |
| Postal address | Up to 10 postal addresses with street, postal code, town, country and a label; **Supplement and region** holds an address supplement and the state. The button next to it copies name and address, for a letter for example. |

Write telephone numbers the way you like. With a country code (`+49 …`) the app recognises the same
number in another spelling as well.

If you remove the last entry of a contact, that is its only e-mail address, domain, number or postal
address, the app asks whether the contact should be deleted.

The expected authentication, tags for messages and domains belong to the e-mail addresses. A contact
with only a telephone number or a postal address does not affect the [rating](#bewertung) of messages.

## Merging contacts {#zusammenfassen}

If several contacts share a domain, you can make one of them: in the address book with **Merge contacts …**, or
on the page of a contact. The app first shows all contacts that come together. You can untick some and
choose the name. Subdomains count to the main domain.

- **Addresses** keep their expected authentication. The former name of the contact becomes the label of the
  address.
- **Telephone numbers, postal addresses and web pages** come along, each number and each web page once.
  Numbers and postal addresses get the former name as their label. If there would be more than 30 numbers,
  10 postal addresses or 10 web pages together, the app does not merge and says so.
- **Given name, family name, organisation and birthday** stay those of the contact that remains: a domain
  usually holds different people.
- **Notes** are put below each other.
- **Tags** that all contacts had stay on the contact. The others go to the addresses and domains they applied
  to so far, so no address gets tags it did not have before.
- **Undo** works for the last merge, as long as you have not changed anything about it since and have not removed
  another address or domain.

For free mail domains the app ticks nothing: the addresses there mostly belong to different people.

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

## Tagging messages automatically {#tags}

Give a contact [tags](tags-searches#tags) and every new message from it gets them by itself – but only if
it is **authenticated as usual**. A message that merely poses as your contact doesn't get the tag. Nor
does one that is signed differently than usual.

You can set tags at three levels; a message gets all of them together:

| Level | Applies to |
|---|---|
| Contact | all addresses and domains of the contact |
| Domain | all addresses of this domain |
| Address | this address only |

If an address should give only its own tags, switch off “Use shared tags” there
under **Authentication and more**.

- **Existing messages** stay as they are. **Add them there too** on the contact's page catches up;
  **Undo** takes exactly these tags away again.
- **If you take the tag off a message,** it stays off.
- With “No expectation” the app adds no tags. With “Learn automatically” it starts as soon as it has
  learned how the address is authenticated.
- A click on a tag at the top of the address book shows only the contacts with this tag.

The tag says that the message really comes from this sender. It doesn't say that the content is
harmless: keep an eye on the [traffic light](traffic-light).

## Whole domains {#domains}

A company often writes from many addresses. In that case, enter it under **Whole domains** in the
contact, or click **+ Whole domain** in a confirmed message. Messages from addresses of the domain that
aren't known yet get the tags only if they pass [DMARC](dmarc).

- **Include subdomains:** `example.org` also covers `news.example.org`. If `news.example.org` is in the
  address book itself, that more exact entry applies.
- An address listed with another contact belongs to that one only.
- **Free mail domains** can be entered too, for example to collect mail from there under a tag. But
  anybody can get an address there: the tag then only says where the message comes from, not that you
  know the sender.

### New addresses join by themselves {#neue-adressen}

If **New addresses: add automatically** is on for the domain, an address not known yet joins as soon as you
receive a confirmed message from it. This doesn't apply to messages with a red traffic light, nor to
messages that are only in the junk folder or the trash. For free mail domains it is off at first. After
250 addresses of a domain the app adds no more; the tags of the domain still apply.

Such addresses are marked **new**. Under **Review** in the address book you can keep them, tag them,
assign them to another contact or remove them. Until then their messages do get tags, but no
privileges: external content doesn't load by itself, links don't open directly, and for
[notifications](notifications#regel) the address doesn't count as a contact.

The app doesn't add a removed address again until you allow it again at the domain.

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
- **Export all as vCard** downloads all contacts with an e-mail address as one `.vcf` file.

The vCard holds name, e-mail addresses and note. Telephone numbers, postal addresses and the other details
are so far carried only by the way in the next paragraph.

The vCard doesn't carry the expectations. For that there's
[Settings → Export & import](/settings?tab=transfer), which brings contacts including their
expectations into another installation.

Deleting a contact only removes the entry – the messages stay.
