---
title: Wie eine E-Mail reist
section: knowledge
order: 10
keywords: [Server, Umschlag, Briefkopf, Return-Path, From, DNS, Zustellung, Absender, Received, SMTP]
summary: >-
  Eine Mail wandert über mehrere Server bis in dein Postfach. Wie beim Brief gibt es einen
  Umschlag für die Post und einen Briefkopf zum Lesen – und beides beschriftet der Absender selbst.
---

## In einem Satz {#kurz}

Eine E-Mail reist von Server zu Server bis in dein Postfach – und den Absender, der oben steht,
hat der Absender selbst hingeschrieben.

## Wie im Alltag {#alltag}

Denk an einen Brief. Du gibst ihn bei deiner Post ab. Die bringt ihn zur Post am Wohnort des
Empfängers, und die wirft ihn in den Briefkasten.

Auf dem **Umschlag** steht, wohin der Brief soll und wohin er zurückgeht, wenn er nicht
ankommt. Im **Briefkopf** steht, wer schreibt. Niemand prüft den Briefkopf. Du könntest auch
„Finanzamt“ darüberschreiben.

Bei E-Mail ist es genauso. Deshalb gibt es zusätzliche Prüfungen. Sie sind in den nächsten
Artikeln erklärt.

## So funktioniert es {#wie}

[[diagram:how-mail-travels]]

1. Das Mailprogramm des Absenders gibt die Mail an den **Ausgangs-Server** seines Anbieters.
2. Der schlägt im **DNS** nach, welcher Server Mails für die Empfänger-Adresse annimmt. Das
   DNS ist das öffentliche Telefonbuch des Internets. Jede Domain – der Teil hinter dem @ –
   trägt dort ihre Angaben ein.
3. Der Ausgangs-Server liefert die Mail beim **Eingangs-Server** des Empfängers ab. Manchmal
   liegen weitere Stationen dazwischen.
4. Jede Station setzt einen Stempel oben auf die Mail: wann, von wem, an wen. Diese Stempel
   heißen „Received“ (mehr dazu in [Die Route einer Mail](mail-route)).
5. Die Mail liegt im Postfach. Dein Mailprogramm – oder diese App – holt sie dort ab.

Eine Mail hat zwei Absenderangaben:

- **Umschlag** (Return-Path): die Rücksende-Adresse für Fehlermeldungen. Du siehst sie
  normalerweise nicht.
- **Briefkopf** (From): der Absender, den dein Mailprogramm anzeigt.

Beide dürfen verschieden sein, bei Newslettern ist das normal. Im DNS steht außerdem, welche
Server für eine Domain senden dürfen ([SPF](spf)), mit welchem Schlüssel sie ihr Siegel prüfen
lässt ([DKIM](dkim)) und welche Hausregeln sie hat ([DMARC](dmarc)).

## Was du in der App siehst {#ergebnis}

- Oben in jeder Mail steht, wie viele Stempel („Received“) und wie viele digitale Siegel
  („DKIM-Signaturen“) sie trägt.
- Im Reiter **Header** zeigt der Bereich „Wichtige Header“ unter anderem `From` (Briefkopf)
  und `Return-Path` (Umschlag).
- Im Reiter **Route** siehst du die Stationen der Reise, die älteste zuerst.
- Im Reiter **Authentifizierung** listet „DNS-Abfragen“ jede Auskunft aus dem DNS mit Uhrzeit.
  So bleibt ein Ergebnis auch später nachvollziehbar.

[[shot:headers-tab|Der Reiter Header: From und Return-Path stehen getrennt]]

## Was du tun solltest {#tun}

Nichts Besonderes. Merk dir nur: Der angezeigte Absender ist zunächst bloß Text. Ob er stimmt,
zeigen erst die Prüfungen – vor allem [DMARC](dmarc).

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- Transport per SMTP (RFC 5321). `MAIL FROM` (Envelope-Sender) und `RCPT TO` stehen nur im
  Protokoll; der zustellende Server schreibt den Envelope-Sender als `Return-Path` in die Mail.
  Bounces haben einen leeren Envelope-Sender (`<>`).
- Nachrichtenformat RFC 5322: `From`, `Sender`, `Reply-To`, `Date` und `Message-ID` schreibt
  der Absender, niemand prüft sie unterwegs.
- Zustellung über MX-Records; jede Station setzt einen `Received`-Header (Trace-Feld) oben auf.
- Die App speichert jede Mail bytegenau (SHA-256-adressiert) und analysiert diese Kopie. Jede
  DNS-Antwort, die eine Prüfung verwendet, wird mit Zeitstempel gespeichert (Reiter
  Authentifizierung → DNS-Abfragen).
- Hochgeladene Mails haben keinen Provider-Kontext, siehe [Route](mail-route#fachleute).
[[/details]]
