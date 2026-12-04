---
title: Reiter Route
section: analysis
order: 40
keywords: [Route, Received, Hop, Server, Weg, TLS, Verzögerung, Einlieferung, Trust-Boundary, rDNS, HELO]
summary: >-
  Über welche Server die Mail lief, wie lange sie unterwegs war und ob sie verschlüsselt
  übertragen wurde – mit Hinweisen auf Ungereimtheiten.
---

Jeder Server, den eine Mail passiert, schreibt eine `Received`-Zeile in sie hinein. Der Reiter
**Route** setzt diese Zeilen in zeitlicher Reihenfolge zusammen – oben der erste Server, unten
dein Anbieter. Was dabei passiert, erklärt [Der Weg einer Mail](mail-route).

[[shot:tab-route|Der Reiter Route mit fünf Stationen, eine als „Einlieferung beim Provider“ markiert]]

## Die Tabelle {#tabelle}

| Spalte | Inhalt |
|---|---|
| # | Reihenfolge |
| Zeit | wann die Station die Mail angenommen hat |
| + | Sekunden seit der vorigen Station |
| Von | Name, den der einliefernde Server nannte (HELO), sein Name laut DNS (rDNS) und seine IP; „(intern)“ bei privaten Adressen |
| An | der annehmende Server; „Provider“ markiert Server deines Anbieters |
| Protokoll / TLS | Übertragungsart und [Verschlüsselung](tls) |

Darüber steht eine Zusammenfassung: Zahl der Stationen, Gesamtdauer und wie viele öffentliche
Stationen ohne erkennbare Verschlüsselung waren.

## Einlieferung beim Provider {#einlieferung}

Die wichtigste Zeile ist die, an der die Mail bei deinem Anbieter ankam. Sie ist markiert:

- **Einlieferung beim Provider** – der Server, der die Mail an deinen Anbieter übergeben hat,
- **Absender laut Trust-Boundary** – derselbe Server, wenn die App ihn über die bekannten
  Server-Namen deines Anbieters bestimmt hat; seine IP nutzt die [SPF-Prüfung](tab-auth#spf).

Alles oberhalb dieser Zeile hat der Absender oder ein Zwischenserver geschrieben – das lässt
sich fälschen. Alles darunter stammt von deinem Anbieter.

## Auffälligkeiten der Route {#auffaelligkeiten}

Über der Tabelle stehen Hinweise, wenn etwas nicht stimmt, zum Beispiel:

- ein Zeitstempel liegt vor dem der vorigen Station (Uhr falsch oder Zeile eingefügt),
- lange Verzögerungen (Warteschlange, Greylisting, neuer Zustellversuch),
- auffällig viele Stationen,
- das Datum in der Mail liegt deutlich nach dem ersten Empfang – oder lange davor,
- bei der Einlieferung: kein Reverse-DNS, ein unvollständiger Servername, ein Servername, der
  sich als Server deines Anbieters ausgibt, oder keine Verschlüsselung.

Einzelne Hinweise sind oft harmlos. Kommen sie mit einem nicht bestätigten Absender zusammen,
lohnt ein genauer Blick.

## Zeitleiste {#zeitleiste}

Unter der Tabelle zeigt ein Balken, wo die Zustellzeit verloren ging: beim Absender, auf dem Weg
zum Provider, beim Provider und bis ins Postfach. Erkennbare Ursachen stehen darunter, etwa
**Greylisting** (der empfangende Server weist den ersten Versuch bewusst ab, der zweite kommt
nach 4–30 Minuten), eine Warteschlange beim Absender oder eine späte Einlieferung. Die Zeiten
stammen aus den Stempeln der Server; Angaben vor der [Trust-Boundary](mail-route#wie) sind
unbelegt.

**Rohe Received-Header** zeigt die Originalzeilen zum Aufklappen.

[[tip]]
Weitergeleitete Mails haben mehr Stationen, und die Prüfungen der Weiterleitung stehen in der
[ARC](arc)-Kette. Siehe [ARC im Reiter Authentifizierung](tab-auth#arc).
[[/tip]]
