---
title: Statistik
section: analysis
order: 80
keywords: [Statistik, Auswertung, Dashboard, Ampel pro Monat, Tricks, Firmen, DMARC, DKIM, SPF, Absender-Domains, Zustelldauer, Speicher]
summary: >-
  Die Statistik fasst alle Prüfergebnisse zusammen: wie viel Betrug ankommt, welche Firmen
  vorgetäuscht werden und wie gut deine Absender geschützt sind.
---

**Statistik** oben in der Leiste öffnet die Auswertung. Sie nutzt die Ergebnisse der eigenen
Prüfung (nicht die Kopfzeilen des Anbieters); hochgeladene Mails zählen nicht mit.

## Filter {#filter}

Oben wählst du:

| Feld | Wirkung |
|---|---|
| Zeitraum | 7 Tage, 30 Tage, 90 Tage, 1 Jahr oder alles |
| Postfach | alle oder ein bestimmtes |
| Gruppierung | Absender nach Organisations-Domain (`example.com`) oder nach exakter Domain (`news.example.com`) zusammenfassen |
| mind. … Mails | Domains mit wenigen Mails ausblenden |
| Sortierung | nach Anzahl, DMARC fail, ohne DMARC oder Auffälligkeiten |

Dann **Anwenden**. Darunter stehen die Kennzahlen: Mails, Absender-Domains und die Anteile mit
DMARC pass, fail und ohne DMARC.

[[shot:stats-dashboard|Die Statistik mit „Ampel pro Monat“, „Häufigste Tricks“ und „Vorgetäuschte Firmen“]]

## Die Bereiche {#bereiche}

**Sicherheitslage**

- **Ampel pro Monat** – wie viele Mails rot, gelb, grün waren.
- **Häufigste Tricks** – welche [Auffälligkeiten](tab-indicators) wie oft vorkamen.
- **Vorgetäuschte Firmen** – Mails, deren Anzeigename eine bekannte Firma nennt, die aber nicht
  von deren Domains kommen.

**Authentifizierung**

- **DMARC, DKIM und SPF im Verlauf** – der Anteil „pass“ über die Zeit.
- **Schutzniveau der Absender** – welche [DMARC-Regel](dmarc#policy) deine Absender
  veröffentlichen; „reject“ schützt am besten. Häufige Absender ohne Schutz werden genannt.
- **DKIM-Schlüssel** – Schlüssellängen; unter 2048 Bit gilt RSA als schwach.
- **Verschlüsselung beim Transport** – bei wie vielen Mails [TLS](tls) an den Stationen erkennbar war.

**Postfächer**

- **Wann kommen Mails?** – Wochentag mal Uhrzeit.
- **Zustelldauer** – typisch und bei 9 von 10 Mails höchstens, laut den Stationen der
  [Route](tab-route).
- **Größte Absender** – mit dem Anteil an Newslettern und Verteilern; die
  [Übersicht](newsletters#uebersicht) zeigt sie einzeln, mit dem Knopf zum Abmelden.
- **Speicher** – Platz pro Postfach, unabhängig vom Zeitraum.

[[tip]]
Die Balken sind Links: Ein Klick zeigt die passenden Mails in der Mail-Liste.
[[/tip]]

## Absender-Domains im Detail {#domains}

Ganz unten folgt eine Tabelle pro Absender-Domain mit den Anteilen von DMARC, DKIM und SPF,
den Auffälligkeiten und den **fremden DKIM-Signern**: Domains, die Mails signieren, aber nicht zur
Absender-Domain gehören – typisch für Versanddienste. Darüber zeigt ein Diagramm die
DMARC-Ergebnisse pro Monat.
