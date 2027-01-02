---
title: BIMI – das Markenlogo
section: knowledge
order: 70
keywords: [BIMI, Logo, Marke, VMC, CMC, Markenzertifikat, Zertifikat, Brand Indicators]
summary: >-
  Mit BIMI kann eine Firma ihr Logo neben ihren Mails anzeigen lassen. Das Logo allein beweist
  nichts – erst ein geprüftes Markenzertifikat (VMC) macht es aussagekräftig.
---

## In einem Satz {#kurz}

BIMI lässt eine Firma ihr Logo neben ihren Mails zeigen – aber nur, wenn die Mail sicher von ihr
kommt, und aussagekräftig ist das Logo erst mit einem geprüften Markenzertifikat.

## Wie im Alltag {#alltag}

Ein Logo auf einem Briefumschlag kann jeder drucken. Anders ist es mit einem Stempel, den eine
unabhängige Stelle vergibt, nachdem sie geprüft hat: Diese Marke gehört wirklich dieser Firma.
Ob die Firma seriös ist, sagt der Stempel nicht. So ein Stempel ist das Markenzertifikat (VMC).

## So funktioniert es {#wie}

[[diagram:bimi]]

1. Die Domain trägt im DNS ein, wo ihr Logo liegt – und wenn vorhanden, wo ihr
   Markenzertifikat liegt.
2. Voraussetzung ist eine strenge [DMARC-Regel](dmarc#policy): „quarantine“ oder „reject“ für
   alle Mails.
3. Die einzelne Mail muss [DMARC](dmarc) bestehen.
4. Erst dann darf ein Mailprogramm das Logo anzeigen.

**Ohne Zertifikat** kann jeder, der eine Domain mit strenger DMARC-Regel betreibt, irgendein Logo
eintragen – auch das einer fremden Firma. **Mit Zertifikat** hat eine Zertifizierungsstelle
geprüft, dass Logo und Domain zur selben Marke gehören – nicht, dass die Firma vertrauenswürdig
ist.

Auch dann gilt: Das Logo bestätigt die Domain. Ob es die Domain ist, die du erwartest, zeigt
die Adresse.

## Was du in der App siehst {#ergebnis}

Das Logo erscheint neben dem Absender. Fährst du mit der Maus darüber, steht dort „geprüftes
Markenzertifikat von …“ oder „ohne Zertifikat“.

Die App zeigt ein Logo nur, wenn

- die Mail DMARC besteht und dein Provider nicht widerspricht,
- die Ampel grün ist und – bei Kontakten – die Mail bestätigt ist wie gewohnt,
- die Mail rechtzeitig geprüft und nicht hochgeladen wurde.

Hat der Absender in deinem Adressbuch ein Foto, steht an dieser Stelle das
[Bild des Kontakts](contacts#bild-an-mail).

In der Grundeinstellung zeigt sie nur Logos **mit** Markenzertifikat. Unter
[Darstellung](/settings?tab=display) kannst du Logos ganz abschalten oder auch solche ohne
Zertifikat zulassen.

Der Abschnitt BIMI im Reiter **Authentifizierung** zeigt:

- [[pill:pass]] – die Voraussetzungen sind erfüllt, ein Logo darf erscheinen.
- [[pill:fail]] – es gibt einen BIMI-Eintrag, aber die DMARC-Regel ist zu schwach oder diese
  Mail besteht DMARC nicht.
- [[pill:neutral]] – Eintrag ohne Logo (die Domain will ausdrücklich keins).
- [[pill:none]] – die Domain nutzt kein BIMI.

[[shot:bimi-logo|Ein Markenlogo neben dem Absender, mit Hinweis auf das Zertifikat]]

## Was du tun solltest {#tun}

Verlass dich nie allein auf ein Logo. Ein Logo mit Zertifikat ist ein gutes Zeichen, ersetzt
aber nicht den Blick auf die Absenderadresse.

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- Record `<selector>._bimi.<domain>` (Fallback Org-Domain), Tags `l=` (SVG) und `a=` (PEM mit
  VMC/CMC). Ohne `l=` und `a=`: Opt-out (`neutral`).
- Voraussetzung im Modul: `p=quarantine` oder `reject` ohne Testmodus (`pct=100`, kein `t=y`)
  und DMARC `pass` dieser Mail; für eine Subdomain gilt die Regel, die DMARC für sie anwendet
  (`sp=` der Org-Domain). Ein Zertifikat ist für `pass` nicht nötig; die Zusammenfassung sagt
  „mit VMC/CMC“ oder „ohne Zertifikat“.
- Die Analyse beachtet einen `BIMI-Selector`-Header. Das Logo lädt die App aber nur mit dem
  Selector `default` – ein Selector pro Empfänger würde das Logo zum Tracking-Pixel machen.
- Abruf durch den Server, nie durch den Browser: einmal pro Domain, nur HTTPS, keine privaten
  Adressen, Größenlimit 32 KB (SVG), erneute Prüfung nach 7 Tagen.
- Mit Zertifikat stammt das Logo aus dem Zertifikat selbst (Logotype-Extension, RFC 3709). Die
  Kette muss bei einer anerkannten BIMI-Wurzel enden; das Zertifikat muss gültig sein, die
  BIMI-Key-Usage (`1.3.6.1.5.5.7.3.31`) tragen und die Domain nennen. Sperrlisten (CRL, OCSP)
  prüft die App nicht.
- Ein `BIMI-Location`-Header sollte vom Provider stammen; der Absender kann ihn ebenso setzen.
  Die App zeigt ihn nur an und nutzt ihn nicht.
- Jedes SVG wird aus einer Allowlist (SVG Tiny PS) neu aufgebaut: keine Skripte, keine externen
  Verweise.
[[/details]]
