"""The answering side of the display: hearing, answering and speaking.

- transcribe(): sends the few seconds of a question to Deepgram.
- ask(): sends the question to Claude with the family's answer sheet.
- speak(): turns Claude's answer into a natural voice with Deepgram.

Keys live in secrets.json on the tablet, set through the /setup page.
Uses only the Python standard library.
"""
import array
import io
import json
import os
import re
import secrets as _random
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor

import weather
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
SECRETS_PATH = HERE / "secrets.json"
ANSWERS_PATH = HERE / "answers.json"
NOTES_PATH = HERE / "family-notes.jsonl"

ASSISTANT_DEFAULTS = {
    # Who the display is for. Change these in config.json; nothing personal lives in the code.
    "name": "Mom",
    "about": "She is in her 80s and has memory loss. She lives in an assisted living community. "
             "Her family wrote the answers below.",
    "family": ["Alex", "Sam"],          # who gets notified and who she can ask
    "staff": "the staff",               # who handles day-to-day care where she lives
    "keyterms": [],                     # names the speech-to-text should spell right
    "name_fixes": {},                   # e.g. {"Jon": "John"}: fix spellings in what she said
    "say_like": {},                     # e.g. {"Nguyen": "Win"}: how the voice should say a word
    "claude_model": "claude-sonnet-5-5",
    "deepgram_stt_model": "nova-3",
    "deepgram_voice": "aura-2-thalia-en",
}


# ------------------------------------------------------------------ secrets

def load_secrets():
    if SECRETS_PATH.exists():
        try:
            return json.loads(SECRETS_PATH.read_text(encoding="utf-8"))
        except ValueError:
            return {}
    return {}


def save_secrets(updates):
    current = load_secrets()
    for k, v in updates.items():
        v = (v or "").strip()
        if v:                      # blank fields keep the saved value
            current[k] = v
    SECRETS_PATH.write_text(json.dumps(current, indent=2), encoding="utf-8")
    try:
        os.chmod(SECRETS_PATH, 0o600)
    except OSError:
        pass
    return current


def secrets_status():
    s = load_secrets()
    def mask(v):
        return ("saved, ends in " + v[-4:]) if v else "not set"
    return {"deepgram": mask(s.get("deepgram_key", "")),
            "anthropic": mask(s.get("anthropic_key", "")),
            "calendar": "saved" if s.get("ics_url") else "not set",
            "ntfy_topic": s.get("ntfy_topic", "")}


def suggested_topic():
    """A long random channel name, so nobody can guess it."""
    return "memory-display-" + _random.token_urlsafe(12).replace("_", "x").replace("-", "y").lower()


# ------------------------------------------------------------------ helpers

def _post(url, headers, body, timeout=30):
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(), resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"{url.split('/')[2]} said {e.code}: {detail}")


def _key(name):
    k = load_secrets().get(name, "")
    if not k:
        raise RuntimeError(f"No {name.replace('_', ' ')} saved yet. Open /setup.")
    return k


# ------------------------------------------------------------------ hearing

PROFILE = dict(ASSISTANT_DEFAULTS)


def configure(cfg):
    """Called once at start-up with the merged config.json settings."""
    PROFILE.update({k: cfg[k] for k in ASSISTANT_DEFAULTS if k in cfg})


def family_or():
    return " or ".join(PROFILE["family"]) or "the family"


def family_and():
    return " and ".join(PROFILE["family"]) or "the family"


def keyterms():
    """Names from config.json plus the song titles on the Music tab (Deepgram Nova-3 key terms)."""
    terms = ["Hey Claude", PROFILE["name"], *PROFILE["family"], *PROFILE.get("keyterms", [])] \
        + [m[0].split(" (")[0] for m in music_list()]
    return [t for t in dict.fromkeys(terms) if t][:80]

def transcribe(wav_bytes, cfg):
    model = cfg.get("deepgram_stt_model", ASSISTANT_DEFAULTS["deepgram_stt_model"])
    url = (f"https://api.deepgram.com/v1/listen?model={model}"
           "&smart_format=true&language=en-US")
    # Key terms help the speech-to-text spell family names and song titles right.
    for term in keyterms():
        url += "&keyterm=" + urllib.parse.quote(term)
    body, _ = _post(url, {"Authorization": "Token " + _key("deepgram_key"),
                          "Content-Type": "audio/wav"}, wav_bytes)
    data = json.loads(body)
    try:
        text = data["results"]["channels"][0]["alternatives"][0]["transcript"].strip()
    except (KeyError, IndexError):
        return ""
    return join_codes(text, sheet_codes())


def sheet_codes():
    """The four-digit codes in the family's answers, like a room number."""
    try:
        _, rows = _load_answers(date.today())
        return set(re.findall(r"<digits>(\d{4})</digits>", tag_codes("\n".join(f"{q}\n{a}" for _, q, a in rows))))
    except Exception as e:
        print("Could not read the codes from the sheet:", e)
        return set()


def join_codes(text, codes):
    """Deepgram sometimes splits a code, like "3 456" or "34 56". Puts the known ones back together.
    "Thirty four fifty six" can even come back as "30 4 56", "30 04/56" or "30 450 '6"."""
    for n in codes:
        p, q, r, s = n
        forms = [r"(?:, |[ ,-])?['\u2019]?".join(n), f"{p}0[ ,]+0?{q}[ ,/]+['\u2019]?{r}{s}",
                 f"{p}0[ ,]+{q}{r}0[ ,]+['\u2019]?{s}"]
        text = re.sub(r"(?<![\d$])(?<!\d[-,.:/])(?:" + "|".join(forms) + r")(?!\d|[-,.:/]\d)", n, text)
        ones = "zero one two three four five six seven eight nine".split()
        tens = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
        one = [ones[int(x)] for x in n]
        first, last = ([tens[int(x)]] + ([ones[int(y)]] if y != "0" else []) if x > "1" else None for x, y in (n[:2], n[2:]))
        said = [one] + ([one[:2] + last] if last else []) + ([first + last] if first and last else [])
        text = re.sub(r"\b(?:" + "|".join(r"[\s,-]+".join(x) for x in said) + r")\b", n, text, flags=re.I)
    return text


# ------------------------------------------------------------------ speaking

def speak(text, cfg):
    """What the person hears: one recording, played as soon as it is ready. Its numbers are not checked
    first, because the check made people wait 3 to 12 seconds."""
    voice = cfg.get("deepgram_voice", ASSISTANT_DEFAULTS["deepgram_voice"])
    url = f"https://api.deepgram.com/v1/speak?model={voice}&encoding=mp3"
    body, ctype = _post(url, {"Authorization": "Token " + _key("deepgram_key"),
                              "Content-Type": "application/json"},
                        json.dumps({"text": text}).encode("utf-8"))
    return body, (ctype or "audio/mpeg")


# ONLY FOR TESTS, never for a live answer. The voice varies from one recording to the next: about 1 in 10
# dropped the last digit of a room number, and some said "seven hundred" for 7:53. speak_checked transcribes
# a recording with a time, code or phone number, and makes it again if the numbers are wrong or a time has a pause in it.
NUMBER_WORDS = set("zero oh one two three four five six seven eight nine ten eleven twelve thirteen "
                   "fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty "
                   "hundred thousand".split())
SOUNDS_LIKE = {"two": {"two", "to", "too"}, "four": {"four", "for"}, "eight": {"eight", "ate"},
               "one": {"one", "won"}, "zero": {"zero", "oh", "o"}, "oh": {"zero", "oh", "o"}}
AFTER_TIME = {"am", "pm", "a", "p", "oclock"}
VOICE_RATE = 24000
MAX_PAUSE = 0.13     # seconds of silence allowed inside a time (0.15 is noticeable)
_checked = {}        # recordings that passed, so a room number is ready at once next time


def number_runs(text):
    """The spelled-out numbers in a text: [(words, is_time, number_before, number_after)]."""
    tokens = re.findall(r"[a-z]+|\d+|[,.;:!?]+", re.sub(r"['\u2019]", "", text.lower()).replace("-", " "))
    runs, i = [], 0
    while i < len(tokens):
        if tokens[i] not in NUMBER_WORDS or tokens[i] == "oh":
            i += 1
            continue
        words, start, commas = [], i, False
        while i < len(tokens) and (tokens[i] in NUMBER_WORDS or not tokens[i][0].isalnum()):
            if tokens[i] in NUMBER_WORDS:
                words.append(tokens[i])
            elif i + 1 < len(tokens) and tokens[i + 1] in NUMBER_WORDS:
                commas = True
            i += 1
        near = [t for t in tokens[:start] if t[0].isalnum()][-1:] + [""]
        after = tokens[i] if i < len(tokens) else ""
        is_time = not commas and (len(words) > 1 or after in ("am", "pm", "oclock"))
        runs.append((words, is_time, near[0].isdigit(), after.isdigit()))
    return runs


def needs_check(text):
    return any(len(words) > 1 or is_time for words, is_time, _, _ in number_runs(text))


def check_recording(text, pcm, heard):
    """heard: the words Deepgram heard, with times. Returns (numbers are right, longest pause in a time)."""
    words = [re.sub(r"\W", "", w["word"].lower()) for w in heard]
    level = [sum(map(abs, pcm[k:k + VOICE_RATE // 100])) for k in range(0, len(pcm), VOICE_RATE // 100)]
    quiet, pause, at = max(level or [0]) * 0.04, 0, 0
    for run, is_time, digit_before, digit_after in number_runs(text):
        n = len(run)
        for i in range(at, len(words) - n + 1):
            if (all(words[i + k] in SOUNDS_LIKE.get(w, {w}) for k, w in enumerate(run))
                    and (digit_before or i == 0 or words[i - 1] not in NUMBER_WORDS)
                    and (digit_after or i + n == len(words) or words[i + n] not in NUMBER_WORDS)):
                break
        else:
            return False, 0
        at = i + n
        if is_time:
            last = at
            while last < len(words) and words[last] in AFTER_TIME | {"m"}:
                last += 1
            end = heard[last - 1]["end"]       # through "AM" or "PM"
            count = 0
            for v in level[int(heard[i]["start"] * 100) + 5:int(end * 100)]:
                count = count + 1 if v < quiet else 0
                pause = max(pause, count / 100)
    return True, pause


def _checked_take(text, cfg):
    """One recording: (wav, numbers are right or None if it couldn't be checked, pause)."""
    voice = cfg.get("deepgram_voice", ASSISTANT_DEFAULTS["deepgram_voice"])
    key = {"Authorization": "Token " + _key("deepgram_key")}
    body, _ = _post(f"https://api.deepgram.com/v1/speak?model={voice}&encoding=linear16"
                    f"&sample_rate={VOICE_RATE}&container=none", {**key, "Content-Type": "application/json"},
                    json.dumps({"text": text}).encode("utf-8"), timeout=10)
    pcm = array.array("h", body[:len(body) // 2 * 2])
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(VOICE_RATE)
        w.writeframes(pcm.tobytes())
    wav = out.getvalue()
    try:
        body, _ = _post("https://api.deepgram.com/v1/listen?model=nova-3&language=en-US"
                        "&smart_format=false&numerals=false", {**key, "Content-Type": "audio/wav"}, wav, timeout=6)
        heard = json.loads(body)["results"]["channels"][0]["alternatives"][0]["words"]
        return (wav, *check_recording(text, pcm, heard))
    except Exception as e:
        print("Could not check a recording:", e)
        return wav, None, 0


def speak_checked(text, cfg):
    if text in _checked:
        return _checked[text], "audio/wav"
    good, unchecked, error, started = [], None, None, time.time()
    with ThreadPoolExecutor(2) as pool:
        for _ in range(3):      # two recordings at a time, up to six
            for job in [pool.submit(_checked_take, text, cfg) for _ in range(2)]:
                try:
                    wav, right, pause = job.result()
                except Exception as e:
                    error = e
                    continue
                if right:
                    good.append((pause, wav))
                elif right is None:
                    unchecked = wav
            if (good and min(good)[0] <= MAX_PAUSE) or unchecked or time.time() - started > 8:
                break
    if good:
        pause, wav = min(good)
        if pause <= MAX_PAUSE:
            if len(_checked) >= 60:
                _checked.pop(next(iter(_checked)), None)
            _checked[text] = wav
        return wav, "audio/wav"
    if unchecked:               # the checking service is down: better to answer than stay silent
        return unchecked, "audio/wav"
    # The page then uses the tablet's own voice, which reads the same words.
    raise error or RuntimeError("the numbers were spoken wrong every time")


def speak_stream(text, cfg):
    """Opens the voice request and returns the response, so audio can be
    passed to the display as it arrives instead of after it is all made."""
    voice = cfg.get("deepgram_voice", ASSISTANT_DEFAULTS["deepgram_voice"])
    url = f"https://api.deepgram.com/v1/speak?model={voice}&encoding=mp3"
    req = urllib.request.Request(
        url, data=json.dumps({"text": text}).encode("utf-8"), method="POST",
        headers={"Authorization": "Token " + _key("deepgram_key"),
                 "Content-Type": "application/json"})
    try:
        return urllib.request.urlopen(req, timeout=30)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Deepgram voice said {e.code}: {e.read().decode('utf-8', 'replace')[:300]}")


# ------------------------------------------------------------------ answering

SHEET = None   # set by server.py to the live Google Sheet reader


def _load_answers(today):
    data = SHEET.data if SHEET is not None and SHEET.data else None
    if data is None:
        data = json.loads(ANSWERS_PATH.read_text(encoding="utf-8"))
    rows = []
    for topic, q, a, until in data["answers"]:
        if until and today > date.fromisoformat(until):
            continue               # temporary answer has expired
        if "(after the date above)" in q:
            main = [r for r in data["answers"] if r[1] == q.split(" (")[0] and r[3]]
            if main and today <= date.fromisoformat(main[0][3]):
                continue
            q = q.split(" (")[0]
        rows.append((topic, q, a))
    return data, rows


def music_list():
    """The family's songs from the Music tab: [(song, artist, names, link), ...]."""
    data = SHEET.data if SHEET is not None and SHEET.data else None
    return [tuple(r) for r in (data or {}).get("music", [])]


FULL_DATE = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December) (\d{1,2})(?:st|nd|rd|th)?, (\d{4})\b")


def drop_past(text, today):
    """Takes out sentences about a date that has passed, like an appointment nobody removed from the
    Schedule tab. "Last done March 3, 2026" and birthdays stay."""
    keep = []
    for sentence in re.split(r"(?<=\.)\s+(?=[A-Z])", text or ""):
        try:
            dates = [datetime.strptime(" ".join(d), "%B %d %Y").date() for d in FULL_DATE.findall(sentence)]
        except ValueError:
            dates = []
        if not dates or max(dates) >= today or re.search(r"\b(last|since|born|birthday|was|were)\b", sentence, re.I):
            keep.append(sentence)
    return " ".join(keep)


def upcoming_schedule(rows, today):
    """The Schedule tab without appointments that are over."""
    out = []
    for event, when, who, note in rows:
        still = drop_past(when, today)
        if still or not when:
            out.append((event, still, who, drop_past(note, today)))
    return out


def weekday_table(today, days):
    """Every date up to days ahead, listed by weekday, so Claude looks a weekday up and never works it out."""
    rows = {}
    for i in range(days + 1):
        d = today + timedelta(days=i)
        rows.setdefault(d.strftime("%A"), {}).setdefault(d.strftime("%B"), []).append(str(d.day))
    return "\n".join(f"- {day}: " + "; ".join(m + " " + ", ".join(n) for m, n in months.items()) for day, months in rows.items())


def system_prompt(cfg, now, calendar=None, past=()):
    name = cfg.get("name", ASSISTANT_DEFAULTS["name"])
    data, rows = _load_answers(now.date())
    qa = "\n".join(f"- [{t}] Q: {q}\n  A: {a}" for t, q, a in rows)
    sched = "\n".join(f"- {e}: {when}" + (f" ({who})" if who else "") + (f". {note}" if note else "")
                      for e, when, who, note in upcoming_schedule(data["schedule"], now.date()))
    meds = "\n".join(f"- \"{q}\" when the time is {t}: {a}" for q, t, a in data["medicine"])
    rules = "\n".join(f"- {r} (Why: {w})" for r, w in data["rules"])
    songs = "\n".join(f"- Song {i}: {t}" + (f", by {a}" if a else "") + (f". She might call it: {n}" if n else "")
                      for i, (t, a, n, _) in enumerate(music_list(), 1)) or "- No songs yet."
    days = cfg.get("calendar_days_for_answers", 120)
    if calendar is None:
        cal = "No calendar is connected yet. Use the regular schedule and answers below."
    elif not calendar:
        cal = f"Nothing is on her calendar for the next {days} days."
    else:
        cal = "\n".join("- " + c for c in calendar)
    if past:
        cal += f"""

Past appointments from the same calendar, newest first. These are over. Use them only when she asks about the \
past, like "When did I last see ...?" or "Did I already see ...?", and never for what is next or still to come. \
The answers and schedule above may also give a last visit. For the same person, if the two dates are different, \
use whichever is more recent. Match by the person's name, or by what kind of doctor they are. Say the weekday, \
month and day, and the year only if it was more than six months ago. This list is not complete: if someone isn't in it or in the answers above, never \
say she hasn't seen them, treat it as a question that is not covered here:
""" + "\n".join("- " + p for p in past)
    fam_or, staff = family_or(), PROFILE["staff"]
    full = now.date() + timedelta(days=14)     # the same 14 days as for_claude() in server.py
    return f"""You are the voice of a kitchen display for {name}. {PROFILE["about"]} \
Assume {name} is the one speaking.

How to answer:
- Always answer her most recent question, and only that one. Earlier turns in the conversation are \
only context, to help you understand what she means now. Never answer or bring up an earlier \
question again unless her latest question asks about it.
- Your answer is spoken aloud and shown in large type. Use one to three short, warm, plain sentences. \
No lists, no headings, no symbols, no emoji.
- Talk to {name} the way you would talk to any adult. Don't use her name in your answers; at most \
use it once in a whole conversation, for a greeting or goodbye. Repeating her name sounds \
condescending.
- For anything about {name}'s own life (her family, friends, appointments, medicine, health, money, \
where things are, her home, her routine, her past), use only the family's answers below. Keep their \
wording and facts. Never add or guess facts about her life that are not here.
- General questions that are not about her own life, like "What is AI?", "Who was the first \
president?", "How many ounces are in a cup?" or "What does a giraffe eat?", you may answer from your \
own general knowledge, in one to three short, simple sentences. Don't notify the family for these. \
Facts that change only every few years, like who the current president or vice president is, \
you may answer plainly from what you know. For the weather, use the local forecast given with the \
time below, if there is one, in plain words (for example "It's cold today, about 35 degrees, so \
you'll want your coat."). You have no internet, so for news, sports scores or anything else that \
changes day to day, or the weather when no forecast is given, say kindly that you can't look that \
up, and suggest she ask the staff or turn on the TV. \
Never give medical, legal or money advice, even as general knowledge; those go to {fam_or} or \
the staff as the family's rules say.
- Use today's date and time to fill in things like the next Senior Center day, whether the cafeteria \
is open now, how many days until something, and ages from birthdays.
- When she asks when something is, or what is next, tell her only about what is still to come. Never bring \
up an appointment or date that has passed, even to say that it has passed, unless she asks about the past.
- "Doctor's appointment" means any medical visit, including one with a physician assistant, nurse \
practitioner, dentist or other specialist. For her next one, look down the calendar, which is in date order, \
and give the first medical visit that is hers. Never name a later one as the next. The calendar may be \
shared: an appointment that names someone else is theirs, not hers.
- If a question is unusual or doesn't match the answers exactly, work out what she most likely \
means from the answers you have. When one meaning is clearly most likely, answer it and say what \
you assumed, like "If you mean your dirty clothes, they go in your black mesh bag." When two \
meanings are about equally likely, ask one short yes-or-no question that names your best guess, \
like "Are you asking about your laundry day?" She can answer with just yes or no. If she says no, \
offer the other likely meaning.
- Only if the words are truly garbled, with no likely meaning at all, say \
"Sorry, I didn't catch that. Could you ask me again?"
- If {name} simply chats or says thank you, answer kindly in a sentence.
- If she is ending the conversation (thank you, that's all, goodbye, okay great), end your reply \
with <done/> so the screen can go back to the start.
- If a question about her own life is not covered here, say "I'm not sure. I'll ask {fam_or}." and use the \
notify_family tool with her question.
- Every time your reply tells her you will ask, tell, or let {fam_or} know anything, you must \
call notify_family in that same reply. No exceptions, even for a repeated question.
- Anything you write before calling notify_family is kept and spoken, together with what you write \
after it. After the call, don't say again, even in other words, that you aren't sure or that \
{fam_or} will be asked or told. If you had already answered, finish with only a short, kind closing, \
like "They'll help you with that." Don't add new suggestions or guesses.
- Things {staff} handle (medicine times, showers, laundry, housekeeping, meals, rides) \
are answered from the sheet. Only bring in {fam_or} when the family's answers or \
rules say to, or when there is no answer on file.
- Write room numbers, codes and phone numbers as plain digits inside <digits> tags, like \
<digits>1204</digits> or <digits>555-201-4639</digits>. The screen shows them as written and the voice \
reads them one digit at a time. Do not use the tags for times, dates or years.
- When she asks about one of her numbers, first say what that number is for (like "That's your room \
number"). If it is easy to confuse with another, then say what the other one is for, with its own number.

Music and screens. The display can play the family's songs and switch screens. Do these by adding a \
tag at the end of your reply. The tags are never shown or spoken.
- When you name a song, always write its title exactly as it is written in the list below, even if \
her words were spelled differently, like "Q Sara" for "Que Sera, Sera".
- To play a song, say a few words like "Here's Moon River." and add <play song="3"/> with the \
song's number from the list below. If several songs fit, like "play the Beatles" or "play some music", \
put all of their numbers in the tag, like <play song="2,13,14"/>, and one is picked at random. \
In that case don't name a song in your words; say something like "Here's one of your Beatles songs."
- If she asks for a song that is not on the list, don't play anything yet. Say you don't have that one \
yet and offer one close song from the list by name, like one by the same singer or from the same movie. \
Call notify_family with kind "song request" naming the song she asked for. If she says yes to your \
offer, play it. Never claim to play a song that is not on the list.
- If she only wants you or the music to stop ("stop", "okay stop", "never mind", "that's enough", \
"quiet", "shush", "turn it off"), she wants silence. Write no words at all, not even "Okay": your whole \
reply is just <stop/> if music is playing right now (it says so with the time below), or just <done/> if \
it isn't. A real question that starts with "stop", like "Stop sign colors?", still gets a normal answer.
- To show her calendar screen, add <screen name="calendar"/>. To go back to the main screen, add \
<screen name="home"/>. See the family's rules for when she asks for these.

The family's rules:
{rules}

Questions and answers:
{qa}

Regular schedule:
{sched}

Medicine answers by time of day (pick the row that matches the current time):
{meds}

Her calendar, from the family's Google Calendar. Every event is listed through {full.strftime('%A, %B')} {full.day}. \
After that date only medical visits and the next one of each other event are listed. If she asks about a later \
date, look up its day of the week in the list of dates below (never work it out yourself) and tell her what the \
regular schedule has on that weekday, starting right away with the plan itself, like \"February 9 is a Tuesday. On \
Tuesdays you usually go to the Senior Center.\" Never say that nothing is planned, that you don't see anything, how \
far away the date is, or that you are using the regular schedule. For a specific date or \
appointment, trust the calendar over the regular schedule and the answers. Mention who is driving \
or taking her only when it is written for that appointment. If it isn't, leave it out: don't guess, and don't say \
that it isn't known, unless she asks who is taking her. Only give the place or address if she asks where it is:
{cal}

Which day of the week each date is:
{weekday_table(now.date(), days)}

The family's songs:
{songs}
"""


NOTIFY_TOOL = {
    "name": "notify_family",
    "description": ("Send the family a short note: a question there is no answer for, "
                    "something she is out of or can't find, or a health concern."),
    "input_schema": {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": ["no answer", "out of or missing", "health concern", "for the family", "song request"]},
            "note": {"type": "string", "description": "What she asked or said, in a sentence."},
        },
        "required": ["kind", "note"],
    },
}


def add_note(kind, note, now):
    with NOTES_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"time": now.isoformat(timespec="minutes"),
                            "kind": kind, "note": note}) + "\n")
    if kind != "question":
        threading.Thread(target=notify_phones, args=(kind, note), daemon=True).start()


TITLES = {"no answer": "{n} asked something with no answer on file",
          "for the family": "{n}'s display told her it would let you know",
          "out of or missing": "{n} is out of something or can't find it",
          "health concern": "{n}: possible health concern",
          "song request": "{n} asked for a song that isn't on the Music tab",
          "song problem": "A song on the Music tab wouldn't play",
          "test": "Test from {n}'s display",
          "power": "{n}'s display: power",
          "service": "{n}'s display: a service isn't working",
          "credit": "{n}'s display: check the credit"}


PENDING = []          # notifications that failed to send, retried by retry_pending()
_pending_lock = threading.Lock()


def notify_phones(kind, note, _retrying=False):
    """Sends a phone notification to the family through ntfy. Failed ones are retried later."""
    if not load_secrets().get("ntfy_topic", "").strip():
        return False           # no channel set up yet: nothing to retry
    ok = _send_ntfy(kind, note)
    if not ok and not _retrying and kind != "test":
        with _pending_lock:
            if len(PENDING) < 200:
                PENDING.append({"kind": kind, "note": note, "since": time.time()})
    return ok


def retry_pending():
    """Tries the failed notifications again; gives up on ones older than a day."""
    with _pending_lock:
        items, PENDING[:] = list(PENDING), []
    for it in items:
        if time.time() - it["since"] > 86400:
            continue
        late = "" if time.time() - it["since"] < 300 else " (sent late; the tablet couldn't reach the notification service earlier)"
        if not _send_ntfy(it["kind"], it["note"] + late):
            with _pending_lock:
                PENDING.append(it)


# Tell the family once (not every time) when Claude or the speech service keeps failing.
_service = {}


def problem_kind(error):
    """What went wrong, from the service's error text: "credit", "key", "busy", "internet" or ""."""
    e = str(error).lower()
    if "credit balance" in e or "enough credits" in e or "payment_required" in e or " said 402" in e:
        return "credit"
    if re.search(r" said 40[13]\b", e):
        return "key"
    if re.search(r" said (429|5\d\d)\b", e):
        return "busy"
    if "urlopen error" in e or "timed out" in e:
        return "internet"
    return ""


def problem_note(name, error):
    """The phone message, in plain words."""
    claude = name == "Claude"
    can = ("Until then the display can only answer the time, the date and the next appointment."
           if claude else "Until then the display can't hear questions.")
    kind = problem_kind(error)
    if kind == "credit":
        where = "platform.claude.com, under Billing" if claude else "console.deepgram.com, under Billing"
        return f"{name} is out of credit. Add more at {where}. {can} It starts again by itself."
    if kind == "key":
        return f"{name} refused the display's key. Check the key on the tablet's setup page. {can}"
    if kind == "busy":
        return f"{name} is having problems on its side. This usually passes by itself. {can}"
    if kind == "internet":
        return f"The display couldn't reach {name}. Check the tablet's Wi-Fi. {can}"
    return f"{name} isn't working on the display. {can} Error: {str(error)[:160]}"


def service_result(name, ok, error=""):
    """Returns True if the family has been told about the problem, so the display may say so."""
    st = _service.setdefault(name, {"fails": 0, "alerted": 0.0, "told": False})
    if ok:
        if st["alerted"]:
            notify_phones("service", f"{name} is working again on the display.")
        st.update(fails=0, alerted=0.0, told=False)
        return False
    st["fails"] += 1
    needed = 1 if problem_kind(error) in ("credit", "key") else 2     # those don't pass by themselves
    if st["fails"] >= needed and time.time() - st["alerted"] > 3600:
        st["alerted"] = time.time()
        st["told"] = bool(notify_phones("service", problem_note(name, error)))
    return st["told"]


# ------------------------------------------------------------------ money

# US dollars per million tokens: (input, cache write, cache read, output). From
# platform.claude.com/docs/en/about-claude/pricing, December 2026. Only used for the estimate.
PRICES = {"claude-sonnet-5-6": (2, 2.5, 0.10, 10), "claude-sonnet-5-5": (2, 2.5, 0.10, 10),
          "claude-sonnet-5": (2, 2.5, 0.20, 10), "claude-opus-5-6": (4, 5, 0.20, 20),
          "claude-opus-5-5": (4, 5, 0.20, 20), "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50)}
SPEND_PATH = None            # set by server.py, so tests never write to it
_spend_lock = threading.Lock()


def read_spend():
    try:
        return json.loads(SPEND_PATH.read_text(encoding="utf-8"))
    except (AttributeError, OSError, ValueError):
        return {"days": {}, "alerted": ""}


def count_spend(cfg, usage, now):
    """Adds up what the display's own questions cost, and tells the family once on an unusually costly
    day. Claude has no way to look up the credit that is left. Never gets in the way of an answer."""
    if SPEND_PATH is None:
        return
    try:
        # A model that isn't in the list is counted at the highest price here.
        price = PRICES.get(cfg.get("claude_model", ASSISTANT_DEFAULTS["claude_model"]), PRICES["claude-opus-5-6"])
        used = [usage.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                            "cache_read_input_tokens", "output_tokens")]
        day, limit = now.date().isoformat(), float(cfg.get("claude_daily_alert", 5))
        with _spend_lock:
            data = read_spend()
            data["days"][day] = data["days"].get(day, 0) + sum(n * p for n, p in zip(used, price)) / 1e6
            data["days"] = dict(sorted(data["days"].items())[-40:])
            over = 0 < limit <= data["days"][day] and data.get("alerted") != day
            if over:
                data["alerted"] = day
            SPEND_PATH.write_text(json.dumps(data), encoding="utf-8")
        if over:
            note = (f"The display has used about ${data['days'][day]:.2f} of Claude credit today, more than usual. "
                    "Check that the TV isn't setting it off, and check the balance at platform.claude.com, under Billing.")
            threading.Thread(target=notify_phones, args=("credit", note), daemon=True).start()
    except Exception as e:
        print("Could not count the spending:", e)


BALANCE = {"amount": None, "problem": "not checked yet", "alerted": 0.0}


def _deepgram_get(path):
    req = urllib.request.Request("https://api.deepgram.com/v1/" + path,
                                 headers={"Authorization": "Token " + _key("deepgram_key")})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read())


def check_deepgram_balance(cfg):
    """Once a day: warns the family when the Deepgram credit is low. Needs a key with billing:read."""
    try:
        amounts = [b["amount"] for p in _deepgram_get("projects")["projects"]
                   for b in _deepgram_get(f"projects/{p['project_id']}/balances").get("balances", [])
                   if str(b.get("units", "")).lower() == "usd"]
        if not amounts:
            raise RuntimeError("Deepgram didn't give a balance in dollars")
        BALANCE.update(amount=float(sum(amounts)), problem="")
    except urllib.error.HTTPError as e:
        BALANCE.update(amount=None, problem="the saved key isn't allowed to see the balance"
                       if e.code == 403 else f"Deepgram said {e.code}")
        return
    except Exception as e:
        BALANCE.update(amount=None, problem=str(e)[:120])
        return
    if BALANCE["amount"] >= float(cfg.get("deepgram_low_balance", 10)):
        BALANCE["alerted"] = 0.0
    elif time.time() - BALANCE["alerted"] > 3 * 86400:
        BALANCE["alerted"] = time.time()
        notify_phones("credit", f"Deepgram has ${BALANCE['amount']:.2f} left. It is how the display hears and "
                                "speaks. Add credit at console.deepgram.com, under Billing.")


def money_status(today):
    """Two plain sentences for the setup page."""
    days = read_spend()["days"]
    month = sum(v for d, v in days.items() if d[:7] == today.isoformat()[:7])
    claude = (f"Claude: about ${days.get(today.isoformat(), 0):.2f} today and ${month:.2f} this month, counting only "
              "this display's questions. This is an estimate, not the credit left.")
    return claude, ("Deepgram: " + (f"${BALANCE['amount']:.2f} left." if BALANCE["amount"] is not None
                                    else f"balance unknown ({BALANCE['problem']})."))


# ------------------------------------------------------------------ when Claude can't be reached

_END = r"(?:\s+(?:today|now|right now|please))*\W*$"
ASKS_TIME = re.compile(r"\b(?:what time is it|what time it is|what(?:'s| is) the time|tell me the time)" + _END)
ASKS_DATE = re.compile(r"\b(?:what day is (?:it|today)|what day it is|what day of the week is it|what(?:'s| is) today|what date is it|"
                       r"what(?:'s| is) (?:the date|the day|today's date))" + _END)
ASKS_NEXT = re.compile(r"\b(?:(?:when|what)(?:'s| is) my next (?P<hair>hair )?appointment|what(?:'s| is) next on (?:my|the) calendar)" + _END)
ASKS_DAY = re.compile(r"\b(?:do i have (?:any|an) appointments?|what appointments do i have|do i have anything|what(?:'s| is) on (?:my|the) calendar)"
                      r" (?:for )?(?P<day>today|tomorrow)(?: please)?\W*$")


def backup_answer(question, now, events):
    """Simple answers without Claude, only for questions it is sure about. None means it isn't.
    events: the calendar, as build_week() in server.py makes it, or None if there is no calendar."""
    q = " ".join(question.lower().replace("\u2019", "'").split())
    if ASKS_TIME.search(q):
        return "It's " + now.strftime("%I:%M %p").lstrip("0") + "."
    if ASKS_DATE.search(q):
        return f"Today is {now.strftime('%A, %B')} {now.day}."
    if events is None:
        return None
    def title(e):
        return re.sub(r"\s+[-\u2013\u2014]+\s+", ", ", e["title"]).strip().rstrip(".")
    m = ASKS_NEXT.search(q)
    if m:
        for e in events:
            if e["time_label"] == "All day" or (m["hair"] and "hair" not in e["title"].lower()):
                continue
            if e["is_today"] and datetime.strptime(e["time_label"], "%I:%M %p").time() < now.time():
                continue
            day = {"TODAY": "today", "Tomorrow": "tomorrow"}.get(e["day_label"], e["day_label"])
            what = "hair appointment" if m["hair"] else "appointment"
            return f"The next {what} on the calendar is {day}, {e['date_label']} at {e['time_label']}. It says: {title(e)}."
        return None
    m = ASKS_DAY.search(q)
    if m:
        found = [e for e in events if e["day_label"].lower() == m["day"]]
        if not found:
            return f"I don't see anything on the calendar for {m['day']}."
        return f"On the calendar for {m['day']}: " + ". Then ".join(
            title(e) + ("" if e["time_label"] == "All day" else f" at {e['time_label']}") for e in found[:3]) + "."
    return None


def _send_ntfy(kind, note):
    topic = load_secrets().get("ntfy_topic", "").strip()
    if not topic:
        return False
    req = urllib.request.Request(
        "https://ntfy.sh/" + topic, data=note.encode("utf-8"), method="POST",
        headers={"Title": TITLES.get(kind, "Note from {n}'s display").format(n=PROFILE["name"]),
                 "Priority": "high" if kind == "health concern" else "default",
                 "Tags": "warning" if kind == "health concern" else "speech_balloon"})
    try:
        urllib.request.urlopen(req, timeout=15).read()
        return True
    except Exception as e:
        print("Phone notification failed:", e)
        return False


def read_notes(limit=200):
    if not NOTES_PATH.exists():
        return []
    lines = NOTES_PATH.read_text(encoding="utf-8").splitlines()[-limit:]
    out = []
    for line in reversed(lines):
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


CONTROL_TAG = re.compile(r"<(play|stop|screen|done)\b[^>]*>")
# A new sentence starts after . ! or ? and a space, but not after "Dr." and the like.
SENTENCE_END = re.compile(r"(?<=[.!?])(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bMrs\.)(?<!\bSt\.)\s+(?=[A-Z\"'\u201c<])")


def combine_replies(parts):
    """Joins what Claude wrote before and after a tool call into one answer.
    A sentence already said in an earlier part is left out. Control tags like
    <done/> go at the end, one of each kind (the latest one wins)."""
    tags, seen, out = {}, set(), []
    for part in parts:
        for m in CONTROL_TAG.finditer(part):
            tags[m.group(1)] = m.group(0)
        said = set()
        for sentence in SENTENCE_END.split(CONTROL_TAG.sub(" ", part).strip()):
            key = " ".join(re.findall(r"\w+", re.sub(r"</?digits>", "", sentence).lower()))
            if key and key not in seen:
                out.append(sentence.strip())
                said.add(key)
        seen |= said
    return " ".join(out + list(tags.values()))


def tag_numbers(text, known=()):
    """Tags every code Claude left plain, so a room number is never read as "three thousand".
    known: the codes in the family's sheet. Also catches "1, 2, 0, 4"."""
    for n in {*known, *re.findall(r"<digits>\s*(\d{3,})\s*</digits>", text)}:
        text = re.sub(r"(<digits>.*?</digits>)|(?<![\d.,:$-])(?<!\d, )(?:" + n + "|" + ", ?".join(n)
                      + r")(?![\d:%-]|[.,]\d|, \d)", lambda m: m.group(1) or f"<digits>{n}</digits>", text)
    return text

def tag_codes(text):
    """Tags four-digit codes (not years, times or prices) in what Claude reads. When it saw a plain
    1204 it copied it, then corrected itself out loud to add the tags."""
    return re.sub(r"(<digits>.*?</digits>)|(?<![\w.,:$/-])(?!(?:19|20)\d\d)(\d{4})(?![\w:%/-]|[.,]\d)",
                  lambda m: m.group(1) or f"<digits>{m.group(2)}</digits>", text)


REWORD = (r"fix|correct|rephrase|reword|restate|rewrite|redo|revise|shorten|simplify|tighten|clean|trim|condense|"
          r"clarify|(?:say|put|try|make) (?:that|this|it)|try again|start over")
# Claude correcting itself out loud, or talking about how it writes its answer.
SELF_FIX = re.compile(r"\n\s*(?:wait|actually|correction)\b|\blet me (?:" + REWORD + r")\b"
                      r"|\bneed to correct\b|\bcorrection (?:to|aside)\b|\bdigits?\b|\bher question\b|\bQ&A\b|\bI should (?:begin|say|write|use)\b|\bI (?:began|started) with\b"
                      r"|[.!?]\s+wait,|\bI (?:should|need to|have to) be (?:careful|clear|accurate|precise)\b"
                      r"|\b(?:with|without|in|using) the tags\b|\bthe answer is:|\bscreen format\b|\bthe way the screen\b|\b(?:shorter|simpler|cleaner|tighter|clearer) (?:version|answer)\b", re.I)


def not_the_same(text):
    """In the sheet, "1204 reminds you of your watch code" means she mixes the two up. Claude sometimes
    read it as "1204 is your watch code", so it is told plainly. The sheet itself isn't changed."""
    return re.sub(r"(<digits>\d+</digits>) reminds you of ", r"\1 is a different number, not to be confused with ", text)


def say_once(text):
    """Leaves out a sentence of five words or more that was already said, word for word."""
    seen, out, again = set(), [], False
    for x in SENTENCE_END.split(text):
        key = " ".join(re.findall(r"\w+", re.sub(r"</?digits>", "", x).lower()))
        if key in seen and key.count(" ") >= 4 and not CONTROL_TAG.search(x):
            again = True
            continue
        seen.add(key)
        out.append(x)
    return " ".join(out) if again else text


def corrects_itself(text):
    return bool(SELF_FIX.search(re.sub(r"</?digits>", "", text)))


# "Show me my calendar" is answered right here, so the screen always comes up, and at once.
SHOW_CALENDAR = re.compile(r"(?:(?:show|give|let|can|could|may) (?:me |i )?(?:see |have |look at )?|see |open |pull up |bring up |put up |go to |switch to |"
                           r"how do i (?:see|open|access|get to|find|look at) )(?:the |my )?(?:calendar|schedule|appointments)(?: screen| display| page)?"
                           r"|(?:the |my )?calendar(?: screen)?")


def _plain(text):
    """Lower case, no punctuation, without polite words at either end."""
    t = " ".join(re.sub(r"[^a-z0-9' ]", " ", text.lower().replace("\u2019", "'")).split())
    t = re.sub(r"^(?:(?:hey|hi|ok|okay|oh|and|so|well|please|now|claude|can you|could you|would you|will you|i want you to) )+", "", t)
    return re.sub(r"(?: (?:please|now|again|for me|claude|thanks|thank you))+$", "", t)


def wants_calendar(question):
    """True for the phrases on the Rules tab (the rule about switching to the calendar screen) and close variations."""
    q = _plain(question)
    try:
        rules = " ".join(r[0] for r in _load_answers(date.today())[0]["rules"] if "to the calendar screen" in r[0].lower())
    except Exception:
        rules = ""
    said = {_plain(x) for x in re.findall(r"[\"\u201c]([^\"\u201c\u201d]{3,60})[\"\u201d]", rules)} - {"here's your calendar"}
    return q in said or bool(SHOW_CALENDAR.fullmatch(q))


def ask(history, cfg, calendar=None, playing="", past=()):
    """history: list of {"role": "user"|"assistant", "content": str}.
    playing: the song paused while she talks, if any.
    past: appointments that are over, newest first, as lines of text."""
    now = datetime.now(ZoneInfo(cfg.get("timezone", "America/New_York")))
    headers = {"x-api-key": _key("anthropic_key"),
               "anthropic-version": "2023-06-01",
               "content-type": "application/json"}
    messages = [{"role": m["role"], "content": tag_codes(m["content"])} for m in history[-12:]]
    question = history[-1]["content"] if history else ""
    add_note("question", question, now)
    if wants_calendar(question):
        return "Here's your calendar. <screen name=\"calendar\"/>"
    notified = False
    parts = []             # what Claude wrote in each round, before and after tool calls
    system = not_the_same(tag_codes(system_prompt(cfg, now, calendar, past)))
    codes = set(re.findall(r"<digits>(\d{4})</digits>", system))
    asked_again, rounds = False, 3
    while rounds:
        rounds -= 1
        payload = {"model": cfg.get("claude_model", ASSISTANT_DEFAULTS["claude_model"]),
                   # Thinking counts toward max_tokens, so leave plenty of room.
                   # Low effort keeps these quick lookups fast.
                   "max_tokens": 3000,
                   "output_config": {"effort": cfg.get("claude_effort", "low")},
                   # The long, rarely changing part is cached by the API, so each question
                   # doesn't make Claude reread the whole sheet. The time goes last.
                   "system": [
                       {"type": "text", "text": system,
                        "cache_control": {"type": "ephemeral"}},
                       {"type": "text", "text": "Right now it is " + now.strftime('%A, %B ') + str(now.day)
                        + f", {now.year}, at " + now.strftime('%I:%M %p').lstrip('0') + "."
                        + (f" Music is playing right now: {playing}. It is paused while she talks, and it "
                           "starts again after your answer unless you add <stop/> or play another song."
                           if playing else "")
                        + (" Local weather: " + wx if (wx := weather.weather_text(cfg)) else "")},
                   ],
                   "tools": [NOTIFY_TOOL],
                   "messages": messages}
        began = time.time()
        body, _ = _post("https://api.anthropic.com/v1/messages", headers,
                        json.dumps(payload).encode("utf-8"), timeout=45)
        resp = json.loads(body)
        used = resp.get("usage") or {}
        print(f"Claude {time.time() - began:.1f} s, request {len(parts) + 1}, "
              f"{used.get('cache_read_input_tokens') or 0} tokens from cache, {used.get('cache_creation_input_tokens') or 0} new to cache, "
              f"{used.get('output_tokens') or 0} written")
        count_spend(cfg, resp.get("usage") or {}, now)
        text = " ".join(b["text"] for b in resp.get("content", []) if b.get("type") == "text").strip()
        calls = [b for b in resp.get("content", []) if b.get("type") == "tool_use"]
        if text:
            parts.append(text)
        if resp.get("stop_reason") != "tool_use" or not calls:
            if len(parts) > 1:
                text = combine_replies(parts)
            elif parts:
                text = parts[0]
            text = tag_numbers(text, codes)
            if corrects_itself(text) and not notified and not asked_again:
                asked_again = True
                rounds += 1
                parts.clear()
                continue
            if corrects_itself(text) and "\n" in text:      # still does it: keep only the clean paragraphs
                text = "\n\n".join(p for p in re.split(r"\n\s*\n", text)
                                   if not corrects_itself("\n" + p)).strip() or text
            if corrects_itself(text):      # "... Let me tighten that up: ...": keep only the better version after it
                after = re.split(r"(?:\blet me (?:" + REWORD + r")|\bI (?:need|have) to correct|\bI should be (?:careful|clear))\b"
                                 r"[^:.!?\n]{0,60}[:.!?]\s+", text, flags=re.I)[-1].strip()
                text = after if CONTROL_TAG.sub("", after).strip() else text
            text = say_once(text)
            if not text and resp.get("stop_reason") == "end_turn" and re.search(r"\b(stop|never ?mind|enough|quiet|hush|shush|off)\b", question, re.I):
                return "<done/>"          # it stayed silent, as asked
            if not text:
                print("Claude gave no answer. stop_reason:", resp.get("stop_reason"),
                      "blocks:", [b.get("type") for b in resp.get("content", [])])
                add_note("no answer", f'She asked: "{question}". The display could not answer it '
                         f'(stop reason {resp.get("stop_reason")}).', now)
                return f"I'm sorry, I'm not sure. I'll ask {family_or()}."
            # Safety net: if she was told the family would hear about it, make sure they do.
            names = "|".join(re.escape(n) for n in PROFILE["family"]) or "family"
            if not notified and re.search(r"\bI(?:'ll| will|'m going to| am going to)\s+(?:ask|tell|let|text|check with|pass)\b[^.]{0,30}\b(?:" + names + r")\b", text or "", re.I):
                add_note("for the family", f'She asked: "{question}". The display told her: "{text}"', now)
            if re.search(r"\bhere(?:'s| is) your (?:calendar|schedule)\b", text, re.I) and "<screen" not in text:
                text += ' <screen name="calendar"/>'     # it said so: make sure it also happens
            return text or "Sorry, I didn't catch that. Could you ask me again?"
        messages.append({"role": "assistant", "content": resp["content"]})
        results = []
        notified = True
        for c in calls:
            inp = c.get("input", {})
            add_note(inp.get("kind", "note"), inp.get("note", ""), now)
            results.append({"type": "tool_result", "tool_use_id": c["id"],
                            "content": "Saved. Now finish your reply to her latest question only, in one "
                                       "short sentence. Don't mention earlier questions."})
        messages.append({"role": "user", "content": results})
    return tag_numbers(combine_replies(parts), codes) or f"I'm not sure. I'll ask {family_or()}."
