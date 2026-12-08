---
title: Tags und gespeicherte Suchen
section: tidy
order: 20
keywords: [Tag, Schlagwort, Label, Farbe, gespeicherte Suche, Suche speichern, Seitenleiste, lokal]
summary: >-
  Tags sind Schlagworte nur in der App – der Server merkt davon nichts. Gespeicherte Suchen legen
  eine Suche als Eintrag in die Seitenleiste.
---

## Tags {#tags}

Tags sind deine eigenen Schlagworte, etwa „Phishing“, „Rechnung“ oder „erledigt“. Sie liegen nur
in der App und werden **nie auf den Mailserver geschrieben**.

- **Vergeben:** In der geöffneten Mail ins Feld **+ Tag** tippen und [[key:↩]] drücken.
  Vorhandene Tags werden vorgeschlagen; ein neuer Name legt einen neuen Tag an.
- **Entfernen:** auf das × am Tag in der Mail klicken.
- **Finden:** Tags stehen mit der Zahl ihrer Mails in der Seitenleiste. Ein Klick zeigt alle Mails
  mit diesem Tag – das ist die Suche `tag:"Name"` (siehe [Suche](search#filter)).
- **Farbe:** Klick auf den Farbpunkt vor dem Tag in der Seitenleiste. Du wählst eine Farbe, eine
  eigene Farbe oder „Automatisch“.
- **Umbenennen und löschen:** unter [Einstellungen → Darstellung → Tags](/settings?tab=display).
  Löschen entfernt den Tag von allen Mails; die Mails selbst bleiben.

### Viele Tags {#viele-tags}

Damit die Seitenleiste übersichtlich bleibt:

- Die meistbenutzten Tags stehen oben, bei gleicher Zahl nach Name.
- Ab 11 Tags zeigt die Leiste die ersten 8; **Alle … anzeigen** klappt den Rest auf, **Weniger
  anzeigen** wieder zu. Darüber sortierst du mit **A–Z** nach Name und mit **Häufigkeit** wieder
  nach Zahl der Mails.
- Ab 12 Tags steht darüber ein Feld **Tag suchen …**: Tippen filtert die Liste (Groß- und
  Kleinschreibung und Akzente zählen nicht), [[key:↩]] öffnet den ersten Treffer, [[key:Esc]] leert
  das Feld.
- Ein Tag, den keine Mail mehr trägt, steht blass am Ende.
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
