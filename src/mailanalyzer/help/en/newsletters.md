---
title: Unsubscribe from newsletters
section: tidy
order: 30
keywords: [newsletter, unsubscribe, opt out, List-Unsubscribe, mailing list, marketing, one click, RFC 8058]
summary: >-
  Unsubscribe from newsletters of known senders right from the message. With unknown senders the app
  advises against it, because unsubscribing can confirm that your address is in use.
---

## Unsubscribing from a message {#abmelden}

If a newsletter names a way to unsubscribe, **Unsubscribe …** appears below the sender. The app always
asks first and shows where the request goes. It never unsubscribes you by itself.

The button appears only if

- the sender is [confirmed](dmarc) and the [traffic light](traffic-light) is green,
- you know the sender: they are in your [address book](contacts), you've written to them, or you've
  received confirmed messages from them on at least two days,
- the message isn't in the junk folder.

[[warn]]
**Unknown sender?** Better mark the message as spam. Whoever writes to addresses at random learns from an
unsubscribe request that yours is read. A green light doesn't change that: advertisers can sign
their mail correctly too.
[[/warn]]

## The three ways {#wege}

The app takes the first one the message allows. If it fails, the app offers the next.

| Way | What happens |
|---|---|
| One click | The app sends the request directly to the server the sender named. |
| By email | The app prepares a message. It is sent only when you click **Send**. |
| Web page | The unsubscribe page opens in the browser, after the usual question where the link leads. |

[[details:For experts]]
One click is described in RFC 8058. The app uses it only if `List-Unsubscribe-Post` is present and a valid
DKIM signature of the sender's domain covers both header fields. Otherwise anybody who alters the
message on its way or passes it on could
slip the app an address. It sends a `POST` only over HTTPS to port 443, only to public addresses, without
cookies, and follows no redirect. It doesn't read the answer, only the status. The recipient sees the
internet address of your installation. From a `mailto:` address the app takes one recipient, the subject
and the text, nothing else.
[[/details]]

## What it says afterwards {#status}

**Asked to unsubscribe on …** means: the server accepted the request, or your message was sent. Whether
the sender complies, the app doesn't know. If messages still come in after 14 days, it says **Messages
keep coming**. You can then mark them as spam.

For a web page it only says **Unsubscribe page opened on …**, because the app can't see what you did
there.

## All newsletters at a glance {#uebersicht}

[Statistics → Newsletters](/newsletters) lists every newsletter and mailing list with the number of its
messages, the unread ones and the state of your request. **Newsletters** in the sidebar takes you there
faster. You can [hide](mail-list#ausblenden) that entry.

- **Sort:** a click on “Messages” or “Latest message” puts the most or the newest on top.
- **Search:** the search field finds names and addresses in all newsletters, not only in those shown.
- **See the messages:** a click on the sender or the number shows the messages of exactly this newsletter.
  Those in the junk folder and the trash are listed there too, although the overview does not count them.

If you get the same newsletter in two mailboxes,
it's listed twice, because each address has to be unsubscribed separately.
