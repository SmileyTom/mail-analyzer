---
title: Einfach oder Experte
section: start
order: 30
keywords: [Ansicht, einfach, Experte, Reiter, Tabs, Layout, technische Details, umschalten]
summary: >-
  Die einfache Ansicht zeigt Ampel und Erklärungen, die Expertenansicht alle Prüfergebnisse
  in eigenen Reitern. Du kannst jederzeit umschalten und festlegen, welche Reiter erscheinen.
---

Dieselben Prüfungen, zwei Arten sie zu zeigen. Umschalten geht mit dem Knopf **Einfach** über
der Mail-Liste oder unter [Einstellungen → Darstellung](/settings?tab=display) im Abschnitt
„Ansicht“.

## Einfache Ansicht {#einfach}

Für den schnellen, sicheren Blick:

- eine [Ampel](traffic-light) in der Liste und oben in der Mail,
- die **echte Absenderadresse** unter dem Namen – und eine Warnung, wenn sich die Mail als
  bekannte Firma ausgibt,
- Gründe in Alltagssprache,
- **vor dem Öffnen eines Links** zeigt die App, wohin er wirklich führt; Adressen mit
  verwechselbaren Sonderzeichen werden markiert ([mehr](#links)),
- gefährliche Anhänge stehen rot da und fragen vor dem Herunterladen nach,
- Bilder und PDF-Dateien im Anhang lassen sich gleich ansehen ([Vorschau](tracking#vorschau)),
- bekannte Absender sind mit „✓ bekannt“ markiert, Nachahmer werden gewarnt.

Jeder dieser Teile lässt sich in den Einstellungen einzeln abschalten. Die technischen Reiter
sind zunächst versteckt; „Technische Details anzeigen ›“ unter der Mail blendet sie ein
(Schalter „Technische Reiter nur auf Wunsch zeigen“).

## Links öffnen {#links}

Klickst du in einer Mail auf einen Link, zeigt ein Dialog das echte Ziel und Warnungen dazu. Erst
**Seite öffnen** öffnet den Link in einem neuen Tab. **Adresse kopieren** legt ihn in die
Zwischenablage.

Wann die App nachfragt, stellst du unter [Einstellungen → Darstellung](/settings?tab=display#links)
im Abschnitt „Links in Mails“ ein:

| Einstellung | Wirkung |
|---|---|
| Bei allen Links (empfohlen) | Jeder Link fragt nach – außer bei bestätigten Kontakten, siehe unten. |
| Nur bei auffälligen | Unauffällige Links öffnen sich sofort. Nachgefragt wird bei Warnungen zum Link, bei roter [Ampel](traffic-light) und bei Links, die die App nicht prüfen konnte, etwa in entschlüsselten Mails. |
| Aus | Jeder Link öffnet sich sofort, auch ein auffälliger. |

**Links von bestätigten Adressbuchkontakten direkt öffnen** ist zunächst an. Eine Adresse im
Adressbuch reicht dafür nicht, denn Absender lassen sich fälschen: Die Mail muss
[bestätigt sein wie gewohnt](contacts#bewertung), der Link unauffällig und die Ampel nicht rot.

[[warn]]
Wird das Postfach eines Kontakts gehackt, sind auch die Mails des Angreifers bestätigt. Dann schützt nur noch
die Prüfung der einzelnen Links. Kommt dir eine Mail seltsam vor, frag auf anderem Weg nach.
[[/warn]]

**Links in der Expertenansicht deaktivieren** ist ebenfalls zunächst an: Ein Klick öffnet dort
nichts, damit beim Untersuchen einer verdächtigen Mail nichts versehentlich aufgeht. Schaltest du
es aus, gilt dort dasselbe wie in der einfachen Ansicht.

## Expertenansicht {#experte}

Für alle Einzelheiten. Über der Mail stehen die Prüfergebnisse als kleine Plaketten
([[pill:pass]] [[pill:fail]] …) und darunter die Reiter:

| Reiter | Inhalt |
|---|---|
| Nachricht | die Mail selbst, Anhänge (Bilder und PDF mit [Vorschau](tracking#vorschau)), Tags |
| Auffälligkeiten | Links, Anhänge, Absender – siehe [Auffälligkeiten](tab-indicators) |
| Authentifizierung | DKIM, SPF, DMARC, ARC, BIMI – siehe [Authentifizierung](tab-auth) |
| Route | der Weg über die Server – siehe [Route](tab-route) |
| Verschlüsselung | Ende-zu-Ende (OpenPGP, S/MIME), Signaturen, Transport-Sicherheit der Domain – siehe [S/MIME und OpenPGP](e2e) |
| Header | alle Kopfzeilen – siehe [Header](tab-headers) |
| Struktur, Rohdaten, Verlauf | Aufbau, Quelltext, Ereignisse – siehe [Struktur, Rohdaten, Verlauf](tab-structure) |

Die Reiter tragen bewusst die Fachbegriffe, die auch Mailprogramme, Anbieter und Fachleute
verwenden – so findet man sie in Anleitungen und Fehlermeldungen wieder. Wer mit der Maus über
einen Reiter fährt, sieht eine kurze Erklärung:

- **Route** – über welche Server die Mail kam, Station für Station, mit Zeit und Verschlüsselung
  jedes Abschnitts (aus den `Received`-Zeilen).
- **Header** – alle Kopfzeilen der Mail, wie sie angekommen sind, mit Erklärungen.
- **Struktur** – wie die Mail aus Teilen zusammengesetzt ist (MIME): Text, HTML, Bilder, Anhänge.
- **Rohdaten** – der vollständige Quelltext, so wie der Server ihn geliefert hat.
- **Verlauf** – was mit der Mail in der App geschah: abgerufen, verschoben, getaggt, geprüft.

In der Liste zeigt die Expertenansicht auf Wunsch DKIM/SPF/DMARC-Plaketten neben jeder Mail
(„DKIM/SPF/DMARC-Badges in der Liste“).

[[shot:views-expert-tabs|Expertenansicht: Plaketten und Reiter über einer geöffneten Mail]]

## Welche Reiter erscheinen {#reiter}

Unter [Einstellungen → Darstellung → Sichtbare Tabs](/settings?tab=display) blendest du
Reiter ein oder aus. „Nachricht“ ist immer da.

## Layout {#layout}

Ebenfalls unter Darstellung:

- **Layout:** „3 Spalten“ oder „Liste oben, Vorschau unten“.
- **Mails im dunklen Design:** Eine Mail aus reinem Text zeigt die App dunkel. Eine gestaltete Mail
  (HTML) bringt ihre eigenen Farben mit und behält ihre weiße Seite.
- **Dichte:** „normal“ oder „kompakt“ (mehr Mails auf einmal).
- **Spaltenbreite:** Den Trennstrich zwischen den Spalten ziehen; Doppelklick setzt zurück.

Weitere Einstellungen zum Aussehen stehen unter [Darstellung](appearance).
