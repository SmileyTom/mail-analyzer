---
title: Reiter Struktur, Rohdaten und Verlauf
section: analysis
order: 60
keywords: [Struktur, MIME, Teile, Anhang, Rohdaten, Quelltext, eml, Verlauf, Ereignisse, Fundorte, UID, SHA-256]
summary: >-
  Wie die Mail aufgebaut ist, ihr vollständiger Quelltext und alles, was die App über ihren Weg
  durch deine Ordner weiß.
---

## Struktur {#struktur}

Eine Mail besteht oft aus mehreren Teilen: einer Textfassung, einer HTML-Fassung, eingebetteten
Bildern und Anhängen. Der Reiter **Struktur** zeigt diesen Aufbau als Baum. Zu jedem Teil stehen
Typ, Dateiname, Zeichensatz und Größe; einzelne Teile lassen sich mit „laden“ herunterladen.

Das hilft, wenn etwas nicht zusammenpasst – etwa ein Anhang, dessen Typ nicht zur Endung passt,
oder eine HTML-Fassung, die etwas ganz anderes zeigt als die Textfassung.

[[warn]]
Heruntergeladene Teile sind die Originaldaten. Öffne keine Anhänge aus verdächtigen Mails.
[[/warn]]

## Rohdaten {#rohdaten}

Der vollständige Quelltext der Mail, genau so, wie er vom Server kam. Sehr große Mails werden
auf 2 MB gekürzt angezeigt; „vollständig anzeigen“ öffnet den ganzen Text. Mit **.eml laden** im Menü
**⋯** oben in der Mail speicherst du die Originaldatei – byte-genau, sodass auch andere die Signaturen
prüfen können.

## Verlauf {#verlauf}

Der Reiter **Verlauf** erzählt die Geschichte der Mail in der App:

- **Ereignisse** – wann die App die Mail entdeckt hat, wann sie verschoben, aus einem Ordner
  entfernt, auf dem Server gelöscht oder wiederhergestellt wurde, und welche
  [Aktionen](actions) du ausgeführt hast.
- **Fundorte** – in welchen Postfächern und Ordnern die Mail liegt oder lag, mit UID,
  Markierungen, erstem Auftauchen und Status („vorhanden“, „fehlt seit …“, „entfernt …“).
- Ganz unten die **SHA-256**-Prüfsumme der Originaldatei. Über sie erkennt die App dieselbe Mail
  in verschiedenen Ordnern wieder.
