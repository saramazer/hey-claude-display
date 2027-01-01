let current = "start", lastSwitch = 0, lastUse = 0, holdCalUntil = 0;
const SCREEN_NAMES = { cal: "calendar", listen: "listening", enroll: "learn a voice" };
function show(view, slow) {
  document.body.style.setProperty("--fade", slow ? FADE_S + "s" : ".35s");
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("on", v.id === view));
  if (view !== current) { lastSwitch = Date.now(); logEvent("screen " + (SCREEN_NAMES[view] || view)); }
  current = view;
}
// The resting screen: the song if one is playing, the calendar while it is being held (she asked to
// see it), otherwise the main screen.
function restScreen() { if (music) show("music"); else show(Date.now() < holdCalUntil ? "cal" : "home"); }

// ---------------------------------------------------------------- is anything really showing?
// Says what is wrong with the screen, or "". app.js checks every 30 seconds, and health.js before each check-in.
let lastClock = 0, lastFrame = Date.now();
function screenProblem() {
  if (state === "off") return "";                    // waiting for the first tap
  if (document.visibilityState !== "visible") return "the page is not on the screen";
  const full = document.fullscreenElement;
  if (full && full !== document.documentElement) return "the video player fills the screen";
  const on = [...document.querySelectorAll(".view.on")], v = $(current);
  if (!v || on.length !== 1 || on[0] !== v) return "no screen is showing";
  const cs = getComputedStyle(v), r = v.getBoundingClientRect();
  const fading = Date.now() - lastSwitch < Math.max(FADE_S * 1000, 350) + 2000;
  if (!fading && (Number(cs.opacity) < 0.99 || (v.checkVisibility && !v.checkVisibility({ checkOpacity: true })))) return `the ${SCREEN_NAMES[current] || current} screen is stuck part way`;
  if (cs.visibility !== "visible" || cs.display === "none" || r.width < innerWidth * 0.9 || r.height < innerHeight * 0.9) return `the ${SCREEN_NAMES[current] || current} screen is hidden`;
  const top = document.elementFromPoint(innerWidth / 2, innerHeight / 2);
  if (!fading && top && !v.contains(top)) return "something covers the screen";
  if (!v.innerText.trim() || (current === "answer" && !$("aa").textContent.trim())) return `the ${SCREEN_NAMES[current] || current} screen is empty`;
  if (current === "music" && !musicOn()) return "the music screen is up with no song";
  return "";
}
// A frozen page can still run its timers, so the clock text and the drawing itself are checked too.
function pageProblem() {
  return screenProblem() || (Date.now() - lastClock > 120000 ? "the clock has stopped" : "")
    || (Date.now() - lastFrame > 120000 ? "Chrome is not drawing the page" : "");
}
let screenTold = "";
function checkScreen() {
  const why = screenProblem();
  if (!why) { screenTold = ""; return; }
  if (document.visibilityState !== "visible") {      // another app, or the screen is off: nothing to put back
    if (screenTold !== why) { screenTold = why; logEvent("screen problem: " + why); }
    return;
  }
  logEvent("recovered from blank screen (" + why + ")");
  if (document.fullscreenElement && document.fullscreenElement !== document.documentElement) document.exitFullscreen().catch(() => {});
  if (musicOn()) stopMusic("stopped (blank screen)", true);
  document.querySelectorAll(".view").forEach(v => { v.classList.remove("on"); for (const k of ["opacity", "visibility", "display", "transition", "animation"]) v.style.removeProperty(k); });
  holdCalUntil = 0; $("home").getBoundingClientRect();
  if (state === "listening") { $("aa").textContent = ""; backToListening(true); } else show("home");
  lastSwitch = Date.now();
}

// ---------------------------------------------------------------- taking turns
// The main screen and the calendar take turns, with a slow fade. They hold
// still for a couple of minutes after she uses the display, and while a song plays.
function rotationWhy(now) {   // for ?debug=1: why the screens are or aren't taking turns
  if (state !== "listening") return `not switching: ${state}`;
  if (music) return "not switching: a song is on";
  if (current !== "home" && current !== "cal") return `not switching: on the ${current} screen`;
  if (now < holdCalUntil) return `calendar held ${Math.ceil((holdCalUntil - now) / 1000)}s more`;
  if (now - lastUse < PAUSE_AFTER_USE_MS) return `paused after use, ${Math.ceil((PAUSE_AFTER_USE_MS - (now - lastUse)) / 1000)}s more`;
  return `next switch in ${Math.max(0, Math.ceil((ROTATE_MS[current] - (now - lastSwitch)) / 1000))}s`;
}
// ---------------------------------------------------------------- calendar screen
const PARTS = h => h < 12 ? "Morning" : h < 17 ? "Afternoon" : h < 21 ? "Evening" : "Night";
function tickClock() {
  const d = new Date();
  const time = d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  $("cWeekday").textContent = d.toLocaleDateString("en-US", { weekday: "long" });
  $("cPart").textContent = PARTS(d.getHours());
  $("cDate").textContent = d.toLocaleDateString("en-US", { month: "long", day: "numeric" });
  $("cTime").textContent = time;
  $("mClock").textContent = d.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" }) + "  ·  " + time;
  if ($("cTime").textContent === time) lastClock = Date.now();
}
const esc = t => String(t || "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
async function loadCalendar() {
  try {
    const st = await (await fetch("/api/state", { signal: withTimeout(15000) })).json();
    const ev = st.events || [];
    $("cEvents").innerHTML = ev.length ? ev.map(e => `
      <div class="card${e.is_today ? " todaycard" : ""}">
        <div class="when"><div class="day">${esc(e.day_label)}</div><div class="time">${esc(e.time_label)}</div></div>
        <div class="what"><div class="title">${esc(e.title)}</div>${e.detail ? `<div class="detail">${esc(e.detail)}</div>` : ""}</div>
      </div>`).join("") : `<div class="none">Nothing on the calendar this week.</div>`;
    $("cEvents").style.display = "flex"; $("cEvents").style.flexDirection = "column"; $("cEvents").style.gap = "2vh";
  } catch (e) {}
}
