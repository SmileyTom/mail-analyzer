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

- [[pill:pass]] – grün möglich: „Absender bestätigt: Die Mail kommt wirklich von …“.
- [[pill:fail]] – rot: „Absender nicht bestätigt“. Das gilt unabhängig von der Regel der Domain,
  auch bei „none“.
- [[pill:fail]], aber dein Provider hat bei der Zustellung bestanden – gelb: „Bei der Zustellung
  bestätigt, heute nicht mehr prüfbar.“ Meist hat der Absender inzwischen seine Schlüssel
  gewechselt.
- [[pill:pass]], aber dein Provider meldete bei der Zustellung „fail“ – gelb: „Widersprüchlich“.
- [[pill:none]] – die Domain hat keine Regel. In der Grundeinstellung gelb: „Der Absender lässt
  sich nicht sicher bestätigen.“
- [[pill:neutral]] – nur Kopfzeilen gespeichert, nicht prüfbar.
- [[pill:permerror]] – keine, mehrere oder eine mehrdeutige Absenderzeile.

Im Reiter **Authentifizierung** siehst du die Regel der Domain und, ob SPF und DKIM „aligned“
sind. Die [Statistik](statistics) zeigt, welcher Anteil deiner Mails DMARC besteht und wie gut
deine Absender geschützt sind.

[[shot:auth-tab|Vergleich Provider – eigene Prüfung und der DMARC-Abschnitt]]

[[shot:stats-auth|Die Statistik: DMARC-Anteil und Schutzniveau der Absender]]

## Was du tun solltest {#tun}

- Rot wegen DMARC: Die Absenderadresse ist sehr wahrscheinlich gefälscht. Nicht antworten,
  nichts anklicken.
- Gelb ohne DMARC: Die Domain schützt sich nicht. Prüf die Mail besonders genau.
- Grün heißt nur: Die Mail kommt von dieser Domain. Ob es die richtige Domain ist, siehst du an
  der Adresse.

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- RFC 7489. Record unter `_dmarc.<From-Domain>`, sonst `_dmarc.<Org-Domain>`; Org-Domain über
  die Public Suffix List. Wird der Record an der Org-Domain gefunden, gilt `sp=` (falls gesetzt).
- Alignment nach `adkim=`/`aspf=` (`r` Standard, `s` strikt). DKIM: `d=` einer bestandenen
  Signatur; SPF: Domain aus `MAIL FROM` (bzw. HELO).
- Die eigene Prüfung baut auf den eigenen DKIM- und SPF-Ergebnissen auf. `p=`, `sp=`, `pct=` und
  `rua=` werden angezeigt; das Ergebnis `fail` hängt nicht von `p=` oder `pct=` ab.
- Provider-Ergebnis: `dmarc=` aus dem obersten `Authentication-Results` einer
  vertrauenswürdigen authserv-id, das innerhalb der [Trust-Boundary](mail-route#wie) gesetzt
  wurde. Nur dann zählt es für die Ampel.
- Ein eigenes `fail` wird gelb statt rot, wenn der Provider bei der Zustellung `dmarc=pass`
  gemeldet hat; `Date:` spielt dabei keine Rolle. Hochgeladene Mails haben kein
  vertrauenswürdiges Provider-Ergebnis; ein `fail` bleibt dort rot.
- Suche: `dmarc:fail`, `dmarc:none` usw.
[[/details]]
