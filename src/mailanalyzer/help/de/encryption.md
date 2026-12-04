---
title: Verschlüsselt mailen – deine Schlüssel
section: running
order: 35
keywords: [Verschlüsselung, verschlüsseln, OpenPGP, PGP, Schlüssel, Schlüsselbund, Notfall-Code, Passkey, PRF, streng, Notfallzugang, Autocrypt, Fingerabdruck, Post-Quanten, S/MIME, Import, Web Key Directory, WKD]
summary: >-
  Die App erzeugt für jede deiner Absenderadressen einen OpenPGP-Schlüssel. Damit lesen und
  schreiben Benutzer dieser App untereinander verschlüsselt – im einfachen Modus ganz ohne
  eigenes Zutun.
---

## In einem Satz {#kurz}

Ist die Verschlüsselung eingeschaltet, hat jede deiner Adressen einen eigenen Schlüssel, und Mails
zwischen den Benutzern dieser App sind unterwegs und beim Anbieter des Postfachs unlesbar.

## Wie im Alltag {#alltag}

Dein öffentlicher Schlüssel ist ein offenes Vorhängeschloss, das du jedem gibst. Wer dir schreibt,
schließt die Mail damit ab. Aufschließen kann nur dein privater Schlüssel – und der liegt gut
verwahrt in deinem **Schlüsselbund** in der App.

## Im einfachen Modus {#einfach}

Es gibt nichts zu tun. Bei der Anmeldung mit Passwort legt die App deinen Schlüsselbund an und
erzeugt für jede Absenderadresse einen Schlüssel. Unter **Einstellungen → Verschlüsselung** steht
dann nur ein Satz mit Häkchen.

Den öffentlichen Schlüssel kennen alle Benutzer dieser App automatisch. Andere Programme lernen ihn
aus deinen Mails (Autocrypt), wenn der Admin das eingeschaltet hat.

## Verschlüsselte Mails lesen {#lesen}

Öffnest du eine verschlüsselte Mail, entschlüsselt die App sie in diesem Moment – nur für dich und
nur in deiner Sitzung. Über dem Text steht dann **🔒 Entschlüsselt** und, wenn die Mail signiert
ist, ob die Signatur passt und ob der Schlüssel des Absenders bestätigt ist (Benutzer dieser App
und Schlüssel aus dem Web Key Directory gelten als bestätigt).

- Gespeichert wird davon nichts; die verschlüsselte Mail bleibt unverändert im Archiv und im
  Backup. Nur wenn der Admin **Entschlüsselten Text für die Suche speichern** eingeschaltet hat,
  merkt sich die App Betreff und Text für deine Suche – nie bei strengem Schutz.
- **Inhalte von außen** (Bilder, Schriften) lädt eine entschlüsselte Mail nie nach.
- Ein geschützter Betreff ([RFC 9788](e2e#hinweise)) ersetzt das „...“, das unterwegs zu sehen war.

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

## Verschlüsselt senden {#senden}

Beim Schreiben steht unter dem Betreff, was beim Senden passiert:

| Anzeige | Bedeutung |
|---|---|
| 🔒 Wird verschlüsselt gesendet | für alle Empfänger ist ein Schlüssel bekannt |
| 🔓 Nicht alle Empfänger haben einen Schlüssel | die Mail geht lesbar hinaus, wie bisher |
| ⚠ Verschlüsselt senden geht nicht | du hast „Verschlüsseln“ gewählt, aber ein Schlüssel fehlt – die Mail wird **nicht** gesendet, bis du **Ohne Verschlüsselung senden** wählst oder den Empfänger entfernst |

Im einfachen Modus entscheidet die App allein: Haben alle Empfänger einen Schlüssel, wird
verschlüsselt, sonst nicht. In der Expertenansicht wählst du daneben **Automatisch verschlüsseln**,
**Verschlüsseln**, **Nur signieren** oder **Nicht verschlüsseln**. Eine Antwort auf eine
verschlüsselte Mail ist von selbst auf „Verschlüsseln“ gestellt.

Woher die App die Schlüssel der Empfänger kennt, in dieser Reihenfolge:

1. **Benutzer dieser App** – immer, über alle ihre Postfächer.
2. **Autocrypt** – aus der neuesten Mail dieser Adresse, deren DKIM- oder DMARC-Prüfung bestanden
   hat. Einen Schlüssel aus einer ungeprüften Mail könnte jeder untergeschoben haben.
3. **Web Key Directory** der Domain des Empfängers.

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
  „Verschlüsseln“, steht die Blindkopie trotzdem nie im geschützten Teil.
- **Entwürfe** liegen unverschlüsselt in der Datenbank der App, wie bisher. Verschlüsselt wird beim
  Senden.
- Bei strengem Schutz und gesperrten Schlüsseln bittet die App vor dem Senden ums Entsperren.

## Deine Schlüssel {#schluessel}

In der Expertenansicht siehst du für jede Absenderadresse:

- den **Fingerabdruck** in Vierergruppen – damit kann ein Gesprächspartner prüfen, ob er den
  richtigen Schlüssel hat (zum Beispiel am Telefon vorlesen),
- **Öffentlichen Schlüssel laden** als `.asc`-Datei für andere Programme,
- **Zurückziehen**: Der Schlüssel wird nicht mehr veröffentlicht. Alte Mails bleiben lesbar,
  neue Mails an dich gehen an einen neuen Schlüssel.
- **Neuen Schlüssel erzeugen**, auf Wunsch als **Post-Quanten-Schlüssel** (OpenPGP v6), wenn der
  Admin das erlaubt. Ältere Programme können ihn noch nicht lesen.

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

Bei Postfächern großer Anbieter (web.de, GMX, Gmail …) geht das nicht – dort hilft Autocrypt.

## Schutz deiner Schlüssel {#schutz}

Die privaten Schlüssel liegen verschlüsselt in der Datenbank. Wie sie sich öffnen lassen, legt die
**Schutzstufe** fest:

| Schutzstufe | Wer öffnet die Schlüssel? | Zu merken | Geeignet für |
|---|---|---|---|
| **Standard** | die App mit ihrem eigenen Schlüssel (`secret.key`) | nichts | die meisten, besonders im einfachen Modus |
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
| Eigenen Schlüssel mitsenden (Autocrypt) | Programme der Empfänger lernen den Schlüssel |
| Betreff mit verschlüsseln | unterwegs steht nur „...“ als Betreff |
| Entschlüsselten Text für die Suche speichern | sonst nur beim Öffnen entschlüsselt, nicht durchsuchbar |
| KI-Assistent und MCP dürfen entschlüsselte Inhalte sehen | sonst bleiben verschlüsselte Mails für die KI gesperrt |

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
  ML-KEM-768+X25519 (RFC 9580 und Post-Quanten-Entwurf), erzeugt mit Sequoia.
- Jeder private Schlüssel ist mit AES-256-GCM unter einem zufälligen Bund-Schlüssel verschlüsselt.
  Den Bund-Schlüssel verpacken: der App-Schlüssel (Standard), scrypt aus Passwort bzw.
  Notfall-Code, HKDF aus der PRF-Ausgabe eines Passkeys, X25519 zum Notfallzugang des Admins.
- In der Sitzung liegt der Bund-Schlüssel nur verschlüsselt mit einem Schlüssel, der aus dem
  Sitzungs-Cookie abgeleitet ist; die Datenbank kennt nur dessen Prüfsumme.
- Öffentliche Schlüssel stehen in einem internen Verzeichnis, das alle Benutzer lesen dürfen; die
  Zeilen-Sicherheit der Datenbank trennt die Schlüsselbunde der Benutzer.
[[/details]]
