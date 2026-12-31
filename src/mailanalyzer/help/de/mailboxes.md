---
title: Postfächer verbinden
section: running
order: 10
keywords: [Postfach, Konto, IMAP, hinzufügen, App-Passwort, nur lesen, lesen und aufräumen, senden, SMTP, Farbe, Signatur, Ordner auslassen, Verbindung testen]
summary: >-
  Postfächer fügst du unter Einstellungen → Postfächer hinzu. Du entscheidest pro Postfach, ob die
  App nur liest oder auch aufräumen und senden darf.
---

## Postfach hinzufügen {#hinzufuegen}

1. [Einstellungen → Postfächer](/settings?tab=accounts) öffnen und auf **＋ Postfach hinzufügen**
   klicken. Das geht mit jedem Anbieter, der IMAP anbietet.
2. **Anbieter** wählen. Für bekannte Anbieter füllt die App Server, Port und Verschlüsselung
   selbst aus und zeigt einen Hinweis, was dort zu beachten ist. Für alle anderen wählst du
   „Anderer Anbieter“ und trägst **IMAP-Server**, **Port** und **Verschlüsselung** ein – die Werte
   stehen in der Hilfe deines Anbieters. Kennt die App zu deiner Adresse keinen Anbieter, wählt sie
   „Anderer Anbieter“ von selbst, sobald du die Adresse eingegeben hast.
3. Unter **Anmeldung** die E-Mail-Adresse (bzw. den Benutzernamen) und das Passwort eingeben.
   Der **Anzeigename in der Seitenleiste** ist frei wählbar, etwa „Privat“.
4. **Verbindung testen** prüft die Anmeldung, bevor du speicherst. Klappt sie nicht, sagt die App, woran
   es liegt – Benutzername oder Passwort, Servername, Verschlüsselung oder Erreichbarkeit – und zeigt
   dahinter in Klammern, was der Server gemeldet hat.
5. **Speichern.** Die App beginnt sofort mit dem Abgleich; ein Neustart ist nicht nötig.

Das Passwort wird verschlüsselt in der Datenbank gespeichert.

[[shot:mailbox-form|Das Formular „Postfach hinzufügen“ mit Anbieter, Anmeldung und Zugriff]]

### IMAP freischalten und App-Passwörter {#app-passwort}

- Bei manchen Anbietern ist der IMAP-Zugriff zuerst abgeschaltet. Schalte ihn im Webmail deines
  Anbieters ein, meist unter Einstellungen → POP3/IMAP.
- Für **Gmail** und **iCloud** brauchst du ein **App-Passwort**. Du legst es dort
  an – bei Google im Google-Konto unter Sicherheit → Bestätigung in zwei Schritten →
  App-Passwörter, bei Apple unter account.apple.com – und gibst es statt des normalen Passworts
  ein. Auch andere Anbieter verlangen ein App-Passwort, sobald die Zwei-Faktor-Anmeldung an ist.

Lehnt der Server die Anmeldung ab, pausiert die App das Postfach, damit dein Anbieter es nicht
wegen vieler Fehlversuche sperrt. Nach dem Korrigieren klickst du auf der
[Statusseite](status#sync-fehler) **Erneut versuchen**.

## Zugriff: Nur lesen oder auch aufräumen {#zugriff}

| Zugriff | Was die App darf |
|---|---|
| **Nur lesen** (Voreinstellung) | Kopien holen und prüfen. Im Postfach ändert sich nichts – nicht einmal „gelesen“. Gut zum Ausprobieren und für reine Analyse. |
| **Lesen und aufräumen** | zusätzlich [archivieren, Spam, Papierkorb, verschieben und markieren](actions). Die Änderungen erscheinen auch in deinen anderen Mailprogrammen. Nötig zum Senden. |

Weitere Schalter:

- **Beim Öffnen als gelesen markieren** – wie in einem normalen Mailprogramm. Nur mit „Lesen und
  aufräumen“.
- **Papierkorb leeren erlauben** – zeigt im Papierkorb den Knopf „Papierkorb leeren …“
  ([mehr](actions#nie-loeschen)). Nur mit „Lesen und aufräumen“.
- **Aktiv (synchronisieren)** – aus: Das Postfach bleibt eingerichtet und seine Mails sichtbar,
  neue kommen aber nicht dazu.
- **Im Backup sichern** – nimmt das Postfach ins [Backup](backup) auf.
- **Ordner auslassen** – einer pro Zeile, `*` als Platzhalter (etwa `Spam*`). Ausgelassene Ordner
  holt und beobachtet die App nicht.

## Senden {#senden}

Um aus einem Postfach zu senden, schalte **Mails aus diesem Postfach senden** ein und ergänze:

- **SMTP-Server**, Port und Verschlüsselung (für bekannte Anbieter vorausgefüllt),
- **SMTP-Passwort, falls abweichend** – leer bedeutet: dasselbe wie oben,
- **Absendername** – so erscheinst du beim Empfänger,
- **Signatur** – steht automatisch unter neuen Mails.

Senden braucht „Lesen und aufräumen“ und muss außerdem unter
[Einstellungen → Funktionen](/settings?tab=features) eingeschaltet sein. Danach erscheint auf der
Karte des Postfachs der Knopf [Testmail](drafts-outbox#testmail).

## Farben {#farben}

Auf jeder Postfach-Karte wählst du unter **Farbe** eine Farbe oder „eigene Farbe“. Die Mails
dieses Postfachs bekommen dann einen farbigen Strich in der Liste – praktisch in „Alle
Posteingänge“. Unter [Darstellung → Farben](/settings?tab=display) verteilt
„Farben automatisch verteilen“ Farben auf alle Postfächer, „Alle Postfächer ohne Farbe“ nimmt sie
wieder weg.

## Reihenfolge {#reihenfolge}

Hast du mehrere Postfächer, bestimmen die Pfeile **↑** und **↓** oben auf jeder Karte ihre
Reihenfolge; **Nach Namen sortieren** über den Karten ordnet alle auf einmal. Die Reihenfolge gilt
auch für die Seitenleiste der Mailliste. Für neue Mails ist das erste Postfach, das senden kann, als
Absender vorausgewählt.

## Bearbeiten und entfernen {#bearbeiten}

**Bearbeiten** auf der Karte öffnet dasselbe Formular. **Postfach entfernen** nimmt es aus der App;
bereits geholte Mails bleiben im Archiv der App (Suche, „Alle Nachrichten“). Das Postfach steht
dann auf der Seite [Status](status) unter „Nicht mehr eingerichtete Postfächer“ und lässt sich
dort samt seinen Mails endgültig entfernen. Ein Postfach, von dem die App noch nichts hat – keine
Ordner, Mails, Entwürfe oder Backup-Archive –, verschwindet sofort ganz.

Richtest du ein entferntes Postfach später wieder ein – gleicher Server, gleicher Benutzername –,
macht die App mit dem alten weiter: Seine Mails werden nicht noch einmal geholt und stehen nicht
doppelt in der Liste; Verlauf, Farbe und Backup-Bestand bleiben. Ein Postfach, das schon
eingerichtet ist, lässt sich kein zweites Mal hinzufügen.

[[details:Postfächer aus der config.yaml]]
Postfächer können auch in einer Konfigurationsdatei stehen; ihre Karte zeigt dann „config.yaml“.
Solange ein Postfach dort steht, gilt die Datei. **In die App übernehmen** kopiert es samt
Passwort in die App; danach kannst du es aus `config.yaml` und `.env` entfernen.
[[/details]]

[[tip]]
Benutzer ohne Admin-Rechte können nur Mailserver im öffentlichen Internet auf den üblichen
Mail-Ports verbinden. Einen Server im eigenen Netz richtet ein Admin ein.
[[/tip]]
