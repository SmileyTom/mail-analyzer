---
title: Suchen
section: search
order: 10
keywords: [Suche, suchen, Filter, Freitext, from, to, subject, dkim, spf, dmarc, risk, tag, account, after, before, verneinen, Relevanz, sortieren]
summary: >-
  Freitext findet Wörter in Betreff, Absender, Empfängern und Text. Mit Filtern wie
  dmarc:fail oder has:attachment suchst du gezielt nach Prüfergebnissen und Eigenschaften.
---

Das Suchfeld steht oben in der Mail-Ansicht; [[key:/]] springt hinein. Die Suche durchsucht
**alle** Mails: alle Postfächer, alle Ordner, auch hochgeladene und auf dem Server gelöschte. Nur
mit aktivem [Tag-Filter](tags-searches#filtern) beginnt sie in der gefilterten Ansicht.

Die App lädt dabei nur die Liste neu; eine geöffnete Mail bleibt offen, und die Zurück-Taste des
Browsers führt zur vorigen Suche.

## Vorschläge {#vorschlaege}

Beim Tippen schlägt die App Kontakte, Absender, [Tags](tags-searches) und Filter vor. [[key:↓]] und
[[key:↑]] wählen aus, [[key:Enter]] übernimmt. Ohne Auswahl sucht Enter nach dem, was im Feld steht.

Im leeren Feld stehen deine letzten Suchen. Sie bleiben nur in diesem Browser; die Liste wird nicht an die
App übertragen. **Letzte Suchen löschen** entfernt sie, **Nicht mehr merken** schaltet das ab.

## Filtern ohne Tippen {#filterfenster}

Der Knopf neben dem Suchfeld öffnet ein Fenster mit Absender, Empfänger, Betreff, Zeitraum, Postfach,
Tag und Häkchen für Anhang, ungelesen und markiert. In der Expertenansicht kommen Auffälligkeiten, DKIM,
SPF und DMARC dazu. **Anwenden** schreibt die passenden Filter ins Suchfeld.

Aktive Filter stehen als Schildchen über der Liste; ein Klick auf **×** nimmt einen heraus. Findet eine
Suche nichts, zeigt die App, welche Lockerung wie viele Mails bringt.

## Freitext {#freitext}

Tippe einfach Wörter ein. Gefunden wird, was in Betreff, Absendername, Absenderadresse,
Empfängern, Namen von Anhängen oder im Text vorkommt; mehrere Wörter müssen alle vorkommen. Die Suchbegriffe werden
in der Liste hervorgehoben, und bei Treffern im Text erscheint die passende Textstelle.

| Eingabe | Findet |
|---|---|
| `rechn` | Wörter, die so beginnen: „Rechnung“, „Rechnungen“ (ab drei Zeichen, kürzere nur als ganzes Wort) |
| `"rechnung"` | genau dieses Wort |
| `"ihre rechnung"` | genau diese Wörter hintereinander |
| `rechnung -mahnung` | ohne Wörter, die mit „mahnung“ beginnen; auch mit Wortgruppe: `-"ihre rechnung"` |
| `rechnung OR mahnung` | eins von beiden (`OR` groß geschrieben, nur zwischen Suchwörtern) |
| `müller` | auch „Mueller“ und umgekehrt; ebenso `cafe` und „Café“, `strasse` und „Straße“ |
| `example.com` | die Domain im Text und Mails, die von dort oder einer Subdomain kommen oder dorthin gingen |

[[tip]]
In Betreff und Absender findet ein Wort ab vier Buchstaben auch längere, die es enthalten:
`rechnung` findet „Jahresabrechnung“. Im Text der Mail zählt nur der Wortanfang. Soll es genau
das Wort sein, setze es in Anführungszeichen.
[[/tip]]

## Filter {#filter}

Filter haben die Form `schlüssel:wert`. Werte mit Leerzeichen setzt du in Anführungszeichen:
`subject:"Ihre Rechnung"`. Groß- und Kleinschreibung spielt keine Rolle.

| Filter | Findet |
|---|---|
| `from:example.com` | Absender – Adresse oder Name enthält den Wert |
| `to:ich@example.org` | Empfänger enthält den Wert |
| `subject:rechnung` | Betreff enthält den Wert |
| `dkim:fail` · `spf:softfail` · `dmarc:none` · `arc:pass` | Ergebnis der eigenen Prüfung. Werte: `pass`, `fail`, `softfail`, `neutral`, `none`, `temperror`, `permerror` |
| `d:example.org` | mit [DKIM](dkim) signiert von genau dieser Domain |
| `risk:high` · `risk:warn` · `risk:ok` | Stufe der [Auffälligkeiten](tab-indicators): kritisch, Hinweis, unauffällig |
| `is:suspicious` | dasselbe wie `risk:high` |
| `has:attachment` | mit Anhang |
| `filename:rechnung` | Name eines Anhangs enthält den Wert |
| `is:unread` · `is:read` | ungelesen bzw. gelesen – ungelesen nur, solange die Mail in einem Ordner liegt |
| `is:flagged` | markiert (Stern) |
| `is:deleted` | auf dem Server gelöscht |
| `is:upload` | von dir hochgeladen |
| `is:unanalyzed` | noch nicht geprüft |
| `tag:phishing` | mit diesem [Tag](tags-searches) (ganzer Name) |
| `is:contact` | Absender steht im [Adressbuch](contacts) |
| `contact:"Anna Berg"` | Mails eines Kontakts – Name oder Adresse enthält den Wert |
| `list:news.example.org` | ein [Newsletter](newsletters#uebersicht) oder Verteiler, nach seiner Kennung (`List-Id`) oder, wenn sie fehlt, nach der Absenderadresse |
| `contact:mismatch` · `contact:changed` · `contact:ok` | Kontakt anders bestätigt als sonst · anders signiert · wie gewohnt ([mehr](contacts#bewertung)) |
| `account:anna-example-org` | aus diesem Postfach – die Kennung steht in der Adresszeile, wenn du das Postfach unter [Postfächer](mailboxes#bearbeiten) bearbeitest |
| `after:2025-01-01` | Datum am oder nach diesem Tag |
| `before:2025-02-01` | Datum vor diesem Tag |

Ein vorangestelltes `-` verneint einen Filter: `-from:newsletter` schließt alles aus, dessen
Absender „newsletter“ enthält.

Einige Werte gehen auch auf Deutsch: `has:anhang`, `is:ungelesen`, `is:gelesen`, `is:markiert`,
`is:gelöscht`, `is:kontakt`, `is:verdächtig`, `contact:abweichend`. Sechs Filter haben auch deutsche
Namen: `von:`, `an:`, `betreff:`, `datei:`, `nach:` (Datum ab) und `vor:`. Ein Datum darf auch `01.02.2025` heißen.

Ein unbekannter Wert (etwa `is:irgendwas`) oder ein ungültiges Datum erscheint als Hinweis über
der Liste. Bei einem Tippfehler im Namen wie `form:anna` schlägt die App den passenden Filter vor.

## Kombinieren {#kombinieren}

Alles, was du eingibst, muss zutreffen. Eine Suche nimmt höchstens 20 Wörter und Wortgruppen;
Filter zählen nicht dazu. Ein paar Beispiele:

| Suche | Findet |
|---|---|
| `dmarc:fail -from:newsletter` | nicht bestätigte Absender, ohne Newsletter |
| `risk:high has:attachment after:2025-01-01` | kritische Mails mit Anhang seit Jahresbeginn 2025 |
| `is:contact contact:mismatch` | Mails, die sich als dein Kontakt ausgeben, aber anders bestätigt sind |
| `dkim:pass -d:example.com from:example.com` | signiert, aber nicht von der Absender-Domain selbst |
| `tag:phishing is:upload` | hochgeladene Mails, die du als Phishing markiert hast |

## Wo gesucht wird {#bereich}

Standardmäßig sucht die App **überall**. Bist du in einem Ordner oder einer Sammelansicht, steht
über der Liste **Überall ▾** – dort wählst du stattdessen nur den aktuellen Ordner.

[[shot:search-scope|Suchergebnis mit Trefferzahl und aktivem Filter]]

## Sortierung {#sortierung}

Mit Freitext sortiert die App nach **Relevanz**: Treffer im Betreff zählen am meisten, dann
Absender, dann Empfänger, zuletzt der Text. Ganze Wörter stehen vor Wortanfängen, neuere Mails
leicht vor älteren. Über **Relevanz ▾** schaltest du auf **Datum** um.
Ohne Freitext ist die Liste immer nach Datum sortiert.

## Suche speichern {#speichern}

Eine Suche, die du öfter brauchst, legst du mit **Suche speichern** neben dem Listentitel in die
Seitenleiste. Siehe [Gespeicherte Suchen](tags-searches#gespeicherte-suchen).

[[details:Für Fachleute]]
- `after:` und `before:` beziehen sich auf den `Date:`-Header der Mail.
- `d:` vergleicht mit allen Domains, die eine DKIM-Signatur der Mail tragen (`d=`), unabhängig
  vom Ergebnis.
- Die Ergebnisfilter (`dkim:`, `spf:` …) beziehen sich auf die eigene Nachprüfung, nicht auf die
  Kopfzeilen des Anbieters.
[[/details]]
