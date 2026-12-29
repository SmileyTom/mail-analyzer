---
title: Notifications – hear at once about what matters
section: running
order: 33
keywords: [notification, push, new mail, device, lock screen, home screen, quiet hours, traffic light, address book, webhook, Home Assistant, sign-in, break-in, sign out]
summary: >-
  The app notifies you on your device when a new message matches your choice or when something
  unusual happens to your account. You decide from whom and with which traffic light.
---

Notifications are not meant to startle you but to tell you only what matters to you. That is why
you decide for which messages the app speaks up. Everything is set under
[Settings → Notifications](/settings/notifications).

## What is announced {#was}

**New mail** – only if all of this is true:

- It is **new in the inbox** and still unread. Mail in other folders (also mail your provider
  files by a rule), moved mail and the first sync of a new mailbox trigger nothing.
- The **sender** belongs to the circle you chose.
- The message's **traffic light** has a level you chose.

**Security of your account** – an admin decides on that, see [below](#konto).

## From whom and with which traffic light {#regel}

First you choose the circle of senders:

| Choice | Mail is announced from |
|---|---|
| Only contacts from the address book | addresses in your [address book](contacts); those added automatically only once you have [reviewed](contacts#neue-adressen) them |
| Contacts and everybody I have written to (default) | in addition every address you have sent a message to from this app |
| Everyone | every sender |
| Nobody | nobody – only the security notifications remain |

Then you choose the traffic-light levels. By default [[pill:green]], [[pill:yellow]] and
[[pill:grey]] are on and [[pill:red]] is off.

**Both must match.** This is on purpose: if a message pretends to come from one of your contacts
whose messages the app could confirm so far, and fails the check this time, its traffic light is
red. While red is off it stays silent – you are not called to a forged message with "mail from Mum".
If a sender cannot be confirmed at all, the traffic light is yellow by default and the notification
says "Sender not confirmed". You still see each of these messages in the mail list, with its
warning.

[[tip]]
The traffic light is only known once the app has checked the message. That is why the notification
comes a few seconds after the message. If the check takes unusually long, the app decides after a
minute and a half with the level grey.
[[/tip]]

When several matching messages arrive shortly after each other, the app puts them into one
notification. There is at least half a minute between two notifications about new mail.

## Switching this device on {#geraet}

Under **This device** you switch notifications on for the browser in which you have the page open.
The browser asks you once for permission. You switch on every device that should get notifications
separately; the list **Channels** shows all of them with the date of the last delivery.

On some phones and tablets notifications only work when the app is on the home screen. The page
then tells you so and names the steps: choose **Add to Home Screen** in the share menu, open the app
from there, sign in and switch the notifications on there.

If nothing arrives on a device, check with **Send test**. If it says "last attempt failed", switch
the notifications on that device off and on again.

## What the notification says {#inhalt}

You choose how much the notification shows: **sender and subject** (default), **sender only** or
only **"New mail"**. If the traffic light is yellow or red or still grey, the notification says so.

Depending on your device's settings the text also shows on the lock screen. If you do not want
that, choose a sparser level or set the device to show content only after unlocking.

## Who can see the text {#wege}

**To your devices (browsers):** the app encrypts every notification so that only your browser can
read it. On the way it passes the notification service of the browser maker. That service sees that
and when a notification arrives and roughly how large it is – not the text.

**To Home Assistant:** an admin can enter a webhook for you. On this channel the text is not
encrypted end to end. Home Assistant can read it, and from there it travels through the notification
service of the Home Assistant app to your device. You can set the text for this channel separately.

## Quiet hours {#ruhe}

During quiet hours the app does not announce new mail and does not catch up later. The server's
clock applies. Notifications about the security of your account still arrive.

## When signing out {#abmelden}

By default signing out ends the notifications on that device. This way no senders and subjects show
on a device nobody is signed in to any more. You can choose to keep them instead.

If a session only ends because you were inactive for a while, the notifications stay.

If you end other sessions, on the other hand – under [Security](/settings/security), with a new
password or with "No, that was not me" – the notifications end on every device except those you
switched on in the session you are in. This includes a device that kept its notifications after
signing out. This way an intruder gets no more senders and subjects. On your own devices you switch
them on again after you next sign in.

When an admin ends your sessions or resets your sign-in, the notifications of the devices switched
on in the ended sessions end.

## Security of your account {#konto}

An admin decides on these notifications because they protect every account of the installation. You
cannot switch them off; they also arrive during quiet hours and on all your channels. Depending on
the admin's settings you are told about:

- an [unusual sign-in](login-protection#stufen) to your account,
- a sign-in where your password was right but which failed at the second factor or was refused,
- a changed password, an added or removed passkey or second factor,
- a new access key for the [AI connection](ai-mcp),
- a [device password](devices) used from another country than before.

You are always told when **another device** receives your notifications – on all devices you
already had.

The notification names the country and the kind of device, never an IP address. You answer the
question ["Was it you?"](login-protection#nachfrage) in the app. A device that was only added during
the unusual sign-in does not get the notification – otherwise it would reach the intruder instead
of you.

Failed attempts with a wrong password are not reported: whoever enters a wrong password does not
know the right one.

## For admins {#admin}

- **What users are told:** [Settings → Security](/settings/security#usernotify), section "Notify
  users".
- **Home Assistant webhook per user:** [Settings → Users](/settings/users), at the person under
  "Home Assistant webhook". The address points into the internal network, so only an admin enters
  it. The user list shows who can be reached how.
- **Outgoing connections:** the background service (worker) sends notifications for browsers by
  HTTPS to the notification services of the browser makers. The app only sends to these services;
  enter further host names under "Further notification services".
- **Reverse proxy:** `/sw.js` and `/manifest.webmanifest` must be reachable unchanged and without
  signing in. Notifications in the browser need HTTPS.
