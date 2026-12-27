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
- **Waits through pauses:** if a question sounds unfinished ("When is my..."), it
  gives the person more time before answering.
- **Tells the local weather** (optional, no key needed).
- **Designed for dementia:** short, warm answers; no "you already asked";
  numbers read one digit at a time; high-contrast screens.

## What you need

- An Android tablet. Built and tested on a Samsung Galaxy Tab A11+.
- A browser: Chrome (free) to set up and test. For everyday use we recommend the
  **Fully Kiosk Browser** app, which needs a paid license (see below).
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
5. Open **localhost:8080**, tap to start, and allow the microphone. Ask it a question
   to make sure everything works.
6. Tablet settings: turn on Developer options > **Stay awake**, mute
   Notifications volume, and give Termux "Acquire wakelock" from its
   notification.

To update later, put the new zip in Downloads and run
`sh ~/hey-claude-display/update.sh`.

### Choose how to run it every day

The display is the same page either way, and there is nothing to change in the code.

**Recommended: Fully Kiosk Browser.** It fills the screen, can start by itself, and can
keep the tablet locked to the display.

1. Install Fully Kiosk Browser from Google Play or fully-kiosk.com. The microphone and
   kiosk mode are "PLUS" features: free to try, then a one-time license for each tablet
   ($10.99 plus tax in December 2026). Test the display with the trial before you buy.
2. Set the Start URL to `http://localhost:8080/?autostart=1`, which skips "Tap to start".
3. In its web content settings, turn on **Enable Microphone Access**, **Autoplay Audio** and
   **Autoplay Videos**. Allow the microphone if Android asks.
4. Close the display in Chrome, so two copies don't both listen and answer.
5. Try "Hey Claude", an answer and a song. Fully doesn't share Chrome's YouTube sign-in, so
   songs from YouTube may have ads.

**Free: stay in Chrome.** Everything works. Someone has to tap "Tap to start" after the
tablet restarts or the page reloads. Chrome's menu can also add the page to the home screen
as an app.

After an update, reload the page in whichever one you use.

### Keep it running without visits

- **Start on boot:** install **Termux:Boot** from F-Droid, open it once, then run
  `mkdir -p ~/.termux/boot && cp ~/hey-claude-display/termux-boot/start-display ~/.termux/boot/`.
  Also exempt Termux from battery optimization (Settings > Apps > Termux > Battery > Unrestricted).
- **Crash restart:** `start.sh` restarts the server if it ever stops on its own.
- **Alerts:** the family's phones are notified if the charger is unplugged for more than a
  minute, or if Claude or the speech-to-text service keeps failing. Notifications that
  can't be sent are retried for up to a day.
- **Healthchecks.io (optional):** paste a ping link on /setup. The display checks in every
  5 minutes while the page is running, and Healthchecks.io alerts you if it goes silent
  (set the period to 5 minutes and the grace time to 10).
- **Remote fixes:** Tailscale plus SSH in Termux (`pkg install openssh`, key login only)
  lets the family update or restart it from home.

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
| `wake_word` | `true` to wake on "Hey Claude"; `false` for button only, so no audio is sent unless the button is pressed |
| `show_sending_indicator` | Shows a small "Sending" light in the corner whenever audio is recorded and sent |
| `wake_confirm_threshold` | The soft wake level (default 0.15). Lower catches more attempts but sends more short clips |
| `answer_after_seconds` | How long to wait after a question that sounds finished (default 1) |
| `patience_seconds` | How long to wait after one that sounds unfinished (default 3). Raise it if the person needs more time |
| `weather_latitude`, `weather_longitude` | Optional. Turns on local weather. A town-level location is enough |

Screen timing (`rotate_seconds`, `pause_rotation_after_use_seconds`,
`calendar_hold_seconds`) and wake word levels (`wake_threshold`,
`wake_confirm_threshold`) have sensible defaults in `server.py`.

## What's in this folder

| File | What it does |
| --- | --- |
| `ask.html` | The main display page: the layout of each screen |
| `css/display.css` | Colors, sizes and fonts for the main page |
| `js/config.js` | Settings, name fixes and pronunciations |
| `js/screens.js` | Switching screens, taking turns, the calendar screen |
| `js/wake.js` | Hearing "Hey Claude" |
| `js/voices.js` | Learned voices and the "learn a voice" screen |
| `js/speech.js` | Speaking the answers |
| `js/music.js` | Playing songs |
| `js/mic.js` | The microphone, recording a question, pause checks |
| `js/ask.js` | Sending questions, showing answers, follow-ups, "stop" |
| `js/health.js` | Check-ins and unplugged alerts |
| `js/app.js` | Start-up, taps and keys, timers. Must load last |
| `server.py` | The small web server on the tablet, plus /setup and /notes |
| `assistant.py` | Talks to Claude, Deepgram and ntfy |
| `sheet.py`, `weather.py` | Read the Google Sheet and the local weather |
| `index.html` | A calendar-only page at /calendar |
| `wake-test.html`, `voice-test.html` | Test pages for the wake word and the voice |
| `config.json`, `answers.json` | Personal settings and sample answers |
| `start.sh`, `update.sh`, `get-models.sh` | Start, update, and download the wake word helper models |

The `js` files are plain scripts that share variables, so `ask.html` must keep loading
them in the same order. There is no build step.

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

Open **localhost:8080/?debug=1** to see wake word scores and how long each answer
took, and adjust the sensitivity on /setup.

**Teaching it a voice.** The wake word model was trained on computer voices,
so it can miss a particular person, especially an older voice. Open
**localhost:8080/?enroll=1**, type the person's name, and have them say
"Hey Claude" about 8 times, tapping Record before each. The display then
also wakes on that voice, still double-checked by the speech-to-text. Add as
many people as you like. Learned voices are saved only on the tablet, in
`voices.json`.

## What leaves the tablet

- **While waiting:** nothing. The wake word runs on the tablet itself.
- **When it thinks it heard "Hey Claude"** (or a learned voice), or when the button is pressed:
  about one second before that moment plus what follows, until about one to three seconds of
  silence (20 seconds at most), is sent to **Deepgram** to be turned into text.
- **Pause checks:** when the person pauses, the question so far is sent to **Deepgram** to tell
  whether they have finished. If they keep talking, the longer recording is sent again.
- **Soft wakes:** a weaker match is sent too, but only to check it. If Deepgram doesn't hear
  "Claude" or something close to it (like "Hey" and one other word), the recording goes no
  further: it is not sent to Claude, not saved, and
  nobody is notified. Lowering `wake_confirm_threshold` catches more real attempts but
  sends more of these short checks.
- **The question's text** (not the audio) goes to **Claude** for an answer, together with the
  family's sheet and the next few months of the calendar.
- **The answer's text** goes to **Deepgram** to be spoken aloud.
- **Notifications** go through **ntfy** to the family's phones.
- **Weather (only if you turn it on):** the latitude and longitude in `config.json`, rounded to
  two decimals, go to **Open-Meteo**. Nothing about the person or the question is sent.

**See it happen:** with `show_sending_indicator` on, a small "Sending" light shows in the
corner whenever audio is being recorded or sent. The notes page (localhost:8080/notes)
counts how many times audio was sent each day and how many were false alarms. It never
records what was said.

**Want the strictest privacy?** Set `wake_word` to `false` and use the USB button. Then audio
is sent only when someone presses it.

Check your Deepgram account's data settings too, so audio isn't kept to improve its models.

## Privacy notes

- Keys, the calendar address and the sheet link are saved only in
  `secrets.json` on the tablet. It is in `.gitignore`; never commit it.
- The server listens only on the tablet itself (127.0.0.1).
- Treat the calendar's secret address and the ntfy channel name like
  passwords. Anyone with them can read the calendar or the notifications.
- Recorded questions are sent to Deepgram for transcription and to Claude
  for answers.
