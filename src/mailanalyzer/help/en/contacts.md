---
title: Address book and contacts
section: contacts
order: 10
keywords: [CSV, duplicates, photo, telephone, phone number, postal address, birthday, organisation, family name, sorting, automatic tags, whole domain, new addresses, review, address book, contact, contacts, known, expectation, learn, DMARC must pass, vCard, vcf, import, export, mismatch]
summary: >-
  The address book holds names, e-mail addresses, telephone numbers and postal addresses. For every
  e-mail address it remembers how its mail is normally authenticated. If someone later poses as your
  contact without being authenticated that way, the message turns red.
---

The **Address book** is in the top bar. Contacts live only in the app, not on the mail server.

[[shot:contacts-book|The address book: contacts by initial letter, with telephone number, e-mail address and its expectation]]

## Adding contacts {#anlegen}

- **From a message:** in the open message, click **+ Add to address book** below the sender. If the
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

- **List or cards:** the two symbols next to it switch. The list shows up to ten e-mail addresses of a contact
  with their expected confirmation. A card shows the picture large on top – without a picture the initials
  on a colour –, below it name, organisation and job title, the first
  telephone number, the first reviewed e-mail address (otherwise the domain), the place and the tags. Search, filters and **Select** work
  the same in both views.
- **Card on hover:** when the pointer rests for about half a second on the picture or the name of a contact, its
  [card](#karte) with all details appears next to it; with the keyboard it appears while the name has the focus.
  It does not appear while **Select** is on, nor on devices without a mouse – there a tap opens the contact.

These settings apply only to you and are saved at once.

### Filters {#filter}

The filters are above the list. Each has three states, one click moves on:

| State | Looks | Shows |
|---|---|---|
| off | outline | all contacts |
| with | filled | only contacts with this property |
| without | filled dark, with “without” before it | only contacts without this property |

- **There are filters for** every tag, **On my devices**, **Telephone number**, **Email address**,
  **Postal address**, **Birthday** and **Photo**, plus **Shared by me** and **Shared with me**. If you
  share with several people, there is a filter for each of them too. The rarer ones are behind **More
  filters**; what is switched on is always in front.
- **All filters that are on apply together.** “Family” and “without telephone number” shows who in
  the family still lacks a number. Two tags together show contacts that carry both.
- **The number at a filter** says how many contacts would be left if you added it.
- **A pale filter** would change nothing or leave nothing with the current choice; it cannot be
  clicked then. It carries “all” or 0.
- Above the list it says how many contacts the choice shows, and **Reset filter**.
- The choice is in the address of the page: back, reload and bookmarks keep it. The search applies in
  addition, and **Select** takes exactly the filtered contacts.
- On a phone the filters are behind the button **Filters**; the number at it says how many are on.

## Editing a contact {#bearbeiten}

Click the contact in the address book. **Every change is saved at once**; the top of the page then says
“Saved ✓”. New addresses and domains are added when you press Enter or click **Add address** or
**Add domain**.

Remove an entry with the trash icon. **Undo** in the notice takes the last step back. **Authentication
and more** holds the settings you rarely need.

## The card of a contact {#karte}

[[shot:contact-card|The card of a contact: the picture large, name and buttons on it, the details below]]

The page of a contact shows it twice: as a **card** to read and as a **form** to change.

- The card shows the picture large, with the name and round buttons on it for **Call**, the contact's mail and
  **New message**. Below, boxes hold telephone numbers, e-mail addresses, postal addresses, birthday, web pages,
  note, tags and whom the contact is shared with. Nothing can be changed in the card.
- A click on the picture shows it in full size.
- What changes in the form shows in the card at once.
- In a wide window the card stands to the left of the form. In a narrower one – on a phone always – you see the
  card alone at first; **Edit** at the top right opens the form below it, **Done** closes it again. Once opened
  it stays open on this device, for the next contact too.
- In every design the card has light writing on the darkened picture. Without a picture it lies on a colour.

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

## Photo {#foto}

The buttons are at the top right of the contact's [card](#karte): the arrow pointing up adds a picture
(**Add photo …**) or replaces it (**Change photo …**), the trash icon takes it away (**Remove photo**).

- After choosing the file you choose the **section**: move the picture inside the square and set its size with
  the slider, the mouse wheel or two fingers. The circle shows how it looks in the list. **Apply** uploads the
  section, **Cancel** changes nothing.
- **Change the section …** (the symbol with the two angles) opens the same choice for the picture the contact
  already has. The app does not keep the file from then: so you can only choose a narrower section of the
  stored picture. For a wider one, upload the photo again.
- A GIF, and a picture the browser cannot show, is uploaded without this choice.

- JPEG, PNG, WebP and GIF are accepted. The limits – 5 MB, 50 megapixels for JPEG, 12 megapixels for the
  other formats – apply to what is uploaded: with the choice of a section that is the section, not the file.
- At a contact somebody shares with you for editing, you change or remove the photo for everybody.
- The app redraws the picture: at most 512 × 512 points, plus a small preview for the list. If the picture
  was larger, it also keeps one of at most 1024 × 1024 points for the card. Details a camera
  writes into the file, such as the place it was taken, are dropped.
- A photo that was in the address book before this change has the 512 points only and looks softer on the
  card. Upload it again and it is sharp.
- Photos also come from the [import](#import) and from your [devices](devices). Devices get the picture of
  512 points with the contact. If a device sends another picture back, it replaces the large one too.
- The [backup](backup) of the address book holds the large picture where there is one.
- If you make a new contact from a mail that shows the [logo of its sender](bimi), the logo
  becomes its photo – provided it can be drawn as a picture; the app does not take a logo with lettering.
  From then on it is a picture like any other: it no longer changes by itself, and you
  can replace or remove it. If you add an address to a contact that exists, its photo stays as it is.
- Without a photo the app shows the initials.

### The picture next to a mail {#bild-an-mail}

A contact's photo also stands next to their mail: in the reading pane before the sender and in the
message list before the name. The hint at the picture reads “Picture from your address book”. While the
pointer rests on the picture, the contact's [card](#karte) opens; in the reading pane a click leads to the contact.

A sender's address is easily written into somebody else's mail. So the picture appears only under
the conditions that also apply to a [brand logo](bimi#ergebnis):

- the message passes DMARC and your provider doesn't contradict it,
- the traffic light is green and the message is confirmed as usual for this contact,
- the message was checked in time and wasn't uploaded.

Older mail the app could check only days after it was delivered is an exception – the mail that was in
the mailbox before, for example. Its sender can no longer be confirmed, and the traffic light says so.
The picture stands there all the same, as long as the light is not red and the mail is not confirmed
differently from what is usual for this contact. Mail that arrives now is checked at once: the conditions
above apply to it.

- Only the contact's very address counts, not its domain. Contacts somebody shares with you count too.
- If the contact has a photo, it takes the place of the brand logo. The **Authentication** tab still
  names the logo.
- On a mail you sent yourself to exactly one address, the recipient's picture stands next to “To:” in the
  reading pane. In the list, your own mail has no picture.
- Contacts without a photo get no picture next to their mail.
- When you [write](compose) a mail, the photo stands in the suggestions, in the choice from the address book and
  on the recipient's card – always there, because you choose the address yourself.
- Under [Appearance](/settings?tab=display) you turn off **Contact pictures next to mail** and
  **Contact pictures in the message list too**.

## Birthdays {#geburtstage}

You enter the birthday at the contact, with or without the year. **Birthdays** in the **More** menu of the address book shows
the list: the next one first, with the date and – where the year is known – the age the person reaches.

Under **Remind** you choose what the app does. Both are off at first:

| Setting | Effect |
|---|---|
| **Hint in the app** | A line in the sidebar of the mail view and in the address book: only on the day itself or some days before. |
| **Notification** | A notification through the [channels you set up](notifications): on the day itself **or** the chosen number of days before. Exactly one per birthday – with “7 days before” there is no second one on the day itself. |
| **Not before** | The earliest time on the first day the notification is due (the server's time). |
| **Title in the calendar** | “Anna Berg (43)” or “Anna Berg turns 43”. |

- There is no notification during quiet hours; it follows afterwards as long as the birthday is not over.
- What the notification says follows your setting for notifications: name and age, the name only, or
  neither.
- People born on 29 February are listed on 28 February in other years.
- Contacts somebody shares with you count as well.
- The switch **Remind** at the contact and in the list takes a single birthday out of hint, notification
  and calendar. It stays in the list, paler, so that you can switch it on again.

The birthdays can also be [subscribed to as a calendar](devices#kalender).

## Merging contacts {#zusammenfassen}

If several contacts share a domain, you can make one of them: in the address book under [Tidy up](#aufraeumen), or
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
| ✓ confirmed as usual | green (if nothing else stands out) | everything as always |
| signed differently than usual | [yellow](traffic-light#gelb) | The sender is confirmed, but a different domain signed – often a new mailing service, rarely an attack. |
| ⚠ confirmed differently than usual | [red](traffic-light#rot) | Mail from this address used to arrive confirmed; this one doesn't. Someone is probably posing as your contact. |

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
it is **confirmed as usual**. A message that merely poses as your contact doesn't get the tag. Nor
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

## Import {#import}

In the address book, under **More** → **Import and export**, choose a file and click **Check …**.
The app reads two kinds of files as address book programs, mail services and phones export them:

| File | What the app reads from it |
|---|---|
| vCard (`.vcf`), versions 2.1, 3.0 and 4.0 | name with given and family name, organisation, job title, e-mail addresses, telephone numbers, postal addresses, web pages, birthday, note, categories, photo |
| CSV (`.csv`) | the same details except the photo; the app recognises the columns by their headings, German or English |

First you see a **preview**. Nothing is saved at that point:

- **New contacts** are created by the import.
- **Get additions:** the app recognises a contact that is there by a same e-mail address or by the
  identifier some programs write into the file – but only if the name can be the same person as well
  (“A. Berg” and “Anna Berg” yes, “Anna Berg” and “Bernd Berg” no). Without either, the same name
  together with a same telephone number is enough. If a person is in the file twice, both cards go to
  the same contact. The import then fills empty fields and adds numbers,
  addresses, postal addresses and web pages that are missing. **It never overwrites what is there.**
- **Already there completely:** nothing to do.
- **Skipped:** cards without name, address and number, and groups.
- An e-mail address that already belongs to another contact stays there.
- A contact gets at most 100 e-mail addresses, an import at most 10,000 new ones and 1,000 photos.
- The preview names the columns of a CSV file for which the app has no field.

**Tag for all** gives every contact of the file a tag, for example to find them again later. The
**categories of the file** are taken over as tags only on request: a [tag of a contact](#tags) is also given
to its confirmed messages.

New e-mail addresses get “Learn automatically” and are compared with confirmed mail that is there right
away. The app redraws photos and makes them smaller; a picture it cannot read is left out. A file may
be at most 25 MB and hold 10,000 contacts.

Under **Recent imports** you take an import back with **Undo**: the contacts it created are removed, what
it added is taken back. What you have changed since stays: a field, a number, and also a newly created
contact that you have edited or merged with another one.

## Possible duplicates {#dubletten}

If there are contacts with the same name or a telephone number in common, they are in the address book under
[Tidy up](#aufraeumen) at **Possible duplicates** – typically after an import. The app merges nothing by itself: you open a group, choose the contacts and the name and click
**Merge**. Unlike [merging a domain](#zusammenfassen), the contacts count as the same person here: the
contact that stays takes given name, family name, organisation, birthday and photo where it lacks them,
and no detail gets a former name as its label. **Undo** works for the last merge.

Under [Tidy up](#aufraeumen), **Take over given and family names** offers a split for contacts with a name
of two or three words. You tick where it is right; for a company you leave it out.

## Tidying up {#aufraeumen}

**Tidy up** in the **More** menu above the list collects what the app suggests for your address book: possible duplicates,
contacts that share a domain, and names that can be split into given and family name. The number next to
it counts the open suggestions. The app changes nothing by itself.

If something is meant as it is – two people have the same name, two contacts of a company are to stay
apart, a name is not to be split – click **Leave as it is** at the suggestion. The app then does not suggest
it again and no longer counts it; on the contact's own page the hint on other contacts of the domain is
gone, too. This applies to you only.

- A suggestion that changes is a new one: if another contact with the same name, the same number or the
  same domain joins, or you change the name, the app suggests it again.
- For a provider of mailboxes for many people, **Leave as it is** applies to the whole domain, even if
  more contacts join later.
- **Suggest again** below each list brings back everything you left as it is there.

## Export (vCard) {#vcard}

**Export all as vCard** downloads all contacts as one `.vcf` file, with telephone numbers, postal
addresses, birthday and photo. If you have chosen a tag at the top, the file holds only the contacts with
that tag, on itself, on an address or on a domain. What the app does not know from the card of a newly imported contact it keeps and writes back on
export.

The vCard does not carry expectations, tags and domains. For that there is
[Settings → Export & import](/settings?tab=transfer), which moves contacts together with their expectations
to another installation.

## Sharing contacts {#teilen}

If several people use the installation, they can share contacts with each other. In the address book,
**More** → **Sharing contacts** leads to the overview.

**First the connection, once:** you click **Ask to share** at a user. If they accept, both of you can
share with each other, without any further question.

- If they decline, you cannot ask again. They can change their mind at any time. The app shows you only
  “not accepted yet”.
- The other one sees the request as a hint in the address book and gets a
  [notification](notifications) if they set any up. If they accept, you get one. Nobody is told when someone declines.
- You can take an unanswered request back.
- Either side can **End sharing**. All shares in both directions then end. What was shared with you, you
  keep as contacts of your own if you wish. After that only whoever ended it can ask again;
  you are connected once the other one accepts.

**Then the shares:**

| What | Where |
|---|---|
| a single contact | on the page of the contact under **Share** |
| several contacts | in the address book **Select**, tick the contacts, choose user and kind, **Share** |
| the whole address book | under **Sharing contacts** at the user; new contacts are then shared by themselves |

Each **for reading** or **for editing**. A choice at the single contact applies to it instead of the choice
for the whole address book. What you share is in the other one's address book at once.

| | for reading | for editing |
|---|---|---|
| see, write to, export | yes | yes |
| change details | no | yes – the change applies to everybody |
| delete | only hides it for themselves | deletes for everybody; it is then in your [trash](#papierkorb) |
| pass on | no | no |

Shared are name, given and family name, title, suffix, nickname, organisation, job title, birthday, e-mail addresses, telephone numbers, postal
addresses, web pages and photo. **Notes are never shared.** Whole domains stay with you.

- **Pass the expected authentication along** (on by default): the recipient also gets how mail from the
  addresses is normally authenticated. With “for editing” they can also change the expectation for you.
  Without it, nothing is compared at the recipient with “for reading”.
- **Pass tags along:** the tags arrive at the recipient as their own tags of the same name. The recipient can
  switch that off for each user under **Sharing contacts** (**Tags from … – use them**); contacts then arrive
  without tags.
- If the recipient already has an email address at a contact of their own, it stays there; the shared
  contact arrives without it.
- The recipient can always give their own note and their own tags.
- **Show hidden ones again** brings hidden contacts back – all of that user at once.
- Addresses that joined your address book by themselves and that you have not looked at yet are not shared.

What this means for how mail is rated:

- A shared address is a contact like any other for the recipient: confirmed mail from there
  [counts as mail of a contact](#bewertung). The reading pane then says who shares the contact.
- Tags passed along are only ever added at the recipient: if you remove a tag at the contact, the recipient
  keeps it. If the share ends and they do not keep the contact, those of the tags that nothing else uses
  disappear at their side as well.
- Whoever may edit can remove and add addresses. A newly added address starts with “learn” at your side. If
  a removed address comes back, what applied at your side before applies again.
- If they add an address that already belongs to another contact of yours, it stays there; it does not appear
  at the shared contact.
- If both of you change the same contact at the same moment, your version stays; the recipient's change is
  dropped.
- If you restore a contact from the trash that somebody else deleted for everybody, it is a new contact:
  through the whole address book it is shared again, single shares you set up again.
- In a selection of several contacts the app deletes none that somebody shares with you for editing; that is
  done one at a time on the page of the contact. Those shared for reading are hidden.

On [devices](devices), contacts shared for reading that you [provide for them](devices#auswahl) are in a second address book that the device cannot
change. Their note says “Nur lesen / read only” there.


### Seeing shares in the list {#teilen-liste}

The list and the cards show what is shared, with whom and how:

- **Shared by you:** next to the name is the small profile picture of the person, below it an
  **eye** (read only) or a **pencil** (edit). With several people the pictures overlap; from the
  fourth on there is a number. Hover over them for the names with their right.
- **Shared with you:** there is the profile picture of the person who shares the contact with you,
  with an eye or a pencil for what you may do, and their name.
- **Whole address book shared:** that is said once above the list. The single contacts then only show
  what differs from it – for example a contact somebody may edit in addition.
- With the [filters](#filter) **Shared by me** and **Shared with me** you narrow the list down to
  these or hide what is shared.

## Several contacts at once {#auswahl}

**Select** above the list shows boxes. While they show, a click anywhere on the row or card selects or
deselects the contact; nothing opens. The selection stays, also when you leave the page in between, until
you choose **Done**, run an action or close the tab.
For the selected contacts you can set a tag, export them as a vCard
file or delete them, at most 5,000 at once. While syncing with devices is switched on, you also decide
here [which contacts go to your devices](devices#auswahl). **All** selects the contacts the search field currently shows;
what you filter away afterwards is no longer selected.

**Tag** puts the tag you enter on the contacts themselves. **Remove tag** takes it away from the selected
contacts wherever it is: on the contact, on its addresses and on its domains. Mail that already got the
tag keeps it.

## Deleting and the trash {#papierkorb}

Deleting a contact only removes the entry – the messages stay. The contact disappears at once from the
address book, from the suggestions when writing and from the rating of new mail.

It then stays under **Recently deleted** in the address book for 30 days: the link is above the list as long as
something is in there, and always in the **More** menu. From there
**Restore** brings it back with everything it had: addresses with their expected authentication, tags,
domains, numbers, postal addresses and photo. If one of its addresses or domains belongs to another
contact by now, it stays there; the app tells you which.

After 30 days the app removes the contact for good. Before that, **Delete for good** or **Empty trash**
do the same; neither can be undone.

If the [backup](backup#adressbuch) is switched on, it also saves the address book with its trash.
