---
title: Adressbuch und Kontakte
section: contacts
order: 10
keywords: [Adressbuch, Kontakt, Kontakte, bekannt, Erwartung, lernen, DMARC muss bestehen, vCard, vcf, Import, Export, abweichend]
summary: >-
  Kontakte merken sich, wie ihre Mails normalerweise bestätigt sind. Gibt sich später jemand als
  dein Kontakt aus, ohne so bestätigt zu sein, wird die Mail rot.
---

Das **Adressbuch** findest du oben in der Leiste. Kontakte liegen nur in der App, nicht auf dem
Mailserver.

[[shot:contacts-book|Das Adressbuch: Kontakte nach Anfangsbuchstaben, rechts ein Kontakt mit zwei Adressen und ihrer Erwartung]]

## Kontakte anlegen {#anlegen}

- **Aus einer Mail:** In der geöffneten Mail unter dem Absender auf **+ Ins Adressbuch** klicken.
  Ist die Mail bestätigt, merkt sich die App sofort, wie sie bestätigt war. Sonst lernt sie es
  bei der nächsten bestätigten Mail dieser Adresse.
- **Von Hand:** im Adressbuch über **Kontakt hinzufügen**.

Ein Kontakt kann mehrere Adressen haben, jede mit einer Bezeichnung („privat, Arbeit …“), dazu
eine Notiz. Die Liste ist nach Anfangsbuchstaben sortiert; das Suchfeld grenzt sie beim Tippen
ein. „Mails von“ zeigt alle Mails eines Kontakts.

## Erwartete Bestätigung {#erwartung}

Für jede Adresse legst du fest, was die App von ihren Mails erwartet:

| Einstellung | Bedeutung |
|---|---|
| Automatisch lernen | Die App merkt sich bei der nächsten bestätigten Mail, wie diese Adresse bestätigt ist: [DMARC](dmarc) bestanden und welche Domain signiert hat. Danach steht hier „Gelernt: …“. |
| DMARC muss bestehen | Jede Mail dieser Adresse muss DMARC bestehen; wer signiert, ist egal. |
| Keine Erwartung | Die Adresse steht im Adressbuch, wird aber nicht verglichen. |

„Automatisch lernen“ ist die Voreinstellung und für die meisten Absender richtig. „DMARC muss
bestehen“ ist robuster, wenn ein Absender öfter den Versanddienst wechselt.

## Wie Kontakte die Bewertung beeinflussen {#bewertung}

Jede neue Mail eines Kontakts wird mit seiner Erwartung verglichen. In der Mail steht dann neben
dem Kontakt:

| Ergebnis | Ampel | Bedeutung |
|---|---|---|
| ✓ bestätigt wie gewohnt | grün (wenn sonst nichts auffällt) | alles wie immer |
| anders signiert als sonst | [gelb](traffic-light#gelb) | Der Absender ist bestätigt, aber eine andere Domain hat signiert – oft ein neuer Versanddienst, selten ein Angriff. |
| ⚠ anders bestätigt als sonst | [rot](traffic-light#rot) | Früher kamen Mails dieser Adresse bestätigt an, diese nicht. Jemand gibt sich vermutlich als dein Kontakt aus. |

In der Mail-Liste markiert 👤 Absender aus dem Adressbuch, rot bei einer Abweichung. Im
Adressbuch steht bei der Adresse „⚠ zuletzt abweichend“.

Mit der [Suche](search#filter) findest du solche Fälle gezielt: `contact:mismatch` oder
`contact:changed`.

[[details:Wann nicht verglichen wird]]
Hochgeladene Mails und Mails, die erst lange nach der Zustellung geprüft wurden, vergleicht die
App nicht und lernt auch nicht aus ihnen: Bei alten Mails kann ein Schlüsselwechsel des Absenders
zu „fail“ führen, ohne dass etwas gefälscht ist. Von sehr großen Mails, von denen nur die
Kopfzeilen gespeichert sind, wird ein fehlendes DKIM nicht als Abweichung gewertet.
[[/details]]

## Weitere Vorteile {#vorteile}

- **👤 Kontakte** in der Seitenleiste zeigt nur Mails von deinen Kontakten.
- Beim [Schreiben](compose#editor) stehen Kontakte in den Vorschlägen zuerst.
- Bilder aus dem Internet lädt die App bei **bestätigten** Kontakten auf Wunsch sofort
  („Externe Inhalte von bestätigten Adressbuchkontakten immer laden“ unter
  [Darstellung](/settings?tab=display)).
- Ein bekannter Absender, den du noch nicht im Adressbuch hast, wird in der einfachen Ansicht
  als „✓ bekannt“ markiert, wenn du ihm schon geschrieben oder an mindestens zwei Tagen bestätigte
  Mails von ihm bekommen hast.

## Import und Export (vCard) {#vcard}

Unten im Adressbuch:

- **vCard-Datei (.vcf) importieren:** für vCard-Dateien, wie sie zum Beispiel Apple Kontakte,
  Outlook, Thunderbird und Google Kontakte exportieren. Vorhandene Adressen werden übersprungen, neue bekommen „Automatisch lernen“
  und werden gleich mit vorhandenen bestätigten Mails abgeglichen. Höchstens 5 MB pro Datei.
- **Alle als vCard exportieren** lädt alle Kontakte als eine `.vcf`-Datei herunter.

Die Erwartungen selbst nimmt die vCard nicht mit. Dafür gibt es
[Einstellungen → Export & Import](/settings?tab=transfer), das Kontakte samt Erwartungen in eine
andere Installation bringt.

Einen Kontakt zu löschen entfernt nur den Eintrag – die Mails bleiben.
