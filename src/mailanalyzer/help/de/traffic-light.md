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

- **der Absender nicht bestätigt ist:** Weder ein gültiges Siegel ([DKIM](dkim)) noch ein
  freigegebener Server ([SPF](spf)) bestätigt die Absender-Domain ([DMARC](dmarc) nicht
  bestanden), und dein Anbieter hat sie auch beim Empfang nicht bestätigt. Die Absenderadresse
  kann dann [gefälscht](spoofing) sein – verlangt die Domain, solche Mails abzuweisen, sehr
  wahrscheinlich.
- **sich die Mail als bekannte Firma ausgibt:** Der angezeigte Name nennt etwa eine Bank, einen
  Paketdienst oder einen Onlineshop, die Mail kommt aber von einer ganz anderen Domain
  („Der Absendername nennt … – die Adresse gehört aber zu …“). Siehe
  [Bekannte Firmen im Namen](spoofing#marken).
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
  DMARC-Regel, oder die Prüfung war nicht möglich (etwa weil das DNS des Absenders nicht
  geantwortet hat). Das betrifft auch viele echte, aber schlecht eingerichtete Absender (siehe
  [Vorsichtig-Modus](#vorsichtig)).
- **Absender nicht sicher bestätigt:** DMARC besteht nur über SPF, und die App kennt den Server,
  der die Mail eingeliefert hat, nicht sicher – bei hochgeladenen Mails oder ohne passende
  [Vertrauensgrenze](mail-route#wie). Diese Angabe kann vom Absender stammen; nur ein gültiges
  Siegel bestätigt ihn dann.
- **Hinweise im Inhalt,** etwa gekürzte Links oder Klick-Tracking eines Newsletter-Dienstes.
- **Die Domain enthält nur den Namen einer Firma,** etwa `bank-hilfe.example` – bestätigt, aber
  gehört sie wirklich zur Firma?
- **Der Absender nennt sich wie einer deiner Kontakte, schreibt aber von einer anderen Adresse.**
  Den Namen trägt jeder Absender selbst ein; geprüft ist nur die Adresse. Die Regel gilt für Namen aus
  mindestens zwei Wörtern und für Kontakte mit einer Adresse, die du gesehen hast; Zusätze um den Namen
  („Anna Berg via …“) ändern nichts. Sie gilt nicht für
  Adressen, an die du schon geschrieben hast, für deine eigenen, für die Domains des Kontakts und für
  ein anderes Postfach an seiner eigenen, bestätigten Domain (nicht bei Anbietern, bei denen jeder ein
  Postfach bekommt). Gehört die Adresse zum Kontakt, füge sie ihm im [Adressbuch](contacts) hinzu.
- **Die Domain des Absenders trägt eine andere Domain im Namen, gehört aber jemand anderem,** etwa
  `bank.example.fremd.example`. Wem eine Domain gehört, bestimmt ihr Ende – hier `fremd.example`. Die Regel
  gilt für Domains, die du kennst (bestätigte Mails an zwei Tagen, oder du hast dorthin geschrieben), für die
  Domains deiner Kontakte und für die Domains bekannter Firmen.
- **Bei der Zustellung bestätigt.** Dein Anbieter hat die Mail beim Empfang bestätigt, die
  eigene Prüfung kommt nicht zum selben Ergebnis. Lief sie erst lange danach, ist das normal –
  Absender wechseln ihre Schlüssel regelmäßig; lief sie gleich, liegt es oft an einer DNS-Störung.
- **Erst lange nach der Zustellung geprüft.** DMARC besteht nicht, die eigene Prüfung lief aber
  erst mehr als 30 Tage nach der Zustellung, und dein Anbieter hat kein Ergebnis hinterlassen.
  Der Absender kann seine Schlüssel inzwischen gewechselt haben – nicht bestätigt, aber auch kein
  Beleg für eine Fälschung.
- **Widersprüchlich:** Die eigene Prüfung ist zufrieden, dein Anbieter hat den Absender beim
  Empfang aber nicht bestätigt. Er hat die Verbindung selbst gesehen, deshalb gilt der
  Absender im Zweifel als nicht bestätigt.
- **Dein Kontakt hat anders signiert als sonst** – oft ein neuer Versanddienst, selten ein
  Angriff.
- **Die [KI-Zweitmeinung](ai-mcp#zweitmeinung) rät zur Vorsicht.**

**Was tun:** Genau hinschauen. Erwartest du diese Mail? Passt die Absenderadresse? Führt
ein Link wirklich dorthin, wo er hinführen soll? Im Zweifel den Absender auf einem anderen Weg
fragen.

## Grün – Unauffällig {#gruen}

Grün bedeutet: Die App hat nichts Verdächtiges gefunden. Im [Vorsichtig-Modus](#vorsichtig)
(Grundeinstellung) ist außerdem der Absender bestätigt ([DMARC](dmarc) bestanden): Die Mail
stammt von der Domain, die sie angibt.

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
Adressbuch steht und ob du dieser Adresse schon geschrieben oder an mindestens zwei Tagen
bestätigte Mails von ihr bekommen hast („✓ bekannt“). Unter dem Namen steht immer die **Absenderadresse** – die Adresse hinter
dem angezeigten Namen. Ob sie echt ist, sagt die Bestätigung des Absenders.

**Erster Kontakt:** Unter dem Absender steht, wenn in der App keine frühere Mail von dieser Adresse
liegt. Neu heißt nicht verdächtig, deshalb ändert der Hinweis die Ampel nicht. Er hilft aber, genauer
hinzusehen, wenn die Mail so tut, als würdet ihr euch kennen. Hast du von derselben Domain schon
bestätigte Mails bekommen und ist auch diese bestätigt, steht das dabei – außer bei den großen
Freemail-Domains, bei denen sich jeder eine Adresse holen kann. Bei Kontakten und bei Adressen, denen
du schon geschrieben hast, erscheint der Hinweis nicht.

## Vorsichtig-Modus {#vorsichtig}

Der Schalter „Vorsichtig: Absender ohne Bestätigung (DMARC) gelb statt grün“ ist
standardmäßig an. Ohne ihn wird eine Mail ohne Bestätigung grün, solange sonst nichts
auffällt. Lass ihn an, wenn du die Ampel für andere einrichtest.

[[details:Für Fachleute: wie die Farbe entsteht]]
- Rot bei: Auffälligkeit der Stufe „kritisch“, DMARC `fail` ohne `pass` des eigenen Anbieters
  bei der Zustellung (außer bei später Prüfung, siehe unten), Anbieter-`fail` bei eigenem
  `none`/`temperror`, Markenname im Anzeigenamen oder im lokalen Teil der Adresse bei fremder
  Organisations-Domain, Kontakt-Abweichung „mismatch“, neuer Absender mit verwechselbarer
  Domain (in Liste und geöffneter Mail; der Schalter „Bekannte Absender kennzeichnen“ blendet
  nur den Hinweis „bekannt“ aus).
- Gelb bei: Auffälligkeit „Hinweis“, Kontakt „changed“, KI-Urteil „Vorsicht“ oder
  „verdächtig“, bestätigte Domain, die den Markennamen nur enthält, eigene Prüfung `pass` bei
  Anbieter-`fail`, eigenes `fail`/`none`/`temperror` bei Anbieter-`pass`, DMARC `fail` ohne
  Anbieter-Ergebnis bei DKIM-Prüfung mehr als 30 Tage nach der Zustellung, und im
  Vorsichtig-Modus jede Mail ohne bestätigtes DMARC – dazu zählt ein `pass` nur über SPF mit
  geschätzter verbindender IP (keine passende Trust-Boundary).
- Das Alter einer Mail misst die App an der Zustellzeit beim Anbieter, nie am `Date:`-Header,
  den der Absender selbst schreibt; als Prüfzeit gilt die letzte DKIM-Prüfung, nicht ein
  späteres Analyse-Update.
- Liste und geöffnete Mail nutzen dieselben Regeln.
- Die KI kann die Ampel höchstens vorsichtiger machen, nie grüner.
[[/details]]

[[warn]]
Die Ampel ist eine Hilfe, keine Garantie. Sie prüft Technik und typische Tricks – einen
geschickt formulierten Betrug von einem echten, gehackten Konto erkennt sie nicht immer.
[[/warn]]
