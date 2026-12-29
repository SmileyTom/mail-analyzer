---
title: Anmeldeschutz – ungewöhnliche Anmeldungen erkennen
section: running
order: 32
keywords: [Anmeldeschutz, Anmeldung, Einbruch, Land, Länder, Reise, Urlaub, VPN, Tor, Fehlversuche, abgewehrt, Warst du das, Zusatzfaktor, Webhook, Home Assistant, Alarm, DB-IP, Statistik]
summary: >-
  Die App merkt sich, von wo und mit welchem Gerät sich jemand anmeldet. Passt eine Anmeldung nicht
  dazu, fragt sie nach einem weiteren Faktor, warnt den Admin und fragt dich später: Warst du das?
---

So wie das [Adressbuch](contacts) sich merkt, wie ein Absender sonst unterschreibt, merkt sich die
App, wie **du** dich sonst anmeldest: aus welchem Land, über welches Netz und mit welcher Art Gerät.
Weicht eine Anmeldung davon ab, reagiert sie – abgestuft und ohne dich mit Fehlalarmen zu
belästigen.

## Abgewehrte Versuche {#fehlversuche}

Jeder Server im Internet wird ständig mit geratenen Passwörtern angegriffen. Die App bremst solche
Versuche, sperrt Adressen zeitweise und erlaubt nur sichere Passwörter. **Wer ein falsches Passwort
eingibt, kennt das richtige nicht** – deshalb ist ein abgewehrter Versuch kein Grund, das Passwort
zu ändern.

- In der **einfachen Ansicht** erscheinen abgewehrte Versuche nie.
- In der **Expertenansicht** gibt es nach der Anmeldung einen kurzen Hinweis. Abschalten kannst du
  ihn direkt im Hinweis (**Nicht mehr melden**) oder unter
  [Einstellungen → Sicherheit](/settings/security#protection).
- Die [Statistik → Anmeldungen](/stats/logins) zeigt sie immer, mit Land und Netz.

## Wie die App eine Anmeldung einstuft {#stufen}

Geprüft wird jede Anmeldung, bei der das **Passwort stimmte** (oder Home Assistant bestätigt hat).
Verglichen wird mit deinen erfolgreichen Anmeldungen der letzten 90 Tage:

| Hinweis | Gewicht |
|---|---|
| Land neu für dich **und** nicht unter den erlaubten Ländern | stark |
| Rechenzentrum, Cloud, VPN-Anbieter oder Tor | stark |
| Unmögliche Reise: weniger als vier Stunden zuvor eine Anmeldung von einem anderen Kontinent | stark |
| Viele falsche Passwörter für dein Konto kurz davor (erraten?) | stark |
| Netz (Anbieter) neu für dich | mittel |
| Art Gerät neu für dich (z. B. „Windows/Firefox“) | mittel |
| Ungewöhnliche Uhrzeit | schwach |

Daraus ergeben sich drei Stufen:

- **Unauffällig** – nichts passiert.
- **Auffällig** – die Anmeldung klappt. Der Admin wird informiert (falls eingestellt), und du wirst
  [später gefragt](#nachfrage).
- **Sehr verdächtig** – hast du einen weiteren Faktor (Passkey oder Code-App), fragt die App ihn
  **zusätzlich** ab, auch wenn sonst das Passwort reicht. Ohne weiteren Faktor gilt die Vorgabe
  des Admins: **ablehnen** (Standard) oder zulassen und sofort warnen.

[[tip]]
Die beste Vorsorge ist ein **Passkey** oder eine **Code-App** für jeden Benutzer. Dann kann die App
bei einer verdächtigen Anmeldung einfach nachfragen, statt sie ablehnen zu müssen.
[[/tip]]

Die erste Anmeldung nach dem Einrichten gilt nie als auffällig: Die App lernt erst. Als bekannt gelten
nur unauffällige Anmeldungen, solche, die du mit „Ja, das war ich“ bestätigt hast, und solche mit
bestandenem zusätzlichem Faktor.

## Warst du das? {#nachfrage}

Nach einer auffälligen Anmeldung fragt dich die App **in einer Sitzung, die sie schon länger
kennt**: im Heimnetz, oder aus einem Netz und mit einer Geräteart, mit denen du dich schon
mindestens eine Woche vor der auffälligen Anmeldung angemeldet hast. Zum Beispiel: „Am 5.12. um
16:28 hat sich jemand aus Spanien mit einem iPhone angemeldet. Warst du das?“

[[shot:login-question|Oben eine Warnung für Admins mit „Land 14 Tage erlauben“ und „Gesehen“, darunter die Frage „Warst du das?“ mit Ja und Nein]]

- **Ja, das war ich** – Land, Netz und Gerät gelten künftig als bekannt; die Warnung beim Admin
  ist erledigt. Gleichartige offene Fragen (gleiches Land, Netz und Gerät) sind damit mit
  beantwortet.
- **Nein** – die Sitzungen dieser Anmeldung werden sofort beendet. Erst jetzt rät die App, das
  Passwort zu ändern, denn jemand kannte es. Der Admin bekommt eine dringende Warnung.

Die Frage erscheint absichtlich **nicht** in der verdächtigen Sitzung selbst und auch nicht in
einer Sitzung aus einem Netz oder von einer Geräteart, die erst seit Kurzem dabei sind – sonst
könnte ein Eindringling einfach „Ja“ klicken. Mit einem neuen Gerät oder in einem neuen Netz siehst
du die Frage deshalb erst nach einer Woche, auf deinen gewohnten Geräten gleich.

Auch wenn jemand dein Passwort richtig eingibt, aber am zweiten Faktor scheitert, fragt die App
später nach: Dann kannte jemand dein Passwort.

## Was ein Angreifer sieht {#angreifer}

Nichts Verwertbares. Eine Ablehnung wegen eines verdächtigen Orts sieht **genau so aus wie ein
falsches Passwort**: gleicher Text, gleiche Wartezeit. Die App nennt weder das Land noch den
Grund und verrät nicht, dass das Passwort stimmte. Auch ob es einen Benutzernamen gibt, ist an
keiner Antwort zu erkennen.

## Länder und Netze {#laender}

Woher eine Adresse stammt, schlägt die App in den freien Datenbanken von
[DB-IP](https://db-ip.com) nach (CC BY 4.0). Der Hintergrunddienst lädt sie einmal im Monat, die
Liste der Tor-Ausgänge täglich. **Nachgeschlagen wird nur auf deinem Server** – keine
Anmelde-Adresse verlässt ihn.

- **Heimnetz** und **privates Netz (VPN)** haben kein Land; sie gelten als vertrauenswürdig. Als
  privates Netz zählt der ganze Bereich 100.64.0.0/10, den viele VPNs ihren Geräten geben. Steht
  ein Proxy vor der App, muss er die echte Adresse weitergeben und als vertrauenswürdig eingetragen
  sein (`MA_TRUSTED_PROXIES`) – sonst sieht die App nur seine Adresse.
- **Privacy Relay** (z. B. iCloud Private Relay in Safari) behält das Land und ist kein
  Warnzeichen.
- Mit dem Handy im Ausland erscheint oft trotzdem Deutschland: Viele Mobilfunkanbieter leiten den
  Verkehr über das Heimatnetz.

## Für Admins {#admin}

Unter [Einstellungen → Sicherheit](/settings/security#protection):

[[shot:login-protection-rules|Einstellungen → Sicherheit → Anmeldeschutz: Erkennen, erlaubte Länder, Regel ohne weiteren Faktor, Länderdaten und Aufbewahrung]]

- **Erlaubte Länder** – Länder, die nie als „neu“ zählen. Dazu kommen automatisch die Länder, aus
  denen sich in den letzten 90 Tagen jemand erfolgreich angemeldet hat.
- **Reisen** – ein Land für einen Benutzer (oder alle) bis zu einem Datum erlauben, zum Beispiel
  „Spanien für Mama bis 20.12.“. Das geht auch mit einem Klick aus einer Warnung heraus.
- **Sehr verdächtig, ohne weiteren Faktor** – ablehnen (Standard) oder zulassen und warnen.
- **KI als zweite Meinung** – siehe [unten](#ki).
- **Warnungen** – wo du sie siehst und welche: Banner ganz oben, Statusseite,
  [Home Assistant](#webhook).
- **Länder- und Netzdaten** und wie lange einzelne Anmeldungen gespeichert bleiben (90 Tage;
  die Tageszahlen der Statistik gut ein Jahr).

Die [Statistik → Anmeldungen](/stats/logins) zeigt dir als Admin alle Benutzer: Anmeldungen,
abgewehrte Versuche, Länder, Netze, wer noch keinen zweiten Faktor hat, und die letzten Ereignisse.

[[shot:login-stats|Statistik → Anmeldungen: Zahlen, Anmeldungen und abgewehrte Versuche pro Tag, woher die Angriffe kommen, Länder und Netze]]

### Hinweise zu Sicherheit und Zustand {#gesundheit}

Fällt etwas auf, zeigt die App Admins oben einen Hinweis mit Verweis auf Statistik oder Status:

- deutlich mehr Fehlversuche als sonst (über 500 am Tag und zehnmal so viele wie üblich),
  verteiltes Raten (20 Adressen in einer Stunde gegen einen Benutzer), Password Spraying (eine
  Adresse probiert in einer Stunde mehrere Benutzer durch);
- „Das war ich nicht“ oder abgelehnte Anmeldungen mit richtigem Passwort;
- Einrichtung: Ein Proxy leitet Anfragen weiter, ist aber nicht als vertrauenswürdig eingetragen –
  dann sieht die App seine Adresse statt der echten (siehe `MA_TRUSTED_PROXIES` in
  `docs/SETUP.md`); Anfragen von außen kommen ohne HTTPS an;
- Zustand: Der Hintergrunddienst meldet sich seit 15 Minuten nicht, ein Postfach synchronisiert
  seit einem Tag nicht, das Backup ist älter als zwei Tage oder fehlgeschlagen, der Speicher wird
  knapp (unter 5 % und unter 10 GiB frei), die Länderdaten sind älter als 60 Tage.

Jeder Hinweis lässt sich einzeln wegklicken; er kommt erst wieder, wenn es schlimmer wird. Ist die
Ursache behoben, verschwindet er von selbst.

### Warnung aufs Handy über Home Assistant {#webhook}

Trage unter Einstellungen → Sicherheit die Adresse eines **Home-Assistant-Webhooks** ein, etwa
`http://homeassistant.local:8123/api/webhook/mail-analyzer-alarm`, und prüfe sie mit **Test
senden**. Die App schickt dann die gewählten Warnungen dorthin – ohne IP-Adresse, nur Art,
Benutzer, Land, Gerät, Stufe und Zeit (JSON-Felder `title`, `message`, `url`, `kind`, `severity`,
`user`, `country`, `level`, `count`, `at`). Eine Automation in Home Assistant macht daraus eine
Mitteilung aufs Handy:

```yaml
alias: mail-analyzer – Warnung aufs Handy
triggers:
  - trigger: webhook
    webhook_id: mail-analyzer-alarm
    allowed_methods: [POST]
    local_only: true
actions:
  - action: notify.mobile_app_mein_iphone
    data:
      title: "{{ trigger.json.title }}"
      message: "{{ trigger.json.message }}"
      data:
        url: "{{ trigger.json.url }}"
```

Die Webhook-Adresse wirkt wie ein Passwort: Die App speichert sie verschlüsselt. Eine Anmeldung
wartet nie auf den Webhook.

### KI als zweite Meinung {#ki}

Wer möchte, lässt bei auffälligen Anmeldungen (Stufe 1) zusätzlich eine KI urteilen – einen deiner
KI-Anbieter, gewählt unter [Einstellungen → Sicherheit](/settings/security#protection). Sie bekommt
**nur Merkmale** – Land, bisherige Länder, Netzart, Netzbetreiber, Art Gerät, Uhrzeiten,
Zeitabstände, Zahl der Fehlversuche –, **nie** die IP-Adresse und nie den Text, den ein Browser über
sich schickt; kennt die App die Art Gerät nicht, steht dort „unknown“. Ein Beispiel steht direkt bei der Einstellung.

[[shot:login-protection-ai|KI als Zweitmeinung: Wahl des Anbieters, Zustimmung für Cloud-Anbieter und ein Beispiel der Merkmale, die gesendet werden]]

Hält die KI die Anmeldung für einen Angriff, wird sie zu Stufe 2 (weiterer Faktor). Sie darf eine
Anmeldung nur als verdächtiger einstufen, nie als harmloser; antwortet sie nicht binnen 4 Sekunden,
ist sie nicht erreichbar oder das Tageslimit erreicht, entscheiden die Regeln allein. Jede Frage
zählt auf dein KI-Tageslimit. Ein Cloud-Anbieter muss ausdrücklich freigegeben werden, ein lokales
Modell (Ollama) bleibt im Haus. Gefragt wird nur, wenn das Passwort stimmte – wer Passwörter rät,
verursacht keine KI-Kosten – und nur, wenn ihr Urteil zu einem weiteren Faktor führen kann (oder du
„zulassen und sofort warnen“ gewählt hast). Sonst käme eine Ablehnung später als bei einem falschen
Passwort und verriete, dass das Passwort stimmte.
