---
title: DMARC – die Hausregel des Absenders
section: knowledge
order: 50
keywords: [DMARC, Alignment, Policy, reject, quarantine, none, Absender bestätigt, Hausregel, gefälscht]
summary: >-
  DMARC verbindet SPF und DKIM mit dem angezeigten Absender. Die Domain legt fest, was mit Mails
  passieren soll, die das nicht schaffen. Es ist die wichtigste Prüfung für die Ampel.
---

## In einem Satz {#kurz}

DMARC prüft, ob der **angezeigte** Absender durch SPF oder DKIM bestätigt ist – und die Domain
sagt, was mit Mails geschehen soll, bei denen das nicht klappt.

## Wie im Alltag {#alltag}

Eine Firma hängt eine Hausregel aus: „Briefe mit unserem Briefkopf sind nur echt, wenn sie
unser Siegel tragen oder einer unserer Boten sie bringt. Alles andere bitte in den Papierkorb.“
Jetzt reicht es nicht mehr, *irgendein* Siegel zu haben. Es muss das Siegel **dieser** Firma sein.

## So funktioniert es {#wie}

[[diagram:dmarc]]

Die Domain im angezeigten Absender veröffentlicht ihre Regel im DNS. Der Empfänger prüft dann:

1. Hat [SPF](spf) bestanden – und gehört die Domain aus SPF zur Absender-Domain?
2. Oder hat ein [DKIM](dkim)-Siegel bestanden – und gehört die siegelnde Domain zur
   Absender-Domain?

Eines von beiden reicht. Dann ist das Ergebnis [[pill:pass]].

### Alignment: Passen die Domains zusammen? {#alignment}

„Alignment“ heißt: Die geprüfte Domain muss zum angezeigten Absender passen. Ein gültiges Siegel
von `newsletter-dienst.example.net` hilft einem Absender `example.org` nicht.

- **Locker** (Standard): Es reicht dieselbe Hauptdomain. `mail.example.org` passt zu `example.org`.
- **Streng**: Die Domains müssen exakt gleich sein.

### Die Regel: none, quarantine, reject {#policy}

Die Domain sagt, was mit Mails passieren soll, die DMARC nicht bestehen:

- **none** – nur beobachten, trotzdem zustellen.
- **quarantine** – in den Spam-Ordner.
- **reject** – gar nicht annehmen.

„reject“ schützt am besten vor gefälschten Absendern.

## Was du in der App siehst {#ergebnis}

DMARC entscheidet maßgeblich über die [Ampel](traffic-light):

- [[pill:pass]] – grün möglich: „Absender bestätigt: Die Mail stammt von …“. Darunter steht, was
  bestätigt hat: ein gültiges Siegel ([DKIM](dkim)), ein freigegebener Server ([SPF](spf)) oder
  beides.
- [[pill:fail]] – rot: „Absender nicht bestätigt“, auch wenn die Domain nur „none“ verlangt. Der
  Text richtet sich nach der Regel: Verlangt die Domain, solche Mails abzuweisen, ist die Adresse
  sehr wahrscheinlich gefälscht. Bei „none“ kann sie gefälscht sein – echte Mails scheitern
  selten, etwa nach einer Weiterleitung.
- [[pill:fail]], aber dein Provider hat bei der Zustellung bestanden – gelb: „Bei der Zustellung
  bestätigt“. Lief die eigene Prüfung erst lange danach, hat der Absender meist seine Schlüssel
  gewechselt; lief sie gleich, liegt es oft an einer DNS-Störung.
- [[pill:fail]], erst lange nach der Zustellung geprüft, und dein Provider hat kein Ergebnis
  hinterlassen – gelb: „Erst lange nach der Zustellung geprüft … Nicht bestätigt.“
- [[pill:pass]], aber dein Provider meldete bei der Zustellung „fail“ – gelb: „Widersprüchlich“.
- [[pill:pass]] nur über SPF, und die App kennt den einliefernden Server nicht sicher (hochgeladene
  Mail, keine passende [Vertrauensgrenze](mail-route#wie)) – höchstens gelb: „Absender nicht
  sicher bestätigt“.
- [[pill:none]] – die Domain hat keine Regel. In der Grundeinstellung gelb: „Der Absender lässt
  sich nicht sicher bestätigen.“
- [[pill:temperror]] – das DNS des Absenders hat nicht geantwortet. In der Grundeinstellung gelb:
  „Nicht prüfbar“. „Jetzt neu prüfen“ versucht es erneut.
- [[pill:neutral]] – nur Kopfzeilen gespeichert, nicht prüfbar.
- [[pill:permerror]] – keine, mehrere oder eine mehrdeutige Absenderzeile, oder die Domain hat
  mehrere DMARC-Einträge.

Im Reiter **Authentifizierung** siehst du die Regel der Domain und, ob SPF und DKIM „aligned“
sind. Die [Statistik](statistics) zeigt, welcher Anteil deiner Mails DMARC besteht und wie gut
deine Absender geschützt sind.

[[shot:auth-tab|Vergleich Provider – eigene Prüfung und der DMARC-Abschnitt]]

[[shot:stats-auth|Die Statistik: DMARC-Anteil und Schutzniveau der Absender]]

## Was du tun solltest {#tun}

- Rot wegen DMARC: Die Absenderadresse kann gefälscht sein – bei einer Domain, die Abweisung
  verlangt, sehr wahrscheinlich. Nicht antworten, nichts anklicken. Erwartest du die Mail, frag
  beim Absender auf einem anderen Weg nach.
- Gelb ohne DMARC: Die Domain schützt sich nicht, oder die Prüfung war nicht möglich. Prüf die
  Mail besonders genau.
- Grün heißt nur: Die Mail kommt von dieser Domain. Ob es die richtige Domain ist, siehst du an
  der Adresse.

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- RFC 7489 mit Teilen von RFC 9989 (DMARCbis, 2026). Record unter `_dmarc.<From-Domain>`, sonst
  `_dmarc.<Org-Domain>`; die Org-Domain bestimmt die App noch über die Public Suffix List, nicht
  über die DNS-Suche entlang der Domain-Hierarchie von RFC 9989 – die Ergebnisse weichen nur
  selten ab. Wird der Record an der Org-Domain gefunden, gilt `sp=` (falls gesetzt); existiert die
  Subdomain nicht (NXDOMAIN oder keine Antwort für A, AAAA und MX), gilt `np=` (falls gesetzt).
- Testmodus: `t=y` (RFC 9989) und `pct=0` gelten als „nur Test“; die Regel wird angezeigt, aber
  nicht als durchgesetzt gewertet.
- Alignment nach `adkim=`/`aspf=` (`r` Standard, `s` strikt). DKIM: `d=` einer bestandenen
  Signatur; SPF: Domain aus `MAIL FROM` (bzw. HELO).
- Die eigene Prüfung baut auf den eigenen DKIM- und SPF-Ergebnissen auf. `p=`, `sp=`, `pct=` und
  `rua=` werden angezeigt; das Ergebnis `fail` hängt nicht von `p=` oder `pct=` ab, nur sein
  Text: `quarantine`/`reject` (nicht bei `pct=0` oder `t=y`) heißt „sehr wahrscheinlich
  gefälscht“, sonst „kann gefälscht sein“.
- DNS-Fehler (Timeout, SERVFAIL) bei `_dmarc` oder beim Schlüssel einer ausgerichteten
  Signatur ergeben `temperror`, nicht „kein Record“ oder `fail`. Mehrere Records an einer
  Domain: `permerror`, kein Rückgriff auf die Org-Domain.
- Bestanden nur über SPF, und die verbindende IP stammt aus dem obersten `Received` ohne passende
  Trust-Boundary (geschätzt): zählt nur zusammen mit einem Provider-`pass`.
- Provider-Ergebnis: `dmarc=` aus den `Authentication-Results` vertrauenswürdiger authserv-ids,
  die innerhalb der [Trust-Boundary](mail-route#wie) gesetzt wurden; je Verfahren gilt das
  oberste. Das Muster `*.example.net` gilt dabei auch für die nackte authserv-id `example.net`.
  Fehlt ein solches, gilt ein `ARC-Authentication-Results` des Providers innerhalb der Grenze.
- Ein eigenes `fail`, `none` oder `temperror` wird gelb statt rot, wenn der Provider bei der
  Zustellung `dmarc=pass` gemeldet hat; ein Provider-`fail` bei eigenem `none`/`temperror` ist
  rot. Ohne Provider-Ergebnis wird ein `fail` gelb, wenn DKIM erst mehr als 30 Tage nach der
  Zustellung (Zeit beim Provider, nicht `Date:`) geprüft wurde. Hochgeladene Mails haben weder
  ein Provider-Ergebnis noch eine bekannte Zustellzeit; ein `fail` bleibt dort rot.
- Suche: `dmarc:fail`, `dmarc:none` usw.
[[/details]]
