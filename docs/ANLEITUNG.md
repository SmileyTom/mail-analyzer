# mail-analyzer – Anleitung für Einsteiger

mail-analyzer zeigt dir, ob eine E-Mail echt ist oder ob jemand versucht, dich zu betrügen
(„Phishing“). Das Programm läuft auf deinem eigenen Rechner – deine Mails gehen an niemanden
weiter.

**Die App in gut einer Minute** – Video mit Ton:

https://github.com/user-attachments/assets/a3df36ac-8a56-45b3-a7ef-31f4dce6db51

Diese Anleitung erklärt Schritt für Schritt:

1. [Docker installieren](#1-docker-installieren) (einmalig)
2. [mail-analyzer starten](#2-mail-analyzer-starten)
3. [Die Einrichtung](#3-die-einrichtung)
4. [Phishing erkennen mit der Ampel](#4-phishing-erkennen-mit-der-ampel)
5. [Eine verdächtige Mail prüfen lassen](#5-eine-verdächtige-mail-prüfen-lassen)
6. [Aktualisieren, Sichern, Entfernen](#6-aktualisieren-sichern-entfernen)
7. [Hilfe bei Problemen](#7-hilfe-bei-problemen)

---

## 1. Docker installieren

mail-analyzer läuft in „Docker“ – einem Programm, das andere Programme sicher abgeschottet
ausführt. Du musst Docker nur einmal installieren.

**Mac (Apple oder Intel) und Windows 10/11:**

1. Lade **Docker Desktop** herunter: <https://www.docker.com/products/docker-desktop/>
2. Installiere es wie jedes andere Programm und starte es.
   - Windows fragt eventuell, ob „WSL 2“ installiert werden soll – mit „Ja“ bestätigen und den
     Rechner neu starten.
3. Warte, bis unten links im Docker-Fenster „Engine running“ (grün) steht.

> Docker Desktop ist für private Nutzung kostenlos. In größeren Firmen (ab 250 Beschäftigten
> oder 10 Mio. $ Umsatz) ist eine Lizenz nötig – dort geht stattdessen das kostenlose
> **Podman Desktop** (<https://podman-desktop.io>).

**Linux:** Docker Engine aus der Paketverwaltung, z. B. `sudo apt install docker.io docker-compose-v2`.

## 2. mail-analyzer starten

Öffne das **Terminal** (Mac: Programme → Dienstprogramme → Terminal; Windows: Start →
„PowerShell“) und gib diese drei Zeilen nacheinander ein – jeweils mit Enter bestätigen:

```bash
mkdir mail-analyzer
cd mail-analyzer
curl -fsSLO https://raw.githubusercontent.com/SmileyTom/mail-analyzer/main/deploy/quickstart/compose.yaml
```

Dann starten:

```bash
docker compose up -d
```

Beim ersten Mal lädt Docker das Programm herunter (etwa 250 MB, ein paar Minuten).
Danach öffne im Browser: **<http://localhost:8080>**

> In Docker Desktop erscheint mail-analyzer jetzt als App mit zwei Teilen (`app` und `db`).
> Dort kannst du es auch stoppen und wieder starten.

## 3. Die Einrichtung

Beim ersten Aufruf führt dich ein Assistent durch die Einrichtung:

1. **Sprache** – Deutsch oder Englisch.
2. **Wofür nutzt du die App?**
   - *Nur analysieren* – du lädst einzelne verdächtige Mails hoch.
   - *Postfächer lesen* – die App schaut in deine Postfächer, verändert dort aber nichts.
   - *Mailprogramm* – du kannst damit auch aufräumen und Mails schreiben.
3. **Schutz** – lege ein Passwort fest. Empfohlen ist zusätzlich ein **Einmalcode** aus einer
   Authenticator-App auf dem Handy: QR-Code scannen, angezeigten Code eintippen. Die
   **Wiederherstellungscodes** unbedingt aufbewahren (Passwortmanager oder ausdrucken).
4. **Postfächer** – E-Mail-Adresse eingeben; der Anbieter wird meist automatisch erkannt.
   - Bei vielen Anbietern muss der **IMAP-Zugriff** erst im Webmail erlaubt werden (meist unter
     *Einstellungen → POP3/IMAP*). Die App zeigt beim jeweiligen Anbieter einen Hinweis.
   - **Gmail / iCloud:** ein **App-Passwort** anlegen (bei Google im Konto unter *Sicherheit →
     Bestätigung in zwei Schritten → App-Passwörter*, bei Apple unter account.apple.com) und
     dieses statt des normalen Passworts eingeben.
   - Mit **„Verbindung testen“** prüfst du die Anmeldung, bevor gespeichert wird.
5. **Backup** – die App kann jede Nacht eine verschlüsselte Kopie aller Mails anlegen. Das
   erzeugte **Backup-Passwort** sicher aufbewahren – ohne es lässt sich das Backup nicht öffnen.
6. **Darstellung** – wähle **„Einfach“**: Dann zeigt die App zu jeder Mail eine Ampel und
   erklärt in normaler Sprache, worauf du achten musst.

Alles lässt sich später unter **Einstellungen** ändern.

## 4. Phishing erkennen mit der Ampel

In der einfachen Ansicht hat jede Mail einen farbigen Punkt, und oben in der geöffneten Mail
steht die Bewertung mit den Gründen:

| Ampel | Bedeutung | Was tun? |
|---|---|---|
| 🔴 **Wahrscheinlich Betrug** | Die Mail ist wahrscheinlich gefälscht oder enthält gefährliche Tricks. | Nicht antworten, keine Links anklicken, keine Anhänge öffnen. Löschen oder als Spam markieren. |
| 🟡 **Vorsicht** | Etwas ist ungewöhnlich, z. B. der Absender lässt sich nicht bestätigen. | Genau hinschauen. Im Zweifel den Absender auf einem anderen Weg fragen (Telefon, Webseite selbst aufrufen). |
| 🟢 **Unauffällig** | Nichts Verdächtiges gefunden; in der Grundeinstellung ist auch der Absender bestätigt. | Normal lesen – aber trotzdem nie Passwörter per Mail herausgeben. |
| ⚪ **Wird noch geprüft** | Die Prüfung läuft noch. | Kurz warten. |

**Die wichtigsten Hinweise:**

- **„Absenderadresse“** – Betrüger schreiben den Namen einer bekannten Firma oder Bank als
  Namen, die Adresse dahinter lautet aber z. B. `konto@musterpay-service.example`. Die App zeigt
  die Adresse hinter dem Namen immer an und warnt: *„Der Absendername nennt … – die Adresse
  gehört aber zu …“*.
- **Links** öffnen sich in der einfachen Ansicht nicht sofort. Erst erscheint, **wohin der
  Link wirklich führt**. Steht dort nicht die erwartete Adresse: nicht öffnen.
- **Anhänge**, die Programme enthalten (z. B. `rechnung.pdf.exe`), sind rot markiert. Nie öffnen.
- **„✓ bekannt“** heißt: Du hast dieser Adresse schon selbst geschrieben, oder von ihr kamen an
  mindestens zwei verschiedenen Tagen bestätigte Mails (DMARC bestanden). Ein *neuer* Absender,
  dessen Adresse einer bekannten nur ähnlich sieht (`amaz0n.de` statt `amazon.de`), wird
  gewarnt.
- **Was bedeutet das?** Fährst du mit der Maus über einen Begriff wie *DKIM* oder auf das
  kleine **?** neben einem Grund (am Handy: antippen), erscheint eine kurze Erklärung mit einem
  kleinen Bild und einem Link in die **Hilfe**. Die Hilfe (oben rechts oder Taste `?`) erklärt
  alle Begriffe in einfachen Worten. Die Erklärungen lassen sich unter *Einstellungen →
  Darstellung → Erklärungen* abschalten.

**Faustregeln, die immer gelten:**

- Seriöse Firmen, Banken und Behörden fragen **nicht** per Mail nach Passwörtern, PINs oder TANs.
- Zeitdruck („Konto wird in 24 Stunden gesperrt“) ist ein typisches Betrugszeichen.
- Im Zweifel die Webseite **selbst** über ein Lesezeichen aufrufen – nicht über den Link in
  der Mail.

## 5. Eine verdächtige Mail prüfen lassen

Auch ohne verbundene Postfächer kannst du einzelne Mails prüfen: die Mail auf das Fenster
von mail-analyzer **ziehen** – oder den Quelltext kopieren und mit `⌘V` / `Strg+V` einfügen.

So bekommst du die Mail als Datei:

| Programm | So geht's |
|---|---|
| Apple Mail | Mail aus der Liste direkt ins Fenster ziehen |
| Thunderbird | Mail ins Fenster ziehen oder *Datei → Speichern als* |
| Outlook (neu / im Web) | Mail öffnen → „…“ → *Herunterladen* / *Speichern unter* |
| Outlook (klassisch) | Mail als Anlage an dich selbst weiterleiten, Anlage speichern – oder *Datei → Eigenschaften → Internetkopfzeilen* kopieren und einfügen |
| Gmail | Mail öffnen → ⋮ → *Original anzeigen* → *Original herunterladen* |
| Webmailer | in der Mail den *Quelltext* bzw. die *Nachrichtenquelle* anzeigen, alles kopieren, einfügen |

Hat dir jemand eine verdächtige Mail **als Anhang weitergeleitet**, lade die Weiterleitung
hoch – die App bietet dann an, die angehängte Mail direkt zu prüfen.

Mit **„Bericht“** oben in der Mail erhältst du eine Zusammenfassung, die du ausdrucken oder
als PDF speichern und z. B. an deine Bank oder die Polizei weitergeben kannst.

**Tipp – Benachrichtigungen:** Unter **Einstellungen → Benachrichtigungen** kannst du dich auf
deinem Gerät melden lassen, wenn eine neue Mail von jemandem kommt, den du kennst. In der Vorgabe
meldet die App nur Mails von Kontakten und von Leuten, denen du schon geschrieben hast – und keine
Mails mit roter Ampel. Dafür muss die App über **https** erreichbar sein; auf dem eigenen Rechner
(`localhost`) geht es auch so.

## 6. Aktualisieren, Sichern, Entfernen

Im Terminal, im Ordner `mail-analyzer`:

| Aufgabe | Befehl |
|---|---|
| Auf neue Version aktualisieren | `docker compose pull && docker compose up -d` |
| Anhalten | `docker compose stop` |
| Wieder starten | `docker compose start` |
| Komplett entfernen **inklusive aller Daten** | `docker compose down -v` |

Unter **Einstellungen → Über** kannst du einen Hinweis einschalten, sobald es eine neue
Version gibt.

## 7. Hilfe bei Problemen

- **Seite lädt nicht:** Läuft Docker Desktop („Engine running“)? Im Terminal
  `docker compose ps` – beide Teile sollten „running“ bzw. „healthy“ zeigen.
- **Postfach meldet „Anmeldung abgelehnt“:** IMAP beim Anbieter freigeschaltet? Bei Gmail/iCloud
  das App-Passwort verwendet? Danach auf der Seite *Status* „Erneut versuchen“.
- **Passwort der App vergessen:** im Terminal
  `docker compose exec app mail-analyzer-admin auth-reset --disable` – danach in der App unter
  *Einstellungen → Sicherheit* neu festlegen. Mit mehreren Benutzern stattdessen
  `… auth-reset --user NAME`: Das gibt einen einmaligen Link aus, über den Passwort und zweiter
  Faktor neu eingerichtet werden.
- **Fragen und Fehlermeldungen:** unter *Einstellungen → Über* die **Diagnose** herunterladen
  (enthält keine Passwörter und keine Mail-Inhalte) und mit einer Beschreibung als Issue auf
  <https://github.com/SmileyTom/mail-analyzer/issues> einreichen.
