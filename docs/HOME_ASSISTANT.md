# Sign-in through Home Assistant

mail-analyzer can accept a sign-in handed over by a small Home Assistant app (an app with
Ingress, sometimes called an add-on). The app knows which Home Assistant user opened it, signs a
short-lived one-time token and sends the browser to mail-analyzer. mail-analyzer checks the token
and signs the linked user in – or, by default, asks for that user's own second factor first.

**Off by default.** Nothing changes until an admin turns it on.

> **How strong is it?** A sign-in through Home Assistant is only as strong as the sign-in to Home
> Assistant itself. Home Assistant sessions last long (refresh tokens), and every Home Assistant
> admin can install apps – and with that, sign tokens. Keep the default ("one factor") unless you
> have a good reason, and turn on two-factor authentication in Home Assistant for every admin.

The app itself is not part of this repository. This page describes what mail-analyzer expects
from it.

## Flow

1. The user clicks the app in the Home Assistant sidebar. The Supervisor checks the Home
   Assistant session and passes the user's id to the app (`X-Remote-User-Id`). Without that
   header the app refuses; it accepts requests only from the Supervisor's network and publishes
   no port of its own.
2. The app signs a token (below) and sends the browser – the whole window or a new tab, not a
   frame – to `https://<mail-analyzer>/login/ha?token=<token>` (optionally `&next=/path`, a local
   path to open afterwards).
3. mail-analyzer checks signature, audience, age and nonce, finds the linked user and
   * **one factor** (default): asks for the user's own second factor (passkey or one-time code,
     whatever the protection level needs after the password); Home Assistant takes the place of
     the password;
   * **whole sign-in**: signs the user in directly.

Every refused token answers with a redirect to the sign-in page ("Sign-in through Home
Assistant not possible") and counts as a failed sign-in for the address's limits. The reason is
only written to the log.

## Token format

A JWS in compact serialisation – the same as a JWT signed with `alg: EdDSA` (Ed25519):

```
BASE64URL(header) "." BASE64URL(payload) "." BASE64URL(signature)
```

* base64url **without** padding (RFC 7515); the whole token at most 4096 characters.
* **header**: a JSON object with `"alg": "EdDSA"`. Only `alg`, `typ` and `kid` are allowed.
* **payload**: a JSON object:

  | Claim | Type | Meaning |
  |---|---|---|
  | `sub` | string, 1–128 printable characters | the Home Assistant user id (`X-Remote-User-Id`), compared exactly as it is |
  | `aud` | string | the address of mail-analyzer exactly as set under Settings → Security, e.g. `https://mail.example.org` (scheme, host, optional port; no path, no trailing `/`) |
  | `iat` | integer | when the token was made, Unix seconds |
  | `jti` | string, 16–128 characters `A–Z a–z 0–9 - _` | a fresh random nonce per token (16 random bytes in base64url are enough) |
  | `exp` | integer, optional | expiry, Unix seconds; at most `iat` + the allowed age |
  | `iss` | string, optional | ignored |

* **signature**: Ed25519 (RFC 8032) over the ASCII bytes `BASE64URL(header) "." BASE64URL(payload)`.

mail-analyzer accepts a token

* only with a valid signature from the stored public key,
* only if `aud` matches,
* only within the allowed age after `iat` (adjustable, at most and by default 60 seconds; up to
  5 seconds "from the future" are tolerated for clock differences),
* only **once**: the `jti` is kept in the database until the token could not be valid any more,
  so a second use fails – also with several web workers,
* only for a `sub` an admin linked to an existing, active user.

Example payload:

```json
{"sub": "0123456789abcdef0123456789abcdef", "aud": "https://mail.example.org",
 "iat": 1767225600, "jti": "q3V0Zl8tR2s2b0xVaU1rWQ"}
```

Signing in Python with `cryptography`:

```python
import base64, json, os, time
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

def make_token(key: Ed25519PrivateKey, ha_user_id: str, audience: str) -> str:
    head = b64(json.dumps({"alg": "EdDSA", "typ": "JWT"}).encode())
    body = b64(json.dumps({"sub": ha_user_id, "aud": audience, "iat": int(time.time()),
                           "jti": b64(os.urandom(16))}).encode())
    return f"{head}.{body}.{b64(key.sign(f'{head}.{body}'.encode()))}"
```

The private key stays in the app. mail-analyzer only needs the public key: PEM
(`-----BEGIN PUBLIC KEY-----`), or the 32 raw bytes (or the DER form) in base64 or base64url.

## Setting it up

Under **Settings → Security → 3. Sign-in through Home Assistant** (admins only):

* turn it on, paste the app's public key and the address of this app (the `aud`);
* choose how much it counts: **one factor** (default) or the **whole sign-in**. With several users
  the whole sign-in applies only after the extra explicit choice below it; otherwise they still
  need Home Assistant (or the password) plus their second factor;
* link Home Assistant user ids to users. Only linked ids get in; users are never created from a
  token. The id is shown in Home Assistant under Settings → People → Users (advanced mode), and
  mail-analyzer writes it to its log after a refused attempt with a valid signature.

Removing a user, or resetting their sign-in, removes their links.

<img src="../src/mailanalyzer/help/shots/security-ha.en.webp" width="640" alt="Settings → Security → Sign-in through Home Assistant: the switch, the stored public key of the Home Assistant app, the address of this app, the token lifetime and the choice between one factor and the whole sign-in">

Sessions started through Home Assistant are marked as such in the list of active sessions. They
never count as a "fresh" sign-in: before sending and the other sensitive actions set under
"Sign in again …" the app asks for the user's own factors, and the security settings always ask
for a passkey or one-time code.

### Phones and the Home Assistant app

* The Home Assistant companion app (user agent `Home Assistant/…`, iOS, iPadOS, Android, macOS)
  always opens mail-analyzer in the same window (sign-in app 0.1.1 and later): a new tab of the
  app has no Home Assistant session, and `Sec-Fetch-Site: none` is refused by the sign-in app.
* Passkeys are refused inside the companion app (`NotAllowedError`): in an embedded web view
  (`WKWebView`) WebAuthn is only available for the app's associated domains. mail-analyzer shows a hint there
  instead of "Cancelled"; use the one-time code, or Safari/Chrome (home-screen web app) for
  passkeys. Desktop browsers are not affected.
* Switching to an authenticator app may reload the companion app – the panel then starts a new
  hand-over; enter a fresh code.

### Environment variables

Values in `.env` are defaults until the settings are saved in the app; from then on the app's
settings apply. `MA_HA_LOGIN=off` always wins.

| Variable | Meaning |
|---|---|
| `MA_HA_LOGIN` | `on`: on by default; `off`: off whatever the settings say; unset: the settings decide (default off) |
| `MA_HA_PUBLIC_KEY` | the app's Ed25519 public key (formats above) |
| `MA_HA_AUDIENCE` | the address a token must name; default: scheme and host of `MA_PUBLIC_URL` |
| `MA_HA_MAX_AGE` | seconds a token is valid, 5–60 (default 60) |
| `MA_HA_COUNTS_AS` | `factor` (default) or `full` |

The sign-in through Home Assistant only works while a protection level other than "none" is
active.
