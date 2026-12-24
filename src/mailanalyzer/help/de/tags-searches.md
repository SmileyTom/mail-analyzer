---
title: Tags und gespeicherte Suchen
section: tidy
order: 20
keywords: [Tag, filtern, Tag-Filter, Schlagwort, Label, Farbe, gespeicherte Suche, Suche speichern, Seitenleiste, lokal]
summary: >-
  Tags sind Schlagworte nur in der App – der Server merkt davon nichts. Gespeicherte Suchen legen
  eine Suche als Eintrag in die Seitenleiste.
---

## Tags {#tags}

Tags sind deine eigenen Schlagworte, etwa „Phishing“, „Rechnung“ oder „erledigt“. Sie liegen nur
in der App und werden **nie auf den Mailserver geschrieben**.

- **Vergeben:** In der geöffneten Mail ins Feld **+ Tag** tippen und [[key:↩]] drücken.
  Vorhandene Tags werden vorgeschlagen; ein neuer Name legt einen neuen Tag an.
- **Automatisch:** Tags an einem [Kontakt oder einer Domain](contacts#tags) bekommen neue Mails von dort
  von selbst, wenn sie bestätigt sind.
- **Entfernen:** auf das × am Tag in der Mail klicken.
- **Finden:** Die Seitenleiste zeigt die Tags der [aktuellen Ansicht](#seitenleiste). Für alle Mails
  mit einem Tag öffnest du „Alle Nachrichten“ und klickst ihn dort an, oder du suchst nach
  `tag:"Name"` (siehe [Suche](search#filter)).
- **Farbe:** Klick auf den Farbpunkt vor dem Tag in der Seitenleiste. Du wählst eine Farbe, eine
  eigene Farbe oder „Automatisch“.
- **Umbenennen und löschen:** unter [Einstellungen → Darstellung → Tags](/settings?tab=display).
  Löschen entfernt den Tag von allen Mails und aus dem Adressbuch; die Mails selbst bleiben.

### Mehrere Mails auf einmal taggen {#mehrere}

Wähle Mails [aus](selection) und klicke unten in der Leiste auf **Tag …** oder drücke [[key:t]].
Ohne Auswahl gilt [[key:t]] für die geöffnete Mail.

- **Haken** heißt: alle ausgewählten Mails tragen den Tag. Ein **Strich** heißt: nur einige. Ein Klick
  auf den Strich gibt den Tag allen, ein weiterer nimmt ihn allen weg.
- **Mit der Tastatur:** die ersten Buchstaben tippen und [[key:↩]] drücken. Das vergibt den Tag mit
  diesem Namen, sonst den ersten passenden, und schließt die Auswahl. Passt keiner, entsteht ein
  neuer Tag.
- **Neuer Tag:** Namen eintippen und auf **Neuer Tag:** klicken.
- **Vertan?** **Rückgängig** in der Meldung oder [[key:z]] stellt den vorigen Stand her: Mails, die
  den Tag schon vorher hatten, behalten ihn.

Das geht auch in Postfächern, die auf „Nur lesen“ stehen, denn Tags bleiben in der App. Eine
[Unterhaltungszeile](mail-list#unterhaltungen) steht für ihre Mails in diesem Ordner; oben in der
Tag-Auswahl siehst du, um wie viele Mails es geht.

### Tags in der Seitenleiste {#seitenleiste}

Die Seitenleiste zeigt nur Tags, die im geöffneten Ordner oder in der Ansicht vorkommen, mit der Zahl
ihrer Mails dort. Ein Klick filtert die Ansicht, ein zweiter hebt den Filter auf. Unter „Alle
Nachrichten“ stehen alle Tags; bei einer Suche die Tags der Treffer.

Willst du überall alle Tags sehen, schalte unter
[Einstellungen → Darstellung → Seitenleiste](/settings?tab=display#seitenleiste) „Tags nur für die
aktuelle Ansicht zeigen“ aus. Die Zahlen gelten dann für alle Mails, und ein Klick zeigt alle Mails
mit dem Tag.

### Eine Ansicht nach Tags filtern {#filtern}

Mehrere Tags zugleich, oder Mails ohne Tag, wählst du in der Zeile über der Liste. Der Filter gilt für
den aktuellen Ordner oder eine Ansicht wie „Alle Posteingänge“:

- **Tags ▾** öffnet alle Tags mit der Zahl ihrer Mails in dieser Ansicht. Hake einen oder mehrere
  an; die Liste ändert sich sofort. **Ohne Tag** zeigt Mails, die noch keinen Tag haben.
- **Schneller:** Klick auf einen Tag in der Mail-Liste oder in der geöffneten Mail. Es gilt dann nur
  dieser Tag; ein zweiter Klick hebt den Filter auf. Am Handy geht das in der geöffneten Mail, in
  der Liste öffnet Antippen die Mail.
- **Mehrere Tags:** „eins davon“ zeigt Mails mit mindestens einem der Tags, „alle“ nur solche, die
  alle tragen.
- **Aufheben:** × an einem Tag nimmt ihn heraus, **Zurücksetzen** hebt den ganzen Filter auf.

Eine Suche wirkt zusätzlich zum Filter und beginnt dann in der gefilterten Ansicht; **Überall** ist
einen Klick entfernt. „Suche speichern“ merkt sich nur die Suche, nicht den Filter.

Öffnest du einen anderen Ordner, endet der Filter. Soll er mitgehen, stelle unter
[Einstellungen → Darstellung → Mail-Liste](/settings?tab=display) „Tag-Filter beim Ordnerwechsel“
auf „beibehalten“. Eine gespeicherte Suche in der Seitenleiste beginnt immer ohne Filter.

Bei gruppierten [Unterhaltungen](mail-list#unterhaltungen) zählen nur die passenden Mails. Auch
Archivieren, Verschieben oder Papierkorb treffen dann nur diese.

### Viele Tags {#viele-tags}

Damit die Seitenleiste übersichtlich bleibt:

- Die meistbenutzten Tags stehen oben, bei gleicher Zahl nach Name.
- Ab 11 Tags zeigt die Leiste die ersten 8; **Alle … anzeigen** klappt den Rest auf, **Weniger
  anzeigen** wieder zu. Darüber sortierst du mit **A–Z** nach Name und mit **Häufigkeit** wieder
  nach Zahl der Mails.
- Ab 12 Tags steht darüber ein Feld **Tag suchen …**: Tippen filtert die Liste (Groß- und
  Kleinschreibung und Akzente zählen nicht), [[key:↩]] öffnet den ersten Treffer, [[key:Esc]] leert
  das Feld.
- Ein Tag, den keine Mail mehr trägt, steht unter „Alle Nachrichten“ blass am Ende.
- Ein Klick auf die Überschrift **Tags** klappt die ganze Gruppe ein.

Sortierung, „alle anzeigen“ und Eingeklapptes merkt sich der Browser.

[[tip]]
Ein KI-Programm darf Tags setzen, wenn du das unter [KI & MCP](ai-mcp#mcp) erlaubst. Jede
Änderung steht dort im Protokoll.
[[/tip]]

## Gespeicherte Suchen {#gespeicherte-suchen}

Suchst du öfter dasselbe – etwa alle Mails mit `dmarc:fail` aus dem letzten Monat –, speichere
die Suche:

1. Suche eingeben und abschicken.
2. Neben dem Listentitel auf **Suche speichern** klicken.
3. Einen Namen vergeben.

Die Suche erscheint dann unter **Gespeicherte Suchen** in der Seitenleiste. Ein Klick führt sie
neu aus, das × daneben löscht den Eintrag (die Mails bleiben unberührt).

Brauchst du die Gruppe „Gespeicherte Suchen“ oder „Tags“ in der Seitenleiste nicht, blendest du
sie mit einem Rechtsklick auf die Überschrift aus ([mehr](mail-list#ausblenden)).

## Mitnehmen in eine andere Installation {#export}

Unter [Einstellungen → Export & Import](/settings?tab=transfer) lädst du Tags, gespeicherte
Suchen, Kontakte und die Darstellung als eine Datei herunter. Beim Import in einer anderen
Installation finden die Tags ihre Mails über die Message-ID wieder, sobald die Mails vom Server
geholt sind. Der Import ergänzt nur: Vorhandenes bleibt unverändert.
