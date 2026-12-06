---
title: Sign-in and app security
section: running
order: 30
keywords: [security, sign-in, login, password, passkey, one-time code, TOTP, authenticator, recovery codes, protection level, sign out, session, locked out, auth-reset, Home Assistant]
summary: >-
  Who may use the app and how long a sign-in lasts: protection level, passkeys, one-time codes,
  recovery codes, automatic sign-out and what helps when you're locked out.
---

The app processes other people's, possibly malicious messages and has access to your mailboxes. So
protect it with a sign-in. Everything about this is under
[Settings → Security](/settings/security).

The page has two steps: **1. Set up sign-in factors**, then choose **2. Protection level and
times**. So first set up whatever the level you want requires.

## Sign-in factors {#faktoren}

### Password {#passwort}

At least as long as stated, ideally from your password manager. To change it you need the current
password.

### One-time code (TOTP) {#einmalcode}

A six-digit code from an authenticator app that changes every 30 seconds – for example from your
password manager or an app like Google or Microsoft Authenticator.

1. Enter a name (e.g. “iPhone”) and click **Set up one-time code**.
2. Scan the QR code with the app or type in the key.
3. Enter the code shown and click **Confirm**.

### Passkeys {#passkey}

A passkey signs you in with Touch ID, Face ID, Windows Hello or a security key – no code to type.
Enter a name, click **Add passkey**, confirm on the device. Ideally set up several, for example for
your computer and your phone.

[[warn]]
A passkey only works for the address you currently opened the app under, and needs HTTPS (or
`localhost`). If you later open the app under another address, you need a separate passkey there.
[[/warn]]

### Recovery codes {#wiederherstellung}

A recovery code replaces the one-time code or passkey step **once** – in case your phone or
security key is missing. You get the codes during setup; the page shows how many are still valid.
**Create new codes** makes the old ones invalid.

Keep the codes in your password manager or print them. They are shown only once.

## Protection level {#schutzstufe}

The protection level decides what is asked at sign-in. It applies to all users and can only be
changed by an admin.

| Protection level | What is asked |
|---|---|
| No protection | nothing – only sensible if nobody but you can get to the computer |
| Password only | password |
| Password + one-time code | password, then code |
| Password + passkey or one-time code | password, then passkey – or the code instead. Recommended: Touch ID on a Mac, otherwise the code |
| Password + one-time code + passkey | all three, in this order |
| Password + passkey + one-time code | all three, passkey first |
| Password + passkey | password, then passkey |
| Passkey only | just the passkey; optionally with “password + one-time code as a fallback” |

[[shot:security-level|Choosing the protection level under Settings → Security]]

- With “Passkey only” and no fallback, recovery codes don't help – allow the fallback for that.
- When several people use the app, only levels with a password **and** a second factor are
  allowed ([Users](users)).
- Without protection, the app can only be set up if you open it directly on the computer it runs
  on (via `localhost`), and only for analysing uploaded messages.

## Sign-out after inactivity {#abmelden}

Under **Session**:

- **Sign out after inactivity (hours)** – 12 hours without activity by default.
- **Sign out after at most (days)** – 30 days by default, even with constant use.

## Signing in again before sensitive actions {#erneut-anmelden}

If the last sign-in is older than set, the app asks for a factor again before certain actions
(passkey or one-time code, otherwise the password):

| When | Default |
|---|---|
| when sending | after 120 minutes |
| for mailbox actions (move, trash …) | never (0) |
| for the settings | never (0) |

0 means: never ask. The Security page itself asks anyway when the sign-in was a while ago.

## Active sessions {#sitzungen}

The list shows every signed-in device with browser, address, sign-in time and last activity.
**Sign out** ends a single session, **Sign out all other sessions** ends all but the current one.

Next to the address it says where the sign-in came from – worked out in the app only, without
asking anyone else:

- **home network** – an address from your own network. Access from home via the public name often
  shows up with the router's address.
- **private network (VPN)** – an address from 100.64.0.0/10, as many VPNs give their devices.
- **external** – from the internet, for example on the go over mobile data.

**⚠ new address** and **⚠ new device** mark sign-ins from an address or a kind of device (for
example “iPhone/Safari”) you have not signed in from before. If you do not know it, sign the
session out and change your password – somebody signed in successfully here.

### Failed attempts since your last visit {#fehlversuche}

The app fends off wrong passwords for your account quietly – whoever types a wrong password does
not know the right one. The expert view shows a short note after your next sign-in, which you can
switch off; the simple view never shows it. Unusual sign-ins **with the right password** are handled
by [sign-in protection](login-protection): an extra factor, a warning to the admin and later the
question "Was it you?".

After many failed attempts from one address it has to wait; if that repeats within a day, each
lock-out lasts twice as long. A browser you have signed in with before is not locked out by it.
For admins: see *Real client addresses* in `docs/SETUP.md` (`MA_LOGIN_MAX_PER_IP`,
`MA_ADMIN_NETWORKS`).

## Locked out? {#ausgesperrt}

On purpose, the sign-in can't be reset over the web – only on the computer the app runs on. Open a
terminal there in the installation folder:

```
docker compose exec app mail-analyzer-admin auth-reset
```

In an installation from source, the service is called `web` instead of `app`.

- Without options: you set a new password and the protection level becomes “Password only”. All
  sessions are signed out and MCP access keys are revoked. Then switch the second factor back on
  under Settings → Security.
- `--disable` switches protection off completely (only with a single user).
- With several users: `--user NAME` resets that person's sign-in; the protection level stays. It
  prints a one-time link through which password and second factor are set up again. Without
  `--user` it applies to the first admin.

## Sign-in through Home Assistant {#home-assistant}

If you like, you can also get in through a small Home Assistant app: you click it in the Home
Assistant sidebar, it issues a signed one-time token and sends your browser to the app with it.
This is **off by default**; an admin turns it on under
[Settings → Security](/settings/security#ha).

[[warn]]
Signing in through Home Assistant is only as safe as the sign-in to Home Assistant itself. You
usually stay signed in there for a very long time, and **every admin in Home Assistant can
install apps** – and with that, issue tokens. If Home Assistant counts as the whole sign-in,
anyone with a still valid Home Assistant session – say on a tablet left lying around – gets to
your mail. So keep the default "One factor" and turn on two-factor sign-in in Home Assistant for
every admin.
[[/warn]]

You choose how much it counts:

| Setting | What is still asked after Home Assistant |
|---|---|
| One factor (default) | your own second factor, i.e. passkey or one-time code – Home Assistant only takes the place of the password |
| Whole sign-in | nothing – Home Assistant alone signs you in |

[[shot:security-ha|Settings → Security → Sign-in through Home Assistant: switch, the app's public key and how much the sign-in counts]]

- With **several users** the rule "password or Home Assistant, plus a second factor" stays. Home
  Assistant counts as the whole sign-in then only if you also choose that explicitly.
- Before **sensitive actions** (sending and whatever is set under
  [Signing in again](#erneut-anmelden)) the app always asks for your own factors after a sign-in
  through Home Assistant. The Security page asks for a passkey or one-time code anyway.
- Recovery codes do not replace the second factor after Home Assistant.
- Only Home Assistant users an admin has **linked** to a user get in. No new users are ever
  created. The ID is shown in Home Assistant under Settings → People → Users (advanced mode); after
  a refused attempt it is also in the app's log.
- Every token is valid for at most 60 seconds (adjustable, shorter) and **only once**, only for the
  address of this app that was entered and only with the signature of the Home Assistant app whose
  public key is stored.
- In the list of active sessions such sessions say "through Home Assistant".

### On the phone {#home-assistant-handy}

- In the **Home Assistant app** (iPhone, iPad, Android) the app always opens in the same window –
  a new tab of the Home Assistant app would have no Home Assistant session.
- **Passkeys do not work in the Home Assistant app:** in an app's web view passkeys are usually only
  available for the app maker's own domains. Use the **one-time code** there – or add the app to the home
  screen from Safari (Android: Chrome) and use passkeys there.
- If you switch to the authenticator app for the code, the Home Assistant app sometimes reloads
  when you come back. Then open the app from the sidebar again and enter a **fresh** code (a code
  is valid for about 30 seconds only).
- The blue Home Assistant logo between the pages is the loading screen of the Home Assistant app.

[[details:For experts]]
The token is a JWT with `alg: EdDSA` (Ed25519) and the claims `sub` (Home Assistant user ID), `aud`
(address of this app), `iat` (time) and `jti` (one-time nonce). Format and environment variables
(`MA_HA_LOGIN`, `MA_HA_PUBLIC_KEY`, `MA_HA_AUDIENCE` …) are in `docs/HOME_ASSISTANT.md` in the
source code.
[[/details]]
