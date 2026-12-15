# Hey Claude memory display

A talking kitchen display for someone living with memory loss. It runs on an
inexpensive Android tablet. The person says "Hey Claude" (or presses a big
USB button) and asks a question, like "When is my hair appointment?" or
"Where is my watch charger?" The answer is spoken in a natural voice and
shown in very large type.

![The display on the kitchen counter](photos/display-counter.jpeg)

![The calendar screen](photos/calendar-screen.jpeg)

Answers come only from what the family writes in a Google Sheet and from a
Google Calendar. When the display doesn't know something, it says it will ask
the family and sends their phones a notification.

This is a personal family project, shared as-is. It is not an Anthropic
product and is not affiliated with or endorsed by Anthropic.

## What it does

- **Answers questions** from a family-written Google Sheet, using Claude.
- **Shows the calendar:** the "Ask me anything" screen and a large-print
  calendar screen take turns, with a slow fade.
- **Notifies the family** (via the free ntfy app) when it can't answer, when
  something is missing, or when there may be a health concern.
- **Plays the person's favorite songs** from a Music tab in the sheet.
- **Understands follow-up questions** without the wake word for a few seconds.
- **Designed for dementia:** short, warm answers; no "you already asked";
  numbers read one digit at a time; high-contrast screens.

## What you need

- An Android tablet. Built and tested on a Samsung Galaxy Tab A11+.
- A tablet stand and a 25W USB-C charger. The screen stays on only while charging.
- Optional: a big USB "button" that acts as a keyboard key, plus a USB-C
  OTG adapter **with PD charging pass-through**, so the tablet can charge
  and use the button at the same time.
- Accounts and keys, all entered on the tablet's /setup page, never in code:
  - A **Claude API key** from the Claude Console (console.anthropic.com).
  - A **Deepgram API key**, for speech-to-text and the voice.
  - A Google Calendar's **secret address in iCal format** (Calendar
    settings, "Integrate calendar").
  - A **Google Sheet** shared as "Anyone with the link can view" (see below).
  - The **ntfy** app on each family member's phone.

## Install on the tablet

1. Install **Termux** from F-Droid (the Play Store version is out of date).
2. In Termux, run:
   ```
   pkg install python unzip
   termux-setup-storage
   pip install tzdata
   ```
3. Put this folder's zip in the tablet's Downloads, then:
   ```
   cd ~ && unzip -o storage/downloads/hey-claude-display*.zip
   sh ~/hey-claude-display/get-models.sh
   sh ~/hey-claude-display/start.sh
   ```
   `get-models.sh` downloads the free openWakeWord helper models.
4. In Chrome, open **localhost:8080/setup** and paste in your keys, the
   calendar address and the sheet link. Copy the ntfy channel name shown
   there into the ntfy app on each family phone.
5. Open **localhost:8080**, tap to start, and allow the microphone.
6. Tablet settings: turn on Developer options > **Stay awake**, mute
   Notifications volume, and give Termux "Acquire wakelock" from its
   notification.

To update later, put the new zip in Downloads and run
`sh ~/hey-claude-display/update.sh`.

## Personalize it (config.json)

Everything personal lives in `config.json`, not in the code:

| Setting | What it's for |
| --- | --- |
| `name` | The person's name, shown on screen |
| `about` | One or two sentences about them and where they live |
| `family` | Who gets notified and who the display says it will ask |
| `staff` | Who handles daily care, like "the Maple Grove staff" |
| `keyterms` | Names the speech-to-text should spell right |
| `name_fixes` | Spelling fixes for what was heard, like `{"Jon": "John"}` |
| `say_like` | How the voice should pronounce a word, like `{"Nguyen": "Win"}` |
| `timezone` | Their time zone |

Screen timing (`rotate_seconds`, `pause_rotation_after_use_seconds`,
`calendar_hold_seconds`) and wake word levels (`wake_threshold`,
`wake_confirm_threshold`) have sensible defaults in `server.py`.

## The Google Sheet

Make a Google Sheet with these tabs. The column names must match.

| Tab | Columns |
| --- | --- |
| Answers | Topic, She might ask, Claude answers, Status, Notes for family, Temporary until |
| Regular schedule | Event, Usual time, Who, What Claude should know |
| Medicine by time | She might ask, If the time is, Claude answers |
| Rules for Claude | Rule, Why |
| Music (optional) | Song, Artist, She might ask for it as, YouTube link or file name, Status |

- Rows with Status "Ready" (or blank) are used. Any other status hides a row.
- "Temporary until" (a date) makes a row disappear after that day.
- The tablet re-reads the sheet every 5 minutes, so family members can add
  answers from anywhere.
- `answers.json` holds sample answers used only when no sheet is connected.

## Wake word

The wake word runs on the tablet with openWakeWord in the browser, so no audio
is streamed anywhere until it hears "Hey Claude" (or the button is pressed).
`models/hey_claude.onnx` is a custom model trained with openWakeWord's Colab
notebook. A soft match is double-checked by the speech-to-text, which makes
the first "Hey Claude" register without letting the TV wake the display.

Open **localhost:8080/?debug=1** to see wake word scores, and adjust the
sensitivity on /setup.

## Privacy notes

- Keys, the calendar address and the sheet link are saved only in
  `secrets.json` on the tablet. It is in `.gitignore`; never commit it.
- The server listens only on the tablet itself (127.0.0.1).
- Treat the calendar's secret address and the ntfy channel name like
  passwords. Anyone with them can read the calendar or the notifications.
- Recorded questions are sent to Deepgram for transcription and to Claude
  for answers.
