---
title: Mails hochladen und prüfen
section: reading
order: 30
keywords: [hochladen, Upload, eml, mbox, zip, Quelltext, einfügen, ziehen, Drag and Drop, Hochgeladen, msg, Outlook]
summary: >-
  Eine verdächtige Mail kannst du auch ohne verbundenes Postfach prüfen: Datei ins Fenster
  ziehen oder den Quelltext einfügen. Hochgeladene Mails liegen getrennt unter „Hochgeladen“.
---

## Datei ins Fenster ziehen {#ziehen}

Zieh eine oder mehrere Dateien irgendwo ins Fenster der Mail-Ansicht. Die App nimmt

- `.eml` – eine einzelne Mail,
- `.mbox` – viele Mails in einer Datei,
- `.zip` – mit `.eml`- oder `.mbox`-Dateien darin.

Statt zu ziehen geht auch **Mail hochladen** oben in der Leiste.

Brauchst du das Hochladen nicht, blende **Hochgeladen** in der
[Seitenleiste](mail-list#ausblenden) aus: Dann verschwinden auch der Knopf und das Ablegen per
Ziehen. Bereits hochgeladene Mails bleiben erhalten. Ohne verbundenes Postfach ist „Hochgeladen“
die Hauptansicht und lässt sich nicht ausblenden.

[[shot:upload-dropstart|Die Ablagefläche unter „Hochgeladen“ mit „Mail hierher ziehen“ und „Quelltext einfügen“]]

Outlook-Dateien im Format `.msg` gehen nicht – speichere die Mail als `.eml`.

## Wie du eine Mail als Datei bekommst {#datei}

| Programm | So geht’s |
|---|---|
| Apple Mail | Mail aus der Liste direkt ins Fenster ziehen – oder Ablage → Sichern unter … → „Rohdaten der E-Mail“ |
| Thunderbird | Mail ins Fenster ziehen – oder Datei → Speichern als → Datei |
| Outlook (neu) und im Web | Mail öffnen → „…“ → Speichern unter bzw. Herunterladen |
| Outlook (klassisch) | Mail als Anlage an dich selbst weiterleiten und die Anlage speichern – oder Datei → Eigenschaften → „Internetkopfzeilen“ kopieren und einfügen (nur Header) |
| Gmail | Mail öffnen → ⋮ → „Original anzeigen“ → „Original herunterladen“ |
| Webmail deines Anbieters | in der Mail „Quelltext“ bzw. „Nachrichtenquelle anzeigen“, alles kopieren und einfügen |

## Quelltext einfügen {#einfuegen}

Hast du den Quelltext kopiert, drück einfach [[key:⌘]] + [[key:V]] (Windows/Linux:
[[key:Strg]] + [[key:V]]) irgendwo in der Mail-Ansicht – nicht in einem Eingabefeld. Oder öffne
unter „Hochgeladen“ das Feld **Quelltext einfügen** und klicke **Analysieren**.

[[warn]]
Beim Kopieren gehen manchmal Zeilenumbrüche oder Leerzeichen verloren. Dann schlägt die
[DKIM](dkim)-Prüfung fehl, obwohl die Mail echt ist. Für ein sicheres Ergebnis die Mail als
Datei speichern.
[[/warn]]

## Weitergeleitete Verdachtsmail {#weitergeleitet}

Hat dir jemand eine verdächtige Mail **als Anhang** weitergeleitet, lade die Weiterleitung hoch.
Die App zeigt dann „Angehängte Mail analysieren“ und prüft die angehängte Mail byte-genau – ihre
Signaturen bleiben prüfbar. Bei einer normal (im Text) weitergeleiteten Mail geht das nicht:
Dort fehlen die Original-Kopfzeilen.

## Unter „Hochgeladen“ {#hochgeladen}

- Hochgeladene Mails stehen in der Seitenleiste unter **Hochgeladen**, getrennt von deinen
  Postfächern. Mit `is:upload` findest du sie in der [Suche](search).
- Sie kommen nicht ins Backup und werden – je nach Einstellung – nach einigen Tagen automatisch
  gelöscht. Das stellt ein Admin unter [Einstellungen → Funktionen](/settings?tab=features)
  ein; dort lassen sich auch alle hochgeladenen Mails auf einmal löschen.
- Eine hochgeladene Mail hat keinen Bericht deines Anbieters. Die Prüfung beruht deshalb ganz
  auf der [eigenen Nachprüfung](analysis-overview#provider-vs-eigene), und die Ampel ist bei
  alten Mails strenger.
- Lädst du nur die Kopfzeilen hoch, kann DKIM nicht geprüft werden (DKIM prüft auch den Text).
  SPF allein bestätigt den Absender hier nicht: Welcher Server die Mail eingeliefert hat, steht
  in einer Received-Zeile, die auch vom Absender stammen kann. Bei hochgeladenen Mails bestätigt
  deshalb nur ein gültiges Siegel (DKIM) den Absender.

Die Mails bleiben auf deinem Rechner. Für die Prüfung fragt die App öffentliche DNS-Einträge ab;
der Betreiber der Absender-Domain kann sehen, dass seine Einträge abgefragt wurden. Abrufe übers
Web (MTA-STS-Regel, Markenlogo, Schlüssel aus dem Web Key Directory) macht die App für Absender,
die sie nur aus hochgeladenen Mails kennt, nicht.
