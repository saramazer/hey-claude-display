// ---------------------------------------------------------------- reloading after an update
// Once a minute the page asks the server whether its files have changed. If they have (and
// auto_reload is on in config.json), or a reload was asked for from the laptop, it waits for a quiet
// moment, reloads, and starts without a tap if Chrome allows it.
const PAGE_CHECK_MS = 60000, RELOAD_QUIET_MS = 120000, RELOAD_TRIES = 3;
let loadedPage = null, lastSeenVersion = "", reloading = false;

function quietNow() {
  return state === "listening" && !musicOn() && !reloading
    && (current === "home" || current === "cal") && Date.now() - lastUse > RELOAD_QUIET_MS;
}
async function checkForUpdate() {
  try {
    const p = await (await fetch("/api/page-version", { signal: withTimeout(10000) })).json();
    if (!loadedPage) { loadedPage = p; lastSeenVersion = p.version; return; }
    const asked = p.reload_asked !== loadedPage.reload_asked;
    // The same new version twice in a row: the update has finished unpacking.
    const updated = p.auto_reload && p.version !== loadedPage.version && p.version === lastSeenVersion;
    lastSeenVersion = p.version;
    if (!(asked || updated) || !quietNow()) return;
    // The page needs a library from the internet, so never reload without a connection.
    const lib = document.querySelector('script[src*="onnxruntime"]').src;
    if (!(await fetch(lib, { method: "HEAD", cache: "no-store", signal: withTimeout(10000) })).ok || !quietNow()) return;
    reloadAndStart(1);
  } catch (e) {}
}
function reloadAndStart(tries) {
  reloading = true;
  sessionStorage.setItem("startByItself", JSON.stringify({ at: Date.now(), tries }));
  location.reload();
}
// Says why the display can't start without a tap, or "" if it can.
async function whyTapNeeded() {
  try {
    if ((await navigator.permissions.query({ name: "microphone" })).state !== "granted") return "the microphone is not always allowed";
  } catch (e) {}
  const url = URL.createObjectURL(toWav([new Float32Array(1600)]));   // a moment of silence
  try { await new Audio(url).play(); } catch (e) { return "Chrome wants a tap before it plays sound"; }
  finally { setTimeout(() => URL.revokeObjectURL(url), 2000); }
  const ctx = new AudioContext();
  ctx.resume().catch(() => {});
  for (let i = 0; i < 20 && ctx.state !== "running"; i++) await sleep(100);
  const running = ctx.state === "running";
  ctx.close().catch(() => {});
  return running ? "" : "Chrome wants a tap before it uses the microphone";
}
// Runs as the page loads. Does nothing unless the page has just reloaded itself.
async function startByItself() {
  let note = null;
  try { note = JSON.parse(sessionStorage.getItem("startByItself")); sessionStorage.removeItem("startByItself"); } catch (e) {}
  if (!note || Date.now() - note.at > 180000) return;
  let why = "";
  try {
    if (!window.ort) throw new Error("no connection");
    await ready;
  } catch (e) {
    if (note.tries < RELOAD_TRIES) { setTimeout(() => reloadAndStart(note.tries + 1), 20000); return; }
    why = "the page could not load: " + e.message;
  }
  if (!why && state === "off") why = await whyTapNeeded();
  if (!why && state === "off") { await startDisplay(); if (state === "off") why = "the microphone did not start"; }
  postJson("/api/reload-result", { ok: !why, why }).catch(() => {});
}