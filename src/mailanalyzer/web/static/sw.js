// mail-analyzer: service worker for notifications (web push).
// It does two things only: show a message that was pushed, and open the app when
// the message is tapped. It stores nothing and answers no page requests.
"use strict";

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
  event.waitUntil(self.registration.showNotification(String(d.title || "mail-analyzer"), options));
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
