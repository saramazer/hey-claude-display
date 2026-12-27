// ---------------------------------------------------------------- speaking
let yesAudio = null, onFirstAudio = null;   // onFirstAudio: called once, when the first words of an answer are heard
// Speak one sentence at a time. The first sentence is short, so its audio is
// ready almost at once; the rest are prepared while it plays.
function sentences(text) {
  const safe = text.replace(/\b(Dr|Mr|Mrs|Ms|St)\./g, "$1\u2024");   // keep "Dr. Smith" together
  let parts = safe.match(/[^.!?]+[.!?]+["')\]]*\s*|[^.!?]+$/g) || [safe];
  const out = [];
  for (const p of parts.map(x => x.replace(/\u2024/g, ".").trim()).filter(Boolean)) {
    if (out.length && out[out.length - 1].length < 25) out[out.length - 1] += " " + p;   // don't send tiny scraps
    else out.push(p);
  }
  return out;
}
// The recordings to make for an answer. A repeated digit gets its own recording, and check asks the
// server to listen to it first. The server finds times and other spelled-out numbers by itself.
function voiceParts(text, max) {
  return sentences(text).slice(0, max).flatMap(p => {
    const bits = p.split(OWN_CLIP).map(x => x.trim()).filter(Boolean);
    return bits.map(b => ({ text: b, check: bits.length > 1 }));
  });
}
async function clip(textPart, check) {
  const r = await fetch("/api/speak", { method: "POST", headers: { "Content-Type": "application/json" },
                                         body: JSON.stringify({ text: textPart, check }), signal: withTimeout(20000) });
  if (!r.ok) throw new Error("voice " + r.status);
  return URL.createObjectURL(await r.blob());
}
// While speaking, a tap, the button or a strong "Hey Claude" stops the voice.
let speaking = false, speechInterrupted = false, speakStartedAt = 0, nowPlaying = null;
function interruptSpeech() {
  speechInterrupted = true;
  try { if (nowPlaying) { nowPlaying.audio.pause(); nowPlaying.done(); } } catch (e) {}
  try { speechSynthesis.cancel(); } catch (e) {}
}
function playUrl(url, onStart) {
  return new Promise((res, rej) => {
    const a = new Audio(url);
    nowPlaying = { audio: a, done: res };
    a.onplaying = () => onStart && onStart();
    a.onended = res; a.onerror = rej; a.play().catch(rej);
  }).finally(() => { nowPlaying = null; });
}
function builtInVoice(text) {
  return new Promise(res => {
    const u = new SpeechSynthesisUtterance(text); u.rate = 0.9; u.onend = res; u.onerror = res;
    speechSynthesis.speak(u); setTimeout(res, 15000);
  });
}
async function say(text, isPrompt) {
  state = "busy"; speaking = true; speechInterrupted = false; speakStartedAt = Date.now();
  raw = new Float32Array(0); resetWake();
  try { return await sayParts(text, isPrompt); }
  finally { speaking = false; }
}
async function sayParts(text, isPrompt) {
  if (isPrompt && text.startsWith("Yes") && yesAudio) {
    try { await playUrl(yesAudio); } catch (e) { await builtInVoice(text); }
    await sleep(300); return;
  }
  const parts = voiceParts(text, isPrompt ? 99 : MAX_SPOKEN_SENTENCES);
  const tv = performance.now();
  // Ask for every sentence's audio now; play them in order as each is ready.
  const pending = parts.map(p => clip(p.text, p.check).catch(() => null));
  for (let i = 0; i < parts.length; i++) {
    if (speechInterrupted) return;
    const url = await pending[i];
    if (speechInterrupted) return;
    const onStart = i === 0 && !isPrompt && onFirstAudio
      ? () => { const f = onFirstAudio; onFirstAudio = null; if (f) f((performance.now() - tv) / 1000); } : null;
    try { if (!url) throw new Error("no audio"); await playUrl(url, onStart); }
    catch (e) { if (!speechInterrupted) await builtInVoice(parts[i].text); }
    if (url) URL.revokeObjectURL(url);
  }
  if (!speechInterrupted) await sleep(300);   // let the room go quiet before listening again
}
