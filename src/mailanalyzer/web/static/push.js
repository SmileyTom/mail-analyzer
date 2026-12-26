// mail-analyzer: notifications in the browser (web push).
// On every page: the service worker is registered; signing out removes this browser's web
// push first (unless the user keeps it).
// On Settings → Benachrichtigungen: switch web push on or off for this browser.
// No inline scripts (CSP script-src 'self'); texts come from data attributes of the page.
(function () {
  "use strict";

  const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

  // The worker also takes the files another app hands over through the share menu of the
  // device (see sw.js). It has to be in place before somebody shares, so every page asks for it.
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () { /* not here */ });

  function post(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin",
                        headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  }
  function keyBytes(b64) {
    const s = (b64 + "=".repeat((4 - b64.length % 4) % 4)).replace(/-/g, "+").replace(/_/g, "/");
    const bin = atob(s);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  async function sha256(text) {
    const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
    return Array.from(new Uint8Array(buf)).map(function (b) { return b.toString(16).padStart(2, "0"); }).join("");
  }
  async function current() {
    if (!supported) return null;
    const reg = await navigator.serviceWorker.getRegistration("/");
    return reg ? reg.pushManager.getSubscription() : null;
  }

  // ------------------------------------------------------------ signing out
  document.addEventListener("submit", function (event) {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || form.getAttribute("action") !== "/logout" || form.dataset.pushDone) return;
    // shared files that still wait in this device belong to who is signing out, not to the next user
    try { if (window.indexedDB) indexedDB.deleteDatabase("ma-share"); } catch (e) { /* nothing there */ }
    if (!supported) return;
    event.preventDefault();
    const go = function () { form.dataset.pushDone = "1"; form.submit(); };
    const timer = setTimeout(go, 2500);          // never keep anybody from signing out
    current().then(function (sub) {
      if (!sub) return null;
      return post("/push/logout", { endpoint: sub.endpoint }).then(function (r) { return r.ok ? r.json() : {}; })
        .then(function (answer) { return answer.remove ? sub.unsubscribe() : null; });
    }).catch(function () {}).then(function () { clearTimeout(timer); go(); });
  });

  // ------------------------------------------------------------ the settings page
  const box = document.getElementById("push-device");
  if (!box) return;
  const status = box.querySelector(".push-status");
  const on = box.querySelector(".push-on");
  const off = box.querySelector(".push-off");
  const label = box.querySelector("input[name=label]");
  const M = box.dataset;

  function say(text, bad) { status.textContent = text; status.classList.toggle("err", !!bad); }
  function show(active) {
    on.hidden = active; off.hidden = !active;
    if (label) label.closest(".push-label").hidden = active;
  }

  async function refresh() {
    if (!supported) {
      on.hidden = true; off.hidden = true;
      if (label) label.closest(".push-label").hidden = true;
      // a browser that can install the page as an app but only pushes to the installed one
      say(navigator.standalone === false ? M.msgInstall : M.msgUnsupported, true);
      return;
    }
    if (Notification.permission === "denied") {
      on.hidden = true; off.hidden = true;
      if (label) label.closest(".push-label").hidden = true;
      say(M.msgDenied, true);
      return;
    }
    const sub = await current();
    show(!!sub);
    say(sub ? M.msgOn : M.msgOff);
    if (sub) {
      const hash = await sha256(sub.endpoint);
      const row = document.querySelector('[data-device-hash="' + hash + '"]');
      if (row) row.classList.add("this-device");
      else { await sub.unsubscribe(); show(false); say(M.msgOff); }     // removed on the server: start over
    }
  }

  on.addEventListener("click", async function () {
    on.disabled = true;
    try {
      const permission = await Notification.requestPermission();
      if (permission !== "granted") { say(M.msgDenied, true); return; }
      const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
      await navigator.serviceWorker.ready;
      const key = (await (await fetch("/push/key", { credentials: "same-origin" })).json()).key;
      const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
      const data = sub.toJSON();
      const r = await post("/push/subscribe", { endpoint: data.endpoint, keys: data.keys, label: label ? label.value : "" });
      if (!r.ok) {
        await sub.unsubscribe();
        say(((await r.json().catch(function () { return {}; })).error) || M.msgFailed, true);
        return;
      }
      window.location.href = "/settings/notifications?saved=device-on";
    } catch (e) {
      say(M.msgFailed + " (" + (e && e.message ? e.message : e) + ")", true);
    } finally { on.disabled = false; }
  });

  off.addEventListener("click", async function () {
    off.disabled = true;
    try {
      const sub = await current();
      if (sub) { await post("/push/unsubscribe", { endpoint: sub.endpoint }); await sub.unsubscribe(); }
      window.location.href = "/settings/notifications?saved=device";
    } catch (e) { say(M.msgFailed, true); } finally { off.disabled = false; }
  });

  refresh().catch(function () { say(M.msgFailed, true); });
})();
