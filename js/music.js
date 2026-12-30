// ---------------------------------------------------------------- music
// music = { title, artist, kind: "youtube" | "file", starting, played, pos, movedAt }
// The players themselves are the truth: musicOn() asks them, and watchMusic() checks every second that
// they and the page agree. There is never more than one player, and stopping always removes it.
let music = null, ytPlayer = null, ytReady = false, songId = 0;
const ytFrames = () => [...document.querySelectorAll("#ytwrap iframe")];
const fileOn = () => !$("localSong").paused;
const ytState = () => { try { return ytPlayer.getPlayerState(); } catch (e) { return null; } };
function musicOn() { return !!(music || ytPlayer || ytFrames().length || fileOn()); }
function setMusicScreen(song) {
  $("mWhat").textContent = "Playing your song";
  $("mTitle").textContent = song.title; $("mArtist").textContent = song.artist || "";
  $("mStop").innerHTML = `To stop, say <b>"${WAKE_NAME}, stop"</b> or touch the screen.`;
  $("ytwrap").style.display = song.youtube ? "block" : "none";
}
// Stops and removes every player, whatever the page believes about them.
function clearPlayers() {
  const p = ytPlayer, a = $("localSong"); ytPlayer = null;
  try { p.stopVideo(); } catch (e) {}
  try { p.destroy(); } catch (e) {}
  $("ytwrap").innerHTML = '<div id="yt"></div><div id="ytcover"></div>';   // also takes away a player that wouldn't go
  $("ytwrap").style.display = "none";
  a.onended = a.onerror = a.onplaying = null;
  try { a.pause(); a.removeAttribute("src"); a.load(); } catch (e) {}
}
// why goes to server.log. quiet: the caller shows the next screen itself.
function stopMusic(why, quiet) {
  const was = musicOn(), title = music ? ": " + music.title : "";
  songId++; music = null;       // anything the old player still sends is ignored from here on
  clearPlayers();
  if (was) logEvent("music " + (why || "stopped") + title);
  if (!quiet && current === "music") { lastUse = Date.now(); show("home"); }
}
async function songProblem(why) {
  const t = music ? music.title : "A song";
  if (musicOn()) stopMusic("errored (" + why + ")"); else logEvent("music errored (" + why + ")");
  if (state === "listening") state = "busy"; else return reportSong(t, why);
  await reportSong(t, why);
  await say(`I'm sorry, that song won't play right now. I'll let ${FAMILY_AND} know.`);
  if (!speechInterrupted) backToListening(true);
}
async function reportSong(title, why) { try { await postJson("/api/song-problem", { title, why }); } catch (e) {} }
async function playSong(song) {
  stopMusic("stopped for another song", true);
  if (song.problem) return songProblem(song.problem);
  const id = songId, mine = f => e => { if (id === songId && music) f(e); };   // only the song that is on now counts
  music = { title: song.title, artist: song.artist, kind: song.youtube ? "youtube" : "file", starting: true };
  setMusicScreen(song); show("music");
  logEvent("music asked for: " + song.title);
  const playing = mine(() => { if (music.state !== "playing") logEvent(`music ${music.played ? "resumed" : "started"}: ${music.title}`); music.state = "playing"; music.played = true; });
  if (song.file) {
    const a = $("localSong"); a.src = song.file;
    a.onplaying = playing;
    a.onended = mine(() => stopMusic("ended"));
    a.onerror = mine(() => songProblem("the music file could not be played"));
    a.play().catch(() => {});   // if Chrome refuses, watchMusic() ends it
    music.starting = false;
    return;
  }
  for (let i = 0; i < 50 && !ytReady && id === songId; i++) await sleep(200);
  if (id !== songId) return;    // stopped, or another song asked for, while YouTube was loading
  if (!ytReady) return songProblem("YouTube did not load. Check the tablet's internet");
  ytPlayer = new YT.Player("yt", {
    videoId: song.youtube,
    playerVars: { autoplay: 1, controls: 0, rel: 0, playsinline: 1, modestbranding: 1, iv_load_policy: 3, fs: 0, disablekb: 1 },
    events: {
      onReady: mine(() => ytPlayer.playVideo()),
      onStateChange: mine(e => {
        if (e.data === YT.PlayerState.PLAYING) playing();
        if (e.data === YT.PlayerState.PAUSED && music.state !== "paused") { music.state = "paused"; logEvent("music paused by the player: " + music.title); }
        if (e.data === YT.PlayerState.ENDED) stopMusic("ended");
      }),
      onError: mine(e => songProblem({ 2: "the link is not right", 5: "the player had a problem",
        100: "the video was removed or is private", 101: "the owner does not allow it to play on other sites",
        150: "the owner does not allow it to play on other sites" }[e.data] || "YouTube error " + e.data)),
    },
  });
  music.starting = false;
}
// Once a second. Stops a player nobody asked for, two at once, and a song that has not moved for
// MUSIC_STALL_MS (YouTube then shows only black), and puts the right screen back.
function watchMusic(now = Date.now()) {
  if (!music) {
    if (musicOn()) stopMusic("stopped (a player was still going with no song on)");
    if (current === "music" && state === "listening") show("home");
    return;
  }
  if (music.starting) return;
  if (ytFrames().length + (fileOn() ? 1 : 0) > 1) return stopMusic("stopped (two players at once)");
  let pos = null;
  try { pos = music.kind === "file" ? $("localSong").currentTime : ytPlayer.getCurrentTime(); } catch (e) {}
  if (!music.movedAt || (typeof pos === "number" && pos !== music.pos)) { music.pos = pos; music.movedAt = now; }
  if (music.kind === "youtube" && ytState() === YT.PlayerState.ENDED) return stopMusic("ended");
  if (now - music.movedAt > MUSIC_STALL_MS) {
    const why = `nothing played for ${Math.round(MUSIC_STALL_MS / 1000)} seconds`;
    if (music.played) return stopMusic(`errored (${why})`);
    return songProblem(why);
  }
  if (state === "listening" && current !== "music") show("music");
}
// A tap or the button always stops a song, even while a soft wake is being checked or when the page
// had lost track of the player. Returns true if it did.
function touchStopsMusic() {
  if (!musicOn() && current !== "music") return false;
  turn++;                      // a recording still being checked no longer counts
  if (speaking) interruptSpeech();
  stopMusic("stopped (touch or button)", true);
  lastUse = Date.now(); $("aa").textContent = "";
  backToListening(true);
  return true;
}
