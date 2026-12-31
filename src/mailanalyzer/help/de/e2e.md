---
title: S/MIME und OpenPGP – Ende-zu-Ende
section: knowledge
order: 82
keywords: [S/MIME, OpenPGP, PGP, GnuPG, verschlüsselt, signiert, Signatur, Zertifikat, Autocrypt, WKD, EFAIL, Header-Schutz]
summary: >-
  Ende-zu-Ende-verschlüsselte Mails kann nur lesen, wer den Schlüssel des Empfängers hat; signierte
  Mails zeigen, dass
  der Inhalt unverändert ist. Die App erkennt beides, prüft Signaturen und warnt vor schwachen
  Verfahren.
---

## In einem Satz {#kurz}

Verschlüsselung schützt den Inhalt auf dem ganzen Weg, eine Signatur bestätigt, dass er
unverändert vom Inhaber des Schlüssels kommt.

## Wie im Alltag {#alltag}

[TLS](tls) ist der Geldtransporter zwischen zwei Stationen – in jeder Station liegt der Brief
offen. Ende-zu-Ende-Verschlüsselung ist ein Tresor, den nur der Empfänger öffnen kann. Eine
Signatur ist ein Siegel mit dem persönlichen Stempel des Absenders.

## So funktioniert es {#wie}

Es gibt zwei verbreitete Verfahren, die nicht miteinander sprechen:

- **S/MIME** nutzt Zertifikate, die eine Zertifizierungsstelle ausstellt – ähnlich wie bei
  Webseiten. Das Zertifikat steckt in jeder signierten Mail.
- **OpenPGP** nutzt Schlüssel, die jeder selbst erzeugt. Wem ein Schlüssel gehört, muss man auf
  anderem Weg erfahren, zum Beispiel über das Web Key Directory (WKD) der Domain.

Beim Verschlüsseln wird die Mail für jeden Empfänger mit dessen öffentlichem Schlüssel
verpackt. Beim Signieren berechnet der Absender aus dem Inhalt eine Prüfsumme und unterschreibt
sie mit seinem privaten Schlüssel.

## Was du in der App siehst {#ergebnis}

- Neben dem Betreff: 🔒 **verschlüsselt**, ✓ **signiert** (gültig und bestätigt),
  **signiert, nicht bestätigt** oder ✗ **Signatur ungültig**.
- Der Reiter **Verschlüsselung** zeigt Verfahren, Empfänger (Schlüssel-IDs oder
  Zertifikats-Seriennummern), Algorithmen, Signaturstatus und Hinweise.
- Die [Statistik](statistics) zählt verschlüsselte und signierte Mails.

[[shot:tab-crypto|Der Reiter Verschlüsselung: verschlüsselt an zwei Empfänger, verborgener Betreff und der Autocrypt-Schlüssel des Absenders]]

Die Analyse sieht nur, für wen und wie verschlüsselt wurde – sie liest den Inhalt nicht. Ist die
[Verschlüsselung](encryption) eingeschaltet, entschlüsselt die App eine Mail an dich erst, wenn du
sie öffnest, und nur für dich ([Verschlüsselte Mails lesen](encryption#lesen)).

### Wann gilt eine Signatur als bestätigt? {#bestaetigt}

- **S/MIME:** Die Signatur passt, das Zertifikat führt zu einer bekannten
  Zertifizierungsstelle, war bei der Zustellung gültig, ist für E-Mail ausgestellt und nennt
  die Absenderadresse.
- **OpenPGP:** Die Signatur passt, und der Schlüssel kommt aus dem Web Key Directory der
  Absender-Domain und ist für die Absenderadresse beglaubigt. Ein Schlüssel nur aus der Mail
  selbst (Autocrypt-Kopfzeile, Anhang) belegt nichts – den kann jeder beilegen.

### Hinweise {#hinweise}

- **Schwache Verfahren:** RSA unter 2048 Bit, 3DES, SHA-1, OpenPGP ohne Integritätsschutz.
- **EFAIL-Muster:** ein verschlüsselter Teil zwischen unverschlüsselten HTML-Teilen. So
  versuchen Angreifer, entschlüsselten Text über einen Link nach außen zu schicken.
- **Nur teilweise geschützt:** Ein Teil ist signiert, ein anderer nicht – oft die Fußzeile
  einer Mailingliste.
- **Betreff sichtbar:** Der Betreff einer verschlüsselten Mail ist nicht verschlüsselt.

## Kopfzeilen-Schutz {#kopfzeilen}

Normalerweise sind Betreff und Absender nicht geschützt. Nach RFC 9788 stehen sie zusätzlich
im signierten oder verschlüsselten Teil; außen steht dann oft nur „...“ oder „[...]“. Weicht der
geschützte Absender vom sichtbaren ab, warnt die App.

## Und die Ampel? {#ampel}

Eine **ungültige** Signatur und ein Unterzeichner, der nicht der Absender ist, machen die Ampel
gelb. Eine **gültige** Signatur erscheint als guter Grund, ändert die Farbe aber nie: Sie
ersetzt die Prüfung des Absender-Servers ([DMARC](dmarc)) nicht.

## Was du tun solltest {#tun}

Meist nichts. Ist eine Signatur ungültig, frag beim Absender auf anderem Weg nach. Bei einem
EFAIL-Muster die Mail nicht in einem Mailprogramm entschlüsseln, das externe Inhalte lädt.

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- Erkannt: PGP/MIME (RFC 3156), Inline-PGP, `Autocrypt:`, angehängte Schlüssel, S/MIME
  (RFC 8551) `multipart/signed` und `application/pkcs7-mime` mit `signed-data`,
  `enveloped-data`, `authEnveloped-data`.
- OpenPGP-Signaturen v4 und v6 (RFC 9580): RSA, ECDSA P-256/384/521, EdDSA/Ed25519.
  Post-Quanten-Verfahren (RFC 9980) werden benannt, aber nicht geprüft.
- S/MIME-Ketten werden gegen die Wurzelzertifikate des Systems geprüft, optional mit eigenen
  Wurzeln (Einstellungen › Funktionen); Prüfzeitpunkt ist die Zustellung.
- Signiert wird der genaue Text des MIME-Teils; geprüft wird auf den Originalbytes.
- WKD-Abruf (abschaltbar, aus bei Neuinstallation): erweiterte und direkte Methode, nur HTTPS,
  ohne Weiterleitungen, Ergebnis eine Woche zwischengespeichert.
[[/details]]
