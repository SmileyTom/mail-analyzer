// mail-analyzer: looking at files in Shuttle – pictures to leaf through, films, PDF files.
// Opened by any button ".sh-view" in a list ".sh-files" (the Shuttle page, the card under a mail).
(function () {
  "use strict";
  const LANG = document.documentElement.lang || "de";
  const EN = {
    "Schließen": "Close", "Laden": "Download", "Voriges": "Previous", "Nächstes": "Next",
    "Das lässt sich hier nicht anzeigen. Du kannst die Datei laden.": "This cannot be shown here. You can download the file.",
    "Dieses Video kann der Browser nicht abspielen. Du kannst es laden.": "The browser cannot play this video. You can download it.",
    "{n} von {total}": "{n} of {total}",
  };
  function T(key) { return LANG === "en" && EN[key] ? EN[key] : key; }

  let dlg = null, stage, title, pos, load, prev, next, items = [], at = 0;

  function button(cls, label, text) {
    const b = document.createElement("button");
    b.type = "button"; b.className = cls; b.textContent = text; b.title = label; b.setAttribute("aria-label", label);
    return b;
  }
  function build() {
    dlg = document.createElement("dialog");
    dlg.className = "sh-viewer";
    const head = document.createElement("header");
    title = document.createElement("strong"); title.className = "sh-viewer-name";
    pos = document.createElement("span"); pos.className = "sh-viewer-pos"; pos.setAttribute("aria-live", "polite");
    load = document.createElement("a"); load.className = "btn"; load.textContent = T("Laden"); load.setAttribute("download", "");
    const close = button("sh-viewer-close", T("Schließen"), "×");
    head.append(title, pos, load, close);
    stage = document.createElement("div"); stage.className = "sh-viewer-stage";
    prev = button("sh-viewer-nav prev", T("Voriges"), "‹");
    next = button("sh-viewer-nav next", T("Nächstes"), "›");
    dlg.append(head, prev, stage, next);
    document.body.append(dlg);
    close.addEventListener("click", function () { dlg.close(); });
    prev.addEventListener("click", function () { show(at - 1); });
    next.addEventListener("click", function () { show(at + 1); });
    dlg.addEventListener("click", function (ev) { if (ev.target === dlg || ev.target === stage) dlg.close(); });
    dlg.addEventListener("close", function () { stage.textContent = ""; });      // a film stops with it
    dlg.addEventListener("keydown", function (ev) {
      if (ev.target.closest && ev.target.closest("video")) return;               // the player's own keys
      if (ev.key === "ArrowLeft" && items.length > 1) { ev.preventDefault(); show(at - 1); }
      if (ev.key === "ArrowRight" && items.length > 1) { ev.preventDefault(); show(at + 1); }
    });
    let x0 = null, y0 = 0;
    stage.addEventListener("touchstart", function (ev) {
      x0 = ev.touches.length === 1 && !ev.target.closest("video, iframe") ? ev.touches[0].clientX : null;
      y0 = ev.touches.length === 1 ? ev.touches[0].clientY : 0;
    }, { passive: true });
    stage.addEventListener("touchend", function (ev) {
      if (x0 === null || items.length < 2) return;
      const dx = ev.changedTouches[0].clientX - x0, dy = ev.changedTouches[0].clientY - y0;
      x0 = null;
      if (Math.abs(dx) > 50 && Math.abs(dx) > 2 * Math.abs(dy)) show(at + (dx < 0 ? 1 : -1));
    }, { passive: true });
  }
  function sorry(text) {
    const p = document.createElement("p");
    p.className = "sh-viewer-note"; p.textContent = text;
    stage.textContent = "";
    stage.append(p);
  }
  function show(i) {
    at = (i + items.length) % items.length;
    const it = items[at];
    stage.textContent = "";
    title.textContent = it.name; title.title = it.name;
    pos.textContent = items.length > 1 ? T("{n} von {total}").replace("{n}", at + 1).replace("{total}", items.length) : "";
    load.href = it.href;
    prev.hidden = next.hidden = items.length < 2;
    if (it.kind === "image") {
      const img = document.createElement("img");
      img.alt = it.name;
      img.addEventListener("error", function () { if (img.isConnected) sorry(T("Das lässt sich hier nicht anzeigen. Du kannst die Datei laden.")); });
      img.src = it.src;
      stage.append(img);
    } else if (it.kind === "video") {
      const video = document.createElement("video");
      video.controls = true; video.playsInline = true; video.preload = "metadata";
      video.addEventListener("error", function () { if (video.isConnected) sorry(T("Dieses Video kann der Browser nicht abspielen. Du kannst es laden.")); });
      video.src = it.src;
      stage.append(video);
    } else if (it.kind === "pdf" && window.maShowPdf) {
      const box = document.createElement("div");
      box.className = "sh-viewer-pdf";
      stage.append(box);
      window.maShowPdf(box, it.src, { dataset: { lib: it.lib, worker: it.worker } });
    } else sorry(T("Das lässt sich hier nicht anzeigen. Du kannst die Datei laden."));
  }

  // other pages hand over what to show (attachments of a mail, app.js)
  window.maViewFiles = function (list, index) {
    if (!list || !list.length) return;
    items = list;
    if (!dlg) build();
    if (!dlg.open) dlg.showModal();
    show(Math.max(Math.min(index || 0, items.length - 1), 0));
  };

  // a small picture that is not there any more (the directory was restored without it): no broken frame
  document.addEventListener("error", function (ev) {
    const box = ev.target && ev.target.tagName === "IMG" && ev.target.closest ? ev.target.closest(".sh-thumb") : null;
    if (box) box.hidden = true;
  }, true);

  document.addEventListener("click", function (ev) {
    const btn = ev.target.closest ? ev.target.closest(".sh-view") : null;
    if (!btn) return;
    const list = btn.closest(".sh-files");
    if (!list) return;
    ev.preventDefault();
    const seen = new Set();
    items = [];
    list.querySelectorAll(".sh-view").forEach(function (b) {
      if (seen.has(b.dataset.src)) return;         // the small picture and "Ansehen" are the same file
      seen.add(b.dataset.src);
      items.push({ kind: b.dataset.kind, src: b.dataset.src, href: b.dataset.href, name: b.dataset.name,
                   lib: list.dataset.lib, worker: list.dataset.worker });
    });
    if (!dlg) build();
    if (!dlg.open) dlg.showModal();
    show(Math.max(items.findIndex(function (it) { return it.src === btn.dataset.src; }), 0));
  });
})();
