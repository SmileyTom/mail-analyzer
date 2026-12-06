---
title: Reiter Authentifizierung
section: analysis
order: 30
keywords: [Authentifizierung, DKIM, SPF, DMARC, ARC, BIMI, Provider, eigene Prüfung, pass, fail, softfail, Alignment, Policy, Signatur, Schlüssel, DNS]
summary: >-
  Ob der Absender echt ist: die Prüfung deines Anbieters neben der eigenen Nachprüfung, dazu
  jede DKIM-Signatur, SPF, DMARC, ARC und BIMI im Detail.
---

Dieser Reiter beantwortet die Frage: **Kommt die Mail wirklich von der Domain, die im Absender
steht?** Was die einzelnen Verfahren tun, erklären [SPF](spf), [DKIM](dkim), [DMARC](dmarc),
[ARC](arc) und [BIMI](bimi).

Oben stehen **Jetzt neu prüfen** (siehe [Neu prüfen](analysis-overview#neu-pruefen)) und der
Zeitpunkt der letzten Prüfung.

## Vergleich {#vergleich}

Die erste Tabelle stellt für DKIM, SPF, DMARC und ARC zwei Ergebnisse nebeneinander.

[[shot:tab-auth-compare|Die Vergleichstabelle: Provider und eigene Prüfung, eine Zeile als „abweichend“ markiert]]

### Spalte „Provider“ {#provider}

Das Ergebnis, das dein Mail-Anbieter beim Empfang in die Mail geschrieben hat. In Klammern steht,
welcher Server es geschrieben hat. Steht dort „nicht in Trust-Boundary“, stammt die Zeile nicht
nachweislich von deinem Anbieter – dann zählt sie nicht. Ein Strich heißt: Der Anbieter hat zu
diesem Verfahren nichts vermerkt.

Der Vorteil dieser Spalte: Dein Anbieter hat die Verbindung selbst gesehen, und zwar zum
Zeitpunkt der Zustellung.

### Spalte „Eigene Prüfung“ {#eigene-pruefung}

Das Ergebnis der App selbst, mit den DNS-Einträgen zum Zeitpunkt der Prüfung und einer kurzen
Begründung; wann DKIM geprüft wurde, steht im Spaltenkopf. Der
Vorteil: Du siehst jedes Detail und kannst es nachvollziehen. Der Nachteil: Bei alten Mails kann
der Schlüssel des Absenders inzwischen gewechselt haben (siehe
[nachträgliche Prüfung](analysis-overview#nachtraeglich)).

„abweichend“ markiert Zeilen, in denen beide nicht übereinstimmen. Das ist bei alten Mails und
nach Weiterleitungen häufig – und bei einer frischen Mail ein Grund, genauer hinzusehen.

## Die Ergebnisse {#ergebnisse}

| Ergebnis | Bedeutung |
|---|---|
| [[pill:pass]] | bestanden |
| [[pill:fail]] | nicht bestanden |
| [[pill:softfail]] | SPF: „wahrscheinlich nicht erlaubt“ – eine schwache Ablehnung |
| [[pill:neutral]] | keine Aussage, etwa weil nur Kopfzeilen vorliegen |
| [[pill:none]] | nicht vorhanden – keine Signatur, kein Eintrag |
| [[pill:temperror]] | vorübergehender Fehler, meist DNS – später neu prüfen |
| [[pill:permerror]] | dauerhafter Fehler, etwa ein kaputter Eintrag beim Absender |

## DKIM {#dkim}

Für jede Signatur eine Karte: Ergebnis, signierende Domain (`d=`), Selektor (`s=`) und
Verfahren. Darunter, falls zutreffend:

- **Grund** des Ergebnisses,
- **Body-Hash stimmt nicht** – der Inhalt wurde nach dem Signieren verändert, etwa durch einen
  Footer, umgeschriebene Links oder eine Mailingliste,
- **Signierte Header** – welche Kopfzeilen das Siegel schützt; „From ist nicht signiert!“ ist ein
  ernstes Warnzeichen,
- **Übersigniert** – Kopfzeilen, die nachträglich nicht hinzugefügt werden können,
- **Vorhanden, nicht signiert** – Kopfzeilen, die jemand verändert haben könnte,
- `l=` – die Signatur deckt nur einen Teil des Textes ab; dahinter kann Fremdes angehängt sein,
- **Key** – Schlüssellänge (unter 2048 Bit gilt RSA als schwach), „widerrufen“, wann er abgerufen
  wurde, und der DNS-Eintrag zum Aufklappen.

Lief die eigene Prüfung mehr als 30 Tage nach der Zustellung, steht oben „Nachträglich geprüft“
mit dem Alter.

## SPF {#spf}

- **Ergebnis** und Erklärung,
- **Verbindende IP** – welcher Server die Mail eingeliefert hat und wie die App das ermittelt hat,
- **rDNS** – der Name zu dieser IP und ob er in beide Richtungen passt (FCrDNS),
- **MAIL FROM** und **HELO** – die Angaben aus der Zustellung,
- **Geprüfte Domain** und der **SPF-Record**.

Unten steht, welche Trust-Boundary galt (siehe
[Wie die Analyse arbeitet](analysis-overview#provider-vs-eigene)).

## DMARC {#dmarc}

- **Ergebnis** und **From-Domain** mit ihrer Organisations-Domain,
- **Record** und **Policy** – was der Absender für den Fehlerfall verlangt und was davon
  angewendet wird ([Policy](dmarc#policy)),
- **Alignment** – wie streng die Domains übereinstimmen müssen, und ob eine DKIM-Signatur oder
  SPF zur Absender-Domain passt ([Alignment](dmarc#alignment)).

DMARC ist das Ergebnis, auf das sich die [Ampel](traffic-light) vor allem stützt.

## BIMI {#bimi}

Ob die Domain ein Markenlogo veröffentlicht, ob ein geprüftes Markenzertifikat dazugehört und ob
ihre DMARC-Regel streng genug ist. „Logo in der App“ zeigt, welches Logo die App geholt hat und
warum es bei dieser Mail (nicht) angezeigt wird. Logos erscheinen nur bei bestätigten,
unauffälligen Mails.

## ARC {#arc}

Erscheint nur, wenn die Mail eine ARC-Kette trägt – typisch nach Weiterleitungen und
Mailinglisten. `cv=pass` heißt: Die Zwischenstationen haben ihre Prüfergebnisse lückenlos
versiegelt.

## Rohdaten der Prüfung {#rohdaten}

- **Authentication-Results** – alle Prüfkopfzeilen der Mail, die oberste zuletzt hinzugefügt.
  Die vom eigenen Anbieter ist hervorgehoben; nur ihr ist zu trauen.
- **DNS-Abfragen** – jede Abfrage mit Antwort und Zeitpunkt, zum Aufklappen.
