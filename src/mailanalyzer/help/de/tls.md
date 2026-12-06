---
title: TLS – Verschlüsselung unterwegs
section: knowledge
order: 80
keywords: [TLS, Verschlüsselung, Transport, STARTTLS, ESMTPS, abhören, MTA-STS, DANE]
summary: >-
  TLS verschlüsselt die Verbindung zwischen zwei Servern, damit niemand mitliest, der die Leitung
  abhört. Die App zeigt, was die Server darüber in die Mail geschrieben haben – mehr nicht.
---

## In einem Satz {#kurz}

TLS verschlüsselt die Strecke zwischen zwei Servern, sagt aber nichts darüber, ob der Absender
echt ist.

## Wie im Alltag {#alltag}

Eine Postkarte kann jeder lesen, der sie in die Hand bekommt. Ein Brief im verschlossenen
Geldtransporter nicht. TLS ist der Geldtransporter – aber nur für die Strecke zwischen zwei
Stationen. In der Station selbst wird der Brief ausgeladen und liegt offen da.

## So funktioniert es {#wie}

[[diagram:tls]]

Wenn zwei Server sich verbinden, handeln sie eine Verschlüsselung aus. Danach kann niemand, der
die Leitung nur abhört, mitlesen. Gegen einen Angreifer, der sich gezielt dazwischenschaltet,
schützt das erst, wenn der Empfänger es mit [MTA-STS oder DANE](mta-sts) verlangt.

Drei Dinge leistet TLS **nicht**:

- Es bestätigt nicht den Absender. Auch Betrüger verschlüsseln.
- Auf den Servern selbst liegt die Mail unverschlüsselt.
- Verschlüsselt jede Station die nächste Strecke? Das weißt du nur aus deren eigenen Angaben.

## Was du in der App siehst {#ergebnis}

Die App liest nur, was die Server selbst in ihre Stempel („Received“) geschrieben haben:

- Im Reiter **Route** zeigt die Spalte „Protokoll / TLS“ für jede Station die TLS-Version, wenn
  sie notiert wurde.
- Die Zusammenfassung über der Route nennt Stationen im Internet ohne erkennbares TLS.
- Kam die Mail bei deinem Provider ohne erkennbares TLS an, steht dort ein Hinweis.
- Die [Statistik](statistics) zeigt unter „Verschlüsselung beim Transport“, bei wie vielen Mails
  TLS an allen, an einigen oder an keiner Station erkennbar war.

- Der Reiter **Verschlüsselung** bewertet jede Station (gut, veraltet, ohne erkennbares TLS) und zeigt, ob
  die Absender-Domain und die Domains deiner Postfächer [MTA-STS, DANE und TLS-RPT](mta-sts) nutzen.

TLS beeinflusst die Ampel nicht. Zertifikate der beteiligten Server prüft die App nicht.
Ende-zu-Ende-Verschlüsselung (S/MIME, OpenPGP) erklärt die Seite [S/MIME und OpenPGP](e2e).

[[shot:tab-crypto-transport|TLS je Station im Reiter Verschlüsselung]]

[[shot:stats-tls|Die Statistik-Karte „Verschlüsselung beim Transport“]]

## Was du tun solltest {#tun}

Für die Frage „echt oder Betrug?“ musst du hier nichts tun. Fehlendes TLS bei einer Station ist
ein Hinweis auf veraltete Technik, kein Zeichen für Fälschung.

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- Erkannt werden TLS-Version und Cipher aus dem Text des `Received`-Headers (z. B.
  `TLSv1.3`, `cipher=…`) sowie Protokolle `ESMTPS`/`ESMTPSA` (RFC 3848), dann als „TLS (laut
  Protokoll)“.
- Bewertet werden nur Hops mit öffentlicher IP; interne Weiterleitungen zählen nicht.
- Angaben unterhalb der [Trust-Boundary](mail-route#wie) stammen vom Absender und sind
  unbelegt.
- Veraltet heißt: SSLv3, TLS 1.0 oder 1.1. `TLS-Required: No` (RFC 8689) wird angezeigt.
- MTA-STS, DANE und TLS-RPT werden pro Domain abgefragt (abschaltbar), siehe [hier](mta-sts#fachleute).
- Nicht geprüft: Zertifikatsketten der beteiligten Server.
[[/details]]
