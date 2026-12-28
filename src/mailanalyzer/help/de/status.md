---
title: Status und Fehler
section: running
order: 70
keywords: [Status, Synchronisation, Sync, Fehler, Anmeldung abgelehnt, erneut versuchen, Worker, Hintergrund, Backup, Diagnose, Version, Update]
summary: >-
  Die Statusseite zeigt, ob deine Postfächer abgeglichen werden, ob die Analyse hinterherkommt und
  ob das Backup läuft – und was bei Fehlern zu tun ist.
---

**Status** oben in der Leiste öffnet die Übersicht.

## Was oben steht {#ueberblick}

- Warnungen, wenn **keine Anmeldung** aktiv ist oder im **Postausgang** Mails hängen, die nicht
  gesendet werden konnten oder deren Versand unklar ist ([Postausgang](drafts-outbox#postausgang)).
- Die Zahl der **Nachrichten im Archiv**, wie viele noch auf die **Analyse** warten, und die
  Version der App.

## Postfächer {#konten}

Eine Karte pro Postfach mit Benutzername und Server, dem Zugriff („nur lesen“ oder „lesen +
aufräumen“), der Zahl der Ordner und Nachrichten und dem letzten Abgleich („Letzter Sync“).
Ist ein Postfach abgeschaltet, steht „inaktiv“ dahinter. Ging beim letzten Abgleich etwas schief,
steht der Fehler auf der Karte, mit einem Link zu den **Postfach-Einstellungen**.

## Sync-Fehler {#sync-fehler}

Ein **!** neben einem Postfach in der Seitenleiste heißt: Der letzte Abgleich ist fehlgeschlagen.
Die Meldung steht auf der Karte des Postfachs. Häufige Ursachen:

| Meldung (sinngemäß) | Was tun |
|---|---|
| Anmeldung abgelehnt | Passwort prüfen. Bei Gmail und iCloud ein [App-Passwort](mailboxes#app-passwort) verwenden. IMAP beim Anbieter freigeschaltet? Danach **Erneut versuchen**. |
| Mailserver nicht erreichbar / Zeitüberschreitung | Meist vorübergehend; die App versucht es von selbst wieder. Bleibt es, Server und Port im Postfach prüfen. |
| TLS-Verbindung fehlgeschlagen | Verschlüsselung und Port passen nicht zusammen – siehe [Postfächer](mailboxes#hinzufuegen). |

Bei „Anmeldung abgelehnt“ **pausiert** die App das Postfach, damit dein Anbieter es nicht wegen
wiederholter Fehlversuche sperrt. Erst **Erneut versuchen** auf der Statusseite startet einen neuen
Versuch.

**Nicht mehr eingerichtete Postfächer** sind Postfächer, die aus der App oder aus der
`config.yaml` entfernt wurden, die die App aber noch kennt – meist, weil sie schon Mails geholt
hatten. Sie werden nicht mehr abgeglichen;
ihre Mails bleiben im Archiv der App (Suche, „Alle Nachrichten“, Backup-Bestand), in „Alle
Posteingänge“ stehen sie nicht mehr.

**Endgültig entfernen** löscht ein solches Postfach ganz: seine Ordner und alle Mails, die nur
über dieses Postfach kamen oder gesendet wurden. Mails, die auch in einem anderen deiner Postfächer
liegen, die über ein anderes Postfach gesendet wurden oder die du hochgeladen hast, bleiben. Die Backup-Archive des Postfachs bleiben im
Backup-Ordner liegen – außer du setzt das Häkchen **Backup-Archive ebenfalls löschen**. Das
Häkchen gibt es nur, solange der Backup-Dienst läuft. Beides lässt sich nicht rückgängig machen.

## Was im Hintergrund läuft {#worker}

Ein Hintergrunddienst (der „Worker“) erledigt die eigentliche Arbeit:

- Er hält die Verbindung zu deinen Postfächern und bekommt neue Mails meist innerhalb von Sekunden.
- Er prüft jede neue Mail – die Zahl „Analyse ausstehend“ zeigt, wie viel noch wartet. Beim ersten
  Abgleich großer Postfächer kann das eine Weile dauern.
- Er sendet Mails aus dem Postausgang und führt deine Aktionen auf dem Server aus.

**Letzte Synchronisationen** listet die letzten Abgleiche mit Start, Ende, Status und den
gefundenen Änderungen.

## Backup {#backup}

Admins sehen hier Zielordner, letzten und nächsten Lauf, die letzte Prüfung, das Vollbackup und die
Knöpfe **Jetzt sichern**, **Backup prüfen**, **Originale zurückholen** und **Wiederherstellungstest**.
Der Bereich lädt sich von selbst neu und sagt, von wann sein Stand ist. Der Punkt am Status-Symbol in
der Menüleiste fasst den Zustand aller Backups zusammen. Mehr unter
[Backup](backup#wiederherstellungstest).

## Über, Diagnose und Updates {#ueber}

Unter [Einstellungen → Über](/about) stehen Version, Datenbank und Datenordner.

- **Diagnose herunterladen** erstellt eine Zip-Datei für Support-Anfragen: Versionen, Einstellungen
  und letzte Fehler – ohne Passwörter, ohne Mail-Inhalte, mit entfernten Adressen und Kontonamen.
- **Updates:** Auf Wunsch schaut die App einmal täglich nach einer neuen Version. Das ist
  standardmäßig aus, weil die App sonst von sich aus keinen Kontakt nach außen aufnimmt.

[[details:Nur bei Installationen mit config.yaml]]
Änderungen in den Einstellungen gelten sofort. Arbeitest du zusätzlich mit einer `config.yaml`,
gelten Änderungen an dieser Datei erst nach einem Neustart (`docker compose restart`). Änderungen
an der `.env` brauchen `docker compose up -d --force-recreate`.
[[/details]]
