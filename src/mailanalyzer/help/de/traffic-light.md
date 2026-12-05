---
title: Die Ampel
section: start
order: 20
keywords: [Ampel, rot, gelb, grün, grau, Bewertung, Betrug, Vorsicht, unauffällig, einfache Ansicht, Verdacht]
summary: >-
  In der einfachen Ansicht bekommt jede Mail eine Farbe: rot für wahrscheinlichen Betrug,
  gelb für Vorsicht, grün für unauffällig. Hier steht, wann welche Farbe kommt und was du
  dann tun solltest.
---

Die Ampel fasst alle Prüfungen einer Mail in einer Farbe zusammen. Du siehst sie als Punkt in
der Mail-Liste und oben in der geöffneten Mail – dort mit den Gründen in Alltagssprache. Unter
jedem Grund klappt „Mehr erfahren“ die Einzelheiten auf.

[[shot:traffic-light-verdict|Eine geöffnete Mail in der einfachen Ansicht: rote Bewertung mit Gründen]]

Die Ampel erscheint in der [einfachen Ansicht](views#einfach). In der Expertenansicht kannst du
sie unter [Einstellungen → Darstellung](/settings?tab=display) mit „Ampel auch in der
Expertenansicht zeigen“ dazuschalten.

## Rot – Wahrscheinlich Betrug {#rot}

Rot bedeutet: Mindestens ein starkes Zeichen für Fälschung oder Betrug. Das ist der Fall, wenn

- **der Absender nicht bestätigt ist:** Die Mail stammt nicht von einem Server, den die
  Absender-Domain dafür freigegeben hat ([DMARC](dmarc) nicht bestanden), und dein Anbieter
  hat sie auch beim Empfang nicht bestätigt. Die Absenderadresse ist dann sehr wahrscheinlich
  [gefälscht](spoofing).
- **sich die Mail als bekannte Firma ausgibt:** Der angezeigte Name nennt etwa eine Bank, einen
  Paketdienst oder einen Onlineshop, die Mail kommt aber von einer ganz anderen Domain
  („Gibt sich als … aus – kommt aber von …“). Siehe [Anzeigename](phishing-tricks#display-name).
- **die Prüfung des Inhalts etwas Kritisches findet:** ein Link, der etwas anderes anzeigt, als
  er öffnet, ein Formular mit Passwortfeld, ein Anhang, der in Wahrheit ein Programm ist, und
  ähnliche Tricks ([Auffälligkeiten](tab-indicators)).
- **sich die Mail als dein Kontakt ausgibt, aber anders bestätigt ist als sonst:** Bisher kamen
  Mails dieser Adresse bestätigt an, diese nicht ([Adressbuch](contacts#bewertung)).
- **ein neuer Absender einer bekannten Adresse zum Verwechseln ähnlich sieht,** etwa
  `examp1e.com` statt `example.com` ([verwechselbare Domains](phishing-tricks#lookalike)).

**Was tun:** Nicht antworten, keine Links anklicken, keine Anhänge öffnen, keine Daten
eingeben. Verschiebe die Mail in den Spam oder Papierkorb. Wenn du unsicher bist, ob die Firma
dir wirklich schreibt: Rufe ihre Webseite selbst über ein Lesezeichen auf oder ruf dort an –
nie über Links oder Nummern aus der Mail.

## Gelb – Vorsicht {#gelb}

Gelb bedeutet: Etwas ist ungewöhnlich, aber kein klarer Beweis für Betrug. Gründe sind zum
Beispiel:

- **Der Absender lässt sich nicht sicher bestätigen.** Die Domain veröffentlicht keine
  DMARC-Regel, oder die Prüfung war nicht möglich. Das betrifft auch viele echte, aber schlecht
  eingerichtete Absender (siehe [Vorsichtig-Modus](#vorsichtig)).
- **Hinweise im Inhalt,** etwa gekürzte Links oder Klick-Tracking eines Newsletter-Dienstes.
- **Die Domain enthält nur den Namen einer Firma,** etwa `bank-hilfe.example` – bestätigt, aber
  gehört sie wirklich zur Firma?
- **Bei der Zustellung bestätigt, heute nicht mehr prüfbar.** Dein Anbieter hat die Mail beim
  Empfang bestätigt, die Nachprüfung heute scheitert. Absender wechseln ihre Schlüssel
  regelmäßig – bei älteren Mails ist das normal.
- **Widersprüchlich:** Die eigene Prüfung ist zufrieden, dein Anbieter hat den Absender beim
  Empfang aber nicht bestätigt. Er hat die Verbindung selbst gesehen, deshalb gilt der
  Absender im Zweifel als nicht bestätigt.
- **Dein Kontakt hat anders signiert als sonst** – oft ein neuer Versanddienst, selten ein
  Angriff.
- **Die [KI-Zweitmeinung](ai-mcp#zweitmeinung) rät zur Vorsicht.**

**Was tun:** Genau hinschauen. Erwartest du diese Mail? Passt die echte Absenderadresse? Führt
ein Link wirklich dorthin, wo er hinführen soll? Im Zweifel den Absender auf einem anderen Weg
fragen.

## Grün – Unauffällig {#gruen}

Grün bedeutet: Der Absender ist bestätigt (DMARC bestanden) und die App hat nichts Verdächtiges
gefunden. Die Mail kommt also wirklich von der Domain, die sie angibt.

**Was tun:** Normal lesen. Grün sagt aber nur, *wer* die Mail geschickt hat – nicht, ob der
Inhalt stimmt. Auch ein echter, aber gehackter Absender kann Unsinn schicken. Gib nie Passwörter,
PINs oder TANs per Mail heraus.

## Grau – Wird noch geprüft {#grau}

Die Prüfung läuft noch im Hintergrund, meist nur Sekunden. Grau bleibt die Ampel nur, solange
kein roter oder gelber Grund feststeht.

## Grau mit Pfeil – Von dir gesendet {#gesendet}

Deine eigenen gesendeten Mails – von der App verschickt oder im Ordner „Gesendet“ mit einer deiner
Absenderadressen – bekommen keine rote oder gelbe Ampel wegen des Absenders. Sie wurden dir nicht
zugestellt, also gibt es nichts, was DKIM, SPF und DMARC prüfen könnten. Viele Provider legen die
Kopie sogar ab, bevor sie die Mail signieren – die eigene Prüfung ergäbe dann „DMARC nicht
bestanden“, obwohl alles in Ordnung ist. Auffälligkeiten im Inhalt (Links, Anhänge) zeigt die
Ampel weiterhin. In der Statistik zählen diese Mails nicht mit.

## Zusätzliche Hinweise {#hinweise}

Neben den Gründen zeigt die Bewertung auch neutrale Informationen: ob der Absender in deinem
Adressbuch steht und ob du von dieser Adresse schon früher Mails bekommen oder ihr geschrieben
hast („✓ bekannt“). Unter dem Namen steht immer die **echte Absenderadresse**.

## Vorsichtig-Modus {#vorsichtig}

Der Schalter „Vorsichtig: Absender ohne Bestätigung (DMARC) gelb statt grün“ ist
standardmäßig an. Ohne ihn wird eine Mail ohne Bestätigung grün, solange sonst nichts
auffällt. Lass ihn an, wenn du die Ampel für andere einrichtest.

[[details:Für Fachleute: wie die Farbe entsteht]]
- Rot bei: Auffälligkeit der Stufe „kritisch“, DMARC `fail` ohne `pass` des eigenen Anbieters
  bei der Zustellung, Markenname im Anzeigenamen oder im lokalen Teil der Adresse bei fremder
  Organisations-Domain, Kontakt-Abweichung „mismatch“, neuer Absender mit verwechselbarer
  Domain (nur in der geöffneten Mail und nur mit „Bekannte Absender kennzeichnen“).
- Gelb bei: Auffälligkeit „Hinweis“, Kontakt „changed“, KI-Urteil „Vorsicht“ oder
  „verdächtig“, bestätigte Domain, die den Markennamen nur enthält, eigene Prüfung `pass` bei
  Anbieter-`fail`, DMARC `fail` bei Anbieter-`pass`, und im Vorsichtig-Modus jede Mail ohne
  bestätigtes DMARC.
- Das Alter einer Mail misst die App an der Zustellzeit beim Anbieter, nie am `Date:`-Header,
  den der Absender selbst schreibt.
- Die Liste nutzt eine schnelle Bewertung ohne den Vergleich mit bekannten Domains; in der
  geöffneten Mail kann die Ampel deshalb strenger ausfallen.
- Die KI kann die Ampel höchstens vorsichtiger machen, nie grüner.
[[/details]]

[[warn]]
Die Ampel ist eine Hilfe, keine Garantie. Sie prüft Technik und typische Tricks – einen
geschickt formulierten Betrug von einem echten, gehackten Konto erkennt sie nicht immer.
[[/warn]]
