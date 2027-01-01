// "Stop", "okay stop", "never mind, that's enough", "Claude, be quiet please": the whole sentence must be
// made of these words, so a real question like "Stop sign colors?" is still answered.
const STOP_WORDS = (() => {
  const what = "(?:it|that|this|now|talking|speaking|playing|listening|(?:the |this |that |my )?(?:music|song))";
  const core = `(?:(?:stop|pause)(?: ${what})*|never ?mind|that's enough|that is enough|enough|(?:be |keep )?quiet|shush|hush|shh+|no more music`
    + `|turn (?:it|that|this|(?:the |this |that )?(?:music|song)) off|turn off (?:it|that|(?:the |this |that )?(?:music|song)))`;
  const filler = "(?:okay|ok|alright|all right|no|oh|hey|hi|just|please|and|so|well|yeah|yes|um|uh|now|thanks|thank you|claude|claud|cloud|clod|clawed|clyde)";
  return new RegExp(`^\\W*(?:${filler}\\b\\W*)*${core}\\b\\W*(?:(?:${core}|${filler})\\b\\W*)*$`, "i");
})();
const isStop = t => STOP_WORDS.test((t || "").replace(/\u2019/g, "'"));
// She wants silence: stop the song, clear the answer and go back to the start without a word.
function stopSilently() {
  holdCalUntil = 0; lastUse = Date.now();
  stopMusic("stopped (asked to)", true); history = []; followupsInRow = 0;
  $("aq").textContent = ""; $("aa").textContent = ""; $("more").textContent = "";
  backToListening(true);
}
let uploading = false;
async function askYes() {
  prompted = true; state = "busy";
  $("listenText").textContent = "Yes?"; $("heard").textContent = ""; show("listen");
  question = []; promptRecording = true;
  try { await say("Yes?", true); } finally { promptRecording = false; }
  qStart = Date.now(); lastVoice = qStart; heardSpeech = false; raw = new Float32Array(0);
  state = "capturing";
}

let turn = 0;   // goes up when a touch ends a song, so a recording still being checked is dropped
// goHome "stay": it wasn't "Hey Claude" after all, so the calendar keeps the rest of its turn.
function backToListening(goHome) {
  state = "listening"; raw = new Float32Array(0); resetWake();
  cooldownUntil = Date.now() + 800; warm = 12; mode = "wake";
  $("more").textContent = "";
  if (goHome === "stay" && current === "cal") history = [];
  else if (goHome || !$("aa").textContent) { restScreen(); history = []; }
  else if (current === "listen") show("answer");   // a follow-up that turned out to be noise
}

// ---------------------------------------------------------------- sending
function toWav(chunks) {
  let len = 0; chunks.forEach(c => len += c.length);
  const buf = new ArrayBuffer(44 + len * 2), v = new DataView(buf);
  const str = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  str(0, "RIFF"); v.setUint32(4, 36 + len * 2, true); str(8, "WAVE"); str(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, SR, true); v.setUint32(28, SR * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, "data"); v.setUint32(40, len * 2, true);
  let o = 44;
  for (const c of chunks) for (const s of c) { const x = Math.max(-1, Math.min(1, s)); v.setInt16(o, x * 32767, true); o += 2; }
  return new Blob([buf], { type: "audio/wav" });
}

function withTimeout(ms) { const c = new AbortController(); setTimeout(() => c.abort(), ms); return c.signal; }
async function postJson(url, obj) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(obj), signal: withTimeout(45000) });
  const d = await r.json(); if (!r.ok) throw failed(d, r.status); return d;
}
const failed = (d, code) => Object.assign(new Error(d.error || code), { told: d.told === true });
// Something isn't working: say it calmly, with nothing technical on the screen and nothing for her to fix.
// It says the family knows only when the server really reached their phones. The details show with ?debug=1.
async function sayTrouble(what, e) {
  if (DEBUG) status(what + ": " + e.message); else status("");
  const text = "I'm having a little trouble right now. It's not anything you did. "
    + (e.told ? `I've let ${FAMILY_AND} know. ` : "") + `If you need something, please ask ${STAFF}.`;
  $("aq").textContent = ""; $("aa").textContent = text; $("more").textContent = "";
  show("answer"); fitAnswer(); answerShownAt = Date.now();
  await say(text, true);
  if (speechInterrupted) { speechInterrupted = false; history = []; return; }   // she is already asking again
  await sleep(3000);
  $("aa").textContent = "";
  backToListening(true);
}

let history = [], answerShownAt = 0;

let tTalk = 0;
let followupsInRow = 0;
async function finishQuestion() {
  state = "busy";
  if (mode === "followup") followupsInRow++; else followupsInRow = 0;
  const t0 = performance.now(), talkSecs = ((Date.now() - qStart) / 1000).toFixed(1);
  const myTurn = turn, wasPrompted = prompted, how = mode, stoppedAt = lastVoice, askedAt = Date.now();
  // Nothing more was said since the pause check: its transcript is the whole question, no need to send again.
  const reuse = peekFor === lastVoice && peekText !== null && !peekBusy && how !== "maybe" ? peekText : null;
  const sent = question, wav = reuse === null ? toWav(question) : null; question = [];
  if (how !== "followup") $("listenText").textContent = "One moment.";
  let text = "", calledByName = false;
  try {
    let heard;
    if (reuse !== null) heard = reuse;
    else {
      uploading = true;
      let r;
      if (how === "maybe") { checking = true; checkBuf = []; checkHeard = false; }
      try { r = await fetch("/api/transcribe", { method: "POST", headers: { "Content-Type": "audio/wav", "X-Trigger": how, ...(DEBUG && { "X-Debug": ECHO_OFF ? "echo-off" : "1" }) }, body: wav, signal: withTimeout(20000) }); }
      finally { uploading = false; checking = false; }
      const d = await r.json(); if (!r.ok) throw failed(d, r.status);
      if (myTurn !== turn) return;
      heard = d.text || "";
    }
    const justHey = how === "maybe" && !HEARD_WAKE.test(heard) && wakeHeard(heard);
    if (how === "maybe" && !wakeHeard(heard) && checkHeard && !secondCheck) {   // still talking: check it all once more
      secondCheck = true;
      question = sent.concat(checkBuf); checkBuf = [];
      heardSpeech = true; lastVoice = checkLastVoice; state = "capturing";
      return;
    }
    if (how === "maybe" && !wakeHeard(heard)) {   // not "Hey Claude" after all: go back quietly
      if (DEBUG) status(`not the wake word: "${heard.slice(0, 40)}"`);
      backToListening("stay");
      cooldownUntil = Date.now() + 1500;   // don't keep re-checking the same conversation
      return;
    }
    if (justHey) { if (DEBUG) status(`counted "${heard}" as the wake word`); }
    if (how === "maybe" && musicOn()) { stopMusic("stopped (Hey Claude)", true); $("heard").textContent = ""; show("listen"); }   // it was her after all
    if (how === "wake" && !HEARD_WAKE.test(heard)) heard = heard.replace(HEY_LIKE, "");   // "Hey Todd, ..." confirmed by the pause check
    text = justHey ? fixNames(heard.trim().replace(JUST_HEY.test(heard.trim()) ? /^.*$/ : HEY_LIKE, "").trim()) : fixNames(heard.replace(/^.*?\b(hey|hi|okay|ok)?[\s,]*(claude|cloud|clod|clawed|claud|clyde|jarvis)\b[\s,.!?]*/i, m => how === "maybe" ? "" : m).replace(WAKE_TEXT, "").trim());
    // Up to 2 s from before the wake is kept, so drop anything said before "Hey Claude", if a question follows it.
    if (how === "wake") text = text.replace(/^.*?\b(?:hey|hi)\b[\s,]+(?:claude|claud|cloud|clod|clawed|clyde)\b[\s,.!?]*(?=\w)/i, "");
    text = dropWakeName(text);
    calledByName = !text && NAME_FIRST.test(heard);   // just "Hey Claude", even as a follow-up: say "Yes?"
  } catch (e) {
    if (myTurn !== turn) return;
    return sayTrouble("hearing problem", e);
  }
  if (!text) {
    if (how === "maybe" && checkHeard) {
      // She already started her question while it was checking: keep listening, no "Yes?".
      question = checkBuf; checkBuf = [];
      mode = "wake"; prompted = true; heardSpeech = true; lastVoice = checkLastVoice;
      qStart = Date.now() - question.length * CHUNK / SR * 1000;
      $("listenText").textContent = "I'm listening."; $("heard").textContent = ""; show("listen");
      state = "capturing";
      return;
    }
    if ((how === "wake" || how === "maybe" || calledByName) && !wasPrompted) { state = "capturing"; mode = "wake"; return askYes(); }
    return backToListening(how !== "followup");
  }
  $("heard").textContent = text;
  // "Stop" is handled right here, so it is instant and nothing can start the song again later.
  if (isStop(text)) return stopSilently();
  holdCalUntil = 0;   // a real question: the calendar she asked for before can go
  if (how === "followup") { show("listen"); $("listenText").textContent = "One moment."; }
  const t1 = performance.now();
  history.push({ role: "user", content: text });
  let answer, reply;
  try {
    const playing = music ? music.title + (music.artist ? " by " + music.artist : "") : "";
    reply = await postJson("/api/ask", { history, playing });
    answer = reply.answer;
    status("");
  } catch (e) {
    history.pop();
    return sayTrouble("answer problem", e);
  }
  const t2 = performance.now();
  const done = /<done\s*\/?>/.test(answer);
  // Claude understood it as "stop": no words at all, or only "I've stopped the music". Nothing is shown or said.
  const words = forScreen(answer), stopTag = /<stop\s*\/?>/.test(answer);
  if (!reply.song && !/<(screen|play)\s/.test(answer) && (!words || (stopTag && /^\W*(?:(?:okay|ok|all right|alright)\W+)?(?:I(?:'ve| have) )?(?:stopped|turned off) (?:the |your )?(?:music|song)\W*$/i.test(words)))) return stopSilently();
  history.push({ role: "assistant", content: forScreen(answer) });
  $("aq").textContent = "You asked: " + text;
  $("aa").textContent = forScreen(answer);
  $("more").textContent = "";
  show("answer"); fitAnswer(); answerShownAt = Date.now();
  window.timing = `recorded ${talkSecs}s · heard ${((t1 - t0) / 1000).toFixed(1)}s · answered ${((t2 - t1) / 1000).toFixed(1)}s`;
  if (DEBUG) status(window.timing);   // timings show only with ?debug=1
  onFirstAudio = (v, own) => {   // for server.log: how long she waited, and for what. gap: answer received to first sound
    const gap = (performance.now() - t2) / 1000;
    if (DEBUG) status(window.timing + ` · voice ${v.toFixed(1)}s`);
    postJson("/api/timing", { pause: Math.max(0, askedAt - stoppedAt) / 1000, heard: (t1 - t0) / 1000, answered: (t2 - t1) / 1000, voice: v, total: (Date.now() - stoppedAt) / 1000, gap, own }).catch(() => {});
  };
  speechInterrupted = false;
  if (words) await say(forVoice(answer));
  onFirstAudio = null;
  lastUse = Date.now();   // only a real answer pauses the taking turns, not a false wake-up or a tap
  if (speechInterrupted) { speechInterrupted = false; history = []; return; }   // she cut it short and is already asking again
  // Music and screen requests ride along at the end of the answer as tags.
  if (reply.song) {
    $("aa").textContent = ""; history = [];
    backToListening(true);
    return playSong(reply.song);
  }
  if (/<stop\s*\/?>/.test(answer) || /stopped the music|turned (off )?the music( off)?/i.test(answer)) { await sleep(1500); stopMusic("stopped (asked to)", true); $("aa").textContent = ""; return backToListening(true); }
  const scr = (answer.match(/<screen\s+name="(\w+)"/) || [])[1];
  if (scr === "calendar") {
    await sleep(1200); $("aa").textContent = ""; history = [];
    holdCalUntil = Date.now() + CAL_HOLD_MS;   // from now, not from when she asked
    return backToListening(true);   // to the calendar, while it is held
  }
  if (scr === "home") { await sleep(1200); $("aa").textContent = ""; return backToListening(true); }
  if (done) {               // she said thanks or goodbye: back to the start shortly
    await sleep(4000);
    $("aa").textContent = "";
    return backToListening(true);
  }
  // Follow-up: listen for a moment without the wake word, but only a couple of times in a row,
  // so the TV can't keep a conversation going.
  if (followupsInRow >= MAX_FOLLOWUPS) {
    $("more").textContent = `To ask something else, say "${WAKE_NAME}".`;
    followupsInRow = 0;
    return backToListening();
  }
  if (!FOLLOW_UP_MS) return backToListening();
  $("more").textContent = "You can ask me something else.";
  raw = new Float32Array(0);
  beginCapture("followup");
}

// Start answers very large, and step down only if they would run off the screen.
function fitAnswer() {
  const el = $("aa"), box = $("answer");
  const room = () => box.clientHeight - el.offsetTop - box.clientHeight * 0.12;
  for (let vh = 11; vh >= 5; vh -= 0.5) {
    el.style.fontSize = vh + "vh";
    if (el.scrollHeight <= room()) break;
  }
}
