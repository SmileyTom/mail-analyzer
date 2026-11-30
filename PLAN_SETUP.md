# Mail Analyzer – Plan: Einfache Installation, Setup-Assistent, Upload-Modus (Phase 6)

Ergänzung zu [PLAN.md](PLAN.md) und [PLAN_SENDEN.md](PLAN_SENDEN.md). Ziel: Aus dem Werkzeug für die eigene Installation wird ein Produkt, das **Fachleute** in Minuten starten und das auch **Laien** als sicheren Mail-Client nutzen können, der Phishing und gefälschte Anzeigenamen sofort sichtbar macht.

---

## 1. Ausgangslage (heute)

| Thema | Heute | Hürde für neue Nutzer |
|---|---|---|
| Installation | Repo klonen, `config.yaml` und `.env` von Hand anlegen, `docker compose up --build` | Git, YAML, Umgebungsvariablen, lokaler Build |
| Datenbank | Postgres als eigener Container (SQLite nur in Tests/Entwicklung) | drei bis vier Container für einen Einzelnutzer |
| Konten | nur über `config.yaml`, Passwörter über `.env` | Bearbeiten von Dateien, Neustart nötig |
| Backup | Zielordner als Volume, Passwort in `.env` | Docker-Volume-Wissen nötig |
| Reverse Proxy | Apache-Beispiel prominent im README | für die meisten unnötig |
| Nur-Upload-Nutzung | möglich, aber die Oberfläche ist auf Postfächer ausgelegt (leere Seitenleiste, Hinweis auf Status) | wirkt „kaputt“ ohne Konten |

---

## 2. Zielbild

```
mkdir mail-analyzer && cd mail-analyzer
curl -fsSLO https://raw.githubusercontent.com/<owner>/mail-analyzer/main/compose.yaml
docker compose up -d
```
→ Browser öffnet `http://localhost:8080` → **Setup-Assistent** → fertig.

- **Immer Postgres** (entschieden, siehe 7.2a): zwei Container – App und Datenbank –, zwei Volumes. Keine `config.yaml`, keine `.env` nötig; das DB-Passwort erzeugt der erste Start selbst. Alles, was der Assistent abfragt, landet verschlüsselt in der Datenbank.
- **Einfach (Standard):** App-Container mit Web + Hintergrunddiensten (Sync, Analyse, Postausgang, Backup) in einem Prozess.
- **Erweitert:** Rollen in getrennten Containern wie heute (Web, Worker, Backup), für große Installationen und Profis. Der Assistent funktioniert in beiden.
- **Nur `localhost` standardmäßig.** Reverse Proxy (Apache/nginx/Caddy) wandert in einen eigenen Doku-Abschnitt „Fortgeschritten“.
- **Bestehende Installationen laufen unverändert weiter** (`config.yaml` bleibt unterstützt, siehe Abschnitt 8).

---

## 3. Betriebsarten (Nutzungsprofile)

Der Assistent fragt als Erstes: *„Wofür möchtest du mail-analyzer nutzen?“*

| Profil | Für wen | Was aktiv ist |
|---|---|---|
| **A – Nur analysieren** | Fachleute, die einzelne Mails prüfen | `.eml`/`.msg`/Quelltext hochladen und analysieren. Keine Konten, kein Backup, keine Hintergrund-Synchronisation. |
| **B – Postfächer lesen** | wer eigene Mails untersuchen will; Laien als „sichere Brille“ | wie A + IMAP-Konten **nur lesend** (Apple Mail/Handy bleiben unberührt) |
| **C – Mail-Client** | Laien, Alltagsnutzung | wie B + Postfach-Pflege (Archiv, Spam, Papierkorb) und optional **Senden** |
| **+ Backup** | jedes Profil mit Konten | verschlüsseltes 7z-Backup |

Das Profil ist später in den Einstellungen änderbar („Funktionen“) und blendet nicht genutzte Teile der Oberfläche aus.

---

## 4. Setup-Assistent

Ein geführter Ablauf unter `/setup`, der beim ersten Start automatisch erscheint (solange keine Einrichtung gespeichert ist). Jeder Schritt hat eine einfache Erklärung und einen „Weiter“/„Zurück“-Knopf; Fortschritt wird nach jedem Schritt gespeichert.

### Schritt 0 – Willkommen
- Sprache (Deutsch/Englisch, aus dem Browser vorgewählt).
- Kurz: was die App tut, dass alle Daten lokal bleiben.

### Schritt 1 – Nutzungsprofil
- Auswahl A / B / C (Abschnitt 3) mit Beispielen.

### Schritt 2 – Schutz der App
- Empfehlung abhängig vom Profil und Zugriffsweg:
  - nur `localhost`, Profil A: „Kein Schutz“ ist erlaubt, „Passwort“ empfohlen.
  - Profil B/C oder Zugriff nicht über `localhost`: mindestens Passwort; empfohlen **Passwort + Passkey oder Einmalcode**.
- Einrichtung direkt im Assistenten (Passwort, Passkey per Touch ID, TOTP mit QR-Code, Wiederherstellungscodes) – nutzt die vorhandene Sicherheitsseite.
- **Absicherung der Ersteinrichtung:** Wird `/setup` nicht über `localhost` aufgerufen, verlangt der Assistent ein Einrichtungs-Token, das beim Start im Container-Log steht (wie bei Jupyter). So kann niemand im LAN eine frische Instanz „übernehmen“.

### Schritt 3 – Postfächer (nur Profil B/C)
- **Anbieter wählen** (Kacheln): GMX, WEB.DE, IONOS, mail.com, Gmail, iCloud, Outlook/Hotmail, T-Online, „Anderer“.
- **E-Mail-Adresse eingeben** → Anbieter wird aus der Domain erkannt (eigene Presets, danach DNS-SRV `_imaps._tcp` nach RFC 6186, danach `autoconfig.<domain>`; die Mozilla-ISPDB nur nach Rückfrage, weil dabei die Domain an Dritte geht).
- **Anbieterspezifische Hilfe**, z. B.:
  - GMX/WEB.DE: „IMAP im Webmail unter Einstellungen → POP3/IMAP aktivieren“ mit Link.
  - Gmail/iCloud: „App-Passwort erzeugen“ mit Link und Kurzanleitung (2FA nötig).
- **Passwort eingeben** → **„Verbindung testen“**: IMAP-Login, Ordnerliste, Anzahl Mails, Hinweis auf Größe/Dauer der ersten Synchronisation.
- Ordner auswählen (Standard: alle; Hinweise bei Gmail „Alle Nachrichten“).
- Profil C: Schreibrechte und – für freigegebene Anbieter – Senden mit Identität und Signatur; „SMTP testen“ ohne Mail zu senden (Verbindung + Anmeldung).
- Beliebig viele Konten; jedes Konto später unter Einstellungen → Konten bearbeitbar.

### Schritt 4 – Backup (optional, nur mit Konten)
- Ein/aus mit Erklärung („verschlüsselte Kopie aller Mails, auch ohne diese App lesbar“).
- **Zielordner:** Im Container kann der Assistent keinen Mac-Ordner wählen. Lösung:
  - Standard: Backup ins Daten-Volume (`/data/backup`).
  - „In einen Ordner auf meinem Rechner (z. B. iCloud Drive)“: Der Assistent erzeugt den passenden `docker run`/Compose-Schnipsel mit Bind-Mount zum Kopieren und erkennt beim nächsten Start, ob der Ordner eingebunden ist („Backup-Ordner gefunden ✓“).
- **Backup-Passwort:** wird erzeugt und einmal angezeigt; weiter erst nach Bestätigung („Ich habe es im Passwortmanager gespeichert“ + die letzten vier Zeichen eintippen).
- Uhrzeit, Häufigkeit; Knopf „Erstes Backup jetzt“ und „Wiederherstellung testen“ (vorhanden).

### Schritt 5 – Analyse & Darstellung
- **Frage „Wie soll die App Mails anzeigen?“** – zwei große Karten nebeneinander, jede mit **Screenshot derselben Beispiel-Mail** (eine Phishing-Mail aus den Demo-Daten):
  - **Einfach** – Ampel, echte Absenderadresse, Erklärungen in Alltagssprache (Abschnitt 6).
  - **Experte** – alle Prüfergebnisse, Header, DKIM/SPF/DMARC im Detail.
  - Vorauswahl je nach Profil (C → Einfach, A/B → Experte), aber immer bewusst bestätigt. Hinweis: „Später jederzeit unter Einstellungen → Darstellung änderbar.“
- Externe Inhalte blockieren (Standard an), Layout.
- Analyse-Module: Standard „alle“; Experten können einzelne abschalten.
- Für Profil A: automatische Löschung hochgeladener Mails nach X Tagen (Standard 30, Datenschutz).

### Schritt 6 – Zusammenfassung
- Übersicht aller Entscheidungen, „Fertig“ → Synchronisation startet, Status mit Fortschrittsbalken; Link zur Hilfe.

Der Assistent ist jederzeit erneut aufrufbar (Einstellungen → „Einrichtung erneut ausführen“) und ändert dann nur, was der Nutzer anfasst.

### Screenshots im Assistenten
Bilder helfen vor allem dort, wo der Nutzer etwas **außerhalb der App** tun muss oder zwischen Varianten wählt:

| Stelle | Screenshot |
|---|---|
| Schritt 1 – Profil | kleine Vorschau der Oberfläche je Profil (A: Ablagefläche, B/C: Postfachansicht) |
| Schritt 2 – Schutz | Passkey-Abfrage (Touch ID/Windows Hello), Authenticator-App mit QR-Code |
| Schritt 3 – Postfächer | Anbieter-Webmail: IMAP aktivieren (GMX, WEB.DE), App-Passwort erzeugen (Gmail, iCloud, Outlook) – Pfeil/Markierung auf den richtigen Menüpunkt |
| Schritt 4 – Backup | Docker Desktop: Ordner freigeben bzw. Container mit Bind-Mount neu starten |
| Schritt 5 – Darstellung | Einfache vs. Experten-Ansicht derselben Beispiel-Mail (siehe oben) |
| Upload-Modus (Abschnitt 5) | Mail aus Apple Mail/Outlook/Thunderbird ziehen; „Original anzeigen“ in Gmail/Outlook Web |

Umsetzung:
- **Screenshots der eigenen Oberfläche automatisch erzeugen** (Playwright in der CI, mit Demo-Daten, Deutsch und Englisch, hell/dunkel) – so veralten sie nicht bei jeder Änderung.
- **Screenshots von Anbieter-Webmails** von Hand, mit Aufnahmedatum; bei veralteten Bildern bleibt der Text die eigentliche Anleitung. Nur eigene Testkonten, keine echten Daten.
- Bilder liegen im Image (keine Abfrage nach außen), sind per Klick vergrößerbar und haben einen Alternativtext.

---

## 5. Upload-Modus (Profil A) – so einfach wie möglich

- **Startseite = große Ablagefläche**, wenn keine Konten eingerichtet sind: „Mail hierher ziehen oder auswählen“, mit Beispielen, wie man Mails aus Apple Mail, Outlook, Thunderbird und Gmail herausbekommt.
- **Drag & Drop überall im Fenster** (gibt es schon auf der Mail-Seite) – auch auf der Analyse-Ansicht einer Mail, mehrere Dateien gleichzeitig, mit Fortschritt.
- **Unterstützte Eingaben:**
  - `.eml` (vorhanden), **`.msg`** (Outlook – nur, wenn es ohne großen Aufwand geht, siehe Frage 3), **`.mbox`**, **`.zip`** mit Mails darin.
  - **Direkt aus Apple Mail/Thunderbird ziehen** (erzeugt `.eml`) – testen und dokumentieren.
  - **Quelltext einfügen:** Textfeld und `⌘V` überall auf der Seite („Original anzeigen“ in Gmail/Outlook Web kopieren → einfügen).
  - **„Als Anhang weitergeleitete“ Verdachtsmail:** enthält eine hochgeladene Mail `message/rfc822`-Anhänge, bietet die App an, diese direkt zu analysieren (typischer Fall bei Verdachtsmeldungen).
- **Sofort Ergebnis:** nach dem Hochladen öffnet sich die Mail mit der Bewertung (Abschnitt 6) statt einer Liste.
- **Oberfläche ausdünnen:** keine Kontenspalte, kein Sync-Status, kein Backup; Seitenleiste zeigt nur „Hochgeladen“, Suche, Tags, gespeicherte Suchen.
- **Datenschutz:** automatische Löschung nach X Tagen, Knopf „Alle Uploads löschen“; Hinweis, dass nichts an Dritte geht (DNS-Abfragen ausgenommen, abschaltbar).
- **Teilen/Export:** Analyse als PDF/HTML-Bericht und Rohdatei herunterladen (für Tickets, Abuse-Meldungen).

---

## 6. Darstellung für Laien („Einfache Ansicht“)

Für Laien zählt nicht DKIM-Detailwissen, sondern eine klare Aussage. Die Expertenansicht bleibt unverändert, die einfache Ansicht ist eine zusätzliche Schicht über denselben Analyse-Ergebnissen.

- **Ampel pro Mail** in Liste und Lesebereich: grün „unauffällig“, gelb „Vorsicht“, rot „wahrscheinlich Betrug“ – aus `content_risk`, DMARC, Absender-Prüfungen.
- **Echte Absenderadresse immer sichtbar** neben dem Anzeigenamen; bei Abweichung deutlich markiert: „Gibt sich als **PayPal** aus – kommt aber von **paypa1-service.top**“.
- **Erklärungen in Alltagssprache** statt Fachbegriffen, z. B. „Der Link zeigt ‚sparkasse.de‘ an, führt aber zu einer anderen Adresse.“ – mit „Mehr erfahren“ für Details.
- **Gefährliche Links/Anhänge entschärft:** Links nur nach Bestätigung mit Anzeige des echten Ziels; riskante Anhänge nicht direkt öffnen.
- **„Bekannte Absender“:** Mails von Adressen, mit denen man schon geschrieben hat, werden ruhiger dargestellt; neue Absender, die bekannte Namen imitieren, stärker hervorgehoben (nutzt die Lookalike-Erkennung aus dem Senden).
- **Konfigurierbar:**
  - Auswahl im Setup-Assistenten (Schritt 5) und unter Einstellungen → Darstellung.
  - Einzelne Bausteine abschaltbar: Ampel, Erklärungen, Link-Bestätigung, „Bekannte Absender“, technische Reiter ausblenden.
  - Schwellen der Ampel einstellbar (ab welchem Risiko gelb/rot), Standardwerte für Laien vorsichtig.
  - Schnell-Umschalter „Einfach/Experte“ in der Oberfläche.
  - Auch in der Expertenansicht kann die Ampel zusätzlich eingeblendet werden.

---

## 7. Technische Umbauten

### 7.1 Einstellungen in die Datenbank
- Konten, Funktionen, Backup und Analyse-Optionen werden in der DB gespeichert und in der App bearbeitet (Tabellen `account_config`, `setting` erweitert).
- **Passwörter verschlüsselt** (AES-GCM über `cryptography`, schon Abhängigkeit) mit einem Schlüssel, der beim ersten Start in `/data/secret.key` erzeugt wird (oder `MA_SECRET_KEY` / Docker-Secret). Ehrlich dokumentiert: Schutz gegen Datenbank-Exporte und Backups der DB, nicht gegen jemanden mit Zugriff auf das ganze Volume.
- **Änderungen ohne Neustart:** Der Worker liest Konten aus der DB und startet/stoppt Konto-Threads bei Änderungen (Signal über eine `setting`-Zeile oder Postgres `LISTEN/NOTIFY`).

### 7.2 Ein-Container-Betrieb
- Neuer Startbefehl `mail-analyzer serve`: startet Uvicorn und im selben Prozess die Hintergrunddienste (Sync, Analyse, Postausgang, Backup-Zeitplan). Rollen weiter einzeln startbar (`serve --role web|worker|backup`) für die erweiterte Variante.
- Datenbank: immer Postgres, siehe 7.2a.

### 7.2a Datenbank: immer Postgres (entschieden)

Heute läuft der Betrieb auf Postgres. SQLite wird nur in Tests genutzt, die Volltextsuche (`to_tsvector`/GIN-Index) gibt es nur für Postgres, unter SQLite fällt sie auf eine langsame LIKE-Suche zurück.

| Variante | Installation | Vorteile | Nachteile |
|---|---|---|---|
| **1 – SQLite als Standard**, Postgres optional | ein `docker run`, ein Container | kleinstes Setup, eine Datei, ideal für reine Upload-Nutzung | zweite Suchimplementierung (FTS5) nötig, zwei Datenbanken testen, späterer Umzug (`migrate-db`) bei Wachstum, Schreibsperren bei parallelen Hintergrund-Threads |
| **2 – Immer Postgres, zwei Container** (Compose) | `compose.yaml` herunterladen, `docker compose up -d` | genau das, was heute produktiv läuft und mit großen Postfächern erprobt ist; eine Suchimplementierung; kein Umzug nötig | zwei Container, ca. 100 MB mehr RAM; Postgres-Hauptversions-Updates (z. B. 17 → 18) brauchen einen Dump/Restore, den die App anleiten muss |
| **3 – Immer Postgres, im selben Container** | ein `docker run` | ein Befehl wie bei 1, Technik wie bei 2 | zwei Dienste in einem Container (Prozess-Aufseher nötig), Hauptversions-Updates muss das Image selbst erledigen – fehleranfällig |

**Entschieden: Variante 2.** Ein Compose-Befehl ist für Fachleute und mit einer Schritt-für-Schritt-Anleitung auch für Laien nicht schwerer als `docker run`; Docker Desktop zeigt beide Container als eine App an. Dafür gibt es nur noch **eine** Datenbank im Betrieb, die heute schon funktioniert. SQLite bleibt nur für Tests und Entwicklung.
- Postgres-Hauptversion im Compose fest anpinnen (`postgres:17`), Updates nur bewusst mit Anleitung („Datenbank sichern → neue Version → zurückspielen“, als App-Befehl `mail-analyzer db-upgrade`).
- Das DB-Passwort erzeugt der erste Start selbst (im Volume), der Nutzer sieht es nie.

### 7.3 Fertige Images
- GitHub Actions: Tests, Lint, Build **multi-arch (amd64 + arm64 für Apple Silicon)**, Push nach **GHCR**; Tags `latest`, `x.y.z`, `x.y`.
- Image-Signatur (cosign) und SBOM optional; Dependabot für Abhängigkeiten.
- Health-Check im Image selbst (nicht nur in Compose).

### 7.3a Betriebssysteme
Das Image läuft überall, wo Linux-Container laufen; nötig ist nur das passende Architektur-Image (amd64 + arm64, siehe 7.3).

| System | Docker-Umgebung | Hinweise |
|---|---|---|
| macOS (Apple Silicon/Intel) | Docker Desktop, OrbStack, Colima, Podman Desktop | Backup z. B. in iCloud Drive per Bind-Mount |
| Windows 10/11 (x64, ARM) | Docker Desktop oder Podman Desktop, jeweils mit WSL 2 | Pfade im Bind-Mount als `C:\Users\…`; Backup z. B. in OneDrive |
| Linux (Ubuntu, Debian, Fedora …) | Docker Engine oder Podman (auch rootless) | Bind-Mount-Ordner müssen für den Container-Benutzer beschreibbar sein (UID im Image fest, z. B. 10001) |
| NAS / Heimserver (Synology, QNAP, Unraid, Raspberry Pi 4/5 mit 64 Bit) | Container-Manager des Geräts | Zugriff aus dem LAN → Schutzstufe + Einrichtungs-Token; 32-Bit-Raspberry-Pi nicht unterstützt |

- **Lizenz Docker Desktop:** kostenlos privat und für kleine Firmen; in größeren Firmen (ab 250 Beschäftigten oder 10 Mio. $ Umsatz) kostenpflichtig. Für Firmenrechner daher Podman Desktop oder Rancher Desktop als kostenlose Alternative dokumentieren und testen.
- **Passkeys:** über `http://localhost` in allen aktuellen Browsern; Zugriff von anderen Geräten nur mit HTTPS.
- **Mails per Drag & Drop:** Apple Mail und Thunderbird liefern `.eml`; das klassische Outlook unter Windows liefert `.msg` (nur in Chromium-Browsern als Datei, Firefox testen) – deshalb wäre `.msg` für Windows-Nutzer hilfreich.
- In der CI: Image-Start auf Linux; Windows und macOS einmal pro Release von Hand (Checkliste).

### 7.4 Ersteinrichtung & Sicherheit
- Port standardmäßig nur `127.0.0.1` (in allen Beispielen).
- Einrichtungs-Token für Zugriffe nicht über `localhost` (Schritt 2).
- `config.yaml` und `MA_AUTH_PASSWORD` bleiben als Weg für automatisierte Installationen („Infrastructure as Code“), Assistent zeigt dann „von Datei verwaltet“ und sperrt diese Felder.

### 7.5 Updates & Diagnose
- Seite „Über“: Version, Datenbank-Typ, Speicherplatz, Anzahl Mails.
- Optionaler Update-Hinweis (Abfrage der GitHub-Releases, **standardmäßig aus**, weil Abfrage nach außen).
- „Diagnose exportieren“: Logs und Konfiguration **ohne Geheimnisse** als Zip für Support-Anfragen.

---

## 8. Kompatibilität / Migration

- Vorhandene Installationen (wie die eigene mit `config.yaml`, `.env`, Postgres, Apache) laufen ohne Änderung weiter.
- Beim ersten Start mit neuer Version: Angebot „Konten aus config.yaml in die App übernehmen“ (optional); danach kann `config.yaml` entfallen.
- Reihenfolge, wenn beides existiert: `config.yaml` gewinnt für die darin definierten Konten (Anzeige „von Datei verwaltet“), App-Konten ergänzen.

### Weiterentwicklung: ein Repository
- Alles bleibt im bestehenden Repository `mail-analyzer`, kein zweites Repo. Phase 6 ist normale Weiterentwicklung auf `main`.
- **Releases über Git-Tags** (`v1.0.0`, `v1.1.0` …): Ein Tag löst in GitHub Actions Tests und den Image-Build aus; dazu `CHANGELOG.md`.
- **Die eigene Installation wird ein ganz normaler Nutzer** desselben Images: eigene `compose.yaml`/Apache/`config.yaml` bleiben außerhalb des Repos (wie heute), statt lokal zu bauen wird das fertige Image gezogen – oder für Entwicklung weiter aus dem Quellcode gebaut.

---

## 9. Dokumentation

- **README neu gegliedert:** „In 2 Minuten starten“ (ein `docker run`), „Nur Mails analysieren“, „Postfächer verbinden“, „Backup“, dann „Fortgeschritten“ (Compose mit Postgres, Reverse Proxy Apache/nginx/Caddy, config.yaml, Passkeys über HTTPS).
- **Anleitung für Laien** (deutsch, mit Screenshots): Docker Desktop installieren, Befehl kopieren, Assistent durchlaufen; „Wie erkenne ich Phishing?“ anhand der Ampel.
- **Anleitung für Fachleute:** Upload-Formate, Bericht-Export, Analyse-Module, Grenzen der Bewertung.
- `SECURITY.md`: Bedrohungsmodell, Empfehlungen (nicht öffentlich ins Internet, nur über VPN/Tailscale).

---

## 10. Umsetzungsschritte

| Stufe | Umfang | Nutzen |
|---|---|---|
| **6a – Fertiges Image & einfacher Start** | `mail-analyzer serve`, fertige `compose.yaml` mit Postgres, CI mit multi-arch GHCR-Image, Schnellstart mit einem Befehl, Test auf macOS/Windows/Linux, Apache in „Fortgeschritten“ | Installation ohne Git/Build |
| **6b – Upload-Modus** | Startseite als Ablagefläche, `.msg`/`.mbox`/`.zip`/Quelltext einfügen, angehängte Mails analysieren, Auto-Löschen, ausgedünnte Oberfläche | Profil A sofort nutzbar |
| **6c – Einstellungen in der DB** | Konten/Funktionen/Backup in der DB, verschlüsselte Passwörter, Konten ohne Neustart, Import aus config.yaml | Grundlage für den Assistenten |
| **6d – Setup-Assistent** | Schritte 0–6, Anbieter-Erkennung, Verbindungstest, Backup-Einrichtung, Einrichtungs-Token, Screenshots (eigene Oberfläche automatisch per Playwright) | Einrichtung ohne Dateien |
| **6e – Einfache Ansicht** | Ampel, echte Absenderadresse, Erklärungen in Alltagssprache, entschärfte Links, Bausteine/Schwellen konfigurierbar, Auswahl im Setup mit Vorschau | für Laien |
| **6f – Doku & Release 1.0** | README neu, Laien-Anleitung, SECURITY.md, Bericht-Export, Diagnose-Export, Versionierung | öffentliches Release |

6a und 6b sind unabhängig und bringen schon für Fachleute den größten Teil des Nutzens (Upload-Analyse per `docker run`). 6c ist Voraussetzung für 6d.

---

## 11. Offene Fragen

1. ~~Image-Ort~~ → entschieden: nur GitHub (GHCR, `ghcr.io/<owner>/mail-analyzer`), kein Docker Hub.
2. ~~Laien ohne Docker~~ → entschieden: keine native App geplant; Voraussetzung ist eine Docker-Umgebung (Abschnitt 7.3a).
3. **`.msg`-Unterstützung – nur, wenn es keine großen Probleme macht.** Die übliche Bibliothek `extract-msg` ist GPL-3.0 und passt nicht zur MIT-Lizenz. In 6b kurz (höchstens ein Tag) prüfen, ob es eine MIT-kompatible Lösung gibt; sonst entfällt `.msg` und die Doku erklärt, wie man aus Outlook `.eml` speichert bzw. als Anhang weiterleitet.
4. **Anbieter-Erkennung über Mozilla-ISPDB:** erlauben (mit Hinweis) oder nur eigene Presets + DNS?
5. ~~Einfache Ansicht als Standard für Profil C?~~ → entschieden: wird im Setup abgefragt (Schritt 5), Vorauswahl je Profil, später in den Einstellungen änderbar.
6. ~~Datenbank~~ → entschieden: immer Postgres (Abschnitt 7.2a).
7. **Mehrere Benutzer:** vorerst nicht; die neuen Tabellen in 6c bekommen aber schon eine Besitzer-Spalte, damit ein späterer Umbau einfacher wird. Bis dahin: pro Person eine eigene Installation.

---

## 12. Umsetzungsstand

- **6a umgesetzt:** `mail-analyzer serve` (alle Rollen in einem Prozess, `--role web|worker|backup` für den getrennten Betrieb), Start ohne `config.yaml` (Upload-Modus, Uploads nach 30 Tagen gelöscht; `MA_CONFIG_REQUIRED=1` erzwingt die Datei), `deploy/quickstart/compose.yaml` mit Postgres und beim ersten Start erzeugtem DB-Passwort (`POSTGRES_PASSWORD_FILE`), Health-Check im Image, GitHub Actions (Tests; Image für amd64 + arm64 nach GHCR: `edge` von `main`, `x.y.z`/`x.y`/`latest` von Tags `v*`), README mit Schnellstart.
  - Abweichung: Die Schnellstart-Datei liegt unter `deploy/quickstart/`, nicht im Wurzelverzeichnis – sonst würde `docker compose` im Repo `compose.yaml` statt der bestehenden `docker-compose.yml` nehmen.
  - Offen: Test auf Windows und Linux (Checkliste je Release); GHCR-Paket nach dem ersten Build einmal auf „öffentlich“ stellen.
- **6b umgesetzt:** `.mbox`, `.zip` (mit Grenzen gegen Zip-Bomben), Quelltext einfügen (Textfeld und ⌘V überall), angehängte Mails (message/rfc822 und `.eml`-Anhänge) byteidentisch übernehmen, Startseite als Ablagefläche mit Anleitung je Mail-Programm, ausgedünnte Oberfläche ohne Konten, Fehlerliste beim Upload, Aufbewahrung in den Einstellungen änderbar, „Alle hochgeladenen Mails löschen“.
  - `.msg` nicht umgesetzt (keine MIT-kompatible Bibliothek, kein Testmaterial, DKIM wäre nach der Umwandlung nicht prüfbar); beim Hochladen erscheint eine Anleitung, wie man aus Outlook `.eml` bzw. die Internetkopfzeilen bekommt.
- **6c umgesetzt:** Postfächer in der App (Einstellungen → Postfächer: Anbieter-Kacheln mit Hinweisen, Verbindungstest für IMAP und SMTP, Bearbeiten ohne erneute Passworteingabe, Entfernen), Passwörter AES-256-GCM-verschlüsselt (`data/secret.key` oder `MA_SECRET_KEY`, an Konto und Zweck gebunden), Funktionen (Upload, Senden, Rückgängig-Frist) und Backup (an/aus, Uhrzeit, Zielordner, Passwort) in der App, Übernahme von Konten aus `config.yaml` samt Passwort, Änderungen ohne Neustart (Web prüft bei Anfragen, Worker/Backup alle 5 s; geänderte Konten werden einzeln neu gestartet). Tabelle `account_config` mit Spalte `owner_id` als Vorbereitung für Mehrbenutzer.
  - Abweichung: Abschnitte aus der App werden nur gespeichert, soweit sie von `config.yaml` abweichen – spätere Änderungen an der Datei wirken also weiter für alles, was in der App nicht verändert wurde.
  - `docker-compose.yml` bindet jetzt das ganze Datenverzeichnis ein (`./data:/data`), damit Web, Worker und Backup denselben Schlüssel sehen.
- **6d umgesetzt:** Setup-Assistent unter `/setup` (Sprache, Nutzung A/B/C, Schutz mit Passwort und optional Einmalcode samt QR-Code und Wiederherstellungscodes, Postfächer über das Konten-Formular mit Rückkehr in den Assistenten, Backup mit erzeugtem Passwort und Bestätigung der letzten 4 Zeichen, Darstellung, Zusammenfassung). Startet nur bei frischen Installationen; bestehende werden automatisch als eingerichtet markiert; `MA_SETUP=off` schaltet ihn ab; „Einrichtung erneut ausführen“ in den Einstellungen. Einrichtungs-Token für Aufrufe nicht über `localhost` (auch Schutz gegen DNS-Rebinding), `MA_SETUP_TOKEN` setzt es fest. Anbieter-Erkennung aus der Adresse: bekannte Domains, MX-Einträge (eigene Domain bei IONOS, Google Workspace, iCloud+), DNS-SRV nach RFC 6186.
  - Abweichungen: Keine Abfrage von `autoconfig.<domain>` und der Mozilla-ISPDB (DNS deckt die Fälle ab, nichts geht an Dritte). Passkeys werden nicht im Assistenten, sondern danach unter Sicherheit eingerichtet (Hinweis im Assistenten). Die Frage „einfache oder Experten-Ansicht“ und die Screenshots kommen mit 6e – vorher gäbe es nichts Echtes zu zeigen.
- **6e umgesetzt:** Einfache Ansicht – Ampel in Liste und Lesebereich (rot/gelb/grün/grau aus Auffälligkeiten, DMARC und Absender-Abgleich), echte Absenderadresse unter dem Anzeigenamen, Erkennung vorgetäuschter Firmen im Anzeigenamen („Gibt sich als PayPal aus – kommt aber von …“; Liste von rund 40 oft missbrauchten Marken, authentifizierte Regionalbank-Domains wie sparkasse-….de zählen als echt), Begründungen in Alltagssprache mit „Mehr erfahren“, Links öffnen erst über eine Prüfseite mit echtem Ziel und Warnungen (nur Links, die wirklich in der Mail stehen), gefährliche Anhänge nur nach Rückfrage, bekannte Absender markiert, neue Absender mit ähnlicher Domain gewarnt, technische Reiter auf Wunsch. Alles einzeln abschaltbar, Schwelle „vorsichtig“ (ohne DMARC gelb) einstellbar, Umschalter „Einfach“ über der Liste, Ampel optional auch in der Expertenansicht. Frage im Assistenten mit Vorschau beider Ansichten (Vorauswahl „Einfach“ beim Profil Mail-Client).
  - Abweichung: Statt Bild-Screenshots zeigt der Assistent eine Vorschau aus echten Oberflächen-Bausteinen (bleibt bei Änderungen automatisch aktuell, kein Playwright nötig). Screenshots fremder Webmailer (IMAP freischalten, App-Passwort) sind noch offen – dafür bräuchte es echte Testkonten bei den Anbietern.
- **6f umgesetzt:** Bericht pro Mail (eigenständige HTML-Datei, als PDF druckbar, ohne Mail-Inhalt; Kopfzeilen, Authentifizierung, Weg, Auffälligkeiten, Links, Anhänge mit SHA-256), Seite „Über“ (Version, Datenbank, Speicher, Schlüssel), Diagnose-Export als Zip (ohne Passwörter und Inhalte, E-Mail-Adressen und Kontonamen ersetzt), Update-Hinweis über die GitHub-Releases (standardmäßig aus), `docs/ANLEITUNG.md` (Laien, deutsch), `docs/ANALYSIS.md` (Fachleute, englisch), `SECURITY.md`, `CHANGELOG.md`, Version 1.0.0. Das Release entsteht mit dem Git-Tag `v1.0.0` (CI baut dann `1.0.0`, `1.0` und `latest`).

