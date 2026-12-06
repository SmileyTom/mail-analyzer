---
title: DKIM – das digitale Siegel
section: knowledge
order: 40
keywords: [DKIM, Signatur, Siegel, verändert, Schlüssel, DomainKeys, Selector, Body-Hash, l=]
summary: >-
  Der Absender-Server versiegelt die Mail digital. Passt das Siegel beim Empfang, wurden die
  gesiegelten Teile unterwegs nicht verändert, und die Domain, die gesiegelt hat, steht für die
  Mail ein.
---

## In einem Satz {#kurz}

DKIM ist ein digitales Siegel: Ist es unversehrt, wurden die gesiegelten Teile unterwegs nicht
verändert, und die siegelnde Domain steht für die Mail ein.

## Wie im Alltag {#alltag}

Früher wurden wichtige Briefe mit Wachs versiegelt. Das Siegel zeigte zweierlei: Der Brief
wurde nicht geöffnet. Und das Wappen im Wachs verriet, wer gesiegelt hat. Das Muster des
Wappens war bekannt, jeder konnte es vergleichen.

## So funktioniert es {#wie}

[[diagram:dkim]]

1. Der Absender-Server berechnet aus dem Text und wichtigen Kopfzeilen (Absender, Betreff,
   Datum …) eine Art Fingerabdruck. Den unterschreibt er mit einem **geheimen Schlüssel**.
   Das Ergebnis ist das Siegel, es reist in der Mail mit.
2. Den passenden **öffentlichen Schlüssel** – das bekannte Wappen – veröffentlicht die Domain
   im DNS.
3. Der Empfänger holt diesen Schlüssel und prüft das Siegel. Passt es, ist das Ergebnis
   [[pill:pass]].

Wichtig: Das Siegel nennt die Domain, die gesiegelt hat. Das muss nicht die Domain im
angezeigten Absender sein – Newsletter-Dienste siegeln oft mit ihrer eigenen. Ob beides
zusammenpasst, prüft [DMARC](dmarc#alignment).

Verändert jemand die Mail nach dem Siegeln – etwa eine Mailingliste, die eine Fußzeile
anhängt –, bricht das Siegel. Wer die Mail zuletzt verschickt hat, sagt das Siegel nicht: Eine
gesiegelte Mail kann jemand unverändert ein zweites Mal verschicken.

## Was du in der App siehst {#ergebnis}

Im Reiter **Authentifizierung** hat jedes Siegel eine eigene Karte: Ergebnis, siegelnde Domain,
welche Kopfzeilen gesiegelt sind und wie lang der Schlüssel ist.

- [[pill:pass]] – das Siegel ist unversehrt.
- [[pill:fail]] – das Siegel passt nicht. Die App sagt dazu, ob der Inhalt verändert wurde
  („Body-Hash stimmt nicht“).
- [[pill:none]] – die Mail trägt kein Siegel.
- [[pill:neutral]] – nicht prüfbar, weil nur die Kopfzeilen gespeichert sind.
- [[pill:temperror]] – der Schlüssel war im DNS gerade nicht abrufbar.
- [[pill:permerror]] – der Schlüssel ist unbrauchbar (zum Beispiel zu kurz), oder das Siegel
  nutzt das veraltete Verfahren rsa-sha1.

Die App prüft mit dem Schlüssel, der **zum Zeitpunkt ihrer Prüfung** im DNS steht. Bei alten
Mails – etwa beim ersten Einlesen eines Postfachs – ist das lange nach der Zustellung.
Absender tauschen ihre Schlüssel regelmäßig. Das Siegel kann dann scheitern, obwohl es bei der
Zustellung gültig war. Die App weist darauf hin.

Ein [[pill:warn]] unter **Auffälligkeiten** gibt es, wenn das Siegel nur den Anfang der Mail
abdeckt oder eine sichtbare Kopfzeile doppelt vorkommt.

[[shot:auth-dkim|Eine DKIM-Karte im Reiter Authentifizierung]]

## Was du tun solltest {#tun}

Ein [[pill:fail]] bei einer Mail über eine Mailingliste oder Weiterleitung ist häufig harmlos –
schau dann auf [ARC](arc) und die [Route](mail-route). Entscheidend für den Absender ist
[DMARC](dmarc).

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- RFC 6376, Ed25519 nach RFC 8463, Schlüssellänge nach RFC 8301. Prüfung mit dkimpy,
  Mindestlänge 1024 Bit; kürzere Schlüssel ergeben `permerror`. Die Statistik nennt RSA unter
  2048 Bit „schwach“.
- Angezeigt pro Signatur: `d=`, `s=`, `a=`, `c=`, `i=`, `t=`/`x=`, Header-Liste `h=`,
  übersignierte Header, vorhandene aber nicht signierte Header (`subject`, `to`, `date`,
  `reply-to`, `cc`), „From ist nicht signiert!“, Key-Record mit Abrufzeit, widerrufene Keys
  (`p=` leer).
- `l=` zählt die Bytes des Bodys nach der Kanonisierung aus `c=` (RFC 6376 §3.4.4, §3.5). Ist
  der kanonisierte Body länger als signiert, meldet das Indikator-Modul „Nicht signierter Inhalt
  angehängt“ – maßgeblich ist die Signatur, mit der DMARC besteht.
- `a=rsa-sha1` wird nach RFC 8301 §3.1 weder geprüft noch gewertet (`permerror`); eine solche
  Signatur trägt nie zu DMARC bei.
- Doppelte angezeigte Header (`Subject`, `To`, `Cc`, `Date`, `Reply-To`), die nicht übersigniert
  sind: „Kopfzeile doppelt – angezeigter Wert nicht sicher signiert“.
- Nur Header gespeichert (große Mail oder hochgeladene Internetkopfzeilen): `b=` wird über die
  Header geprüft, `bh=` übersprungen. Passt es, `neutral`; scheitert schon das, `fail`.
- Hinweis „Nachträglich geprüft“, wenn die eigene Prüfung mehr als 30 Tage nach der Zustellung
  lief (Zustellzeit beim Provider, nicht `Date`). Die Ampel stützt sich dann auf das Ergebnis
  deines Providers bei der Zustellung; fehlt es, wird ein DMARC-`fail` gelb, siehe
  [DMARC](dmarc#ergebnis).
- Ist ein Schlüssel wegen eines DNS-Fehlers (Timeout, SERVFAIL) nicht abrufbar, zeigt die
  Signatur `temperror` statt `fail`; das Ergebnis ist `temperror`, wenn keine Signatur besteht.
- Updates der App prüfen DKIM nicht neu – die Schlüssel von heute passen zu alten Mails oft nicht
  mehr. Neu bewertet wird nur, was ohne Schlüssel geht (`l=`, Verfahren); der Zeitpunkt der
  Prüfung bleibt.
[[/details]]
