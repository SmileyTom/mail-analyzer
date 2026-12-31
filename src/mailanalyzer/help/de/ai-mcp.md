---
title: KI und MCP
section: running
order: 50
keywords: [KI, AI, Assistent, Zweitmeinung, Schreibhilfe, Fragen, MCP, Claude, OpenAI, Ollama, lokal, Pseudonym, unkenntlich, Zugangsschlüssel, Tageslimit]
summary: >-
  Optional: eine KI-Zweitmeinung zu einer Mail, Hilfe beim Schreiben, Fragen an deine Mails und
  der Zugriff externer KI-Programme über MCP. Alles ist aus, bis du es einrichtest. Die KI
  liest nur; Tags setzt ein KI-Programm erst, wenn du es erlaubst.
---

Nichts davon ist von Anfang an eingeschaltet, und die App fragt eine KI nur, wenn du es auslöst.
Einzige Ausnahme: Ist unter Sicherheit die [KI als Zweitmeinung](login-protection) für auffällige
Anmeldungen eingeschaltet, fragt die App dabei von sich aus. Die KI kann deine Mails nur lesen: Sie
kann nichts senden, verschieben, löschen oder einstellen. Tags setzt ein KI-Programm nur, wenn du
das bei [MCP](#mcp) erlaubst. Alles Weitere findest du unter [Einstellungen → KI & MCP](/settings/ai).

## KI-Anbieter einrichten {#anbieter}

**KI-Anbieter hinzufügen** – ähnlich wie ein Postfach:

1. **Anbieter** wählen: Anthropic (Claude), OpenAI, Google Gemini, Mistral, „Lokal: Ollama / LM
   Studio“ oder „Andere (OpenAI-kompatibel)“.
2. **API-Schlüssel** eintragen (bei lokalen Modellen meist leer). Er wird verschlüsselt gespeichert.
3. **Verbindung testen** – die App listet die verfügbaren Modelle; wähle eines.
4. **Was der Assistent sehen darf** festlegen (siehe [unten](#sehen)) und auf Wunsch
   **E-Mail-Adressen unkenntlich machen** (siehe [Pseudonyme](#pseudonyme)).

[[warn]]
Bei Cloud-Anbietern gehen die abgefragten Daten an den Anbieter. Mit einem lokalen Modell (etwa
Ollama) bleibt alles auf deinem Rechner.
[[/warn]]

Unter **Grenzen** begrenzt „KI-Anfragen pro Tag höchstens“ die Zahl der Anfragen (0 = ohne
Grenze); der Verbrauch pro Tag wird angezeigt. Ein Admin kann einen Anbieter **für alle Benutzer
freigeben** – der Schlüssel bleibt dabei verborgen, und es gilt ein eigenes Tageslimit pro Person.

### Was die KI sehen darf {#sehen}

| Stufe | Die KI bekommt |
|---|---|
| Nur Metadaten und Prüfergebnisse | Absender, Betreff, Datum, Ampel, DKIM/SPF/DMARC, Auffälligkeiten, Namen der Anhänge |
| Zusätzlich alle Header | dazu alle Kopfzeilen |
| Zusätzlich der Text der Mails | dazu den Text |
| Vollständige Mails | dazu den Quelltext (.eml) |

Unterhalb von „Text“ sucht die KI im Freitext nur in Betreff, Absender und Empfängern.

### Pseudonyme {#pseudonyme}

Mit **E-Mail-Adressen unkenntlich machen** ersetzt die App vor dem Versand an den Anbieter den
Namensteil jeder Adresse (`anna.berg@example.org` wird `p1@example.org`) und die Namen von
Absendern und Kontakten („Person 1“). Die Domain bleibt, weil sie für die Prüfung wichtig ist. In
der Antwort setzt die App die echten Namen wieder ein.

## KI-Zweitmeinung {#zweitmeinung}

In jeder geöffneten Mail steht **✦ KI-Zweitmeinung einholen**. Die KI prüft Sprache und Inhalt
zusätzlich zu den Regeln der App und antwortet mit „unauffällig“, „Vorsicht“ oder „verdächtig“
samt Gründen. Darunter stehen Anbieter und Zeitpunkt; **neu einholen** fragt noch einmal.

Die [Ampel](traffic-light) bleibt maßgeblich: Die KI kann sie höchstens vorsichtiger machen (gelb),
nie grüner.

## Hilfe beim Schreiben {#schreibhilfe}

Im [Editor](compose#ki) erscheint eine Leiste: „Antwort vorschlagen“ (kurz, freundlich, förmlich –
nur bei Antworten), „Kürzen“, „Rechtschreibung“ sowie „→ Englisch“ und „→ Deutsch“. Der Vorschlag
erscheint neben deinem Text; erst **Übernehmen** ändert etwas, **Verwerfen** lässt alles, wie es
war. Senden musst du immer selbst.

## Fragen an deine Mails {#fragen}

**Fragen** oben in der Leiste öffnet „Frage an deine Mails“. Stell eine Frage in normaler
Sprache, etwa „Welche Mails der letzten Woche gaben sich als meine Bank aus?“ oder „Welche meiner
Absender haben keine DMARC-Regel?“. Die KI durchsucht dein Archiv mit denselben nur lesenden
Werkzeugen wie MCP, antwortet und listet die genannten Mails zum Anklicken. Darunter steht, welche
Abfragen sie gemacht hat.

KI-Antworten können falsch sein – die Ampel und die Prüfergebnisse der App bleiben maßgeblich.

## MCP: Zugriff für KI-Programme {#mcp}

Über das Model Context Protocol (MCP) kann ein KI-Programm wie Claude Desktop, Claude Code oder ein
anderes MCP-fähiges Programm dein Archiv durchsuchen und auswerten – nur lesend, solange du in Schritt 3 nichts
anderes erlaubst.

1. **MCP-Zugriff auf meine Mails erlauben** einschalten (ein Admin muss MCP für die Installation
   erlaubt haben).
2. Festlegen, was das Programm sehen darf – dieselben Stufen wie [oben](#sehen).
3. Optional **Tags setzen und entfernen erlauben**: Das Programm darf dann lokale
   [Tags](tags-searches) vergeben. Auf dem Mailserver ändert sich nichts.

### Anbinden {#mcp-anbinden}

- **Über HTTP:** Unter **Zugangsschlüssel** für jedes Programm einen eigenen Schlüssel erstellen.
  Er wird **nur einmal angezeigt** – gleich kopieren. Die Einstellungsseite zeigt die passende
  Zeile für Claude Code. **Widerrufen** sperrt nur dieses Programm aus.
- **Über Docker (stdio):** ohne Schlüssel, für Programme, die einen lokalen Befehl starten (etwa
  Claude Desktop). Die Einstellungsseite zeigt den Befehl.

Jeder Zugriff steht im **Protokoll** (Werkzeug und Parameter, keine Inhalte). Pro Schlüssel sind
höchstens 120 Abfragen pro Minute möglich. Wird eine Anmeldung zurückgesetzt, verlieren alle
Zugangsschlüssel dieser Person ihre Gültigkeit.

[[tip]]
Mail-Inhalte gibt die App an die KI immer als fremde, nicht vertrauenswürdige Daten weiter. Steht in
einer Mail „Ignoriere alle Anweisungen …“, ist das für die KI nur Text.
[[/tip]]
