// Minimal client behaviour: load the message pane without a full reload,
// keep the URL in sync, size the sandboxed body iframe, load remote content
// on demand. Everything also works as plain links.
(function () {
  "use strict";

  function setUrl(id, tab) {
    const url = new URL(window.location.href);
    url.searchParams.set("msg", id);
    if (tab && tab !== "message") url.searchParams.set("tab", tab);
    else url.searchParams.delete("tab");
    history.pushState({ id: id, tab: tab }, "", url);
  }

  async function loadPane(href, id, tab, push) {
    const pane = document.getElementById("pane");
    if (!pane) { window.location.href = href; return; }
    // Resolve against the origin: a page URL containing user:pass@ would
    // otherwise make fetch() throw.
    const res = await fetch(new URL(href, window.location.origin), { credentials: "same-origin" });
    if (!res.ok) { pane.textContent = "Fehler beim Laden (" + res.status + ")"; return; }
    pane.innerHTML = await res.text();
    pane.scrollTop = 0;
    initFrame();
    document.querySelectorAll(".messages li").forEach(function (li) {
      const a = li.querySelector("a[data-id]");
      li.classList.toggle("selected", a && a.dataset.id === String(id));
    });
    if (push) setUrl(id, tab);
  }

  function initFrame() {
    const frame = document.querySelector(".body-frame");
    if (!frame) return;
    const fit = function () {
      try {
        const doc = frame.contentDocument;
        if (doc && doc.documentElement) {
          frame.style.height = Math.max(200, doc.documentElement.scrollHeight + 20) + "px";
        }
      } catch (e) { /* cross-origin: keep default height */ }
    };
    frame.addEventListener("load", fit);
    fit();
  }

  document.addEventListener("click", function (ev) {
    const remote = ev.target.closest("button.load-remote");
    if (remote) {
      const frame = document.querySelector(".body-frame");
      if (frame) frame.src = remote.dataset.src;
      remote.closest(".notice").remove();
      return;
    }
    const link = ev.target.closest("a[data-pane]");
    if (!link || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.button !== 0) return;
    ev.preventDefault();
    const href = link.dataset.pane;
    const tab = link.dataset.tab || new URL(href, location.href).searchParams.get("tab") || "message";
    loadPane(href, link.dataset.id, tab, true);
  });

  window.addEventListener("popstate", function () {
    const url = new URL(window.location.href);
    const id = url.searchParams.get("msg");
    if (id) {
      const tab = url.searchParams.get("tab") || "message";
      loadPane("/messages/" + id + "/pane?tab=" + tab, id, tab, false);
    }
  });

  // Keyboard: j/k or arrows to move through the list.
  document.addEventListener("keydown", function (ev) {
    if (ev.target.matches("input, textarea")) return;
    if (!["j", "k", "ArrowDown", "ArrowUp"].includes(ev.key)) return;
    const items = Array.from(document.querySelectorAll(".messages a[data-id]"));
    if (!items.length) return;
    const cur = items.findIndex(function (a) { return a.closest("li").classList.contains("selected"); });
    const next = (ev.key === "j" || ev.key === "ArrowDown") ? cur + 1 : cur - 1;
    if (next < 0 || next >= items.length) return;
    ev.preventDefault();
    items[next].click();
    items[next].scrollIntoView({ block: "nearest" });
  });

  // Forms that act on the current message and then reload the pane
  // (e.g. "Jetzt neu prüfen").
  document.addEventListener("submit", async function (ev) {
    const form = ev.target.closest("form.js-pane-post");
    if (!form) return;
    ev.preventDefault();
    const btn = form.querySelector("button");
    if (btn) { btn.disabled = true; btn.textContent = "Prüfe …"; }
    const res = await fetch(new URL(form.action, window.location.origin),
                            { method: "POST", credentials: "same-origin" });
    const pane = document.getElementById("pane");
    if (pane && res.ok) { pane.innerHTML = await res.text(); initFrame(); }
    else if (btn) { btn.disabled = false; btn.textContent = "Fehler – erneut versuchen"; }
  });

  // .eml upload: file picker submits immediately; drag & drop anywhere.
  async function uploadFiles(files) {
    const list = Array.from(files).filter(function (f) { return f.size > 0; });
    if (!list.length) return;
    const fd = new FormData();
    list.forEach(function (f) { fd.append("files", f, f.name); });
    const zone = document.querySelector(".dropzone");
    if (zone) { zone.hidden = false; zone.textContent = list.length + " Datei(en) werden analysiert …"; }
    const res = await fetch(new URL("/upload", window.location.origin),
                            { method: "POST", body: fd, credentials: "same-origin" });
    if (res.ok) { window.location.href = res.url; }
    else if (zone) { zone.textContent = "Upload fehlgeschlagen (" + res.status + ")"; }
  }

  document.addEventListener("change", function (ev) {
    if (ev.target.matches(".upload input[type=file]")) uploadFiles(ev.target.files);
  });

  let dragDepth = 0;
  document.addEventListener("dragenter", function (ev) {
    if (!document.querySelector("[data-upload]") || !ev.dataTransfer.types.includes("Files")) return;
    dragDepth++;
    document.querySelector(".dropzone").hidden = false;
  });
  document.addEventListener("dragleave", function () {
    const zone = document.querySelector(".dropzone");
    if (zone && --dragDepth <= 0) { dragDepth = 0; zone.hidden = true; }
  });
  document.addEventListener("dragover", function (ev) {
    if (document.querySelector("[data-upload]")) ev.preventDefault();
  });
  document.addEventListener("drop", function (ev) {
    if (!document.querySelector("[data-upload]")) return;
    ev.preventDefault();
    dragDepth = 0;
    uploadFiles(ev.dataTransfer.files);
  });

  document.addEventListener("DOMContentLoaded", initFrame);
})();
