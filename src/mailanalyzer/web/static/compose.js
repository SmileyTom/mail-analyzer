// mail-analyzer editor: autosave, attachments, address suggestions,
// pre-send warnings, "undo send" countdown.
(function () {
  "use strict";
  const page = document.querySelector("main.compose");
  if (!page) return;
  const $ = (sel) => page.querySelector(sel);
  const form = $(".compose-form");
  const draft = page.dataset.draft;
  const LANG = document.documentElement.lang || "de";
  const EN = {
    "Gespeichert": "Saved", "Speichern fehlgeschlagen": "Saving failed",
    "Gesendet ✓": "Sent ✓", "Rückgängig": "Undo",
    "Deine Mail wird automatisch gesendet.": "Your mail will be sent automatically.",
    "Du kannst dieses Fenster schließen.": "You can close this window.",
    "Das Senden hat noch nicht geklappt": "Sending has not worked yet",
    "Die App versucht es von selbst noch einmal. Du kannst dieses Fenster schließen.":
      "The app tries again on its own. You can close this window.",
    "Senden fehlgeschlagen": "Sending failed", "Abgebrochen – weiter bearbeiten": "Cancelled – keep editing",
    "Zu spät – die Mail ist schon unterwegs": "Too late – the mail is already on its way",
    "anklicken zum Ändern": "click to change", "Diese Adresse stimmt nicht": "This address is not right",
    "Entwurf löschen?": "Delete draft?",
    "größer, als hier für eine Datei erlaubt ist": "larger than a file may be here",
    "Die Datei ist leer.": "The file is empty.",
    "Dateien dieser Art nimmt Shuttle nicht an (Muster {pattern}).": "Shuttle does not take files of this kind (pattern {pattern}).",
    "An Benutzer dieser Installation gehen große Dateien per Shuttle: Trage zuerst die Empfänger ein.":
      "Large files go to users of this installation by Shuttle: enter the recipients first.",
    "Die Empfänger bekommen mit der Mail einen Link statt der Dateien. Die Dateien liegen verschlüsselt bei der App und verschwinden nach der Frist.":
      "With the mail the recipients get a link instead of the files. The files lie encrypted with the app and disappear when their time is up.",
    "Per Shuttle gehen Dateien nur an Benutzer dieser Installation: Trage die Empfänger ein.":
      "Files go by Shuttle only to users of this installation: enter the recipients.",
    "Nicht vollständig hochgeladen": "Not uploaded completely",
    "Zu groß für eine Mail": "Too large for a mail",
    "Als Anhang sind die Dateien zusammen zu groß für eine Mail.": "As attachments the files are together too large for a mail.",
    "Per Shuttle senden? Dann reisen alle Dateien dieser Mail per Shuttle: Die Empfänger bekommen einen Link statt der Anhänge.":
      "Send by Shuttle? Then all files of this mail travel by Shuttle: the recipients get a link instead of the attachments.",
    "Per Shuttle senden": "Send by Shuttle",
    "Unklar, ob die Mail angekommen ist": "Unclear whether the mail arrived",
    "Die Verbindung brach beim Senden ab. Der Postausgang zeigt, was du tun kannst.":
      "The connection broke while sending. The outbox shows what you can do.",
    "Anhang wird hochgeladen …": "Uploading attachment …", "Anhang lädt …": "Uploading …",
    "Anhang entfernen": "Remove attachment", "Hochladen abbrechen": "Cancel the upload",
    "Hochladen fehlgeschlagen": "Upload failed", "Nicht angehängt": "Not attached",
    "höchstens so viele Dateien": "at most this many files",
    "Alle Anhänge zusammen dürfen höchstens so groß sein": "All attachments together may be at most",
    "Eine Datei wurde nicht hochgeladen – bitte entfernen (×) oder neu anhängen, dann senden.":
      "One file was not uploaded – please remove it (×) or attach it again, then send.",
    "Ordner lassen sich nicht anhängen – bitte die Dateien darin auswählen":
      "Folders cannot be attached – please choose the files in them",
    "KI schreibt …": "AI is writing …", "Fehlgeschlagen": "Failed",
    "Das lässt sich nicht rückgängig machen.": "This cannot be undone.", "Löschen": "Delete", "Entfernen": "Remove",
    "Formatierung entfernen?": "Remove the formatting?", "Du schreibst dann als Klartext weiter.": "You then continue as plain text.",
    "Link einfügen": "Insert link", "Einfügen": "Insert", "Bitte eine Adresse eingeben.": "Please enter an address.",
    "Adresse des Links (https://… oder mailto:…)": "Link address (https://… or mailto:…)",
    "Nur Links mit https://, http:// oder mailto: sind erlaubt.": "Only links with https://, http:// or mailto: are allowed.",
    "Wird verschlüsselt gesendet": "Will be sent encrypted",
    "Wird verschlüsselt gesendet – deine Schlüssel sind noch gesperrt": "Will be sent encrypted – your keys are still locked",
    "entsperren": "unlock",
    "Verschlüsselt senden geht nicht – kein Schlüssel für": "Cannot send encrypted – no key for",
    "Wird signiert gesendet": "Will be sent signed",
    "Wird mit S/MIME signiert gesendet": "Will be sent signed with S/MIME",
    "Wird unverschlüsselt gesendet": "Will be sent unencrypted",
    "ohne Verschlüsselung ist hier nicht erlaubt": "sending without encryption is not allowed here",
    "Mit Blindkopie: Alle Empfänger sehen, für wie viele Schlüssel verschlüsselt wurde – auch für die der Blindkopie.":
      "With a blind copy: every recipient sees how many keys the mail was encrypted for – including those of the blind copy.",
    "Neuer Schlüssel – Fingerabdruck prüfen": "New key – check the fingerprint",
    "Unbestätigter Schlüssel – Fingerabdruck prüfen": "Unconfirmed key – check the fingerprint",
    "keys.openpgp.org gerade nicht erreichbar – wird später erneut geprüft":
      "keys.openpgp.org cannot be reached right now – checked again later",
  };
  const T = (t) => (LANG === "en" && EN[t]) || t;
  // shortcuts as the keyboard in use names them: ⌘B on a Mac, Strg+B (Ctrl+B) elsewhere
  const MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
  page.querySelectorAll("[data-key]").forEach(function (el) {
    const key = el.dataset.key === "Enter" ? (MAC ? "↩" : LANG === "en" ? "Enter" : "Eingabe") : el.dataset.key;
    el.title += " (" + (MAC ? "⌘" : LANG === "en" ? "Ctrl+" : "Strg+") + key + ")";
  });
  const status = $(".compose-status");
  const errBox = $(".compose-error");
  let dirty = false;
  let busy = false;
  let leaving = false;                // on the way to the login: no question about running uploads
  let version = page.dataset.version || "";
  let stale = false;

  const editor = $(".html-editor");
  const plain = form.elements.body;
  function htmlMode() { return !!(editor && !editor.hidden); }
  function fields() {
    const fd = new FormData(form);
    const html = htmlMode();
    const out = { identity: fd.get("identity"), to: fd.get("to"), cc: fd.get("cc"), bcc: fd.get("bcc"),
                  subject: fd.get("subject"), body: html ? editor.innerText : fd.get("body"),
                  body_html: html ? editor.innerHTML : "", version: version };
    if (fd.has("crypto")) out.crypto = fd.get("crypto");
    return out;
  }
  function showError(text) { errBox.hidden = !text; errBox.textContent = text || ""; }

  async function post(url, body, isForm) {
    const opts = { method: "POST", credentials: "same-origin", headers: { "Accept": "application/json" } };
    if (isForm) opts.body = body;
    else { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body || {}); }
    const res = await fetch(url, opts);
    let data = {};
    try { data = await res.json(); } catch (e) { /* not JSON */ }
    if (res.status === 401 && (data.reauth || data.login)) {
      leaving = true;
      window.location.href = data.reauth || data.login;
      throw new Error("reauth");
    }
    return { res, data };
  }

  async function save() {
    if (!dirty || busy || stale) return;
    dirty = false;
    try {
      const { res, data } = await post("/compose/" + draft + "/save", fields());
      if (data.stale) { stale = true; dirty = true; showError(data.error); status.textContent = ""; return; }
      if (!res.ok) throw new Error(data.error || res.status);
      if (data.version) version = data.version;
      status.textContent = T("Gespeichert") + " " + data.saved_at;
      changed();
    } catch (e) {
      if (e.message !== "reauth") { dirty = true; status.textContent = T("Speichern fehlgeschlagen"); }
    }
  }
  form.addEventListener("input", function () { dirty = true; });

  // ------------------------------------------------------ encryption state (OpenPGP)
  const cryptoRow = $(".crypto-row");
  let cryptoTimer = null;
  async function checkCrypto() {
    if (!cryptoRow) return;
    let data;
    try { ({ data } = await post("/compose/" + draft + "/crypto", fields())); } catch (e) { return; }
    const state = cryptoRow.querySelector(".crypto-state");
    const plainBtn = cryptoRow.querySelector(".crypto-plain");
    const encBtn = cryptoRow.querySelector(".crypto-encrypt");
    state.textContent = ""; plainBtn.hidden = true; encBtn.hidden = true;
    cryptoRow.dataset.action = data.action || "plain";
    if (data.action === "encrypt" && data.possible) {
      state.textContent = "🔒 " + T(data.locked ? "Wird verschlüsselt gesendet – deine Schlüssel sind noch gesperrt"
                                                  : "Wird verschlüsselt gesendet");
      if (data.locked) {
        const a = document.createElement("a");
        a.href = "/settings/encryption#unlock"; a.target = "_blank"; a.rel = "noopener";
        a.textContent = " " + T("entsperren");
        state.append(a);
      }
      if (data.enforced) state.append(" – " + T("ohne Verschlüsselung ist hier nicht erlaubt"));
      else plainBtn.hidden = !data.may_plain;
      if (data.bcc) {     // one encrypted mail for everyone: the key ids are visible to all (SR7 B7)
        const warn = document.createElement("span");
        warn.className = "key-warn crypto-bcc";
        warn.textContent = "⚠ " + T("Mit Blindkopie: Alle Empfänger sehen, für wie viele Schlüssel verschlüsselt wurde – auch für die der Blindkopie.");
        iconize(warn);
        state.append(document.createElement("br"), warn);
      }
    } else if (data.action === "encrypt") {
      state.textContent = "⚠ " + T("Verschlüsselt senden geht nicht – kein Schlüssel für") + ": " + (data.missing || []).join(", ");
      plainBtn.hidden = false;
    } else if (data.action === "smime") {
      state.textContent = data.possible ? "✍ " + T("Wird mit S/MIME signiert gesendet") : "⚠ " + data.reason;
      plainBtn.hidden = !!data.possible;
    } else if (data.action === "sign") {
      state.textContent = "✍ " + T("Wird signiert gesendet");
    } else {
      state.textContent = "🔓 " + (data.reason ? data.reason : T("Wird unverschlüsselt gesendet"));
      encBtn.hidden = !data.possible || !!data.bcc;   // every recipient has a key: one click encrypts this mail
    }
    iconize(state);
    keyNotes(data);
  }
  // recipients whose key is unconfirmed or changed: a link to compare the fingerprint
  function keyNotes(data) {
    const box = cryptoRow.querySelector(".crypto-keys");
    if (!box) return;
    box.textContent = ""; box.hidden = true;
    const trust = data.trust || {};
    const add = function (label, list, cls) {
      if (!list.length) return;
      const line = document.createElement("span");
      line.className = cls;
      line.append(label + ": ");
      list.forEach(function (addr, i) {
        if (i) line.append(", ");
        const a = document.createElement("a");
        a.href = "/settings/encryption/peer?address=" + encodeURIComponent(addr);
        a.target = "_blank"; a.rel = "noopener";
        a.textContent = addr;
        line.append(a);
      });
      box.append(line);
      box.hidden = false;
    };
    const keys = Object.keys(trust);
    add("⚠ " + T("Neuer Schlüssel – Fingerabdruck prüfen"), keys.filter(function (a) { return trust[a] === "changed"; }), "key-warn");
    add(T("Unbestätigter Schlüssel – Fingerabdruck prüfen"), keys.filter(function (a) { return trust[a] === "unconfirmed"; }), "muted");
    if ((data.later || []).length) {
      const line = document.createElement("span");
      line.className = "muted";
      line.textContent = T("keys.openpgp.org gerade nicht erreichbar – wird später erneut geprüft") + ": " + data.later.join(", ");
      box.append(line); box.hidden = false;
    }
  }
  function cryptoSoon() { clearTimeout(cryptoTimer); cryptoTimer = setTimeout(checkCrypto, 500); }
  if (cryptoRow) {
    form.querySelectorAll("select[name=identity], select[name=crypto]").forEach(function (el) {
      el.addEventListener("change", checkCrypto);
    });
    cryptoRow.querySelector(".crypto-plain").addEventListener("click", function () {
      const el = form.elements.crypto;
      el.value = "off"; dirty = true; checkCrypto();
    });
    cryptoRow.querySelector(".crypto-encrypt").addEventListener("click", function () {
      const el = form.elements.crypto;
      el.value = "encrypt"; dirty = true; checkCrypto();
    });
    checkCrypto();
  }

  // ------------------------------------------------------ AI reply help
  // Own text = everything above the quoted original ("> …" or "Am … schrieb …").
  const QUOTE = /^(>|(Am|On) .{3,200}(schrieb|wrote).*:\s*$|-{3,} ?(Original|Weitergeleitete|Forwarded))/m;
  function splitBody(text) {
    const m = QUOTE.exec(text);
    return m ? [text.slice(0, m.index), text.slice(m.index)] : [text, ""];
  }
  const aiBox = $(".ai-suggestion");
  let aiAction = null;
  if (aiBox) {
    form.addEventListener("click", async function (ev) {
      const b = ev.target.closest("[data-ai]");
      if (!b) return;
      const body = form.elements.body;
      let sel, own;
      if (htmlMode()) {
        sel = String(window.getSelection() || "");
        own = sel || ownHtmlText();
        aiAction = { action: b.dataset.ai, selection: null, html: true };
      } else {
        sel = body.value.slice(body.selectionStart, body.selectionEnd);
        own = sel || splitBody(body.value)[0];
        aiAction = { action: b.dataset.ai, selection: sel ? [body.selectionStart, body.selectionEnd] : null };
      }
      form.querySelectorAll("[data-ai]").forEach(function (x) { x.disabled = true; });
      status.textContent = T("KI schreibt …");
      try {
        const { res, data } = await post("/compose/" + draft + "/ai", { action: b.dataset.ai, text: own });
        if (!res.ok || !data.ok) throw new Error(data.error || res.status);
        $(".ai-sugg-text").value = data.text;
        aiBox.hidden = false;
        status.textContent = "";
      } catch (e) {
        if (e.message !== "reauth") status.textContent = T("Fehlgeschlagen") + ": " + e.message;
      } finally {
        form.querySelectorAll("[data-ai]").forEach(function (x) { x.disabled = false; });
      }
    });
    $(".ai-accept").addEventListener("click", function () {
      const body = form.elements.body, text = $(".ai-sugg-text").value;
      if (aiAction && aiAction.html) {
        // the suggestion goes on top; the old text stays below it to delete or keep
        const frag = document.createElement("div");
        text.replace(/\s+$/, "").split(/\n{2,}/).forEach(function (para) {
          const p = document.createElement("p");
          para.split("\n").forEach(function (line, i) {
            if (i) p.appendChild(document.createElement("br"));
            p.appendChild(document.createTextNode(line));
          });
          frag.appendChild(p);
        });
        while (frag.lastChild) editor.insertBefore(frag.lastChild, editor.firstChild);
        aiBox.hidden = true; dirty = true; editor.focus();
        return;
      }
      if (aiAction && aiAction.selection) {
        body.value = body.value.slice(0, aiAction.selection[0]) + text + body.value.slice(aiAction.selection[1]);
      } else {
        const quote = splitBody(body.value)[1];
        body.value = text.replace(/\s+$/, "") + (quote ? "\n\n" + quote : "\n");
      }
      aiBox.hidden = true; dirty = true; body.focus();
    });
    $(".ai-discard").addEventListener("click", function () { aiBox.hidden = true; });
  }
  setInterval(save, (parseInt(page.dataset.autosave, 10) || 5) * 1000);
  // unsaved typing goes out while the page closes or reloads
  window.addEventListener("pagehide", function () {
    if (dirty && !busy && !stale) {
      dirty = false;
      fetch("/compose/" + draft + "/save", {
        method: "POST", credentials: "same-origin", keepalive: true,
        headers: { "Content-Type": "application/json" }, body: JSON.stringify(fields()),
      });
    }
  });

  // ---------------------------------------------------------- attachments
  // Files from the button, dropped on the window or pasted. They go up one after the other
  // (the server counts size and number per draft); sending waits until all are there.
  const attList = $(".att-list"), attInput = $(".att-input"), dropArea = $(".att-drop");
  const MAX_BYTES = (parseFloat(page.dataset.maxMb) || 25) * 1024 * 1024;
  const MAX_FILES = parseInt(page.dataset.maxFiles, 10);
  const uploads = [];                 // waiting and running: { file, li, xhr, done }
  let uploading = null;               // promise of the running queue
  function fileSize(n) {
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(0) + " KB";
    return (n / 1024 / 1024).toFixed(1) + " MB";
  }
  function attRow(name, sizeLabel) {
    const li = document.createElement("li");
    const label = document.createElement("span");
    label.className = "att-name"; label.textContent = name; label.title = name;
    const size = document.createElement("span");
    size.className = "muted"; size.textContent = sizeLabel;
    const rm = document.createElement("button");
    rm.type = "button"; rm.className = "link att-remove"; rm.textContent = "×";
    rm.title = T("Anhang entfernen"); rm.setAttribute("aria-label", T("Anhang entfernen") + ": " + name);
    li.append(label, size, rm);
    return li;
  }
  function renderAttachments(list) {          // the stored ones; waiting and failed rows stay
    attList.querySelectorAll("li[data-id]").forEach(function (li) { li.remove(); });
    const first = attList.firstChild;
    list.forEach(function (a) {
      const li = attRow(a.filename, a.size_label);
      li.dataset.id = a.id; li.dataset.size = a.size;
      attList.insertBefore(li, first);
    });
  }
  function rowFailed(up, why) {
    up.li.classList.add("failed");
    const bar = up.li.querySelector("progress");
    const note = document.createElement("span");
    note.className = "att-why"; note.textContent = why;
    if (bar) bar.replaceWith(note); else up.li.insertBefore(note, up.li.lastChild);
    up.li.querySelector(".att-remove").disabled = false;
  }
  function uploadOne(up) {
    if (up.shuttle) return uploadShuttle(up);
    return new Promise(function (resolve) {
      const xhr = new XMLHttpRequest(), fd = new FormData();
      const bar = up.li.querySelector("progress"), rm = up.li.querySelector(".att-remove");
      up.xhr = xhr;
      fd.append("files", up.file, up.file.name);
      xhr.open("POST", "/compose/" + draft + "/attachments");
      xhr.setRequestHeader("Accept", "application/json");
      xhr.upload.addEventListener("progress", function (ev) {
        if (!ev.lengthComputable) return;
        bar.max = ev.total; bar.value = ev.loaded;
        // once everything is out the server may already have stored it: then it is removed, not cancelled
        if (ev.loaded >= ev.total) rm.disabled = true;
      });
      xhr.addEventListener("load", function () {
        let data = {};
        try { data = JSON.parse(xhr.responseText); } catch (e) { /* not JSON */ }
        if (xhr.status === 401 && (data.reauth || data.login)) { leaving = true; window.location.href = data.reauth || data.login; return; }
        if (xhr.status >= 200 && xhr.status < 300 && data.attachments) { up.li.remove(); renderAttachments(data.attachments); resolve(true); return; }
        rowFailed(up, data.error || (T("Hochladen fehlgeschlagen") + " (" + xhr.status + ")"));
        resolve(false);
      });
      xhr.addEventListener("error", function () { rowFailed(up, T("Hochladen fehlgeschlagen")); resolve(false); });
      xhr.addEventListener("abort", function () { up.li.remove(); resolve(true); });
      xhr.send(fd);
    });
  }
  async function runUploads() {               // true: every file is stored (or was taken back)
    document.documentElement.classList.add("sh-uploading");       // the line under the menu shows it
    while (uploads.length) {
      const up = uploads[0];
      status.textContent = T("Anhang wird hochgeladen …");
      await uploadOne(up);
      uploads.shift();
    }
    status.textContent = "";
    document.documentElement.classList.remove("sh-uploading");
    uploading = null;
  }
  function addFiles(files) {
    if (busy) return;
    const problems = [], big = [];
    let count = attList.querySelectorAll("li[data-id]").length + uploads.filter(function (up) { return !up.shuttle; }).length;
    let used = uploads.reduce(function (n, up) { return n + (up.shuttle ? 0 : up.file.size); }, 0);
    attList.querySelectorAll("li[data-id]").forEach(function (li) { used += Number(li.dataset.size) || 0; });
    files.forEach(function (file) {
      const shuttle = byShuttle();
      if (shuttle) {
        const pattern = blockedBy(file.name);
        if (pattern) { problems.push(file.name + ": " + T("Dateien dieser Art nimmt Shuttle nicht an (Muster {pattern}).").replace("{pattern}", pattern)); return; }
        if (file.size > sh.max_file) { problems.push(file.name + " (" + fileSize(file.size) + "): " + T("größer, als hier für eine Datei erlaubt ist")); return; }
        if (!file.size) { problems.push(file.name + ": " + T("Die Datei ist leer.")); return; }
      } else {
        if (count >= MAX_FILES) { problems.push(file.name + ": " + T("höchstens so viele Dateien") + ": " + MAX_FILES); return; }
        if (used + file.size > MAX_BYTES) {
          if (sh && sh.allowed) { big.push(file); return; }      // offered below: by Shuttle instead
          problems.push(file.name + " (" + fileSize(file.size) + "): " + T("Alle Anhänge zusammen dürfen höchstens so groß sein") +
            ": " + (MAX_BYTES / 1024 / 1024).toFixed(1).replace(/\.0$/, "") + " MB" +
            (sh && sh.why ? ". " + sh.why : sh && !sh.recipients ? ". " + T("An Benutzer dieser Installation gehen große Dateien per Shuttle: Trage zuerst die Empfänger ein.") : ""));
          return;
        }
        count += 1; used += file.size;
      }
      const li = attRow(file.name, fileSize(file.size));
      const bar = document.createElement("progress");
      bar.max = file.size || 1; bar.value = 0; bar.setAttribute("aria-label", T("Anhang wird hochgeladen …") + " " + file.name);
      li.insertBefore(bar, li.lastChild);
      li.querySelector(".att-remove").title = T("Hochladen abbrechen");
      attList.append(li);
      uploads.push({ file: file, li: li, shuttle: shuttle });
    });
    showError(problems.length ? T("Nicht angehängt") + " – " + problems.join("; ") : "");
    if (uploads.length && !uploading) uploading = runUploads();
    if (big.length) offerShuttle(big);
  }

  // ------------------------------------------------------------- Shuttle
  // Where every recipient is a user of this installation, the files of a mail can travel by
  // Shuttle: uploaded in pieces into a transfer that belongs to the draft, and sent with the
  // mail. The server says whether that is possible and how the files will go.
  const viaRow = $(".att-via");
  let sh = null, shTimer = null;
  if (viaRow) { try { sh = JSON.parse(viaRow.dataset.state); } catch (e) { sh = null; } }
  function byShuttle() { return !!(sh && sh.allowed && sh.via === "shuttle"); }
  function blockedBy(name) {                  // names Shuttle does not take (the server checks again)
    name = String(name).trim().toLowerCase().replace(/[. ]+$/, "");
    return ((sh && sh.blocked) || []).find(function (p) {
      const rx = "^" + p.split("").map(function (c) { return c === "*" ? ".*" : c === "?" ? "." : c.replace(/[.+^${}()|[\]\\]/g, "\\$&"); }).join("") + "$";
      return new RegExp(rx).test(name);
    }) || "";
  }
  function viaShow() {
    if (!viaRow || !sh) return;
    const any = attList.children.length > 0, held = sh.files.length > 0;
    viaRow.hidden = !(any && (sh.allowed || held));
    viaRow.querySelector(".att-via-choice").hidden = !sh.allowed;
    viaRow.querySelector(".att-days").hidden = !byShuttle();
    viaRow.querySelectorAll("input[name=via]").forEach(function (el) { el.checked = el.value === sh.via; });
    attList.classList.toggle("via-shuttle", byShuttle());       // the files show how they will travel
    viaRow.classList.toggle("via-shuttle", byShuttle());
    viaRow.querySelector(".att-via-note").textContent = byShuttle()
      ? T("Die Empfänger bekommen mit der Mail einen Link statt der Dateien. Die Dateien liegen verschlüsselt bei der App und verschwinden nach der Frist.")
      : !sh.allowed && held ? (sh.why || T("Per Shuttle gehen Dateien nur an Benutzer dieser Installation: Trage die Empfänger ein."))
      : held && sh.files.concat(sh.attachments).reduce(function (n, f) { return n + f.size; }, 0) > MAX_BYTES
        ? T("Als Anhang sind die Dateien zusammen zu groß für eine Mail.") : "";
  }
  function renderShuttle() {                  // the files that wait in Shuttle for this draft
    if (!viaRow || !sh) return;
    attList.querySelectorAll("li[data-file]").forEach(function (li) { li.remove(); });
    const before = attList.querySelector("li:not([data-id])");
    sh.files.forEach(function (f) {
      const li = attRow(f.filename, f.size_label);
      li.dataset.file = f.token;
      const tag = document.createElement("span");
      tag.className = f.ready ? "att-tag" : "att-why";
      tag.textContent = f.ready ? "Shuttle" : T("Nicht vollständig hochgeladen");
      li.classList.add("in-shuttle");
      if (!f.ready) li.classList.add("failed");
      li.insertBefore(tag, li.lastChild);
      attList.insertBefore(li, before);
    });
    viaShow();
  }
  async function shuttleSync(extra) {
    if (!viaRow) return false;
    const f = fields();
    let res, data;
    try { ({ res, data } = await post("/compose/" + draft + "/shuttle", Object.assign({ to: f.to, cc: f.cc, bcc: f.bcc }, extra || {}))); }
    catch (e) { return false; }
    if (!res.ok) { showError(data.error || ("HTTP " + res.status)); return false; }
    if (!data.shuttle) return false;
    sh = data.shuttle;
    renderAttachments(sh.attachments);
    renderShuttle();
    return true;
  }
  function shuttleSoon() { if (!viaRow) return; clearTimeout(shTimer); shTimer = setTimeout(shuttleSync, 600); }
  async function offerShuttle(files) {
    if (sh.mode !== "large" && sh.via !== "shuttle" && !await window.maAsk({
      title: T("Zu groß für eine Mail"),
      text: T("Per Shuttle senden? Dann reisen alle Dateien dieser Mail per Shuttle: Die Empfänger bekommen einen Link statt der Anhänge."),
      ok: T("Per Shuttle senden") })) return;
    if (!await shuttleSync({ via: "shuttle" })) return;
    if (byShuttle()) addFiles(files);
  }
  if (viaRow) {
    viaRow.addEventListener("change", function (ev) {
      if (ev.target.name === "via") shuttleSync({ via: ev.target.value });
      else if (ev.target.name === "drop_days") shuttleSync({ days: Number(ev.target.value) });
    });
    new MutationObserver(viaShow).observe(attList, { childList: true });
    renderShuttle();
  }
  const pause = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };
  async function dropApi(url, body, method) {
    const opts = { method: method || "POST", credentials: "same-origin", headers: { "Accept": "application/json" } };
    if (body instanceof ArrayBuffer) { opts.headers["Content-Type"] = "application/octet-stream"; opts.body = body; }
    else if (opts.method !== "GET") { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body || {}); }
    const res = await fetch(url, opts);
    let data = {};
    try { data = await res.json(); } catch (e) { /* not JSON */ }
    if (res.status === 401 && (data.reauth || data.login)) { leaving = true; window.location.href = data.reauth || data.login; throw new Error("reauth"); }
    if (!res.ok || data.ok === false) {
      const err = new Error(data.error || String(res.status));
      err.server = res.status >= 400 && res.status < 500;
      throw err;
    }
    return data;
  }
  async function uploadShuttle(up) {          // in pieces; a lost connection goes on where the server stands
    const bar = up.li.querySelector("progress");
    try {
      if (!sh.token && !await shuttleSync({ open: true })) throw new Error(T("Hochladen fehlgeschlagen"));
      const made = await dropApi("/drop/api/transfers/" + sh.token + "/files", { name: up.file.name, size: up.file.size });
      up.token = made.token;
      bar.max = made.chunks; bar.value = 0;
      let next = 0, tries = 0;
      while (next < made.chunks && !up.cancelled) {
        try {
          const piece = await up.file.slice(next * made.chunk, (next + 1) * made.chunk).arrayBuffer();
          next = (await dropApi("/drop/api/files/" + made.token + "/chunks/" + next, piece, "PUT")).received;
          tries = 0; bar.value = next;
        } catch (e) {
          if (e.server || e.message === "reauth" || tries >= 8) throw e;
          tries += 1;
          await pause(Math.min(1000 * Math.pow(2, tries), 30000));
          try { next = (await dropApi("/drop/api/files/" + made.token, null, "GET")).received; } catch (e2) { /* still away */ }
        }
      }
      if (up.cancelled) {
        try { await dropApi("/drop/api/files/" + made.token + "/remove"); } catch (e) { /* the app discards it with the draft */ }
        up.li.remove();
        return true;
      }
      await dropApi("/drop/api/files/" + made.token + "/finish");
      up.li.remove();
      await shuttleSync();
      return true;
    } catch (e) {
      if (e.message === "reauth") return false;
      if (up.token) { try { await dropApi("/drop/api/files/" + up.token + "/remove"); } catch (e2) { /* see above */ } }
      rowFailed(up, e.server ? e.message : T("Hochladen fehlgeschlagen"));
      return false;
    }
  }
  $(".att-add").addEventListener("click", function () { attInput.click(); });
  attInput.addEventListener("change", function () { addFiles(Array.from(attInput.files)); attInput.value = ""; });
  attList.addEventListener("click", async function (ev) {
    const btn = ev.target.closest(".att-remove");
    if (!btn) return;
    const li = btn.closest("li");
    if (li.dataset.file) {                    // a file that waits in Shuttle for this draft
      try { await dropApi("/drop/api/files/" + li.dataset.file + "/remove"); }
      catch (e) { if (e.message !== "reauth") showError(e.server ? e.message : T("Fehlgeschlagen")); return; }
      await shuttleSync();
      return;
    }
    if (!li.dataset.id) {                     // not stored: waiting, running or failed
      const i = uploads.findIndex(function (up) { return up.li === li; });
      if (i === 0 && uploads[0].shuttle) { uploads[0].cancelled = true; btn.disabled = true; return; }
      if (i === 0 && uploads[0].xhr) uploads[0].xhr.abort();
      else { if (i > 0) uploads.splice(i, 1); li.remove(); }
      return;
    }
    let res, data;
    try { ({ res, data } = await post("/compose/" + draft + "/attachments/" + li.dataset.id + "/delete")); }
    catch (e) { if (e.message !== "reauth") showError(T("Fehlgeschlagen")); return; }
    if (res.ok) renderAttachments(data.attachments); else showError(data.error || res.status);
  });
  window.addEventListener("beforeunload", function (ev) { if (uploads.length && !leaving) ev.preventDefault(); });

  // ---- drop anywhere in the window. Moving text inside the editor carries no files and works as before.
  function hasFiles(ev) { return !!ev.dataTransfer && Array.from(ev.dataTransfer.types).includes("Files"); }
  let dropTimer = null;
  function dropEnd() { clearTimeout(dropTimer); dropArea.hidden = true; }
  ["dragenter", "dragover"].forEach(function (type) {
    document.addEventListener(type, function (ev) {
      if (!hasFiles(ev)) return;
      ev.preventDefault();                    // else the browser would leave the page and open the file
      const can = !busy && !document.querySelector("dialog[open]");
      ev.dataTransfer.dropEffect = can ? "copy" : "none";
      dropArea.hidden = !can;
      clearTimeout(dropTimer);                // dragover repeats while the file is over the window
      dropTimer = setTimeout(dropEnd, 600);
    }, true);
  });
  document.addEventListener("drop", function (ev) {
    if (!hasFiles(ev)) return;
    ev.preventDefault(); ev.stopPropagation();
    dropEnd();
    if (document.querySelector("dialog[open]")) return;
    const files = [], folders = [];
    Array.from(ev.dataTransfer.items).forEach(function (item) {
      if (item.kind !== "file") return;
      const entry = item.webkitGetAsEntry && item.webkitGetAsEntry();
      const file = item.getAsFile();
      if (entry && entry.isDirectory) folders.push(entry.name);
      else if (file) files.push(file);
    });
    addFiles(files);
    if (folders.length) {
      showError((errBox.textContent ? errBox.textContent + " " : "") +
        T("Ordner lassen sich nicht anhängen – bitte die Dateien darin auswählen") + ": " + folders.join(", "));
    }
  }, true);

  // ---- paste screenshots and copied files. Text in the clipboard wins (word processors add a picture of it).
  // Is there text between the tags of the copied piece? Only read as a string, never built.
  function hasText(html) {
    const start = html.lastIndexOf("<!--StartFragment-->"), end = html.lastIndexOf("<!--EndFragment-->");
    const piece = start >= 0 ? html.slice(start, end > start ? end : undefined) : html.slice(Math.max(0, html.search(/<body/i)));
    return piece.split("<").some(function (part) { return part.slice(part.indexOf(">") + 1).split("&nbsp;").join(" ").trim() !== ""; });
  }
  function pastedFiles(data) {
    const files = Array.from(data.files || []);
    if (!files.length) return [];
    const names = files.map(function (f) { return f.name; });
    const lines = data.getData("text/plain").split(/\r?\n/).map(function (l) { return l.trim(); }).filter(Boolean);
    if (lines.some(function (l) { return !names.includes(l.split(/[\\/]/).pop()); })) return [];
    const html = data.getData("text/html");
    if (html && !lines.length && hasText(html)) return [];
    const now = new Date(), two = function (n) { return String(n).padStart(2, "0"); };
    const stamp = now.getFullYear() + "-" + two(now.getMonth() + 1) + "-" + two(now.getDate()) + " " + two(now.getHours()) + "." + two(now.getMinutes());
    const taken = Array.from(attList.querySelectorAll(".att-name")).map(function (el) { return el.textContent; });
    return files.map(function (f) {
      const m = /^image\.(png|jpe?g|gif|webp|bmp|tiff?)$/i.exec(f.name);      // what browsers call a picture without a name
      if (!m) return f;
      let name = "Screenshot " + stamp + "." + m[1], n = 2;
      while (taken.includes(name)) name = "Screenshot " + stamp + " (" + n++ + ")." + m[1];
      taken.push(name);
      return new File([f], name, { type: f.type });
    });
  }
  document.addEventListener("paste", function (ev) {
    if (!ev.clipboardData || busy || document.querySelector("dialog[open]")) return;
    const files = pastedFiles(ev.clipboardData);
    if (!files.length) return;
    ev.preventDefault(); ev.stopPropagation();
    addFiles(files);
  }, true);

  function iconize(el) { return window.maIconize ? window.maIconize(el) : el; }
  // tell open draft/outbox lists in other tabs to refresh
  function changed() {
    try { localStorage.setItem("ma:drafts", String(Date.now())); } catch (e) { /* private mode */ }
  }

  // ------------------------------------------------------------- discard
  $(".discard").addEventListener("click", async function () {
    if (!await window.maAsk({ title: T("Entwurf löschen?"), text: T("Das lässt sich nicht rückgängig machen."), ok: T("Löschen"), danger: true })) return;
    const { res, data } = await post("/compose/" + draft + "/delete");
    if (res.ok) {
      dirty = false;
      changed();
      leave("/drafts");
    }
    else showError(data.error || res.status);
  });

  // ---------------------------------------------------------------- send
  const sent = $(".compose-sent"), undoBtn = $(".undo-send");
  const warnBox = $(".compose-warnings");
  const sendBtn = $(".send");
  let countdown = null, starting = false;

  function lock(on) {
    busy = on;
    form.querySelectorAll("input, select, textarea, .send, .discard, .att-add, .att-remove, .rcpt button, .pick-contacts, .editor-bar button").forEach(function (el) { el.disabled = on; });
    if (editor) editor.contentEditable = on ? "false" : "true";
  }

  async function send(confirm) {            // one at a time: a double click sends once
    if (busy || starting) return;
    starting = true;
    try { await sendNow(confirm); } finally { starting = false; }
  }
  async function sendNow(confirm) {
    showError("");
    warnBox.hidden = true;
    if (!await recipientsOk()) return;
    if (attList.querySelector("li.failed")) {   // never without a file the writer believes is attached
      showError(T("Eine Datei wurde nicht hochgeladen – bitte entfernen (×) oder neu anhängen, dann senden."));
      return;
    }
    if (uploading) {
      const label = sendBtn.querySelector("span"), text = label.textContent;
      label.textContent = T("Anhang lädt …"); sendBtn.disabled = true;
      while (uploading) await uploading;
      label.textContent = text; sendBtn.disabled = false;
      return sendNow(confirm);
    }
    await save();
    if (stale) return;                  // an older state is never sent (SR5 C5-04); save() said why
    const payload = Object.assign(fields(), { confirm: !!confirm });
    lock(true);
    let res, data;
    try {
      ({ res, data } = await post("/compose/" + draft + "/send", payload));
    } catch (e) {
      lock(false);
      if (e.message !== "reauth") showError(T("Senden fehlgeschlagen") + ": " + e.message);
      return;
    }
    if (data.version) version = data.version;       // sending stored the text: "send anyway" and undo go on from there
    if (res.status === 409 && data.warnings) {
      lock(false);
      const ul = warnBox.querySelector("ul");
      ul.textContent = "";
      data.warnings.forEach(function (w) {
        const li = document.createElement("li");
        li.textContent = w.text + (w.detail ? " – " + w.detail : "");
        ul.append(li);
      });
      warnBox.hidden = false;
      warnBox.querySelector(".send-anyway").focus();
      return;
    }
    if (!res.ok) { lock(false); showError(data.error || data.detail || ("HTTP " + res.status)); checkCrypto(); return; }
    dirty = false;
    changed();
    startCountdown(data.outgoing_id, data.undo_seconds);
  }

  // The mail is in the outbox and leaves on its own – also with this window closed.
  const CLOSE_OK = "Du kannst dieses Fenster schließen.";
  // Narrow screens write in the tab of the mail list (app.js leaves the place to return to):
  // after sending or discarding the list comes back; there is no window to close.
  function backHere() {
    try {
      const to = window.matchMedia("(max-width: 760px)").matches && sessionStorage.getItem("ma:back");
      return to && to.charAt(0) === "/" && to.charAt(1) !== "/" && to.charAt(1) !== "\\" ? to : "";
    } catch (e) { return ""; }
  }
  function leave(fallback) {
    const to = backHere();
    try { sessionStorage.removeItem("ma:back"); } catch (e) { /* private mode */ }
    if (to) { window.location.replace(to); return; }
    window.close();
    if (fallback) window.location.href = fallback;
  }
  (function () { const to = backHere(), a = sent.querySelector("a.primary"); if (to && a) a.href = to; })();
  function showSent(title, note, opts) {
    if (backHere()) note = String(note).replace(CLOSE_OK, "").trim();
    form.hidden = true; sent.hidden = false;
    sent.querySelector(".sent-title").textContent = T(title);
    sent.querySelector(".sent-note").textContent = T(note);
    sent.querySelector(".sent-outbox").hidden = !(opts && opts.outbox);
    undoBtn.hidden = !(opts && opts.undo);
  }
  function backToEditor(text) {
    clearInterval(countdown);
    sent.hidden = true; form.hidden = false;
    lock(false);
    status.textContent = text ? T(text) : "";
    shuttleSync();                      // files that went by Shuttle wait for the draft again
  }
  function startCountdown(id, seconds) {
    lock(true);
    sent.dataset.id = id;
    let left = seconds;
    showSent("Deine Mail wird automatisch gesendet.", CLOSE_OK, { undo: left > 0 });
    sent.querySelector("a.primary").focus();
    function tick() {
      if (left > 0) {
        undoBtn.textContent = T("Rückgängig") + " (" + (LANG === "en" ? left + " s left)" : "noch " + left + " s)");
        left -= 1;
      } else {
        clearInterval(countdown);
        undoBtn.hidden = true;
        poll(id);
      }
    }
    countdown = setInterval(tick, 1000);
    tick();
  }

  async function poll(id) {
    for (let i = 0; i < 90; i++) {
      await new Promise(function (r) { setTimeout(r, 2000); });
      let s;
      try {
        const res = await fetch("/outbox/" + id, { credentials: "same-origin" });
        if (!res.ok) continue;
        s = await res.json();
      } catch (e) { continue; }       // offline: the server sends all the same
      if (s.state === "sent") {
        changed();
        showSent("Gesendet ✓", CLOSE_OK);
        setTimeout(function () { leave(); }, 1500);
        return;
      }
      if (s.state === "failed") { backToEditor(); showError(T("Senden fehlgeschlagen") + ": " + (s.error || "")); return; }
      if (s.state === "uncertain") {
        showSent("Unklar, ob die Mail angekommen ist", "Die Verbindung brach beim Senden ab. Der Postausgang zeigt, was du tun kannst.", { outbox: true });
        return;
      }
      if (s.state === "queued" && s.error) {
        showSent("Das Senden hat noch nicht geklappt", "Die App versucht es von selbst noch einmal. Du kannst dieses Fenster schließen.", { outbox: true });
        return;
      }
      if (s.state === "cancelled") { backToEditor("Abgebrochen – weiter bearbeiten"); return; }   // undone in the outbox
    }
  }

  undoBtn.addEventListener("click", async function () {
    clearInterval(countdown);
    const id = sent.dataset.id;
    undoBtn.hidden = true;
    let res;
    try { ({ res } = await post("/outbox/" + id + "/cancel")); } catch (e) { poll(id); return; }
    if (res.ok) { changed(); backToEditor("Abgebrochen – weiter bearbeiten"); return; }
    showSent("Zu spät – die Mail ist schon unterwegs", CLOSE_OK);
    poll(id);
  });

  // Enter in a field never sends: only the button or Ctrl/⌘ + Enter does
  form.addEventListener("submit", function (ev) { ev.preventDefault(); });
  sendBtn.addEventListener("click", function () { send(false); });
  form.elements.subject.addEventListener("keydown", function (ev) {
    if (ev.key !== "Enter" || ev.metaKey || ev.ctrlKey || ev.isComposing) return;
    ev.preventDefault();
    (htmlMode() ? editor : plain).focus();
  });
  $(".send-anyway").addEventListener("click", function () { send(true); });
  $(".back-to-edit").addEventListener("click", function () { warnBox.hidden = true; });
  document.addEventListener("keydown", function (ev) {
    if (document.querySelector("dialog[open]")) return;
    if ((ev.metaKey || ev.ctrlKey) && ev.key === "Enter" && !busy) { ev.preventDefault(); send(false); }
  });
  if (page.dataset.pending) startCountdown(page.dataset.pending, parseInt(page.dataset.left, 10) || 0);

  // ---------------------------------------------------------- recipients
  // The form keeps the addresses as text, "Name <address>, …" (hidden field); here each one is a
  // card. Whether an address is usable is decided by the server, by the same rules as when sending.
  // the picture of a contact (its address is the picture's hash: only that is taken from the answer)
  function face(sha, cls) {
    const img = document.createElement("img");
    img.className = cls; img.alt = ""; img.loading = "lazy";
    if (/^[0-9a-f]{64}$/.test(sha)) img.src = "/contacts/photo/" + sha;
    return img;
  }
  const checked = new Map();                 // text of a card -> { problem, warning }
  const lists = {};                          // to / cc / bcc
  let checkTimer = null;

  function parts(text, seps) {               // split outside quotes and <…>
    const out = []; let cur = "", quoted = false, angle = false;
    for (const ch of text) {
      if (ch === '"' && !angle) quoted = !quoted;
      else if (ch === "<" && !quoted) angle = true;
      else if (ch === ">" && !quoted) angle = false;
      if (seps.includes(ch) && !quoted && !angle) { out.push(cur.trim()); cur = ""; } else cur += ch;
    }
    out.push(cur.trim());
    return out.filter(Boolean);
  }
  function quoteName(entry) {                // Muster, Max <a@b> -> "Muster, Max" <a@b>
    const m = /^([^"<>]+)<([^<>]+)>$/.exec(entry);
    return m && /[,;]/.test(m[1]) ? '"' + m[1].trim() + '" <' + m[2].trim() + ">" : entry;
  }
  function entries(text) {
    text = text.replace(/[\r\n\t]+/g, ";");
    const out = [];
    parts(text, ";").forEach(function (part) {
      const list = parts(part, ",");
      list.forEach(function (entry, i) {
        // "Muster, Max <a@b>": a word without @ and dot before a name with an address belongs to it
        const next = list[i + 1];
        if (/^[\p{L}][\p{L}'’ -]*$/u.test(entry) && next && /^[^"<>@]+<[^<>]+@[^<>]+>$/.test(next)) {
          list[i + 1] = entry + ", " + next;
          return;
        }
        const words = entry.split(/\s+/);
        if (words.length > 1 && words.every(function (w) { return /^[^\s<>"]+@[^\s<>"]+$/.test(w); })) out.push(...words);
        else out.push(quoteName(entry));
      });
    });
    return out;
  }
  function address(entry) { const m = /<([^<>]*)>\s*$/.exec(entry); return (m ? m[1] : entry).trim(); }
  function shownName(entry) {
    const m = /^(.*?)<[^<>]*>\s*$/.exec(entry);
    return (m && m[1].trim().replace(/^"(.*)"$/, "$1").replace(/\\(.)/g, "$1").trim()) || address(entry);
  }

  form.querySelectorAll(".rcpts").forEach(function (wrap) {
    const input = wrap.querySelector("input.addr"), store = form.elements[wrap.dataset.for];
    const notes = document.createElement("span");
    notes.className = "rcpt-notes"; notes.setAttribute("aria-live", "polite");
    wrap.closest(".frow").append(notes);
    const list = { input: input, cards: [] };
    lists[wrap.dataset.for] = list;

    function write() {                       // cards and what is being typed, as the server expects it
      const typed = input.value.trim();
      const text = list.cards.concat(typed ? [typed] : []).join(", ");
      if (text === store.value) return;
      store.value = text; dirty = true; cryptoSoon(); shuttleSoon();
    }
    list.draw = function () {
      wrap.querySelectorAll(".rcpt").forEach(function (el) { el.remove(); });
      notes.textContent = "";
      list.cards.forEach(function (entry, i) {
        const chip = document.createElement("span"), text = document.createElement("button"), del = document.createElement("button");
        const state = checked.get(entry) || {}, why = state.problem || state.warning || "";
        chip.className = "rcpt" + (state.problem ? " bad" : state.warning ? " odd" : "");
        text.type = del.type = "button";
        text.className = "rcpt-text";
        const shown = document.createElement("span");
        shown.className = "rcpt-name"; shown.textContent = shownName(entry);
        if (state.photo) text.append(face(state.photo, "rcpt-face"));
        text.append(shown);
        if (shownName(entry) !== address(entry)) {
          // the name is whatever the mail answered to said: the address is what the mail goes to,
          // so it is always on the card – also where there is no pointer to hover with
          const addr = document.createElement("span");
          addr.className = "rcpt-addr"; addr.textContent = address(entry);
          text.append(addr);
        }
        text.title = address(entry) + (why ? " – " + why : "") + " (" + T("anklicken zum Ändern") + ")";
        del.className = "rcpt-del"; del.textContent = "×"; del.setAttribute("aria-label", T("Entfernen") + ": " + shownName(entry) + (shownName(entry) !== address(entry) ? " <" + address(entry) + ">" : ""));
        text.addEventListener("click", function () { list.commit(); list.take(i); input.value = entry; write(); input.focus(); });
        del.addEventListener("click", function () { list.take(i); input.focus(); });
        chip.append(text, del);
        wrap.insertBefore(chip, input);
        if (why) {
          const note = document.createElement("span");
          note.className = state.problem ? "bad" : "odd";
          note.textContent = (state.problem ? shownName(entry) + ": " : "⚠ ") + why;
          iconize(note);
          notes.append(note);
        }
      });
    };
    list.take = function (i) { list.cards.splice(i, 1); list.draw(); write(); };
    list.add = function (text) {
      const have = list.cards.map(function (e) { return address(e).toLowerCase(); });
      entries(text).forEach(function (entry) {
        if (have.includes(address(entry).toLowerCase())) return;       // once is enough
        have.push(address(entry).toLowerCase()); list.cards.push(entry);
      });
      list.draw(); write(); checkSoon();
    };
    list.commit = function () { const text = input.value; input.value = ""; if (text.trim()) list.add(text); };
    list.has = function (addr) { return list.cards.some(function (e) { return address(e).toLowerCase() === addr.toLowerCase(); }); };

    input.addEventListener("input", write);
    input.addEventListener("keydown", function (ev) {
      if (ev.isComposing || ev.metaKey || ev.ctrlKey) return;
      const typed = input.value.trim(), open = (typed.match(/"/g) || []).length % 2 === 1;
      if (!box.hidden && active >= 0 && (ev.key === "Enter" || ev.key === "Tab")) return;   // takes the suggestion, see below
      if (ev.key === "Enter") {
        ev.preventDefault(); list.commit();
      } else if (ev.key === "Tab" && typed && !ev.shiftKey) list.commit();
      else if ((ev.key === "," || ev.key === ";") && !open && typed.includes("@")) { ev.preventDefault(); list.commit(); }
      else if (ev.key === "Backspace" && !input.value && list.cards.length) { ev.preventDefault(); list.take(list.cards.length - 1); }
    });
    input.addEventListener("paste", function (ev) {
      const text = ev.clipboardData ? ev.clipboardData.getData("text/plain") : "";
      if (!text.includes("@")) return;                                  // a name: just typed text
      ev.preventDefault();
      const all = input.value.slice(0, input.selectionStart) + text + input.value.slice(input.selectionEnd);
      input.value = ""; list.add(all);
    });
    input.addEventListener("blur", list.commit);
    // a card is redrawn when the field loses the focus: keep it there until the click is through
    wrap.addEventListener("mousedown", function (ev) { if (ev.target.closest(".rcpt")) ev.preventDefault(); });
    wrap.addEventListener("click", function (ev) { if (ev.target === wrap) input.focus(); });

    list.cards = entries(store.value);
    list.draw();
  });
  function allCards() { return [].concat(...Object.values(lists).map(function (l) { return l.cards; })); }
  async function checkCards() {
    const open = allCards().filter(function (e) { return !checked.has(e); });
    if (!open.length) return;
    let res, data;
    try { ({ res, data } = await post("/compose-check", { addresses: open })); } catch (e) { return; }
    if (!res.ok) return;
    data.addresses.forEach(function (a, i) { checked.set(open[i], a); });
    Object.values(lists).forEach(function (l) { l.draw(); });
  }
  function checkSoon() { clearTimeout(checkTimer); checkTimer = setTimeout(checkCards, 100); }
  checkSoon();
  // before sending: what is still being typed counts, an unusable address is shown instead of sent
  async function recipientsOk() {
    Object.values(lists).forEach(function (l) { l.commit(); });
    await checkCards();
    for (const l of Object.values(lists)) {
      const bad = l.cards.find(function (e) { return (checked.get(e) || {}).problem; });
      if (bad) {
        showError(T("Diese Adresse stimmt nicht") + ": " + address(bad) + " – " + checked.get(bad).problem);
        l.input.focus();
        return false;
      }
    }
    return true;
  }

  // --------------------------------------------------------- suggestions
  const box = $(".suggest");
  let target = null, timer = null, active = -1;
  function place(input) {
    const r = input.closest(".rcpts").getBoundingClientRect();
    box.style.setProperty("--x", (r.left + window.scrollX) + "px");
    box.style.setProperty("--y", (r.bottom + window.scrollY) + "px");
    box.style.setProperty("--w", r.width + "px");
  }
  function choose(li) {
    box.hidden = true;
    target.input.value = ""; target.add(li.dataset.value); target.input.focus();
  }
  Object.values(lists).forEach(function (list) {
    const input = list.input;
    let asked = 0;
    input.addEventListener("input", function () {
      clearTimeout(timer);
      const token = input.value.trim(), mine = ++asked;
      if (token.length < 2) { box.hidden = true; return; }
      timer = setTimeout(async function () {
        const res = await fetch("/compose-contacts?q=" + encodeURIComponent(token), { credentials: "same-origin" });
        if (!res.ok) return;
        const data = await res.json();
        if (mine !== asked || input.value.trim() !== token) return;     // meanwhile entered or typed on
        box.textContent = ""; active = -1; target = list;
        data.suggestions.forEach(function (s) {
          const li = document.createElement("li");
          li.setAttribute("role", "option");
          li.dataset.value = s.name ? '"' + s.name.replace(/["\\]/g, "") + '" <' + s.address + ">" : s.address;
          if (s.contact) {   // address book entries: first, marked, name in bold
            li.className = "contact";
            const n = document.createElement("strong");
            n.textContent = (s.photo ? "" : "👤 ") + (s.name || s.address);
            iconize(n);
            if (s.photo) li.appendChild(face(s.photo, "sg-face"));
            li.appendChild(n);
            li.appendChild(document.createTextNode(" <" + s.address + ">"));
            if (s.label) { const l = document.createElement("span"); l.className = "lbl"; l.textContent = s.label; li.appendChild(l); }
          } else {
            li.textContent = s.name ? s.name + " <" + s.address + ">" : s.address;
          }
          li.addEventListener("mousedown", function (ev) { ev.preventDefault(); choose(li); });
          box.append(li);
        });
        if (data.suggestions.length) { place(input); box.hidden = false; } else box.hidden = true;
      }, 150);
    });
    input.addEventListener("keydown", function (ev) {
      if (box.hidden) return;
      const items = Array.from(box.children);
      if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        ev.preventDefault();
        active = (active + (ev.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
        items.forEach(function (li, i) { li.classList.toggle("active", i === active); });
      } else if ((ev.key === "Enter" || ev.key === "Tab") && active >= 0) { ev.preventDefault(); choose(items[active]); }
      else if (["Escape", "Enter", "Tab", ",", ";"].includes(ev.key)) box.hidden = true;
    });
    input.addEventListener("blur", function () { setTimeout(function () { box.hidden = true; }, 150); });
  });

  // ---------------------------------------------------- address book picker
  const picker = $(".contact-picker");
  let pickFor = null, pickTimer = null;
  async function loadPicker() {
    const q = $(".cpk-filter", picker).value;
    const res = await fetch("/contacts.json?limit=200&q=" + encodeURIComponent(q), { credentials: "same-origin" });
    if (!res.ok) return;
    const rows = await res.json();
    const list = $(".cpk-list", picker);
    list.textContent = "";
    rows.forEach(function (r) {
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.type = "button";
      b.dataset.value = r.name ? '"' + r.name.replace(/["\\]/g, "") + '" <' + r.address + ">" : r.address;
      const n = document.createElement("strong"); n.textContent = r.name || r.address;
      if (r.photo) b.appendChild(face(r.photo, "sg-face"));
      else { const gap = document.createElement("span"); gap.className = "sg-face none"; b.appendChild(gap); }
      b.appendChild(n); b.appendChild(document.createTextNode(" " + r.address));
      if (r.label) { const l = document.createElement("span"); l.className = "lbl"; l.textContent = r.label; b.appendChild(l); }
      if (pickFor.has(r.address)) b.classList.add("on");
      li.appendChild(b); list.appendChild(li);
    });
    $(".cpk-empty", picker).hidden = rows.length > 0;
  }
  if (picker) {
    form.addEventListener("click", function (ev) {
      const btn = ev.target.closest(".pick-contacts");
      if (!btn) return;
      ev.preventDefault();
      pickFor = lists[btn.dataset.for];
      pickFor.commit();
      $(".cpk-target", picker).textContent = btn.closest(".frow").querySelector("label").textContent.trim();
      $(".cpk-filter", picker).value = "";
      loadPicker();
      picker.showModal();
      $(".cpk-filter", picker).focus();
    });
    $(".cpk-filter", picker).addEventListener("input", function () {
      clearTimeout(pickTimer); pickTimer = setTimeout(loadPicker, 150);
    });
    picker.addEventListener("click", function (ev) {
      const b = ev.target.closest(".cpk-list button");
      if (b && pickFor && !b.classList.contains("on")) {
        pickFor.add(b.dataset.value);
        b.classList.add("on");
      }
      if (ev.target.closest(".cpk-done")) { picker.close(); pickFor.input.focus(); }
    });
  }
  // ------------------------------------------------------------ formatted text (HTML editor)
  // The server cleans everything again (composehtml.clean); this only keeps pasted
  // content tidy while writing.
  const ALLOWED = { P: 1, BR: 1, DIV: 1, B: 1, STRONG: 1, I: 1, EM: 1, U: 1, S: 1, STRIKE: 1, UL: 1, OL: 1,
                    LI: 1, A: 1, BLOCKQUOTE: 1, H1: 1, H2: 1, H3: 1, SMALL: 1, HR: 1, PRE: 1, CODE: 1 };
  const DROP = { SCRIPT: 1, STYLE: 1, TITLE: 1, HEAD: 1, TEMPLATE: 1, NOSCRIPT: 1, IFRAME: 1, OBJECT: 1,
                 SVG: 1, MATH: 1, TEXTAREA: 1, SELECT: 1, IMG: 1, VIDEO: 1, AUDIO: 1, META: 1, LINK: 1 };
  function safeHref(href) { return /^(https?:|mailto:)/i.test((href || "").trim()) ? href.trim() : null; }
  function tidy(node, doc) {
    const out = doc.createDocumentFragment();
    node.childNodes.forEach(function (ch) {
      if (ch.nodeType === 3) { out.appendChild(doc.createTextNode(ch.nodeValue)); return; }
      if (ch.nodeType !== 1 || DROP[ch.tagName]) return;
      const inner = tidy(ch, doc);
      if (!ALLOWED[ch.tagName]) { out.appendChild(inner); return; }
      const el = doc.createElement(ch.tagName);
      if (ch.tagName === "A") { const h = safeHref(ch.getAttribute("href")); if (h) el.setAttribute("href", h); }
      el.appendChild(inner);
      out.appendChild(el);
    });
    return out;
  }
  function textToHtml(text) {   // same rules as composehtml.from_text on the server
    const box = document.createElement("div");
    const stack = [box];
    let para = null;
    (text || "").replace(/\r\n/g, "\n").split("\n").forEach(function (line) {
      const m = /^((?:>\s?)*)(.*)$/.exec(line);
      const level = (m[1].match(/>/g) || []).length, body = m[2];
      if (level !== stack.length - 1) para = null;
      while (stack.length - 1 < level) {
        const q = document.createElement("blockquote"); q.setAttribute("type", "cite");
        stack[stack.length - 1].appendChild(q); stack.push(q);
      }
      while (stack.length - 1 > level) stack.pop();
      if (!body.trim()) { para = null; return; }
      if (!para) { para = document.createElement("p"); stack[stack.length - 1].appendChild(para); }
      else para.appendChild(document.createElement("br"));
      para.appendChild(document.createTextNode(body));
    });
    if (!box.firstChild) box.innerHTML = "<p><br></p>";
    return box.innerHTML;
  }
  function ownHtmlText() {   // the editor's text above the first quote
    let text = "";
    for (const ch of editor.childNodes) {
      if (ch.nodeType === 1 && ch.tagName === "BLOCKQUOTE") break;
      const t = ch.textContent || "";
      if (/^(Am|On) .{3,200}(schrieb|wrote).*:\s*$|^-{3,} ?(Weitergeleitete|Forwarded)/.test(t.trim())) break;
      text += t + "\n\n";
    }
    return text.trim();
  }
  if (editor) {
    const tools = $(".fmt-tools"), toggle = $(".fmt-toggle");
    try { document.execCommand("styleWithCSS", false, false); } catch (e) { /* older browsers */ }
    try { document.execCommand("defaultParagraphSeparator", false, "p"); } catch (e) { /* idem */ }
    toggle.addEventListener("click", async function () {
      if (htmlMode()) {
        if (!await window.maAsk({ title: T("Formatierung entfernen?"), text: T("Du schreibst dann als Klartext weiter."), ok: T("Entfernen") })) return;
        plain.value = editor.innerText.replace(/\n{3,}/g, "\n\n");
        editor.hidden = true; tools.hidden = true; plain.hidden = false;
        toggle.setAttribute("aria-pressed", "false");
        plain.focus();
      } else {
        editor.innerHTML = textToHtml(plain.value);
        plain.hidden = true; editor.hidden = false; tools.hidden = false;
        toggle.setAttribute("aria-pressed", "true");
        editor.focus();
      }
      dirty = true;
    });
    async function link() {
      const sel = window.getSelection();
      const range = sel && sel.rangeCount ? sel.getRangeAt(0) : null;
      const asked = await window.maAsk({ title: T("Link einfügen"), text: T("Adresse des Links (https://… oder mailto:…)"),
        value: "https://", ok: T("Einfügen"),
        check: function (url) {
          if (!safeHref(url)) return T("Nur Links mit https://, http:// oder mailto: sind erlaubt.");
          return /^(https?:\/*|mailto:)$/i.test(url) ? T("Bitte eine Adresse eingeben.") : null;
        } });
      if (!asked) return;
      const href = safeHref(asked.value);
      editor.focus();
      if (range) { sel.removeAllRanges(); sel.addRange(range); }
      if (range && !range.collapsed) document.execCommand("createLink", false, href);
      else document.execCommand("insertHTML", false, '<a href="' + href.replace(/"/g, "%22") + '">' +
                                href.replace(/[&<>]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]; }) + "</a>");
      dirty = true;
    }
    tools.addEventListener("mousedown", function (ev) { if (ev.target.closest("button")) ev.preventDefault(); });
    tools.addEventListener("click", function (ev) {
      const b = ev.target.closest("button");
      if (!b) return;
      editor.focus();
      if (b.dataset.cmd === "createLink") { link(); return; }
      if (b.dataset.cmd) document.execCommand(b.dataset.cmd, false, null);
      if (b.dataset.block) {
        const block = b.dataset.block;
        const cur = document.queryCommandValue("formatBlock").toLowerCase();
        document.execCommand("formatBlock", false, cur === block && block !== "p" ? "p" : block);
      }
      dirty = true;
    });
    editor.addEventListener("keydown", function (ev) {
      if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "k") { ev.preventDefault(); link(); }
    });
    editor.addEventListener("paste", function (ev) {
      const data = ev.clipboardData;
      if (!data) return;
      ev.preventDefault();
      const html = data.getData("text/html");
      if (html) {
        const doc = new DOMParser().parseFromString(html, "text/html");
        const box = document.createElement("div");
        box.appendChild(tidy(doc.body, document));
        document.execCommand("insertHTML", false, box.innerHTML);
      } else {
        document.execCommand("insertText", false, data.getData("text/plain"));
      }
      dirty = true;
    });
    editor.addEventListener("click", function (ev) {   // links in the editor are edited, not opened
      if (ev.target.closest("a")) ev.preventDefault();
    });
  }
})();
