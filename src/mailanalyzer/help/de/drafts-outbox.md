---
title: Entwürfe und Postausgang
section: writing
order: 20
keywords: [Entwurf, Entwürfe, automatisch speichern, rückgängig, Postausgang, gesendet, fehlgeschlagen, unklar, Testmail, erneut senden]
summary: >-
  Entwürfe speichert die App laufend und nur bei sich. Nach dem Senden bleibt eine kurze Frist
  zum Zurückholen; der Postausgang zeigt, was mit jeder Mail passiert ist.
---

## Entwürfe {#entwuerfe}

Während du schreibst, speichert die App den Entwurf alle paar Sekunden. Entwürfe liegen **nur in
der App**, nicht im Entwürfe-Ordner deines Postfachs – dein Handy sieht sie also nicht.

- **Entwürfe** in der Seitenleiste listet alle offenen Entwürfe; ein Klick öffnet einen im
  Editor.
- **Entwurf löschen** rechts neben den Knöpfen im Editor verwirft ihn.

### Ein Entwurf, zwei Fenster {#versionen}

Jede Speicherung bekommt eine neue Versionsnummer. Hast du denselben Entwurf in zwei Fenstern
offen und speicherst im älteren, lehnt die App das ab: „Dieser Entwurf wurde inzwischen anderswo
gespeichert … Bitte die Seite neu laden.“ So überschreibt ein altes Fenster nie einen neueren
Stand. Lade die Seite neu und schreib dort weiter.

## Rückgängig nach dem Senden {#rueckgaengig}

Nach **Senden** verschickt die App die Mail von selbst. **Du musst nicht warten** und kannst das
Fenster schließen oder zurück zur Mailliste gehen. Vorher läuft eine kurze Frist (Standard 10
Sekunden): Klickst du darin auf **Rückgängig** – im Editor oder im Postausgang –, geht nichts
hinaus, und du kannst weiter bearbeiten. Danach ist die Mail unterwegs. Die Frist stellt ein Admin unter
[Einstellungen → Funktionen](/settings?tab=features) ein (0 schaltet sie ab).

## Postausgang {#postausgang}

Der **Postausgang** in der Seitenleiste zeigt jede gesendete Mail mit ihrem Zustand. Bis sie
wirklich gesendet ist, steht sie nur hier; danach erscheint sie nach wenigen Sekunden auch in
„Gesendet“. Ging ein Versand schief oder ist er unklar, steht über der Mailliste ein Hinweis, bis du
die Mail erneut gesendet oder ausgeblendet hast.

| Status | Bedeutung | Was du tun kannst |
|---|---|---|
| wartet | Die Mail wartet auf das Ende der Rückgängig-Frist oder auf einen neuen Versuch. | Rückgängig |
| wird gesendet | Die App überträgt sie gerade. | |
| gesendet | Der Server deines Anbieters hat sie angenommen. | |
| fehlgeschlagen | Der Versand ging nicht, auch nach mehreren Versuchen. Der Grund steht darunter. | Erneut senden, Entwurf öffnen, Ausblenden |
| abgebrochen | Du hast den Versand zurückgeholt. | Entwurf öffnen, Ausblenden |
| unklar | siehe unten | Erneut senden, Ist angekommen, Ausblenden |

Die Spalte **Gesendet-Ordner** sagt, ob die Kopie in „Gesendet“ abgelegt wurde. Klappte das
nicht, legt **Erneut ablegen** sie nachträglich ab.

Vorübergehende Fehler versucht die App mehrmals von selbst. Kommt etwas gar nicht an, zeigt auch
die [Statusseite](status) einen Hinweis.

### „unklar“ {#unklar}

Die Verbindung zum Server brach ab, während die Mail übertragen wurde. Ob sie angekommen ist,
weiß die App nicht – deshalb sendet sie solche Mails **nie automatisch erneut**, damit niemand
die Mail doppelt bekommt. Schau im Gesendet-Ordner deines Webmails nach oder frag den
Empfänger. Dann klickst du **Ist angekommen** oder **Erneut senden**.

## Testmail {#testmail}

Unter [Einstellungen → Postfächer](/settings?tab=accounts) hat jedes Postfach, das senden darf,
den Knopf **Testmail**. Er schickt eine Mail an deine eigene Adresse. Sobald sie im Posteingang
angekommen ist, zeigt der Postausgang „Angekommen – Analyse ansehen“ mit den Ergebnissen für
[DKIM](dkim), [SPF](spf) und [DMARC](dmarc). So siehst du, wie deine eigenen Mails bei anderen
ankommen.
