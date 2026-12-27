// ---------------------------------------------------------------- health reports
// Every minute the page tells the server it is alive (for Healthchecks.io), and
// the family is told if the charger comes unplugged for more than a minute.
let healthStarted = false;
function startHealthReports() {
  if (healthStarted) return;
  healthStarted = true;
  const beat = () => fetch("/api/heartbeat", { method: "POST", body: state + (awake && !awake.released ? " screen-on " : " screen-may-sleep ") + (loadedPage ? loadedPage.version : ""), signal: withTimeout(10000) }).catch(() => {});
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
