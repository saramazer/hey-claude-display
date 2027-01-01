if (!window.ort) startByItself();   // the library didn't load, so nothing below will run: try again
ort.env.wasm.wasmPaths = "https://cdn.jsdelivr.net/npm/onnxruntime-web@1.17.3/dist/";
ort.env.wasm.numThreads = 1;
resetWake();
// ---------------------------------------------------------------- sending indicator
// On while sound is being recorded to send (after a wake, soft wake or button
// press, or once a follow-up starts) and while it is being sent.
setInterval(() => {
  const on = SHOW_SENDING && (uploading || (state === "capturing" && (mode !== "followup" || heardSpeech)));
  $("sending").classList.toggle("on", on);
}, 150);

$("enRec").addEventListener("click", e => { e.stopPropagation(); enrollRecord(); });
$("enSave").addEventListener("click", e => { e.stopPropagation(); enrollSave(); });
$("enDone").addEventListener("click", e => { e.stopPropagation(); location.href = "/"; });
$("enroll").addEventListener("click", e => e.stopPropagation());

// The big button, any key, or a tap on the screen works like the wake word.
function manualWake() {
  if (state === "listening") beginCapture("button");
}
document.addEventListener("keydown", e => {
  if (e.target && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;   // typing a name on the voice screen
  e.preventDefault();
  if (state !== "off" && touchStopsMusic()) return;
  if (state === "busy" && speaking) { interruptSpeech(); beginCapture("button"); return; }   // the button cuts an answer short
  manualWake();
});
document.addEventListener("click", () => {
  if (state === "off") return;
  if (touchStopsMusic()) return;                                  // a touch always stops the song
  if (state === "busy" && speaking) { interruptSpeech(); beginCapture("button"); return; }   // touch cuts an answer short
  manualWake();
});

// ---------------------------------------------------------------- watchdog
// Checks once a second, even if no sound is coming in.
let busySince = 0, lastState = "";
setInterval(() => {
  if (state !== lastState) { lastState = state; if (state === "busy") busySince = Date.now(); }
  if (state === "off" || restarting) return;
  const now = Date.now();
  if ((state === "listening" || state === "capturing") && now - lastAudio > 4000) {
    restartMic("microphone went quiet"); return;
  }
  const track = mic && mic.stream.getAudioTracks()[0];
  if (track && (track.readyState === "ended" || (track.muted && now - (track.mutedSince ||= now) > 5000))) {
    restartMic("microphone was switched off"); return;
  }
  if (track && !track.muted) track.mutedSince = 0;
  if (mic && mic.ctx.state === "suspended") mic.ctx.resume().catch(() => {});
  if (state === "capturing" && now - qStart > MAX_QUESTION_MS + 3000) {
    if (heardSpeech) finishQuestion(); else backToListening(true);
  }
  if (state === "busy" && now - busySince > 90000) {   // something hung: start over
    speechSynthesis.cancel(); backToListening(true);
  }
}, 1000);
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && state !== "off" && Date.now() - lastAudio > 2000) restartMic("screen came back on");
});

// ---------------------------------------------------------------- housekeeping
setInterval(() => {
  // Safety net: never leave "I'm listening" on screen when it isn't listening for a question.
  if (state === "listening" && current === "listen" && Date.now() - lastSwitch > 3000) {
    if ($("aa").textContent) show("answer"); else restScreen();
  }
  if (state === "listening" && current === "answer" && Date.now() - answerShownAt > ANSWER_STAYS_MS) {
    restScreen(); history = []; $("aa").textContent = "";
  }
}, 5000);

setInterval(() => {
  if (DEBUG) $("rot").textContent = rotationWhy(Date.now());
  if (state !== "listening" || musicOn() || (current !== "home" && current !== "cal")) return;
  const now = Date.now();
  if (now < holdCalUntil || now - lastUse < PAUSE_AFTER_USE_MS) return;
  if (now - lastSwitch >= ROTATE_MS[current]) show(current === "home" ? "cal" : "home", true);
}, 1000);

setInterval(() => { if (state !== "off") watchMusic(); }, 1000);
setInterval(checkScreen, 30000);
setInterval(() => requestAnimationFrame(() => { lastFrame = Date.now(); }), 5000);   // only runs while Chrome really draws
tickClock(); setInterval(tickClock, 15000);
loadCalendar(); setInterval(loadCalendar, 60000);

window.onYouTubeIframeAPIReady = () => { ytReady = true; };
// YouTube may finish loading before this file does; if so, its call above was missed.
if (window.YT && YT.loaded) ytReady = true;
// Asks the tablet to keep the screen on. Checked every minute, because the request can fail or be
// dropped, for example just after a reload, and then the screen would go dark by itself.
async function keepAwake() {
  if (awake && !awake.released) return;
  try { awake = await navigator.wakeLock.request("screen"); }
  catch (e) { awake = null; if (DEBUG) status("could not keep the screen on: " + e.message); }
}
setInterval(() => { if (state !== "off" && document.visibilityState === "visible") keepAwake(); }, 60000);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") keepAwake(); });

const ready = (async () => {
  try {
    const c = await (await fetch("/api/config")).json();
    NAME = c.name || NAME;
    NAME_FIXES = c.name_fixes || {}; SAY_LIKE = c.say_like || {};
    FAMILY_AND = c.family_and || FAMILY_AND; STAFF = c.staff || STAFF;
    if (c.show_sending_indicator === false) SHOW_SENDING = false;
    if (c.wake_word === false) WAKE_ON = false;
    if (c.wake_threshold) THRESHOLD = Number(c.wake_threshold);
    if (c.wake_confirm_threshold) MAYBE_THRESHOLD = Math.min(Number(c.wake_confirm_threshold), THRESHOLD);
    if (c.music_wake_threshold) MUSIC_MAYBE = Number(c.music_wake_threshold);
    if (c.music_stall_seconds) MUSIC_STALL_MS = Number(c.music_stall_seconds) * 1000;
    if (c.home_seconds) ROTATE_MS.home = Number(c.home_seconds) * 1000;
    if (c.calendar_seconds) ROTATE_MS.cal = Number(c.calendar_seconds) * 1000;
    if (c.fade_seconds) FADE_S = Number(c.fade_seconds);
    if (c.pause_rotation_after_use_seconds) PAUSE_AFTER_USE_MS = Number(c.pause_rotation_after_use_seconds) * 1000;
    if (c.calendar_hold_seconds) CAL_HOLD_MS = Number(c.calendar_hold_seconds) * 1000;
    if (c.answer_after_seconds) END_SILENCE_MS = Number(c.answer_after_seconds) * 1000;
    if (c.followup_seconds !== undefined && Number(c.followup_seconds) >= 0) FOLLOW_UP_MS = Number(c.followup_seconds) * 1000;
    if (c.patience_seconds) PATIENCE_MS = Math.max(END_SILENCE_MS, Number(c.patience_seconds) * 1000);
  } catch (e) {}
  document.querySelectorAll(".name").forEach(n => n.textContent = NAME);
  await loadWake();
  try {
    const r = await fetch("/api/speak", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: "Yes?" }) });
    if (r.ok) yesAudio = URL.createObjectURL(await r.blob());
  } catch (e) {}
})();

// Full screen hides Chrome's address bar and the Android buttons. It needs a
// tap, so it happens on "Tap to start" and again on any tap if it was lost.
function goFullScreen() {
  const el = document.documentElement;
  if (!document.fullscreenElement && el.requestFullscreen) el.requestFullscreen({ navigationUI: "hide" }).catch(() => {});
}
document.addEventListener("click", goFullScreen, true);
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});

$("start").addEventListener("click", e => { if (state !== "off") return; e.stopPropagation(); startDisplay(); }, true);   // while it fades away, a tap belongs to the next screen
checkForUpdate(); setInterval(checkForUpdate, PAGE_CHECK_MS);
startByItself();
async function startDisplay() {
  if (state !== "off") return;
  $("start").querySelector(".big").textContent = "Starting...";
  try {
    await ready;
    await startMic();
    keepAwake();
    await loadVoices();
    if (!WAKE_ON) {   // button only: change the on-screen instructions to match
      document.querySelector("#home h1").innerHTML = `<span class="name">${esc(NAME)}</span>, ask me anything.<br><span class="wake">Press the button.</span>`;
      document.querySelector("#home .examples").innerHTML = '"When is my next doctor\'s appointment?"<br>"Where is my watch charger?"';
      document.querySelectorAll("#cal .tip").forEach(t => t.innerHTML = "Ask me anything. <b>Press the button to ask.</b>");
    }
    if (ENROLL) { state = "listening-paused"; $("enName").value = NAME; show("enroll"); showVoiceList(); }
    else { state = "listening"; lastUse = 0; show("home"); }
    startHealthReports();
  } catch (err) {
    $("start").querySelector(".big").textContent = "Tap to start";
    status("could not start: " + err.message);
  }
}
