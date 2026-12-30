---
title: Tracking und externe Inhalte
section: knowledge
order: 110
keywords: [Tracking, Pixel, Zählpixel, externe Inhalte, Bilder, Datenschutz, Newsletter, Klick-Tracking, Vorschau, Anhang, PDF]
summary: >-
  Viele Mails laden beim Öffnen Bilder aus dem Internet nach und verraten dem Absender so, dass
  und wann du gelesen hast. Die App blockiert das standardmäßig.
---

## In einem Satz {#kurz}

Externe Inhalte wie Zählpixel melden dem Absender, dass du seine Mail geöffnet hast – die App
lädt sie deshalb erst, wenn du es willst.

## Wie im Alltag {#alltag}

Stell dir einen Brief vor, in dem ein winziger Zettel steckt: „Wenn du das liest, ruf bitte
diese Nummer an.“ Dein Briefkasten würde das automatisch tun – und der Absender wüsste, wann du
den Brief gelesen hast und wo du gerade bist. Genau so arbeitet ein Zählpixel.

## So funktioniert es {#wie}

[[diagram:tracking]]

Viele Mails enthalten Bilder, die nicht in der Mail stecken, sondern beim Öffnen vom Server des
Absenders geladen werden. Ein **Zählpixel** ist so ein Bild – nur ein Pünktchen groß und
unsichtbar. Beim Laden erfährt der Server:

- dass und wann die Mail geöffnet wurde, auch wie oft,
- deine IP-Adresse, also ungefähr wo du bist,
- oft auch, welches Programm du nutzt.

Für Betrüger heißt das: Diese Adresse ist aktiv, hier lohnt sich der nächste Versuch.

Auch Links werden oft über einen Zähl-Server umgeleitet (Klick-Tracking). Das ist bei
Newslettern üblich.

## Was du in der App siehst {#ergebnis}

- Externe Inhalte sind **blockiert**. Über der Mail steht, wie viele es sind, mit dem Knopf
  „Externe Inhalte laden“. Der Knopf lädt sie nur für diese Anzeige.
- Ausnahme in der Grundeinstellung: Kontakte, deren Mail bestätigt ist wie gewohnt. Unter
  [Darstellung](/settings?tab=display) kannst du das ändern oder externe Inhalte grundsätzlich
  erlauben.
- Die Mail wird abgeschottet angezeigt: Skripte laufen nicht, nachgeladene Schriften und
  Stilvorlagen sind gesperrt.
- Klick-Tracking eines Versanddienstes meldet der Reiter **Auffälligkeiten** als [[pill:warn]].
- Markenlogos ([BIMI](bimi)) lädt die App selbst, einmal pro Domain – nie dein Browser beim
  Öffnen einer Mail, und nie für Domains, die sie nur aus hochgeladenen Mails kennt.

[[shot:remote-blocked|Hinweis über der Mail: externe Inhalte blockiert]]

## Vorschau von Anhängen {#vorschau}

Neben Bildern (PNG, JPEG, GIF, WebP) und PDF-Dateien steht **Vorschau**. Ein Klick zeigt die Datei groß über
der ganzen Seite. Mit den Pfeilen am Rand, den Pfeiltasten oder durch Wischen blätterst du durch alle
Anhänge der Mail, die sich anzeigen lassen; **Laden** oben holt die Datei, **×** oder Esc schließt. In einem
PDF blätterst du mit den Pfeilen über der Seite.

[[shot:attachment-previews|Anhänge einer Mail: darunter die Reihe der Vorschaubilder]]

- **Der Absender erfährt davon nichts:** Der Anhang steckt in der Mail und liegt schon in der App.
- Bei Kontakten, deren Mail bestätigt ist wie gewohnt, stehen die ersten Bilder und PDF-Dateien von selbst
  als kleine Vorschaubilder in einer Reihe über dem Text. Ein Klick auf eines öffnet es groß. Unter
  [Darstellung](/settings?tab=display) kannst du das abschalten.
- Links, Skripte und Formulare in einem PDF haben in der Vorschau keine Funktion.
- Keine Vorschau gibt es bei roter Ampel, bei auffälligen Anhängen und bei sehr großen Dateien.
- Eine Vorschau ist keine Prüfung: Auch ein harmlos angezeigtes PDF kann eine gefälschte Rechnung sein.

## Was du tun solltest {#tun}

Lade externe Inhalte nur bei Absendern, denen du vertraust. Bei verdächtigen Mails nie – schon
das Laden verrät dem Betrüger, dass deine Adresse gelesen wird.

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- HTML wird mit nh3 bereinigt (keine Skripte, Event-Handler, Formulare, iframes). Ausgeliefert
  mit einer CSP, die Skripte und – ohne Freigabe – alle externen Anfragen verbietet; Anzeige in
  einem `iframe sandbox` ohne `allow-scripts`, `Referrer-Policy: no-referrer`.
- Gezählt werden `src`/`background` mit `http(s)://`, `url(…)` in `style`-Attributen und in
  `<style>`-Blöcken (auch mit CSS-Escapes); `@import` wird entfernt. `cid:`- und
  `data:image/`-Bilder bleiben erlaubt, sie stecken in der Mail selbst.
- Die App ruft beim Analysieren keine Links auf und führt keine Anhänge aus.
- Vorschau: Die ersten Bytes entscheiden, nicht Name oder angegebener Typ; SVG nie. Bilder bis 20 MB und
  50 Megapixel, PDF bis 25 MB. PDFs liest PDF.js im Browser, in einem `iframe sandbox="allow-scripts"` ohne
  eigene Herkunft und mit einer CSP ohne Netzzugriff und ohne `eval`.
[[/details]]
