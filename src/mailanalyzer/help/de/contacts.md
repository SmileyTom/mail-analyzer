---
title: Adressbuch und Kontakte
section: contacts
order: 10
keywords: [Telefon, Telefonnummer, Anschrift, Adresse, Geburtstag, Firma, Nachname, Sortierung, Tags automatisch, ganze Domain, neue Adressen, sichten, Adressbuch, Kontakt, Kontakte, bekannt, Erwartung, lernen, DMARC muss bestehen, vCard, vcf, Import, Export, abweichend]
summary: >-
  Das Adressbuch hält Namen, E-Mail-Adressen, Telefonnummern und Anschriften. Zu jeder E-Mail-Adresse
  merkt es sich, wie ihre Mails normalerweise bestätigt sind. Gibt sich später jemand als dein Kontakt
  aus, ohne so bestätigt zu sein, wird die Mail rot.
---

Das **Adressbuch** findest du oben in der Leiste. Kontakte liegen nur in der App, nicht auf dem
Mailserver.

[[shot:contacts-book|Das Adressbuch: Kontakte nach Anfangsbuchstaben, mit Telefonnummer, E-Mail-Adresse und ihrer Erwartung]]

## Kontakte anlegen {#anlegen}

- **Aus einer Mail:** In der geöffneten Mail unter dem Absender auf **+ Ins Adressbuch** klicken.
  Ist die Mail bestätigt, merkt sich die App sofort, wie sie bestätigt war. Sonst lernt sie es
  bei der nächsten bestätigten Mail dieser Adresse.
- **Von Hand:** im Adressbuch über **Kontakt hinzufügen**. Eines genügt: Name, E-Mail-Adresse,
  Domain oder Telefonnummer. Ein Kontakt braucht keine E-Mail-Adresse.

Ein Kontakt kann mehrere E-Mail-Adressen haben, jede mit einer Bezeichnung („privat, Arbeit …“), dazu
[Telefonnummern, Anschriften und weitere Angaben](#angaben), eine Notiz und [Tags](#tags). Auch eine
[ganze Domain](#domains) kannst du eintragen.

## Die Liste {#liste}

Die Liste ist nach Anfangsbuchstaben sortiert. Die Buchstabenleiste springt zu einem Buchstaben, am
Handy steht sie am rechten Rand. Unter dem Namen stehen Firma und die erste Telefonnummer; ein
Klick auf die Nummer ruft am Handy an.

- **Suchen:** Das Suchfeld grenzt die Liste beim Tippen ein. Es findet Namen, E-Mail-Adressen,
  Telefonnummern, Orte, Postleitzahlen, Straßen und Firmen. Eine Nummer findest du in jeder
  Schreibweise: `089 1234` findet auch `+49 89 1234`.
- **Sortieren nach** Vorname oder Nachname. Ein Kontakt ohne eingetragenen Nachnamen steht unter
  seinem Namen; die App rät nicht, welches Wort der Nachname wäre.
- **Anzeigen als** „Vorname Nachname“ oder „Nachname, Vorname“. Die zweite Form gilt für Kontakte,
  bei denen Vorname und Nachname eingetragen sind.

Beide Einstellungen gelten nur für dich und werden sofort gespeichert.

## Einen Kontakt bearbeiten {#bearbeiten}

Klicke im Adressbuch auf den Kontakt. **Jede Änderung wird sofort gespeichert**, oben steht dann
„Gespeichert ✓“. Neue Adressen und Domains kommen dazu, wenn du die Eingabetaste drückst oder auf
**Adresse hinzufügen** oder **Domain hinzufügen** klickst.

Einen Eintrag entfernst du mit dem Papierkorb. Den letzten Schritt kannst du mit
**Rückgängig** in der Meldung zurücknehmen. Unter **Bestätigung und mehr** stehen die Einstellungen,
die du selten brauchst.

## Telefon, Anschrift und weitere Angaben {#angaben}

[[shot:contacts-details|Die Seite eines Kontakts: Telefonnummern mit Bezeichnung und eine Anschrift]]

| Angabe | Was du eintragen kannst |
|---|---|
| Name | So zeigt die App den Kontakt an. Mit Vorname, Nachname oder Firma setzt die App ihn von selbst zusammen, solange du keinen eigenen Namen gewählt hast. Steht dort bisher nur eine Adresse oder Nummer, ersetzt sie der zusammengesetzte Name. |
| Vorname, Nachname, Firma | Für die Sortierung und für andere Programme. Unter **Weitere Angaben** stehen Position, Titel, Namenszusatz und Spitzname. |
| Geburtstag | Mit Jahr (`17.05.1980`, auch `17.5.80`) oder ohne (`17.05.`). Ein Datum in der Zukunft nimmt die App nicht an. |
| Webseite | Eine oder mehrere Adressen; `https://` ergänzt die App. |
| Telefon | Bis zu 30 Nummern, jede mit einer Bezeichnung („mobil, privat …“). Der Hörer ruft die Nummer am Handy an. |
| Anschrift | Bis zu 10 Anschriften mit Straße, PLZ, Ort, Land und einer Bezeichnung; unter **Zusatz und Region** ein Adresszusatz und das Bundesland. Der Knopf daneben kopiert Name und Anschrift, etwa für einen Brief. |

Telefonnummern schreibst du, wie du möchtest. Mit Ländervorwahl (`+49 …`) erkennt die App dieselbe
Nummer auch in anderer Schreibweise wieder.

Entfernst du den letzten Eintrag eines Kontakts, also seine einzige E-Mail-Adresse, Domain, Nummer
oder Anschrift, fragt die App, ob der Kontakt gelöscht werden soll.

Die erwartete Bestätigung, Tags für Mails und Domains gehören zu den E-Mail-Adressen. Ein Kontakt
nur mit Telefonnummer oder Anschrift beeinflusst die [Bewertung](#bewertung) von Mails nicht.

## Kontakte zusammenfassen {#zusammenfassen}

Stehen mehrere Kontakte mit derselben Domain im Adressbuch, machst du daraus einen: im Adressbuch über
**Kontakte zusammenfassen …** oder beim Kontakt selbst. Die App zeigt vorher alle Kontakte, die zusammenkommen.
Du kannst einzelne abwählen und den Namen festlegen. Unterdomains zählen zur Hauptdomain.

- **Adressen** behalten ihre erwartete Bestätigung. Der bisherige Name des Kontakts steht danach als
  Bezeichnung bei der Adresse.
- **Telefonnummern, Anschriften und Webseiten** kommen mit, jede Nummer und jede Webseite einmal. Bei
  Nummern und Anschriften steht der bisherige Name als Bezeichnung. Wären es zusammen mehr als 30 Nummern,
  10 Anschriften oder 10 Webseiten, fasst die App nicht zusammen und sagt es.
- **Vorname, Nachname, Firma und Geburtstag** bleiben die des Kontakts, der bestehen bleibt: Unter einer
  Domain stehen meist verschiedene Personen.
- **Notizen** stehen untereinander.
- **Tags**, die alle Kontakte hatten, bleiben am Kontakt. Die übrigen gehen an die Adressen und Domains,
  für die sie bisher galten. So bekommt keine Adresse Tags, die sie vorher nicht hatte.
- **Rückgängig** geht für das letzte Zusammenfassen, solange du danach nichts daran geändert und keine
  andere Adresse oder Domain entfernt hast.

Bei Freemail-Domains wählt die App nichts vor: Dort gehören die Adressen meist verschiedenen Leuten.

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

## Mails automatisch taggen {#tags}

Gib einem Kontakt [Tags](tags-searches#tags), und jede neue Mail von ihm bekommt sie von selbst – aber
nur, wenn sie **bestätigt ist wie gewohnt**. Eine Mail, die sich nur als dein Kontakt ausgibt, bekommt
den Tag nicht. Auch eine Mail, die anders signiert ist als sonst, bleibt ohne Tag.

Tags kannst du auf drei Ebenen vergeben; eine Mail bekommt alle zusammen:

| Ebene | Gilt für |
|---|---|
| Kontakt | alle Adressen und Domains des Kontakts |
| Domain | alle Adressen dieser Domain |
| Adresse | nur diese Adresse |

Soll eine Adresse nur ihre eigenen Tags vergeben, schalte bei ihr unter **Bestätigung und
mehr** „Tags übernehmen“ aus.

- **Vorhandene Mails** bleiben, wie sie sind. Mit **Auch dort vergeben** auf der Seite des Kontakts holst
  du es nach; **Rückgängig** nimmt genau diese Tags wieder weg.
- **Nimmst du einer Mail den Tag ab,** bleibt er weg.
- Bei „Keine Erwartung“ vergibt die App keine Tags. Bei „Automatisch lernen“ beginnt sie damit, sobald
  sie gelernt hat, wie die Adresse bestätigt ist.
- Ein Klick auf einen Tag oben im Adressbuch zeigt nur die Kontakte mit diesem Tag.

Der Tag sagt, dass die Mail wirklich von diesem Absender kommt. Er sagt nicht, dass ihr Inhalt
harmlos ist: Achte weiter auf die [Ampel](traffic-light).

## Ganze Domains {#domains}

Eine Firma schreibt oft von vielen Adressen. Trage dann beim Kontakt unter **Ganze Domains** die ganze Domain
ein, oder klicke in einer bestätigten Mail auf **+ Ganze Domain**. Für Mails von noch unbekannten
Adressen der Domain gilt: Sie bekommen die Tags nur, wenn sie [DMARC](dmarc) bestehen.

- **Unterdomains einschließen:** `example.org` gilt auch für `news.example.org`. Steht `news.example.org` selbst
  im Adressbuch, gilt dieser genauere Eintrag.
- Steht eine Adresse bei einem anderen Kontakt, gehört sie nur zu diesem.
- **Freemail-Domains** kannst du auch eintragen, etwa um Mails von dort mit einem Tag zu sammeln. Dort
  kann sich aber jeder eine Adresse holen: Der Tag sagt dann nur, woher die Mail kommt, nicht, dass du
  den Absender kennst.

### Neue Adressen kommen von selbst dazu {#neue-adressen}

Ist bei der Domain **Neue Adressen: automatisch aufnehmen** an, kommt eine noch unbekannte Adresse
dazu, sobald du von ihr eine bestätigte Mail bekommst. Das gilt nicht für Mails mit roter Ampel und
nicht für Mails, die nur im Spam-Ordner oder im Papierkorb liegen. Bei Freemail-Domains ist es
zunächst aus. Nach 250 Adressen einer Domain nimmt die App keine weiteren auf; die Tags der Domain gelten weiter.

Solche Adressen sind als **neu** markiert. Unter **Sichten** im Adressbuch kannst du sie behalten,
taggen, einem anderen Kontakt zuordnen oder entfernen. Bis dahin bekommen ihre Mails zwar Tags, aber
keine Vorrechte: Externe Inhalte laden nicht von selbst, Links öffnen nicht direkt, und für
[Benachrichtigungen](notifications#regel) zählt die Adresse nicht als Kontakt.

Eine entfernte Adresse nimmt die App nicht wieder auf, bis du sie bei der Domain wieder zulässt.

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
- **Alle als vCard exportieren** lädt alle Kontakte mit E-Mail-Adresse als eine `.vcf`-Datei herunter.

Die vCard enthält Name, E-Mail-Adressen und Notiz. Telefonnummern, Anschriften und die übrigen Angaben
überträgt bisher nur der Weg im nächsten Absatz.

Die Erwartungen selbst nimmt die vCard nicht mit. Dafür gibt es
[Einstellungen → Export & Import](/settings?tab=transfer), das Kontakte samt Erwartungen in eine
andere Installation bringt.

Einen Kontakt zu löschen entfernt nur den Eintrag – die Mails bleiben.
