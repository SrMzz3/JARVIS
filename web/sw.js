const CACHE_VERSION = "jarvis-mobile-v1";
const APP_SHELL = [
  "/offline.html",
  "/manifest.webmanifest",
  "/assets/favicon.svg",
  "/assets/styles.css",
  "/assets/login.css",
  "/assets/app.js",
  "/assets/login.js",
  "/assets/voice.js",
  "/assets/mobile.js",
  "/assets/vendor/vosk.js",
  "/assets/mobile-icon-192.png",
  "/assets/mobile-icon-512.png"
];

self.addEventListener("install", event => {
  event.waitUntil(
    caches.open(CACHE_VERSION)
      .then(cache => cache.addAll(APP_SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(key => key.startsWith("jarvis-mobile-") && key !== CACHE_VERSION).map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;

  // Never cache account, session, API, health or user-specific responses.
  if (url.pathname.startsWith("/auth/") || url.pathname.startsWith("/api/") || url.pathname === "/health") return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(async () => {
        const cached = await caches.match("/offline.html");
        return cached || new Response("Você está offline.", {status: 503, headers: {"Content-Type": "text/plain; charset=utf-8"}});
      })
    );
    return;
  }

  // Static assets (including the optional local Vosk model) are cached only
  // after a successful network response. API and authenticated data stay live.
  if (url.pathname.startsWith("/assets/")) {
    event.respondWith(
      caches.match(request).then(cached => {
        if (cached) return cached;
        return fetch(request).then(response => {
          if (response.ok && response.type === "basic") {
            const copy = response.clone();
            caches.open(CACHE_VERSION).then(cache => cache.put(request, copy));
          }
          return response;
        });
      })
    );
  }
});
