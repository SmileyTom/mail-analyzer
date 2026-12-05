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
| Unmögliche Reise: kurz zuvor eine Anmeldung von einem anderen Kontinent | stark |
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

Die erste Anmeldung nach dem Einrichten gilt nie als auffällig: Die App lernt erst.

## Warst du das? {#nachfrage}

Nach einer auffälligen Anmeldung fragt dich die App **bei der nächsten unauffälligen Anmeldung**
– also von einem Gerät und Ort, den sie kennt –, zum Beispiel: „Am 5.12. um 16:28 hat sich jemand
aus Spanien mit einem iPhone angemeldet. Warst du das?“

- **Ja, das war ich** – Land, Netz und Gerät gelten künftig als bekannt; die Warnung beim Admin
  ist erledigt.
- **Nein** – die Sitzungen dieser Anmeldung werden sofort beendet. Erst jetzt rät die App, das
  Passwort zu ändern, denn jemand kannte es. Der Admin bekommt eine dringende Warnung.

Die Frage erscheint absichtlich **nicht** in der verdächtigen Sitzung selbst – sonst könnte ein
Eindringling einfach „Ja“ klicken.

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

- **Heimnetz** und **Tailscale** haben kein Land; sie gelten als vertrauenswürdig.
- **Privacy Relay** (z. B. iCloud Private Relay in Safari) behält das Land und ist kein
  Warnzeichen.
- Mit dem Handy im Ausland erscheint oft trotzdem Deutschland: Viele Mobilfunkanbieter leiten den
  Verkehr über das Heimatnetz.

## Für Admins {#admin}

Unter [Einstellungen → Sicherheit](/settings/security#protection):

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

### Hinweise zu Sicherheit und Zustand {#gesundheit}

Fällt etwas auf, zeigt die App Admins oben einen Hinweis mit Verweis auf Statistik oder Status:

- deutlich mehr Fehlversuche als sonst, verteiltes Raten gegen einen Namen, dasselbe Passwort gegen
  viele Namen;
- „Das war ich nicht“ oder abgelehnte Anmeldungen mit richtigem Passwort;
- Einrichtung: Die App sieht Proxy-Adressen statt der echten (siehe `MA_TRUSTED_PROXIES` in
  `docs/SETUP.md`);
- Zustand: Hintergrunddienst steht, ein Postfach synchronisiert seit einem Tag nicht, das Backup
  ist alt oder fehlgeschlagen, der Speicher wird knapp, die Länderdaten sind veraltet, das
  KI-Tageslimit ist erreicht.

Jeder Hinweis lässt sich einzeln wegklicken; er kommt erst wieder, wenn es schlimmer wird.

### Warnung aufs Handy über Home Assistant {#webhook}

Trage unter Einstellungen → Sicherheit die Adresse eines **Home-Assistant-Webhooks** ein, etwa
`http://homeassistant.local:8123/api/webhook/mail-analyzer-alarm`, und prüfe sie mit **Test
senden**. Die App schickt dann jede Warnung dorthin – ohne IP-Adresse, nur Art, Benutzer, Land,
Stufe und Zeit. Eine Automation in Home Assistant macht daraus eine Mitteilung aufs Handy:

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

Wer möchte, lässt bei auffälligen Anmeldungen zusätzlich eine KI urteilen. Sie bekommt **nur
Merkmale** – Land, bisherige Länder, Netzart, Netzbetreiber, Art Gerät, Zeitabstände –, **nie** die
IP-Adresse und nie den Text, den ein Browser über sich schickt. Die KI darf eine Anmeldung nur als
verdächtiger einstufen, nie als harmloser; ist sie langsam oder nicht erreichbar, entscheiden die
Regeln allein. Ein Cloud-Anbieter muss ausdrücklich freigegeben werden, ein lokales Modell (Ollama)
bleibt im Haus.
