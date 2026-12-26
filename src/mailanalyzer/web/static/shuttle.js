// mail-analyzer: the Shuttle page – choosing or dropping files, sending them piece by piece
// (an upload that broke off goes on where it stopped), and what the cards can do.
(function () {
  "use strict";
  const root = document.querySelector("main.shuttle");
  if (!root) return;
  const LANG = document.documentElement.lang || "de";
  const EN = {
    "Bereit": "Ready",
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
  const FREE = Number(root.dataset.free) || 0;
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
      else if (act === "send") await call("/drop/api/transfers/" + card.dataset.token + "/send", { mail: root.dataset.mail === "1" });
      else await call("/drop/api/transfers/" + card.dataset.token + "/" + act);
      window.location.href = "/shuttle";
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
  const focus = $(".sh-card.focus");
  if (focus) { focus.scrollIntoView({ block: "center" }); focus.focus({ preventScroll: true }); }

  // ------------------------------------------------------- quick sharing
  const form = $(".sh-form");
  if (!form) return;
  const input = $(".sh-input"), queue = $(".sh-queue"), submit = $("button[type=submit]", form);
  const overlay = $(".sh-overlay");
  const picked = [];       // { file, row, bar, note, token, done }
  let busy = false;

  function refresh() {
    const anyTo = !!form.querySelector("input[name=to]:checked");
    submit.disabled = busy || !picked.length || !anyTo;
  }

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

  function add(files) {
    if (busy) return;
    Array.prototype.forEach.call(files, function (file) {
      if (picked.some(function (p) { return p.file.name === file.name && p.file.size === file.size && p.file.lastModified === file.lastModified; })) return;
      const row = document.createElement("li");
      const name = document.createElement("span"); name.className = "sh-name"; name.textContent = file.name;
      const meta = document.createElement("span"); meta.className = "muted small"; meta.textContent = size(file.size);
      const bar = document.createElement("progress"); bar.max = 1; bar.value = 0; bar.hidden = true;
      const note = document.createElement("span"); note.className = "sh-note small";
      const del = document.createElement("button"); del.type = "button"; del.className = "link sh-del"; del.textContent = "×";
      del.setAttribute("aria-label", T("Entfernen") + ": " + file.name);
      row.append(name, " ", meta, " ", bar, " ", note, " ", del);
      const item = { file: file, row: row, bar: bar, note: note, del: del, bad: "" };
      const total = picked.reduce(function (n, p) { return n + (p.bad ? 0 : p.file.size); }, 0);
      const pattern = blockedBy(file.name);
      if (pattern) item.bad = T("Dateien dieser Art nimmt Shuttle nicht an (Muster {pattern}).", { pattern: pattern });
      else if (!file.size) item.bad = T("Die Datei ist leer.");
      else if (MAX_FILE && file.size > MAX_FILE) item.bad = T("Zu groß: Eine Datei darf hier höchstens {size} haben.", { size: size(MAX_FILE) });
      else if (picked.length >= MAX_FILES) item.bad = T("So viele Dateien passen nicht in eine Sendung.");
      else if (total + file.size > FREE) item.bad = T("Dafür reicht dein Platz in Shuttle nicht.");
      if (item.bad) { row.classList.add("bad"); note.textContent = item.bad; }
      del.addEventListener("click", function () {
        if (busy) return;
        picked.splice(picked.indexOf(item), 1);
        row.remove();
        refresh();
      });
      picked.push(item);
      queue.appendChild(row);
    });
    refresh();
  }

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

  const sleep = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };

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
    if (!res.ok || data.ok === false) { const err = new Error(data.error || String(res.status)); err.server = res.status >= 400 && res.status < 500; throw err; }
    return data.received;
  }

  async function upload(transfer, item, onBytes) {
    const made = await call("/drop/api/transfers/" + transfer + "/files", { name: item.file.name, size: item.file.size });
    item.token = made.token;
    let next = 0, tries = 0;
    while (next < made.chunks) {
      try {
        next = await sendPiece(made.token, next, item.file.slice(next * made.chunk, (next + 1) * made.chunk));
        tries = 0;
        item.bar.value = next / made.chunks;
        onBytes(Math.min(next * made.chunk, item.file.size));
      } catch (e) {
        if (e.server || tries >= 8) throw e;
        tries += 1;
        item.note.textContent = T("Verbindung unterbrochen. Neuer Versuch …");
        await sleep(Math.min(1000 * Math.pow(2, tries), 30000));
        try {      // where does the server stand? a piece may have arrived although the answer did not
          const at = await call("/drop/api/files/" + made.token, undefined, "GET");
          next = at.received;
        } catch (e2) { /* still away: the next round tries again */ }
        item.note.textContent = "";
      }
    }
    await call("/drop/api/files/" + made.token + "/finish");
    item.note.textContent = T("Bereit");
  }

  window.addEventListener("beforeunload", function (ev) { if (busy) { ev.preventDefault(); ev.returnValue = ""; } });

  form.addEventListener("submit", async function (ev) {
    ev.preventDefault();
    if (busy) return;
    const to = Array.prototype.map.call(form.querySelectorAll("input[name=to]:checked"), function (el) { return Number(el.value); });
    if (!to.length) { say(T("Bitte wähle mindestens einen Empfänger."), true); return; }
    const good = picked.filter(function (p) { return !p.bad; });
    if (!good.length) return;
    busy = true; refresh();
    form.classList.add("busy");
    let lock = null;
    try { if (navigator.wakeLock) lock = await navigator.wakeLock.request("screen"); } catch (e) { lock = null; }
    const all = good.reduce(function (n, p) { return n + p.file.size; }, 0);
    let before = 0, transfer = "";
    try {
      transfer = (await call("/drop/api/transfers", { recipients: to, note: form.elements.note.value, days: Number(form.elements.days.value) })).token;
      for (const item of good) {
        item.bar.hidden = false; item.del.hidden = true;
        await upload(transfer, item, function (bytes) {
          say(T("Wird hochgeladen … {done} von {all}", { done: size(before + bytes), all: size(all) }) + " – " + T("Lass diese Seite offen, bis alles hochgeladen ist."));
        });
        before += item.file.size;
      }
      const sent = await call("/drop/api/transfers/" + transfer + "/send", { mail: root.dataset.mail === "1" });
      busy = false;
      if (sent.mail_error) {
        say(T("Gesendet. Die Mail an die Empfänger konnte nicht gesendet werden:") + " " + sent.mail_error, true);
        await sleep(4000);
      } else say(T("Gesendet."));
      window.location.href = "/shuttle/t/" + transfer;
    } catch (e) {
      busy = false; refresh();
      form.classList.remove("busy");
      good.forEach(function (p) { p.del.hidden = false; });
      if (e.message === "reauth") return;      // what is uploaded waits under "Angefangen" until the sign-in is done
      say(T("Hochladen fehlgeschlagen:") + " " + (e.server ? e.message : T("Verbindung fehlgeschlagen")), true);
      if (transfer) { try { await call("/drop/api/transfers/" + transfer + "/remove"); } catch (e2) { /* the app discards it after a day */ } }
    } finally {
      if (lock) { try { await lock.release(); } catch (e) { /* gone already */ } }
    }
  });
  refresh();
})();
