// ---------------------------------------------------------------- learned voices
// The wake word model was trained on computer voices. To catch a particular
// person's "Hey Claude", the display can learn how theirs sounds (?enroll=1).
// A match only counts as a soft wake, so the speech-to-text still confirms it.
let VOICES = [], bg = null;
function voiceFeat() {           // the last 1.28 s, as 4 averaged slices of 4 embeddings
  const f = new Float32Array(4 * 96);
  for (let seg = 0; seg < 4; seg++)
    for (let r = 0; r < 4; r++) { const row = emb[seg * 4 + r]; for (let k = 0; k < 96; k++) f[seg * 96 + k] += row[k] / 4; }
  return f;
}
function updateBg(f) {
  if (!bg) { bg = Float32Array.from(f); return; }
  for (let k = 0; k < f.length; k++) bg[k] = 0.995 * bg[k] + 0.005 * f[k];
}
function sim(a, b) {             // cosine similarity after removing the room's usual sound
  let ab = 0, aa = 0, bb = 0;
  for (let k = 0; k < a.length; k++) {
    const x = a[k] - (bg ? bg[k] : 0), y = b[k] - (bg ? bg[k] : 0);
    ab += x * y; aa += x * x; bb += y * y;
  }
  return ab / Math.sqrt((aa || 1e-9) * (bb || 1e-9));
}
function bestVoice(f) {
  let best = null;
  for (const v of VOICES) for (const t of v.templates) {
    const s2 = sim(f, t);
    if (!best || s2 - v.threshold > best.margin) best = { name: v.name, sim: s2, need: v.threshold, margin: s2 - v.threshold };
  }
  return best;
}
// Real tries often land right at the bar set while learning, so it is lowered a little here.
// The speech-to-text still has to hear "Hey Claude" before anything is answered.
const VOICE_EASE = 0.06;
async function loadVoices() {
  try {
    const d = await (await fetch("/api/voices", { signal: withTimeout(10000) })).json();
    VOICES = (d.voices || []).map(v => ({ ...v, threshold: Math.max(0.5, v.threshold - VOICE_EASE), templates: v.templates.map(t => Float32Array.from(t)) }));
  } catch (e) { VOICES = []; }
}

// ---------------------------------------------------------------- learning a voice
const ENROLL = new URLSearchParams(location.search).has("enroll");
const ENROLL_CHUNKS = 32;              // 2.5 seconds per "Hey Claude"
let enrollTake = [], enrollFeats = [];
function finishTake() {
  state = "listening-paused";
  // The phrase ends where the sound drops back down; the 1.28 s before that is the "Hey Claude".
  const loud = Math.max(0.012, noise * 3);
  let last = -1;
  enrollTake.forEach((t, i) => { if (t.level > loud) last = i; });
  if (last < 6) {
    $("enMsg").textContent = "I didn't hear it clearly. Tap Record and try again, a little louder.";
  } else {
    const pick = enrollTake[Math.min(enrollTake.length - 1, last + 1)].feat;
    enrollFeats.push(pick);
    $("enMsg").textContent = `Got it: ${enrollFeats.length} of 8. ` + (enrollFeats.length >= 6 ? "You can save now, or do a couple more." : "Tap Record again.");
  }
  enrollTake = [];
}
function enrollRecord() {
  if (!mic) return;
  enrollTake = []; raw = new Float32Array(0);
  $("enMsg").textContent = 'Say "Hey Claude" now.';
  state = "enrolling";
  if (!draining) drain();
}
async function enrollSave() {
  const name = $("enName").value.trim() || "Voice";
  if (enrollFeats.length < 4) { $("enMsg").textContent = "Record at least 4 first (8 is best)."; return; }
  // Each recording is compared with the others; the bar is set a bit below how alike they are.
  const loo = enrollFeats.map((f, i) => Math.max(...enrollFeats.filter((_, j) => j !== i).map(g => sim(f, g))));
  loo.sort((a, b) => a - b);
  const threshold = Math.min(0.95, Math.max(0.5, loo[Math.floor(loo.length / 2)] * 0.85));
  await postJson("/api/voices", { name, threshold, templates: enrollFeats.map(f => Array.from(f)) });
  $("enMsg").textContent = `Saved ${name}'s voice. To add someone else, change the name and record again.`;
  enrollFeats = [];
  await loadVoices(); showVoiceList();
}
function showVoiceList() {
  $("enList").textContent = VOICES.length ? "Voices learned: " + VOICES.map(v => v.name).join(", ") : "No voices learned yet.";
}
