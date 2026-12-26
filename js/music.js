// ---------------------------------------------------------------- music
// music = { title, artist, kind: "youtube" | "file", paused, blocked }
let music = null, ytPlayer = null, ytReady = false, startCheck = null;
function setMusicScreen(song) {
  $("mWhat").textContent = "Playing your song";
  $("mTitle").textContent = song.title; $("mArtist").textContent = song.artist || "";
  $("mStop").innerHTML = `To stop, say <b>"${WAKE_NAME}, stop"</b> or touch the screen.`;
  $("ytwrap").style.display = song.youtube ? "block" : "none";
}
async function songProblem(why) {
  const t = music ? music.title : "A song";
  stopMusic();
  try { await postJson("/api/song-problem", { title: t, why }); } catch (e) {}
  if (state === "listening") {
    state = "busy";
    await say(`I'm sorry, that song won't play right now. I'll let ${FAMILY_AND} know.`);
    backToListening(true);
  }
}
async function playSong(song) {
  stopMusic(true);
  if (song.problem) return songProblem(song.problem);
  music = { title: song.title, artist: song.artist, kind: song.youtube ? "youtube" : "file", paused: false, blocked: false };
  setMusicScreen(song); show("music");
  if (song.file) {
    const a = $("localSong"); a.src = song.file;
    a.onended = () => { stopMusic(); };
    a.onerror = () => songProblem("the music file could not be played");
    return startPlayback();
  }
  for (let i = 0; i < 50 && !ytReady; i++) await sleep(200);
  if (!ytReady) return songProblem("YouTube did not load. Check the tablet's internet");
  $("yt").outerHTML = '<div id="yt"></div>';
  ytPlayer = new YT.Player("yt", {
    videoId: song.youtube,
    playerVars: { autoplay: 1, controls: 0, rel: 0, playsinline: 1, modestbranding: 1, iv_load_policy: 3 },
    events: {
      onReady: () => startPlayback(),
      onStateChange: e => {
        if (e.data === YT.PlayerState.PLAYING && music) { music.blocked = false; $("mWhat").textContent = "Playing your song"; }
        if (e.data === YT.PlayerState.ENDED) stopMusic();
      },
      onError: e => songProblem({ 2: "the link is not right", 5: "the player had a problem",
        100: "the video was removed or is private", 101: "the owner does not allow it to play on other sites",
        150: "the owner does not allow it to play on other sites" }[e.data] || "YouTube error " + e.data),
    },
  });
}
function startPlayback() {
  if (!music) return;
  if (music.kind === "file") $("localSong").play().catch(() => blockedNotice());
  else if (ytPlayer && ytPlayer.playVideo) ytPlayer.playVideo();
  clearTimeout(startCheck);
  startCheck = setTimeout(() => {   // Chrome sometimes wants a tap before music can start
    if (!music || music.paused) return;
    const playingNow = music.kind === "file" ? !$("localSong").paused
      : ytPlayer && ytPlayer.getPlayerState && ytPlayer.getPlayerState() === YT.PlayerState.PLAYING;
    if (!playingNow) blockedNotice();
  }, 8000);
}
function blockedNotice() {
  if (!music) return;
  music.blocked = true;
  $("mWhat").textContent = "Touch the screen to start the song";
}
// A soft wake turns the song down instead of pausing it, until the check is done.
function duckMusic(down) {
  if (!music) return;
  music.ducked = down;
  const v = down ? 25 : 100;
  try { if (music.kind === "file") $("localSong").volume = v / 100; else if (ytPlayer && ytPlayer.setVolume) ytPlayer.setVolume(v); } catch (e) {}
}
function pauseMusic() {
  if (!music) return;
  music.paused = true;
  if (music.kind === "file") $("localSong").pause();
  else if (ytPlayer && ytPlayer.pauseVideo) ytPlayer.pauseVideo();
}
function resumeMusic() {
  if (!music) return;
  music.paused = false; show("music");
  startPlayback();
}
function stopMusic(quiet) {
  clearTimeout(startCheck);
  const was = !!music;
  music = null;
  try { $("localSong").pause(); $("localSong").removeAttribute("src"); } catch (e) {}
  try { if (ytPlayer && ytPlayer.destroy) ytPlayer.destroy(); } catch (e) {}
  ytPlayer = null;
  if (was && !quiet && state === "listening") { lastUse = Date.now(); show("home"); }
}
