// Keeps the page working without internet once it has been opened from a web address. Opened from disk it is not needed.
// Each time the page is opened it gets the newest files, if all of them can be had within 3 seconds. If not, all of them stay as they were, so old and new are never mixed.
const FILES = ["./", "index.html", "edgecode.js", "oneway.js", "picture.js", "pico.js"], NAME = "laser-link";
async function renew(wait) {
  const signal = AbortSignal.timeout(wait), all = await Promise.all(FILES.map(async f => {
    const r = await fetch(f, {cache: "no-cache", signal});
    if (!r.ok) throw new Error(f + " is missing");
    return [f, new Response(await r.blob(), {headers: {"Content-Type": r.headers.get("Content-Type") || ""}})];
  }));
  const kept = await caches.open(NAME);
  await Promise.all(all.map(([f, r]) => kept.put(f, r)));
}
addEventListener("install", e => e.waitUntil(renew(60000).then(() => skipWaiting())));
addEventListener("activate", e => e.waitUntil(clients.claim()));
addEventListener("fetch", e => {
  if (e.request.method !== "GET" || !e.request.url.startsWith(registration.scope)) return;
  e.respondWith((async () => {
    if (e.request.mode === "navigate") await renew(3000).catch(() => {});
    return await (await caches.open(NAME)).match(e.request, {ignoreSearch: true}) || fetch(e.request);
  })());
});
