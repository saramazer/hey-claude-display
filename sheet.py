"""Reads the family's answer sheet from Google Sheets.

The sheet is shared as "Anyone with the link can view". The tablet downloads
it as an .xlsx every few minutes and keeps the last good copy in
sheet_cache.json, so answers keep working if the internet drops.
Uses only the Python standard library.
"""
import io
import json
import re
import time
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE_PATH = HERE / "sheet_cache.json"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "p": "http://schemas.openxmlformats.org/package/2006/relationships"}

TABS = {  # tab name -> columns to read, in the order the app expects
    "Answers": ["Topic", "She might ask", "Claude answers", "Status", "Temporary until"],
    "Regular schedule": ["Event", "Usual time", "Who", "What Claude should know"],
    "Medicine by time": ["She might ask", "If the time is", "Claude answers"],
    "Rules for Claude": ["Rule", "Why"],
}
OPTIONAL_TABS = {  # read when present; the app works without them
    "Music": ["Song", "Artist", "She might ask for it as", "YouTube link or file name", "Status"],
}


def sheet_id(url):
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", url or "")
    return m.group(1) if m else None


def _col(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_xlsx(data):
    """Returns {tab name: [rows as lists of strings or numbers]}."""
    z = zipfile.ZipFile(io.BytesIO(data))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])))
    rels = {r.get("Id"): r.get("Target") for r in
            ET.fromstring(z.read("xl/_rels/workbook.xml.rels")).findall("p:Relationship", NS)}
    out = {}
    for sh in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", NS):
        target = rels[sh.get("{%s}id" % NS["r"])].lstrip("/")
        path = target if target.startswith("xl/") else "xl/" + target
        rows = []
        for row in ET.fromstring(z.read(path)).iter("{%s}row" % NS["m"]):
            vals = {}
            for c in row.findall("m:c", NS):
                t, v = c.get("t"), c.find("m:v", NS)
                if t == "s" and v is not None:
                    val = shared[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter("{%s}t" % NS["m"]))
                elif v is not None:
                    try:
                        val = float(v.text)
                    except ValueError:
                        val = v.text
                else:
                    continue
                vals[_col(c.get("r"))] = val
            if vals:
                rows.append([vals.get(i, "") for i in range(max(vals) + 1)])
        out[sh.get("name")] = rows
    return out


def to_date(v):
    """A 'Temporary until' cell: a spreadsheet date number, 2026-12-14 or 12/14/2026."""
    if v in ("", None):
        return None
    if isinstance(v, float):
        return (date(1899, 12, 30) + timedelta(days=int(v))).isoformat()
    s = str(v).strip()
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", s)
    if m:
        y = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        return date(y, int(m[1]), int(m[2])).isoformat()
    return None


def text(v):
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else str(v)
    return str(v or "").strip()


def convert(tabs):
    """Turns the sheet into the same shape as answers.json."""
    def pick(name, optional=False):
        rows = tabs.get(name)
        if not rows:
            if optional:
                return []
            raise ValueError(f'The sheet has no tab named "{name}".')
        header = [text(h).lower() for h in rows[0]]
        idx = []
        for want in (OPTIONAL_TABS if optional else TABS)[name]:
            if want.lower() not in header:
                raise ValueError(f'The "{name}" tab has no column named "{want}".')
            idx.append(header.index(want.lower()))
        return [[r[i] if i < len(r) else "" for i in idx] for r in rows[1:]]

    answers = []
    for topic, q, a, status, until in pick("Answers"):
        if not text(a) or (text(status) and text(status).lower() != "ready"):
            continue           # blank, or still "Needs your answer"
        answers.append([text(topic), text(q), text(a), to_date(until)])
    schedule = [[text(x) for x in r] for r in pick("Regular schedule") if text(r[0])]
    medicine = [[text(x) for x in r] for r in pick("Medicine by time") if text(r[0]) and text(r[2])]
    rules = [[text(x) for x in r] for r in pick("Rules for Claude") if text(r[0])]
    music = []
    for song, artist, names, link, status in pick("Music", optional=True):
        if text(song) and text(link) and (not text(status) or text(status).lower() == "ready"):
            music.append([text(song), text(artist), text(names), text(link)])
    return {"source": "Google Sheet", "answers": answers, "schedule": schedule,
            "medicine": medicine, "rules": rules, "music": music}


class Sheet:
    def __init__(self, get_url):
        self.get_url = get_url        # function returning the saved sheet link
        self.last_ok = None
        self.error = ""
        self.data = None
        if CACHE_PATH.exists():
            try:
                self.data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            except ValueError:
                pass

    def refresh(self):
        sid = sheet_id(self.get_url())
        if not sid:
            return
        try:
            url = f"https://docs.google.com/spreadsheets/d/{sid}/export?format=xlsx"
            req = urllib.request.Request(url, headers={"User-Agent": "memory-display"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
            if not raw.startswith(b"PK"):
                raise ValueError("Google didn't send the sheet. Check that it is shared "
                                 "as 'Anyone with the link can view'.")
            data = convert(read_xlsx(raw))
            self.data, self.last_ok, self.error = data, time.time(), ""
            CACHE_PATH.write_text(json.dumps(data, indent=1), encoding="utf-8")
        except Exception as e:      # keep using the last good copy
            self.error = str(e)
            print("Answer sheet refresh failed:", e)

    def loop(self, minutes=5):
        while True:
            self.refresh()
            time.sleep(minutes * 60)

    def status(self):
        if not sheet_id(self.get_url()):
            return "Not connected. Using the copy of the answers that came with the app."
        if self.error and not self.last_ok:
            extra = " Using the last good copy." if self.data else " Using the copy that came with the app."
            return "Could not read the sheet: " + self.error + extra
        when = time.strftime("%I:%M %p", time.localtime(self.last_ok)).lstrip("0") if self.last_ok else "not yet"
        n = len(self.data["answers"]) if self.data else 0
        songs = len(self.data.get("music", [])) if self.data else 0
        msg = f"Connected. Last read at {when}. {n} ready answers, {songs} songs."
        if self.error:
            msg += " The last check failed, so it is using the last good copy: " + self.error
        return msg
