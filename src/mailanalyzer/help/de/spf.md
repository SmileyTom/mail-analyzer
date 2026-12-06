---
title: SPF – die Liste der erlaubten Server
section: knowledge
order: 30
keywords: [SPF, Sender Policy Framework, Server, IP-Adresse, erlaubt, softfail, Return-Path, Envelope]
summary: >-
  Eine Domain veröffentlicht, welche Server Mails für sie verschicken dürfen. Der Empfang prüft,
  ob der einliefernde Server auf dieser Liste steht.
---

## In einem Satz {#kurz}

SPF ist die öffentliche Liste einer Domain, welche Server in ihrem Namen Mails abschicken dürfen.

## Wie im Alltag {#alltag}

Eine Firma hinterlegt beim Pförtner eine Liste ihrer Boten. Kommt ein Bote mit einem Paket
„von der Firma“, schaut der Pförtner nach: Steht er auf der Liste? Wenn nicht, ist Vorsicht
angesagt.

Aber Achtung: Der Pförtner prüft nur den Absender auf dem **Umschlag**, nicht den Briefkopf.

## So funktioniert es {#wie}

[[diagram:spf]]

1. Die Domain trägt im DNS ein, welche Server für sie senden dürfen.
2. Ein Server liefert eine Mail beim Empfänger ab. Der Empfänger sieht dabei dessen
   **IP-Adresse** – die Hausnummer des Servers im Internet.
3. Der Empfänger nimmt die Domain aus der Rücksende-Adresse (Return-Path, siehe
   [Wie eine E-Mail reist](how-mail-travels#wie)) und schlägt deren Liste nach.
4. Steht die IP-Adresse darauf, ist das Ergebnis [[pill:pass]].

SPF hat zwei Schwächen. Es prüft die Rücksende-Adresse, nicht den angezeigten Absender. Und
bei Weiterleitungen schickt plötzlich ein Server ab, der nicht auf der Liste steht. Beides
löst erst [DMARC](dmarc) zusammen mit [DKIM](dkim).

## Was du in der App siehst {#ergebnis}

Im Reiter **Authentifizierung** stehen zwei Ergebnisse nebeneinander: das deines Providers bei
der Zustellung und die **eigene Prüfung** der App. Darunter zeigt der Abschnitt SPF, welcher
Server geprüft wurde, für welche Domain und mit welchem Eintrag.

- [[pill:pass]] – der Server steht auf der Liste.
- [[pill:fail]] – die Domain sagt ausdrücklich: Dieser Server darf nicht.
- [[pill:softfail]] – eher nicht erlaubt, die Domain will aber nicht hart ablehnen.
- [[pill:neutral]] – die Domain macht keine Aussage.
- [[pill:none]] – es gibt keine Liste, oder der einliefernde Server war nicht feststellbar.
- [[pill:temperror]] – das DNS hat gerade nicht geantwortet.
- [[pill:permerror]] – die Liste der Domain ist fehlerhaft.

Die Ampel nutzt SPF nicht allein, sondern nur über [DMARC](dmarc).

[[shot:auth-spf|Der SPF-Abschnitt im Reiter Authentifizierung]]

## Was du tun solltest {#tun}

Ein SPF-Ergebnis allein sagt wenig über den angezeigten Absender. Schau auf DMARC. Ein
[[pill:fail]] bei einer weitergeleiteten Mail ist häufig harmlos.

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- RFC 7208. Geprüft wird `check_host(IP, Domain, Sender)` mit der Domain aus `MAIL FROM`
  (Scope `mfrom`); bei leerem Envelope-Sender `postmaster@<HELO>` (Scope `helo`).
- Die verbindende IP ermittelt die App in dieser Reihenfolge: `client-ip` aus einem
  `Received-SPF` des Providers, `policy.iprev`/`smtp.remote-ip` aus dessen
  `Authentication-Results` (beide nur, wenn innerhalb der [Trust-Boundary](mail-route#wie)
  gesetzt), sonst der erste Hop von außerhalb der Trust-Boundary, ohne passende Boundary der
  oberste Received-Header mit öffentlicher IP („Heuristik“). Die Methode steht unter
  „Verbindende IP“. Diese geschätzte IP kann vom Absender stammen: Ein SPF-`pass` darauf bestätigt
  den Absender für [DMARC](dmarc) nicht allein.
- `MAIL FROM` kommt aus `Return-Path`, sonst aus `Received-SPF`/`Authentication-Results`.
- Ausgewertet wird mit dem DNS zum Zeitpunkt der Prüfung (pyspf, Ergebnisse 1 h gecacht,
  `temperror` 10 min).
  Wird eine Mail nach einem Update neu analysiert und die verbindende IP ist dieselbe, bleibt
  das alte Ergebnis stehen – geänderte Records würden sonst ein falsches `fail` erzeugen.
- Angezeigt werden außerdem rDNS (PTR) und ob er forward-confirmed ist (FCrDNS).
- Typische `permerror`-Ursachen: mehr als 10 DNS-Lookups, mehrere `v=spf1`-Records, Syntaxfehler.
[[/details]]
