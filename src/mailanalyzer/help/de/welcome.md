---
title: Willkommen bei mail-analyzer
section: start
order: 10
keywords: [Start, Einstieg, erste Schritte, Überblick, Phishing, Postfach, nur lesen]
summary: >-
  Was die App für dich tut, was sie bewusst nicht tut und wie du in wenigen Minuten
  startest. Deine Postfächer bleiben unverändert, bis du selbst etwas tust.
---

mail-analyzer prüft jede E-Mail darauf, ob sie wirklich von dem Absender kommt, der draufsteht,
und ob sie typische Betrugstricks enthält. Die App läuft auf deinem eigenen Rechner oder Server –
deine Mails gehen an niemanden weiter.

[[shot:welcome-overview|Das Hauptfenster: Postfächer links, Mail-Liste in der Mitte, geöffnete Mail rechts]]

## Was die App tut {#was-sie-tut}

- **Mails prüfen:** Für jede Mail kontrolliert die App die Absender-Bestätigung
  ([SPF](spf), [DKIM](dkim), [DMARC](dmarc)), den [Weg der Mail](mail-route) und den Inhalt
  (Links, Anhänge, Absendername). Das Ergebnis siehst du als [Ampel](traffic-light) oder im
  Detail in der [Expertenansicht](views).
- **Postfächer lesen:** Sie verbindet sich per IMAP mit deinen Postfächern, holt eine Kopie
  jeder Mail und prüft sie automatisch – auch Mails, die du schon lange hast.
- **Einzelne Mails prüfen:** Eine verdächtige Mail kannst du auch ohne Postfach
  [hochladen](upload).
- **Auf Wunsch mehr:** Aufräumen (archivieren, Spam, Papierkorb), [Mails schreiben](compose),
  ein [verschlüsseltes Backup](backup) und eine [KI-Zweitmeinung](ai-mcp) – alles einzeln
  einschaltbar.

## Was die App nicht tut {#was-sie-nicht-tut}

- **Sie verändert nichts ohne dich.** Ein neues Postfach ist zuerst „Nur lesen“: Die App holt
  Kopien, setzt aber nicht einmal „gelesen“. Dein Mail-Programm und dein Handy sehen alles wie
  vorher. Erst mit „Lesen und aufräumen“ darfst du in der App Mails verschieben – und auch dann
  passiert nur, was du anklickst.
- **Sie löscht nur endgültig, wenn du den Papierkorb leerst** und die Rückfrage bestätigst
  ([mehr](actions#nie-loeschen)). „Papierkorb“ selbst verschiebt nur in den Papierkorb-Ordner. Mails, die
  auf dem Server verschwinden, bleiben in der App lesbar.
- **Sie öffnet keine Links und lädt keine Anhänge.** Die Prüfung arbeitet nur mit der Mail
  selbst. Bilder aus dem Internet (oft [Tracking-Pixel](tracking)) werden erst auf Klick geladen.
- **Sie fragt nicht nach außen,** außer bei den Postfächern selbst und bei öffentlichen
  DNS-Einträgen, die für die Prüfung nötig sind. Update-Hinweise und KI-Anbieter sind aus, bis
  du sie einschaltest.

## Erste Schritte {#erste-schritte}

1. **Einrichtung durchgehen.** Beim ersten Aufruf führt dich ein Assistent durch Sprache,
   Verwendungszweck („Nur analysieren“, „Postfächer lesen“ oder „Mail-Client“), den
   [Schutz der App](app-security), [Postfächer](mailboxes) und das [Backup](backup).
2. **Ansicht wählen.** Neu bei dem Thema? Schalte über der Mail-Liste auf **Einfach** – dann
   bekommt jede Mail eine Ampel mit Erklärung in Alltagssprache. Mehr dazu unter
   [Einfach oder Experte](views).
3. **Eine Mail öffnen** und oben die Bewertung lesen. Was die Farben bedeuten, steht unter
   [Die Ampel](traffic-light).
4. **Bei Verdacht:** nicht antworten, keine Links anklicken, keine Anhänge öffnen. Mit
   „Bericht“ oben in der Mail bekommst du eine Zusammenfassung zum Weitergeben
   ([Bericht und Vergleich](report-compare)).

[[tip]]
Drücke [[key:?]] in der Mail-Ansicht, um jederzeit hierher zu kommen. Alle Tasten stehen unter
[Tastaturkürzel](shortcuts).
[[/tip]]

## Wo du was findest {#navigation}

| Oben rechts | Was dort ist |
|---|---|
| Mail | Postfächer, Mail-Liste und Lesebereich |
| Adressbuch | deine [Kontakte](contacts) mit ihrer erwarteten Bestätigung |
| Fragen | [Fragen an deine Mails](ai-mcp#fragen) – nur, wenn ein KI-Anbieter eingerichtet ist |
| Statistik | [Auswertung](statistics) über alle Mails |
| Status | [Synchronisation, Backup und Fehler](status) |
| Hilfe | diese Seiten |
| Einstellungen | alles Weitere, links nach Bereichen sortiert |

Wird das Fenster schmaler, zeigt die Leiste nur noch die Symbole; fährst du darüber, erscheint der
Name. Auf dem Handy liegen diese Punkte hinter **⋯** oben rechts.
