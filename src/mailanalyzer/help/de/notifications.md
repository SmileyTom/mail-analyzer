---
title: Benachrichtigungen – sofort erfahren, was wichtig ist
section: running
order: 33
keywords: [Benachrichtigung, Push, Meldung, neue Mail, Gerät, Sperrbildschirm, Home-Bildschirm, Ruhezeit, Ampel, Adressbuch, Webhook, Home Assistant, Anmeldung, Einbruch, Abmelden]
summary: >-
  Die App meldet sich auf deinem Gerät, wenn eine neue Mail zu deiner Auswahl passt oder wenn an
  deinem Konto etwas Auffälliges passiert. Du bestimmst, von wem und mit welcher Ampel.
---

Benachrichtigungen sollen dich nicht aufschrecken, sondern nur das melden, was dir wichtig ist.
Deshalb entscheidest du selbst, bei welchen Mails die App sich meldet. Einstellen kannst du alles
unter [Einstellungen → Benachrichtigungen](/settings/notifications).

## Was gemeldet wird {#was}

**Neue Mail** – nur, wenn alles davon zutrifft:

- Sie ist **neu im Posteingang** und noch ungelesen. Mails in anderen Ordnern (auch solche, die
  dein Mailanbieter per Regel einsortiert), verschobene Mails und der erste Abgleich eines neuen
  Postfachs lösen nichts aus.
- Der **Absender** gehört zu dem Kreis, den du gewählt hast.
- Die **Ampel** der Mail hat eine Stufe, die du gewählt hast.

**Sicherheit deines Kontos** – das legt ein Admin fest, siehe [unten](#konto).

## Von wem und mit welcher Ampel {#regel}

Du wählst zuerst den Kreis der Absender:

| Auswahl | Gemeldet werden Mails von |
|---|---|
| Nur Kontakte aus dem Adressbuch | Adressen, die in deinem [Adressbuch](contacts) stehen; automatisch aufgenommene erst, wenn du sie [gesichtet](contacts#neue-adressen) hast |
| Kontakte und alle, denen ich schon geschrieben habe (Vorgabe) | zusätzlich jeder Adresse, an die du aus dieser App eine Mail gesendet hast |
| Alle | jedem Absender |
| Niemand | niemandem – es bleibt bei den Meldungen zur Sicherheit |

Dann wählst du die Ampelstufen. In der Vorgabe sind [[pill:green]], [[pill:yellow]] und
[[pill:grey]] an und [[pill:red]] ist aus.

**Beides muss zutreffen.** Das ist Absicht: Gibt sich eine Mail als einer deiner Kontakte aus,
dessen Mails die App bisher bestätigen konnte, und besteht sie die Prüfung diesmal nicht, ist ihre
Ampel rot. Solange Rot aus ist, bleibt sie still – du wirst nicht mit „Mail von Mama“ zu einer
gefälschten Mail gerufen. Lässt sich ein Absender gar nicht bestätigen, ist die Ampel in der Vorgabe
gelb, und die Meldung sagt „Absender nicht bestätigt“. In der Mailliste siehst du jede dieser Mails
weiterhin, mit ihrer Warnung.

[[tip]]
Die Ampel steht erst fest, wenn die App die Mail geprüft hat. Deshalb kommt die Meldung einige
Sekunden nach der Mail. Dauert die Prüfung ungewöhnlich lange, entscheidet die App nach anderthalb
Minuten mit der Stufe Grau.
[[/tip]]

Treffen mehrere passende Mails kurz nacheinander ein, fasst die App sie zu einer Meldung zusammen.
Zwischen zwei Meldungen zu neuer Mail liegt mindestens eine halbe Minute.

## Dieses Gerät einschalten {#geraet}

Unter **Dieses Gerät** schaltest du Benachrichtigungen für den Browser ein, in dem du die Seite
gerade geöffnet hast. Der Browser fragt dich einmal um Erlaubnis. Jedes Gerät, das Meldungen
erhalten soll, schaltest du einzeln ein; die Liste **Wege** zeigt alle mit dem Datum der letzten
Zustellung.

Auf manchen Telefonen und Tablets gehen Benachrichtigungen nur, wenn die App auf dem
Home-Bildschirm liegt. Die Seite sagt dir das dann und nennt die Schritte: im Teilen-Menü
**Zum Home-Bildschirm** wählen, die App von dort öffnen, anmelden und die Benachrichtigungen dort
einschalten.

Kommt auf einem Gerät nichts an, prüfe mit **Test senden**. Steht dort „zuletzt fehlgeschlagen“,
schalte die Benachrichtigungen auf dem Gerät aus und wieder ein.

## Was in der Meldung steht {#inhalt}

Du wählst, wie viel die Meldung zeigt: **Absender und Betreff** (Vorgabe), **nur den Absender** oder
nur **„Neue Mail“**. Ist die Ampel gelb oder rot oder noch grau, steht das mit in der Meldung.

Je nach Einstellung deines Geräts erscheint der Text auch auf dem Sperrbildschirm. Wer das nicht
möchte, wählt eine sparsamere Stufe oder stellt das Gerät so ein, dass es den Inhalt erst nach dem
Entsperren zeigt.

## Wer den Text sehen kann {#wege}

**An deine Geräte (Browser):** Die App verschlüsselt jede Meldung so, dass nur dein Browser sie
lesen kann. Unterwegs läuft sie über den Benachrichtigungsdienst des Browserherstellers. Dieser
Dienst sieht, dass und wann eine Meldung kommt und wie groß sie ungefähr ist – nicht den Text.

**An Home Assistant:** Ein Admin kann für dich einen Webhook eintragen. Auf diesem Weg ist der Text
nicht durchgehend verschlüsselt. Er liegt in Home Assistant lesbar vor und geht von dort über den
Benachrichtigungsdienst der Home-Assistant-App zu deinem Gerät. Für diesen Weg kannst du den Text
eigens einstellen.

## Ruhezeit {#ruhe}

In der Ruhezeit meldet die App keine neuen Mails und reicht sie auch nicht nach. Es gilt die
Uhrzeit des Servers. Meldungen zur Sicherheit deines Kontos kommen trotzdem.

## Beim Abmelden {#abmelden}

In der Vorgabe beendet das Abmelden die Benachrichtigungen auf diesem Gerät. So erscheinen keine
Absender und Betreffs auf einem Gerät, an dem niemand mehr angemeldet ist. Du kannst stattdessen
wählen, dass sie bleiben.

Endet eine Sitzung nur, weil du länger nichts getan hast, bleiben die Benachrichtigungen bestehen.

Beendest du dagegen andere Sitzungen – unter [Sicherheit](/settings/security), mit einem neuen
Passwort oder mit „Nein, das war ich nicht“ –, enden die Benachrichtigungen auf allen Geräten bis
auf die, die du in der laufenden Sitzung eingeschaltet hast. Das gilt auch für ein Gerät, das seine
Benachrichtigungen nach dem Abmelden behalten hat. So bekommt ein Eindringling keine Absender und
Betreffs mehr. Auf deinen eigenen Geräten schaltest du sie nach dem nächsten Anmelden wieder ein.

Beendet ein Admin deine Sitzungen oder setzt deine Anmeldung zurück, enden die Benachrichtigungen
der Geräte, die in den beendeten Sitzungen eingeschaltet wurden.

## Sicherheit deines Kontos {#konto}

Diese Meldungen legt ein Admin fest, weil sie alle Konten der Installation schützen. Du kannst sie
nicht abschalten; sie kommen auch in der Ruhezeit und auf allen deinen Wegen. Gemeldet wird, je
nach Einstellung des Admins:

- eine [auffällige Anmeldung](login-protection#stufen) an deinem Konto,
- eine Anmeldung, bei der dein Passwort stimmte, die aber am zweiten Faktor scheiterte oder
  abgelehnt wurde,
- ein geändertes Passwort, ein hinzugefügter oder entfernter Passkey oder zweiter Faktor,
- ein neuer Zugriffsschlüssel für die [KI-Anbindung](ai-mcp),
- ein [Gerätepasswort](devices), das aus einem anderen Land benutzt wird als zuvor.

Immer gemeldet wird, wenn ein **weiteres Gerät** deine Benachrichtigungen erhält – an alle Geräte,
die du schon hattest.

Die Meldung nennt Land und Art des Geräts, nie eine IP-Adresse. Die Frage
[„Warst du das?“](login-protection#nachfrage) beantwortest du in der App. Ein Gerät, das erst in
der auffälligen Anmeldung hinzukam, bekommt die Meldung nicht – sonst würde sie beim Eindringling
landen statt bei dir.

Fehlversuche mit falschem Passwort werden nicht gemeldet: Wer ein falsches Passwort eingibt, kennt
das richtige nicht.

## Für Admins {#admin}

- **Was Benutzern gemeldet wird:** [Einstellungen → Sicherheit](/settings/security#usernotify),
  Abschnitt „Benutzer benachrichtigen“.
- **Home-Assistant-Webhook je Benutzer:** [Einstellungen → Benutzer](/settings/users), bei der
  Person unter „Home-Assistant-Webhook“. Die Adresse zeigt ins interne Netz, deshalb trägt sie nur
  ein Admin ein. Die Benutzerliste zeigt, wer wie erreichbar ist.
- **Verbindungen nach außen:** Meldungen für Browser sendet der Hintergrunddienst (Worker) per
  HTTPS an die Benachrichtigungsdienste der Browserhersteller. Die App sendet nur an diese Dienste;
  weitere Hostnamen trägst du unter „Weitere Benachrichtigungsdienste“ ein.
- **Reverse-Proxy:** `/sw.js` und `/manifest.webmanifest` müssen unverändert und ohne Anmeldung
  erreichbar sein. Benachrichtigungen im Browser brauchen HTTPS.
