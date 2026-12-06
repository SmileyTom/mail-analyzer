---
title: Anmeldung und Sicherheit der App
section: running
order: 30
keywords: [Sicherheit, Anmeldung, Passwort, Passkey, Einmalcode, TOTP, Authenticator, Wiederherstellungscodes, Schutzstufe, abmelden, Sitzung, ausgesperrt, auth-reset, Home Assistant]
summary: >-
  Wer die App benutzen darf und wie lange eine Anmeldung gilt: Schutzstufe, Passkeys,
  Einmalcodes, Wiederherstellungscodes, automatisches Abmelden und was hilft, wenn du
  ausgesperrt bist.
---

Die App verarbeitet fremde, womöglich bösartige Mails und hat Zugriff auf deine Postfächer.
Schütze sie deshalb mit einer Anmeldung. Alles dazu steht unter
[Einstellungen → Sicherheit](/settings/security).

Die Seite hat zwei Schritte: **1. Anmeldefaktoren einrichten**, dann **2. Schutzstufe und
Zeiten** wählen. Richte also erst ein, was die gewünschte Stufe braucht.

## Anmeldefaktoren {#faktoren}

### Passwort {#passwort}

Mindestens so lang wie angegeben, am besten aus dem Passwortmanager. Zum Ändern brauchst du das
bisherige Passwort.

### Einmalcode (TOTP) {#einmalcode}

Ein sechsstelliger Code aus einer Authenticator-App, der alle 30 Sekunden wechselt – etwa aus
deinem Passwortmanager oder einer App wie Google oder Microsoft Authenticator.

1. Einen Namen vergeben (z. B. „iPhone“) und **Einmalcode einrichten** klicken.
2. Den QR-Code mit der App scannen oder den Schlüssel abtippen.
3. Den angezeigten Code eingeben und **Bestätigen**.

### Passkeys {#passkey}

Ein Passkey meldet dich mit Touch ID, Face ID, Windows Hello oder einem Sicherheitsschlüssel an –
ohne Code abzutippen. Name vergeben, **Passkey hinzufügen**, am Gerät bestätigen. Richte am besten
mehrere ein, etwa für Rechner und Handy.

[[warn]]
Ein Passkey gilt nur für die Adresse, unter der du die App gerade geöffnet hast, und braucht
HTTPS (oder `localhost`). Rufst du die App später unter einer anderen Adresse auf, brauchst du dort
einen eigenen Passkey.
[[/warn]]

### Wiederherstellungscodes {#wiederherstellung}

Ein Wiederherstellungscode ersetzt **einmalig** den Schritt mit Einmalcode oder Passkey – falls
dein Handy oder Sicherheitsschlüssel fehlt. Du bekommst die Codes beim Einrichten; die Seite zeigt,
wie viele noch gültig sind. **Neue Codes erzeugen** macht die bisherigen ungültig.

Bewahre die Codes im Passwortmanager auf oder drucke sie aus. Sie werden nur einmal angezeigt.

## Schutzstufe {#schutzstufe}

Die Schutzstufe legt fest, was bei der Anmeldung abgefragt wird. Sie gilt für alle Benutzer und
kann nur von einem Admin geändert werden.

| Schutzstufe | Abgefragt wird |
|---|---|
| Kein Schutz | nichts – nur sinnvoll, wenn außer dir niemand an den Rechner kommt |
| Nur Passwort | Passwort |
| Passwort + Einmalcode | Passwort, dann Code |
| Passwort + Passkey oder Einmalcode | Passwort, dann Passkey – oder ersatzweise der Code. Empfohlen: am Mac Touch ID, sonst der Code |
| Passwort + Einmalcode + Passkey | alle drei, in dieser Reihenfolge |
| Passwort + Passkey + Einmalcode | alle drei, Passkey zuerst |
| Passwort + Passkey | Passwort, dann Passkey |
| Nur Passkey | nur der Passkey; auf Wunsch mit „Passwort + Einmalcode als Ausweichweg“ |

[[shot:security-level|Die Auswahl der Schutzstufe unter Einstellungen → Sicherheit]]

- Bei „Nur Passkey“ ohne Ausweichweg helfen Wiederherstellungscodes nicht – erlaube dafür den
  Ausweichweg.
- Nutzen mehrere Personen die App, sind nur Stufen mit Passwort **und** zweitem Faktor erlaubt
  ([Benutzer](users)).
- Ohne Schutz lässt sich die App nur einrichten, wenn du sie direkt auf dem Rechner aufrufst, auf
  dem sie läuft (über `localhost`), und nur zum Analysieren hochgeladener Mails.

## Abmelden nach Inaktivität {#abmelden}

Unter **Sitzung**:

- **Abmelden nach Inaktivität (Stunden)** – Standard 12 Stunden ohne Aktivität.
- **Spätestens abmelden nach (Tagen)** – Standard 30 Tage, auch bei ständiger Nutzung.

## Erneut anmelden vor heiklen Aktionen {#erneut-anmelden}

Liegt die letzte Anmeldung länger zurück als eingestellt, fragt die App vor bestimmten Aktionen
noch einmal einen Faktor ab (Passkey oder Einmalcode, sonst das Passwort):

| Wann | Standard |
|---|---|
| beim Senden | nach 120 Minuten |
| bei Postfach-Aktionen (Verschieben, Papierkorb …) | nie (0) |
| bei den Einstellungen | nie (0) |

0 heißt: nie nachfragen. Die Seite Sicherheit selbst fragt ohnehin nach, wenn die Anmeldung schon
eine Weile her ist.

## Aktive Sitzungen {#sitzungen}

Die Liste zeigt jedes angemeldete Gerät mit Browser, Adresse, Anmeldezeit und letzter Aktivität.
**Abmelden** beendet eine einzelne Sitzung, **Alle anderen Sitzungen abmelden** alle außer der
aktuellen.

Neben der Adresse steht, woher die Anmeldung kam – ermittelt nur in der App, ohne Abfrage bei
Dritten:

- **Heimnetz** – eine Adresse aus dem eigenen Netz. Auch wer zu Hause über den öffentlichen Namen
  zugreift, erscheint oft mit der Adresse des Routers.
- **privates Netz (VPN)** – eine Adresse aus 100.64.0.0/10, wie sie viele VPNs ihren Geräten geben.
- **extern** – aus dem Internet, zum Beispiel unterwegs über Mobilfunk.

**⚠ neue Adresse** und **⚠ neues Gerät** markieren Anmeldungen von einer Adresse oder einer Art
Gerät (zum Beispiel „iPhone/Safari“), von der du dich bisher nicht angemeldet hast. Kennst du sie
nicht, melde die Sitzung ab und ändere dein Passwort – hier hat sich jemand erfolgreich angemeldet.

### Fehlversuche seit dem letzten Besuch {#fehlversuche}

Falsche Passwörter für dein Konto wehrt die App still ab – wer ein falsches Passwort eingibt, kennt
das richtige nicht. In der Expertenansicht gibt es nach der nächsten Anmeldung einen kurzen,
abschaltbaren Hinweis; die einfache Ansicht zeigt ihn nie. Ungewöhnliche Anmeldungen **mit
richtigem Passwort** behandelt der [Anmeldeschutz](login-protection): Zusatzfaktor, Warnung an den
Admin und später die Frage „Warst du das?“.

Nach vielen Fehlversuchen von einer Adresse muss sie warten; wiederholt sich das innerhalb eines
Tages, dauert die Sperre jedes Mal doppelt so lange. Ein Browser, mit dem du dich schon einmal
angemeldet hast, wird davon nicht ausgesperrt. Für Admins: siehe *Echte Client-Adressen* in
`docs/SETUP.md` (`MA_LOGIN_MAX_PER_IP`, `MA_ADMIN_NETWORKS`).

## Ausgesperrt? {#ausgesperrt}

Über das Web lässt sich die Anmeldung absichtlich nicht zurücksetzen – nur auf dem Rechner, auf dem
die App läuft. Öffne dort ein Terminal im Ordner der Installation:

```
docker compose exec app mail-analyzer-admin auth-reset
```

Bei der Installation aus dem Quellcode heißt der Dienst `web` statt `app`.

- Ohne Zusatz: Du legst ein neues Passwort fest, die Schutzstufe wird „Nur Passwort“. Alle
  Sitzungen werden abgemeldet und MCP-Zugangsschlüssel widerrufen. Danach unter Einstellungen →
  Sicherheit den zweiten Faktor wieder einschalten.
- `--disable` schaltet den Schutz ganz ab (nur mit einem einzigen Benutzer).
- Mit mehreren Benutzern: `--user NAME` setzt die Anmeldung dieser Person zurück, die Schutzstufe
  bleibt. Ausgegeben wird ein einmaliger Link, über den Passwort und zweiter Faktor neu
  eingerichtet werden. Ohne `--user` trifft es den ersten Admin.

## Anmeldung über Home Assistant {#home-assistant}

Auf Wunsch kommst du auch über eine kleine Home-Assistant-App hinein: Du klickst sie in der
Seitenleiste von Home Assistant an, sie stellt ein signiertes Einmal-Token aus und schickt deinen
Browser damit zur App. Das ist **standardmäßig aus**; ein Admin schaltet es unter
[Einstellungen → Sicherheit](/settings/security#ha) ein.

[[warn]]
Die Anmeldung über Home Assistant ist nur so sicher wie die Anmeldung bei Home Assistant selbst.
Dort bleibt man meist sehr lange angemeldet, und **jeder Admin in Home Assistant kann Apps
installieren** – und damit Tokens ausstellen. Zählt Home Assistant als ganze Anmeldung, kommt an
deine Mails, wer eine noch gültige Home-Assistant-Sitzung hat, etwa auf einem liegen gelassenen
Tablet. Lass deshalb die Voreinstellung „Ein Faktor“ und schalte in Home Assistant die
Zwei-Faktor-Anmeldung für alle Admins ein.
[[/warn]]

Wie viel sie zählt, stellst du ein:

| Einstellung | Was nach Home Assistant noch kommt |
|---|---|
| Ein Faktor (Standard) | dein eigener zweiter Faktor, also Passkey oder Einmalcode – Home Assistant ersetzt nur das Passwort |
| Ganze Anmeldung | nichts – Home Assistant allein meldet an |

[[shot:security-ha|Einstellungen → Sicherheit → Anmeldung über Home Assistant: Schalter, öffentlicher Schlüssel der App und wie viel die Anmeldung zählt]]

- Mit **mehreren Benutzern** gilt weiter „Passwort oder Home Assistant, dazu ein zweiter Faktor“.
  Als ganze Anmeldung zählt Home Assistant dann nur, wenn du das zusätzlich ausdrücklich wählst.
- Vor **heiklen Aktionen** (Senden und was unter [Erneut anmelden](#erneut-anmelden) eingestellt
  ist) fragt die App bei einer Anmeldung über Home Assistant immer deine eigenen Faktoren ab. Die
  Seite Sicherheit fragt ohnehin Passkey oder Einmalcode ab.
- Wiederherstellungscodes ersetzen nach Home Assistant nicht den zweiten Faktor.
- Hinein kommt nur, wessen Home-Assistant-Benutzer ein Admin mit einem Benutzer **verknüpft** hat.
  Neue Benutzer entstehen dabei nie. Die ID steht in Home Assistant unter Einstellungen → Personen
  → Benutzer (erweiterter Modus); nach einem abgelehnten Versuch steht sie auch im Protokoll der App.
- Jedes Token gilt höchstens 60 Sekunden (einstellbar, kürzer) und **nur einmal**, nur für die
  eingetragene Adresse dieser App und nur mit der Signatur der Home-Assistant-App, deren
  öffentlicher Schlüssel hinterlegt ist.
- In der Liste der aktiven Sitzungen steht bei solchen Sitzungen „über Home Assistant“.

### Auf dem Handy {#home-assistant-handy}

- In der **Home-Assistant-App** (iPhone, iPad, Android) öffnet sich die App immer im selben
  Fenster – ein neuer Tab der Home-Assistant-App hätte keine Home-Assistant-Sitzung.
- **Passkeys gehen in der Home-Assistant-App nicht:** In der Webansicht einer App stehen Passkeys
  in der Regel nur für die eigenen Domains des App-Herstellers bereit. Nimm dort den **Einmalcode** – oder lege die App in
  Safari (Android: Chrome) auf den Home-Bildschirm und nutze dort Passkeys.
- Wechselst du für den Einmalcode in die Authenticator-App, lädt die Home-Assistant-App beim
  Zurückkommen manchmal neu. Dann die App in der Seitenleiste erneut öffnen und einen **frischen**
  Code eingeben (ein Code gilt nur rund 30 Sekunden).
- Das blaue Home-Assistant-Logo zwischen den Seiten ist der Ladebildschirm der Home-Assistant-App.

[[details:Für Fachleute]]
Das Token ist ein JWT mit `alg: EdDSA` (Ed25519) und den Angaben `sub` (Home-Assistant-Benutzer-ID),
`aud` (Adresse dieser App), `iat` (Zeitpunkt) und `jti` (Einmal-Nonce). Format und
Umgebungsvariablen (`MA_HA_LOGIN`, `MA_HA_PUBLIC_KEY`, `MA_HA_AUDIENCE` …) stehen in
`docs/HOME_ASSISTANT.md` im Quellcode.
[[/details]]
