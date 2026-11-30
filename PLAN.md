# Mail Analyzer – Projektplan (v2)

Selbst gehostete Web-App (Docker) zur **Analyse**, **Pflege** und **Sicherung** eigener IMAP-Postfächer – parallel zu bestehenden Mail-Clients (Apple Mail, Handy).

Drei klar getrennte Säulen:

1. **Analyse-Client** – Mails lesen wie in Apple Mail, plus Header-/Authentifizierungs-Analyse.
2. **Postfach-Pflege** (später) – Spam markieren, archivieren, verschieben; Änderungen landen per IMAP auch auf dem Server.
3. **Backup** – unabhängiges, verschlüsseltes `.eml`-Archiv aller Ordner, auch ohne die App lesbar.

---

## 1. Grundprinzipien

- **Read-only als Default.** Jedes Konto hat `mode: read_only | read_write`. Im Read-only-Modus nur `EXAMINE` + `BODY.PEEK[]` → keine Flags, kein `\Seen`, keine Seiteneffekte auf anderen Clients.
- **Server ist die Wahrheit für Ordner, die App ist die Wahrheit für die Historie.** Die App spiegelt den Serverzustand und protokolliert jede Änderung (neu, verschoben, gelöscht) – gelöschte Mails bleiben im Archiv erhalten.
- **Alles konfigurierbar**, aber mit sinnvollen Defaults: Konten, Funktionen (Backup, Analyse-Module, Schreibzugriff), Layout.
- **Veröffentlichbar.** Keine persönlichen Daten, Domains oder Secrets im Repository.

---

## 2. Architektur

```
                ┌──────────── Apache (bestehend, TLS, optional Auth) ───────────┐
                │  ProxyPass /  →  http://127.0.0.1:8080                        │
                └───────────────────────────────┬───────────────────────────────┘
                                                │
  ┌─────────────── docker compose ──────────────┼──────────────────────────────┐
  │   web/api (FastAPI + Jinja/HTMX)  ◄─────────┘                              │
  │        │                                                                   │
  │   worker (Sync, Analyse, Aktionen)  ── IMAP ──►  Postfächer                │
  │        │                                                                   │
  │   backup (zeitgesteuert, eigenständig) ──► /backup  ──► iCloud (Host-Sync) │
  │        │                                                                   │
  │   postgres (Metadaten, Historie, Suche, Job-Queue)                         │
  │   /data/raw  (unveränderliche Rohmails, SHA-256-adressiert)                │
  └────────────────────────────────────────────────────────────────────────────┘
```

| Komponente | Technik |
|---|---|
| Web/API | **FastAPI**, Jinja2-Templates + **HTMX/Alpine.js** (bleibt Python-zentriert, kein separater JS-Build) |
| IMAP | **IMAPClient** (IDLE, MOVE, CONDSTORE/QRESYNC, Gmail-Extensions) |
| Parsing | Python `email` (policy=default) + eigener MIME-Baum |
| Auth-Prüfung | **dkimpy** (DKIM + ARC), **pyspf**, **authheaders**, **checkdmarc**, **dnspython** |
| HTML-Bereinigung | **nh3** (Rust-basiert, schnell) + sandboxed iframe + strikte CSP |
| DB | **PostgreSQL** + SQLAlchemy/Alembic, Volltextsuche über Postgres-FTS |
| Jobs | **Procrastinate** (Queue auf Postgres → kein Redis nötig) |
| Backup | eigenständiges Python-Modul + **7-Zip** (`7zz`) |

Bewusst **nicht** enthalten (vorerst): rspamd, DNSBL-Abfragen, eigener Resolver.

---

## 3. Datenmodell (Kern)

Trennung zwischen **Inhalt** und **Ort**:

- **`message`** – eine Mail-Inhalt, identifiziert über SHA-256 der Rohdaten. Rohdatei liegt einmalig unter `/data/raw/ab/cd/<sha256>.eml`.
- **`location`** – wo diese Mail auf einem Server liegt: `(account, folder, uidvalidity, uid)`. Eine Mail kann mehrere Orte haben (z. B. Gmail-Labels).
- **`message_event`** – lückenlose Historie:
  `discovered`, `moved(from → to)`, `flag_changed`, `deleted_on_server`, `action_requested`, `action_done`, `uploaded`.
- **`tag`** – rein lokale Markierungen (z. B. „Phishing-Fall“, „DKIM-Kuriosum“).
- **`analysis_result`** – pro Mail und Analyse-Modul, versioniert, mit Zeitstempel und DNS-Snapshot.

### Gelöscht vs. verschoben erkennen
- Verschwindet eine UID (EXPUNGE / `VANISHED` bei QRESYNC / UID-Abgleich), wird geprüft, ob derselbe Inhalt (SHA-256, Fallback Message-ID + Größe) in einem anderen Ordner auftaucht.
  - Ja → Event `moved`, Ort aktualisiert.
  - Nein (nach Karenzzeit, z. B. ein Sync-Zyklus) → Event `deleted_on_server`, Mail bleibt im Archiv mit Status **„auf Server gelöscht am …“**.
- Gmail: Abgleich über `X-GM-MSGID` und `X-GM-LABELS` statt über Ordner.

---

## 4. Ordner und Tags im Frontend

Empfehlung: **Ordner bleiben Ordner, Tags kommen dazu.**

- **Seitenleiste:** pro Konto der echte Ordnerbaum (wie Apple Mail) – das ist, was auch Handy und Mac sehen.
- **Virtuelle Ordner:**
  - „Alle Posteingänge“
  - „Auf Server gelöscht“ (nur noch im Archiv)
  - „Hochgeladen“ (fremde `.eml`)
  - gespeicherte Suchen (z. B. `dkim=fail AND dmarc_policy=reject`)
- **Tags:** lokal, frei vergebbar, farbig, kombinierbar mit allem.
- Wird eine Mail als Spam markiert oder archiviert, verschiebt die App sie per IMAP `MOVE` in den Zielordner → sie erscheint in der App **und** auf allen anderen Clients im richtigen Ordner. Die Historie zeigt, wann und durch wen/was.

---

## 5. Säule 1 – Analyse

### Leseansicht
- Layout wählbar (siehe Abschnitt 9): 3-spaltig, 2-spaltig, Vorschau unten.
- HTML bereinigt in `sandbox`-iframe ohne Skripte, **Remote-Inhalte standardmäßig blockiert** (Tracking-Pixel), pro Absender freigebbar.
- Tabs: *Nachricht* · *Header* · *Authentifizierung* · *Route* · *MIME* · *Links & Anhänge* · *Rohdaten* · *Historie*.

### Analyse-Module (einzeln an-/abschaltbar)
| Modul | Inhalt |
|---|---|
| `auth_results` | `Authentication-Results` des Providers parsen und anzeigen |
| `dkim` | eigene Verifikation **beim Eingang**, DNS-Key mit Zeitstempel sichern; Details zu `d=`, `s=`, `a=`, `l=`, signierten/übersignierten Headern, Body-Hash, Keylänge; Button „jetzt neu prüfen“ |
| `spf` | Neubewertung mit Verbindungs-IP aus der `Received`-Kette; pro Konto konfigurierbare **Trust Boundary** (welche Hops zum eigenen Provider gehören) |
| `dmarc` | Policy-Abruf, Alignment SPF/DKIM (relaxed/strict), Auswirkung von `p`, `sp`, `pct` |
| `arc` | Kettenintegrität, `cv=` pro Instanz |
| `received` | Hop-Timeline, Verzögerungen, TLS-Angaben, rDNS/FCrDNS |
| `sender` | Display-Name-Spoofing, From / Reply-To / Return-Path-Abweichung, Punycode/Homoglyphen |
| `links` | Links extrahieren, Anzeigetext vs. Ziel; Auflösen nur manuell |
| `attachments` | SHA-256, Typ per Magic Bytes vs. Endung, Makros (oletools) |
| `bulk` | `List-Unsubscribe`, One-Click (RFC 8058), Feedback-ID, ESP-Erkennung |
| `compare` | Header-Diff zweier Mails |

Module sind als **Plugin-Schnittstelle** gebaut (Python-Entry-Points) – Dritte können eigene Analysen ergänzen.

**Hinweis:** Bei nachträglich veränderten Mails (z. B. Safe-Links, Banner) bricht die eigene DKIM-Prüfung, obwohl der Provider „pass“ gesehen hat – die Gegenüberstellung beider Sichten macht genau das sichtbar.

### Fremde `.eml` hochladen
- Drag & Drop oder Datei-Dialog, mehrere Dateien gleichzeitig (später auch `.mbox`, ggf. Outlook `.msg`).
- Landen im virtuellen Ordner **„Hochgeladen“**, gekennzeichnet mit `source=upload`, nie mit einem Postfach vermischt, nie im Backup.
- Gleiche Analyse-Pipeline. Hinweis in der UI: DKIM wird *jetzt* geprüft – rotierte Keys können zu „fail“ führen, obwohl die Mail beim Versand gültig war.
- Optional: Upload-Mails nach X Tagen automatisch löschen.

---

## 6. Säule 2 – Postfach-Pflege (ab Phase 3)

- Pro Konto explizit `read_write` aktivieren.
- Aktionen: **Als Spam markieren** (→ Spam-Ordner), **Archivieren** (→ Archiv-Ordner), **Verschieben**, **Gelesen/Ungelesen**, **Markieren**. Zielordner pro Konto konfigurierbar (Auto-Erkennung über `SPECIAL-USE`: `\Junk`, `\Archive`).
- Ablauf: Aktion → Job-Queue → IMAP `MOVE` (Fallback `COPY`+`EXPUNGE`) → Bestätigung durch nächsten Sync → Event in der Historie.
- **Rückgängig** für Verschiebungen.
- Kein endgültiges Löschen aus der App (bewusst) – höchstens Verschieben in den Papierkorb.
- Später: Regeln („Absender X immer archivieren“) mit Trockenlauf-Vorschau.

---

## 7. Säule 3 – Backup

Vollständig **unabhängig** von Analyse-DB und Web-UI: eigener Container, eigener Zeitplan, eigenes Format. Fällt die App weg, bleibt das Backup lesbar.

### Format und Struktur
Ein verschlüsseltes **7z-Archiv pro Konto und Monat**, abgeschlossene Jahre werden zu einem Jahresarchiv zusammengefasst:

```
backup/
  <konto>/
    2023.7z                 ← abgeschlossenes Jahr (unveränderlich)
    2024.7z
    2025/
      2025-01.7z            ← laufendes Jahr: Monatsarchive
      …
      2025-11.7z            ← aktueller Monat, wird bei Änderungen neu geschrieben
```

Inhalt jedes Archivs:
```
INBOX/2025-03-14T10-22-05_3f9a1c2e.eml
INBOX/Rechnungen/2025-03-02T08-01-44_77b0d913.eml
Archiv/…
_deleted/…                  ← auf dem Server gelöschte Mails bleiben erhalten
manifest.csv                ← Datum, Von, Betreff, Ordner, Message-ID, SHA-256, Status
```

- Chronologisch sortiert, Ordnerstruktur des Servers inkl. aller Unterordner.
- Dateinamen ohne Betreff (Betreffe stehen nur im verschlüsselten Manifest).

### Warum zippen und warum 7z?
- **Ja, bündeln ist sinnvoll:** Zehntausende kleiner Dateien synchronisieren schlecht mit iCloud Drive (langsam, hohe Fehleranfälligkeit) und belasten das Dateisystem. Monats-/Jahresarchive sind ein guter Kompromiss.
- **7z mit AES-256 und Header-Verschlüsselung (`-mhe=on`)**: auch Dateinamen und Manifest sind verschlüsselt (bei ZIP-AES wären Dateinamen sichtbar).
- **Nicht-solid gepackt (`-ms=off`)**: einzelne Mails lassen sich entnehmen, ohne das ganze Archiv zu entpacken.
- **Einfacher Zugriff:** Auf dem Mac mit Keka / The Unarchiver / `7zz`, auf iOS z. B. mit iZip oder Documents – Passwort eingeben, einzelne `.eml` öffnen, fertig. Kein Spezial-Tool, keine App nötig.
- **Schlüssel:** zufällige Passphrase ≥ 32 Zeichen, erzeugt beim Setup, gehört in den Passwortmanager. Ohne sie ist das Backup verloren – das wird beim Setup deutlich angezeigt.

### iCloud-Anbindung
iCloud Drive hat keine offizielle API für Linux/Docker. Optionen je nach Host:

| Host | Weg |
|---|---|
| **macOS** (Docker Desktop / OrbStack) | `/backup` als Bind-Mount in `~/Library/Mobile Documents/com~apple~CloudDocs/MailBackup` → macOS synchronisiert automatisch. **Am robustesten.** |
| **Linux-Server** | `rclone` mit `iclouddrive`-Backend (funktioniert, aber Login mit 2FA-Token muss gelegentlich erneuert werden) – oder Backup auf dem Server + Sync über einen Mac. |

Da die Archive bereits verschlüsselt sind, sieht Apple nur verschlüsselte Blobs. Zusätzlich empfehlenswert: Erweiterter Datenschutz für iCloud (Ende-zu-Ende).

Das Backup-Ziel ist generisch (`local`, `rclone`), sodass andere Nutzer statt iCloud auch S3, Nextcloud o. ä. nutzen können.

---

## 8. Betrieb hinter Apache & Veröffentlichung auf GitHub

**Ja, beides passt zusammen** – wenn sauber getrennt wird zwischen *generischem Projekt* und *der eigenen Installation*:

**Im Repository:**
```
mail-analyzer/
  app/                      Python-Code
  docker/Dockerfile
  docker-compose.yml        lauscht nur auf 127.0.0.1:8080
  config/config.example.yaml
  deploy/apache/mail-analyzer.conf.example   (ProxyPass + WebSocket, Header)
  deploy/caddy/, deploy/nginx/               (für andere Nutzer)
  docs/
  .env.example
  LICENSE                   (Vorschlag: AGPL-3.0 oder MIT)
```

**Nur bei dir, außerhalb des Repos / in `.gitignore`:**
- `config/config.yaml` (Konten, Pfade), `.env`, Secrets, die eigene Apache-vhost-Datei mit Domain/Zertifikat, Daten- und Backup-Volumes.

**Weitere Punkte für die Veröffentlichung:**
- App hat **eigene Anmeldung** (Passkey/WebAuthn oder Passwort + TOTP) – nicht nur auf Apache verlassen, da andere Nutzer andere Proxys haben. Optional Header-Auth hinter einem vertrauenswürdigen Proxy (z. B. `mod_auth_openidc`).
- IMAP-Passwörter verschlüsselt in der DB (Master-Key aus Docker Secret / Env), OAuth2 (XOAUTH2) für Gmail und Microsoft 365.
- Fertiges Image über GitHub Actions nach GHCR, Tests in CI.
- `SECURITY.md`: Hinweis, dass die App bösartige Mails verarbeitet, Hardening-Empfehlungen (nicht öffentlich exponieren, VPN/Tailscale).

---

## 9. Konfiguration

Zwei Ebenen:

**a) `config.yaml` (Betrieb, beim Start geladen)**
```yaml
accounts:
  - id: privat
    host: imap.example.org
    username: ich@example.org
    auth: password            # password | oauth2
    mode: read_only           # read_only | read_write
    folders: { include: ["*"], exclude: ["Trash"] }
    special_folders: { junk: auto, archive: "Archiv" }
    trust_boundary: ["mx*.example.org"]
    backup: true

features:
  backup:
    enabled: true
    schedule: "0 3 * * *"
    target: { type: local, path: /backup }     # oder rclone
    granularity: month                         # month | year
    consolidate_closed_years: true
  upload: { enabled: true, retention_days: 90 }
  write_actions: false

analysis:
  modules: [auth_results, dkim, spf, dmarc, arc, received, sender, links, attachments, bulk]
  remote_content: block
```

**b) UI-Einstellungen (in der App, pro Benutzer gespeichert)**
- Layout: 3-spaltig / 2-spaltig / Vorschau unten, Spaltenbreiten, Dichte (kompakt/normal).
- Theme: hell / dunkel / System.
- Welche Analyse-Tabs sichtbar sind und in welcher Reihenfolge; Analyse-Panel neben oder unter der Mail.
- Spalten der Mailliste (z. B. Badge „DKIM ✓/✗“, „DMARC“, Größe, Konto).
- Tastenkürzel.

Konten können zusätzlich in der UI angelegt werden; `config.yaml` bleibt die Quelle für Infrastruktur-Einstellungen.

---

## 10. Phasen

| Phase | Umfang |
|---|---|
| **1 – Fundament** | Projektgerüst, Docker Compose, Postgres, Config-Loader, ein Konto read-only, Sync aller Ordner, Rohmail-Archiv, Event-Historie (neu/verschoben/gelöscht), einfache Listen- und Leseansicht, Header-Tab |
| **2 – Analyse & Backup** | DKIM/SPF/DMARC/ARC-Module, Received-Timeline, `.eml`-Upload, mehrere Konten, Volltextsuche, **Backup-Modul mit 7z + Manifest**, iCloud-Ziel |
| **3 – Pflege** | `read_write`-Modus, Spam/Archiv/Verschieben mit Rückgängig, Tags, gespeicherte Suchen, Layout-Einstellungen |
| **4 – Ausbau & Release** | Links/Anhänge/Sender-Module, Header-Diff, OAuth2, eigene Anmeldung (Passkeys), Plugin-Schnittstelle dokumentiert, CI + GHCR-Image, Doku, erstes öffentliches Release |
| **5 – Schreiben & Senden** | Neue Mail, Antworten, Weiterleiten (auch als Anhang), Postausgang mit Rückgängig, Gesendet-Ablage – Details in [PLAN_SENDEN.md](PLAN_SENDEN.md) |
| später | Regeln, `.mbox`/`.msg`-Import, DMARC-Aggregate-Reports, ggf. rspamd/DNSBL als optionale Module |

---

## 11. Entscheidungen & Stand

- **Provider-Presets:** IONOS, WEB.DE, GMX, mail.com, Gmail, iCloud (Host/Port und Trust-Boundary vorbelegt); beliebige andere IMAP-Server per `host`/`port`.
- **Ausgelegt auf:** einige zehntausend Mails / zweistellige GB-Größen pro Installation.
- **Lizenz:** MIT (alle Abhängigkeiten sind permissiv bzw. LGPL und damit kompatibel).
- **Phase 1: umgesetzt.** Read-only-Sync mit IDLE, Rohmail-Archiv, Ereignis-Historie (entdeckt / verschoben / aus Ordner entfernt / gelöscht / wiederhergestellt), Lese-, Header-, MIME-, Rohdaten- und Verlaufsansicht, Docker Compose mit Postgres, Apache-Beispiel.
  Bewusst verschoben: Procrastinate-Job-Queue (die Analyse nutzt eine Queue über die Datenbank), HTMX (bisher reicht schlankes Vanilla-JS).
- **Phase 2: umgesetzt.** Alembic-Migrationen; Analyse-Pipeline im Hintergrund (Route, Provider-Ergebnis, DKIM, ARC, SPF mit Trust-Boundary, DMARC) inkl. DNS-Protokoll; Tabs „Authentifizierung“ und „Route“, Badges in der Liste, „Jetzt neu prüfen“; `.eml`-Upload per Drag & Drop; Volltextsuche (Postgres-FTS) mit Filtern; verschlüsseltes 7z-Backup (Monat/Jahr, Index, LIESMICH) als eigener Dienst; CSRF-Schutz für POST.
  Abweichungen vom Plan (Phase 2): Backup-Archive liegen flach je Konto (`2024.7z`, `2025-03.7z`) statt in Jahresunterordnern; SPF/DNS-Ergebnisse werden zwischengespeichert, Timeouts kurz, damit kaputte Zonen die Analyse nicht blockieren.
- **Phase 3: umgesetzt.** `mode: read_write` pro Konto; Archivieren, Spam, Papierkorb, Verschieben, Gelesen/Ungelesen, Markieren – einzeln, per Mehrfachauswahl und Tastenkürzel, mit Rückgängig; Zielordner über SPECIAL-USE oder `special_folders`; optional „beim Öffnen als gelesen markieren“; Aktionsprotokoll (Tabelle `action`) und Einträge im Verlauf; lokale Tags, gespeicherte Suchen, Einstellungsseite (Layout, Theme, Dichte, Tabs, Badges).
  Sicherheit: vor jeder Aktion Abgleich UIDVALIDITY + byte-gleicher Header-Block auf dem Server; MOVE bzw. COPY + UID EXPUNGE nur mit UIDPLUS; kein endgültiges Löschen.
  Abweichung vom Plan: Aktionen laufen sofort (eigene, gepoolte IMAP-Verbindung je Konto) statt über eine Warteschlange – jede Aktion wird trotzdem protokolliert und ist rückgängig machbar.
- **Phase 5 (Anmeldung, Schreiben & Senden): umgesetzt.** Details, Entscheidungen und Abweichungen in [PLAN_SENDEN.md](PLAN_SENDEN.md): Schutzstufen von „kein Schutz“ bis Passwort + Einmalcode + Passkey bzw. nur Passkey, erneute Anmeldung beim Senden/Einstellungen; Klartext-Mails mit lokalen Entwürfen, Postausgang mit Rückgängig-Frist, Gesendet-Ablage durch die App, Limits und Vorab-Warnungen; Senden zunächst nur für WEB.DE und GMX.
