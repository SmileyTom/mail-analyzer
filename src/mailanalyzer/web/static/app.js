// mail-analyzer client: message pane, actions (archive/spam/trash/move/flags)
// with undo, multi-select, tags, saved searches, uploads, keyboard shortcuts.
// Everything degrades to plain links where possible.
(function () {
  "use strict";

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const MOVES = ["archive", "junk", "trash", "move"];
  let lastPaneHref = null;
  let lastBatch = null;
  let keepUnread = null;      // the open mail the user has just marked unread: loading it again leaves it so
  let anchorLi = null;   // start of a Shift range (last plainly/Cmd-clicked message)
  let cursorLi = null;   // moving end of a Shift+Arrow range

  // ------------------------------------------------------------- i18n
  // German is the source language; English texts keyed by the German original.
  const LANG = document.documentElement.lang || "de";
  const EN = {
    "Ausschnitt wählen": "Choose the section", "Übernehmen": "Apply", "Größe": "Size",
    "Verschiebe das Bild und wähle die Größe. In Listen erscheint es rund.": "Move the picture and choose its size. In lists it is shown round.",
    "Verschiebe das Bild und wähle die Größe. Vergrößern geht nur so weit, wie das gespeicherte Bild reicht.": "Move the picture and choose its size. It can be enlarged only as far as the stored picture goes.",
    "Ausschnitt: mit den Pfeiltasten verschieben, mit + und − die Größe ändern": "Section: move it with the arrow keys, change the size with + and −",
    "Rückgängig": "Undo",
    "Vorschläge": "Suggestions", "letzte Suche": "recent search", "Letzte Suchen löschen": "Clear recent searches",
    "Letzte Suchen merken": "Remember recent searches", "Nicht mehr merken": "Stop remembering",
    "ausgewählt": "selected",
    "Nachrichten ausgewählt": "messages selected",
    "Fehler beim Laden": "Error while loading",
    "Fehlgeschlagen": "Failed",
    "Keine Nachricht ausgewählt": "No message selected",
    "markiert": "flagged", "Markieren": "Flag", "Markierung entfernen": "Remove flag",
    "Ins Adressbuch übernommen": "Added to contacts",
    "1 Mail": "1 message", "{n} Mails": "{n} messages", "Anzeigen": "Show", "Wiederhergestellt": "Restored",
    "Wiederherstellen": "Restore", "Mail wiederherstellen?": "Restore this message?", "{n} Mails wiederherstellen?": "Restore {n} messages?",
    "Wiederherstellen geht nicht:": "Can't be restored:", "Nicht wiederhergestellt:": "Not restored:", "Nicht dabei:": "Not included:",
    "Jede Mail in ihren früheren Ordner": "Each message to its previous folder", "Wird wiederhergestellt …": "Restoring …",
    "Die App legt die gespeicherte Kopie wieder auf den Mailserver. Sie erscheint dann auch in anderen Mailprogrammen.": "The app puts its stored copy back on the mail server. It then appears in other mail programs too.",
    "Papierkorb leeren …": "Empty trash …", "Papierkorb leeren": "Empty trash", "Der Papierkorb ist leer.": "The trash is empty.",
    "Hier liegen nur sehr große Mails, von denen die App keine vollständige Kopie hat. Sie bleiben liegen.": "Only very large messages are here, of which the app has no complete copy. They stay.",
    "Postfach": "Mailbox", "Ordner": "Folder",
    "Die Mails verschwinden vom Mailserver und damit auch aus anderen Mailprogrammen. Das lässt sich nicht rückgängig machen.": "The messages disappear from the mail server and so from other mail programs too. This can't be undone.",
    "In der App bleiben Kopien unter „Auf Server gelöscht“.": "Copies stay in the app under “Deleted on server”.",
    "Sehr große Mails, von denen die App keine vollständige Kopie hat, bleiben liegen:": "Very large messages of which the app has no complete copy stay:",
    "1 Mail endgültig löschen?": "Delete 1 message for good?", "{n} Mails endgültig löschen?": "Delete {n} messages for good?",
    "Papierkorb wird geleert …": "Emptying the trash …", "{n} von {total}": "{n} of {total}",
    "Postfach ist nur lesend – keine Änderungen": "Mailbox is read-only – no changes", "Neuer Ordner …": "New folder …",
    "Neuer Unterordner …": "New subfolder …", "Umbenennen …": "Rename …", "Löschen …": "Delete …",
    "Systemordner – nicht umbenennbar": "System folder – cannot be renamed", "Neuer Unterordner in": "New subfolder in",
    "Neuer Ordner": "New folder", "Anlegen": "Create", "Ordner angelegt": "Folder created",
    "Der Ordner wird auf dem Mailserver angelegt und ist auch in anderen Mailprogrammen sichtbar.": "The folder is created on the mail server and shows up in other mail programs too.",
    "Ordner umbenennen": "Rename folder", "Umbenennen": "Rename", "Umbenannt in": "Renamed to",
    "Unterordner werden mit umbenannt. Andere Mailprogramme zeigen den neuen Namen nach dem nächsten Abgleich.": "Subfolders are renamed too. Other mail programs show the new name after their next sync.",
    "Ordner löschen": "Delete folder", "Löschen": "Delete", "Ordner gelöscht": "Folder deleted",
    "Der Ordner wird auf dem Mailserver gelöscht. Das lässt sich nicht rückgängig machen.": "The folder is deleted on the mail server. This cannot be undone.",
    "Ordner ist nicht leer": "Folder is not empty", "Mail(s) liegen noch darin.": "message(s) are still in it.",
    "In diesem Postfach ist der Ordner ein Label: Du kannst auch nur das Label entfernen – die Mails bleiben in „Alle Nachrichten“.": "In this mailbox the folder is a label: you can also just remove the label – the messages stay in “All Mail”.",
    "In den Papierkorb verschieben und löschen": "Move to trash and delete", "Nur Label entfernen": "Only remove the label",
    "Mail(s) im Papierkorb": "message(s) in the trash",
    "Verbindung ok": "Connection ok", "Modelle verfügbar": "models available",
    "Erwartung wird bei der nächsten bestätigten Mail gelernt": "expectation will be learned from the next confirmed message",
    "fehlgeschlagen": "failed",
    "Nichts rückgängig zu machen": "Nothing to undo",
    "Rückgängig gemacht": "Undone",
    "Links sind in der Expertenansicht deaktiviert.": "Links are switched off in the expert view.", "Einstellung": "Setting",
    "Dieser Link führt zu:": "This link leads to:", "Trotzdem öffnen": "Open anyway", "Seite öffnen": "Open page",
    "Mail schreiben": "Write mail", "Adresse kopieren": "Copy address", "Kopiert ✓": "Copied ✓", "Adresse ist markiert": "Address is selected",
    "Passt die Adresse zum angeblichen Absender? Im Zweifel nicht öffnen, sondern die Seite selbst über ein Lesezeichen oder die Suche aufrufen.":
      "Does the address match the supposed sender? If in doubt, do not open it – go to the site yourself via a bookmark or a search.",
    "Tag vergeben": "Tag added", "Tag entfernt": "Tag removed", "Tag war schon vergeben": "Tag was already set",
    "Rückgängig fehlgeschlagen": "Undo failed",
    "Postfach unbekannt – Mail im Ordner öffnen": "Unknown mailbox – open the message from its folder",
    "Verschieben geht nur innerhalb eines Postfachs": "Moving only works within one mailbox",
    "Postfach ist nur lesend": "Mailbox is read-only",
    "Suche speichern": "Save search", "Unter diesem Namen steht sie in der Seitenleiste.": "It appears in the sidebar under this name.",
    "Speichern": "Save", "Bitte einen Namen eingeben.": "Please enter a name.",
    "Gespeicherte Suche löschen?": "Delete saved search?",
    "Prüfe …": "Checking …",
    "Fehler – erneut versuchen": "Error – try again",
    "Datei(en) werden analysiert …": "file(s) being analysed …",
    "Upload fehlgeschlagen": "Upload failed",
    "Gib unten die E-Mail-Adresse ein – der Anbieter wird meist automatisch erkannt.": "Enter the e-mail address below – the provider is usually detected automatically.",
    "ungespeicherte Änderungen": "unsaved changes", "danach noch {n}": "{n} more after this", "Verwerfen": "Discard", "Speichern": "Save",
    "Für diese Adresse kennt die App keinen Anbieter – trage bitte den IMAP-Server ein. Du findest ihn in der Hilfe deines Anbieters.":
      "The app knows no provider for this address – please enter the IMAP server. You find it in your provider's help.",
    "Speichere …": "Saving …", "Gespeichert": "Saved", "Nicht gespeichert:": "Not saved:",
    "Verbindung fehlgeschlagen": "connection failed",
    "Server aus dem DNS der Domain ermittelt – bitte prüfen.": "Server found in the domain's DNS – please check.",
    "Mail(s) übernommen, einige Dateien nicht:": "message(s) imported, some files were not:",
    "Nichts übernommen:": "Nothing imported:",
    "Ergebnis öffnen": "Open result",
    "Schließen": "Close",
    "eingefügt": "pasted",
    "Das sieht nicht nach dem Quelltext einer Mail aus – er beginnt mit Kopfzeilen wie „Received:“ oder „From:“.": "This does not look like the source of a message – it starts with header lines such as “Received:” or “From:”.",
    "Aktionen gelten für die Auswahl": "Actions apply to the selection",
    "Archiv-Ordner fehlt": "No archive folder",
    "Spam-Ordner fehlt": "No junk folder",
    "Papierkorb fehlt": "No trash folder",
    "für archivierte Mails": "for archived messages",
    "für Spam": "for junk",
    "für gelöschte Mails": "for deleted messages",
    "Im Postfach": "Mailbox",
    "gibt es noch keinen Ordner": "has no folder",
    "Soll die App ihn anlegen?": "Should the app create it?",
    "Anlegen und archivieren": "Create and archive",
    "Anlegen und verschieben": "Create and move",
    "Wird angelegt …": "Creating …",
    "Ordner angelegt": "Folder created",
    "Ordner gewählt": "Folder chosen",
    "Mail": "message", "Mails": "messages",
    "Danach wird die Aktion für": "The action is then carried out for",
    "ausgeführt.": ".",
    "Bitte erneut anmelden": "Please sign in again",
    "Tipp: Klick auf eine Zeile wählt jetzt aus, Esc beendet die Auswahl. {key}-Klick und Umschalt-Klick gehen auch.": "Tip: a click on a row now selects it, Esc ends the selection. {key}-click and Shift-click work too.",
    "Server nicht erreichbar – Verbindung prüfen": "Server not reachable – check the connection",
    "Unerwartete Antwort vom Server": "Unexpected answer from the server",
    "Einen Moment …": "One moment …",
    "In der Seitenleiste ausblenden": "Hide in the sidebar",
    "Ausgeblendet – wieder einblenden unter Einstellungen → Darstellung → Seitenleiste": "Hidden – show it again under Settings → Appearance → Sidebar",
    "Abmeldung angefragt": "Asked to unsubscribe",
    "Abmeldung senden": "Send request",
    "Achtung: Die Adresse enthält Sonderzeichen, die bekannten Buchstaben zum Verwechseln ähnlich sehen.": "Caution: the address contains special characters that look confusingly like well-known letters.",
    "Aufnehmen": "Add",
    "Das PDF braucht zu lange. Du kannst es herunterladen.": "The PDF takes too long. You can download it.",
    "Das PDF ist mit einem Passwort geschützt. Bitte herunterladen und dort öffnen.": "The PDF is protected by a password. Please download it and open it there.",
    "Das PDF lässt sich nicht anzeigen. Du kannst es herunterladen.": "The PDF cannot be shown. You can download it.",
    "Die App bereitet eine Mail an {address} vor. Gesendet wird sie erst, wenn du auf „Senden“ klickst.": "The app prepares a message to {address}. It is sent only when you click “Send”.",
    "Die App sendet deine Abmeldung an {host}. Der Absender hat diese Adresse in der Mail angegeben.": "The app sends your request to unsubscribe to {host}. The sender named this address in the message.",
    "Entwurf öffnen": "Open draft",
    "Ganze Domain aufnehmen:": "Add the whole domain:",
    "Hier kann sich jeder eine Adresse holen. Tags sagen dann nur, woher eine Mail kommt, nicht, dass du den Absender kennst. Neue Adressen kommen nicht von selbst ins Adressbuch.": "Anybody can get an address here. Tags then only say where a message comes from, not that you know the sender. New addresses do not join the address book by themselves.",
    "Neue Adressen von dort kommen von selbst ins Adressbuch, wenn ihre Mail bestätigt ist. Das kannst du beim Kontakt abschalten.": "New addresses from there join the address book by themselves when their message is confirmed. You can switch this off in the contact.",
    "Newsletter abmelden:": "Unsubscribe from newsletter:",
    "Nächste Seite": "Next page",
    "PDF-Vorschau": "PDF preview",
    "Seite {n} von {total}": "Page {n} of {total}",
    "Tag entfernen": "Remove tag",
    "Vorige Seite": "Previous page",
    "Entfernt": "Removed",
    "Rückgängig gemacht": "Undone",
    "Nicht gespeichert": "Not saved",
    "Kontakt löschen": "Delete contact",
    "Kontakt löschen?": "Delete contact?",
    "Das ist der letzte Eintrag dieses Kontakts. Ohne ihn wird der Kontakt gelöscht. Die Mails bleiben erhalten.": "This is the last entry of this contact. Without it the contact is deleted. The messages are kept.",
    "Weitere anzeigen": "Show more",
    "Kopiert": "Copied", "Kopieren nicht möglich": "Copying is not possible", "Fertig": "Done", "Auswählen": "Select",
    "Das ist der letzte Eintrag dieses Kontakts. Ohne ihn wird der Kontakt gelöscht. Er liegt danach 30 Tage unter „Zuletzt gelöscht“.": "This is the last entry of this contact. Without it the contact is deleted. It then stays under “Recently deleted” for 30 days.",
    "Vorschau": "Preview",
    "Vorschau nicht möglich. Du kannst den Anhang herunterladen.": "No preview possible. You can download the attachment.",
    "Ansehen": "View",
    "Vorschau wird geladen …": "Loading preview …",
    "Bei dieser Mail zeigt die App keine Vorschau": "The app shows no preview for this message",
    "Bei diesem Anhang zeigt die App keine Vorschau": "The app shows no preview for this attachment",
    "Diesen Anhang kann die App nicht anzeigen": "The app cannot show this attachment",
  };
  function T(text) { return (LANG === "en" && EN[text]) || text; }
  window.maT = T;

  // ------------------------------------------------------------- helpers
  function postJSON(url, body) {
    return requestJSON(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  }
  async function requestJSON(url, opts) {
    let res;
    try {
      res = await fetch(new URL(url, window.location.origin), Object.assign({ credentials: "same-origin" }, opts));
    } catch (e) {  // network error: the browser's text ("Failed to fetch") says nothing useful
      throw new Error(T("Server nicht erreichbar – Verbindung prüfen"));
    }
    let data = {};
    try { data = await res.json(); } catch (e) { /* non-JSON error page */ }
    if (res.status === 401 && (data.reauth || data.login)) {
      // session expired or a fresh login is required for this action
      const target = new URL(data.reauth || data.login, window.location.origin);
      target.searchParams.set("next", window.location.pathname + window.location.search);
      window.location.href = target.toString();
      throw new Error(T("Bitte erneut anmelden"));
    }
    if (!res.ok) throw new Error(data.error || data.detail || ("HTTP " + res.status));
    return data;
  }

  // colours come as data-* attributes: inline styles are blocked by the CSP
  function applyTagColors(root) {
    $$("[data-tag-color]", root).forEach(function (el) {
      el.style.setProperty("--tag", el.dataset.tagColor);
      // dark text on light tag colours (orange, yellow, green …), white on dark ones
      const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(el.dataset.tagColor || "");
      if (m && el.classList.contains("tag")) {
        const lin = function (h) {
          const c = parseInt(h, 16) / 255;
          return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
        };
        const lum = 0.2126 * lin(m[1]) + 0.7152 * lin(m[2]) + 0.0722 * lin(m[3]);
        el.style.color = lum > 0.18 ? "#1d1d1f" : "#ffffff";
      }
    });
    $$("[data-acc-color]", root).forEach(function (el) {
      el.style.setProperty("--acc", el.dataset.accColor);
    });
  }

  // copies a text; without clipboard access (no https) through a field that is selected
  function copyText(text) {
    const done = function () { toast(T("Kopiert")); };
    const other = function () {
      const area = document.createElement("textarea");
      area.value = text; area.setAttribute("readonly", ""); area.className = "cf-clip";
      document.body.appendChild(area); area.select();
      let ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { /* not allowed */ }
      area.remove();
      if (ok) done(); else toast(T("Kopieren nicht möglich"), { error: true });
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, other);
    else other();
  }
  document.addEventListener("click", function (ev) {
    const b = ev.target.closest("button.copy-now");
    if (b && b.dataset.copy) copyText(b.dataset.copy);
  });
  let toastTimer = null;
  // A sign at the start of a text becomes the app's icon: scripts write "⚠ text" and call this.
  const SIGNS = { "🔒": ["lock", "c-lock"], "🔓": ["unlock", ""], "⚠": ["warn", "c-warn"], "✍": ["pencil", ""],
                  "👤": ["person", ""], "✉": ["mail", ""] };
  function makeIcon(name, cls) {
    const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg"), use = document.createElementNS(ns, "use");
    svg.setAttribute("class", "ic" + (cls ? " " + cls : "")); svg.setAttribute("aria-hidden", "true");
    use.setAttribute("href", "#i-" + name);
    svg.appendChild(use);
    return svg;
  }
  function iconize(el) {
    const first = el && el.firstChild;
    if (!first || first.nodeType !== 3) return el;
    const m = /^(\S+?)\uFE0E?\uFE0F? /.exec(first.nodeValue);
    if (!m || !SIGNS[m[1]]) return el;
    first.nodeValue = " " + first.nodeValue.slice(m[0].length);
    el.insertBefore(makeIcon(SIGNS[m[1]][0], SIGNS[m[1]][1]), first);
    return el;
  }
  window.maIconize = iconize;

  // Protected subjects in the mail list (Settings → Encryption): rows marked data-subject="ask"
  // still show "Encrypted subject". The server decrypts a few mails per call, keeps each subject
  // sealed and answers with it; what it had no time for comes back as "later".
  const subjectsTried = new Set();
  let subjectsBusy = false;
  function showSubject(id, text) {
    $$('.messages li.msg[data-id="' + id + '"]').forEach(function (li) {
      const span = $(".hidden-subject", li);
      if (span) span.replaceWith(makeIcon("lock", "c-lock"), document.createTextNode(" " + text));
      li.removeAttribute("data-subject");
    });
  }
  async function askSubjects() {
    if (subjectsBusy) return;
    const open = function () {
      return $$('.messages li.msg[data-subject="ask"]').map(function (li) { return Number(li.dataset.id); })
        .filter(function (id) { return id && !subjectsTried.has(id); });
    };
    let ids = open();
    if (!ids.length) return;
    subjectsBusy = true;
    try {
      for (let round = 0; round < 100 && ids.length; round++) {
        const sent = ids.slice(0, 200);
        const res = await fetch("/mail/subjects", { method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-Background": "1" }, body: JSON.stringify({ ids: sent }) });
        if (!res.ok) break;
        const data = await res.json(), later = Array.isArray(data.later) ? data.later : [];
        Object.keys(data.subjects || {}).forEach(function (id) { showSubject(id, data.subjects[id]); });
        sent.forEach(function (id) { if (later.indexOf(id) < 0) subjectsTried.add(id); });
        if (later.length >= sent.length) break;          // nothing done this time: the next view goes on
        ids = later.concat(ids.slice(200));
      }
    } catch (e) { /* the placeholder stays */ }
    subjectsBusy = false;
    if (open().length && ids.length === 0) askSubjects();      // rows that came with a refresh meanwhile
  }

  // The message does not lie on the bar of the selection: while that bar shows, it stands above it.
  function placeToast() {
    const el = $(".toast"), bar = $(".selbar");
    if (!el) return;
    el.style.bottom = bar && !bar.hidden && bar.offsetHeight ? (bar.offsetHeight + 14) + "px" : "";
  }
  function toast(text, opts) {
    const el = $(".toast");
    if (!el) return;
    // browser exception texts are meaningless to users – say what happened instead
    text = String(text)
      .replace(/Failed to fetch|NetworkError[^:]*|Load failed/g, T("Server nicht erreichbar – Verbindung prüfen"))
      .replace(/(JSON\.parse|Unexpected token|SyntaxError)[^\n]*/g, T("Unerwartete Antwort vom Server"));
    el.textContent = "";
    const span = document.createElement("span");
    span.textContent = text;
    el.appendChild(span);
    if (opts && opts.undo) {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = T("Rückgängig");
      b.addEventListener("click", function () { undo(opts.undo); });
      el.appendChild(b);
    }
    if (opts && opts.action) {
      const b = document.createElement("button");
      b.type = "button"; b.textContent = opts.action.text;
      b.addEventListener("click", function () { el.hidden = true; opts.action.run(); });
      el.appendChild(b);
    }
    if (opts && opts.link) {
      const a = document.createElement("a");
      a.href = opts.link.href; a.textContent = opts.link.text;
      el.appendChild(a);
    }
    el.classList.toggle("error", !!(opts && opts.error));
    el.hidden = false;
    placeToast();
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.hidden = true; }, (opts && (opts.undo || opts.action)) ? 10000 : 6000);
  }

  // ---------------------------------------------------------------- pane
  function setUrl(id, tab, loc) {
    const url = new URL(window.location.href);
    url.searchParams.set("msg", id);
    if (tab && tab !== "message") url.searchParams.set("tab", tab); else url.searchParams.delete("tab");
    if (loc) url.searchParams.set("loc", loc); else url.searchParams.delete("loc");
    history.pushState({}, "", url);
  }

  let paneToken = 0;  // newer pane loads / multi-selection win over slower responses

  function markOpen(id) {
    $$(".messages li").forEach(function (li) {
      li.classList.toggle("selected", li.dataset.id === String(id));
    });
  }

  async function loadPane(href, id, tab, push) {
    const pane = document.getElementById("pane");
    if (!pane) { window.location.href = href; return; }
    const token = ++paneToken;
    markOpen(id);  // immediately, so Cmd-click right afterwards sees the open message
    const res = await fetch(new URL(href, window.location.origin), { credentials: "same-origin" });
    if (token !== paneToken) return;
    if (!res.ok) { pane.textContent = T("Fehler beim Laden") + " (" + res.status + ")"; return; }
    const html = await res.text();
    if (token !== paneToken) return;
    pane.innerHTML = html;
    pane.scrollTop = 0;
    showPane(true);
    lastPaneHref = href;
    $$(".messages li").forEach(function (li) {
      li.classList.toggle("selected", li.dataset.id === String(id));
    });
    afterPaneLoad();
    if (push) {
      const inner = $(".pane-inner");
      setUrl(id, tab, inner && inner.dataset.loc);
    }
  }

  // --------------------------------------------------- live list updates
  // The worker gets new mail within seconds (IMAP IDLE). The page asks for a
  // cheap change marker every 20 s and, when it changed, replaces list,
  // pager and sidebar – keeping the open message, the selection and the
  // scroll position. Nothing happens while the tab is hidden.
  const LIVE_SECONDS = 20;
  let liveStamp = null, liveBusy = false;
  // A list asked for before an action finished may still show the mails as they
  // were: moved ones would come back until the next check. Every finished action
  // raises listEpoch; an answer from before that is dropped and asked for again.
  const LIVE_SOON_MS = 1000;
  let listEpoch = 0, liveSoonTimer = null;

  function liveSoon() {      // several actions in a row: one request, after the last
    clearTimeout(liveSoonTimer);
    liveSoonTimer = setTimeout(liveCheck, LIVE_SOON_MS);
  }

  function listSignature(root) {
    return $$("li.msg", root).map(function (li) {
      return li.dataset.id + (li.classList.contains("unread") ? "u" : "") + ($(".star.on", li) ? "f" : "") +
        (li.dataset.accColor || "") + li.textContent.replace(/\s+/g, " ").length;
    }).join(",");
  }

  // false: the answer was out of date and not used
  async function liveRefresh() {
    const list = $(".messages"), key = shownList, epoch = listEpoch;
    if (!list) return;
    let doc;
    try {
      const res = await fetch(window.location.href, { credentials: "same-origin", headers: { "X-Background": "1" } });
      if (!res.ok) return;
      doc = new DOMParser().parseFromString(await res.text(), "text/html");
    } catch (e) { return; }
    const freshList = doc.querySelector(".messages");
    if (!freshList || key !== shownList) return;   // the filter changed meanwhile
    if (epoch !== listEpoch) { liveSoon(); return false; }
    swapFilterBar(doc);
    const side = $(".sidebar"), freshSide = doc.querySelector(".sidebar");
    if (side && freshSide) {
      const top = side.scrollTop; side.innerHTML = freshSide.innerHTML; side.scrollTop = top; applyTagColors(side);
    }
    const note = $(".outbox-note"), freshNote = doc.querySelector(".outbox-note");
    if (note && freshNote) note.hidden = freshNote.hidden;
    if (listSignature(freshList) === listSignature(list)) return;
    const openRow = openLi();
    const open = openRow && openRow.dataset.id;
    const picked = new Set($$(".messages li").filter(isSel).map(function (li) { return li.dataset.id; }));
    const scroller = list.closest(".list") || list;
    const top = scroller.scrollTop;
    const anchorId = anchorLi && anchorLi.dataset.id, cursorId = cursorLi && cursorLi.dataset.id;
    list.innerHTML = freshList.innerHTML;
    askSubjects();
    // Shift ranges go on from the same mails
    const rowOf = function (id) { return (id && $$("li.msg", list).find(function (li) { return li.dataset.id === id; })) || null; };
    anchorLi = rowOf(anchorId); cursorLi = rowOf(cursorId);
    applyTagColors(list);
    const pager = $(".pager"), freshPager = doc.querySelector(".pager");
    if (pager && freshPager) pager.innerHTML = freshPager.innerHTML;
    $$(".messages li").forEach(function (li) {
      li.classList.toggle("selected", !!open && li.dataset.id === open);
      if (picked.has(li.dataset.id)) setSel(li, true);
    });
    updateSelbar();
    scroller.scrollTop = top;
  }

  async function liveCheck() {
    if (liveBusy || document.hidden || !$(".messages")) return;
    liveBusy = true;
    try {
      const res = await fetch("/mail/stamp", { credentials: "same-origin", headers: { "X-Background": "1" } });
      if (!res.ok) return;
      const stamp = (await res.json()).stamp;
      if (liveStamp !== null && stamp !== liveStamp && await liveRefresh() === false) return;
      liveStamp = stamp;
    } catch (e) { /* offline – try again later */ }
    finally { liveBusy = false; }
  }

  if ($(".messages")) {
    liveCheck();
    setInterval(liveCheck, LIVE_SECONDS * 1000);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) liveCheck(); });
  }

  // After a change in the pane (tags): bring list row and sidebar (tag counts)
  // up to date without reloading the page or losing the selection.
  async function refreshListAndSidebar(ids) {
    const key = shownList;
    let doc;
    try {
      const res = await fetch(window.location.href, { credentials: "same-origin" });
      if (!res.ok) return;
      doc = new DOMParser().parseFromString(await res.text(), "text/html");
    } catch (e) { return; }
    if (key !== shownList) return;
    swapFilterBar(doc);
    const side = $(".sidebar"), fresh = doc.querySelector(".sidebar");
    if (side && fresh) { const top = side.scrollTop; side.innerHTML = fresh.innerHTML; side.scrollTop = top; applyTagColors(side); }
    ids.forEach(function (id) {
      const row = document.querySelector('.messages li.msg[data-id="' + id + '"]');
      if (!row) return;
      row.querySelectorAll(".mini.tags").forEach(function (el) { el.remove(); });
      const newRow = doc.querySelector('.messages li.msg[data-id="' + id + '"]');
      const tags = newRow && newRow.querySelector(".mini.tags");
      const snippet = row.querySelector(".snippet");
      if (tags && snippet) { const copy = document.importNode(tags, true); snippet.after(copy); applyTagColors(copy); }
    });
  }

  // ------------------------------------------------------------ tag filter
  // The filter lives in the address (tags=3,7&match=all). Changing it replaces the list
  // and the sidebar and keeps the open mail; back and forward go through the filters.
  const PANE_PARAMS = ["msg", "tab", "loc"];
  function listKey(href) {
    const url = new URL(href, window.location.origin);
    PANE_PARAMS.forEach(function (k) { url.searchParams.delete(k); });
    return url.pathname + url.search;
  }
  let shownList = listKey(window.location.href), listToken = 0;

  function swapFilterBar(doc) {
    const bar = $(".filter-bar"), fresh = doc.querySelector(".filter-bar");
    if (!bar || !fresh) return;
    const copy = document.importNode(fresh, true), pop = $(".tagfilter-pop");
    bar.replaceWith(copy);
    applyTagColors(copy);
    $(".filter-open", copy).setAttribute("aria-expanded", String(!!pop && !pop.hidden));
  }

  // opts.push / opts.replace: how the address changes (none when it already has: back/forward)
  function listBusy(on) {
    const list = $(".list");
    if (list) { list.classList.toggle("loading", on); list.setAttribute("aria-busy", String(on)); }
  }
  async function showList(href, opts) {
    const key = listKey(href), token = ++listToken, epoch = listEpoch;
    const field = $("form.search input[name=q]"), typed = field && field.value;
    listBusy(true);
    let doc;
    try {
      const res = await fetch(key, { credentials: "same-origin" });
      if (token !== listToken) return;
      doc = res.ok && new DOMParser().parseFromString(await res.text(), "text/html");
    } catch (e) {
      if (token === listToken) { listBusy(false); toast(T("Server nicht erreichbar – Verbindung prüfen"), { error: true }); }
      return;
    }
    if (token !== listToken) return;
    if (doc && epoch !== listEpoch) return showList(href, opts);     // an action finished meanwhile
    const list = $(".list"), fresh = doc && doc.querySelector(".list .messages") && doc.querySelector(".list");
    if (!list || !fresh) { window.location.href = key; return; }     // e.g. logged out meanwhile
    shownList = key;
    if (opts.push || opts.replace) {
      const url = new URL(key, window.location.origin), now = new URL(window.location.href);
      if (mobileMq.matches) showPane(false);                            // one column: show the filtered list
      else PANE_PARAMS.forEach(function (k) { const v = now.searchParams.get(k); if (v) url.searchParams.set(k, v); });
      setNav(false);                                                    // the drawer of narrow and medium widths
      history[opts.push ? "pushState" : "replaceState"]({}, "", url);
    }
    const inner = $(".pane-inner"), pop = $(".tagfilter-pop");
    list.innerHTML = fresh.innerHTML;
    list.scrollTop = 0;
    applyTagColors(list);
    askSubjects();
    listBusy(false);
    document.title = doc.title;
    anchorLi = cursorLi = null;
    updateSelbar();
    if (inner) markOpen(inner.dataset.message);
    const open = $(".filter-open", list);
    if (open) open.setAttribute("aria-expanded", String(!!pop && !pop.hidden));
    const side = $(".sidebar"), freshSide = doc.querySelector(".sidebar");
    if (side && freshSide) { const top = side.scrollTop; side.innerHTML = freshSide.innerHTML; side.scrollTop = top; applyTagColors(side); }
    // a search from here on keeps the filter
    const form = $("form.search"), freshForm = doc.querySelector("form.search");
    if (form && freshForm) {
      $$("input[type=hidden]", form).forEach(function (el) { el.remove(); });
      $$("input[type=hidden]", freshForm).reverse().forEach(function (el) { form.prepend(document.importNode(el, true)); });
      // the field shows this search, unless somebody typed on meanwhile
      if (field && field.value === typed) field.value = $("input[name=q]", freshForm).value;
    }
  }

  // the lists behind "Everywhere ▾" and "Relevance ▾": one at a time, a click elsewhere closes them
  document.addEventListener("click", function (ev) {
    $$("details.pick[open]").forEach(function (d) { if (!d.contains(ev.target) || ev.target.closest("a")) d.open = false; });
  });
  document.addEventListener("keydown", function (ev) {
    const open = ev.key === "Escape" && $("details.pick[open]");
    if (open) { ev.preventDefault(); ev.stopPropagation(); open.open = false; $("summary", open).focus(); }
  }, true);

  // ---------------------------------------------------------------- search
  // Suggestions while typing, the filter form, and results without loading the page again.
  // Recent searches stay in this browser, separately for every user of the app.
  function searchField() {
    const form = $("form.search"), input = form && $("input[name=q]", form);
    if (!input) return;
    const KEEP = 8, store = "ma.searches." + input.dataset.recent, off = store + ".off";
    const read = function () { try { const l = JSON.parse(localStorage.getItem(store) || "[]"); return Array.isArray(l) ? l.filter(function (x) { return typeof x === "string"; }) : []; } catch (e) { return []; } };
    const isOff = function () { try { return localStorage.getItem(off) === "1"; } catch (e) { return true; } };
    const write = function (list) { try { if (list.length) localStorage.setItem(store, JSON.stringify(list)); else localStorage.removeItem(store); } catch (e) { /* storage disabled */ } };
    const remember = function (q) {
      if (q && !isOff()) write([q].concat(read().filter(function (x) { return x !== q; })).slice(0, KEEP));
    };

    const pop = document.createElement("div");
    pop.className = "search-suggest"; pop.hidden = true;
    const rows = document.createElement("div"), foot = document.createElement("div");
    rows.id = "search-suggest"; rows.setAttribute("role", "listbox"); rows.setAttribute("aria-label", T("Vorschläge"));
    foot.className = "ss-foot";
    pop.append(rows, foot);
    form.appendChild(pop);
    input.setAttribute("role", "combobox"); input.setAttribute("aria-controls", "search-suggest");
    input.setAttribute("aria-autocomplete", "list"); input.setAttribute("aria-expanded", "false");
    let items = [], at = -1, token = 0, timer = 0, ask = null;

    const close = function () {
      clearTimeout(timer); token++; if (ask) ask.abort();
      pop.hidden = true; at = -1;
      input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant");
    };
    const mark = function (n) {
      const all = $$("[role=option]", rows);
      if (!all.length) return;
      at = n >= all.length ? -1 : n < -1 ? all.length - 1 : n;      // past the ends: back to the field
      all.forEach(function (r, i) { r.setAttribute("aria-selected", String(i === at)); });
      if (at < 0) { input.removeAttribute("aria-activedescendant"); return; }
      all[at].scrollIntoView({ block: "nearest" });
      input.setAttribute("aria-activedescendant", all[at].id);
    };

    // the word at the cursor: where it stands, and the plain word before it
    const word = function () {
      const pos = input.selectionStart === null ? input.value.length : input.selectionStart, before = input.value.slice(0, pos);
      const m = /(^|\s)(-?(?:[^\s":]+:)?(?:"[^"]*|[^\s"]*))$/.exec(before);
      if (!m) return null;                                            // behind a closed quote
      const start = pos - m[2].length, prev = /(^|\s)([^\s":-][^\s":]*)\s+$/.exec(before.slice(0, start));
      const rest = m[2].indexOf('"') < 0 ? /^\S*/.exec(input.value.slice(pos))[0].length : 0;
      return { text: input.value.slice(start, pos + rest), start: start, end: pos + rest,
        both: prev && !/^(OR|AND)$/.test(prev[2]) ? prev[2] : "", bothStart: prev ? start - prev[0].length + prev[1].length : start };
    };

    const draw = function (list) {
      items = list; at = -1;
      rows.textContent = ""; foot.textContent = "";
      list.forEach(function (s, i) {
        const row = document.createElement("div"), text = document.createElement("span"), detail = document.createElement("span");
        row.setAttribute("role", "option"); row.id = "search-suggest-" + i; row.setAttribute("aria-selected", "false");
        row.className = "ss-" + s.kind;
        text.className = "ss-text"; text.textContent = s.text;
        detail.className = "ss-detail muted"; detail.textContent = s.detail || "";
        row.append(text, detail);
        rows.appendChild(row);
      });
      const recent = list.some(function (s) { return s.kind === "recent"; });
      if (!input.value.trim()) {
        const link = function (label, run) {
          const b = document.createElement("button");
          b.type = "button"; b.className = "link"; b.textContent = label;
          b.addEventListener("click", function () { run(); input.focus(); suggest(); });
          foot.appendChild(b);
        };
        if (recent) link(T("Letzte Suchen löschen"), function () { write([]); });
        if (isOff()) link(T("Letzte Suchen merken"), function () { try { localStorage.removeItem(off); } catch (e) { /* storage disabled */ } });
        else link(T("Nicht mehr merken"), function () { write([]); try { localStorage.setItem(off, "1"); } catch (e) { /* storage disabled */ } });
      }
      pop.hidden = !list.length && !foot.childNodes.length;
      input.setAttribute("aria-expanded", String(!pop.hidden));
    };

    const suggest = async function () {
      clearTimeout(timer);
      const w = word(), all = input.value.trim(), mine = ++token;
      if (!w || (!w.text && all)) { close(); return; }
      const recent = all ? read().filter(function (q) { return q !== all && q.toLowerCase().indexOf(all.toLowerCase()) === 0; }).slice(0, 2) : read();
      const old = recent.map(function (q) { return { kind: "recent", text: q, detail: T("letzte Suche"), whole: q }; });
      if (!all && old.length) draw(old);
      if (ask) ask.abort();
      ask = new AbortController();
      let got = [];
      try {
        const p = new URLSearchParams({ t: w.text });
        if (w.both && w.text) p.set("longer", w.both + " " + w.text);
        const res = await fetch("/mail/suggest?" + p, { credentials: "same-origin", signal: ask.signal });
        if (res.ok && !res.redirected) got = (await res.json()).suggestions;
      } catch (e) { if (e.name === "AbortError") return; }
      if (mine !== token || document.activeElement !== input) return;
      const kept = at;                       // a row picked while the answer was on its way stays picked
      draw(old.concat(got));
      if (kept >= 0 && kept < old.length) mark(kept);
    };

    const run = function (q) {
      q = q.trim();
      close(); closeForm(false);
      input.value = q;
      remember(q);
      const main = mailEl();
      if (!$(".list .messages") || !main || main.dataset.special) { form.submit(); return; }
      if (mobileMq.matches) input.blur();
      const p = new URLSearchParams();
      new FormData(form).forEach(function (v, k) { if (v && k !== "q") p.set(k, v); });
      if (q) p.set("q", q); else p.delete("scope");
      showList("/mail?" + p, { push: true });
    };
    const take = function (s) {
      if (s.whole) { run(s.whole); return; }
      const w = word();
      if (!w) return;
      const start = s.both ? w.bothStart : w.start, left = input.value.slice(0, start), right = input.value.slice(w.end);
      input.value = left + s.insert + right;
      if (!s.open) { run(input.value); return; }
      const pos = (left + s.insert).length;
      input.setSelectionRange(pos, pos);
      suggest();
    };

    form.addEventListener("submit", function (ev) { ev.preventDefault(); run(input.value); });
    input.addEventListener("focus", function () { if (!input.value.trim()) suggest(); });
    input.addEventListener("click", function () { if (pop.hidden && !input.value.trim()) suggest(); });
    input.addEventListener("input", function (ev) {
      if (ev.isComposing) return;
      clearTimeout(timer); token++;
      if (at >= 0) mark(-1);                 // the marked row belongs to the text before
      if (!input.value.trim()) suggest(); else timer = setTimeout(suggest, 160);
    });
    input.addEventListener("blur", function () { setTimeout(function () { if (!pop.contains(document.activeElement) && document.activeElement !== input) close(); }, 0); });
    input.addEventListener("keydown", function (ev) {
      if (ev.isComposing) return;
      if (ev.key === "Escape" && !pop.hidden) { ev.preventDefault(); ev.stopPropagation(); close(); }
      else if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        ev.preventDefault();
        if (pop.hidden) suggest(); else mark(ev.key === "ArrowDown" ? at + 1 : at - 1);
      } else if (ev.key === "Enter" && !pop.hidden && at >= 0) { ev.preventDefault(); take(items[at]); }
    });
    pop.addEventListener("mousedown", function (ev) { ev.preventDefault(); });      // the field keeps the focus
    rows.addEventListener("click", function (ev) {
      const row = ev.target.closest("[role=option]");
      if (row) take(items[Array.prototype.indexOf.call(rows.children, row)]);
    });

    // the filter form
    const box = $(".searchfilter-pop"), open = $(".search-filter", form);
    // The button takes no focus from the pointer: on the phone the bar rearranges itself as soon as
    // something in the search has the focus, and the button would move away under the finger.
    if (open) open.addEventListener("mousedown", function (ev) { ev.preventDefault(); });
    let formToken = 0;
    function closeForm(focus) {
      formToken++;
      if (!box || box.hidden) return;
      box.hidden = true; box.textContent = "";
      open.setAttribute("aria-expanded", "false");
      if (focus) open.focus();
    }
    const day = function (d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); };
    if (!box || !open) return;
    open.addEventListener("click", async function () {
      if (!box.hidden) { closeForm(true); return; }
      close();
      const mine = ++formToken;
      let html;
      try {
        const res = await fetch("/mail/filter?" + new URLSearchParams({ q: input.value }), { credentials: "same-origin" });
        if (!res.ok || res.redirected) throw new Error("HTTP " + res.status);
        html = await res.text();
      } catch (e) { toast(T("Fehler beim Laden"), { error: true }); return; }
      if (mine !== formToken) return;
      box.innerHTML = html;
      box.hidden = false;
      open.setAttribute("aria-expanded", "true");
      const r = form.getBoundingClientRect();
      box.style.setProperty("left", Math.max(8, Math.min(r.right - box.offsetWidth, window.innerWidth - box.offsetWidth - 8)) + "px");
      box.style.setProperty("top", r.bottom + 4 + "px");
      if (mobileMq.matches) $("form", box).setAttribute("tabindex", "-1");
      (mobileMq.matches ? $("form", box) : $("input[name=from]", box)).focus();
    });
    box.addEventListener("click", function (ev) {
      const range = ev.target.closest("[data-range]"), f = $("form", box);
      if (ev.target.closest(".sf-cancel")) closeForm(true);
      else if (ev.target.closest(".sf-clear")) {
        $$("input, select", f).forEach(function (el) { if (el.type === "checkbox") el.checked = false; else el.value = ""; });
      } else if (range) {
        const now = new Date(), kind = range.dataset.range, year = now.getFullYear();
        f.elements.until.value = kind === "last" ? year - 1 + "-12-31" : "";
        f.elements.since.value = kind === "year" ? year + "-01-01" : kind === "last" ? year - 1 + "-01-01"
          : day(new Date(year, now.getMonth(), now.getDate() - Number(kind)));
      }
    });
    box.addEventListener("submit", async function (ev) {
      ev.preventDefault();
      const p = new URLSearchParams({ q: input.value }), mine = ++formToken;
      $$("input[name], select[name]", box).forEach(function (el) { p.set(el.name, el.type === "checkbox" ? (el.checked ? "1" : "") : el.value); });
      try {
        const res = await fetch("/mail/query?" + p, { credentials: "same-origin" });
        if (!res.ok || res.redirected) throw new Error("HTTP " + res.status);
        const q = (await res.json()).q;
        if (mine === formToken) run(q);
      } catch (e) { toast(T("Fehlgeschlagen"), { error: true }); }
    });
    box.addEventListener("keydown", function (ev) { if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); closeForm(true); } });
    document.addEventListener("click", function (ev) {
      if (ev.target.isConnected && !ev.target.closest(".searchfilter-pop, .search-filter")) closeForm(false);
    });
  }

  // the address of the shown list with these tags (numbers, or "none")
  function filterHref(tags) {
    const bar = $(".filter-bar"), url = new URL(bar.dataset.base, window.location.origin);
    if (tags.length) url.searchParams.set("tags", tags.join(","));
    if (tags.length > 1 && bar.dataset.match === "all") url.searchParams.set("match", "all");
    return url.pathname + url.search;
  }
  // a click on a tag: only this one – a second click takes the filter away again
  function filterByTag(id) {
    const bar = $(".filter-bar");
    if (bar) showList(filterHref(bar.dataset.tags === String(id) ? [] : [id]), { push: true });
  }

  let filterPushed = false, filterToken = 0;
  function closeTagFilter(focus) {
    const pop = $(".tagfilter-pop"), btn = $(".filter-open");
    filterToken++;
    if (!pop || pop.hidden) return;
    pop.hidden = true;
    pop.textContent = "";
    if (btn) { btn.setAttribute("aria-expanded", "false"); if (focus) btn.focus(); }
  }
  async function openTagFilter(btn) {
    const pop = $(".tagfilter-pop"), bar = $(".filter-bar");
    if (!pop || !bar) return;
    if (!pop.hidden) { closeTagFilter(true); return; }
    const url = new URL(filterHref(bar.dataset.tags ? bar.dataset.tags.split(",") : []), window.location.origin);
    const token = ++filterToken;
    let html;
    try {
      const res = await fetch("/mail/tags" + url.search, { credentials: "same-origin" });
      if (!res.ok || res.redirected) throw new Error("HTTP " + res.status);
      html = await res.text();
    } catch (e) { toast(T("Fehler beim Laden"), { error: true }); return; }
    if (token !== filterToken) return;
    pop.innerHTML = html;
    applyTagColors(pop);
    filterPushed = false;
    pop.hidden = false;
    btn = $(".filter-open") || btn;
    btn.setAttribute("aria-expanded", "true");
    const r = btn.getBoundingClientRect();
    pop.style.setProperty("left", Math.max(8, Math.min(r.left, window.innerWidth - pop.offsetWidth - 8)) + "px");
    pop.style.setProperty("top", Math.max(8, Math.min(r.bottom + 4, window.innerHeight - pop.offsetHeight - 8)) + "px");
    const first = (!mobileMq.matches && $(".tf-search", pop)) || $("input[type=checkbox]", pop);
    if (first) first.focus();
  }
  document.addEventListener("click", function (ev) {
    const btn = ev.target.closest(".filter-open");
    if (btn) { openTagFilter(btn); return; }
    if (ev.target.closest(".tf-close")) { closeTagFilter(true); return; }
    if (!ev.target.closest(".tagfilter-pop")) closeTagFilter(false);
    const link = ev.target.closest("a.tf-link");
    if (link && ev.button === 0 && !(ev.metaKey || ev.ctrlKey || ev.shiftKey)) {
      ev.preventDefault();
      showList(link.getAttribute("href"), { push: true });
    }
  });
  document.addEventListener("change", function (ev) {
    if (!ev.target.matches(".tagfilter-pop input[type=checkbox]")) return;
    const tags = $$(".tagfilter-pop input[type=checkbox]").filter(function (c) { return c.checked; })
      .map(function (c) { return c.value; });
    // ticking several tags is one step back in the browser history
    showList(filterHref(tags), filterPushed ? { replace: true } : { push: true });
    filterPushed = true;
  });
  document.addEventListener("input", function (ev) {
    if (!ev.target.matches(".tf-search")) return;
    const pop = ev.target.closest(".tag-pop"), q = tagKey(ev.target.value.trim());
    let hits = 0;
    $$(".tf-rows .tf-row", pop).forEach(function (r) {
      r.hidden = !!q && r.dataset.key.indexOf(q) < 0;
      if (!r.hidden) hits++;
    });
    const none = $(".tf-none", pop), fresh = $(".ta-new", pop);
    if (none) none.hidden = hits > 0;
    if (fresh) {      // "Tag …": a name that does not exist yet can be made here
      const name = ev.target.value.trim().replace(/\s+/g, " ");
      fresh.hidden = !name || !!assignRow(pop, name);
      $("strong", fresh).textContent = name;
    }
  });
  document.addEventListener("keydown", function (ev) {
    const pop = $(".tagfilter-pop");
    if (!pop || pop.hidden) return;
    if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); closeTagFilter(true); return; }
    if (ev.key === "Enter" && ev.target.matches(".tf-search")) {      // tick the first match
      const first = ev.target.value.trim() && $(".tf-rows .tf-row:not([hidden]) input", pop);
      if (first) { ev.preventDefault(); first.click(); }
    }
  }, true);

  // ------------------------------------------- tag several mails, or the open one (t)
  let assign = null, assignToken = 0;      // { items, rows: list rows to refresh, changed }
  function assignRow(pop, name) {
    const want = name.toLowerCase();
    return $$(".tf-row", pop).find(function (r) { return r.dataset.name === want; });
  }
  function tagFiltered() { const bar = $(".filter-bar"); return !!(bar && bar.dataset.tags); }
  function closeAssign() {
    const pop = $(".tagassign-pop");
    assignToken++;
    if (!pop || pop.hidden) return;
    const done = assign;
    pop.hidden = true;
    pop.textContent = "";
    assign = null;
    // under a filter some rows may no longer belong to the list
    if (done && done.changed && tagFiltered()) liveRefresh();
  }
  async function openAssign(anchor) {
    const pop = $(".tagassign-pop");
    if (!pop) return;
    if (!pop.hidden) { closeAssign(); return; }
    const lis = selectedItems(), one = paneItem();
    if (!lis.length && !one) return;
    const where = new URL(shownList, window.location.origin).searchParams;
    const token = ++assignToken;
    let r;
    try {
      r = await postJSON("/mail/tags/choice", { items: lis.length ? itemsFromLis(lis, true) : [one],
        tags: where.get("tags") || "", match: where.get("match") || "" });
    } catch (e) { toast(T("Fehlgeschlagen") + ": " + e.message, { error: true }); return; }
    if (token !== assignToken) return;
    assign = { changed: false, items: r.ids.map(function (id) { return { message_id: id }; }),
      rows: lis.length ? lis.map(function (li) { return li.dataset.id; }) : [String(one.message_id)] };
    pop.innerHTML = r.html;
    applyTagColors(pop);
    $$("input[data-state=some]", pop).forEach(function (c) { c.indeterminate = true; });
    pop.hidden = false;
    const box = anchor && anchor.isConnected && anchor.getBoundingClientRect();
    const at = box && box.width ? box : { left: window.innerWidth / 2 - 130, top: 120, bottom: 120 };
    const below = at.bottom + 4 + pop.offsetHeight <= window.innerHeight - 8;
    pop.style.setProperty("left", Math.max(8, Math.min(at.left, window.innerWidth - pop.offsetWidth - 8)) + "px");
    pop.style.setProperty("top", Math.max(8, below ? at.bottom + 4 : at.top - pop.offsetHeight - 4) + "px");
    if (!mobileMq.matches) $(".tf-search", pop).focus();
  }
  function tagShown(rows) {      // list rows, sidebar and the open mail
    refreshListAndSidebar(rows);
    if ($(".pane-inner")) reloadPane();
  }
  // one tag on or off all picked mails; resolves to the server's answer or null
  async function setTag(name, color, on) {
    const job = assign;
    if (!job) return null;
    let r;
    try { r = await postJSON("/mail/tags/set", { items: job.items, name: name, color: color, on: on }); }
    catch (e) { toast(T("Fehlgeschlagen") + ": " + e.message, { error: true }); return null; }
    if (!r.changed.length) {
      if (on) toast(T("Tag war schon vergeben") + ": " + r.name);
      return r;
    }
    job.changed = true;
    lastBatch = { changed: r.changed, name: r.name, color: r.color, on: r.on, rows: job.rows };
    toast(T(r.on ? "Tag vergeben" : "Tag entfernt") + ": " + r.name + (r.changed.length > 1 ? " (" + r.changed.length + ")" : ""),
          { undo: lastBatch });
    tagShown(job.rows);
    return r;
  }
  async function undoTag(done) {
    try {
      await postJSON("/mail/tags/set", { items: done.changed.map(function (id) { return { message_id: id }; }),
        name: done.name, color: done.color, on: !done.on });
    } catch (e) { toast(T("Rückgängig fehlgeschlagen") + ": " + e.message, { error: true }); return; }
    if (lastBatch === done) lastBatch = null;
    closeAssign();
    toast(T("Rückgängig gemacht"));
    // under a filter, rows that had left the list come back
    if (tagFiltered()) { liveRefresh(); if ($(".pane-inner")) reloadPane(); }
    else tagShown(done.rows);
  }
  document.addEventListener("click", async function (ev) {
    const pop = $(".tagassign-pop");
    if (!pop || pop.hidden) return;
    if (ev.target.closest(".tagassign-pop .tf-close")) { closeAssign(); return; }
    const fresh = ev.target.closest(".ta-new");
    if (fresh) {
      if (await setTag($("strong", fresh).textContent, null, true)) closeAssign();
      return;
    }
    if (!ev.target.closest(".tagassign-pop, [data-bulk=tag], .toast")) closeAssign();
  });
  document.addEventListener("change", async function (ev) {
    const box = ev.target;
    if (!box.matches(".tagassign-pop input[type=checkbox]")) return;
    const on = box.checked, before = box.dataset.state, row = box.closest(".tf-row");
    box.disabled = true;
    // by name: a tag whose last mail lost it is gone and is made again with its colour
    const ok = await setTag($(".tf-name", row).textContent, $(".dot", row).dataset.tagColor, on);
    box.disabled = false;
    if (!ok) { box.checked = before === "all"; box.indeterminate = before === "some"; return; }
    box.dataset.state = on ? "all" : "none";
    const some = $(".count", row);
    if (some) some.remove();
  });
  document.addEventListener("keydown", function (ev) {
    const pop = $(".tagassign-pop");
    if (!pop || pop.hidden) return;
    if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); closeAssign(); return; }
    if (ev.key !== "Enter" || !ev.target.matches(".tf-search")) return;
    ev.preventDefault();
    const name = ev.target.value.trim().replace(/\s+/g, " ");
    if (!name) return;
    // the tag of that name, else the first match, else a new one; Enter only ever adds
    const row = assignRow(pop, name) || $(".tf-row:not([hidden])", pop);
    setTag(row ? $(".tf-name", row).textContent : name, null, true).then(function (r) { if (r) closeAssign(); });
  }, true);

  function reloadPane() {
    const inner = $(".pane-inner");
    if (!inner) return;
    const href = "/messages/" + inner.dataset.message + "/pane?tab=" + (inner.dataset.tab || "message") +
      (inner.dataset.loc ? "&loc=" + inner.dataset.loc : "");
    return loadPane(href, inner.dataset.message, inner.dataset.tab, false);
  }

  function initFrame() {
    const frame = $(".body-frame");
    if (!frame) return;
    const fit = function () {
      try {
        const doc = frame.contentDocument;
        if (doc && doc.documentElement) {
          frame.style.height = Math.max(200, doc.documentElement.scrollHeight + 20) + "px";
        }
      } catch (e) { /* keep default height */ }
    };
    const linked = new WeakSet();
    const ready = function () {
      let doc = null;
      try { doc = frame.contentDocument; } catch (e) { return; }
      if (!doc) return;
      if (doc.location.pathname === "/go") {
        // WebKit reports no clicks from a frame without scripts: the check page has loaded in
        // the frame. Same question in the dialog, and the mail back – at its height, so nothing jumps.
        const href = doc.location.pathname + doc.location.search;
        doc.location.replace(frame.src);
        askLink(href);
        return;
      }
      fit();
      if (linked.has(doc)) return;
      linked.add(doc);
      doc.addEventListener("click", function (ev) {
        const a = ev.target.closest && ev.target.closest("a[href]");
        if (!a) return;
        if (frame.dataset.linksOff !== undefined) {
          ev.preventDefault();
          toast(T("Links sind in der Expertenansicht deaktiviert."), { link: { text: T("Einstellung"), href: "/settings?tab=display#links" } });
        } else if (a.getAttribute("href").startsWith("/go?")) {
          ev.preventDefault();
          askLink(a.getAttribute("href"));
        }
      });
    };
    frame.addEventListener("load", ready);
    ready();
  }

  // Where does this link really lead? Asked before it opens (href: /go?m=…&u=…).
  async function askLink(href) {
    let info;
    try { info = await requestJSON(href, { headers: { "Accept": "application/json" } }); }
    catch (e) { toast(T("Fehlgeschlagen") + ": " + e.message, { error: true }); return; }
    await askOpen(info);
  }

  // The question itself. True once the address was opened.
  async function askOpen(info) {
    const box = document.createDocumentFragment(), risky = info.problems.length > 0;
    const add = function (cls, text) {
      const p = document.createElement("p");
      p.className = cls; p.textContent = text;
      box.appendChild(p);
      return iconize(p);
    };
    add("go-host", (info.mail ? "✉ " : "") + info.host);
    info.problems.forEach(function (text) { add("go-problem", "⚠ " + text); });
    const code = document.createElement("code");
    code.textContent = info.url;
    add("go-url", "").appendChild(code);
    add("muted small", T("Passt die Adresse zum angeblichen Absender? Im Zweifel nicht öffnen, sondern die Seite selbst über ein Lesezeichen oder die Suche aufrufen."));
    const go = await window.maAsk({
      title: T("Dieser Link führt zu:"), body: box, danger: risky,
      ok: !info.openable ? "" : risky ? T("Trotzdem öffnen") : info.mail ? T("Mail schreiben") : T("Seite öffnen"),
      extra: T("Adresse kopieren"),
      onExtra: async function () {
        try { await navigator.clipboard.writeText(info.url); return T("Kopiert ✓"); }
        catch (e) {      // no clipboard access without https: mark the address and copy that
          const sel = window.getSelection();
          sel.selectAllChildren(code);
          return document.execCommand("copy") ? T("Kopiert ✓") : T("Adresse ist markiert");
        }
      },
    });
    if (!go || !go.ok) return false;
    const a = document.createElement("a");
    a.href = info.url;
    a.rel = "noopener noreferrer";
    if (!info.mail) a.target = "_blank";
    a.click();
    return true;
  }

  // Unsubscribe from a newsletter: always with a question that says where the request goes.
  // If one way fails, the next one is offered. True once something was asked for.
  async function unsubscribe(btn) {
    const url = "/messages/" + btn.dataset.message + "/unsubscribe";
    let info;
    try { info = await requestJSON(url + "?account=" + encodeURIComponent(btn.dataset.account), { headers: { "Accept": "application/json" } }); }
    catch (e) { toast(T("Fehlgeschlagen") + ": " + e.message, { error: true }); return false; }
    if (!info.ways.length) {
      await window.maAsk({ title: info.name, text: info.reason });
      return false;
    }
    for (const way of info.ways) {
      const body = { method: way.method, account: info.account };
      if (way.method === "web") {
        const problems = way.punycode ? [T("Achtung: Die Adresse enthält Sonderzeichen, die bekannten Buchstaben zum Verwechseln ähnlich sehen.") + " " + way.punycode] : [];
        if (!await askOpen({ url: way.url, host: way.host, mail: false, problems: problems, openable: true })) return false;
        try { await postJSON(url, body); }
        catch (e) { toast(T("Fehlgeschlagen") + ": " + e.message, { error: true }); return false; }
        return true;
      }
      const mail = way.method === "mail";
      const go = await window.maAsk({
        title: T("Newsletter abmelden:") + " " + info.name,
        text: mail
          ? T("Die App bereitet eine Mail an {address} vor. Gesendet wird sie erst, wenn du auf „Senden“ klickst.").replace("{address}", way.host)
          : T("Die App sendet deine Abmeldung an {host}. Der Absender hat diese Adresse in der Mail angegeben.").replace("{host}", way.host + (way.punycode ? " (" + way.punycode + ")" : "")),
        ok: mail ? T("Entwurf öffnen") : T("Abmeldung senden"),
      });
      if (!go || !go.ok) return false;
      btn.disabled = true;
      try {
        const r = await postJSON(url, body);
        if (r.draft) { if (mobileMq.matches) { rememberPlace(); location.assign(r.draft); } else if (!window.open(r.draft, "_blank")) location.assign(r.draft); }
        else toast(T("Abmeldung angefragt"));
        return true;
      } catch (e) {
        toast(e.message, { error: true });
      } finally { btn.disabled = false; }
    }
    return false;
  }

  // ------------------------------------------------------------- previews of attachments
  // Pictures as they are. A PDF is drawn in a frame without origin and without network
  // (previewweb.py): it gets the library and the file as messages and answers with numbers.
  const AUTO_PREVIEWS = 5,       // pictures, and as many PDF files with their first page
    PDF_PATIENCE = 30000;
  const PDF_DATA = { cMapUrl: ["cmaps/", /^[\w-]+\.bcmap$/], standardFontDataUrl: ["fonts/", /^[\w-]+\.pfb$/], wasmUrl: ["wasm/", /^[\w-]+\.wasm$/] };
  let pdfViews = [];

  async function bytesOf(url) {
    const res = await fetch(url, { credentials: "same-origin" });
    if (!res.ok) {
      let msg = "";
      try { msg = (await res.json()).detail; } catch (e) { /* no text */ }
      throw new Error(typeof msg === "string" && msg ? T(msg) : T("Vorschau nicht möglich. Du kannst den Anhang herunterladen."));
    }
    return res;
  }

  function showPdf(box, src, host) {
    const frame = document.createElement("iframe"), bar = document.createElement("div");
    const make = function (label, text) {
      const b = document.createElement("button");
      b.type = "button"; b.textContent = text; b.title = label; b.setAttribute("aria-label", label);
      return b;
    };
    const prev = make(T("Vorige Seite"), "‹"), next = make(T("Nächste Seite"), "›"), pos = document.createElement("span");
    let page = 1, pages = 0, timer = 0, sent = false;
    frame.setAttribute("sandbox", "allow-scripts");
    frame.setAttribute("loading", "lazy");
    frame.title = T("PDF-Vorschau");
    bar.className = "pdf-bar"; bar.hidden = true;
    pos.setAttribute("aria-live", "polite");
    bar.append(prev, pos, next);
    const note = document.createElement("p");
    note.className = "muted small"; note.textContent = T("Vorschau wird geladen …");
    const stop = function (text) {
      clearTimeout(timer);
      window.removeEventListener("message", onMessage);
      frame.remove(); bar.remove();       // the worker of the frame ends with it
      note.textContent = text;
      if (!note.isConnected) box.appendChild(note);
    };
    const wait = function () {
      clearTimeout(timer);
      timer = setTimeout(function () { stop(T("Das PDF braucht zu lange. Du kannst es herunterladen.")); }, PDF_PATIENCE);
    };
    const go = function (n) {
      if (n < 1 || n > pages || n === page) return;
      prev.disabled = next.disabled = true;
      wait();
      frame.contentWindow.postMessage({ type: "show", page: n }, "*");
    };
    prev.addEventListener("click", function () { go(page - 1); });
    next.addEventListener("click", function () { go(page + 1); });
    async function onMessage(ev) {
      if (!frame.isConnected || ev.source !== frame.contentWindow || !ev.data) return;
      const msg = ev.data;
      if (msg.type === "ready" && !sent) {
        sent = true;
        wait();
        try {
          const got = await Promise.all([bytesOf(host.dataset.lib), bytesOf(host.dataset.worker), bytesOf(src)]);
          const pdf = await got[2].arrayBuffer();
          const data = { type: "open", lib: await got[0].text(), worker: await got[1].text(), pdf: pdf, width: Math.max(200, box.clientWidth) };
          // the frame has no origin that could be named here; frame-src keeps it on a page of the app
          if (frame.isConnected) frame.contentWindow.postMessage(data, "*", [pdf]);
        } catch (e) { stop(e.message); }
      } else if (msg.type === "need") {
        const place = Object.prototype.hasOwnProperty.call(PDF_DATA, msg.kind) ? PDF_DATA[msg.kind] : null;
        let data = null;
        if (place && place[1].test(String(msg.file))) {
          try { data = await (await bytesOf("/static/pdfjs/" + place[0] + msg.file)).arrayBuffer(); } catch (e) { /* drawn without it */ }
        }
        if (frame.isConnected) frame.contentWindow.postMessage({ type: "data", id: Number(msg.id), data: data }, "*");
      } else if (msg.type === "page") {
        clearTimeout(timer);
        page = Number(msg.page) || 1; pages = Number(msg.pages) || 1;
        const ratio = Math.min(Math.max(Number(msg.ratio) || 1, 0.05), 5);
        frame.style.height = Math.ceil(frame.clientWidth * ratio) + "px";
        frame.dataset.ratio = ratio;
        note.remove();
        bar.hidden = pages < 2;
        prev.disabled = page <= 1; next.disabled = page >= pages;
        pos.textContent = T("Seite {n} von {total}").replace("{n}", page).replace("{total}", pages);
      } else if (msg.type === "error") {
        stop(msg.reason === "password" ? T("Das PDF ist mit einem Passwort geschützt. Bitte herunterladen und dort öffnen.")
          : T("Das PDF lässt sich nicht anzeigen. Du kannst es herunterladen."));
      }
    }
    window.addEventListener("message", onMessage);
    pdfViews.push({ frame: frame, stop: function () { clearTimeout(timer); window.removeEventListener("message", onMessage); } });
    box.append(note, bar, frame);
    frame.src = "/preview/frame";
  }
  window.maShowPdf = showPdf;          // the viewer of files in Shuttle draws a PDF the same way (dropview.js)
  window.addEventListener("resize", function () {
    pdfViews.forEach(function (v) {
      if (v.frame.isConnected && v.frame.dataset.ratio) v.frame.style.height = Math.ceil(v.frame.clientWidth * v.frame.dataset.ratio) + "px";
    });
  });

  // What can be looked at, in the order of the attachments: one entry per "Vorschau" button.
  function previewItems() {
    const host = $(".att-previews");
    return $$(".att-show").map(function (b) {
      const link = b.closest(".att") && $("a", b.closest(".att"));
      return { kind: b.dataset.kind, src: b.dataset.src, href: link ? link.getAttribute("href") : b.dataset.src,
               name: b.dataset.name, lib: host && host.dataset.lib, worker: host && host.dataset.worker };
    });
  }
  // Full screen, to leaf through – the viewer of Shuttle (dropview.js).
  function openPreview(btn) {
    const all = $$(".att-show");
    if (window.maViewFiles) window.maViewFiles(previewItems(), Math.max(all.indexOf(btn), 0));
  }
  // A small picture in the row above the text; a tap opens the viewer at this file.
  function addThumb(btn) {
    const host = $(".att-previews");
    if (!host || btn.thumb) return;
    const box = document.createElement("div");
    box.className = "att-thumb kind-" + btn.dataset.kind;
    box.setAttribute("role", "button"); box.tabIndex = 0;
    box.title = btn.dataset.name;
    box.setAttribute("aria-label", T("Ansehen") + ": " + btn.dataset.name);
    box.addEventListener("click", function () { openPreview(btn); });
    box.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); openPreview(btn); }
    });
    host.appendChild(box);
    btn.thumb = box;
    if (btn.dataset.kind === "pdf") {
      const page = document.createElement("div"), name = document.createElement("span");
      page.className = "att-thumb-page";
      name.className = "att-thumb-name"; name.textContent = "PDF · " + btn.dataset.name;
      box.append(page, name);
      showPdf(page, btn.dataset.src, host);
      return;
    }
    const img = document.createElement("img");
    img.alt = "";
    img.addEventListener("error", function () { box.hidden = true; });
    img.loading = "lazy";
    img.src = btn.dataset.src;
    box.appendChild(img);
  }

  function initPreviews() {
    pdfViews.forEach(function (v) { v.stop(); });
    pdfViews = [];
    const auto = [];
    ["image", "pdf"].forEach(function (kind) {      // each is loaded when it scrolls into view
      auto.push.apply(auto, $$('.att-show[data-auto][data-kind="' + kind + '"]').slice(0, AUTO_PREVIEWS));
    });
    // in the order of the attachments
    $$(".att-show").filter(function (b) { return auto.indexOf(b) >= 0; }).forEach(addThumb);
  }

  // The tabs of a mail scroll sideways when they do not fit; the edge fades where there are more.
  function fitTabs() {
    $$(".tabs").forEach(function (t) {
      const max = t.scrollWidth - t.clientWidth;
      t.classList.toggle("more-right", max > 2 && t.scrollLeft < max - 2);
      t.classList.toggle("more-left", max > 2 && t.scrollLeft > 2);
      if (!t.dataset.fit) {
        t.dataset.fit = "1";
        t.addEventListener("scroll", fitTabs, { passive: true });
        const on = $("a.active", t);
        if (on && max > 2) {
          const box = t.getBoundingClientRect(), tab = on.getBoundingClientRect();
          if (tab.right > box.right - 40) t.scrollLeft += tab.right - box.right + 60;      // only if it is not in view
        }
      }
    });
  }
  window.addEventListener("resize", fitTabs);

  function afterPaneLoad() {
    fitPaneBar();
    fitTabs();
    initFrame();
    initPreviews();
    applyTagColors($("#pane"));
    const inner = $(".pane-inner");
    const kept = keepUnread;
    keepUnread = null;
    if (inner && inner.dataset.markRead === "1" && inner.dataset.message !== kept) {
      // account has mark_read_on_open: true – not for the mail the user has just marked unread,
      // and never as the action that "z" takes back
      runAction("seen", [paneItem()], null, { silent: true, auto: true });
    }
  }

  function paneItem() {
    const inner = $(".pane-inner");
    return inner ? { message_id: +inner.dataset.message, location_id: inner.dataset.loc ? +inner.dataset.loc : null } : null;
  }

  // ------------------------------------------------------------- selection
  // Drag over the selection strip: every row passed gets the state of the first one.
  // Long press on a row (touch) starts the selection with that row.
  // a drag ends with a click on the strip only if it ended where it began: ignore
  // clicks for a moment instead of waiting for one that may never come (SR4 E4-05)
  let suppressHitUntil = 0, suppressRowClick = false;
  (function dragSelect() {
    let drag = null, press = null;
    const liAt = function (x, y) {
      const el = document.elementFromPoint(x, y);
      return el && el.closest && el.closest(".messages li");
    };
    document.addEventListener("pointerdown", function (ev) {
      const hit = ev.target.closest && ev.target.closest(".messages .sel-hit");
      if (hit && ev.button === 0 && !ev.shiftKey) {
        const li = hit.closest("li");
        drag = { on: !isSel(li), last: li, moved: false, x: ev.clientX };
        ev.preventDefault();   // no text selection while dragging over the rows
        return;
      }
      // a new touch: the click a long press swallows has come (or never will, when the
      // system's menu took the touch) – the next tap opens the row again (SR5 E5-12)
      if (ev.pointerType === "touch") suppressRowClick = false;
      const row = ev.target.closest && ev.target.closest(".messages a[data-pane]");
      if (row && ev.pointerType === "touch") {
        const li = row.closest("li");
        press = { x: ev.clientX, y: ev.clientY,
                  timer: setTimeout(function () {
                    press = null;
                    setSel(li, true); anchorLi = cursorLi = li; updateSelbar();
                    suppressRowClick = true;
                    if (navigator.vibrate) navigator.vibrate(15);
                  }, 500) };
      }
    });
    document.addEventListener("pointermove", function (ev) {
      if (press && Math.hypot(ev.clientX - press.x, ev.clientY - press.y) > 10) { clearTimeout(press.timer); press = null; }
      if (!drag || !(ev.buttons & 1)) return;
      const li = liAt(drag.x, ev.clientY);
      if (!li || li === drag.last || !$(".sel", li)) return;
      if (!drag.moved) { setSel(drag.last, drag.on); drag.moved = true; }
      const lis = listLis();
      const i = lis.indexOf(drag.last), j = lis.indexOf(li);
      const lo = Math.min(i, j), hi = Math.max(i, j);
      for (let x = lo; x <= hi; x++) setSel(lis[x], drag.on);
      drag.last = li;
      anchorLi = cursorLi = li;
      updateSelbar();
      ev.preventDefault();
    });
    document.addEventListener("pointerup", function () {
      if (press) { clearTimeout(press.timer); press = null; }
      if (drag && drag.moved) {
        suppressHitUntil = Date.now() + 300;   // the click that follows the drag must not toggle again
        if (selectedItems().length >= 2) showMultiSummary();
      }
      drag = null;
    });
    document.addEventListener("pointercancel", function () {
      if (press) { clearTimeout(press.timer); press = null; }
      drag = null;
    });
  })();

  function selectedItems() {
    return $$(".messages li").filter(function (li) {
      const cb = $(".sel", li);
      return cb && cb.checked;
    });
  }

  function updateSelbar() {
    const bar = $(".selbar");
    if (!bar) return;
    const n = selectedItems().length;
    bar.hidden = n === 0;
    placeToast();
    $(".selcount", bar).textContent = n + " " + T("ausgewählt");
    const cmp = $(".compare-btn", bar);
    if (cmp) cmp.hidden = n !== 2;
    $$(".messages li").forEach(function (li) {
      const cb = $(".sel", li);
      li.classList.toggle("picked", !!(cb && cb.checked));
    });
    // selection mode: every row shows its box, and a click on a row selects instead of opening
    $$(".messages").forEach(function (ul) { ul.classList.toggle("selecting", n > 0); });
    const all = $("[data-bulk=all]", bar);
    if (all) all.hidden = n === 0 || n >= listLis().length;
    if (n > 0 && !localStorage.getItem("ma.selhint")) {
      localStorage.setItem("ma.selhint", "1");
      toast(T("Tipp: Klick auf eine Zeile wählt jetzt aus, Esc beendet die Auswahl. {key}-Klick und Umschalt-Klick gehen auch.")
        .replace("{key}", /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent) ? "⌘" : LANG === "en" ? "Ctrl" : "Strg"));
    }
  }

  function listLis() { return $$(".messages li").filter(function (li) { return $(".sel", li); }); }
  function setSel(li, on) { const cb = li && $(".sel", li); if (cb) cb.checked = on; }
  function isSel(li) { const cb = li && $(".sel", li); return !!(cb && cb.checked); }
  function clearSel() { $$(".messages .sel").forEach(function (cb) { cb.checked = false; }); }
  function openLi() { return $(".messages li.selected"); }
  function selectRange(a, b) {
    const lis = listLis();
    let i = lis.indexOf(a), j = lis.indexOf(b);
    if (i < 0) i = j;
    if (i > j) { const t = i; i = j; j = t; }
    for (let x = i; x <= j; x++) setSel(lis[x], true);
  }
  // Apple Mail shows a summary instead of one message when several are selected
  function showMultiSummary() {
    const n = selectedItems().length;
    const pane = document.getElementById("pane");
    if (!pane || n < 2) return;
    paneToken++;  // drop pane responses still in flight
    pane.textContent = "";
    const div = document.createElement("div");
    div.className = "placeholder multi";
    const big = document.createElement("div");
    big.className = "multi-count";
    big.textContent = n + " " + T("Nachrichten ausgewählt");
    const hint = document.createElement("div");
    hint.className = "muted";
    hint.textContent = T("Aktionen gelten für die Auswahl");
    div.appendChild(big); div.appendChild(hint);
    pane.appendChild(div);
  }

  // whole: a conversation row stands for all its mails in that folder (SR4 C-08)
  function itemsFromLis(lis, whole) {
    return lis.map(function (li) {
      const item = { message_id: +li.dataset.id, location_id: li.dataset.loc ? +li.dataset.loc : null };
      if (whole && li.dataset.thread) item.thread = true;
      return item;
    });
  }

  // star left of the date: shown filled when flagged, clickable on writable accounts
  function setStar(li, on) {
    const star = $(".star", li);
    if (!star || star.classList.contains("static")) return;
    star.classList.toggle("on", on);
    star.setAttribute("aria-pressed", String(on));
    star.title = T(on ? "Markierung entfernen" : "Markieren");
  }

  // --------------------------------------------------------------- actions
  async function runAction(purpose, items, target, opts) {
    items = items.filter(Boolean);
    if (!items.length) return;
    let r;
    try {
      r = await postJSON("/actions", { purpose: purpose, items: items, target: target,
        // a conversation row stands for its mails that match the filter
        tags: (new URL(shownList, window.location.origin)).searchParams.get("tags") || "",
        match: (new URL(shownList, window.location.origin)).searchParams.get("match") || "" });
    } catch (e) {
      toast(T("Fehlgeschlagen") + ": " + e.message, { error: true });
      return;
    }
    const done = new Set(r.done.map(String));
    if (done.size) {
      listEpoch++;
      if (MOVES.includes(purpose)) liveSoon();     // counts in the sidebar, rows from the next page
    }
    const panelInner = $(".pane-inner");
    const paneId = panelInner && panelInner.dataset.message;
    if (MOVES.includes(purpose)) {
      let nextLi = null;
      $$(".messages li").forEach(function (li) {
        if (done.has(li.dataset.id) && li.dataset.loc) {
          if (li.classList.contains("selected")) {
            nextLi = li.nextElementSibling || li.previousElementSibling;
          }
          li.remove();
        }
      });
      if (paneId && done.has(paneId)) {
        if (nextLi && nextLi.dataset.id) {
          $("a[data-pane]", nextLi).click();
        } else {
          document.getElementById("pane").innerHTML = '<div class="placeholder">' + T("Keine Nachricht ausgewählt") + '</div>';
        }
      }
    } else {
      $$(".messages li").forEach(function (li) {
        if (!done.has(li.dataset.id)) return;
        if (purpose === "seen") li.classList.remove("unread");
        if (purpose === "unseen") li.classList.add("unread");
        if (purpose === "flag" || purpose === "unflag") setStar(li, purpose === "flag");
      });
      if (purpose === "flag" || purpose === "unflag") {
        // optimistic stars from a list click: put back what the server refused
        const bad = new Set(r.failed.map(function (f) { return String(f.message_id); }));
        $$(".messages li").forEach(function (li) { if (bad.has(li.dataset.id)) setStar(li, purpose !== "flag"); });
      }
      if (paneId && done.has(paneId) && !(opts && opts.silent)) {
        if (purpose === "unseen") keepUnread = paneId;
        reloadPane();
      }
    }
    updateSelbar();
    if (r.done.length && !(opts && opts.auto)) lastBatch = r.batch_id;
    const missing = r.failed.filter(function (f) { return f.code === "missing_folder"; });
    const failed = r.failed.filter(function (f) { return f.code !== "missing_folder"; });
    if (!(opts && opts.silent && !failed.length) && (r.done.length || failed.length)) {
      let msg = r.label + (r.done.length > 1 ? " (" + r.done.length + ")" : "") +
        (r.target && MOVES.includes(purpose) ? " → " + r.target : "");
      if (failed.length) {
        msg = (r.done.length ? msg + " · " : "") + failed.length + " " + T("fehlgeschlagen") + ": " + failed[0].error;
      }
      toast(msg, { undo: r.undoable ? r.batch_id : null, error: failed.length > 0 && !r.done.length });
    }
    if (missing.length) await offerFolder(purpose, missing, target, opts);
  }

  // No archive/junk/trash folder on the server: ask in a dialog, create it
  // (or let the user pick an existing one), then repeat the action.
  const FOLDER_DEFAULTS = {
    de: { archive: "Archiv", junk: "Spam", trash: "Papierkorb" },
    en: { archive: "Archive", junk: "Junk", trash: "Trash" },
  };
  const FOLDER_TEXT = {
    archive: { title: "Archiv-Ordner fehlt", what: "für archivierte Mails", button: "Anlegen und archivieren" },
    junk: { title: "Spam-Ordner fehlt", what: "für Spam", button: "Anlegen und verschieben" },
    trash: { title: "Papierkorb fehlt", what: "für gelöschte Mails", button: "Anlegen und verschieben" },
  };

  function askFolder(purpose, account, accountName, count) {
    const dlg = $(".folder-dialog");
    if (!dlg) return Promise.resolve(null);
    const txt = FOLDER_TEXT[purpose];
    const form = $(".fd-form", dlg);
    const input = $(".fd-name", dlg);
    const err = $(".fd-error", dlg);
    const create = $(".fd-create", dlg);
    $(".fd-title", dlg).textContent = T(txt.title);
    const p = $(".fd-text", dlg);
    p.textContent = T("Im Postfach") + " ";
    const strong = document.createElement("strong");
    strong.textContent = accountName;
    p.appendChild(strong);
    p.appendChild(document.createTextNode(" " + T("gibt es noch keinen Ordner") + " " + T(txt.what) + ". " +
      T("Soll die App ihn anlegen?") + (count > 1
        ? " " + T("Danach wird die Aktion für") + " " + count + " " + T("Mails") + " " + T("ausgeführt.") : "")));
    create.textContent = T(txt.button);
    input.value = (FOLDER_DEFAULTS[LANG] || FOLDER_DEFAULTS.de)[purpose];
    err.hidden = true;
    create.disabled = false;

    return new Promise(function (resolve) {
      let result = null;
      async function save(name, existing) {
        err.hidden = true;
        create.disabled = true;
        create.textContent = T("Wird angelegt …");
        try {
          const r = await postJSON("/accounts/" + encodeURIComponent(account) + "/special-folders",
                                   { purpose: purpose, name: name, existing: existing });
          result = { name: r.name, existing: existing };
          dlg.close();
        } catch (e) {
          err.textContent = e.message;
          err.hidden = false;
          create.disabled = false;
          create.textContent = T(txt.button);
          if (!dlg.open) dlg.showModal();
          input.focus();
        }
      }
      form.onsubmit = function (ev) {
        ev.preventDefault();
        const name = input.value.trim();
        if (name) save(name, false);
      };
      $(".fd-cancel", dlg).onclick = function () { dlg.close(); };
      $(".fd-existing", dlg).onclick = async function () {
        dlg.onclose = null;
        dlg.close();
        const picked = await chooseFolder(account);
        dlg.onclose = function () { resolve(result); };
        if (picked) { dlg.showModal(); save(picked, true); }
        else resolve(null);
      };
      dlg.onclose = function () { resolve(result); };
      dlg.showModal();
      input.select();
    });
  }

  async function offerFolder(purpose, missing, target, opts) {
    const byAccount = {};
    missing.forEach(function (f) { (byAccount[f.account] = byAccount[f.account] || []).push(f); });
    for (const account of Object.keys(byAccount)) {
      const items = byAccount[account];
      const done = await askFolder(purpose, account, items[0].account_name || account, items.length);
      if (!done) continue;
      toast(T(done.existing ? "Ordner gewählt" : "Ordner angelegt") + ": " + done.name);
      await runAction(purpose, items.map(function (f) {
        return { message_id: f.message_id, location_id: f.location_id };
      }), target, opts);
    }
  }

  async function undo(batchId) {
    if (batchId && batchId.changed) { undoTag(batchId); return; }
    if (!batchId) { toast(T("Nichts rückgängig zu machen")); return; }
    try {
      const r = await postJSON("/actions/" + batchId + "/undo", {});
      lastBatch = null;
      toast(T("Rückgängig gemacht") + (r.failed.length ? " – " + r.failed.length + " " + T("fehlgeschlagen") + ": " + r.failed[0].error : ""),
            { error: r.failed.length > 0 });
      setTimeout(function () { window.location.reload(); }, 700);
    } catch (e) {
      toast(T("Rückgängig fehlgeschlagen") + ": " + e.message, { error: true });
    }
  }

  async function chooseFolder(account) {
    const dlg = $(".move-dialog");
    if (!dlg || !account) { toast(T("Postfach unbekannt – Mail im Ordner öffnen"), { error: true }); return null; }
    const res = await fetch(new URL("/accounts/" + encodeURIComponent(account) + "/folders", window.location.origin),
                            { credentials: "same-origin" });
    const data = await res.json();
    const list = $(".folder-list", dlg);
    const filter = $(".folder-filter", dlg);
    function render() {
      const f = filter.value.toLowerCase();
      list.textContent = "";
      data.folders.filter(function (n) { return n.toLowerCase().includes(f); }).forEach(function (n) {
        const li = document.createElement("li");
        const b = document.createElement("button");
        b.type = "submit"; b.value = n;
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        svg.setAttribute("class", "ficon"); svg.setAttribute("aria-hidden", "true");
        const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
        use.setAttribute("href", "#fi-" + ((data.roles || {})[n] || "folder"));
        svg.appendChild(use); b.appendChild(svg);
        b.appendChild(document.createTextNode(n));
        li.appendChild(b); list.appendChild(li);
      });
    }
    filter.value = ""; render();
    filter.oninput = render;
    return new Promise(function (resolve) {
      dlg.onclose = function () { resolve(dlg.returnValue && dlg.returnValue !== "cancel" ? dlg.returnValue : null); };
      dlg.returnValue = "";
      dlg.showModal();
      filter.focus();
    });
  }

  async function act(purpose, scope) {
    // scope: "selection" (list checkboxes) or "pane" (open message)
    let items, account;
    if (scope === "selection") {
      const lis = selectedItems();
      items = itemsFromLis(lis, true);
      const accounts = new Set(lis.map(function (li) { return li.dataset.account; }));
      account = accounts.size === 1 ? lis[0].dataset.account : null;
      if (purpose === "move" && accounts.size !== 1) {
        toast(T("Verschieben geht nur innerhalb eines Postfachs"), { error: true });
        return;
      }
    } else {
      const inner = $(".pane-inner");
      if (!inner) return;
      if (inner.dataset.writable !== "1") { toast(T("Postfach ist nur lesend"), { error: true }); return; }
      items = [paneItem()];
      // the open mail is a conversation row: the action is for the whole
      // conversation, as from the selection strip (SR5 C5-07)
      const row = $('.messages li[data-id="' + items[0].message_id + '"]');
      if (row && row.dataset.thread) items[0].thread = true;
      account = inner.dataset.account;
    }
    let target = null;
    if (purpose === "move") {
      target = await chooseFolder(account);
      if (!target) return;
    }
    return runAction(purpose, items, target);
  }

  // ------------------------------------- drafts and outbox stay current
  // Drafts open in their own tab. When one is deleted or sent there, this
  // list would still show it: reload when another tab signals a change
  // (localStorage event) or when the page becomes visible / is restored.
  if (document.querySelector("main[data-special]")) {
    let shown = Date.now();
    const reload = function () { window.location.reload(); };
    window.addEventListener("storage", function (ev) { if (ev.key === "ma:drafts") reload(); });
    window.addEventListener("pageshow", function (ev) { if (ev.persisted) reload(); });
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden && Date.now() - shown > 1000) reload();
      shown = Date.now();
    });
    // mail on its way: the outbox follows it until it is sent
    if ($(".items li.state-queued, .items li.state-sending")) {
      let before = null;
      setInterval(async function () {
        if (document.hidden) return;
        try {
          const res = await fetch("/mail/stamp", { credentials: "same-origin", headers: { "X-Background": "1" } });
          if (!res.ok) return;
          const stamp = (await res.json()).outbox;
          if (before !== null && stamp !== before) reload();
          before = stamp;
        } catch (e) { /* offline – try again later */ }
      }, 3000);
    }
  }

  // ------------------------------------------------ folder management
  // Right click (desktop) or a long press (phone) on a folder or a mailbox
  // name opens a small menu: new folder, rename, delete.
  const ctx = $(".ctx-menu");
  let pressTimer = null, pressFired = false;
  function closeCtx() { if (ctx) { ctx.hidden = true; ctx.textContent = ""; } }
  // a view or group above the mailboxes: hide it (shown again under Settings → Display)
  async function hideSide(key) {
    try {
      await postJSON("/settings/sidebar", { item: key });
    } catch (e) { toast(e.message, { error: true }); return; }
    $$('.sidebar [data-side="' + key + '"]').forEach(function (el) { el.remove(); });
    if (key === "uploads") {          // no upload button and no dropping files either
      $$("form.upload").forEach(function (el) { el.remove(); });
      const main = $("main[data-upload]");
      if (main) main.removeAttribute("data-upload");
    }
    toast(T("Ausgeblendet – wieder einblenden unter Einstellungen → Darstellung → Seitenleiste"));
  }
  function menuItems(target) {
    const side = target.closest(".sidebar [data-side]");
    if (side) return [{ label: T("In der Seitenleiste ausblenden"), run: function () { hideSide(side.dataset.side); } }];
    const group = target.closest(".acc-group");
    if (!group) return null;
    const account = group.dataset.account, writable = group.dataset.writable === "1";
    if (!writable) return [{ label: T("Postfach ist nur lesend – keine Änderungen"), disabled: true }];
    if (target.matches(".account")) return [{ label: T("Neuer Ordner …"), run: function () { folderNew(account, null, ""); } }];
    const id = target.dataset.folderId, label = target.dataset.label;
    const items = [{ label: T("Neuer Unterordner …"), run: function () { folderNew(account, id, label); } }];
    if (!target.dataset.system && !target.dataset.noselect) {
      items.push({ label: T("Umbenennen …"), run: function () { folderRename(id, label); } });
      items.push({ label: T("Löschen …"), danger: true, run: function () { folderDelete(id, label); } });
    } else if (target.dataset.canEmpty) {
      items.push({ label: T("Papierkorb leeren …"), danger: true, run: function () { emptyTrash(id); } });
    } else if (target.dataset.system) {
      items.push({ label: T("Systemordner – nicht umbenennbar"), disabled: true });
    }
    return items;
  }
  function openCtx(target, x, y) {
    const items = menuItems(target);
    if (!ctx || !items) return false;
    ctx.textContent = "";
    items.forEach(function (it) {
      const b = document.createElement("button");
      b.type = "button"; b.setAttribute("role", "menuitem"); b.textContent = it.label;
      if (it.disabled) b.disabled = true;
      if (it.danger) b.className = "danger";
      if (it.run) b.addEventListener("click", function () { closeCtx(); it.run(); });
      ctx.appendChild(b);
    });
    ctx.hidden = false;
    ctx.style.setProperty("left", Math.min(x, window.innerWidth - ctx.offsetWidth - 8) + "px");
    ctx.style.setProperty("top", Math.min(y, window.innerHeight - ctx.offsetHeight - 8) + "px");
    const first = ctx.querySelector("button:not([disabled])");
    if (first) first.focus();
    return true;
  }
  const CTX_TARGET = ".sidebar .acc-group .account, .sidebar .acc-group [data-folder-id], " +
    ".sidebar a[data-side], .sidebar [data-side] > .account";
  document.addEventListener("contextmenu", function (ev) {
    const t = ev.target.closest(CTX_TARGET);
    if (t && openCtx(t, ev.clientX, ev.clientY)) ev.preventDefault();
  });
  document.addEventListener("touchstart", function (ev) {
    const t = ev.target.closest(CTX_TARGET);
    if (!t) return;
    pressFired = false;
    const touch = ev.touches[0], x = touch.clientX, y = touch.clientY;
    clearTimeout(pressTimer);
    pressTimer = setTimeout(function () { pressFired = openCtx(t, x, y); }, 550);
  }, { passive: true });
  ["touchend", "touchmove", "touchcancel"].forEach(function (n) {
    document.addEventListener(n, function () { clearTimeout(pressTimer); }, { passive: true });
  });
  document.addEventListener("click", function (ev) {
    if (pressFired && ev.target.closest(CTX_TARGET)) { ev.preventDefault(); ev.stopPropagation(); pressFired = false; return; }
    if (ctx && !ctx.hidden && !ev.target.closest(".ctx-menu")) closeCtx();
  }, true);
  document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") closeCtx(); });

  async function folderCall(url, body) {
    const res = await fetch(url, { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "Accept": "application/json" }, body: JSON.stringify(body) });
    let data = {};
    try { data = await res.json(); } catch (e) { /* not JSON */ }
    if (res.status === 401 && (data.reauth || data.login)) { window.location.href = data.reauth || data.login; return null; }
    if (!data.ok && !data.error) data.error = "HTTP " + res.status;
    return data;
  }
  async function folderNew(account, parentId, parentLabel) {
    const a = await window.maAsk({ title: parentId ? T("Neuer Unterordner in") + " „" + parentLabel + "“" : T("Neuer Ordner"),
                            text: T("Der Ordner wird auf dem Mailserver angelegt und ist auch in anderen Mailprogrammen sichtbar."),
                            value: "", ok: T("Anlegen") });
    if (!a || !a.value) return;
    const d = await folderCall("/accounts/" + encodeURIComponent(account) + "/folders/new", { name: a.value, parent_id: parentId });
    if (!d) return;
    if (!d.ok) { toast(T("Fehlgeschlagen") + ": " + d.error, { error: true }); return; }
    toast(T("Ordner angelegt") + ": " + d.result);
    refreshListAndSidebar([]);
  }
  async function folderRename(id, label) {
    const a = await window.maAsk({ title: T("Ordner umbenennen"), value: label, ok: T("Umbenennen"),
                            text: T("Unterordner werden mit umbenannt. Andere Mailprogramme zeigen den neuen Namen nach dem nächsten Abgleich.") });
    if (!a || !a.value || a.value === label) return;
    const d = await folderCall("/folders/" + id + "/rename", { name: a.value });
    if (!d) return;
    if (!d.ok) { toast(T("Fehlgeschlagen") + ": " + d.error, { error: true }); return; }
    toast(T("Umbenannt in") + " " + d.result);
    refreshListAndSidebar([]);
  }
  async function folderDelete(id, label, mode) {
    if (!mode) {
      const a = await window.maAsk({ title: T("Ordner löschen") + ": „" + label + "“",
                              text: T("Der Ordner wird auf dem Mailserver gelöscht. Das lässt sich nicht rückgängig machen."),
                              ok: T("Löschen"), danger: true });
      if (!a) return;
    }
    const d = await folderCall("/folders/" + id + "/delete", { mode: mode || "" });
    if (!d) return;
    if (!d.ok && d.code === "not_empty") {
      const a = await window.maAsk({ title: T("Ordner ist nicht leer"),
        text: d.count + " " + T("Mail(s) liegen noch darin.") + (d.gmail ? " " + T("In diesem Postfach ist der Ordner ein Label: Du kannst auch nur das Label entfernen – die Mails bleiben in „Alle Nachrichten“.") : ""),
        ok: T("In den Papierkorb verschieben und löschen"), danger: true, extra: d.gmail ? T("Nur Label entfernen") : null });
      if (!a) return;
      return folderDelete(id, label, a.extra ? "keep" : "trash");
    }
    if (!d.ok) { toast(T("Fehlgeschlagen") + ": " + d.error, { error: true }); return; }
    toast(T("Ordner gelöscht") + (d.result.moved ? " · " + d.result.moved + " " + T("Mail(s) im Papierkorb") : ""));
    if (new URLSearchParams(window.location.search).get("folder") === String(id)) { window.location.href = "/mail?view=inbox"; return; }
    refreshListAndSidebar([]);
  }

  // ------------------------------------------------- put deleted mails back
  function mails(n) { return n === 1 ? T("1 Mail") : T("{n} Mails").replace("{n}", count(n)); }
  async function restoreMails(items) {
    if (!items.length) return;
    const list = new URL(shownList, window.location.origin).searchParams;
    const what = { items: items, tags: list.get("tags") || "", match: list.get("match") || "" };
    let plan;
    try { plan = await postJSON("/restore/plan", what); }
    catch (e) { toast(T("Fehlgeschlagen") + ": " + e.message, { error: true }); return; }
    const reasons = plan.blocked.map(function (b) { return b.reason + (b.count > 1 ? " (" + count(b.count) + ")" : ""); }).join(" · ");
    if (!plan.count) { toast(T("Wiederherstellen geht nicht:") + " " + reasons, { error: true }); return; }
    const body = document.createElement("div");
    function line(text) { const p = document.createElement("p"); p.textContent = text; body.appendChild(p); }
    line(T("Postfach") + ": " + plan.accounts.join(", "));
    let select = null;
    if (plan.folders.length) {
      const label = document.createElement("label");
      label.textContent = T("Ordner");
      select = document.createElement("select");
      if (!plan.folder_id) select.add(new Option(T("Jede Mail in ihren früheren Ordner"), ""));
      plan.folders.forEach(function (f) { select.add(new Option(f.label, f.id, false, f.id === plan.folder_id)); });
      label.appendChild(select);
      body.appendChild(label);
    } else { line(T("Jede Mail in ihren früheren Ordner")); }
    line(T("Die App legt die gespeicherte Kopie wieder auf den Mailserver. Sie erscheint dann auch in anderen Mailprogrammen."));
    if (reasons) line(T("Nicht dabei:") + " " + reasons);
    const a = await window.maAsk({ title: plan.count === 1 ? T("Mail wiederherstellen?") : T("{n} Mails wiederherstellen?").replace("{n}", count(plan.count)),
                                   body: body, ok: T("Wiederherstellen") });
    if (!a) return;
    let job;
    try {
      job = await postJSON("/restore", { items: plan.ids.map(function (id) { return { message_id: id }; }),
                                         folder: select && select.value ? Number(select.value) : null });
      while (job.running) {
        toast(T("Wird wiederhergestellt …") + (job.total > 1 ? " " + T("{n} von {total}").replace("{n}", count(job.done.length)).replace("{total}", count(job.total)) : ""));
        await new Promise(function (r) { setTimeout(r, 500); });
        job = await requestJSON("/restore/" + job.id, { headers: { "X-Background": "1" } });
      }
    } catch (e) { toast(T("Fehlgeschlagen") + ": " + e.message, { error: true }); return; }
    const done = new Set(job.done.map(String));
    if (done.size) listEpoch++;
    if (list.get("view") === "deleted") $$(".messages li").forEach(function (li) { if (done.has(li.dataset.id)) li.remove(); });
    clearSel();
    updateSelbar();
    const inner = $(".pane-inner");
    if (inner && done.has(inner.dataset.message)) reloadPane();
    refreshListAndSidebar([]);
    const bad = job.failed.map(function (f) { return f.reason + (f.count > 1 ? " (" + count(f.count) + ")" : ""); }).join(" · ");
    if (!done.size) { toast(T("Nicht wiederhergestellt:") + " " + bad, { error: true }); return; }
    const one = job.folders.length === 1 ? job.folders[0] : null;
    toast(T("Wiederhergestellt") + ": " + (done.size > 1 ? mails(done.size) + (one ? " → " : "") : "") + (one ? one.label : "") +
      (bad ? " · " + T("Nicht wiederhergestellt:") + " " + bad : ""),
      { link: one ? { href: "/mail?folder=" + one.id + (done.size === 1 ? "&msg=" + job.done[0] : ""), text: T("Anzeigen") } : null });
  }

  // ------------------------------------------------- empty the trash
  function count(n) { return n.toLocaleString(LANG); }
  async function emptyTrash(id) {
    let info;
    try { info = await (await fetch("/folders/" + id + "/empty", { credentials: "same-origin" })).json(); }
    catch (e) { toast(e.message, { error: true }); return; }
    if (!info.ok) { toast(info.error || T("Fehlgeschlagen"), { error: true }); return; }
    const here = "/mail?folder=" + id;
    if (info.job && info.job.running) { window.location.href = here; return; }
    if (!info.count) { toast(info.large ? T("Hier liegen nur sehr große Mails, von denen die App keine vollständige Kopie hat. Sie bleiben liegen.") : T("Der Papierkorb ist leer.")); return; }
    const facts = document.createElement("div");
    [T("Postfach") + ": " + info.account, T("Ordner") + ": " + info.folder,
      T("Die Mails verschwinden vom Mailserver und damit auch aus anderen Mailprogrammen. Das lässt sich nicht rückgängig machen."),
      T("In der App bleiben Kopien unter „Auf Server gelöscht“."),
      info.large ? T("Sehr große Mails, von denen die App keine vollständige Kopie hat, bleiben liegen:") + " " + count(info.large) : ""
    ].forEach(function (line) {
      if (!line) return;
      const p = document.createElement("p"); p.textContent = line; facts.appendChild(p);
    });
    const a = await window.maAsk({ title: info.count === 1 ? T("1 Mail endgültig löschen?") : T("{n} Mails endgültig löschen?").replace("{n}", count(info.count)),
                                   body: facts, ok: T("Papierkorb leeren"), danger: true });
    if (!a) return;
    const d = await folderCall("/folders/" + id + "/empty", { up_to: info.up_to });
    if (!d) return;
    if (!d.ok) { toast(T("Fehlgeschlagen") + ": " + d.error, { error: true }); return; }
    window.location.href = here;
  }
  document.addEventListener("click", function (ev) {
    const b = ev.target.closest(".empty-trash");
    if (b) emptyTrash(b.dataset.folder);
  });
  (function () {
    const run = $(".trash-run[data-running]");
    if (!run) return;
    const text = run.querySelector(".trash-text"), bar = run.querySelector("progress");
    async function follow() {
      try {
        const res = await fetch("/folders/" + run.dataset.folder + "/empty", { credentials: "same-origin", headers: { "X-Background": "1" } });
        const d = await res.json();
        if (!d.ok || !d.job || !d.job.running) { window.location.reload(); return; }
        bar.value = d.job.done;
        text.textContent = T("Papierkorb wird geleert …") + " " + T("{n} von {total}").replace("{n}", count(d.job.done)).replace("{total}", count(d.job.total));
      } catch (e) { /* offline – try again */ }
      setTimeout(follow, 1000);
    }
    setTimeout(follow, 500);
  })();

  // ------------------------------------------------- AI provider form
  document.addEventListener("change", function (ev) {
    const sel = ev.target.closest(".ai-kind");
    if (!sel) return;
    const opt = sel.selectedOptions[0];
    const form = sel.closest("form");
    form.base_url.value = opt.dataset.base || "";
    if (!form.id || !form.id.value) form.model.value = opt.dataset.model || "";
  });
  document.addEventListener("click", async function (ev) {
    const btn = ev.target.closest(".ai-test");
    if (!btn) return;
    const form = btn.closest("form");
    const out = form.querySelector(".ai-test-result");
    btn.disabled = true; out.hidden = false; out.textContent = T("Prüfe …"); out.className = "ai-test-result small muted";
    try {
      const res = await fetch("/settings/ai/providers/test", { method: "POST", body: new FormData(form), credentials: "same-origin" });
      const d = await res.json();
      if (d.ok) {
        const list = form.querySelector("datalist");
        list.textContent = "";
        d.models.forEach(function (m) { const o = document.createElement("option"); o.value = m; list.appendChild(o); });
        out.textContent = "✓ " + T("Verbindung ok") + " – " + d.models.length + " " + T("Modelle verfügbar");
        out.className = "ai-test-result small ok";
      } else {
        out.textContent = T("Fehlgeschlagen") + ": " + (d.error || res.status);
        out.className = "ai-test-result small bad";
      }
    } catch (e) {
      out.textContent = T("Fehlgeschlagen") + ": " + e.message; out.className = "ai-test-result small bad";
    } finally { btn.disabled = false; }
  });
  document.addEventListener("submit", function (ev) {
    const f = ev.target.closest(".ask-form");
    if (!f) return;
    const b = f.querySelector(".ask-btn"), w = f.querySelector(".ask-wait");
    if (b) b.disabled = true;
    if (w) w.hidden = false;
  });

  // ---------------------------------------------------- tag colour popover
  let popTag = null;
  function closeColorPop() {
    const pop = $(".color-pop");
    if (pop) pop.hidden = true;
    popTag = null;
  }
  async function setTagColor(id, color) {
    closeColorPop();
    try { await postJSON("/tags/" + id, { color: color }); }
    catch (e) { toast(T("Fehlgeschlagen") + ": " + e.message, { error: true }); return; }
    // every place the tag shows: list rows, open mail, sidebar
    refreshListAndSidebar($$(".messages li.msg").map(function (li) { return li.dataset.id; }));
    if ($(".pane-inner")) reloadPane();
  }
  function openColorPop(btn) {
    const pop = $(".color-pop");
    if (!pop) return;
    if (popTag === btn.dataset.tagId && !pop.hidden) { closeColorPop(); return; }
    popTag = btn.dataset.tagId;
    const box = $(".cp-swatches", pop);
    box.textContent = "";
    pop.dataset.palette.split(",").forEach(function (c) {
      const b = document.createElement("button");
      b.type = "button"; b.className = "cp-swatch" + (c === btn.dataset.color ? " on" : "");
      b.dataset.color = c; b.title = c; b.setAttribute("aria-label", c);
      b.style.setProperty("--acc", c);
      box.appendChild(b);
    });
    $(".cp-custom", pop).value = btn.dataset.color || "#888888";
    const r = btn.getBoundingClientRect();
    pop.hidden = false;
    pop.style.setProperty("left", Math.min(r.left, window.innerWidth - pop.offsetWidth - 8) + "px");
    pop.style.setProperty("top", Math.min(r.bottom + 4, window.innerHeight - pop.offsetHeight - 8) + "px");
    const first = $(".cp-swatch.on", pop) || $(".cp-swatch", pop);
    if (first) first.focus();
  }
  document.addEventListener("click", function (ev) {
    const btn = ev.target.closest(".tag-color");
    if (btn) { ev.preventDefault(); openColorPop(btn); return; }
    const pop = $(".color-pop");
    if (!pop || pop.hidden) return;
    const sw = ev.target.closest(".cp-swatch");
    if (sw) { setTagColor(popTag, sw.dataset.color); return; }
    if (ev.target.closest(".cp-auto")) { setTagColor(popTag, "auto"); return; }
    if (!ev.target.closest(".color-pop")) closeColorPop();
  });
  document.addEventListener("change", function (ev) {
    if (ev.target.matches(".cp-custom") && popTag) setTagColor(popTag, ev.target.value);
  });
  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape" && popTag) closeColorPop();
  }, true);

  // the menus of the reading pane's bar (Weiterleiten ▾, ⋯): one open at a time, closed by a
  // click elsewhere, by choosing an entry or by Escape
  document.addEventListener("click", function (ev) {
    $$(".pb-menu[open]").forEach(function (d) {
      if (!d.contains(ev.target) || ev.target.closest(".pb-pop a, .pb-pop button")) d.open = false;
    });
  });
  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape") $$(".pb-menu[open]").forEach(function (d) { d.open = false; });
  });
  // a menu opens to the left of its button; where the bar has wrapped and the button sits
  // at the left edge (narrow screens), it opens to the right instead
  document.addEventListener("toggle", function (ev) {
    var d = ev.target;
    if (!d.classList || !d.classList.contains("pb-menu") || !d.open) return;
    d.classList.remove("pb-left");
    var pop = d.querySelector(".pb-pop");
    if (pop && pop.getBoundingClientRect().left < 4) d.classList.add("pb-left");
  }, true);

  // ---------------------------------------------------------------- events
  document.addEventListener("click", async function (ev) {
    const t = ev.target;
    const star = t.closest(".messages .star[role=button]");
    if (star) {
      ev.preventDefault();  // a click on the star flags, it does not open the mail
      const li = star.closest("li");
      const on = !star.classList.contains("on");
      setStar(li, on);
      await runAction(on ? "flag" : "unflag", itemsFromLis([li]), null, { silent: true });
      const inner = $(".pane-inner");   // the open mail shows the flag too
      if (inner && inner.dataset.message === li.dataset.id) reloadPane();
      return;
    }
    // a tag in the list or in the open mail filters the current view. Not in the list on
    // phones (too small to hit safely) and not while selecting: there the row is meant.
    const tagHit = t.closest(".messages .tag[data-tag-id], .tagbar .tag-name");
    if (tagHit && ev.button === 0 && !(ev.metaKey || ev.ctrlKey || ev.shiftKey) &&
        (tagHit.matches(".tag-name") || !(mobileMq.matches || t.closest(".messages.selecting")))) {
      ev.preventDefault();
      filterByTag(tagHit.dataset.tagId);
      return;
    }
    const remote = t.closest("button.load-remote");
    if (remote) {
      const frame = $(".body-frame");
      if (frame) frame.src = remote.dataset.src;
      remote.closest(".notice").remove();
      return;
    }
    const paneAct = t.closest(".pane-bar [data-act]");
    if (paneAct) { if (!paneAct.disabled) act(paneAct.dataset.act, "pane"); return; }
    const back = t.closest(".restore-mail");
    if (back) { restoreMails([{ message_id: Number(back.dataset.message) }]); return; }
    const bulk = t.closest(".selbar [data-bulk]");
    if (bulk) {
      if (bulk.dataset.bulk === "compare") {
        const ids = selectedItems().map(function (li) { return li.dataset.id; });
        if (ids.length === 2) window.location.href = "/compare?a=" + ids[0] + "&b=" + ids[1];
        return;
      }
      if (bulk.dataset.bulk === "tag") { openAssign(bulk); return; }
      if (bulk.dataset.bulk === "all") {
        listLis().forEach(function (li) { setSel(li, true); });
        updateSelbar(); showMultiSummary();
        return;
      }
      if (bulk.dataset.bulk === "clear") {
        $$(".messages .sel").forEach(function (cb) { cb.checked = false; });
        updateSelbar();
      } else {
        if (bulk.dataset.bulk === "restore") {
          restoreMails(selectedItems().map(function (li) { return { message_id: Number(li.dataset.id), thread: !!li.dataset.thread }; }));
          return;
        }
        act(bulk.dataset.bulk, "selection");
      }
      return;
    }
    const opBtn = t.closest(".ai-opinion-btn");
    if (opBtn) {
      opBtn.disabled = true;
      const wait = opBtn.closest(".ai-opinion").querySelector(".ai-op-wait");
      if (wait) wait.hidden = false;
      try {
        const r = await postJSON("/messages/" + opBtn.dataset.message + "/ai-opinion", {});
        if (!r.ok) throw new Error(r.error || "?");
      } catch (e) {
        toast(T("Fehlgeschlagen") + ": " + e.message, { error: true });
        opBtn.disabled = false; if (wait) wait.hidden = true;
        return;
      }
      reloadPane();
      refreshListAndSidebar([opBtn.dataset.message]);
      return;
    }
    const addContact = t.closest(".add-contact");
    if (addContact) {
      const domain = addContact.dataset.domain;
      if (domain && !await window.maAsk({ title: T("Ganze Domain aufnehmen:") + " " + domain,
        text: addContact.dataset.freemail !== undefined
          ? T("Hier kann sich jeder eine Adresse holen. Tags sagen dann nur, woher eine Mail kommt, nicht, dass du den Absender kennst. Neue Adressen kommen nicht von selbst ins Adressbuch.")
          : T("Neue Adressen von dort kommen von selbst ins Adressbuch, wenn ihre Mail bestätigt ist. Das kannst du beim Kontakt abschalten."),
        ok: T("Aufnehmen") })) return;
      addContact.disabled = true;
      try {
        const r = await postJSON("/messages/" + addContact.dataset.message + "/contact", domain ? { domain: true } : {});
        toast(T("Ins Adressbuch übernommen") + (r.mode === "learn" ? " · " + T("Erwartung wird bei der nächsten bestätigten Mail gelernt") : ""));
      } catch (e) { toast(T("Fehlgeschlagen") + ": " + e.message, { error: true }); addContact.disabled = false; return; }
      reloadPane();
      refreshListAndSidebar([addContact.dataset.message]);
      return;
    }
    const show = t.closest(".att-show");
    if (show) { openPreview(show); return; }
    const unsub = t.closest(".unsubscribe");
    if (unsub) {
      if (await unsubscribe(unsub)) { if ($(".newsletters")) location.reload(); else reloadPane(); }
      return;
    }
    const tagRemove = t.closest(".tag-remove");
    if (tagRemove) {
      const inner = $(".pane-inner");
      await postJSON("/messages/" + inner.dataset.message + "/tags/" + tagRemove.dataset.tagId + "/remove", {});
      reloadPane();
      refreshListAndSidebar([inner.dataset.message]);
      return;
    }
    const save = t.closest(".save-search");
    if (save) {
      const saved = await window.maAsk({ title: T("Suche speichern"), text: T("Unter diesem Namen steht sie in der Seitenleiste."),
        value: save.dataset.query, ok: T("Speichern"),
        check: async function (name) {
          if (!name) return T("Bitte einen Namen eingeben.");
          await postJSON("/searches", { name: name, query: save.dataset.query });
        } });
      if (saved) window.location.reload();
      return;
    }
    const del = t.closest(".del-search");
    if (del) {
      const gone = await window.maAsk({ title: T("Gespeicherte Suche löschen?"), text: "„" + del.dataset.name + "“",
        ok: T("Löschen"), danger: true,
        check: async function () { await postJSON("/searches/" + del.dataset.id + "/delete", {}); } });
      if (gone) window.location.reload();
      return;
    }
    if (t.matches(".messages .sel-hit")) {   // the wide strip left of the row toggles its box
      ev.preventDefault();
      if (Date.now() < suppressHitUntil) { suppressHitUntil = 0; return; }
      const li = t.closest("li");
      if (ev.shiftKey && anchorLi && anchorLi !== li) selectRange(anchorLi, li);
      else setSel(li, !isSel(li));
      anchorLi = cursorLi = li;
      updateSelbar();
      if (selectedItems().length >= 2) showMultiSummary();
      return;
    }
    const modeLink = t.closest(".messages.selecting a[data-pane]");
    if (modeLink && ev.button === 0 && !(ev.metaKey || ev.ctrlKey)) {
      ev.preventDefault();
      if (suppressRowClick) { suppressRowClick = false; return; }
      const li = modeLink.closest("li");
      if (ev.shiftKey && anchorLi && anchorLi !== li) selectRange(anchorLi, li);
      else setSel(li, !isSel(li));
      anchorLi = cursorLi = li;
      updateSelbar();
      if (selectedItems().length >= 2) showMultiSummary();
      return;
    }
    if (t.matches(".messages .sel")) {
      const li = t.closest("li");
      if (ev.shiftKey && anchorLi && anchorLi !== li) selectRange(anchorLi, li);
      anchorLi = cursorLi = li;
      updateSelbar();
      return;
    }
    const rowLink = t.closest(".messages a[data-pane]");
    if (rowLink && ev.button === 0 && (ev.metaKey || ev.ctrlKey || ev.shiftKey)) {
      // Cmd/Ctrl-click toggles, Shift-click selects a range (like Apple Mail)
      ev.preventDefault();
      const li = rowLink.closest("li");
      const open = openLi();
      if (!selectedItems().length && open) setSel(open, true);
      if (ev.shiftKey) {
        if (!(ev.metaKey || ev.ctrlKey)) clearSel();
        selectRange(anchorLi || open || li, li);
        cursorLi = li;
      } else {
        setSel(li, !isSel(li));
        anchorLi = cursorLi = li;
      }
      updateSelbar();
      const picked = selectedItems();
      if (picked.length >= 2) showMultiSummary();
      else if (picked.length === 1) {
        clearSel(); updateSelbar();
        $("a[data-pane]", picked[0]).click();
      }
      return;
    }
    if (rowLink && ev.button === 0) {
      clearSel(); updateSelbar();
      anchorLi = cursorLi = rowLink.closest("li");
    }
    const link = t.closest("a[data-pane]");
    if (!link || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.button !== 0) return;
    ev.preventDefault();
    const href = link.dataset.pane;
    const tab = link.dataset.tab || new URL(href, location.href).searchParams.get("tab") || "message";
    loadPane(href, link.dataset.id, tab, true);
  });

  document.addEventListener("submit", async function (ev) {
    const tagForm = ev.target.closest("form.tag-add");
    if (tagForm) {
      ev.preventDefault();
      const name = tagForm.elements.tag.value.trim();
      const inner = $(".pane-inner");
      if (name && inner) {
        try { await postJSON("/messages/" + inner.dataset.message + "/tags", { name: name }); }
        catch (e) { toast("Tag: " + e.message, { error: true }); return; }
        reloadPane();
        refreshListAndSidebar([inner.dataset.message]);
      }
      return;
    }
    const form = ev.target.closest("form.js-pane-post");
    if (!form) return;
    ev.preventDefault();
    const btn = $("button", form);
    if (btn) { btn.disabled = true; btn.textContent = T("Prüfe …"); }
    const res = await fetch(new URL(form.action, window.location.origin), { method: "POST", credentials: "same-origin" });
    const pane = document.getElementById("pane");
    if (pane && res.ok) { pane.innerHTML = await res.text(); afterPaneLoad(); }
    else if (btn) { btn.disabled = false; btn.textContent = T("Fehler – erneut versuchen"); }
  });

  // "Nicht mehr anzeigen" on the line above encrypted mail (back under Settings → Display → Notices)
  document.addEventListener("click", async function (ev) {
    const btn = ev.target.closest(".hint-hide");
    if (!btn) return;
    const line = btn.closest("[data-hint]");
    btn.disabled = true;
    try {
      const res = await fetch("/settings/encryption/hint", { method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "Accept": "application/json" },
        body: JSON.stringify({ hide: true }) });
      if (res.ok && line) line.remove();
      else btn.disabled = false;
    } catch (e) { btn.disabled = false; }
  });

  // ------------------------------------------------- narrow screens (phone)
  const mobileMq = window.matchMedia("(max-width: 760px)");
  function mailEl() { return $("main.mail"); }
  function showPane(on) {
    const m = mailEl();
    if (m) m.classList.toggle("show-pane", on);
  }
  function backToList() {
    const url = new URL(window.location.href);
    showPane(false);
    url.searchParams.delete("msg"); url.searchParams.delete("tab"); url.searchParams.delete("loc");
    url.searchParams.delete("out"); url.searchParams.delete("draft");
    history.replaceState(null, "", url.pathname + url.search);
  }
  // Where the mailboxes are a drawer (narrow and medium widths), the closed drawer is not a
  // place the Tab key stops at.
  const drawerMq = window.matchMedia("(max-width: 1100px)");
  function drawerState() {
    const m = mailEl(), side = $(".sidebar");
    if (!m || !side) return;
    side.inert = drawerMq.matches && !m.classList.contains("nav-open");
  }
  drawerState();
  if (drawerMq.addEventListener) drawerMq.addEventListener("change", drawerState);
  document.addEventListener("keydown", function (ev) {
    if (ev.key !== "Escape") return;
    const m = mailEl(), nav = $("#topnav");
    if (m && m.classList.contains("nav-open")) { setNav(false); const b = $(".nav-toggle"); if (b) b.focus(); }
    if (nav && nav.classList.contains("open")) { nav.classList.remove("open"); const b = $(".more-toggle"); if (b) { b.setAttribute("aria-expanded", "false"); b.focus(); } }
  });
  function setNav(open) {
    const m = mailEl();
    if (!m) return;
    m.classList.toggle("nav-open", open);
    drawerState();
    const bd = $(".nav-backdrop");
    if (bd) bd.hidden = !open;
    const btn = $(".nav-toggle");
    if (btn) btn.setAttribute("aria-expanded", String(open));
  }
  // Narrow screens write in this tab instead of a new one (every mail would leave a tab behind
  // that the app cannot close); compose.js comes back to the list after sending.
  function rememberPlace() {
    const url = new URL(window.location.href);
    ["msg", "tab", "loc", "out", "draft"].forEach(function (k) { url.searchParams.delete(k); });
    try { sessionStorage.setItem("ma:back", url.pathname + url.search); } catch (e) { /* private mode */ }
  }
  document.addEventListener("click", function (ev) {
    const a = ev.target.closest && ev.target.closest('a[target="_blank"][href^="/compose"]');
    if (a && mobileMq.matches) { rememberPlace(); a.removeAttribute("target"); }
    else if (a) { try { sessionStorage.removeItem("ma:back"); } catch (e) { /* private mode */ } }
  }, true);
  document.addEventListener("click", function (ev) {
    if (ev.target.closest(".pane-back")) { ev.preventDefault(); backToList(); return; }
    if (ev.target.closest(".go-back")) { history.back(); return; }
    if (ev.target.closest(".nav-toggle")) { setNav(!(mailEl() && mailEl().classList.contains("nav-open"))); return; }
    if (ev.target.closest(".nav-backdrop")) setNav(false);
  });
  // Swipe right on the open message: back to the list. Swipe right from the
  // left edge of the list: open the mailboxes; swipe left: close them.
  let touch = null;
  document.addEventListener("touchstart", function (ev) {
    if (!mobileMq.matches || ev.touches.length !== 1) { touch = null; return; }
    const t = ev.touches[0];
    touch = { x: t.clientX, y: t.clientY, time: Date.now(),
              inPane: !!ev.target.closest(".pane"), inNav: !!ev.target.closest(".sidebar"),
              scroller: ev.target.closest("pre, .tabs, table.grid, .body-frame") };
  }, { passive: true });
  document.addEventListener("touchend", function (ev) {
    if (!touch || touch.scroller) { touch = null; return; }
    const t = ev.changedTouches[0];
    const dx = t.clientX - touch.x, dy = t.clientY - touch.y;
    const quick = Date.now() - touch.time < 600;
    const start = touch;
    touch = null;
    if (!quick || Math.abs(dx) < 70 || Math.abs(dy) > Math.abs(dx) * 0.6) return;
    const m = mailEl();
    if (!m) return;
    if (m.classList.contains("nav-open")) { if (dx < 0) setNav(false); return; }
    if (dx > 0 && start.inPane && m.classList.contains("show-pane")) backToList();
    else if (dx > 0 && start.x < 30 && !m.classList.contains("show-pane")) setNav(true);
  }, { passive: true });

  searchField();

  window.addEventListener("popstate", function () {
    closeTagFilter(false);
    if ($(".filter-bar") && listKey(window.location.href) !== shownList) showList(window.location.href, {});
    const url = new URL(window.location.href);
    const id = url.searchParams.get("msg");
    if (!id) showPane(false);
    if (id) {
      const tab = url.searchParams.get("tab") || "message";
      const loc = url.searchParams.get("loc");
      loadPane("/messages/" + id + "/pane?tab=" + tab + (loc ? "&loc=" + loc : ""), id, tab, false);
    }
  });

  // ------------------------------------------------------------- keyboard
  document.addEventListener("keydown", function (ev) {
    if (ev.target.closest && ev.target.closest("input, textarea, select, [contenteditable]")) return;   // editor keys stay in the editor
    if ($("dialog[open]")) return;
    if ((ev.metaKey || ev.ctrlKey) && !ev.altKey && ev.key.toLowerCase() === "a" && listLis().length) {
      ev.preventDefault();   // Cmd/Ctrl+A: select all messages on this page
      listLis().forEach(function (li) { setSel(li, true); });
      updateSelbar(); showMultiSummary();
      return;
    }
    if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
    const k = ev.key;
    // keys of one character can be switched off (Settings → Display): arrows, Esc and Delete stay
    if (document.documentElement.classList.contains("no-keys") && k.length === 1) return;
    if (k === "Escape" && selectedItems().length) {
      clearSel(); updateSelbar();
      const open = openLi();
      if (open) $("a[data-pane]", open).click();
      return;
    }
    if (ev.shiftKey && ["ArrowDown", "ArrowUp", "J", "K"].includes(k)) {
      // Shift+Arrow extends the selection from the anchor
      const lis = listLis();
      if (!lis.length) return;
      ev.preventDefault();
      const start = cursorLi || openLi() || lis[0];
      if (!anchorLi) anchorLi = start;
      const down = k === "ArrowDown" || k === "J";
      const idx = lis.indexOf(start);
      const next = lis[Math.max(0, Math.min(lis.length - 1, idx + (down ? 1 : -1)))];
      clearSel();
      selectRange(anchorLi, next);
      cursorLi = next;
      next.scrollIntoView({ block: "nearest" });
      updateSelbar(); showMultiSummary();
      return;
    }
    const items = $$(".messages a[data-id]");
    const cur = items.findIndex(function (a) { return a.closest("li").classList.contains("selected"); });
    if (["j", "k", "ArrowDown", "ArrowUp"].includes(k)) {
      const next = (k === "j" || k === "ArrowDown") ? cur + 1 : cur - 1;
      if (next < 0 || next >= items.length) return;
      ev.preventDefault();
      items[next].click();
      items[next].scrollIntoView({ block: "nearest" });
      return;
    }
    const scope = selectedItems().length ? "selection" : "pane";
    const inner = $(".pane-inner");
    const map = { "e": "archive", "!": "junk", "#": "trash", "Delete": "trash", "Backspace": "trash", "v": "move" };
    if (map[k]) { ev.preventDefault(); act(map[k], scope); return; }
    if (k === "u" && inner) { ev.preventDefault(); act(inner.dataset.seen === "1" ? "unseen" : "seen", scope); return; }
    if (k === "s" && inner) { ev.preventDefault(); act(inner.dataset.flagged === "1" ? "unflag" : "flag", scope); return; }
    if (k === "t") {
      ev.preventDefault();
      openAssign(selectedItems().length ? $(".selbar [data-bulk=tag]") : $(".tagbar"));
      return;
    }
    if (k === "z") { ev.preventDefault(); undo(lastBatch); return; }
    if (k === "x" && cur >= 0) {
      const cb = $(".sel", items[cur].closest("li"));
      if (cb) { cb.checked = !cb.checked; updateSelbar(); }
      return;
    }
    if (k === "?") { ev.preventDefault(); window.location.href = "/help"; return; }
    const composeLink = { "r": ".pane-bar a.reply", "a": ".pane-bar a.reply-all", "f": ".pane-bar a.forward" }[k];
    if (composeLink && inner && $(composeLink, inner)) { ev.preventDefault(); window.open($(composeLink, inner).href, "_blank", "noopener"); return; }
    const newMail = $("a.compose-link");      // next to the menu, not inside .topnav
    if (k === "n" && newMail) { ev.preventDefault(); window.open(newMail.getAttribute("href"), "_blank", "noopener"); return; }
    if (k === "/") { const s = $(".search input[type=search]"); if (s) { ev.preventDefault(); s.focus(); s.select(); } }
  });

  // --------------------------------------------------------------- upload
  function showUploadResult(zone, data) {
    zone.hidden = false;
    zone.classList.add("result");
    zone.textContent = "";
    const box = document.createElement("div");
    box.className = "upload-result";
    const h = document.createElement("strong");
    h.textContent = data.count ? data.count + " " + T("Mail(s) übernommen, einige Dateien nicht:") : T("Nichts übernommen:");
    box.appendChild(h);
    const ul = document.createElement("ul");
    data.errors.forEach(function (e) { const li = document.createElement("li"); li.textContent = e; ul.appendChild(li); });
    box.appendChild(ul);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "primary";
    btn.textContent = data.count ? T("Ergebnis öffnen") : T("Schließen");
    btn.addEventListener("click", function () {
      if (data.count) window.location.href = data.url;
      else { zone.hidden = true; zone.classList.remove("result"); }
    });
    box.appendChild(btn);
    zone.appendChild(box);
  }

  async function uploadFiles(files) {
    const list = Array.from(files).filter(function (f) { return f.size > 0; });
    if (!list.length) return;
    const fd = new FormData();
    list.forEach(function (f) { fd.append("files", f, f.name); });
    const zone = $(".dropzone");
    if (zone) { zone.hidden = false; zone.classList.remove("result"); zone.textContent = list.length + " " + T("Datei(en) werden analysiert …"); }
    let res;
    try {
      res = await fetch(new URL("/upload", window.location.origin),
        { method: "POST", body: fd, credentials: "same-origin", headers: { "Accept": "application/json" } });
    } catch (e) {
      if (zone) zone.textContent = T("Upload fehlgeschlagen");
      return;
    }
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (data && data.errors && data.errors.length) { if (zone) showUploadResult(zone, data); return; }
    if (res.ok && data) { window.location.href = data.url; return; }
    if (zone) zone.textContent = T("Upload fehlgeschlagen") + " (" + res.status + ")";
  }

  function looksLikeMail(text) {
    const head = text.replace(/^[\s﻿]+/, "").slice(0, 4000).split(/\r?\n/).slice(0, 60);
    if (!head.length || !/^[!-9;-~]+:/.test(head[0])) return false;
    return head.some(function (l) { return /^(from|received|subject|message-id|return-path|date|dkim-signature|authentication-results):/i.test(l); });
  }

  function uploadText(text) {
    uploadFiles([new File([text], T("eingefügt") + ".eml", { type: "message/rfc822" })]);
  }

  document.addEventListener("change", function (ev) {
    if (ev.target.matches(".upload input[type=file], .drop-input")) uploadFiles(ev.target.files);
  });

  document.addEventListener("click", function (ev) {
    if (!ev.target.matches(".paste-submit")) return;
    const ta = $(".paste-source");
    if (!ta || !ta.value.trim()) return;
    const bad = $(".paste-error");
    bad.hidden = looksLikeMail(ta.value);
    if (!bad.hidden) { bad.textContent = T("Das sieht nicht nach dem Quelltext einer Mail aus – er beginnt mit Kopfzeilen wie „Received:“ oder „From:“."); return; }
    uploadText(ta.value);
  });

  // Paste anywhere on the mail page (not into a text field): mail source or files.
  document.addEventListener("paste", function (ev) {
    if (!$("[data-upload]")) return;
    const t = ev.target;
    if (t && t.closest && t.closest("input, textarea, select, [contenteditable]")) return;
    const dt = ev.clipboardData;
    if (!dt) return;
    if (dt.files && dt.files.length) { ev.preventDefault(); uploadFiles(dt.files); return; }
    const text = dt.getData("text/plain");
    if (text && looksLikeMail(text)) { ev.preventDefault(); uploadText(text); }
  });

  // ------------------------------------------- Settings: tabs and autosave
  function settingsPage() {
    if (!document.querySelector("form.autosave")) return;
    const show = function (tab) {
      document.querySelectorAll(".settings-panel").forEach(function (p) { p.hidden = p.dataset.panel !== tab; });
      document.querySelectorAll("[data-settings-tab]").forEach(function (a) { a.classList.toggle("active", a.dataset.settingsTab === tab); });
      const url = new URL(window.location.href);
      url.searchParams.set("tab", tab);
      url.searchParams.delete("saved"); url.searchParams.delete("error");
      history.replaceState(null, "", url.pathname + url.search);
    };
    if ($(".settings-wide")) document.addEventListener("click", function (ev) {
      const a = ev.target.closest("[data-settings-tab]");
      if (!a) return;
      ev.preventDefault();
      show(a.dataset.settingsTab);
    });
    const state = $(".save-state");
    const say = function (text, cls) {
      if (!state) return;
      state.textContent = text;
      state.className = "save-state " + (cls || "muted");
    };
    (function refocus() {
      let want = null;
      try { want = JSON.parse(sessionStorage.getItem("ma-refocus") || "null"); sessionStorage.removeItem("ma-refocus"); }
      catch (e) { want = null; }
      if (!want || !want.name) return;
      let sel = '[name="' + CSS.escape(want.name) + '"]';
      if (want.value !== null && want.value !== undefined) sel += '[value="' + CSS.escape(String(want.value)) + '"]';
      const el = document.querySelector(sel);
      if (!el) return;
      if (typeof want.y === "number") window.scrollTo(0, want.y);
      el.focus({ preventScroll: true });
    })();
    const timers = new WeakMap();
    let pending = Promise.resolve();
    function save(form, field) { pending = send(form, field); return pending; }
    // A form that acts on what the page shows (data-after-save) waits for a save still under way.
    document.querySelectorAll("form[data-after-save]").forEach(function (form) {
      form.addEventListener("submit", function (ev) {
        ev.preventDefault();
        pending.then(function () { form.submit(); });
      });
    });
    async function send(form, field) {
      say(T("Speichere …"));
      try {
        const body = field && field.type === "submit" ? new FormData(form, field) : new FormData(form);
        const res = await fetch(form.action, { method: "POST", body: body, credentials: "same-origin",
                                               headers: { "Accept": "application/json" } });
        let data = {};
        try { data = await res.json(); } catch (e) { /* not JSON */ }
        if (res.status === 401 && data.reauth) { window.location.href = data.reauth; return; }
        if (!res.ok || !data.ok) {
          say(T("Nicht gespeichert:") + " " + (data.error || res.status), "bad");
          if (field) field.classList.add("invalid");
          return;
        }
        form.querySelectorAll(".invalid").forEach(function (el) { el.classList.remove("invalid"); });
        if (field && field.dataset.clear) {
          // a secret is never shown again: the field empties and says that one is stored
          if (field.value && field.dataset.saved) field.placeholder = field.dataset.saved;
          field.value = "";
        }
        if (field && field.dataset.reload) {
          // the page reloads with the new look; the focus comes back to the same field,
          // so a keyboard user can go on with the arrow keys (SR6 E6-06)
          try {
            sessionStorage.setItem("ma-refocus", JSON.stringify({
              name: field.name || "", value: field.type === "radio" || field.type === "submit" ? field.value : null,
              y: window.scrollY }));
          } catch (e) { /* storage off: plain reload */ }
          window.location.reload();
          return;
        }
        if (field && field.name === "app_name" && $(".brand-name")) {
          $(".brand-name").textContent = field.value.trim() || field.placeholder;
        }
        say(T("Gespeichert") + " ✓", "ok");
        const row = field && field.closest && field.closest(".setting-row");
        if (row) { row.classList.remove("just-saved"); void row.offsetWidth; row.classList.add("just-saved"); }
      } catch (e) {
        say(T("Nicht gespeichert:") + " " + T("Verbindung fehlgeschlagen"), "bad");
      }
    }
    document.querySelectorAll("form.autosave").forEach(function (form) {
      form.addEventListener("submit", function (ev) { ev.preventDefault(); save(form, ev.submitter); });
      form.addEventListener("change", function (ev) {
        clearTimeout(timers.get(form));
        const el = ev.target;
        if (el.type === "color") {   // own colour picked: select the "custom" choice next to it
          const own = form.querySelector("input[name=color][value=custom]");
          if (own) own.checked = true;
        }
        if (el.checkValidity && !el.checkValidity()) {   // browser explains it in the UI language
          el.classList.add("invalid");
          say(T("Nicht gespeichert:") + " " + el.validationMessage, "bad");
          return;
        }
        save(form, el);
      });
      form.addEventListener("input", function (ev) {
        const el = ev.target;
        if (!el.matches("input[type=number], input[type=text], input:not([type])")) return;
        clearTimeout(timers.get(form));
        timers.set(form, setTimeout(function () { if (el.checkValidity()) save(form, el); }, 900));
      });
    });
  }
  settingsPage();

  // Rows with data-dep="name", "name=value" or "name=!value" are greyed out while that field is off.
  // Their values are still sent (nothing is disabled), so saving never loses a setting.
  function settingsDeps() {
    const rows = document.querySelectorAll("[data-dep]");
    if (!rows.length) return;
    const update = function () {
      rows.forEach(function (row) {
        const scope = row.closest("form") || document;
        const spec = row.dataset.dep, eq = spec.indexOf("=");
        const name = eq < 0 ? spec : spec.slice(0, eq), want = eq < 0 ? null : spec.slice(eq + 1);
        const el = scope.querySelector('[name="' + name + '"]') || document.querySelector('[name="' + name + '"]');
        if (!el) return;
        let value;
        if (el.type === "checkbox") value = el.checked ? "on" : "";
        else if (el.type === "radio") {
          const c = (el.form || document).querySelector('[name="' + name + '"]:checked');
          value = c ? c.value : "";
        } else value = el.value;
        const on = want === null ? !!value : (want[0] === "!" ? value !== want.slice(1) : value === want);
        row.classList.toggle("dep-off", !on);
        row.querySelectorAll("input, select, textarea, button").forEach(function (x) {
          if (on) x.removeAttribute("tabindex"); else x.tabIndex = -1;
        });
      });
    };
    document.addEventListener("change", update);
    update();
  }
  settingsDeps();

  // ------------------------------------------------- forms that save with a button
  // Most switches of the settings save at once; some pages save with a button (security,
  // notifications, AI, users, brands, a mailbox). There a bar stands at the bottom as soon as
  // something was changed: it names the section and offers "Save" and "Discard". A form that
  // was changed as well and is not the one being saved keeps its values over the reload
  // (never a password), so that it can be saved next.
  (function saveBar() {
    // not where something new is being set up: there the button at the end is the next step
    const forms = $$("form").filter(function (f) { return f.dataset.saveBar !== "off" && $("button.save[type=submit]", f); });
    if (!forms.length) return;
    const KEY = "ma:unsaved:" + location.pathname;
    let dirty = [], bar = null;
    const nameOf = function (form) {
      if (form.dataset.saveName) return form.dataset.saveName;
      let el = form;
      while (el && el !== document.body) {          // the heading before the form: the section it belongs to
        for (let p = el.previousElementSibling; p; p = p.previousElementSibling) {
          if (p.matches("h1, h2, h3")) return p.textContent.trim().replace(/^\d+\.\s*/, "");
        }
        el = el.parentElement;
      }
      const h = $("h3, legend", form);
      return h ? h.textContent.trim() : "";
    };
    const fields = function (form) {
      return $$("input, select, textarea", form).filter(function (f) {
        return f.name && !["password", "hidden", "file", "submit", "button"].includes(f.type);
      });
    };
    const keep = function (except) {
      const out = {};
      dirty.forEach(function (form) {
        if (form === except) return;
        const i = forms.indexOf(form);
        out[i] = fields(form).map(function (f) { return f.type === "checkbox" || f.type === "radio" ? f.checked : f.value; });
      });
      try {
        if (Object.keys(out).length) sessionStorage.setItem(KEY, JSON.stringify(out)); else sessionStorage.removeItem(KEY);
      } catch (e) { /* private mode */ }
    };
    const show = function () {
      const form = dirty[dirty.length - 1];
      if (!form) { if (bar) bar.hidden = true; document.body.classList.remove("has-savebar"); return; }
      if (!bar) {
        bar = document.createElement("div");
        bar.className = "savebar"; bar.setAttribute("role", "status");
        const text = document.createElement("span"), drop = document.createElement("button"), save = document.createElement("button");
        text.className = "savebar-text";
        drop.type = "button"; drop.className = "savebar-drop"; drop.textContent = T("Verwerfen");
        save.type = "button"; save.className = "primary savebar-save"; save.textContent = T("Speichern");
        bar.append(text, drop, save);
        document.body.appendChild(bar);
        drop.addEventListener("click", function () {
          const f = dirty.pop();
          f.reset();
          f.dispatchEvent(new Event("change", { bubbles: true }));      // rows that depend on a switch follow
          dirty = dirty.filter(function (x) { return x !== f; });
          keep(null); show();
        });
        save.addEventListener("click", function () {
          const f = dirty[dirty.length - 1];
          if (f.requestSubmit) f.requestSubmit($("button.save[type=submit]", f)); else f.submit();
        });
      }
      const name = nameOf(form), more = dirty.length - 1;
      $(".savebar-text", bar).textContent = (name ? name + ": " : "") + T("ungespeicherte Änderungen") +
        (more ? " · " + T("danach noch {n}").replace("{n}", more) : "");
      bar.hidden = false;
      document.body.classList.add("has-savebar");
    };
    const mark = function (form) {
      dirty = dirty.filter(function (x) { return x !== form; });
      dirty.push(form);
      show();
    };
    forms.forEach(function (form) {
      const changed = function (ev) { if (ev.isTrusted !== false || ev.type === "input") mark(form); };
      form.addEventListener("input", changed);
      form.addEventListener("change", function (ev) { if (ev.isTrusted) mark(form); });
      form.addEventListener("submit", function () { setTimeout(function () { keep(form); }, 0); });
    });
    // what was changed in another form before the last save
    try {
      const kept = JSON.parse(sessionStorage.getItem(KEY) || "null");
      sessionStorage.removeItem(KEY);
      Object.keys(kept || {}).forEach(function (i) {
        const form = forms[i], all = form ? fields(form) : [];
        if (!form || all.length !== kept[i].length) return;
        all.forEach(function (f, n) {
          if (f.type === "checkbox" || f.type === "radio") f.checked = !!kept[i][n]; else f.value = kept[i][n];
        });
        form.dispatchEvent(new Event("change", { bubbles: true }));
        mark(form);
      });
    } catch (e) { /* nothing kept */ }
  })();

  // ------------------------------------------------- Settings → mailbox form
  function accountForm() {
    const form = $(".acc-form");
    if (!form) return;
    const sync = function () {
      const sel = form.querySelector("input[name=preset]:checked");
      const key = sel ? sel.value : "";
      const hint = $(".provider-hint");
      if (hint) hint.textContent = sel ? sel.dataset.hint || "" : T("Gib unten die E-Mail-Adresse ein – der Anbieter wird meist automatisch erkannt.");
      const server = $(".server-fields");
      if (server) server.hidden = !sel || key !== "";
      const smtp = $(".smtp-fields");   // own server: SMTP details needed, presets bring them along
      if (smtp) smtp.hidden = !sel || key !== "";
    };
    form.addEventListener("change", sync);
    sync();
    // Saving takes a moment (server check): a second click must not send the form again –
    // that set up the same mailbox twice. Back in the browser history the form works again.
    form.addEventListener("submit", function (ev) {
      if (form.dataset.sending) { ev.preventDefault(); return; }
      form.dataset.sending = "1";
      form.setAttribute("aria-busy", "true");
      setTimeout(ready, 20000);        // no answer (connection lost): it can be sent again
    });
    const ready = function () { delete form.dataset.sending; form.removeAttribute("aria-busy"); };
    window.addEventListener("pageshow", ready);
    // Pick the provider from the address – unless one was chosen by hand.
    let chosen = !!form.account_id.value;
    form.addEventListener("change", function (ev) { if (ev.target.name === "preset") chosen = true; });
    if (form.username) form.username.addEventListener("change", async function () {
      if (chosen || !/@.+\./.test(form.username.value)) return;
      try {
        const res = await fetch("/settings/accounts/detect?address=" + encodeURIComponent(form.username.value), { credentials: "same-origin" });
        const d = await res.json();
        const hint = $(".provider-hint");
        if (d.preset !== undefined) {
          const tile = form.querySelector("input[name=preset][value='" + d.preset + "']");
          if (tile) { tile.checked = true; sync(); }
        } else if (d.host) {
          form.querySelector("input[name=preset][value='']").checked = true;
          form.host.value = d.host; form.port.value = d.port; form.tls.value = d.tls;
          sync();
          if (hint) hint.textContent = T("Server aus dem DNS der Domain ermittelt – bitte prüfen.");
        } else {
          // nothing known for this address: show the fields for the server instead of
          // failing on "save" (D8-01)
          form.querySelector("input[name=preset][value='']").checked = true;
          sync();
          if (hint) hint.textContent = T("Für diese Adresse kennt die App keinen Anbieter – trage bitte den IMAP-Server ein. Du findest ihn in der Hilfe deines Anbieters.");
        }
      } catch (e) { /* keep manual choice */ }
    });
    const btn = $(".acc-test");
    const out = $(".acc-test-result");
    if (btn && out) btn.addEventListener("click", async function () {
      btn.disabled = true;
      out.textContent = T("Prüfe …");
      try {
        const res = await fetch("/settings/accounts/test", { method: "POST", body: new FormData(form), credentials: "same-origin" });
        const data = await res.json();
        if (data.reauth) { window.location.href = data.reauth; return; }
        out.textContent = "IMAP: " + (data.imap || "?") + (data.smtp ? " · SMTP: " + data.smtp : "");
        out.className = "acc-test-result " + (data.ok ? "ok" : "bad");
      } catch (e) {
        out.textContent = T("Fehler – erneut versuchen");
      } finally { btn.disabled = false; }
    });
  }
  accountForm();

  // Top bar: icons with text as long as everything fits and the search keeps some width,
  // otherwise icons only – all of them, never some.
  const SEARCH_MIN = 190;
  function fitNav() {
    const bar = $(".topbar"), root = document.documentElement;
    if (!bar || !$(".topnav", bar)) return;
    const search = $(".search", bar);
    root.classList.remove("nav-icons");
    const tight = !mobileMq.matches &&
      (bar.scrollWidth > bar.clientWidth || !!search && search.offsetWidth < SEARCH_MIN);
    root.classList.toggle("nav-icons", tight);
    try { if (tight) sessionStorage.setItem("ma.navicons", window.innerWidth); else sessionStorage.removeItem("ma.navicons"); }
    catch (e) { /* storage disabled */ }
  }
  fitNav();
  window.addEventListener("resize", fitNav);

  // The buttons of the open mail, by the same rule: all with text or all as icons. Measured on
  // the reading pane, which also changes with the layout.
  function fitPaneBar() {
    const pane = $("#pane"), bar = $(".pane-bar", pane || document);
    if (!pane || !bar) return;
    pane.classList.remove("bar-icons");
    bar.style.flexWrap = "nowrap";
    const tight = mobileMq.matches || bar.scrollWidth > bar.clientWidth;
    bar.style.flexWrap = "";
    pane.classList.toggle("bar-icons", tight);
  }
  fitPaneBar();
  if ($("#pane") && window.ResizeObserver) {
    let last = 0;
    new ResizeObserver(function (all) {
      const w = Math.round(all[0].contentRect.width);
      if (w !== last) { last = w; fitPaneBar(); }
    }).observe($("#pane"));
  }

  // Status page: the backup section fetches itself again – every few seconds while something
  // runs or is asked for, else once a minute; never in a hidden tab, never while a dialog is
  // open or text in it is selected. The requests do not keep the session alive (X-Background).
  // If it cannot be fetched for a while, the page says how old what it shows is.
  (function () {
    if (!document.getElementById("backup-part")) return;
    const FAST = 5000, SLOW = 60000, STALE_FAST = 30000, STALE_SLOW = 180000;
    let last = Date.now(), why = "", timer = null, busy = false;
    const part = function () { return document.getElementById("backup-part"); };
    const fast = function () { const el = part(); return !!el && el.dataset.busy === "1"; };
    function plan() { clearTimeout(timer); timer = setTimeout(load, fast() ? FAST : SLOW); }
    function quiet() {
      if (document.querySelector("dialog[open]")) return true;
      const sel = window.getSelection();
      return !!sel && !sel.isCollapsed && !!part() && part().contains(sel.anchorNode);
    }
    function dot(el) {
      const d = document.getElementById("backup-dot");
      if (!d || !el.dataset.dot) return;
      d.className = "nav-dot nd-" + el.dataset.dot + (el.dataset.busy === "1" ? " busy" : "");
      d.textContent = el.dataset.dotSign || "";
      if (Number(el.dataset.dotN) > 0) {
        const n = document.createElement("span");
        n.className = "nd-n";
        n.textContent = el.dataset.dotN;
        d.appendChild(n);
      }
      const link = document.getElementById("status-link");
      if (link && el.dataset.dotTitle) link.title = el.dataset.dotTitle;
    }
    function mark() {
      const el = part();
      if (!el) return;
      const stale = Date.now() - last > (fast() ? STALE_FAST : STALE_SLOW);
      el.classList.toggle("stale", stale);
      const note = document.getElementById("backup-stale");
      if (note) {
        note.hidden = !stale;
        const text = note.querySelector(".why");
        if (text) text.textContent = why === "auth" ? el.dataset.whyAuth : (why === "net" ? el.dataset.whyNet : "");
      }
      const d = document.getElementById("backup-dot");
      if (d) d.classList.toggle("nd-stale", stale);
    }
    async function load() {
      if (busy || document.hidden) return;         // a hidden tab waits; coming back fetches at once
      if (quiet()) { plan(); return; }
      busy = true;
      try {
        const res = await fetch("/status/backup", { credentials: "same-origin", redirect: "manual",
                                                    headers: { "X-Background": "1" } });
        if (res.status === 200) {
          const box = document.createElement("template");
          box.innerHTML = (await res.text()).trim();
          const next = box.content.firstElementChild;
          const cur = part();
          if (next && next.id === "backup-part" && cur && !quiet()) {
            const open = Array.prototype.map.call(cur.querySelectorAll("details"), function (d) { return d.open; });
            Array.prototype.forEach.call(next.querySelectorAll("details"), function (d, i) { if (open[i]) d.open = true; });
            cur.replaceWith(next);
            dot(next);
            last = Date.now();
            why = "";
          }
        } else {
          why = (res.type === "opaqueredirect" || res.status === 401 || res.status === 403) ? "auth" : "net";
        }
      } catch (e) { why = "net"; }
      finally { busy = false; mark(); plan(); }
    }
    document.addEventListener("click", function (ev) {
      if (ev.target.closest("#backup-part [data-reload]")) location.reload();
    });
    document.addEventListener("visibilitychange", function () { if (!document.hidden) load(); });
    setInterval(mark, 5000);
    plan();
  })();

  // Address book on a phone: the filters behind one button
  document.addEventListener("click", function (ev) {
    const btn = ev.target.closest(".ab-filter-toggle");
    if (!btn) return;
    const box = document.getElementById(btn.getAttribute("aria-controls"));
    if (!box) return;
    const open = !box.classList.contains("open");
    box.classList.toggle("open", open);
    btn.setAttribute("aria-expanded", open ? "true" : "false");
  });

  // Phone header: the links behind "⋯"
  document.addEventListener("click", function (ev) {
    const nav = $("#topnav");
    const btn = $(".more-toggle");
    if (!nav || !btn) return;
    if (ev.target.closest(".more-toggle")) {
      const open = !nav.classList.contains("open");
      nav.classList.toggle("open", open);
      btn.setAttribute("aria-expanded", open ? "true" : "false");
    } else if (!ev.target.closest("#topnav")) {
      nav.classList.remove("open");
      btn.setAttribute("aria-expanded", "false");
    }
  });

  // Export of a private key: put the suggested passphrase into both fields.
  document.addEventListener("click", function (ev) {
    const b = ev.target.closest && ev.target.closest("[data-fill-pass]");
    if (!b) return;
    const box = b.closest("details") || document;
    box.querySelectorAll('form input[type="password"]').forEach(function (i) { i.value = b.dataset.fillPass; });
    const first = box.querySelector('form input[type="password"]');
    if (first) first.focus();
  });

  let dragDepth = 0;
  document.addEventListener("dragenter", function (ev) {
    if (!$("[data-upload]") || !ev.dataTransfer.types.includes("Files")) return;
    dragDepth++;
    $(".dropzone").hidden = false;
  });
  document.addEventListener("dragleave", function () {
    const zone = $(".dropzone");
    if (zone && --dragDepth <= 0) { dragDepth = 0; zone.hidden = true; }
  });
  document.addEventListener("dragover", function (ev) { if ($("[data-upload]")) ev.preventDefault(); });
  document.addEventListener("drop", function (ev) {
    if (!$("[data-upload]")) return;
    ev.preventDefault();
    dragDepth = 0;
    uploadFiles(ev.dataTransfer.files);
  });

  document.addEventListener("change", function (ev) {
    if (!ev.target.matches(".only-diff")) return;
    const table = $(".cmp-headers");
    if (table) table.classList.toggle("only-diff-on", ev.target.checked);
  });

  // ------------------------------------- sidebar: fold mailboxes, tags, searches
  // State lives in a cookie so the server renders folded groups directly: the
  // mailbox ids, ":tags", ":searches" and ":tags-all" (all tags shown).
  function setCookie(name, value) {
    document.cookie = name + "=" + encodeURIComponent(value) +
      "; path=/; max-age=31536000; SameSite=Lax" + (location.protocol === "https:" ? "; Secure" : "");
  }
  function saveFolded() {
    const groups = $$(".sidebar .fold-group");
    const tags = $(".sidebar .tag-group[data-limit]");
    const ids = groups.filter(function (g) { return g.classList.contains("folded"); })
      .map(function (g) { return g.dataset.fold; });
    if (tags && !tags.classList.contains("limited")) ids.push(":tags-all");
    // keep what this page does not show (a hidden tag group, a mailbox of another view)
    const shown = new Set(groups.map(function (g) { return g.dataset.fold; }));
    if (tags) shown.add(":tags-all");
    const m = /(?:^|;\s*)ma_fold=([^;]*)/.exec(document.cookie);
    let old = [];
    try { old = m ? decodeURIComponent(m[1]).split(",") : []; } catch (e) { /* broken value: start fresh */ }
    old.forEach(function (k) { if (k && !shown.has(k) && ids.indexOf(k) < 0) ids.push(k); });
    setCookie("ma_fold", ids.join(","));
  }
  document.addEventListener("click", function (ev) {
    const btn = ev.target.closest(".sidebar button.fold");
    if (!btn) return;
    const group = btn.closest(".fold-group");
    if (!group) return;
    if (ev.altKey && group.classList.contains("acc-group")) {  // Alt-click: fold/unfold all accounts
      const fold = !group.classList.contains("folded");
      $$(".acc-group").forEach(function (g) {
        g.classList.toggle("folded", fold);
        $("button.fold", g).setAttribute("aria-expanded", String(!fold));
      });
    } else {
      const folded = group.classList.toggle("folded");
      btn.setAttribute("aria-expanded", String(!folded));
    }
    saveFolded();
  });

  // tags: show all / fewer, filter, order (most used first or A–Z); keys and order as
  // the server renders them (app.py side_tags), unused tags always last
  function tagKey(s) { return s.toLowerCase().normalize("NFKD").replace(/\p{M}/gu, ""); }
  document.addEventListener("click", function (ev) {
    const all = ev.target.closest(".sidebar .tag-all");
    if (all) {
      all.closest(".tag-group").classList.toggle("limited");
      saveFolded();
      return;
    }
    const ord = ev.target.closest(".sidebar .tag-order button");
    if (!ord) return;
    const group = ord.closest(".tag-group"), rows = $(".tag-rows", group), byName = ord.dataset.order === "name";
    $$(".tag-order button", group).forEach(function (b) { b.setAttribute("aria-pressed", String(b === ord)); });
    const list = $$(".tag-row", rows);
    list.sort(function (a, b) {
      const ca = +a.dataset.count, cb = +b.dataset.count;
      if (!ca !== !cb) return ca ? -1 : 1;
      if (!byName && ca !== cb) return cb - ca;
      return a.dataset.key < b.dataset.key ? -1 : a.dataset.key > b.dataset.key ? 1 : 0;
    });
    const top = parseInt(group.dataset.top, 10) || 8;
    list.forEach(function (r, i) { rows.appendChild(r); r.classList.toggle("more", i >= top); });
    setCookie("ma_tagsort", byName ? "name" : "count");
  });
  // A field that is full says so (data-full): the browser stops at maxlength without a word.
  document.addEventListener("input", function (ev) {
    const el = ev.target, text = el.dataset && el.dataset.full;
    if (!text) return;
    let note = el.nextElementSibling;
    if (!note || !note.classList.contains("full-note")) {
      note = document.createElement("span"); note.className = "full-note small muted"; note.setAttribute("role", "status");
      el.after(note);
    }
    note.textContent = el.value.length >= el.maxLength ? text : "";
    note.hidden = !note.textContent;
  });
  document.addEventListener("input", function (ev) {
    if (!ev.target.matches(".sidebar .tag-filter")) return;
    const group = ev.target.closest(".tag-group"), q = tagKey(ev.target.value.trim());
    group.classList.toggle("filtering", !!q);
    let hits = 0;
    $$(".tag-row", group).forEach(function (r) {
      const miss = !!q && r.dataset.key.indexOf(q) < 0;
      r.classList.toggle("nomatch", miss);
      if (!miss) hits++;
    });
    $(".tag-none", group).hidden = !q || hits > 0;
  });
  document.addEventListener("keydown", function (ev) {
    if (!ev.target.matches || !ev.target.matches(".sidebar .tag-filter")) return;
    if (ev.key === "Enter" && ev.target.value.trim()) {     // open the first matching tag
      const first = $(".tag-row:not(.nomatch) a.nav", ev.target.closest(".tag-group"));
      if (first) { ev.preventDefault(); first.click(); }
    } else if (ev.key === "Escape" && ev.target.value) {
      ev.preventDefault();
      ev.target.value = "";
      ev.target.dispatchEvent(new Event("input", { bubbles: true }));
    }
  });

  // ------------------------------------------------ resizable columns
  const COL_LIMITS = { sidebar: [150, 520], list: [240, 1000] };
  const PANE_MIN = 320;  // keep room for the message pane
  function savedCols() {
    try { return JSON.parse(localStorage.getItem("ma.cols") || "{}"); } catch (e) { return {}; }
  }
  function setCol(which, px) {
    const cols = savedCols();
    if (px == null) {
      cols[which] = undefined;
      document.documentElement.style.removeProperty("--" + which + "-w");
    } else {
      cols[which] = Math.round(px);
      document.documentElement.style.setProperty("--" + which + "-w", cols[which] + "px");
    }
    try { localStorage.setItem("ma.cols", JSON.stringify(cols)); } catch (e) { /* ignore */ }
  }
  document.addEventListener("pointerdown", function (ev) {
    const handle = ev.target.closest(".resizer");
    if (!handle || ev.button !== 0) return;
    ev.preventDefault();
    const which = handle.dataset.resize;
    const col = which === "sidebar" ? $(".sidebar") : $(".list");
    const left = col.getBoundingClientRect().left;
    const lim = COL_LIMITS[which];
    handle.setPointerCapture(ev.pointerId);
    handle.classList.add("dragging");
    document.body.classList.add("resizing");
    let last = null;
    function move(e) {
      const maxByPane = window.innerWidth - left - PANE_MIN;
      last = Math.max(lim[0], Math.min(lim[1], maxByPane, e.clientX - left));
      document.documentElement.style.setProperty("--" + which + "-w", last + "px");
    }
    function up() {
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", up);
      handle.removeEventListener("pointercancel", up);
      handle.classList.remove("dragging");
      document.body.classList.remove("resizing");
      if (last != null) setCol(which, last);
    }
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", up);
    handle.addEventListener("pointercancel", up);
  });
  document.addEventListener("dblclick", function (ev) {
    const handle = ev.target.closest(".resizer");
    if (handle) setCol(handle.dataset.resize, null);
  });

  document.addEventListener("DOMContentLoaded", function () {
    applyTagColors(document);
    askSubjects();
    // stats: widths of the inline stacked bars (no inline styles under our CSP)
    $$(".stackbar [data-w]").forEach(function (el) { el.style.width = el.dataset.w + "%"; });
    if ($(".pane-inner")) afterPaneLoad();
    addressBookFilter();
  });

  // Address book: tags as cards; every card carries its name in a hidden field of the form
  function addBookTag(input) {
    const name = input.value.replace(/\s+/g, " ").trim();
    if (!name) return;
    input.value = "";
    const box = input.closest(".ab-tags");
    if ($$("input[type=hidden]", box).some(function (h) { return h.value.toLowerCase() === name.toLowerCase(); })) return;
    const chip = document.createElement("span"), text = document.createElement("span");
    const hidden = document.createElement("input"), x = document.createElement("button");
    chip.className = "tag";
    text.textContent = name;
    hidden.type = "hidden"; hidden.name = input.name; hidden.value = name;
    x.type = "button"; x.className = "ab-tag-x"; x.textContent = "×"; x.title = T("Tag entfernen");
    x.setAttribute("aria-label", T("Tag entfernen") + ": " + name);
    chip.append(text, hidden, x);
    box.insertBefore(chip, input);
    box.dispatchEvent(new CustomEvent("ab-tag", { bubbles: true, detail: { op: "tag_add", value: name } }));
  }
  document.addEventListener("keydown", function (ev) {
    if (!ev.target.matches || !ev.target.matches(".ab-tag-in")) return;
    if (ev.key === "Enter" && ev.target.value.trim() && !ev.isComposing) { ev.preventDefault(); addBookTag(ev.target); }
  });
  document.addEventListener("change", function (ev) {
    if (ev.target.matches(".ab-tag-in")) addBookTag(ev.target);
    if (ev.target.matches("[data-ab-all]") && !ev.target.closest(".ab-bulk")) {     // the address book list has its own
      $$("input[name=id]", ev.target.closest("form")).forEach(function (c) { c.checked = ev.target.checked; });
    }
  });
  document.addEventListener("click", function (ev) {
    const x = ev.target.closest(".ab-tag-x");
    if (!x) return;
    const box = x.closest(".ab-tags"), input = $(".ab-tag-in", box), chip = x.closest(".tag");
    const name = $("input[type=hidden]", chip).value;
    chip.remove();
    if (input) input.focus();
    box.dispatchEvent(new CustomEvent("ab-tag", { bubbles: true, detail: { op: "tag_remove", value: name } }));
  });

  // Suggestions for a tag, in the colours of the tags (the names stand in the datalist of the page).
  function tagSuggestions() {
    const list = $("#ab-all-tags");
    if (!list) return;
    const all = Array.from(list.options).map(function (o) { return { name: o.value, color: o.dataset.color || "" }; });
    const pop = document.createElement("div");
    let input = null, at = -1;
    pop.className = "ab-suggest"; pop.id = "ab-suggest"; pop.hidden = true;
    pop.setAttribute("role", "listbox");
    document.body.appendChild(pop);
    const close = function () {
      pop.hidden = true; at = -1;
      if (input) { input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); }
    };
    const mark = function (n) {
      const rows = $$("[role=option]", pop);
      if (!rows.length) return;
      at = (n + rows.length) % rows.length;
      rows.forEach(function (r, i) { r.setAttribute("aria-selected", String(i === at)); });
      rows[at].scrollIntoView({ block: "nearest" });
      input.setAttribute("aria-activedescendant", rows[at].id);
    };
    const open = function (el) {
      input = el;
      input.removeAttribute("list");      // this list instead of the browser's own
      input.setAttribute("role", "combobox"); input.setAttribute("aria-controls", "ab-suggest"); input.setAttribute("aria-autocomplete", "list");
      const typed = input.value.trim().toLowerCase();
      const have = $$("input[type=hidden]", input.closest(".ab-tags")).map(function (h) { return h.value.toLowerCase(); });
      const hits = all.filter(function (t) { const n = t.name.toLowerCase(); return n.indexOf(typed) !== -1 && have.indexOf(n) === -1; }).slice(0, 8);
      pop.textContent = ""; at = -1;
      hits.forEach(function (t, i) {
        const row = document.createElement("div"), chip = document.createElement("span");
        row.setAttribute("role", "option"); row.id = "ab-suggest-" + i; row.dataset.name = t.name; row.setAttribute("aria-selected", "false");
        chip.className = "tag"; chip.dataset.tagColor = t.color; chip.textContent = t.name;
        row.appendChild(chip);
        pop.appendChild(row);
      });
      applyTagColors(pop);
      if (!hits.length) { close(); return; }
      const r = input.getBoundingClientRect();
      pop.hidden = false;
      const below = r.bottom + pop.offsetHeight + 8 < window.innerHeight;
      pop.style.left = Math.max(8, Math.min(r.left, window.innerWidth - pop.offsetWidth - 8)) + "px";
      pop.style.top = (below ? r.bottom + 4 : r.top - pop.offsetHeight - 4) + "px";
      input.setAttribute("aria-expanded", "true");
    };
    document.addEventListener("focusin", function (ev) { if (ev.target.matches(".ab-tag-in") && !ev.target.closest("[data-quiet]")) open(ev.target); else close(); });
    document.addEventListener("input", function (ev) { if (ev.target.matches(".ab-tag-in")) open(ev.target); });
    document.addEventListener("scroll", close, true);
    document.addEventListener("keydown", function (ev) {
      if (!ev.target.matches || !ev.target.matches(".ab-tag-in")) return;
      if (ev.key === "Escape" && !pop.hidden) { close(); ev.stopPropagation(); return; }
      if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        ev.preventDefault();
        if (pop.hidden) open(ev.target);
        if (!pop.hidden) mark(ev.key === "ArrowDown" ? at + 1 : at < 0 ? -1 : at - 1);
      } else if (ev.key === "Enter" && !pop.hidden && at >= 0 && !ev.isComposing) {
        ev.preventDefault(); ev.stopImmediatePropagation();
        ev.target.value = pop.children[at].dataset.name;
        addBookTag(ev.target);
        close();
      }
    }, true);
    pop.addEventListener("mousedown", function (ev) {
      const row = ev.target.closest("[role=option]");
      ev.preventDefault();                 // the field keeps the focus
      if (!row) return;
      input.value = row.dataset.name;
      addBookTag(input);
      close();
    });
  }
  tagSuggestions();

  // The page of one contact: every change is saved at once, one field at a time.
  function contactPage() {
    const page = $(".contact-page");
    if (!page) return;
    const id = page.dataset.contact, state = $(".save-state", page);
    const timers = new Map();              // field -> timer: typed, not saved yet
    const settled = new Map();             // field -> value saved while it had the focus
    let queue = Promise.resolve(), waiting = 0;
    page.classList.add("live");
    const say = function (text, cls) { state.textContent = text; state.className = "save-state " + (cls || "muted"); };
    const field = function (key) { return key ? $('[data-k="' + CSS.escape(key) + '"]', page) : null; };

    function complain(key, text) {
      const el = field(key);
      if (!el) return;
      const row = el.closest(".cf-field, .cf-add") || el.parentElement;
      $$(".cf-error", row).forEach(function (p) { p.remove(); });
      el.classList.toggle("invalid", !!text);
      if (!text) { el.removeAttribute("aria-invalid"); el.removeAttribute("aria-describedby"); return; }
      const p = document.createElement("p");
      p.className = "cf-error"; p.id = "cf-error-" + key; p.textContent = text; p.setAttribute("role", "alert");
      row.appendChild(p);
      el.setAttribute("aria-invalid", "true"); el.setAttribute("aria-describedby", p.id);
    }

    // The page as the server sees it now; what is being typed, open and focused stays.
    async function refresh() {
      const res = await fetch("/contacts/" + id, { credentials: "same-origin", headers: { "Accept": "text/html" } });
      if (!res.ok) return;
      const next = new DOMParser().parseFromString(await res.text(), "text/html").getElementById("contact-live");
      const live = $("#contact-live");
      if (!next || !live) return;
      const typed = new Map(), active = document.activeElement, activeKey = active && active.dataset ? active.dataset.k : "";
      const stops = "a[href], button, summary, input:not([type=hidden]), select, textarea", place = live.contains(active) ? $$(stops, live).indexOf(active) : -1;
      const range = active && active.matches("input[type=text], input[type=tel], textarea") ? [active.selectionStart, active.selectionEnd] : null;
      $$("input[type=text], input[type=email], input[type=tel], input[type=search], textarea", live).forEach(function (el) {
        if (el.dataset.k && (el.value !== el.defaultValue || timers.has(el.dataset.k))) typed.set(el.dataset.k, el.value);
      });
      const open = new Map($$("details[data-k]", live).map(function (d) { return [d.dataset.k, d.open]; }));
      const all = page.dataset.all, y = page.scrollTop;
      live.replaceWith(next);
      typed.forEach(function (v, k) { const el = field(k); if (el) el.value = v; });
      open.forEach(function (v, k) { const d = field(k); if (d) d.open = v; });
      if (all) page.dataset.all = all;
      applyTagColors(next);
      limit();
      page.scrollTop = y;
      let el = field(activeKey);
      if (!el && place >= 0) {               // a link or button: the one in the same place, else its card
        el = $$(stops, next)[place];
        if (!el || el.tagName !== active.tagName) { el = $(".cf-card", next); el.tabIndex = -1; }
      }
      if (el) {
        page.dataset.quiet = "1";            // the focus comes back, the list of suggestions does not open again
        el.focus({ preventScroll: true });
        delete page.dataset.quiet;
        if (range && el.setSelectionRange) try { el.setSelectionRange(range[0], range[1]); } catch (e) { /* not a text field */ }
      }
    }

    // One after the other: the answer of an older change never overtakes a newer one.
    function send(data, key, quiet, saved) {
      waiting++;
      say(T("Speichere …"));
      queue = queue.then(async function () {
        let ok = false;
        try {
          const res = await fetch("/contacts/" + id + "/edit", { method: "POST", credentials: "same-origin", keepalive: true,
            headers: { "Content-Type": "application/json", "Accept": "application/json" }, body: JSON.stringify(data) });
          let answer = {};
          try { answer = await res.json(); } catch (e) { /* not JSON */ }
          if (res.status === 401 && (answer.reauth || answer.login)) { window.location.href = "/login?next=" + encodeURIComponent("/contacts/" + id); return false; }
          if (!res.ok || !answer.ok) {
            say(T("Nicht gespeichert"), "bad");
            if (answer.last) { removeContact(); return false; }
            const text = answer.error || T("Fehlgeschlagen") + " (" + res.status + ")";
            if (field(key)) complain(key, text); else toast(text, { error: true });
            return false;
          }
          ok = true;
          complain(key, "");
          if (answer.undo) toast(T("Entfernt"), { action: { text: T("Rückgängig"), run: function () { takeBack(answer.undo); } } });
          if (saved) saved();
          if (!quiet) await refresh();
        } catch (e) {
          say(T("Nicht gespeichert:") + " " + T("Verbindung fehlgeschlagen"), "bad");
          if (field(key)) complain(key, T("Verbindung fehlgeschlagen"));
        } finally {
          waiting--;
          if (ok && !waiting && !$(".invalid", page)) say(T("Gespeichert") + " ✓", "ok");
        }
        return ok;
      });
      return queue;
    }
    async function takeBack(mark) {
      try { await postJSON("/contacts/undo", { mark: mark }); toast(T("Rückgängig gemacht")); await refresh(); say(T("Gespeichert") + " ✓", "ok"); }
      catch (e) { toast(e.message, { error: true }); }
    }
    async function removeContact() {
      const a = await window.maAsk({ title: T("Kontakt löschen?"), danger: true, ok: T("Kontakt löschen"),
        text: T("Das ist der letzte Eintrag dieses Kontakts. Ohne ihn wird der Kontakt gelöscht. Er liegt danach 30 Tage unter „Zuletzt gelöscht“.") });
      if (a && a.ok) HTMLFormElement.prototype.submit.call($(".cf-delete", page));
      else say("");
    }

    function saveField(el) {
      const key = el.dataset.k, op = el.dataset.op, typedNow = el.value;
      clearTimeout(timers.get(key)); timers.delete(key);
      const value = el.type === "checkbox" ? el.checked : el.value;
      if (el.type !== "checkbox" && el.tagName !== "SELECT") {
        if (el.value === el.defaultValue) {            // typed back: nothing to save, nothing wrong
          complain(key, "");
          if (!waiting && !$(".invalid", page) && state.classList.contains("bad")) say("");
          return;
        }
      }
      const quiet = op === "notes" || op === "label" || op === "phone_label";       // nothing else on the page depends on them
      const data = { op: op, value: value };
      if (el.dataset.id) data.id = +el.dataset.id;
      if (el.dataset.field) data.field = el.dataset.field;
      // saved as typed: the page then shows what the server made of it ("17.5.84" becomes "17.05.1984")
      // – but never under the hands of somebody still typing: then when the field is left
      const taken = function () {
        const now = field(key);
        if (!now || now.tagName !== "INPUT" || now.type === "checkbox" || now.value !== typedNow) return;
        if (document.activeElement === now) settled.set(key, typedNow); else now.defaultValue = typedNow;
      };
      send(data, key, quiet, taken).then(function (ok) {
        const now = field(key);
        if (!ok) { if (now && now.type === "checkbox") now.checked = !value; return; }
        if (!quiet || !now) return;
        now.defaultValue = value;
      });
    }
    page.addEventListener("input", function (ev) {
      const el = ev.target;
      if (el.matches("[data-cf-filter]")) { limit(); return; }
      if (!el.dataset.op && el.closest(".cf-add") && !el.value && el.classList.contains("invalid")) {    // emptied: nothing wrong any more
        complain(el.dataset.k, "");
        if (!waiting && !$(".invalid", page) && state.classList.contains("bad")) say("");
      }
      if (!el.dataset.op || el.type === "checkbox" || el.tagName === "SELECT") return;
      clearTimeout(timers.get(el.dataset.k));
      timers.set(el.dataset.k, setTimeout(function () { const now = field(el.dataset.k); if (now) saveField(now); }, 900));
    });
    page.addEventListener("change", function (ev) { if (ev.target.dataset.op) saveField(ev.target); });
    page.addEventListener("focusout", function (ev) {
      const el = ev.target, key = el.dataset.k;
      if (timers.has(key)) { saveField(el); return; }
      if (settled.has(key)) {
        const same = settled.get(key) === el.value;
        settled.delete(key);
        if (same) { el.defaultValue = el.value; if (!waiting) refresh(); }
      }
    });
    window.addEventListener("pagehide", function () {
      Array.from(timers.keys()).forEach(function (k) { const el = field(k); if (el) saveField(el); });
    });
    page.addEventListener("ab-tag", function (ev) {
      const box = ev.target, data = Object.assign({ level: box.dataset.tags }, ev.detail);
      if (!data.level) return;
      if (box.dataset.id) data.id = +box.dataset.id;
      const input = $(".ab-tag-in", box);
      send(data, input && input.dataset.k).then(function (ok) { if (!ok) refresh(); });
    });
    page.addEventListener("submit", function (ev) { if (ev.target.matches(".contact-form")) ev.preventDefault(); });
    // the photo: sent as soon as it is chosen (the page is drawn anew after every change, so the
    // field is looked for when it changes)
    page.addEventListener("change", function (ev) {
      const pick = ev.target;
      if (pick.matches && pick.matches("[data-submit-on-pick]") && pick.files.length) pickedPhoto(pick, function () { say(T("Speichere …")); });
    });
    // another section of the picture the contact has (the larger one the app kept)
    page.addEventListener("click", async function (ev) {
      const again = ev.target.closest("[data-crop-again]"), pick = $("[data-submit-on-pick]", page);
      if (!again || !pick) return;
      const cut = await cropPhoto(again.dataset.cropAgain, true);
      if (cut && putFile(pick, cut)) { say(T("Speichere …")); pick.form.submit(); }
    });
    // the picture of the card, large
    page.addEventListener("click", function (ev) {
      const view = ev.target.closest("[data-vc-view]");
      if (!view || !window.maViewFiles) return;
      ev.preventDefault();
      window.maViewFiles([{ kind: "image", src: view.dataset.src, href: view.dataset.src, name: view.dataset.name }], 0);
    });
    // Narrow screens show the card alone and the form behind "Bearbeiten"; once opened it stays
    // open on this device, also for the next contact. A link to a part of the form opens it.
    const toggle = $("[data-cp-edit]", page), EDIT = "ma:contact-edit";
    const editing = function (on, keep) {
      page.classList.toggle("editing", on);
      if (toggle) { toggle.setAttribute("aria-expanded", on ? "true" : "false"); $("span", toggle).textContent = on ? toggle.dataset.on : toggle.dataset.off; }
      if (keep) try { if (on) localStorage.setItem(EDIT, "1"); else localStorage.removeItem(EDIT); } catch (e) { /* no store: closed next time */ }
    };
    let kept = false;
    try { kept = localStorage.getItem(EDIT) === "1"; } catch (e) { /* no store */ }
    editing(kept || !!window.location.hash || /[?&]error=/.test(window.location.search));
    if (toggle) toggle.addEventListener("click", function () {
      const on = !page.classList.contains("editing");
      editing(on, true);
      const form = $("#cp-edit", page);
      if (on && form) form.scrollIntoView({ block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    });
    // Sharing this contact with another user: every choice is saved at once.
    page.addEventListener("change", async function (ev) {
      const row = ev.target.closest("[data-share] .ct-row");
      if (!row) return;
      const data = { peer: +row.dataset.peer };
      $$("[data-share-field]", row).forEach(function (el) { data[el.dataset.shareField] = el.type === "checkbox" ? el.checked : el.value; });
      say(T("Speichere …"));
      try { await postJSON("/contacts/" + id + "/share", data); say(T("Gespeichert") + " ✓", "ok"); }
      catch (e) { say(T("Nicht gespeichert"), "bad"); toast(e.message, { error: true }); }
    });
    page.addEventListener("keydown", function (ev) {
      if (ev.key !== "Enter" || ev.isComposing || !ev.target.matches(".contact-form input")) return;
      const add = ev.target.closest(".cf-add");
      if (add) { ev.preventDefault(); addEntry(add); }
      else if (ev.target.dataset.op && ev.target.type !== "checkbox") saveField(ev.target);
    });
    function addEntry(box, value) {
      const input = $("input", box), parts = $$("input[data-part]", box);
      let text = value || input.value.trim();
      if (parts.length) {                    // several fields make one entry (number and label, street and town)
        text = {};
        parts.forEach(function (el) { text[el.dataset.part] = el.value.trim(); });
        if (!parts.some(function (el) { return el.value.trim(); })) { input.focus(); return; }
      }
      if (!text) { input.focus(); return; }
      send({ op: box.dataset.add, value: text }, input.dataset.k, true).then(async function (ok) {
        if (!ok) return;
        const now = field(input.dataset.k);
        if (now && !value) now.value = "";
        parts.forEach(function (el) { const again = field(el.dataset.k); if (again) again.value = ""; });
        if (box.dataset.add === "add_address") page.dataset.all = "1";
        await refresh();
      });
    }
    page.addEventListener("click", function (ev) {
      const b = ev.target.closest("button");
      if (!b || !b.closest(".contact-form")) return;
      const box = b.closest(".cf-add");
      if (box) { addEntry(box, b.dataset.value); return; }
      if (b.dataset.copy) { copyText(b.dataset.copy); return; }
      if (b.dataset.drop) { send({ op: "drop_" + b.dataset.drop, id: +b.dataset.id }); return; }
      if (b.dataset.again) { send({ op: "again", id: +b.dataset.again, value: b.dataset.value }); return; }
      if (b.dataset.found) {
        const chosen = $$("input[name=found]:checked", b.closest("details")).map(function (c) { return c.value; });
        if (chosen.length) { page.dataset.all = "1"; send({ op: "found", value: chosen }); }
        return;
      }
      if (b.matches("[data-cf-rest]")) { page.dataset.all = "1"; limit(); }
    });

    // Many addresses: the first 20, all of them on request, and a field to find one.
    function limit() {
      const items = $$("#adressen .cf-item", page), rest = $(".cf-rest", page), filter = $("[data-cf-filter]", page);
      const words = filter ? filter.value.toLowerCase().split(/\s+/).filter(Boolean) : [];
      let left = 0;
      items.forEach(function (el, i) {
        const hit = words.every(function (w) { return el.dataset.item.indexOf(w) !== -1; });
        const late = !words.length && !page.dataset.all && i >= 20 && !el.classList.contains("bad");
        el.hidden = !hit || late;
        if (late) left++;
      });
      if (rest) { rest.hidden = !left; $("button", rest).textContent = T("Weitere anzeigen") + " (" + left + ")"; }
    }
    limit();
  }
  contactPage();

  // ---- a picture for a contact or for oneself: choose the section before it is sent ----
  // The browser cuts the square and hands the app a PNG of at most 1024 points; the app draws it
  // anew as it does every picture. What the browser cannot show (HEIC in most) and what moves
  // (GIF, animated WebP or PNG – cutting would stop it) is sent as it is.
  async function movingPicture(file) {
    if (file.type === "image/gif") return true;
    try {
      const head = new TextDecoder("latin1").decode(await file.slice(0, 4096).arrayBuffer());
      return head.indexOf("ANIM") >= 0 || head.indexOf("acTL") >= 0;
    } catch (e) { return false; }
  }
  function putFile(pick, file) {
    try { const dt = new DataTransfer(); dt.items.add(file); pick.files = dt.files; return pick.files.length === 1; }
    catch (e) { return false; }
  }
  async function pickedPhoto(pick, before) {
    const file = pick.files[0];
    if (pick.hasAttribute("data-crop") && window.maAsk && !(await movingPicture(file))) {
      const cut = await cropPhoto(file, false);
      if (cut === null) { pick.value = ""; return; }           // cancelled: nothing is sent
      if (cut) putFile(pick, cut);                             // not shown by the browser: the file as it is
    }
    if (before) before();
    pick.form.submit();
  }
  // → a File (the section), null (cancelled) or undefined (the browser cannot show the picture)
  async function cropPhoto(source, stored) {
    // a chosen file is read as a data: address – the page's rules allow pictures from the app and from data: only
    let url = source;
    if (typeof source !== "string") {
      try {
        url = await new Promise(function (done, fail) {
          const reader = new FileReader();
          reader.onload = function () { done(reader.result); };
          reader.onerror = fail;
          reader.readAsDataURL(source);
        });
      } catch (e) { return undefined; }
    }
    const free = function () { img.removeAttribute("src"); };
    const img = new Image();
    img.src = url;
    try { await img.decode(); } catch (e) { return undefined; }
    const W = img.naturalWidth, H = img.naturalHeight, short = Math.min(W, H);
    if (!short) { free(); return undefined; }
    const MAXZ = Math.max(1, Math.min(8, short / 96));          // never less than 96 points of the picture
    let z = 1, cx = W / 2, cy = H > W ? W / 2 + (H - W) * 0.4 : H / 2;      // faces sit in the upper part
    const box = document.createElement("div"), view = document.createElement("div"), row = document.createElement("label"),
      range = document.createElement("input"), word = document.createElement("span");
    box.className = "crop"; view.className = "crop-view"; row.className = "crop-zoom";
    view.tabIndex = 0;
    view.setAttribute("role", "img");
    view.setAttribute("aria-label", T("Ausschnitt: mit den Pfeiltasten verschieben, mit + und − die Größe ändern"));
    img.className = "crop-img"; img.alt = ""; img.draggable = false;
    range.type = "range"; range.min = "100"; range.max = String(Math.round(MAXZ * 100)); range.step = "1"; range.value = "100";
    range.disabled = MAXZ <= 1.001;
    word.textContent = T("Größe");
    row.appendChild(word); row.appendChild(range);
    view.appendChild(img); box.appendChild(view); box.appendChild(row);
    const draw = function () {
      const side = view.clientWidth || 1, seen = short / z, k = side / seen;
      cx = Math.max(seen / 2, Math.min(W - seen / 2, cx));
      cy = Math.max(seen / 2, Math.min(H - seen / 2, cy));
      img.style.width = W * k + "px"; img.style.height = H * k + "px";
      img.style.transform = "translate(" + -(cx - seen / 2) * k + "px," + -(cy - seen / 2) * k + "px)";
      range.value = String(Math.round(z * 100));
    };
    const zoom = function (to) { z = Math.max(1, Math.min(MAXZ, to)); draw(); };
    const move = function (dx, dy) { const k = (view.clientWidth || 1) / (short / z); cx -= dx / k; cy -= dy / k; draw(); };
    const touch = new Map();
    let spread = 0;
    const gap = function () { const p = Array.from(touch.values()); return Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y); };
    view.addEventListener("pointerdown", function (ev) {
      view.setPointerCapture(ev.pointerId);
      touch.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
      if (touch.size === 2) spread = gap();
    });
    view.addEventListener("pointermove", function (ev) {
      const was = touch.get(ev.pointerId);
      if (!was) return;
      touch.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
      if (touch.size === 1) move(ev.clientX - was.x, ev.clientY - was.y);
      else if (touch.size === 2 && spread) { const now = gap(); zoom(z * now / spread); spread = now; }
    });
    const lift = function (ev) { touch.delete(ev.pointerId); spread = 0; };
    view.addEventListener("pointerup", lift);
    view.addEventListener("pointercancel", lift);
    view.addEventListener("wheel", function (ev) { ev.preventDefault(); zoom(z * Math.exp(-ev.deltaY * 0.0015)); }, { passive: false });
    view.addEventListener("keydown", function (ev) {
      const step = view.clientWidth / 20, by = { ArrowLeft: [step, 0], ArrowRight: [-step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] }[ev.key];
      if (by) { ev.preventDefault(); move(by[0], by[1]); }
      else if (ev.key === "+" || ev.key === "=") { ev.preventDefault(); zoom(z * 1.1); }
      else if (ev.key === "-") { ev.preventDefault(); zoom(z / 1.1); }
    });
    range.addEventListener("input", function () { zoom(+range.value / 100); });
    const asked = window.maAsk({ title: T("Ausschnitt wählen"), ok: T("Übernehmen"), body: box,
      text: stored ? T("Verschiebe das Bild und wähle die Größe. Vergrößern geht nur so weit, wie das gespeicherte Bild reicht.")
                   : T("Verschiebe das Bild und wähle die Größe. In Listen erscheint es rund.") });
    requestAnimationFrame(draw);
    const watch = window.ResizeObserver ? new ResizeObserver(draw) : null;
    if (watch) watch.observe(view);
    const answer = await asked;
    if (watch) watch.disconnect();
    if (!answer || !answer.ok) { free(); return null; }
    const seen = short / z, side = Math.round(Math.min(1024, seen)), canvas = document.createElement("canvas");
    canvas.width = side; canvas.height = side;
    canvas.getContext("2d").drawImage(img, cx - seen / 2, cy - seen / 2, seen, seen, 0, 0, side, side);
    const blob = await new Promise(function (done) { canvas.toBlob(done, "image/png"); });
    free();
    return blob ? new File([blob], "bild.png", { type: "image/png" }) : undefined;
  }

  // The card of a contact where the pointer rests on its picture or name in the address book
  // (half a second), or the keyboard is on its name. Not on touch devices – a tap opens the
  // contact – and not while contacts are being selected.
  // The card of a contact where the pointer rests. ``pick(ev)``: what the pointer is on, as
  // {key, id, anchor} (key: the same for the same place), or null. ``focused(el)``: the same
  // for an element that took the focus from the keyboard.
  function peekCards(host, pick, focused) {
    if (!host || !window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    const WAIT = 500, cache = new Map();
    let pop = null, shown = null, wanted = null, timer = 0, gone = 0;
    const close = function () {
      clearTimeout(timer); clearTimeout(gone);
      if (pop) pop.remove();
      pop = null; shown = null; wanted = null;
    };
    const later = function () { clearTimeout(gone); gone = setTimeout(close, 280); };
    function place(anchor) {
      // beside what the pointer rests on, so that the row itself stays readable; below it where there is no room
      const r = anchor.getBoundingClientRect(), m = 12, w = pop.offsetWidth, h = pop.offsetHeight;
      let left = r.right + 14, top = r.top - 16;
      if (left + w > window.innerWidth - m) left = r.left - 14 - w;
      if (left < m) { left = Math.max(m, Math.min(r.left, window.innerWidth - w - m)); top = r.bottom + 8; }
      pop.style.top = Math.max(m, Math.min(top, window.innerHeight - m - h)) + "px";
      pop.style.left = left + "px";
    }
    async function open(hit) {
      let html = cache.get(hit.id);
      if (!html) {
        try {
          const res = await fetch("/contacts/" + encodeURIComponent(hit.id) + "/card", { credentials: "same-origin", headers: { "Accept": "text/html" } });
          if (!res.ok) return;
          html = await res.text();
        } catch (e) { return; }
        cache.set(hit.id, html);
      }
      if (!wanted || wanted.key !== hit.key || !hit.anchor.isConnected) return;   // the pointer moved on while the card was fetched
      const card = new DOMParser().parseFromString(html, "text/html").querySelector(".vc");
      if (!card) return;
      if (pop) pop.remove();
      pop = document.adoptNode(card);
      shown = hit;
      document.body.appendChild(pop);
      applyTagColors(pop);
      place(hit.anchor);
      pop.addEventListener("mouseenter", function () { clearTimeout(gone); });
      pop.addEventListener("mouseleave", later);
    }
    const want = function (hit) {
      clearTimeout(gone);
      if (wanted && wanted.key === hit.key) return;
      clearTimeout(timer);
      wanted = hit;
      timer = setTimeout(function () { open(hit); }, WAIT);
    };
    const drop = function () {
      clearTimeout(timer);
      wanted = shown;
      if (pop) later();
    };
    host.addEventListener("mousemove", function (ev) {
      const hit = pick(ev);
      if (hit) want(hit); else drop();
    });
    host.addEventListener("mouseleave", drop);
    host.addEventListener("focusin", function (ev) {
      const hit = ev.target.matches && ev.target.matches(":focus-visible") ? focused(ev.target) : null;
      if (hit) want(hit);
    });
    host.addEventListener("focusout", function (ev) { if (!pop || !pop.contains(ev.relatedTarget)) close(); });
    host.addEventListener("click", function (ev) { if (!pop || !pop.contains(ev.target)) close(); });
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape" && (pop || wanted)) close(); });
    document.addEventListener("scroll", function (ev) { if (pop && !pop.contains(ev.target)) close(); }, true);
  }
  // in the address book: over the picture or the name of a row
  function contactPeek() {
    const inside = function (el, x, y) {
      if (!el) return false;
      const r = el.getBoundingClientRect();
      return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
    };
    const hitOf = function (row) {
      const pic = $(".ab-card-pic, .ab-avatar", row), name = $(".ab-name", row);
      return { key: row, id: row.querySelector(".ab-check").value,
               anchor: name && !row.closest(".ab-cards") ? name : pic || name };
    };
    const usable = function (row) { return row && row.querySelector(".ab-check") && !row.closest(".selecting"); };
    peekCards($("main.contacts:not(.contact-page) .ab-bulk"), function (ev) {
      const row = ev.target.closest ? ev.target.closest(".ab-row") : null;
      if (!usable(row)) return null;
      // the name opens the whole row (its ::after), so the place of the pointer decides
      return inside($(".ab-name", row), ev.clientX, ev.clientY) || inside($(".ab-card-pic, .ab-avatar", row), ev.clientX, ev.clientY)
        ? hitOf(row) : null;
    }, function (el) {
      const row = el.matches(".ab-name") ? el.closest(".ab-row") : null;
      return usable(row) ? hitOf(row) : null;
    });
  }
  // next to a mail: over the picture of the contact (list and reading pane)
  function facePeek() {
    const hitOf = function (el) {
      const face = el && el.closest ? el.closest("[data-peek]") : null;
      return face ? { key: face, id: face.dataset.peek, anchor: face } : null;
    };
    peekCards($("main.mail") ? document.body : null, function (ev) { return hitOf(ev.target); }, hitOf);
  }
  contactPeek();
  facePeek();
  // A file chosen in a form that has no button of its own is sent at once (profile picture,
  // …). The page of a contact does this itself and says "saving" (SR8b K8-07).
  // A file chooser behind a button of ours: the name of what was chosen stands next to it.
  document.addEventListener("change", function (ev) {
    const pick = ev.target;
    if (!pick.matches || !pick.matches("[data-pick-name]") || !pick.files || !pick.files.length) return;
    const out = pick.closest("form") && pick.closest("form").querySelector(".pick-name");
    if (out) { out.textContent = pick.files[0].name; out.classList.remove("muted"); }
  });
  document.addEventListener("change", function (ev) {
    const pick = ev.target;
    if (!pick.matches || !pick.matches("[data-submit-on-pick]") || pick.closest(".contact-page")) return;
    if (pick.files && pick.files.length && pick.form) pickedPhoto(pick);
  });

  // The letters beside the list: a click jumps, sliding over them does too (phone).
  function letterBar(list) {
    const bar = $(".ab-bar"), page = list.closest(".page");
    if (!bar || !page) return;
    const go = function (a) {
      const head = a && a.hasAttribute("href") && $$(".ab-letter", list).find(function (h) { return h.dataset.letter === a.dataset.letter; });
      if (!head) return;
      const above = getComputedStyle(bar).position === "sticky" ? bar.offsetHeight : 0;
      page.scrollTop += head.nextElementSibling.getBoundingClientRect().top - head.offsetHeight - above - page.getBoundingClientRect().top;
    };
    const at = function (y) {
      const el = document.elementFromPoint(bar.getBoundingClientRect().left + bar.offsetWidth / 2, y);
      return el && el.closest(".ab-bar a");
    };
    bar.addEventListener("click", function (ev) {
      const a = ev.target.closest("a") || at(ev.clientY);      // beside a letter (the wider strip on the phone): the one at that height
      if (a) { ev.preventDefault(); go(a); }
    });
    bar.addEventListener("touchmove", function (ev) {
      ev.preventDefault();
      go(at(ev.touches[0].clientY));
    }, { passive: false });
  }

  // Signing out ends a selection in the address book: the next person in this tab starts without one.
  document.addEventListener("submit", function (ev) {
    if (ev.target.getAttribute && ev.target.getAttribute("action") === "/logout") {
      try { sessionStorage.removeItem("ma:ab-sel"); } catch (e) { /* private mode */ }
    }
  });
  // Address book: the search field narrows the list while typing (Enter still searches on the server).
  function addressBookFilter() {
    const input = $("[data-ab-filter]"), list = $(".ab-list");
    if (!input || !list) return;
    const rows = $$(".ab-row", list), none = $(".ab-none", list);
    function apply() {
      const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
      let shown = 0, letter = null, letterHas = false, changed = false;
      const close = function () { if (letter) letter.hidden = !letterHas; };
      Array.prototype.forEach.call(list.children, function (el) {
        if (el.classList.contains("ab-letter")) { close(); letter = el; letterHas = false; return; }
        if (!el.classList.contains("ab-row")) return;
        const text = el.dataset.abText || "", digits = el.dataset.abDigits || "";
        const hit = words.every(function (w) {
          if (text.indexOf(w) !== -1) return true;
          const d = w.replace(/[\s\-\/().]/g, "");       // "089/1234" finds "+49 89 1234"
          return /^\+?\d{3,}$/.test(d) && digits.indexOf(d.replace(/^(\+|00|0)/, "")) !== -1;
        });
        el.hidden = !hit;
        if (!hit) { const box = el.querySelector(".ab-check"); if (box && box.checked) { box.checked = false; changed = true; } }
        if (hit) { shown++; letterHas = true; }
      });
      close();
      if (none) none.hidden = shown > 0 || !rows.length;
      if (changed) list.dispatchEvent(new Event("change", { bubbles: true }));     // what is not shown is not selected
      $$(".ab-bar a", document).forEach(function (a) {      // only letters that lead somewhere
        const head = $$(".ab-letter", list).find(function (h) { return h.dataset.letter === a.dataset.letter; });
        const on = !!head && !head.hidden;
        a.toggleAttribute("aria-disabled", !on);
        if (on) { a.removeAttribute("aria-disabled"); a.href = "#" + head.id; }
        else { a.setAttribute("aria-disabled", "true"); a.removeAttribute("href"); }
      });
    }
    letterBar(list);
    // several contacts at once: the boxes show only while somebody selects. While they show, a
    // click anywhere on a row selects it and opens nothing – a click beside the small box used to
    // open the contact, and the way back lost the selection. The tab remembers mode and selection
    // (numbers of the contacts only), so leaving the page and coming back keeps both.
    const pick = $("[data-ab-select]"), bulk = $(".ab-bulk"), bar = $(".ab-bulk-bar");
    if (pick && bulk && bar) {
      const KEY = "ma:ab-sel";
      const boxes = $$(".ab-check", bulk), counter = $("[data-ab-count]", bar);
      const selecting = function () { return pick.getAttribute("aria-pressed") === "true"; };
      const remember = function () {
        try {
          if (selecting()) sessionStorage.setItem(KEY, JSON.stringify(boxes.filter(function (b) { return b.checked; }).map(function (b) { return b.value; })));
          else sessionStorage.removeItem(KEY);
        } catch (e) { /* private mode */ }
      };
      const count = function () {
        let n = 0;
        boxes.forEach(function (b) { if (b.checked) n++; b.closest(".ab-row").classList.toggle("picked", b.checked); });
        counter.textContent = n + " " + T("ausgewählt");
        $$("button[type=submit]", bar).forEach(function (b) { b.disabled = !n; });
        remember();
      };
      const more = $(".ab-bulk-toggle", bar), acts = $(".ab-bulk-acts", bar);
      if (more && acts) more.addEventListener("click", function () {      // phone: the actions open on demand
        more.setAttribute("aria-expanded", String(acts.classList.toggle("open")));
      });
      const mode = function (on) {
        pick.setAttribute("aria-pressed", String(on));
        pick.textContent = on ? T("Fertig") : T("Auswählen");
        bar.hidden = !on;
        list.classList.toggle("selecting", on);
        boxes.forEach(function (b) { b.hidden = !on; if (!on) b.checked = false; });
        $("[data-ab-all]", bar).checked = false;
        count();
      };
      pick.addEventListener("click", function () { mode(!selecting()); });
      list.addEventListener("click", function (ev) {
        // Cmd/Ctrl-click still opens the contact in a new tab
        if (!selecting() || ev.button !== 0 || ev.metaKey || ev.ctrlKey) return;
        const row = ev.target.closest(".ab-row"), box = row && $(".ab-check", row);
        if (!box || ev.target === box) return;       // the box itself says "change" on its own
        ev.preventDefault();
        box.checked = !box.checked;
        count();
      });
      bulk.addEventListener("change", function (ev) {
        if (ev.target.matches("[data-ab-all]")) {      // only the rows the search field leaves
          boxes.forEach(function (b) { b.checked = ev.target.checked && !b.closest(".ab-row").hidden; });
        }
        count();
      });
      // an action ends the selection (the export leaves the page as it is); asked first and
      // answered "no", nothing was sent and the selection stays
      bulk.addEventListener("submit", function (ev) {
        setTimeout(function () {
          if (ev.defaultPrevented || (ev.submitter && ev.submitter.value === "export")) return;
          try { sessionStorage.removeItem(KEY); } catch (e) { /* private mode */ }
        }, 0);
      });
      try {
        const kept = JSON.parse(sessionStorage.getItem(KEY) || "null");
        if (Array.isArray(kept)) {       // contacts that are gone or filtered away are no longer selected
          mode(true);
          boxes.forEach(function (b) { b.checked = kept.indexOf(b.value) !== -1; });
          count();
        }
      } catch (e) { /* private mode, or not ours */ }
    }
    $$("[data-ab-layout]").forEach(function (button) {       // list or cards: remembered, shown at once
      button.addEventListener("click", async function () {
        if (button.getAttribute("aria-pressed") === "true") return;
        try { await postJSON("/contacts/view", { layout: button.dataset.abLayout }); window.location.reload(); }
        catch (e) { toast(e.message, { error: true }); }
      });
    });
    $$("[data-ab-view]").forEach(function (sel) {
      sel.addEventListener("change", async function () {
        const data = {};
        data[sel.dataset.abView] = sel.value;
        try { await postJSON("/contacts/view", data); window.location.reload(); }
        catch (e) { toast(e.message, { error: true }); }
      });
    });
    input.addEventListener("input", apply);
    input.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && input.value) { input.value = ""; apply(); ev.stopPropagation(); }
    });
  }
})();

// ------------------------------------------------------------------ colour themes
(function () {
  document.querySelectorAll(".tp-swatch i[data-c]").forEach(function (i) {
    if (/^#[0-9a-fA-F]{6}$/.test(i.dataset.c)) i.style.background = i.dataset.c;
  });
  const box = document.querySelector(".ai-theme");
  if (!box) return;
  const T = window.maT || function (s) { return s; };
  const desc = box.querySelector(".ai-theme-desc"), go = box.querySelector(".ai-theme-go");
  const preview = box.querySelector(".ai-theme-preview"), err = box.querySelector(".ai-theme-error");
  let theme = null;
  function paint(el, v) {
    el.textContent = "";
    ["accent", "bg", "bg2", "line", "fg"].forEach(function (k) { el.style.setProperty("--p-" + k, v[k]); });
    const side = document.createElement("div"); side.className = "side";
    const main = document.createElement("div"); main.className = "main";
    ["txt", "txt short", "btn-demo"].forEach(function (c) { const d = document.createElement("div"); d.className = c; main.appendChild(d); });
    el.appendChild(side); el.appendChild(main);
  }
  function fail(text) { err.textContent = text; err.hidden = false; }
  async function post(url, data) {
    const res = await fetch(url, { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "Accept": "application/json" }, body: JSON.stringify(data) });
    let out = {};
    try { out = await res.json(); } catch (e) { /* not JSON */ }
    if (res.status === 401 && out.reauth) { window.location.href = out.reauth; return null; }
    return out;
  }
  go.addEventListener("click", async function () {
    err.hidden = true;
    if (!desc.value.trim()) { desc.focus(); return; }
    go.disabled = true;
    const label = go.textContent; go.textContent = T("Einen Moment …");
    try {
      const out = await post("/settings/theme/ai", { description: desc.value });
      if (!out) return;
      if (!out.ok) { fail(out.error || "?"); return; }
      theme = out.theme;
      paint(box.querySelector(".atp-light"), theme.light);
      paint(box.querySelector(".atp-dark"), theme.dark);
      box.querySelector(".atp-name").textContent = theme.name;
      preview.hidden = false;
    } catch (e) { fail(T("Verbindung fehlgeschlagen")); }
    finally { go.disabled = false; go.textContent = label; }
  });
  desc.addEventListener("keydown", function (ev) { if (ev.key === "Enter") { ev.preventDefault(); go.click(); } });
  box.querySelector(".ai-theme-save").addEventListener("click", async function () {
    if (!theme) return;
    const out = await post("/settings/theme/custom", { theme: theme });
    if (out && out.ok) window.location.reload();
    else if (out) fail(out.error || "?");
  });
})();
