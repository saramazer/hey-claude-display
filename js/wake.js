const HEARD_WAKE = /\b(claude|cloud|clod|clawed|claud|clyde|jarvis)\b/i;
// A lone "Hey" plus one word ("Hey, cloth.") also counts: the soft score already said
// it sounded like the wake word, and a TV rarely says just that.
const JUST_HEY = /^\W*(hey|hi|hay|a)\b[\s,.!?-]*(\w+[.!?]?)?\W*$/i;
// "Hey Todd, when is my..." : "Hey" plus a short word that starts like "Claude", then the question.
const HEY_LIKE = /^\W*(hey|hi|hay)\b[\s,.!?-]*[ckgtd][a-z']{1,6}\b[\s,.!?]*/i;
const wakeHeard = t => HEARD_WAKE.test(t) || JUST_HEY.test((t || "").trim()) || HEY_LIKE.test(t || "");
// The speech-to-text often writes "Claude" as "God" or "Todd". The name is dropped from the start of a
// question however she asked it, and put right in "Thank you, Todd". "God Bless America" is left alone.
const NAME_FIRST = /^\W*(?:(?:hey|hi|hay|okay|ok)\b[\s,.!?-]*)+(?:claude|claud|cloud|clod|clawed|clyde|jarvis|god|todd|tod)\b(?![\x27\u2019]|\s+(?:bless|only|save)\b)[\s,.!?-]*/i;
const NAME_ONLY = /^\W*(?:god|todd|tod)\s*[,.!?]+\s*/i;
const NAME_LAST = /\b(thanks|thank you|goodbye|bye|good ?night|good morning)([\s,]+)(?:god|todd|tod)\b(?=\W*$)/i;
const dropWakeName = t => t.replace(NAME_FIRST.test(t) ? NAME_FIRST : NAME_ONLY, "").replace(NAME_LAST, "$1$2Claude").trim();
const WAKE_TEXT = /^\W*((hey|hi|a|okay|ok)[\s,]+)?(jarvis|jervis|travis|service|claude|cloud|clod)\b[\s,.!?]*/i;
// ---------------------------------------------------------------- wake word
let melSess, embSess, wakeSess;
async function loadWake() {
  const o = { executionProviders: ["wasm"] };
  melSess = await ort.InferenceSession.create("/models/melspectrogram.onnx", o);
  embSess = await ort.InferenceSession.create("/models/embedding_model.onnx", o);
  for (const n of WAKE_MODELS) {
    try {
      wakeSess = await ort.InferenceSession.create("/models/" + n, o);
      WAKE_NAME = n.startsWith("hey_claude") ? "Hey Claude" : "Hey Jarvis";
      document.querySelectorAll(".wakename").forEach(x => x.textContent = WAKE_NAME);
      return;
    } catch (e) {}
  }
  throw new Error("wake word model missing (run get-models.sh)");
}
let tail = new Float32Array(MEL_CONTEXT), mel = [], emb = [];
function resetWake() {
  mel = []; for (let i = 0; i < 76; i++) mel.push(new Float32Array(32).fill(1));
  emb = []; for (let i = 0; i < 16; i++) emb.push(new Float32Array(96));
}
async function wakeScore(chunk) {
  const input = cat(tail, chunk);
  tail = chunk.slice(chunk.length - MEL_CONTEXT);
  const scaled = input.map(v => v * 32767);
  const m = (await melSess.run({ [melSess.inputNames[0]]:
    new ort.Tensor("float32", scaled, [1, scaled.length]) }))[melSess.outputNames[0]];
  for (let f = 0; f < m.data.length / 32; f++) {
    const row = new Float32Array(32);
    for (let k = 0; k < 32; k++) row[k] = m.data[f * 32 + k] / 10 + 2;
    mel.push(row);
  }
  if (mel.length > 228) mel = mel.slice(mel.length - 228);
  const win = new Float32Array(76 * 32), s = mel.length - 76;
  for (let f = 0; f < 76; f++) win.set(mel[s + f], f * 32);
  const e = (await embSess.run({ [embSess.inputNames[0]]:
    new ort.Tensor("float32", win, [1, 76, 32, 1]) }))[embSess.outputNames[0]];
  emb.push(Float32Array.from(e.data)); if (emb.length > 16) emb.shift();
  const feats = new Float32Array(16 * 96); emb.forEach((x, i) => feats.set(x, i * 96));
  return (await wakeSess.run({ [wakeSess.inputNames[0]]:
    new ort.Tensor("float32", feats, [1, 16, 96]) }))[wakeSess.outputNames[0]].data[0];
}

// While a soft wake is being checked, the microphone keeps recording, so she can
// go straight on with her question and nothing she says is lost.
let checking = false, checkBuf = [], checkHeard = false, checkLastVoice = 0, promptRecording = false;
