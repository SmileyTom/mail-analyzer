---
title: Typische Phishing-Tricks
section: knowledge
order: 100
keywords: [Phishing, Betrug, Link, Anhang, Doppelgänger, Punycode, Reply-To, Anzeigename, Zeitdruck, Makro]
summary: >-
  Ähnlich aussehende Adressen, Links mit falschem Text, getarnte Anhänge, umgeleitete Antworten,
  falsche Namen und Zeitdruck: So arbeiten Betrüger – und so hilft dir die App.
---

## In einem Satz {#kurz}

Phishing-Mails wollen dich dazu bringen, auf einen Link zu klicken, einen Anhang zu öffnen oder
zu antworten – mit Tricks, die die echte Herkunft verschleiern.

## Wie im Alltag {#alltag}

Ein Trickbetrüger an der Haustür trägt eine Uniform, die fast echt aussieht, nennt sich „von den
Stadtwerken“ und drängelt: „Es muss sofort sein.“ Jeder einzelne Trick ist harmlos genug, um
nicht aufzufallen. Zusammen funktionieren sie.

## So funktioniert es {#wie}

### Doppelgänger-Domains {#lookalike}

[[diagram:lookalike]]

Betrüger registrieren Adressen, die bekannten zum Verwechseln ähnlich sehen: eine Ziffer 1 statt
eines kleinen l, „rn“ statt „m“ oder Buchstaben aus anderen Schriften, etwa ein kyrillisches „а“.
Solche Domains bestehen [DMARC](dmarc) problemlos – sie gehören ja wirklich dem Betrüger.

**Die App:** Kommt eine Mail von einer **neuen** Adresse, deren Domain einer Domain ähnelt, mit
der du schon Mails ausgetauscht hast, ist die Ampel rot: „Neuer Absender, dessen Adresse … zum
Verwechseln ähnlich sieht.“ Domains mit Sonderzeichen sind ein [[pill:warn]], wenn sie Schriften
mischen (ein kyrillisches „а“ zwischen lateinischen Buchstaben), ganz aus Zeichen einer anderen
Schrift bestehen, die wie lateinische aussehen, oder ohne Akzente einer bekannten Domain gleichen
(„päypal“). Eine gewöhnliche Domain mit Umlauten wie `bücher.example` ist nur eine Info. Auch beim
Schreiben weist die App auf Empfänger-Domains mit Sonderzeichen hin.

### Links mit falschem Ziel {#links}

[[diagram:links]]

Der sichtbare Text eines Links ist frei wählbar. Da steht `www.example.com`, der Link führt aber
ganz woandershin.

**Die App:** „Angezeigter Link ≠ echtes Ziel“ ist [[pill:high]]. Gehört das Ziel zum Absender
oder zu einem bekannten Newsletter-Dienst oder nennt der Linktext die per DMARC bestätigte Domain
des Absenders, ist es nur ein [[pill:warn]] – das ist meist Klick-Zählung. Hat ein Mail-Gateway
die Links umgeschrieben (Link-Schutz), vergleicht die App den Linktext mit dem eigentlichen Ziel,
das im umgeschriebenen Link steht; steht es nicht darin, ist es ein [[pill:warn]]. Ebenso gemeldet: Links auf bloße Zahlenadressen, versteckte Ziele mit „@“,
gekürzte Links und Formulare, die nach einem Passwort fragen. Vor dem
[Öffnen eines auffälligen Links](views#links) zeigt die App, wohin er wirklich führt – außer du hast
die Abfrage ausgeschaltet.

### Gefährliche Anhänge {#attachments}

Ein Anhang `rechnung.pdf.exe` ist ein Programm, keine Rechnung. Andere Tarnungen: unsichtbare
Zeichen, die die Endung umdrehen, Office-Dateien mit Makros, Webseiten als Anhang (oft falsche
Anmeldeseiten) und Archive mit Passwort, in die kein Virenscanner schauen kann.

**Die App:** Solche Anhänge sind [[pill:high]] oder [[pill:warn]]. In der einfachen Ansicht tragen
Anhänge mit Befund den Vermerk „gefährlich – nicht öffnen“, und vor dem Herunterladen fragt die
App nach.

### Antworten an eine andere Adresse {#reply-to}

Eine Mail kann festlegen, dass Antworten an eine andere Adresse gehen („Reply-To“). Du schreibst
scheinbar der Firma – und landest beim Betrüger.

**Die App:** „Reply-To führt zu anderer Domain“ ist ein [[pill:warn]]. Geht die Antwort an einen
kostenlosen Mail-Anbieter und ist der Absender nicht bestätigt, ist es [[pill:high]].

### Falscher Anzeigename {#display-name}

Der Name vor der Adresse ist frei wählbar – „Kundenservice“, der Name deiner Chefin oder eine
ganz andere Adresse. Mehr dazu in [Warum Absender gefälscht werden können](spoofing).

**Die App:** In der einfachen Ansicht steht die echte Adresse immer unter dem Namen. Nennt der
Name eine bekannte Firma, die Adresse gehört aber nicht dazu, ist die Ampel rot. Enthält der
Name eine andere Mail-Adresse, ist das [[pill:high]]. Gibt sich jemand als dein Kontakt aus, ist
aber anders bestätigt als sonst, ist die Ampel ebenfalls rot.

### Druck und Eile {#urgency}

„Ihr Konto wird in 24 Stunden gesperrt“, „Letzte Mahnung“, „Nur heute“: Zeitdruck soll dich
vom Nachdenken abhalten.

**Die App:** Den Wortlaut bewertet sie nicht selbst. Ist die KI-Zweitmeinung eingeschaltet,
prüft diese auch Sprache und Inhalt. Sie kann die Ampel nur vorsichtiger machen, nie grüner.

## Was du in der App siehst {#ergebnis}

Der Reiter **Auffälligkeiten** listet jeden Befund mit Stufe, Bereich und Details:

- [[pill:high]] kritisch – typisch für Betrug, selten harmlos. Die Ampel wird rot.
- [[pill:warn]] Hinweis – einen Blick wert, oft harmlos. Die Ampel wird gelb.
- [[pill:ok]] unauffällig – nichts gefunden.

Darunter stehen alle Anhänge und alle Links mit angezeigtem Text und echtem Ziel. Die App ruft
dabei keinen Link auf und öffnet keinen Anhang.

[[shot:indicators-tab|Der Reiter Auffälligkeiten mit Befunden und Link-Zielen]]

[[shot:link-check|Die Seite „Link prüfen“ zeigt das echte Ziel eines Links]]

## Was du tun solltest {#tun}

- Banken, Shops und Behörden fragen nicht per Mail nach Passwörtern, PINs oder TANs.
- Ruf Webseiten selbst auf – über ein Lesezeichen oder die Suche, nicht über den Link.
- Öffne keine Anhänge, die du nicht erwartest. Aktiviere nie Makros.
- Bei Druck und Eile: erst recht in Ruhe prüfen. Im Zweifel auf einem anderen Weg nachfragen.

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- Alle Indikatoren arbeiten ohne Netzwerk: kein URL-Abruf, keine Reputation, keine Sandbox.
- Doppelgänger: Vergleich der Org-Domain mit Domains, von denen mindestens zwei Mails kamen oder
  an die du geschrieben hast (Ziffern/Buchstaben-Verwechslungen, `rn`/`m`, Edit-Distanz 1–2).
  In jeder Ansicht (Liste und geöffnete Mail); der Schalter für bekannte Absender blendet nur den
  Hinweis „bekannt“ aus.
- Links: Text ≠ Ziel (Org-Domain), IP-Ziel, Userinfo (`user@host`), Punycode, URL-Kürzer,
  `javascript:`/`data:`/`file:`, Richtungszeichen im Linktext, per CSS `content:` eingeblendeter
  Linktext, Formular mit Passwortfeld oder per `http`. Auf `warn` herabgestuft: Ziel in der
  Org-Domain des Absenders, Klick-Tracking von Versanddiensten, Linktext mit der per DMARC
  bestätigten Absender-Domain. Link-Schutz von Mail-Gateways wird entpackt, wenn das Ziel im Link
  steht (Query oder Pfad); sonst `warn`. Punycode/IDN: `warn` nur bei gemischten Schriften
  (UTS #39), einer ganz fremden Schrift, die als Latein lesbar ist, oder einem Skeleton gleich der
  Absender- oder einer Marken-Domain – sonst `info`.
- Anhänge: ausführbare Endungen, doppelte Endung, RTL-Override, `MZ`-Header hinter harmloser
  Endung, Content-Type passt nicht zur Endung, Makro-Formate, HTML/SVG, ZIP mit Passwort oder
  ausführbarem Inhalt, viele Leerzeichen vor der Endung.
- Absender: Anzeigename mit fremder Adresse (`high`) oder fremder Domain (`warn`), Punycode-Domain,
  mehrere/mehrdeutige `From`, `Reply-To` zu fremder Org-Domain (`high` bei Freemail ohne DMARC
  `pass`).
- Suche: `risk:high`, `risk:warn`, `has:attachment`.
[[/details]]
