---
title: Devices – the address book on phone and tablet
section: contacts
order: 20
keywords: [device, phone, tablet, sync, synchronise, CardDAV, device password, contacts, address book, Android, iPhone, iPad]
summary: >-
  Phones and tablets keep the address book in step with the app directly. You decide which contacts go
  to the devices; what you change there is in the app and on your other devices.
---

The app can offer your [address book](contacts) to your devices. The contacts app of the device then
shows the contacts [you provide for it](#auswahl), and changes travel in both directions. The exchange runs directly
between device and app, using an open method called CardDAV; no other service is involved.

## Switching it on {#einschalten}

An admin switches on **Offer the address book to devices** under
[Settings → Devices](/settings/devices). This applies to all users.

While it is off, the addresses for devices do not exist: the app answers there as for any address it
does not know. The same holds when

- the installation runs without user accounts with sign-in,
- no mailbox is set up (so the app only checks uploaded messages),
- the request does not come over HTTPS,
- or no user has added a device yet.

When the addresses are there, the app asks for user name and device password – the same for every name,
whether the user exists or not.

## Adding a device {#geraet}

Under [Settings → Devices](/settings/devices) you give the device a name and click **Create
password**. The app shows the password **once**. It does not store it readably: if it gets lost, you
remove the device and add it again.

- Every device gets its own password.
- The password opens only the address book for devices, not the app. The password of your account
  does not work there.
- Upper and lower case do not matter when you type it.
- **Remove** locks out only this device, at once. Contacts that are already on the device stay there.
- A wrong password is answered after a short pause. Nothing is locked: a device with an old password
  simply asks for the new one.
- When a device uses its password for the first time, the app reports it like other changes to your
  account ([notifications](notifications)).
- Each entry shows when and from where it was last used: the country or the kind of network, as in
  the sign-in log. If it names a place where your device was not, remove the entry.
  When a password is used from another country than before, the app reports that too; an admin can
  switch this message off under Security.
- When you change the password of your account, the passwords of devices, calendar subscriptions
  and shortcuts stay valid. They are removed here, one by one.

## Entering it on the device {#eintragen}

The page shows what the device needs:

| Detail | Value |
|---|---|
| Kind of account | CardDAV |
| Server | the name under which you open the app |
| User name | your user name in the app |
| Password | the password of the device |

- **iPhone and iPad:** in the settings of the device you add an account of the kind **CardDAV** to the
  accounts of the contacts and enter the four details.
- **Android:** in an app for CardDAV you sign in with address and user name. As the address you take the one the page shows under “Address, if the device
  asks for it”. Then you choose the address book **Contacts**.

If the device shows contacts twice afterwards, it still has them from another source. In the contacts
app of the device you set which accounts it shows and in which one new contacts land.

## What is exchanged {#umfang}

Name with given and family name, organisation, job title, e-mail addresses, telephone numbers, postal
addresses, web pages, birthday, note and photo.

| On the device | In the app |
|---|---|
| new contact | is in the address book; its e-mail addresses get “Learn automatically” |
| contact changed | What the device has replaces what was there. |
| contact deleted | stays under [Recently deleted](contacts#papierkorb) for 30 days |
| photo set | The app draws it anew and makes it smaller. A picture it cannot read is left out. |
| photo removed | The contact has no photo in the app either. |

What only the app knows, devices do not see: the [expected authentication](contacts#erwartung),
[tags](contacts#tags) and [whole domains](contacts#domains). If a device removes an e-mail address, it is
no longer part of the contact in the app either. What the app had learned about it is kept with the
contact: if a device enters the address again, it applies again.

- A device gets [addresses that joined by themselves](contacts#neue-adressen) only after you have
  reviewed them. Per contact it gets at most 20 e-mail addresses.
- A device cannot remove an e-mail address it was never given.
- If a device enters an e-mail address that already belongs to another contact, it stays there.
- Additional details of a device for which the app has no field are kept and given back to the devices,
  and so are categories. A middle name then stands with the given name, and of an organisation with a
  department the organisation stays.
- Groups you make on the device are kept by the app for your devices. You do not see them in the app.
- Contacts somebody [shares with you for reading](contacts#teilen) and that you provide are in a second address book
  “Contacts (read only)”. The device cannot change or delete them; the app refuses it.
- Limits: 20,000 contacts per address book, 500 groups, 1 MB per card. A device can store or delete at
  most 3,000 cards in ten minutes; after that it waits.
- If the trash is full (20,000 entries), the app refuses further deleting by a device instead of pushing
  older entries out.

## Which contacts go to the devices {#auswahl}

Your devices hold only the contacts you provide for them. That keeps the address book on the phone
small, even if the app knows many contacts.

- **Per contact:** the contact's page has the switch **provide on my devices**.
- **Several at once:** in the address book, **Select**, tick contacts, then **Show on devices** or
  **Do not show on devices**. Where there are both kinds, two filters above the list show what is on the devices and what is not.
- **New contacts:** under **Settings → Devices** you decide whether new contacts go to your devices right
  away. Switched off – that is the default – contacts you make in the app, import or are given by somebody
  stay in the app at first.

In addition:

- A contact you make on a device is provided from the start, whatever the setting for new contacts says.
- If you take a contact off the devices, they remove it with the next exchange. In the app it stays as it
  is; it does not go to the trash. If a device still changes it before it has heard of that, the app
  refuses.
- If you merge contacts of which one is provided, the merged contact is provided, too.
- Contacts that were in the address book when this choice was introduced are provided.
- For a contact somebody shares with you, you decide for your own devices. That changes nothing for the
  devices of the others.
- A contact from **Recently deleted** comes back as it was.
- The [birthday calendar](#kalender) and the rating of mails do not depend on it.

## Subscribing to the birthday calendar {#kalender}

Calendar programs can subscribe to the [birthdays](contacts#geburtstage) of your contacts as a calendar. The
same conditions apply as for the address book: switched on, reachable over HTTPS.

1. **Settings → Devices → Birthday calendar:** give the subscription a name and choose **Create address**.
2. The app shows the address **once**. Copy it right away.
3. Enter it in the calendar program as a subscribed calendar:
   - iPhone and iPad: Settings → Apps → Calendar → Calendar Accounts → Add Account → Other →
     Add Subscribed Calendar.
   - Android: in a calendar app that knows subscriptions by address (ICS, “Webcal”).
   - Mac: in the calendar program, File → New Calendar Subscription.
   - Other programs, such as a home automation: where they subscribe to a calendar by address (often called
     “remote calendar” or “internet calendar”). A function that only reads a file takes the state once and
     does not update it.

What you should know:

- The address contains a secret key. Whoever knows it can read names and birthdays – change nothing and
  see nothing else. The calendar holds no telephone numbers, postal addresses or notes.
- The app does not write the key to its log. A web server in front of the app, however, usually logs every
  address fetched, this one included. Whoever can read its logs can read the subscription.
- If you enter the address at a calendar service on the net instead of in the device, that service fetches
  it and reads the birthdays as well.
- Each subscription has an address of its own. **Remove** makes only that subscription invalid.
- If the device asks where to keep the subscription: kept on the device, only that device fetches the
  address; you then set it up on each device. Kept in an account that syncs your devices, once is enough –
  then the service of that account fetches the address.
- With a year of birth there is one all-day entry per year with the age in its title: for last year, this
  year and the two after it. Without a year of birth, one entry repeats every year.
- How often the calendar program looks is up to it; it usually takes some hours until a change arrives
  there. The app does not answer more than 120 fetches in ten minutes per subscription.
- Which birthdays are in the calendar is decided by the switch **Remind** at the contact.
