// ---------------------------------------------------------------- settings
const SR = 16000, CHUNK = 1280, MEL_CONTEXT = 480;   // 80 ms audio chunks
const WAKE_MODELS = ["hey_claude.onnx", "hey_jarvis_v0.1.onnx"];
let THRESHOLD = 0.5;          // can be set as wake_threshold in config.json
// A softer score than THRESHOLD still starts listening, but only counts if the
// speech-to-text then hears "Hey Claude" in the recording. This catches the
// first "Hey Claude" without letting the TV wake the display.
let MAYBE_THRESHOLD = 0.15;
let MUSIC_MAYBE = 0.25;        // while a song plays the softer score must reach this, because she sings along (music_wake_threshold)
let MUSIC_STALL_MS = 10000;     // a song that doesn't move for this long is stopped (music_stall_seconds)
let WAKE_NAME = "Hey Claude";  // shown on screen; follows whichever model loads
const PREROLL_CHUNKS = 26;        // ~2 s kept from before the wake word fires: a learned voice can match a little late
let END_SILENCE_MS = 1000;        // quiet this long ends a finished-sounding question (answer_after_seconds)
let PATIENCE_MS = 3000;           // quiet allowed after an unfinished one, "When is my..." (patience_seconds)
const PEEK_MS = 550;              // at a pause this long, check whether the question sounds finished
const WAIT_FOR_SPEECH_MS = 1800;  // nothing said after the wake word: ask "Yes?"
const AFTER_PROMPT_MS = 7000;
let FOLLOW_UP_MS = 4000;          // after an answer, listen this long without the wake word (followup_seconds, 0 = off)
const MAX_QUESTION_MS = 20000;     // a long question still ends at a pause; this is the outer limit
const MAX_SPOKEN_SENTENCES = 4;    // longer answers stay on screen in full but only this much is read aloud
const MAX_FOLLOWUPS = 2;           // follow-ups in a row before "Hey Claude" or the button is needed again
const ANSWER_STAYS_MS = 45 * 1000;

let NAME = "Mom";
// The speech-to-text spells some family names the common way. Fix them before
// they are shown ("You asked: ...") or sent to Claude.
// Set in config.json as "name_fixes", for example {"Jon": "John"}.
let NAME_FIXES = {}, FAMILY_AND = "your family", STAFF = "the staff";
let SHOW_SENDING = true, WAKE_ON = true;   // config.json: show_sending_indicator, wake_word
const fixNames = t => Object.entries(NAME_FIXES).reduce(
  // Phrases (with a space) match in any letter case, like "q sara sara", and the words
  // may be split by spaces, commas, periods or dashes ("Q. Sara", "Q-Sara").
  (x, [from, to]) => x.replace(new RegExp("\\b" + from.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/ /g, "[\\s,.\\-]+") + "\\b",
    from.includes(" ") ? "gi" : "g"), to), t);
const $ = id => document.getElementById(id);
// With ?debug=1 the corner keeps the last 5 messages, newest at the bottom.
let statusLog = [];
const status = t => {
  if (!DEBUG) { $("status").textContent = t || ""; return; }
  if (t) { statusLog.push(t); statusLog = statusLog.slice(-5); }
  $("status").textContent = statusLog.join("\n");
};
// One line in server.log, in the order things happened. Never what was said.
let logLine = Promise.resolve(), logWaiting = 0;
function logEvent(text) {
  if (logWaiting >= 50) return;       // the server isn't answering: don't pile up
  logWaiting++;
  logLine = logLine.then(() => { const c = new AbortController(); setTimeout(() => c.abort(), 5000);
    return fetch("/api/log", { method: "POST", body: text, signal: c.signal, keepalive: true }); }).catch(() => {}).then(() => { logWaiting--; });
}
const cat = (a, b) => { const c = new Float32Array(a.length + b.length); c.set(a); c.set(b, a.length); return c; };
const sleep = ms => new Promise(r => setTimeout(r, ms));

let ROTATE_MS = { home: 30000, cal: 60000 }, FADE_S = 2.5, PAUSE_AFTER_USE_MS = 30000, CAL_HOLD_MS = 45000;
let awake = null;   // keeps the screen on; see keepAwake() in app.js
const DEBUG = new URLSearchParams(location.search).has("debug");
// Only for comparing on the debug page: localhost:8080/?debug=1&echo=off
const ECHO_OFF = DEBUG && new URLSearchParams(location.search).get("echo") === "off";

// Claude marks room numbers and codes as <digits>1204</digits>:
// the screen shows 1204, the voice says "1, 2, 0, 4".
// Claude also adds <play song="3"/>, <stop/> and <screen name="calendar"/>,
// which are never shown or spoken.
// Digits are spelled out as words ("one, two, zero, four"). The voice service
// sometimes swallowed a repeated digit when it was given "1, 2, 0, 4".
const DIGIT_WORDS = { 0: "zero", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine" };
const TAGS = /<(done|stop)\s*\/?>|<play\s[^>]*>|<screen\s[^>]*>/g;
const forScreen = t => t.replace(TAGS, "").replace(/<\/?digits>/g, "").trim();
// Phone numbers are read in groups: "2, 4, 0... 4, 0, 1... 4, 6, 3, 9".
// Words the voice says wrong, spelled the way they sound. The screen keeps the real spelling.
// Set in config.json as "say_like", for example {"Nguyen": "Win"}.
let SAY_LIKE = {};
// The voice sometimes swallows a repeated digit ("two, two" becomes "two") even with the commas. So the
// repeat is marked here, and speech.js makes it a separate recording.
const OWN_CLIP = "\u2063";
// Codes of four or more digits with a repeat also get capitals ("One, Two, Two, Four"), which the voice says more reliably.
const spellDigits = words => {
  const caps = words.length > 3 && words.some((x, i) => i && x === words[i - 1]);
  return words.map((x, i) => (i ? ", " + (x === words[i - 1] ? OWN_CLIP : "") : "") + (caps ? x[0].toUpperCase() + x.slice(1) : x)).join("");
};
const sayLike = t => Object.entries(SAY_LIKE).reduce(
  (x, [w, sound]) => x.replace(new RegExp("\\b" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\b", "g"), sound), t)
  // Digits already split up, like "1, 2, 0, 4", become words too. Otherwise the voice
  // can read "2 may" as "May second".
  .replace(/\b\d(?:\s*,\s*\d)+\b/g, m => spellDigits(m.split(/\s*,\s*/).map(n => DIGIT_WORDS[n])));
// Times are spelled the way people say them, because the voice pauses at the colon in "7:26":
// "seven twenty-six", "seven oh five", "seven o'clock", "seven PM". 24-hour times become AM or PM.
// The fifties get capitals on purpose ("Seven Fifty Three"): "seven fifty-three" is sometimes spoken as "seven hundred and fifty three".
// A comma or colon adds a pause. This never touches anything inside <digits>.
// The period in "p.m." is kept only when it also ends the sentence.
const TEENS = ["ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"];
const TENS = ["", "", "twenty", "thirty", "forty", "fifty"];
const numberWord = n => n < 10 ? DIGIT_WORDS[n] : n < 20 ? TEENS[n - 10] : TENS[Math.floor(n / 10)] + (n % 10 ? "-" + DIGIT_WORDS[n % 10] : "");
const sayTimes = t => t.replace(/(?<![\w:.\/]|<digits>[^<]*)(\d{1,2}):(\d{2})(?![\d:_]|\.\d|(?![ap]m\b|[ap]\.\s?m\b)[a-z])(?:\s*([ap])(?:m\b|\.\s?m\b(\.)?))?/gi,
  (all, hh, mm, ap, dot, at) => {
    const h = Number(hh), m = Number(mm);
    if (h > 23 || m > 59) return all;
    const half = ap ? ap.toUpperCase() + "M" : h > 12 ? "PM" : h === 0 ? "AM" : "";
    const minutes = m === 0 ? (half ? "" : " o'clock") : m < 10 ? " oh " + DIGIT_WORDS[m] : " " + numberWord(m);
    const ends = dot && /^["'”’)\]]*(\s*$|\s*<(?!\/?digits)|\s+["'“‘(]*[A-Z])/.test(t.slice(at + all.length));
    const said = numberWord(h % 12 || 12) + minutes;
    return (m < 50 ? said : said.replace(/-/g, " ").replace(/\b[a-z]/g, c => c.toUpperCase())) + (half ? " " + half : "") + (ends ? "." : "");
  });
const forVoice = t => sayLike(sayTimes(t)).replace(TAGS, "").replace(/<digits>\s*([0-9 ()-]+?)\s*<\/digits>/g,
  (m, d) => d.split(/[\s()-]+/).filter(Boolean).map(g => spellDigits(g.split("").map(n => DIGIT_WORDS[n] || n))).join("... "))
  .replace(/<\/?digits>/g, "");
