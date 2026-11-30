"""UI translations. German is the source language: the German text is the key.

``t(text, lang)`` returns the English text for ``lang == "en"`` and falls back
to the German original for unknown keys, so a missing entry never breaks
the UI. Placeholders use ``str.format`` names: ``t("{n} ausgewählt", "en", n=3)``.
"""

from __future__ import annotations

LANGUAGES = {"de": "Deutsch", "en": "English"}

EN: dict[str, str] = {
    # ------------------------------------------------------------- navigation
    "mail-analyzer": "mail-analyzer", "Mail": "Mail", "Statistik": "Statistics", "Status": "Status",
    "Hilfe": "Help", "Einstellungen": "Settings", "Hilfe und Tastaturkürzel (?)": "Help and keyboard shortcuts (?)",
    "– mail-analyzer": "– mail-analyzer", "Statistik – mail-analyzer": "Statistics – mail-analyzer",
    "Einstellungen – mail-analyzer": "Settings – mail-analyzer", "Status – mail-analyzer": "Status – mail-analyzer",
    "Vergleich – mail-analyzer": "Compare – mail-analyzer", "Hilfe – mail-analyzer": "Help – mail-analyzer",
    # ------------------------------------------------------------- mail list
    "Suchen … z. B. dmarc:fail d:paypal.com has:attachment": "Search … e.g. dmarc:fail d:paypal.com has:attachment",
    ".eml-Dateien zur Analyse hochladen (oder auf das Fenster ziehen)": "Upload .eml files for analysis (or drop them on the window)",
    ".eml hochladen": "Upload .eml", ".eml-Dateien hier ablegen zur Analyse": "Drop .eml files here for analysis",
    "Alle Posteingänge": "All inboxes", "Alle Nachrichten": "All messages", "Auf Server gelöscht": "Deleted on server",
    "Hochgeladen": "Uploaded", "Gespeicherte Suchen": "Saved searches", "Gespeicherte Suche löschen": "Delete saved search",
    "Tags": "Tags", "nur lesend": "read-only",
    "Noch keine Konten synchronisiert. Status siehe": "No accounts synchronised yet. See",
    "Ziehen zum Ändern der Breite, Doppelklick setzt zurück": "Drag to resize, double-click to reset",
    "Diese Suche in der Seitenleiste speichern": "Save this search in the sidebar", "Suche speichern": "Save search",
    "Header, Authentifizierung und Route der zwei Mails nebeneinander": "Headers, authentication and route of both messages side by side",
    "Vergleichen": "Compare", "Archivieren": "Archive", "Spam": "Junk", "Papierkorb": "Trash",
    "Verschieben …": "Move …", "Gelesen": "Read", "Ungelesen": "Unread", "Markieren": "Flag",
    "Auswahl aufheben": "Clear selection", "auswählen": "select", "(kein Absender)": "(no sender)",
    "(kein Betreff)": "(no subject)", "gelöscht": "deleted", "markiert": "flagged", "Anhang": "Attachment",
    "Auffälligkeiten: kritisch (Links/Anhänge/Absender)": "Indicators: critical (links/attachments/sender)",
    "Keine Nachrichten.": "No messages.", "← Neuere": "← Newer", "Ältere →": "Older →",
    "Keine Nachricht ausgewählt": "No message selected", "Verschieben nach …": "Move to …",
    "Ordner filtern": "Filter folders", "Abbrechen": "Cancel",
    "Name des neuen Ordners": "Name of the new folder",
    "Der Ordner wird auf dem IMAP-Server angelegt und ist danach auch in Apple Mail, im Webmail und auf dem Handy sichtbar.":
        "The folder is created on the IMAP server and then also shows up in Apple Mail, webmail and on your phone.",
    "Vorhandenen Ordner wählen …": "Choose existing folder …",
    "(nicht gesetzt – ./backup)": "(not set – ./backup)", "Angefordert:": "Requested:",
    "Archive": "Archives", "Backup prüfen": "Verify backup", "Fehler – siehe unten": "Errors – see below",
    "Geprüftes Archiv": "Archive checked", "Gesamt": "Total", "Jetzt sichern": "Back up now",
    "Letzte Prüfung": "Last verification", "Letzter Lauf": "Last run", "Mails verglichen": "Messages compared",
    "Nächster Lauf:": "Next run:",
    "Pro Konto ein zufälliges Archiv komplett testen und einige Mails entschlüsseln und mit den Originalen vergleichen":
        "Per account, fully test one random archive and decrypt a few messages to compare them with the originals",
    "Stichprobe entschlüsselt und mit den Originalen verglichen": "Sample decrypted and compared with the originals",
    "Zielordner auf dem Mac": "Target folder on the Mac", "Zuletzt geschrieben": "Last written",
    "der Backup-Dienst startet innerhalb von 10 Sekunden. Seite neu laden für das Ergebnis.":
        "the backup service starts within 10 seconds. Reload the page for the result.",
    "geschrieben": "written", "liegt in iCloud Drive": "is in iCloud Drive",
    "liegt nicht in iCloud Drive": "is not in iCloud Drive", "läuft gerade …": "running …",
    "noch keiner seit dem Update": "none since the update", "noch nie geprüft": "never verified",
    "unverändert": "unchanged",
    "Der Backup-Dienst meldet sich nicht. Läuft der Container? (COMPOSE_PROFILES=backup in .env, dann docker compose up -d)":
        "The backup service does not report. Is the container running? (COMPOSE_PROFILES=backup in .env, then docker compose up -d)",
    "Das letzte erfolgreiche Backup ist älter als einen Tag.": "The last successful backup is older than one day.",
    "Die letzte Backup-Prüfung hat Fehler gefunden (Details unten).": "The last backup verification found errors (details below).",
    "MA_BACKUP_DIR enthält einen Backslash. Docker legt dann einen Ordner mit Backslash im Namen an statt den gemeinten. Pfad in .env in Anführungszeichen und ohne \\ schreiben.":
        "MA_BACKUP_DIR contains a backslash. Docker then creates a folder with a backslash in its name instead of the intended one. Write the path in .env in quotes and without \\.",
    "Mails in dieser Unterhaltung": "Messages in this conversation",
    "Nach Unterhaltung gruppieren – ein/aus": "Group by conversation – on/off",
    "Unterhaltungen": "Conversations", "Unterhaltung": "Conversation",
    "Mails nach Unterhaltung gruppieren": "Group messages by conversation",
    "Zurück": "Back", "Postfächer": "Mailboxes",
    "Sortieren:": "Sort:", "Relevanz": "Relevance",
    "Suchen in": "Search in", "Suchen in:": "Search in:", "Überall": "Everywhere",
    "{n} Nachrichten ausgewählt": "{n} messages selected",
    # ------------------------------------------------------------- message pane
    "An:": "To:", "Received ·": "Received ·", "DKIM-Signatur(en)": "DKIM signature(s)",
    "⚠ auffällig": "⚠ suspicious", "Hinweise": "Hints", "Auf dem Server gelöscht am": "Deleted on the server on",
    "– nur noch im Archiv.": "– only kept in the archive.", ".eml laden": "Download .eml",
    "Archivieren (e)": "Archive (e)", "Als Spam markieren (!)": "Mark as junk (!)",
    "In den Papierkorb (Entf)": "Move to trash (Del)", "Verschieben (v)": "Move (v)",
    "Gelesen/ungelesen (u)": "Read/unread (u)", "Markieren (s)": "Flag (s)", "★ Markiert": "★ Flagged",
    "☆ Markieren": "☆ Flag", "In config.yaml: mode: read_write": "In config.yaml: mode: read_write",
    "Konto nur lesend": "Account is read-only", "Tag entfernen": "Remove tag", "+ Tag": "+ Tag",
    "externe Inhalte blockiert (Tracking-Schutz).": "remote resources blocked (tracking protection).",
    "Externe Inhalte laden": "Load remote content", "Wichtige Header": "Key headers", "Alle Header": "All headers",
    "(Originalreihenfolge, oben = zuletzt hinzugefügt)": "(original order, top = added last)",
    "· cid:": "· cid:", "laden": "download", "Gekürzt auf 2 MB –": "Truncated to 2 MB –",
    "vollständig anzeigen": "show all", "Ereignisse": "Events", "(noch in:": "(still in:",
    "Keine Ereignisse.": "No events.", "Fundorte": "Locations", "Konto / Ordner": "Account / folder",
    "UID · Flags · zuerst gesehen · Status": "UID · flags · first seen · status", "entfernt": "removed",
    "fehlt seit": "missing since", "vorhanden": "present", "SHA-256": "SHA-256",
    # tabs
    "Nachricht": "Message", "Auffälligkeiten": "Indicators", "Authentifizierung": "Authentication",
    "Route": "Route", "Header": "Headers", "Struktur": "Structure", "Rohdaten": "Raw", "Verlauf": "History",
    # events
    "Entdeckt": "Discovered", "In Ordner aufgetaucht": "Appeared in folder", "Verschoben": "Moved",
    "Aus Ordner entfernt": "Removed from folder",
    "Wiederhergestellt": "Restored", "Ordner neu indiziert": "Folder re-indexed",
    # actions (toasts)
    "Archiviert": "Archived", "Als Spam markiert": "Marked as junk", "In den Papierkorb": "Moved to trash",
    "Rückgängig gemacht": "Undone", "Als gelesen markiert": "Marked as read",
    "Als ungelesen markiert": "Marked as unread", "Markiert": "Flagged", "Markierung entfernt": "Unflagged",
    # ------------------------------------------------------------- indicators tab
    "kritisch": "critical", "Hinweis": "hint", "Info": "info", "unauffällig": "clean", "Absender": "Sender",
    "Formular": "Form", "Link": "Link", "Bereich": "Area", "Befund": "Finding", "Details": "Details",
    "Anhänge": "Attachments", "Name": "Name", "Typ": "Type", "Größe": "Size", "Befunde": "Findings",
    "Link-Ziele": "Link targets", "Links)": "links)", "Alle Links anzeigen": "Show all links",
    "Angezeigter Text": "Displayed text", "Ziel": "Target", "(Text-Teil)": "(text part)",
    "Links werden nur angezeigt, nicht aufgerufen.": "Links are only shown, never opened.",
    "Analyse steht noch aus (läuft im Hintergrund).": "Analysis pending (running in the background).",
    "Modul „indicators“ ist nicht aktiviert (analysis.modules in config.yaml).":
        "Module “indicators” is not enabled (analysis.modules in config.yaml).",
    # finding titles (stored in German by the analysis module)
    "Gefährliches Link-Schema": "Dangerous link scheme",
    "Link auf eine IP-Adresse statt Domain": "Link to an IP address instead of a domain",
    "Link mit „user@“-Teil (verschleiert das echte Ziel)": "Link with “user@” part (hides the real target)",
    "Internationalisierte Domain (Punycode)": "Internationalised domain (punycode)",
    "URL-Kürzer verschleiert das Ziel": "URL shortener hides the target",
    "Formular sendet unverschlüsselt (http)": "Form submits unencrypted (http)",
    "Angezeigter Link ≠ echtes Ziel": "Displayed link ≠ real target",
    "Unsichtbare Richtungszeichen im Dateinamen": "Invisible direction characters in file name",
    "Doppelte Endung": "Double extension",
    "Viele Leerzeichen im Dateinamen (versteckt die Endung)": "Many spaces in file name (hides the extension)",
    "Dateiendung passt nicht zum Content-Type": "File extension does not match the content type",
    "Windows-Programm mit harmloser Endung": "Windows program with a harmless extension",
    "Archiv nicht lesbar": "Archive not readable",
    "Passwortgeschütztes Archiv (Virenscanner sehen nichts)": "Password-protected archive (virus scanners see nothing)",
    "Archiv enthält ausführbare Dateien": "Archive contains executables",
    "Archiv enthält riskante Dateien": "Archive contains risky files",
    "Anzeigename enthält eine andere E-Mail-Adresse": "Display name contains a different e-mail address",
    "Anzeigename nennt eine fremde Domain": "Display name names a foreign domain",
    "Absender-Domain in Punycode": "Sender domain in punycode",
    "Reply-To führt zu anderer Domain": "Reply-To leads to another domain",
    "Reply-To führt zu anderer Domain (Freemail)": "Reply-To leads to another domain (freemail)",
    "Mehrere From-Header": "Several From headers", "Formular in der Mail": "Form in the message",
    "Formular in der Mail mit Passwortfeld": "Form in the message with password field",
    "HTML-Anhang (HTML-Smuggling, gefälschte Login-Seiten)": "HTML attachment (HTML smuggling, fake login pages)",
    "HTML-Anhang": "HTML attachment", "SVG kann Skripte/Links enthalten": "SVG can contain scripts/links",
    "Office-Datei mit Makros": "Office file with macros", "Office-Vorlage mit Makros": "Office template with macros",
    "Excel-Add-in mit Makros": "Excel add-in with macros", "Excel-Binärdatei (Makros möglich)": "Excel binary (macros possible)",
    "Kompilierte Hilfe (kann Code ausführen)": "Compiled help (can run code)", "Internet-Verknüpfung": "Internet shortcut",
    "Archiv": "Archive",
    "Hinweis(e)": "hint(s)", "keine Auffälligkeiten": "no findings", "Links": "links",
    # ------------------------------------------------------------- auth tab
    "Jetzt neu prüfen": "Re-check now", "Geprüft": "Checked", "Vergleich": "Comparison", "Methode": "Method",
    "Provider": "Provider", ", nicht in Trust-Boundary": ", not in trust boundary",
    "Eigene Prüfung (jetzt)": "Own check (now)", "nicht aktiviert": "not enabled", "abweichend": "different",
    "DKIM": "DKIM", "Nachträglich geprüft: Mail ist": "Checked afterwards: message is",
    "Tage alt. Rotierte oder entfernte Keys führen zu „fail“, obwohl die Signatur beim Empfang gültig gewesen sein kann.":
        "days old. Rotated or removed keys cause “fail” although the signature may have been valid on receipt.",
    "Grund": "Reason",
    "Body-Hash stimmt nicht – der Inhalt wurde nach dem Signieren verändert (z. B. Footer, Link-Umschreibung, Mailingliste).":
        "Body hash mismatch – the content was changed after signing (e.g. footer, link rewriting, mailing list).",
    "Signierte Header": "Signed headers", "From ist nicht signiert!": "From is not signed!",
    "Übersigniert": "Over-signed", "(schützt gegen nachträglich hinzugefügte Header)": "(protects against headers added later)",
    "Vorhanden, nicht signiert": "Present, not signed",
    "– Body länger als signiert, Inhalt kann angehängt werden": "– body longer than signed, content can be appended",
    "Key": "Key", "Bit": "bit", "widerrufen (p= leer)": "revoked (empty p=)", "abgerufen": "fetched",
    "DNS-Record": "DNS record", "Keine DKIM-Signatur.": "No DKIM signature.", "SPF": "SPF", "Ergebnis": "Result",
    "(Cache)": "(cache)", "Verbindende IP": "Connecting IP", "via": "via", "rDNS": "rDNS", "kein PTR": "no PTR",
    "· FCrDNS": "· FCrDNS", "bestätigt": "confirmed", "nicht bestätigt": "not confirmed", "MAIL FROM": "MAIL FROM",
    "HELO": "HELO", "Geprüfte Domain": "Checked domain", "SPF-Record": "SPF record", "kein v=spf1": "no v=spf1",
    "Ausgewertet mit dem heutigen DNS. Trust-Boundary:": "Evaluated with today's DNS. Trust boundary:",
    "keine (Heuristik)": "none (heuristic)", "DMARC": "DMARC", "From-Domain": "From domain",
    "(Org-Domain": "(org domain", "Record": "Record", "_dmarc.": "_dmarc.", "Policy": "Policy", "sp=": "sp=",
    "pct=": "pct=", "→ angewendet:": "→ applied:", "Alignment": "Alignment", "adkim=": "adkim=", "aspf=": "aspf=",
    "DKIM aligned": "DKIM aligned", "nein": "no", "(signiert:": "(signed:", "SPF aligned": "SPF aligned", "ja": "yes",
    ", SPF": ", SPF", "nicht pass": "not pass", "rua": "rua", "BIMI": "BIMI", "._bimi.": "._bimi.",
    "Logo (l=)": "Logo (l=)", "(nicht geladen – externer Inhalt)": "(not loaded – remote content)",
    "Zertifikat (a=)": "Certificate (a=)", "DMARC-Voraussetzung": "DMARC prerequisite", "erfüllt": "met",
    "nicht erfüllt": "not met", "BIMI-Selector": "BIMI-Selector", "BIMI-Location": "BIMI-Location",
    "(vom Provider gesetzt)": "(set by the provider)", "ARC": "ARC", "Kette": "Chain", "cv=": "cv=",
    "Authentication-Results": "Authentication-Results",
    "(oben = zuletzt hinzugefügt; nur vom eigenen Provider vertrauenswürdig)":
        "(top = added last; only trustworthy from your own provider)",
    "Keine.": "None.", "Received-SPF:": "Received-SPF:", "DNS-Abfragen (": "DNS lookups (",
    "Noch keine Analyse vorhanden.": "No analysis yet.",
    # ------------------------------------------------------------- route tab
    "Zeit": "Time", "Von": "From", "An": "To", "Protokoll / TLS": "Protocol / TLS", "(intern)": "(internal)",
    "Absender laut Trust-Boundary": "Sender according to trust boundary",
    "Einlieferung beim Provider": "Entry at the provider", "in Trust-Boundary": "in trust boundary",
    "Rohe Received-Header": "Raw Received headers", "Analyse steht noch aus.": "Analysis pending.",
    "Keine Received-Header.": "No Received headers.",
    # ------------------------------------------------------------- compare
    "Betreff": "Subject", "Datum": "Date", "öffnen": "open", "A eigene / Provider": "A own / provider",
    "B eigene / Provider": "B own / provider", "DKIM-Signaturen": "DKIM signatures", "keine": "none",
    "gleich ·": "equal ·", "abweichend ·": "different ·", "nur in einer Mail": "only in one message",
    "nur Unterschiede": "differences only", "Header-Reihenfolge": "Header order", "identisch": "identical",
    "unterschiedlich": "different", "– typischer Fingerabdruck des Versandsystems": "– typical fingerprint of the sending system",
    "TLS": "TLS", "keine Received-Header": "no Received headers", "MIME-Teile": "MIME parts",
    # ------------------------------------------------------------- stats
    "DMARC pass": "DMARC pass", "DMARC fail": "DMARC fail", "kein DMARC": "no DMARC",
    "Fehler (temp/perm)": "error (temp/perm)", "nicht analysiert": "not analysed",
    "Statistik nach Absender-Domain": "Statistics by sender domain", "Zeitraum": "Period", "7 Tage": "7 days",
    "30 Tage": "30 days", "90 Tage": "90 days", "1 Jahr": "1 year", "alles": "all", "Konto": "Account",
    "alle": "all", "Gruppierung": "Grouping", "Org-Domain": "Org domain", "exakte Domain": "exact domain",
    "mind.": "min.", "Mails": "messages", "Sortierung": "Sort by", "Anzahl": "Count", "ohne DMARC": "without DMARC",
    "Anwenden": "Apply", "Absender-Domains": "Sender domains", "DMARC-Ergebnisse pro Monat": "DMARC results per month",
    "Gestapelte Balken: DMARC-Ergebnisse pro Monat": "Stacked bars: DMARC results per month",
    "Als Tabelle": "As table", "Monat": "Month", "Domains": "Domains", "mit mindestens": "with at least",
    "Mails)": "messages)", "Domain": "Domain", "pass": "pass", "fail": "fail", "DKIM pass": "DKIM pass",
    "SPF pass": "SPF pass", "Fremde DKIM-Signer": "Third-party DKIM signers", "zuletzt": "last seen",
    "Subdomain(s)": "subdomain(s)", "Keine Daten im gewählten Zeitraum.": "No data in the selected period.",
    "Ergebnisse der eigenen Prüfung (nicht der Provider-Header). „Fremde DKIM-Signer“: signierende Domains, die nicht zur From-Domain gehören – typisch für Versanddienstleister ohne eigenes Alignment. Hochgeladene .eml-Dateien sind nicht enthalten.":
        "Results of the own check (not the provider headers). “Third-party DKIM signers”: signing domains that do not belong to the From domain – typical for sending services without own alignment. Uploaded .eml files are not included.",
    # ------------------------------------------------------------- settings
    "Gespeichert.": "Saved.", "Nicht gespeichert:": "Not saved:", "Darstellung": "Appearance",
    "Sprache": "Language", "Layout": "Layout", "3 Spalten (wie Apple Mail)": "3 columns (like Apple Mail)",
    "Liste oben, Vorschau unten": "List on top, preview below", "Theme": "Theme", "wie System": "like system",
    "hell": "light", "dunkel": "dark", "Dichte": "Density", "normal": "normal", "kompakt": "compact",
    "Mails pro Seite": "Messages per page", "DKIM/SPF/DMARC-Badges in der Liste": "DKIM/SPF/DMARC badges in the list",
    "Externe Inhalte (Tracking-Pixel) standardmäßig blockieren": "Block remote content (tracking pixels) by default",
    "Sichtbare Tabs": "Visible tabs", "Speichern": "Save",
    "Auf Werte aus config.yaml zurücksetzen": "Reset to the values from config.yaml", "Konten": "Accounts",
    "Schreibzugriff, Sonderordner und „beim Öffnen als gelesen markieren“ werden pro Konto in":
        "Write access, special folders and “mark as read on open” are set per account in",
    "config/config.yaml": "config/config.yaml", "festgelegt.": ".", "Modus": "Mode",
    "Beim Öffnen gelesen": "Read on open", "Sonderordner (überschrieben)": "Special folders (overridden)",
    "lesen + schreiben": "read + write", "nur lesen": "read-only", "automatisch": "automatic",
    "Tastaturkürzel und Bedienung:": "Keyboard shortcuts and usage:",
    # ------------------------------------------------------------- status
    "Keine Anmeldung aktiv (MA_AUTH_PASSWORD ist nicht gesetzt). Die App nur lokal oder hinter einem geschützten Proxy betreiben.":
        "No login active (MA_AUTH_PASSWORD is not set). Only run the app locally or behind a protected proxy.",
    "Nachrichten im Archiv gesamt:": "Messages in the archive:", "· Analyse ausstehend:": "· analysis pending:",
    "(Analyse deaktiviert)": "(analysis disabled)", "· Version": "· version", "Server": "Server", "Ordner": "Folders",
    "Nachrichten": "Messages", "Letzter Sync": "Last sync", "Fehler": "Error", "· deaktiviert": "· disabled",
    "noch nie": "never", "Erneuter Versuch angefordert …": "Retry requested …", "Erneut versuchen": "Retry",
    "Nicht mehr konfigurierte Konten": "Accounts no longer configured",
    "Diese Konten stehen nicht mehr in config.yaml und werden nicht mehr synchronisiert. Ihre Mails bleiben im Archiv (Suche, „Alle Nachrichten“, Backup-Bestand).":
        "These accounts are no longer in config.yaml and are not synchronised any more. Their messages stay in the archive (search, “All messages”, backup).",
    "Nachrichten im Archiv": "Messages in the archive", "Backup": "Backup",
    "Backup ist deaktiviert (backup.enabled in config.yaml).": "Backup is disabled (backup.enabled in config.yaml).",
    "Geschrieben": "Written", "Noch kein Backup gelaufen.": "No backup has run yet.",
    "Letzte Synchronisationen": "Recent synchronisations", "Start": "Start", "Ende": "End", "Änderungen": "Changes",
    "Noch keine Läufe.": "No runs yet.",
}


# texts that carry a variable part after a fixed German prefix
EN_PREFIX: dict[str, str] = {
    "Letzter Backup-Lauf fehlgeschlagen: ": "Last backup run failed: ",
    "Ausführbarer Dateityp ": "Executable file type ",
}


def t(text: str, lang: str = "de", **kwargs) -> str:
    out = text
    if lang == "en":
        out = EN.get(text)
        if out is None:
            out = next((en + text[len(de):] for de, en in EN_PREFIX.items() if text.startswith(de)), text)
    return out.format(**kwargs) if kwargs else out
