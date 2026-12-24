// Runs in the frame that shows one page of a PDF (see previewweb.py): no origin, no network.
// Everything it needs comes as a message from the page of the mail; it answers with numbers only.
"use strict";
(function () {
  const app = window.parent, wanted = new Map();
  // browsers pause animation frames in frames nobody sees yet, and this one gets its height
  // only after the first page is drawn: draw without waiting for them
  window.requestAnimationFrame = function (f) { return setTimeout(function () { f(performance.now()); }, 0); };
  window.cancelAnimationFrame = clearTimeout;
  let doc = null, width = 0, next = 0, busy = Promise.resolve();
  const say = function (msg) { app.postMessage(msg, "*"); };      // nothing in it is secret
  const module = function (text) { return URL.createObjectURL(new Blob([text], { type: "text/javascript" })); };

  function ask(kind, file) {
    return new Promise(function (resolve, reject) {
      const id = ++next;
      wanted.set(id, function (data) { if (data) resolve(new Uint8Array(data)); else reject(new Error("missing")); });
      say({ type: "need", id: id, kind: kind, file: file });
    });
  }

  // Browsers refuse module workers to a frame without origin: a plain one loads the module itself
  function startWorker(text) {
    const boot = "self.onmessage = function (e) { self.onmessage = null;" +
      " import(URL.createObjectURL(new Blob([e.data], { type: 'text/javascript' })))" +
      ".catch(function () { self.postMessage('failed'); }); };";
    return new Promise(function (resolve, reject) {
      const w = new Worker(module(boot));
      w.addEventListener("error", function () { reject(new Error("worker")); }, { once: true });
      w.addEventListener("message", function (e) {       // the library says "ready" by itself
        if (e.data === "failed") reject(new Error("worker")); else resolve(w);
      }, { once: true });
      w.postMessage(text);
    });
  }

  class Data { fetch(req) { return ask(req.kind, req.filename); } }

  async function show(n) {
    const page = await doc.getPage(Math.min(Math.max(1, n), doc.numPages));
    const plain = page.getViewport({ scale: 1 });
    // sharp on fine screens, but never a picture that fills the memory
    const scale = Math.min(width * Math.min(window.devicePixelRatio || 1, 3) / plain.width,
      Math.sqrt(16e6 / (plain.width * plain.height)), 8000 / Math.max(plain.width, plain.height));
    const view = page.getViewport({ scale: scale }), canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.floor(view.width));
    canvas.height = Math.max(1, Math.floor(view.height));
    await page.render({ canvas: canvas, viewport: view, annotationMode: 1 }).promise;
    document.querySelector("canvas").replaceWith(canvas);
    page.cleanup();
    say({ type: "page", page: page.pageNumber, pages: doc.numPages, ratio: view.height / view.width });
  }

  async function open(msg) {
    width = msg.width;
    const lib = await import(module(msg.lib));
    // a worker of its own: a PDF that takes for ever does not stop the app
    lib.GlobalWorkerOptions.workerPort = await startWorker(msg.worker);
    doc = await lib.getDocument({
      data: new Uint8Array(msg.pdf), BinaryDataFactory: Data, useWorkerFetch: false, disableWorkerRendering: true,
      cMapUrl: "cmaps/", cMapPacked: true, wasmUrl: "wasm/",      // fonts: see Data; other missing ones from the system
      enableXfa: false, isEvalSupported: false, maxImageSize: 5e7, disableAutoFetch: true,
    }).promise;
    await show(1);
  }

  const failed = function (e) {
    say({ type: "error", reason: e && e.name === "PasswordException" ? "password" : "broken", detail: String(e && e.message).slice(0, 200) });
  };

  window.addEventListener("message", function (ev) {
    if (ev.source !== app || !ev.data) return;
    const msg = ev.data;
    if (msg.type === "data" && wanted.has(msg.id)) {
      const done = wanted.get(msg.id);
      wanted.delete(msg.id);
      done(msg.data);
    } else if (msg.type === "open" && !doc) {
      busy = open(msg).catch(failed);
    } else if (msg.type === "show") {
      busy = busy.then(function () { return doc && show(msg.page); }).catch(failed);
    }
  });
  say({ type: "ready" });
})();
