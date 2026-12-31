---
title: Reiter Auffälligkeiten
section: analysis
order: 20
keywords: [Auffälligkeiten, Indikatoren, kritisch, Hinweis, Links, Anhänge, Absender, Formular, Phishing, Malware, risk]
summary: >-
  Typische Merkmale von Phishing und Schadsoftware – aus der Mail selbst gelesen, ohne einen Link
  zu öffnen. Jeder Fund hat eine Stufe: kritisch, Hinweis oder Info.
---

Der Reiter **Auffälligkeiten** zeigt, was die App am Inhalt einer Mail gefunden hat. Oben steht
die Gesamtstufe mit der Zahl der Funde, Links und Anhänge.

## Die Stufen {#stufen}

| Stufe | Bedeutung | Ampel |
|---|---|---|
| [[pill:high]] kritisch | ein klares Betrugs- oder Schadsoftware-Merkmal | [rot](traffic-light#rot) |
| [[pill:warn]] Hinweis | ungewöhnlich, aber oft harmlos – etwa Klick-Tracking eines Newsletter-Dienstes | [gelb](traffic-light#gelb) |
| Info | zur Kenntnis, ohne Einfluss | – |
| [[pill:ok]] unauffällig | nichts gefunden | – |

Mit `risk:high`, `risk:warn` oder `is:suspicious` [suchst](search#filter) du nach diesen Stufen.

## Die Bereiche {#bereiche}

Die Tabelle nennt für jeden Fund Bereich, Befund und Details.

### Absender {#absender}

- der Anzeigename enthält eine andere E-Mail-Adresse oder nennt eine fremde Domain
  ([Anzeigename](phishing-tricks#display-name)),
- die Absender-Domain enthält Sonderzeichen, die bekannten Buchstaben zum Verwechseln ähneln
  ([Doppelgänger](phishing-tricks#lookalike)),
- Antworten würden an eine andere Domain gehen, besonders an eine Freemail-Adresse
  ([Reply-To](phishing-tricks#reply-to)),
- mehrere oder mehrdeutige Absenderzeilen.

### Links {#links}

- der angezeigte Link nennt eine andere Adresse, als er öffnet,
- Links auf bloße IP-Adressen, mit `user@`-Teil, über URL-Kürzer, auf Domains mit verwechselbaren
  Sonderzeichen,
- unsichtbare Richtungszeichen im Linktext oder Linktext, der erst per Gestaltung entsteht,
- gefährliche Link-Arten, die keine Webseite öffnen.

Unter **Link-Ziele** stehen alle Domains, auf die die Mail verlinkt; „Alle Links anzeigen“ listet
jeden Link mit angezeigtem Text und echtem Ziel. Siehe auch [Links](phishing-tricks#links).

### Formulare {#formulare}

Ein Formular direkt in der Mail – besonders mit Passwortfeld oder unverschlüsselter Übertragung.
Seriöse Firmen fragen nicht per Mail nach Passwörtern.

### Anhänge {#anhaenge}

- Programme oder Skripte, auch versteckt hinter einer harmlosen Endung (`rechnung.pdf.exe`),
- unsichtbare Richtungszeichen im Dateinamen,
- Office-Dateien mit Makros, HTML-Anhänge (oft gefälschte Anmeldeseiten),
- Archive mit Programmen darin oder mit Passwort (so umgehen Betrüger Virenscanner).

Die Tabelle **Anhänge** zeigt Name, Typ, Größe und die Funde je Datei. Siehe auch
[Anhänge](phishing-tricks#attachments).

### Aufbau {#aufbau}

Funde zur Struktur der Mail, etwa eine Signatur, die nur den Anfang der Mail abdeckt, oder doppelte
Kopfzeilen, von denen die angezeigte nicht signiert ist.

[[tip]]
In der einfachen Ansicht erscheinen dieselben Funde als Gründe in Alltagssprache in der
Bewertung; gefährliche Anhänge stehen dort rot und fragen vor dem Herunterladen nach.
[[/tip]]

[[warn]]
Die Prüfung erkennt Muster, sie bewertet keine Webseiten und scannt keine Dateien auf Viren.
„unauffällig“ heißt: kein bekannter Trick gefunden – nicht, dass jeder Link harmlos ist.
[[/warn]]
