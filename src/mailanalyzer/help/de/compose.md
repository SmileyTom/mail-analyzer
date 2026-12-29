---
title: Mails schreiben
section: writing
order: 10
keywords: [schreiben, senden, antworten, weiterleiten, als Anhang, Editor, formatiert, HTML, Klartext, zitieren, Warnung, Limits, Signatur, Anhang]
summary: >-
  Neue Mail, Antwort oder Weiterleitung – als Klartext oder formatiert. Vor dem Senden prüft die
  App Empfänger und Inhalt auf typische Fehler und Fallen.
---

## Voraussetzungen {#voraussetzungen}

Schreiben ist ausgeschaltet, bis du es brauchst:

1. Ein Admin schaltet unter [Einstellungen → Funktionen](/settings?tab=features) „Mails
   schreiben und senden“ ein.
2. Im Postfach schaltest du „Mails aus diesem Postfach senden“ ein. Das braucht den Zugriff
   „Lesen und aufräumen“, weil die App die gesendete Mail im Ordner „Gesendet“ ablegt und
   Antworten markiert. Siehe [Postfächer](mailboxes#senden).

Danach erscheint oben **✎ Neue E-Mail** (Taste [[key:n]]), und in jeder Mail rechts in der Leiste oben
die Knöpfe zum Antworten und Weiterleiten. Der Editor öffnet sich in einem eigenen Tab.

## Antworten und weiterleiten {#antworten}

| Knopf | Taste | Wirkung |
|---|---|---|
| ↩ Antworten | [[key:r]] | an den Absender (bzw. an die Antwortadresse) |
| ↩↩ Allen antworten | [[key:a]] | an Absender und alle Empfänger, ohne deine eigenen Adressen |
| Weiterleiten ▾ → Weiterleiten | [[key:f]] | den Text weiterleiten, ohne Anhänge |
| Weiterleiten ▾ → Weiterleiten mit Anhängen | | Text und Anhänge weiterleiten |
| Weiterleiten ▾ → Als Anhang weiterleiten | | das Original unverändert als `.eml` anhängen |

**Als Anhang weiterleiten** ist der richtige Weg, um Spam oder Phishing an eine Meldestelle oder
die IT zu schicken: Alle Kopfzeilen und Signaturen bleiben erhalten, die Empfänger können die
Mail genauso prüfen wie du.

Nach dem Senden legt die App eine Kopie in deinen Gesendet-Ordner und versieht das Original mit
dem Antwort- bzw. Weiterleitungspfeil – wie andere Mail-Programme auch.

## Der Editor {#editor}

- **Von:** die Absenderadresse; bei mehreren Postfächern wählst du hier.
- **An, Kopie, Blindkopie:** Beim Tippen schlägt die App Adressen vor – Kontakte aus dem
  [Adressbuch](contacts) zuerst. Mit [[key:↑]] [[key:↓]] wählen, [[key:↩]] übernehmen. Der Knopf
  👤 öffnet das Adressbuch zum Auswählen. Jeder Empfänger wird ein Kärtchen: × entfernt ihn, ein
  Klick auf den Namen ändert ihn. Mehrere Adressen kannst du auf einmal einfügen. **Rot** heißt:
  Diese Adresse ist ungültig; der Grund steht darunter. **Gelb** heißt: Schau noch einmal hin; der Grund
  steht darunter. Entweder sieht die Domain einer bekannten zum Verwechseln ähnlich oder enthält
  Sonderzeichen. Oder der Name vor der Adresse passt nicht zu ihr: Er nennt selbst eine andere
  Adresse, oder er steht in deinem Adressbuch mit einer anderen. Beim Antworten stammen die Namen
  aus der beantworteten Mail; die Mail geht immer an die Adresse auf dem Kärtchen. Gelb ist nur ein
  Hinweis, senden kannst du trotzdem.
- **Dateien anhängen:** der Knopf unten, oder du ziehst die Dateien ins Fenster. Auch Einfügen geht
  ([[key:Strg]] + [[key:V]], Mac: [[key:⌘]] + [[key:V]]), zum Beispiel für einen Screenshot. Unter
  dem Text stehen die Grenzen für Größe und Anzahl. Ganze Ordner lassen sich nicht anhängen.
- **Senden:** der Knopf unten (auf dem Handy oben) oder [[key:Strg]] + [[key:↩]] (Mac: [[key:⌘]] +
  [[key:↩]]). Lädt noch ein Anhang, wartet die App damit, bis er fertig ist. [[key:↩]] allein
  sendet nie.

Ist eine [Signatur](mailboxes#senden) eingerichtet, steht sie schon im Text.

[[shot:compose-editor|Der Editor mit eingeschalteter Formatierung und der Formatierungsleiste]]

## Klartext oder formatiert {#formatiert}

Der Knopf **Aa Formatierung** schaltet für diese Mail zwischen Klartext und formatiertem Text um.
Formatiert stehen dir zur Verfügung: fett, kursiv, unterstrichen, durchgestrichen, Überschrift,
normaler Text, Aufzählung, nummerierte Liste, Zitat, Link einfügen und entfernen sowie
„Formatierung entfernen“.

| Windows/Linux | Mac | Wirkung (nur formatiert) |
|---|---|---|
| [[key:Strg]] + [[key:B]] | [[key:⌘]] + [[key:B]] | fett |
| [[key:Strg]] + [[key:I]] | [[key:⌘]] + [[key:I]] | kursiv |
| [[key:Strg]] + [[key:U]] | [[key:⌘]] + [[key:U]] | unterstrichen |
| [[key:Strg]] + [[key:K]] | [[key:⌘]] + [[key:K]] | Link einfügen |

- Links sind nur mit `https://`, `http://` oder `mailto:` erlaubt. Ein Klick auf einen Link im
  Editor öffnet ihn nicht, sondern lässt dich ihn bearbeiten.
- Eingefügte Inhalte aus Webseiten oder Dokumenten werden bereinigt.
- Formatierte Mails gehen immer zusammen mit einer reinen Textfassung hinaus.
- Schaltest du die Formatierung aus, fragt die App nach und schreibt als Klartext weiter.

Womit neue Mails und Antworten starten, legst du unter
[Einstellungen → Darstellung → Schreiben](/settings?tab=display) fest: „Neue Mails“ als
„Klartext“ oder „Formatiert (HTML)“, „Antworten und Weiterleiten“ „wie die Originalmail“,
„immer Klartext“ oder „immer formatiert“. „Klartext in normaler Schrift schreiben“ zeigt das
Klartextfeld in derselben Schrift wie den Rest der App; an der gesendeten Mail ändert das nichts.

## Zitieren {#zitate}

Beim Antworten und Weiterleiten zitiert die App das Original.

- Bilder und Formatvorlagen des Originals werden entfernt – so kommen keine Tracking-Pixel in
  deine Antwort.
- Text, den die Mail selbst versteckt, lässt die App im Zitat weg: unsichtbar geschaltete Teile,
  Schrift in Größe 0, durchsichtige Schrift oder Schrift in der Farbe ihres Hintergrunds und Teile,
  die aus dem Bild geschoben sind. So geht nichts unter deinem Namen weiter, was du nicht gesehen
  hast. Die App ist dabei kein Browser und erkennt nicht jede Art des Versteckens – lies ein Zitat
  durch, bevor du es an andere weitergibst.
- Eine Mail mit **roter Ampel** wird nur als Text zitiert, auch wenn du formatiert schreibst.
- Sehr lange Originale werden gekürzt; ein Hinweis im Text sagt das.

## Warnungen vor dem Senden {#warnungen}

Vor dem Senden prüft die App die Mail. Findet sie etwas, erscheint **Bitte prüfen:** mit einer
Liste. Du entscheidest: **Weiter bearbeiten** oder **Trotzdem senden**.

[[shot:compose-warnings|Der Kasten „Bitte prüfen:“ mit zwei Warnungen]]

| Warnung | Was dahintersteckt |
|---|---|
| Empfänger-Domain mit Sonderzeichen (Punycode) | Die Adresse enthält Sonderzeichen – manche sehen bekannten Buchstaben zum Verwechseln ähnlich ([mehr](phishing-tricks#lookalike)). |
| Empfänger-Domain ähnelt einer bekannten Domain | Ein Tippfehler – oder eine Falle, etwa `examp1e.com` statt `example.com`. |
| Antwort geht an eine andere Domain als der Absender | Die Mail, auf die du antwortest, hat eine abweichende Antwortadresse (bei „Allen antworten“ auch eine abweichende Adresse für Antworten an alle) – ein häufiger Betrugstrick ([mehr](phishing-tricks#reply-to)). |
| Die beantwortete Mail hat DMARC nicht bestanden | Der Absender des Originals war nicht bestätigt ([DMARC](dmarc)). |
| Anhang erwähnt, aber nichts angehängt | Im Text steht etwa „im Anhang“, aber es hängt nichts an. |
| Kein Betreff | |
| Viele sichtbare Empfänger – Bcc verwenden? | Ab 10 Empfängern in An und Kopie sehen alle die Adressen aller anderen. |

Je nach [Sicherheitseinstellung](app-security#erneut-anmelden) fragt die App vor dem Senden
außerdem nach einer erneuten Anmeldung.

## Grenzen {#limits}

Damit ein gekapertes Konto nicht zur Spamschleuder wird, gibt es Obergrenzen. Die Standardwerte:

| Grenze | Standard |
|---|---|
| Empfänger pro Mail (An, Kopie, Blindkopie) | 50 |
| neue Empfänger pro Mail (an die du noch nie geschrieben hast) | 10 |
| Mails pro Stunde und Postfach | 30 |
| Mails pro Tag und Postfach | 200 |
| Mails pro Stunde, alle Postfächer | 60 |
| Anhänge pro Mail | 20 Dateien, zusammen 25 MB |

Die Anhang-Grenzen stellt ein Admin unter [Einstellungen → Funktionen](/settings?tab=features)
ein, die übrigen in der `config.yaml` unter `compose.limits`. Viele Anbieter nehmen ohnehin nicht
mehr als 20–50 MB an; beim Senden werden Anhänge um etwa ein Drittel größer.

## KI-Hilfe beim Schreiben {#ki}

Ist ein [KI-Anbieter](ai-mcp#schreibhilfe) eingerichtet, steht über dem Text eine Leiste mit
„Antwort vorschlagen“ (kurz, freundlich, förmlich), „Kürzen“, „Rechtschreibung“ und Übersetzen.
Der Vorschlag erscheint daneben; erst mit **Übernehmen** ändert sich dein Text. Senden musst du
immer selbst.
