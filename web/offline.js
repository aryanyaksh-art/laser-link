// Keeps the page working without internet once it has been opened from a web address. Opened from disk it is not needed.
// The newest files are used whenever they can be reached within 3 seconds.
const FILES = ["./", "index.html", "edgecode.js", "oneway.js", "picture.js", "pico.js"], NAME = "laser-link";
addEventListener("install", e => e.waitUntil(caches.open(NAME).then(c => c.addAll(FILES)).then(() => skipWaiting())));
addEventListener("activate", e => e.waitUntil(clients.claim()));
addEventListener("fetch", e => {
  if (e.request.method !== "GET" || !e.request.url.startsWith(registration.scope)) return;
  e.respondWith((async () => {
    const kept = await caches.open(NAME), find = () => kept.match(e.request, {ignoreSearch: true});
    try {
      const fresh = await fetch(e.request, {signal: AbortSignal.timeout(3000)});
      if (fresh.ok && await find()) await kept.put(e.request.url.split("?")[0], fresh.clone());
      return fresh.ok ? fresh : await find() || fresh;
    } catch (problem) {
      const old = await find();
      if (old) return old;
      throw problem;
    }
  })());
});
