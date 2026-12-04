---
title: Reiter Header
section: analysis
order: 50
keywords: [Header, Kopfzeilen, From, Reply-To, Return-Path, Message-ID, Reihenfolge, dekodiert, Authentication-Results]
summary: >-
  Alle Kopfzeilen der Mail in ihrer Originalreihenfolge, wichtige zuerst. Kodierte Werte
  werden lesbar daneben gezeigt.
---

Kopfzeilen („Header“) sind die Angaben über der eigentlichen Mail: Absender, Empfänger, Betreff,
Datum, aber auch die Spuren der Server und die Prüfergebnisse. Der Reiter **Header** zeigt sie
in zwei Teilen.

## Wichtige Header {#wichtige}

Oben stehen die Kopfzeilen, auf die es für die Beurteilung meist ankommt, schon lesbar
dekodiert: `From`, `Sender`, `Reply-To`, `Return-Path`, `To`, `Cc`, `Date`, `Message-ID`, die
Prüfergebnisse (`Authentication-Results`, `Received-SPF`), die DKIM-Signaturen, die
Abmelde-Angaben von Newslettern (`List-Unsubscribe`) und – falls vorhanden – die IP des
Absender-Rechners (`X-Originating-IP`).

Weicht `Reply-To` oder `Return-Path` von `From` ab, ist das nicht automatisch Betrug, aber einen
Blick wert (siehe [Reply-To](phishing-tricks#reply-to)).

## Alle Header {#alle}

Darunter stehen **alle** Kopfzeilen in der Originalreihenfolge, nummeriert. Oben steht, was
zuletzt hinzugefügt wurde – meist von deinem Anbieter –, unten, was der Absender geschrieben hat.

- Prüfkopfzeilen (`Authentication-Results`, `DKIM-Signature`, `ARC-…`, `Received-SPF`) sind
  hervorgehoben.
- Kodierte Werte (etwa Umlaute im Betreff, `=?UTF-8?…?=`) erscheinen darunter mit **→** in
  lesbarer Form.

[[tip]]
Die Reihenfolge der Kopfzeilen ist eine Art Fingerabdruck des Versandsystems. Um eine Mail mit
einer echten desselben Absenders zu vergleichen, nimm [Vergleichen](report-compare#vergleich) –
dort steht auch, ob die Reihenfolge übereinstimmt.
[[/tip]]

Die Kopfzeilen ganz ohne Aufbereitung siehst du im Reiter
[Rohdaten](tab-structure#rohdaten).
