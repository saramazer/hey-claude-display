// Chrome keeps this small helper, so it works even while the server is still starting, like right after
// the tablet turns on. If the display's page can't be reached, it shows "Starting up" instead of Chrome's
// error page, and opens the display by itself as soon as the server answers. It never saves old pages.
const STARTING = `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no"><meta name="theme-color" content="#12263F">
<title>Starting up</title><style>
html, body { height: 100%; margin: 0; touch-action: none; } body { background: #12263F; color: #fff; font-family: "Atkinson Hyperlegible", system-ui, sans-serif;
display: flex; flex-direction: column; justify-content: center; align-items: center; text-align: center; padding: 0 6vw; box-sizing: border-box; }
#big { font-size: 12vh; font-weight: 700; } #sub { font-size: 5.5vh; margin-top: 3vh; color: #D5DEEA; }
</style></head><body><div id="big">Starting up</div><div id="sub">One moment, please.</div><script>
setInterval(async () => { try { if ((await fetch("/api/page-version", { cache: "no-store" })).ok) location.reload(); } catch (e) {} }, 2000);
setTimeout(() => { document.getElementById("sub").textContent = "This is taking longer than usual. Please turn the tablet off and on again."; }, 180000);
</script></body></html>`;
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.mode !== "navigate" || e.request.method !== "GET" || u.origin !== location.origin || u.pathname !== "/") return;
  e.respondWith(fetch(e.request).catch(() => new Response(STARTING, { headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } })));
});