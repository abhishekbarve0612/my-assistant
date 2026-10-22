/* The installable app's service worker.
 *
 * It keeps only the app shell (the page, scripts, styles, fonts and icons) so the installed app
 * opens offline with a plain "You're offline" notice. It never stores API responses: notes,
 * plans and Me records stay on the Mac, not on a lost phone. Push messages are handled here
 * from task A4 on.
 */
const SHELL_CACHE = "assistant-shell-v1";
const OFFLINE_HTML =
  '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">' +
  '<title>Assistant</title><body style="font-family:system-ui,sans-serif;background:#f7f7f0;color:#2d3628;' +
  'display:grid;place-items:center;min-height:100vh;margin:0;text-align:center;padding:16px">' +
  "<main><h1 style=\"font-weight:500\">You're offline</h1>" +
  "<p>The assistant runs on your Mac. Connect to Tailscale, check the Mac is awake, then try again.</p></main>";

/** Whether a request may be answered from, and stored in, the shell cache. */
function isShellRequest(request) {
  if (request.method !== "GET") return false;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return false;
  return !(url.pathname === "/api" || url.pathname.startsWith("/api/"));
}

self.addEventListener("install", () => self.skipWaiting());

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== SHELL_CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  if (!isShellRequest(event.request)) return; // the network answers; nothing is stored
  event.respondWith(shellResponse(event.request));
});

/** Network first, so a new build shows at once; the cached copy only when offline. */
async function shellResponse(request) {
  const cache = await caches.open(SHELL_CACHE);
  try {
    const response = await fetch(request);
    if (response.ok && response.type === "basic") {
      // Every client-side route is the same page: keep it under one key.
      const key = request.mode === "navigate" ? "/" : request;
      await cache.put(key, response.clone());
    }
    return response;
  } catch (error) {
    const cached = await cache.match(request.mode === "navigate" ? "/" : request);
    if (cached) return cached;
    if (request.mode === "navigate") {
      return new Response(OFFLINE_HTML, { headers: { "Content-Type": "text/html; charset=utf-8" } });
    }
    throw error;
  }
}
