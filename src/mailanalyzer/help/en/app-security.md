---
title: Sign-in and app security
section: running
order: 30
keywords: [security, sign-in, login, password, passkey, one-time code, TOTP, authenticator, recovery codes, protection level, sign out, session, locked out, auth-reset]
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
