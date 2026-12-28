---
title: Geräte – das Adressbuch auf Telefon und Tablet
section: contacts
order: 20
keywords: [Gerät, Telefon, Handy, Tablet, Abgleich, Synchronisation, synchronisieren, CardDAV, Gerätepasswort, Kontakte, Adressbuch, Android, iPhone, iPad]
summary: >-
  Telefone und Tablets gleichen das Adressbuch direkt mit der App ab. Du bestimmst, welche Kontakte
  auf die Geräte kommen; was du dort änderst, steht in der App und auf deinen anderen Geräten.
---

Die App kann dein [Adressbuch](contacts) für deine Geräte bereitstellen. Die Kontakte-App des Geräts
zeigt dann die Kontakte, [die du dafür bereitstellst](#auswahl), und Änderungen wandern in beide Richtungen. Der Abgleich
läuft direkt zwischen Gerät und App über ein offenes Verfahren namens CardDAV; kein anderer Dienst
ist beteiligt.

## Einschalten {#einschalten}

Ein Admin schaltet unter [Einstellungen → Geräte](/settings/devices) **Adressbuch für Geräte
bereitstellen** ein. Das gilt für alle Benutzer.

Solange es ausgeschaltet ist, gibt es die Adressen für Geräte nicht: Die App antwortet dort wie auf
jede Adresse, die sie nicht kennt. Dasselbe gilt, wenn

- die Installation ohne Benutzerkonten mit Anmeldung läuft,
- kein Postfach eingerichtet ist (die App also nur hochgeladene Mails prüft),
- die Anfrage nicht über HTTPS kommt,
- oder noch kein Benutzer ein Gerät angelegt hat.

Sind die Adressen da, fragt die App dort nach Benutzername und Gerätepasswort – bei jedem Namen gleich,
ob es den Benutzer gibt oder nicht.

## Ein Gerät anlegen {#geraet}

Unter [Einstellungen → Geräte](/settings/devices) gibst du dem Gerät einen Namen und klickst auf
**Passwort erzeugen**. Die App zeigt das Passwort **einmal**. Sie speichert es nicht lesbar: Geht es
verloren, entfernst du das Gerät und legst es neu an.

- Jedes Gerät bekommt ein eigenes Passwort.
- Das Passwort öffnet nur das Adressbuch für Geräte, nicht die App. Das Passwort deines Kontos
  funktioniert dort nicht.
- Groß- und Kleinschreibung spielt beim Eintippen keine Rolle.
- **Entfernen** sperrt nur dieses Gerät aus, sofort. Kontakte, die schon auf dem Gerät sind, bleiben dort.
- Ein falsches Passwort beantwortet die App mit einer kurzen Pause. Gesperrt wird nichts: Ein Gerät mit
  altem Passwort fragt einfach nach dem neuen.
- Benutzt ein Gerät sein Passwort zum ersten Mal, meldet die App das wie andere Änderungen an deinem
  Konto ([Benachrichtigungen](notifications)).
- Bei jedem Eintrag steht, wann und von wo er zuletzt benutzt wurde: das Land oder die Art des Netzes,
  wie im Anmeldeprotokoll. Steht dort ein Ort, an dem dein Gerät nicht war, entferne den Eintrag.
  Wird ein Passwort aus einem anderen Land benutzt als zuvor, meldet die App das ebenfalls; ein Admin
  kann diese Meldung unter Sicherheit abschalten.
- Änderst du das Passwort deines Kontos, gelten die Passwörter der Geräte, Kalender-Abos und
  Kurzbefehle weiter. Sie werden hier einzeln entfernt.

## Am Gerät eintragen {#eintragen}

Die Seite zeigt, was das Gerät braucht:

| Angabe | Wert |
|---|---|
| Art des Kontos | CardDAV |
| Server | der Name, unter dem du die App öffnest |
| Benutzername | dein Benutzername in der App |
| Passwort | das Passwort des Geräts |

- **iPhone und iPad:** In den Einstellungen des Geräts fügst du bei den Konten der Kontakte ein Konto der
  Art **CardDAV** hinzu und trägst die vier Angaben ein.
- **Android:** In einer App für CardDAV meldest du dich mit Adresse und Benutzername an. Als Adresse nimmst du die, die die Seite unter „Adresse, falls
  das Gerät danach fragt“ zeigt. Danach wählst du das Adressbuch **Kontakte** aus (in der englischen Oberfläche **Contacts**).

Zeigt das Gerät danach Kontakte doppelt, hat es sie noch aus einer anderen Quelle. In der Kontakte-App
des Geräts stellst du ein, welche Konten sie anzeigt und in welchem neue Kontakte landen.

## Was abgeglichen wird {#umfang}

Name mit Vor- und Nachname, Firma, Position, E-Mail-Adressen, Telefonnummern, Anschriften, Webseiten,
Geburtstag, Notiz und Foto.

| Am Gerät | In der App |
|---|---|
| neuer Kontakt | steht im Adressbuch; seine E-Mail-Adressen bekommen „Automatisch lernen“ |
| Kontakt geändert | Die Angaben des Geräts ersetzen die bisherigen. |
| Kontakt gelöscht | liegt 30 Tage unter [Zuletzt gelöscht](contacts#papierkorb) |
| Foto gesetzt | Die App zeichnet es neu und verkleinert es. Ein Bild, das sie nicht lesen kann, lässt sie weg. |
| Foto entfernt | Der Kontakt hat auch in der App kein Foto mehr. |

Was nur die App kennt, sehen Geräte nicht: die [erwartete Bestätigung](contacts#erwartung),
[Tags](contacts#tags) und [ganze Domains](contacts#domains). Entfernt ein Gerät eine E-Mail-Adresse, ist
sie auch in der App kein Teil des Kontakts mehr. Was die App über sie gelernt hatte, hebt sie beim Kontakt
auf: Trägt ein Gerät die Adresse wieder ein, gilt es wieder.

- [Automatisch aufgenommene Adressen](contacts#neue-adressen) bekommt ein Gerät erst, wenn du sie
  gesichtet hast. Je Kontakt bekommt es höchstens 20 E-Mail-Adressen.
- Eine E-Mail-Adresse, die ein Gerät nie bekommen hat, kann es auch nicht entfernen.
- Trägt ein Gerät eine E-Mail-Adresse ein, die schon bei einem anderen Kontakt steht, bleibt sie dort.
- Zusätzliche Angaben eines Geräts, für die die App kein Feld hat, hebt sie auf und gibt sie den Geräten
  zurück, ebenso Kategorien. Ein zweiter Vorname steht danach beim Vornamen, von einer Firma mit Abteilung
  bleibt die Firma.
- Gruppen, die du am Gerät anlegst, bewahrt die App für deine Geräte auf. In der App siehst du sie nicht.
- Kontakte, die jemand [zum Lesen mit dir teilt](contacts#teilen) und die du bereitstellst, stehen in einem zweiten Adressbuch
  „Kontakte (nur lesen)“. Das Gerät kann sie nicht ändern oder löschen; die App lehnt es ab.
- Grenzen: 20 000 Kontakte je Adressbuch, 500 Gruppen, 1 MB je Karte. Ein Gerät kann in zehn Minuten
  höchstens 3 000 Karten speichern oder löschen; danach wartet es.
- Ist der Papierkorb voll (20 000 Einträge), lehnt die App weiteres Löschen durch ein Gerät ab, statt
  ältere Einträge zu verdrängen.

## Welche Kontakte auf die Geräte kommen {#auswahl}

Auf deinen Geräten stehen nur die Kontakte, die du dafür bereitstellst. So bleibt das Adressbuch am
Telefon klein, auch wenn die App viele Kontakte kennt.

- **Je Kontakt:** Auf der Seite des Kontakts steht der Schalter **auf meinen Geräten bereitstellen**.
- **Mehrere auf einmal:** Im Adressbuch **Auswählen**, Kontakte ankreuzen, dann **Auf Geräten zeigen**
  oder **Nicht auf Geräten zeigen**. Gibt es beides, zeigen zwei Filter über der Liste, was auf den
  Geräten steht und was nicht.
- **Neue Kontakte:** Unter **Einstellungen → Geräte** legst du fest, ob neue Kontakte gleich auf deine
  Geräte kommen. Ausgeschaltet – so ist es voreingestellt – bleiben Kontakte, die du in der App anlegst,
  importierst oder geteilt bekommst, zunächst nur in der App.

Dazu gilt:

- Ein Kontakt, den du am Gerät anlegst, ist von Anfang an bereitgestellt, unabhängig von der Einstellung
  für neue Kontakte.
- Nimmst du einen Kontakt von den Geräten, entfernen ihn die Geräte beim nächsten Abgleich. In der App
  bleibt er, wie er ist; er kommt nicht in den Papierkorb. Ändert ein Gerät ihn noch, bevor es davon
  erfahren hat, lehnt die App das ab.
- Fasst du Kontakte zusammen, von denen einer bereitgestellt ist, ist es auch der zusammengefasste.
- Kontakte, die beim Einführen dieser Auswahl schon im Adressbuch standen, sind bereitgestellt.
- Bei einem Kontakt, den jemand mit dir teilt, entscheidest du für deine Geräte selbst. Für die Geräte
  der anderen ändert das nichts.
- Ein Kontakt aus **Zuletzt gelöscht** kommt so zurück, wie er war.
- Der [Geburtstagskalender](#kalender) und die Bewertung von Mails hängen nicht davon ab.

## Geburtstagskalender abonnieren {#kalender}

Kalenderprogramme können die [Geburtstage](contacts#geburtstage) deiner Kontakte als Kalender abonnieren. Es
gelten dieselben Voraussetzungen wie für das Adressbuch: eingeschaltet, erreichbar über HTTPS.

1. **Einstellungen → Geräte → Geburtstagskalender:** Gib dem Abo einen Namen und wähle **Adresse erzeugen**.
2. Die App zeigt die Adresse **einmal**. Kopiere sie sofort.
3. Trage sie im Kalenderprogramm als abonnierten Kalender ein:
   - iPhone und iPad: Einstellungen → Apps → Kalender → Kalender-Accounts → Account hinzufügen → Andere →
     Kalenderabo hinzufügen.
   - Android: in einer Kalender-App, die Abos per Adresse (ICS, „Webcal“) kennt.
   - Mac: im Kalenderprogramm Ablage → Neues Kalenderabonnement.
   - Andere Programme, etwa eine Hausautomation: dort, wo sie einen Kalender über eine Adresse abonnieren
     (oft „Remote-Kalender“ oder „Internetkalender“ genannt). Eine Funktion, die nur eine Datei einliest,
     übernimmt den Stand einmal und aktualisiert ihn nicht.

Was du wissen solltest:

- Die Adresse enthält einen geheimen Schlüssel. Wer sie kennt, kann Namen und Geburtstage lesen – nichts
  ändern und nichts anderes sehen. Im Kalender stehen keine Telefonnummern, Anschriften oder Notizen.
- Die App schreibt den Schlüssel nicht in ihr Protokoll. Ein Webserver, der vor der App steht, protokolliert
  dagegen üblicherweise jede abgerufene Adresse, also auch diese. Wer dessen Protokolle lesen kann, kann das
  Abo lesen.
- Trägst du die Adresse bei einem Kalenderdienst im Netz ein statt im Gerät, ruft dieser Dienst sie ab und
  liest die Geburtstage mit.
- Jedes Abo hat seine eigene Adresse. **Entfernen** macht nur dieses Abo ungültig.
- Fragt das Gerät, wo es das Abo ablegen soll: Lokal auf dem Gerät ruft nur dieses Gerät die Adresse ab; du
  richtest es dann auf jedem Gerät einzeln ein. In einem Konto, das Geräte untereinander abgleicht, genügt
  einmal – dann ruft der Dienst dieses Kontos die Adresse ab.
- Mit Geburtsjahr gibt es je Jahr einen ganztägigen Eintrag mit dem Alter im Titel: für das vergangene, das
  laufende und die zwei folgenden Jahre. Ohne Geburtsjahr wiederholt sich ein Eintrag jährlich.
- Wie oft das Kalenderprogramm nachsieht, bestimmt es selbst; meist dauert es einige Stunden, bis eine
  Änderung dort ankommt. Mehr als 120 Abrufe in zehn Minuten je Abo beantwortet die App nicht.
- Welche Geburtstage im Kalender stehen, bestimmst du mit dem Schalter **Erinnern** beim Kontakt.
