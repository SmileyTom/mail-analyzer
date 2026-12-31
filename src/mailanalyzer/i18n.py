"""UI translations. German is the source language: the German text is the key.

``t(text, lang)`` returns the English text for ``lang == "en"`` and falls back
to the German original for unknown keys, so a missing entry never breaks
the UI. Placeholders use ``str.format`` names: ``t("{n} ausgewählt", "en", n=3)``.
"""

from __future__ import annotations

import re

LANGUAGES = {"de": "Deutsch", "en": "English"}

EN: dict[str, str] = {
    # ------------------------------------------------------------- navigation
    "mail-analyzer": "mail-analyzer", "Mail": "Mail", "Statistik": "Statistics", "Status": "Status",
    "Hilfe": "Help", "Einstellungen": "Settings", "Hilfe und Tastaturkürzel (?)": "Help and keyboard shortcuts (?)",
    "– mail-analyzer": "– mail-analyzer", "Statistik – mail-analyzer": "Statistics – mail-analyzer",
    "Einstellungen – mail-analyzer": "Settings – mail-analyzer", "Status – mail-analyzer": "Status – mail-analyzer",
    "Vergleich – mail-analyzer": "Compare – mail-analyzer", "Hilfe – mail-analyzer": "Help – mail-analyzer",
    # ------------------------------------------------------------- mail list
    ".eml-Dateien zur Analyse hochladen (oder auf das Fenster ziehen)": "Upload .eml files for analysis (or drop them on the window)",
    ".eml hochladen": "Upload .eml", ".eml-Dateien hier ablegen zur Analyse": "Drop .eml files here for analysis",
    "Alle Posteingänge": "All inboxes", "Alle Nachrichten": "All messages", "Auf Server gelöscht": "Deleted on server",
    "Diese Mail ist sehr groß – gespeichert sind nur die Kopfzeilen. Vollständig liegt sie auf dem Mailserver; DKIM und Inhalt konnten nicht geprüft werden.":
        "This message is very large – only its headers are stored. The full message is on the mail server; DKIM and content could not be checked.",
    "Hochgeladen": "Uploaded", "Gespeicherte Suchen": "Saved searches", "Gespeicherte Suche löschen": "Delete saved search",
    "Tags": "Tags", "nur lesend": "read-only",
    "Noch keine Postfächer synchronisiert. Status siehe": "No mailboxes synchronised yet. See",
    "klicken zum Auf-/Zuklappen": "click to fold or unfold",
    "Ziehen zum Ändern der Breite, Doppelklick setzt zurück": "Drag to resize, double-click to reset",
    "Diese Suche in der Seitenleiste speichern": "Save this search in the sidebar", "Suche speichern": "Save search",
    "Header, Authentifizierung und Route der zwei Mails nebeneinander": "Headers, authentication and route of both messages side by side",
    "Vergleichen": "Compare", "Archivieren": "Archive", "Spam": "Junk", "Papierkorb": "Trash",
    "Verschieben …": "Move …", "Gelesen": "Read", "Ungelesen": "Unread", "Markieren": "Flag", "Markierung entfernen": "Remove flag",
    "Als ungelesen markieren": "Mark as unread", "Als gelesen markieren": "Mark as read", "Als Spam markieren": "Mark as junk",
    "Aktionen": "Actions", "Weitere Aktionen": "More actions", "Antworten": "Reply", "Allen antworten": "Reply all",
    "Weiterleiten": "Forward", "Liegt in:": "In:",
    "Hochgeladene Mail – liegt in keinem Postfach": "Uploaded message – it is not in any mailbox",
    "Seitenleiste": "Sidebar",
    "Klicken zum Auf-/Zuklappen": "Click to fold or unfold", "Tag suchen …": "Find tag …",
    "Tags filtern": "Filter tags", "Tags sortieren": "Sort tags", "Meistbenutzte zuerst": "Most used first",
    "Nach Name sortieren": "Sort by name", "Häufigkeit": "Most used", "A–Z": "A–Z",
    "Keine Mail in dieser Ansicht trägt diesen Tag": "No message in this view has this tag",
    "Keine Tags in dieser Ansicht.": "No tags in this view.",
    "Tags nur für die aktuelle Ansicht zeigen": "Show only the tags of the current view",
    "Die Seitenleiste zeigt dann die Tags des geöffneten Ordners mit ihrer Anzahl dort; ein Klick filtert ihn. Unter „Alle Nachrichten“ stehen alle Tags. Ausgeschaltet: immer alle Tags, ein Klick zeigt alle Mails damit.":
        "The sidebar then shows the tags of the open folder with their number there; a click filters it. “All messages” lists every tag. Off: always every tag, a click shows all messages with it.",
    "Keine Mail trägt diesen Tag": "No message has this tag", "Alle {n} anzeigen": "Show all {n}",
    "Tag-Filter": "Tag filter", "Schließen": "Close", "Diese Ansicht nach Tags filtern": "Filter this view by tags",
    "Ohne Tag": "Without a tag", "gelöschter Tag": "deleted tag", "Aus dem Filter nehmen": "Remove from the filter",
    "Treffer:": "Match:", "eins davon": "any of them", "Mails in dieser Ansicht": "Messages in this view",
    "Mails mit mindestens einem dieser Tags": "Messages with at least one of these tags",
    "Nur Mails, die alle diese Tags tragen": "Only messages that carry all of these tags",
    "In dieser Ansicht nach „{tag}“ filtern": "Filter this view by “{tag}”",
    "Aktuelle Ansicht nach „{tag}“ filtern": "Filter the current view by “{tag}”",
    "Keine Mail passt hier zum Tag-Filter.": "No message here matches the tag filter.",
    "Überall suchen": "Search everywhere", "Filter zurücksetzen": "Reset filter",
    "Tag-Filter beim Ordnerwechsel": "Tag filter when changing folders",
    "Ob der Filter „Tags“ über der Liste weiter gilt, wenn du einen anderen Ordner oder eine andere Ansicht öffnest.":
        "Whether the “Tags” filter above the list stays active when you open another folder or view.",
    "aufheben": "clear it", "beibehalten": "keep it",
    "Trotzdem herunterladen": "Download anyway", "Tag …": "Tag …", "Tags vergeben": "Add tags", "Tags vergeben oder entfernen (t)": "Add or remove tags (t)",
    "Tags dieser Mail": "Tags of this message", "Tags für {n} Mails": "Tags for {n} messages",
    "Tag suchen oder neu anlegen …": "Find or create a tag …", "Neuer Tag:": "New tag:",
    "{n} von {total}": "{n} of {total}", "Fertig": "Done",
    "Weniger anzeigen": "Show fewer", "Kein Tag passt.": "No tag matches.",
    "Was links über deinen Postfächern steht. Ausgeblendete Ansichten bleiben über die Suche und Links erreichbar; deine Postfächer klappst du mit einem Klick auf ihren Namen ein.":
        "What is listed on the left above your mailboxes. Hidden views can still be reached through search and links; fold your mailboxes with a click on their name.",
    "Dazu gehören der Knopf „Mail hochladen“ und das Ablegen von Dateien auf dem Fenster.":
        "This includes the “Upload message” button and dropping files on the window.",
    "Farbe": "Colour", "keine Farbe": "no colour", "eigene Farbe": "own colour", "Farben": "Colours",
    '/Pfad/zum/mail-analyzer-Ordner': '/path/to/mail-analyzer-folder',
    'Achtung: Was die KI abfragt, geht an den Anbieter des KI-Programms (bei Cloud-Modellen ins Internet). Mit einem lokalen Modell bleibt alles auf deinem Rechner. Mail-Inhalte werden der KI immer als fremde, nicht vertrauenswürdige Daten übergeben.': 'Note: whatever the AI requests goes to the provider of the AI program (to the internet with cloud models). With a local model everything stays on your computer. Mail content is always handed to the AI as untrusted third-party data.',
    'Adresse und Schlüssel:': 'address and key:',
    'Beginnt mit': 'Starts with',
    'Beispiel-Fragen: „Welche Mails der letzten Woche gaben sich als meine Bank aus?“, „Welche meiner Absender haben keine DMARC-Regel?“, „Fasse die Phishing-Lage des letzten Quartals zusammen.“': 'Example questions: “Which messages last week pretended to be my bank?”, “Which of my senders have no DMARC policy?”, “Summarise the phishing situation of the last quarter.”',
    'Claude Code:': 'Claude Code:',
    'Einrichtung im KI-Programm': 'Setting up the AI program',
    'KI & MCP': 'AI & MCP',
    'MCP-Zugriff erlauben': 'Allow MCP access',
    'Neuer Schlüssel – nur jetzt sichtbar, bitte gleich kopieren:': 'New key – visible only now, please copy it:',
    'Noch kein Schlüssel. Für die Anbindung über HTTP braucht jedes KI-Programm einen eigenen Schlüssel.': 'No key yet. For the HTTP connection every AI program needs its own key.',
    'Noch keine Abfragen.': 'No requests yet.',
    'Nur Metadaten und Prüfergebnisse (Absender, Betreff, Datum, Ampel, DKIM/SPF/DMARC, Auffälligkeiten)': 'Only metadata and check results (sender, subject, date, traffic light, DKIM/SPF/DMARC, findings)',
    'Parameter': 'Parameters',
    'Programm': 'Program',
    'Protokoll': 'Log',
    'Protokoll leeren': 'Clear log',
    'Protokoll leeren?': 'Clear the log?',
    'Schlüssel': 'key',
    'Schlüssel erstellen': 'Create key',
    'Schlüssel widerrufen? Programme, die ihn nutzen, verlieren sofort den Zugriff.': 'Revoke the key? Programs using it lose access immediately.',
    'Vollständige Mails inklusive Header und Quelltext (.eml)': 'Complete messages including headers and source (.eml)',
    'Was ein KI-Programm sehen darf:': 'What an AI program may see:',
    'Werkzeug': 'Tool',
    'Widerrufen': 'Revoke',
    'Zugangsschlüssel': 'Access keys',
    'Zusätzlich alle Header': 'Also all headers',
    'Zusätzlich der Text der Mails': 'Also the message text',
    'ohne Schlüssel, für Programme, die einen lokalen Befehl starten (z. B. Claude Desktop):': 'without a key, for programs that start a local command (e.g. Claude Desktop):',
    'z. B. Claude Desktop': 'e.g. Claude Desktop',
    'Über Docker (stdio)': 'Via Docker (stdio)',
    'Über HTTP': 'Via HTTP',
    'Über das Model Context Protocol (MCP) kann ein KI-Programm wie Claude Desktop, Claude Code oder ein anderes MCP-fähiges Programm deine Mails durchsuchen und auswerten – nur lesend: Es kann nichts senden, verschieben, löschen oder einstellen.': 'Through the Model Context Protocol (MCP) an AI program such as Claude Desktop, Claude Code or another MCP client can search and analyse your mail – read-only: it cannot send, move, delete or change settings.',
    'Geprüft am': 'Checked on',
    'geprüft am': 'checked on',
    'Logo in der App': 'Logo in the app',
    'Logos erscheinen nur bei bestätigten, unauffälligen Mails. Die App lädt sie selbst, einmal pro Absender-Domain – der Absender erfährt nicht, ob du eine Mail öffnest. Jedes Logo wird von Skripten und externen Verweisen bereinigt.': 'Logos only appear on confirmed, unremarkable messages. The app fetches them itself, once per sender domain – the sender cannot tell whether you open a message. Every logo is stripped of scripts and external references.',
    'Markenlogo': 'Brand logo',
    'Markenlogo (BIMI)': 'Brand logo (BIMI)',
    'Markenlogos (BIMI)': 'Brand logos (BIMI)',
    'Markenlogos auch in der Mail-Liste': 'Brand logos in the message list too',
    'aus dem geprüften Markenzertifikat von': 'from the verified mark certificate of',
    'bei dieser Mail nicht angezeigt (nur bei bestätigten, unauffälligen Mails bzw. je nach Einstellung)': 'not shown for this message (only for confirmed, unremarkable messages, depending on the setting)',
    'geprüftes Markenzertifikat': 'verified mark certificate',
    'geprüftes Markenzertifikat von': 'verified mark certificate of',
    'gültig bis': 'valid until',
    'ohne Zertifikat': 'without certificate',
    'ohne Zertifikat (l=)': 'without certificate (l=)',
    'Nur mit geprüftem Markenzertifikat (empfohlen)': 'Only with a verified mark certificate (recommended)',
    'Auch ohne Zertifikat bei strenger DMARC-Regel': 'Also without certificate if DMARC is strict',
    'Aus': 'Off',
    'kein BIMI-Record': 'no BIMI record',
    'kein Markenzertifikat': 'no mark certificate',
    'DMARC-Policy nicht streng genug für BIMI': 'DMARC policy not strict enough for BIMI',
    'kein Logo': 'no logo',
    'API-Schlüssel': 'API key',
    'Abfragen im Archiv': 'archive lookups',
    'Adresse (Basis-URL)': 'Address (base URL)',
    'Aktivieren': 'Activate',
    'Anbieter löschen? Der gespeicherte Schlüssel wird entfernt.': 'Delete the provider? The stored key is removed.',
    'Andere (OpenAI-kompatibel)': 'Other (OpenAI-compatible)',
    'Anthropic (Claude)': 'Anthropic (Claude)',
    'Antwortet mit': 'Answers with',
    'Assistent in der App': 'Assistant in the app',
    'Bitte eine Frage eingeben': 'Please enter a question',
    'Der Schlüssel wird verschlüsselt gespeichert. Bei Cloud-Anbietern gehen die abgefragten Daten an den Anbieter; ein lokales Modell (z. B. Ollama) behält alles auf deinem Rechner.': 'The key is stored encrypted. With cloud providers the requested data goes to the provider; a local model (e.g. Ollama) keeps everything on your computer.',
    'Die KI hat diese Anfrage abgelehnt.': 'The AI declined this request.',
    'Die KI sucht … das kann eine Weile dauern.': 'The AI is searching … this can take a while.',
    'Frage an deine Mails': 'Ask your mail',
    'Fragen': 'Ask',
    'Genannte Mails': 'Messages mentioned',
    'Google Gemini': 'Google Gemini',
    'Jetzt einrichten': 'Set up now',
    'KI-Anbieter hinzufügen': 'Add AI provider',
    'KI-Antworten können falsch sein – die Ampel und die Prüfergebnisse der App bleiben maßgeblich.': "AI answers can be wrong – the app's traffic light and check results remain authoritative.",
    'Lokal: Ollama / LM Studio': 'Local: Ollama / LM Studio',
    'MCP-Zugriff für externe KI-Programme': 'MCP access for external AI programs',
    'Mistral': 'Mistral',
    'Modell': 'Model',
    'Noch kein KI-Anbieter eingerichtet.': 'No AI provider set up yet.',
    'OpenAI': 'OpenAI',
    'Unter': 'Under',
    'Was der Assistent sehen darf': 'What the assistant may see',
    'Zu viele Schritte – bitte die Frage enger stellen.': 'Too many steps – please ask a narrower question.',
    'aktiv': 'active',
    'beantwortet eine KI deine Fragen mit denselben nur lesenden Werkzeugen. Sie fragt nur, wenn du eine Frage stellst – nie im Hintergrund.': 'an AI answers your questions with the same read-only tools. It only sends requests when you ask a question – never in the background.',
    'bei lokalen Modellen meist leer': 'usually empty for local models',
    'darf sehen': 'may see',
    'darf sehen:': 'may see:',
    'die abgefragten Daten gehen an diesen Anbieter': 'the requested data goes to this provider',
    'gespeicherten Schlüssel entfernen': 'remove stored key',
    'nur Metadaten und Prüfergebnisse': 'only metadata and check results',
    'optional': 'optional',
    'vollständige Mails mit Quelltext': 'complete messages with source',
    'z. B. Welche Mails der letzten Woche gaben sich als meine Bank aus?': 'e.g. Which messages last week pretended to be my bank?',
    'zusätzlich alle Header': 'plus all headers',
    'zusätzlich der Mailtext': 'plus the message text',
    'ändern': 'change',
    'API-Schlüssel ungültig': 'Invalid API key',
    'Zu viele Anfragen – bitte kurz warten': 'Too many requests – please wait a moment',
    'KI-Anbieter nicht erreichbar': 'AI provider not reachable',
    'Adresse des Servers fehlt': 'Server address missing',
    'Zeitüberschreitung': 'Timeout',
    '0 = ohne Grenze': '0 = no limit',
    'Anfragen': 'requests',
    'Antwort vorschlagen: kurz': 'Suggest reply: short',
    'Die KI hat keine verwertbare Einschätzung geliefert.': 'The AI returned no usable assessment.',
    'Die KI prüft Sprache und Inhalt zusätzlich zu den Regeln der App. Die Ampel bleibt maßgeblich – die KI kann sie höchstens vorsichtiger machen.': "The AI checks language and content in addition to the app's rules. The traffic light stays authoritative – the AI can only make it more cautious.",
    'Die KI prüft …': 'The AI is checking …',
    'Die KI-Zweitmeinung rät zur Vorsicht.': 'The AI second opinion advises caution.',
    'E-Mail-Adressen unkenntlich machen (anna.berg@… wird zu p1@…; die Domain bleibt für die Prüfung erhalten)': 'Pseudonymise e-mail addresses (anna.berg@… becomes p1@…; the domain stays for the checks)',
    'Eine zusätzliche Einschätzung durch die KI – kann sich irren. Details im Kasten darunter.': 'An additional assessment by the AI – it can be wrong. Details in the box below.',
    'Einschätzung der KI': 'AI assessment',
    'Einschätzung der KI – kann sich irren': 'AI assessment – can be wrong',
    'Höchstens': 'At most',
    'KI-Anfragen pro Tag': 'AI requests per day',
    'KI-Hilfe': 'AI help',
    'KI-Zweitmeinung einholen': 'Get AI second opinion',
    'KI:': 'AI:',
    'Kein eigener Text zum Bearbeiten.': 'No own text to work on.',
    'Keine Mail, auf die geantwortet wird.': 'No message being replied to.',
    'Kürzen': 'Shorten',
    'Rechtschreibung': 'Spelling',
    'Tokens': 'tokens',
    'Verbrauch:': 'Usage:',
    'Verwerfen': 'Discard',
    'Vorschlag der KI – erst prüfen, dann übernehmen:': 'AI suggestion – check it first, then use it:',
    'freundlich': 'friendly',
    'förmlich': 'formal',
    'heute:': 'today:',
    'neu einholen': 'ask again',
    'verdächtig': 'suspicious',
    'Übernehmen': 'Use',
    '→ Deutsch': '→ German',
    '→ Englisch': '→ English',
    'Vorsicht': 'Caution',
    "Darf ein KI-Programm etwas ändern?": "May an AI program change anything?",
    "Tags an Mails setzen und entfernen erlauben (nur in der App – auf dem Mailserver ändert sich nichts; jede Änderung steht im Protokoll)":
        "Allow adding and removing tags on messages (in the app only – nothing changes on the mail server; every change is logged)",
    "Posteingang": "Inbox", "Gesendet": "Sent", "Mails von": "Messages from",
    "Externe Inhalte von bestätigten Adressbuchkontakten immer laden": "Always load external content from confirmed contacts",
    "Absender ins Adressbuch übernehmen – die App merkt sich, wie seine Mails bestätigt sind": "Add the sender to the address book – the app remembers how its mail is authenticated",
    "Absender passt nicht zum Kontakt": "Sender does not match the contact",
    "Absender steht in deinem Adressbuch: {name}.": "Sender is in your address book: {name}.",
    "Adressbuch": "Address book",
    "Adressbuch öffnen": "Open address book",
    "Adressbuch – mail-analyzer": "Address book – mail-analyzer",
    "Adresse": "Address",
    "Adressen": "Addresses",
    "Alle als vCard exportieren": "Export all as vCard",
    "Aus dem Adressbuch wählen": "Choose from the address book",
    "Automatisch lernen": "Learn automatically",
    "Bezeichnung": "Label",
    "Bitte mindestens eine gültige E-Mail-Adresse angeben": "Please enter at least one valid e-mail address",
    "DMARC muss bestehen": "DMARC must pass",
    "DMARC bestanden": "DMARC passed", "signiert von": "signed by",
    "Datei zu groß (höchstens 5 MB)": "File too large (5 MB at most)",
    "E-Mail-Adresse": "Email address",
    "Erwartet: {expected}. Der Absender ist trotzdem bestätigt (DMARC bestanden) – oft ein neuer Versanddienst, selten ein Angriff.": "Expected: {expected}. The sender is still confirmed (DMARC passed) – usually a new mailing service, rarely an attack.",
    "Erwartet: {expected}. Diese Mail: DMARC {dmarc}.": "Expected: {expected}. This message: DMARC {dmarc}.",
    "Erwartete Bestätigung": "Expected authentication",
    "Für vCard-Dateien, wie Adressbuch-Programme sie exportieren. Vorhandene Adressen werden beim Import übersprungen.": "For vCard files as address book programs export them. Addresses already present are skipped.",
    "Gelernt:": "Learned:",
    "Gibt sich als dein Kontakt {name} aus, ist aber anders bestätigt als sonst.": "Claims to be your contact {name}, but is authenticated differently than usual.",
    "Hinzufügen": "Add",
    "Import und Export": "Import and export",
    "Importieren": "Import",
    "Ins Adressbuch": "Add to contacts",
    # previews of attachments
    "Vorschau": "Preview", "Vorschau schließen": "Close preview", "Vorschau wird geladen …": "Loading preview …",
    "Vorige Seite": "Previous page", "Nächste Seite": "Next page", "PDF-Vorschau": "PDF preview", "Seite {n} von {total}": "Page {n} of {total}",
    "Vorschau nicht möglich. Du kannst den Anhang herunterladen.": "No preview possible. You can download the attachment.",
    "Das PDF braucht zu lange. Du kannst es herunterladen.": "The PDF takes too long. You can download it.",
    "Das PDF ist mit einem Passwort geschützt. Bitte herunterladen und dort öffnen.": "The PDF is protected by a password. Please download it and open it there.",
    "Das PDF lässt sich nicht anzeigen. Du kannst es herunterladen.": "The PDF cannot be shown. You can download it.",
    "Bei dieser Mail zeigt die App keine Vorschau": "The app shows no preview for this message",
    "Bei diesem Anhang zeigt die App keine Vorschau": "The app shows no preview for this attachment",
    "Diesen Anhang kann die App nicht anzeigen": "The app cannot show this attachment",
    "Anhänge von bestätigten Adressbuchkontakten gleich anzeigen": "Show attachments from confirmed contacts right away",
    "Bilder und die erste Seite von PDF-Dateien. Bei allen anderen Mails genügt ein Klick auf „Vorschau“. Der Absender erfährt davon nichts: Der Anhang liegt schon in der App.":
        "Pictures and the first page of PDF files. For all other messages, one click on “Preview” is enough. The sender learns nothing about it: the attachment is already in the app.",
    # newsletters
    "Newsletter": "Newsletters", "Newsletter – mail-analyzer": "Newsletters – mail-analyzer", "Übersicht": "Overview",
    "Newsletter oder Verteiler.": "Newsletter or mailing list.", "Abmelden …": "Unsubscribe …", "Erneut abmelden …": "Unsubscribe again …",
    "Newsletter von unbekanntem Absender: lieber als Spam markieren statt abmelden. Eine Abmeldung kann bestätigen, dass deine Adresse benutzt wird.":
        "Newsletter from an unknown sender: better mark it as spam than unsubscribe. Unsubscribing can confirm that your address is in use.",
    "Abmelden bietet die App nur an, wenn der Absender bestätigt und die Ampel grün ist.":
        "The app offers to unsubscribe only if the sender is confirmed and the traffic light is green.",
    "Diese Mail nennt keinen Weg zum Abmelden, den die App anbieten kann.": "This message names no way to unsubscribe that the app can offer.",
    "Diese Mail liegt im Spam-Ordner. Dort bietet die App kein Abmelden an.": "This message is in the junk folder. The app does not offer to unsubscribe there.",
    "Abmelden geht nur bei Mails, die in einem deiner Postfächer liegen.": "You can unsubscribe only from messages that are in one of your mailboxes.",
    "Die Abmelde-Adresse ist ungültig.": "The unsubscribe address is not valid.",
    "Die Abmelde-Adresse ist nicht öffentlich erreichbar.": "The unsubscribe address is not publicly reachable.",
    "Der Server für die Abmeldung antwortet nicht.": "The server for unsubscribing does not answer.",
    "Der Server hat die Abmeldung nicht angenommen.": "The server did not accept the request to unsubscribe.",
    "Dieser Weg zum Abmelden steht hier nicht zur Verfügung": "This way to unsubscribe is not available here",
    "Abmeldung vorbereitet, aber noch nicht gesendet:": "Request to unsubscribe prepared but not sent yet:",
    "Die Abmeldung wird gerade per Mail gesendet.": "The request to unsubscribe is being sent by email.",
    "Abmeldeseite geöffnet am {date}.": "Unsubscribe page opened on {date}.", "Es kommt weiter Post.": "Messages keep coming.",
    "Abmeldung angefragt am {date}.": "Asked to unsubscribe on {date}.",
    "Es kommt weiter Post – du kannst sie als Spam markieren.": "Messages keep coming – you can mark them as spam.",
    "Newsletter und Verteiler in deinen Postfächern. Ein Klick auf den Absender zeigt seine Mails. Mails im Spam-Ordner und im Papierkorb zählen nicht mit.":
        "Newsletters and mailing lists in your mailboxes. A click on the sender shows its messages. Messages in the junk folder and the trash do not count.",
    # address book: contact page and merging
    "@{domain} mit aufnehmen": "Also take in @{domain}",
    "Adresse hinzufügen": "Add address",
    "Adresse suchen": "Find address",
    "Aus den ausgewählten Kontakten wird einer. Adressen, Notizen und Tags bleiben erhalten, und keine Adresse bekommt Tags, die sie vorher nicht hatte. Du kannst es danach rückgängig machen.": "The selected contacts become one. Addresses, notes and tags are kept, and no address gets tags it did not have before. You can undo it afterwards.",
    "Ausgewählte aufnehmen": "Add selected",
    "Bestätigung und mehr": "Authentication and more",
    "Bisher abweichend: {n}": "Different so far: {n}",
    "Bitte höchstens 200 Kontakte auf einmal auswählen": "Please select no more than 200 contacts at once",
    "Bitte mindestens zwei Kontakte auswählen": "Please select at least two contacts",
    "Das ist der letzte Eintrag dieses Kontakts": "This is the last entry of this contact",
    "Das ist eine Domain. Ganze Domains trägst du weiter unten ein.": "This is a domain. Enter whole domains further down.",
    "Das ist keine gültige E-Mail-Adresse": "This is not a valid email address",
    "Das lässt sich nicht mehr rückgängig machen, weil danach etwas geändert wurde": "This can no longer be undone, because something was changed afterwards",
    "Den Eintrag gibt es nicht mehr. Bitte die Seite neu laden.": "This entry no longer exists. Please reload the page.",
    "Der Name darf nicht leer sein": "The name must not be empty",
    "Die Kontakte sind zusammengefasst.": "The contacts are merged.",
    "Die Notizen sind zusammen zu lang": "The notes are too long together",
    "Die bisherigen Namen stehen danach als Bezeichnung bei den Adressen.": "The former names become the labels of the addresses.",
    "Diese Adresse steht schon bei einem anderen Kontakt": "This address already belongs to another contact",
    "Diese Adresse steht schon hier": "This address is already here",
    "Diese Domain steht schon bei einem anderen Kontakt": "This domain already belongs to another contact",
    "Diese Domain steht schon hier": "This domain is already here",
    "Diese Domains kommen bei mehreren Kontakten vor. Wähle eine aus, um sie zu einem Eintrag zu machen.": "These domains occur in several contacts. Choose one to make a single entry of them.",
    "Domains mit mehreren Kontakten: {n}": "Domains with several contacts: {n}",
    "Freemail": "Free mail",
    "Ganze Domains": "Whole domains",
    "Kontakte mit @{domain}": "Contacts at @{domain}",
    "Kontakte zusammenfassen": "Merge contacts",
    "Kontakte zusammenfassen …": "Merge contacts …",
    "Kontakte: {n}": "Contacts: {n}",
    "Mails anzeigen": "Show messages",
    "Mails: {n}": "Messages: {n}",
    "Mehr als 20 Tags sind hier nicht möglich": "No more than 20 tags are possible here",
    "Mehr als 50 Domains sind an einem Kontakt nicht möglich": "No more than 50 domains are possible per contact",
    "Name danach": "Name afterwards",
    "Neu lernen": "Learn again",
    "Neue Adressen": "New addresses",
    "Schreibt eine Firma von vielen Adressen, nimmst du hier ihre ganze Domain auf.": "If a company writes from many addresses, add its whole domain here.",
    "Tags übernehmen": "Use shared tags",
    "Unterdomains": "Subdomains",
    "Weitere Kontakte mit @{domain}: {n}": "More contacts at @{domain}: {n}",
    "Zu einem Buchstaben springen": "Jump to a letter",
    "Zu keiner Domain gibt es mehrere Kontakte.": "No domain has more than one contact.",
    "Zuletzt anders bestätigt als sonst": "Last message authenticated differently than usual",
    "Zuletzt anders signiert als sonst": "Last message signed differently than usual",
    "Zuletzt bestätigt wie gewohnt": "Last message authenticated as usual",
    "Zuletzt zusammengefasst: {name}": "Last merged: {name}",
    "Zusammenfassen": "Merge",
    "Zusammenfassen …": "Merge …",
    "automatisch aufnehmen": "add automatically",
    "einschließen": "include",
    "vom Kontakt und der Domain": "from the contact and the domain",
    "{domain} ist ein Freemail-Anbieter: Die Adressen gehören meist verschiedenen Leuten, die nichts miteinander zu tun haben. Wähle nur Kontakte aus, die wirklich zusammengehören.": "{domain} is a free mail provider: the addresses mostly belong to different people who have nothing to do with each other. Select only contacts that really belong together.",
    "Knopf::Suchen": "Search", "Alle anzeigen": "Show all", "Weitere anzeigen": "Show more",
    "Die meisten Mails zuerst": "Most messages first", "Die neueste Mail zuerst": "Latest message first",
    "Mails dieses Newsletters zeigen": "Show the messages of this newsletter",
    "Letzte Mail": "Latest message", "Gezeigt sind {n} von {total}.": "Showing {n} of {total}.",
    "Keine Newsletter gefunden. Neue Mails ordnet die App im Hintergrund zu; das dauert nach einem Update etwas.":
        "No newsletters found. The app sorts new messages in the background; after an update this takes a while.",
    "Abmeldung": "Unsubscribe", "Abmeldung senden": "Send request",
    "Newsletter abmelden:": "Unsubscribe from newsletter:", "Abmeldung angefragt": "Asked to unsubscribe",
    "Die App bereitet eine Mail an {address} vor. Gesendet wird sie erst, wenn du auf „Senden“ klickst.":
        "The app prepares a message to {address}. It is sent only when you click “Send”.",
    "Die App sendet deine Abmeldung an {host}. Der Absender hat diese Adresse in der Mail angegeben.":
        "The app sends your request to unsubscribe to {host}. The sender named this address in the message.",
    "Ganze Domain": "Whole domain", "Domain von": "Domain of", "Sichten": "Review", "neu": "new", "Aufnehmen": "Add",
    "Absender und seine ganze Domain ins Adressbuch übernehmen": "Add the sender and their whole domain to the address book",
    "Ganze Domain aufnehmen:": "Add the whole domain:",
    "Hier kann sich jeder eine Adresse holen. Tags sagen dann nur, woher eine Mail kommt, nicht, dass du den Absender kennst. Neue Adressen kommen nicht von selbst ins Adressbuch.":
        "Anybody can get an address here. Tags then only say where a message comes from, not that you know the sender. New addresses do not join the address book by themselves.",
    "Neue Adressen von dort kommen von selbst ins Adressbuch, wenn ihre Mail bestätigt ist. Das kannst du beim Kontakt abschalten.":
        "New addresses from there join the address book by themselves when their message is confirmed. You can switch this off in the contact.",
    "Neue Adresse von {contact}, automatisch ins Adressbuch aufgenommen.": "New address of {contact}, added to the address book automatically.",
    "Vom Kontakt oder von der Domain übernommen": "Taken over from the contact or the domain",
    "Tag hinzufügen": "Add tag", "Tag für {address}": "Tag for {address}",
    "Tags an vorhandene Mails vergeben: {n}": "Existing messages that got the tags: {n}",
    "Rückgängig gemacht": "Undone",
    "Neue Mails bekommen die Tags von selbst. Vorhandene, bestätigte Mails, denen Tags fehlen: {n}":
        "New messages get the tags by themselves. Existing confirmed messages that lack tags: {n}",
    "Auch dort vergeben": "Add them there too",
    "Neue Mails dieses Kontakts bekommen sie automatisch, wenn sie wie gewohnt bestätigt sind. Eine gefälschte Mail bekommt sie nicht.":
        "New messages from this contact get them automatically if they are authenticated as usual. A forged message does not.",
    "Automatisch aufgenommen, noch nicht gesichtet": "Added automatically, not reviewed yet",
    "Tags von Kontakt und Domain übernehmen": "Take over the tags of contact and domain",
    "Tags werden erst vergeben, wenn die App gelernt hat, wie Mails von hier bestätigt sind.":
        "Tags are added once the app has learned how messages from here are authenticated.",
    "Ohne erwartete Bestätigung werden keine Tags vergeben.": "Without an expected authentication no tags are added.",
    "Domains": "Domains", "Domain hinzufügen": "Add domain", "ganze Domain": "whole domain",
    "Bestätigte Mails von allen Adressen einer Domain bekommen die Tags des Kontakts und der Domain. Eine Adresse, die bei einem anderen Kontakt steht, gehört nur zu diesem.":
        "Confirmed messages from every address of a domain get the tags of the contact and the domain. An address listed with another contact belongs to that one only.",
    "Sieht {domain} zum Verwechseln ähnlich, von dort hast du früher Mails bekommen. Bitte genau prüfen.":
        "Easily mistaken for {domain}, from which you received messages earlier. Please check closely.",
    "Bei {domain} kann sich jeder eine Adresse holen. Der Tag sagt hier nur, woher eine Mail kommt, nicht, dass du den Absender kennst.":
        "Anybody can get an address at {domain}. The tag only says where a message comes from, not that you know the sender.",
    "{n} Adressen sind automatisch dazugekommen, das ist die Grenze. Weitere nimmt die App nicht mehr auf; die Tags der Domain gelten weiter.":
        "{n} addresses joined automatically, which is the limit. The app adds no more; the tags of the domain still apply.",
    "Automatisch dazugekommen: {n}": "Joined automatically: {n}",
    "mit Unterdomains": "with subdomains", "neue Adressen automatisch ins Adressbuch": "add new addresses automatically",
    "Weitere Adressen aus vorhandenen Mails: {n}": "More addresses from existing messages: {n}",
    "Ausgewählte kommen beim Speichern ins Adressbuch.": "The selected ones join the address book when you save.",
    "Entfernt, wird nicht wieder aufgenommen: {n}": "Removed, not added again: {n}",
    "wieder zulassen": "allow again",
    "Neue Adressen kommen dann von selbst ins Adressbuch, wenn ihre Mail bestätigt ist. Du siehst sie dort als „neu“ und kannst es danach abschalten. Bei Freemail-Domains ist es von Anfang an aus.":
        "New addresses then join the address book by themselves when their message is confirmed. They are marked “new” there, and you can switch this off afterwards. For free mail domains it is off from the start.",
    "Neue Adressen sichten": "Review new addresses", "Alle auswählen": "Select all", "Behalten": "Keep",
    "Diese Adressen gehören zu einer Domain in deinem Adressbuch und kamen mit einer bestätigten Mail dazu. Sie stehen schon unter „Kontakte“ und bekommen Tags. Externe Inhalte, direkte Links und Benachrichtigungen für Kontakte gelten erst, wenn du sie hier gesichtet hast.":
        "These addresses belong to a domain in your address book and joined with a confirmed message. They already appear under “Contacts” and get tags. External content, direct links and notifications for contacts apply only once you have reviewed them here.",
    "Taggen und behalten": "Tag and keep", "Name des Kontakts": "Name of the contact", "Diesem Kontakt zuordnen": "Assign to this contact",
    "Entfernte Adressen nimmt die App nicht wieder auf. Beim Kontakt kannst du sie wieder zulassen. Gibt es den genannten Kontakt noch nicht, wird er angelegt.":
        "The app does not add removed addresses again. You can allow them again in the contact. If the named contact does not exist yet, it is created.",
    "Nichts zu sichten.": "Nothing to review.", "Automatisch dazugekommene neue Adressen: {n}": "New addresses that joined automatically: {n}",
    "Nach Tag filtern": "Filter by tag", "E-Mail-Adresse oder Domain": "Email address or domain",
    "und {n} weitere Adressen": "and {n} more addresses",
    "Im Adressbuch tragen ihn: {names}.": "In the address book it is used by: {names}.",
    "Bitte zuerst Adressen auswählen": "Please select addresses first",
    "Bitte den Namen des Kontakts angeben": "Please enter the name of the contact",
    "Bitte mindestens eine gültige E-Mail-Adresse oder Domain angeben": "Please enter at least one valid email address or domain",
    "Das ist keine gültige Domain": "This is not a valid domain", "Ungültige Angabe": "Invalid value",
    "Das ist eine öffentliche Endung, unter der sich jeder eine Domain holen kann": "This is a public suffix: anybody can register a domain below it",
    "Zu viele Domains an diesem Kontakt": "Too many domains for this contact",
    "Erster Kontakt: In der App liegt keine frühere Mail von dieser Adresse.":
        "First contact: the app has no earlier message from this address.",
    "Neue Adresse. Von {domain} hast du aber schon bestätigte Mails bekommen.":
        "New address. You have received confirmed messages from {domain} before, though.",
    "Keine Erwartung": "No expectation",
    "Keine Kontakte gefunden.": "No contacts found.",
    "Keine Treffer.": "No matches.",
    "Keine vCard-Datei (.vcf)": "Not a vCard file (.vcf)",
    "Kontakt": "Contact",
    "Kontakt hinzufügen": "Add contact",
    "Kontakt löschen": "Delete contact",
    "Kontakt löschen? Die Mails bleiben erhalten.": "Delete the contact? The messages stay.",
    "Die Mails bleiben erhalten.": "The messages stay.",
    "Kontakt {name}: bestätigt wie gewohnt.": "Contact {name}: authenticated as usual.",
    "Kontakte": "Contacts",
    "Kontakte importiert": "contacts imported",
    "Kontakte liegen nur in der App. Für jede Adresse merkt sich die App, wie ihre Mails normalerweise bestätigt sind – eine Mail, die sich als Kontakt ausgibt, aber anders bestätigt ist, wird rot markiert.": "Contacts are kept in the app only. For each address the app remembers how its mail is normally authenticated – a message that claims to be a contact but is authenticated differently is marked red.",
    "Mail von deinem Kontakt {name}, aber anders signiert als sonst.": "Message from your contact {name}, but signed differently than usual.",
    "Mail von deinem Kontakt {name}, aber dein Provider hat den Absender bei der Zustellung nicht bestätigt.": "Message from your contact {name}, but your provider did not confirm the sender at delivery.",
    "Erwartet: {expected}. Die eigene Prüfung besteht, die deines Providers nicht – im Zweifel gilt der Absender als nicht bestätigt.": "Expected: {expected}. The own check passes, your provider's does not – when in doubt the sender counts as not confirmed.",
    "Name oder Adresse suchen": "Search name or address",
    "Noch keine Kontakte. Im Lesebereich einer Mail fügst du den Absender mit „+ Ins Adressbuch“ hinzu.": "No contacts yet. In the reading pane, add the sender with “+ Add to contacts”.",
    "Noch nichts gelernt": "Nothing learned yet",
    "Unbekannte Erwartung": "Unknown expectation",
    "(kein Empfänger)": "(no recipient)", "Cc": "Cc", "Im Editor öffnen": "Open in editor",
    "Entwurf löschen? Das lässt sich nicht rückgängig machen.": "Delete the draft? This cannot be undone.",
    "Hier stehen Mails, die gerade gesendet werden, gesendet wurden oder nicht gesendet werden konnten.":
        "Mails being sent, sent, or that could not be sent appear here.",
    "Kein Entwurf ausgewählt": "No draft selected", "Keine Mail ausgewählt": "No mail selected",
    "Mail ansehen": "View mail", "angekommen": "arrived", "Postfach-Einstellungen": "Mailbox settings",
    "Helligkeit": "Brightness", "Farbthema": "Colour theme",
    "Farben passend zum Logo und ein paar ruhige. Die Ampelfarben bleiben in jedem Thema gleich.":
        "Colours matching the logo and a few calm ones. The traffic-light colours stay the same in every theme.",
    "Standard": "Standard", "Regenbogen": "Rainbow", "Rot": "Red", "Orange": "Orange", "Gelb": "Yellow",
    "Grün": "Green", "Blau": "Blue", "Violett": "Violet", "Trans": "Trans", "Progress": "Progress",
    "Graphit": "Graphite", "Hoher Kontrast": "High contrast", "Blass": "Pale",
    "Weniger Farbe überall – schlichter und ruhiger. Die Ampel bleibt gut erkennbar.":
        "Less colour everywhere – plainer and calmer. The traffic light stays easy to see.",
    "Schriftgröße": "Font size", "groß": "large", "Erklärungen": "Explanations",
    "Erklärungen beim Überfahren – einfache Ansicht": "Explanations on hover – simple view",
    "Fachbegriffe wie DKIM oder SPF zeigen beim Überfahren (Handy: Antippen) eine kurze Erklärung mit Link in die Hilfe.":
        "Technical terms like DKIM or SPF show a short explanation with a link into the help when you hover over them (phone: tap).",
    "Erklärungen beim Überfahren – Experten-Ansicht": "Explanations on hover – expert view",
    "Hilfe-Markierungen anzeigen": "Show help markers",
    # help center
    "Erste Schritte": "Getting started", "Mails lesen": "Reading mail", "Aufräumen": "Tidying up",
    "Schreiben & Senden": "Writing & sending", "Suchen": "Searching", "Analyse verstehen": "Understanding the analysis",
    "E-Mail-Sicherheit einfach erklärt": "Email security made simple", "Einrichtung & Betrieb": "Setup & running",
    "Tastaturkürzel": "Keyboard shortcuts", "Themen": "Topics", "Auf dieser Seite": "On this page",
    "Ein Teil der Backup-Archive ({n}) liegt gerade nicht auf diesem Rechner, sondern nur im Cloud-Speicher. Gesichert wird trotzdem. Die Backup-Prüfung nimmt nur Archive, die auf diesem Rechner liegen.":
        "Some of the backup archives ({n}) are not on this computer right now, only in the cloud storage. Backups still run. The backup verification only takes archives that are on this computer.",
    "Mehr dazu in der Hilfe": "More in the help", "Verstanden": "Understood",
    "Vorherige": "Previous", "Nächste": "Next", "Weitere Seiten": "More pages",
    "Hilfe durchsuchen": "Search the help", "Erklärung in der Hilfe": "Explanation in the help",
    "Mehr in der Hilfe": "More in the help",
    "Hilfe durchsuchen – z. B. DKIM, archivieren, Passwort": "Search the help – e.g. DKIM, archive, password",
    "Nichts gefunden. Versuch es mit einem anderen Wort.": "Nothing found. Try another word.",
    "Hier findest du, wie die App funktioniert – und in einfachen Worten, was hinter Begriffen wie SPF, DKIM oder DMARC steckt. Tipp: Die Taste ? öffnet diese Hilfe von überall.":
        "How the app works – and, in plain words, what terms like SPF, DKIM or DMARC are about. Tip: the ? key opens this help from anywhere.",
    "Ohne Vorwissen verständlich: Wie E-Mail funktioniert, wie Fälschungen erkannt werden und woran du Betrug erkennst.":
        "No prior knowledge needed: how email works, how forgeries are detected and how to spot fraud.",
    "Erklärbare Begriffe sind dezent unterstrichen.": "Terms with an explanation are subtly underlined.",
    "Eigenes Thema": "Own theme",
    "Beschreibe Farben und Stimmung – die KI schlägt ein Thema vor. Zur KI geht nur deine Beschreibung; übernommen werden nur geprüfte Farbwerte mit ausreichendem Kontrast.":
        "Describe colours and mood – the AI suggests a theme. Only your description goes to the AI; only checked colour values with enough contrast are taken.",
    "z. B. ruhiges Meeresblau mit warmem Sand": "e.g. calm sea blue with warm sand",
    "Vorschlagen": "Suggest", "Thema übernehmen": "Use this theme", "Thema löschen?": "Delete the theme?",
    "Bitte beschreibe das Thema in ein paar Worten.": "Please describe the theme in a few words.",
    "Die KI hat kein brauchbares Thema geliefert – bitte anders beschreiben.":
        "The AI did not return a usable theme – please describe it differently.",
    "Höchstens fünf eigene Themen – bitte erst eines löschen.": "At most five own themes – please delete one first.",
    "Bei „Nur Passkey“ ohne Ausweichweg helfen diese Codes nicht – dafür unter Schutzstufe „Passwort + Einmalcode als Ausweichweg“ erlauben.":
        "With “Passkey only” and no fallback these codes do not help – allow “password + one-time code as a fallback” under protection level.",
    "Anzeigename und Rolle speichern? Eine geänderte Rolle gilt sofort.":
        "Save display name and role? A changed role applies at once.",
    "Benutzer deaktivieren? Seine Sitzungen enden sofort; Mails und Einstellungen bleiben.":
        "Disable this user? Their sessions end at once; mail and settings stay.",
    "Schutzstufe und Zeiten für alle Benutzer speichern?": "Save protection level and times for all users?",
    "Alle anderen Sitzungen abmelden? Andere Geräte müssen sich neu anmelden.":
        "Sign out all other sessions? Other devices have to sign in again.",
    "Erst die Konten speichern": "Save the mailboxes first",
    "Bitte zuerst den Schutz der App festlegen.": "Please choose how the app is protected first.",
    "Die bestehende Anmeldung wird unter Einstellungen → Sicherheit geändert.":
        "The existing sign-in is changed under Settings → Security.",
    "Mit mehreren Benutzern braucht die App Passwort und zweiten Faktor.":
        "With several users the app needs a password and a second factor.",
    "Für diesen Benutzer ist schon ein Passwort festgelegt.": "A password is already set for this user.",
    "Einladung ungültig oder abgelaufen": "Invitation invalid or expired",
    "Diesen Tag gibt es schon": "This tag already exists",
    "Tag-Name fehlt": "Tag name missing",
    "Adresse nur mit ASCII-Zeichen (Umlaut-Domains in Punycode: xn--…)": "Address with ASCII characters only (international domains in punycode: xn--…)",
    "Ungültiger Ordner": "Invalid folder",
    "Anhang wirklich herunterladen? Hier ist Vorsicht geboten: Nur öffnen, wenn du ihn erwartet hast.": "Really download this attachment? Be careful: only open it if you expected it.",
    "Vorsicht – nur öffnen, wenn erwartet": "caution – only open if expected",
    "Zu viele Adressen in der Datei (höchstens 10 000, 100 pro Kontakt)": "Too many addresses in the file (at most 10,000, 100 per contact)",
    "Ordnername fehlt": "Folder name missing",
    "Tag unbekannt": "Unknown tag",
    "Name und Suche erforderlich": "Name and search required",
    "Mail unbekannt": "Unknown mail",
    "Entwurf nicht gefunden": "Draft not found",
    "unbekannte Aktion": "unknown action",
    "Ungültige Eingabe": "Invalid input",
    "Die Originaldaten dieser Mail fehlen im Datenordner – zu sehen sind nur die gespeicherten Angaben.":
        "The original of this mail is missing from the data folder – only the stored details are shown.",
    "Die Originaldaten dieser Mail fehlen im Datenordner.": "The original of this mail is missing from the data folder.",
    "Noch nie gesichert – Fehler siehe Status": "Never backed up – see the last run for the error",
    "leer – nichts zu sichern": "empty – nothing to back up",
    "Gespeicherte Passwörter lassen sich nicht entschlüsseln ({names}) – der Schlüssel passt nicht mehr. Wurde die Datenbank ohne ihren secret.key wiederhergestellt? Die Datei secret.key aus dem Backup in den Datenordner legen (oder MA_SECRET_KEY setzen) und die App neu starten.": "Stored passwords cannot be decrypted ({names}) – the key no longer fits. Was the database restored without its secret.key? Put secret.key from the backup into the data folder (or set MA_SECRET_KEY) and restart the app.",
    "gespeichert, aber nicht lesbar – secret.key aus dem Backup wiederherstellen": "stored but unreadable – restore secret.key from the backup",
    "Noch keine Archive vorhanden": "No archives yet",
    "Kein Archiv im Zielordner gefunden": "No archive found in the target folder",
    "Nicht geprüft – die Archive liegen gerade nicht auf diesem Rechner, sondern nur im Cloud-Speicher":
        "Not verified – the archives are currently not on this computer but only in the cloud storage",
    "Teilweise geprüft – bei {n} Postfächern liegen die Archive nur im Cloud-Speicher":
        "Partly verified – for {n} mailboxes the archives are only in the cloud storage",
    "Zu viele Kontakte in der Datei (höchstens 10 000)": "Too many contacts in the file (at most 10,000)",
    "Kontakt unbekannt": "Unknown contact",
    "Ungültige Adresse": "Invalid address",
    "Adresse muss mit http:// oder https:// beginnen": "The address must start with http:// or https://",
    "ungültige Anfrage": "invalid request",
    "ungültige Auswahl": "invalid selection",
    "ungültiges Ziel": "invalid target",
    "Notiz": "Note",
    "Posteingänge": "Inboxes",
    "Wird bei der nächsten bestätigten Mail gelernt": "Learned from the next confirmed message",
    "anders bestätigt als sonst": "authenticated differently than usual",
    "anders signiert als sonst": "signed differently than usual",
    "auch archivierte": "archived too",
    "aus dieser Mail": "from this message",
    "bestätigt wie gewohnt": "authenticated as usual",
    "entfernen": "remove",
    "gelernt am": "learned on",
    "privat, Arbeit …": "home, work …",
    "vCard-Datei (.vcf) importieren": "Import vCard file (.vcf)",
    "weitere Adresse": "another address",
    "zuletzt abweichend": "differed last time",
    "„Automatisch lernen“: Die App merkt sich, wie Mails dieser Adresse normalerweise bestätigt sind (DMARC, DKIM-Signatur). Weicht eine neue Mail davon ab, wird sie rot markiert.": "“Learn automatically”: the app remembers how mail from this address is normally authenticated (DMARC, DKIM signature). A new message that differs is marked red.",
    "Automatisch": "Automatic", "Farbe ändern": "Change colour", "Löschen": "Delete", "Tag-Farbe": "Tag colour",
    "Noch keine Tags. Tags vergibst du im Lesebereich einer Mail.": "No tags yet. Add tags in the reading pane of a message.",
    "Tag löschen? Er wird von allen Mails entfernt.": "Delete the tag? It is removed from all messages.",
    "Farben automatisch verteilen": "Assign colours automatically", "Alle Postfächer ohne Farbe": "No colour for any mailbox",
    "Jedes Postfach kann einen farbigen Strich in der Mail-Liste bekommen. Die Farbe wählst du auf der Karte des Postfachs unter Postfächer.": "Each mailbox can get a coloured stripe in the message list. Pick the colour on the mailbox card under Mailboxes.",
    "Auswahl aufheben": "Clear selection", "auswählen": "select", "(kein Absender)": "(no sender)",
    "(kein Betreff)": "(no subject)", "gelöscht": "deleted", "markiert": "flagged", "Anhang": "Attachment", "Aufbau": "Structure",
    "Auffälligkeiten: kritisch (Links/Anhänge/Absender)": "Indicators: critical (links/attachments/sender)",
    "Keine Nachrichten.": "No messages.", "← Neuere": "← Newer", "Ältere →": "Older →",
    "← Zurück": "← Back", "Weiter →": "Next →", "Meintest du": "Did you mean",
    "OR verbindet nur Suchwörter, keine Filter.": "OR only joins search words, not filters.",
    "Keine Nachricht ausgewählt": "No message selected", "Verschieben nach …": "Move to …",
    "Ordner filtern": "Filter folders", "Abbrechen": "Cancel",
    "Name des neuen Ordners": "Name of the new folder",
    "Der Ordner wird auf dem IMAP-Server angelegt und ist danach auch in deinem Mailprogramm, im Webmail und auf dem Handy sichtbar.":
        "The folder is created on the IMAP server and then also shows up in your mail program, webmail and on your phone.",
    "Vorhandenen Ordner wählen …": "Choose existing folder …",
    "(nicht gesetzt – ./backup)": "(not set – ./backup)", "Angefordert:": "Requested:",
    "Archive": "Archives", "Backup prüfen": "Verify backup", "Fehler – siehe unten": "Errors – see below",
    "Geprüftes Archiv": "Archive checked", "Gesamt": "Total", "Jetzt sichern": "Back up now",
    "Letzte Prüfung": "Last verification", "Letzter Lauf": "Last run", "Mails verglichen": "Messages compared",
    "Nächster Lauf:": "Next run:",
    "Pro Postfach ein zufälliges Archiv komplett testen und einige Mails entschlüsseln und mit den Originalen vergleichen":
        "Per mailbox, fully test one random archive and decrypt a few messages to compare them with the originals",
    "Stichprobe entschlüsselt und mit den Originalen verglichen": "Sample decrypted and compared with the originals",
    "Zielordner auf dem Rechner": "Target folder on the computer", "Zuletzt geschrieben": "Last written",
    "der Backup-Dienst startet innerhalb von 10 Sekunden. Seite neu laden für das Ergebnis.":
        "the backup service starts within 10 seconds. Reload the page for the result.",
    "geschrieben": "written", "liegt in einem Cloud-Ordner": "is in a cloud folder",
    "kein Cloud-Ordner erkannt": "no cloud folder detected", "läuft gerade …": "running …",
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
    "Suchen in": "Search in", "Überall": "Everywhere",
    "{n} Nachrichten ausgewählt": "{n} messages selected",
    # ------------------------------------------------------------- message pane
    "An:": "To:", "Received ·": "Received ·", "DKIM-Signatur(en)": "DKIM signature(s)",
    "⚠ auffällig": "⚠ suspicious", "Hinweise": "Hints", "Auf dem Server gelöscht am": "Deleted on the server on",
    "– nur noch im Archiv.": "– only kept in the archive.", ".eml laden": "Download .eml",
    "Archivieren (e)": "Archive (e)", "Als Spam markieren (!)": "Mark as junk (!)",
    "In den Papierkorb (Entf)": "Move to trash (Del)", "Verschieben (v)": "Move (v)",
    "Gelesen/ungelesen (u)": "Read/unread (u)", "Markieren (s)": "Flag (s)", "★ Markiert": "★ Flagged",
    "☆ Markieren": "☆ Flag", "In config.yaml: mode: read_write": "In config.yaml: mode: read_write",
    "Postfach nur lesend": "Mailbox is read-only", "Tag entfernen": "Remove tag", "+ Tag": "+ Tag",
    "externe Inhalte blockiert (Tracking-Schutz).": "remote resources blocked (tracking protection).",
    "Externe Inhalte laden": "Load remote content", "Wichtige Header": "Key headers", "Alle Header": "All headers",
    "(Originalreihenfolge, oben = zuletzt hinzugefügt)": "(original order, top = added last)",
    "· cid:": "· cid:", "laden": "download", "Gekürzt auf 2 MB –": "Truncated to 2 MB –",
    "vollständig anzeigen": "show all", "Ereignisse": "Events", "(noch in:": "(still in:",
    "Keine Ereignisse.": "No events.", "Fundorte": "Locations", "Postfach / Ordner": "Mailbox / folder",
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
    "Link ohne erkennbares Ziel": "Link without a recognisable target",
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
    "Mehrere From-Header": "Several From headers",
    "kein Absender": "no sender",
    "keine vollständige Absenderadresse (ohne Domain)": "no complete sender address (no domain)",
    "Absenderzeile nicht nach Standard aufgebaut": "sender line not built to the standard",
    "Absenderzeile enthält eine kodierte zweite Adresse": "sender line contains an encoded second address",
    "Keine vollständige Absenderadresse": "No complete sender address",
    "Domain mit Sonderzeichen": "Domain with special characters",
    "Ziel hinter dem Link-Schutz:": "Target behind the link protection:",
    "Der Link läuft über den Link-Schutz eines Mail-Gateways und führt dann zu {target}.":
        "The link goes through a mail gateway's link protection and then leads to {target}.",
    "Absender-Domain mit Sonderzeichen": "Sender domain with special characters",
    "Absenderzeile mehrdeutig": "Ambiguous sender line",
    "Nicht signierter Inhalt angehängt (DKIM l=)": "Unsigned content appended (DKIM l=)",
    "Kopfzeile doppelt – angezeigter Wert nicht sicher signiert": "Header twice – the shown value is not reliably signed",
    "Diese Seite wurde von einer anderen Website aus aufgerufen. Erst nach deiner Bestätigung wird etwas angelegt.": "This page was opened from another website. Nothing is created until you confirm.",
    "Neue Mail schreiben?": "Write a new message?", "Bisheriges Passwort": "Current password",
    "Übermäßig verschachtelte MIME-Struktur": "Excessively nested MIME structure",
    "Ungewöhnlich viele MIME-Teile": "Unusually many MIME parts", "Formular in der Mail": "Form in the message",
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
    "Logo (l=)": "Logo (l=)", "(nicht direkt vom Browser geladen)": "(not loaded by your browser)",
    "Zertifikat (a=)": "Certificate (a=)", "DMARC-Voraussetzung": "DMARC prerequisite", "erfüllt": "met",
    "nicht erfüllt": "not met", "BIMI-Selector": "BIMI-Selector", "BIMI-Location": "BIMI-Location",
    "(sollte vom Provider stammen – sonst vom Absender gesetzt und bedeutungslos)":
        "(should come from the provider – otherwise set by the sender and meaningless)", "ARC": "ARC", "Kette": "Chain", "cv=": "cv=",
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
    "30 Tage": "30 days", "90 Tage": "90 days", "1 Jahr": "1 year", "alles": "all", "Postfach": "Mailbox",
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
    "Sprache": "Language", "Layout": "Layout", "3 Spalten": "3 columns",
    "Liste oben, Vorschau unten": "List on top, preview below", "Theme": "Theme", "wie System": "like system",
    "hell": "light", "dunkel": "dark", "Dichte": "Density", "normal": "normal", "kompakt": "compact",
    "Mails pro Seite": "Messages per page", "DKIM/SPF/DMARC-Badges in der Liste": "DKIM/SPF/DMARC badges in the list",
    "Externe Inhalte (Tracking-Pixel) standardmäßig blockieren": "Block remote content (tracking pixels) by default",
    "Sichtbare Tabs": "Visible tabs", "Speichern": "Save",
    "Auf Werte aus config.yaml zurücksetzen": "Reset to the values from config.yaml",
    "Schreibzugriff, Sonderordner und „beim Öffnen als gelesen markieren“ werden pro Konto in":
        "Write access, special folders and “mark as read on open” are set per mailbox in",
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
    "Nicht mehr eingerichtete Postfächer": "Mailboxes no longer set up",
    "Diese Postfächer sind nicht mehr eingerichtet und werden nicht mehr synchronisiert. Ihre Mails bleiben im Archiv (Suche, „Alle Nachrichten“, Backup-Bestand), bis du das Postfach hier endgültig entfernst.":
        "These mailboxes are no longer set up and are no longer synchronised. Their messages stay in the archive (search, “All messages”, backups) until you remove the mailbox here for good.",
    "Postfach endgültig entfernen? Mails, die nur über dieses Postfach kamen, werden aus dem Archiv gelöscht. Das lässt sich nicht rückgängig machen.":
        "Remove the mailbox for good? Messages that came only through this mailbox are deleted from the archive. This cannot be undone.",
    "Backup-Archive ebenfalls löschen": "Delete the backup archives as well",
    "Backup-Archive bleiben liegen – der Backup-Dienst läuft nicht.": "Backup archives stay – the backup service is not running.",
    "Endgültig entfernen": "Remove for good",
    "Ohne Häkchen bleiben die Backup-Archive des Postfachs im Backup-Ordner liegen.":
        "Without the tick, the mailbox's backup archives stay in the backup folder.",
    "Nachrichten im Archiv": "Messages in the archive", "Backup": "Backup",
    "Backup ist deaktiviert (backup.enabled in config.yaml).": "Backup is disabled (backup.enabled in config.yaml).",
    "Geschrieben": "Written", "Noch kein Backup gelaufen.": "No backup has run yet.",
    "Letzte Synchronisationen": "Recent synchronisations", "Start": "Start", "Ende": "End", "Änderungen": "Changes",
    "Noch keine Läufe.": "No runs yet.",
    # ------------------------------------------------------- login / security
    "Abmelden": "Sign out", "Anmelden": "Sign in", "Erneut anmelden": "Sign in again",
    "Anmelden – mail-analyzer": "Sign in – mail-analyzer", "Weiter": "Continue", "oder": "or",
    "Bestätigt:": "Confirmed:", "Von vorn beginnen": "Start over", "Passwort": "Password",
    "Einmalcode": "One-time code", "Passkey": "Passkey", "Passkeys": "Passkeys",
    "Einmalcode aus der Authenticator-App": "One-time code from the authenticator app",
    "Mit Passkey anmelden": "Sign in with passkey",
    "Gerät nicht zur Hand? Wiederherstellungscode verwenden": "Device not at hand? Use a recovery code",
    "Wiederherstellungscode": "Recovery code", "Wiederherstellungscodes": "Recovery codes",
    "Wiederherstellungscodes – mail-analyzer": "Recovery codes – mail-analyzer",
    "Zum Senden ist eine erneute Anmeldung nötig.": "Sending requires signing in again.",
    "Für die Einstellungen ist eine erneute Anmeldung nötig.": "The settings require signing in again.",
    "Für die Sicherheitseinstellungen ist eine erneute Anmeldung nötig.": "The security settings require signing in again.",
    "Für Änderungen im Postfach ist eine erneute Anmeldung nötig.": "Changing the mailbox requires signing in again.",
    "Passwort falsch.": "Wrong password.", "Code ungültig.": "Invalid code.",
    "Passkey wurde nicht akzeptiert.": "The passkey was not accepted.", "Fehlgeschlagen.": "Failed.",
    "Zu viele fehlgeschlagene Anmeldungen – bitte später erneut versuchen.": "Too many failed sign-ins – please try again later.",
    "Gerade melden sich viele an – bitte gleich noch einmal versuchen.": "Many are signing in right now – please try again in a moment.",
    "Gerade ist viel los – bitte gleich noch einmal versuchen.": "It is busy right now – please try again in a moment.",
    "Das hat zu lange gedauert und wurde abgebrochen.": "That took too long and was stopped.",
    "Die Suche nimmt höchstens 20 Wörter – die weiteren zählen nicht.": "A search takes at most 20 words – the others do not count.",
    "Code ungültig – Uhrzeit des Geräts prüfen und erneut versuchen.": "Invalid code – check the device's clock and try again.",
    "Die Passwörter stimmen nicht überein.": "The passwords do not match.",
    "Bisheriges Passwort falsch.": "Current password is wrong.",
    "Passwort muss mindestens 12 Zeichen lang sein": "The password must be at least 12 characters long",
    "Diese Installation speichert in SQLite. Das ist für eine Person gedacht: Die zweite Schutzschicht in der Datenbank und die Zeitgrenze für lange Suchen gibt es nur mit PostgreSQL. Für mehrere Benutzer bitte PostgreSQL verwenden.":
        "This installation stores its data in SQLite. That is meant for one person: the second layer of protection in the database and the time limit for long searches only exist with PostgreSQL. For several users please use PostgreSQL.",
    "Sicherheit": "Security", "Sicherheit – mail-analyzer": "Security – mail-analyzer",
    "Sicherheit: Anmeldung, Passkeys, Einmalcodes …": "Security: sign-in, passkeys, one-time codes …",
    "1. Anmeldefaktoren einrichten": "1. Set up sign-in factors", "2. Schutzstufe und Zeiten": "2. Protection level and times",
    "Zuerst die Faktoren einrichten, die die gewünschte Schutzstufe braucht, dann unten die Schutzstufe wählen.":
        "First set up the factors the desired protection level needs, then choose the level below.",
    "Zurzeit ist kein Schutz aktiv – jeder, der die Adresse erreicht, kann die App benutzen (und Mails senden, falls freigeschaltet).":
        "No protection is active – anyone who can reach the address can use the app (and send mail, if enabled).",
    "Zurzeit gilt die Übergangs-Anmeldung über MA_AUTH_PASSWORD (Basic-Auth). Sobald hier eine Schutzstufe gespeichert ist, wird sie nicht mehr verwendet.":
        "The transitional login via MA_AUTH_PASSWORD (basic auth) is active. Once a protection level is saved here it is no longer used.",
    "eingerichtet": "set up", "Neues Passwort": "New password", "Wiederholen": "Repeat",
    "Passwort ändern": "Change password", "Passwort festlegen": "Set password",
    "Mindestens {n} Zeichen. Am besten aus dem Passwortmanager erzeugen.": "At least {n} characters. Best generated by your password manager.",
    "Einmalcode (TOTP)": "One-time code (TOTP)", "Name": "Name", "Eingerichtet": "Set up", "Zuletzt benutzt": "Last used",
    "Diesen Einmalcode-Zugang entfernen?": "Remove this one-time code access?", "Entfernen": "Remove",
    "Mit der Authenticator-App oder dem Passwortmanager scannen oder den Schlüssel eintippen:":
        "Scan with your authenticator app or password manager, or type the key:",
    "Angezeigter Code": "Code shown", "Bestätigen": "Confirm", "z. B. Handy": "e.g. phone",
    "Einmalcode einrichten": "Set up one-time code", "Hostname": "Host name", "Umbenennen": "Rename",
    "Diesen Passkey entfernen?": "Remove this passkey?", "z. B. Laptop": "e.g. laptop",
    "Passkey hinzufügen": "Add passkey",
    "Passkeys gelten nur für den Hostnamen, unter dem die App gerade aufgerufen wird, und brauchen HTTPS (oder localhost).":
        "Passkeys only work for the host name the app is opened under right now and need HTTPS (or localhost).",
    "Noch gültig:": "Still valid:",
    "Ein Code ersetzt einmalig den Einmalcode- oder Passkey-Schritt, falls das Gerät fehlt.":
        "A code replaces the one-time code or passkey step once, if the device is missing.",
    "Neue Codes erzeugen? Die bisherigen werden ungültig.": "Create new codes? The old ones stop working.",
    "Neue Codes erzeugen": "Create new codes", "Schutzstufe": "Protection level",
    "Kein Schutz": "No protection", "Nur Passwort": "Password only", "Passwort + Einmalcode": "Password + one-time code",
    "Passwort + Einmalcode + Passkey": "Password + one-time code + passkey",
    "Passwort + Passkey oder Einmalcode": "Password + passkey or one-time code",
    "Passwort + Passkey + Einmalcode": "Password + passkey + one-time code",
    "Passwort + Passkey": "Password + passkey", "Nur Passkey": "Passkey only",
    "Bei „Nur Passkey“: Passwort + Einmalcode als Ausweichweg erlauben": "With “Passkey only”: allow password + one-time code as a fallback",
    "Sitzung": "Session", "Abmelden nach Inaktivität (Stunden)": "Sign out after inactivity (hours)",
    "Spätestens abmelden nach (Tagen)": "Sign out after at most (days)",
    "Erneut anmelden, wenn die letzte Anmeldung älter ist als … Minuten (0 = nie)":
        "Sign in again when the last sign-in is older than … minutes (0 = never)",
    "beim Senden": "when sending", "bei Postfach-Aktionen (Verschieben, Papierkorb …)": "for mailbox actions (move, trash …)",
    "bei den Einstellungen": "for the settings", "bei den Sicherheitseinstellungen": "for the security settings",
    "Aktive Sitzungen": "Active sessions", "Gerät": "Device", "IP": "IP", "Angemeldet": "Signed in",
    "Zuletzt aktiv": "Last active", "diese Sitzung": "this session",
    "Alle anderen Sitzungen abmelden": "Sign out all other sessions", "Ausgesperrt? Auf dem Server:": "Locked out? On the server:",
    "Die Codes werden nur jetzt angezeigt. Im Passwortmanager speichern oder ausdrucken – jeder Code funktioniert genau einmal.":
        "The codes are shown only now. Save them in your password manager or print them – each code works exactly once.",
    "Fertig – zurück zur Sicherheit": "Done – back to security",
    "Keine Anmeldung aktiv. Die App nur lokal oder hinter einem geschützten Proxy betreiben – oder unter Einstellungen → Sicherheit einen Schutz einrichten.":
        "No login active. Only run the app locally or behind a protected proxy – or set up protection under Settings → Security.",
    "Anmeldung per MA_AUTH_PASSWORD (Basic-Auth, Übergangslösung). Empfohlen: Anmeldung mit Einmalcode oder Passkey unter Einstellungen → Sicherheit.":
        "Login via MA_AUTH_PASSWORD (basic auth, transitional). Recommended: login with one-time code or passkey under Settings → Security.",
    "Bitte erneut anmelden": "Please sign in again", "Anmeldung erforderlich": "Login required",
    "Vorgang abgelaufen – bitte erneut starten": "Expired – please start again",
    # --------------------------------------------------------- compose / send
    "Neue E-Mail": "New message", "✎ Neue E-Mail": "✎ New message", "Neue E-Mail (n)": "New message (n)",
    "↩ Antworten": "↩ Reply", "↩↩ Allen antworten": "↩↩ Reply all", "→ Weiterleiten": "→ Forward",
    "Antworten (r)": "Reply (r)", "Allen antworten (a)": "Reply all (a)", "Weiterleiten (f)": "Forward (f)",
    "Weitere": "More", "Weiterleiten mit Anhängen": "Forward with attachments", "Als Anhang weiterleiten": "Forward as attachment",
    "Original unverändert als .eml-Anhang – mit allen Headern und Signaturen (z. B. zum Melden von Spam und Phishing)":
        "Original unchanged as .eml attachment – with all headers and signatures (e.g. to report spam and phishing)",
    "Wiederherstellen …": "Restore …", "Wiederherstellen geht nicht:": "Can't be restored:",
    "Auf dem Server gelöscht – zuerst wiederherstellen": "Deleted on the server – restore it first",
    "Die Mail liegt noch in einem Postfach": "The message is still in a mailbox",
    "Das Postfach dieser Mail ist nicht mehr eingerichtet": "The mailbox of this message is no longer set up",
    "Das Postfach ist nur lesend oder ausgeschaltet": "The mailbox is read-only or switched off",
    "Die App hat von dieser Mail nur die Kopfzeilen gespeichert": "The app has stored only the headers of this message",
    "Das Original dieser Mail fehlt in der App oder ist beschädigt": "The original of this message is missing in the app or damaged",
    "Kein passender Ordner im Postfach gefunden": "No suitable folder found in the mailbox",
    "Diese Mail wird gerade wiederhergestellt": "This message is being restored right now",
    "Papierkorb leeren …": "Empty trash …", "Papierkorb wird geleert …": "Emptying the trash …",
    "Du kannst die Seite verlassen, es läuft weiter.": "You can leave this page, it keeps running.",
    "Der Papierkorb wurde nicht vollständig geleert:": "The trash was not emptied completely:",
    "Endgültig vom Mailserver gelöscht:": "Deleted for good from the mail server:",
    "Die Kopien bleiben in der App:": "The copies stay in the app:",
    "Liegen geblieben, weil die App nur die Kopfzeilen gespeichert hat (sehr große Mails):":
        "Left in place because the app has stored only the headers (very large messages):",
    "Liegen geblieben, weil die Mail auf dem Server nicht genau der Kopie in der App entspricht:":
        "Left in place because the message on the server is not exactly the copy in the app:",
    "Vom Mailserver nicht gelöscht:": "Not deleted by the mail server:",
    "Papierkorb leeren erlauben": "Allow emptying the trash",
    "Zeigt im Papierkorb „Papierkorb leeren …“. Das löscht die Mails dort endgültig vom Mailserver, die App behält ihre Kopien. Nur mit „Lesen und aufräumen“.":
        "Shows “Empty trash …” in the trash. That deletes the messages there from the mail server for good; the app keeps its copies. Only with “Read and tidy up”.",
    "Papierkorb leeren ist für dieses Postfach nicht erlaubt": "Emptying the trash is not allowed for this mailbox",
    "Dieser Ordner ist nicht der Papierkorb": "This folder is not the trash",
    "Ungültige Auswahl": "Invalid selection", "Ordner nicht gefunden": "Folder not found",
    "Ordner wurde auf dem Server neu indiziert (UIDVALIDITY)": "The folder was re-indexed on the server (UIDVALIDITY)",
    "Der Mailserver kann einzelne Mails nicht gezielt löschen (UIDPLUS fehlt) – nichts gelöscht":
        "The mail server can't delete individual messages selectively (UIDPLUS is missing) – nothing deleted",
    "Klartext in normaler Schrift schreiben": "Write plain text in the normal font",
    "Statt der Schrift mit gleich breiten Zeichen. Gilt nur für das Textfeld beim Schreiben, die gesendete Mail bleibt gleich.":
        "Instead of the font with characters of equal width. Only affects the text field while writing; the message sent stays the same.",
    "Das @ fehlt.": "The @ is missing.", "Vor dem @ fehlt der Name.": "The name before the @ is missing.",
    "Es darf nur ein @ vorkommen.": "There may be only one @.",
    "Eine Adresse darf keine Leerzeichen enthalten.": "An address must not contain spaces.",
    "Umlaute und andere Sonderzeichen vor dem @ werden nicht unterstützt.":
        "Umlauts and other special characters before the @ are not supported.",
    "Die Endung fehlt, zum Beispiel .de oder .com.": "The ending is missing, for example .de or .com.",
    "Diese Adresse ist ungültig.": "This address is not valid.",
    "Rückgängig": "Undo", "Senden": "Send", "Zur Mailliste": "To the message list", "Zum Postausgang": "To the outbox",
    "Eine Mail wurde nicht gesendet, oder es ist unklar, ob sie angekommen ist.":
        "A mail was not sent, or it is unclear whether it arrived.", "Im Postausgang ansehen": "View in the outbox",
    "Entwurf löschen": "Delete draft",
    "Bitte prüfen:": "Please check:", "Trotzdem senden": "Send anyway", "Weiter bearbeiten": "Keep editing",
    "Antwort auf": "Reply to", "Weiterleitung von": "Forward of",
    "Das Original wird unverändert als .eml angehängt (alle Header und Signaturen bleiben erhalten).":
        "The original is attached unchanged as .eml (all headers and signatures are kept).",
    "Von": "From", "An": "To", "Kopie": "Cc", "Blindkopie": "Bcc", "Betreff": "Subject",
    "Anhang entfernen": "Remove attachment", "Dateien anhängen": "Attach files",
    "Dateien hier ablegen zum Anhängen": "Drop files here to attach them",
    "Dateien kannst du auch ins Fenster ziehen oder einfügen – höchstens {mb} MB, {n} Dateien.":
        "You can also drag files into the window or paste them – at most {mb} MB, {n} files.",
    "Entwürfe werden nur in der App gespeichert, nicht auf dem Server.": "Drafts are only stored in the app, not on the server.",
    "Entwürfe": "Drafts", "Entwürfe – mail-analyzer": "Drafts – mail-analyzer",
    "Entwürfe liegen nur in der App, nicht im Entwürfe-Ordner des Servers.": "Drafts only live in the app, not in the server's drafts folder.",
    "Geändert": "Changed", "wird gesendet": "being sent", "Keine Entwürfe.": "No drafts.",
    "Postausgang": "Outbox", "Postausgang – mail-analyzer": "Outbox – mail-analyzer",
    "Testmail eingereiht. Sobald sie im Posteingang angekommen ist, erscheint hier der Link zur Analyse.":
        "Test mail queued. Once it has arrived in the inbox, the link to its analysis appears here.",
    "Senden ist nicht eingerichtet (compose.enabled und send.enabled in config.yaml).":
        "Sending is not set up (compose.enabled and send.enabled in config.yaml).",
    "Erstellt": "Created", "Empfänger": "Recipients", "Gesendet-Ordner": "Sent folder", "Testmail": "Test mail",
    "wartet": "waiting", "gesendet": "sent", "fehlgeschlagen": "failed", "abgebrochen": "cancelled", "unklar": "unclear",
    "Versuch": "attempt", "Angekommen – Analyse ansehen": "Arrived – view analysis",
    "Noch nicht im Posteingang angekommen.": "Not in the inbox yet.", "abgelegt": "stored",
    "nicht abgelegt": "not stored", "ausstehend": "pending", "Erneut senden": "Send again",
    "Ist angekommen": "It arrived", "Ausblenden": "Hide", "Erneut ablegen": "Store again", "Entwurf öffnen": "Open draft",
    "„unklar“: Die Verbindung brach während der Übertragung ab. Die Mail wird nicht automatisch erneut gesendet – bitte beim Empfänger oder im Gesendet-Ordner des Webmails prüfen.":
        "“unclear”: the connection broke during the transfer. The mail is not resent automatically – please check with the recipient or in the webmail's sent folder.",
    "Noch keine gesendeten Mails.": "No sent mail yet.",
    "Im Postausgang liegen Mails, die nicht gesendet werden konnten oder deren Versand unklar ist.":
        "The outbox holds mail that could not be sent or whose delivery is unclear.",
    "Testmail an": "Test mail to", "Testmail an diese Adresse senden und danach Authentifizierung prüfen":
        "Send a test mail to this address and then check its authentication",
    "aus (compose.enabled)": "off (compose.enabled)", "aus": "off",
    "Beantwortet": "Answered", "Weitergeleitet": "Forwarded",
    "Beantwortet entfernt": "Answered removed", "Weitergeleitet entfernt": "Forwarded removed",
    "Mail wird gerade gesendet": "The mail is being sent",
    "Dieser Entwurf wurde inzwischen anderswo gespeichert (anderes Fenster oder vor dem Neuladen). Bitte die Seite neu laden.":
        "This draft has since been saved elsewhere (another window or before reloading). Please reload the page.", "Absender nicht erlaubt – nur Adressen der eingerichteten Postfächer":
        "Sender not allowed – only addresses of the configured mailboxes", "Kein Empfänger angegeben": "No recipient given",
    "Zu spät – die Mail ist schon unterwegs": "Too late – the mail is already on its way",
    "Aktion nicht möglich": "Action not possible",
    # search field, filter form and suggestions
    "Mails durchsuchen": "Search messages",
    "Wörter, Namen, Adressen oder Filter wie from: – Vorschläge erscheinen beim Tippen (/)": "Words, names, addresses or filters such as from: – suggestions appear while you type (/)",
    "Suche filtern": "Filter the search",
    "Filter": "Filters",
    "1 Mail": "1 message",
    "{n} Mails": "{n} messages",
    "mehr als {n} Mails": "more than {n} messages",
    "Sortieren nach": "Sort by",
    "Aus der Suche nehmen": "Remove from the search",
    "Nicht": "Not",
    "Keine Mail passt zu dieser Suche.": "No message matches this search.",
    "Prüfe die Schreibweise, oder suche nach weniger oder kürzeren Wörtern.": "Check the spelling, or search for fewer or shorter words.",
    "Hilfe zur Suche": "Help on searching",
    "Ohne „{part}“": "Without “{part}”",
    "Ohne Tag-Filter": "Without the tag filter",
    "Name, Adresse oder Domain": "Name, address or domain",
    "Zeitraum von": "Period from",
    "Dieses Jahr": "This year",
    "Letztes Jahr": "Last year",
    "Letzte 7 Tage": "Last 7 days",
    "Letzte 30 Tage": "Last 30 days",
    "Leeren": "Clear",
    "Tag": "Tag",
    "Ab": "From date",
    "Vor": "Before",
    "Signiert von": "Signed by",
    "Hat": "Has",
    "Ist": "Is",
    "Mit Anhang": "With attachment", "Dateiname": "File name", "Name eines Anhangs": "Name of an attachment",
    "Noch nicht geprüft": "Not checked yet",
    "Aus dem Adressbuch": "From the address book",
    "Kritische Auffälligkeiten": "Critical indicators",
    "Auffälligkeiten mit Hinweis": "Indicators with a hint",
    "Ohne Auffälligkeiten": "Without indicators",
    "Kontakt abweichend bestätigt": "Contact authenticated differently",
    "Kontakt anders signiert": "Contact signed differently",
    "Kontakt wie gewohnt bestätigt": "Contact authenticated as usual",
    "Datum ab": "Dated on or after",
    "Datum vor": "Dated before",
    "Ergebnis der DKIM-Prüfung": "Result of the DKIM check",
    "Ergebnis der SPF-Prüfung": "Result of the SPF check",
    "Ergebnis der DMARC-Prüfung": "Result of the DMARC check",
    "Ergebnis der ARC-Prüfung": "Result of the ARC check",
    "Signiert von dieser Domain": "Signed by this domain",
    "Von dieser Mail ist nur der Kopf gespeichert (sie war zu groß) – weiterleiten mit Anhängen geht nicht. "
    "Bitte im Mailprogramm weiterleiten.":
        "Only the header section of this mail is stored (it was too large) – it cannot be forwarded with "
        "attachments. Please forward it in your mail program.",
    "Ungültiger Ordnername (nicht erlaubt: Steuerzeichen, * % \" \\)":
        "Invalid folder name (not allowed: control characters, * % \" \\)",
    "Empfänger-Domain mit Sonderzeichen (Punycode)": "Recipient domain with special characters (punycode)",
    "Empfänger-Domain ähnelt einer bekannten Domain": "Recipient domain looks like a known domain",
    "Der Name nennt eine andere Adresse": "The name mentions another address",
    "Dieses Postfach hat sich noch nicht angemeldet. Sobald der erste Abruf geklappt hat, kannst du den Schlüssel anlegen.": "This mailbox has not signed in yet. As soon as the first retrieval has worked you can create the key.",
    "Im Adressbuch hat dieser Name eine andere Adresse": "In the address book this name has another address",
    "Antwort geht an eine andere Domain als der Absender": "The reply goes to a different domain than the sender",
    "Die beantwortete Mail hat DMARC nicht bestanden": "The mail being answered failed DMARC",
    "Anhang erwähnt, aber nichts angehängt": "Attachment mentioned, but nothing attached",
    "Anhänge zusammen höchstens (MB)": "Attachments in total at most (MB)",
    "Anhänge pro Mail höchstens": "Attachments per mail at most", "Standard aus config.yaml:": "Default from config.yaml:",
    "Der Provider hat eigene Grenzen (oft rund 20–50 MB je Mail); Anhänge werden beim Senden um etwa ein Drittel größer (Base64).":
        "The provider has its own limits (often about 20–50 MB per message); attachments grow by about a third when sent (Base64).",
    "Kein Betreff": "No subject", "Viele sichtbare Empfänger – Bcc verwenden?": "Many visible recipients – use Bcc?",
    "Menü": "Menu",
    # wizard passkey, mailbox access, sending for all providers
    'Anderen Schutz wählen': 'Choose another protection',
    'Anders einrichten': 'Set up differently',
    'Braucht „Lesen und aufräumen“, weil die App die gesendete Mail in „Gesendet“ ablegt und Antworten markiert. Mit „Testmail“ in den Einstellungen prüfst du danach, ob alles klappt.': 'Needs “read and tidy up”, because the app files the sent message in “Sent” and marks replies. Use “Test mail” in the settings afterwards to check that everything works.',
    'Die App holt sich eine Kopie jeder Mail und prüft sie, verändert im Postfach aber nichts – nicht einmal „gelesen“. Mail-Programm und Handy sehen alles wie vorher. Gut zum Ausprobieren und für reine Analyse.': 'The app fetches a copy of every message and checks it, but changes nothing in the mailbox – not even “read”. Your mail app and phone see everything as before. Good for trying out and for pure analysis.',
    'Ein Passkey meldet dich mit Fingerabdruck, Gesichtserkennung, Geräte-PIN oder einem Sicherheitsschlüssel an – ohne Code abzutippen.': 'A passkey signs you in with your fingerprint, face, device PIN or a security key – no code to type.',
    'Holt neue Mails laufend ab. Ausgeschaltet bleibt das Postfach eingerichtet und die bisherigen Mails bleiben sichtbar, es kommen aber keine neuen dazu.': 'Keeps fetching new messages. When switched off the mailbox stays set up and existing messages stay visible, but no new ones arrive.',
    'Legt fest, was die App in diesem Postfach darf. Gelesen und analysiert wird immer – die Frage ist, ob die App dort auch etwas verändern darf.': 'Defines what the app may do in this mailbox. Reading and analysing always happen – the question is whether the app may also change something there.',
    'Lesen und aufräumen': 'Read and tidy up',
    'Nimmt die Mails dieses Postfachs ins verschlüsselte Backup auf (wenn das Backup eingeschaltet ist).': "Includes this mailbox's messages in the encrypted backup (if the backup is switched on).",
    'Noch kein Passkey eingerichtet.': 'No passkey set up yet.',
    'Nur lesen': 'Read only',
    'Passkey eingerichtet.': 'Passkey set up.',
    'Passkeys gelten nur für die Adresse, unter der die App gerade geöffnet ist, und brauchen HTTPS oder localhost.': 'Passkeys only work for the address the app is opened under right now, and need HTTPS or localhost.',
    'SMTP-Passwort, falls abweichend': 'SMTP password, if different',
    'SMTP-Server': 'SMTP server',
    'STARTTLS (Port 587)': 'STARTTLS (port 587)',
    'TLS (Port 465)': 'TLS (port 465)',
    'Stattdessen Einmalcode aus einer App': 'One-time code from an app instead',
    'Stattdessen einen Passkey verwenden': 'Use a passkey instead',
    'Weitere Geräte (z. B. das Handy) kannst du jetzt oder später unter Einstellungen → Sicherheit hinzufügen.': 'You can add more devices (e.g. your phone) now or later under Settings → Security.',
    'Weiteren Passkey hinzufügen': 'Add another passkey',
    'Wer eine Mail in der App öffnet, markiert sie auch im Postfach als gelesen – wie in einem normalen Mail-Programm. Nur mit „Lesen und aufräumen“.': 'Opening a message in the app also marks it as read in the mailbox – like a normal mail app. Only with “read and tidy up”.',
    'Zusätzlich Fingerabdruck, Gesichtserkennung oder Geräte-PIN – sicher und bequem.': 'Plus fingerprint, face or device PIN – secure and convenient.',
    'Zusätzlich kannst du in der App Mails archivieren, als Spam markieren, in den Papierkorb legen, verschieben und markieren. Diese Änderungen landen im Postfach und erscheinen auch in anderen Mail-Programmen. Nötig, um aus diesem Postfach zu senden. Endgültig gelöscht wird nur, wenn du den Papierkorb leerst.': 'In addition you can archive, mark as junk, move to the trash, move and flag messages in the app. These changes are made in the mailbox and show up in other mail apps too. Needed to send from this mailbox. Nothing is deleted for good unless you empty the trash.',
    'Zweiter Faktor eingerichtet.': 'Second factor set up.',
    'leer = Passwort von oben': 'empty = password above',
    'leer lassen = bisheriges Passwort': 'leave empty = current password',
    'Passwort + Passkey': 'Password + passkey',
    # statistics dashboard
    "Noch keine Version veröffentlicht": "No version published yet",
    "du bist auf dem neuesten Stand": "you are up to date",
    "Nennt sich {brand}, kommt aber von {domain} – gehört diese Domain wirklich zu {brand}?": "Calls itself {brand} but comes from {domain} – does this domain really belong to {brand}?",
    "Der Name enthält „{brand}“ – die Mail kommt aber von {domain}.": "The name contains “{brand}” – but the mail comes from {domain}.",
    "Domains, die die App für {brand} kennt: {domains}. Ein Name wie „{brand}Service“ ist ein beliebter Trick.":
        "Domains the app knows for {brand}: {domains}. A name like “{brand}Service” is a popular trick.",
    "Die Domain ist bestätigt, gehört aber nicht zu den Domains, die die App für {brand} kennt ({domains}). Eine Domain mit dem Namen einer Marke kann jeder registrieren.":
        "The domain is confirmed, but it is not one of the domains the app knows for {brand} ({domains}). Anybody can register a domain with a brand's name.",
    "Der Absendername nennt {brand} – die Adresse gehört aber zu {domain}, keiner bekannten Domain von {brand}.":
        "The sender name says {brand} – but the address belongs to {domain}, none of the known domains of {brand}.",
    "Die Absenderadresse nennt {brand} – sie gehört aber zu {domain}, keiner bekannten Domain von {brand}.":
        "The sender address names {brand} – but it belongs to {domain}, none of the known domains of {brand}.",
    "Domains, die die App für {brand} kennt: {domains}.": "Domains the app knows for {brand}: {domains}.",
    "Der Absendername nennt {brand}, die Mail kommt aber von einem Postfach dieser App ({sender}).":
        "The sender name says {brand}, but the mail comes from a mailbox of this app ({sender}).",
    "Meist ist das eine Testnachricht oder eine Meldung eines Mailprogramms. Bestätigt ist die Adresse, nicht der Name.":
        "Usually this is a test message or a report of a mail program. The address is confirmed, not the name.",
    "Nennt sich {brand}, kommt von {domain} – die Domain passt zum Namensschema, ist dir aber noch nicht bekannt.":
        "Calls itself {brand}, comes from {domain} – the domain fits the naming scheme but is not known to you yet.",
    "Regionale Banken haben viele eigene Domains; die App erkennt sie am Namen. Ob {domain} zu deiner Bank gehört, zeigt deren Webseite. Nach bestätigten Mails an zwei Tagen gilt die Domain als bekannt.":
        "Regional banks have many domains of their own; the app recognises them by their names. Whether {domain} belongs to your bank is shown on its website. After confirmed mail on two days the domain counts as known.",
    "Linktext per CSS eingeblendet": "Link text inserted via CSS",
    "Richtungszeichen im Linktext": "Direction controls in the link text",
    "Deine Anmeldung wurde am {at} von {by} zurückgesetzt.": "Your login was reset on {at} by {by}.",
    "Passwort, zweiter Faktor und Schutzstufe werden unter Einstellungen → Sicherheit geändert.": "Password, second factor and protection level are changed under Settings → Security.",
    "Anmeldung zurücksetzen? Passwort, Einmalcodes und Passkeys dieses Benutzers werden gelöscht, und ein neuer Einladungslink wird erzeugt. Mails und Einstellungen bleiben. Der Benutzer sieht, wann und von wem die Anmeldung zurückgesetzt wurde.": "Reset the login? This user's password, one-time codes and passkeys are deleted and a new invitation link is created. Mail and settings stay. The user sees when and by whom the login was reset.",
    "Nur Kopfzeilen hochgeladen – DKIM prüft auch den Mailtext und ist daher nicht prüfbar. SPF allein kann hier nicht bestätigen, welcher Server die Mail eingeliefert hat; der Absender gilt als nicht bestätigt.": "Headers only uploaded – DKIM also covers the message text and cannot be checked. SPF alone cannot confirm here which server delivered the message; the sender counts as not confirmed.",
    "Bei der Zustellung bestätigt, heute nicht mehr prüfbar.": "Confirmed at delivery, no longer verifiable today.",
    "Widersprüchlich: Dein Provider hat den Absender bei der Zustellung nicht bestätigt.": "Contradictory: your provider did not confirm the sender at delivery.",
    "Das Prüfergebnis deines Providers lautet DMARC „fail“, die eigene Prüfung ergibt „pass“. Der Provider hat die Verbindung selbst gesehen – im Zweifel gilt der Absender als nicht bestätigt.": "Your provider's result is DMARC “fail”, the app's own check says “pass”. The provider saw the connection itself – when in doubt the sender counts as not confirmed.",
    "Dein Provider hat DMARC bei der Zustellung bestanden; die eigene Prüfung lief erst {days} Tage danach und ergibt „{dmarc}“. Absender wechseln ihre Schlüssel und Einträge regelmäßig – das ist kein Beweis für eine Fälschung.": "Your provider saw DMARC pass at delivery; the own check ran only {days} days later and says “{dmarc}”. Senders rotate their keys and records regularly – this is no proof of forgery.",
    "Bei der Zustellung bestätigt, die eigene Prüfung weicht ab.": "Confirmed at delivery, the own check differs.",
    "Dein Provider hat DMARC bei der Zustellung bestanden, die eigene Prüfung ergibt „{dmarc}“. Das kann an einer vorübergehenden DNS-Störung liegen; der Provider hat die Verbindung selbst gesehen.": "Your provider saw DMARC pass at delivery, the own check says “{dmarc}”. A temporary DNS problem can cause this; the provider saw the connection itself.",
    "Erst lange nach der Zustellung geprüft – der Absender kann seine Schlüssel inzwischen gewechselt haben. Nicht bestätigt.": "Checked long after delivery – the sender may have changed its keys since. Not confirmed.",
    "DMARC nicht bestanden, geprüft {days} Tage nach der Zustellung. Dein Provider hat kein Prüfergebnis hinterlassen, mit dem sich das vergleichen ließe.": "DMARC failed, checked {days} days after delivery. Your provider left no result to compare it with.",
    "Absender nicht sicher bestätigt: Der einliefernde Server lässt sich nicht sicher bestimmen.": "Sender not reliably confirmed: the server that delivered the message cannot be determined reliably.",
    "Bei hochgeladenen Mails kann jede Received-Zeile vom Absender stammen; deshalb bestätigt hier nur ein gültiges Siegel (DKIM) den Absender.": "In uploaded messages any Received line may come from the sender; that is why only a valid seal (DKIM) confirms the sender here.",
    "Für dieses Postfach passt keine Vertrauensgrenze zum Weg der Mail; die Angabe zum einliefernden Server kann vom Absender stammen. Nur ein gültiges Siegel (DKIM) bestätigt den Absender hier sicher.": "No trust boundary of this mailbox matches the route of the message; the line naming the delivering server may come from the sender. Only a valid seal (DKIM) reliably confirms the sender here.",
    "Hochgeladen: Wann die Mail ankam, ist nicht bekannt – war sie schon älter, kann ein Schlüsselwechsel des Absenders die Ursache sein.": "Uploaded: when the message arrived is not known – if it was older already, a key change by the sender may be the cause.",
    "Absender nicht bestätigt: Dein Provider hat bei der Zustellung DMARC „fail“ festgestellt.": "Sender not confirmed: your provider found DMARC “fail” at delivery.",
    "Die eigene Prüfung kann das heute nicht klären („{dmarc}“). Der Provider hat die Verbindung selbst gesehen.": "The own check cannot settle this today (“{dmarc}”). The provider saw the connection itself.",
    "Nicht prüfbar: Das DNS des Absenders hat nicht geantwortet.": "Not checkable: the sender's DNS did not answer.",
    "Ein DNS-Fehler verhinderte die Prüfung (DMARC „temperror“). „Jetzt neu prüfen“ versucht es erneut.": "A DNS error prevented the check (DMARC “temperror”). “Check again now” tries again.",
    '< 1 h': '< 1 h',
    '< 1 min': '< 1 min',
    '< 10 s': '< 10 s',
    '< 5 min': '< 5 min',
    '≥ 1 h': '≥ 1 h',
    'Absender-Domains im Detail': 'Sender domains in detail',
    'Ampel pro Monat': 'Traffic light per month',
    'Anteil „pass“': 'share of “pass”',
    'Anzahl Mails je Auffälligkeit.': 'Number of messages per finding.',
    'DKIM-Schlüssel': 'DKIM keys',
    'DMARC, DKIM und SPF im Verlauf': 'DMARC, DKIM and SPF over time',
    'DMARC-Policy je Absender-Domain. „reject“ schützt am besten vor gefälschten Absendern.': 'DMARC policy per sender domain. “reject” protects best against forged senders.',
    'Mo': 'Mon',
    'Di': 'Tue',
    'Mi': 'Wed',
    'Do': 'Thu',
    'Fr': 'Fri',
    'Sa': 'Sat',
    'So': 'Sun',
    'Ed25519': 'Ed25519',
    'Größte Absender': 'Top senders',
    'Häufige Absender ohne Schutz:': 'Frequent senders without protection:',
    'Häufigste Tricks': 'Most common tricks',
    'Je signierendem Schlüssel. Unter 2048 Bit gilt RSA als schwach.': 'Per signing key. RSA below 2048 bits is considered weak.',
    'Keine Auffälligkeiten gefunden.': 'No findings.',
    'Keine gefunden – gut so.': 'None found – good.',
    'Kritische Mails ansehen': 'View critical messages',
    'Laut Received-Kopfzeilen der Stationen im Internet (ohne interne Weiterleitungen).': 'According to the Received headers of the hops on the internet (without internal relays).',
    'Mails, deren Anzeigename eine bekannte Firma nennt, die aber nicht von deren Domains kommen.': 'Messages whose display name names a well-known company but that do not come from its domains.',
    'Noch keine Mails gespeichert.': 'No messages stored yet.',
    'RSA 1024': 'RSA 1024',
    'RSA 2048': 'RSA 2048',
    'RSA < 1024': 'RSA < 1024',
    'RSA ≥ 3072': 'RSA ≥ 3072',
    'SSL': 'SSL',
    'Schutzniveau der Absender': 'Protection level of senders',
    'Schwache Schlüssel:': 'Weak keys:',
    'Sicherheitslage': 'Security situation',
    'Speicher': 'Storage',
    'TLS (Version unbekannt)': 'TLS (version unknown)',
    'Uhr': "o'clock",
    'Verschlüsselung beim Transport': 'Encryption in transit',
    'Vom ersten Server bis zum Postfach, laut Received-Kopfzeilen.': 'From the first server to the mailbox, according to the Received headers.',
    'Vorgetäuschte Firmen': 'Impersonated companies',
    'Wann kommen Mails?': 'When does mail arrive?',
    'Wochentag × Uhrzeit': 'weekday × time of day',
    'Zustelldauer': 'Delivery time',
    'aller Mails sind Newsletter oder Verteiler (mit Abmelde-Link oder List-Id).': 'of all messages are newsletters or mailing lists (with unsubscribe link or List-Id).',
    'bei 9 von 10 Mails höchstens': 'at most, for 9 out of 10 messages',
    'davon Anhänge': 'of which attachments',
    'gesamt, unabhängig vom Zeitraum': 'total, independent of the period',
    'keine Angabe': 'not stated',
    'mit Anhängen': 'with attachments',
    'none': 'none',
    'quarantine': 'quarantine',
    'reject': 'reject',
    'typisch (Median)': 'typical (median)',
    'unbekannt': 'unknown',
    'unverschlüsselt': 'unencrypted',
    'TLS an allen Stationen erkennbar': 'TLS recognisable at all stops',
    'TLS an einigen Stationen erkennbar': 'TLS recognisable at some stops',
    'an keiner Station TLS erkennbar': 'no TLS recognisable at any stop',
    'Statistik': 'Statistics',
    # credits
    "mail-analyzer ist ein Open-Source-Projekt von": "mail-analyzer is an open-source project by",
    "MIT-Lizenz": "MIT licence", "Gefällt dir die App?": "Do you like the app?",
    "Spendier mir einen Kaffee": "Buy me a coffee", "von": "by",
    # setup welcome
    'E-Mails verstehen statt raten.': 'Understand your e-mail instead of guessing.',
    'Durchschaut jede Mail': 'Sees through every message',
    'Wer hat sie wirklich geschickt? Ist sie echt? Wohin führen die Links? Die App prüft das bei jeder Mail – automatisch.': 'Who really sent it? Is it genuine? Where do the links lead? The app checks this for every message – automatically.',
    'Einfach und transparent': 'Simple and transparent',
    'Eine Ampel für den schnellen Blick, Erklärungen in klaren Worten – und jedes technische Detail, sobald du es wissen willst.': 'A traffic light at a glance, explanations in plain words – and every technical detail as soon as you want to know.',
    'Sei der Experte': 'Be the expert',
    'Dieselben Prüfungen, mit denen Profis arbeiten – so aufbereitet, dass du sie verstehst und anderen erklären kannst.': 'The same checks the professionals use – presented so that you understand them and can explain them to others.',
    # settings tabs, security unlock
    'Allgemein': 'General',
    'Bereiche': 'Sections',
    "Einstellungen zurücksetzen? Darstellung, Funktionen und Backup-Einstellungen bekommen wieder die Werte aus config.yaml.": "Reset the settings? Display, features and backup settings get the values from config.yaml again.",
    'Die App läuft bisher nur zum Hochladen und Analysieren. Verbinde ein Postfach, damit neue Mails automatisch geprüft werden – nur lesend, dein Mailprogramm und dein Handy bleiben unberührt.': 'So far the app only uploads and analyses. Connect a mailbox so new messages are checked automatically – read-only, your mail program and your phone stay untouched.',
    'Diese Seite fragt bei jedem Aufruf einen Sicherheitsfaktor ab (Passkey oder Einmalcode, sonst das Passwort).': 'This page asks for a security factor every time it is opened (passkey or one-time code, otherwise the password).',
    'Ein- und ausschalten': 'Switch on and off',
    'Gespeichert': 'Saved',
    'Hier lassen sich Anmeldung, Passkeys und Einmalcodes ändern. Bitte bestätige deshalb jedes Mal mit einem Sicherheitsfaktor.': 'Login, passkeys and one-time codes are changed here. Please confirm with a security factor every time.',
    'Mit Passkey bestätigen': 'Confirm with passkey',
    'Noch kein Postfach verbunden.': 'No mailbox connected yet.',
    'Sicherheitsbereich': 'Security area',
    'Tipp: Mit einem Passkey oder Einmalcode ist dieser Bereich besser geschützt.': 'Tip: a passkey or one-time code protects this area better.',
    'Verschlüsseltes Backup': 'Encrypted backup',
    'Zum Backup-Status': 'Backup status',
    'Zurück zu den Einstellungen': 'Back to the settings',
    'einrichten': 'set up',
    'Bitte Sicherheitsfaktor bestätigen': 'Please confirm a security factor',
    # report, about, diagnostics (phase 6f)
    'Absender und Kopfzeilen': 'Sender and headers',
    'Aktualisieren:': 'Update:',
    'Analyse im Detail (für Fachleute, englisch)': 'Analysis in detail (for experts)',
    'Analysebericht': 'Analysis report',
    'Analysebericht zum Weitergeben oder Melden – im Browser als PDF drucken': 'Analysis report to pass on or report – print it as PDF in the browser',
    'Anleitung für Einsteiger (Installation, Phishing erkennen)': 'Guide for beginners (installation, spotting phishing; German)',
    'Bedienung und Tastaturkürzel': 'Usage and keyboard shortcuts',
    'Bericht': 'Report',
    'Bericht als HTML-Datei speichern': 'Save the report as an HTML file',
    'Datenbank': 'Database',
    'Datenordner': 'Data directory',
    'Der Inhalt der Mail ist nicht enthalten.': 'The content of the message is not included.',
    'Diagnose': 'Diagnostics',
    'Diagnose herunterladen': 'Download diagnostics',
    'Einmal täglich auf GitHub nach einer neuen Version schauen': 'Check GitHub for a new version once a day',
    'Fehler:': 'Error:',
    'Für Support-Anfragen: Versionen, Einstellungen und letzte Fehler als Zip – ohne Passwörter, ohne Mail-Inhalte, E-Mail-Adressen und Kontonamen entfernt.': 'For support requests: versions, settings and recent errors as a zip – no passwords, no message content, e-mail addresses and account names removed.',
    'Hilfe und Dokumentation': 'Help and documentation',
    'Jetzt prüfen': 'Check now',
    'Neue Version verfügbar:': 'New version available:',
    'Neuerungen ansehen': "See what's new",
    'Neueste Version:': 'Latest version:',
    'Schema': 'schema',
    'Schlüssel für Passwörter': 'Key for passwords',
    'Sicherheit und Meldung von Schwachstellen': 'Security and reporting vulnerabilities',
    "Standardmäßig aus: Dabei fragt die App bei GitHub nach. Ohne dein Zutun verbindet sie sich sonst mit deinen Mailservern und dem DNS, mit Absender-Domains (MTA-STS-Richtlinie und Markenlogo) und lädt die Länder- und Netzdaten für den Anmeldeschutz. Die Abrufe bei Absender-Domains und der Länder- und Netzdaten lassen sich in den Einstellungen ausschalten.":
        "Off by default: the app then asks GitHub. Without your doing it otherwise connects to your mail servers and the DNS, to sender domains (MTA-STS policy and brand logo) and downloads the country and network data for the sign-in protection. The requests to sender domains and for the country and network data can be switched off in the settings.",
    'Updates': 'Updates',
    'Version': 'Version',
    'Vollständige Kopfzeilen': 'Full headers',
    'Weg der Mail': 'Route of the message',
    'Zuletzt geprüft:': 'Last checked:',
    'angezeigt:': 'shown:',
    'aus config.yaml': 'from config.yaml',
    'davon hochgeladen:': 'uploaded:',
    'in der App': 'in the app',
    'mit': 'with',
    'Über': 'About',
    'Über mail-analyzer': 'About mail-analyzer',
    'Über, Diagnose und Updates': 'About, diagnostics and updates',
    '– zusammen mit der Datenbank sichern': '– back it up together with the database',
    # simple view (phase 6e)
    'Achtung: Die Adresse enthält Sonderzeichen, die bekannten Buchstaben zum Verwechseln ähnlich sehen.': 'Caution: the address contains special characters that look confusingly like well-known letters.',
    'Alle Prüfergebnisse: Header, DKIM, SPF, DMARC, Weg der Mail, MIME-Struktur.': 'All check results: headers, DKIM, SPF, DMARC, route of the message, MIME structure.',
    'Ampel auch in der Expertenansicht zeigen': 'Show the traffic light in the expert view as well',
    'Ampel in Liste und Mail': 'Traffic light in list and message',
    'Ampel, echte Absenderadresse, Erklärungen in Alltagssprache. Links öffnen erst nach Anzeige des echten Ziels.': 'Traffic light, real sender address, plain-language explanations. Links open only after showing the real target.',
    'Ansicht': 'View',
    'Antworten würden an eine andere Adresse gehen als die des Absenders.': "Replies would go to a different address than the sender's.",
    'Antworten würden an eine private Freemail-Adresse gehen, nicht an den angeblichen Absender – typisch für Betrug.': 'Replies would go to a private freemail address, not to the supposed sender – typical for fraud.',
    'Begründungen in Alltagssprache': 'Reasons in plain language',
    'Beispiel: dieselbe Phishing-Mail in beiden Ansichten.': 'Example: the same phishing message in both views.',
    'Bekannte Absender kennzeichnen, Nachahmer warnen': 'Mark known senders, warn about imitators',
    'Bewertung': 'Assessment',
    'Der Name eines Anhangs ist manipuliert, um die echte Dateiart zu verstecken. Nicht öffnen!': 'The name of an attachment is manipulated to hide the real file type. Do not open!',
    'Der angezeigte Name enthält eine E-Mail-Adresse – die Mail kommt aber von einer ganz anderen Adresse.': 'The displayed name contains an e-mail address – but the message comes from a completely different address.',
    'Der angezeigte Name nennt eine Internetadresse, von der die Mail gar nicht kommt.': 'The displayed name mentions a web address the message does not come from.',
    'Die Absenderadresse enthält Sonderzeichen, die bekannten Buchstaben zum Verwechseln ähnlich sehen.': 'The sender address contains special characters that look confusingly like well-known letters.',
    'Ein Link bekommt seinen sichtbaren Text erst über die Gestaltung – so lässt sich ein harmloses Ziel vortäuschen.': 'A link gets its visible text only from the styling – a way to fake a harmless target.',
    'Ein Linktext enthält unsichtbare Zeichen, die die Schreibrichtung umdrehen – so lässt sich eine andere Adresse vortäuschen.': 'A link text contains invisible characters that turn the writing direction around – a way to fake another address.',
    'Die Mail enthält ein Eingabeformular – Daten bitte nie direkt in eine Mail eingeben.': 'The message contains a form – never enter data directly into a message.',
    'Die Mail enthält ein Formular, das nach einem Passwort fragt. Seriöse Firmen fragen nie per E-Mail nach Passwörtern.': 'The message contains a form asking for a password. Reputable companies never ask for passwords by e-mail.',
    'Die Mail gibt mehrere Absender an – ein Fälschungsversuch.': 'The message states several senders – a forgery attempt.',
    'Die Absenderzeile ist so gebaut, dass Programme verschiedene Absender lesen – ein Fälschungsversuch.': 'The sender line is built so that programs read different senders – a forgery attempt.',
    "Die Absenderzeile enthält keine vollständige Adresse (mit @Domain) – woher die Mail kommt, lässt sich nicht prüfen.":
        "The sender line holds no complete address (with an @domain) – where the mail comes from cannot be checked.",
    'Die Signatur deckt nur den Anfang der Mail ab – der Rest kann von jemand anderem angehängt worden sein.': 'The signature covers only the beginning of the message – the rest may have been appended by someone else.',
    'Eine Kopfzeile (etwa der Betreff) steht doppelt in der Mail – die angezeigte ist nicht sicher vom Absender.': 'A header (such as the subject) appears twice – the one shown is not reliably from the sender.',
    "Gefährlichen Anhang herunterladen? Er kann deinen Rechner infizieren.": "Download this dangerous attachment? It can infect your computer.",
    'Dieser Link führt zu:': 'This link leads to:',
    'Dieser Link steht nicht in der Mail – er wird nicht geöffnet.': 'This link is not in the message – it will not be opened.',
    'Absenderadresse:': 'Sender address:',
    'Ein Anhang ist ein Archiv mit Passwort – so umgehen Betrüger Virenscanner.': 'An attachment is a password-protected archive – that is how fraudsters get past virus scanners.',
    'Ein Anhang ist ein Programm. Nicht öffnen!': 'An attachment is a program. Do not open!',
    'Ein Anhang ist eine Webseite – oft eine gefälschte Anmeldeseite.': 'An attachment is a web page – often a fake login page.',
    'Ein Anhang ist in Wahrheit ein Programm. Nicht öffnen!': 'An attachment is really a program. Do not open!',
    'Ein Anhang tarnt sich mit einer doppelten Endung als harmlose Datei. Nicht öffnen!': 'An attachment disguises itself as a harmless file with a double extension. Do not open!',
    'Ein Archiv im Anhang enthält Programme. Nicht öffnen!': 'An archive in the attachments contains programs. Do not open!',
    'Ein Archiv im Anhang enthält riskante Dateien.': 'An archive in the attachments contains risky files.',
    'Ein Link enthält Sonderzeichen, die bekannten Buchstaben zum Verwechseln ähnlich sehen.': 'A link contains special characters that look confusingly like well-known letters.',
    'Ein Link führt zu einer bloßen Zahlenadresse statt zu einem Firmennamen – seriöse Firmen machen das nicht.': "A link leads to a bare numeric address instead of a company name – reputable companies don't do that.",
    'Ein Link ist gekürzt – wohin er führt, sieht man erst nach dem Klick.': 'A link is shortened – where it leads is only visible after clicking.',
    'Ein Link ist so gebaut, dass er auf den ersten Blick wie eine bekannte Adresse aussieht, aber woanders hinführt.': 'A link is built to look like a well-known address at first glance, but leads elsewhere.',
    'Ein Link würde etwas anderes als eine Webseite öffnen.': 'A link would open something other than a web page.',
    'Ein Link zeigt eine andere Adresse an, als er tatsächlich öffnet – ein typischer Trick, um auf gefälschte Seiten zu locken.': 'A link shows a different address than it actually opens – a typical trick to lure you to fake pages.',
    'Ein Link zeigt eine andere Adresse an, als er tatsächlich öffnet.': 'A link shows a different address than it actually opens.',
    "Ein Link zeigt eine andere Adresse an, als er öffnet – meist harmlos (Klick-Zählung oder Link-Schutz), aber prüfe das Ziel, bevor du etwas eingibst.":
        "A link shows a different address than it opens – usually harmless (click counting or link protection), but check the target before you enter anything.",
    'Ein Office-Anhang enthält Makros (kleine Programme). Makros nie aktivieren!': 'An Office attachment contains macros (small programs). Never enable macros!',
    'Einfach': 'Simple',
    'Einfach – Ampel, echte Absenderadresse, Erklärungen in Alltagssprache': 'Simple – traffic light, real sender address, plain-language explanations',
    'Einfache Ansicht mit Ampel und Erklärungen – ein/aus': 'Simple view with traffic light and explanations – on/off',
    'Eingaben würden unverschlüsselt übertragen.': 'Input would be sent unencrypted.',
    'Experte': 'Expert',
    'Experte – alle Prüfergebnisse, Header, DKIM/SPF/DMARC im Detail': 'Expert – all check results, headers, DKIM/SPF/DMARC in detail',
    'Der Absendername nennt': 'The sender name says',
    '– die Adresse gehört aber zu': '– but the address belongs to',
    'Der Absendername nennt MusterPay – die Adresse gehört aber zu musterpay-service.example, keiner bekannten Domain von MusterPay.':
        'The sender name says MusterPay – but the address belongs to musterpay-service.example, none of the known domains of MusterPay.',
    'In der einfachen Ansicht:': 'In the simple view:',
    'Link prüfen': 'Check link',
    "Links in Mails": "Links in messages", "Vor dem Öffnen von Links nachfragen": "Ask before opening links",
    "Die Abfrage zeigt, wohin ein Link wirklich führt. „Nur bei auffälligen“ fragt bei Warnungen, bei roter Ampel und bei Links, die die App nicht prüfen konnte. „Aus“ öffnet jeden Link sofort, auch auffällige.":
        "The question shows where a link really leads. “Only for suspicious ones” asks when there is a warning, when the traffic light is red and for links the app could not check. “Off” opens every link at once, suspicious ones too.",
    "Bei allen Links (empfohlen)": "For all links (recommended)", "Nur bei auffälligen": "Only for suspicious ones",
    "Links von bestätigten Adressbuchkontakten direkt öffnen": "Open links from confirmed address book contacts directly",
    "Nur wenn die Mail wie gewohnt bestätigt und der Link unauffällig ist.": "Only if the message is authenticated as usual and nothing is suspicious about the link.",
    "Links in der Expertenansicht deaktivieren": "Switch off links in the expert view",
    "Ein Klick auf einen Link öffnet dort nichts – sicherer beim Untersuchen verdächtiger Mails.":
        "Clicking a link opens nothing there – safer when examining suspicious messages.",
    'Mehr erfahren': 'Learn more',
    'Passt die Adresse zum angeblichen Absender? Im Zweifel nicht öffnen, sondern die Seite selbst über ein Lesezeichen oder die Suche aufrufen – und nie Passwörter oder Kontodaten über Links aus Mails eingeben.': 'Does the address match the supposed sender? If in doubt, do not open it – go to the site yourself via a bookmark or a search, and never enter passwords or bank details via links from e-mails.',
    'Seite öffnen': 'Open page',
    'Technische Details anzeigen': 'Show technical details',
    'Technische Reiter nur auf Wunsch zeigen': 'Show technical tabs only on request',
    'Trotzdem öffnen': 'Open anyway',
    'Umschalten geht jederzeit über „Einfach“ über der Mail-Liste oder in den Einstellungen.': 'You can switch any time with “Simple” above the message list or in the settings.',
    'Unauffällig': 'Looks fine',
    'Vollständige Adresse:': 'Full address:',
    'Vorsicht': 'Caution',
    'Vorsichtig: Absender ohne Bestätigung (DMARC) gelb statt grün': 'Cautious: senders without confirmation (DMARC) yellow instead of green',
    'Wahrscheinlich Betrug': 'Probably fraud',
    'Wie soll die App Mails anzeigen?': 'How should the app show messages?',
    'Wird noch geprüft': 'Being checked',
    'Zurück zur Mail': 'Back to the message',
    'auffällig': 'suspicious',
    'bekannt': 'known',
    'gefährlich – nicht öffnen': 'dangerous – do not open',
    'Absender bestätigt: Die Mail stammt von {org}.': 'Sender confirmed: the message comes from {org}.',
    'DMARC bestanden – die Mail trägt ein gültiges Siegel (DKIM) von {org}.': 'DMARC passed – the message carries a valid seal (DKIM) of {org}.',
    'DMARC bestanden – der einliefernde Server ist von {org} freigegeben (SPF).': 'DMARC passed – the delivering server is authorised by {org} (SPF).',
    'DMARC bestanden – gültiges Siegel (DKIM) und freigegebener Server (SPF).': 'DMARC passed – valid seal (DKIM) and authorised server (SPF).',
    'DMARC bestanden – die Absender-Domain hat die Mail bestätigt.': "DMARC passed – the sender's domain confirmed the message.",
    'Absender nicht bestätigt: Weder ein gültiges Siegel noch ein freigegebener Server bestätigt {org}.': 'Sender not confirmed: neither a valid seal nor an authorised server confirms {org}.',
    'DMARC nicht bestanden – {org} verlangt, solche Mails abzuweisen. Die Absenderadresse ist sehr wahrscheinlich gefälscht.': 'DMARC failed – {org} asks for such messages to be rejected. The sender address is very likely forged.',
    'DMARC nicht bestanden – die Absenderadresse kann gefälscht sein. Echte Mails scheitern selten, etwa nach einer Weiterleitung oder wenn die Domain ihre Versanddienste noch nicht eingetragen hat.': 'DMARC failed – the sender address may be forged. Genuine mail fails only occasionally, for example after forwarding or when the domain has not yet listed its mailing services.',
    'Der Absender lässt sich nicht sicher bestätigen.': 'The sender cannot be confirmed reliably.',
    'Die Domain veröffentlicht keine DMARC-Regel, oder die Prüfung war nicht möglich.': 'The domain publishes no DMARC policy, or the check was not possible.',
    "Du hast dieser Adresse schon geschrieben oder an mindestens zwei Tagen bestätigte Mails von ihr bekommen.":
        "You have written to this address before or received confirmed mail from it on at least two days.",
    'Neuer Absender, dessen Adresse {similar} zum Verwechseln ähnlich sieht.': 'New sender whose address looks confusingly similar to {similar}.',
    '{domain} ≠ {similar}': '{domain} ≠ {similar}',
    '{detail}': '{detail}',
    'Der Link zeigt „{shown}“ an, führt aber zu {host}.': 'The link shows “{shown}” but leads to {host}.',
    # setup wizard (phase 6d)
    "Schutz:": "Protection:",
    "Die App ist nicht geschützt, obwohl sie Postfächer verwaltet. Bitte unter „Schutz“ ein Passwort festlegen.": "The app is not protected although it manages mailboxes. Please set a password under “Protection”.",
    "Zum Schutz": "Go to protection",
    'Alles lässt sich später in den Einstellungen ändern; dort kann die Einrichtung auch erneut gestartet werden.': 'Everything can be changed later in the settings, where the setup can also be run again.',
    'Aufteilung': 'Layout',
    'Backup einrichten': 'Set up backup',
    'Backup einschalten': 'Turn on backup',
    'Backup in einen Ordner auf meinem Rechner (z. B. einen Cloud-Ordner)': 'Backup into a folder on my computer (e.g. a cloud folder)',
    'Backup:': 'Backup:',
    'Bitte bestätigen und die letzten 4 Zeichen des Passworts eintippen.': 'Please confirm and type the last 4 characters of the password.',
    'Code aus der App': 'Code from the app',
    'Code ungültig – Uhrzeit des Handys prüfen und erneut versuchen.': 'Invalid code – check the clock of your phone and try again.',
    'Code zum Abtippen:': 'Code to type in:',
    'Dein Backup-Passwort – jetzt im Passwortmanager speichern. Ohne dieses Passwort ist das Backup wertlos, es lässt sich nicht wiederherstellen.': 'Your backup password – store it in your password manager now. Without it the backup is worthless, it cannot be restored.',
    'Die Anmeldung ist bereits eingerichtet.': 'The login is already set up.',
    'Die App kann jede Nacht eine verschlüsselte Kopie aller Mails anlegen (7z mit AES-256). Sie lässt sich auch ohne diese App öffnen – mit dem Backup-Passwort.': 'The app can create an encrypted copy of all messages every night (7z with AES-256). It can be opened without this app – with the backup password.',
    'Die App verarbeitet fremde, womöglich bösartige Mails und – je nach Nutzung – deine Postfächer. Ein Passwort verhindert, dass andere sie benutzen.': 'The app processes foreign, possibly malicious messages and – depending on use – your mailboxes. A password keeps others from using it.',
    'Die Einrichtung dauert ein paar Minuten. Alles lässt sich später in den Einstellungen ändern.': 'The setup takes a few minutes. Everything can be changed later in the settings.',
    'Die erste Synchronisation großer Postfächer dauert eine Weile – der Fortschritt steht auf der Seite Status.': 'The first sync of large mailboxes takes a while – progress is shown on the Status page.',
    'Diese Wiederherstellungscodes helfen, falls das Handy verloren geht. Jeder funktioniert einmal. Jetzt in den Passwortmanager kopieren oder ausdrucken – sie werden nicht wieder angezeigt.': 'These recovery codes help if your phone gets lost. Each works once. Copy them into your password manager or print them now – they are not shown again.',
    'Drei Spalten (Ordner, Liste, Mail)': 'Three columns (folders, list, message)',
    'Einen Passkey (Fingerabdruck, Gesichtserkennung oder Geräte-PIN) kannst du später unter Einstellungen → Sicherheit hinzufügen.': 'You can add a passkey (fingerprint, face or device PIN) later under Settings → Security.',
    'Einfach, aber nur so gut wie das Passwort.': 'Simple, but only as good as the password.',
    'Einmalcode eingerichtet.': 'One-time code set up.',
    'Einrichtung': 'Setup',
    'Einrichtung erneut ausführen': 'Run setup again',
    'Externe Inhalte (Bilder, Tracking-Pixel) blockieren – empfohlen': 'Block remote content (images, tracking pixels) – recommended',
    'Fertig': 'Done',
    'Fertig eingerichtet': 'All set',
    'Füge die Postfächer hinzu, die die App prüfen soll. Der Anbieter wird aus der Adresse erkannt; „Verbindung testen“ prüft die Anmeldung, bevor gespeichert wird.': 'Add the mailboxes the app should check. The provider is detected from the address; “Test connection” checks the login before saving.',
    'Hochgeladene Mails automatisch löschen nach (Tagen, 0 = nie)': 'Delete uploaded messages automatically after (days, 0 = never)',
    'Ich habe das Passwort sicher gespeichert': 'I have stored the password safely',
    'Ich habe die Codes gespeichert': 'I have stored the codes',
    'Los geht’s': "Let's go",
    'Mail unter der Liste': 'Message below the list',
    'Mail-Client': 'Mail client',
    'Einzelne Mails hochladen und prüfen – ganz ohne Postfach.': 'Upload and check single messages – no mailbox needed.',
    'Nur analysieren': 'Analysis only',
    'Nur sinnvoll, wenn außer dir niemand an diesen Rechner kommt. Die App ist ohnehin nur von hier erreichbar.': 'Only sensible if nobody but you uses this computer. The app can only be reached from here anyway.',
    'Nutzung': 'Use',
    'Nutzung:': 'Use:',
    'Ohne Backup weiter': 'Continue without backup',
    'Ohne Schutz geht es nur bei „Nur analysieren“ und Aufruf über localhost.': 'No protection is only possible with “Analysis only” and access via localhost.',
    'Backup-Passwort': 'Backup password',
    'Backup-Passwort ändern': 'Change backup password',
    'Backup-Passwort ändern? Alle Archive werden beim nächsten Lauf mit dem neuen Passwort neu geschrieben.': 'Change the backup password? All archives are rewritten with the new password in the next run.',
    'Eigenes Backup-Passwort speichern? Deine Archive werden beim nächsten Lauf neu geschrieben.': 'Save your own backup password? Your archives are rewritten in the next run.',
    'Mindestens 16 Zeichen. Zuerst im Passwortmanager speichern, dann hier eintragen.': 'At least 16 characters. Store it in your password manager first, then enter it here.',
    'Passwort wiederholen': 'Repeat password',
    'gesetzt': 'set',
    'noch keines': 'none yet',
    'Bitte ein Passwort eingeben.': 'Please enter a password.',
    'Der zweite Faktor ist noch nicht fertig eingerichtet – abschließen oder eine andere Schutzstufe wählen.': 'The second factor is not set up completely yet – finish it or choose another protection level.',
    'Postfächer lesen': 'Read mailboxes',
    'Postfächer lesen, aufräumen (Archiv, Spam, Papierkorb) und Mails schreiben.': 'Read and tidy up mailboxes (archive, junk, trash) and write messages.',
    'Postfächer verbinden': 'Connect mailboxes',
    'Postfächer:': 'Mailboxes:',
    'Scanne den QR-Code mit einer Authenticator-App oder deinem Passwortmanager und gib den angezeigten Code ein.': 'Scan the QR code with an authenticator app or your password manager and enter the code shown.',
    'Schritte': 'Steps',
    'Schutz': 'Protection',
    'Schutz der App': 'Protecting the app',
    'Senden:': 'Sending:',
    'Sicherheit ansehen': 'View security',
    'So lassen und weiter': 'Keep and continue',
    'Später – weiter': 'Later – continue',
    'Standardmäßig landet das Backup im Docker-Volume „backup“. Für einen Ordner auf deinem Rechner in der compose.yaml beim Dienst „app“ die Zeile mit /backup ersetzen und neu starten:': 'By default the backup goes into the Docker volume “backup”. For a folder on your computer replace the /backup line of the “app” service in compose.yaml and restart:',
    'Wie oben, dazu eigene Postfächer nur lesend verbinden – andere Mail-Programme und das Handy bleiben unberührt.': 'As above, plus your own mailboxes connected read-only – other mail apps and your phone stay untouched.',
    'Willkommen': 'Welcome',
    'Willkommen bei mail-analyzer': 'Welcome to mail-analyzer',
    'Windows: z. B. "C:/Users/DEIN-NAME/OneDrive/MailBackup:/backup". Danach: docker compose up -d': 'Windows: e.g. "C:/Users/YOUR-NAME/OneDrive/MailBackup:/backup". Then: docker compose up -d',
    'Wofür möchtest du mail-analyzer nutzen?': 'What do you want to use mail-analyzer for?',
    'Zur Kontrolle: die letzten 4 Zeichen': 'To check: the last 4 characters',
    'Zusätzlich ein Code aus einer Authenticator-App. Passkeys lassen sich später ergänzen.': 'Plus a code from an authenticator app. Passkeys can be added later.',
    'an': 'on',
    'empfohlen': 'recommended',
    'mail-analyzer zeigt, ob eine E-Mail echt ist: Absender, Signaturen (DKIM, SPF, DMARC), Weg durchs Internet und typische Phishing-Tricks. Alle Daten bleiben auf diesem Rechner.': 'mail-analyzer shows whether an e-mail is genuine: sender, signatures (DKIM, SPF, DMARC), its path through the internet and typical phishing tricks. All data stays on this computer.',
    'Passwort + Einmalcode': 'Password + one-time code',
    'Nur Passwort': 'Password only',
    'Kein Schutz': 'No protection',
    'Ich habe das Passwort sicher gespeichert ': 'I have stored the password safely',
    # accounts in the app (phase 6c)
    'Absendername': 'Sender name',
    'Aktiv (synchronisieren)': 'Active (synchronise)',
    'Anbieter': 'Provider',
    'Anderer Anbieter': 'Other provider',
    'Anmeldung': 'Login',
    'Anzeigename in der Seitenleiste': 'Name in the sidebar',
    'Nach Namen sortieren': 'Sort by name', 'Nach oben': 'Move up', 'Nach unten': 'Move down',
    'Reihenfolge wie in der Seitenleiste – mit den Pfeilen auf den Karten ändern. Für neue Mails ist das erste Postfach, das senden kann, als Absender vorausgewählt.':
        'Order as in the sidebar – change it with the arrows on the cards. For new messages the first mailbox that can send is preselected as the sender.',
    'App': 'App',
    'App-Passwort nötig (Google-Konto → Sicherheit → Bestätigung in zwei Schritten → App-Passwörter).': 'App password required (Google account → Security → 2-Step Verification → App passwords).',
    'App-spezifisches Passwort von account.apple.com nötig.': 'App-specific password from account.apple.com required.',
    'Bearbeiten': 'Edit',
    'Beim Öffnen als gelesen markieren': 'Mark as read when opened',
    'Bisher nur für bereits getestete Anbieter möglich. Braucht „Lesen und aufräumen“, weil die App die gesendete Mail in „Gesendet“ ablegt.': 'So far only possible for providers that have been tested. Needs “read and tidy up” because the app stores the sent message in “Sent”.',
    'Das Passwort des Postfachs.': 'The mailbox password.',
    'Das Passwort im Passwortmanager aufbewahren – ohne es lässt sich das Backup nicht öffnen. Der Zielordner muss ein eingebundener Ordner sein, sonst geht das Backup mit dem Container verloren. Fortschritt und Wiederherstellungstest: Seite Status.': 'Keep the password in your password manager – the backup cannot be opened without it. The target folder must be a mounted folder, otherwise the backup is lost with the container. Progress and restore test: Status page.',
    'Das Passwort wird verschlüsselt in der Datenbank gespeichert.': 'The password is stored encrypted in the database.',
    'Die vollständige Adresse als Benutzername; IMAP ggf. in den Einstellungen freischalten.': 'The full address as user name; enable IMAP in the settings if needed.',
    'Dieses Postfach steht auch in config.yaml – solange es dort steht, gilt die Datei. Diese Kopie wird wirksam, sobald es aus config.yaml entfernt ist.': 'This mailbox is also in config.yaml – as long as it is there, the file applies. This copy takes effect once it is removed from config.yaml.',
    'E-Mail-Adresse / Benutzername': 'Email address / user name',
    'Funktionen': 'Features',
    'GMX': 'GMX',
    'IMAP-Server': 'IMAP server',
    'IONOS': 'IONOS',
    'Im Backup sichern': 'Include in backup',
    'IMAP-Zugriff vorher im Webmail unter Einstellungen → POP3/IMAP Abruf erlauben.': 'First allow IMAP access in the webmail under Settings → POP3/IMAP.',
    'In die App übernehmen': 'Move into the app',
    'Postfach samt Passwort in die App übernehmen? Danach kann es aus config.yaml und .env entfernt werden.': 'Copy the mailbox including its password into the app? Afterwards it can be removed from config.yaml and .env.',
    'Kopie bearbeiten': 'Edit copy',
    'Kopie in der App – gilt, sobald das Postfach aus config.yaml entfernt ist': 'Copy in the app – applies once the mailbox is removed from config.yaml',
    'Lesen und aufräumen – Archivieren, Spam, Papierkorb, Verschieben, Markieren': 'Read and tidy up – archive, junk, trash, move, flag',
    'Mails aus diesem Postfach senden': 'Send mail from this mailbox',
    'Mails hochladen und analysieren': 'Upload and analyse messages',
    'Mails schreiben und senden (für Postfächer, bei denen Senden eingeschaltet ist)': 'Write and send mail (for mailboxes with sending switched on)',
    'Neues Backup-Passwort': 'New backup password',
    'Noch kein Postfach eingerichtet – die App läuft nur zum Hochladen und Analysieren.': 'No mailbox set up yet – the app only uploads and analyses.',
    'Nur lesen – die App verändert nichts im Postfach': 'Read only – the app changes nothing in the mailbox',
    'Ordner auslassen (einer pro Zeile, * als Platzhalter)': 'Skip folders (one per line, * as wildcard)',
    'Port': 'Port',
    'Postfach': 'Mailbox',
    'Postfach aus der App entfernen? Bereits synchronisierte Mails bleiben im Archiv.': 'Remove the mailbox from the app? Messages already synchronised stay in the archive.',
    'Postfach bearbeiten': 'Edit mailbox',
    'Postfach entfernen': 'Remove mailbox',
    'Postfach hinzufügen': 'Add mailbox',
    'Rückgängig-Frist beim Senden (Sekunden)': 'Undo period when sending (seconds)',
    'STARTTLS (Port 143)': 'STARTTLS (port 143)',
    'Senden ist in den Einstellungen unter „Funktionen“ noch ausgeschaltet.': 'Sending is still switched off in the settings under “Features”.',
    'Server, Port und Verschlüsselung beim Anbieter nachsehen.': 'Look up server, port and encryption at your provider.',
    'Signatur': 'Signature',
    'TLS (Port 993)': 'TLS (port 993)',
    'Täglich um': 'Daily at',
    'Verbindung testen': 'Test connection',
    'Verschlüsseltes Backup aller Postfächer (7z, auch ohne diese App lesbar)': 'Encrypted backup of all mailboxes (7z, readable without this app)',
    'Verschlüsselung': 'Encryption',
    'Verwaltet in': 'Managed in',
    'WEB.DE': 'WEB.DE',
    'Zielordner (im Container)': 'Target folder (in the container)',
    'Zugriff': 'Access',
    'aus (Funktion Senden)': 'off (feature “send”)',
    'gelesen beim Öffnen': 'read when opened',
    'gespeichert – leer lassen': 'stored – leave empty',
    'iCloud': 'iCloud',
    'inaktiv': 'inactive',
    'lesen + aufräumen': 'read + tidy up',
    'mail.com': 'mail.com',
    'mindestens 16 Zeichen': 'at least 16 characters',
    'unverändert lassen': 'leave unchanged',
    'z. B. Privat': 'e.g. Private',
    # upload mode (phase 6b)
    '0 = nicht automatisch löschen. Gilt nur für hochgeladene Mails, nicht für Mails aus Postfächern.': '0 = do not delete automatically. Applies to uploaded messages only, not to messages from mailboxes.',
    "Alle hochgeladenen Mails löschen? Das lässt sich nicht rückgängig machen.": "Delete all uploaded messages? This cannot be undone.",
    'Alle hochgeladenen Mails löschen': 'Delete all uploaded messages',
    'Analysieren': 'Analyse',
    'Angehängte Mail analysieren': 'Analyse attached message',
    'Automatisch löschen nach (Tagen)': 'Delete automatically after (days)',
    'Datei auswählen …': 'Choose file …',
    'Derzeit gespeichert:': 'Currently stored:',
    'Die Mails bleiben auf diesem Rechner. Für die Prüfung von DKIM, SPF und DMARC fragt die App öffentliche DNS-Einträge ab.': 'The messages stay on this computer. To check DKIM, SPF and DMARC the app looks up public DNS records.',
    'Diese Mail enthält': 'This message contains',
    'Eingefügter Text kann Zeilenumbrüche verlieren – dann schlägt die DKIM-Prüfung fehl, obwohl die Mail echt ist. Für ein sicheres Ergebnis die Mail als Datei speichern.': 'Pasted text can lose line breaks – DKIM then fails even though the message is genuine. For a reliable result save the message as a file.',
    'Webmailer': 'Webmail', 'jeder Anbieter mit IMAP': 'any provider with IMAP',
    'Mailprogramm': 'Mail program',
    'Genannte Marken und Produktnamen gehören ihren Inhabern; mail-analyzer steht in keiner Verbindung zu ihnen.':
        'Trademarks and product names mentioned belong to their owners; mail-analyzer is not affiliated with them.',
    'Mail aus der Liste direkt in dieses Fenster ziehen – oder in der Mail „Sichern unter“ bzw. „Speichern als“ wählen und als Datei im Rohformat (.eml) speichern.':
        'Drag the message from the list straight into this window – or choose “Save as” in the message and save it as a raw file (.eml).',
    'Schritt für Schritt für einzelne Mailprogramme (Hilfe)': 'Step by step for individual mail programs (help)',
    'Gmail': 'Gmail',
    'Hochgeladene Mails': 'Uploaded messages',
    'Hochgeladene Mails werden nach': 'Uploaded messages are deleted automatically after',
    'In der Mail „Quelltext“ bzw. „Nachrichtenquelle anzeigen“ öffnen, alles kopieren und hier einfügen.': 'Open “view source” / “show original” in the message, copy everything and paste it here.',
    'Kompletten Quelltext der Mail hier einfügen (beginnt meist mit Received: oder Return-Path:)': 'Paste the complete source of the message here (usually starts with Received: or Return-Path:)',
    'Mail hierher ziehen': 'Drop a message here',
    'Mail hochladen': 'Upload message',
    'Mails hier ablegen zur Analyse (.eml, .mbox, .zip)': 'Drop messages here to analyse them (.eml, .mbox, .zip)',
    'Mails zur Analyse hochladen: .eml, .mbox, .zip (oder auf das Fenster ziehen)': 'Upload messages for analysis: .eml, .mbox, .zip (or drag them onto the window)',
    'Quelltext einfügen': 'Paste message source',
    'Tagen automatisch gelöscht (änderbar in den Einstellungen).': 'days (can be changed in the settings).',
    'Unterstützt: .eml, .mbox und .zip mit Mails darin. Quelltext einfügen geht auch: einfach ⌘V bzw. Strg+V drücken.': 'Supported: .eml, .mbox and .zip containing messages. Pasting the source works too: just press ⌘V or Ctrl+V.',
    'Weitergeleitete Verdachtsmail': 'Forwarded suspicious message',
    'Wie bekomme ich eine Mail als Datei?': 'How do I get a message as a file?',
    'Wurde die Mail „als Anhang“ weitergeleitet, die Weiterleitung hochladen – die App bietet dann an, die angehängte Mail direkt zu analysieren.': 'If the message was forwarded “as attachment”, upload the forward – the app then offers to analyse the attached message directly.',
    'angehängte Mail(s) – z. B. eine als Anhang weitergeleitete Verdachtsmail.': 'attached message(s) – e.g. a suspicious message forwarded as an attachment.',
    'hochgeladene Mail(s) gelöscht.': 'uploaded message(s) deleted.',
    # ---- multi-user
    "Benutzername": "User name",
    " oder ": " or ",
    "1. Passwort": "1. Password",
    "2. Zweiter Faktor": "2. Second factor",
    "3. Fertig": "3. Done",
    "Admin": "Admin",
    "Angemeldet als": "Logged in as",
    "Anlegen und Einladungslink erzeugen": "Create and generate invitation link",
    "Anmeldung zurücksetzen": "Reset login",
    "Anzeigename": "Display name",
    "Benutzer": "Users",
    "Rolle::Benutzer": "User",
    "Spalte::Mails": "Messages",
    "Benutzer gelöscht": "User deleted",
    "Benutzer hinzufügen": "Add user",
    # admin page "Brand detection" (K57)
    "Marken-Erkennung": "Brand detection",
    "Die Änderung gilt sofort für alle Benutzer.": "The change applies to all users at once.",
    "Nennt der Absendername eine bekannte Firma, prüft die App, ob die Adresse zu einer Domain dieser Firma gehört – sonst ist die Ampel rot. Die eingebauten Listen kommen mit jedem Update. Hier ergänzt du sie für alle Benutzer dieser Installation; Änderungen gelten sofort, auch für schon analysierte Mails.": "If the sender name names a well-known company, the app checks whether the address belongs to one of that company's domains – otherwise the traffic light is red. The built-in lists come with every update. Here you extend them for all users of this installation; changes apply at once, also to messages analysed earlier.",
    "Änderungen speichern? Sie gelten sofort für alle Benutzer.": "Save the changes? They apply to all users at once.",
    "Zuletzt geändert am {when} von {who}": "Last changed on {when} by {who}",
    "Deine Ergänzungen": "Your additions",
    "Eine Angabe je Zeile; Zeilen mit # am Anfang sind Notizen. Eine Domain gilt mit allen Subdomains.": "One entry per line; lines starting with # are notes. A domain includes all its subdomains.",
    "Domains ergänzen": "Add domains",
    "Weitere Domains einer eingebauten Marke, Format „Marke: domain1, domain2“. Mails von dort sind dann kein Markenmissbrauch mehr.": "More domains of a built-in brand, format “Brand: domain1, domain2”. Mail from there then no longer counts as brand abuse.",
    "Marke: newsletter.example, versand.example": "Brand: newsletter.example, shipping.example",
    "Eingebaute Domains abschalten": "Switch off built-in domains",
    "Gleiches Format, nur Domains aus der eingebauten Liste der Marke.": "Same format, only domains from the brand's built-in list.",
    "Marke: alte-domain.example": "Brand: old-domain.example",
    "Eingebaute Marken abschalten": "Switch off built-in brands",
    "Ein Name je Zeile, genau wie in der Liste unten. Für diese Marke warnt die App dann gar nicht mehr.": "One name per line, exactly as in the list below. The app then no longer warns about this brand at all.",
    "Eigene Marken": "Own brands",
    "Weitere Firmen, deren Namen Betrüger bei euch vortäuschen könnten – etwa der eigene Arbeitgeber oder die Hausbank. Format „Name: domain1, domain2“. Namen unter vier Buchstaben und Ziffern zählen nur in genau dieser Schreibweise als ganzes Wort.": "More companies whose names fraudsters might fake towards you – your employer or your bank, say. Format “Name: domain1, domain2”. Names with fewer than four letters and digits count only exactly as written, as a whole word.",
    "Beispiel GmbH: beispiel.example": "Example Ltd: example.example",
    "Systemadressen von Mail-Anbietern": "System addresses of mail providers",
    "Eine Adresse je Zeile. Auf den Postfach-Domains der Anbieter (Liste unten) kann jeder eine Adresse anlegen; als Absender der Marke zählen dort nur diese Adressen.": "One address per line. Anybody can create an address on the providers' mailbox domains (list below); only these addresses count there as the brand's sender.",
    "service@postfach-anbieter.example": "service@mailbox-provider.example",
    "Domains ohne Marken-Erkennung": "Domains without brand detection",
    "Eine Domain je Zeile, zum Beispiel interne Domains, deren Mails Firmennamen nennen dürfen. Die Prüfung entfällt für alle Benutzer – aber nur, wenn DMARC den Absender bestätigt; sonst könnte sich jeder als diese Domain ausgeben. In der Expertenansicht steht dann ein Hinweis.": "One domain per line, internal domains for example, whose messages may name companies. The check is switched off for all users – but only when DMARC confirms the sender; otherwise anybody could pose as that domain. The expert view then shows a note.",
    "intern.example": "internal.example",
    "Wirksame Liste": "Effective list",
    "Eingebaute und eigene Marken mit den Domains, die als Absender gelten. Ergänzte Domains sind markiert, abgeschaltete durchgestrichen.": "Built-in and own brands with the domains that count as their sender. Added domains are marked, switched-off ones struck through.",
    "Marke": "Brand",
    "Herkunft": "Origin",
    "ergänzt": "added",
    "abgeschaltet": "switched off",
    "eigene": "own",
    "eingebaut": "built in",
    "Eingebaute Regeln": "Built-in rules",
    "Postfach-Domains für Nutzer": "Mailbox domains for users",
    "Hier kann jeder eine Adresse anlegen. Die Domain selbst gilt deshalb nie als Domain einer Marke – nur ihre Subdomains und die Systemadressen.": "Anybody can create an address here. The domain itself therefore never counts as a brand's domain – only its subdomains and the system addresses.",
    "Eingebaute Systemadressen": "Built-in system addresses",
    "Namensschemata": "Naming schemes",
    "Marken mit sehr vielen eigenen Domains (regionale Banken): Eine vom Absender bestätigte Domain nach diesem Schema ergibt einen Hinweis (gelb), solange dir die Domain noch unbekannt ist. Mit einem Lockwort wie „sicherheit“ oder „login“ im Namen gilt das Schema nicht. Einzelne Domains trägst du oben unter „Domains ergänzen“ ein.": "Brands with a great many domains of their own (regional banks): a confirmed sender domain that follows this scheme gives a note (yellow) as long as the domain is new to you. With a lure word such as “sicherheit” or “login” in the name the scheme doesn't apply. Enter single domains above under “Add domains”.",
    "Marken-Erkennung für diese Domain abgeschaltet (Einstellung des Admins)": "Brand detection switched off for this domain (admin setting)",
    "„{d}“ ist keine gültige Domain": "“{d}” is not a valid domain",
    "{brand}: „{d}“ ist keine gültige Domain": "{brand}: “{d}” is not a valid domain",
    "{brand}: „{d}“ ist eine Postfach-Domain für Nutzer – dafür eine Systemadresse eintragen": "{brand}: “{d}” is a mailbox domain for users – enter a system address instead",
    "„{d}“ ist eine Postfach-Domain für Nutzer – dort kann jeder eine Adresse anlegen": "“{d}” is a mailbox domain for users – anybody can create an address there",
    "„{line}“: Format „Marke: domain1, domain2“": "“{line}”: format “Brand: domain1, domain2”",
    "„{name}“ ist keine eingebaute Marke": "“{name}” is not a built-in brand",
    "„{name}“ ist schon eingebaut – Domains dort ergänzen": "“{name}” is built in already – add domains there",
    "{brand}: „{d}“ ist keine eingebaute Domain der Marke": "{brand}: “{d}” is not a built-in domain of the brand",
    "„{name}“: der Name ist zu kurz": "“{name}”: the name is too short",
    "„{name}“: mindestens eine Domain angeben": "“{name}”: enter at least one domain",
    "„{a}“ ist keine gültige Adresse": "“{a}” is not a valid address",
    "„{a}“: Systemadressen gibt es nur auf Postfach-Domains für Nutzer": "“{a}”: system addresses exist only on mailbox domains for users",
    "Benutzer mit allen Daten löschen": "Delete user with all data",
    "Benutzer richten ihre Postfächer nach der Anmeldung selbst ein. Admins verwalten zusätzlich Benutzer, Funktionen, Backup und Schutzstufe – fremde Mails sehen auch sie nicht.": "Users set up their own mailboxes after logging in. Admins also manage users, features, backup and the protection level – they do not see other users' mail either.",
    "Codes anzeigen und anmelden": "Show codes and log in",
    "Deaktivieren": "Disable",
    "Dein Benutzername:": "Your user name:",
    "Die Anmeldung ist eingerichtet. Im nächsten Schritt bekommst du Wiederherstellungscodes für den Fall, dass das Gerät mit dem zweiten Faktor fehlt.": "Your login is set up. Next you get recovery codes in case the device with the second factor is missing.",
    "Dieser Einladungslink ist abgelaufen, wurde schon benutzt oder ist falsch. Bitte um einen neuen Link.": "This invitation link has expired, was already used or is wrong. Please ask for a new link.",
    "Einladung ungültig": "Invalid invitation",
    "Einladungslink": "Invitation link",
    "Lege jetzt fest, wie du dich anmeldest – Passwort und ein zweiter Faktor.": "Now choose how you log in – a password and a second factor.",
    "Letzte Anmeldung": "Last login",
    "Neuen Einladungslink erzeugen": "Generate new invitation link",
    "Noch einzurichten:": "Still to set up:",
    "Rolle": "Role",
    "Verwalten": "Manage",
    "Weitere Personen können diese Installation mit eigenen Postfächern nutzen. Jeder sieht nur die eigenen Mails, Kontakte, Tags und Einstellungen – auch Admins sehen fremde Mails hier nicht.": "Other people can use this installation with their own mailboxes. Everyone only sees their own mail, contacts, tags and settings – admins do not see other users' mail here either.",
    "Willkommen – mail-analyzer": "Welcome – mail-analyzer",
    "Zum Löschen Benutzernamen eintippen": "Type the user name to delete",
    "Zur Anmeldung": "To the login",
    "Zur Sicherheit": "To security",
    "deaktiviert": "disabled",
    "die bisherige Anmeldung wurde gelöscht": "the previous login was deleted",
    "du": "you",
    "eingeladen": "invited",
    "ohne Anmeldung": "no login",
    "und": "and",
    "z. B. Mama": "e.g. Mum",
    "z. B. mama": "e.g. mum",
    "Einladungslink für {name}": "Invitation link for {name}",
    "Wird nur jetzt angezeigt und gilt {days} Tage, einmalig. Am besten persönlich oder über einen vertraulichen Weg weitergeben. Wer ihn öffnet, legt Passwort und zweiten Faktor fest.": "Shown only now and valid for {days} days, once. Best passed on in person or over a confidential channel. Whoever opens it sets a password and a second factor.",
    "Willkommen, {name}": "Welcome, {name}",
    "Weiter: eigenes Postfach einrichten": "Next: set up your own mailbox",
    "Nur für Admins": "Admins only",
    "Mit mehreren Benutzern gilt: Passwort und zweiter Faktor.": "With several users: password and a second factor.",
    "Bitte zuerst Benutzername und Passwort eingeben": "Please enter user name and password first",
    "Zum Löschen den Benutzernamen eintippen": "Type the user name to delete it",
    "Das eigene Konto lässt sich nicht löschen": "You cannot delete your own account",
    "Die eigenen Admin-Rechte lassen sich nicht selbst entziehen": "You cannot remove your own admin rights",
    "Der erste Admin bleibt Admin": "The first admin stays admin",
    "Der erste Admin kann nicht deaktiviert werden": "The first admin cannot be disabled",
    "Der erste Admin kann nicht gelöscht werden": "The first admin cannot be deleted",
    "Die Anmeldung des ersten Admins wird unter Sicherheit verwaltet": "The first admin's login is managed under Security",
    "Benutzer nicht gefunden": "User not found",
    "Unbekannte Rolle": "Unknown role",
    "Es fehlt noch ein Anmeldefaktor.": "A login factor is still missing.",
    "Benutzername: 2–32 Zeichen, Kleinbuchstaben, Ziffern, Punkt, Binde- oder Unterstrich": "User name: 2–32 characters, lower-case letters, digits, dot, hyphen or underscore",
    "Zuerst unter Einstellungen → Sicherheit eine Anmeldung mit Passwort und zweitem Faktor einrichten – sie gilt dann für alle Benutzer.": "First set up a login with password and second factor under Settings → Security – it then applies to all users.",
    "Anfragen pro Benutzer und Tag": "requests per user and day",
    "Für alle Benutzer freigeben (der Schlüssel bleibt verborgen; es gilt das Tageslimit für geteilte Anbieter)": "Share with all users (the key stays hidden; the daily limit for shared providers applies)",
    "Geteilte Anbieter heute:": "Shared providers today:",
    "Geteilte Anbieter: höchstens": "Shared providers: at most",
    "MCP für diese Installation erlauben (alle Benutzer)": "Allow MCP for this installation (all users)",
    "MCP ist für diese Installation abgeschaltet – das kann nur ein Admin ändern.": "MCP is switched off for this installation – only an admin can change that.",
    "MCP-Zugriff auf meine Mails erlauben": "Allow MCP access to my mail",
    "beim Admin": "held by the admin",
    "für alle Benutzer geteilt": "shared with all users",
    "geteilt vom Admin": "shared by the admin",
    "Geteilte Anbieter: {used} von {limit} Anfragen heute": "Shared providers: {used} of {limit} requests today",
    "Nur für eigene Anbieter": "Only for your own providers",
    "Das Backup ist für diese Installation abgeschaltet.": "Backup is switched off for this installation.",
    "Eigenes Backup-Passwort (optional)": "Own backup password (optional)",
    "Ein Admin sichert alle Postfächer täglich verschlüsselt. Deine landen im Backup-Ordner unter:": "An admin backs up all mailboxes daily, encrypted. Yours end up in the backup folder under:",
    "Ein Admin sichert deine Postfächer täglich verschlüsselt. Eigenes Passwort:": "An admin backs up your mailboxes daily, encrypted. Own password:",
    "Einstellungen → Backup": "Settings → Backup",
    "Meine Postfächer": "My mailboxes",
    "Mit eigenem Passwort öffnet die Archive deiner Postfächer nur, wer es kennt. Ein Admin sieht es in der App nicht; wer den Rechner der App betreibt, kann es aus der Datenbank und dem Schlüssel der App gewinnen. Ohne Passwort sind deine Mails im Backup verloren, also im Passwortmanager aufbewahren. Nach einer Änderung werden deine Archive beim nächsten Lauf neu geschrieben.": "With an own password only those who know it open the archives of your mailboxes. An admin does not see it in the app; whoever runs the computer of the app can get it from the database and the app key. Without it your mail in the backup is lost, so keep it in a password manager. After a change your archives are rewritten on the next run.",
    "eigenes Passwort entfernen (dann gilt wieder das Passwort der Installation)": "remove own password (the installation's password applies again)",
    "Backup-Passwort: mindestens 16 Zeichen": "Backup password: at least 16 characters",
    "Darstellung übernommen.": "Display settings taken over.",
    "Enthält Absenderadressen und Namen deiner Kontakte – vertraulich behandeln.": "Contains sender addresses and names of your contacts – treat it as confidential.",
    "Es wird nur ergänzt: Vorhandene Tags, Suchen und Kontaktadressen bleiben unverändert.": "Only adds: existing tags, searches and contact addresses stay unchanged.",
    "Export & Import": "Export & import",
    "Exportdatei": "Export file",
    "Exportdatei herunterladen": "Download export file",
    "Exportieren": "Export",
    "Zum Mitnehmen in eine andere Installation: Tags, gespeicherte Suchen, Kontakte mit ihren Erwartungen und die Darstellung als eine Datei. Die Mails selbst kommen wieder vom Mailserver; Tags werden ihnen über die Message-ID wieder zugeordnet.": "To take along to another installation: tags, saved searches, contacts with their expectations and the display settings as one file. The mails themselves come again from the mail server; tags are put back on them by their Message-ID.",
    "auch die Darstellung übernehmen (ersetzt die aktuelle)": "also take over the display settings (replaces the current ones)",
    "Übernommen: {tags} Tags ({tagged} Zuordnungen), {searches} Suchen, {contacts} Kontakte mit {addresses} Adressen. Schon vorhanden und übersprungen: {skipped}.": "Taken over: {tags} tags ({tagged} assignments), {searches} searches, {contacts} contacts with {addresses} addresses. Already there and skipped: {skipped}.",
    "Das ist keine Exportdatei von mail-analyzer.": "This is not a mail-analyzer export file.",
    "Die Exportdatei stammt aus einer neueren Version – bitte zuerst aktualisieren.": "The export file comes from a newer version – please update first.",
    "Datei zu groß (höchstens 20 MB)": "File too large (at most 20 MB)",
}


# texts that carry a variable part after a fixed German prefix
EN.update({
    "Anmeldung am Mailserver fehlgeschlagen": "Sign-in at the mail server failed",
    "TLS-Verbindung zum Mailserver fehlgeschlagen": "TLS connection to the mail server failed",
    "Mailserver antwortet nicht (Zeitüberschreitung)": "Mail server does not answer (timeout)",
    "Mailserver nicht erreichbar": "Mail server not reachable",
    "Mailserver-Aktion fehlgeschlagen": "Mail server action failed",
    "Kein Backup-Passwort gesetzt": "No backup password set",
    "7-Zip (7z) nicht gefunden": "7-Zip (7z) not found",
    "Server nicht erreichbar – Verbindung prüfen": "Server not reachable – check the connection",
})

EN.update({  # settings pages, rows and groups (SR3 follow-up: settings rework)
    "7z mit AES-256 – auch ohne diese App zu öffnen.": "7z with AES-256 – opens without this app as well.",
    "Ablageort": "Location",
    "Alle Prüfergebnisse, Header, DKIM/SPF/DMARC im Detail": "All check results, headers, DKIM/SPF/DMARC in detail",
    "Ampel, echte Absenderadresse, Erklärungen in Alltagssprache": "Traffic light, real sender address, explanations in everyday language",
    "Antworten erscheinen unter der ersten Mail einer Unterhaltung.": "Replies appear below the first message of a conversation.",
    "Bilder und Schriften aus dem Internet werden erst auf Klick geladen – der Absender erfährt sonst, wann du die Mail öffnest.": "Images and fonts from the internet load only on a click – otherwise the sender learns when you open the message.",
    "Cloud oder lokales Modell": "Cloud or local model",
    "Darstellung, Funktionen und Backup-Einstellungen bekommen wieder die Werte aus der Konfigurationsdatei.": "Display, features and backup settings get the values from the configuration file again.",
    "Das Passwort im Passwortmanager aufbewahren – ohne es lässt sich das Backup nicht öffnen. Der Zielordner muss ein eingebundener Ordner sein, sonst geht das Backup mit dem Container verloren.": "Keep the password in your password manager – the backup cannot be opened without it. The target folder must be a mounted folder, otherwise the backup is lost with the container.",
    "Datenschutz beim Lesen": "Privacy while reading",
    "Eine KI kann deine Mails durchsuchen und auswerten – im Assistenten der App oder über MCP in einem KI-Programm. Immer nur lesend: Sie kann nichts senden, verschieben, löschen oder einstellen.": "An AI can search and evaluate your mail – in the app's assistant or through MCP in an AI program. Always read-only: it cannot send, move, delete or change settings.",
    "Für Postfächer, bei denen Senden eingeschaltet ist.": "For mailboxes with sending switched on.",
    "Für die Anbindung über HTTP braucht jedes KI-Programm einen eigenen Schlüssel. Widerrufen sperrt nur dieses Programm aus.": "Each AI program needs its own key to connect over HTTP. Revoking locks out only that program.",
    "Gefahrenzone": "Danger zone",
    "Geteilte Anbieter: Anfragen pro Benutzer und Tag": "Shared providers: requests per user and day",
    "Gilt für Anbieter, die du für alle Benutzer freigegeben hast.": "Applies to providers you shared with all users.",
    "Grenzen": "Limits",
    "Hell, dunkel oder wie im Betriebssystem eingestellt.": "Light, dark or as set in the operating system.",
    "Herunterladen": "Download",
    "Diese Installation": "This installation", "Name der App": "Name of the app",
    "Steht oben links, im Titel des Browser-Tabs und unter dem Symbol auf dem Startbildschirm des Handys. Leer = mail-analyzer.": "Shown at the top left, in the title of the browser tab and below the icon on a phone's home screen. Empty = mail-analyzer.",
    "Hochladen": "Upload",
    "Installation": "Installation",
    "KI-Anfragen pro Tag höchstens": "AI requests per day at most",
    "Höchstdauer einer KI-Anfrage (Sekunden)": "Longest time for one AI request (seconds)",
    "Danach wird abgebrochen – gilt für Fragen, Antworthilfe, Zweitmeinung, Themen und den Verbindungstest.":
        "Stopped after that – for questions, reply help, second opinion, themes and the connection test.",
    "Werkzeugaufrufe pro Antwort der KI": "Tool calls per AI answer",
    "Mehr Aufrufe in einer Antwort werden nicht ausgeführt.": "Further calls in one answer are not run.",
    "Werkzeugaufrufe pro Frage": "Tool calls per question",
    "Für alle Schritte einer Frage an den Assistenten zusammen.": "For all steps of one question to the assistant.",
    "Gleichzeitige KI-Anfragen": "AI requests at the same time",
    "Für die ganze Installation – weitere bekommen „ausgelastet“ statt zu warten.":
        "For the whole installation – more get “busy” instead of waiting.",
    "Gleichzeitige KI-Anfragen pro Benutzer": "AI requests at the same time per user",
    "Die KI ist gerade ausgelastet – bitte gleich noch einmal versuchen": "The AI is busy right now – please try again shortly",
    "API-Schlüssel fehlt": "API key missing",
    "Unerwartete Antwort der KI": "Unexpected answer from the AI",
    "Dieser Entwurf wird bereits gesendet": "This draft is already being sent",
    "Der Entwurf wurde wieder geöffnet – bitte von dort senden": "The draft was opened again – please send it from there",
    "Die Mail ist nicht mehr vollständig gespeichert": "The mail is no longer fully stored",
    "Verbindung abgebrochen": "Connection lost",
    "Kleinbuchstaben, Ziffern, Punkt, Bindestrich; damit meldet sich die Person an.": "Lower-case letters, digits, dot, hyphen; the person signs in with it.",
    "Kleine Prüfergebnisse neben jeder Mail.": "Small check results next to each message.",
    "Kompakt zeigt mehr Mails auf einmal.": "Compact shows more messages at once.",
    "Mail-Liste": "Message list",
    "Mails als Datei (.eml, .mbox, .zip) prüfen lassen – auch ohne verbundenes Postfach.": "Check messages from a file (.eml, .mbox, .zip) – even without a connected mailbox.",
    "Mails schreiben und senden": "Write and send mail",
    "Mein Backup": "My backup",
    "Mindestens 16 Zeichen.": "At least 16 characters.",
    "Mindestens 16 Zeichen. Nach einer Änderung werden alle Archive beim nächsten Lauf neu geschrieben.": "At least 16 characters. After a change all archives are rewritten in the next run.",
    "Name ändern oder Farbe wählen – wird sofort gespeichert. Die Zahl zeigt, wie viele Mails den Tag tragen.": "Change the name or pick a colour – saved at once. The number shows how many messages carry the tag.",
    "Nur in der App – auf dem Mailserver ändert sich nichts; jede Änderung steht im Protokoll.": "Only in the app – nothing changes on the mail server; every change is logged.",
    "Postfach-Farben": "Mailbox colours",
    "Reiter über einer geöffneten Mail. „Nachricht“ ist immer da.": "Tabs above an open message. “Message” is always there.",
    "Schreiben und senden": "Writing and sending",
    "Sechsstelliger Code aus einer Authenticator-App, der alle 30 Sekunden wechselt.": "Six-digit code from an authenticator app that changes every 30 seconds.",
    "So lange kann eine gesendete Mail noch zurückgeholt werden.": "How long a sent message can still be called back.",
    "So sieht die App für dich aus. Änderungen gelten sofort und nur für dich.": "How the app looks for you. Changes apply at once and only to you.",
    "Sprache und Aussehen": "Language and appearance",
    "Tags setzen und entfernen erlauben": "Allow setting and removing tags",
    "Verschlüsselte 7z-Archive deiner Postfächer, täglich – lesbar auch ohne diese App. Fortschritt, Fehler und Wiederherstellungstest stehen auf der Status-Seite.": "Encrypted 7z archives of your mailboxes, daily – readable without this app. Progress, errors and the restore test are on the status page.",
    "Verschlüsseltes Backup aller Postfächer": "Encrypted backup of all mailboxes",
    "Verschlüsselter Betreff": "Encrypted subject",
    "In dieser App-Ansicht gehen Passkeys nicht – nimm hier den Einmalcode oder öffne mail-analyzer direkt im Browser.":
        "Passkeys do not work in this in-app view – use the one-time code here or open mail-analyzer directly in your browser.",
    "In dieser App-Ansicht lassen sich Passkeys nicht einrichten – bitte mail-analyzer direkt im Browser öffnen.":
        "Passkeys cannot be set up in this in-app view – please open mail-analyzer directly in your browser.",
    "Passwort der Datei": "Password of the file",
    "signiert, nicht prüfbar": "signed, cannot be checked",
    "Weiterer eigener Schlüssel (anderes Programm)": "Further own key (other program)",
    "Eingetragen": "Added",
    "Mails an diese Adresse werden auch dafür verschlüsselt.": "Mail to this address is encrypted to it too.",
    "Diesen Schlüssel nicht mehr verwenden? Neue verschlüsselte Mails an diese Adresse kann das andere Programm dann nicht mehr lesen.":
        "Stop using this key? The other program then cannot read new encrypted mail to this address.",
    "Nutzt du ein anderes Mailprogramm mit eigenem Schlüssel?": "Do you use another mail program with a key of its own?",
    "Eine Mail von dieser Adresse bot einen anderen Schlüssel an als den der App":
        "A mail from this address offered a different key than the app's",
    "Was nur für den App-Schlüssel verschlüsselt ist, kann das andere Programm nicht lesen.":
        "What is encrypted to the app key only, the other program cannot read.",
    "Am einfachsten: den Schlüssel der App exportieren und im anderen Programm importieren – dann nutzen beide denselben.":
        "The simplest way: export the app's key and import it in the other program – then both use the same one.",
    "Das geht oben bei „Privaten Schlüssel exportieren“.": "You can do this above under “Export private key”.",
    "Ich habe den Fingerabdruck im anderen Programm verglichen – er stimmt überein.":
        "I compared the fingerprint in the other program – it matches.",
    "Schlüssel gehört auch mir – zusätzlich verwenden": "This key is mine too – use it as well",
    "Nicht mein Schlüssel – ausblenden": "Not my key – hide",
    "Bitte zuerst den Fingerabdruck im anderen Programm vergleichen.": "Please compare the fingerprint in the other program first.",
    "Diesen Schlüssel gibt es in keiner Mail dieser Adresse (mehr).": "No mail of this address offers this key (any more).",
    "Für diese Adresse gibt es noch keinen Schlüssel in der App.": "There is no key in the app for this address yet.",
    "Mit diesem Schlüssel lässt sich nicht verschlüsseln.": "This key cannot be used for encryption.",
    "Der Schlüssel gilt nicht für diese Adresse.": "The key is not for this address.",
    "Dieser Schlüssel ist schon eingetragen.": "This key has already been added.",
    "Die Adresse gehört in der App einem anderen Benutzer.": "In the app, this address belongs to another user.",
    "Diesen Schlüssel gibt es nicht.": "This key does not exist.",
    "Höchstens drei weitere Schlüssel je Adresse.": "At most three further keys per address.",
    "Viele Provider nehmen nicht mehr als rund 20–50 MB an; Anhänge werden beim Senden um etwa ein Drittel größer (Base64).": "Many providers accept no more than about 20–50 MB; attachments grow by about a third when sent (Base64).",
    "Was diese Installation kann – gilt für alle Benutzer. Änderungen gelten sofort.": "What this installation can do – applies to all users. Changes apply at once.",
    "Wie du dich anmeldest und wie lange eine Anmeldung gilt. Zuerst die Faktoren einrichten, die die gewünschte Schutzstufe braucht, dann unten die Schutzstufe wählen.": "How you sign in and how long a sign-in lasts. First set up the factors the protection level needs, then choose the level below.",
    "Zurücksetzen": "Reset",
    "Löscht {n} hochgeladene Mail(s) endgültig. Mails aus Postfächern bleiben.": "Deletes {n} uploaded message(s) for good. Mail from mailboxes stays.",
    "Einfach": "Simple",
    "Alle auf der Seite": "All on the page",
    "Antworten und Weiterleiten": "Replies and forwards",
    "Aufzählung": "Bulleted list",
    "Durchgestrichen": "Strikethrough",
    "Fett": "Bold",
    "Formatiert (HTML)": "Formatted (HTML)",
    "Formatierte Mails gehen immer mit einer reinen Textfassung hinaus. Beim Zitieren werden Bilder und Formatvorlagen des Originals entfernt; Mails mit roter Ampel werden nur als Text zitiert.": "Formatted mail always goes out with a plain-text version as well. Quotes leave out the original's images and styles; mail with a red traffic light is quoted as text only.",
    "Formatierung": "Formatting",
    "Formatierung entfernen": "Remove formatting",
    "Formatierung für diese Mail ein- oder ausschalten": "Switch formatting on or off for this message",
    "Klartext": "Plain text",
    "Klartext oder mit Formatierung (fett, Listen, Links …). Im Editor lässt sich das für jede Mail umschalten.": "Plain text or formatted (bold, lists, links …). The editor can switch it for each message.",
    "Kursiv": "Italic",
    "Link einfügen": "Insert link",
    "Link entfernen": "Remove link",
    "Neue Mails": "New messages",
    "Normaler Text": "Normal text",
    "Nummerierte Liste": "Numbered list",
    "Schreiben": "Writing",
    "Text": "Text",
    "Unterstrichen": "Underline",
    "Zitat": "Quote",
    "immer Klartext": "always plain text",
    "immer formatiert": "always formatted",
    "wie die Originalmail": "like the original message",
    "Überschrift": "Heading",
    "Formatierter Text zu lang": "Formatted text too long",
    "Auswählen – mit gedrückter Maustaste über weitere Mails ziehen": "Select – drag over further messages with the mouse button held",
    "Experte": "Expert",
})

EN.update({  # 1.8.0: sign-in protection (history, statistics, notice, admin rules)
    "Abgewehrt – woher": "Fended off – where from",
    "Abgewehrte Anmeldeversuche melden": "Report fended-off sign-in attempts",
    "Aktualisierung angefordert – der Hintergrunddienst lädt die Daten in den nächsten Minuten.":
        "Update requested – the background service downloads the data within the next few minutes.",
    "Anbieter (DSL, Kabel, Mobilfunk)": "Provider (DSL, cable, mobile)",
    "Anmeldeschutz": "Sign-in protection",
    "Anmeldungen": "Sign-ins",
    "Anmeldungen pro Tag": "Sign-ins per day",
    "Anmeldungen pro Woche": "Sign-ins per week",
    "Anmeldungen und abgewehrte Versuche": "Sign-ins and fended-off attempts",
    "Anmeldungen – mail-analyzer": "Sign-ins – mail-analyzer",
    "Anzeigen": "Show",
    "Benutzername oder Passwort falsch.": "Wrong user name or password.",
    "Code (App)": "Code (app)",
    "Code-App": "authenticator app",
    "Dein Konto ist davon nicht betroffen – dafür sorgen das sichere Passwort und die Bremsen der App.":
        "Your account is not affected – the strong password and the app's brakes take care of that.",
    "Deine Anmeldungen": "Your sign-ins",
    "Die App merkt sich, von wo und mit welchem Gerät du dich anmeldest – so wie das Adressbuch sich Absender merkt. Fehlgeschlagene Versuche wehrt sie still ab: Wer ein falsches Passwort eingibt, kennt das richtige nicht.":
        "The app remembers where from and with which device you sign in – just as the address book remembers senders. It fends off failed attempts quietly: whoever types a wrong password does not know the right one.",
    "Die Tageszahlen für die Statistik bleiben gut ein Jahr.": "The daily counts for the statistics stay for a little over a year.",
    "Einmal im Monat die freien Datenbanken von DB-IP (CC BY 4.0) und täglich die öffentliche Liste der Tor-Ausgänge. Nachgeschlagen wird nur auf diesem Server – keine Anmelde-Adresse verlässt ihn. Ausschalten löscht die Dateien.":
        "Once a month DB-IP's free databases (CC BY 4.0) and daily the public list of Tor exits. Look-ups happen only on this server – no sign-in address leaves it. Switching off deletes the files.",
    "Einzelne Anmeldungen aufbewahren (Tage)": "Keep single sign-ins (days)",
    "Faktor": "Factor",
    "Für alle Benutzer (Admin)": "For all users (admin)",
    "Für dich": "For you",
    "IP Geolocation by DB-IP (db-ip.com), CC BY 4.0.": "IP Geolocation by DB-IP (db-ip.com), CC BY 4.0.",
    "Jeder Server im Internet wird ständig mit geratenen Passwörtern angegriffen. Die App bremst solche Versuche, sperrt Adressen zeitweise und erlaubt nur sichere Passwörter – abgewehrte Versuche sind deshalb kein Grund zur Sorge und kein Grund, das Passwort zu ändern. Wichtig sind Anmeldungen, die geklappt haben, aber ungewöhnlich waren: Nach denen fragt die App nach.":
        "Every server on the internet is attacked with guessed passwords all the time. The app slows such attempts down, blocks addresses for a while and only allows strong passwords – fended-off attempts are therefore no reason to worry and no reason to change the password. What matters are sign-ins that succeeded but were unusual: the app asks about those.",
    "Jetzt aktualisieren": "Update now",
    "Keine Anmeldungen im gewählten Zeitraum.": "No sign-ins in the selected period.",
    "Keine Ereignisse im gewählten Zeitraum.": "No events in the selected period.",
    "Keine abgewehrten Versuche – gut so.": "No fended-off attempts – good.",
    "Land": "Country",
    "Letzte Ereignisse": "Latest events",
    "Letzter Download fehlgeschlagen:": "Last download failed:",
    "Länder": "Countries",
    "Länder- und Netzdaten": "Country and network data",
    "Länder- und Netzdaten laden": "Download country and network data",
    "Länderdaten sind ausgeschaltet (Einstellungen → Sicherheit).": "Country data is switched off (Settings → Security).",
    "Länderdaten:": "Country data:",
    "Nach der Anmeldung ein kurzer Hinweis, wenn seit dem letzten Besuch jemand ein falsches Passwort probiert hat. Ausgeschaltet zeigt die Statistik sie trotzdem; in der einfachen Ansicht gibt es den Hinweis nie.":
        "After signing in a short note if somebody tried a wrong password since your last visit. Switched off, the statistics still show them; the simple view never shows the note.",
    "Nachgeschlagen wird nur auf diesem Server.": "Look-ups happen only on this server.",
    "Netz (Betreiber)": "Network (operator)",
    "Netze": "Networks",
    "Netze (ASN)": "Networks (ASN)",
    "Nicht mehr melden": "Don't report any more",
    "Nur Anmeldungen aus dem Heimnetz oder über ein privates Netz (VPN) – dafür gibt es kein Land.":
        "Only sign-ins from the home network or through a private network (VPN) – they have no country.",
    "OK": "OK",
    "Ohne zweiten Faktor kann die App bei einer sehr verdächtigen Anmeldung nicht nachfragen – dann gilt die Vorgabe unter Einstellungen → Sicherheit.":
        "Without a second factor the app cannot ask for more on a very suspicious sign-in – then the rule under Settings → Security applies.",
    "Privacy-Relay-Dienst": "Privacy relay service",
    "Rechenzentrum, Cloud oder VPN": "Data centre, cloud or VPN",
    "Seit deinem vorletzten Besuch abgewehrt:": "Fended off since your visit before last:",
    "Stand": "As of",
    "Privates Netz (VPN)": "Private network (VPN)",
    "Tor": "Tor",
    "Tor-Ausgänge": "Tor exits",
    "Woher": "Where from",
    "Zuletzt angemeldet": "Last signed in",
    "Zuletzt geprüft": "Last checked",
    "Zusatzfaktor nicht bestanden": "Extra factor failed",
    "Zweiter Faktor": "Second factor",
    "abgelehnt": "refused",
    "abgelehnt (Risiko)": "refused (risk)",
    "abgelehnt trotz richtigem Passwort": "refused despite the right password",
    "abgewehrt": "fended off",
    "abgewehrte Versuche": "fended-off attempts",
    "alle Benutzer": "all users",
    "angemeldet": "signed in",
    "fehlt": "missing",
    "mit Zusatzfaktor angemeldet": "signed in with an extra factor",
    "mit unbekanntem Benutzernamen": "with an unknown user name",
    "nicht vorhanden": "not present",
    "nur meine": "only mine",
    "sehr verdächtig": "very suspicious",
    "unbekannter Name": "unknown name",
    "zugelassen, aber auffällig": "allowed, but unusual",
    "zugelassen, auffällig": "allowed, unusual",
    "„Rechenzentrum“ und „Tor“ sind typisch für automatische Angriffe; „Heimnetz“ sind meist Tippfehler zu Hause.":
        "“Data centre” and “Tor” are typical of automated attacks; “home network” is mostly typing errors at home.",
    "Zuletzt am {at}": "Last on {at}",
    "{n} Adressen": "{n} addresses",
    "Seit deinem letzten Besuch wurden {n} Anmeldeversuche mit falschem Passwort abgewehrt.":
        "Since your last visit {n} sign-in attempts with a wrong password were fended off.",
})

EN.update({  # 1.8.0: unusual sign-ins, "was it you?", warnings for admins, Home Assistant webhook
    "Abgelehnt, obwohl das Passwort stimmte.": "Refused although the password was right.",
    "Adresse eines Webhook-Auslösers in Home Assistant, z. B. http://homeassistant.local:8123/api/webhook/mail-analyzer-alarm. Gesendet werden Art, Benutzer, Land und Zeit – nie eine IP-Adresse. Leer lassen behält die gespeicherte Adresse.":
        "Address of a webhook trigger in Home Assistant, e.g. http://homeassistant.local:8123/api/webhook/"
        "mail-analyzer-alarm. Sent are kind, user, country and time – never an IP address. Leave empty to keep "
        "the stored address.",
    "An den Webhook senden": "Send to the webhook",
    "Anmeldung abgelehnt": "Sign-in refused",
    "Auf der Statusseite": "On the status page",
    "Auffällige Anmeldung": "Unusual sign-in",
    "Banner ganz oben": "Banner at the top",
    "Der Benutzer sagt: Das war ich nicht. Jemand kennt das Passwort.":
        "The user says: that was not me. Somebody knows the password.",
    "Die Sitzung dieser Anmeldung beenden?": "End the session of this sign-in?",
    "Die Sitzungen dieser Anmeldung wurden beendet.": "The sessions of this sign-in have been ended.",
    "Diese Anmeldung sieht anders aus als sonst. Bitte bestätige sie zusätzlich.":
        "This sign-in looks different from usual. Please confirm it in addition.",
    "Ein Land für einen Benutzer (oder alle) bis zu einem Datum erlauben. Ein Klick in einer Warnung erlaubt das Land 14 Tage lang.":
        "Allow a country for one user (or everybody) until a date. One click in a warning allows the country "
        "for 14 days.",
    "Erlaubte Länder": "Allowed countries",
    "Erledigt": "Done",
    "Für Admins auf jeder Seite, bis sie „Gesehen“ klicken.": "For admins on every page until they click “Seen”.",
    "Gerät neu": "new device",
    "Gesehen": "Seen",
    "Gespeichert:": "Stored:",
    "Hat ein Benutzer weder Passkey noch Code-App, kann die App nicht nachfragen. Abgelehnt sieht genau so aus wie ein falsches Passwort.":
        "If a user has neither a passkey nor an authenticator app, the app cannot ask for more. A refusal looks "
        "exactly like a wrong password.",
    "Home-Assistant-Webhook": "Home Assistant webhook",
    "Ja, das war ich": "Yes, that was me",
    "Jede Anmeldung mit richtigem Passwort wird mit den bisherigen des Benutzers verglichen: Land, Netz, Gerät, Uhrzeit. Auffällige meldet die App dem Admin und fragt später nach; sehr verdächtige verlangen einen weiteren Faktor.":
        "Every sign-in with the right password is compared with the user's earlier ones: country, network, "
        "device, time. The app reports unusual ones to the admin and asks later; very suspicious ones need a "
        "further factor.",
    "Jemand kannte dein Passwort – bitte ändere es jetzt. Am sichersten ist zusätzlich ein Passkey. Wenn du unsicher bist, melde auch alle anderen Sitzungen ab.":
        "Somebody knew your password – please change it now. Safest is a passkey in addition. If you are "
        "unsure, sign out all other sessions too.",
    "KI hält sie für verdächtig": "AI considers it suspicious",
    "Keine Reisen eingetragen.": "No travel entered.",
    "Keine offenen Warnungen.": "No open warnings.",
    "Land neu für diesen Benutzer": "country new for this user",
    "Land neu und nicht erlaubt": "country new and not allowed",
    "Land wählen": "Choose a country",
    "Ländercodes, durch Komma getrennt, z. B. DE, AT. Dazu kommen automatisch die Länder, aus denen sich in den letzten 90 Tagen jemand unauffällig angemeldet hat":
        "Country codes separated by commas, e.g. DE, AT. Countries from which somebody signed in normally in "
        "the last 90 days are added automatically",
    "Mit zusätzlichem Faktor bestätigt.": "Confirmed with a further factor.",
    "Nein, das war ich nicht": "No, that was not me",
    "Netz neu": "new network",
    "Offene Warnungen": "Open warnings",
    "Offene Warnungen mit „Erledigt“.": "Open warnings with “Done”.",
    "Passwort richtig, zweiter Faktor falsch.": "Password right, second factor wrong.",
    "Reisen": "Travel",
    "Sehr verdächtig, aber kein weiterer Faktor": "Very suspicious, but no further factor",
    "Sehr verdächtig, ohne weiteren Faktor zugelassen.": "Very suspicious, allowed without a further factor.",
    "Sitzung beenden": "End session",
    "Die Einrichtung geht nur in dem Browser weiter, in dem das Passwort festgelegt wurde. Ist sie dort fertig, melde dich einfach an – sonst kann der Admin die Anmeldung zurücksetzen.":
        "The set-up only continues in the browser in which the password was chosen. If it is finished there, simply sign in – otherwise the admin can reset the sign-in.",
    "{country} gilt dann {days} Tage lang für {user} nicht mehr als fremdes Land; die Warnung ist erledigt. Unter Einstellungen → Sicherheit → Reisen lässt sich das wieder entfernen.":
        "For {days} days {country} then no longer counts as a foreign country for {user}; the warning is settled. You can remove this again under Settings → Security → Travel.",
    "Wer mit dieser Anmeldung angemeldet ist, muss sich neu anmelden.":
        "Whoever is signed in through this sign-in has to sign in again.",
    "Statistik → Anmeldungen": "Statistics → Sign-ins",
    "Test senden": "Send test",
    "Testmeldung gesendet – sie sollte jetzt in Home Assistant ankommen.":
        "Test message sent – it should arrive in Home Assistant now.",
    "Ungewöhnlich viele Fehlversuche": "Unusually many failed attempts",
    "Ungewöhnliche Anmeldungen erkennen": "Detect unusual sign-ins",
    "Warnung": "Warning",
    "Warnungen": "Warnings",
    "Warnungen an Admins": "Warnings for admins",
    "Warst du das?": "Was it you?",
    "Webhook-Adresse entfernen": "Remove the webhook address",
    "Webhook:": "Webhook:",
    "Zugelassen; der Benutzer wird später gefragt.": "Allowed; the user will be asked later.",
    "Zuletzt": "Last",
    "Zustand der Installation": "Health of the installation",
    "Zusätzlicher Faktor verlangt": "Further factor requested",
    "abgelaufen": "expired",
    "ablehnen": "refuse",
    "bis": "until",
    "ungewöhnliche Uhrzeit": "unusual time of day",
    "unmögliche Reise": "impossible travel",
    "viele falsche Passwörter kurz davor": "many wrong passwords just before",
    "zulassen und sofort warnen": "allow and warn at once",
    "„Das war ich nicht“": "“That was not me”",
    "„war ich nicht“": "“not me”",
    "{country} für {user} 14 Tage erlauben": "Allow {country} for {user} for 14 days",
    "Am {at} hat jemand mit deinem richtigen Passwort versucht, sich anzumelden – die App hat das abgelehnt:":
        "On {at} somebody tried to sign in with your correct password – the app refused:",
    "Am {at} hat jemand dein Passwort richtig eingegeben, aber den zweiten Faktor nicht:":
        "On {at} somebody typed your password correctly, but not the second factor:",
    "Am {at} hat sich jemand mit deinem Konto angemeldet:": "On {at} somebody signed in to your account:",
    "Bitte eine Adresse mit http:// oder https:// angeben.": "Please enter an address with http:// or https://.",
    "Die Adresse darf weder Benutzername, Passwort noch Parameter enthalten.":
        "The address must contain neither user name, password nor parameters.",
    "Erwartet wird eine Home-Assistant-Webhook-Adresse: …/api/webhook/<id>.":
        "A Home Assistant webhook address is expected: …/api/webhook/<id>.",
    "Ungültiger Port.": "Invalid port.",
    "Zuerst eine Webhook-Adresse speichern.": "Save a webhook address first.",
    "Bitte ein Land und ein Datum ab heute wählen.": "Please choose a country and a date from today.",
    "Sitzungen": "Sessions",
    "Unbekannter Ländercode – bitte zweistellige Codes wie DE oder AT verwenden.":
        "Unknown country code – please use two-letter codes such as DE or AT.",
})

EN.update({  # 1.8.0: AI as a second opinion on sign-ins
    "KI als Zweitmeinung": "AI as a second opinion",
    "Nur bei auffälligen Anmeldungen mit richtigem Passwort. Die KI kann die Stufe nur erhöhen (dann wird ein weiterer Faktor verlangt), nie senken. Antwortet sie nicht binnen 4 Sekunden, entscheiden die Regeln allein.":
        "Only for unusual sign-ins with the right password. The AI can only raise the level (then a further "
        "factor is asked for), never lower it. If it does not answer within 4 seconds, the rules decide alone.",
    "Anbieter": "Provider",
    "Einer deiner KI-Anbieter (Einstellungen → KI & MCP). Jede Frage zählt auf dein Tageslimit.":
        "One of your AI providers (Settings → AI & MCP). Each question counts towards your daily limit.",
    "lokal": "local",
    "Cloud": "cloud",
    "Cloud-Anbieter dürfen gefragt werden": "Cloud providers may be asked",
    "Ich bin einverstanden, dass bei einer auffälligen Anmeldung diese Merkmale an den gewählten Cloud-Anbieter gehen – nie die IP-Adresse, nie Texte des Browsers. Ein lokaler Anbieter (Ollama) braucht diese Zustimmung nicht.":
        "I agree that for an unusual sign-in these features go to the chosen cloud provider – never the IP "
        "address, never text from the browser. A local provider (Ollama) does not need this consent.",
    "So sieht eine Frage aus": "What a question looks like",
    "Ein Cloud-Anbieter fragt erst, wenn du dem Senden der Merkmale zustimmst.":
        "A cloud provider is only asked once you agree to sending the features.",
    # health.py – notices for admins
    "Heute {n} Fehlversuche – sonst etwa {avg} am Tag.": "{n} failed attempts today – usually about {avg} a day.",
    "Von {ips} verschiedenen Adressen innerhalb einer Stunde gegen diesen Benutzer (verteiltes Raten).":
        "From {ips} different addresses within an hour against this user (distributed guessing).",
    "Eine Adresse hat innerhalb einer Stunde {users} Benutzer durchprobiert (Password Spraying).":
        "One address tried {users} users within an hour (password spraying).",
    "Das Postfach „{name}“ synchronisiert seit über 24 Stunden nicht.":
        "The mailbox “{name}” has not synchronised for more than 24 hours.",
    "{n} Postfächer synchronisieren seit über 24 Stunden nicht: {names}.":
        "{n} mailboxes have not synchronised for more than 24 hours: {names}.",
    "{n} Postfächer synchronisieren seit über 24 Stunden nicht: {names} und {more} weitere.":
        "{n} mailboxes have not synchronised for more than 24 hours: {names} and {more} more.",
    "Der letzte Backup-Lauf ist fehlgeschlagen.": "The last backup run failed.",
    'Backup: ausgeschaltet': 'Backup: switched off',
    'Bei {n} Postfächern fehlen Originale in der App': 'For {n} mailboxes originals are missing in the app',
    'Das Backup wurde noch nie geprüft': 'The backup has never been verified',
    'Auch was die App von dieser Adresse erwartet, kann von {owner} stammen. Im Adressbuch blendest du den Kontakt aus oder beendest das Teilen. Solange du den Kontakt dort nicht bestätigt hast, prüft die App seine Adressen wie die eines Absenders, der nicht im Adressbuch steht.': 'What the app expects of this address may come from {owner} as well. In the address book you can hide the contact or end the sharing. Until you have confirmed the contact there, the app checks its addresses like those of a sender who is not in the address book.',
    'Diesen Kontakt hat {name} in dein Adressbuch gelegt. Solange du ihn nicht bestätigst, warnt die Ampel bei Mails von seinen Adressen weiter, wenn eine davon einer bekannten Adresse zum Verwechseln ähnlich sieht oder der Absender den Namen eines deiner eigenen Kontakte trägt.': '{name} put this contact into your address book. Until you confirm it, the traffic light keeps warning about mail from its addresses when one of them looks confusingly like a known address or the sender carries the name of one of your own contacts.',
    'Ich kenne diesen Kontakt': 'I know this contact',
    'Mit einem Empfänger in Bcc reisen Dateien als Anhang: In Shuttle sähen die anderen Empfänger, wer die Sendung noch bekommen hat.': 'With a recipient in Bcc, files travel as attachments: in Shuttle the other recipients would see who else got the transfer.',
    'Die Dateien sind zusammen zu groß für eine Mail. Mit einem Empfänger in Bcc reisen Dateien als Anhang: In Shuttle sähen die anderen Empfänger, wer die Sendung noch bekommen hat.': 'Together the files are too large for a mail. With a recipient in Bcc, files travel as attachments: in Shuttle the other recipients would see who else got the transfer.',
    '{n} Dateien': '{n} files',
    'Belegt: {used} von {max}': 'Used: {used} of {max}',
    'Wiederherstellungstest bestanden: eingespielt und wieder entfernt': 'Restore test passed: restored and removed again',
    'Adresse oder Benutzername des WebDAV-Speichers sind geändert: Bitte gib auch das Passwort neu ein.': 'The address or user name of the WebDAV store has changed: please enter the password again, too.',
    'Nach dem Zurückspielen eines Backups nicht gesendet': 'Not sent after a backup was restored',
    'Nach dem Zurückspielen eines Backups nicht ausgeführt': 'Not carried out after a backup was restored',
    'Die letzte Prüfung ist älter als 2 Tage': 'The last verification is older than 2 days',
    'Die letzte Prüfung konnte nicht laufen': 'The last verification could not run',
    'Die Prüfung konnte nicht laufen': 'The verification could not run',
    'Die letzte Prüfung hat bei {n} Adressbüchern Fehler gefunden': 'The last verification found errors in {n} address books',
    'Der letzte Wiederherstellungstest ist älter als 2 Tage': 'The last restore test is older than 2 days',
    'Das Vollbackup wurde noch nie zur Probe eingespielt': 'The full backup has never been restored as a test',
    'Backups nach jedem Lauf prüfen': 'Verify backups after every run',
    'Nach dem täglichen Lauf: pro Postfach ein Archiv vollständig testen und einige Mails mit den Originalen vergleichen, das neueste Archiv jedes Adressbuchs lesen und das neueste Vollbackup prüfen. Der Punkt am Status-Symbol zeigt dann den Stand der letzten Nacht.': 'After the daily run: fully test one archive per mailbox and compare some mails with the originals, read the newest archive of every address book and verify the newest full backup. The dot at the Status icon then shows the state of last night.',
    'Wiederherstellungstest nach jedem Lauf': 'Restore test after every run',
    'Das neueste Vollbackup nach dem täglichen Lauf zur Probe vollständig einspielen – in einen eigenen Bereich der Datenbank, der danach wieder entfernt wird. Dauert einige Minuten und braucht vorübergehend etwa so viel Platz wie die Datenbank. Wirkt nur, wenn das Vollbackup eingeschaltet ist.': 'Read the newest full backup in completely after the daily run, as a test – into a place of its own in the database, which is removed again. Takes a few minutes and for that time needs about as much room as the database. Only has an effect while the full backup is switched on.',
    'Wird nach jedem täglichen Lauf geprüft.': 'Verified after every daily run.',
    'Wird nicht automatisch geprüft.': 'Not verified automatically.',
    'Der Wiederherstellungstest läuft nach jedem täglichen Lauf.': 'The restore test runs after every daily run.',
    'Der Wiederherstellungstest läuft nicht automatisch.': 'The restore test does not run automatically.',
    'Kontakte gelesen': 'Contacts read',
    'contacts.vcf und contacts.json enthalten nicht gleich viele Kontakte': 'contacts.vcf and contacts.json do not hold the same number of contacts',
    'contacts.json: unerwarteter Inhalt': 'contacts.json: unexpected content',
    'Das Vollbackup wurde beim letzten Lauf nicht geschrieben': 'The full backup was not written in the last run',
    'Das letzte Vollbackup ist älter als 2 Tage': 'The last full backup is older than 2 days',
    '{n} wartet': '{n} waiting',
    '{n} warten': '{n} waiting',
    'Die Passwörter hier gelten weiter, wenn du dein eigenes Passwort änderst. Bei jedem Eintrag steht, wann und von wo er zuletzt benutzt wurde.': 'The passwords here stay valid when you change your own password. Each entry shows when and from where it was last used.',
    'Passwort geändert. Alle anderen Sitzungen wurden beendet.': 'Password changed. All other sessions were ended.',
    'Die Passwörter deiner Geräte, Kalender-Abos und Kurzbefehle gelten weiter. Einzeln entfernen kannst du sie unter': 'The passwords of your devices, calendar subscriptions and shortcuts stay valid. You can remove them one by one under',
    'Einstellungen → Geräte': 'Settings → Devices',
    'Das Vollbackup ist eingeschaltet, aber es wurde noch keines geschrieben': 'The full backup is switched on, but none has been written yet',
    'Zustand': 'State',
    'wartet: Das Backup oben ist ausgeschaltet': 'waiting: the backup above is switched off',
    'wartet: Es fehlt noch das Passwort unten': 'waiting: the password below is still missing',
    'bereit – das erste Vollbackup entsteht beim nächsten Backup-Lauf': 'ready – the first full backup is written with the next backup run',
    'Der Backup-Dienst ist nicht gestartet': 'The backup service has not started',
    'Der Backup-Dienst meldet sich nicht': 'The backup service does not report',
    'Der Wiederherstellungstest des Vollbackups ist fehlgeschlagen': 'The restore test of the full backup failed',
    'Der letzte Backup-Lauf ist fehlgeschlagen': 'The last backup run failed',
    'Der letzte Backup-Lauf ohne Fehler ist älter als einen Tag': 'The last backup run without errors is older than a day',
    'Die App ist gerade nicht erreichbar.': 'The app cannot be reached right now.',
    'Die Prüfung des Vollbackups hat einen Fehler gefunden': 'The check of the full backup found an error',
    'Die letzte Prüfung hat bei {n} Postfächern Fehler gefunden': 'The last verification found errors in {n} mailboxes',
    'Du bist nicht mehr angemeldet.': 'You are no longer signed in.',
    'Es gab noch keinen Backup-Lauf': 'There has been no backup run yet',
    'Jetzt neu laden': 'Reload now',
    'Vollbackup:': 'Full backup:',
    'Vollbackup: ausgeschaltet': 'Full backup: switched off',
    'Wiederherstellungstest läuft …': 'Restore test running …',
    'alles in Ordnung': 'everything is fine',
    'der Backup-Dienst startet innerhalb von 10 Sekunden.': 'the backup service starts within 10 seconds.',
    'seither nicht aktualisiert.': 'not updated since.',
    '{n} Postfächer lassen sich gerade weder prüfen noch abrufen': '{n} mailboxes can neither be verified nor fetched right now',
    '{n} Postfächer wurden beim letzten Lauf nicht gesichert': '{n} mailboxes were not backed up in the last run',
    'zuletzt geprüft am {at}': 'last verified on {at}',
    'Mails: {n} Postfächer gesichert': 'Mails: {n} mailboxes backed up',
    'Adressbücher: {n}': 'Address books: {n}',
    'läuft – Archiv {n} von {of}.': 'running – archive {n} of {of}.',
    'Auf meinen Geräten': 'On my devices',
    'Postanschrift': 'Postal address',
    'Von mir freigegeben': 'Shared by me',
    'Für mich freigegeben': 'Shared with me',
    'freigegeben an {name}': 'shared with {name}',
    'Freigegeben an {name}': 'Shared with {name}',
    'freigegeben von {name}': 'shared by {name}',
    'Freigegeben von {name}': 'Shared by {name}',
    'ohne': 'without',
    'Passt nicht zur aktuellen Auswahl': 'Does not match the current selection',
    'Trifft auf alle angezeigten Kontakte zu – der Filter würde nichts ändern': 'True of all contacts shown – the filter would change nothing',
    'Trifft auf keinen der angezeigten Kontakte zu': 'True of none of the contacts shown',
    'Passwort kopieren': 'Copy the password',
    'Kopieren': 'Copy', 'übernehmen': 'use them',
    'Adresse kopieren': 'Copy the address',
    'Dieser Benutzer ist deaktiviert und kann sich nicht anmelden. Was ihr einander freigegeben habt, bleibt bestehen, bis du das Teilen beendest.': 'This user is disabled and cannot sign in. What you shared with each other stays until you end sharing.',
    'Tags von {name}': 'Tags from {name}',
    'Gibt {name} Tags mit, werden sie zu deinen eigenen Tags gleichen Namens. Ausgeschaltet kommen Kontakte ohne Tags an; was schon da ist, bleibt.': 'If {name} passes tags along, they become your own tags of the same name. Switched off, contacts arrive without tags; what is there already stays.',
    'Erneut anfragen': 'Ask again',
    'Du bist noch mit niemandem verbunden. Um diesen Kontakt mit einem anderen Benutzer zu teilen, fragst du zuerst einmal an:': 'You are not connected with anybody yet. To share this contact with another user, you ask once first:',
    'Länger geht nicht: Der Name hat höchstens 64 Zeichen.': 'It cannot be longer: the name has at most 64 characters.',
    'Gerätepasswort aus einem anderen Land benutzt': 'Device password used from another country',
    'Ein Gerätepasswort wurde aus einem anderen Land benutzt': 'A device password was used from another country',
    'Warst du das nicht? Entferne das Gerät in den Einstellungen.': 'Was that not you? Remove the device in the settings.',
    'Datei wählen (.vcf oder .csv) …': 'Choose a file (.vcf or .csv) …',
    'Vollbackup wählen (Datei mit der Endung .7z) …': 'Choose the full backup (file ending in .7z) …',
    'Noch keine Datei gewählt': 'No file chosen yet',
    'Postfächer aus der Konfigurationsdatei (config.yaml) sind darin nicht mitgezählt.': 'Mailboxes from the configuration file (config.yaml) are not counted in it.',
    'Die alte Installation hatte eine Konfigurationsdatei (config.yaml, unten zum Aufklappen). Lege sie vor dem Neustart wieder an ihren Platz: Postfächer und Einstellungen, die in ihr stehen, fehlen sonst.': 'The old installation had a configuration file (config.yaml, to unfold below). Put it back in its place before the restart: mailboxes and settings that stand in it are missing otherwise.',
    'Eingeschaltet – noch ein Klick kehrt den Filter um': 'On – one more click turns the filter round',
    'Umgekehrt – noch ein Klick schaltet den Filter aus': 'Turned round – one more click switches the filter off',
    'Nur Kontakte mit diesem Merkmal zeigen': 'Show only contacts with this property',
    'Filter eingeschaltet': 'filter on',
    'Filter umgekehrt': 'filter turned round',
    'Kontakte filtern': 'Filter contacts',
    'Mehr Filter': 'More filters',
    '{n} von {total} Kontakten': '{n} of {total} contacts',
    'Dein ganzes Adressbuch ist für {name} freigegeben': 'Your whole address book is shared with {name}',
    'bearbeiten': 'edit',
    'Wiederherstellungstest läuft – Seite neu laden für das Ergebnis.': 'Restore test running – reload the page for the result.',
    'Wiederherstellungstest bestanden: {rows} Zeilen in {tables} Tabellen eingespielt und wieder entfernt': 'Restore test passed: {rows} rows in {tables} tables restored and removed again',
    'Wiederherstellungstest:': 'Restore test:',
    'Wiederherstellungstest starten? Er dauert einige Minuten und braucht vorübergehend etwa so viel Platz wie die Datenbank.': 'Start the restore test? It takes a few minutes and needs about as much room as the database for a while.',
    'Das neueste Vollbackup zur Probe vollständig einspielen – in einen eigenen Bereich der Datenbank, der danach wieder entfernt wird. An der Installation ändert sich nichts.': 'Read the newest full backup in completely as a trial – into a place of its own in the database, which is removed again afterwards. Nothing changes in the installation.',
    'Wiederherstellungstest': 'Restore test',
    'Das Vollbackup der Installation ist ausgeschaltet': 'The full backup of the installation is switched off',
    'Kein Vollbackup auf diesem Rechner gefunden': 'No full backup found on this computer',
    'Der getrennte Bereich für den Wiederherstellungstest ist nicht eingerichtet': 'The separate place for the restore test is not set up',
    'Nach dem Einspielen steht die Datenbank nicht auf dem Stand dieser Version': 'After reading it in the database is not at the state of this version',
    'Was die Archive nicht enthielten, sucht der nächste Abgleich auf dem Mailserver – bei {n} Postfächern steht das noch aus.': 'What the archives did not hold is looked for on the mail server by the next synchronisation – for {n} mailboxes this is still to do.',
    'Vom Mailserver nachgeladen: {n} Originale.': 'Fetched again from the mail server: {n} originals.',
    '{d} liefert der Server heute anders aus als damals, {g} gibt er nicht mehr heraus – sie wurden nicht übernommen.': '{d} the server hands out differently today than back then, {g} it no longer gives out – they were not taken.',
    'Originale zurückholen': 'Bring originals back',
    'Originale von Mails, die in der App fehlen, aus den Archiven der Postfächer zurückholen – etwa nachdem ein Vollbackup in eine neue Installation zurückgespielt wurde. Was schon da ist, bleibt unberührt.': 'Bring originals of mails that are missing in the app back from the archives of the mailboxes – for example after a full backup was read into a new installation. What is there already stays untouched.',
    'läuft – Archiv {n} von {of}. Seite neu laden für den Stand.': 'running – archive {n} of {of}. Reload the page for the state.',
    '{n} Originale zurückgeholt.': '{n} originals brought back.',
    '{n} Originale fehlen weiterhin.': '{n} originals are still missing.',
    'Es fehlt keines mehr.': 'None is missing any more.',
    '{n} Mails im Archiv passten nicht zu ihrer Prüfsumme und wurden nicht übernommen.': '{n} mails in the archive did not match their checksum and were not taken.',
    '{n} Archive liegen gerade nicht auf diesem Rechner, sondern nur im Cloud-Speicher, und wurden übersprungen. Lade den Backup-Ordner auf diesen Rechner und starte den Lauf noch einmal.': '{n} archives are not on this computer right now but only in the cloud storage, and were skipped. Load the backup folder onto this computer and start the run again.',
    'Der Backup-Dienst darf nicht in den Ordner der Originale schreiben. In docker-compose.yml braucht der Dienst „backup“ den Ordner data/raw mit Schreibrecht': 'The backup service may not write into the folder of the originals. In docker-compose.yml the service “backup” needs the folder data/raw with write access',
    'Die App kennt wieder alle Mails. Ihre Originale – für Anhänge, Quelltext und erneute Analyse – stehen in den Archiven der Postfächer. Hole sie zurück: Status → Backup → „Originale zurückholen“. Der Backup-Ordner muss dafür eingebunden sein und vollständig auf diesem Rechner liegen.': 'The app knows all mails again. Their originals – for attachments, source and a new analysis – are in the archives of the mailboxes. Bring them back: Status → Backup → “Bring originals back”. For this the backup folder has to be mounted and lie completely on this computer.',
    '{n} Mails, die beim Schreiben des Backups auf den Versand warteten, wurden nicht gesendet. Ihre Entwürfe sind wieder offen.': '{n} mails that were waiting to be sent when the backup was written were not sent. Their drafts are open again.',
    '{n} Mails waren gerade im Versand. Ob sie angekommen sind, ist ungewiss – sie stehen im Postausgang.': '{n} mails were just being sent. Whether they arrived is uncertain – they are in the outbox.',
    '{n} Übertragungen von Shuttle wurden entfernt: Ihre Dateien sind nicht Teil des Backups.': '{n} Shuttle transfers were removed: their files are not part of the backup.',
    'Starte die App einmal neu (docker compose restart), damit alle Dienste mit dem wiederhergestellten Stand arbeiten.': 'Restart the app once (docker compose restart), so that all services work with the restored state.',
    'Melde dich mit den Anmeldedaten der alten Installation an. Passkeys funktionieren nur, wenn die App wieder unter derselben Adresse läuft; Passwort, Einmalcode und Wiederherstellungscodes gehen immer.': 'Sign in with the sign-in data of the old installation. Passkeys only work when the app runs under the same address again; password, one-time code and recovery codes always work.',
    'Mails, die seit dem Backup auf dem Mailserver gelöscht wurden, erscheinen nach dem nächsten Abgleich unter „Auf Server gelöscht“.': 'Mails that were deleted on the mail server since the backup appear under “Deleted on server” after the next synchronisation.',
    'So geht es weiter': 'What comes next',
    'Einstellungen der alten Umgebung': 'Settings of the old environment',
    'Diese Werte standen in der Umgebung der alten Installation (.env). Die App kann sie nicht selbst setzen. Abweichende Zeilen sind hervorgehoben.': 'These values were in the environment of the old installation (.env). The app cannot set them itself. Lines that differ are highlighted.',
    'Einstellung': 'Setting',
    'alte Installation': 'old installation',
    'jetzt': 'now',
    'config.yaml der alten Installation': 'config.yaml of the old installation',
    'Wiederherstellung abgeschlossen': 'Restore complete',
    'Wiederherstellung läuft': 'Restore in progress',
    'Das Archiv wird geprüft …': 'The archive is being checked …',
    'Die Datenbank wird vorbereitet …': 'The database is being prepared …',
    'Die Daten werden eingelesen …': 'Restoring the data …',
    'Die Datenbank wird auf den Stand dieser Version gebracht …': 'The database is being brought up to this version …',
    'Die Wiederherstellung wird abgeschlossen …': 'The restore is being finished …',
    'Die Wiederherstellung ist fehlgeschlagen. An der Installation wurde nichts verändert. Einzelheiten stehen im Log.': 'The restore failed. Nothing was changed in the installation. Details are in the log.',
    'Bitte ein Vollbackup auswählen und sein Passwort eingeben.': 'Please choose a full backup and enter its password.',
    'Das dauert je nach Größe einige Minuten. Diese Seite lädt sich selbst neu. Bitte die App so lange nicht neu starten.': 'Depending on the size this takes a few minutes. This page reloads itself. Please do not restart the app meanwhile.',
    'Stand vom {when}, geschrieben von Version {version}.': 'State of {when}, written by version {version}.',
    '{users} Benutzer, {mailboxes} Postfächer, {messages} Mails.': '{users} users, {mailboxes} mailboxes, {messages} mails.',
    'Schon eine Installation gehabt?': 'Had an installation before?',
    'Aus einem Vollbackup wiederherstellen': 'Restore from a full backup',
    'Dieses Vollbackup hat die App gelesen:': 'The app has read this full backup:',
    'Stand vom': 'State of',
    'Geschrieben von Version': 'Written by version',
    'Inhalt': 'Content',
    'Die Wiederherstellung ersetzt alles, was in dieser neuen Installation bisher eingerichtet wurde, durch den Stand des Backups. Danach meldest du dich mit den Anmeldedaten der alten Installation an.': 'The restore replaces everything set up in this new installation so far with the state of the backup. Afterwards you sign in with the sign-in data of the old installation.',
    'Sie dauert je nach Größe einige Minuten. Die App ist so lange nicht benutzbar; bitte nicht neu starten.': 'Depending on the size it takes a few minutes. The app cannot be used meanwhile; please do not restart it.',
    'Jetzt wiederherstellen': 'Restore now',
    'War in deiner früheren Installation das Vollbackup der Installation eingeschaltet, kannst du es hier zurückspielen: Benutzer, Postfächer, Einstellungen und alles Weitere kommen so zurück, wie sie waren.': 'If the full backup of the installation was switched on in your earlier installation, you can read it in here: users, mailboxes, settings and everything else come back as they were.',
    'Die Datei liegt im Backup-Ordner unter _installation und heißt wie ihr Datum, zum Beispiel 2026-12-27_0300.7z. Du brauchst das Passwort des Vollbackups – nicht das der Postfach-Archive.': 'The file is in the backup folder under _installation and is named after its date, for example 2026-12-27_0300.7z. You need the password of the full backup – not the one of the mailbox archives.',
    'Vollbackup (Datei mit der Endung .7z)': 'Full backup (file ending in .7z)',
    'Hochladen und prüfen': 'Upload and check',
    'Das Hochladen kann bei einigen hundert Megabyte eine Weile dauern. Hinter einem Reverse Proxy mit Größengrenze schlägt es fehl – öffne die App dann direkt auf dem Rechner, auf dem sie läuft.': 'With a few hundred megabytes the upload can take a while. Behind a reverse proxy with a size limit it fails – then open the app directly on the computer it runs on.',
    'In der Umgebung ist ein anderer Schlüssel gesetzt (MA_SECRET_KEY) als im Vollbackup. Entferne ihn oder setze den der alten Installation, dann spiele das Backup zurück': 'The environment sets another key (MA_SECRET_KEY) than the one in the full backup. Remove it or set the one of the old installation, then read the backup in',
    'Diese Installation ist nicht leer. Ein Vollbackup lässt sich nur in eine neue, leere Installation zurückspielen': 'This installation is not empty. A full backup can only be restored into a new, empty installation',
    'Der Schlüssel im Vollbackup ist unlesbar': 'The key in the full backup cannot be read',
    "Nach einer Wiederherstellung nicht mehr vorhanden": "No longer there after a restore",
    'Alle vorhandenen Vollbackups aus dem Backup-Ordner entfernen? Das lässt sich nicht rückgängig machen.': 'Remove all existing full backups from the backup folder? This cannot be undone.',
    'Archiv geprüft: lesbar, vollständig, unverändert': 'Archive checked: readable, complete, unchanged',
    'Aufbewahren: Monate': 'Keep: months',
    'Aufbewahren: Tage': 'Keep: days',
    'Aufbewahren: Wochen': 'Keep: weeks',
    'Bei jedem Backup-Lauf ein weiteres verschlüsseltes Archiv im Backup-Ordner unter _installation: die ganze Datenbank, der Schlüssel der App und die Einrichtung. Damit lässt sich eine neue, leere Installation im Einrichtungsassistenten wiederherstellen. Braucht das eingeschaltete Backup oben und ein eigenes Passwort unten.': 'With every backup run one more encrypted archive in the backup folder under _installation: the whole database, the app key and the setup. With it a new, empty installation can be restored in the setup wizard. Needs the backup above switched on and a password of its own below.',
    'Das Vollbackup der Installation wurde beim letzten Backup-Lauf nicht geschrieben.': 'The full backup of the installation was not written in the last backup run.',
    'Das Vollbackup enthält die Daten aller Benutzer: Mailtexte, die Zugangsdaten der Postfächer, Anmeldefaktoren, Schlüssel und bei Shuttle Dateinamen, Beteiligte und Nachrichtentexte. Nicht darin sind die Shuttle-Dateien und die Originale der Mails – die stehen in den Archiven der Postfächer. Wer das Passwort des Vollbackups kennt, kann alles darin lesen, auch die Daten von Benutzern mit eigenem Backup-Passwort.': 'The full backup holds the data of all users: mail texts, the sign-in data of the mailboxes, sign-in factors, keys and, for Shuttle, file names, who took part and message texts. Not in it are the Shuttle files and the originals of the mails – those are in the archives of the mailboxes. Whoever knows the password of the full backup can read everything in it, also the data of users with a backup password of their own.',
    'Das Vollbackup ist ausgeschaltet, die bisher geschriebenen Archive liegen noch im Backup-Ordner.': 'The full backup is switched off; the archives written so far are still in the backup folder.',
    'Das letzte Vollbackup der Installation ist älter als 2 Tage.': 'The last full backup of the installation is older than 2 days.',
    'Davor von jedem Monat das neueste. Die beiden neuesten Vollbackups bleiben immer.': 'Before that the newest of each month. The two newest full backups always stay.',
    'Davor von jeder Woche das neueste.': 'Before that the newest of each week.',
    'Dieses Passwort für das Vollbackup speichern?': 'Save this password for the full backup?',
    'Ein Admin hat zusätzlich das Vollbackup der Installation eingeschaltet. Es enthält die Daten aller Benutzer, auch deine Mailtexte, die Zugangsdaten deiner Postfächer und deine Schlüssel, und lässt sich mit dem Passwort des Vollbackups öffnen. Dein eigenes Backup-Passwort schützt die Archive deiner Postfächer, nicht das Vollbackup.': 'An admin has also switched on the full backup of the installation. It holds the data of all users, also your mail texts, the sign-in data of your mailboxes and your keys, and can be opened with the password of the full backup. Your own backup password protects the archives of your mailboxes, not the full backup.',
    'Ein Vollbackup der Installation mit den Daten aller Benutzer wird nicht geschrieben.': 'No full backup of the installation with the data of all users is written.',
    'Ein eigenes Passwort eintragen': 'Enter a password of your own',
    'Ein neues Passwort für das Vollbackup erzeugen? Es gilt erst, wenn du es bestätigt hast.': 'Make a new password for the full backup? It only counts once you have confirmed it.',
    'Entfernen angefordert – der Backup-Dienst erledigt das innerhalb von 10 Sekunden.': 'Removal requested – the backup service does it within 10 seconds.',
    'Es wird erst zum Passwort des Vollbackups, wenn du es hier bestätigst. Ältere Vollbackups behalten das Passwort, mit dem sie geschrieben wurden – bewahre ein früheres auf, solange solche Archive liegen.': 'It only becomes the password of the full backup when you confirm it here. Older full backups keep the password they were written with – keep an earlier one as long as such archives exist.',
    'Neues Passwort des Vollbackups': 'New password of the full backup',
    'Neues Passwort – jetzt im Passwortmanager speichern': 'New password – store it in your password manager now',
    'Ohne dieses Passwort lässt sich das Vollbackup nicht öffnen.': 'Without this password the full backup cannot be opened.',
    'Passwort des Vollbackups': 'Password of the full backup',
    'Passwort übernehmen': 'Use this password',
    'Vollbackup der Installation': 'Full backup of the installation',
    'Vollbackup der Installation schreiben': 'Write a full backup of the installation',
    'Von jedem der letzten Tage das neueste.': 'The newest of each of the last days.',
    'Vorhandene Vollbackups': 'Existing full backups',
    'Vorhandene Vollbackups entfernen': 'Remove existing full backups',
    'dazu das neueste Vollbackup: lesbar, vollständig, unverändert': 'plus the newest full backup: readable, complete, unchanged',
    'eingeschaltet': 'switched on',
    'noch keines geschrieben': 'none written yet',
    'noch nicht geprüft': 'not checked yet',
    '{n} vorhanden': '{n} present',
    'Ein eigenes Passwort, getrennt von dem der Postfach-Archive: Das Vollbackup enthält den Schlüssel der App und damit alle gespeicherten Zugangsdaten. Die App erzeugt eines mit {n} Zeichen; im Passwortmanager aufbewahren.': 'A password of its own, apart from the one of the mailbox archives: the full backup holds the app key and with it all stored sign-in data. The app makes one with {n} characters; keep it in your password manager.',
    'Für das Vollbackup ist noch kein Passwort gesetzt': 'No password is set for the full backup yet',
    'Noch kein Vollbackup vorhanden': 'No full backup yet',
    'Passwort des Vollbackups: mindestens 16 Zeichen': 'Password of the full backup: at least 16 characters',
    'Es wartet kein erzeugtes Passwort auf Bestätigung.': 'No generated password is waiting to be confirmed.',
    'Das Archiv lässt sich nicht öffnen: falsches Passwort oder kein Vollbackup': 'The archive cannot be opened: wrong password or not a full backup',
    'Das Archiv ist kein Vollbackup dieser App': 'The archive is not a full backup of this app',
    "Originale von Mails fehlen in der App – die vorhandenen Archive dieses Postfachs bleiben, wie sie sind": "Originals of mails are missing in the app – the existing archives of this mailbox stay as they are",
    "In der Datenbank fehlt die Rolle oder fehlen ihre Rechte, mit denen sie die Benutzer zusätzlich voneinander trennt – etwa nach dem Einspielen eines Datenbank-Dumps. Die Trennung durch die App selbst wirkt weiter.": "The database lacks the role, or the role lacks the rights, with which it keeps the users apart as a second layer – for example after a database dump was read in. The separation by the app itself still works.",
    "Beim letzten Backup-Lauf wurden {n} Postfächer nicht gesichert.":
        "In the last backup run {n} mailboxes were not backed up.",
    "Beim letzten Backup-Lauf wurde ein Postfach nicht gesichert.": "In the last backup run one mailbox was not backed up.",
    "Beim letzten Backup-Lauf wurden nicht alle Postfächer gesichert:":
        "In the last backup run not all mailboxes were backed up:",
    "Das letzte erfolgreiche Backup ist älter als 2 Tage.": "The last successful backup is older than 2 days.",
    "Im Datenverzeichnis sind nur noch {gib} GiB frei ({pct} %).":
        "Only {gib} GiB free in the data directory ({pct} %).",
    "Die Länder- und Netzdaten sind älter als 60 Tage – der Download klappt nicht.":
        "The country and network data is older than 60 days – the download does not work.",
    "Der Hintergrunddienst meldet sich seit über 15 Minuten nicht – Abruf, Senden und Prüfungen stehen.":
        "The background service has not reported for more than 15 minutes – fetching, sending and checks have "
        "stopped.",
    "Ein Proxy leitet Anfragen weiter, ist aber nicht als vertrauenswürdig eingetragen (MA_TRUSTED_PROXIES). Dann sehen alle Anfragen gleich aus, und die Bremsen treffen alle.":
        "A proxy forwards requests but is not listed as trusted (MA_TRUSTED_PROXIES). Then all requests look "
        "the same, and the brakes hit everybody.",
    "Anfragen von außen kommen ohne HTTPS an (oder der Proxy meldet X-Forwarded-Proto nicht).":
        "Requests from outside arrive without HTTPS (or the proxy does not send X-Forwarded-Proto).",
})

# German texts with values in them: the first pattern that matches the whole text gives the
# English one; {name} is the group of that name (SR8b J8-06).
EN_PATTERNS: list[tuple[str, str]] = [
    (r"Das Vollbackup stammt aus einer Installation mit (?P<a>.+?), diese läuft mit (?P<b>.+?)\. Es lässt sich nur in "
     r"dieselbe Datenbankart zurückspielen",
     "The full backup comes from an installation with {a}, this one runs with {b}. It can only be restored into "
     "the same kind of database"),
    (r"Das Vollbackup stammt aus Version (?P<v>.+?) der App, diese Installation ist älter\. Installiere mindestens "
     r"diese Version und spiele das Backup dann zurück",
     "The full backup comes from version {v} of the app, this installation is older. Install at least that version "
     "and restore the backup then"),
    (r"Die Tabellen des Backups passen nicht zu seiner Schema-Revision: (?P<x>.*)",
     "The tables of the backup do not fit its schema revision: {x}"),
    (r"Die Spalten der Tabelle (?P<x>.+?) passen nicht zur Schema-Revision des Backups",
     "The columns of table {x} do not fit the schema revision of the backup"),
    (r"Tabelle (?P<n>.+?): (?P<a>\d+) statt (?P<b>\d+) Zeilen gelesen", "Table {n}: {a} rows read instead of {b}"),
    (r"Archivtest fehlgeschlagen: (?P<x>.*)", "Archive test failed: {x}"),
    (r"Dieses Vollbackup stammt aus einer neueren Version der App \((?P<v>.+?)\) und lässt sich hier nicht lesen",
     "This full backup comes from a newer version of the app ({v}) and cannot be read here"),
    (r"(?P<m>.+?): Inhalt weicht von der Kopfdatei ab", "{m}: content differs from the header file"),
    (r"(?P<m>.+?): Inhalt weicht vom Original ab", "{m}: content differs from the original"),
]

EN_PREFIX: dict[str, str] = {
    "Letzter Backup-Lauf fehlgeschlagen: ": "Last backup run failed: ",
    "Der letzte Backup-Lauf ist fehlgeschlagen: ": "The last backup run failed: ",
    "Die Datei liegt gerade nicht auf diesem Rechner, sondern nur im Cloud-Speicher, und lässt sich deshalb nicht lesen: ":
        "The file is currently not on this computer but only in the cloud storage, so it cannot be read: ",
    "Hinweis: ": "Note: ",
    "Backup-Dienst nicht gestartet: ": "Backup service not started: ",
    "Mailserver meldet: ": "Mail server says: ",
    "Ausführbarer Dateityp ": "Executable file type ",
    "Ungültige Adresse: ": "Invalid address: ",
    "Adresse gehört schon zu einem anderen Kontakt: ": "Address already belongs to another contact: ",
    "Domain gehört schon zu einem anderen Kontakt: ": "Domain already belongs to another contact: ",
    "Zuerst einrichten: ": "Set up first: ",
    "Passkey nicht registriert: ": "Passkey not registered: ",
    "Limit erreicht: ": "Limit reached: ",
    "Zu viele Empfänger ": "Too many recipients ",
    "Zu viele neue Empfänger ": "Too many new recipients ",
    "Den Benutzernamen ": "The user name ",
}


def t(text: str, lang: str = "de", **kwargs) -> str:
    # "Rolle::Benutzer": the same German word with another English one (role "User", heading "Users")
    plain = text.partition("::")[2] or text
    out = plain
    if lang == "en":
        out = EN.get(text)
        if out is None:
            # the rest may be a text of its own ("Letzter Backup-Lauf fehlgeschlagen: " + reason)
            out = next((en + (t(plain[len(de):], lang) if len(plain) > len(de) else "")
                        for de, en in EN_PREFIX.items() if plain.startswith(de)), plain)
            if out is plain:        # a text with values filled in (errors of backup and restore)
                for pattern, en in EN_PATTERNS:
                    found = re.fullmatch(pattern, plain, re.S)
                    if found:
                        out = en.format(**found.groupdict())
                        break
    return out.format(**kwargs) if kwargs else out


# ------------------------------------------------------------ analysis texts
# The analysis stores its texts (summaries, explanations, route notes, finding
# details) in German with values filled in; for the English interface they
# are translated when shown. Order matters: the first pattern that matches the
# whole text wins; {name} in the English text is the group of that name.
_DUR = r"(?:\d+ s|\d+ min|\d+(?:\.\d)? h|\d+(?:\.\d)? Tage)"
_ANALYSIS_PATTERNS: list[tuple[str, str]] = [
    # DKIM / ARC
    (r"keine DKIM-Signatur", "no DKIM signature"),
    (r"nicht prüfbar – gespeichert sind nur die Kopfzeilen, nicht der Mailtext",
     "not checkable – only the header section is stored, not the message text"),
    (r"Signatur schon über die Kopfzeilen ungültig – (?P<rest>.*)",
     "signature invalid even over the header section – {rest}"),
    (r"keine ARC-Kette", "no ARC chain"),
    (r"cv=fail – Kette gebrochen, eine Station meldete schon cv=fail \((?P<n>\d+) Instanz\(en\)\)",
     "cv=fail – chain broken, a hop had already reported cv=fail ({n} instance(s))"),
    (r"cv=(?P<cv>\S+) \((?P<n>\d+) Instanz\(en\)\)", "cv={cv} ({n} instance(s))"),
    # DMARC
    (r"Absender nicht eindeutig: (?P<why>.*)", "sender not unambiguous: {why}"),
    (r"(?P<n>\d+) Adressen in der Absenderzeile", "{n} addresses in the sender line"),
    (r"(?P<p>kein Absender|keine vollständige Absenderadresse \(ohne Domain\)|\d+ Adressen in der Absenderzeile|"
     r"Absenderzeile nicht nach Standard aufgebaut|Absenderzeile enthält eine kodierte zweite Adresse): (?P<v>.*)",
     "{p}: {v}"),
    # indicators summary
    (r"(?P<c>keine Auffälligkeiten|\d+ kritisch(?:, \d+ Hinweis\(e\))?|\d+ Hinweis\(e\)) · (?P<l>\d+) Links, "
     r"(?P<a>\d+) Anhänge", "{c} · {l} links, {a} attachments"),
    (r"kein DMARC-Record für (?P<d>.+)", "no DMARC record for {d}"),
    (r"nicht prüfbar – DKIM ohne Mailinhalt nicht prüfbar, SPF passt nicht",
     "not checkable – DKIM cannot be checked without the message text, SPF does not match"),
    (r"fail – Policy (?P<rest>.*)", "fail – policy {rest}"),
    (r"pass via (?P<how>.+) – einliefernde IP nur geschätzt \(keine Trust-Boundary\)",
     "pass via {how} – connecting IP only guessed (no trust boundary)"),
    (r"DMARC-Eintrag nicht abrufbar \(DNS-Fehler bei _dmarc\.(?P<d>\S+)\) – später erneut prüfen",
     "DMARC record could not be fetched (DNS error at _dmarc.{d}) – check again later"),
    (r"mehrere DMARC-Einträge für (?P<d>\S+) – DMARC ist so nicht anwendbar",
     "several DMARC records for {d} – DMARC cannot be applied"),
    (r"nicht prüfbar – DNS-Fehler bei DKIM und SPF – später erneut prüfen",
     "not checkable – DNS error at DKIM and SPF – check again later"),
    (r"nicht prüfbar – DNS-Fehler bei (?P<what>DKIM|SPF) – später erneut prüfen",
     "not checkable – DNS error at {what} – check again later"),
    # SPF
    (r"client-ip aus dem obersten Received-SPF-Header", "client-ip from the topmost Received-SPF header"),
    (r"(?P<k>\S+) aus Authentication-Results \((?P<id>.*)\)", "{k} from Authentication-Results ({id})"),
    (r"erster Hop von außerhalb der Trust-Boundary \((?P<by>\S+) empfing von (?P<rest>.*)\)",
     "first hop from outside the trust boundary ({by} received from {rest})"),
    (r"letzter vertrauenswürdiger Hop mit öffentlicher IP", "last trusted hop with a public IP"),
    (r"oberster Received-Header mit öffentlicher IP \(keine Trust-Boundary passend\)",
     "topmost Received header with a public IP (no trust boundary matched)"),
    (r"keine verbindende IP ermittelbar", "connecting IP could not be determined"),
    (r"Übergabe an den Provider ohne lesbare IP – nicht bestimmbar",
     "handover to the provider without a readable IP – cannot be determined"),
    (r"Hop direkt unter der Trust-Boundary \(Provider-Host nicht in der Liste\?\)",
     "hop directly below the trust boundary (provider host not in the list?)"),
    (r"(?P<r>\S+) für (?P<d>\S+) von (?P<ip>\S+) \((?P<m>.*)\)", "{r} for {d} from {ip} ({m})"),
    (r"Heuristik", "heuristic"),
    # provider result
    (r"keine Authentication-Results", "no Authentication-Results"),
    # BIMI
    (r"keine Absender-Domain", "no sender domain"),
    (r"kein BIMI-Record für (?P<d>.+)", "no BIMI record for {d}"),
    (r"BIMI-Record ohne Logo \(Opt-out\)", "BIMI record without logo (opt-out)"),
    (r"Record vorhanden(?P<v>.*?), aber: (?P<p>.*)", "record present{v}, but: {p}"),
    (r"Logo darf angezeigt werden(?P<v>.*)", "logo may be shown{v}"),
    # route
    (r"Hop (?P<n>\d+): Zeitstempel (?P<s>\d+) s vor dem vorherigen \(Uhr falsch oder Header eingefügt\)",
     "hop {n}: timestamp {s} s before the previous one (wrong clock or inserted header)"),
    (rf"Hop (?P<n>\d+): (?P<d>{_DUR}) Verzögerung \(Warteschlange, Greylisting oder Zustellversuch\)",
     "hop {n}: {d} delay (queue, greylisting or delivery retry)"),
    (r"(?P<n>\d+) Hops – ungewöhnlich lange Route \(Weiterleitungen/Schleife\?\)",
     "{n} hops – unusually long route (forwarding/loop?)"),
    (rf"Date-Header liegt (?P<d>{_DUR}) nach dem ersten Received – Datum gefälscht oder Absender-Uhr falsch",
     "Date header is {d} after the first Received – forged date or wrong sender clock"),
    (rf"Date-Header liegt (?P<d>{_DUR}) vor dem ersten Received \(Rückdatierung, Entwurf oder lange Warteschlange\)",
     "Date header is {d} before the first Received (backdating, draft or long queue)"),
    (r"Einlieferung: HELO ist eine IP-Adresse \((?P<h>.*)\)", "entry at the provider: HELO is an IP address ({h})"),
    (r"Einlieferung: HELO „(?P<h>.*)“ ist kein vollständiger Hostname",
     "entry at the provider: HELO “{h}” is not a fully qualified host name"),
    (r"Einlieferung: HELO „(?P<h>.*)“ gibt sich als Provider-Server aus, IP (?P<ip>\S+) gehört nicht dazu",
     "entry at the provider: HELO “{h}” claims to be a provider server, IP {ip} does not belong to it"),
    (r"Einlieferung: kein Reverse-DNS für (?P<ip>\S+) protokolliert", "entry at the provider: no reverse DNS logged for {ip}"),
    (r"Einlieferung: HELO (?P<h>\S+) und rDNS (?P<r>\S+) gehören zu verschiedenen Domains",
     "entry at the provider: HELO {h} and rDNS {r} belong to different domains"),
    (r"Einlieferung ohne erkennbares TLS", "entry at the provider without recognisable TLS"),
    (r"TLS \(laut Protokoll\)", "TLS (per protocol)"),
    # finding details
    (r"(?P<h>.*) → Ziel ist (?P<t>.*)", "{h} → target is {t}"),
    (r"(?P<h>\S+) = (?P<u>\S+) – Schriften gemischt in „(?P<l>.*)“", "{h} = {u} – scripts mixed in “{l}”"),
    (r"(?P<h>\S+) = (?P<u>\S+) – liest sich wie „(?P<s>.*)“", "{h} = {u} – reads like “{s}”"),
    (r"(?P<h>\S+) = (?P<u>\S+) – sieht aus wie (?P<o>\S+)", "{h} = {u} – looks like {o}"),
    (r"(?P<h>\S+) = (?P<u>\S+) – auf Verwechslung mit bekannten Marken prüfen",
     "{h} = {u} – check for confusion with known brands"),
    (r"angezeigt: (?P<s>.*?) · Ziel: (?P<t>.*?) \(Ziel gehört zur Absender-Domain, vermutlich Klick-Tracking\)",
     "shown: {s} · target: {t} (the target belongs to the sender's domain, probably click tracking)"),
    (r"angezeigt: (?P<s>.*?) · Ziel: (?P<t>.*?) \(Klick-Tracking eines Versanddienstleisters\)",
     "shown: {s} · target: {t} (click tracking of a mailing service)"),
    (r"angezeigt: (?P<s>.*?) · Ziel: (?P<t>.*?) \(Linktext nennt die bestätigte Absender-Domain, vermutlich Klick-Tracking\)",
     "shown: {s} · target: {t} (the link text names the sender's confirmed domain, probably click tracking)"),
    (r"angezeigt: (?P<s>.*?) · Ziel: (?P<t>.*?) \(Link-Schutz eines Mail-Gateways – das eigentliche Ziel steht nicht im Link\)",
     "shown: {s} · target: {t} (link protection of a mail gateway – the actual target is not in the link)"),
    (r"angezeigt: (?P<s>.*?) · Ziel: (?P<t>.*)", "shown: {s} · target: {t}"),
    (r"„(?P<v>.*)“ – die angezeigte Endung ist gefälscht", "“{v}” – the displayed extension is fake"),
    (r"(?P<l>.*) – tarnt sich als \.(?P<e>\S+)", "{l} – disguised as .{e}"),
    (r"(?P<l>.*): deklariert als (?P<c>.*)", "{l}: declared as {c}"),
    (r"(?P<l>.*): (?P<n>\d+) verschlüsselte Datei\(en\)", "{l}: {n} encrypted file(s)"),
    (r"„(?P<n>.*)“ – tatsächlicher Absender (?P<a>.*)", "“{n}” – actual sender {a}"),
    (r"„(?P<n>.*)“ – Absender-Domain (?P<d>.*)", "“{n}” – sender domain {d}"),
    (r"Antworten gehen an (?P<r>\S+), nicht an (?P<d>\S+) · DMARC nicht bestanden",
     "replies go to {r}, not to {d} · DMARC not passed"),
    (r"Antworten gehen an (?P<r>\S+), nicht an (?P<d>\S+)", "replies go to {r}, not to {d}"),
    (r"zeigt (?P<s>.*) – der Text steht nicht im Link selbst · Ziel: (?P<t>.*)",
     "shows {s} – the text is not in the link itself · target: {t}"),
    (r"zeigt (?P<s>.*) – der Text steht nicht im Link selbst", "shows {s} – the text is not in the link itself"),
    (r"sendet an \(leer\)", "sends to (empty)"),
    (r"sendet an (?P<a>.*)", "sends to {a}"),
]
_ANALYSIS_RE = [(re.compile(p, re.S), en) for p, en in _ANALYSIS_PATTERNS]
_ROUTE_SUMMARY = re.compile(r"(?P<n>\d+) Hops(?:, Gesamtdauer (?P<d>[^,]+))?"
                            r"(?:, (?P<t>\d+) öffentliche\(r\) Hop\(s\) ohne erkennbares TLS)?"
                            r"(?:, (?P<a>\d+) Auffälligkeit\(en\))?")
_EN_WORDS = {" Tage": " days", "fehlt": "missing", " mit VMC/CMC": " with VMC/CMC",
             # problems of the sender line (in "Absender nicht eindeutig: …" and finding details)
             "keine vollständige Absenderadresse (ohne Domain)": "no complete sender address (no domain)",
             "Absenderzeile nicht nach Standard aufgebaut": "sender line not built to the standard",
             "Absenderzeile enthält eine kodierte zweite Adresse": "sender line contains an encoded second address",
             " Adressen in der Absenderzeile": " addresses in the sender line",
             "kein Absender": "no sender", " From-Header": " From headers",
             # indicators summary
             "keine Auffälligkeiten": "no findings", " kritisch": " critical", " Hinweis(e)": " hint(s)",
             " ohne Zertifikat (VMC/CMC) – ob ein Logo erscheint, entscheidet das Mailprogramm des Empfängers":
                 " without certificate (VMC/CMC) – whether a logo appears is up to the recipient's mail program",
             "DMARC dieser Mail nicht bestanden": "DMARC of this mail not passed",
             "DMARC-Policy ": "DMARC policy ",
             " – BIMI verlangt quarantine/reject ohne Testmodus (pct=100, kein t=y)":
                 " – BIMI requires quarantine/reject without test mode (pct=100, no t=y)",
             " – BIMI verlangt quarantine/reject mit pct=100": " – BIMI requires quarantine/reject with pct=100"}


def _words(text: str) -> str:
    for de, en in _EN_WORDS.items():
        text = text.replace(de, en)
    return text


def analysis(text: str | None, lang: str = "de") -> str:
    """A stored analysis text in the interface language (unknown texts stay as they are)."""
    if not text or lang != "en":
        return text or ""
    if text in EN:
        return EN[text]
    m = _ROUTE_SUMMARY.fullmatch(text)
    if m:
        out = f"{m['n']} hops"
        if m["d"]:
            out += f", total {_words(m['d'])}"
        if m["t"]:
            out += f", {m['t']} public hop(s) without recognisable TLS"
        if m["a"]:
            out += f", {m['a']} anomaly/anomalies"
        return out
    for rx, en in _ANALYSIS_RE:
        m = rx.fullmatch(text)
        if m:
            return en.format(**{k: _words(v or "") for k, v in m.groupdict().items()})
    return text


# ------------------------------------------------- login through Home Assistant
EN.update({
    "3. Anmeldung über Home Assistant": "3. Sign-in through Home Assistant",
    "Adresse dieser App (Empfänger im Token)": "Address of this app (audience in the token)",
    "Aktiv:": "Active:",
    "Anmeldung über Home Assistant erlauben": "Allow sign-in through Home Assistant",
    "Auch mit mehreren Benutzern als ganze Anmeldung zählen": "Count as the whole sign-in with several users too",
    "Die Home-Assistant-App signiert ein Einmal-Token mit ihrem privaten Schlüssel; hier steht nur der öffentliche.":
        "The Home Assistant app signs a one-time token with its private key; only the public key is stored here.",
    "Diese Verknüpfung entfernen?": "Remove this link?",
    "Ein Faktor (empfohlen)": "One factor (recommended)",
    "Einstellungen der Anmeldung über Home Assistant speichern?": "Save the settings of the sign-in through Home Assistant?",
    "Ganze Anmeldung": "Whole sign-in",
    "Genau so, wie die Home-Assistant-App sie einträgt, z. B. https://mail.example.org":
        "Exactly as the Home Assistant app writes it, e.g. https://mail.example.org",
    "Hinterlegt, Fingerabdruck": "Stored, fingerprint",
    "Home Assistant": "Home Assistant",
    "Home Assistant allein meldet an. Vor Senden und anderen heiklen Aktionen fragt die App trotzdem die eigenen Faktoren ab.":
        "Home Assistant alone signs in. Before sending and other sensitive actions the app still asks for your own factors.",
    "Home Assistant ersetzt das Passwort; der eigene zweite Faktor (Passkey oder Einmalcode) wird weiter abgefragt.":
        "Home Assistant takes the place of the password; your own second factor (passkey or one-time code) is still asked.",
    "Home-Assistant-Benutzer-ID": "Home Assistant user ID",
    "Mehr dazu in der Hilfe": "More in the help",
    "Mit MA_HA_LOGIN=off in der .env ist die Anmeldung über Home Assistant abgeschaltet, egal was hier steht.":
        "With MA_HA_LOGIN=off in .env the sign-in through Home Assistant is off, whatever is set here.",
    "Noch keiner hinterlegt.": "None stored yet.",
    "Notiz (optional)": "Note (optional)",
    "Nur verknüpfte Home-Assistant-Benutzer kommen hinein; neue Benutzer werden dabei nie angelegt. Die ID steht in Home Assistant unter Einstellungen → Personen → Benutzer (erweiterter Modus) oder nach einem abgelehnten Versuch im Protokoll.":
        "Only linked Home Assistant users get in; no user is ever created by this. The ID is shown in Home Assistant under Settings → People → Users (advanced mode) or in the log after a refused attempt.",
    "Ohne diese Wahl gilt mit mehreren Benutzern weiter: Passwort oder Home Assistant, dazu ein zweiter Faktor.":
        "Without this choice, several users still need the password or Home Assistant plus a second factor.",
    "Schlüssel entfernen (schaltet die Anmeldung ab)": "Remove the key (turns the sign-in off)",
    "Token gültig für (Sekunden)": "Token valid for (seconds)",
    "Höchstens {n} Sekunden.": "At most {n} seconds.",
    "Verknüpfen": "Link",
    "Verknüpfte Home-Assistant-Benutzer": "Linked Home Assistant users",
    "Mit „Ganze Anmeldung“ kommt an deine Mails, wer in Home Assistant angemeldet ist oder dort Apps einrichten darf. Lass deshalb „Ein Faktor“ und schütze die Admin-Konten dort mit zwei Faktoren.":
        "With “Whole sign-in”, anyone who is signed in to Home Assistant or may set up apps there gets to your mail. So keep “One factor” and protect the admin accounts there with two factors.",
    "Wie viel die Anmeldung über Home Assistant zählt": "How much the sign-in through Home Assistant counts",
    "Öffentlicher Schlüssel (Ed25519)": "Public key (Ed25519)",
    "über Home Assistant": "through Home Assistant",
    "Anmeldung über Home Assistant nicht möglich.": "Sign-in through Home Assistant not possible.",
    "Für die Anmeldung über Home Assistant fehlen Schlüssel oder Adresse.":
        "The sign-in through Home Assistant needs a key and an address.",
    "Öffentlicher Schlüssel fehlt oder ist zu lang.": "Public key missing or too long.",
    "Kein gültiger Ed25519-Schlüssel.": "Not a valid Ed25519 key.",
    "Die Adresse muss die Form https://name[:port] haben.": "The address must look like https://name[:port].",
    "Home-Assistant-Benutzer-ID fehlt oder ist ungültig.": "Home Assistant user ID missing or invalid.",
    "Benutzer nicht gefunden.": "User not found.",
    "Diese Home-Assistant-Benutzer-ID ist schon verknüpft.": "This Home Assistant user ID is already linked.",
})
EN.setdefault("Ungültige Eingabe.", "Invalid input.")


# ------------------------------------------------------------------ S/MIME, OpenPGP and transport (stage 1)
EN.update({
    "Verschlüsselung": "Encryption",
    "(verborgen)": "(hidden)",
    "Absender-Domain": "Sender domain",
    "Absender-Programm": "Sender's program",
    "Adresse passt nicht zum Absender": "Address does not match the sender",
    "Autocrypt: Der Absender bietet einen OpenPGP-Schlüssel an": "Autocrypt: the sender offers an OpenPGP key",
    "Berichte erwünscht": "Reports wanted",
    "Betreff verborgen: Der echte Betreff steht nur im verschlüsselten Teil (Header-Schutz).":
        "Subject hidden: the real subject is only in the encrypted part (header protection).",
    "DANE": "DANE",
    "DANE/TLSA abfragen": "Look up DANE/TLSA",
    "DNS-Eintrag und Policy der Absender-Domains und der Domains deiner Postfächer (HTTPS).":
        "DNS record and policy of sender domains and of the domains of your mailboxes (HTTPS).",
    "Domains deiner Postfächer": "Domains of your mailboxes",
    "Die Prüfungen sind ausgeschaltet (Einstellungen › Funktionen).": "The checks are switched off (Settings › Features).",
    "Die digitale Signatur passt nicht zum Inhalt": "The digital signature does not match the content",
    "Diese Mail ist weder verschlüsselt noch digital signiert.": "This message is neither encrypted nor digitally signed.",
    "Domains geprüft (MTA-STS, DANE, TLS-RPT) – im Hintergrund, abschaltbar unter Einstellungen › Funktionen.":
        "Domains checked (MTA-STS, DANE, TLS-RPT) – in the background, can be switched off under Settings › Features.",
    "Eigene S/MIME-Wurzelzertifikate": "Own S/MIME root certificates",
    "Eine gültige Signatur bestätigt den Inhalt und den Inhaber des Schlüssels – sie ersetzt DKIM und DMARC nicht und macht keine Warnung der Ampel ungültig.":
        "A valid signature confirms the content and the key's owner – it does not replace DKIM and DMARC and "
        "does not cancel any warning of the traffic light.",
    "Ende-zu-Ende": "End to end",
    "Ende-zu-Ende verschlüsselt": "End-to-end encrypted",
    "Ende-zu-Ende verschlüsselt und signiert": "End-to-end encrypted and signed",
    "Erst {d} nach dem Datum der Mail abgeschickt (Entwurf, Postausgang oder falsche Uhr).":
        "Only sent {d} after the message's date (draft, outbox or wrong clock).",
    "Fehler bei der Abfrage": "Error during the look-up",
    "Gilt für Mails an diese Domain. TLS und MTA-STS fließen nicht in die Ampel ein.":
        "Applies to mail to this domain. TLS and MTA-STS do not affect the traffic light.",
    "IP-Adresse, z. B. ein lokaler Unbound. Leer = DANE nicht prüfbar.":
        "IP address, e.g. a local Unbound. Empty = DANE not checkable.",
    "Inline-PGP": "Inline PGP",
    "Kopfzeilen geschützt – im signierten Teil stehen zusätzlich: {names}.":
        "Headers protected – the signed part repeats: {names}.",
    "Im signierten Teil stehen zusätzlich Kopfzeilen ({names}) – geschützt sind sie nur, wenn die Signatur gültig ist, und das ließ sich hier nicht bestätigen.":
        "The signed part repeats headers ({names}) – they are only protected if the signature is valid, and that could not be confirmed here.",
    "LibrePGP-AEAD (OCB)": "LibrePGP AEAD (OCB)",
    "MTA-STS": "MTA-STS",
    "MTA-STS abfragen": "Look up MTA-STS",
    "MX passen nicht zur Policy": "MX do not match the policy",
    "MX passen zur Policy": "MX match the policy",
    "Noch keine Domain geprüft.": "No domain checked yet.",
    "Noch nicht geprüft – das geschieht im Hintergrund.": "Not checked yet – this happens in the background.",
    "Noch nicht geprüft.": "Not checked yet.",
    "Ob eine Domain Berichte über TLS-Probleme haben möchte (DNS).": "Whether a domain wants reports about TLS problems (DNS).",
    "OpenPGP-Schlüssel per WKD laden": "Fetch OpenPGP keys via WKD",
    "PGP/MIME": "PGP/MIME",
    "Passt zum Absender": "Matches the sender",
    "Pfad zu einer PEM-Datei auf dem Server, zusätzlich zu den Wurzeln des Systems. Leer = nur System.":
        "Path to a PEM file on the server, in addition to the system's roots. Empty = system only.",
    "REQUIRETLS: Der Absender hat verlangt, dass jede Station TLS verwendet (RFC 8689).":
        "REQUIRETLS: the sender demanded that every station uses TLS (RFC 8689).",
    "S/MIME und OpenPGP in Mails werden immer erkannt. Die Abfragen hier gehen ins Internet – einmal pro Domain bzw. Adresse, zwischengespeichert, nur über HTTPS und nur zu öffentlichen Adressen. TLS und MTA-STS fließen nicht in die Ampel ein.":
        "S/MIME and OpenPGP in messages are always recognised. The look-ups here go to the internet – once per "
        "domain or address, cached, over HTTPS only and only to public addresses. TLS and MTA-STS do not "
        "affect the traffic light.",
    "S/MIME und OpenPGP, erkannt in den Mails selbst.": "S/MIME and OpenPGP, recognised in the messages themselves.",
    "S/MIME, offen signiert": "S/MIME, clear-signed",
    "S/MIME, verpackt signiert": "S/MIME, opaque-signed",
    "S/MIME, verschlüsselt (CBC)": "S/MIME, encrypted (CBC)",
    "S/MIME, verschlüsselt (authentisiert)": "S/MIME, encrypted (authenticated)",
    "SED ohne Integritätsschutz": "SED without integrity protection",
    "SEIPD v1 (mit MDC)": "SEIPD v1 (with MDC)",
    "SEIPD v2 (AEAD)": "SEIPD v2 (AEAD)",
    "Schlüssel aus": "Key from",
    "Schlüssel der Absender signierter OpenPGP-Mails und – beim Schreiben – der Empfänger ohne bekannten Schlüssel aus dem Web Key Directory ihrer Domain: Signaturen gelten damit als bestätigt, Mails an sie werden verschlüsselt. Die Domain erfährt dabei, dass ihre Mail geprüft wird bzw. dass jemand an diese Adresse schreibt.":
        "Keys of senders of signed OpenPGP mail and – while writing – of recipients without a known key from the Web Key Directory of their domain: signatures count as confirmed, mail to them is encrypted. The domain learns that its mail is checked or that someone writes to this address.",
    "Schlüssel unbekannt": "Key unknown",
    "Seriennr.": "Serial no.",
    "Signatur gültig und bestätigt, Unterzeichner ist der Absender": "Signature valid and confirmed, signer is the sender",
    "Signatur gültig, Unterzeichner nicht bestätigt": "Signature valid, signer not confirmed",
    "Signatur hier nicht prüfbar": "Signature cannot be checked here",
    "Signatur ungültig": "Signature invalid",
    "Signiert am": "Signed on",
    "Signiert am (laut Absender)": "Signed on (according to the sender)",
    "Station": "Station",
    "TLS-RPT": "TLS-RPT",
    "TLS-RPT abfragen": "Look up TLS-RPT",
    "TLSA ohne DNSSEC – zählt nicht": "TLSA without DNSSEC – does not count",
    "TLSA vorhanden, DNSSEC-bestätigt": "TLSA present, confirmed by DNSSEC",
    "TLSA-Einträge der Mailserver. Zählt nur mit einem DNSSEC-validierenden Resolver, sonst „nicht prüfbar“.":
        "TLSA records of the mail servers. Only counts with a DNSSEC-validating resolver, otherwise “not checkable”.",
    "Teil": "Part",
    "Testbetrieb": "Testing",
    "Transport": "Transport",
    "Transportschutz der Absender-Domains": "Transport protection of sender domains",
    "Validierender Resolver für DANE": "Validating resolver for DANE",
    "Verfahren": "Method",
    "Vermutlich Greylisting: {d} zwischen Absender und deinem Provider.":
        "Probably greylisting: {d} between the sender and your provider.",
    "Verschlüsselung prüfen": "Check encryption",
    "Warteschlange oder erneuter Zustellversuch: {d} Verzögerung.": "Queue or new delivery attempt: {d} delay.",
    "Web Key Directory der Domain": "the domain's Web Key Directory",
    "Wie gut ist die bei dir eingehende Mail unterwegs geschützt?": "How well is your incoming mail protected on its way?",
    "Zeitleiste": "Timeline",
    "Zeitleiste der Zustellung": "Delivery timeline",
    "Zertifikat": "Certificate",
    "Zertifikat gültig bis": "Certificate valid until",
    "Zertifikatskette": "Certificate chain",
    "ausgeschaltet": "switched off",
    "ausgestellt von": "issued by",
    "bei deinem Provider": "at your provider",
    "beim Absender": "at the sender",
    "dieser Mail (nicht bestätigt)": "this message (not confirmed)",
    "erzwungen": "enforced",
    "fehlerhaft": "faulty",
    "gültig": "valid",
    "ins Postfach": "into the mailbox",
    "intern": "internal",
    "keine TLSA-Einträge": "no TLSA records",
    "mit Passwort": "with password",
    "möchte verschlüsselte Antworten": "wants encrypted replies",
    "nicht eingerichtet": "not set up",
    "nicht geprüft": "not checked",
    "nicht lesbar": "unreadable",
    "nicht prüfbar": "not checkable",
    "nicht prüfbar – kein validierender Resolver eingestellt": "not checkable – no validating resolver configured",
    "nur für einen Teil der MX": "only for some of the MX",
    "ohne erkennbares TLS": "no recognisable TLS",
    "passt nicht zum Absender": "does not match the sender",
    "passt zum Absender": "matches the sender",
    "signiert": "signed",
    "signiert, nicht bestätigt": "signed, not confirmed",
    "ungültig": "invalid",
    "veraltetes TLS": "outdated TLS",
    "verschlüsselt": "encrypted",
    "ohne Verschlüsselung": "without encryption",
    "{d} innerhalb deines Providers (Spamprüfung, Warteschlange).": "{d} inside your provider (spam check, queue).",
    "{d} vom letzten Server bis ins Postfach.": "{d} from the last server into the mailbox.",
    "Übergabe an deinen Provider": "Handover to your provider",
    "„TLS-Required: No“ – der Absender erlaubt ausdrücklich eine Zustellung ohne TLS (RFC 8689).":
        "“TLS-Required: No” – the sender explicitly allows delivery without TLS (RFC 8689).",
    # hints of the Encryption tab (web/cryptoweb.py)
    "Veraltetes Hash-Verfahren {hash} in der Signatur.": "Outdated hash method {hash} in the signature.",
    "Schwacher RSA-Schlüssel mit {bits} Bit (unter 2048).": "Weak RSA key with {bits} bits (below 2048).",
    "Veraltete Verschlüsselung {cipher}.": "Outdated encryption {cipher}.",
    "OpenPGP ohne Integritätsschutz (altes SED-Paket ohne MDC) – Inhalt kann unbemerkt verändert werden.":
        "OpenPGP without integrity protection (old SED packet without MDC) – content can be changed unnoticed.",
    "Verschlüsselt im LibrePGP-Format (OCB). Zum Lesen braucht ein Programm dieses Format.":
        "Encrypted in LibrePGP format (OCB). A program needs this format to read it.",
    "S/MIME mit {cipher} ohne Manipulationsschutz – unsigniert anfällig für EFAIL-artige Angriffe.":
        "S/MIME with {cipher} without tamper protection – unsigned, it is open to EFAIL-style attacks.",
    "Post-Quanten-Verfahren {algo} (RFC 9980).": "Post-quantum method {algo} (RFC 9980).",
    "Mindestens ein Empfänger ist verborgen (anonyme Schlüssel-ID).": "At least one recipient is hidden (anonymous key ID).",
    "Der Schlüssel stammt nur aus dieser Mail (Autocrypt oder Anhang) – er belegt nicht, wem er gehört.":
        "The key only comes from this message (Autocrypt or attachment) – it does not prove who owns it.",
    "Die Signatur stammt von {signer}, nicht von der Absenderadresse.": "The signature comes from {signer}, not from the sender address.",
    "Signatur-Verfahren {algo} kann hier nicht geprüft werden.": "Signature method {algo} cannot be checked here.",
    "Das Zertifikat ist nicht für E-Mail-Schutz ausgestellt (Extended Key Usage).":
        "The certificate is not issued for e-mail protection (Extended Key Usage).",
    "Zertifikatskette nicht bestätigt: {error}": "Certificate chain not confirmed: {error}",
    "Zertifikatskette nicht prüfbar (keine Wurzelzertifikate).": "Certificate chain cannot be checked (no root certificates).",
    "Der geschützte Betreff weicht vom sichtbaren ab – maßgeblich ist der geschützte, wenn die Signatur gültig ist.":
        "The protected subject differs from the visible one – the protected one counts if the signature is valid.",
    "Der geschützte Betreff „{inner}“ weicht vom sichtbaren ab – maßgeblich ist der geschützte, wenn die Signatur gültig ist.":
        "The protected subject “{inner}” differs from the visible one – the protected one counts if the signature is valid.",
    "Der geschützte Absender ({inner}) weicht vom sichtbaren ab.": "The protected sender ({inner}) differs from the visible one.",
    "Der Betreff ist nicht verschlüsselt und für jeden Server unterwegs lesbar.":
        "The subject is not encrypted and readable by every server on the way.",
    "Inline-PGP in einem HTML-Teil – unsicher (EFAIL) und oft fehlerhaft dargestellt.":
        "Inline PGP in an HTML part – unsafe (EFAIL) and often shown wrongly.",
    "Verschlüsselter Teil zwischen unverschlüsselten HTML-Teilen – typisches EFAIL-Muster.":
        "Encrypted part between unencrypted HTML parts – a typical EFAIL pattern.",
    "Nur ein Teil der Mail ist geschützt – {parts} weitere(r) Textteil(e) ohne Schutz (z. B. Fußzeile einer Mailingliste).":
        "Only part of the message is protected – {parts} more text part(s) without protection (e.g. a mailing list footer).",
    "Die Absender-Domain verlangt TLS für Mail, die sie empfängt (MTA-STS oder DANE). Diese Mail lief über eine Station ohne erkennbares TLS – für ihren eigenen Versand ist das keine Pflicht, aber ungewöhnlich.":
        "The sender's domain requires TLS for mail it receives (MTA-STS or DANE). This message passed a station without recognisable TLS – not required for its own outgoing mail, but unusual.",
    # findings, verdict and statistics
    "Digitale Signatur ungültig": "Digital signature invalid",
    "Signatur gehört nicht zur Absenderadresse": "Signature does not belong to the sender address",
    "Verschlüsselter Teil zwischen unverschlüsselten HTML-Teilen (EFAIL-Muster)":
        "Encrypted part between unencrypted HTML parts (EFAIL pattern)",
    "Geschützter Absender weicht vom sichtbaren ab": "Protected sender differs from the visible one",
    "Digital signiert – Inhalt unverändert, Unterzeichner ist der Absender":
        "Digitally signed – content unchanged, signer is the sender",
    "Digital signiert: Der Inhalt ist unverändert und stammt vom Inhaber der Absenderadresse.":
        "Digitally signed: the content is unchanged and comes from the owner of the sender address.",
    "Die Signatur ersetzt die Prüfung des Absender-Servers (DMARC) nicht.":
        "The signature does not replace the check of the sending server (DMARC).",
    "signiert, Signatur gültig": "signed, signature valid",
    "weder noch": "neither",
    "MTA-STS erzwungen": "MTA-STS enforced",
    "MTA-STS im Testbetrieb": "MTA-STS in testing",
    "DANE (DNSSEC-bestätigt)": "DANE (confirmed by DNSSEC)",
    "TLS-Berichte (TLS-RPT)": "TLS reports (TLS-RPT)",
    "nichts davon": "none of these",
    # analysis summaries and details
    "nicht verschlüsselt, nicht signiert": "not encrypted, not signed",
    "nicht verschlüsselt, Schlüssel angeboten": "not encrypted, key offered",
    "keine Zeitangaben": "no times",
    "komprimiert": "compressed",
    "keine Signatur": "no signature",
    "keine Dokument-Signatur": "no document signature",
    "Schlüssel widerrufen": "key revoked",
    "Schlüssel war abgelaufen": "key had expired",
    "Post-Quanten-Signatur": "post-quantum signature",
    "Zertifikat des Unterzeichners fehlt": "signer's certificate missing",
    "signierter Inhalt fehlt": "signed content missing",
    "Inhalt verändert": "content changed",
    "Signatur nicht prüfbar": "signature cannot be checked",
    "Signatur nicht prüfbar (Schlüssel unbekannt)": "signature cannot be checked (key unknown)",
    "Inhalt und Signatur nicht prüfbar": "content and signature cannot be checked",
})
_ANALYSIS_RE.append((re.compile(r"Hash (?P<h>\S+)"), "hash {h}"))
_SUMMARY_PARTS = {"verschlüsselt": "encrypted", "ohne Verschlüsselung": "without encryption", "Signatur gültig": "signature valid",
                  "Signatur ungültig": "signature invalid", "signiert": "signed",
                  "Signatur nicht prüfbar (Schlüssel unbekannt)": "signature cannot be checked (key unknown)",
                  "Signatur nicht prüfbar": "signature cannot be checked", "TLS-Required: No": "TLS-Required: No",
                  "S/MIME": "S/MIME", "OpenPGP": "OpenPGP", "OpenPGP + S/MIME": "OpenPGP + S/MIME"}
_SUMMARY_RE = [(re.compile(r"verschlüsselt an (\d+) Empfänger"), "encrypted to {} recipient(s)"),
               (re.compile(r"Zustellung (.+)"), "delivery {}"),
               (re.compile(r"(\d+) öffentliche\(r\) Hop\(s\) ohne erkennbares TLS"),
                "{} public hop(s) without recognisable TLS"),
               (re.compile(r"(\d+) öffentliche\(r\) Hop\(s\) ohne TLS"), "{} public hop(s) without TLS"),
               (re.compile(r"(\d+) Hop\(s\) mit veraltetem TLS"), "{} hop(s) with outdated TLS")]
_analysis_base = analysis


def _summary_part(p: str) -> str | None:
    if p in _SUMMARY_PARTS:
        return _SUMMARY_PARTS[p]
    for rx, en in _SUMMARY_RE:
        m = rx.fullmatch(p)
        if m:
            return en.format(_words(m[1]))
    return None


# stored texts from older versions, worded without statements about other products (since 1.8.3)
_REWORDED = {" ohne Zertifikat (Gmail/Apple zeigen dann kein Logo)":
             " ohne Zertifikat (VMC/CMC) – ob ein Logo erscheint, entscheidet das Mailprogramm des Empfängers",
             " ohne Zertifikat (große Postfachanbieter zeigen dann meist kein Logo)":
             " ohne Zertifikat (VMC/CMC) – ob ein Logo erscheint, entscheidet das Mailprogramm des Empfängers"}


def analysis(text: str | None, lang: str = "de") -> str:  # noqa: F811 – extends the function above
    """As above, plus the comma-separated summaries of the e2e and transport modules."""
    for old, new in _REWORDED.items():
        if text and old in text:
            text = text.replace(old, new)
    out = _analysis_base(text, lang)
    if lang != "en" or not text or out != text:
        return out
    parts = [_summary_part(p) for p in text.split(", ")]
    return out if None in parts else ", ".join(parts)


def reason_params(params: dict | None, lang: str = "de") -> dict:
    """The values filled into a traffic-light reason, in the interface language (K24):
    a finding's detail is a stored analysis text, the expectation of a contact a
    description joined with " · " (contacts.describe). Domains, names and brands stay."""
    params = params or {}
    if lang != "en":
        return params
    out = dict(params)
    if out.get("detail"):
        out["detail"] = analysis(out["detail"], lang)
    if out.get("expected"):
        def part(text: str) -> str:
            if text.startswith("signiert von "):
                return t("signiert von", lang) + " " + text[len("signiert von "):]
            return t(text, lang)        # "SPF pass" and unknown parts stay as they are
        out["expected"] = " · ".join(part(p) for p in out["expected"].split(" · "))
    return out


EN.update({  # encryption: key ring, protection levels, emergency code, admin escrow
    "Verschlüsselung": "Encryption",
    "Verschlüsselung – mail-analyzer": "Encryption – mail-analyzer",
    "Mit Verschlüsselung kann nur der Empfänger eine Mail lesen – nicht die Mailserver unterwegs und nicht der Anbieter des Postfachs.":
        "With encryption only the recipient can read a mail – not the mail servers on the way and not the mailbox provider.",
    "Unten einschalten.": "Switch it on below.",
    "Ein Admin kann sie für diese App einschalten.": "An admin can switch it on for this app.",
    "Mit MA_ENCRYPTION=off in der .env ist die Verschlüsselung abgeschaltet, egal was hier steht.":
        "MA_ENCRYPTION=off in the .env switches encryption off, whatever is set here.",
    "Deine Schlüssel werden bei der nächsten Anmeldung mit Passwort automatisch eingerichtet – oder jetzt:":
        "Your keys are set up automatically at your next sign-in with password – or now:",
    "Jetzt einrichten": "Set up now",
    "Deine Schlüssel sind gesperrt. Verschlüsselte Mails lassen sich erst lesen und senden, wenn du sie in dieser Sitzung entsperrst.":
        "Your keys are locked. Encrypted mail can only be read and sent once you unlock them in this session.",
    "Schlüssel entsperren": "Unlock keys",
    "Passwort oder Notfall-Code": "Password or emergency code",
    "Entsperren": "Unlock",
    "Mit Passkey entsperren": "Unlock with passkey",
    "Verschlüsselung ist eingerichtet. Mails an andere Benutzer dieser App und an alle, deren Schlüssel bekannt ist, werden automatisch verschlüsselt; verschlüsselte Mails an dich werden beim Öffnen entschlüsselt.":
        "Encryption is set up. Mail to other users of this app and to everybody whose key is known is encrypted automatically; encrypted mail to you is decrypted when you open it.",
    "So funktioniert es": "How it works",
    "Es gibt noch keinen Notfall-Code. Ohne ihn sind deine verschlüsselten Mails verloren, wenn du Passwort und Passkey verlierst.":
        "There is no emergency code yet. Without it your encrypted mail is lost if you lose your password and passkey.",
    "Notfall-Code erzeugen": "Create emergency code",
    "Deine Schlüssel": "Your keys",
    "Aktiv": "Active",
    "Zurückgezogen": "Revoked",
    "Fingerabdruck": "Fingerprint",
    "Öffentlichen Schlüssel laden": "Download public key",
    "Diesen Schlüssel zurückziehen? Mails, die damit verschlüsselt wurden, bleiben lesbar; neue Mails an dich werden mit einem neuen Schlüssel verschlüsselt.":
        "Revoke this key? Mail encrypted with it stays readable; new mail to you is encrypted with a new key.",
    "Zurückziehen": "Revoke",
    "Noch kein Schlüssel.": "No key yet.",
    "Art des neuen Schlüssels": "Kind of the new key",
    "Kompatibel (empfohlen)": "Compatible (recommended)",
    "v4 – jedes OpenPGP-Programm kann dir verschlüsselt schreiben, und du kannst diese Mails auch in anderen Programmen lesen (etwa nach einem Export des Schlüssels).":
        "v4 – every OpenPGP program can write to you encrypted, and you can read that mail in other programs too (e.g. after exporting the key).",
    "v4 mit SEIPDv2": "v4 with SEIPDv2",
    "Neuere Verschlüsselung (AEAD, RFC 9580): Programme, die sie kennen, nutzen sie, alle anderen schreiben dir wie gewohnt. Liest du deine Mails auch in einem anderen Programm, muss es SEIPDv2 lesen können – sonst bleiben solche Mails dort leer.":
        "Newer encryption (AEAD, RFC 9580): programs that know it use it, all others write to you as usual. If you also read your mail in another program, it must be able to read SEIPDv2 – otherwise such mail stays empty there.",
    "Modern: Post-Quanten (v6)": "Modern: post-quantum (v6)",
    "Schutz auch gegen künftige Quantenrechner. Wer dir schreibt, braucht ein Programm für Schlüssel der Version 6.":
        "Protection against future quantum computers too. Whoever writes to you needs a program for version 6 keys.",
    "Ed25519/Cv25519 (v4, kompatibel)": "Ed25519/Cv25519 (v4, compatible)",
    "Ed25519/Cv25519 (v4 mit SEIPDv2)": "Ed25519/Cv25519 (v4 with SEIPDv2)",
    "Neuen Schlüssel erzeugen": "Create new key",
    "Weiteren Schlüssel erzeugen": "Create a further key",
    "Schutz deiner Schlüssel auf dem Server": "Protection of your keys on the server",
    "Standard: Die App sichert deine Schlüssel mit ihrem eigenen Schlüssel (secret.key) – nichts zu merken, nichts zu verlieren. Streng: Nur dein Passwort, ein Passkey oder dein Notfall-Code öffnen sie; auch wer Server und Datenbank hat, kann deine verschlüsselten Mails dann nicht lesen.":
        "Standard: the app protects your keys with its own key (secret.key) – nothing to remember, nothing to lose. Strict: only your password, a passkey or your emergency code open them; even someone with the server and the database cannot read your encrypted mail then.",
    "Schutzstufe": "Protection level",
    "Streng": "Strict",
    "Zurück zu Standard? Die App kann deine Schlüssel dann wieder mit ihrem eigenen Schlüssel öffnen.":
        "Back to standard? The app can then open your keys with its own key again.",
    "Zu Standard wechseln": "Switch to standard",
    "Streng schützen": "Protect strictly",
    "Wodurch sie sich öffnen lassen": "What opens them",
    "Passkey(s)": "passkey(s)",
    "Notfall-Code": "Emergency code",
    "Notfallzugang des Admins": "Admin emergency access",
    "Notfallzugang des Admins (wird beim nächsten Entsperren eingerichtet)":
        "Admin emergency access (set up at the next unlock)",
    "App-Schlüssel": "App key",
    "Erzeugt am": "Created on",
    "Noch keiner – für den strengen Schutz dringend empfohlen.": "None yet – strongly recommended for strict protection.",
    "Neuen Notfall-Code erzeugen? Der bisherige gilt dann nicht mehr.":
        "Create a new emergency code? The previous one stops working.",
    "Neuen Notfall-Code erzeugen": "Create new emergency code",
    "Passkey als Schlüssel hinzufügen": "Add passkey as a key",
    "Nur Passkeys mit PRF-Unterstützung (eine Erweiterung, die viele aktuelle Passwortmanager und Sicherheitsschlüssel können).":
        "Only passkeys with PRF support (an extension that many current password managers and security keys offer).",
    "Strenger Schutz braucht die Anmeldung der App (Einstellungen → Sicherheit).":
        "Strict protection needs the app's sign-in (Settings → Security).",
    "Für diese Installation": "For this installation",
    "nur Admins": "admins only",
    "Einstellungen der Verschlüsselung für alle Benutzer speichern?": "Save the encryption settings for all users?",
    "Grundeinstellungen": "Basics",
    "Verschlüsselung einschalten": "Switch encryption on",
    "Schlüssel für alle Benutzer, verschlüsselt lesen und senden.": "Keys for all users, read and send encrypted.",
    "Schlüssel automatisch erzeugen": "Create keys automatically",
    "Für jede eigene Absenderadresse bei der Anmeldung – im einfachen Modus ist dann nichts zu tun.":
        "For every own sender address at sign-in – nothing to do in the simple view.",
    "Post-Quanten-Schlüssel erlauben": "Allow post-quantum keys",
    "Nur auf Wunsch im Expertenmodus; sie setzen ein Programm für Schlüssel der Version 6 voraus.":
        "Only on request in the expert view; they require a program for version 6 keys.",
    "Schutz der Schlüssel": "Key protection",
    "Standard (empfohlen für die meisten)": "Standard (recommended for most)",
    "Mit dem App-Schlüssel gesichert, nichts zu merken.": "Protected with the app key, nothing to remember.",
    "Nur mit Passwort, Passkey oder Notfall-Code zu öffnen.": "Opened only with password, passkey or emergency code.",
    "Benutzer dürfen den strengen Schutz wählen": "Users may choose strict protection",
    "Notfallzugang durch Admins erlauben": "Allow emergency access by admins",
    "Pro Benutzer einschaltbar; der Benutzer sieht es. Hilft, wenn jemand Passwort und Notfall-Code verliert.":
        "Switched on per user; the user sees it. Helps when someone loses password and emergency code.",
    "Senden und Lesen": "Sending and reading",
    "Automatisch verschlüsseln": "Encrypt automatically",
    "Wenn für alle Empfänger ein Schlüssel bekannt ist. Solche Mails lassen sich nur in Programmen mit OpenPGP lesen – zum Beispiel hier in der App, in Thunderbird oder in Proton Mail.":
        "When a key is known for every recipient. Such mail can only be read in programs with OpenPGP – for "
        "example here in the app, in Thunderbird or in Proton Mail.",
    "Eigenen Schlüssel mitsenden (Autocrypt)": "Send own key along (Autocrypt)",
    "So lernen die Programme der Empfänger den Schlüssel automatisch.": "So the recipients' programs learn the key automatically.",
    "Betreff mit verschlüsseln": "Encrypt the subject too",
    "Unterwegs steht dann nur „...“ als Betreff. Solche Mails landen beim Empfänger eher im Spam-Ordner.":
        "On the way the subject is only “...”. Such mail is more likely to end up in the recipient's spam folder.",
    "Entschlüsselten Text für die Suche speichern": "Store decrypted text for search",
    "Aus: Verschlüsselte Mails werden nur beim Öffnen entschlüsselt und sind nicht durchsuchbar.":
        "Off: encrypted mail is decrypted only when opened and cannot be searched.",
    "KI-Assistent und MCP dürfen entschlüsselte Inhalte sehen": "AI assistant and MCP may see decrypted content",
    "Aus: Verschlüsselte Mails bleiben für die KI gesperrt.": "Off: encrypted mail stays closed to the AI.",
    "Schlüssel der Benutzer": "Users' keys",
    "Der Notfallzugang wird eingerichtet, sobald der Benutzer seine Schlüssel das nächste Mal entsperrt. Wiederherstellen setzt seinen Schutz auf Standard zurück; er kann danach wieder streng wählen.":
        "Emergency access is set up the next time the user unlocks their keys. Restoring puts their protection back to standard; they can choose strict again afterwards.",
    "noch nicht eingerichtet": "not set up yet",
    "Schlüssel": "keys",
    "Notfallzugang": "Emergency access",
    "aus": "off",
    "angefordert": "requested",
    "an": "on",
    "Notfallzugang ausschalten": "Switch emergency access off",
    "Notfallzugang einschalten": "Switch emergency access on",
    "Schlüssel dieses Benutzers wiederherstellen? Der Notfallzugang öffnet sie und setzt sie auf Standard-Schutz zurück.": "Restore this user's keys? The emergency access opens them and puts them back to standard protection.",
    "Wiederherstellen": "Restore",
    "Notfall-Code – mail-analyzer": "Emergency code – mail-analyzer",
    "Dein Notfall-Code": "Your emergency code",
    "Der Code wird nur jetzt angezeigt. Ausdrucken oder im Passwortmanager speichern und gut aufheben – ohne Passwort, Passkey und diesen Code lassen sich deine verschlüsselten Mails nicht mehr lesen. Ein früherer Notfall-Code gilt ab jetzt nicht mehr.":
        "The code is shown only now. Print it or store it in your password manager and keep it safe – without password, passkey and this code your encrypted mail can no longer be read. An earlier emergency code stops working now.",
    "Groß- und Kleinschreibung, Leerzeichen und Bindestriche spielen beim Eingeben keine Rolle.":
        "Upper and lower case, spaces and hyphens do not matter when you type it.",
    "Gesichert – zurück": "Saved – back",
    "Hier lassen sich Anmeldung, Passkeys, Einmalcodes und der Schutz deiner Schlüssel ändern. Bitte bestätige deshalb jedes Mal mit einem Sicherheitsfaktor.":
        "Sign-in, passkeys, one-time codes and the protection of your keys can be changed here. Please confirm with a security factor each time.",
    # messages of the server
    "Der Schlüsselbund lässt sich damit nicht öffnen.": "This does not open the key ring.",
    "Der Passkey liefert keinen Schlüssel (PRF).": "The passkey does not provide a key (PRF).",
    "Für diesen Benutzer gibt es keinen Notfallzugang von dir.": "You have no emergency access for this user.",
    "Für den strengen Schutz braucht es dein Passwort oder einen Passkey mit Schlüssel-Unterstützung (PRF).":
        "Strict protection needs your password or a passkey with key support (PRF).",
    "Noch kein Schlüsselbund.": "No key ring yet.",
    "Schlüsselbund beschädigt.": "Key ring damaged.",
    "Der Schlüsselbund passt nicht zum App-Schlüssel (secret.key).": "The key ring does not match the app key (secret.key).",
    "Schlüsselbund gesperrt – bitte mit Passwort, Passkey oder Notfall-Code entsperren.":
        "Key ring locked – please unlock with password, passkey or emergency code.",
    "Ungültige Adresse.": "Invalid address.",
    "Fremder Schlüssel.": "Not your key.",
    "Schlüssel nicht gefunden.": "Key not found.",
    "Die Verschlüsselung ist nicht eingeschaltet.": "Encryption is not switched on.",
    "Zu viele Fehlversuche – bitte später erneut versuchen.": "Too many failed attempts – please try again later.",
    "Passwort oder Notfall-Code passt nicht.": "Password or emergency code does not match.",
    "Strenger Schutz ist hier nicht möglich (nur mit Anmeldung).": "Strict protection is not possible here (needs sign-in).",
    "Nur für eigene Absenderadressen.": "Only for your own sender addresses.",
    "Post-Quanten-Schlüssel sind abgeschaltet.": "Post-quantum keys are switched off.",
    "Passkey nicht bestätigt.": "Passkey not confirmed.",
    "Mit diesem Passkey lässt sich der Schlüsselbund nicht öffnen.": "This passkey does not open the key ring.",
    "Dieser Benutzer hat noch keinen Schlüsselbund.": "This user has no key ring yet.",
    "Der Notfallzugang ist abgeschaltet.": "Emergency access is switched off.",
    "Dein eigener Schlüsselbund ist noch nicht bereit – bitte zuerst hier entsperren.":
        "Your own key ring is not ready yet – please unlock it here first.",
    "Kein Schlüsselbund.": "No key ring.",
})


EN.update({  # reading encrypted mail (web/e2eview.py, _decrypted.html)
    "Entschlüsselt – nur für dich, gespeichert wird davon nichts. Inhalte von außen bleiben gesperrt.":
        "Decrypted – only for you, nothing of it is stored. Content from outside stays blocked.",
    "Entschlüsselt – nur für dich. Der Text ist für deine Suche gespeichert (Einstellung des Admins). Inhalte von außen bleiben gesperrt.":
        "Decrypted – only for you. The text is stored for your search (admin setting). Content from outside stays blocked.",
    "Die Signatur passt nicht zum Inhalt – der Text wurde verändert oder stammt nicht vom Unterzeichner.":
        "The signature does not match the content – the text was changed or does not come from the signer.",
    "Signiert vom Absender (Schlüssel bestätigt).": "Signed by the sender (key confirmed).",
    "Signiert vom Absender (Schlüssel von dir bestätigt).": "Signed by the sender (key confirmed by you).",
    "Signatur gültig, den Schlüssel hast du mit dem Absender abgeglichen": "Signature valid, you compared the key with the sender",
    "Signiert, aber der Schlüssel des Absenders ist nicht bestätigt.": "Signed, but the sender's key is not confirmed.",
    "Signiert mit einem unbekannten Schlüssel – nicht bestätigt, wer die Mail geschrieben hat.": "Signed with an unknown key – it is not confirmed who wrote the message.",
    "Nicht signiert – wer die Mail geschrieben hat, ist damit nicht belegt.":
        "Not signed – this does not show who wrote the mail.",
    "Mehr dazu": "More about this",
    "Diese Mail ist verschlüsselt. Entsperre deine Schlüssel, um sie zu lesen.":
        "This mail is encrypted. Unlock your keys to read it.",
    "Diese Mail ist verschlüsselt. Für dich sind noch keine Schlüssel eingerichtet.":
        "This mail is encrypted. No keys are set up for you yet.",
    "Verschlüsselung einrichten": "Set up encryption",
    "Diese Mail ist für einen Schlüssel verschlüsselt, den du hier nicht hast – lesen kann sie nur, wer den passenden Schlüssel besitzt.":
        "This mail is encrypted for a key you do not have here – only the holder of the matching key can read it.",
    "Diese Mail ist mit S/MIME verschlüsselt. Lesen lässt sie sich hier mit deinem S/MIME-Zertifikat (Einstellungen → Verschlüsselung, Expertenansicht).":
        "This mail is encrypted with S/MIME. You can read it here with your S/MIME certificate (Settings → Encryption, expert view).",
    "Diese verschlüsselte Mail wird aus Sicherheitsgründen nicht entschlüsselt:":
        "For security reasons this encrypted mail is not decrypted:",
    "Warum?": "Why?",
    "Diese Mail ist Ende-zu-Ende verschlüsselt. Lesen verschlüsselter Mails ist in dieser App nicht eingeschaltet.":
        "This mail is end-to-end encrypted. Reading encrypted mail is not switched on in this app.",
    "Die Mail ließ sich nicht entschlüsseln.": "The mail could not be decrypted.",
    "Ohne Integritätsschutz, in HTML eingebettet oder zwischen fremde HTML-Teile gesetzt (EFAIL-Muster).":
        "No integrity protection, embedded in HTML or placed between other HTML parts (EFAIL pattern).",
    "Der verschlüsselte Teil steht nicht allein, sondern mit anderem Text vermischt.":
        "The encrypted part does not stand alone but is mixed with other text.",
    "Schlüssel angehängt: Die Mail enthält einen öffentlichen OpenPGP-Schlüssel":
        "Key attached: the mail contains a public OpenPGP key",
    "Von dir gesendet": "Sent by you",
    "Von dir gesendet – das ist deine eigene Kopie.": "Sent by you – this is your own copy.",
    "Sie wurde dir nicht zugestellt: Die Prüfung des Absender-Servers (DKIM, SPF, DMARC) trifft auf sie nicht zu. Oft legt der Provider die Kopie ab, bevor er die Mail signiert.":
        "It was not delivered to you: the check of the sending server (DKIM, SPF, DMARC) does not apply to it. Providers often store the copy before signing the mail.",
    "Deine eigene gesendete Mail – DKIM, SPF und DMARC prüfen, wer eine Mail zugestellt hat, und treffen auf diese Kopie nicht zu.":
        "Your own sent mail – DKIM, SPF and DMARC check who delivered a mail and do not apply to this copy.",
    "Die Mail ist an dein Zertifikat verschlüsselt, das Verfahren wird hier aber nicht unterstützt (z. B. AES-GCM oder ein EC-Schlüssel).":
        "The mail is encrypted to your certificate, but its method is not supported here (e.g. AES-GCM or an EC key).",
})

# sending encrypted (compose, cryptosend.py)
EN.update({
    "Ohne Verschlüsselung senden": "Send without encryption",
    "Verschlüsseln": "Encrypt",
    "Nur signieren": "Sign only",
    "Nicht verschlüsseln": "Do not encrypt",
    "Verschlüsselung ist nicht eingeschaltet.": "Encryption is not switched on.",
    "Für deine Absenderadresse gibt es noch keinen Schlüssel.": "There is no key for your sender address yet.",
    "Für diese Empfänger fehlt ein Schlüssel.": "A key is missing for these recipients.",
    "Mit Blindkopie wird nicht automatisch verschlüsselt.": "With a blind copy (Bcc) the mail is not encrypted automatically.",
    "Nicht alle Empfänger haben einen Schlüssel.": "Not every recipient has a key.",
    "Verschlüsselt senden geht nicht – für diese Empfänger fehlt ein Schlüssel":
        "Cannot send encrypted – a key is missing for these recipients",
    "Deine Schlüssel sind gesperrt – bitte unter Einstellungen → Verschlüsselung entsperren.":
        "Your keys are locked – please unlock them under Settings → Encryption.",
    "Verschlüsseln fehlgeschlagen – die Mail wurde nicht gesendet.": "Encryption failed – the mail was not sent.",
})

# importing keys, S/MIME, Web Key Directory (keysweb.py, keystore.py, smimecrypt.py)
EN.update({
    "Art": "Type",
    "Datei": "File",
    "Datei für das Web Key Directory laden": "Download the file for the Web Key Directory",
    "Dieses Zertifikat nicht mehr verwenden? Mails, die damit verschlüsselt wurden, bleiben lesbar.":
        "Stop using this certificate? Mail encrypted with it stays readable.",
    "Für eine deiner Absenderadressen: einen OpenPGP-Schlüssel aus einem anderen Programm (Thunderbird, GnuPG) oder ein S/MIME-Zertifikat mit privatem Schlüssel (.p12/.pfx). Der private Schlüssel wird wie deine anderen Schlüssel im Schlüsselbund verschlüsselt.":
        "For one of your sender addresses: an OpenPGP key from another program (Thunderbird, GnuPG) or an S/MIME certificate with its private key (.p12/.pfx). The private key is encrypted in your key ring like your other keys.",
    "Im Web Key Directory veröffentlichen": "Publish in the Web Key Directory",
    "Importiert": "Imported",
    "importiert": "imported",
    "Nicht mehr verwenden": "Stop using",
    "Nicht mehr verwendet": "No longer used",
    "OpenPGP-Schlüssel (.asc, .gpg)": "OpenPGP key (.asc, .gpg)",
    "Passwort der Datei (falls vorhanden)": "Password of the file (if any)",
    "S/MIME-Zertifikat (.p12, .pfx)": "S/MIME certificate (.p12, .pfx)",
    "Vorhandenen Schlüssel importieren": "Import an existing key",
    "Wer den Webserver deiner Domain betreibt, kann den Schlüssel dort ablegen – dann finden ihn andere Mailprogramme von selbst. Datei laden und unter einer dieser Adressen ablegen:":
        "Whoever runs the web server of your domain can put the key there – other mail programs then find it by themselves. Download the file and place it at one of these addresses:",
    "Zertifikat laden": "Download certificate",
    "Mit S/MIME signieren": "Sign with S/MIME",
    "Für deine Absenderadresse gibt es kein gültiges S/MIME-Zertifikat.":
        "There is no valid S/MIME certificate for your sender address.",
    "Bitte eine Datei auswählen.": "Please choose a file.",
    "Die Datei ist zu groß.": "The file is too large.",
    "Diesen Schlüssel gibt es hier schon.": "This key is already here.",
    "Dieser Schlüssel ist zurückgezogen.": "This key is revoked.",
    "Der Schlüssel gehört zu keiner deiner Absenderadressen.": "The key belongs to none of your sender addresses.",
    "Der Schlüssel gilt für mehrere deiner Adressen – bitte je Adresse einen eigenen Schlüssel importieren.":
        "The key is valid for several of your addresses – please import a separate key per address.",
    "Das Zertifikat gehört zu keiner deiner Absenderadressen.":
        "The certificate belongs to none of your sender addresses.",
    "Die Datei ist zu groß für einen Schlüssel.": "The file is too large for a key.",
    "Das ist kein privater OpenPGP-Schlüssel (nur ein öffentlicher oder etwas anderes).":
        "This is not a private OpenPGP key (only a public one or something else).",
    "Das ist kein privater OpenPGP-Schlüssel.": "This is not a private OpenPGP key.",
    "Mit dieser Passphrase lässt sich der Schlüssel nicht öffnen (oder er kann nicht signieren).":
        "This passphrase does not open the key (or the key cannot sign).",
    "Mit diesem Schlüssel lässt sich nicht entschlüsseln (kein Verschlüsselungs-Unterschlüssel oder falsche Passphrase).":
        "This key cannot decrypt (no encryption subkey or wrong passphrase).",
    "Die Datei ist zu groß für ein Zertifikat.": "The file is too large for a certificate.",
    "Die Datei lässt sich nicht öffnen – falsches Passwort oder keine .p12-Datei.":
        "The file cannot be opened – wrong password or not a .p12 file.",
    "In der Datei fehlt der private Schlüssel oder das Zertifikat.":
        "The file lacks the private key or the certificate.",
    "Das Zertifikat ist nicht für E-Mail (S/MIME) ausgestellt.": "The certificate is not issued for e-mail (S/MIME).",
    "Das Zertifikat enthält keine E-Mail-Adresse.": "The certificate contains no e-mail address.",
    "Nur RSA- und EC-Schlüssel werden unterstützt.": "Only RSA and EC keys are supported.",
})

EN.update({
    "Noch nicht gespeichert: Deine Auswahl ist unten eingetragen – bitte noch einmal „Speichern“.":
        "Not saved yet: your choice is filled in below – please click “Save” once more.",
    "Zu den Einstellungen": "To the settings",
})

EN.update({
    "Passkey nicht registriert – bitte erneut versuchen.": "Passkey not registered – please try again.",
})

EN.update({  # who may send without encryption (review 7, part A)
    "Benutzer dürfen eine Mail ohne Verschlüsselung senden": "Users may send a mail without encryption",
    "Aus: Ist für alle Empfänger ein Schlüssel bekannt, wird immer verschlüsselt – „Ohne Verschlüsselung senden“, „Nur signieren“ und „Nicht verschlüsseln“ gelten dann nicht. Gilt auch für Admins.":
        "Off: when a key is known for every recipient, the mail is always encrypted – “Send without encryption”, "
        "“Sign only” and “Do not encrypt” do not apply then. Applies to admins too.",
    "Benutzer dürfen das automatische Verschlüsseln je Absenderadresse abschalten":
        "Users may switch automatic encryption off per sender address",
    "Im Expertenmodus unter „Automatisch verschlüsseln je Absenderadresse“. Aus: gespeicherte Ausnahmen gelten nicht.":
        "In the expert view under “Automatic encryption per sender address”. Off: saved exceptions do not apply.",
    "Automatisch verschlüsseln je Absenderadresse": "Automatic encryption per sender address",
    "Aus: Mails von dieser Adresse gehen unverschlüsselt, auch wenn für alle Empfänger ein Schlüssel bekannt ist – zum Beispiel, wenn die Empfänger dort ein Mailprogramm ohne OpenPGP nutzen. Beim Schreiben lässt sich jede Mail trotzdem verschlüsseln.":
        "Off: mail from this address goes out unencrypted even when a key is known for every recipient – for "
        "example when the recipients use a mail program without OpenPGP there. Each mail can still be encrypted "
        "while writing.",
    "Ausnahmen erlaubt der Admin zurzeit nicht – es wird überall automatisch verschlüsselt.":
        "The admin does not allow exceptions at the moment – mail is encrypted automatically everywhere.",
    "Ausnahmen je Absenderadresse erlaubt der Admin nicht.": "The admin does not allow exceptions per sender address.",
    "Ohne Verschlüsselung senden ist hier nicht erlaubt – die Mail wird verschlüsselt.":
        "Sending without encryption is not allowed here – the mail will be encrypted.",
    "Für diese Absenderadresse ist automatisches Verschlüsseln abgeschaltet.":
        "Automatic encryption is switched off for this sender address.",
    "Doch verschlüsseln": "Encrypt after all",
    "Fehlende Schlüssel bei keys.openpgp.org suchen": "Look up missing keys at keys.openpgp.org",
    "Nur beim Schreiben, nur für Empfänger ohne bekannten Schlüssel. Die Adresse des Empfängers geht dabei an keys.openpgp.org; dort gefundene Schlüssel gelten als unbestätigt.":
        "Only while writing, only for recipients without a known key. The recipient's address is sent to "
        "keys.openpgp.org; keys found there count as unconfirmed.",
    "Benutzer dürfen ihre privaten Schlüssel exportieren": "Users may export their private keys",
    "Mit einer selbst gewählten Passphrase geschützt, nach erneuter Bestätigung – für Thunderbird oder als Sicherung des Archivs.":
        "Protected with a passphrase of their choice, after confirming again – for Thunderbird or as a backup "
        "for the archive.",
    "Privaten Schlüssel exportieren": "Export private key",
    "zuletzt exportiert am": "last exported on",
    "Als .p12-Datei für ein anderes Mailprogramm (Thunderbird, Outlook, macOS) oder als Sicherung. Die Datei ist mit der Passphrase geschützt, die du hier wählst – ohne sie lässt sie sich nicht öffnen.":
        "As a .p12 file for another mail program (Thunderbird, Outlook, macOS) or as a backup. The file is "
        "protected with the passphrase you choose here – it cannot be opened without it.",
    "Als .asc-Datei für ein anderes Mailprogramm (Thunderbird, GnuPG) oder als Sicherung. Der Schlüssel ist mit der Passphrase geschützt, die du hier wählst – ohne sie lässt er sich nicht verwenden.":
        "As an .asc file for another mail program (Thunderbird, GnuPG) or as a backup. The key is protected "
        "with the passphrase you choose here – it cannot be used without it.",
    "Wer die Datei samt Passphrase hat, kann deine verschlüsselten Mails lesen und in deinem Namen signieren. Bewahre beides getrennt und sicher auf.":
        "Whoever has the file and the passphrase can read your encrypted mail and sign in your name. Keep both "
        "safe and apart.",
    "Hatte dieser Schlüssel beim Import schon eine eigene Passphrase, behält er sie – die Felder bleiben dann leer.":
        "If this key had its own passphrase when it was imported, it keeps it – leave the fields empty then.",
    "Passphrase": "Passphrase",
    "Mindestens 12 Zeichen, nicht dein Anmelde-Passwort. Vor dem Export fragt die App nach deinem Sicherheitsfaktor.":
        "At least 12 characters, not your sign-in password. Before the export the app asks for your security factor.",
    "Vorschlag": "Suggestion",
    "In beide Felder übernehmen": "Put into both fields",
    "Zufällig erzeugt, etwa 100 Bit. Genau so eingeben, mit Bindestrichen – am besten im Passwortmanager speichern.":
        "Random, about 100 bits. Type it exactly like this, with the hyphens – best kept in a password manager.",
    "Bitte nicht dein Anmelde-Passwort verwenden – nimm den Vorschlag oder eine eigene Passphrase.":
        "Please do not use your sign-in password – take the suggestion or a passphrase of your own.",
    "Exportieren privater Schlüssel erlaubt der Admin nicht.": "The admin does not allow exporting private keys.",
    "Deine Schlüssel sind gesperrt – bitte zuerst entsperren.": "Your keys are locked – please unlock them first.",
    "Die Passphrase ist zu kurz (mindestens 12 Zeichen).": "The passphrase is too short (at least 12 characters).",
    "Die beiden Passphrasen stimmen nicht überein.": "The two passphrases do not match.",
    "Dieser Schlüssel lässt sich nicht exportieren.": "This key cannot be exported.",
    # A3/A4: keyserver and confirming keys of others
    "Ein Empfänger hat einen anderen Schlüssel als den, den du bestätigt hast – automatisch wird erst nach erneutem Bestätigen verschlüsselt.":
        "A recipient has a different key from the one you confirmed – automatic encryption resumes once you "
        "confirm it again.",
    "Ein Schlüssel stammt von keys.openpgp.org und ist unbestätigt – automatisch wird erst nach dem Bestätigen verschlüsselt.":
        "A key comes from keys.openpgp.org and is unconfirmed – automatic encryption starts once you confirm it.",
    "Schlüssel eines Benutzers dieser App – automatisch bestätigt.": "Key of a user of this app – confirmed automatically.",
    "Von der Domain der Adresse veröffentlicht (Web Key Directory) – gilt als bestätigt.":
        "Published by the address's domain (Web Key Directory) – counts as confirmed.",
    "Aus einer Mail dieser Adresse übernommen (Autocrypt) – unbestätigt.":
        "Taken from a mail of this address (Autocrypt) – unconfirmed.",
    "An eine Mail dieser Adresse angehängt – unbestätigt.": "Attached to a mail of this address – unconfirmed.",
    "Bei keys.openpgp.org gefunden – unbestätigt.": "Found at keys.openpgp.org – unconfirmed.",
    "Der Schlüssel hat sich inzwischen geändert – bitte noch einmal vergleichen.":
        "The key has changed in the meantime – please compare again.",
    "Achtung: Für diese Adresse gibt es jetzt einen anderen Schlüssel als den, den du bestätigt hast. Das kann ein neuer Schlüssel des Empfängers sein – oder ein untergeschobener. Automatisch wird erst wieder verschlüsselt, wenn du den neuen Fingerabdruck verglichen und bestätigt hast.":
        "Attention: this address now has a different key from the one you confirmed. It may be a new key of the "
        "recipient – or a planted one. Automatic encryption resumes once you have compared and confirmed the new "
        "fingerprint.",
    "Automatisch bestätigt": "Confirmed automatically",
    "Bestätigung entfernen": "Remove confirmation",
    "Bisher bestätigt": "Confirmed so far",
    "Den QR-Code kann die andere Person mit einer App wie OpenKeychain scannen. Zu Hause in Ruhe vergleichen genügt – wichtig ist nur der zweite Weg.":
        "The other person can scan the QR code with an app such as OpenKeychain. Comparing at home in peace is "
        "fine – what matters is the second channel.",
    "Diese App: Einstellungen → Verschlüsselung → Deine Schlüssel.": "This app: Settings → Encryption → Your keys.",
    "Fingerabdruck prüfen": "Check fingerprint",
    "Frag die Person über einen zweiten Weg nach ihrem Fingerabdruck – am Telefon, persönlich oder über einen Messenger, nicht per Mail. Stimmen alle Vierergruppen überein, gehört der Schlüssel wirklich ihr.":
        "Ask the person for their fingerprint over a second channel – by phone, in person or via a messenger, not "
        "by mail. If all groups of four match, the key really is theirs.",
    "Für diese Adresse ist kein Schlüssel bekannt.": "No key is known for this address.",
    "Geänderter Schlüssel": "Changed key",
    "OpenPGP-Schlüssel": "OpenPGP key",
    "Proton Mail: Einstellungen → Verschlüsselung und Schlüssel → E-Mail-Verschlüsselungsschlüssel.":
        "Proton Mail: Settings → Encryption and keys → Email encryption keys.",
    "Schlüssel des Absenders für Antworten": "Sender's key for replies",
    "Schlüssel prüfen": "Check key",
    "Schlüssel prüfen – mail-analyzer": "Check key – mail-analyzer",
    "So vergleichst du den Fingerabdruck": "How to compare the fingerprint",
    "Sobald eine Mail mit Autocrypt-Kopfzeile von dieser Adresse kommt oder ihre Domain einen Schlüssel veröffentlicht, steht er hier.":
        "As soon as a mail with an Autocrypt header arrives from this address or its domain publishes a key, it "
        "shows here.",
    "Stimmt überein": "Matches",
    "Thunderbird: Konten-Einstellungen → Ende-zu-Ende-Verschlüsselung → Schlüssel-Eigenschaften.":
        "Thunderbird: Account settings → End-to-end encryption → Key properties.",
    "Unbestätigt": "Unconfirmed",
    "Von der Domain bestätigt": "Confirmed by the domain",
    "Von dir bestätigt": "Confirmed by you",
    "Zurück zur Verschlüsselung": "Back to encryption",
    "anderer Schlüssel als der bestätigte": "different key from the confirmed one",
    "automatisch bestätigt": "confirmed automatically",
    "automatisch bestätigt (Benutzer dieser App)": "confirmed automatically (user of this app)",
    "unbestätigt": "unconfirmed",
    "von der Domain bestätigt": "confirmed by the domain",
    "von der Domain bestätigt (Web Key Directory)": "confirmed by the domain (Web Key Directory)",
    "von dir bestätigt": "confirmed by you",
    # A5: only readable in the app
    "Diese Mail ist mit OpenPGP verschlüsselt. Lesen kannst du sie hier in der App oder in einem Mailprogramm mit OpenPGP.":
        "This mail is encrypted with OpenPGP. You can read it here in the app or in a mail program with OpenPGP.",
    "Eine ruhige Zeile über OpenPGP-verschlüsselten Mails: Lesen lassen sie sich hier in der App oder in einem Mailprogramm mit OpenPGP.":
        "A quiet line above OpenPGP-encrypted mail: it can be read here in the app or in a mail program with OpenPGP.",
    "Hinweis bei verschlüsselten Mails": "Notice on encrypted mail",
    "Möchtest du sie auch in Thunderbird lesen, kannst du deinen privaten Schlüssel exportieren: Darstellung → Ansicht „Experte“, dann hier unter „Deine Schlüssel“.":
        "To read them in Thunderbird as well, you can export your private key: Display → view “Expert”, then here "
        "under “Your keys”.",
    "Nicht mehr anzeigen": "Do not show again",
    "Verschlüsselte Mails kannst du hier in der App lesen. In einem Mailprogramm brauchst du dafür OpenPGP, sonst siehst du statt des Textes einen Anhang.":
        "You can read encrypted mail here in the app. In a mail program you need OpenPGP for it, otherwise you see an attachment instead of the text.",
    "Wo sich verschlüsselte Mails lesen lassen": "Where encrypted mail can be read",
    # A6: hover texts of the tabs
    "Die Mail selbst mit Anhängen und Tags": "The mail itself with attachments and tags",
    "Links, Anhänge und Absender auf Auffälligkeiten geprüft": "Links, attachments and sender checked for anything odd",
    "DKIM, SPF, DMARC, ARC und BIMI – ist der Absender bestätigt?": "DKIM, SPF, DMARC, ARC and BIMI – is the sender confirmed?",
    "Über welche Server die Mail kam, Station für Station, mit Verschlüsselung je Abschnitt":
        "Which servers the mail passed, hop by hop, with the encryption of each leg",
    "Ende-zu-Ende-Verschlüsselung und Signaturen (OpenPGP, S/MIME), Transport-Sicherheit der Domain":
        "End-to-end encryption and signatures (OpenPGP, S/MIME), transport security of the domain",
    "Alle Kopfzeilen der Mail, wie sie angekommen sind": "Every header line of the mail as it arrived",
    "Wie die Mail aus Teilen besteht (MIME): Text, HTML, Bilder, Anhänge":
        "How the mail is made of parts (MIME): text, HTML, images, attachments",
    "Der vollständige Quelltext der Mail": "The complete source of the mail",
    "Was mit der Mail in der App geschah: abgerufen, verschoben, getaggt, geprüft":
        "What happened to the mail in the app: fetched, moved, tagged, checked",
    # part F: sign-in security
    "Fehlgeschlagene Anmeldeversuche seit deinem vorletzten Besuch:": "Failed sign-in attempts before your last visit:",
    "Heimnetz": "home network",
    "OK, gelesen": "OK, noted",
    "Seit deinem letzten Besuch gab es fehlgeschlagene Anmeldeversuche für dein Konto:":
        "Since your last visit there were failed sign-in attempts for your account:",
    "Warst du das nicht, ändere dein Passwort und prüfe die Sitzungen.":
        "If that was not you, change your password and check the sessions.",
    "extern": "external",
    "neue Adresse": "new address",
    "neues Gerät": "new device",
    "privates Netz": "private network",
    "privates Netz (VPN)": "private network (VPN)",
    "Die Ampel bleibt maßgeblich.": "The traffic light still decides.",
    "zuletzt am": "last on",
    "„Heimnetz“: Adresse aus dem eigenen Netz – auch Zugriffe von zu Hause über den öffentlichen Namen erscheinen oft als Adresse des Routers. „extern“: aus dem Internet, zum Beispiel unterwegs über Mobilfunk.":
        "“home network”: an address from your own network – access from home via the public name often shows "
        "up as the router's address. “external”: from the internet, for example on the go over mobile data.",
    "Dieser Bereich ist nur aus den festgelegten Netzen erreichbar (zum Beispiel aus dem Heimnetz). Deine Adresse:":
        "This area can only be used from the configured networks (for example the home network). Your address:",
    "Zurück zur App": "Back to the app",
})


# ------------------------------------------------- domain review (1.9): sender check
EN.update({
    "Eigene Prüfung": "Own check",
    "DKIM geprüft": "DKIM checked",
    "Ausgewertet mit den DNS-Einträgen zum Zeitpunkt der Prüfung (siehe DNS-Tab). Trust-Boundary:":
        "Evaluated with the DNS records at the time of the check (see the DNS tab). Trust boundary:",
    "nur Test – durchgesetzt:": "test only – enforced:",
    "Absender-Domain existiert nicht": "sender domain does not exist",
    "laut Absender (nicht überprüfbar)": "claimed by the sender (not verifiable)",
    ", unterhalb der Einlieferung – vom Absender mitgebracht, nicht verwendet":
        ", below the provider's entry – brought along by the sender, not used",
    "verwendet": "used",
    "nicht in der Trust-Boundary – vom Absender fälschbar, nicht verwendet":
        "outside the trust boundary – can be forged by the sender, not used",
    "Provider-Ergebnis nicht in der Trust-Boundary – vom Absender fälschbar, nicht verwendet.":
        "Provider result outside the trust boundary – can be forged by the sender, not used.",
    "Veraltetes Verfahren rsa-sha1 – nach RFC 8301 nicht geprüft und nicht gewertet.":
        "Obsolete algorithm rsa-sha1 – not checked and not counted, per RFC 8301.",
    "Kette gebrochen: Eine Station hatte sie schon als ungültig gemeldet (cv=fail).":
        "Chain broken: a hop had already reported it as invalid (cv=fail).",
    "– einliefernde IP nur geschätzt (keine Trust-Boundary), bestätigt den Absender nicht allein":
        "– connecting IP only guessed (no trust boundary), does not confirm the sender alone",
    ", aus ARC": ", from ARC",
})


EN.update({  # 1.9.0: notifications (web push, Home Assistant webhook per user)
    "Benachrichtigungen": "Notifications",
    "Die App meldet sich, wenn eine neue Mail zu deiner Auswahl passt oder wenn an deinem Konto etwas Auffälliges passiert. Du bestimmst, bei welchen Mails – damit nur ankommt, was dir wichtig ist.":
        "The app notifies you when a new message matches your choice or when something unusual happens to your account. You decide for which messages – so only what matters to you gets through.",
    "Dieses Gerät": "This device",
    "Der Text einer Meldung wird verschlüsselt bis zu diesem Browser übertragen. Der Benachrichtigungsdienst des Browsers sieht, dass und wann eine Meldung kommt, aber nicht ihren Text. Je nach Einstellung des Geräts erscheint der Text auch auf dem Sperrbildschirm.":
        "The text of a notification is encrypted all the way to this browser. The browser's notification service sees that and when a notification arrives, but not its text. Depending on the device's settings the text also shows on the lock screen.",
    "Benachrichtigungen sind auf diesem Gerät eingeschaltet.": "Notifications are on for this device.",
    "Benachrichtigungen sind auf diesem Gerät ausgeschaltet.": "Notifications are off for this device.",
    "Dieser Browser hat Benachrichtigungen für diese Seite gesperrt. Erlaube sie in den Einstellungen des Browsers und lade die Seite neu.":
        "This browser has blocked notifications for this site. Allow them in the browser's settings and reload the page.",
    "Dieser Browser kann hier keine Benachrichtigungen empfangen.": "This browser cannot receive notifications here.",
    "Auf diesem Gerät gehen Benachrichtigungen erst, wenn die App auf dem Home-Bildschirm liegt: im Teilen-Menü „Zum Home-Bildschirm“ wählen, die App von dort öffnen und hier einschalten.":
        "On this device notifications only work once the app is on the home screen: choose “Add to Home Screen” in the share menu, open the app from there and switch them on here.",
    "Das hat nicht geklappt.": "That did not work.",
    "Wird geprüft …": "Checking …",
    "Name des Geräts (für deine Liste)": "Name of the device (for your list)",
    "z. B. Tablet": "e.g. tablet",
    "Auf diesem Gerät einschalten": "Switch on for this device",
    "Auf diesem Gerät ausschalten": "Switch off for this device",
    "Wege": "Channels",
    "dieses Gerät": "this device",
    "hinzugefügt am": "added on",
    "zuletzt zugestellt": "last delivered",
    "noch nichts zugestellt": "nothing delivered yet",
    "zuletzt fehlgeschlagen": "last attempt failed",
    "Dieses Gerät entfernen? Es erhält dann keine Benachrichtigungen mehr.": "Remove this device? It will no longer receive notifications.",
    "Von einem Admin eingerichtet. Auf diesem Weg ist der Text nicht durchgehend verschlüsselt: Er liegt in Home Assistant lesbar vor und geht von dort über den Benachrichtigungsdienst der Home-Assistant-App zu deinem Gerät.":
        "Set up by an admin. On this channel the text is not encrypted end to end: Home Assistant can read it, and from there it travels through the notification service of the Home Assistant app to your device.",
    "Noch kein Weg eingerichtet. Schalte Benachrichtigungen oben für dieses Gerät ein – oder bitte einen Admin, deinen Home-Assistant-Webhook einzutragen.":
        "No channel set up yet. Switch notifications on for this device above – or ask an admin to enter your Home Assistant webhook.",
    "Neue Mail: von wem?": "New mail: from whom?",
    "Gemeldet wird nur, was neu im Posteingang liegt und noch ungelesen ist – und nur, wenn Absender und Ampel beide zu deiner Auswahl passen.":
        "Only mail that is new in the inbox and still unread is announced – and only if sender and traffic light both match your choice.",
    "Nur Kontakte aus dem Adressbuch": "Only contacts from the address book",
    "Absender, die du im Adressbuch hast.": "Senders you have in your address book.",
    "Kontakte und alle, denen ich schon geschrieben habe": "Contacts and everybody I have written to",
    "Das Adressbuch und jede Adresse, an die du aus dieser App eine Mail gesendet hast.":
        "The address book and every address you have sent a message to from this app.",
    "Alle – der komplette Posteingang": "Everyone – the whole inbox",
    "Jede neue Mail im Posteingang, die zur Ampel-Auswahl passt.": "Every new message in the inbox that matches the traffic-light choice.",
    "Niemand – keine Meldung bei neuer Mail": "Nobody – no notification for new mail",
    "Meldungen zur Sicherheit deines Kontos kommen weiterhin.": "Notifications about the security of your account still arrive.",
    "Mehr Einstellungen": "More settings",
    "Neue Mail: mit welcher Ampel?": "New mail: with which traffic light?",
    "Rot ist in der Vorgabe aus, damit dich eine Fälschung nicht aufschreckt: Gibt sich eine Mail als ein Kontakt aus, dessen Mails die App bisher bestätigen konnte, und besteht sie die Prüfung nicht, ist sie rot. In der Mailliste siehst du sie weiterhin mit ihrer Warnung.":
        "Red is off by default so that a forgery does not startle you: a message that pretends to come from a contact whose messages the app could confirm so far, and fails the check, is red. You still see it in the mail list with its warning.",
    "Melden bei": "Notify for",
    "Grau (nicht geprüft)": "Grey (not checked)", "Rot (Warnung)": "Red (warning)",
    "Neue Mail: was und wohin?": "New mail: what and where to?",
    "An meine Geräte (Browser)": "To my devices (browsers)",
    "Die Geräte aus der Liste oben.": "The devices in the list above.",
    "Text der Meldung auf meinen Geräten": "Text of the notification on my devices",
    "Absender und Betreff": "Sender and subject", "Nur der Absender": "Sender only", "Nur „Neue Mail“": "Only “New mail”",
    "An Home Assistant": "To Home Assistant",
    "Text der Meldung in Home Assistant": "Text of the notification in Home Assistant",
    "Dieser Text ist in Home Assistant lesbar.": "Home Assistant can read this text.",
    "Ruhezeit": "Quiet hours",
    "In dieser Zeit meldet die App keine neuen Mails und reicht sie auch nicht nach. Es gilt die Uhrzeit des Servers. Beide Felder leer: keine Ruhezeit.":
        "During this time the app does not announce new mail and does not catch up later. The server's clock applies. Both fields empty: no quiet hours.",
    "Beim Abmelden": "When signing out",
    "Benachrichtigungen auf dem Gerät beenden": "Stop notifications on the device",
    "Wer sich abmeldet, bekommt auf diesem Gerät nichts mehr, bis er sie dort wieder einschaltet.":
        "After signing out, this device receives nothing until notifications are switched on there again.",
    "Benachrichtigungen bleiben": "Keep notifications",
    "Absender und Betreff neuer Mails erscheinen dann auch auf einem abgemeldeten Gerät.":
        "Sender and subject of new mail then also show on a device that is signed out.",
    "Sicherheit deines Kontos": "Security of your account",
    "Diese Meldungen legt ein Admin fest, weil sie alle Konten der Installation schützen. Du kannst sie nicht abschalten; sie kommen auch in der Ruhezeit und auf allen deinen Wegen.":
        "An admin decides on these notifications because they protect every account of the installation. You cannot switch them off; they also arrive during quiet hours and on all your channels.",
    "Gemeldet wird sofort:": "Reported at once:",
    "Ein weiteres Gerät erhält deine Benachrichtigungen (immer)": "Another device receives your notifications (always)",
    "Ein Gerät, das erst bei der auffälligen Anmeldung hinzukam, bekommt diese Meldungen nicht.":
        "A device that was only added during the unusual sign-in does not get these notifications.",
    "Testmeldung unterwegs – sie sollte in wenigen Sekunden ankommen.": "Test notification on its way – it should arrive within a few seconds.",
    "Dieses Gerät erhält jetzt Benachrichtigungen.": "This device now receives notifications.",
    "Gerät entfernt": "Device removed",
    # what a notification says
    "Neue Mail": "New mail", "{n} neue Mails": "{n} new messages", "(kein Betreff)": "(no subject)",
    "Absender nicht bestätigt": "Sender not confirmed", "Vorsicht, verdächtig": "Careful, suspicious",
    "Auffällige Anmeldung an deinem Konto": "Unusual sign-in to your account",
    "Warst du das? Öffne die App und antworte.": "Was it you? Open the app and answer.",
    "Anmeldung von ungewohntem Ort": "Sign-in from an unusual place",
    "Jemand hat dein Passwort richtig eingegeben": "Somebody entered your password correctly",
    "Der zweite Faktor war falsch – die Anmeldung wurde abgelehnt.": "The second factor was wrong – the sign-in was refused.",
    "Die App hat die Anmeldung abgelehnt.": "The app refused the sign-in.",
    "Dein Passwort wurde geändert": "Your password was changed",
    "Ein Passkey oder zweiter Faktor wurde hinzugefügt": "A passkey or second factor was added",
    "Ein Passkey oder zweiter Faktor wurde entfernt": "A passkey or second factor was removed",
    "Ein neuer Zugriffsschlüssel wurde erstellt": "A new access key was created",
    "Warst du das nicht? Prüfe deine Sitzungen und ändere dein Passwort.": "Not you? Check your sessions and change your password.",
    "Ein neues Gerät erhält jetzt deine Benachrichtigungen": "A new device now receives your notifications",
    "Warst du das nicht? Entferne es in den Einstellungen und ändere dein Passwort.":
        "Not you? Remove it in the settings and change your password.",
    "Testmeldung": "Test notification", "Die Benachrichtigung funktioniert.": "The notification works.",
    "unbekannter Ort": "unknown place",
    # admin: what users are told, their webhooks
    "Benutzer benachrichtigen": "Notify users",
    "Die Meldung geht an den Benutzer, um dessen Konto es geht – auf seine Geräte und, falls eingetragen, an seinen Home-Assistant-Webhook (Einstellungen → Benutzer). Benutzer können diese Meldungen nicht abschalten. Sie nennen Land und Geräteart, nie eine IP-Adresse, und gehen nie an ein Gerät, das erst in der auffälligen Anmeldung hinzukam. Fehlversuche mit falschem Passwort werden nicht gemeldet.":
        "The notification goes to the user whose account it is about – to their devices and, if entered, to their Home Assistant webhook (Settings → Users). Users cannot switch these notifications off. They name country and kind of device, never an IP address, and never go to a device that was only added during the unusual sign-in. Failed attempts with a wrong password are not reported.",
    "Sofort melden bei": "Notify at once about",
    "Anmeldung abgelehnt, obwohl das Passwort stimmte": "Sign-in refused although the password was right",
    "Passwort geändert": "Password changed",
    "Passkey oder zweiter Faktor hinzugefügt oder entfernt": "Passkey or second factor added or removed",
    "Neuer Zugriffsschlüssel (MCP)": "New access key (MCP)",
    "Weitere Benachrichtigungsdienste": "Further notification services",
    "Die App sendet Meldungen für Browser nur an die Dienste der Browserhersteller ({builtin}). Nutzt ein Browser bei euch einen anderen Dienst, trage dessen Hostnamen hier ein – einen je Zeile.":
        "The app sends notifications for browsers only to the services of the browser makers ({builtin}). If a browser of yours uses another service, enter its host name here – one per line.",
    "nichts eingerichtet": "nothing set up",
    "{n} Gerät(e)": "{n} device(s)",
    "Webhook-Adresse für {name}": "Webhook address for {name}",
    "Adresse eines Webhook-Auslösers in Home Assistant, eigens für diese Person. Dorthin gehen ihre Meldungen zu neuer Mail (nach ihrer eigenen Auswahl) und zur Sicherheit ihres Kontos. Der Text ist in Home Assistant lesbar.":
        "Address of a webhook trigger in Home Assistant, just for this person. Their notifications about new mail (by their own choice) and about the security of their account go there. Home Assistant can read the text.",
    # errors
    "Dieser Browser nutzt einen Benachrichtigungsdienst, den die App nicht kennt. Ein Admin kann ihn unter Sicherheit ergänzen.":
        "This browser uses a notification service the app does not know. An admin can add it under Security.",
    "Der Browser hat unvollständige Schlüssel geschickt. Schalte die Benachrichtigungen auf diesem Gerät aus und wieder ein.":
        "The browser sent incomplete keys. Switch notifications off and on again on this device.",
    "Zu viele Geräte – entferne zuerst eines, das du nicht mehr nutzt.": "Too many devices – first remove one you no longer use.",
    "Es ist noch kein Weg für Benachrichtigungen eingerichtet.": "No channel for notifications is set up yet.",
    "Bitte nur Hostnamen eintragen, zum Beispiel push.example.org.": "Please enter host names only, for example push.example.org.",
    "Bitte eine Webhook-Adresse eintragen.": "Please enter a webhook address.",
})

# ------------------------------------------------------------- address book: telephone, postal address and more
EN.update({
    "Adresszusatz": "Address supplement", "Anrufen": "Call", "Anschrift": "Postal address",
    "Anschrift hinzufügen": "Add postal address", "Anschrift kopieren": "Copy postal address", "Anzeigen als": "Show as",
    "Bitte als Datum angeben, zum Beispiel 17.05.1980 oder 17.05.": "Please enter a date, for example 1980-05-17 or 05-17",
    "Bitte einen Namen, eine E-Mail-Adresse, eine Domain oder eine Telefonnummer angeben":
        "Please enter a name, an e-mail address, a domain or a telephone number",
    "Bitte mindestens Straße oder Ort angeben": "Please enter at least a street or a town",
    "Bundesland / Region": "State / region",
    "Das ist keine gültige Telefonnummer": "This is not a valid telephone number",
    "Das ist keine gültige Webadresse": "This is not a valid web address",
    "Diese Nummer steht schon hier": "This number is already here",
    "Diese Webadresse steht schon hier": "This web address is already here",
    "E-Mail-Adressen": "Email addresses",
    "Eines davon genügt: Name, E-Mail-Adresse, Domain oder Telefonnummer. Alles Weitere trägst du danach beim Kontakt ein.":
        "One of them is enough: name, e-mail address, domain or telephone number. You enter everything else at the contact afterwards.",
    "Firma": "Organisation", "Geburtstag": "Birthday",
    "Kontakte liegen nur in der App. Für jede E-Mail-Adresse merkt sich die App, wie ihre Mails normalerweise bestätigt sind – eine Mail, die sich als Kontakt ausgibt, aber anders bestätigt ist, wird rot markiert.":
        "Contacts are stored in the app only. For every e-mail address the app remembers how its mail is normally authenticated – a message that claims to be a contact but is authenticated differently is marked red.",
    "Mehr als 10 Anschriften sind an einem Kontakt nicht möglich": "A contact cannot have more than 10 postal addresses",
    "Mehr als 10 Webadressen sind an einem Kontakt nicht möglich": "A contact cannot have more than 10 web addresses",
    "Mehr als 30 Nummern sind an einem Kontakt nicht möglich": "A contact cannot have more than 30 numbers",
    "Nachname": "Family name", "Nachname, Vorname": "Family name, given name",
    "Name, Adresse, Nummer oder Ort suchen": "Search name, address, number or town",
    "Namenszusatz": "Name suffix", "Nummer hinzufügen": "Add number", "Ort": "Town", "PLZ": "Postal code",
    "PLZ und Ort": "Postal code and town", "Position": "Job title", "Spitzname": "Nickname", "Straße": "Street",
    "Straße und Hausnummer": "Street and number", "TT.MM.JJJJ": "YYYY-MM-DD", "Telefon": "Telephone",
    "Telefonnummer": "Telephone number", "Titel": "Title", "Vorname": "Given name",
    "Vorname Nachname": "Given name family name", "Webseite": "Web page", "Weitere Angaben": "More details",
    "Zusatz und Region": "Supplement and region", "mobil, privat …": "mobile, home …",
    "weitere Telefonnummer": "another telephone number", "Sortieren nach": "Sort by",
    "mobil": "mobile", "privat": "home", "Arbeit": "work", "Fax": "fax",
    # errors with an address or a domain after the colon (contactsweb._tr)
    "Domain gehört schon zu einem anderen Kontakt": "The domain already belongs to another contact",
    "Adresse gehört schon zu einem anderen Kontakt": "The address already belongs to another contact",
    "Die Mail hat keine gültige Absenderadresse": "The message has no valid sender address",
    "Das ist keine gültige Domain": "This is not a valid domain",
    "Noch nichts gelernt": "Nothing learned yet", "unbekannte Erwartung": "unknown expectation",
    "Das ist keine gültige E-Mail-Adresse oder Domain": "This is not a valid e-mail address or domain",
})

# ------------------------------------------------------------- address book: import, export, duplicates
EN.update({
    "Aus den ausgewählten Kontakten wird einer. Adressen, Nummern, Anschriften, Notizen und Tags bleiben erhalten. Vorname, Nachname, Firma, Geburtstag und Foto übernimmt der Kontakt, der bleibt, wo sie ihm fehlen. Du kannst es danach rückgängig machen.":
        "The selected contacts become one. Addresses, numbers, postal addresses, notes and tags are kept. The contact that stays takes given name, family name, organisation, birthday and photo where it lacks them. You can undo it afterwards.",
    "Bei diesen Kontakten ist nur ein Name eingetragen. Die App schlägt vor, wie er sich in Vorname und Nachname teilt. Wähle aus, wo das stimmt; dann lassen sich die Kontakte nach Nachname sortieren. Der angezeigte Name bleibt, wie er ist.":
        "These contacts have only a name entered. The app suggests how it splits into given name and family name. Select where that is right; the contacts can then be sorted by family name. The name shown stays as it is.",
    "Datei importieren (.vcf oder .csv)": "Import a file (.vcf or .csv)", "Datei:": "File:",
    "Der Import ist zurückgenommen.": "The import has been taken back.",
    "Diese Kontakte haben denselben Namen oder eine gemeinsame Telefonnummer. Ob es dieselbe Person ist, entscheidest du: Die App fasst nichts von selbst zusammen.":
        "These contacts have the same name or a telephone number in common. Whether it is the same person is for you to decide: the app merges nothing by itself.",
    "Diese Spalten der Datei übernimmt die App nicht:": "The app does not take these columns of the file:",
    "Dieselbe Person?": "The same person?",
    "Diesen Import rückgängig machen? Die dabei angelegten Kontakte werden entfernt, Ergänzungen zurückgenommen.":
        "Undo this import? The contacts it created are removed, what it added is taken back.",
    "Foto": "Photo", "Für ausgewählte übernehmen": "Apply to the selected ones",
    "Für vCard- und CSV-Dateien, wie Adressbuch-Programme und Telefone sie exportieren. Vor dem Speichern zeigt die App, was der Import tun würde.":
        "For vCard and CSV files as address book programs and phones export them. Before anything is saved the app shows what the import would do.",
    "Gruppe, kein Kontakt": "a group, not a contact", "Import prüfen": "Check the import", "Import rückgängig": "Undo import",
    "In der Datei steht nichts, was die App übernehmen kann.": "The file holds nothing the app can take.",
    "Kategorien der Datei": "Categories of the file", "Keine möglichen Dubletten gefunden.": "No possible duplicates found.",
    "Kontakte mit diesem Tag als vCard exportieren": "Export the contacts with this tag as vCard",
    "Letzte Importe": "Recent imports", "Mögliche Dubletten": "Possible duplicates", "Mögliche Dubletten …": "Possible duplicates …",
    "Neue Kontakte": "New contacts", "Nichts vorzuschlagen.": "Nothing to suggest.",
    "Noch ist nichts gespeichert. Der Import ergänzt nur: Er füllt leere Felder und fügt Nummern, Adressen und Anschriften hinzu, die noch fehlen. Vorhandene Angaben überschreibt er nie.":
        "Nothing is saved yet. The import only adds: it fills empty fields and adds numbers, addresses and postal addresses that are missing. It never overwrites what is there.",
    "Prüfen …": "Check …", "Schon vollständig vorhanden": "Already there completely",
    "Steht schon bei einem anderen Kontakt und bleibt dort:": "Already belongs to another contact and stays there:",
    "Tag für alle": "Tag for all", "Tags am Kontakt bekommen auch seine bestätigten Mails.": "Tags of a contact are also given to its confirmed messages.",
    "Vor- und Nachnamen": "Given and family names", "Vor- und Nachnamen übernehmen": "Take over given and family names",
    "Vor- und Nachnamen übernehmen …": "Take over given and family names …", "Werden ergänzt": "Get additions",
    "als Tags übernehmen": "take over as tags", "derselbe Kontakt": "the same contact",
    "gleiche E-Mail-Adresse": "same e-mail address", "gleiche Nummer": "same number", "gleicher Name": "same name",
    "gleicher Name und gleiche Nummer": "same name and same number", "kein Tag": "no tag",
    "ohne Name, Adresse und Nummer": "without name, address and number", "schon vollständig vorhanden": "already there completely",
    "zurückgenommen": "taken back", "Übersprungen": "Skipped",
    "übersprungen": "skipped",
    # with placeholders (not found by the test of the templates)
    "Import abgeschlossen. Neu: {new}, ergänzt: {added}.": "Import finished. New: {new}, with additions: {added}.",
    "werden ergänzt": "get additions", "mit Foto": "with a photo",
    "Übernommen: {n}": "Applied: {n}", "neu: {n}": "new: {n}", "ergänzt: {n}": "additions: {n}",
    "E-Mail-Adressen, die schon bei einem anderen Kontakt stehen und dort bleiben: {n}":
        "Email addresses that already belong to another contact and stay there: {n}",
    "und {n} weitere": "and {n} more", "Kontakte ohne eingetragenen Nachnamen: {n}": "Contacts without a family name entered: {n}",
    "Seitdem geänderte Kontakte bleiben: {n}": "Contacts changed since then stay: {n}",
    "Zu viele E-Mail-Adressen (höchstens 100 je Kontakt, 10 000 je Import). Nicht übernommen: {n}":
        "Too many e-mail addresses (at most 100 per contact, 10,000 per import). Not taken: {n}",
    "Die Datei enthält mehr als 1 000 Fotos. Die App übernimmt die ersten 1 000.": "The file holds more than 1,000 photos. The app takes the first 1,000.",
    # labels the readers give to numbers and addresses
    "Fax privat": "home fax", "Zentrale": "main", "Auto": "car", "weitere": "other", "Pager": "pager",
    # errors
    "Datei zu groß (höchstens 25 MB)": "File too large (at most 25 MB)",
    "In der Datei stehen keine Kontakte": "The file holds no contacts",
    "Die Datei liegt nicht mehr vor. Bitte noch einmal auswählen.": "The file is no longer there. Please choose it again.",
    "Dieser Import lässt sich nicht mehr rückgängig machen": "This import can no longer be undone",
    "Die CSV-Datei lässt sich nicht lesen": "The CSV file cannot be read",
    "Keine CSV-Datei mit Kontakten": "Not a CSV file with contacts",
    "Die Datei ist weder eine vCard- noch eine CSV-Datei mit Kontakten": "The file is neither a vCard nor a CSV file with contacts",
    "Das Bild ist zu groß (höchstens 5 MB)": "The picture is too large (at most 5 MB)",
    "Das Bild hat zu viele Bildpunkte": "The picture has too many pixels",
    "Das ist kein Bild, das die App lesen kann (JPEG, PNG, WebP oder GIF)": "This is not a picture the app can read (JPEG, PNG, WebP or GIF)",
})

# ------------------------------------------------------------- address book: trash, several contacts at once
EN.update({
    "Alle": "All", "Als vCard exportieren": "Export as vCard", "Ansehen": "Show", "Auswählen": "Select",
    "Der Papierkorb ist leer.": "The trash is empty.",
    "Die ausgewählten Kontakte endgültig löschen? Das lässt sich nicht rückgängig machen.":
        "Delete the selected contacts for good? This cannot be undone.",
    "Die ausgewählten Kontakte löschen? Sie liegen danach 30 Tage unter „Zuletzt gelöscht“. Die Mails bleiben erhalten.":
        "Delete the selected contacts? They then stay under “Recently deleted” for 30 days. The messages are kept.",
    "Endgültig gelöscht: {n}": "Deleted for good: {n}", "Endgültig löschen": "Delete for good",
    "Er liegt danach 30 Tage unter „Zuletzt gelöscht“. Die Mails bleiben erhalten.":
        "It then stays under “Recently deleted” for 30 days. The messages are kept.",
    "Gehört inzwischen zu einem anderen Kontakt und blieb dort:": "Belongs to another contact by now and stayed there:",
    "Gelöscht: {n}. Die Kontakte liegen 30 Tage unter „Zuletzt gelöscht“.":
        "Deleted: {n}. The contacts stay under “Recently deleted” for 30 days.",
    "Gelöschte Kontakte liegen hier {n} Tage und kommen mit allem zurück, was sie hatten. Danach entfernt die App sie endgültig.":
        "Deleted contacts stay here for {n} days and come back with everything they had. After that the app removes them for good.",
    "Kontakt löschen? Er liegt danach 30 Tage unter „Zuletzt gelöscht“. Die Mails bleiben erhalten.":
        "Delete contact? It then stays under “Recently deleted” for 30 days. The messages are kept.",
    "Papierkorb leeren": "Empty trash",
    "Papierkorb leeren? Alle Kontakte darin werden endgültig gelöscht. Das lässt sich nicht rückgängig machen.":
        "Empty the trash? All contacts in it are deleted for good. This cannot be undone.",
    "Taggen": "Tag", "Wiederhergestellt: {n}": "Restored: {n}", "Zuletzt gelöscht": "Recently deleted",
    "gelöscht am": "deleted on", "Tage übrig: {n}": "days left: {n}",
    "von einem anderen Benutzer gelöscht": "deleted by another user", "über ein Gerät gelöscht": "deleted through a device",
    "Bitte zuerst Kontakte auswählen": "Please select contacts first",
    "Bitte höchstens 5 000 Kontakte auf einmal auswählen": "Please select at most 5,000 contacts at once",
})

# ------------------------------------------------------------- devices (address book for phones and tablets)
EN.update({
    "Geräte": "Devices", "Abgleich mit Geräten": "Sync with devices",
    "Adressbuch für Geräte bereitstellen": "Offer the address book to devices",
    "Adresse, falls das Gerät danach fragt": "Address, if the device asks for it",
    "Am Gerät eintragen": "Entering it on the device", "Art des Kontos": "Kind of account",
    "Ausgeschaltet gibt es die Adressen für Geräte nicht: Die App antwortet dort wie auf jede Adresse, die sie nicht kennt. Das gilt für alle Benutzer.":
        "Off, the addresses for devices do not exist: the app answers there as for any address it does not know. This applies to all users.",
    "Bitte einen Namen für das Gerät angeben": "Please enter a name for the device",
    "Deine Geräte": "Your devices",
    "Der Abgleich mit Geräten braucht Benutzerkonten mit Anmeldung.": "Syncing with devices needs user accounts with sign-in.",
    "Der Abgleich mit Geräten ist ausgeschaltet.": "Syncing with devices is switched off.",
    "Der Abgleich mit Geräten ist ausgeschaltet. Ein Admin kann ihn hier einschalten.":
        "Syncing with devices is switched off. An admin can switch it on here.",
    "Der Abgleich mit Geräten ruht, solange kein Postfach eingerichtet ist.":
        "Syncing with devices is paused as long as no mailbox is set up.",
    "Gerät entfernen? Es verliert sofort den Zugriff auf das Adressbuch. Kontakte, die schon auf dem Gerät sind, bleiben dort.":
        "Remove device? It loses access to the address book at once. Contacts that are already on the device stay there.",
    "Gerät hinzufügen": "Add device",
    "Geräte erreichen das Adressbuch nur über HTTPS. Diese Seite ist gerade ohne HTTPS geöffnet.":
        "Devices reach the address book only over HTTPS. This page is open without HTTPS right now.",
    "Geräte verbinden": "Connecting devices",
    "Jedes Gerät bekommt ein eigenes Passwort. Es öffnet nur das Adressbuch für Geräte, nicht die App. Entfernst du ein Gerät, verliert nur dieses den Zugriff.":
        "Every device gets its own password. It opens only the address book for devices, not the app. If you remove a device, only that one loses access.",
    "Passwort erzeugen": "Create password",
    "Passwort für „{name}“ – nur jetzt sichtbar:": "Password for “{name}” – visible only now:",
    "Schritt für Schritt für Telefone und Tablets:": "Step by step for phones and tablets:",
    "Telefone und Tablets können das Adressbuch direkt mit der App abgleichen: Kontakte, die du am Gerät anlegst oder änderst, stehen in der App und auf deinen anderen Geräten. Welche Kontakte der App auf die Geräte kommen, bestimmst du. Niemand sonst ist beteiligt.":
        "Phones and tablets can keep the address book in step with the app directly: contacts you add or change on a device are in the app and on your other devices. Which contacts of the app go to the devices is up to you. Nobody else is involved.",
    "Trage es am Gerät ein. Die App speichert es nicht lesbar; geht es verloren, entfernst du das Gerät hier und legst es neu an.":
        "Enter it on the device. The app does not store it readably; if it gets lost, you remove the device here and add it again.",
    "das Gerätepasswort von oben": "the device password from above",
    "zum Beispiel: Telefon von Anna": "for example: Anna's phone",
})

# ------------------------------------------------------------- address book: sharing contacts between users
EN.update({
    "Ablehnen": "Decline", "Anfrage zurücknehmen": "Take the request back", "Anfragen: {n}": "Requests: {n}",
    "Annehmen": "Accept", "Ausgeblendete wieder zeigen": "Show hidden ones again",
    "Dazu liegt keine Anfrage vor": "There is no request for this",
    "Dein ganzes Adressbuch ist mit {name} geteilt ({how}). Eine Angabe hier gilt für diesen Kontakt stattdessen.":
        "Your whole address book is shared with {name} ({how}). A choice here applies to this contact instead.",
    "Deine Anfrage ist noch nicht angenommen.": "Your request has not been accepted yet.",
    "Diese Anfrage kannst du nicht noch einmal stellen": "You cannot make this request again",
    "Diesen Kontakt teilt jemand mit dir nur zum Lesen. Ändern kann ihn, wem er gehört.":
        "Somebody shares this contact with you for reading only. Whoever it belongs to can change it.",
    "Diesen Kontakt teilt jemand mit dir – weitergeben kann ihn nur, wem er gehört":
        "Somebody shares this contact with you – only whoever it belongs to can pass it on",
    "Doch annehmen": "Accept after all",
    "Du hast abgelehnt. {name} kann nicht erneut anfragen; du kannst es dir anders überlegen.":
        "You declined. {name} cannot ask again; you can change your mind.",
    "Du hast das Teilen beendet.": "You ended the sharing.",
    "Einzelne Kontakte gibst du auf der Seite des Kontakts frei. Von dir einzeln freigegeben: {n}. Von {name} bei dir: {m}.":
        "You share single contacts on the page of the contact. Shared singly by you: {n}. From {name} with you: {m}.",
    "Freigabe": "Sharing",
    "Geteilt werden Name mit Titel, Zusatz und Spitzname, Firma und Position, Geburtstag, E-Mail-Adressen, Nummern, Anschriften, Webseiten und Foto. Deine Notiz bleibt bei dir.":
        "Shared are the name with title, suffix and nickname, organisation and job title, birthday, e-mail addresses, numbers, postal addresses, web pages and photo. Your note stays with you.",
    "In dieser Installation gibt es keine weiteren Benutzer.": "There are no other users in this installation.",
    "Jemand möchte Kontakte mit dir teilen.": "Somebody would like to share contacts with you.",
    "Kontakt ausblenden": "Hide contact",
    "Kontakt ausblenden? Er verschwindet aus deinem Adressbuch und bleibt bei dem, der ihn teilt.":
        "Hide contact? It disappears from your address book and stays with whoever shares it.",
    "Kontakt für alle löschen": "Delete contact for everybody",
    "Kontakt für alle löschen? Er verschwindet aus deinem Adressbuch und liegt danach 30 Tage im Papierkorb dessen, der ihn teilt.":
        "Delete contact for everybody? It disappears from your address book and then stays in the trash of whoever shares it for 30 days.",
    "Kontakte teilen": "Sharing contacts", "Kontakte teilen …": "Sharing contacts …",
    "Kontakte, die jemand mit dir teilt, lassen sich nicht zusammenfassen": "Contacts somebody shares with you cannot be merged",
    "Kontakte, die mit mir geteilt sind, als eigene behalten": "Keep contacts shared with me as my own",
    "Mein ganzes Adressbuch": "My whole address book",
    "Mit anderen Benutzern dieser Installation kannst du Kontakte teilen – einzelne oder dein ganzes Adressbuch, zum Lesen oder zum Bearbeiten. Zuerst fragst du einmal an; nimmt der andere an, könnt ihr beide einander freigeben.":
        "You can share contacts with other users of this installation – single ones or your whole address book, for reading or for editing. First you ask once; if the other one accepts, both of you can share with each other.",
    "Mit diesem Benutzer teilst du nichts": "You share nothing with this user",
    "Mit diesem Benutzer teilst du noch nichts – frag zuerst an": "You do not share with this user yet – ask first",
    "Mitgeben": "Pass along", "Teilen anfragen": "Ask to share", "Teilen beenden": "End sharing",
    "Teilen mit diesem Benutzer beenden? Alle Freigaben in beide Richtungen enden. Was du freigegeben hast, verschwindet aus dem anderen Adressbuch.":
        "End sharing with this user? All shares in both directions end. What you shared disappears from the other address book.",
    "Wartet auf Antwort.": "Waiting for an answer.", "Wieder verbinden": "Connect again",
    "angefragt": "asked", "bearbeitbar": "editable", "beendet": "ended", "erwartete Bestätigung": "expected authentication",
    "fragt an": "asks", "mitgeben": "pass along", "nicht teilen": "do not share", "nicht verbunden": "not connected",
    "noch nicht angenommen": "not accepted yet", "nur über das ganze Adressbuch": "only through the whole address book",
    "verbunden": "connected", "von dir abgelehnt": "declined by you", "von dir beendet": "ended by you",
    "zum Bearbeiten": "for editing", "zum Lesen": "for reading",
    "{name} hat das Teilen beendet.": "{name} ended the sharing.",
    "{name} möchte Kontakte mit dir teilen. Nimmst du an, könnt ihr beide einander Kontakte freigeben; was freigegeben wird, steht sofort im Adressbuch des anderen.":
        "{name} would like to share contacts with you. If you accept, both of you can share contacts with each other; what is shared is in the other one's address book at once.",
    "{name} teilt diesen Kontakt mit dir zum Bearbeiten. Was du änderst, ändert sich auch bei {name}; deine Notiz und deine Tags gehören dir.":
        "{name} shares this contact with you for editing. What you change also changes for {name}; your note and your tags are yours.",
    "{name} teilt diesen Kontakt mit dir zum Lesen. Ändern kann ihn nur {name}; deine Notiz und deine Tags gehören dir.":
        "{name} shares this contact with you for reading. Only {name} can change it; your note and your tags are yours.",
})

# ------------------------------------------------------------- address book: birthdays and photos
EN.update({
    "{name} wird {age}": "{name} turns {age}", "{name} hat Geburtstag": "It is {name}'s birthday",
    "Geburtstage": "Birthdays", "Geburtstag": "Birthday", "Geburtstag heute": "Birthday today",
    "Geburtstag morgen": "Birthday tomorrow", "Geburtstag in {n} Tagen": "Birthday in {n} days",
    "heute": "today", "morgen": "tomorrow", "in {n} Tagen": "in {n} days",
})
EN.update({
    "Abo entfernen? Die Adresse gilt sofort nicht mehr. Was das Kalenderprogramm schon geladen hat, bleibt dort, bis es das Abo selbst entfernt.":
        "Remove subscription? The address stops working at once. What the calendar program has loaded already stays there until it removes the subscription itself.",
    "Abo hinzufügen": "Add subscription", "Adresse erzeugen": "Create address",
    "Adresse für „{name}“ – nur jetzt sichtbar:": "Address for “{name}” – visible only now:",
    "Anna Berg (43)": "Anna Berg (43)", "Anna Berg wird 43": "Anna Berg turns 43",
    "Benachrichtigung": "Notification", "Benachrichtigungen einrichten": "Set up notifications",
    "Dafür braucht es ein Gerät oder einen Dienst für Benachrichtigungen.": "This needs a device or a service for notifications.",
    "Der Absender nennt sich wie dein Kontakt {name}, schreibt aber von {sender} – einer Adresse, die nicht zu diesem Kontakt gehört.":
        "The sender uses the name of your contact {name} but writes from {sender} – an address that does not belong to this contact.",
    "Die nächsten Geburtstage deiner Kontakte. Den Geburtstag trägst du auf der Seite des Kontakts ein; das Jahr ist freiwillig.":
        "The next birthdays of your contacts. You enter the birthday on the page of the contact; the year is optional.",
    "Erinnern": "Remind", "Erinnern und im Kalender zeigen": "Remind and show in the calendar",
    "Foto entfernen": "Remove photo",
    "Foto entfernen? Der Kontakt zeigt danach wieder seine Anfangsbuchstaben.": "Remove photo? The contact then shows its initials again.",
    "Foto hinzufügen …": "Add photo …", "Foto ändern …": "Change photo …",
    "Geburtstage …": "Birthdays …", "Geburtstagskalender": "Birthday calendar",
    "Geburtstagskalender abonnieren …": "Subscribe to the birthday calendar …",
    "Geprüft ist die Adresse, nicht der Name: Einen Namen kann jeder Absender frei eintragen. Gehört die Adresse zu {name}, füge sie im Adressbuch dem Kontakt hinzu. Bist du unsicher, frag auf einem anderen Weg nach.":
        "What is checked is the address, not the name: any sender can enter any name. If the address belongs to {name}, add it to the contact in the address book. If you are unsure, ask in another way.",
    "Hinweis in der App": "Hint in the app", "Kalender-Abos für deine Geräte: {n}.": "Calendar subscriptions for your devices: {n}.",
    "Kalenderprogramme können die Geburtstage deiner Kontakte abonnieren. Jedes Abo bekommt eine eigene Adresse mit einem geheimen Schlüssel. Wer die Adresse kennt, kann Namen und Geburtstage lesen – sonst nichts.":
        "Calendar programs can subscribe to the birthdays of your contacts. Each subscription gets an address of its own with a secret key. Whoever knows the address can read names and birthdays – nothing else.",
    "Nicht vor": "Not before", "Noch hat kein Kontakt einen Geburtstag.": "No contact has a birthday yet.",
    "Titel im Kalender": "Title in the calendar",
    "Trage sie im Kalenderprogramm als abonnierten Kalender ein. Die App speichert sie nicht lesbar; geht sie verloren, entfernst du das Abo hier und legst es neu an.":
        "Enter it in the calendar program as a subscribed calendar. The app does not store it readably; if it is lost, remove the subscription here and create a new one.",
    "Uhrzeit des Servers. Ruhezeiten und was eine Benachrichtigung nennen darf, gelten wie unter Einstellungen → Benachrichtigungen.":
        "The server's time. Quiet hours and what a notification may say apply as under Settings → Notifications.",
    "Wann": "When", "Wer": "Who", "Was im Kalender steht und wie die Einträge heißen:": "What is in the calendar and what the entries are called:",
    "Wem eine Domain gehört, bestimmt ihr Ende: {domain} gehört dem Inhaber von {org}. Was davor steht, kann dieser frei wählen – auch den Namen einer anderen Domain.":
        "Who a domain belongs to is decided by its end: {domain} belongs to the owner of {org}. What comes before it is theirs to choose – also the name of another domain.",
    "Zuletzt abgerufen": "Last fetched", "ab einem Tag vorher": "from one day before", "ab {n} Tagen vorher": "from {n} days before",
    "am Tag selbst": "on the day itself", "einen Tag vorher": "one day before", "nur am Tag selbst": "only on the day itself",
    "wird {age}": "turns {age}", "zum Beispiel: Kalender am Telefon": "for example: calendar on the phone",
    "{n} Tage vorher": "{n} days before",
})
EN.update({
    "Den Kontakt {name} teilt {owner} mit dir.": "{owner} shares the contact {name} with you.",
    "Auch was die App von dieser Adresse erwartet, kann von {owner} stammen. Im Adressbuch blendest du den Kontakt aus oder beendest das Teilen.":
        "What the app expects of this address may come from {owner} as well. In the address book you can hide the contact or end the sharing.",
    "Kontakte, die jemand zum Bearbeiten mit dir teilt, löschst du einzeln auf ihrer Seite – sie sind noch da.":
        "Contacts somebody shares with you for editing are deleted one at a time on their page – they are still there.",
})
EN.update({
    "Die Domain des Absenders trägt {known} im Namen, gehört aber zu {org}.":
        "The sender's domain carries {known} in its name but belongs to {org}.",
    "Das Bild kann die App nicht lesen, oder es ist zu groß. Möglich sind JPEG, PNG, WebP und GIF bis 5 MB.":
        "The app cannot read the picture, or it is too large. JPEG, PNG, WebP and GIF up to 5 MB are possible.",
    "an den Geburtstag erinnern und ihn im Kalender zeigen": "remind of the birthday and show it in the calendar",
    "Foto für alle entfernen? Es verschwindet auch bei dem, der den Kontakt teilt.":
        "Remove photo for everybody? It also disappears for whoever shares the contact.",
    "Bitte einen Namen für das Abo angeben": "Please give the subscription a name",
    "Zu viele Abos – entferne zuerst eines, das du nicht mehr nutzt.": "Too many subscriptions – first remove one you no longer use.",
})
EN.update({
    "Teilen mit": "Share with", "mit {name}": "with {name}", "nicht mehr teilen": "no longer share", "Teilen": "Share",
    "Freigabe geändert für {n} Kontakte.": "Sharing changed for {n} contacts.",
    "Freigabe geändert für einen Kontakt.": "Sharing changed for one contact.",
    "Nicht dabei: {n}, die jemand mit dir teilt – weitergeben kann sie nur, wem sie gehören.":
        "Not included: {n} that somebody shares with you – only whoever they belong to can pass them on.",
    "Kontakte teilen: angenommen": "Sharing contacts: accepted",
    "{name} teilt jetzt Kontakte mit dir.": "{name} now shares contacts with you.",
    "Deine Anfrage wurde angenommen.": "Your request was accepted.",
    "Anfrage: Kontakte teilen": "Request: sharing contacts",
    "{name} möchte Kontakte mit dir teilen.": "{name} would like to share contacts with you.",
})

# files users hand each other ("Shuttle")
EN.update({
    "Shuttle": "Shuttle",
    "Shuttle anbieten": "Offer Shuttle",
    "Mit Shuttle geben Benutzer dieser Installation einander Dateien, ohne dass sie als Anhang einer Mail reisen. Die Dateien liegen verschlüsselt und ohne ihre Namen in einem eigenen Speicher und werden gelöscht, wenn ihre Frist abgelaufen ist.":
        "With Shuttle the users of this installation hand each other files that do not travel as mail attachments. The files are stored encrypted and without their names in a store of their own and are deleted when they expire.",
    "Ausgeschaltet gibt es Shuttle für niemanden. Dateien, die schon dort liegen, bleiben bis zum Ablauf ihrer Frist gespeichert, sind aber nicht abrufbar.":
        "Switched off, there is no Shuttle for anybody. Files that are already there stay stored until they expire, but cannot be downloaded.",
    "Angaben in Gigabyte. Gezählt wird jede Datei, die ein Benutzer hochgeladen hat, bis sie abgelaufen oder gelöscht ist – auch vor dem Senden.":
        "In gigabytes. Every file a user has uploaded counts until it is over its time or deleted – also before it is sent.",
    "Größte Datei": "Largest file",
    "Platz je Benutzer": "Space per user",
    "Platz gesamt": "Space in total",
    "Freier Platz, der bleiben muss": "Free space that has to stay",
    "Ist auf dem Speicher weniger frei, nimmt Shuttle nichts Neues an.": "With less free space in the store, Shuttle takes nothing new.",
    "Frist": "Time limit",
    "Wer sendet, wählt die Frist bis zur längsten. Danach wird die Datei gelöscht.":
        "Whoever sends chooses the time limit, up to the longest. After it the file is deleted.",
    "Übliche Frist (Tage)": "Usual time limit (days)",
    "Längste Frist (Tage)": "Longest time limit (days)",
    "Belegung": "Usage",
    "Speicherort": "Location of the store",
    "Belegt": "Used",
    "Dateien": "Files",
    "Frei auf dem Speicher": "Free in the store",
    "Je Benutzer": "Per user",
    "Eine eigene Grenze gilt statt „Platz je Benutzer“. Leer heißt: die Grenze für alle. Der Admin sieht hier Mengen, keine Dateinamen und keine Inhalte.":
        "A limit of their own applies instead of “Space per user”. Empty means: the limit for everybody. The admin sees amounts here, no file names and no content.",
    "Eigene Grenze in Gigabyte für": "Own limit in gigabytes for",
    # reasons and errors (drop.py, web/dropweb.py)
    "Shuttle ist ausgeschaltet.": "Shuttle is switched off.",
    "Shuttle braucht Benutzerkonten mit Anmeldung.": "Shuttle needs user accounts with a sign-in.",
    "Shuttle ruht, solange kein Postfach eingerichtet ist.": "Shuttle rests while no mailbox is set up.",
    "Der Speicher für Shuttle ist gerade nicht erreichbar. Vorhandene Dateien sind wieder da, sobald er angeschlossen ist.":
        "The store for Shuttle cannot be reached right now. The files in it are back as soon as it is connected.",
    "In den Speicher für Shuttle kann nicht geschrieben werden.": "The store for Shuttle cannot be written to.",
    "Nicht gefunden": "Not found",
    "Die Datei lässt sich nicht mehr entschlüsseln.": "The file can no longer be decrypted.",
    "Die Frist ist keine Zahl von Tagen.": "The term is not a number of days.",
    "Die Frist liegt außerhalb dessen, was hier erlaubt ist.": "The term is outside of what is allowed here.",
    "Empfänger nicht gefunden": "Recipient not found",
    "Bitte wähle mindestens einen Empfänger.": "Please choose at least one recipient.",
    "Du hast zu viele angefangene Sendungen. Schließe eine ab oder verwirf sie.":
        "You have too many transfers you started. Finish one or discard it.",
    "Die Größe der Datei fehlt.": "The size of the file is missing.",
    "Die Datei ist leer.": "The file is empty.",
    "Die Datei ist größer, als hier für eine Datei erlaubt ist.": "The file is larger than one file may be here.",
    "So viele Dateien passen nicht in eine Sendung.": "That many files do not fit into one transfer.",
    "Dafür reicht dein Platz in Shuttle nicht. Lösche eine ältere Sendung oder warte, bis eine abläuft.":
        "Your space in Shuttle is not enough for this. Delete an older transfer or wait until one is over its time.",
    "Shuttle ist auf dieser Installation gerade voll.": "Shuttle is full on this installation right now.",
    "Auf dem Speicher für Shuttle ist zu wenig Platz frei.": "There is too little free space in the store for Shuttle.",
    "Dieses Stück gehört nicht zur Datei.": "This piece does not belong to the file.",
    "Die Stücke müssen der Reihe nach kommen.": "The pieces have to come in order.",
    "Das Stück hat nicht die erwartete Größe.": "The piece does not have the expected size.",
    "Das Stück ist beschädigt angekommen. Bitte noch einmal senden.": "The piece arrived damaged. Please send it again.",
    "Die Datei ist noch nicht vollständig angekommen.": "The file has not arrived completely yet.",
    "Die Sendung enthält noch keine Datei.": "The transfer does not contain a file yet.",
    "Noch sind nicht alle Dateien vollständig hochgeladen.": "Not all files are uploaded completely yet.",
    "Eine eigene Sendung löschst du für alle, nicht nur für dich.": "A transfer of your own you delete for everybody, not only for yourself.",
    "Länger als jetzt geht es nicht: Die längste Frist ist erreicht.": "It cannot be longer than now: the longest time limit is reached.",
    "Bitte eine Zahl eingeben.": "Please enter a number.",
    "Diese Werte passen nicht zusammen.": "These values do not fit together.",
    "Die übliche Frist darf nicht länger sein als die längste.": "The usual time limit must not be longer than the longest.",
    "Die Grenzen müssen aufsteigen: je Datei, je Benutzer, gesamt.": "The limits have to rise: per file, per user, in total.",
    "Die Grenze eines Benutzers muss zwischen 1 MB und der Grenze für alle liegen.":
        "A user's limit has to be between 1 MB and the limit for everything.",
})

# Shuttle: the page, the mail about a transfer, the card under it, the notification
EN.update({
    "Gib anderen Benutzern Dateien, ohne sie an eine Mail zu hängen. Sie liegen verschlüsselt bei der App und verschwinden, wenn ihre Frist abgelaufen ist.":
        "Hand files to other users without attaching them to a mail. They are stored encrypted by the app and disappear when they expire.",
    "Diese Sendung gibt es nicht mehr: Sie ist abgelaufen, wurde gelöscht oder war nicht für dich bestimmt.":
        "This transfer is no longer there: it has expired, it was deleted, or it was not meant for you.",
    "Schnell teilen": "Quick sharing",
    "Dateien wählen": "Choose files",
    "oder Dateien in dieses Fenster ziehen": "or drag files into this window",
    "Dateien hier ablegen": "Drop files here",
    "Verfügbar für": "Available for",
    "1 Tag": "1 day",
    "{n} Tage": "{n} days",
    "Nachricht dazu (optional)": "A message with it (optional)",
    "Die Empfänger bekommen eine Mail mit einem Link hierher.": "The recipients get a mail with a link to this place.",
    "Die Empfänger sehen die Dateien hier und bekommen, wenn eingerichtet, eine Benachrichtigung.":
        "The recipients see the files here and get a notification, if they set one up.",
    "Auf dieser Installation gibt es noch keinen anderen Benutzer, dem du etwas senden könntest.":
        "There is no other user on this installation yet whom you could send something to.",
    "Angefangen": "Started",
    "Nicht abgeschickt. Was hier liegt, wird nach {n} Stunden von selbst verworfen.":
        "Not sent. What is here is discarded by itself after {n} hours.",
    "unvollständig": "incomplete",
    "noch keine Datei": "no file yet",
    "Jetzt senden": "Send now",
    "Angefangene Sendung verwerfen?": "Discard the transfer you started?",
    "Erhalten": "Received",
    "Gerade liegt nichts für dich bereit.": "Nothing is waiting for you right now.",
    "Du hast gerade nichts gesendet, das noch verfügbar ist.": "You have sent nothing that is still available.",
    "Für mich entfernen": "Remove for me",
    "Für dich entfernen? Beim Absender und bei anderen Empfängern bleibt die Sendung.":
        "Remove for you? The transfer stays with the sender and with other recipients.",
    "Nicht mehr benachrichtigen, wenn {name} etwas sendet": "No more notifications when {name} sends something",
    "Wieder benachrichtigen, wenn {name} etwas sendet": "Notify again when {name} sends something",
    "geladen": "downloaded", "{n} von {all} geladen": "{n} of {all} downloaded",
    "Geladen": "Fetched",
    "Frist verlängern auf": "Extend the time limit to",
    "Für alle löschen": "Delete for everybody",
    "Sendung für alle löschen? Die Empfänger können die Dateien dann nicht mehr laden. Das lässt sich nicht zurücknehmen.":
        "Delete the transfer for everybody? The recipients can no longer fetch the files then. This cannot be taken back.",
    "Verfügbar bis": "Available until",
    "noch {n} Tage": "{n} more days",
    "noch {n} Stunden": "{n} more hours",
    "läuft gleich ab": "about to expire",
    "Was": "What",
    "Mit": "With",
    "mehrere Dateien": "several files",
    "Entfernt": "Removed",
    "Vom Empfänger geladen": "Fetched by the recipient",
    "Vom Absender zurückgezogen": "Taken back by the sender",
    "Abgelaufen": "Over its time",
    "In Shuttle öffnen": "Open in Shuttle",
    # settings
    "Adresse in Mails": "Address in mails",
    "Die Mail an die Empfänger enthält einen Link zur App. Er muss mit der Adresse beginnen, unter der die App auch von unterwegs erreichbar ist.":
        "The mail to the recipients contains a link to the app. It has to start with the address the app can also be reached under from elsewhere.",
    "Links beginnen mit": "Links start with",
    "der Adresse, über die der Absender die App gerade benutzt": "the address the sender is using the app under at that moment",
    "Du benutzt die App gerade unter": "You are using the app under",
    "Diese Adresse für Links verwenden": "Use this address for links",
    # the mail and the notification
    "Die Mail konnte nicht gesendet werden.": "The mail could not be sent.",
    "Shuttle: {name}": "Shuttle: {name}",
    "Shuttle: {n} Dateien": "Shuttle: {n} files",
    "{name} hat dir eine Datei über Shuttle bereitgestellt:": "{name} has put a file in Shuttle for you:",
    "{name} hat dir {n} Dateien über Shuttle bereitgestellt ({size}):": "{name} has put {n} files in Shuttle for you ({size}):",
    "Verfügbar bis: {date}": "Available until: {date}",
    "Öffnen: {url}": "Open: {url}",
    "Der Link führt zu {site} und verlangt deine Anmeldung dort. Die Dateien liegen nicht in dieser Mail.":
        "The link leads to {site} and asks you to sign in there. The files are not in this mail.",
    "Shuttle: neue Datei": "Shuttle: new file",
    "Diese Sendung gibt es nicht (mehr).": "This transfer does not exist (any more).",
    "Eine Datei an {names} gesendet.": "One file sent to {names}.",
    "{n} Dateien an {names} gesendet.": "{n} files sent to {names}.",
    "Shuttle: Dateien vom Gerät teilen": "Shuttle: sharing files from a device",
    "Ein Kurzbefehl auf dem Telefon oder Tablet kann Dateien aus dem Teilen-Menü an Shuttle geben und senden. Er meldet sich mit einem eigenen Passwort an. Dieses Passwort kann Dateien hochladen, die Namen der Benutzer und deiner Gruppen lesen und Sendungen abschicken – Sendungen lesen oder Dateien laden kann es nicht, und die App öffnet es nicht.":
        "A shortcut on a phone or tablet can hand files from the share menu to Shuttle and send them. It signs in with a password of its own. That password can upload files, read the names of the users and of your groups, and send transfers – it cannot read transfers or fetch files, and it does not open the app.",
    "Eintrag entfernen? Der Kurzbefehl mit diesem Passwort kann sofort nichts mehr an Shuttle geben. Was schon gesendet wurde, bleibt.":
        "Remove the entry? The shortcut with this password can hand nothing to Shuttle from now on. What was sent already stays.",
    "Kurzbefehl hinzufügen": "Add a shortcut",
    "zum Beispiel: Teilen am Telefon": "for example: sharing on the phone",
    "Adresse für den Kurzbefehl": "Address for the shortcut",
    "Einrichtungscode für „{name}“ – nur jetzt sichtbar:": "Set-up code for “{name}” – visible only now:",
    "Code kopieren": "Copy the code",
    "Kurzbefehl laden": "Get the shortcut",
    "Aktualisieren": "Refresh",
    "Kurzbefehl": "Shortcut",
    "Lade den Kurzbefehl auf dem Gerät und füge ihn hinzu. Er fragt dabei einmal nach diesem Code. Der Code besteht aus der Adresse und dem Passwort, getrennt durch #. Die App speichert das Passwort nicht lesbar; geht der Code verloren, entfernst du den Eintrag hier und legst ihn neu an.":
        "Get the shortcut on the device and add it. While you add it, it asks once for this code. The code is the address and the password, separated by #. The app does not store the password readably; if the code is lost, remove the entry here and make a new one.",
    "Shuttle: Dateien laufen bald ab": "Shuttle: files expire soon",
    "{n} Sendungen in Shuttle laufen bald ab.": "{n} transfers in Shuttle expire soon.",
    "Deine Sendung an {name} läuft am {date} ab und wurde noch nicht von allen geladen.":
        "Your transfer to {name} expires on {date}, and not everybody has downloaded it yet.",
    "Eine deiner Sendungen läuft bald ab und wurde noch nicht von allen geladen.":
        "One of your transfers expires soon, and not everybody has downloaded it yet.",
    "Die Dateien von {name} sind noch bis {date} verfügbar.": "The files from {name} are available until {date}.",
    "Dateien in Shuttle sind nur noch kurze Zeit verfügbar.": "Files in Shuttle are available for a short time only.",
    "Vor Ablauf erinnern": "Reminder before files expire",
    "Mich erinnern, bevor Dateien ablaufen": "Remind me before files expire",
    "Wie lange vorher": "How long before",
    "Die Erinnerung kommt als Benachrichtigung: für Dateien, die du noch nicht alle geladen hast, und für eigene Sendungen, die noch nicht jeder geladen hat. Ab diesem Zeitpunkt ist die Restzeit in der Unterhaltung hervorgehoben. Sendungen, die insgesamt nicht länger laufen als der gewählte Vorlauf, erinnern nicht.":
        "The reminder comes as a notification: for files you have not downloaded all of, and for transfers of your own that not everybody has downloaded. From that moment the time left is highlighted in the conversation. There is no reminder for transfers whose whole time limit is no longer than the time you chose.",
    "Shuttle: neue Dateien": "Shuttle: new files",
    "Für dich liegt etwas in Shuttle bereit.": "Something is waiting for you in Shuttle.",
    "{name} hat dir „{file}“ bereitgestellt.": "{name} has put “{file}” in Shuttle for you.",
    "{name} hat dir eine Datei bereitgestellt.": "{name} has put a file in Shuttle for you.",
    "{name} hat dir {n} Dateien bereitgestellt.": "{name} has put {n} files in Shuttle for you.",
})

EN.update({
    "lässt sich hier nicht ermitteln": "cannot be determined here",
    "Der Speicher liegt auf einem anderen Laufwerk des Rechners, und die App bekommt dessen freien Platz hier nicht gemeldet. „Freier Platz, der bleiben muss“ wird deshalb nicht geprüft. Es gelten „Platz gesamt“ und die Größe des Laufwerks.":
        "The store is on another drive of the computer, and the app is not told that drive's free space here. “Free space that has to stay” is therefore not checked. “Space in total” and the size of the drive apply.",
})

# Shuttle: the WebDAV store
EN.update({
    "Cloud-Speicher (WebDAV)": "Cloud store (WebDAV)",
    "Mit einem WebDAV-Speicher liegen die Dateien dort, verschlüsselt und ohne ihre Namen. Auf dem Rechner der App bleiben nur die neuesten im Zwischenspeicher, damit das Laden meist schnell geht. Der Speicher sieht nur verschlüsselte Stücke.":
        "With a WebDAV store the files are stored there, encrypted and without their names. On the app's computer only the newest ones stay in a local cache, so downloading is fast most of the time. The store sees encrypted pieces only.",
    "Dateien in einen WebDAV-Speicher legen": "Put files into a WebDAV store",
    "Beginnt mit https://": "Starts with https://",
    "Am besten ein eigenes Passwort nur für diese Anwendung, falls der Anbieter das vorsieht. Es wird verschlüsselt gespeichert und nie wieder angezeigt.":
        "Preferably a password of its own just for this application, if the provider offers that. It is stored encrypted and never shown again.",
    "gespeichert, aber nicht lesbar": "stored, but not readable",
    "Ordner im Speicher": "Folder in the store",
    "Wird angelegt, wenn es ihn nicht gibt. Die App fasst dort nur an, was sie selbst abgelegt hat.":
        "Created if it does not exist. The app only touches what it put there itself.",
    "Papierkorb-Ordner des Speichers": "The store's trash folder",
    "Manche Speicher heben Gelöschtes in einem Ordner auf, der weiter Platz belegt. Ist er hier eingetragen, löscht die App ihre eigenen Stücke auch dort. Leer: der Speicher hat keinen. „Verbindung prüfen“ findet ihn meist von selbst.":
        "Some stores keep what was deleted in a folder that still takes up space. If it is entered here, the app deletes its own pieces there, too. Empty: the store has none. “Check the connection” usually finds it by itself.",
    "Zwischenspeicher auf diesem Rechner (GB)": "Local cache on this computer (GB)",
    "So viel bleibt höchstens hier liegen. Eine Datei kann nicht größer sein als der Zwischenspeicher.":
        "At most this much stays here. A file cannot be larger than the local cache.",
    "Im Cloud-Speicher": "In the cloud store",
    "Objekte": "Objects",
    "Im Zwischenspeicher": "In the local cache",
    "wartet auf die Übertragung": "waiting to be transferred",
    "Cloud-Speicher zuletzt": "Cloud store, last time",
    "noch nicht benutzt": "not used yet",
    "in Ordnung": "all right",
    "Der WebDAV-Speicher hat alles getan, was Shuttle braucht.": "The WebDAV store did everything Shuttle needs.",
    "Gelöschtes hebt er im Ordner „{name}“ auf; der ist jetzt als Papierkorb-Ordner eingetragen.":
        "It keeps what was deleted in the folder “{name}”; that is now entered as the trash folder.",
    "Teile einer Datei liefert er nicht einzeln: Vorschau und Spulen in Videos werden langsamer sein.":
        "It does not deliver parts of a file on their own: previews and jumping within videos will be slower.",
    "Verbindung prüfen": "Check the connection",
    "Schreibt eine kleine Probe in den Ordner, liest sie und löscht sie wieder.":
        "Writes a small sample into the folder, reads it and deletes it again.",
    "Für den WebDAV-Speicher fehlen noch Adresse, Benutzername, Passwort oder Ordner.":
        "Address, user name, password or folder of the WebDAV store are still missing.",
    "Der WebDAV-Speicher antwortet nicht wie erwartet:": "The WebDAV store does not answer as expected:",
    "Der WebDAV-Speicher lehnt die Anmeldung ab.": "The WebDAV store refuses the sign-in.",
    "Der WebDAV-Speicher ist voll.": "The WebDAV store is full.",
    "Der WebDAV-Speicher gab etwas anderes zurück, als gespeichert wurde.": "The WebDAV store returned something other than what was stored.",
    "Der WebDAV-Speicher listet nicht auf, was in seinem Ordner liegt.": "The WebDAV store does not list what is in its folder.",
    "Die Adresse des WebDAV-Speichers muss mit https:// beginnen.": "The address of the WebDAV store has to start with https://.",
    "Der Ordner im WebDAV-Speicher ist so nicht möglich.": "The folder in the WebDAV store is not possible like this.",
    "Die Datei ist größer als der Zwischenspeicher von Shuttle.": "The file is larger than Shuttle's local cache.",
    "Der Zwischenspeicher von Shuttle ist gerade voll, weil noch Dateien in den Cloud-Speicher übertragen werden. Versuch es in ein paar Minuten noch einmal.":
        "Shuttle's local cache is full right now, because files are still being transferred to the cloud store. Try again in a few minutes.",
    "Die Datei liegt im Cloud-Speicher, und der ist gerade nicht erreichbar. Versuch es später noch einmal.":
        "The file is in the cloud store, which cannot be reached right now. Try again later.",
})
EN.update({"gespeichert": "stored"})
EN.update({
    "Ein Passwort ist gespeichert. Leer lassen, um es zu behalten.": "A password is stored. Leave the field empty to keep it.",
})

# address book: which contacts go to the devices
EN.update({
    "auf meinen Geräten bereitstellen": "provide on my devices",
    "Nach Geräten filtern": "Filter by devices",
    "auf Geräten": "on devices",
    "nicht auf Geräten": "not on devices",
    "Auf Geräten zeigen": "Show on devices",
    "Nicht auf Geräten zeigen": "Do not show on devices",
    "Welche Kontakte auf die Geräte kommen": "Which contacts go to the devices",
    "Neue Kontakte gleich auf meinen Geräten bereitstellen": "Provide new contacts on my devices right away",
    "Ausgeschaltet bleiben Kontakte, die du in der App anlegst, importierst oder geteilt bekommst, zunächst nur in der App. Du gibst sie beim Kontakt oder im Adressbuch über „Auswählen“ für deine Geräte frei. Ein Kontakt, den du am Gerät anlegst, ist von Anfang an auf deinen Geräten.":
        "Switched off, contacts you make in the app, import or are given by somebody stay in the app at first. You release them for your devices at the contact or in the address book through “Select”. A contact you make on a device is on your devices from the start.",
})

# Shuttle from the mail editor
EN.update({
    "Als Anhang": "As attachment",
    "Per Shuttle": "By Shuttle",
    "So reisen die Dateien": "How the files travel",
    "Verfügbar für": "Available for",
    "Beim Schreiben einer Mail": "When writing a mail",
    "Geht eine Mail nur an Benutzer dieser Installation, können ihre Dateien per Shuttle reisen statt als Anhang. Beim Schreiben lässt sich das für jede Mail umstellen.":
        "When a mail goes only to users of this installation, its files can travel by Shuttle instead of as attachments. While writing, this can be changed for each mail.",
    "Dateien immer per Shuttle senden": "Always send files by Shuttle",
    "Nur Dateien, die für eine Mail zu groß sind": "Only files that are too large for a mail",
    "Dateien als Anhang senden; Shuttle nur, wenn ich es beim Schreiben wähle":
        "Send files as attachments; Shuttle only when I choose it while writing",
    "Die Namen der Dateien in die Mail schreiben": "Write the names of the files into the mail",
    "Die Mail mit dem Link läuft über Mailserver wie jede andere. Ohne die Namen nennt sie nur Anzahl und Größe der Dateien.":
        "The mail with the link travels over mail servers like any other. Without the names it only gives the number and size of the files.",
    "Per Shuttle gehen Dateien nur, wenn alle Empfänger Benutzer dieser Installation sind. Sende die Dateien in einer eigenen Mail nur an die Benutzer hier.":
        "Files go by Shuttle only when all recipients are users of this installation. Send the files in a mail of their own, only to the users here.",
    "Die Dateien sind zusammen zu groß für eine Mail. Sende sie per Shuttle oder entferne Dateien.":
        "Together the files are too large for a mail. Send them by Shuttle or remove files.",
    "Die Dateien sind zusammen zu groß für eine Mail. Per Shuttle gehen Dateien nur, wenn alle Empfänger Benutzer dieser Installation sind. Sende die Dateien in einer eigenen Mail nur an die Benutzer hier.":
        "Together the files are too large for a mail. Files go by Shuttle only when all recipients are users of this installation. Send the files in a mail of their own, only to the users here.",
    "Diese Auswahl gibt es nicht.": "There is no such choice.",
    "Zu dieser Mail gehört eine Datei, bereitgestellt über Shuttle:": "A file belongs to this mail, provided through Shuttle:",
    "Zu dieser Mail gehören {n} Dateien ({size}), bereitgestellt über Shuttle:": "{n} files ({size}) belong to this mail, provided through Shuttle:",
    "Zu dieser Mail gehört eine Datei ({size}), bereitgestellt über Shuttle.": "A file ({size}) belongs to this mail, provided through Shuttle.",
    "Zu dieser Mail gehören {n} Dateien ({size}), bereitgestellt über Shuttle.": "{n} files ({size}) belong to this mail, provided through Shuttle.",
})

# Shuttle: looking at files
EN.update({
    "Ansehen": "View",
    "Alle als ZIP laden": "Download all as ZIP",
    "Vorschau": "Preview",
    "Bilder, Videos und PDF in der App zeigen": "Show pictures, videos and PDF files in the app",
    "Die App erkennt die Art einer Datei an ihrem Inhalt, nicht am Namen, und zeigt nur Arten, die sie kennt. Von Bildern legt sie ein kleines Vorschaubild an, verschlüsselt wie die Datei. Ausgeschaltet ist jede Datei nur ein Download, und die App liest keine Datei für ein Vorschaubild.":
        "The app tells the kind of a file by its content, not by its name, and shows only kinds it knows. Of pictures it makes a small preview picture, encrypted like the file. Switched off, every file is only a download, and the app reads no file for a preview picture.",
})
EN.update({
    "als JPG laden": "download as JPG",
    "Dieselbe Aufnahme als JPEG in voller Größe, für Geräte, die HEIC nicht lesen": "The same photo as a JPEG in full size, for devices that do not read HEIC",
    "… mit Fotos als JPG": "… with photos as JPG",
    "HEIC-Fotos liegen im Archiv als JPEG in voller Größe": "HEIC photos are in the archive as JPEG in full size",
})

# Shuttle: files it does not take, and known malware
EN.update({
    "Dateien dieser Art nimmt Shuttle nicht an (Muster {pattern}).": "Shuttle does not take files of this kind (pattern {pattern}).",
    "Programme nimmt Shuttle nicht an. Diese Datei ist ihrem Inhalt nach eines, auch wenn ihr Name etwas anderes sagt.":
        "Shuttle does not take programs. By its content this file is one, even if its name says something else.",
    "Windows-Verknüpfung": "Windows shortcut",
    "Diese Datei ist gesperrt: Eine Online-Datenbank kennt sie als Schadsoftware.": "This file is blocked: an online database knows it as malware.",
    "Gesperrt: Eine Online-Datenbank kennt diese Datei als Schadsoftware ({n} von {total} Prüfprogrammen melden sie).":
        "Blocked: an online database knows this file as malware ({n} of {total} scanners report it).",
    "Gesperrt (als Schadsoftware bekannt)": "Blocked (known as malware)",
    "Das ist kein Muster für Dateinamen: {pattern}": "This is not a pattern for file names: {pattern}",
    "Das sind zu viele Muster.": "These are too many patterns.",
    "Unerwünschte Dateien": "Unwanted files",
    "Je Zeile ein Muster für den Dateinamen, zum Beispiel *.torrent. Der Stern steht für beliebige Zeichen, Groß- und Kleinschreibung zählt nicht. Archive nimmt Shuttle an und öffnet sie nicht.":
        "One pattern for the file name per line, for example *.torrent. The star stands for any characters, upper and lower case do not matter. Shuttle takes archives and does not open them.",
    "Programme, Skripte und Ähnliches nicht annehmen": "Do not take programs, scripts and the like",
    "Shuttle lehnt Dateien ab, deren Name auf ein Muster der Liste passt: Programme und Skripte, Verknüpfungen, Abbilder von Datenträgern, Dokumente mit Makros. Programme erkennt es auch am Inhalt, damit Umbenennen nicht hilft. Wer sendet, erfährt, welches Muster gegriffen hat.":
        "Shuttle refuses files whose name fits a pattern of the list: programs and scripts, shortcuts, disk images, documents with macros. It also tells programs by their content, so renaming does not help. The sender learns which pattern applied.",
    "Zusätzlich ablehnen": "Also refuse",
    "Trotzdem annehmen": "Take anyway",
    "Muster aus der mitgelieferten Liste, die hier nicht gelten sollen. Genau so geschrieben wie dort.":
        "Patterns of the built-in list that are not to apply here. Written exactly as there.",
    "Mitgelieferte Liste": "Built-in list",
    "Bekannte Schadsoftware": "Known malware",
    "Dafür verlässt nur die Prüfsumme (SHA-256) einer Datei die Installation, nie die Datei, ihr Name oder wer sie gesendet hat. Eine Datei, die die Datenbank nicht kennt, gilt damit nicht als geprüft: Die App sagt dann nichts über sie. Eigene Fotos und Dokumente sind dort in aller Regel unbekannt.":
        "For this only the checksum (SHA-256) of a file leaves the installation, never the file, its name or who sent it. A file the database does not know is not thereby checked: the app then says nothing about it. Your own photos and documents are as a rule unknown there.",
    "Dateien gegen eine Online-Datenbank bekannter Schadsoftware prüfen": "Check files against an online database of known malware",
    "Nach dem Senden fragt die App die Datenbank im Hintergrund nach den Prüfsummen der Dateien, höchstens 450 am Tag. Kennt die Datenbank die Datei als Schadsoftware, sperrt die App sie: Niemand kann sie mehr laden, Absender und Empfänger sehen den Grund.":
        "After sending, the app asks the database in the background about the checksums of the files, at most 450 a day. If the database knows the file as malware, the app blocks it: nobody can download it any more, sender and recipients see the reason.",
    "Zugangsschlüssel": "Access key",
    "Ein API-Schlüssel von VirusTotal. Die App fragt höchstens 450 Dateien am Tag ab. Der Schlüssel wird verschlüsselt gespeichert und nie wieder angezeigt.":
        "An API key from VirusTotal. The app looks up at most 450 files a day. The key is stored encrypted and never shown again.",
    "Ein Schlüssel ist gespeichert. Leer lassen, um ihn zu behalten.": "A key is stored. Leave the field empty to keep it.",
    "Sperren ab so vielen Meldungen": "Block from this many reports",
    "So viele Prüfprogramme der Datenbank müssen die Datei als Schadsoftware melden. Einzelne Fehlalarme kommen vor.":
        "This many scanners of the database have to report the file as malware. Single false alarms do happen.",
    "Ohne Zugangsschlüssel wird nichts geprüft.": "Without an access key nothing is checked.",
    "Letzte Abfrage": "Last lookup",
    "Abfragen heute": "Lookups today",
    "Gesperrt am": "Blocked on",
    "Gesendet von": "Sent by",
    "Meldungen": "Reports",
    "{n} von {total} Prüfprogrammen": "{n} of {total} scanners",
    "Die Online-Datenbank lehnt den Schlüssel ab.": "The online database refuses the key.",
    "Die Online-Datenbank nimmt gerade keine Abfragen mehr an (Grenze erreicht).": "The online database takes no more lookups right now (limit reached).",
    "Die Online-Datenbank ist gerade nicht erreichbar.": "The online database cannot be reached right now.",
})

# address book: one row of links above the list, tidying up in one place
EN.update({
    "Weitere Funktionen des Adressbuchs": "More functions of the address book",
    "Aufräumen": "Tidy up", "Vorschläge: {n}": "Suggestions: {n}", "nichts offen": "nothing open",
    "Import": "Import", "Export": "Export",
    "Kontakte mit dem Tag „{name}“ als vCard exportieren": "Export contacts with the tag “{name}” as vCard",
    "Einzelne Kontakte exportierst du im Adressbuch über „Auswählen“.": "You export single contacts in the address book through “Select”.",
    "Hier steht, was die App für dein Adressbuch vorschlägt. Sie ändert nichts von selbst. Was so gewollt ist, lässt du bei dem Vorschlag mit „So lassen“ stehen – dann schlägt die App es nicht wieder vor.":
        "This is what the app suggests for your address book. It changes nothing by itself. What is meant as it is, you leave with “Leave as it is” at the suggestion – the app then does not suggest it again.",
    "Kontakte mit demselben Namen oder einer gemeinsamen Telefonnummer.": "Contacts with the same name or a telephone number in common.",
    "Mehrere Kontakte mit Adressen derselben Domain, zum Beispiel einer Firma.": "Several contacts with addresses of the same domain, for example a company.",
    "Kontakte, bei denen nur ein Name eingetragen ist. Mit Vor- und Nachname lassen sie sich nach Nachname sortieren.":
        "Contacts with only one name entered. With given and family name they can be sorted by family name.",
    "So gelassen: {n}": "Left as it is: {n}", "So lassen": "Leave as it is", "Wieder vorschlagen": "Suggest again",
    "Ausgewählte so lassen": "Leave selected as they are",
    "Diese Kontakte sind verschieden: nicht wieder vorschlagen": "These contacts are different: do not suggest again",
    "Diese Kontakte bleiben getrennt: nicht wieder vorschlagen": "These contacts stay apart: do not suggest again",
    "Diese Namen sind so gewollt: nicht wieder vorschlagen": "These names are meant as they are: do not suggest again",
    "Keine möglichen Dubletten offen.": "No possible duplicates open.",
    "Keine Domain mit mehreren Kontakten offen.": "No domain with several contacts open.",
})
EN.update({
    "Voreinstellung ändern": "Change the default",
    "Immer per Shuttle": "Always by Shuttle",
    "Nur Großes": "Only large files",
})

# Shuttle as conversations
EN.update({
    "Unterhaltungen": "Conversations",
    "Neue Sendung an mehrere": "New transfer to several people",
    "Öffnen": "Open",
    "Noch nichts gesendet": "Nothing sent yet",
    "Noch nicht geladen": "Not downloaded yet",
    "noch nicht geladen": "not downloaded yet",
    "Du": "You",
    "Gruppe aus der Liste entfernen": "Remove the group from the list",
    "Sendungen in dieser Unterhaltung": "Transfers in this conversation",
    "Gerade liegt hier nichts. Wähle unten Dateien, um etwas zu senden.": "There is nothing here right now. Choose files below to send something.",
    "Dateien senden an {names}": "Send files to {names}",
    "In dieser Unterhaltung ist jemand kein Benutzer mehr. Senden geht hier nicht mehr.": "Somebody in this conversation is no user any more. Sending is not possible here any longer.",
})
EN.update({
    "Einstellungen für Shuttle": "Settings for Shuttle",
    "Benachrichtigungen": "Notifications",
    "Von wem du eine Benachrichtigung bekommst, wenn etwas für dich bereitliegt. Die Sendung selbst kommt in jedem Fall an.":
        "From whom you get a notification when something is ready for you. The transfer itself arrives in any case.",
    "stumm": "muted",
    "Wieder benachrichtigen": "Notify again",
    "benachrichtigt dich": "notifies you",
    "Stumm schalten": "Mute",
})

# address book: list or cards
EN.update({"Ansicht": "View", "Liste": "List", "Visitenkarten": "Cards"})
EN.update({
    "Womit die Person beginnt. Sie kann jederzeit selbst umschalten.": "What the person starts with. They can switch at any time.",
    "Einfach – Ampel und Erklärungen": "Simple – traffic light and explanations",
    'Datei wählen …': 'Choose file …',
    'Ordner auslassen': 'Leave out folders',
    'Einer pro Zeile, * als Platzhalter.': 'One per line, * as a wildcard.',
    'Farbe {n}': 'Colour {n}',
    'Postfächer und Ordner': 'Mailboxes and folders',
    'Suche': 'Search',
    'Ansichten der Mail': 'Views of the message',
    'Farbige Symbole': 'Coloured icons',
    'Stern, Schloss, Warnung und Ampel in ihrer Farbe. Aus: alle Symbole in der Farbe der Schrift.': 'Star, lock, warning and traffic light in their colour. Off: all icons in the colour of the text.',
    'Tasten aus einem Zeichen wie n, e oder #. Aus: nur noch Pfeiltasten, Esc und Kürzel mit Strg oder Cmd – sinnvoll bei Spracheingabe.': 'Keys of one character such as n, e or #. Off: only arrow keys, Esc and shortcuts with Ctrl or Cmd – useful with speech input.',
    "Für diese Adresse kennt die App keinen Anbieter. Wähle „Anderer Anbieter“ und trage den IMAP-Server ein.":
        "The app knows no provider for this address. Choose “Other provider” and enter the IMAP server.",
    "Für das Senden fehlt der SMTP-Server.": "The SMTP server for sending is missing.",
    "Benutzername oder Passwort stimmt nicht.": "User name or password is wrong.",
    "Diesen Servernamen gibt es nicht.": "This server name does not exist.",
    "Der Server spricht auf diesem Port kein TLS. Passt die Verschlüsselung zum Port?":
        "The server does not speak TLS on this port. Does the encryption fit the port?",
    "Das Zertifikat des Servers ist nicht gültig.": "The server's certificate is not valid.",
    "Der Server ist unter diesem Namen und Port nicht erreichbar.": "The server cannot be reached under this name and port.",
    "Die Anmeldung hat nicht geklappt.": "Signing in did not work.",
    'Das ist hier nicht erlaubt': 'That is not allowed here',
    'So lässt sich diese Adresse nicht aufrufen': 'This address cannot be opened that way',
    'Das geht gerade nicht': 'That is not possible right now',
    'Anfrage zu groß': 'Request too large',
    'Dieses Format kann die App nicht anzeigen': 'The app cannot show this format',
    'Mail nicht gefunden': 'Mail not found',
    'Diesen Teil der Mail gibt es nicht': 'This part of the mail does not exist',
    'Konto nicht gefunden': 'Account not found',
    'Das Hochladen ist abgeschaltet': 'Uploading is switched off',
    'Das Backup ist abgeschaltet': 'The backup is switched off',
    'Zur Startseite': 'To the start page',
    'Zurück zur vorigen Seite': 'Back to the previous page',
    'Was du aufgerufen hast, gibt es nicht oder nicht mehr – vielleicht wurde es inzwischen gelöscht oder verschoben.': 'What you opened does not exist, or no longer – it may have been deleted or moved meanwhile.',
    'Die App konnte diese Anfrage nicht ausführen. Geändert wurde nichts.': 'The app could not carry out this request. Nothing was changed.',
    "In der Authenticator-App öffnen": "Open in the authenticator app", "Schlüssel kopieren": "Copy key",
    "Du brauchst eine Authenticator-App oder einen Passwortmanager, der Einmalcodes erzeugt. Liegt beides auf diesem Gerät, tippe auf den Knopf oder kopiere den Schlüssel und füge ihn dort ein.":
        "You need an authenticator app or a password manager that makes one-time codes. If it is on this device, tap the button, or copy the key and paste it there.",
    "Verbinde dein Postfach, dann erscheinen deine Mails hier.": "Connect your mailbox and your mail appears here.",
    "Experte – alle technischen Angaben": "Expert – all technical details",
})

# profile pictures and the profile page
EN.update({
    "Profil": "Profile",
    "Dein Bild steht oben in der Menüleiste und dort, wo andere Benutzer dieser Installation deinen Namen sehen. Bei der Anmeldung zeigt es dir nach dem ersten Schritt, dass du an der richtigen Stelle bist.":
        "Your picture appears in the menu bar at the top and wherever other users of this installation see your name. When you sign in, it shows you after the first step that you are in the right place.",
    "Profilbild": "Profile picture",
    "Mitgelieferte Bilder": "Pictures that come with the app",
    "bewegt": "moving",
    "Ein Klick wählt das Bild. Die Bilder mit ▶ bewegen sich hier oben und bei der Anmeldung; in Listen und in der Menüleiste stehen sie still.":
        "A click chooses the picture. The pictures with ▶ move up here and when you sign in; in lists and in the menu bar they stand still.",
    "Eigenes Bild hochladen …": "Upload your own picture …",
    "Kein Bild, meine Anfangsbuchstaben zeigen": "No picture, show my initials",
    "Möglich sind JPEG, PNG, WebP, GIF und HEIC bis {n} MB, auch bewegte Bilder.":
        "JPEG, PNG, WebP, GIF and HEIC up to {n} MB are possible, moving pictures too.",
    "Möglich sind JPEG, PNG, WebP und GIF bis {n} MB, auch bewegte Bilder.":
        "JPEG, PNG, WebP and GIF up to {n} MB are possible, moving pictures too.",
    "Die App schneidet ein Quadrat aus der Mitte und zeichnet das Bild neu. Was die Datei sonst enthält, etwa Aufnahmeort und Gerät, wird nicht gespeichert.":
        "The app cuts a square from the middle and redraws the picture. What else the file contains, such as place and device, is not stored.",
    "So nennt dich die App gegenüber anderen Benutzern. Leer gelassen gilt der Benutzername. Angemeldet wird weiter mit dem Benutzernamen.":
        "This is what the app calls you towards other users. Left empty, the user name is used. You still sign in with the user name.",
    "Anmeldung und Sicherheit": "Sign-in and security",
    "Authenticator-App einrichten oder entfernen": "Set up or remove an authenticator app",
    "Anmelden ohne Passwort, auf deinen Geräten": "Sign in without a password, on your devices",
    "Für den Fall, dass dein Gerät nicht zur Hand ist": "In case your device is not at hand",
    "Wo du gerade angemeldet bist": "Where you are signed in right now",
    "Meine Anmeldungen": "My sign-ins",
    "Wann und von wo dein Konto benutzt wurde": "When and from where your account was used",
    "Mehr, das nur dich betrifft": "More that concerns only you",
    "Farben, Thema und Sprache": "Colours, theme and language",
    "Adressbuch auf Telefon und Tablet": "Address book on phone and tablet",
    # why a picture is not taken (avatars.ERRORS)
    "Das ist kein Bild, das die App lesen kann.": "This is not a picture the app can read.",
    "Das Bild ist zu groß (höchstens 5 MB).": "The picture is too large (5 MB at most).",
    "Das Bild hat zu viele Bildpunkte.": "The picture has too many pixels.",
    "Das bewegte Bild hat zu viele Einzelbilder (höchstens 120).": "The moving picture has too many frames (120 at most).",
    "Das bewegte Bild ist zu aufwendig. Nimm bitte ein kürzeres oder ruhigeres.":
        "The moving picture is too elaborate. Please take a shorter or calmer one.",
    "Dieses Bild gibt es nicht.": "This picture does not exist.",
    # the pictures that come with the app (avatars.BUILTIN)
    "Brief mit Brille": "Letter with glasses", "Ampel": "Traffic light", "Postmaster-Eule": "Postmaster owl",
    "Brieftaube": "Carrier pigeon", "Fisch am Haken": "Fish on the hook", "Schloss": "Padlock", "Schlüssel": "Key",
    "Wachssiegel": "Wax seal", "Mailer-Daemon": "Mailer daemon", "Briefkasten": "Mailbox", "Blechdose": "Tin can",
    "@-Figur": "@ figure", "Roboter": "Robot", "Eingabezeile": "Command line", "Server": "Server", "Diskette": "Floppy disk",
    "Käfer": "Bug", "Rakete": "Rocket", "Triebwagen": "Railcar", "Maja": "Maja", "Maja mit Mütze": "Maja with a hat",
    "Maja schläft": "Maja asleep", "Maja schnuppert": "Maja sniffing", "Maja bringt Post": "Maja brings mail",
    "Fachwerkhaus": "Half-timbered house", "Gummiente": "Rubber duck", "Katze auf der Tastatur": "Cat on the keyboard",
    "Kaffeetasse": "Coffee cup", "Pinguin mit Mütze": "Penguin with a hat",
})

EN.update({"Mehr": "More"})
