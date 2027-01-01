#!/usr/bin/env python3
"""Calendar display server.

Reads a Google Calendar through its private iCal address, works out the
appointments for the coming week, and serves the display page.

Uses only the Python standard library, so nothing needs to be installed.
Run:  python3 server.py
Then open http://localhost:8080 in a browser (full screen on the Pi).
"""
import html
import hashlib
import json
import os
import re
import signal
import urllib.parse
import sys
import threading
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

import assistant
import sheet
import weather

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config.json"
CACHE_PATH = HERE / "calendar_cache.ics"

DEFAULTS = {
    "ics_url": "",
    "timezone": "America/New_York",
    "days_ahead": 7,
    "max_events": 4,
    "refresh_minutes": 5,
    "port": 8080,
    "calendar_days_for_answers": 120,   # how far ahead Claude can see appointments
    "calendar_past_days": 365,          # how far back, for "When did I last see ...?" (0 = not at all)
    "wake_confirm_threshold": 0.15,     # softer wake score, confirmed by the speech-to-text
    "wake_word": True,                  # False = button only: no audio is sent unless the button is pressed
    "show_sending_indicator": True,     # small "Sending" light while audio is recorded and sent
    "answer_after_seconds": 1.0,        # quiet after a finished-sounding question before it answers
    "patience_seconds": 3.0,            # quiet allowed after an unfinished one ("When is my..."); raise if she needs longer
    "home_seconds": 30,                 # the main screen and the calendar take turns: this long for the main screen,
    "calendar_seconds": 60,             # and this long for the calendar
    "fade_seconds": 2.5,
    "pause_rotation_after_use_seconds": 30,
    "auto_reload": False,               # True = the display page reloads itself after an update
    "calendar_hold_seconds": 45,        # "show me the calendar" keeps it up this long
    "followup_seconds": 4.0,            # after an answer, listen this long for a follow-up without "Hey Claude" (0 = off)
    "music_wake_threshold": 0.25,       # softer wake score needed while a song plays, because she sings along
    "music_stall_seconds": 10,          # stop a song that hasn't moved for this long
    "claude_daily_alert": 5.0,          # tell the family when a day's questions cost more than this (0 = never)
    "deepgram_low_balance": 10.0,       # tell the family when less than this many dollars is left
    **assistant.ASSISTANT_DEFAULTS,
}

WEEKDAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def load_config():
    cfg = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    return cfg


# ---------------------------------------------------------------- iCal parsing

def unfold(text):
    """Join continuation lines (lines that start with a space or tab)."""
    lines = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def unescape(value):
    out, i = [], 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value):
            nxt = value[i + 1]
            out.append("\n" if nxt in "nN" else nxt)
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def split_prop(line):
    """'DTSTART;TZID=X:2026...' -> ('DTSTART', {'TZID': 'X'}, '2026...')"""
    in_quotes, colon = False, -1
    for i, ch in enumerate(line):
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == ":" and not in_quotes:
            colon = i
            break
    if colon < 0:
        return None
    head, value = line[:colon], line[colon + 1:]
    parts = head.split(";")
    params = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            params[k.upper()] = v.strip('"')
    return parts[0].upper(), params, value


def parse_when(value, params, default_tz):
    """Return (datetime in its own zone, is_all_day)."""
    value = value.strip()
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        d = datetime.strptime(value[:8], "%Y%m%d")
        return d.replace(tzinfo=default_tz), True
    if value.endswith("Z"):
        d = datetime.strptime(value, "%Y%m%dT%H%M%SZ")
        return d.replace(tzinfo=timezone.utc), False
    d = datetime.strptime(value, "%Y%m%dT%H%M%S")
    tz = default_tz
    if "TZID" in params:
        try:
            tz = ZoneInfo(params["TZID"])
        except Exception:
            tz = default_tz
    return d.replace(tzinfo=tz), False


def parse_events(text, default_tz):
    events, cur = [], None
    for line in unfold(text):
        if line == "BEGIN:VEVENT":
            cur = {"exdates": [], "rrule": None, "recurrence_id": None,
                   "summary": "", "location": "", "description": "",
                   "status": "", "uid": "", "start": None, "all_day": False}
        elif line == "END:VEVENT":
            if cur and cur["start"] is not None:
                events.append(cur)
            cur = None
        elif cur is not None:
            prop = split_prop(line)
            if not prop:
                continue
            name, params, value = prop
            try:
                if name == "DTSTART":
                    cur["start"], cur["all_day"] = parse_when(value, params, default_tz)
                elif name == "RRULE":
                    cur["rrule"] = dict(
                        kv.split("=", 1) for kv in value.split(";") if "=" in kv)
                elif name == "EXDATE":
                    for v in value.split(","):
                        cur["exdates"].append(parse_when(v, params, default_tz)[0])
                elif name == "RECURRENCE-ID":
                    cur["recurrence_id"] = parse_when(value, params, default_tz)[0]
                elif name == "SUMMARY":
                    cur["summary"] = unescape(value).strip()
                elif name == "LOCATION":
                    cur["location"] = unescape(value).strip()
                elif name == "DESCRIPTION":
                    cur["description"] = unescape(value).strip()
                elif name == "STATUS":
                    cur["status"] = value.strip().upper()
                elif name == "UID":
                    cur["uid"] = value.strip()
            except ValueError:
                continue
    return events


# ---------------------------------------------------------- repeating events

def add_months(d, months):
    m = d.month - 1 + months
    return d.year + m // 12, m % 12 + 1


def nth_weekday(year, month, weekday, n):
    """n-th (1..5, or -1 for last) given weekday of a month, or None."""
    if n > 0:
        first = date(year, month, 1)
        day = 1 + (weekday - first.weekday()) % 7 + 7 * (n - 1)
    else:
        ny, nm = add_months(date(year, month, 1), 1)
        last = date(ny, nm, 1) - timedelta(days=1)
        day = last.day - (last.weekday() - weekday) % 7 + 7 * (n + 1)
    try:
        return date(year, month, day) if day >= 1 else None
    except ValueError:
        return None


def occurrences(ev, window_end):
    """Yield start datetimes of an event, in order, up to window_end."""
    start = ev["start"]
    rule = ev["rrule"]
    if not rule:
        yield start
        return

    freq = rule.get("FREQ", "").upper()
    interval = max(1, int(rule.get("INTERVAL", "1") or 1))
    count = int(rule["COUNT"]) if rule.get("COUNT") else None
    until = None
    if rule.get("UNTIL"):
        try:
            until = parse_when(rule["UNTIL"], {}, start.tzinfo)[0]
            if len(rule["UNTIL"].strip()) == 8:
                until += timedelta(days=1)
        except ValueError:
            until = None
    bydays = [b for b in rule.get("BYDAY", "").upper().split(",") if b]
    wkst = WEEKDAYS.index(rule.get("WKST", "MO").upper()) if rule.get(
        "WKST", "MO").upper() in WEEKDAYS else 0

    def at(d):
        return start.replace(year=d.year, month=d.month, day=d.day)

    def candidates():
        base = start.date()
        if freq == "DAILY":
            for i in range(0, 4000):
                yield at(base + timedelta(days=i * interval))
        elif freq == "WEEKLY":
            days = sorted({WEEKDAYS.index(b[-2:]) for b in bydays if b[-2:] in WEEKDAYS}) \
                or [base.weekday()]
            week0 = base - timedelta(days=(base.weekday() - wkst) % 7)
            for i in range(0, 1500):
                week = week0 + timedelta(weeks=i * interval)
                for d in sorted(week + timedelta(days=(wd - wkst) % 7) for wd in days):
                    if d >= base:
                        yield at(d)
        elif freq == "MONTHLY":
            for i in range(0, 600):
                y, m = add_months(date(base.year, base.month, 1), i * interval)
                dates = []
                if bydays:
                    for b in bydays:
                        mt = re.fullmatch(r"([+-]?\d+)?([A-Z]{2})", b)
                        if not mt or mt.group(2) not in WEEKDAYS:
                            continue
                        wd = WEEKDAYS.index(mt.group(2))
                        if mt.group(1):
                            d = nth_weekday(y, m, wd, int(mt.group(1)))
                            if d:
                                dates.append(d)
                        else:
                            for n in range(1, 6):
                                d = nth_weekday(y, m, wd, n)
                                if d and d.month == m:
                                    dates.append(d)
                else:
                    md = rule.get("BYMONTHDAY")
                    for dn in ([int(x) for x in md.split(",")] if md else [base.day]):
                        try:
                            dates.append(date(y, m, dn))
                        except ValueError:
                            pass
                for d in sorted(set(dates)):
                    if d >= base:
                        yield at(d)
        elif freq == "YEARLY":
            for i in range(0, 100):
                try:
                    yield at(date(base.year + i * interval, base.month, base.day))
                except ValueError:
                    continue

    made = 0
    for occ in candidates():
        if occ > window_end or (until and occ > until):
            return
        if count is not None and made >= count:
            return
        made += 1
        yield occ


# ------------------------------------------------------------ building the week

def short_place(location):
    return location.split(",")[0].strip() if location else ""


def full_place(location):
    """The whole address, for Claude: only the country at the end is left out."""
    text = re.sub(r"\s*\n\s*", ", ", location or "").strip()
    return re.sub(r",\s*(USA|United States)\.?$", "", text).strip()


# Titles don't always say "doctor", so this also looks for the usual specialties and for a plain "appointment".
# The state "MD" in an address doesn't count, only the title and the notes are checked.
MEDICAL = re.compile(r"\bdrs?\b|\bdoctor|\bappointments?\b|\bdent(al|ist)|\bperiodon|\borthodon|\bendodon|\boral surg|\bd\.?d\.?s\b|\bd\.?m\.?d\b|,\s*m\.?d\b|"
                     r"\bphysician|\bnurse|\bclinic|\bhospital|\bsurg|\btherap|\bcardio|\bgyne|\bderm|\bneuro|\bopto|\bophthal|\beye (exam|doctor)|"
                     r"\baudio|\bhearing (aid|test)|\bpodia|\bpulmon|\boncolog|\burolog|\brheum|\bgastro|\bendocrin|\bgeriatr|\bprimary care|"
                     r"\bx-?ray|\bmri\b|\bct scan|\bmammogram|\bcolonoscopy|\bultrasound|\bblood (test|work|draw)|\blab(s|work)?\b|\bvaccin|"
                     r"\bflu shot|\bbooster|\bcheck-?up|\bphysical\b|\binfusion|\binjection|\bbiops", re.I)


def is_medical(event):
    return bool(MEDICAL.search(event["title"] + "\n" + event["note"]))


def for_claude(events, today, full_days=14, limit=25):
    """The next two weeks in full. After that, medical appointments, plus the next one of anything that
    isn't in those two weeks (like a hair color every 5 weeks). Medical ones are never cut by the limit first."""
    last = today + timedelta(days=full_days)
    soon = [e for e in events if e["date"] <= last]
    later = [e for e in events if e["date"] > last]
    seen = {e["title"].lower() for e in soon}
    medical, other = [], []
    for e in later:
        if is_medical(e):
            medical.append(e)
        elif e["title"].lower() not in seen:
            seen.add(e["title"].lower())
            other.append(e)
    ranked = [e for e in soon if is_medical(e)] + medical + [e for e in soon if not is_medical(e)] + other
    keep = {id(e) for e in ranked[:limit]}
    return [e for e in events if id(e) in keep]


# For "When did I last see ...?". Everyday things are left out, unless the title also says it is medical.
ROUTINE = re.compile(r"\bhair|\bsalon|\bsenior cent|\b(lunch|brunch|dinner|breakfast|supper|meals?|coffee)\b|\bshower|\blaundry|"
                     r"\bhousekeep|\bbirthday|\banniversary|\breminder", re.I)


PLACEHOLDER = re.compile(r"\b(jane|john) doe\b", re.I)     # a test entry, not a real visit


def someone_elses(title):
    """True for a title like "Alex - Dr. Lee" or "Blood test for Alex": a family member's own appointment."""
    p = assistant.PROFILE
    if re.search(rf"\b{re.escape(p['name'])}\b", title, re.I):
        return False
    people = set(re.findall(r"\b[A-Z][a-z]+\b", p["about"])) - set(re.findall(r"\w+", p["staff"])) - {"She", "He", "Her", "His", "They", "Their", "The"}
    names = "|".join(re.escape(n) for n in sorted(people | set(p["family"])) if n)
    return bool(names and re.search(rf"^\W*(?:{names})\b|\bfor (?:{names})\b", title, re.I))


def past_for_claude(text, cfg, now=None, limit=15):
    """Appointments that are over, newest first, as plain lines with their dates. An event is here from the
    moment it leaves the calendar screen. The same title is listed once, with its latest date. Medical ones
    are never cut by the limit first. Repeating events count only if they are medical."""
    tz = ZoneInfo(cfg["timezone"])
    now = now or datetime.now(tz)
    days = int(cfg.get("calendar_past_days", 365))
    found = [(local, ev) for local, ev in all_occurrences(parse_events(text, tz), tz, now)
             if is_over(local, ev, now) and local.date() >= now.date() - timedelta(days=days)]
    found.sort(key=lambda p: p[0], reverse=True)
    seen, medical, other = set(), [], []
    for local, ev in found if days > 0 else []:
        title = " ".join(ev["summary"].split())
        if not title or title.lower() in seen or PLACEHOLDER.search(title) or someone_elses(title):
            continue
        # Plain "appointment" doesn't count as medical here: "Hair appointment" is routine.
        doctor = bool(MEDICAL.search(re.sub(r"\bappointments?\b", "", title, flags=re.I)))
        if not doctor and (ROUTINE.search(title) or ev["repeats"] or ev["all_day"]):
            continue
        seen.add(title.lower())
        (medical if doctor else other).append((local, title))
    keep = sorted((medical + other)[:limit], key=lambda p: p[0], reverse=True)
    return [f"{d.strftime('%A, %B')} {d.day}, {d.year}: {title}" for d, title in keep]


def first_line(text):
    for line in text.split("\n"):
        line = re.sub(r"<[^>]+>", "", line).strip()
        if line:
            return line
    return ""


def all_occurrences(events, tz, window_end):
    """Every event up to window_end as (local start, event), repeating ones once for each time."""
    # A changed single visit of a repeating appointment replaces the original.
    overrides = {(e["uid"], e["recurrence_id"].astimezone(timezone.utc))
                 for e in events if e["recurrence_id"] is not None}
    for ev in events:
        if ev["status"] == "CANCELLED":
            continue
        ev["repeats"] = bool(ev["rrule"]) or ev["recurrence_id"] is not None
        skip = {x.astimezone(timezone.utc) for x in ev["exdates"]}
        for occ in occurrences(ev, window_end):
            utc = occ.astimezone(timezone.utc)
            if utc in skip:
                continue
            if ev["recurrence_id"] is None and (ev["uid"], utc) in overrides:
                continue
            local = occ if ev["all_day"] else occ.astimezone(tz)
            if local <= window_end:
                yield local, ev


def is_over(local, ev, now):
    """A timed visit stays on the calendar screen until an hour after it starts, an all-day event until midnight."""
    return local.date() < now.date() or (not ev["all_day"] and local < now - timedelta(hours=1))


def build_week(text, cfg, now=None):
    tz = ZoneInfo(cfg["timezone"])
    now = now or datetime.now(tz)
    today = now.date()
    window_end = datetime.combine(
        today + timedelta(days=int(cfg["days_ahead"])), datetime.max.time(), tz)

    found = [(local, ev) for local, ev in all_occurrences(parse_events(text, tz), tz, window_end)
             if not is_over(local, ev, now)]
    found.sort(key=lambda p: (p[0].date(), not p[1]["all_day"], p[0]))
    out = []
    for local, ev in found[: int(cfg["max_events"])]:
        d = local.date()
        if d == today:
            day_label = "TODAY"
        elif d == today + timedelta(days=1):
            day_label = "Tomorrow"
        else:
            day_label = local.strftime("%A")
        time_label = "All day" if ev["all_day"] else \
            local.strftime("%I:%M %p").lstrip("0")
        place = short_place(ev["location"])
        note = first_line(ev["description"])
        detail = " ".join(x for x in [f"At {place}." if place else "", note] if x)
        out.append({
            "day_label": day_label,
            "date_label": local.strftime("%B ") + str(d.day),
            "time_label": time_label,
            "title": ev["summary"] or "Appointment",
            "detail": detail,
            "full_detail": " ".join(x for x in [f"At {full_place(ev['location'])}." if place else "", note] if x),
            "note": note,
            "date": d,
            "is_today": d == today,
        })
    return out


def demo_ics(tz_name):
    """Sample appointments, used until a calendar address is set."""
    today = datetime.now(ZoneInfo(tz_name)).date()

    def ev(uid, days, hhmm, title, loc, desc):
        d = (today + timedelta(days=days)).strftime("%Y%m%d")
        return (f"BEGIN:VEVENT\nUID:{uid}\nDTSTART;TZID={tz_name}:{d}T{hhmm}00\n"
                f"SUMMARY:{title}\nLOCATION:{loc}\nDESCRIPTION:{desc}\nEND:VEVENT\n")

    return ("BEGIN:VCALENDAR\n"
            + ev("d1", 0, "2359", "Sample: Hair wash and style", "Sample Salon",
                 "A family member will drive you.")
            + ev("d2", 2, "1030", "Sample: Doctor visit", "Sample Clinic",
                 "A family member will drive you.")
            + ev("d3", 4, "1300", "Sample: Hair color", "Sample Salon",
                 "A family member will drive you.")
            + "END:VCALENDAR\n")


# ------------------------------------------------------------------- fetching

class Calendar:
    def __init__(self, cfg):
        self.cfg = cfg
        self.lock = threading.Lock()
        self.text = None
        self.last_ok = None
        self.error = ""
        if CACHE_PATH.exists():
            self.text = CACHE_PATH.read_text(encoding="utf-8", errors="replace")

    def url(self):
        return (self.cfg.get("ics_url", "").strip()
                or assistant.load_secrets().get("ics_url", "").strip())

    def refresh(self):
        url = self.url()
        if not url:
            return
        if url.startswith("webcal://"):
            url = "https://" + url[len("webcal://"):]
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "calendar-display"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                text = resp.read().decode("utf-8", errors="replace")
            if "BEGIN:VCALENDAR" not in text:
                raise ValueError("That address did not return a calendar.")
            with self.lock:
                self.text, self.last_ok, self.error = text, time.time(), ""
            CACHE_PATH.write_text(text, encoding="utf-8")
        except Exception as exc:  # keep showing the last good copy
            with self.lock:
                self.error = str(exc)
            print("Calendar refresh failed:", exc, file=sys.stderr)

    def loop(self):
        while True:
            self.refresh()
            time.sleep(max(1, int(self.cfg["refresh_minutes"])) * 60)

    def state(self):
        demo = not self.url()
        with self.lock:
            text, error = self.text, self.error
        if demo:
            text = demo_ics(self.cfg["timezone"])
        events = build_week(text, self.cfg) if text else []
        shown = [{k: e[k] for k in ("day_label", "date_label", "time_label", "title", "detail", "is_today")} for e in events]
        return {"events": shown, "demo": demo,
                "have_calendar": bool(text), "error": error}

    def events(self, days=30, limit=25):
        """The coming appointments as build_week() makes them, or None without a calendar."""
        with self.lock:
            text = self.text
        if not self.url() or not text:
            return None
        return build_week(text, dict(self.cfg, days_ahead=days, max_events=limit))

    def upcoming(self, days=30, limit=25):
        """Appointments for Claude to answer from, as plain sentences."""
        if not self.url():
            return None
        with self.lock:
            text = self.text
        if not text:
            return []
        out = []
        for e in for_claude(self.events(days, 1000) or [], datetime.now(ZoneInfo(self.cfg["timezone"])).date(), limit=limit):
            day = {"TODAY": "Today", "Tomorrow": "Tomorrow"}.get(e["day_label"], e["day_label"])
            when = f"{day}, {e['date_label']}" + ("" if e["time_label"] == "All day" else f" at {e['time_label']}")
            out.append(f"{when}: {e['title']}." + (f" {e['full_detail']}" if e["full_detail"] else ""))
        return out

    def past(self):
        """Appointments that are over, for Claude only. Never shown on a screen."""
        with self.lock:
            text = self.text
        if not self.url() or not text:
            return []
        try:
            return past_for_claude(text, self.cfg)
        except Exception as e:      # an odd old event must never stop an answer
            print("Could not read past appointments:", e)
            return []

    def status(self):
        if not self.url():
            return "Not connected yet. Sample appointments are shown on the calendar screen."
        with self.lock:
            last_ok, error = self.last_ok, self.error
        if error and not last_ok:
            return "Could not read the calendar: " + error
        when = time.strftime("%I:%M %p", time.localtime(last_ok)).lstrip("0") if last_ok else "not yet"
        n = len(self.upcoming() or [])
        msg = f"Connected. Last read at {when}. {n} appointment(s) in the next 30 days."  # setup preview only
        if error:
            msg += " The last check failed, so it is using the last good copy: " + error
        return msg


MUSIC_DIR = HERE / "music"
VOICES_PATH = HERE / "voices.json"   # learned voices; private to this tablet, never in the zip
TZNAME = "America/New_York"           # replaced from config.json at start-up
AUDIO_LOG = HERE / "audio-log.jsonl"  # when audio was sent (never what was said); for the notes page


def log_audio(trigger, seconds, false_alarm):
    entry = {"time": datetime.now(ZoneInfo(TZNAME)).isoformat(timespec="seconds"), "trigger": trigger,
             "seconds": round(seconds, 1), "false_alarm": bool(false_alarm)}
    try:
        with AUDIO_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass


def log_time(text):
    """How long each step took, for server.log. Never what was said. StampedLog adds the time."""
    print(text)


class StampedLog:
    """Puts the date and time in front of every line of server.log, errors included, and writes it at once."""
    lock = threading.Lock()

    def __init__(self, out):
        self.out, self.part = out, threading.local()

    def write(self, text):
        lines = (getattr(self.part, "text", "") + str(text)).split("\n")
        self.part.text = lines.pop()        # not a whole line yet
        if lines:
            stamp = datetime.now(ZoneInfo(TZNAME)).strftime("%m-%d %H:%M:%S ")
            with StampedLog.lock:
                self.out.write("".join(stamp + x + "\n" for x in lines))
                self.out.flush()
        return len(str(text))

    def flush(self):
        self.out.flush()

    def __getattr__(self, name):
        return getattr(self.out, name)


def asked_to_stop(*_):
    print("Server asked to stop.")
    os._exit(143)


DEBUG_AUDIO = HERE / "debug-audio"    # the last few recordings made with ?debug=1; private, never in the zip


def save_debug_audio(wav, trigger, text, keep=5):
    """Only for the debug page: keeps the last recordings, to hear what the microphone picked up."""
    try:
        DEBUG_AUDIO.mkdir(exist_ok=True)
        name = datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "-" + re.sub(r"\W", "", trigger)
        (DEBUG_AUDIO / (name + ".wav")).write_bytes(wav)
        (DEBUG_AUDIO / (name + ".txt")).write_text(text or "", encoding="utf-8")
        for old in sorted(DEBUG_AUDIO.glob("*.wav"))[:-keep]:
            old.unlink()
            old.with_suffix(".txt").unlink(missing_ok=True)
    except OSError as e:
        print("Could not save the debug recording:", e)


def audio_summary(days=7):
    """Per-day counts of audio sent for speech-to-text, newest day first."""
    from collections import OrderedDict
    out = OrderedDict()
    try:
        lines = AUDIO_LOG.read_text(encoding="utf-8").splitlines()[-5000:]
    except OSError:
        lines = []
    for line in reversed(lines):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        day = e["time"][:10]
        if day not in out:
            if len(out) >= days:
                break
            out[day] = {"sent": 0, "false": 0, "button": 0, "peek": 0, "seconds": 0.0}
        d = out[day]
        if e.get("trigger") == "peek":      # a pause check re-sends part of the same question
            d["peek"] += 1
            d["seconds"] += e.get("seconds", 0)
            continue
        d["sent"] += 1
        d["seconds"] += e.get("seconds", 0)
        d["false"] += 1 if e.get("false_alarm") else 0
        d["button"] += 1 if e.get("trigger") == "button" else 0
    return out


def load_voices():
    try:
        return json.loads(VOICES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"voices": []}


def youtube_id(link):
    m = re.search(r"(?:v=|youtu\.be/|/embed/|/shorts/)([A-Za-z0-9_-]{11})", link or "")
    return m.group(1) if m else None


def pick_song(answer):
    """Finds <play song="3"/> or <play song="2,13,14"/> and returns the song to play."""
    m = re.search(r'<play\s+song="([^"]+)"\s*/?>', answer or "")
    if not m:
        return None
    songs = assistant.music_list()
    nums = [int(x) for x in re.findall(r"\d+", m.group(1)) if 1 <= int(x) <= len(songs)]
    if not nums:
        return None
    import random
    title, artist, _, link = songs[random.choice(nums) - 1]
    yt = youtube_id(link)
    if yt:
        return {"title": title, "artist": artist, "youtube": yt}
    name = Path(link).name
    if (MUSIC_DIR / name).is_file():
        return {"title": title, "artist": artist, "file": "/music/" + urllib.parse.quote(name)}
    return {"title": title, "artist": artist, "problem": f'"{link}" is not a YouTube link, and no file '
            f'with that name is in the music folder.'}


RELOAD_FLAG = HERE / "reload-page.flag"   # "touch" this file to ask the display page to reload once


def page_version():
    """Changes whenever a file of the display page changes."""
    h = hashlib.sha256()
    for f in [HERE / "ask.html", *sorted((HERE / "css").glob("*.css")), *sorted((HERE / "js").glob("*.js"))]:
        h.update(f.name.encode() + b"\0" + f.read_bytes())
    return h.hexdigest()[:12]


class Handler(BaseHTTPRequestHandler):
    last_beat = 0.0   # when the display page last said it was alive
    page_running = ""  # what it said then: what it is doing and its version
    last_reload = None  # how the last reload without a tap went
    calendar = None

    def send(self, code, body, ctype, cache="no-store"):
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:      # the page went away, for example because it reloaded
            self.close_connection = True

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/ask", "/ask.html"):
            self.send(200, (HERE / "ask.html").read_bytes(), "text/html; charset=utf-8")
        elif path in ("/calendar", "/index.html"):
            self.send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif path == "/setup":
            self.send(200, setup_page("", self.calendar, self.sheet).encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/notes":
            self.send(200, notes_page().encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/speak":
            text = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("text", [""])[0]
            try:
                resp = assistant.speak_stream(text, self.cfg)
            except Exception as e:
                print("Error on /api/speak :", e)
                return self.send_json(500, {"error": str(e)})
            self.send_response(200)
            self.send_header("Content-Type", resp.headers.get("Content-Type", "audio/mpeg"))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                while True:
                    chunk = resp.read(4096)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                resp.close()
        elif path == "/api/config":
            keys = ["wake_threshold", "wake_confirm_threshold", "wake_word", "show_sending_indicator", "home_seconds", "calendar_seconds", "fade_seconds",
                    "pause_rotation_after_use_seconds", "calendar_hold_seconds",
                    "answer_after_seconds", "patience_seconds", "followup_seconds",
                    "music_wake_threshold", "music_stall_seconds"]
            vals = {k: self.cfg.get(k, DEFAULTS.get(k, 0.5)) for k in keys}
            saved = assistant.load_secrets().get("wake_threshold", "")
            if saved:
                vals["wake_threshold"] = float(saved)
            body = json.dumps({"name": assistant.PROFILE["name"],
                               "family_and": assistant.family_and(),
                               "staff": assistant.PROFILE["staff"],
                               "name_fixes": assistant.PROFILE["name_fixes"],
                               "say_like": assistant.PROFILE["say_like"], **vals}).encode("utf-8")
            self.send(200, body, "application/json")
        elif path in ("/voice-test", "/voice-test.html"):
            self.send(200, (HERE / "voice-test.html").read_bytes(), "text/html; charset=utf-8")
        elif path in ("/wake-test", "/wake-test.html"):
            self.send(200, (HERE / "wake-test.html").read_bytes(), "text/html; charset=utf-8")
        elif path.startswith("/models/") and path.endswith(".onnx") and "/" not in path[8:] and ".." not in path:
            f = HERE / "models" / path[8:]
            if f.is_file():
                self.send(200, f.read_bytes(), "application/octet-stream")
            else:
                self.send(404, b"Not found", "text/plain")
        elif (path.startswith("/css/") and path.endswith(".css") and "/" not in path[5:] and ".." not in path) \
                or (path.startswith("/js/") and path.endswith(".js") and "/" not in path[4:] and ".." not in path):
            folder, name = path[1:].split("/")
            f = HERE / folder / name
            if f.is_file():
                # no-cache: always check for a new copy, so old and new files never mix after an update.
                ctype = "text/css" if folder == "css" else "text/javascript"
                self.send(200, f.read_bytes(), ctype + "; charset=utf-8", "no-cache")
            else:
                self.send(404, b"Not found", "text/plain")
        elif path == "/manifest.json":
            m = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))
            m["name"], m["short_name"] = f"{assistant.PROFILE['name']}'s display", assistant.PROFILE["name"]
            self.send(200, json.dumps(m).encode("utf-8"), "application/manifest+json")
        elif path in ("/icon-192.png", "/icon-512.png"):
            self.send(200, (HERE / path[1:]).read_bytes(), "image/png")
        elif path == "/sw.js":
            # Lets Chrome offer "Install app", and shows "Starting up" while this server is not ready yet.
            self.send(200, (HERE / "sw.js").read_bytes(), "text/javascript", "no-cache")
        elif path.startswith("/music/"):
            name = urllib.parse.unquote(path[7:])
            f = MUSIC_DIR / name
            if "/" not in name and ".." not in name and f.is_file():
                ctype = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".ogg": "audio/ogg",
                         ".wav": "audio/wav"}.get(f.suffix.lower(), "application/octet-stream")
                self.send(200, f.read_bytes(), ctype)
            else:
                self.send(404, b"Not found", "text/plain")
        elif path == "/api/page-version":
            self.send_json(200, {
                "version": page_version(), "auto_reload": self.cfg.get("auto_reload") is True,
                "reload_asked": RELOAD_FLAG.stat().st_mtime if RELOAD_FLAG.exists() else 0,
                "page_running": Handler.page_running, "last_reload": Handler.last_reload,
                "last_seen_seconds": round(time.time() - Handler.last_beat) if Handler.last_beat else None})
        elif path == "/api/voices":
            self.send_json(200, load_voices())
        elif path == "/api/state":
            body = json.dumps(self.calendar.state()).encode("utf-8")
            self.send(200, body, "application/json")
        else:
            self.send(404, b"Not found", "text/plain")

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def send_json(self, code, obj):
        self.send(code, json.dumps(obj).encode("utf-8"), "application/json")

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            if path == "/setup":
                form = urllib.parse.parse_qs(self.body().decode("utf-8"))
                assistant.save_secrets({
                    "deepgram_key": form.get("deepgram_key", [""])[0],
                    "anthropic_key": form.get("anthropic_key", [""])[0],
                    "ics_url": form.get("ics_url", [""])[0],
                    "ntfy_topic": form.get("ntfy_topic", [""])[0],
                    "sheet_url": form.get("sheet_url", [""])[0],
                    "healthcheck_url": form.get("healthcheck_url", [""])[0],
                    "wake_threshold": wake_value(form.get("wake_threshold", [""])[0]),
                })
                if form.get("sheet_url", [""])[0].strip():
                    self.sheet.refresh()           # check the new sheet right away
                if form.get("ics_url", [""])[0].strip():
                    self.calendar.refresh()        # check the new address right away
                self.send(200, setup_page("Saved.", self.calendar, self.sheet).encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/setup/test-notify":
                ok = assistant.notify_phones("test", f"If you can read this, phone notifications from {assistant.PROFILE['name']}'s display work.")
                msg = "Test notification sent. Check your phone." if ok else \
                    "Could not send. Save a channel name first, and check the tablet's internet."
                self.send(200, setup_page(msg, self.calendar, self.sheet).encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/api/log":         # music and screen changes, one line each
                log_time(re.sub(r"[\x00-\x1f\x7f]+", " ", self.body().decode("utf-8", "replace"))[:200])
                self.send_json(200, {"ok": True})
            elif path == "/api/heartbeat":
                Handler.page_running = self.body().decode("utf-8", "replace")[:80]
                Handler.last_beat = time.time()
                self.send_json(200, {"ok": True})
            elif path == "/api/reload-result":
                r = json.loads(self.body() or b"{}")
                Handler.last_reload = {"ok": bool(r.get("ok")), "why": str(r.get("why", ""))[:200],
                                       "time": datetime.now().isoformat(timespec="seconds")}
                print("Page reload:", Handler.last_reload)
                if not r.get("ok"):
                    assistant.notify_phones("display", "The display reloaded after an update and needs one tap "
                                            "on the screen to start again.")
                self.send_json(200, {"ok": True})
            elif path == "/api/power":
                p = json.loads(self.body() or b"{}")
                if p.get("event") == "unplugged":
                    msg = (f"The display's charger seems to be unplugged (battery {p.get('level', '?')}%). "
                           "The screen will turn off when the battery runs out.")
                else:
                    msg = f"The display is charging again (battery {p.get('level', '?')}%)."
                assistant.notify_phones("power", msg)
                self.send_json(200, {"ok": True})
            elif path == "/api/transcribe":
                wav, began = self.body(), time.time()
                try:
                    text = assistant.transcribe(wav, self.cfg)
                    assistant.service_result("The speech-to-text service (Deepgram)", True)
                except Exception as e:
                    told = assistant.service_result("The speech-to-text service (Deepgram)", False, e)
                    print("Error on", path, ":", e)
                    return self.send_json(500, {"error": str(e), "told": told})
                trigger = re.sub(r"\W", "", self.headers.get("X-Trigger") or "unknown")[:20]
                log_time(f"speech-to-text {time.time() - began:.1f} s ({trigger}, {max(0, len(wav) - 44) / 32000:.1f} s of sound)")
                false_alarm = trigger == "maybe" and not re.search(
                    r"\b(claude|cloud|clod|clawed|claud|clyde|jarvis)\b", text or "", re.I)
                log_audio(trigger, max(0, len(wav) - 44) / 32000, false_alarm)
                if self.headers.get("X-Debug"):
                    save_debug_audio(wav, trigger + ("-echo-off" if self.headers["X-Debug"] == "echo-off" else ""), text, keep=12)
                self.send_json(200, {"text": text})
            elif path == "/api/ask":
                req = json.loads(self.body() or b"{}")
                days = int(self.cfg.get("calendar_days_for_answers", 120))
                try:
                    answer = assistant.ask(req.get("history", []), self.cfg,
                                           self.calendar.upcoming(days=days), req.get("playing", ""),
                                           self.calendar.past())
                    assistant.service_result("Claude", True)
                except Exception as e:
                    told = assistant.service_result("Claude", False, e)
                    print("Error on", path, ":", e)
                    backup = None
                    try:      # the time, the date and the next appointment don't need Claude
                        backup = assistant.backup_answer((req.get("history") or [{}])[-1].get("content", ""),
                                                         datetime.now(ZoneInfo(self.cfg["timezone"])),
                                                         self.calendar.events(days=days, limit=40))
                    except Exception as e2:
                        print("No backup answer:", e2)
                    if backup:
                        return self.send_json(200, {"answer": backup, "song": None, "backup": True})
                    return self.send_json(500, {"error": str(e), "told": told})
                song = pick_song(answer)
                if song and song.get("problem"):
                    assistant.add_note("song problem", f'{song["title"]}: {song["problem"]}',
                                       datetime.now(ZoneInfo(self.cfg["timezone"])))
                self.send_json(200, {"answer": answer, "song": song})
            elif path == "/api/timing":     # from the page, once the first words of an answer are heard
                t = json.loads(self.body() or b"{}")
                n = {k: float(t.get(k) or 0) for k in ("pause", "heard", "answered", "voice", "total")}
                log_time(f"ANSWER {n['total']:.1f} s after she stopped talking: waiting for a pause {n['pause']:.1f}, "
                         f"speech-to-text {n['heard']:.1f}, Claude {n['answered']:.1f}, first voice audio {n['voice']:.1f}")
                if "gap" in t:
                    log_time(f"VOICE LAG {float(t['gap'] or 0):.1f} s from answer received to first audio playing"
                             + (" (the tablet's own voice, Deepgram's didn't come)" if t.get("own") else ""))
                self.send_json(200, {"ok": True})
            elif path == "/api/voices":
                v = json.loads(self.body() or b"{}")
                name = str(v.get("name", "Voice"))[:40]
                temps = [[float(x) for x in t][:384] for t in v.get("templates", [])][:20]
                data = load_voices()
                data["voices"] = [x for x in data["voices"] if x.get("name") != name]
                data["voices"].append({"name": name, "threshold": float(v.get("threshold", 0.8)),
                                       "templates": temps})
                VOICES_PATH.write_text(json.dumps(data), encoding="utf-8")
                self.send_json(200, {"ok": True, "voices": [x["name"] for x in data["voices"]]})
            elif path == "/api/voices/delete":
                name = json.loads(self.body() or b"{}").get("name")
                data = load_voices()
                data["voices"] = [x for x in data["voices"] if name and x.get("name") != name]
                VOICES_PATH.write_text(json.dumps(data), encoding="utf-8")
                self.send_json(200, {"ok": True})
            elif path == "/api/song-problem":
                info = json.loads(self.body() or b"{}")
                assistant.add_note("song problem", f'{info.get("title", "A song")} would not play on the '
                                   f'tablet ({info.get("why", "unknown reason")}). Try a different link '
                                   f'on the Music tab.', datetime.now(ZoneInfo(self.cfg["timezone"])))
                self.send_json(200, {"ok": True})
            elif path == "/api/speak":
                req = json.loads(self.body() or b"{}")
                began = time.time()
                audio, ctype = assistant.speak(req.get("text", ""), self.cfg)
                log_time(f"voice {time.time() - began:.1f} s")
                self.send(200, audio, ctype)
            else:
                self.send(404, b"Not found", "text/plain")
        except Exception as e:  # report problems to the page instead of crashing
            print("Error on", path, ":", e)
            self.send_json(500, {"error": str(e)})

    def log_message(self, *args):
        pass


PAGE_STYLE = """<style>
html,body{touch-action:pan-x pan-y}
body{font-family:system-ui,sans-serif;background:#faf7f2;color:#1d1d1d;margin:0;padding:4vh 5vw;font-size:2.6vh}
h1{font-size:4vh} label{display:block;margin-top:3vh;font-weight:700}
input{width:100%;font-size:2.6vh;padding:1.2vh;border-radius:1vh;border:1px solid #bbb;box-sizing:border-box}
button{margin-top:3vh;font-size:3vh;padding:1.5vh 5vw;border:none;border-radius:1.5vh;background:#1f5f8b;color:#fff}
.ok{color:#1b7a3a;font-weight:700} table{border-collapse:collapse;width:100%} td{padding:1vh;border-bottom:1px solid #ddd;vertical-align:top}
a{color:#1f5f8b}
</style>"""


def wake_value(v):
    """A sensitivity from the setup page, kept between 0.1 and 0.9."""
    try:
        return str(min(0.9, max(0.1, round(float(v), 2)))) if v.strip() else ""
    except ValueError:
        return ""


def setup_page(message="", calendar=None, answer_sheet=None):
    st = assistant.secrets_status()
    msg = f'<p class="ok">{html.escape(message)}</p>' if message else ""
    cal_status = html.escape(calendar.status()) if calendar else ""
    sheet_status = html.escape(answer_sheet.status()) if answer_sheet else ""
    money = "<br>".join(html.escape(x) for x in assistant.money_status(datetime.now(ZoneInfo(TZNAME)).date()))
    preview = ""
    if calendar and calendar.url():
        items = calendar.upcoming() or []
        preview = "<ul>" + "".join(f"<li>{html.escape(x)}</li>" for x in items[:8]) + "</ul>" if items else ""
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no"><title>Setup</title>{PAGE_STYLE}</head><body>
<h1>Display setup</h1>{msg}
<p>Paste each key once. It is saved on this tablet only. Leave a box empty to keep the key already saved.</p>
<form method="post" action="/setup" autocomplete="off">
<label>Deepgram API key ({st['deepgram']})</label><input name="deepgram_key" type="password">
<label>Claude API key ({st['anthropic']})</label><input name="anthropic_key" type="password">
<label>Google Calendar secret address in iCal format ({st['calendar']})</label><input name="ics_url" type="password">
<label>Answer sheet link, from Google Sheets ({"saved" if assistant.load_secrets().get("sheet_url") else "not set"})</label><input name="sheet_url" type="password">
<label>Phone notification channel (ntfy)</label>
<input name="ntfy_topic" type="text" value="{html.escape(st['ntfy_topic'] or assistant.suggested_topic())}">
<p style="font-size:2.2vh">{"Saved." if st['ntfy_topic'] else "Not saved yet. A random name is filled in for you; tap Save to keep it."}
Subscribe to this exact name in the ntfy app on each family member's phone.</p>
<label>Healthchecks.io ping link, optional ({"saved" if assistant.load_secrets().get("healthcheck_url") else "not set"})</label>
<input name="healthcheck_url" type="password" placeholder="https://hc-ping.com/...">
<p style="font-size:2.2vh">The display checks in every 5 minutes while it is running. Healthchecks.io alerts you if the check-ins stop.</p>
<label>Wake word sensitivity (now {html.escape(str(assistant.load_secrets().get("wake_threshold") or "0.5"))})</label>
<input name="wake_threshold" type="text" inputmode="decimal" placeholder="0.5">
<p style="font-size:2.2vh">Lower wakes more easily, like 0.35. Higher wakes less often, like 0.6. Open the display
with <b>localhost:8080/?debug=1</b> to see how each "Hey Claude" scores. Reload the display after saving.</p>
<button type="submit">Save</button></form>
<p style="font-size:2.4vh">To teach the display someone's voice, open <b>localhost:8080/?enroll=1</b>.</p>
<form method="post" action="/setup/test-notify"><button type="submit">Send a test notification</button></form>
<h1 style="margin-top:5vh">Credit</h1><p>{money}</p>
<h1 style="margin-top:5vh">Answer sheet</h1><p>{sheet_status}</p>
<h1 style="margin-top:5vh">Calendar</h1><p>{cal_status}</p>{preview}
<p style="margin-top:5vh"><a href="/">Go to the display</a> &nbsp; <a href="/notes">Notes for the family</a></p>
</body></html>"""


def notes_page():
    rows = []
    for n in assistant.read_notes():
        kind = n.get("kind", "")
        label = "She asked" if kind == "question" else kind.capitalize()
        rows.append(f"<tr><td>{html.escape(n.get('time','').replace('T',' '))}</td>"
                    f"<td><b>{html.escape(label)}</b></td><td>{html.escape(n.get('note',''))}</td></tr>")
    table = "".join(rows) or "<tr><td>Nothing yet.</td></tr>"
    audio_rows = "".join(f"<tr><td>{d}</td><td>{v['sent']}</td><td>{v['false']}</td><td>{v['button']}</td>"
                         f"<td>{v.get('peek', 0)}</td><td>{round(v['seconds'])}</td></tr>" for d, v in audio_summary().items()) \
        or "<tr><td colspan=6>Nothing sent yet.</td></tr>"
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no"><title>Notes</title>{PAGE_STYLE}</head><body>
<h1>Notes for the family</h1>
<p>Every question she asked, newest first, plus anything Claude flagged for you: questions with no answer on file, things she is out of, and health concerns.</p>
<table>{table}</table>
<h2>Audio sent for speech-to-text</h2>
<p>How many times a recording was sent to the speech-to-text service each day. "False alarms" were
soft wake-ups where it turned out nobody said "Hey Claude"; those recordings went no further.
"Pause checks" were the start of a question re-sent when she paused, to tell whether she had finished.
What was said is never saved here.</p>
<table><tr><td><b>Day</b></td><td><b>Times sent</b></td><td><b>False alarms</b></td><td><b>Button presses</b></td><td><b>Pause checks</b></td><td><b>Total seconds</b></td></tr>
{audio_rows}</table>
<p><a href="/">Back to the display</a></p></body></html>"""


def background_jobs():
    """Every 2 minutes: retry failed notifications. Every 5 minutes: check in with
    Healthchecks.io, but only if the display page itself said it was alive recently."""
    n = 0
    while True:
        time.sleep(120)
        n += 1
        try:
            assistant.retry_pending()
        except Exception as e:
            print("Retrying notifications failed:", e)
        if n % 720 == 1:                   # soon after starting, then once a day
            assistant.check_deepgram_balance(Handler.cfg)
        url = assistant.load_secrets().get("healthcheck_url", "").strip()
        if url and n % 2 == 0 and time.time() - Handler.last_beat < 180:
            try:
                urllib.request.urlopen(url, timeout=15).read()
            except Exception as e:
                print("Healthchecks check-in failed:", e)


def main():
    sys.stdout, sys.stderr = StampedLog(sys.stdout), StampedLog(sys.stderr)
    signal.signal(signal.SIGTERM, asked_to_stop)
    cfg = load_config()
    global TZNAME
    TZNAME = cfg.get("timezone", TZNAME)
    assistant.configure(cfg)
    assistant.SPEND_PATH = HERE / "spend.json"   # private to this tablet, never in the zip
    cal = Calendar(cfg)
    Handler.calendar = cal
    Handler.cfg = cfg
    answer_sheet = sheet.Sheet(lambda: assistant.load_secrets().get("sheet_url", ""))
    assistant.SHEET = answer_sheet
    Handler.sheet = answer_sheet
    threading.Thread(target=answer_sheet.loop, daemon=True).start()
    threading.Thread(target=background_jobs, daemon=True).start()
    threading.Thread(target=weather.loop, args=(cfg,), daemon=True).start()
    threading.Thread(target=cal.loop, daemon=True).start()
    port = int(cfg["port"])
    print(f"Display running at http://localhost:{port}  (setup: /setup, notes: /notes)")
    if cal.url():
        print("Calendar connected (address saved at /setup).")
    else:
        print("No calendar address set yet, so sample appointments are shown.")
    ThreadingHTTPServer.request_queue_size = 128   # the default, 5, turns connections away when a page loads
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
