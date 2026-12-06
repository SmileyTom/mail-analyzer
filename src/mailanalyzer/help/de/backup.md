---
title: Backup
section: running
order: 20
keywords: [Backup, Sicherung, 7z, verschlüsselt, AES-256, Backup-Passwort, Wiederherstellungstest, Backup prüfen, Manifest, Archiv, wiederherstellen]
summary: >-
  Die App sichert alle Mails deiner Postfächer jede Nacht in verschlüsselte 7z-Archive. Die lassen
  sich auch ohne die App öffnen – mit dem Backup-Passwort.
---

## So funktioniert das Backup {#ueberblick}

- Einmal täglich (Standard 03:00) schreibt die App alle Mails aller Ordner als `.eml`-Dateien in
  **7z-Archive mit AES-256-Verschlüsselung** – auch die Dateinamen darin sind verschlüsselt.
- Pro Postfach gibt es einen Ordner. Abgeschlossene Jahre landen in einem Archiv pro Jahr
  (`2024.7z`), das laufende Jahr in einem pro Monat (`2025-03.7z`). Am 1. Januar werden die
  Monate des Vorjahres zu einem Jahresarchiv zusammengefasst.
- Ein Archiv wird nur neu geschrieben, wenn sich sein Inhalt geändert hat – neue, verschobene
  oder gelöschte Mails. Das spart Zeit und Platz in der Cloud.
- Jede `.eml` ist byte-genau so, wie sie vom Server kam; auch Signaturen bleiben prüfbar.
- Mails, die auf dem Server gelöscht wurden, bleiben im Backup, im Unterordner `_deleted`.
- [Hochgeladene](upload) Mails kommen nicht ins Backup. Ein Postfach lässt sich mit „Im Backup
  sichern“ ausnehmen ([Postfächer](mailboxes#zugriff)).

## Einschalten {#einschalten}

Am einfachsten im Einrichtungsassistenten. Später unter
[Einstellungen → Backup](/settings?tab=backup) (nur Admins):

- **Verschlüsseltes Backup aller Postfächer** einschalten,
- **Täglich um** – die Uhrzeit,
- **Zielordner (im Container)** – wohin die Archive geschrieben werden.

[[warn]]
Der Zielordner muss ein Ordner sein, der aus dem Container auf deinen Rechner eingebunden ist –
sonst geht das Backup mit dem Container verloren. Wie das geht, zeigt der Assistent im Schritt
„Backup“ (etwa ein Ordner in iCloud Drive oder OneDrive).
[[/warn]]

## Das Backup-Passwort {#passwort}

**Ohne das Backup-Passwort lässt sich das Backup nicht öffnen** – nicht einmal die Dateinamen
sind sichtbar. Bewahre es im Passwortmanager auf.

- Im Assistenten erzeugt die App ein Passwort. Speichere es und tippe zur Kontrolle die letzten
  vier Zeichen ein.
- Unter **Backup-Passwort** änderst du es: mindestens 16 Zeichen, **zweimal eingeben**
  („Neues Backup-Passwort“ und „Passwort wiederholen“), dann **Backup-Passwort ändern**. Zuerst im
  Passwortmanager speichern, dann eintragen. Gespeichert wird erst nach Bestätigung – so wird kein
  Tippfehler zum Passwort aller Archive.
- Nach einer Änderung schreibt der nächste Lauf alle Archive mit dem neuen Passwort neu.

### Eigenes Passwort bei mehreren Benutzern {#eigenes-passwort}

Nutzen mehrere Personen die Installation, kann jede unter **Mein Backup** ein eigenes
Backup-Passwort setzen. Ihre Archive kann dann nur öffnen, wer dieses Passwort kennt – auch der
Admin nicht. Ohne das Passwort sind diese Mails im Backup verloren. Ihre Archive liegen im
Backup-Ordner unter `users/<Name>/`.

## Status und Wiederherstellungstest {#wiederherstellungstest}

Auf der [Statusseite](status#backup) siehst du Zielordner, letzten und nächsten Lauf, die letzte
Prüfung und pro Postfach Archive, Mails, Größe und wann zuletzt geschrieben wurde.

- **Jetzt sichern** startet einen Lauf sofort (innerhalb von etwa 10 Sekunden).
- **Backup prüfen** ist ein echter Wiederherstellungstest: Pro Postfach testet die App ein
  zufälliges Archiv vollständig, entschlüsselt einige Mails und vergleicht sie mit den Originalen.

Warnungen erscheinen dort, wenn der Backup-Dienst sich nicht meldet, der letzte Lauf
fehlgeschlagen ist, das letzte erfolgreiche Backup älter als einen Tag ist oder die Prüfung
Fehler gefunden hat.

[[shot:backup-status|Der Backup-Bereich der Statusseite mit letztem Lauf, letzter Prüfung und den Knöpfen]]

## Inhalt eines Archivs und Manifest {#manifest}

Im Archiv liegen die Mails nach Ordnern sortiert (`INBOX/2025-03-14T10-22-05_3f9a1c2e.eml`),
gelöschte unter `_deleted/`, und eine Datei **`manifest.csv`**. Das Manifest listet jede Mail mit
Pfad, Datum, Absender, Empfänger, Betreff, Ordner, Message-ID, Prüfsumme (SHA-256) und Status.

- `headers_only=yes` heißt: Die Mail war zu groß, im Archiv stehen nur ihre Kopfzeilen; vollständig
  liegt sie nur auf dem Mailserver.
- Werte, die eine Tabellenkalkulation als Formel ausführen würde, sind entschärft – du kannst das
  Manifest gefahrlos öffnen.
- Sehr lange Ordnernamen werden gekürzt und mit einer kurzen Prüfsumme eindeutig gemacht.

Zusätzlich gibt es pro Postfach `_index.7z` mit einer Liste, welche Mail in welchem Archiv liegt,
und im Backup-Ordner eine `README.txt` mit dieser Anleitung auf Deutsch und Englisch.

## Archive öffnen {#oeffnen}

Mit dem Backup-Passwort und einem 7z-Programm:

- **macOS:** Keka oder The Unarchiver (Doppelklick), oder im Terminal `7zz x 2024.7z`,
- **Windows:** 7-Zip,
- **iPhone/iPad:** die Dateien-App mit einer 7z-fähigen App.

Die `.eml`-Dateien öffnet jedes Mail-Programm. Jede einzelne Mail lässt sich entpacken, ohne den
Rest auszupacken.
