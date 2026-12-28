// mail-analyzer: service worker for notifications (web push) and for files that another
// app hands over through the share menu of the device.
// It shows a message that was pushed and opens the app when the message is tapped. And it
// answers exactly one request: the share menu's POST to /shuttle/share. The files of it
// wait in this device (IndexedDB) until the Shuttle page takes them; nothing else is stored,
// no other request is answered.
"use strict";

const SHARE_PATH = "/shuttle/share", SHARE_DB = "ma-share", SHARE_STORE = "files";
const SHARE_KEEP = 24 * 3600 * 1000;      // what nobody took within a day is dropped

function shareDb() {
  return new Promise(function (resolve, reject) {
    const open = indexedDB.open(SHARE_DB, 1);
    open.onupgradeneeded = function () { open.result.createObjectStore(SHARE_STORE, { autoIncrement: true }); };
    open.onsuccess = function () { resolve(open.result); };
    open.onerror = function () { reject(open.error); };
  });
}

// Who is signed in while the files come in: they wait for this user only, the Shuttle page
// of anybody else on this device drops them. null where nobody is signed in right now.
async function sharer() {
  try {
    const r = await fetch("/drop/api/state", { credentials: "same-origin", cache: "no-store", headers: { "Accept": "application/json" } });
    if (!r.ok) return null;
    const d = await r.json();
    return d && d.me ? d.me : null;
  } catch (e) { return null; }
}

async function keepShared(files, owner) {
  const db = await shareDb();
  try {
    await new Promise(function (resolve, reject) {
      const tx = db.transaction(SHARE_STORE, "readwrite"), store = tx.objectStore(SHARE_STORE), now = Date.now();
      store.openCursor().onsuccess = function (ev) {       // first: what was left behind long ago
        const cursor = ev.target.result;
        if (!cursor) { files.forEach(function (file) { store.add({ file: file, at: now, owner: owner }); }); return; }
        if (!(cursor.value && cursor.value.at > now - SHARE_KEEP)) cursor.delete();
        cursor.continue();
      };
      tx.oncomplete = resolve;
      tx.onerror = tx.onabort = function () { reject(tx.error); };
    });
  } finally { db.close(); }
}

self.addEventListener("fetch", function (event) {
  const request = event.request;
  if (request.method !== "POST") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || url.pathname !== SHARE_PATH) return;
  event.respondWith((async function () {
    let kept = 0;
    try {
      const files = (await request.formData()).getAll("files").filter(function (f) { return f instanceof File; });
      if (files.length) { await keepShared(files, await sharer()); kept = files.length; }
    } catch (e) { kept = 0; }
    return Response.redirect("/shuttle?shared=" + (kept ? "1" : "0"), 303);
  })());
});

self.addEventListener("install", function () { self.skipWaiting(); });
self.addEventListener("activate", function (event) { event.waitUntil(self.clients.claim()); });

self.addEventListener("push", function (event) {
  let d = {};
  try { d = event.data ? event.data.json() : {}; } catch (e) { d = {}; }
  const options = {
    body: String(d.body || ""),
    icon: "/static/icon-192.png",
    badge: "/static/icon-192.png",
    data: { url: String(d.url || "/") },
  };
  if (d.tag) { options.tag = String(d.tag); options.renotify = true; }
  // open pages hear of it too: a page that shows what the notification is about looks it up at once
  const tell = self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(function (list) {
    list.forEach(function (c) { c.postMessage({ type: "ma-push", url: options.data.url }); });
  }).catch(function () { /* the notification is what counts */ });
  event.waitUntil(Promise.all([self.registration.showNotification(String(d.title || "mail-analyzer"), options), tell]));
});

self.addEventListener("notificationclick", function (event) {
  event.notification.close();
  let target;
  try {
    target = new URL((event.notification.data && event.notification.data.url) || "/", self.location.origin);
  } catch (e) { target = new URL("/", self.location.origin); }
  if (target.origin !== self.location.origin) target = new URL("/", self.location.origin);   // only our own pages
  event.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(function (list) {
    for (const client of list) {
      if ("focus" in client) {
        if ("navigate" in client) client.navigate(target.href).catch(function () {});
        return client.focus();
      }
    }
    return self.clients.openWindow(target.href);
  }));
});
