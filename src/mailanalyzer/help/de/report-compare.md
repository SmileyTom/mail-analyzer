---
title: Bericht und Vergleich
section: analysis
order: 70
keywords: [Bericht, Report, PDF, drucken, melden, weitergeben, vergleichen, Vergleich, zwei Mails, Header-Reihenfolge]
summary: >-
  Der Bericht fasst die Analyse einer Mail zum Weitergeben zusammen – ohne ihren Inhalt. Der
  Vergleich stellt zwei Mails nebeneinander.
---

## Bericht {#bericht}

**Bericht** im Menü **⋯** (Weitere Aktionen) oben rechts in der geöffneten Mail öffnet eine Zusammenfassung in einem neuen Tab. Sie
enthält:

- die Bewertung der [Ampel](traffic-light),
- Absender und wichtige Kopfzeilen,
- die Ergebnisse der [Authentifizierung](tab-auth) mit allen DKIM-Signaturen,
- den [Weg der Mail](tab-route),
- die [Auffälligkeiten](tab-indicators), alle Links mit angezeigtem Text und Ziel,
- die Anhänge mit Prüfsumme,
- alle Kopfzeilen.

**Der Text der Mail ist nicht enthalten.** So kannst du den Bericht an deine Bank, die IT oder
eine Meldestelle weitergeben, ohne persönliche Inhalte preiszugeben.

- Im Browser über **Drucken** als PDF speichern.
- **Bericht als HTML-Datei speichern** im selben Menü lädt ihn als Datei herunter.

[[tip]]
Wer die Mail selbst prüfen soll, braucht das Original: Nutze
[Als Anhang weiterleiten](compose#antworten) oder **.eml laden** im Menü **⋯**.
[[/tip]]

## Zwei Mails vergleichen {#vergleich}

Wähle in der Liste genau zwei Mails aus und klicke in der
[Aktionsleiste](selection#vergleichen) auf **Vergleichen**. Die Seite zeigt beide nebeneinander:

| Abschnitt | Was du siehst |
|---|---|
| Authentifizierung | DKIM, SPF, DMARC, ARC und Auffälligkeiten beider Mails, jeweils eigene Prüfung und Provider |
| DKIM-Signaturen | wer mit welchem Schlüssel signiert hat |
| Header | gleich, abweichend oder nur in einer Mail – „nur Unterschiede“ ist voreingestellt |
| Header-Reihenfolge | identisch oder unterschiedlich – ein typischer Fingerabdruck des Versandsystems |
| Route | die Stationen beider Mails |
| MIME-Teile | der Aufbau |

[[shot:compare-view|Der Vergleich zweier Mails mit „nur Unterschiede“]]

So findest du schnell heraus, ob eine verdächtige Rechnung wirklich aus demselben System kommt
wie die echte vom letzten Monat: Eine Fälschung unterscheidet sich meist in Signatur, Route und
der Reihenfolge der Kopfzeilen.
