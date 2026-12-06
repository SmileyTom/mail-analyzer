---
title: Die Route einer Mail
section: knowledge
order: 90
keywords: [Route, Received, Hop, Station, Trust-Boundary, Vertrauensgrenze, HELO, rDNS, PTR, Provider]
summary: >-
  Jede Station stempelt die Mail. Vertrauen kannst du nur den Stempeln ab dem Eingangs-Server
  deines Providers – alles davor hat der Absender in der Hand.
---

## In einem Satz {#kurz}

Die Route zeigt die Stationen einer Mail, aber nur die Stempel ab dem Eingang bei deinem
Provider sind verlässlich.

## Wie im Alltag {#alltag}

Ein Paket trägt Aufkleber von jedem Verteilzentrum. Den Aufkleber deines eigenen Postamts kannst
du glauben – das hast du selbst beauftragt. Die Aufkleber davor könnte der Absender schon vorher
draufgeklebt haben, um eine falsche Herkunft vorzutäuschen.

## So funktioniert es {#wie}

[[diagram:mail-route]]

Jeder Server, durch den die Mail läuft, setzt einen Stempel („Received“) **oben** auf die Mail:
von wem er sie bekam, wann und wie. Der älteste Stempel steht also ganz unten.

Die **Trust-Boundary** (Vertrauensgrenze) ist der Eingangs-Server deines Providers. Er hat die
Verbindung selbst gesehen und notiert, von welcher Adresse die Mail wirklich kam. Alles darunter
hat ein fremder Server geschrieben – oder der Absender selbst.

Darum gilt:

- Stempel deines Providers: verlässlich.
- Stempel davor: Angaben des Absenders, nicht überprüfbar.

Auch die Prüfung des Providers („Authentication-Results“) zählt nur, wenn sie oberhalb dieser
Grenze steht. Darunter könnte sie gefälscht sein.

## Was du in der App siehst {#ergebnis}

Der Reiter **Route** zeigt die Stationen als Tabelle, die älteste zuerst: Zeit, Wartezeit,
von wem, an wen und die Verschlüsselung.

- Server deines Providers tragen das Zeichen „Provider“.
- „Einlieferung beim Provider“ markiert die Station, an der die Mail von außen ankam.
- „Absender laut Trust-Boundary“ markiert den Server, den die App für [SPF](spf) geprüft hat.
- Hinweise darüber melden Auffälligkeiten, zum Beispiel: Zeitstempel laufen rückwärts, eine
  Station gibt sich als Server deines Providers aus, das Datum der Mail liegt nach dem ersten
  Stempel, ein Server hat keinen Rückwärts-Namen im DNS.

Bei hochgeladenen Mails kennt die App deinen Provider nicht. Sie nimmt dann den obersten Stempel
mit öffentlicher Adresse. Diese Angabe kann gefälscht sein; deshalb bestätigt bei hochgeladenen
Mails nur ein gültiges Siegel ([DKIM](dkim)) den Absender, SPF allein nicht.

[[shot:route-tab|Der Reiter Route mit markierter Einlieferung beim Provider]]

## Was du tun solltest {#tun}

Meist nichts. Interessant ist vor allem die Station „Einlieferung beim Provider“: Passt der
dort genannte Server zum angeblichen Absender? Hinweise über der Tabelle sind Anlass, genauer
hinzusehen – allein aber kein Beweis.

## Für Fachleute {#fachleute}

[[details:Für Fachleute]]
- Trust-Boundary: Host-Muster des Provider-Presets (Glob, z. B. `*.example.net`), pro Konto
  erweiterbar (`trust_boundary`). Ein Hop gilt als intern, wenn die einliefernde IP privat ist
  oder ihr vom Provider protokollierter rDNS-Name im Muster liegt – nie der HELO, den der
  Client frei wählt.
- Manche Provider schreiben in ihre obersten Stempel statt eines Namens eine IP-Adresse oder
  einen internen Namen ohne Punkt (`by 2002:a05:…`, `by p00-icloudmta-…`). Solche Hops ganz oben
  gelten als intern, wenn sie selbst von innen kamen (lokale Zustellung, private IP, rDNS im
  Muster oder ein interner Name, der genau der Server des Hops darunter ist).
- Verbindende IP für SPF: `Received-SPF`/`Authentication-Results` innerhalb der Boundary,
  sonst der erste Hop von außen; ohne passende Boundary die oberste öffentliche IP
  („Heuristik“, geschätzt) – ein DMARC-`pass` nur über SPF zählt dann nicht als bestätigt.
- Erkannte Anomalien: Zeitstempel > 60 s rückwärts, Verzögerung > 1 h, mehr als 15 Hops,
  `Date` > 15 min nach dem ersten Received oder > 24 h davor. An der Einlieferung: HELO ist eine
  IP, HELO ohne Punkt, HELO im Provider-Muster bei fremdem rDNS, kein rDNS protokolliert, HELO
  und rDNS in verschiedenen Org-Domains, kein erkennbares TLS.
- rDNS (PTR) zeigt der Abschnitt SPF im Reiter Authentifizierung, mit FCrDNS-Prüfung.
- Mail über einen eigenen Weiterleiter: dessen Hosts in die Trust-Boundary des Kontos aufnehmen,
  sonst wird der Weiterleiter als Absender geprüft.
[[/details]]
