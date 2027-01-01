---
title: Verschlüsselt mailen – deine Schlüssel
section: running
order: 35
keywords: [Verschlüsselung, verschlüsseln, OpenPGP, PGP, Schlüssel, Schlüsselbund, Notfall-Code, Passkey, PRF, streng, Notfallzugang, Autocrypt, Fingerabdruck, Post-Quanten, S/MIME, Import, Export, Thunderbird, Web Key Directory, WKD, Keyserver, keys.openpgp.org, bestätigen, Apple Mail, iPhone]
summary: >-
  Die App erzeugt für jede deiner Absenderadressen einen OpenPGP-Schlüssel. Damit lesen und
  schreiben Benutzer dieser App untereinander verschlüsselt – in der einfachen Ansicht ganz ohne
  eigenes Zutun.
---

## In einem Satz {#kurz}

Ist die Verschlüsselung eingeschaltet, hat jede deiner Adressen einen eigenen Schlüssel, und Mails
zwischen den Benutzern dieser App sind unterwegs und beim Anbieter des Postfachs unlesbar.

## Wie im Alltag {#alltag}

Dein öffentlicher Schlüssel ist ein offenes Vorhängeschloss, das du jedem gibst. Wer dir schreibt,
schließt die Mail damit ab. Aufschließen kann nur dein privater Schlüssel – und der liegt gut
verwahrt in deinem **Schlüsselbund** in der App.

## In der einfachen Ansicht {#einfach}

Es gibt nichts zu tun. Bei der Anmeldung mit Passwort legt die App deinen Schlüsselbund an und
erzeugt für jede Absenderadresse einen Schlüssel. Unter **Einstellungen → Verschlüsselung** steht
dann nur ein Satz mit Häkchen.

[[shot:encryption-ready|Einstellungen → Verschlüsselung in der einfachen Ansicht: eingerichtet, dazu der Hinweis, wo sich verschlüsselte Mails lesen lassen]]

Den öffentlichen Schlüssel kennen alle Benutzer dieser App automatisch. Andere Programme lernen ihn
aus deinen Mails (Autocrypt), wenn der Admin das eingeschaltet hat.

## Verschlüsselte Mails lesen {#lesen}

Öffnest du eine verschlüsselte Mail, entschlüsselt die App sie in diesem Moment – nur für dich und
nur in deiner Sitzung. Über dem Text steht dann **🔒 Entschlüsselt** und, wenn die Mail signiert
ist, ob die Signatur passt und ob der Schlüssel des Absenders bestätigt ist (Benutzer dieser App
und Schlüssel aus dem Web Key Directory gelten als bestätigt).

- Gespeichert wird davon nichts; die verschlüsselte Mail bleibt unverändert im Archiv und im
  Backup. Nur wenn der Admin **Entschlüsselten Text für die Suche speichern** eingeschaltet hat,
  merkt sich die App Betreff und Text für deine Suche – nie bei strengem Schutz. Die zweite Ausnahme
  schaltest du selbst ein: den [Betreff schon in der Mailliste](#betreff-liste).
- **Inhalte von außen** (Bilder, Schriften) lädt eine entschlüsselte Mail nie nach.
- Ein geschützter Betreff ([RFC 9788](e2e#hinweise)) ersetzt das „...“ (oder „[...]“), das unterwegs zu sehen war.

[[shot:mail-encrypted|Eine entschlüsselte Mail: das Schloss neben dem Betreff, über dem Text „Entschlüsselt“ und der Stand der Signatur]]

Die App entschlüsselt **nicht**, wenn das gefährlich wäre: bei Mails ohne Integritätsschutz, bei
PGP-Text in HTML und wenn der verschlüsselte Teil zwischen fremden Teilen steckt – so arbeiten
[EFAIL-Angriffe](e2e#hinweise), die entschlüsselten Text über einen Link nach außen schicken.

Weitere Hinweise über dem Text:

| Hinweis | Bedeutung |
|---|---|
| Entsperre deine Schlüssel | strenger Schutz, in dieser Sitzung noch nicht entsperrt |
| Für dich sind noch keine Schlüssel eingerichtet | Verschlüsselung einrichten (Einstellungen → Verschlüsselung) |
| für einen Schlüssel verschlüsselt, den du hier nicht hast | die Mail ging an einen anderen Schlüssel, z. B. aus einem anderen Programm |
| mit S/MIME verschlüsselt | zum Lesen braucht es dein [S/MIME-Zertifikat](#smime) |

### Betreff schon in der Mailliste {#betreff-liste}

Steht bei einer verschlüsselten Mail unterwegs nur „...“ als Betreff, zeigt die Mailliste
**Verschlüsselter Betreff**, bis du die Mail öffnest. Mit **Einstellungen › Verschlüsselung ›
Mailliste › Geschützte Betreffs in der Mailliste zeigen** steht der Betreff schon in der Liste. Der
Schalter ist aus, bis du ihn einschaltest.

- Die App entschlüsselt solche Mails dann, sobald sie in einer Liste erscheinen – nicht erst, wenn du
  sie öffnest. Die Liste erscheint sofort, die Betreffs folgen kurz danach.
- Der Betreff ist damit am Bildschirm zu lesen, auch für jemanden, der dir über die Schulter schaut.
  Unterwegs bleibt er geschützt.
- Gespeichert wird nur der Betreff, versiegelt mit dem Schlüssel deines Schlüsselbunds – nicht der
  Text und keine Anhänge. Lesbar ist er nur, solange dein Schlüsselbund geöffnet ist; bei strengem
  Schutz also nur, während du angemeldet bist und ihn entsperrt hast.
- Die Suche findet diesen Betreff nicht, und KI-Assistent, MCP und Benachrichtigungen sehen weiter
  nur „...“.
- Mails über 5 MB entschlüsselt die App dafür nicht von sich aus: Sie zeigen den Betreff in der
  Liste, nachdem du sie einmal geöffnet hast.
- Schaltest du wieder aus, löscht die App die gespeicherten Betreffs.

Der Admin kann das für alle sperren (**Benutzer dürfen geschützte Betreffs in der Mailliste zeigen**).

## Verschlüsselt senden {#senden}

Beim Schreiben steht unter dem Betreff, was beim Senden passiert:

| Anzeige | Bedeutung |
|---|---|
| 🔒 Wird verschlüsselt gesendet | für alle Empfänger ist ein Schlüssel bekannt |
| 🔓 Nicht alle Empfänger haben einen Schlüssel | die Mail geht lesbar hinaus, wie bisher |
| ⚠ Verschlüsselt senden geht nicht | du hast „Verschlüsseln“ gewählt, aber ein Schlüssel fehlt – die Mail wird **nicht** gesendet, bis du **Ohne Verschlüsselung senden** wählst oder den Empfänger entfernst |
| 🔓 … unbestätigt / anderer Schlüssel | ein Schlüssel ist da, aber automatisch wird erst nach dem [Bestätigen](#bestaetigen) verschlüsselt – **Doch verschlüsseln** verschlüsselt diese eine Mail trotzdem |
| ohne Verschlüsselung ist hier nicht erlaubt | der Admin lässt unverschlüsselte Mails nicht zu, wenn für alle Empfänger ein Schlüssel bekannt ist ([Ausnahmen](#ausnahmen)) |

[[shot:compose-encrypted|Antwort auf eine verschlüsselte Mail: „Wird verschlüsselt gesendet“, darunter der Weg zum Fingerabdruck]]

In der einfachen Ansicht entscheidet die App allein: Haben alle Empfänger einen Schlüssel, wird
verschlüsselt, sonst nicht. In der Expertenansicht wählst du daneben **Automatisch verschlüsseln**,
**Verschlüsseln**, **Nur signieren** oder **Nicht verschlüsseln**. Eine Antwort auf eine
verschlüsselte Mail ist von selbst auf „Verschlüsseln“ gestellt.

Woher die App die Schlüssel der Empfänger kennt, in dieser Reihenfolge:

1. **Benutzer dieser App** – immer, über alle ihre Postfächer.
2. **Autocrypt oder angehängter Schlüssel** – aus der neuesten Mail dieser Adresse, deren
   DMARC-Prüfung bestanden hat oder die eine gültige DKIM-Signatur *ihrer eigenen* Domain trägt:
   der Schlüssel aus der Kopfzeile „Autocrypt“ oder – wie es viele OpenPGP-Programme und
   -Erweiterungen machen – ein angehängter öffentlicher Schlüssel, wenn genau ein angehängter Schlüssel zu der
   Adresse passt. Einen Schlüssel aus einer ungeprüften Mail könnte jeder untergeschoben haben; eine
   DKIM-Signatur einer *fremden* Domain beweist nichts über den Absender.
3. **Web Key Directory** der Domain des Empfängers – wenn der Admin „OpenPGP-Schlüssel per WKD
   laden“ eingeschaltet hat: beim Schreiben für Empfänger ohne einen der Schlüssel oben (die Domain
   erfährt dabei, dass jemand an diese Adresse schreibt) und im Hintergrund für Absender signierter
   Mails.
4. **keys.openpgp.org** – nur, wenn der Admin die Suche eingeschaltet hat, nur beim Schreiben und
   nur für Empfänger ohne einen der Schlüssel oben. Die Adresse des Empfängers geht dabei an
   keys.openpgp.org. Der Dienst gibt einen Schlüssel nur heraus, wenn sein Inhaber die Adresse per
   Mail bestätigt hat; ein Treffer gilt hier trotzdem als **unbestätigt**. Ist der Dienst gerade
   nicht erreichbar, prüft die App später noch einmal.

Gut zu wissen:

- Jede verschlüsselte Mail ist auch für deinen eigenen Schlüssel verschlüsselt – die Kopie unter
  „Gesendet“ bleibt für dich lesbar.
- Verschlüsselte Mails sind immer auch **signiert**: Der Empfänger sieht, dass sie von dir kommt
  und unverändert ist.
- Hat der Admin es so eingestellt, steht unterwegs statt des **Betreffs** nur „...“ – lesbar ist er
  erst nach dem Entschlüsseln ([RFC 9788](e2e#hinweise)). Absender, Empfänger und Datum bleiben
  sichtbar – sonst käme die Mail nicht an.
- Mit **Blindkopie (Bcc)** wird nicht automatisch verschlüsselt: An der verschlüsselten Mail ließe
  sich erkennen, für wie viele und welche Schlüssel sie verschlüsselt ist. Wählst du ausdrücklich
  „Verschlüsseln“, steht die Blindkopie trotzdem nie im geschützten Teil – das Schreibfenster weist
  darauf hin, dass alle Empfänger die Anzahl der Schlüssel sehen.
- **Entwürfe** liegen unverschlüsselt in der Datenbank der App, wie bisher. Verschlüsselt wird beim
  Senden.
- Bei strengem Schutz und gesperrten Schlüsseln bittet die App vor dem Senden ums Entsperren.

### Verborgener Betreff und Spam-Filter {#spam}

Manche Anbieter stufen eine Mail als Spam ein, wenn **beides** zutrifft: nur verschlüsselter Inhalt
**und** verborgener Betreff. Das gilt unabhängig vom Mailprogramm, mit dem sie geschrieben wurde. Mit lesbarem Betreff oder unverschlüsselt kommt dieselbe Mail im Posteingang an. Ob
sie dann im Spam-Ordner landet, hängt zusätzlich vom Postfach des Empfängers ab.

Was hilft:

- Der Empfänger legt dich als Kontakt bzw. sicheren Absender an.
- Der Admin schaltet „Betreff mit verschlüsseln“ aus – der Betreff ist dann unterwegs lesbar, der
  Text bleibt verschlüsselt.

### Ohne Verschlüsselung senden – und Ausnahmen {#ausnahmen}

Manche Empfänger haben einen Schlüssel, lesen ihre Mail aber auch auf einem Gerät ohne OpenPGP
(zum Beispiel mit einer Mail-App ohne OpenPGP auf dem Handy). Dafür gibt es zwei Wege, die der Admin einzeln erlauben kann:

- **Pro Mail:** „Ohne Verschlüsselung senden“ unter dem Betreff (Expertenansicht: „Nicht
  verschlüsseln“ oder „Nur signieren“).
- **Pro Absenderadresse:** In der Expertenansicht unter **Einstellungen → Verschlüsselung →
  Automatisch verschlüsseln je Absenderadresse** lässt sich das automatische Verschlüsseln für
  einzelne eigene Adressen abschalten. Lesen, Signieren und „Verschlüsseln“ pro Mail bleiben.

Erlaubt der Admin das nicht, wird immer verschlüsselt, sobald für alle Empfänger ein Schlüssel
bekannt ist – auch für Admins. Gespeicherte Ausnahmen bleiben dann stehen, gelten aber nicht.

### Schlüssel bestätigen {#bestaetigen}

Ein Schlüssel ist nur so gut wie die Gewissheit, dass er wirklich dem Empfänger gehört. Die App
unterscheidet:

| Stufe | Woher | Automatisch verschlüsseln |
|---|---|---|
| automatisch bestätigt | Benutzer dieser App | ja |
| von der Domain bestätigt | Web Key Directory | ja |
| unbestätigt | Autocrypt oder angehängter Schlüssel | ja (so ist Autocrypt gedacht) |
| unbestätigt | keys.openpgp.org | erst nach dem Bestätigen |
| von dir bestätigt | du hast den Fingerabdruck verglichen | ja |
| ⚠ anderer Schlüssel als der bestätigte | der Schlüssel hat sich geändert | erst nach erneutem Bestätigen |

Ein Schlüssel der App kommt erst ins Verzeichnis der anderen Benutzer, wenn sich das Postfach der
Adresse mindestens einmal bei seinem Server angemeldet hat, und nie für eine Adresse, für die schon
ein anderer Benutzer einen Schlüssel hat. Hast du den Fingerabdruck eines Benutzers dieser App
verglichen, gilt dein Vergleich auch gegenüber dem Verzeichnis: Steht dort später ein anderer
Schlüssel, verschlüsselt die App erst nach erneutem Bestätigen automatisch.

**So bestätigst du einen Schlüssel:** Beim Schreiben, im Reiter **Verschlüsselung** einer Mail oder
am Kontakt im Adressbuch auf **Fingerabdruck prüfen** gehen. Die App zeigt den Fingerabdruck in
Vierergruppen und als QR-Code. Frag die Person über einen zweiten Weg – Telefon, persönlich,
Messenger, nicht per Mail – nach ihrem Fingerabdruck. Stimmen alle Gruppen überein, **Stimmt
überein** wählen. Die Bestätigung gilt nur für dich: Signiert die Person mit diesem Schlüssel,
zeigt die App bei dir „signiert“ mit Häkchen. Die Ampel bleibt für alle Benutzer gleich.

[[shot:peer-fingerprint|Fingerabdruck prüfen: Vierergruppen, QR-Code und „Stimmt überein“]]

Wo die andere Person ihren Fingerabdruck findet:

- **Thunderbird:** Konten-Einstellungen → Ende-zu-Ende-Verschlüsselung → Schlüssel-Eigenschaften
- **Proton Mail:** Einstellungen → Verschlüsselung und Schlüssel
- **Diese App:** Einstellungen → Verschlüsselung → Deine Schlüssel

Ändert sich später der Schlüssel einer bestätigten Adresse, warnt die App und verschlüsselt nicht
mehr automatisch, bis du den neuen Fingerabdruck verglichen hast. Das kann ein neuer Schlüssel des
Empfängers sein – oder ein untergeschobener.

## Deine Schlüssel {#schluessel}

In der Expertenansicht siehst du für jede Absenderadresse:

- den **Fingerabdruck** in Vierergruppen – damit kann ein Gesprächspartner prüfen, ob er den
  richtigen Schlüssel hat (zum Beispiel am Telefon vorlesen),
- **Öffentlichen Schlüssel laden** als `.asc`-Datei für andere Programme,
- **Zurückziehen**: Der Schlüssel wird nicht mehr veröffentlicht. Alte Mails bleiben lesbar,
  neue Mails an dich gehen an einen neuen Schlüssel.
- **Weiteren Schlüssel erzeugen** – aufklappen, Art wählen (siehe unten); gibt es für die Adresse
  noch keinen, steht die Auswahl gleich da.

[[shot:encryption-keys|Ein Schlüssel in der Expertenansicht: Fingerabdruck, Laden, Zurückziehen und die aufklappbaren Aktionen]]

### Welche Art von Schlüssel? {#schluesselarten}

Ein Schlüssel sagt jedem, der an dich schreibt, welche Verschlüsselung er verwenden darf. Daher
die Wahl – im Zweifel die erste:

| Art | Was sie bewirkt | Wann wählen? |
|---|---|---|
| **Kompatibel** (empfohlen, Standard) | Jedes OpenPGP-Programm kann dir verschlüsselt schreiben, und du kannst diese Mails auch in anderen Programmen lesen – etwa nach einem Export des Schlüssels. | Immer, wenn du nicht sicher bist. |
| **v4 mit SEIPDv2** | Programme mit RFC-9580-Unterstützung verschlüsseln an dich mit AEAD, alle anderen wie bisher. **Liest du deine Mails auch in einem anderen Programm**, muss es SEIPDv2 lesen können, sonst erscheinen solche Mails dort leer. | Nur wenn du deine Mails nur hier oder in Programmen liest, die SEIPDv2 können. |
| **Modern: Post-Quanten (v6)** | Wer dir schreibt, braucht ein Programm für Schlüssel der Version 6. | Zum Ausprobieren oder für Partner, die es ausdrücklich können – wenn der Admin es erlaubt. |

Technisch sind „Kompatibel“ und „v4 mit SEIPDv2“ derselbe Schlüssel (Ed25519/Cv25519, OpenPGP v4).
Der Unterschied ist nur, was er ankündigt: „Kompatibel“ bittet um das bewährte Verfahren SEIPDv1,
das jedes Programm lesen kann. Sicher sind beide; SEIPDv2 schützt zusätzlich mit AEAD.

Schlüssel, die die App bis Version 1.6 erzeugt hat, kündigen SEIPDv2 an. Beim nächsten Anmelden
oder Entsperren stellt die App sie auf „Kompatibel“ um – Fingerabdruck und Schlüssel bleiben
gleich, nur die Selbstsignatur wird neu ausgestellt (auch im Verzeichnis für die anderen Benutzer).
Hast du den öffentlichen Schlüssel schon weitergegeben, schick ihn danach noch einmal.

## Vorhandene Schlüssel importieren {#import}

In der Expertenansicht kannst du unter **Einstellungen → Verschlüsselung → Vorhandenen Schlüssel
importieren** einen Schlüssel mitbringen, den du schon benutzt:

- **OpenPGP-Schlüssel** aus Thunderbird, GnuPG oder einem anderen Programm (`.asc`, `.gpg`) – der
  *private* Schlüssel, exportiert für eine deiner Absenderadressen. Hat er eine Passphrase, gib sie
  mit ein. Danach liest die App Mails, die an diesen Schlüssel gingen, und die anderen Benutzer
  dieser App verschlüsseln an ihn.
- **S/MIME-Zertifikat** mit privatem Schlüssel (`.p12`, `.pfx`), wie es Browser, Outlook oder
  Apple Mail exportieren, mit dem Passwort der Datei.

Der private Schlüssel landet wie deine anderen Schlüssel verschlüsselt im Schlüsselbund. Die
Passphrase eines importierten OpenPGP-Schlüssels bleibt mit ihm zusammen darin gespeichert –
geschützt ist er dann so gut wie deine Schutzstufe.

## Privaten Schlüssel exportieren {#export}

Wer verschlüsselte Mails auch in Thunderbird lesen oder seine Schlüssel selbst sichern möchte,
kann den **privaten** Schlüssel exportieren – in der Expertenansicht unter **Einstellungen →
Verschlüsselung → Deine Schlüssel → Privaten Schlüssel exportieren**, wenn der Admin es erlaubt.

- Du wählst eine **Passphrase** (mindestens 12 Zeichen, zweimal eingeben). Die Datei ist damit
  geschützt; ohne die Passphrase lässt sie sich nicht verwenden. Ungeschützt exportiert die App
  nie.
- Die App **schlägt eine zufällige Passphrase vor** (fünf Vierergruppen, etwa 100 Bit) –
  „In beide Felder übernehmen“ setzt sie ein. Am besten nimmst du sie und speicherst sie im
  Passwortmanager. Dein **Anmelde-Passwort** lehnt die App ab: Wer die Datei bekäme, könnte
  sonst auch dein Konto öffnen.
- Warum so lang? Für OpenPGP-Schlüssel, die Thunderbird und GnuPG lesen, schreibt das Format ein
  Verfahren vor, das Grafikkarten schnell durchprobieren. Eine kurze oder bekannte Passphrase
  hält dann nicht lange – eine zufällige schon.
- Vorher fragt die App nach deinem **Sicherheitsfaktor**; bei strengem Schutz müssen die Schlüssel
  entsperrt sein. Jeder Export steht im Zugriffsprotokoll, an der Schlüsselzeile steht „zuletzt
  exportiert am …“.
- OpenPGP kommt als `.asc`-Datei, S/MIME als `.p12`-Datei. Ein importierter Schlüssel, der schon
  eine eigene Passphrase hatte, behält sie.

**In Thunderbird importieren (OpenPGP):** Konten-Einstellungen → Ende-zu-Ende-Verschlüsselung →
**Schlüssel hinzufügen** → **Bestehenden OpenPGP-Schlüssel importieren** → Datei wählen →
Passphrase eingeben → den Schlüssel für das Konto auswählen. **S/MIME:** Einstellungen →
Datenschutz & Sicherheit → Zertifikate verwalten → Ihre Zertifikate → Importieren.

Wer die Datei *und* die Passphrase hat, kann deine verschlüsselten Mails lesen und in deinem Namen
signieren – beides getrennt aufbewahren, die Passphrase im Passwortmanager.

## Ein anderes Programm mit eigenem Schlüssel {#anderes-programm}

Schreibst du von derselben Adresse auch mit Thunderbird, Proton oder einem anderen Programm, das
einen **eigenen** Schlüssel hat, kann dieses Programm Mails nicht lesen, die nur für den Schlüssel
der App verschlüsselt sind – auch nicht deine eigenen gesendeten. Die App merkt das: Bietet eine
Mail von deiner Adresse (DKIM bzw. DMARC bestanden) einen anderen Schlüssel an, steht unter
**Einstellungen → Verschlüsselung → Deine Schlüssel** bei der Adresse ein Hinweis mit drei Wegen:

| Weg | Was passiert |
|---|---|
| **App-Schlüssel exportieren** (empfohlen) | Du [exportierst den privaten Schlüssel](#export) der App und importierst ihn im anderen Programm. Beide nutzen dann denselben Schlüssel – einfach und ohne Nebenwirkungen. |
| **Schlüssel gehört auch mir – zusätzlich verwenden** | Mails an diese Adresse werden für **beide** Schlüssel verschlüsselt – von dir und von den anderen Benutzern der App. Vorher vergleichst du den Fingerabdruck im anderen Programm und bestätigst mit deinem Sicherheitsfaktor. Der private Teil bleibt im anderen Programm; die App kennt nur den öffentlichen. |
| **Nicht mein Schlüssel – ausblenden** | Der Hinweis verschwindet für diesen Schlüssel. |

Der zusätzliche Schlüssel wird nie allein verwendet, nur zusammen mit dem der App. **Nicht mehr
verwenden** an der Schlüsselzeile nimmt ihn wieder heraus. Standardmäßig ist nichts davon aktiv.

## Nur in der App lesbar? {#nur-in-der-app}

Zum Lesen einer verschlüsselten Mail braucht ein Mailprogramm OpenPGP; ohne erscheint sie als
Anhang. In dieser App lässt sie sich lesen, auf jedem Gerät mit Browser – wenn sie an deinen
Schlüssel hier verschlüsselt ist. Über solchen Mails steht dazu eine ruhige Zeile; **Nicht mehr
anzeigen** blendet sie aus, unter **Einstellungen → Darstellung → Hinweise** kommt sie wieder.

Möchtest du dieselben Mails auch in einem anderen Mailprogramm lesen,
[exportiere den privaten Schlüssel](#export).

## S/MIME {#smime}

Mit einem importierten S/MIME-Zertifikat

- **liest** die App S/MIME-verschlüsselte Mails an dich (beim Öffnen, wie bei OpenPGP; eine
  verschlüsselte Mail zwischen anderen Teilen wird nicht geöffnet),
- **signiert** sie auf Wunsch: Beim Schreiben **Mit S/MIME signieren** wählen. Das Zertifikat wird
  mitgeschickt; der Empfänger sieht, dass die Mail von dir kommt und unverändert ist.

Verschlüsselt **gesendet** wird mit OpenPGP – S/MIME-Verschlüsselung an andere bietet die App
nicht an. Ein abgelaufenes Zertifikat wird zum Signieren nicht mehr benutzt; alte Mails bleiben
lesbar. **Nicht mehr verwenden** nimmt ein Zertifikat aus dem Gebrauch, ohne es zu löschen.

## Web Key Directory {#wkd}

Das Web Key Directory (WKD) ist ein fester Ort auf dem Webserver deiner Domain, an dem andere
Mailprogramme deinen öffentlichen Schlüssel von selbst finden. Betreibst du den Webserver deiner
Domain selbst, zeigt die Expertenansicht bei jedem Schlüssel unter **Im Web Key Directory
veröffentlichen** die beiden möglichen Adressen und die passende Datei zum Herunterladen. Lege sie
unter einer der Adressen ab (die „direkte“ Variante reicht meist).

Liegt deine Adresse auf der Domain eines Postfachanbieters, kannst du dort selbst nichts ablegen –
manche Anbieter veröffentlichen Schlüssel selbst, sonst hilft Autocrypt.

## Schutz deiner Schlüssel {#schutz}

Die privaten Schlüssel liegen verschlüsselt in der Datenbank. Wie sie sich öffnen lassen, legt die
**Schutzstufe** fest:

| Schutzstufe | Wer öffnet die Schlüssel? | Zu merken | Geeignet für |
|---|---|---|---|
| **Standard** | die App mit ihrem eigenen Schlüssel (`secret.key`) | nichts | die meisten, besonders in der einfachen Ansicht |
| **Streng** | nur dein Passwort, ein Passkey oder dein Notfall-Code | Notfall-Code aufheben | wer auch dem Server-Betreiber nicht alles zeigen will |

Bei **Streng** kann auch jemand mit Zugriff auf Server und Datenbank deine verschlüsselten Mails
nicht lesen. Dafür öffnet erst deine Anmeldung die Schlüssel – nach einem Neustart der Sitzung ohne
Passwort (etwa nur mit Passkey ohne PRF) sind sie **gesperrt**, und die Seite bietet das
Entsperren mit Passwort, Passkey oder Notfall-Code an.

[[warn]]
Bei **Streng** gilt: Ohne Passwort, Passkey und Notfall-Code sind die verschlüsselten Mails
verloren – auch der Admin kann sie dann nur mit dem [Notfallzugang](#notfallzugang) retten, wenn
er für dich eingeschaltet war.
[[/warn]]

Wechseln: **Einstellungen → Verschlüsselung → Streng schützen** (mit deinem Passwort) und zurück
mit **Zu Standard wechseln**. Beides fragt wie alle heiklen Schritte nach einem
[Sicherheitsfaktor](app-security#erneut-anmelden).

## Der Notfall-Code {#notfall-code}

Ein Code aus 30 Zeichen in sechs Fünfergruppen, der deine Schlüssel öffnet, wenn Passwort und Passkey
fehlen. Er wird **nur einmal** angezeigt: ausdrucken oder im Passwortmanager speichern. Ein neuer
Code macht den alten ungültig. Groß- und Kleinschreibung, Leerzeichen und Bindestriche spielen
beim Eingeben keine Rolle.

Solange es bei **Streng** keinen Notfall-Code gibt, erinnert ein Hinweis oben auf der Seite daran.

## Passkeys als Schlüssel {#passkey}

Passkeys mit **PRF**-Unterstützung (zum Beispiel iCloud-Schlüsselbund, Google Passwortmanager,
neuere Sicherheitsschlüssel) können deine Schlüssel selbst öffnen – die Anmeldung nur mit Passkey
entsperrt dann auch den strengen Schutz. Unter **Passkey als Schlüssel hinzufügen** bestätigst du
einen Passkey einmal dafür. Entfernst du den Passkey in den [Sicherheits-Einstellungen](app-security#faktoren),
verliert er auch diese Rolle.

## Passwort ändern {#passwort}

Änderst du dein Passwort unter Einstellungen → Sicherheit, öffnet ab dann das neue Passwort die
Schlüssel. Setzt ein Admin dein Passwort zurück, bleibt ein streng geschützter Schlüsselbund
gesperrt, bis du ihn mit dem Notfall-Code oder einem Passkey öffnest.

## Für Admins {#admin}

Unter **Einstellungen → Verschlüsselung → Für diese Installation**:

| Einstellung | Wirkung |
|---|---|
| Verschlüsselung einschalten | Schlüssel für alle Benutzer, verschlüsselt lesen und senden |
| Schlüssel automatisch erzeugen | bei der Anmeldung für jede eigene Absenderadresse |
| Post-Quanten-Schlüssel erlauben | Benutzer der Expertenansicht dürfen v6-Schlüssel erzeugen |
| Schutz der Schlüssel | Standard oder Streng für neue Schlüsselbunde |
| Benutzer dürfen den strengen Schutz wählen | ohne diesen Schalter bleibt es bei Standard |
| Notfallzugang durch Admins erlauben | siehe unten; aus ist voreingestellt |
| Automatisch verschlüsseln | wenn für alle Empfänger ein Schlüssel bekannt ist |
| Benutzer dürfen eine Mail ohne Verschlüsselung senden | aus: immer verschlüsselt, wenn für alle Empfänger ein Schlüssel bekannt ist – auch für Admins ([Ausnahmen](#ausnahmen)) |
| … das automatische Verschlüsseln je Absenderadresse abschalten | Ausnahmen pro eigener Adresse |
| Fehlende Schlüssel bei keys.openpgp.org suchen | aus ist voreingestellt; die Adresse des Empfängers geht an keys.openpgp.org |
| Benutzer dürfen ihre privaten Schlüssel exportieren | mit eigener Passphrase, nach dem Sicherheitsfaktor ([Export](#export)) |
| Eigenen Schlüssel mitsenden (Autocrypt) | Programme der Empfänger lernen den Schlüssel |
| Betreff mit verschlüsseln | unterwegs steht nur „...“ als Betreff ([Spam bei manchen Anbietern](#spam)) |
| Entschlüsselten Text für die Suche speichern | sonst wird kein Text gespeichert, verschlüsselte Mails sind nicht durchsuchbar |
| KI-Assistent und MCP dürfen entschlüsselte Inhalte sehen | sonst bleiben verschlüsselte Mails für die KI gesperrt |
| Benutzer dürfen geschützte Betreffs in der Mailliste zeigen | wer es einschaltet, sieht den [Betreff schon in der Liste](#betreff-liste); aus: nur in der geöffneten Mail |

`MA_ENCRYPTION=off` in der `.env` schaltet alles ab, egal was hier steht.

### Notfallzugang {#notfallzugang}

Ist er erlaubt, kann ein Admin ihn **pro Benutzer** einschalten. Der Benutzer sieht das auf seiner
Seite. Eingerichtet wird er, wenn der Benutzer seine Schlüssel das nächste Mal entsperrt: Die App
legt dann eine zusätzliche Kopie des Schlüsselbunds an, die nur der Schlüssel des Admins öffnet.

**Wiederherstellen** öffnet damit einen streng geschützten Schlüsselbund und setzt ihn auf
Standard zurück. Der Benutzer kann danach wieder Streng wählen und einen neuen Notfall-Code
erzeugen. Jede Wiederherstellung steht im Protokoll.

## Sichern {#sichern}

Die Schlüssel liegen in der Datenbank. Bei **Standard** braucht eine wiederhergestellte Datenbank
außerdem die Datei `secret.key` aus dem Datenordner – ohne sie lassen sich die Schlüssel nicht
mehr öffnen. Bei **Streng** genügen Passwort, Passkey oder Notfall-Code.

[[details:Für Fachleute]]
- Schlüssel: OpenPGP v4 mit Ed25519/Cv25519, auf Wunsch v6 mit ML-DSA-65+Ed25519 und
  ML-KEM-768+X25519 (RFC 9580 und RFC 9980), erzeugt mit Sequoia.
- Jeder private Schlüssel ist mit AES-256-GCM unter einem zufälligen Bund-Schlüssel verschlüsselt.
  Den Bund-Schlüssel verpacken: der App-Schlüssel (Standard), scrypt aus Passwort bzw.
  Notfall-Code, HKDF aus der PRF-Ausgabe eines Passkeys, X25519 zum Notfallzugang des Admins.
- In der Sitzung liegt der Bund-Schlüssel nur verschlüsselt mit einem Schlüssel, der aus dem
  Sitzungs-Cookie abgeleitet ist; die Datenbank kennt nur dessen Prüfsumme.
- Öffentliche Schlüssel stehen in einem internen Verzeichnis, das alle Benutzer lesen dürfen; die
  Zeilen-Sicherheit der Datenbank trennt die Schlüsselbunde der Benutzer.
[[/details]]
