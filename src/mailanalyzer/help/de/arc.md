---
title: ARC – Siegel für Weiterleitungen
section: knowledge
order: 60
keywords: [ARC, Weiterleitung, Mailingliste, Verteiler, Kette, Siegel, Forwarding, cv]
summary: >-
  Weiterleitungen und Mailinglisten verändern Mails, dann bricht das DKIM-Siegel. Mit ARC
  bestätigt jede Zwischenstation, was sie beim Empfang geprüft hat.
---

## In einem Satz {#kurz}

ARC ist eine Kette von Bestätigungen: Jede Zwischenstation notiert und versiegelt, wie die Mail
bei ihr ankam.

## Wie im Alltag {#alltag}

Ein Brief geht über die Poststelle einer Firma. Die öffnet ihn, stempelt einen Eingangsvermerk
darauf und schickt ihn an die richtige Abteilung weiter. Das Originalsiegel ist jetzt gebrochen.
Aber die Poststelle hat notiert: „Kam bei uns versiegelt an“ – und diesen Vermerk selbst
gesiegelt.

## So funktioniert es {#wie}

[[diagram:arc]]

Mailinglisten, Weiterleitungen und Sicherheits-Filter verändern Mails oft: Sie hängen eine
Fußzeile an, ändern den Betreff oder schreiben Links um. Danach passt das [DKIM](dkim)-Siegel
nicht mehr, und auch [SPF](spf) scheitert, weil ein anderer Server abschickt.

Mit ARC hält jede Zwischenstation fest:

1. was die Prüfungen bei ihr ergeben haben,
2. wie die Mail zu diesem Zeitpunkt aussah,
3. und sie versiegelt beides mit ihrem eigenen Schlüssel.

So entsteht eine nummerierte Kette. Der Empfänger kann prüfen, ob die Kette unversehrt ist.

Aber: ARC sagt nur, was die Zwischenstation behauptet. Wert hat das nur, wenn man der Station
vertraut.

## Was du in der App siehst {#ergebnis}

Im Reiter **Authentifizierung** steht ARC im Vergleich neben dem Ergebnis deines Providers.
Trägt die Mail eine ARC-Kette, zeigt ein eigener Abschnitt jedes Glied der Kette.

- [[pill:pass]] – die Kette ist unversehrt.
- [[pill:fail]] – die Kette ist beschädigt oder unvollständig.
- [[pill:none]] – die Mail trägt keine ARC-Kette.
- [[pill:neutral]] – nicht prüfbar, weil nur die Kopfzeilen gespeichert sind.

Die Ampel bewertet die ARC-Kette nicht. Sie ist eine Zusatzinformation für den genaueren Blick.

[[shot:auth-arc|Der ARC-Abschnitt im Reiter Authentifizierung]]

## Was du tun solltest {#tun}

Scheitert DKIM bei einer Mail von einer Mailingliste oder Weiterleitung, schau auf ARC. Ein
[[pill:pass]] von einer Station, die du kennst, spricht dafür, dass die Mail ursprünglich echt
war.

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- RFC 8617. Pro Instanz `i=`: `ARC-Authentication-Results` (AAR), `ARC-Message-Signature`
  (AMS, DKIM-ähnlich über Header und Body) und `ARC-Seal` (AS, über die bisherige Kette).
- Angezeigt wird `cv=` (`pass`/`fail`/`none`) der Kettenprüfung (dkimpy `arc_verify`) und je
  Instanz die geprüften Felder. Hat eine Station schon `cv=fail` gemeldet, ist die Kette
  gebrochen und das Ergebnis `fail` (RFC 8617 §5.2); `none` heißt nur „keine ARC-Header“.
- Die App bewertet nicht, ob die versiegelnden Domains vertrauenswürdig sind; die Kette fließt
  nicht in DMARC oder die Ampel ein. Einzige Ausnahme: Hat dein eigener Provider innerhalb der
  Trust-Boundary kein `Authentication-Results`, aber ein `ARC-Authentication-Results` gesetzt,
  gilt dieses als sein Ergebnis bei der Zustellung (siehe [DMARC](dmarc#fachleute)).
- Kommt Mail über einen eigenen, vertrauenswürdigen Weiterleiter, ist es oft besser, dessen
  Hosts in die Trust-Boundary des Kontos aufzunehmen, siehe [Route](mail-route#fachleute).
[[/details]]
