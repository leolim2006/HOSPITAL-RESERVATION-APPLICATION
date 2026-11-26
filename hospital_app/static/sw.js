// Small service worker: keeps the app shell so it opens like an app. Pages always come from the server.
const CACHE = "hospitalbook-v1";
const SHELL = ["/static/style.css", "/static/app.js", "/static/icon-192.png", "/offline"];
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET" || u.origin !== location.origin) return;
  if (u.pathname.startsWith("/static/")) {
    e.respondWith(caches.match(r).then(hit => hit || fetch(r)));
  } else if (r.mode === "navigate") {
    e.respondWith(fetch(r).catch(() => caches.match("/offline")));
  }
});
