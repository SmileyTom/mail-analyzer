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
| Impossible travel: shortly before, a sign-in from another continent | strong |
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

The first sign-in after setting things up never counts as unusual: the app is still learning.

## Was it you? {#nachfrage}

After an unusual sign-in the app asks you **at your next usual sign-in** – from a device and place
it knows – for example: "On 5 Dec at 16:28 somebody signed in from Spain with an iPhone. Was it
you?"

- **Yes, that was me** – country, network and device count as known from now on; the admin's
  warning is settled.
- **No** – that sign-in's sessions end at once. Only now does the app advise changing your
  password, because somebody knew it. The admin gets an urgent warning.

On purpose the question does **not** appear in the suspicious session itself – an intruder could
simply click "Yes".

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

- **Home network** and **Tailscale** have no country; they count as trustworthy.
- A **privacy relay** (e.g. iCloud Private Relay in Safari) keeps the country and is no warning
  sign.
- With a phone abroad your home country often still shows: many mobile providers route traffic
  through the home network.

## For admins {#admin}

Under [Settings → Security](/settings/security#protection):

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

### Notes on security and health {#gesundheit}

When something stands out, admins see a note at the top pointing to statistics or status:

- far more failed attempts than usual, distributed guessing against one name, the same password
  against many names;
- "that was not me" or refused sign-ins with the right password;
- set-up: the app sees proxy addresses instead of the real ones (see `MA_TRUSTED_PROXIES` in
  `docs/SETUP.md`);
- health: the background service has stopped, a mailbox hasn't synchronised for a day, the backup
  is old or failed, storage is running low, the country data is out of date, the AI daily limit is
  reached.

Each note can be put away on its own; it only comes back when things get worse.

### Warnings on your phone through Home Assistant {#webhook}

Enter the address of a **Home Assistant webhook** under Settings → Security, for example
`http://homeassistant.local:8123/api/webhook/mail-analyzer-alarm`, and check it with **Send test**.
The app then sends every warning there – without IP address, only kind, user, country, level and
time. An automation in Home Assistant turns it into a notification on your phone:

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

If you like, an AI can additionally judge unusual sign-ins. It gets **only features** – country,
previous countries, kind of network, network operator, kind of device, time gaps – **never** the IP
address and never the text a browser sends about itself. The AI may only rate a sign-in as more
suspicious, never as more harmless; if it is slow or unreachable, the rules decide alone. A cloud
provider has to be allowed explicitly; a local model (Ollama) stays at home.
