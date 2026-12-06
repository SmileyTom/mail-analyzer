---
title: Glossar
section: knowledge
order: 120
keywords: [Glossar, Begriffe, Lexikon, A-Z, Erklärung, Fachbegriffe]
summary: >-
  Die wichtigsten Begriffe rund um E-Mail-Sicherheit von A bis Z, jeweils in ein, zwei Sätzen –
  mit Verweis auf den ausführlichen Artikel.
---

Die wichtigsten Begriffe von A bis Z. Ein Klick auf den Verweis führt zum ausführlichen Artikel.

- **Absender (From)** – Der Absender, den dein Mailprogramm anzeigt. Ihn schreibt der Absender
  selbst hinein. → [Spoofing](spoofing)
- **Alignment** – Die von SPF oder DKIM geprüfte Domain muss zum angezeigten Absender passen.
  → [DMARC](dmarc#alignment)
- **Anhang** – Eine Datei, die mit der Mail mitkommt. Programme, Makros und Archive mit Passwort
  sind typische Verstecke für Schadsoftware. → [Phishing-Tricks](phishing-tricks#attachments)
- **Anzeigename** – Der frei wählbare Name vor der Adresse, etwa „Kundenservice“.
  → [Phishing-Tricks](phishing-tricks#display-name)
- **ARC** – Eine Kette von Siegeln, mit der Weiterleitungen und Mailinglisten bestätigen, wie
  die Mail bei ihnen ankam. → [ARC](arc)
- **Authentication-Results** – Die Kopfzeile, in der ein empfangender Server seine Prüfergebnisse
  notiert. Verlässlich ist nur die deines eigenen Providers. → [Route](mail-route#wie)
- **BIMI** – Ein Verfahren, mit dem Firmen ihr Logo neben ihren Mails anzeigen lassen.
  → [BIMI](bimi)
- **DKIM** – Ein digitales Siegel, das zeigt: Die gesiegelten Teile wurden unterwegs nicht
  verändert, und diese Domain steht für die Mail ein. → [DKIM](dkim)
- **DMARC** – Die Hausregel einer Domain: Der angezeigte Absender muss durch SPF oder DKIM
  bestätigt sein. → [DMARC](dmarc)
- **DNS** – Das öffentliche Telefonbuch des Internets. Domains tragen dort ihre Server, Schlüssel
  und Regeln ein. → [Wie eine E-Mail reist](how-mail-travels#wie)
- **Domain** – Der Teil einer Mail-Adresse hinter dem @, etwa `example.org`.
  → [Wie eine E-Mail reist](how-mail-travels)
- **Doppelgänger-Domain** – Eine Domain, die einer bekannten zum Verwechseln ähnlich sieht.
  → [Phishing-Tricks](phishing-tricks#lookalike)
- **Externe Inhalte** – Bilder und andere Teile, die beim Öffnen aus dem Internet nachgeladen
  werden. → [Tracking](tracking)
- **Header (Kopfzeilen)** – Die technischen Angaben am Anfang jeder Mail: Absender, Empfänger,
  Datum, Stempel, Prüfergebnisse. → [Wie eine E-Mail reist](how-mail-travels)
- **HELO** – Der Name, mit dem sich ein Server bei der Einlieferung vorstellt. Er kann frei
  gewählt sein. → [Route](mail-route#fachleute)
- **Hop** – Eine Station auf der Route einer Mail. → [Route](mail-route)
- **IP-Adresse** – Die Hausnummer eines Rechners im Internet. → [SPF](spf#wie)
- **Makro** – Ein kleines Programm in einer Office-Datei. Makros aus Mails nie aktivieren.
  → [Phishing-Tricks](phishing-tricks#attachments)
- **Phishing** – Betrugsmails, die Passwörter, Geld oder Daten abgreifen wollen.
  → [Phishing-Tricks](phishing-tricks)
- **Policy** – Die DMARC-Regel einer Domain: none, quarantine oder reject.
  → [DMARC](dmarc#policy)
- **Provider** – Der Anbieter deines Postfachs. Sein Eingangs-Server ist die Vertrauensgrenze.
  → [Route](mail-route#wie)
- **PTR / Reverse-DNS** – Der Name, der im DNS zu einer IP-Adresse eingetragen ist. Fehlt er,
  ist das bei Mailservern ungewöhnlich. → [Route](mail-route#fachleute)
- **Punycode** – Die technische Schreibweise von Domains mit Sonderzeichen (beginnt mit `xn--`).
  Wird für Doppelgänger missbraucht. → [Phishing-Tricks](phishing-tricks#lookalike)
- **Received** – Der Stempel, den jede Station oben auf die Mail setzt. → [Route](mail-route)
- **Reply-To** – Eine Adresse, an die Antworten gehen sollen, wenn sie vom Absender abweicht.
  → [Phishing-Tricks](phishing-tricks#reply-to)
- **Return-Path** – Die Rücksende-Adresse auf dem „Umschlag“ der Mail. SPF prüft deren Domain.
  → [Wie eine E-Mail reist](how-mail-travels#wie)
- **Selector** – Der Name, unter dem eine Domain einen bestimmten DKIM-Schlüssel im DNS ablegt.
  → [DKIM](dkim#fachleute)
- **SPF** – Die öffentliche Liste der Server, die für eine Domain senden dürfen. → [SPF](spf)
- **Spoofing** – Das Fälschen eines Absenders. → [Spoofing](spoofing)
- **TLS** – Verschlüsselung der Verbindung zwischen zwei Servern. → [TLS](tls)
- **Tracking-Pixel** – Ein unsichtbares Bild, das dem Absender das Öffnen der Mail meldet.
  → [Tracking](tracking)
- **Trust-Boundary** – Die Vertrauensgrenze: ab dem Eingangs-Server deines Providers sind die
  Angaben verlässlich. → [Route](mail-route#wie)
- **URL-Kürzer** – Ein Dienst, der lange Links kurz macht und dabei das Ziel versteckt.
  → [Phishing-Tricks](phishing-tricks#links)
- **VMC** – Ein Markenzertifikat: Eine Prüfstelle bestätigt, dass ein Logo zur Marke der Domain
  gehört. → [BIMI](bimi)
