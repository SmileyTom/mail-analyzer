---
title: Aufräumen – archivieren, Spam, Papierkorb
section: tidy
order: 10
keywords: [archivieren, Spam, Papierkorb, verschieben, gelesen, ungelesen, markieren, Stern, rückgängig, löschen, Ordner, UID, Server, Gmail]
summary: >-
  Mails archivieren, als Spam markieren, in den Papierkorb legen, verschieben und markieren –
  direkt auf dem Server, mit „Rückgängig“. Endgültig gelöscht wird nur, wenn du
  den Papierkorb leerst.
---

Aufräumen geht nur in Postfächern mit dem Zugriff **„Lesen und aufräumen“**
([Postfächer](mailboxes#zugriff)). Bei „Nur lesen“ sind die Knöpfe in der Mail ausgegraut; fährst du
darüber, steht dort „Postfach nur lesend“.

## Die Aktionen {#aktionen}

Du findest sie als Knöpfe in der Leiste oben in der geöffneten Mail, in der
[Aktionsleiste](selection#aktionsleiste) für mehrere Mails und als Tasten. Die Leiste oben steht
bei jeder Mail an derselben Stelle – auch wenn die Bewertung mal länger ist – und bleibt beim
Scrollen sichtbar. Ist das Fenster schmal, zeigen die Knöpfe nur ihr Symbol; den Namen siehst du,
wenn du darüberfährst. In der [einfachen Ansicht](views) am Handy stehen dort nur **Archivieren** und
**Papierkorb**, groß und mit Namen; Antworten, Weiterleiten, Verschieben, Markieren, „Als Spam
markieren“ und alles Weitere liegen im Menü **⋯** daneben.

| Knopf | Taste | Wirkung |
|---|---|---|
| Archivieren | [[key:e]] | in den Archiv-Ordner |
| Spam | [[key:!]] | in den Spam-Ordner |
| Papierkorb | [[key:#]] oder [[key:Entf]] / [[key:⌫]] | in den Papierkorb-Ordner |
| Verschieben … | [[key:v]] | in einen Ordner deiner Wahl; tippen filtert die Ordnerliste |
| Gelesen / Ungelesen | [[key:u]] | Gelesen-Status umschalten |
| ☆ Markieren / ★ Markiert | [[key:s]] | Markierung (Stern) umschalten |

Den Stern kannst du auch direkt in der Liste anklicken.

[[shot:actions-toolbar|Die Knöpfe in der geöffneten Mail und unten die Meldung mit „Rückgängig“]]

## Was auf dem Server passiert {#server}

Alle Aktionen ändern das Postfach auf dem Server. Dein Mail-Programm, das Webmail deines
Anbieters und dein Handy sehen die Änderung also sofort. Die App merkt sich jede Aktion in ihrem
Protokoll und im [Verlauf](tab-structure#verlauf) der Mail.

Die Zielordner für Archiv, Spam und Papierkorb erkennt die App selbst: an der Kennzeichnung des
Servers oder an üblichen Namen wie „Archiv“ oder „Archive“. Fehlt ein Ordner, fragt sie, ob sie
ihn anlegen soll – oder du wählst mit „Vorhandenen Ordner wählen …“ einen bestehenden. Danach
wird die Aktion ausgeführt.

[[details:Gmail]]
Bei Gmail heißt Archivieren: Die Mail verliert das Label „Posteingang“ und bleibt in „Alle
Nachrichten“. Genau das macht die App auch.
[[/details]]

## Rückgängig {#rueckgaengig}

Nach jeder Aktion erscheint unten eine kurze Meldung mit **Rückgängig**. Alternativ drückst du
[[key:z]] – das macht die letzte Aktion rückgängig, auch wenn die Meldung schon weg ist.

## Sicherheitsprüfung vor jeder Aktion {#uid-pruefung}

Bevor die App eine Mail auf dem Server anfasst, prüft sie, ob unter der gespeicherten Nummer
(der „UID“) noch genau diese Mail liegt – mit allen Kopfzeilen, Byte für Byte. Hat ein anderes
Gerät die Mail inzwischen verschoben, bricht die App ab, statt versehentlich eine andere Mail zu
treffen. Du siehst dann „fehlgeschlagen“ mit einem Grund; nach dem nächsten Abgleich klappt es
wieder.

## Papierkorb leeren {#nie-loeschen}

„Papierkorb“ verschiebt eine Mail nur in den Papierkorb-Ordner. Endgültig vom Mailserver löscht die
App ausschließlich mit **Papierkorb leeren …**: Der Knopf steht über der Liste, wenn du den
Papierkorb eines Postfachs öffnest, und im Menü per Rechtsklick auf den Ordner (am Handy: lange
drücken). Die Rückfrage nennt Postfach und Anzahl.

[[warn]]
Auf dem Mailserver lässt sich das nicht rückgängig machen; die Mails verschwinden auch aus anderen
Mail-Programmen. In der App bleiben Kopien unter [Auf Server gelöscht](#geloescht).
[[/warn]]

- **Dauert es länger,** läuft es im Hintergrund weiter; du kannst die Seite verlassen.
- **Liegen bleibt,** was nach dem Öffnen der Rückfrage dazukam, was auf dem Server nicht genau der
  Kopie in der App entspricht und was die App nicht vollständig gespeichert hat (Mails über 200 MB,
  wenn nichts anderes eingestellt ist). Unterordner des Papierkorbs bleiben unberührt.
- **Abschalten** kannst du den Knopf je Postfach: Einstellungen → Postfächer → Bearbeiten →
  „Papierkorb leeren erlauben“.

Viele Anbieter leeren den Papierkorb zusätzlich von selbst, unabhängig von der App.

## „Auf Server gelöscht“ {#geloescht}

Verschwindet eine Mail auf dem Server – weil du sie anderswo gelöscht oder den Papierkorb
geleert hast –, bleibt ihre Kopie in der App. Du findest sie unter **Auf Server gelöscht** in der
Seitenleiste und mit `is:deleted` in der [Suche](search). In der Mail steht dann „Auf dem Server
gelöscht am … – nur noch im Archiv“.

### Wiederherstellen {#wiederherstellen}

**Wiederherstellen …** legt die gespeicherte Kopie wieder auf den Mailserver, mit ihrem alten Datum
und als gelesen. Den Knopf findest du in der geöffneten Mail beim Hinweis „Auf dem Server gelöscht“;
unter **Auf Server gelöscht** kannst du auch mehrere Mails auswählen und zusammen wiederherstellen.

- **Ordner:** Vorgeschlagen ist der, in dem die Mail vor Papierkorb oder Spam lag, sonst der
  Posteingang. In der Rückfrage kannst du einen anderen wählen.
- **Keine Doppelten:** Die App sieht vorher nach, ob die Mail noch im Zielordner, im zuletzt
  bekannten Ordner oder im Papierkorb liegt. Aus dem Papierkorb verschiebt sie sie nur zurück.
- **Es geht nicht,** wenn das Postfach „Nur lesen“ hat, ausgeschaltet oder nicht mehr eingerichtet
  ist, oder wenn die App nur die Kopfzeilen gespeichert hat. Die Mail nennt dann den Grund.

Liegt eine Mail noch im Papierkorb, brauchst du das nicht: Verschiebe sie dort einfach zurück.

[[details:Wie die App Verschieben und Löschen erkennt]]
Fehlt eine Mail in einem Ordner, wartet die App eine Weile (Standard 15 Minuten). Taucht derselbe
Inhalt in einem anderen Ordner auf, gilt die Mail als verschoben, sonst als aus dem Ordner
entfernt bzw. auf dem Server gelöscht. Ordner, die das Postfach auslässt („Ordner auslassen“),
beobachtet die App nicht – eine Mail, die dorthin wandert, sieht deshalb wie gelöscht aus.
[[/details]]

## Ordner verwalten {#ordner}

Rechtsklick (am Handy: lange drücken) auf einen Ordner oder den Namen eines Postfachs:

| Menüpunkt | Wirkung |
|---|---|
| Neuer Ordner … / Neuer Unterordner … | legt den Ordner auf dem Server an |
| Umbenennen … | benennt ihn um, Unterordner wandern mit |
| Löschen … | löscht den Ordner auf dem Server |

Systemordner wie Posteingang oder Papierkorb lassen sich nicht umbenennen oder löschen.

[[warn]]
Einen Ordner zu löschen lässt sich nicht rückgängig machen. Liegen noch Mails darin, fragt die
App nach und verschiebt sie zuerst in den Papierkorb. Bei Gmail kannst du stattdessen nur das
Label entfernen – die Mails bleiben in „Alle Nachrichten“.
[[/warn]]
