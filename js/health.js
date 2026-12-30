// ---------------------------------------------------------------- health reports
// Every minute the page tells the server it is alive (for Healthchecks.io), but only while a screen is
// really showing and its clock is right. A blank or frozen page stops the check-ins, and the family is alerted. Also,
// the family is told if the charger comes unplugged for more than a minute.
let healthStarted = false;
function startHealthReports() {
  if (healthStarted) return;
  healthStarted = true;
  let told = "";
  const beat = () => {
    const why = pageProblem();
    if (why !== told) logEvent(why ? "check-ins stopped: " + why : "check-ins started again");
    told = why;
    if (!why) sendBeat();
  };
  const sendBeat = () => fetch("/api/heartbeat", { method: "POST", body: state + " " + (SCREEN_NAMES[current] || current) + (awake && !awake.released ? " screen-on " : " screen-may-sleep ") + (loadedPage ? loadedPage.version : ""), signal: withTimeout(10000) }).catch(() => {});
  beat(); setInterval(beat, 60000);
  if (!navigator.getBattery) return;
  navigator.getBattery().then(b => {
    let unplugTimer = null, told = false;
    const check = () => {
      if (!b.charging && !unplugTimer && !told) {
        unplugTimer = setTimeout(() => {
          unplugTimer = null;
          if (!b.charging) { told = true; postJson("/api/power", { event: "unplugged", level: Math.round(b.level * 100) }).catch(() => {}); }
        }, 60000);
      }
      if (b.charging) {
        clearTimeout(unplugTimer); unplugTimer = null;
        if (told) { told = false; postJson("/api/power", { event: "plugged in", level: Math.round(b.level * 100) }).catch(() => {}); }
      }
    };
    b.addEventListener("chargingchange", check);
    check();
  }).catch(() => {});
}
