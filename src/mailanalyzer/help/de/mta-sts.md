---
title: MTA-STS, DANE und TLS-RPT
section: knowledge
order: 84
keywords: [MTA-STS, DANE, TLSA, DNSSEC, TLS-RPT, REQUIRETLS, TLS-Required, Transport, Verschlüsselung erzwingen]
summary: >-
  Mit MTA-STS und DANE legt eine Domain fest, dass Mails an sie nur verschlüsselt zugestellt
  werden dürfen. TLS-RPT sammelt Berichte über Probleme dabei. Die App fragt das für Absender-
  Domains und die Domains deiner Postfächer ab.
---

## In einem Satz {#kurz}

MTA-STS und DANE verhindern, dass ein Angreifer die Verschlüsselung zwischen zwei Mailservern
einfach abschaltet.

## Wie im Alltag {#alltag}

[TLS](tls) zwischen Mailservern ist meist freiwillig: Bietet die Gegenseite keine
Verschlüsselung an, geht die Mail eben offen. Ein Angreifer auf der Leitung kann das Angebot
unterdrücken. MTA-STS und DANE sind ein Schild an der Tür: „Nur mit Geldtransporter anliefern.“

## So funktioniert es {#wie}

- **MTA-STS** (RFC 8461): Die Domain veröffentlicht im DNS einen Eintrag `_mta-sts` und auf
  einer Webseite eine Regel (Policy): welche Mailserver gültig sind und ob TLS Pflicht ist
  (`enforce`), nur beobachtet wird (`testing`) oder abgeschaltet ist (`none`).
- **REQUIRETLS / TLS-Required** (RFC 8689): Der Absender verlangt TLS auf dem ganzen Weg – oder
  erlaubt mit `TLS-Required: No` ausdrücklich eine Zustellung ohne.

### DANE {#dane}

Die Domain hinterlegt im DNS den Fingerabdruck ihres Server-Zertifikats (TLSA-Eintrag,
RFC 7672). Das zählt nur, wenn die DNS-Antwort mit DNSSEC unterschrieben ist.

### TLS-RPT {#tls-rpt}

Die Domain nennt eine Adresse, an die andere Server Berichte über gescheiterte verschlüsselte
Zustellungen schicken (RFC 8460).

Wichtig: Diese Regeln gelten für Mails **an** die Domain. Bei einer Absender-Domain zeigen sie,
wie ernst sie Verschlüsselung nimmt – über die Echtheit einer einzelnen Mail sagen sie nichts.

## Was du in der App siehst {#ergebnis}

- Im Reiter **Verschlüsselung** stehen für jede Station, ob sie TLS genutzt hat und ob die
  Version veraltet ist (TLS 1.0/1.1, SSLv3).
- Darunter die Prüfungen der **Absender-Domain** und der **Domains deiner Postfächer**:
  MTA-STS-Modus und ob die Mailserver zur Regel passen, DANE, TLS-RPT. Bei einer Adresse eines
  Mail-Anbieters ist das dessen Domain – sie gilt für alle Postfächer dort und zeigt, wie gut
  Mail an dich unterwegs geschützt ist.
- Die [Statistik](statistics) zählt Absender-Domains mit MTA-STS, DANE und TLS-RPT.

[[shot:tab-crypto-transport|Im Reiter Verschlüsselung: TLS je Station und die Prüfungen der Absender-Domain]]

Verlangt die Absender-Domain TLS für Mail, die sie empfängt, und lief diese Mail über eine
Station ohne erkennbares TLS, steht dort ein Hinweis. Für ihren eigenen Versand gilt die Regel
nicht – der Hinweis ist nur ein Indiz. In die Ampel fließen diese Prüfungen nicht ein.

### DANE „nicht prüfbar“ {#nicht-pruefbar}

Ob ein TLSA-Eintrag echt ist, kann nur ein DNS-Server bestätigen, der DNSSEC selbst prüft
(validierender Resolver). Ist in den Einstellungen keiner eingetragen, zeigt die App
„nicht prüfbar“ statt „fehlt“.

## Einstellungen {#einstellungen}

Unter **Einstellungen › Funktionen › Verschlüsselung prüfen** lässt sich jede Abfrage einzeln
abschalten. Die App fragt einmal pro Domain und prüft nach einer Woche erneut; Webseiten lädt sie
nur über HTTPS, ohne Weiterleitungen und nur von öffentlichen Adressen.

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- MTA-STS: TXT `_mta-sts.<domain>` mit `v=STSv1`, Policy von
  `https://mta-sts.<domain>/.well-known/mta-sts.txt` (höchstens 64 KB), Abgleich der MX-Namen
  mit den `mx:`-Mustern (`*.` steht für genau eine Ebene).
- DANE: MX der Domain (bis zu drei), TLSA `_25._tcp.<mx>` über den eingestellten Resolver mit
  DO-Bit; gezählt wird nur eine Antwort mit gesetztem AD-Bit. TLSA ohne AD: „ohne DNSSEC –
  zählt nicht“.
- TLS-RPT: TXT `_smtp._tls.<domain>` mit `v=TLSRPTv1`.
- Hop-Bewertung aus den `Received`-Kopfzeilen; sie stammen unterhalb der
  [Trust-Boundary](mail-route#wie) vom Absender und sind unbelegt.
[[/details]]
