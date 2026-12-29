---
title: Newsletter abmelden
section: tidy
order: 30
keywords: [Newsletter, abmelden, abbestellen, Unsubscribe, List-Unsubscribe, Verteiler, Mailingliste, Werbung, ein Klick, RFC 8058]
summary: >-
  Newsletter von bekannten Absendern bestellst du direkt aus der Mail ab. Bei Unbekannten rät die App
  davon ab, weil eine Abmeldung bestätigen kann, dass deine Adresse benutzt wird.
---

## Abmelden aus der Mail {#abmelden}

Nennt ein Newsletter einen Weg zum Abmelden, steht unter dem Absender **Abmelden …**. Vorher fragt die
App immer nach und zeigt, wohin die Abmeldung geht. Von selbst meldet sie dich nie ab.

Der Knopf erscheint nur, wenn

- der Absender [bestätigt](dmarc) und die [Ampel](traffic-light) grün ist,
- du den Absender kennst: Er steht in deinem [Adressbuch](contacts), du hast ihm schon geschrieben oder an
  mindestens zwei Tagen bestätigte Mails von ihm bekommen,
- die Mail nicht im Spam-Ordner liegt.

[[warn]]
**Unbekannter Absender?** Markiere die Mail lieber als Spam. Wer Adressen auf gut Glück anschreibt,
erfährt durch eine Abmeldung, dass deine gelesen wird. Eine grüne Ampel ändert daran nichts: Auch
Werbeversender können ihre Mails richtig signieren.
[[/warn]]

## Die drei Wege {#wege}

Die App nimmt den ersten, den die Mail erlaubt. Klappt er nicht, bietet sie den nächsten an.

| Weg | Was passiert |
|---|---|
| Ein Klick | Die App sendet die Abmeldung direkt an den Server, den der Absender angegeben hat. |
| Per Mail | Die App bereitet eine Mail vor. Gesendet wird sie erst, wenn du auf **Senden** klickst. |
| Webseite | Die Abmeldeseite öffnet sich im Browser, nach der bekannten Frage, wohin der Link führt. |

[[details:Für Fachleute]]
Den Ein-Klick-Weg beschreibt RFC 8058. Die App nutzt ihn nur, wenn `List-Unsubscribe-Post` vorhanden ist
und eine gültige DKIM-Signatur der Absender-Domain beide Kopfzeilen abdeckt. Sonst könnte jeder, der
die Mail unterwegs verändert oder weiterreicht, der App eine Adresse unterschieben. Sie sendet ein `POST` nur per HTTPS an Port 443, nur an
öffentliche Adressen, ohne Cookies, und folgt keiner Weiterleitung. Die Antwort liest sie nicht, nur
den Status. Der Empfänger sieht dabei die Internetadresse deiner Installation. Aus einer
`mailto:`-Adresse übernimmt die App einen Empfänger, Betreff und Text, sonst nichts.
[[/details]]

## Was danach dasteht {#status}

**Abmeldung angefragt am …** heißt: Der Server hat die Anfrage angenommen, oder deine Mail ist
gesendet. Ob der Absender sich daran hält, weiß die App nicht. Kommt nach 14 Tagen noch Post, steht dort
**Es kommt weiter Post**. Dann kannst du sie als Spam markieren.

Bei einer Webseite steht nur **Abmeldeseite geöffnet am …**, denn was du dort getan hast, sieht die
App nicht.

## Alle Newsletter auf einen Blick {#uebersicht}

Unter [Statistik → Newsletter](/newsletters) steht jeder Newsletter und Verteiler mit der Zahl seiner
Mails, den ungelesenen und dem Stand der Abmeldung. Schneller kommst du über **Newsletter** in der
Seitenleiste dorthin. Den Eintrag kannst du [ausblenden](mail-list#ausblenden).

- **Sortieren:** Ein Klick auf „Mails“ oder „Letzte Mail“ stellt die meisten oder die neuesten nach oben.
- **Suchen:** Das Suchfeld findet Name und Adresse in allen Newslettern, nicht nur in den gezeigten.
- **Mails ansehen:** Ein Klick auf den Absender oder die Zahl zeigt die Mails genau dieses Newsletters. Dort
  stehen auch die aus Spam-Ordner und Papierkorb, die in der Übersicht nicht mitzählen.

Hast du denselben Newsletter in zwei Postfächern, steht
er zweimal da, denn jede Adresse muss einzeln abgemeldet werden.
