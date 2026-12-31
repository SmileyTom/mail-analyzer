---
title: Mehrere Benutzer
section: running
order: 40
keywords: [Benutzer, mehrere, Familie, Rolle, Admin, Einladung, Einladungslink, zurücksetzen, deaktivieren, löschen]
summary: >-
  Mehrere Personen können eine Installation mit eigenen Postfächern nutzen. Jeder sieht nur die
  eigenen Mails – auch Admins sehen fremde Mails in der App nicht.
---

## Was getrennt ist {#getrennt}

Jede Person hat ihre eigenen Postfächer, Mails, Kontakte, Tags, gespeicherten Suchen, Entwürfe,
Darstellung, KI-Einstellungen und Zugangsschlüssel. **Auch Admins sehen fremde Mails in der App
nicht** – sie verwalten die Installation, nicht die Post der anderen. Sie kennen aber das
Backup-Passwort der Installation und das des [Vollbackups](backup#vollbackup-inhalt), das die
Daten aller Benutzer enthält, und sie können eine [Anmeldung zurücksetzen](#zuruecksetzen). Admin
sollte deshalb nur sein, wem alle vertrauen.

| | pro Person | für alle (Admins) |
|---|---|---|
| Postfächer, Mails, Tags, Suchen, Kontakte, Entwürfe | ✓ | |
| Darstellung | ✓ | |
| KI-Anbieter, MCP-Zugriff, Zugangsschlüssel | ✓ | einen Anbieter für alle freigeben, MCP für alle erlauben |
| Backup | eigenes Passwort (optional) | Zeitplan, Ordner, Passwort der Installation |
| Funktionen, Schutzstufe, Benutzer, Diagnose | | ✓ |

## Rollen {#rollen}

- **Benutzer** richten nach der Anmeldung ihre Postfächer selbst ein.
- **Admins** verwalten zusätzlich Benutzer, Funktionen, Backup und Schutzstufe.

## Jemanden einladen {#einladung}

1. Unter [Einstellungen → Sicherheit](/settings/security) Passwort und zweiten Faktor
   einrichten und eine Schutzstufe mit beidem wählen – mit mehreren Benutzern sind nur solche
   Stufen erlaubt ([Schutzstufe](app-security#schutzstufe)).
2. Unter [Einstellungen → Benutzer](/settings/users) **Benutzer hinzufügen**: Anzeigename,
   Benutzername (Kleinbuchstaben, Ziffern, Punkt, Bindestrich), Rolle und **Ansicht**, dann
   **Anlegen und Einladungslink erzeugen**. Die Ansicht ist die, mit der die Person beginnt:
   vorgegeben ist die [einfache](views), wählbar die für Experten. Umschalten kann sie jederzeit selbst.
3. Den **Einladungslink** persönlich oder über einen vertraulichen Weg weitergeben. Er wird nur
   jetzt angezeigt, gilt 7 Tage und nur einmal.
4. Die eingeladene Person öffnet den Link, legt Passwort und zweiten Faktor fest, bekommt
   Wiederherstellungscodes und fügt danach ihre Postfächer hinzu. Nach dem Passwort geht die
   Einrichtung nur in demselben Browser weiter; spätestens mit der ersten Anmeldung ist der Link
   verbraucht.

Bei der Anmeldung fragt die App dann auch nach dem Benutzernamen.

## Datenbank {#datenbank}

Mehrere Benutzer setzen PostgreSQL voraus – so sind beide Docker-Vorlagen eingerichtet. Dort weist
zusätzlich die Datenbank selbst fremde Zeilen ab, und eine Suche, die zu lange läuft, wird beendet.
Der Betrieb mit SQLite (ohne Docker, zum Entwickeln) ist für eine Person gedacht; die Seite
**Benutzer** weist dann darauf hin.

## Verwalten {#verwalten}

In der Benutzerliste stehen Rolle, Status („aktiv“, „eingeladen“, „deaktiviert“), letzte
Anmeldung, Zahl der Postfächer, Mails und Speicher. Unter **Verwalten**:

| Aktion | Wirkung |
|---|---|
| Anzeigename und Rolle speichern | gilt sofort |
| Neuen Einladungslink erzeugen | für jemanden, der seine Anmeldung noch nicht eingerichtet hat |
| Deaktivieren / Aktivieren | Sitzungen enden sofort; Mails und Einstellungen bleiben |
| Anmeldung zurücksetzen | siehe [unten](#zuruecksetzen) |
| Benutzer mit allen Daten löschen | endgültig – zur Sicherheit den Benutzernamen eintippen |

## Anmeldung zurücksetzen {#zuruecksetzen}

Hat jemand Passwort und zweiten Faktor verloren, klickst du **Anmeldung zurücksetzen**. Passwort,
Einmalcodes und Passkeys dieser Person werden gelöscht, und du bekommst einen neuen
Einladungslink. Mails und Einstellungen bleiben. Die Person sieht nach der neuen Anmeldung, wann
und von wem ihre Anmeldung zurückgesetzt wurde.

Die eigene Anmeldung des ersten Admins verwaltest du unter Einstellungen → Sicherheit, im Notfall
mit dem [Befehl auf dem Server](app-security#ausgesperrt).

[[tip]]
Eine Mail, die zwei Personen bekommen, speichert die App nur einmal und zeigt sie beiden.
[[/tip]]
