---
title: Anmeldung und Sicherheit der App
section: running
order: 30
keywords: [Sicherheit, Anmeldung, Passwort, Passkey, Einmalcode, TOTP, Authenticator, Wiederherstellungscodes, Schutzstufe, abmelden, Sitzung, ausgesperrt, auth-reset]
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
