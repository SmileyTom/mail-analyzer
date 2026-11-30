# Mail Analyzer – Plan: App-Anmeldung, E-Mails schreiben und senden (Phase 5)

Ergänzung zu [PLAN.md](PLAN.md). Bisher kann die App lesen, analysieren, sichern und (Phase 3) Postfächer pflegen. Neu kommt eine vierte Säule dazu:

4. **Schreiben & Senden** – neue Mail, Antworten, Allen antworten, Weiterleiten (auch *als Anhang*, z. B. für Abuse-Meldungen), Entwürfe, Gesendet-Ablage – so, dass die gesendete Mail auf Mac und Handy genauso im Ordner „Gesendet“ erscheint wie bei Apple Mail.

---

## 1. Grundprinzipien

- **Aus als Default.** Senden ist pro Konto explizit freizuschalten (`send.enabled: true`) und setzt `mode: read_write` voraus (wegen Gesendet-Ablage und `\Answered`-Flag). Ein reines Analyse-Setup bleibt unverändert.
- **Nur eigene Identitäten.** Absender (`From`) kann ausschließlich eine konfigurierte Identität sein – die Web-Oberfläche ist nie ein frei nutzbares Relay.
- **Erst speichern, dann senden.** Jede ausgehende Mail wird vor dem SMTP-Versand als Rohdatei im Archiv (`RawStore`, SHA-256) abgelegt und in einer Ausgangs-Warteschlange protokolliert. Absturz oder Netzfehler führen nie zu „verschwundenen“ oder doppelt gesendeten Mails.
- **Kein Doppelversand.** Ein Versuch, dessen Ausgang unklar ist (Verbindungsabbruch nach `DATA`), wird **nicht** automatisch wiederholt, sondern dem Benutzer zur Entscheidung angezeigt.
- **Nur Klartext.** Mails werden als Klartext (UTF-8) geschrieben und gesendet; ein HTML-Editor ist vorerst nicht vorgesehen.
- **Entwürfe nur lokal.** Entwürfe liegen in der App-Datenbank, nicht im Server-Ordner „Entwürfe“.
- **Gesendet-Ablage macht die App.** Nach erfolgreichem Versand legt die App die Mail per IMAP `APPEND` im Gesendet-Ordner ab (WEB.DE, GMX, IONOS, mail.com, iCloud legen bei SMTP-Versand nichts selbst ab).
- **Alles einstellbar.** Sicherheits-Limits, Rückgängig-Frist und Warnungen sind in `config.yaml` konfigurierbar, mit sicheren Defaults.
- **Datensparsam.** Kein `X-Mailer`/`User-Agent` per Default (konfigurierbar), keine Tracking-Elemente, keine Lesebestätigungen ohne Rückfrage.

---

## 2. Architektur

```
 Browser ──POST /compose/send──► web (FastAPI)
                                   │  1. Validieren, MIME bauen
                                   │  2. Rohmail → RawStore, Zeile in `outgoing` (state=queued, send_after=jetzt+10s)
                                   ▼
                                 Postgres  ◄─── „Senden rückgängig“ innerhalb der Wartezeit = state→cancelled
                                   │
 worker ── pollt `outgoing` (FOR UPDATE SKIP LOCKED) ──► SMTP-Submission (465 TLS / 587 STARTTLS)
   │                                                         │ 250 OK
   ├── IMAP APPEND in „Gesendet“ (\Seen) ◄───────────────────┘
   ├── IMAP STORE \Answered bzw. $Forwarded am Original
   └── Event `sent` in der Historie; nächster Sync verknüpft die Kopie im Gesendet-Ordner
```

- **Versand im Worker**, nicht im Web-Request: ermöglicht Sende-Verzögerung (Rückgängig), Wiederholung bei temporären Fehlern und später zeitversetztes Senden. Die bestehende DB-Queue-Mechanik (wie bei der Analyse) wird wiederverwendet – keine neue Abhängigkeit.
- **SMTP:** Python-Standardbibliothek `smtplib` (`SMTP_SSL` bzw. `SMTP` + `starttls()` mit `ssl.create_default_context()`, Zertifikatsprüfung immer an). Läuft synchron im Worker-Thread, passt zum bestehenden IMAP-Code.
- **MIME-Erzeugung:** `email.message.EmailMessage` mit `policy=SMTP` – kümmert sich um RFC-2047-Kodierung, Zeilenlängen, CRLF und verhindert Header-Injection.
- **IMAP:** neuer Code nutzt den bestehenden `ImapPool` aus `actions.py` (schreibende Verbindung je Konto).

### Neue / geänderte Module

| Datei | Inhalt |
|---|---|
| `compose.py` | Mail bauen: Identität, Empfänger, Betreff-Präfix, Zitat, `In-Reply-To`/`References`, Anhänge, Weiterleiten als `message/rfc822` |
| `smtp.py` | Verbindung, Login, Versand, Fehlerklassifizierung (4xx temporär / 5xx dauerhaft / unklar) |
| `outbox.py` | Warteschlange: Statusmaschine, Wiederholung mit Backoff, Rate-Limit, Gesendet-APPEND, Flags am Original |
| `contacts.py` | Adressvorschläge aus vorhandenen Mails |
| `config.py` | `smtp`-Presets, `send`- und `identities`-Block pro Konto |
| `worker.py` | Outbox-Schleife ergänzen |
| `web/app.py` + `templates/compose.html` | Editor, Routen, Buttons im Lesebereich |
| `i18n.py` | Texte de/en, Zitat-Kopfzeile, `AW:`/`Re:`, `WG:`/`Fwd:` |
| Migration `0006_compose.py` | Tabellen `draft`, `draft_attachment`, `outgoing` |

---

## 3. Konfiguration

Erweiterung von `config.yaml` (Passwörter wie bisher nur über `password_env` / `password_file`):

```yaml
compose:
  enabled: false            # global aus; pro Konto zusätzlich send.enabled
  undo_seconds: 10          # Frist für „Senden rückgängig“ (0 = sofort senden)
  draft_autosave_seconds: 5
  draft_retention_days: 0   # 0 = Entwürfe nie automatisch löschen
  x_mailer: ""              # leer = Header weglassen
  limits:                   # Sicherheits-Limits (pro Konto, sofern nicht anders angegeben)
    max_recipients: 50          # An + Cc + Bcc pro Mail
    max_attachment_mb: 25       # Summe aller Anhänge pro Mail
    max_attachments: 20
    per_hour: 30                # gesendete Mails pro Konto und Stunde
    per_day: 200                # gesendete Mails pro Konto und Tag
    global_per_hour: 60         # über alle Konten
    max_new_recipients_per_mail: 10   # Adressen, an die noch nie gesendet wurde
  retry:
    attempts: 5                 # bei temporären SMTP-Fehlern (4xx)
    backoff_minutes: [1, 5, 15, 60]
  warnings:                 # Vorab-Warnungen einzeln abschaltbar
    lookalike_domain: true
    reply_to_differs: true
    original_failed_dmarc: true
    missing_attachment: true    # Stichwörter de/en („Anhang“, „anbei“, „attached“ …)
    empty_subject: true
    many_visible_recipients: 10 # ab so vielen An/Cc-Empfängern Bcc vorschlagen (0 = aus)

accounts:
  - id: ionos
    preset: ionos
    username: me@example.org
    password_env: IMAP_PASSWORD_IONOS
    mode: read_write
    send:
      enabled: true
      # smtp: { host: smtp.ionos.de, port: 465, security: tls }   # Default aus Preset
      # password_env: SMTP_PASSWORD_IONOS                         # nur falls abweichend vom IMAP-Passwort
      save_sent: true        # App legt gesendete Mails im Gesendet-Ordner ab (Default)
    # special_folders:
    #   sent: "Gesendet"     # Default: SPECIAL-USE \Sent bzw. üblicher Ordnername
    identities:
      - address: me@example.org
        name: "Max Mustermann"
        signature: |
          --
          Max Mustermann
      - address: postmaster@example.org   # Alias, beim Provider erlaubt
        name: "Postmaster"
        reply_to: abuse@example.org
```

Ohne `identities` gilt `username` als einzige Identität.

### SMTP-Presets (Defaults, vor Umsetzung gegen aktuelle Provider-Doku prüfen)

| Preset | SMTP-Server | Port / Verfahren | Stufe | Hinweise |
|---|---|---|---|---|
| **webde** | `smtp.web.de` | 587 STARTTLS | **5a – unterstützt** | „POP3/IMAP-Abruf“ in den Web-Einstellungen nötig (gilt auch für SMTP) |
| **gmx** | `mail.gmx.net` | 587 STARTTLS | **5a – unterstützt** | wie WEB.DE |
| mailcom | `smtp.mail.com` | 587 STARTTLS | später | gleiche Plattform wie WEB.DE/GMX, Login mit voller Adresse |
| ionos | `smtp.ionos.de` | 465 TLS (587 STARTTLS) | später | Absender muss Postfach oder Alias des Vertrags sein |
| icloud | `smtp.mail.me.com` | 587 STARTTLS | später | App-spezifisches Passwort; Absender nur iCloud-Adresse/Alias |
| gmail | `smtp.gmail.com` | 465 TLS | später | App-Passwort oder OAuth2; Gmail legt selbst in „Gesendet“ ab → dort `save_sent: false` |

**Erste Stufe:** Senden nur für WEB.DE und GMX – SMTP-AUTH mit dem normalen Konto-Passwort über TLS, keine App-Passwörter, kein OAuth2. Der Code ist trotzdem generisch (Host/Port/Passwort), andere Presets werden freigeschaltet, sobald sie mit einer echten Testmail geprüft sind. Bis dahin lehnt der Config-Loader `send.enabled` für nicht freigegebene Presets mit klarer Meldung ab (überschreibbar mit `send.experimental: true` für eigene Server).

Beim Start wird geprüft: Konto mit `send.enabled` aber `mode: read_only` → Konfigurationsfehler mit klarer Meldung.

---

## 4. Datenmodell (Migration 0006)

- **`draft`** – lokaler Entwurf: `account_id`, `identity`, `to/cc/bcc` (JSON), `subject`, `body_text`, `reply_to_message_id` bzw. `forward_of_message_id` + Modus (`reply`, `reply_all`, `forward_inline`, `forward_attachment`), `created_at`, `updated_at`. Automatisches Speichern alle paar Sekunden.
- **`draft_attachment`** – hochgeladene Dateien als Binärspalte in der Datenbank (kein zusätzliches Volume nötig; Größe durch `compose.limits` begrenzt), gelöscht mit dem Entwurf.
- **`outgoing`** – Ausgangs-Warteschlange:
  `account_id`, `draft_id`, `message_id` (Verweis auf die gespeicherte Rohmail), `envelope_from`, `rcpt_to` (JSON), `state` (`queued → sending → sent | failed | cancelled | uncertain`), `send_after`, `attempts`, `last_error` (SMTP-Code + Text), `sent_at`, `sent_folder_uid`.
- **`message`** bekommt `source='sent'` (analog zu `upload`), bis der Sync die Kopie im Gesendet-Ordner findet und als `location` verknüpft (Abgleich über SHA-256, Fallback Message-ID).
- **Events:** `send_queued`, `sent`, `send_failed`, `send_cancelled`, `replied`, `forwarded` (am Original).

---

## 5. Mail-Aufbau im Detail

- **Header:** `From` (Identität), `To`/`Cc`, `Subject`, `Date` (lokale Zeitzone), `Message-ID` via `make_msgid(domain=<Domain der Identität>)` – nicht der Container-Hostname, `MIME-Version`, optional `Reply-To`.
- **Bcc:** steht in der lokalen und der Gesendet-Kopie (wie bei Apple Mail), wird aber **nicht** übertragen – Empfänger nur im SMTP-Envelope (`RCPT TO`).
- **Text:** UTF-8, `quoted-printable`, Zeilenumbruch beim Schreiben weich, beim Senden unverändert (kein hartes Umbrechen bei 72 Zeichen, um Links/Code nicht zu zerstören; `format=flowed` optional später).
- **Antworten:**
  - Empfänger: `Reply-To` vor `From`; bei „Allen antworten“ zusätzlich `To`+`Cc`, eigene Identitäten und Duplikate entfernt; `Mail-Followup-To` respektieren.
  - `In-Reply-To` = Message-ID des Originals, `References` = Original-`References` + dessen Message-ID (RFC 5322 §3.6.4) → landet automatisch im richtigen Thread (`threads.py`, `thread_key`) – auch in Apple Mail.
  - Betreff: vorhandene `Re:`/`AW:`/`Aw:`-Präfixe normalisieren, nur ein Präfix voranstellen (Sprache aus UI-Einstellung).
  - Zitat: Textteil des Originals (bei reinen HTML-Mails die bereinigte Textfassung aus `sanitize.py`), Kopfzeile „Am 30.11.2026 um 10:22 schrieb Max <max@…>:“, Zeilen mit `> `.
  - Identität: automatisch die Adresse, an die das Original ging.
- **Weiterleiten:**
  - *inline*: Text mit Kopfblock (Von/Datum/Betreff/An), Anhänge des Originals optional übernehmen.
  - **als Anhang**: Original-Rohdaten unverändert als `message/rfc822` – alle Header, DKIM-Signaturen und `Received`-Zeilen bleiben erhalten. Wichtig für Abuse-/Phishing-Meldungen an Provider und CERTs.
- **Nach dem Versand:** `\Answered` bzw. `$Forwarded` am Original setzen (nur `read_write`) – Apple Mail und Handy zeigen dann den Antwortpfeil.

---

## 6. Versand-Ablauf und Fehlerbehandlung

1. **Senden** im Editor → Validierung (Adress-Syntax, Identität erlaubt, Limits, Anhanggröße) → Rohmail in RawStore → `outgoing` mit `send_after = jetzt + undo_seconds`.
2. UI zeigt Hinweis „Wird gesendet … **Rückgängig**“. Rückgängig setzt `cancelled` und öffnet den Entwurf wieder.
3. Worker übernimmt fällige Einträge, setzt `sending`, sendet per SMTP:
   - **250** → `sent`, Gesendet-APPEND (`\Seen`, Datum = `Date`-Header), Flags am Original, Entwurf löschen.
   - **4xx / Verbindungsfehler vor `DATA`** → zurück auf `queued`, Backoff laut `compose.retry` (Default 1, 5, 15, 60 min, max. 5 Versuche), dann `failed`.
   - **5xx** → `failed`, Server-Antwort im Klartext anzeigen (z. B. „550 Sender address rejected“).
   - **Abbruch nach `DATA`** → `uncertain`: Benutzer entscheidet „erneut senden“ oder „als gesendet markieren“ (ggf. erst Gesendet-Ordner prüfen).
4. Worker-Neustart: Einträge im Zustand `sending` werden zu `uncertain` (nie stillschweigend wiederholen).
5. Schlägt nur der Gesendet-APPEND fehl, bleibt die Mail gesendet; der APPEND wird separat wiederholt, Status in der Statusseite sichtbar.

**Statusseite:** neuer Abschnitt „Postausgang“ mit wartenden, fehlgeschlagenen und unklaren Mails; Zähler in der Seitenleiste („Postausgang (1)“) als virtueller Ordner.

---

## 7. Benutzeroberfläche

- **Lesebereich (`_pane.html`)**: Buttons *Antworten*, *Allen antworten*, *Weiterleiten* (Menü: inline / als Anhang), bei Upload-Mails nur Weiterleiten.
- **Werkzeugleiste**: *Neue E-Mail*.
- **Editor (`compose.html`)** – eigenes Fenster/Tab (`/compose?…`), damit man nebenher in der Liste nachschauen kann:
  - Felder Von (Auswahl der Identitäten), An, Cc, Bcc (einklappbar), Betreff, Text, Anhänge (Drag & Drop, wie Upload).
  - Adressfelder als „Chips“ mit Vorschlägen.
  - Automatisches Speichern, Statuszeile „Entwurf gespeichert 10:22“.
  - Tastenkürzel: `r` Antworten, `a` Allen antworten, `f` Weiterleiten, `n` Neu (Einzeltasten wie die bestehenden Kürzel, da `⌘N`/`⌘R` vom Browser belegt sind); im Editor `⌘↩` Senden, `Esc` schließen (Entwurf bleibt).
- **Virtuelle Ordner:** *Entwürfe (lokal)*, *Postausgang*.
- **Vorab-Warnungen vor dem Senden** (nicht blockierend, ein Klick zum Bestätigen):
  - Empfänger-Domain sieht einer bekannten Domain zum Verwechseln ähnlich (Punycode/Homoglyphen – Wiederverwendung der `sender`-/`indicators`-Logik). Schützt z. B. vor Antworten an Betrüger bei CEO-Fraud.
  - Antwort geht an eine andere Adresse als das Original-`From` (`Reply-To` weicht ab) – klassisches Phishing-Muster.
  - Das Original hat die Authentifizierung nicht bestanden (DMARC fail) → „Antworten Sie wirklich an diese Mail?“
  - „Anhang“ im Text erwähnt, aber keiner angehängt; leerer Betreff; sehr viele Empfänger in An/Cc statt Bcc.
- Mehrsprachig (de/en) über `i18n.py`; Hilfeseite um Kapitel „Schreiben & Senden“ ergänzen.

---

## 8. Adressbuch / Vorschläge

- Erste Stufe ohne eigenes Adressbuch: Vorschläge aus vorhandenen Mails (`From`, `To`, `Cc`), gewichtet nach **eigenen gesendeten** Mails und Aktualität; als SQL-View bzw. kleine Tabelle, die der Sync pflegt.
- Ausgeschlossen: Adressen aus Spam-Ordnern, `noreply@`-Adressen, Upload-Mails.
- Später optional: CardDAV-Anbindung (iCloud-Kontakte, Nextcloud), nur lesend.

---

## 9. Sicherheit

Senden erhöht die Fallhöhe deutlich: Wer die Web-Sitzung übernimmt, kann im Namen des Benutzers Mails verschicken.

- **Anmeldung:** Senden wird zusammen mit der neuen App-Anmeldung umgesetzt (Abschnitt 14). Solange nur Basic-Auth aktiv ist, zeigt die Statusseite eine Warnung.
- **CSRF:** alle neuen POST-Routen über den bestehenden Schutz; Senden zusätzlich nur mit gültigem Entwurfs-Token.
- **Limits** (alle in `compose.limits` einstellbar): Mails pro Stunde/Tag je Konto und global, Empfänger pro Mail, neue (nie zuvor angeschriebene) Empfänger pro Mail, Anzahl und Größe der Anhänge. Bei Überschreitung wird nicht gesendet, sondern mit Begründung abgelehnt.
- **Keine Header-Injection:** Adressen und Betreff über `email.headerregistry` parsen, CR/LF ablehnen; keine frei setzbaren Header aus dem Formular.
- **Identitäten serverseitig erzwungen**, nicht nur in der Auswahlliste.
- **Zitate aus bösartigen Mails:** nur Text übernehmen, nie HTML des Originals in den Editor laden; Anhänge des Originals beim Weiterleiten nur auf ausdrückliche Auswahl.
- **Protokoll:** jeder Versand als Event mit Zeitpunkt, Identität, Empfängerzahl (Empfänger selbst stehen in der Mail).
- **TLS:** Zertifikatsprüfung immer an, kein Fallback auf unverschlüsselt; `security: none` gibt es nicht.

---

## 10. Bezug zur Analyse (Mehrwert gegenüber normalen Clients)

- **Eigene ausgehende Mails analysieren:** Sobald die Kopie aus dem Gesendet-Ordner bzw. eine Testmail zurückkommt, laufen DKIM/SPF/DMARC/Route wie bei eingehenden Mails.
- **Button „Testmail an mich selbst“** pro Identität: sendet an eine eigene Adresse (oder ein anderes eigenes Konto beim anderen Provider) und springt nach Eingang zur Analyse – zeigt sofort, ob der Provider mit der eigenen Domain aligned signiert und ob DMARC passt.
- **Vorab-Hinweis zur Absenderdomain:** DMARC-Policy der Identitäts-Domain anzeigen (aus dem DNS-Cache), z. B. „p=reject, Provider signiert mit d=ionos.de → nicht aligned“ (setzt die Testmail-Auswertung voraus).
- Die gesendete Mail wird wie jede andere archiviert, in der Historie geführt und über den Gesendet-Ordner mitgesichert (Backup unverändert).

---

## 11. Tests

- **Unit:** MIME-Bau (Kodierung von Umlauten in Namen/Betreff, `References`-Kette, Betreff-Präfixe, Zitat, Bcc nicht im übertragenen Text, `message/rfc822` byte-gleich), Empfänger-Ermittlung bei Allen antworten, Identitätsprüfung, Header-Injection.
- **SMTP:** lokaler Test-Server mit `aiosmtpd` (nur Dev-Abhängigkeit) – Erfolg, 4xx, 5xx, Abbruch nach `DATA`, STARTTLS.
- **Outbox:** Statusmaschine, Rückgängig innerhalb der Wartezeit, Worker-Neustart im Zustand `sending` → `uncertain`, Rate-Limit.
- **IMAP:** APPEND in Gesendet und Flag-Setzen gegen den vorhandenen Fake-IMAP aus den Phase-3-Tests; Gmail ohne APPEND.
- **Web:** Routen, CSRF, Berechtigung (Konto ohne `send.enabled` → 403).
- **Manuell vor Release:** je Preset eine echte Mail an ein Testpostfach, Analyse der Kopie.

---

## 12. Umsetzungsschritte

| Stufe | Umfang |
|---|---|
| **5a – Grundgerüst** | Config (`compose` inkl. Limits, `send`, `identities`, SMTP-Presets WEB.DE/GMX), Migration 0006, `compose.py` + `smtp.py`, Outbox im Worker mit Rückgängig-Frist und Fehlerbehandlung, Gesendet-APPEND, Editor für **neue** Klartext-Mail, Postausgang in Statusseite |
| **5b – Antworten & Weiterleiten** | Antworten / Allen antworten / Weiterleiten inline und als Anhang, `In-Reply-To`/`References`, `\Answered`/`$Forwarded`, Signaturen, Anhänge, lokale Entwürfe mit Autosave, Adressvorschläge, Tastenkürzel |
| **5c – Sicherheit & Analyse** | Vorab-Warnungen (Lookalike-Domains, abweichendes Reply-To, DMARC-fail-Original), Testmail-Funktion, Hinweise zur Absenderdomain, Hilfeseite/README |
| **später** | weitere Presets (IONOS, mail.com, iCloud, Gmail), zeitversetztes Senden, OAuth2/XOAUTH2 für Gmail/Microsoft 365, CardDAV, S/MIME/PGP; nur bei Bedarf: Server-Entwürfe, HTML-Editor |

---

## 13. Entscheidungen (30.11.2026)

1. **Entwürfe:** nur lokal, keine Synchronisation mit dem Server-Ordner „Entwürfe“.
2. **HTML-Mails:** vorerst nicht – nur Klartext.
3. **Rückgängig-Frist:** Default 10 Sekunden, konfigurierbar (`compose.undo_seconds`).
4. **Limits und Warnungen:** alle konfigurierbar (`compose.limits`, `compose.retry`, `compose.warnings`).
5. **Gesendet-Ablage:** macht immer die App (`save_sent: true`); nur bei Gmail später abschaltbar.
6. **Provider:** erste Stufe nur WEB.DE und GMX (Passwort-Login per SMTP-AUTH).
7. **App-Anmeldung** wird vorher geplant und zusammen mit dem Senden umgesetzt.

---

## 14. App-Anmeldung (wird zusammen mit Phase 5 umgesetzt)

Ersetzt die bisherige HTTP-Basic-Anmeldung (`MA_AUTH_PASSWORD`). Ein Benutzer pro Installation, beliebig viele Passkeys (Mac, iPhone, YubiKey …).

### Schutzstufen (in der App unter *Einstellungen → Sicherheit* wählbar)

| Stufe | Anmeldeweg(e) |
|---|---|
| Kein Schutz | – (sinnvoll nur, wenn ein Proxy/VPN schützt oder rein lokal) |
| Nur Passwort | Passwort |
| Passwort + Passkey oder Einmalcode | Passwort → Passkey *oder* TOTP (empfohlen; ein eingerichteter zweiter Faktor genügt) |
| Passwort + Einmalcode + Passkey | Passwort → TOTP → Passkey, alle drei nötig (Reihenfolge der beiden zweiten Faktoren wählbar) |
| Passwort + Passkey | Passwort → Passkey |
| Nur Passkey | Passkey (mit Benutzer-Verifikation: Touch ID/Face ID/PIN); optional Ausweichweg Passwort → TOTP |

Intern ist jede Stufe eine Liste von **Anmeldewegen** (Folgen von Faktoren). Ein Weg ist abgeschlossen, wenn alle Faktoren in der festgelegten Reihenfolge bestanden sind.

**Wiederherstellungscodes** (10 Stück, einmalig verwendbar, nur gehasht gespeichert) ersetzen im Notfall den TOTP- oder Passkey-Schritt. **Ausgesperrt?** `docker compose exec web mail-analyzer-admin auth-reset` (Schutz aus oder neues Passwort setzen) – setzt Zugriff auf den Host voraus, keine Hintertür über das Web.

### Wann und wie oft (einstellbar)

| Einstellung | Bedeutung | Default |
|---|---|---|
| Sitzung läuft ab nach Inaktivität | danach vollständige Anmeldung | **12 h** |
| Sitzung läuft spätestens ab nach | absolute Höchstdauer | 30 Tage |
| Beim **Senden** erneut anmelden, wenn letzte Anmeldung älter als | 0 = nie | **120 min** |
| Bei **Einstellungen** erneut anmelden, wenn älter als | 0 = nie | 0 |
| Bei **Sicherheitseinstellungen** erneut anmelden, wenn älter als | Passwort, Passkeys, Schutzstufe | 15 min |
| Bei **Postfach-Aktionen** (verschieben, Papierkorb …) erneut anmelden, wenn älter als | 0 = nie | 0 |

Die erneute Anmeldung verlangt denselben Weg wie die Anmeldung (bei „Nur Passkey“ also ein Touch-ID-Tipp).

### Technik

- **Passwort:** scrypt (Standardbibliothek, N=2^15), konstante Vergleichszeit; bestehende Sperre nach zu vielen Fehlversuchen pro IP bleibt.
- **TOTP:** RFC 6238 (30 s, 6 Stellen, SHA-1 – kompatibel mit Apple Passwörter, 1Password, Google Authenticator …), ±1 Zeitfenster, Schutz gegen Wiederverwendung desselben Codes; Einrichtung per QR-Code (`segno`, rein Python) oder Schlüssel zum Abtippen.
- **Passkeys:** WebAuthn über `webauthn` (py_webauthn); RP-ID = Hostname, unter dem die App erreichbar ist (hinter Apache: `ProxyPreserveHost On` + `X-Forwarded-Proto`). Funktioniert über HTTPS und auf `localhost`.
- **Sitzung:** zufälliges Token im Cookie (`HttpOnly`, `SameSite=Lax`, `Secure` bei HTTPS), in der DB nur als SHA-256; Liste aktiver Sitzungen mit „abmelden“; Abmelden-Link oben.
- **Datenmodell:** `auth_credential` (Passwort, TOTP, Passkeys, Wiederherstellungscodes), `auth_session` (inkl. Zeitpunkt der letzten vollständigen Anmeldung); Einstellungen in `setting["auth"]`.
- **Übergang:** Solange in der App nichts eingerichtet ist, gilt wie bisher `MA_AUTH_PASSWORD` (Basic-Auth) bzw. kein Schutz. Beim Aktivieren einer Stufe prüft die App, dass alle nötigen Faktoren eingerichtet sind, und meldet die aktuelle Sitzung direkt an.
- **Senden ohne Schutz** bleibt möglich (bewusste Entscheidung des Betreibers), Status- und Sicherheitsseite warnen deutlich.

---

## 15. Stand der Umsetzung (30.11.2026)

**Umgesetzt:** Abschnitte 1–14 (Stufen 5a–5c und App-Anmeldung).

- Neue Module: `auth.py`, `smtp.py`, `compose.py`, `outbox.py`, `admin.py`, `web/authweb.py`, `web/composeweb.py`; Migration `0006_auth_compose`; Seiten Anmeldung, Sicherheit, Editor, Entwürfe, Postausgang; Outbox-Thread im Worker.
- Tests: `tests/test_auth.py` (inkl. Passkey-Anmeldung mit simuliertem Authenticator, TOTP nach RFC 6238), `tests/test_compose.py` (inkl. echtem SMTP-Dialog gegen `aiosmtpd`).

**Abweichungen vom Plan:**
- Session-Cookie `SameSite=Lax` statt `Strict`: Mit `Strict` wäre man nach einem Klick auf einen Link von außen scheinbar abgemeldet. CSRF schützt weiterhin die `Sec-Fetch-Site`-Prüfung.
- Betreff-Präfixe sprachunabhängig `Re:` / `Fwd:` (wie Apple Mail, vermeidet `AW: Re: AW:`-Ketten).
- Weiterleiten gibt es in drei Varianten: inline ohne Anhänge, inline mit Anhängen, als Anhang (`message/rfc822`, byte-gleich).
- Antworten/Weiterleiten öffnen den Editor in einem neuen Tab; Kürzel `n`, `r`, `a`, `f`, im Editor `⌘↩`.
- Die Schutzstufe wird in der App gespeichert (nicht in `config.yaml`); Zurücksetzen nur über `mail-analyzer-admin` auf dem Host.

**Noch offen / manuell zu prüfen:**
- Echte Testmail über WEB.DE und GMX (SMTP-Daten aus den Presets, Gesendet-Ablage, Antwortpfeil in Apple Mail).
- Passkeys mit echten Geräten (Touch ID / iPhone) hinter Apache mit HTTPS.
- Weitere Presets (IONOS, mail.com, iCloud, Gmail) erst nach eigener Testmail freischalten.
