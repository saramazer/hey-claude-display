let current = "start", lastSwitch = 0, lastUse = 0, holdCalUntil = 0;
function show(view, slow) {
  document.body.style.setProperty("--fade", slow ? FADE_S + "s" : ".35s");
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("on", v.id === view));
  if (view !== current) lastSwitch = Date.now();
  current = view;
}
// The resting screen: the song if one is playing, the calendar while it is being held (she asked to
// see it), otherwise the main screen.
function restScreen() { if (music) show("music"); else show(Date.now() < holdCalUntil ? "cal" : "home"); }

// ---------------------------------------------------------------- taking turns
// The main screen and the calendar take turns, with a slow fade. They hold
// still for a couple of minutes after she uses the display, and while a song plays.
function rotationWhy(now) {   // for ?debug=1: why the screens are or aren't taking turns
  if (state !== "listening") return `not switching: ${state}`;
  if (music) return "not switching: a song is on";
  if (current !== "home" && current !== "cal") return `not switching: on the ${current} screen`;
  if (now < holdCalUntil) return `calendar held ${Math.ceil((holdCalUntil - now) / 1000)}s more`;
  if (now - lastUse < PAUSE_AFTER_USE_MS) return `paused after use, ${Math.ceil((PAUSE_AFTER_USE_MS - (now - lastUse)) / 1000)}s more`;
  return `next switch in ${Math.max(0, Math.ceil((ROTATE_MS - (now - lastSwitch)) / 1000))}s`;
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
