// Ends like these mean she is still in the middle of a thought.
const UNFINISHED = /\b(the|a|an|my|your|his|her|our|their|this|that|these|those|to|of|for|with|and|or|but|so|because|if|is|are|was|were|am|be|been|at|in|on|about|from|into|by|when|what|where|who|whose|why|how|which|did|do|does|can|could|will|would|should|has|have|had|um|uh|umm|er|like|going|gonna|want|wanna|need|i|we|you|it's|i'm|there's|is it|then|than|some|any|next)\W*$/i;
function soundsUnfinished(t) {
  t = (t || "").replace(WAKE_TEXT, "").trim();
  if (!t) return false;
  if (/(\.\.\.|…|-|,)\s*$/.test(t)) return true;
  return UNFINISHED.test(t.replace(/[.?!]+\s*$/, ""));
}
// Pause check state, for the question being recorded now.
let peekFor = 0, peekBusy = false, peekVerdict = "", peekText = null;
let secondCheck = false;   // a soft wake gets one more check if she was still talking during the first
// ---------------------------------------------------------------- microphone
// state: listening (for the wake word) | capturing (a question) | busy (thinking or speaking)
let state = "off", raw = new Float32Array(0), draining = false, warm = 0, cooldownUntil = 0;
let preroll = [], question = [], qStart = 0, lastVoice = 0, heardSpeech = false;
let mode = "wake", prompted = false, noise = 0.005, recent = [], burstPeak = 0;
let voiceTail = 0, voicePeak = null, lastScore = 0;
// The microphone is restarted in place if it ever stops, without reloading
// the page (a reload would need someone to tap "Tap to start" again).
let mic = null, lastAudio = 0, restarting = false;
async function startMic() {
  // Chrome's noise suppression and automatic volume clip the start of speech
  // after a quiet stretch, which can swallow the first "Hey Claude". The wake word
  // model and the speech-to-text both do better with the plain sound. Echo
  // cancellation stays on so the display's own voice and music don't wake it.
  const stream = await navigator.mediaDevices.getUserMedia({ audio: {
    channelCount: 1, echoCancellation: !ECHO_OFF, noiseSuppression: false, autoGainControl: false } });
  const ctx = new AudioContext({ sampleRate: SR });
  if (ctx.state === "suspended") { try { await ctx.resume(); } catch (e) {} }
  const src = ctx.createMediaStreamSource(stream);
  const node = ctx.createScriptProcessor(4096, 1, 1);
  node.onaudioprocess = e => {
    lastAudio = Date.now();
    if ((state === "busy" && !speaking && !checking) || state === "off" || state === "listening-paused") return;
    raw = cat(raw, e.inputBuffer.getChannelData(0));
    if (!draining) drain();
  };
  src.connect(node); node.connect(ctx.destination);
  stream.getAudioTracks()[0].onended = () => restartMic("microphone stopped");
  mic = { stream, ctx, node };
  if (DEBUG) status("echo cancellation " + (stream.getAudioTracks()[0].getSettings().echoCancellation ? "on" : "OFF"));
  lastAudio = Date.now();
  warm = 25;
}
function stopMic() {
  if (!mic) return;
  try { mic.node.disconnect(); } catch (e) {}
  try { mic.stream.getTracks().forEach(t => { t.onended = null; t.stop(); }); } catch (e) {}
  try { mic.ctx.close(); } catch (e) {}
  mic = null;
}
async function restartMic(why) {
  if (restarting || state === "off") return;
  restarting = true;
  status(why + ", reconnecting");
  stopMic();
  raw = new Float32Array(0); question = []; resetWake();
  while (true) {
    try { await startMic(); break; }
    catch (e) { status("microphone unavailable, retrying"); await sleep(5000); }
  }
  restarting = false;
  status("");
  if (state === "capturing") backToListening(true);
}

const rms = c => { let s = 0; for (const v of c) s += v * v; return Math.sqrt(s / c.length); };

// How strong a soft wake must be. Higher during a song, because she sings along. A learned voice doesn't need it.
const maybeBar = () => musicOn() ? Math.max(MAYBE_THRESHOLD, Math.min(MUSIC_MAYBE, THRESHOLD)) : MAYBE_THRESHOLD;

async function drain() {
  draining = true;
  try {
    while (raw.length >= CHUNK && (state === "listening" || state === "capturing" || state === "enrolling" || (state === "busy" && (speaking || checking)))) {
      const chunk = raw.slice(0, CHUNK); raw = raw.slice(CHUNK);
      const level = rms(chunk);
      if (state === "busy" && checking) {
        checkBuf.push(chunk);
        if (level > Math.max(0.012, noise * 2.5)) { checkHeard = true; checkLastVoice = Date.now(); }
        continue;
      }
      if (state === "busy") {
        if (promptRecording) question.push(chunk);   // she may start talking over "Yes?"
        // While the display is talking, only a strong "Hey Claude" counts, so its own voice can't.
        preroll.push(chunk); if (preroll.length > PREROLL_CHUNKS) preroll.shift();
        if (!WAKE_ON) continue;
        const sc = await wakeScore(chunk);
        if (sc >= Math.max(THRESHOLD, 0.5) && Date.now() > speakStartedAt + 700) { interruptSpeech(); preroll = preroll.slice(-13); beginCapture("wake"); }   // 1 s here: before that it was the display talking
        continue;
      }
      if (state === "enrolling") {
        await wakeScore(chunk);
        const f = voiceFeat();
        if (level < 0.01) updateBg(f);
        enrollTake.push({ level, feat: f });
        if (enrollTake.length >= ENROLL_CHUNKS) finishTake();
        continue;
      }
      if (state === "listening") {
        recent.push(level); if (recent.length > 40) recent.shift();
        noise = [...recent].sort((a, b) => a - b)[Math.floor(recent.length * 0.2)] || noise;
        preroll.push(chunk); if (preroll.length > PREROLL_CHUNKS) preroll.shift();
        if (!WAKE_ON) continue;      // button only: the wake word is turned off
        const score = await wakeScore(chunk);
        lastScore = score;
        const feat = voiceFeat();
        if (level < Math.max(0.01, noise * 2)) updateBg(feat);   // learn the room's usual sound from quiet moments
        if (warm > 0) { warm--; continue; }
        // A learned voice was recorded as the 1.28 s ending just after "Hey Claude", so it is
        // compared while someone talks and for a moment after they stop, when the two line up best.
        const loudNow = level > Math.max(0.008, noise * 2);
        if (loudNow) voiceTail = 5;
        if (VOICES.length && (loudNow || voiceTail > 0) && Date.now() > cooldownUntil) {
          if (!loudNow) voiceTail--;
          const v = bestVoice(feat);
          if (v && (!voicePeak || v.sim > voicePeak.sim)) voicePeak = v;
          if (v && v.margin >= 0 && score < THRESHOLD) {
            if (DEBUG) status(`voice ${v.name} ${v.sim.toFixed(2)} (needs ${v.need.toFixed(2)}): matched`);
            voicePeak = null; voiceTail = 0; beginCapture("maybe"); continue;
          }
          if (voiceTail === 0 && voicePeak) {
            if (DEBUG && voicePeak.sim > voicePeak.need - 0.2) status(`voice ${voicePeak.name} best ${voicePeak.sim.toFixed(2)} (needs ${voicePeak.need.toFixed(2)})`);
            voicePeak = null;
          }
        }
        // With ?debug=1 the corner shows how strongly each "Hey Claude" scored,
        // to help pick the wake word sensitivity on the setup page.
        if (score > 0.1) burstPeak = Math.max(burstPeak, score);
        else if (burstPeak > 0) {
          if (DEBUG) status(`wake word score ${burstPeak.toFixed(2)} (wakes at ${THRESHOLD})`);
          burstPeak = 0;
        }
        if (score >= THRESHOLD && Date.now() > cooldownUntil) beginCapture("wake");
        else if (score >= maybeBar() && Date.now() > cooldownUntil) beginCapture("maybe");
      } else {
        question.push(chunk);
        const now = Date.now(), since = now - qStart;
        if (since > 400 && level > Math.max(0.012, noise * 2.5)) {
          if (!heardSpeech && mode === "followup") { $("listenText").textContent = "I'm listening."; $("heard").textContent = ""; show("listen"); }
          lastVoice = now; heardSpeech = true;
        }
        const quiet = now - lastVoice;
        if (heardSpeech && quiet > PEEK_MS && peekFor !== lastVoice && !peekBusy) startPeek();
        // Finished-sounding: answer after the short wait. Unfinished, or the check isn't back yet: wait longer.
        const verdictHere = peekFor === lastVoice ? peekVerdict : "";
        const need = verdictHere === "unfinished" ? PATIENCE_MS
                   : verdictHere === "finished" || verdictHere === "unknown" ? END_SILENCE_MS
                   : PATIENCE_MS;   // still checking
        if (heardSpeech && quiet > need) finishQuestion();
        else if (!heardSpeech && mode === "wake" && !prompted && since > WAIT_FOR_SPEECH_MS) askYes();
        else if (!heardSpeech && mode === "maybe" && since > WAIT_FOR_SPEECH_MS) finishQuestion();  // check the recording for "Hey Claude"
        else if (!heardSpeech && mode === "followup" && since > FOLLOW_UP_MS) backToListening();
        else if (!heardSpeech && mode === "button" && since > 7000) backToListening(true);
        else if (!heardSpeech && prompted && since > AFTER_PROMPT_MS) backToListening(true);
        else if (since > MAX_QUESTION_MS) finishQuestion();
      }
    }
  } catch (e) { status("listening problem: " + e.message); }
  draining = false;
}

// Sends the question so far for a quick transcript, to see if she is mid-sentence.
async function startPeek() {
  const forVoice = lastVoice, chunks = question.slice();
  peekFor = forVoice; peekBusy = true; peekVerdict = ""; peekText = null;
  try {
    const wasMaybe = mode === "maybe";
    const r = await fetch("/api/transcribe", { method: "POST", headers: { "Content-Type": "audio/wav", "X-Trigger": wasMaybe ? "maybe" : "peek", ...(DEBUG && { "X-Debug": ECHO_OFF ? "echo-off" : "1" }) }, body: toWav(chunks), signal: withTimeout(4000) });
    const d = await r.json();
    if (wasMaybe && r.ok && state === "capturing" && mode === "maybe" && peekFor === forVoice) {
      // For a soft wake, this check also settles whether it was "Hey Claude" at all.
      if (!wakeHeard(d.text || "") && !secondCheck && lastVoice !== forVoice) {
        secondCheck = true;   // she kept talking: keep the recording and check it all at the next pause
        if (DEBUG) status("still talking, checking once more");
        return;
      }
      if (!wakeHeard(d.text || "")) {
        if (DEBUG) status(`not the wake word: "${(d.text || "").slice(0, 40)}"`);
        question = []; backToListening("stay"); cooldownUntil = Date.now() + 1500; return;
      }
      mode = "wake";   // confirmed: carry on as a normal question
      if (musicOn()) stopMusic("stopped (Hey Claude)", true);
      $("listenText").textContent = "I'm listening."; $("heard").textContent = ""; show("listen");
    }
    if (peekFor === forVoice) {
      if (r.ok) peekText = d.text || "";
      peekVerdict = !r.ok ? "unknown" : soundsUnfinished(d.text) ? "unfinished" : "finished";
      if (DEBUG) status(`pause check: "${(d.text || "").slice(-30)}" ${peekVerdict}`);
    }
  } catch (e) { if (peekFor === forVoice) peekVerdict = "unknown"; }
  finally { peekBusy = false; }
}

function beginCapture(how) {
  secondCheck = false;
  peekFor = 0; peekVerdict = ""; peekText = null;
  if (DEBUG && (how === "wake" || how === "maybe")) {
    const vb = voicePeak ? ` · voice ${voicePeak.name} ${voicePeak.sim.toFixed(2)} so far` : "";
    status(`${how === "wake" ? "woke" : "maybe woke"}, score ${Math.max(burstPeak, lastScore).toFixed(2)}${vb}`);
  }
  voicePeak = null; voiceTail = 0;
  burstPeak = 0;
  // The calendar she asked for stays held here. Only a real question ends it (ask.js), so talking in the
  // room, which often sounds a little like the wake word, can't take it away.
  mode = how; prompted = false;
  // Any new question ends the song (the family's choice), so it never starts again by itself.
  // A soft wake leaves it alone, at full volume: it is often just singing. It ends once the check hears "Hey Claude".
  if (how !== "maybe" && musicOn()) stopMusic("stopped (Hey Claude)", true);
  question = (how === "wake" || how === "maybe") ? preroll.slice() : [];
  preroll = [];
  qStart = Date.now(); lastVoice = qStart; heardSpeech = false;
  // A soft wake stays quiet until the speech-to-text confirms it was "Hey Claude",
  // so ordinary talking or the TV doesn't keep flashing "I'm listening".
  if (how !== "followup" && how !== "maybe") { $("listenText").textContent = "I'm listening."; $("heard").textContent = ""; show("listen"); }
  state = "capturing";
}
