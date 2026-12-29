---
title: Sign-in protection – spotting unusual sign-ins
section: running
order: 32
keywords: [sign-in protection, sign-in, login, break-in, country, travel, holiday, VPN, Tor, failed attempts, fended off, was it you, extra factor, webhook, Home Assistant, alert, DB-IP, statistics]
summary: >-
  The app remembers where from and with which device people sign in. When a sign-in doesn't fit,
  it asks for a further factor, warns the admin and later asks you: was it you?
---

Just as the [address book](contacts) remembers how a sender usually signs their mail, the app
remembers how **you** usually sign in: from which country, through which network and with which kind
of device. When a sign-in doesn't fit, it reacts – step by step and without bothering you with
false alarms.

## Fended-off attempts {#fehlversuche}

Every server on the internet is attacked with guessed passwords all the time. The app slows such
attempts down, blocks addresses for a while and only allows strong passwords. **Whoever types a
wrong password does not know the right one** – so a fended-off attempt is no reason to change your
password.

- The **simple view** never shows fended-off attempts.
- The **expert view** shows a short note after signing in. Switch it off right in the note
  (**Don't report any more**) or under [Settings → Security](/settings/security#protection).
- [Statistics → Sign-ins](/stats/logins) always shows them, with country and network.

## How the app rates a sign-in {#stufen}

Every sign-in where the **password was right** (or Home Assistant confirmed it) is checked against
your successful sign-ins of the last 90 days:

| Sign | Weight |
|---|---|
| Country new for you **and** not among the allowed countries | strong |
| Data centre, cloud, VPN provider or Tor | strong |
| Impossible travel: less than four hours before, a sign-in from another continent | strong |
| Many wrong passwords for your account shortly before (guessed?) | strong |
| Network (provider) new for you | medium |
| Kind of device new for you (e.g. "Windows/Firefox") | medium |
| Unusual time of day | weak |

This gives three levels:

- **Usual** – nothing happens.
- **Unusual** – the sign-in works. The admin is told (if set up), and you'll be
  [asked later](#nachfrage).
- **Very suspicious** – if you have a further factor (passkey or authenticator app), the app asks
  for it **in addition**, even where the password alone usually suffices. Without one, the admin's
  rule applies: **refuse** (default) or allow and warn at once.

[[tip]]
The best precaution is a **passkey** or an **authenticator app** for every user. Then the app can
simply ask for more on a suspicious sign-in instead of having to refuse it.
[[/tip]]

The first sign-in after setting things up never counts as unusual: the app is still learning. Only
usual sign-ins, those you confirmed with "Yes, that was me" and those with a passed further factor
count as known.

## Was it you? {#nachfrage}

After an unusual sign-in the app asks you **in a session it has known for a while**: in the home
network, or from a network and with a kind of device you had already signed in with a week or more
before the unusual sign-in. For example: "On 5 Dec at 16:28 somebody signed in from Spain with an
iPhone. Was it you?"

[[shot:login-question|At the top a warning for admins with "allow country for 14 days" and "Seen", below it the question "Was it you?" with yes and no]]

- **Yes, that was me** – country, network and device count as known from now on; the admin's
  warning is settled. Similar open questions (same country, network and device) are answered with
  it.
- **No** – that sign-in's sessions end at once. Only now does the app advise changing your
  password, because somebody knew it. The admin gets an urgent warning.

On purpose the question does **not** appear in the suspicious session itself, nor in a session
from a network or a kind of device that joined only recently – an intruder could simply click
"Yes". With a new device or in a new network you therefore see the question only after a week, on
your usual devices at once.

The app also asks later when somebody typed your password correctly but failed at the second
factor: then somebody knew your password.

## What an attacker sees {#angreifer}

Nothing useful. A refusal because of a suspicious place looks **exactly like a wrong password**:
same text, same waiting time. The app names neither the country nor the reason and does not reveal
that the password was right. No answer shows whether a user name exists either.

## Countries and networks {#laender}

The app looks up where an address is in [DB-IP](https://db-ip.com)'s free databases (CC BY 4.0).
The background service downloads them once a month and the list of Tor exits daily. **Look-ups
happen only on your server** – no sign-in address leaves it.

- **Home network** and **private network (VPN)** have no country; they count as trustworthy.
  The whole range 100.64.0.0/10 counts as private network – many VPNs give their devices
  addresses from it. If a proxy sits in front of the app, it has to pass on the real address
  and be listed as trusted (`MA_TRUSTED_PROXIES`) – otherwise the app only sees its address.
- A **privacy relay** (e.g. iCloud Private Relay in Safari) keeps the country and is no warning
  sign.
- With a phone abroad your home country often still shows: many mobile providers route traffic
  through the home network.

## For admins {#admin}

Under [Settings → Security](/settings/security#protection):

[[shot:login-protection-rules|Settings → Security → Sign-in protection: detection, allowed countries, rule without a further factor, country data and retention]]

- **Allowed countries** – countries that never count as "new". Countries from which somebody
  signed in successfully in the last 90 days are added automatically.
- **Travel** – allow a country for one user (or everybody) until a date, for example "Spain for
  Mum until 20 Dec". You can also do this with one click from a warning.
- **Very suspicious, without a further factor** – refuse (default) or allow and warn.
- **AI as a second opinion** – see [below](#ki).
- **Warnings** – where you see them and which: banner at the top, status page,
  [Home Assistant](#webhook).
- **Country and network data** and how long single sign-ins are kept (90 days; the daily counts
  for the statistics a little over a year).

As an admin, [Statistics → Sign-ins](/stats/logins) shows all users: sign-ins, fended-off attempts,
countries, networks, who has no second factor yet, and the latest events.

[[shot:login-stats|Statistics → Sign-ins: totals, sign-ins and fended-off attempts per day, where attacks come from, countries and networks]]

### Notes on security and health {#gesundheit}

When something stands out, admins see a note at the top pointing to statistics or status:

- far more failed attempts than usual (over 500 a day and ten times the usual number), distributed
  guessing (20 addresses within an hour against one user), password spraying (one address tries
  several users within an hour);
- "that was not me" or refused sign-ins with the right password;
- set-up: a proxy forwards requests but is not listed as trusted – then the app sees its address
  instead of the real one (see `MA_TRUSTED_PROXIES` in `docs/SETUP.md`); requests from outside
  arrive without HTTPS;
- health: the background service has not reported for 15 minutes, a mailbox hasn't synchronised for
  a day, the backup is older than two days or failed, storage is running low (under 5 % and under
  10 GiB free), the country data is older than 60 days.

Each note can be put away on its own; it only comes back when things get worse. Once the cause is
gone, it disappears by itself.

### Warnings on your phone through Home Assistant {#webhook}

Enter the address of a **Home Assistant webhook** under Settings → Security, for example
`http://homeassistant.local:8123/api/webhook/mail-analyzer-alarm`, and check it with **Send test**.
The app then sends the chosen warnings there – without IP address, only kind, user, country,
device, level and time (JSON fields `title`, `message`, `url`, `kind`, `severity`, `user`, `country`,
`level`, `count`, `at`). An automation in Home Assistant turns it into a notification on your phone:

```yaml
alias: mail-analyzer – warning to phone
triggers:
  - trigger: webhook
    webhook_id: mail-analyzer-alarm
    allowed_methods: [POST]
    local_only: true
actions:
  - action: notify.mobile_app_my_iphone
    data:
      title: "{{ trigger.json.title }}"
      message: "{{ trigger.json.message }}"
      data:
        url: "{{ trigger.json.url }}"
```

The webhook address works like a password: the app stores it encrypted. A sign-in never waits for
the webhook.

### AI as a second opinion {#ki}

If you like, an AI can additionally judge unusual sign-ins (level 1) – one of your AI providers,
chosen under [Settings → Security](/settings/security#protection). It gets **only features** –
country, previous countries, kind of network, network operator, kind of device, hours, time gaps,
number of failed attempts – **never** the IP address and never the text a browser sends about
itself; if the app does not know the kind of device, it says "unknown". An example is shown right next to the setting.

[[shot:login-protection-ai|AI as a second opinion: choice of provider, consent for cloud providers and an example of the features that are sent]]

If the AI considers the sign-in an attack, it becomes level 2 (further factor). It may only rate a
sign-in as more suspicious, never as more harmless; if it does not answer within 4 seconds, is
unreachable or the daily limit is reached, the rules decide alone. Each question counts towards your
AI daily limit. A cloud provider has to be allowed explicitly; a local model (Ollama) stays at home.
The AI is only asked when the password was right – whoever guesses passwords causes no AI costs –
and only when its verdict can lead to a further factor (or you chose "allow and warn at once").
Otherwise a refusal would come later than for a wrong password and give away that the password was
right.
