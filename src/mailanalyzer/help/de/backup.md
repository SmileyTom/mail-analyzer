---
title: Backup
section: running
order: 20
keywords: [Backup, Sicherung, 7z, verschlüsselt, AES-256, Backup-Passwort, Wiederherstellungstest, Backup prüfen, Manifest, Archiv, wiederherstellen, Vollbackup, Datenbank, Einstellungen sichern]
summary: >-
  Die App sichert alle Mails deiner Postfächer jede Nacht in verschlüsselte 7z-Archive. Die lassen
  sich auch ohne die App öffnen – mit dem Backup-Passwort.
---

## So funktioniert das Backup {#ueberblick}

- Einmal täglich (Standard 03:00) schreibt die App alle Mails aller Ordner als `.eml`-Dateien in
  **7z-Archive mit AES-256-Verschlüsselung** – auch die Dateinamen darin sind verschlüsselt.
- Pro Postfach gibt es einen Ordner. Abgeschlossene Jahre landen in einem Archiv pro Jahr
  (`2024.7z`), das laufende Jahr in einem pro Monat (`2025-03.7z`). Am 1. Januar werden die
  Monate des Vorjahres zu einem Jahresarchiv zusammengefasst.
- Ein Archiv wird nur neu geschrieben, wenn sich sein Inhalt geändert hat – neue, verschobene
  oder gelöschte Mails. Das spart Zeit und Platz in der Cloud.
- Jede `.eml` ist byte-genau so, wie sie vom Server kam; auch Signaturen bleiben prüfbar.
- Mails, die auf dem Server gelöscht wurden, bleiben im Backup, im Unterordner `_deleted`.
- Auch das [Adressbuch](#adressbuch) jedes Benutzers wird gesichert.
- [Hochgeladene](upload) Mails kommen nicht ins Backup. Ein Postfach lässt sich mit „Im Backup
  sichern“ ausnehmen ([Postfächer](mailboxes#zugriff)).
- Einstellungen, Benutzer, Zugangsdaten und alles Weitere aus der Datenbank der App stehen nicht in
  diesen Archiven. Dafür gibt es das [Vollbackup der Installation](#vollbackup), das ein Admin
  zusätzlich einschalten kann.

## Das Adressbuch im Backup {#adressbuch}

Neben den Postfächern liegt je Benutzer ein Ordner `_contacts`. An jedem Tag, an dem sich am
[Adressbuch](contacts), an den Tags der Mails oder an den gespeicherten Suchen etwas geändert hat, kommt
ein Archiv `JJJJ-MM-TT.7z` dazu. Die Archive der letzten 30 Tage bleiben, davor ein Jahr lang das letzte
je Monat; die beiden neuesten bleiben immer.

| Datei im Archiv | Inhalt |
|---|---|
| `contacts.vcf` | alle Kontakte als vCard mit Fotos, für jedes Adressbuch-Programm |
| `contacts.json` | die Datei von [Einstellungen → Export & Import](/settings?tab=transfer): Kontakte mit Tags, erwarteter Bestätigung und Domains, dazu die Tags der Mails und gespeicherte Suchen |
| `trash.json` | der [Papierkorb](contacts#papierkorb) des Adressbuchs, zum Nachschlagen |

Zurückholen: `contacts.json` unter Einstellungen → Export & Import einspielen, danach `contacts.vcf` im
Adressbuch [importieren](contacts#import); das bringt die Fotos. **Backup prüfen** nimmt auch das
neueste Archiv jedes Adressbuchs: Es wird vollständig getestet, und beide Dateien darin werden gelesen.

## Einschalten {#einschalten}

Am einfachsten im Einrichtungsassistenten. Später unter
[Einstellungen → Backup](/settings?tab=backup) (nur Admins):

- **Verschlüsseltes Backup aller Postfächer** einschalten,
- **Täglich um** – die Uhrzeit,
- **Zielordner (im Container)** – wohin die Archive geschrieben werden.

[[warn]]
Der Zielordner muss ein Ordner sein, der aus dem Container auf deinen Rechner eingebunden ist –
sonst geht das Backup mit dem Container verloren. Wie das geht, zeigt der Assistent im Schritt
„Backup“ (etwa ein Ordner in iCloud Drive oder OneDrive).
[[/warn]]

## Das Backup-Passwort {#passwort}

**Ohne das Backup-Passwort lässt sich das Backup nicht öffnen** – nicht einmal die Dateinamen
sind sichtbar. Bewahre es im Passwortmanager auf.

- Im Assistenten erzeugt die App ein Passwort. Speichere es und tippe zur Kontrolle die letzten
  vier Zeichen ein.
- Unter **Backup-Passwort** änderst du es: mindestens 16 Zeichen, **zweimal eingeben**
  („Neues Backup-Passwort“ und „Passwort wiederholen“), dann **Backup-Passwort ändern**. Zuerst im
  Passwortmanager speichern, dann eintragen. Gespeichert wird erst nach Bestätigung – so wird kein
  Tippfehler zum Passwort aller Archive.
- Nach einer Änderung schreibt der nächste Lauf alle Archive der Postfächer mit dem neuen Passwort neu.
  Vom [Adressbuch](#adressbuch) bekommt das neueste Archiv das neue Passwort; die älteren behalten das,
  mit dem sie geschrieben wurden.

### Eigenes Passwort bei mehreren Benutzern {#eigenes-passwort}

Nutzen mehrere Personen die Installation, kann jede unter **Mein Backup** ein eigenes
Backup-Passwort setzen. Die Archive ihrer Postfächer und ihres Adressbuchs öffnet dann nur,
wer dieses Passwort kennt. Ein Admin sieht es in der App nicht. Die App speichert es verschlüsselt,
um die Archive jede Nacht schreiben zu können: Wer den Rechner der App betreibt, kann es aus der
Datenbank und dem Schlüssel der App gewinnen, ebenso wer ein Vollbackup samt dessen Passwort hat.
Ohne das Passwort sind diese Mails im Backup
verloren. Ihre Archive liegen im Backup-Ordner unter `users/<Name>/`.

Das eigene Passwort schützt diese Archive, nicht das [Vollbackup der Installation](#vollbackup):
Ist es eingeschaltet, enthält es die Daten aller Benutzer und lässt sich mit dem Passwort des
Vollbackups öffnen. Ob es eingeschaltet ist, steht unter **Mein Backup**.

## Status und Wiederherstellungstest {#wiederherstellungstest}

Auf der [Statusseite](status#backup) siehst du Zielordner, letzten und nächsten Lauf, die letzte
Prüfung und pro Postfach Archive, Mails, Größe und wann zuletzt geschrieben wurde.

- **Jetzt sichern** startet einen Lauf sofort (innerhalb von etwa 10 Sekunden).
- **Backup prüfen**: Pro Postfach testet die App ein zufälliges Archiv vollständig, entschlüsselt
  einige Mails und vergleicht sie mit den Originalen. Dazu liest sie das neueste Archiv jedes
  Adressbuchs und prüft das neueste Vollbackup.
- **Originale zurückholen** holt Originale von Mails, die in der App fehlen, aus den Archiven.
- **Wiederherstellungstest** spielt das neueste Vollbackup zur Probe ein
  ([mehr dazu](#vollbackup-pruefen)).

**Nach jedem täglichen Lauf prüft die App von selbst** – du musst die Knöpfe nicht drücken. Zwei
Schalter unter Einstellungen → Backup steuern das, beide sind eingeschaltet:

- **Backups nach jedem Lauf prüfen**: dieselbe Prüfung wie der Knopf **Backup prüfen** – Postfächer,
  Adressbücher und, falls eingeschaltet, das Vollbackup.
- **Wiederherstellungstest nach jedem Lauf**: danach wird das neueste
  [Vollbackup](#vollbackup-pruefen) zur Probe vollständig eingespielt. Das dauert einige Minuten und
  braucht vorübergehend etwa so viel Platz wie die Datenbank.

So zeigt die Statusseite jeden Morgen den Stand der letzten Nacht. Ist ein Schalter eingeschaltet
und das Ergebnis trotzdem älter als zwei Tage, sagt die Statusseite das. Ist ein Schalter
ausgeschaltet, steht dort „wird nicht automatisch geprüft“, und es zählt das Ergebnis vom letzten
Mal, als jemand den Knopf gedrückt hat. Ein Lauf, den du mit **Jetzt sichern** selbst startest,
zieht keine Prüfung nach sich.

Warnungen erscheinen dort, wenn der Backup-Dienst sich nicht meldet, der letzte Lauf
fehlgeschlagen ist, das letzte erfolgreiche Backup älter als einen Tag ist oder die Prüfung
Fehler gefunden hat.

**Der Punkt am Status-Symbol** in der Menüleiste zeigt Admins den Zustand aller Backups auf einen
Blick – Mails, Adressbücher und, falls eingeschaltet, das Vollbackup:

| Punkt | Bedeutung |
|---|---|
| grün mit Haken | letzter Lauf ohne Fehler und nicht älter als ein Tag, letzte Prüfung bestanden |
| gelb mit Ausrufezeichen | einen Blick wert: letzter Lauf älter als ein Tag, noch nie geprüft, Vollbackup eingeschaltet, aber noch keines geschrieben, Prüfung oder Wiederherstellungstest älter als zwei Tage, obwohl sie nach jedem Lauf folgen sollen, Originale fehlen in der App, oder ein Postfach lässt sich gerade weder prüfen noch abrufen |
| rot mit Kreuz | etwas ist nicht gesichert: Lauf fehlgeschlagen, Postfach oder Vollbackup nicht geschrieben, Prüfung mit Fehlern bei einem Postfach, einem Adressbuch oder dem Vollbackup, Wiederherstellungstest fehlgeschlagen, Backup-Dienst meldet sich nicht |
| grau | Backup ausgeschaltet, oder die Anzeige ist veraltet |

Die Zahl am Punkt sagt, wie viele Dinge nicht in Ordnung sind; fährst du darüber, stehen sie da.
Bei Gelb und Rot führt ein Klick direkt zum Backup-Bereich. Ein ausgeschaltetes Vollbackup ist eine
Entscheidung und färbt den Punkt nicht.

**Die Seite hält sich selbst aktuell:** Der Backup-Bereich lädt sich alle 60 Sekunden neu, und alle
5 Sekunden, solange etwas läuft oder angefordert ist. Am Kopf steht, von wann der Stand ist. Kann
die Seite länger nicht nachladen – du bist abgemeldet, die App startet neu –, hebt sie das hervor
und der Punkt wird grau, damit ein altes Grün nicht beruhigt.


[[shot:backup-status|Der Backup-Bereich der Statusseite: Zielordner, letzter Lauf, letzte Prüfung, Vollbackup mit Wiederherstellungstest und die Knöpfe]]

## Vollbackup der Installation {#vollbackup}

Die Archive der Postfächer sichern die Mails. Alles andere steht in der Datenbank der App: die
Benutzer und ihre Anmeldefaktoren, die eingerichteten Postfächer mit ihren Zugangsdaten, alle
Einstellungen, Tags, gespeicherte Suchen, Adressbücher, die Schlüssel für verschlüsselte Mails,
die Ergebnisse der Analyse und der Verlauf. Das **Vollbackup der Installation** sichert das
zusätzlich. Es ist ausgeschaltet, bis ein Admin es unter
[Einstellungen → Backup](/settings?tab=backup#backup-full) einschaltet.

- Bei jedem Backup-Lauf entsteht im Backup-Ordner unter `_installation` ein Archiv
  `JJJJ-MM-TT_HHMM.7z` – 7z mit AES-256, auch die Dateinamen darin sind verschlüsselt.
- Darin sind die ganze Datenbank, der Schlüssel der App (`secret.key`, er entschlüsselt die in der
  App gespeicherten Passwörter), die Datei `config.yaml` und die Einstellungen aus der Umgebung,
  die keine Geheimnisse sind.
- Nicht darin sind die Originale der Mails (sie stehen in den Archiven der Postfächer), die Dateien
  von [Shuttle](shuttle) und die Länder- und Netzdaten (die lädt die App neu).
- Anders als die Archive der Postfächer lässt sich ein Vollbackup nur mit dieser App zurückspielen,
  im Einrichtungsassistenten einer neuen Installation ([Nach einem Ausfall](#ausfall)).

### Wer es lesen kann {#vollbackup-inhalt}

[[warn]]
Das Vollbackup enthält die Daten **aller** Benutzer: Mailtexte, die Zugangsdaten der Postfächer,
Anmeldefaktoren, Schlüssel und bei Shuttle Dateinamen, Beteiligte, Nachrichtentexte und die Schlüssel der Dateien. Wer das
Passwort des Vollbackups kennt, kann alles darin lesen – auch die Daten von Benutzern mit eigenem
Backup-Passwort.
[[/warn]]

Deshalb entscheidet ein Admin, ob es geschrieben wird, und jeder Benutzer sieht unter
**Mein Backup**, ob es eingeschaltet ist.

### Das Passwort des Vollbackups {#vollbackup-passwort}

Das Vollbackup hat ein **eigenes Passwort**, getrennt von dem der Postfach-Archive: Es enthält den
Schlüssel der App und damit alle gespeicherten Zugangsdaten.

- **Passwort erzeugen** macht eines mit 64 Zeichen und zeigt es einmal an. Speichere es im
  Passwortmanager, bestätige das und tippe die letzten vier Zeichen ein – erst dann gilt es.
- Unter **Ein eigenes Passwort eintragen** kannst du stattdessen eines vorgeben (mindestens
  16 Zeichen, zweimal eingeben).
- Solange keines gesetzt ist, wird kein Vollbackup geschrieben; die Statusseite sagt das.
- Nach einer Änderung behalten ältere Vollbackups das Passwort, mit dem sie geschrieben wurden.
  Bewahre ein früheres auf, solange solche Archive im Backup-Ordner liegen.
- Geht das Passwort verloren, lässt sich das Vollbackup nicht öffnen. Die Archive der Postfächer
  sind davon nicht betroffen.

### Wie viele bleiben {#vollbackup-aufbewahrung}

Die Datenbank ändert sich täglich, deshalb entsteht bei jedem Lauf ein neues Vollbackup. Es
bleiben: von jedem der letzten 7 Tage das neueste, davor von jeder Woche das neueste für 4 Wochen,
davor von jedem Monat das neueste für 3 Monate. Die drei Zahlen lassen sich einstellen. Die
beiden neuesten Vollbackups bleiben immer, auch wenn das Backup länger nicht lief.

Schaltest du das Vollbackup aus, bleiben die schon geschriebenen Archive liegen.
**Vorhandene Vollbackups entfernen** löscht sie aus dem Backup-Ordner.

### Prüfen {#vollbackup-pruefen}

**Backup prüfen** auf der [Statusseite](status#backup) nimmt auch das neueste Vollbackup: Die App
testet das Archiv vollständig und vergleicht jede Tabelle darin mit Prüfsumme und Zeilenzahl aus
dem Archiv selbst. Das zeigt, dass es lesbar, vollständig und unverändert ist. Ein
Wiederherstellungstest ist das nicht: Ob sich der Stand in eine Datenbank einspielen lässt, prüft
dieser Schritt nicht.

Das prüft der **Wiederherstellungstest** auf der Statusseite: Die App spielt das neueste
Vollbackup zur Probe vollständig ein – Schema, jede Zeile, Zähler, die Schritte bis zum Stand
dieser Version – in einen eigenen Bereich der Datenbank und entfernt ihn danach wieder. An der
Installation ändert sich nichts, und es wird kein Schlüssel geschrieben. Der Test dauert einige
Minuten und braucht vorübergehend etwa so viel Platz wie die Datenbank. Er nimmt nur ein
Vollbackup, das auf dem Rechner liegt.

### Nach einem Ausfall: zurückspielen {#ausfall}

Ein Vollbackup lässt sich in eine **neue, leere Installation** zurückspielen – nicht in eine, die
schon Mails, Postfächer oder Kontakte hat – und nur in dieselbe Art von Datenbank, aus der es stammt
(PostgreSQL oder SQLite).

1. Installiere die App neu, in derselben oder einer neueren Version als die alte. Eine ältere
   Version lehnt das Backup ab und nennt die Version, die es braucht.
2. Öffne den Einrichtungsassistenten und wähle auf der ersten Seite
   **Aus einem Vollbackup wiederherstellen**. Hast du die Installation mit ihren alten Dateien
   (`config.yaml`) wieder aufgebaut, startet der Assistent nicht von selbst: Öffne dann auf dem
   Rechner, auf dem die App läuft, `http://localhost:8080/setup?step=restore`. Das geht, solange die
   Installation leer ist – ohne Anmeldung, Mails, Postfächer in der App und Kontakte – und nur von
   diesem Rechner aus. Mit `MA_SETUP=off` oder `MA_AUTH_PASSWORD` in der Umgebung ist der Weg zu;
   nimm sie für die Wiederherstellung heraus.
3. Wähle das Archiv aus dem Backup-Ordner (`_installation/JJJJ-MM-TT_HHMM.7z`) und gib das
   **Passwort des Vollbackups** ein. Die App zeigt, was sie gefunden hat: Stand, Version, Zahl
   der Benutzer, Postfächer und Mails.
4. **Jetzt wiederherstellen** spielt den Stand ein. Das dauert je nach Größe einige Minuten;
   die App zeigt so lange nur eine Seite mit dem Fortschritt.
5. Danach zeigt die App, wie es weitergeht, und die Einstellungen aus der Umgebung der alten
   Installation (`.env`), die du selbst wieder setzen musst. Starte die App einmal neu.
6. Melde dich mit den Anmeldedaten der alten Installation an.

Was du wissen solltest:

- **Passkeys** funktionieren nur, wenn die App wieder unter derselben Adresse läuft. Passwort,
  Einmalcode und Wiederherstellungscodes gehen immer.
- **Alle Sitzungen enden.** Jeder Benutzer meldet sich neu an.
- **Nichts wird doppelt ausgeführt.** Eine Mail, die beim Schreiben des Backups auf den Versand
  wartete, wird nicht gesendet; ihr Entwurf ist wieder offen. Eine Aktion im Postfach, die noch
  ausstand, wird nicht nachgeholt.
- **Seither gelöschte Mails** erscheinen nach dem nächsten Abgleich unter „Auf Server gelöscht“.
- **Die Originale der Mails** sind nicht im Vollbackup. Die App kennt nach dem Zurückspielen alle
  Mails mit Text, Analyse und Tags; für Anhänge, Quelltext und eine erneute Analyse braucht sie die
  Originale aus den Archiven der Postfächer – siehe [Originale zurückholen](#originale). Solange
  sie fehlen, lässt die App die vorhandenen Archive unverändert und meldet die Postfächer als
  nicht gesichert.
- **Dateien von Shuttle** sind nicht im Backup. Sendungen, deren Dateien fehlen, entfernt die
  App und vermerkt das im Verlauf.
- Läuft die neue Installation mit einem Schlüssel aus der Umgebung (`MA_SECRET_KEY`), muss es
  der der alten sein; sonst lehnt die App das Backup ab.
- Hinter einem Reverse Proxy mit Größengrenze schlägt das Hochladen fehl. Öffne die App dann
  direkt auf dem Rechner, auf dem sie läuft.

### Originale zurückholen {#originale}

**Originale zurückholen** auf der [Statusseite](status#backup) holt die Originale der Mails aus
den Archiven der Postfächer zurück in die App. Gedacht ist das für die Zeit nach dem
Zurückspielen eines Vollbackups oder nach dem Verlust des Datenordners.

- Geholt wird nur, was die App kennt und was ihr fehlt. Was schon da ist, bleibt unberührt; der
  Lauf lässt sich beliebig oft wiederholen.
- Jede Mail wird mit ihrer Prüfsumme verglichen, bevor sie abgelegt wird. Was nicht passt, wird
  nicht übernommen und gezählt.
- Der Backup-Ordner muss in der neuen Installation eingebunden sein und **vollständig auf dem
  Rechner liegen**. Archive, die nur im Cloud-Speicher liegen, überspringt der Lauf und nennt sie;
  lade den Ordner auf den Rechner und starte ihn noch einmal.
- Die Passwörter der Archive kommen mit dem Vollbackup zurück, auch eigene Backup-Passwörter von
  Benutzern. Eingeben musst du nichts.
- **Was die Archive nicht enthalten**, etwa Mails, die nach dem letzten Backup-Lauf eingegangen
  sind, sucht danach der nächste Abgleich jedes Postfachs auf dem Mailserver. Übernommen wird eine
  Mail nur, wenn der Server sie Byte für Byte so ausliefert, wie die App sie kannte. Die
  Statusseite zeigt, wie viele so zurückkamen.
- Hochgeladene Mails sind in keinem Archiv und auf keinem Mailserver und kommen so nicht zurück.
- Im Aufbau mit getrennten Containern braucht der Backup-Dienst dafür Schreibrecht auf den Ordner
  der Originale (`data/raw`); die mitgelieferte `docker-compose.yml` gibt es ihm. Sonst meldet der
  Lauf, dass er nicht schreiben darf.

## Backup-Ordner in einem Cloud-Speicher {#cloud}

Liegt der Zielordner in einem Ordner, den ein Cloud-Speicher mit deinem Rechner abgleicht, sind die
Archive auch außerhalb des Rechners vorhanden. Viele dieser Dienste können Dateien vom Rechner
nehmen, um Platz zu sparen: Die Datei bleibt im Ordner sichtbar, ihr Inhalt liegt aber nur noch in
der Cloud und wird erst beim Öffnen wieder geladen. Das Backup kommt damit zurecht.

- **Sichern geht weiter.** Neue und geänderte Archive schreibt die App als neue Datei und ersetzt
  damit die alte. Dazu muss die alte nicht auf dem Rechner liegen.
- **Geprüft werden nur Archive, die auf dem Rechner liegen.** Die App lädt nichts aus der Cloud
  nach. Meist sind das die zuletzt geschriebenen Archive. Liegt von einem Postfach gerade keines
  auf dem Rechner, steht dort „Nicht geprüft“ – das ist kein Fehler, sagt aber auch nichts über
  diese Archive aus.
- **Ältere Archive prüfen:** Lade den Ordner des Postfachs im Cloud-Speicher wieder auf den
  Rechner und starte dann **Backup prüfen**.
- **Alles prüfbar halten:** Stelle im Cloud-Speicher ein, dass der Backup-Ordner dauerhaft auf dem
  Rechner bleibt. Das kostet den Platz der Archive auf der Platte.

Unter [Einstellungen → Backup](/settings?tab=backup) erscheint für Admins ein Hinweis, sobald die
App Archive findet, die nicht auf dem Rechner liegen. Mit **Verstanden** verschwindet er.

[[details:Für Fachleute]]
Ob eine Datei auf dem Rechner liegt, erkennt die App daran, dass sie dort weniger Platz belegt, als
sie groß ist. Der Name des Ordners spielt dafür keine Rolle.
[[/details]]


**Nicht geprüft heißt nicht unsicher.** Liegen alle Archive eines Postfachs nur im Cloud-Speicher,
kann die Prüfung sie nicht lesen. Die Tabelle sagt dann „nicht geprüft“ und wann das Postfach
zuletzt geprüft wurde. Der Punkt am Status-Symbol bleibt grün, solange das Postfach ohne Fehler
abgerufen wird: Der letzte Lauf hat dann alles gesehen, was es gibt, und die Archive wurden beim
Schreiben getestet. Schlägt der Abruf länger fehl, wird der Punkt gelb, weil niemand weiß, ob im
Postfach etwas Neues liegt. Was die App nicht sehen kann: ob eine Datei im Cloud-Speicher seit dem
Schreiben beschädigt wurde. Wer das ausschließen will, lässt den Backup-Ordner dauerhaft auf dem
Rechner liegen – die meisten Cloud-Speicher haben dafür eine Einstellung je Ordner.

## Inhalt eines Archivs und Manifest {#manifest}

Im Archiv liegen die Mails nach Ordnern sortiert (`INBOX/2025-03-14T10-22-05_3f9a1c2e.eml`),
gelöschte unter `_deleted/`, und eine Datei **`manifest.csv`**. Das Manifest listet jede Mail mit
Pfad, Datum, Absender, Empfänger, Betreff, Ordner, Message-ID, Prüfsumme (SHA-256) und Status.

- `headers_only=yes` heißt: Die Mail war zu groß, im Archiv stehen nur ihre Kopfzeilen; vollständig
  liegt sie nur auf dem Mailserver.
- Werte, die eine Tabellenkalkulation als Formel ausführen würde, sind entschärft – du kannst das
  Manifest gefahrlos öffnen.
- Sehr lange Ordnernamen werden gekürzt und mit einer kurzen Prüfsumme eindeutig gemacht.

Zusätzlich gibt es pro Postfach `_index.7z` mit einer Liste, welche Mail in welchem Archiv liegt,
und im Backup-Ordner eine `README.txt` mit dieser Anleitung auf Deutsch und Englisch.

## Archive öffnen {#oeffnen}

Mit dem Backup-Passwort und einem 7z-Programm:

- **macOS:** Keka oder The Unarchiver (Doppelklick), oder im Terminal `7zz x 2024.7z`,
- **Windows:** 7-Zip,
- **iPhone/iPad:** die Dateien-App mit einer 7z-fähigen App.

Die `.eml`-Dateien öffnet jedes Mail-Programm. Jede einzelne Mail lässt sich entpacken, ohne den
Rest auszupacken.
