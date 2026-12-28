// mail-analyzer: the Shuttle page – choosing or dropping files, sending them piece by piece
// (an upload that broke off goes on where it stopped), and what the cards can do.
(function () {
  "use strict";
  const root = document.querySelector("main.shuttle");
  if (!root) return;
  const LANG = document.documentElement.lang || "de";
  const EN = {
    "Bereit": "Ready",
    "Aktualisieren fehlgeschlagen. Bitte versuche es noch einmal.": "Refreshing failed. Please try again.",
    "Loslassen zum Aktualisieren": "Release to refresh",
    "Zum Aktualisieren ziehen": "Pull to refresh",
    "Wird aktualisiert …": "Refreshing …",
    "Wird gesendet, sobald alles oben ist": "Sends as soon as everything is up",
    "Alles hochgeladen. Bereit zum Senden.": "Everything is uploaded. Ready to send.",
    "Alles hochgeladen. Wähle noch, wer es bekommen soll.": "Everything is uploaded. Choose who is to get it.",
    "Eine Datei wurde nicht hochgeladen. Entferne sie (×) oder wähle sie noch einmal.": "One file was not uploaded. Remove it (×) or choose it again.",
    "Wartet": "Waiting",
    "Entfernen": "Remove",
    "Zu groß: Eine Datei darf hier höchstens {size} haben.": "Too large: a file may have at most {size} here.",
    "Die Datei ist leer.": "The file is empty.",
    "Dateien dieser Art nimmt Shuttle nicht an (Muster {pattern}).": "Shuttle does not take files of this kind (pattern {pattern}).",
    "So viele Dateien passen nicht in eine Sendung.": "That many files do not fit into one transfer.",
    "Dafür reicht dein Platz in Shuttle nicht.": "Your space in Shuttle is not enough for this.",
    "Bitte wähle mindestens einen Empfänger.": "Please choose at least one recipient.",
    "Wird hochgeladen … {done} von {all}": "Uploading … {done} of {all}",
    "Verbindung unterbrochen. Neuer Versuch …": "Connection lost. Trying again …",
    "Hochladen fehlgeschlagen:": "Upload failed:",
    "Gesendet.": "Sent.",
    "Gesendet. Die Mail an die Empfänger konnte nicht gesendet werden:": "Sent. The mail to the recipients could not be sent:",
    "Lass diese Seite offen, bis alles hochgeladen ist.": "Keep this page open until everything is uploaded.",
    "Nicht gespeichert:": "Not saved:",
    "Verbindung fehlgeschlagen": "Connection failed",
    "Abbrechen": "Cancel",
    "Noch nicht fertig": "Not finished yet",
    "Es wird noch hochgeladen. Wenn du die Seite verlässt, bricht das ab.": "Files are still being uploaded. Leaving the page stops that.",
    "Eine geteilte Datei wartet. Wähle, an wen sie gehen soll – dann wird sie hochgeladen.": "One shared file is waiting. Choose who it is for – then it is uploaded.",
    "{n} geteilte Dateien warten. Wähle, an wen sie gehen sollen – dann werden sie hochgeladen.": "{n} shared files are waiting. Choose who they are for – then they are uploaded.",
    "Verwerfen": "Discard",
    "Die geteilten Dateien sind nicht angekommen. Bitte teile sie noch einmal.": "The shared files did not arrive. Please share them again.",
  };
  const T = function (t, vars) {
    let out = (LANG === "en" && EN[t]) || t;
    Object.keys(vars || {}).forEach(function (k) { out = out.replace("{" + k + "}", vars[k]); });
    return out;
  };
  const $ = function (sel, el) { return (el || root).querySelector(sel); };
  const CHUNK = Number(root.dataset.chunk) || 8388608;
  const MAX_FILE = Number(root.dataset.maxFile) || 0;
  const MAX_FILES = Number(root.dataset.maxFiles) || 200;
  let FREE = Number(root.dataset.free) || 0;
  const JSON_HEAD = { "Accept": "application/json", "Content-Type": "application/json" };

  function size(n) {
    const units = ["B", "KB", "MB", "GB"];
    let i = 0;
    while (n >= 1024 && i < units.length - 1) { n /= 1024; i += 1; }
    return (i ? n.toFixed(1) : String(n)) + " " + units[i];
  }

  async function call(url, body, method) {
    const res = await fetch(url, { method: method || "POST", credentials: "same-origin", headers: JSON_HEAD,
                                   body: body === undefined ? undefined : JSON.stringify(body) });
    let data = {};
    try { data = await res.json(); } catch (e) { /* not JSON */ }
    if (res.status === 401 && data.reauth) { window.location.href = data.reauth; throw new Error("reauth"); }
    if (!res.ok || data.ok === false) { const err = new Error(data.error || String(res.status)); err.server = true; throw err; }
    return data;
  }

  function say(text, bad) {
    const state = $(".sh-state");
    if (!state) { if (bad && window.maAsk) window.maAsk({ title: text }); return; }
    state.textContent = text;
    state.className = "sh-state " + (bad ? "bad" : "muted");
  }

  // ------------------------------------------------------------ the cards
  root.addEventListener("click", async function (ev) {
    const btn = ev.target.closest("[data-act]");
    if (!btn) return;
    const card = btn.closest("[data-token]");
    const act = btn.dataset.act;
    if (btn.dataset.confirm && window.maAsk) {
      const parts = btn.dataset.confirm.split("? ");
      const answer = await window.maAsk({ title: parts.length > 1 ? parts[0] + "?" : btn.dataset.confirm,
                                          text: parts.slice(1).join("? "), ok: btn.dataset.ok || btn.textContent.trim(),
                                          danger: !!btn.dataset.danger });
      if (!answer || !answer.ok) return;
    }
    btn.disabled = true;
    try {
      if (act === "mute" || act === "unmute") await call("/drop/api/mute", { peer: Number(btn.dataset.peer), on: act === "mute" });
      else if (act === "forget") await call("/drop/api/groups/forget", { key: btn.dataset.key });
      else if (act === "send") await call("/drop/api/transfers/" + card.dataset.token + "/send", { mail: root.dataset.mail === "1" });
      else await call("/drop/api/transfers/" + card.dataset.token + "/" + act);
      // back to the conversation this happened in (the transfer itself may be gone now)
      const back = (act === "forget" || !root.dataset.conv ? "/shuttle" : "/shuttle?c=" + root.dataset.conv)
        + (btn.closest(".sh-gear") ? "#sh-settings" : "");       // changed in the settings: they stay open
      if (window.location.pathname + window.location.search + window.location.hash === back) window.location.reload();
      else window.location.href = back;
      if (back.indexOf("#") >= 0 && window.location.pathname + window.location.search === back.split("#")[0]) window.location.reload();
    } catch (e) {
      btn.disabled = false;
      if (e.message !== "reauth") say(T("Nicht gespeichert:") + " " + (e.server ? e.message : T("Verbindung fehlgeschlagen")), true);
    }
  });
  root.addEventListener("change", async function (ev) {
    const sel = ev.target.closest("select.sh-extend");
    if (!sel || !sel.value) return;
    const card = sel.closest("[data-token]");
    try {
      await call("/drop/api/transfers/" + card.dataset.token + "/extend", { days: Number(sel.value) });
      window.location.reload();
    } catch (e) {
      sel.value = "";
      say(T("Nicht gespeichert:") + " " + (e.server ? e.message : T("Verbindung fehlgeschlagen")), true);
    }
  });
  const focus = $(".sh-card.focus"), msgs = $(".sh-msgs");
  if (msgs) msgs.scrollTop = msgs.scrollHeight;          // the newest is at the bottom, next to the form
  if (focus) { focus.scrollIntoView({ block: "center" }); focus.focus({ preventScroll: true }); }
  // the gear: what I set for Shuttle lies folded at the end of the page
  const gear = $(".sh-gear");
  function openGear() {
    if (!gear) return;
    gear.open = true;
    gear.scrollIntoView({ block: "start" });
  }
  if (gear && (window.location.hash === "#sh-settings" || window.location.hash === "#prefs")) openGear();
  root.addEventListener("click", function (ev) {
    if (ev.target.closest(".sh-gear-btn")) { ev.preventDefault(); openGear(); }
  });
  if ($(".sh-stage") && new Date().getMonth() === 11) $(".sh-stage").classList.add("xmas");      // a hat for the dog
  // several people at once: their conversation, whether there is something in it yet or not
  const people = $(".sh-people");
  if (people) {
    people.addEventListener("change", function () {
      const ids = Array.prototype.map.call(people.querySelectorAll("input[type=checkbox]:checked"), function (el) { return Number(el.value); })
        .sort(function (a, b) { return a - b; });
      people.elements.c.value = ids.join("-");
      people.querySelector("button").disabled = !ids.length;
    });
  }

  // ------------------------------------------------------- quick sharing
  // Files go up as soon as they are chosen, into a transfer of the page's own; the form can be
  // filled in meanwhile, and more files can follow. "Senden" names the receivers and sends –
  // pressed while files are still on their way, it sends as soon as all of them are there.
  const form = $(".sh-form");
  if (!form) return;
  const input = $(".sh-input"), queue = $(".sh-queue"), submit = $("button[type=submit]", form);
  const overlay = $(".sh-overlay"), stage = $(".sh-stage"), layer = $(".s-parcels"), count = $(".s-count");
  const SEND = submit.textContent, MB = 1024 * 1024, NS = "http://www.w3.org/2000/svg";
  const CALM = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const items = [];        // { file, name, size, row, bar, note, del, state, token, parcel, done, cancelled }
  let transfer = "", opening = null, running = false, armed = false, sending = false, lock = null;

  // names Shuttle does not take (the server checks again, and the content too)
  let BLOCKED = [];
  try { BLOCKED = JSON.parse(root.dataset.blocked || "[]"); } catch (e) { BLOCKED = []; }
  function blockedBy(name) {
    name = String(name).trim().toLowerCase().replace(/[. ]+$/, "");
    return BLOCKED.find(function (p) {
      const rx = "^" + p.split("").map(function (c) { return c === "*" ? ".*" : c === "?" ? "." : c.replace(/[.+^${}()|[\]\\]/g, "\\$&"); }).join("") + "$";
      return new RegExp(rx).test(name);
    }) || "";
  }
  const sleep = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };
  const some = function (states) { return items.filter(function (p) { return states.indexOf(p.state) >= 0; }); };

  // ----------------------------------------------------- the stage
  function parcelFor(item) {
    if (!layer) return;
    const s = item.size > 200 * MB ? 30 : item.size > 10 * MB ? 23 : 16;
    const g = document.createElementNS(NS, "g"), box = document.createElementNS(NS, "rect"), band = document.createElementNS(NS, "path");
    g.setAttribute("class", "s-parcel");
    box.setAttribute("x", 0); box.setAttribute("y", -s); box.setAttribute("width", s); box.setAttribute("height", s); box.setAttribute("rx", 3);
    band.setAttribute("d", "M0 " + (-s / 2) + "h" + s + "M" + (s / 2) + " " + (-s) + "v" + s);
    g.append(box, band);
    layer.append(g);
    item.parcel = g;
  }
  function scene() {       // where every parcel stands, what the sign says, what the train does
    if (!stage) return;
    const waiting = some(["wait"]), up = some(["up"]), ready = some(["ready"]);
    stage.hidden = !(waiting.length || up.length || ready.length) && !sending;
    waiting.forEach(function (p, i) {
      if (p.parcel) { p.parcel.style.transform = "translate(" + (8 + Math.min(i, 4) * 20) + "px, 184px)"; p.parcel.style.opacity = i > 4 ? "0" : "1"; }
    });
    up.forEach(function (p) {
      if (p.parcel) { p.parcel.style.transform = "translate(" + Math.round(118 + 196 * (p.done || 0)) + "px, 184px)"; p.parcel.style.opacity = "1"; }
    });
    if (count) count.textContent = ready.length + " / " + (ready.length + up.length + waiting.length);
    form.classList.toggle("is-loading", !sending && (waiting.length + up.length > 0));
    form.classList.toggle("is-loaded", !sending && !waiting.length && !up.length && ready.length > 0);
  }
  function aboard(item) {  // the parcel hops into the train
    const g = item.parcel;
    if (!g) return;
    item.parcel = null;
    g.style.transform = "translate(346px, 168px) scale(.55)";
    g.style.opacity = "0";
    setTimeout(function () { g.remove(); }, 700);
  }

  // ------------------------------------------------------ the queue
  function refresh() {
    const waiting = some(["wait", "up"]), ready = some(["ready"]), failed = some(["failed"]);
    const anyTo = !!form.querySelector("input[name=to]:checked");
    submit.disabled = sending || !(waiting.length + ready.length) || !anyTo || failed.length > 0;
    if (submit.disabled || !waiting.length) armed = false;
    submit.textContent = armed ? T("Wird gesendet, sobald alles oben ist") : SEND;
    submit.setAttribute("aria-pressed", armed ? "true" : "false");
    if (!sending) {
      if (waiting.length) {
        const all = waiting.concat(ready).reduce(function (n, p) { return n + p.size; }, 0);
        const done = ready.reduce(function (n, p) { return n + p.size; }, 0) + waiting.reduce(function (n, p) { return n + p.size * (p.done || 0); }, 0);
        say(T("Wird hochgeladen … {done} von {all}", { done: size(done), all: size(all) }) + " – " + T("Lass diese Seite offen, bis alles hochgeladen ist."));
      } else if (failed.length) say(T("Eine Datei wurde nicht hochgeladen. Entferne sie (×) oder wähle sie noch einmal."), true);
      else if (ready.length) say(anyTo ? T("Alles hochgeladen. Bereit zum Senden.") : T("Alles hochgeladen. Wähle noch, wer es bekommen soll."));
      else say("");
    }
    document.documentElement.classList.toggle("sh-uploading", waiting.length > 0);
    scene();
  }
  function rowFor(name, bytes) {
    const row = document.createElement("li");
    const label = document.createElement("span"); label.className = "sh-name"; label.textContent = name;
    const meta = document.createElement("span"); meta.className = "muted small"; meta.textContent = size(bytes);
    const bar = document.createElement("progress"); bar.max = 1; bar.value = 0; bar.hidden = true;
    const note = document.createElement("span"); note.className = "sh-note small";
    const del = document.createElement("button"); del.type = "button"; del.className = "link sh-del"; del.textContent = "×";
    del.setAttribute("aria-label", T("Entfernen") + ": " + name);
    row.append(label, " ", meta, " ", bar, " ", note, " ", del);
    queue.appendChild(row);
    return { name: name, size: bytes, row: row, bar: bar, note: note, del: del, state: "wait", done: 0 };
  }
  // ---- files another app handed over through the share menu of the device: the service
  // worker put them into this device's store (see sw.js); here they join the queue
  const SHARE_DB = "ma-share", SHARE_STORE = "files";
  function shareStore(mode, work) {
    return new Promise(function (resolve) {
      if (!window.indexedDB) { resolve(null); return; }
      let open;
      try { open = indexedDB.open(SHARE_DB, 1); } catch (e) { resolve(null); return; }
      open.onupgradeneeded = function () { open.result.createObjectStore(SHARE_STORE, { autoIncrement: true }); };
      open.onerror = function () { resolve(null); };
      open.onsuccess = function () {
        const db = open.result;
        let out = null;
        try {
          const tx = db.transaction(SHARE_STORE, mode);
          out = work(tx.objectStore(SHARE_STORE));
          tx.oncomplete = function () { db.close(); resolve(out); };
          tx.onerror = tx.onabort = function () { db.close(); resolve(null); };
        } catch (e) { db.close(); resolve(null); }
      };
    });
  }
  function sharedFiles() {     // mine only: what somebody else shared on this device is dropped, not offered
    const me = Number(root.dataset.me) || 0;
    return shareStore("readwrite", function (store) {
      const list = [];
      store.openCursor().onsuccess = function (ev) {
        const cursor = ev.target.result;
        if (!cursor) return;
        const v = cursor.value;
        if (v && v.owner && me && Number(v.owner) !== me) cursor.delete();
        else if (v && v.file) list.push({ id: cursor.key, file: v.file });
        cursor.continue();
      };
      return list;
    }).then(function (list) { return list || []; });
  }
  function forgetShared(ids) {
    return shareStore("readwrite", function (store) { ids.forEach(function (id) { store.delete(id); }); });
  }
  function settled(item) {       // up, refused or taken out: the copy in the device is not needed any more
    if (item.shared === undefined) return;
    forgetShared([item.shared]);
    item.shared = undefined;
  }

  function drop(item) {
    settled(item);
    const i = items.indexOf(item);
    if (i >= 0) items.splice(i, 1);
    if (item.parcel) item.parcel.remove();
    item.row.remove();
    refresh();
  }
  function wire(item) {
    item.del.addEventListener("click", async function () {
      if (sending) return;
      if (item.state === "up") { item.cancelled = true; item.del.disabled = true; return; }     // the upload loop takes it out
      if (item.state === "ready") {
        item.del.disabled = true;
        try { await call("/drop/api/files/" + item.token + "/remove"); }
        catch (e) { item.del.disabled = false; if (e.message !== "reauth") say(T("Nicht gespeichert:") + " " + (e.server ? e.message : T("Verbindung fehlgeschlagen")), true); return; }
      }
      drop(item);
    });
  }
  function add(files, ids) {
    if (sending) return;
    Array.prototype.forEach.call(files, function (file, n) {
      if (items.some(function (p) { return p.file && p.file.name === file.name && p.file.size === file.size && p.file.lastModified === file.lastModified; })) return;
      const item = rowFor(file.name, file.size);
      item.file = file;
      if (ids) item.shared = ids[n];
      const total = items.reduce(function (n, p) { return n + (p.state === "bad" || p.state === "failed" ? 0 : p.size); }, 0);
      const pattern = blockedBy(file.name);
      let bad = "";
      if (pattern) bad = T("Dateien dieser Art nimmt Shuttle nicht an (Muster {pattern}).", { pattern: pattern });
      else if (!file.size) bad = T("Die Datei ist leer.");
      else if (MAX_FILE && file.size > MAX_FILE) bad = T("Zu groß: Eine Datei darf hier höchstens {size} haben.", { size: size(MAX_FILE) });
      else if (items.length >= MAX_FILES) bad = T("So viele Dateien passen nicht in eine Sendung.");
      else if (total + file.size > FREE) bad = T("Dafür reicht dein Platz in Shuttle nicht.");
      if (bad) { item.state = "bad"; item.row.classList.add("bad"); item.note.textContent = bad; settled(item); }
      else { item.note.textContent = T("Wartet"); parcelFor(item); }
      wire(item);
      items.push(item);
    });
    refresh();
    pump();
  }
  // what a page that was closed left behind: complete files wait in the form again
  try {
    const left = JSON.parse(root.dataset.open || "null");
    if (left && left.token && left.files && left.files.length) {
      transfer = left.token;
      left.files.forEach(function (f) {
        const item = rowFor(f.name, f.size);
        item.state = "ready"; item.token = f.token; item.done = 1; item.note.textContent = T("Bereit");
        wire(item);
        items.push(item);
      });
    }
  } catch (e) { /* nothing left */ }

  // shared files: into the queue where a conversation was chosen, else a line that asks for one
  (function () {
    const failed = /[?&]shared=0(&|$)/.test(window.location.search);
    if (/[?&]shared=/.test(window.location.search) && window.history.replaceState) {
      const url = new URL(window.location.href);
      url.searchParams.delete("shared");
      window.history.replaceState(null, "", url.pathname + url.search + url.hash);
    }
    sharedFiles().then(function (list) {
      if (!list.length) {
        if (failed) say(T("Die geteilten Dateien sind nicht angekommen. Bitte teile sie noch einmal."), true);
        return;
      }
      const ids = list.map(function (x) { return x.id; });
      if (root.classList.contains("has-conv")) {
        add(list.map(function (x) { return x.file; }), ids);
        return;
      }
      const line = document.createElement("p"), text = document.createElement("span"), away = document.createElement("button");
      line.className = "notice sh-shared";
      line.setAttribute("role", "status");
      text.textContent = list.length === 1 ? T("Eine geteilte Datei wartet. Wähle, an wen sie gehen soll – dann wird sie hochgeladen.")
        : T("{n} geteilte Dateien warten. Wähle, an wen sie gehen sollen – dann werden sie hochgeladen.", { n: String(list.length) });
      away.type = "button"; away.className = "link"; away.textContent = T("Verwerfen");
      away.addEventListener("click", function () { forgetShared(ids).then(function () { line.remove(); }); });
      line.append(text, " ", away);
      const layout = $(".sh-layout");
      layout.parentNode.insertBefore(line, layout);
    });
  })();

  $(".sh-pick").addEventListener("click", function () { input.click(); });
  input.addEventListener("change", function () { add(input.files); input.value = ""; });
  form.addEventListener("change", refresh);

  // dropping files anywhere in the window
  let depth = 0;
  const hasFiles = function (ev) { return ev.dataTransfer && Array.prototype.indexOf.call(ev.dataTransfer.types || [], "Files") >= 0; };
  window.addEventListener("dragenter", function (ev) { if (!hasFiles(ev)) return; ev.preventDefault(); depth += 1; overlay.hidden = false; });
  window.addEventListener("dragover", function (ev) { if (hasFiles(ev)) ev.preventDefault(); });
  window.addEventListener("dragleave", function (ev) { if (!hasFiles(ev)) return; depth = Math.max(depth - 1, 0); if (!depth) overlay.hidden = true; });
  window.addEventListener("drop", function (ev) {
    if (!hasFiles(ev)) return;
    ev.preventDefault();
    depth = 0; overlay.hidden = true;
    if ($(".sh-pick").disabled) return;
    add(ev.dataTransfer.files);
    form.scrollIntoView({ block: "nearest" });
  });

  // ---------------------------------------------------- uploading
  async function digest(buffer) {
    if (!window.crypto || !window.crypto.subtle) return "";
    const hash = new Uint8Array(await window.crypto.subtle.digest("SHA-256", buffer));
    return Array.prototype.map.call(hash, function (b) { return b.toString(16).padStart(2, "0"); }).join("");
  }
  async function sendPiece(token, index, blob) {
    const buffer = await blob.arrayBuffer();
    const headers = { "Accept": "application/json", "Content-Type": "application/octet-stream" };
    const sum = await digest(buffer);
    if (sum) headers["X-Chunk-SHA256"] = sum;
    const res = await fetch("/drop/api/files/" + token + "/chunks/" + index, { method: "PUT", credentials: "same-origin", headers: headers, body: buffer });
    let data = {};
    try { data = await res.json(); } catch (e) { /* not JSON */ }
    if (res.status === 401 && data.reauth) { window.location.href = data.reauth; throw new Error("reauth"); }
    if (!res.ok || data.ok === false) { const err = new Error(data.error || String(res.status)); err.server = res.status >= 400 && res.status < 500; throw err; }
    return data.received;
  }
  function ensure() {       // the page's own transfer, made with the first file
    if (transfer) return Promise.resolve(transfer);
    if (!opening) {
      opening = call("/drop/api/transfers", { open: true }).then(function (d) { transfer = d.token; return transfer; })
        .finally(function () { opening = null; });
    }
    return opening;
  }
  async function upload(item) {
    item.state = "up"; item.bar.hidden = false; item.note.textContent = "";
    refresh();
    try {
      const made = await call("/drop/api/transfers/" + (await ensure()) + "/files", { name: item.file.name, size: item.file.size });
      item.token = made.token;
      let next = 0, tries = 0;
      while (next < made.chunks && !item.cancelled) {
        try {
          next = await sendPiece(made.token, next, item.file.slice(next * made.chunk, (next + 1) * made.chunk));
          tries = 0;
          item.done = next / made.chunks; item.bar.value = item.done;
          item.note.textContent = "";
          refresh();
        } catch (e) {
          if (e.server || e.message === "reauth" || tries >= 8) throw e;
          tries += 1;
          item.note.textContent = T("Verbindung unterbrochen. Neuer Versuch …");
          await sleep(Math.min(1000 * Math.pow(2, tries), 30000));
          try {      // where does the server stand? a piece may have arrived although the answer did not
            next = (await call("/drop/api/files/" + made.token, undefined, "GET")).received;
          } catch (e2) { /* still away: the next round tries again */ }
        }
      }
      if (item.cancelled) {
        try { await call("/drop/api/files/" + made.token + "/remove"); } catch (e) { /* the app discards it after a day */ }
        drop(item);
        return;
      }
      await call("/drop/api/files/" + made.token + "/finish");
      item.state = "ready"; item.done = 1; item.bar.hidden = true; item.note.textContent = T("Bereit");
      settled(item);
      aboard(item);
    } catch (e) {
      if (e.message === "reauth") return;      // complete files wait in the form after the sign-in
      if (item.token) { try { await call("/drop/api/files/" + item.token + "/remove"); } catch (e2) { /* see above */ } }
      item.state = "failed"; item.bar.hidden = true;
      settled(item);
      item.row.classList.add("bad");
      // what the server refused comes with its own sentence; "failed" is for what broke on the way
      item.note.textContent = e.server ? e.message : T("Hochladen fehlgeschlagen:") + " " + T("Verbindung fehlgeschlagen");
      if (item.parcel) { item.parcel.remove(); item.parcel = null; }
    }
  }
  async function pump() {
    if (running) return;
    running = true;
    try { if (navigator.wakeLock) lock = await navigator.wakeLock.request("screen"); } catch (e) { lock = null; }
    try {
      for (let next = some(["wait"])[0]; next; next = some(["wait"])[0]) await upload(next);
    } finally {
      running = false;
      if (lock) { try { await lock.release(); } catch (e) { /* gone already */ } lock = null; }
      refresh();
    }
    if (armed) go();
  }
  window.addEventListener("beforeunload", function (ev) { if (some(["wait", "up"]).length && !sending) { ev.preventDefault(); ev.returnValue = ""; } });

  // ------------------------------------------------------- sending
  async function go() {
    const to = Array.prototype.map.call(form.querySelectorAll("input[name=to]:checked"), function (el) { return Number(el.value); });
    if (sending || !to.length || !some(["ready"]).length || some(["wait", "up", "failed"]).length) { armed = false; refresh(); return; }
    sending = true; armed = false;
    form.classList.add("busy");
    refresh();
    try {
      const sent = await call("/drop/api/transfers/" + transfer + "/send",
                              { recipients: to, note: form.elements.note.value, days: Number(form.elements.days.value), mail: root.dataset.mail === "1" });
      form.classList.remove("is-loading", "is-loaded");
      form.classList.add("is-leaving");            // the train leaves
      if (sent.mail_error) say(T("Gesendet. Die Mail an die Empfänger konnte nicht gesendet werden:") + " " + sent.mail_error, true);
      else say(T("Gesendet."));
      await sleep(sent.mail_error ? 4000 : CALM ? 500 : 1900);
      const token = transfer;
      try { await arrive(token); }                 // the new transfer shows in the conversation, the page stays
      catch (e) { window.location.href = "/shuttle/t/" + token; }
    } catch (e) {
      sending = false;
      form.classList.remove("busy");
      refresh();
      if (e.message !== "reauth") say(T("Nicht gespeichert:") + " " + (e.server ? e.message : T("Verbindung fehlgeschlagen")), true);
    }
  }
  // ------------------------------------------ the page, as it is now
  // After sending, and now and then while the page is open, the list and the conversation are
  // fetched anew and put in place – the form and what is being uploaded stay untouched.
  async function fresh(url) {
    const res = await fetch(url, { credentials: "same-origin", headers: { "Accept": "text/html" } });
    if (!res.ok || res.redirected && res.url.indexOf("/shuttle") < 0) throw new Error(String(res.status));
    return new DOMParser().parseFromString(await res.text(), "text/html");
  }
  function take(doc, sel) {
    const from = doc.querySelector(sel), to = root.querySelector(sel);
    if (!from || !to) return false;
    to.replaceChildren.apply(to, Array.prototype.map.call(from.childNodes, function (n) { return document.importNode(n, true); }));
    return true;
  }
  const tokens = function (el) { return Array.prototype.map.call(el.querySelectorAll(".sh-bubble"), function (b) { return b.dataset.token; }).join(","); };
  function usage(doc) {
    const main = doc.querySelector("main.shuttle");
    if (main && main.dataset.free !== undefined) { root.dataset.free = main.dataset.free; FREE = Number(main.dataset.free) || 0; }
    take(doc, ".sh-usage");
  }
  async function arrive(token) {
    const doc = await fresh("/shuttle/t/" + token);
    const main = doc.querySelector("main.shuttle");
    if (!main || main.dataset.conv !== root.dataset.conv || !take(doc, ".sh-msgs")) throw new Error("other conversation");
    take(doc, ".sh-convs ul"); take(doc, ".sh-thread-head");
    usage(doc);
    // the form is empty again, the train back at its platform
    items.splice(0).forEach(function (p) { if (p.parcel) p.parcel.remove(); p.row.remove(); });
    transfer = ""; sending = false; armed = false;
    form.elements.note.value = "";
    form.classList.remove("busy", "is-leaving", "is-loading", "is-loaded");
    refresh();
    say(T("Gesendet."));
    history.replaceState(null, "", "/shuttle?c=" + root.dataset.conv);
    const box = $(".sh-msgs"), mine = box && box.querySelector(".sh-bubble.focus");
    if (box) box.scrollTop = box.scrollHeight;
    if (mine) mine.scrollIntoView({ block: "nearest" });
  }
  // ---- what somebody else sent meanwhile: looked up now and then, when the page comes back to the
  // front, when a notification arrives, and by hand (button, pulling down). Nothing is loaded anew:
  // files that are being uploaded stay.
  let synced = Date.now(), syncing = false;
  async function sync(byHand) {
    if (syncing || sending || document.querySelector("dialog[open]")) return false;
    if (!byHand && (document.hidden || Date.now() - synced < 3000)) return false;
    syncing = true;
    root.classList.add("sh-syncing");
    try {
      const doc = await fresh(root.dataset.conv ? "/shuttle?c=" + root.dataset.conv : "/shuttle");
      const box = $(".sh-msgs"), there = doc.querySelector(".sh-msgs");
      take(doc, ".sh-convs ul");
      if (box && there && (byHand ? box.innerHTML !== there.innerHTML : tokens(box) !== tokens(there) && !box.contains(document.activeElement))) {
        const low = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
        take(doc, ".sh-msgs");
        take(doc, ".sh-thread-head");
        if (low) box.scrollTop = box.scrollHeight;
      }
      if (!some(["wait", "up", "ready"]).length) usage(doc);
      synced = Date.now();
      return true;
    } catch (e) {
      if (byHand) say(T("Aktualisieren fehlgeschlagen. Bitte versuche es noch einmal."), true);
      return false;
    } finally { syncing = false; root.classList.remove("sh-syncing"); }
  }
  setInterval(function () { sync(false); }, 45000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) sync(false); });
  window.addEventListener("pageshow", function (ev) { if (ev.persisted) sync(false); });
  window.addEventListener("focus", function () { sync(false); });
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.addEventListener("message", function (ev) {       // a notification about Shuttle arrived
      const d = ev.data || {};
      if (d.type === "ma-push" && String(d.url || "").indexOf("/shuttle") === 0) { synced = 0; sync(false); }
    });
  }
  root.addEventListener("click", function (ev) {
    if (ev.target.closest(".sh-sync")) { ev.preventDefault(); sync(true); }
  });
  // pulling down at the top of the page (touch): the same as the button
  (function () {
    const NEED = 80;
    let startY = null, far = false, tip = null;
    const top = function (el) {            // nothing above: neither in the page nor in a list that scrolls itself
      if ((window.scrollY || document.documentElement.scrollTop) > 0) return false;
      for (let n = el; n && n !== document.body; n = n.parentElement) if (n.scrollTop > 0) return false;
      return true;
    };
    const show = function (cls, text) {
      if (!tip) { tip = document.createElement("div"); tip.setAttribute("role", "status"); document.body.appendChild(tip); }
      tip.className = "sh-pull " + cls; tip.textContent = text;
    };
    const hide = function () { if (tip) tip.className = "sh-pull"; };
    root.addEventListener("touchstart", function (ev) {
      startY = ev.touches.length === 1 && !document.querySelector("dialog[open]") && top(ev.target) ? ev.touches[0].clientY : null;
      far = false;
    }, { passive: true });
    root.addEventListener("touchmove", function (ev) {
      if (startY === null) return;
      const by = ev.touches[0].clientY - startY;
      if (by < 0) { startY = null; hide(); return; }
      far = by >= NEED;
      if (by > 24) show(far ? "on far" : "on", far ? T("Loslassen zum Aktualisieren") : T("Zum Aktualisieren ziehen"));
    }, { passive: true });
    const end = async function () {
      if (startY === null) return;
      startY = null;
      if (!far) { hide(); return; }
      show("on far busy", T("Wird aktualisiert …"));
      await sync(true);
      hide();
    };
    root.addEventListener("touchend", end);
    root.addEventListener("touchcancel", function () { startY = null; hide(); });
  })();

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    if (sending || submit.disabled) return;
    if (some(["wait", "up"]).length) { armed = !armed; refresh(); return; }
    go();
  });
  refresh();
})();
