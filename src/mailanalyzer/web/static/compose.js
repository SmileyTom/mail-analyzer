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
    "Wird gesendet in": "Sending in", "Sekunden": "seconds", "Gesendet ✓": "Sent ✓",
    "Senden fehlgeschlagen": "Sending failed", "Abgebrochen – weiter bearbeiten": "Cancelled – keep editing",
    "Zu spät – die Mail ist schon unterwegs": "Too late – the mail is already on its way",
    "Entwurf löschen?": "Delete draft?", "Wird gesendet …": "Sending …",
    "Unklar, ob die Mail angekommen ist – siehe Postausgang": "Unclear whether the mail arrived – see outbox",
    "Wartet auf erneuten Versuch – siehe Postausgang": "Waiting for another attempt – see outbox",
    "Anhang wird hochgeladen …": "Uploading attachment …",
    "KI schreibt …": "AI is writing …", "Fehlgeschlagen": "Failed",
  };
  const T = (t) => (LANG === "en" && EN[t]) || t;
  const status = $(".compose-status");
  const errBox = $(".compose-error");
  let dirty = false;
  let busy = false;

  function fields() {
    const fd = new FormData(form);
    return { identity: fd.get("identity"), to: fd.get("to"), cc: fd.get("cc"), bcc: fd.get("bcc"),
             subject: fd.get("subject"), body: fd.get("body") };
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
      window.location.href = data.reauth || data.login;
      throw new Error("reauth");
    }
    return { res, data };
  }

  async function save() {
    if (!dirty || busy) return;
    dirty = false;
    try {
      const { res, data } = await post("/compose/" + draft + "/save", fields());
      if (!res.ok) throw new Error(data.error || res.status);
      status.textContent = T("Gespeichert") + " " + data.saved_at;
      changed();
    } catch (e) {
      if (e.message !== "reauth") { dirty = true; status.textContent = T("Speichern fehlgeschlagen"); }
    }
  }
  form.addEventListener("input", function () { dirty = true; });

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
      const sel = body.value.slice(body.selectionStart, body.selectionEnd);
      const own = sel || splitBody(body.value)[0];
      aiAction = { action: b.dataset.ai, selection: sel ? [body.selectionStart, body.selectionEnd] : null };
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
  window.addEventListener("beforeunload", function () {
    if (dirty && !busy) {
      fetch("/compose/" + draft + "/save", {
        method: "POST", credentials: "same-origin", keepalive: true,
        headers: { "Content-Type": "application/json" }, body: JSON.stringify(fields()),
      });
    }
  });

  // ---------------------------------------------------------- attachments
  function renderAttachments(list) {
    const ul = $(".att-list");
    ul.textContent = "";
    list.forEach(function (a) {
      const li = document.createElement("li");
      li.dataset.id = a.id;
      li.append(a.filename + " ");
      const size = document.createElement("span");
      size.className = "muted"; size.textContent = a.size_label;
      const rm = document.createElement("button");
      rm.type = "button"; rm.className = "link att-remove"; rm.textContent = "×";
      li.append(size, " ", rm);
      ul.append(li);
    });
  }
  $(".att-add input").addEventListener("change", async function (ev) {
    const files = Array.from(ev.target.files);
    if (!files.length) return;
    const fd = new FormData();
    files.forEach(function (f) { fd.append("files", f, f.name); });
    status.textContent = T("Anhang wird hochgeladen …");
    try {
      const { res, data } = await post("/compose/" + draft + "/attachments", fd, true);
      if (!res.ok) throw new Error(data.error || data.detail || res.status);
      renderAttachments(data.attachments);
      status.textContent = "";
      showError("");
    } catch (e) { if (e.message !== "reauth") showError(e.message); }
    ev.target.value = "";
  });
  $(".att-list").addEventListener("click", async function (ev) {
    const btn = ev.target.closest(".att-remove");
    if (!btn) return;
    const id = btn.closest("li").dataset.id;
    const { res, data } = await post("/compose/" + draft + "/attachments/" + id + "/delete");
    if (res.ok) renderAttachments(data.attachments); else showError(data.error || res.status);
  });

  // tell open draft/outbox lists in other tabs to refresh
  function changed() {
    try { localStorage.setItem("ma:drafts", String(Date.now())); } catch (e) { /* private mode */ }
  }

  // ------------------------------------------------------------- discard
  $(".discard").addEventListener("click", async function () {
    if (!window.confirm(T("Entwurf löschen?"))) return;
    const { res, data } = await post("/compose/" + draft + "/delete");
    if (res.ok) {
      dirty = false;
      changed();
      window.close();
      window.location.href = "/drafts";
    }
    else showError(data.error || res.status);
  });

  // ---------------------------------------------------------------- send
  const sending = $(".compose-sending");
  const warnBox = $(".compose-warnings");
  let countdown = null;

  function lock(on) {
    busy = on;
    form.querySelectorAll("input, select, textarea, .send, .discard").forEach(function (el) { el.disabled = on; });
  }

  async function send(confirm) {
    showError("");
    warnBox.hidden = true;
    await save();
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
    if (!res.ok) { lock(false); showError(data.error || data.detail || ("HTTP " + res.status)); return; }
    dirty = false;
    startCountdown(data.outgoing_id, data.undo_seconds);
  }

  function startCountdown(id, seconds) {
    lock(true);
    sending.hidden = false;
    sending.dataset.id = id;
    const text = sending.querySelector(".sending-text");
    const undo = sending.querySelector(".undo-send");
    let left = seconds;
    function tick() {
      if (left > 0) {
        text.textContent = T("Wird gesendet in") + " " + left + " " + T("Sekunden");
        undo.hidden = false;
        left -= 1;
      } else {
        text.textContent = T("Wird gesendet …");
        undo.hidden = true;
        clearInterval(countdown);
        poll(id);
      }
    }
    tick();
    countdown = setInterval(tick, 1000);
  }

  async function poll(id) {
    for (let i = 0; i < 90; i++) {
      await new Promise(function (r) { setTimeout(r, 2000); });
      const res = await fetch("/outbox/" + id, { credentials: "same-origin" });
      if (!res.ok) continue;
      const s = await res.json();
      const text = sending.querySelector(".sending-text");
      if (s.state === "sent") { changed(); text.textContent = T("Gesendet ✓"); setTimeout(function () { window.close(); }, 1500); return; }
      if (s.state === "failed") { text.textContent = ""; sending.hidden = true; lock(false); showError(T("Senden fehlgeschlagen") + ": " + (s.error || "")); return; }
      if (s.state === "uncertain") { text.textContent = T("Unklar, ob die Mail angekommen ist – siehe Postausgang"); return; }
      if (s.state === "queued" && s.error) { text.textContent = T("Wartet auf erneuten Versuch – siehe Postausgang") + " (" + s.error + ")"; return; }
      if (s.state === "cancelled") return;
    }
  }

  $(".undo-send").addEventListener("click", async function () {
    clearInterval(countdown);
    const id = sending.dataset.id;
    const { res, data } = await post("/outbox/" + id + "/cancel");
    if (res.ok) {
      sending.hidden = true;
      lock(false);
      status.textContent = T("Abgebrochen – weiter bearbeiten");
    } else {
      sending.querySelector(".sending-text").textContent = T(data.error || "Zu spät – die Mail ist schon unterwegs");
      sending.querySelector(".undo-send").hidden = true;
      poll(id);
    }
  });

  form.addEventListener("submit", function (ev) { ev.preventDefault(); if (!busy) send(false); });
  $(".send-anyway").addEventListener("click", function () { send(true); });
  $(".back-to-edit").addEventListener("click", function () { warnBox.hidden = true; });
  document.addEventListener("keydown", function (ev) {
    if ((ev.metaKey || ev.ctrlKey) && ev.key === "Enter" && !busy) { ev.preventDefault(); send(false); }
  });
  if (page.dataset.pending) startCountdown(page.dataset.pending, 0);

  // --------------------------------------------------------- suggestions
  const box = $(".suggest");
  let target = null, timer = null, active = -1;
  function lastToken(value) {
    const i = Math.max(value.lastIndexOf(","), value.lastIndexOf(";"));
    return { head: value.slice(0, i + 1), token: value.slice(i + 1).trim() };
  }
  function place(input) {
    const r = input.getBoundingClientRect();
    box.style.setProperty("--x", (r.left + window.scrollX) + "px");
    box.style.setProperty("--y", (r.bottom + window.scrollY) + "px");
    box.style.setProperty("--w", r.width + "px");
  }
  function choose(li) {
    const { head } = lastToken(target.value);
    target.value = (head ? head + " " : "") + li.dataset.value + ", ";
    box.hidden = true; dirty = true; target.focus();
  }
  form.querySelectorAll("input.addr").forEach(function (input) {
    input.addEventListener("input", function () {
      clearTimeout(timer);
      const { token } = lastToken(input.value);
      if (token.length < 2) { box.hidden = true; return; }
      timer = setTimeout(async function () {
        const res = await fetch("/compose-contacts?q=" + encodeURIComponent(token), { credentials: "same-origin" });
        if (!res.ok) return;
        const data = await res.json();
        box.textContent = ""; active = -1; target = input;
        data.suggestions.forEach(function (s) {
          const li = document.createElement("li");
          li.setAttribute("role", "option");
          li.dataset.value = s.name ? '"' + s.name.replace(/"/g, "") + '" <' + s.address + ">" : s.address;
          if (s.contact) {   // address book entries: first, marked, name in bold
            li.className = "contact";
            const n = document.createElement("strong");
            n.textContent = "👤 " + (s.name || s.address);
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
      } else if (ev.key === "Enter" && active >= 0) { ev.preventDefault(); choose(items[active]); }
      else if (ev.key === "Escape") box.hidden = true;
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
    const chosen = pickFor.value.toLowerCase();
    rows.forEach(function (r) {
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.type = "button";
      b.dataset.value = r.name ? '"' + r.name.replace(/"/g, "") + '" <' + r.address + ">" : r.address;
      const n = document.createElement("strong"); n.textContent = r.name || r.address;
      b.appendChild(n); b.appendChild(document.createTextNode(" " + r.address));
      if (r.label) { const l = document.createElement("span"); l.className = "lbl"; l.textContent = r.label; b.appendChild(l); }
      if (chosen.includes(r.address)) b.classList.add("on");
      li.appendChild(b); list.appendChild(li);
    });
    $(".cpk-empty", picker).hidden = rows.length > 0;
  }
  if (picker) {
    form.addEventListener("click", function (ev) {
      const btn = ev.target.closest(".pick-contacts");
      if (!btn) return;
      ev.preventDefault();
      pickFor = form.elements[btn.dataset.for];
      $(".cpk-target", picker).textContent = btn.closest("label").firstChild.textContent.trim();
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
        const v = pickFor.value.trim().replace(/[,;]\s*$/, "");
        pickFor.value = (v ? v + ", " : "") + b.dataset.value + ", ";
        b.classList.add("on"); dirty = true;
      }
      if (ev.target.closest(".cpk-done")) picker.close();
    });
  }
})();
