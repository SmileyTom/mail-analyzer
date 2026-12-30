---
title: Mail-Liste und Seitenleiste
section: reading
order: 10
keywords: [Liste, Seitenleiste, Postfach, Ordner, Posteingang, Unterhaltungen, Threads, Dichte, Handy, wischen, Spalten]
summary: >-
  Links die Postfächer und Ordner, in der Mitte die Mails, rechts die geöffnete Mail. So
  findest du dich zurecht – auch auf dem Handy.
---

## Die Seitenleiste {#seitenleiste}

Ganz oben stehen Sammelansichten, darunter deine Postfächer mit ihren Ordnern.

| Eintrag | Was er zeigt |
|---|---|
| Alle Posteingänge | die Posteingänge aller Postfächer zusammen |
| 👤 Kontakte | nur Mails von Absendern aus deinem [Adressbuch](contacts); oben wählst du „Posteingänge“ oder „auch archivierte“ |
| Newsletter | öffnet die [Übersicht deiner Newsletter](newsletters#uebersicht) |
| Alle Nachrichten | alles, aus allen Ordnern |
| Auf Server gelöscht | Mails, die es auf dem Server nicht mehr gibt – die App behält eine Kopie ([mehr](actions#geloescht)) |
| Hochgeladen | Mails, die du zur Prüfung [hochgeladen](upload) hast |
| Entwürfe, Postausgang | wenn Schreiben eingeschaltet ist ([mehr](drafts-outbox)) |
| Gespeicherte Suchen, Tags | siehe [Tags und gespeicherte Suchen](tags-searches) |

[[shot:mail-list-sidebar|Seitenleiste mit Sammelansichten, zwei Postfächern, gespeicherten Suchen und Tags]]

Ein Klick auf den Namen eines Postfachs klappt es auf oder zu; zugeklappt zeigt es die Zahl der
ungelesenen Mails im Posteingang. Mit [[key:⌥]]-Klick klappst du alle auf einmal. Genauso klappen
„Gespeicherte Suchen“ und „Tags“ mit einem Klick auf die Überschrift; zugeklappt steht dort, wie
viele es sind. Der Browser merkt sich, was zu ist.

Zeichen neben einem Postfach:

- 🔒 – das Postfach ist „Nur lesen“; Aktionen wie Archivieren sind dort aus.
- **!** – der letzte Abruf ist fehlgeschlagen. Details stehen auf der [Statusseite](status#sync-fehler).
- ein farbiger Punkt – die [Postfach-Farbe](mailboxes#farben), die auch die Mails dieses
  Postfachs in der Liste markiert.

Ein Rechtsklick (am Handy: lange drücken) auf einen Ordner oder Postfachnamen öffnet ein Menü
zum [Anlegen, Umbenennen und Löschen von Ordnern](actions#ordner).

### Einträge ausblenden {#ausblenden}

Was du nicht brauchst, blendest du aus: Rechtsklick (am Handy: lange drücken) auf einen Eintrag
über den Postfächern oder auf die Überschrift „Gespeicherte Suchen“ oder „Tags“ → **In der
Seitenleiste ausblenden**. Wieder einblenden – und alles auf einen Blick – unter
[Einstellungen → Darstellung → Seitenleiste](/settings?tab=display#seitenleiste).

- Die Auswahl gilt für deinen Benutzer; andere Benutzer stellen ihre eigene ein.
- Ausgeblendete Ansichten bleiben über die [Suche](search) und Links erreichbar.
- Ohne **Hochgeladen** verschwinden auch der Knopf „Mail hochladen“ und das Ablegen von Dateien
  auf dem Fenster ([mehr](upload#ziehen)).
- Postfächer lassen sich nicht ausblenden, nur einklappen.

## Die Mail-Liste {#liste}

Jede Zeile zeigt Absender, Datum, Betreff und den Anfang des Textes. Ungelesene Mails sind fett.
Kleine Zeichen helfen beim Überblick:

- die [Ampel](traffic-light) vor dem Absender (in der einfachen Ansicht),
- 👤 bei Absendern aus dem Adressbuch, rot bei einer Abweichung,
- 📎 Anhang, ⚠ kritische Auffälligkeit, „gelöscht“ für auf dem Server gelöschte Mails,
- ★ für markierte Mails – ein Klick auf den Stern markiert, ohne die Mail zu öffnen,
- deine Tags unter dem Betreff – ein Klick darauf [filtert die Ansicht](tags-searches#filtern).

Neue Mails erscheinen von selbst: Die Seite schaut alle 20 Sekunden nach und behält dabei die
geöffnete Mail, deine Auswahl und die Scroll-Position. Unten wechseln „← Neuere“ und
„Ältere →“ die Seite, bei einer Suche nach Relevanz „← Zurück“ und „Weiter →“.

Eine Mail zu öffnen markiert sie nicht als gelesen – außer du schaltest das im Postfach ein
(„Beim Öffnen als gelesen markieren“, siehe [Postfächer](mailboxes#zugriff)).

## Unterhaltungen {#unterhaltungen}

Der Knopf **Unterhaltungen** über der Liste gruppiert Antworten unter der ersten Mail eines
Verlaufs (dauerhaft auch unter [Einstellungen → Darstellung](/settings?tab=display)). Die Zahl
neben dem Absender sagt, wie viele Mails der Unterhaltung in dieser Ansicht liegen.

- Im Lesebereich listet „Unterhaltung“ alle Mails des Verlaufs – auch aus anderen Ordnern.
- Wählst du eine Unterhaltungszeile aus und archivierst sie, gilt das für **alle** ihre Mails
  in diesem Ordner – bei aktivem [Tag-Filter](tags-searches#filtern) nur für die passenden.
- Dasselbe gilt für Archivieren, Spam, Papierkorb, Verschieben, Ungelesen und Markieren in der
  geöffneten Mail, wenn sie in der Liste als Unterhaltungszeile steht. Öffnest du eine andere Mail
  des Verlaufs über „Unterhaltung“, wirken die Knöpfe nur auf diese.

## Dichte und Spalten {#dichte}

„kompakt“ unter Darstellung → Dichte zeigt mehr Zeilen auf einmal, „Mails pro Seite“ legt fest,
wie viele Mails eine Seite hat. Die Spalten ziehst du am Trennstrich breiter oder schmaler;
Doppelklick setzt zurück. Siehe auch [Darstellung](appearance#layout).

## Auf dem Handy {#handy}

Auf schmalen Bildschirmen zeigt die App eine Spalte auf einmal:

- **☰** oben links öffnet die Postfächer – oder vom linken Rand nach rechts wischen. Nach links
  wischen schließt sie wieder.
- Eine Mail antippen öffnet sie. **‹ Zurück** oder nach rechts wischen führt zurück zur Liste.
- **Lange auf eine Mail drücken** startet die [Auswahl](selection#handy).
- **Lange auf einen Ordner drücken** öffnet das Ordnermenü.
- Die Menüpunkte oben (Adressbuch, Statistik, Einstellungen …) liegen hinter **⋯**.
- **Schreiben und Antworten** öffnen sich im selben Tab. Nach dem Senden bist du wieder in der Liste.

Auf mittelbreiten Bildschirmen – ein Tablet hochkant, ein Fenster mit starkem Zoom – zeigt die App zwei
Spalten, Liste und Mail. Die Postfächer öffnest du auch dort mit **☰**.
