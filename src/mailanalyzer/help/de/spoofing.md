---
title: Warum Absender gefälscht werden können
section: knowledge
order: 20
keywords: [Spoofing, gefälscht, Absender, Anzeigename, From, Betrug, Phishing, Marke, Fälschung]
summary: >-
  Den Absender einer Mail schreibt der Absender selbst – Name und Adresse. Schutz bieten erst
  Prüfungen wie DMARC und ein genauer Blick auf die echte Adresse.
---

## In einem Satz {#kurz}

Name und Adresse des Absenders sind nur Text, den jeder frei eintragen kann – erst technische
Prüfungen zeigen, ob die Mail wirklich von dort kommt.

## Wie im Alltag {#alltag}

Einen Brief kann jeder mit „Deine Bank“ unterschreiben. Auch einen gedruckten Briefkopf mit
Logo kann man nachmachen. Ob der Brief echt ist, merkst du erst, wenn du nachprüfst – zum
Beispiel mit einem Anruf bei der Nummer, die du selbst kennst.

## So funktioniert es {#wie}

[[diagram:spoofing]]

Eine Absenderzeile besteht aus zwei Teilen:

- dem **Anzeigenamen**, etwa „Deine Bank“. Den wählt der Absender völlig frei.
- der **Adresse** in spitzen Klammern, etwa `service@example.net`.

Viele Mailprogramme zeigen nur den Namen. Betrüger nutzen das: Der Name klingt vertraut, die
Adresse dahinter gehört jemand ganz anderem.

Auch die Adresse selbst lässt sich fälschen. Dagegen hilft [DMARC](dmarc): Eine Domain legt
fest, dass Mails in ihrem Namen nur von erlaubten Servern ([SPF](spf)) oder mit ihrem
digitalen Siegel ([DKIM](dkim)) kommen dürfen.

Zwei Lücken bleiben:

- Nicht jede Domain nutzt DMARC. Dann lässt sich ihre Adresse ungeprüft vortäuschen.
- Betrüger registrieren eigene Domains, die bekannten ähnlich sehen. Die bestehen DMARC
  problemlos – geprüft wird ja nur, ob die Mail von *dieser* Domain kommt. Mehr dazu unter
  [Doppelgänger-Domains](phishing-tricks#lookalike).

## Was du in der App siehst {#ergebnis}

- In der einfachen Ansicht steht unter dem Namen immer die **echte Absenderadresse**.
- Nennt der Name eine bekannte Firma, die Adresse gehört aber nicht zu ihr, ist die Ampel rot:
  „Gibt sich als … aus – kommt aber von …“. Die App kennt dafür rund 40 Firmen, die besonders
  oft vorgetäuscht werden.
- Steht im Namen eine andere E-Mail-Adresse, ist das [[pill:high]]. Nennt er eine fremde
  Domain, gibt es einen [[pill:warn]].
- Mehrere oder mehrdeutige Absenderzeilen sind [[pill:high]].
- Besteht die Mail DMARC nicht ([[pill:fail]]), ist die Ampel rot. Lässt sich der Absender gar
  nicht bestätigen, ist sie in der Grundeinstellung gelb.

[[shot:traffic-light-red|Rote Ampel: Der Name nennt eine Firma, die Adresse gehört nicht dazu]]

## Was du tun solltest {#tun}

- Schau immer auf die Adresse hinter dem Namen, nicht nur auf den Namen.
- Grün heißt im [Vorsichtig-Modus](traffic-light#vorsichtig): Die Mail stammt von dieser Domain.
  Ob die Domain die ist, die du erwartest, musst du selbst prüfen.
- Im Zweifel: Kontakt über einen Weg aufnehmen, den du selbst kennst – nicht über die Mail.

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- `From` (RFC 5322) wird vom Absender gesetzt. Envelope-Sender und `From` sind unabhängig;
  SPF prüft nur den Envelope, erst DMARC bindet das Ergebnis an die `From`-Domain.
- DMARC ergibt `permerror`, wenn nicht genau eine `From`-Zeile mit eindeutiger Adresse
  vorhanden ist. Das Indikator-Modul meldet „Mehrere From-Header“ und „Absenderzeile
  mehrdeutig“ (Parser-Differenzen) als `high`.
- Marken-Erkennung: Anzeigename und Local-Part werden so verglichen, wie ein Mensch sie liest
  (Vollbreiten-Zeichen, unsichtbare Zeichen und ähnliche Buchstaben anderer Schriften werden
  normalisiert; großes I statt kleinem l oder Null statt O werden erkannt). Liegt die Org-Domain nicht auf der Liste der Marke,
  ist die Ampel rot. Eine DMARC-bestätigte Domain, die den Markennamen nur enthält
  (`marke-hilfe.example`), ergibt gelb.
- Heuristik für Laien; die Expertenansicht zeigt die Rohdaten. Die Ampel-Logik steht in
  [Die Ampel](traffic-light).
[[/details]]
