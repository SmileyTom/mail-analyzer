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

Oft ist nur der Name zu sehen, nicht die Adresse. Betrüger nutzen das: Der Name klingt vertraut, die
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
  „Der Absendername nennt … – die Adresse gehört aber zu …“. Mehr dazu unter
  [Bekannte Firmen im Namen](#marken).
- Steht im Namen eine andere E-Mail-Adresse, ist das [[pill:high]]. Nennt er eine fremde
  Domain, gibt es einen [[pill:warn]].
- Mehrere oder mehrdeutige Absenderzeilen sind [[pill:high]].
- Besteht die Mail DMARC nicht ([[pill:fail]]), ist die Ampel rot. Lässt sich der Absender gar
  nicht bestätigen, ist sie in der Grundeinstellung gelb.

[[shot:traffic-light-red|Rote Ampel: Der Name nennt eine Firma, die Adresse gehört nicht dazu]]

## Bekannte Firmen im Namen {#marken}

Die App kennt rund 40 Firmen, die Betrüger besonders oft vortäuschen – Banken, Paketdienste,
Shops, Mail-Anbieter –, und zu jeder die Domains, von denen sie schreibt. Subdomains zählen mit.

- **Rot:** Der Anzeigename nennt die Firma, die Adresse gehört zu keiner ihrer Domains.
- **Gelb:** Nur die Adresse nennt die Firma (`firma-team@…`), der Name hängt sie an ein anderes
  Wort („FirmaService“), oder eine bestätigte Domain enthält bloß den Namen
  (`firma-hilfe.example`). Gelb ist es auch, wenn sich ein Postfach dieser App mit einem
  Firmennamen meldet – meist eine Testnachricht.
- **Mail-Anbieter:** Auf deren Postfach-Domains kann jeder eine Adresse anlegen. Nennt sich
  jemand wie der Anbieter und schreibt von so einer gewöhnlichen Adresse, ist die Ampel rot. Der
  Anbieter selbst schreibt von eigenen Subdomains oder von wenigen festen Systemadressen.
- **Regionale Banken** haben sehr viele eigene Domains. Eine bestätigte Domain nach ihrem
  Namensschema ergibt gelb, solange dir die Domain noch unbekannt ist.

Die Listen kommen mit jedem Update. Ein **Admin** ergänzt sie unter *Einstellungen →
Marken-Erkennung* für alle Benutzer: weitere Domains einer Firma, eigene Firmen,
Systemadressen von Mail-Anbietern und Domains, für die die Prüfung ganz entfällt – etwa
interne. Eine solche Ausnahme gilt nur, wenn DMARC den Absender bestätigt; sonst könnte sich
jeder als diese Domain ausgeben.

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
  normalisiert; großes I statt kleinem l oder Null statt O werden erkannt). Liegt die
  `From`-Domain weder auf der Liste der Marke noch darunter, ist die Ampel rot. Den Local-Part
  prüft die App nur, wenn der Name keine Marke nennt – ein Treffer dort ist gelb. Die eigene
  Adresse oder Domain im Anzeigenamen zählt nicht.
- Namen mit weniger als vier Buchstaben und Ziffern zählen nur als ganzes Wort und nur im
  Anzeigenamen, in jeder Groß-/Kleinschreibung – außer eingebauten Namen, die auch gewöhnliche
  Wörter sind („Ups, das ging schief“), und eigenen Marken des Admins: Die zählen nur in genau
  dieser Schreibweise.
- Eine Domain der Marke im Anzeigenamen (etwa „www.marke.example“) zählt wie ihr Name. Adressen
  auf Postfach-Domains von Mail-Anbietern im Namen zählen nicht – so ein Postfach kann jeder haben.
- Postfach-Domains von Mail-Anbietern zählen nie als Domain einer Marke, nur ihre Subdomains
  und die eingetragenen Systemadressen.
- Gelb statt rot nur mit DMARC `pass`: Die Org-Domain enthält den Markennamen, sie passt zum
  Namensschema regionaler Banken, oder die Adresse ist ein Postfach dieser App. Beim
  Namensschema entfällt der Hinweis, sobald dir die Domain bekannt ist; mit Lockwörtern wie
  `sicherheit` oder `login` im Domain-Namen gilt das Schema nicht.
- Ausnahmen des Admins gelten für die Domain und ihre Subdomains, nur bei DMARC `pass`. Die
  Registerkarte Auffälligkeiten zeigt dann einen Hinweis. Die Prüfung läuft beim Anzeigen,
  Änderungen gelten sofort, auch für schon analysierte Mails.
- Heuristik für Laien; die Expertenansicht zeigt die Rohdaten. Die Ampel-Logik steht in
  [Die Ampel](traffic-light).
[[/details]]
