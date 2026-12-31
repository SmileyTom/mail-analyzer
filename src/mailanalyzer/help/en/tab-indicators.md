---
title: The Indicators tab
section: analysis
order: 20
keywords: [indicators, findings, critical, hint, links, attachments, sender, form, phishing, malware, risk]
summary: >-
  Typical signs of phishing and malware – read from the message itself, without opening a single
  link. Every finding has a level: critical, hint or info.
---

The **Indicators** tab shows what the app found in a message's content. At the top you see the
overall level with the number of findings, links and attachments.

## The levels {#stufen}

| Level | Meaning | Traffic light |
|---|---|---|
| [[pill:high]] critical | a clear sign of fraud or malware | [red](traffic-light#rot) |
| [[pill:warn]] hint | unusual, but often harmless – such as a newsletter service's click tracking | [yellow](traffic-light#gelb) |
| info | for your information, no effect | – |
| [[pill:ok]] clean | nothing found | – |

Use `risk:high`, `risk:warn` or `is:suspicious` to [search](search#filter) by level.

## The areas {#bereiche}

The table lists area, finding and details for every finding.

### Sender {#absender}

- the display name contains another email address or names a foreign domain
  ([display name](phishing-tricks#display-name)),
- the sender domain contains special characters confusingly similar to familiar letters
  ([look-alikes](phishing-tricks#lookalike)),
- replies would go to another domain, especially a free-mail address
  ([reply-to](phishing-tricks#reply-to)),
- several or ambiguous From lines.

### Links {#links}

- the link shows one address and opens another,
- links to bare IP addresses, with a `user@` part, via URL shorteners, to domains with confusable
  special characters,
- invisible direction characters in the link text, or link text created only by styling,
- dangerous link types that don't open a web page.

**Link targets** lists every domain the message links to; “Show all links” lists each link with its
displayed text and real target. See also [links](phishing-tricks#links).

### Forms {#formulare}

A form right inside the message – especially one with a password field or unencrypted submission.
Reputable companies do not ask for passwords by email.

### Attachments {#anhaenge}

- programs or scripts, also hidden behind a harmless extension (`invoice.pdf.exe`),
- invisible direction characters in the file name,
- Office files with macros, HTML attachments (often fake login pages),
- archives containing programs or protected by a password (that's how scammers dodge virus
  scanners).

The **Attachments** table shows name, type, size and the findings per file. See also
[attachments](phishing-tricks#attachments).

### Structure {#aufbau}

Findings about the message's structure, such as a signature that covers only the start of the
message, or duplicate header lines where the one displayed isn't signed.

[[tip]]
In the simple view the same findings appear as plain-language reasons in the verdict; dangerous
attachments are shown in red and ask before downloading.
[[/tip]]

[[warn]]
The check recognises patterns; it doesn't rate web pages or scan files for viruses. “clean” means no
known trick was found – not that every link is harmless.
[[/warn]]
