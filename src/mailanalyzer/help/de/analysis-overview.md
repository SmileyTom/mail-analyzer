---
title: Wie die Analyse arbeitet
section: analysis
order: 10
keywords: [Analyse, Prüfung, neu prüfen, Provider, Anbieter, eigene Prüfung, Datenschutz, Links, DNS, Trust-Boundary, nachträglich]
summary: >-
  Was die App an jeder Mail prüft, woher die Ergebnisse kommen und warum dabei nie ein Link
  geöffnet wird. Dazu der Unterschied zwischen der Prüfung deines Anbieters und der eigenen.
---

## Was geprüft wird {#was}

Jede Mail, die neu ankommt oder hochgeladen wird, prüft die App im Hintergrund – meist in
Sekunden. Solange das läuft, ist die Ampel grau („Wird noch geprüft“).

| Bereich | Frage | Ergebnis im Reiter |
|---|---|---|
| Absender-Bestätigung | Kommt die Mail wirklich von der Domain im Absender? ([SPF](spf), [DKIM](dkim), [DMARC](dmarc), [ARC](arc)) | [Authentifizierung](tab-auth) |
| Markenlogo | Darf die Domain ein geprüftes Logo zeigen? ([BIMI](bimi)) | [Authentifizierung](tab-auth#bimi) |
| Weg der Mail | Über welche Server lief sie, mit [Verschlüsselung](tls)? Gibt es Ungereimtheiten? | [Route](tab-route) |
| Inhalt | Täuschende Links, gefährliche Anhänge, falsche Absendernamen? ([Tricks](phishing-tricks)) | [Auffälligkeiten](tab-indicators) |
| Kontakte | Ist ein Kontakt so bestätigt wie sonst? | [Adressbuch](contacts#bewertung) |

Aus allem zusammen entsteht die [Ampel](traffic-light). Wie eine Mail überhaupt vom Absender zu
dir kommt, erklärt [Wie Mail reist](how-mail-travels).

## Prüfung des Anbieters und eigene Prüfung {#provider-vs-eigene}

Dein Mail-Anbieter prüft jede Mail schon beim Empfang und schreibt das Ergebnis in eine
Kopfzeile (`Authentication-Results`). Die App macht zweierlei:

1. Sie **liest das Ergebnis deines Anbieters** – aber nur, wenn es wirklich von ihm stammt.
   Solche Kopfzeilen kann ein Absender auch fälschen; die App vertraut nur denen, die die Server
   deines Anbieters hinzugefügt haben (die sogenannte Trust-Boundary).
2. Sie **prüft selbst nach** – mit den DNS-Einträgen des Absenders zum Zeitpunkt der Prüfung,
   bei neuen Mails also gleich nach dem Eingang.

Beide Ergebnisse stehen im Reiter [Authentifizierung](tab-auth#vergleich) nebeneinander;
Abweichungen sind markiert. Die Ampel nutzt beide: Hat dein Anbieter eine Mail beim Empfang
bestätigt und die eigene Prüfung scheitert heute, wird sie gelb statt rot.

### Warum alte Mails manchmal „fail“ zeigen {#nachtraeglich}

Absender tauschen ihre Signaturschlüssel regelmäßig aus und ändern ihre SPF-Einträge. Prüft die
App eine Mail erst Tage oder Jahre nach der Zustellung – etwa beim ersten Abgleich eines alten
Postfachs –, ist der alte Schlüssel oft schon weg. Dann zeigt DKIM „fail“, obwohl die Mail beim
Empfang gültig war. Die App weist darauf hin („Nachträglich geprüft“, ab 30 Tagen nach der
Zustellung). Für die Ampel zählt dann das Ergebnis deines Anbieters bei der Zustellung; fehlt es,
wird ein „fail“ gelb statt rot – nicht bestätigt, aber kein Beleg für eine Fälschung. Das Alter
misst die App an der Zustellzeit bei deinem Anbieter, nie am Datum, das der Absender in die Mail
schreibt.

## Neu prüfen {#neu-pruefen}

Im Reiter Authentifizierung wiederholt **Jetzt neu prüfen** die gesamte Analyse dieser Mail
sofort. Das ist nützlich, wenn ein DNS-Server vorübergehend nicht erreichbar war
([[pill:temperror]]) oder ein Absender gerade seine Einträge korrigiert hat. Bei sehr alten Mails
ändert ein neuer Versuch am Schlüsselproblem nichts.

## Datenschutz bei der Prüfung {#datenschutz}

- **Links werden bei der Prüfung nicht aufgerufen.** Die App liest nur, was in der Mail steht.
  Einzige Ausnahme: das [Abbestellen mit einem Klick](newsletters), nach deiner Bestätigung. Auch die
  Abfrage vor dem [Öffnen eines Links](views#links) zeigt nur das Ziel an.
- **Anhänge werden nicht ausgeführt** und nirgendwohin geschickt.
- **Bilder aus dem Internet** (oft [Tracking-Pixel](tracking)) bleiben blockiert, bis du
  „Externe Inhalte laden“ klickst. Die Mail wird abgeschottet angezeigt, Skripte laufen nie.
- **DNS:** Für SPF, DKIM, DMARC und BIMI fragt die App öffentliche DNS-Einträge ab. Jede Antwort
  wird mit Zeitpunkt gespeichert, damit sich ein Ergebnis später nachvollziehen lässt.
- **Markenlogos** holt die App selbst, einmal pro Absender-Domain und ohne Bezug zu einer
  bestimmten Mail – der Absender erfährt nicht, ob du seine Mail öffnest.
- **KI** wird nur gefragt, wenn du es auslöst ([KI & MCP](ai-mcp)).

[[details:Für Fachleute: die Trust-Boundary]]
Die Trust-Boundary ist die Liste der Server-Namen deines Anbieters. Für bekannte Anbieter bringt
die App sie mit; für eigene Server oder Weiterleitungen lässt sie sich pro Postfach in der
`config.yaml` (`trust_boundary`) erweitern. Aus ihr ergibt sich auch die verbindende IP für die
SPF-Prüfung: der erste Server außerhalb dieser Grenze. Bei hochgeladenen Mails fehlt dieser
Zusammenhang; dort nimmt die App den ersten öffentlichen Server der Route.
[[/details]]
