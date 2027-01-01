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
- The **Chrome** browser (free).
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

### Run it every day in Chrome

Open **localhost:8080** in Chrome and tap "Tap to start". Chrome's menu can also add the page
to the home screen as an app. Someone has to tap "Tap to start" again after the tablet restarts
or the page reloads. After an update, reload the page. Keep only one copy open, so two don't both
listen and answer.

**Chrome or a kiosk app?** We use Chrome. We also tried Fully Kiosk Browser, but "Hey Claude" was
recognized less reliably on our tablet, so we went back. Yours may differ.

### Keep it running without visits

- **Start on boot:** install **Termux:Boot** from F-Droid, open it once, then run
  `mkdir -p ~/.termux/boot && cp ~/hey-claude-display/termux-boot/start-display ~/.termux/boot/`.
  Also exempt Termux from battery optimization (Settings > Apps > Termux > Battery > Unrestricted).
- **Crash restart:** `start.sh` restarts the server if it ever stops on its own.
- **Alerts:** the family's phones are notified if the charger is unplugged for more than a
  minute, or if Claude or the speech-to-text service keeps failing. Notifications that
  can't be sent are retried for up to a day.
- **Healthchecks.io (optional):** paste a ping link on /setup. The display checks in every
  5 minutes while a screen is really showing and its clock is right, and Healthchecks.io alerts you if
  it goes silent (set the period to 5 minutes and the grace time to 10).
- **Remote fixes:** Tailscale plus SSH in Termux (`pkg install openssh`, key login only)
  lets the family update or restart it from home.

### If the screen goes black or the music won't stop

- **Music:** a tap or the button always stops a song. A song that doesn't move for 10 seconds is stopped too.
- **Blank screen:** the page checks itself every 30 seconds and goes back to the main screen if nothing is
  showing. It can't tell when Chrome says it is drawing but the screen is black. If that happens, go to the
  tablet's home screen and open the display again.
- **Zoomed in:** the pages block pinch and double-tap zoom. Android's Magnification (Settings > Accessibility) and Chrome's
  "Force enable zoom" can still zoom, so turn both off.
- **Stray touches:** Android's app pinning (screen pinning) keeps a touch from leaving the display. It turns
  off when the tablet restarts.
- **`server.log`** has the date and time of each song start and stop, screen change and blank screen fix.
  Song titles are in it, but never what was said.

### How long the voice takes

The answer shows on the screen as soon as it arrives. The voice starts when the first sentence's recording
is ready, while the others load. Each answer adds a line like `VOICE LAG 1.2 s from answer received to first
audio playing` to `server.log`.

Spoken numbers are not checked before they play, because that added seconds to each answer. The voice can
now and then get a number wrong. The screen shows the number as it was written.

### After the tablet restarts

Termux:Boot starts the server, which can take a minute. Open the display: it says "Starting up" until the
server is ready, then opens by itself. Tap once to start. (Chrome needs to have opened the display at least
once before for this screen to work.)

- **Don't set a screen lock PIN.** Someone would have to type it after every restart, and the server may
  not start until they do.
- **If you use Tailscale to reach the tablet,** it may not reconnect after a restart, and Always-on VPN asked
  for a PIN on our tablet. Instead, add this to a script in `~/.termux/boot/`. It worked on our tablet:

  ```sh
  (
    for wait in 20 40 60 120; do
      sleep $wait
      am broadcast -a com.tailscale.ipn.CONNECT_VPN -n com.tailscale.ipn/.IPNReceiver
    done
  ) > "$HOME/tailscale-start.log" 2>&1 &
  ```

  Keep copies of old scripts outside that folder, because everything in it runs at start-up.

### When a service is down or out of credit

Claude and Deepgram are prepaid, and the display can't answer questions when either one runs out.

- **Turn on auto-reload** on the Claude Console's Billing page. It is the best protection: Claude has no way
  for a program to look up the credit that is left. Some Claude plans include monthly API credits you can claim.
- **On the screen:** a calm message with no error text. It says the family knows only if the phone
  notification really went out.
- **Without Claude,** it still answers the time, the date, the next appointment, and what is on the
  calendar today or tomorrow.
- **On your phone:** a plain message, sent right away if the credit has run out or a key is refused.
- **Low Deepgram credit:** checked once a day, with a notification below `deepgram_low_balance` dollars (10).
  The key needs the `billing:read` permission, which Admin keys have. An Admin key can do more than a
  normal one, so keep it only on the tablet. Without it, the display works but can't warn you.
- **Unusually costly day:** the display estimates what its own questions cost and notifies you once above
  `claude_daily_alert` dollars (5, or 0 for never). The estimate uses the prices listed in `assistant.py`.

The setup page (`localhost:8080/setup`) shows both amounts under Credit.

**Testing with real questions spends the same credit.** Check the balance after a lot of testing.

### Reload without a tap (experimental)

An update to the page normally needs someone to reload it and tap "Tap to start". The page can also
reload and start by itself, if Chrome allows sound and the microphone without a tap. Open it from the
home screen icon and set the microphone to "Allow" first.

- **Once, when you ask:** run `touch ~/hey-claude-display/reload-page.flag` on the tablet. The page
  reloads when nobody has used it for 2 minutes.
- **After every update:** set `auto_reload` to `true` in `config.json` and restart the server.
- **How it went:** `curl -s localhost:8080/api/page-version`.

It is off by default, and new. On our tablet, one early try was followed by a black screen. We didn't
find out why, but the page now checks every minute that the screen is being kept on, and five reloads
in a row have worked since. Try a few with someone at the tablet before you turn on `auto_reload`. We
haven't yet tried a reload many hours after the last touch. If Chrome blocks the start, the page shows
"Tap to start" and the family is notified.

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
| `followup_seconds` | How long to listen for a follow-up after an answer, without the wake word (default 4). `0` turns it off |
| `home_seconds`, `calendar_seconds` | The two screens take turns: how long the main screen shows (default 30) and the calendar (default 60) |
| `calendar_hold_seconds` | The least time the calendar stays up when the person asks for it (default 45). It normally gets its full `calendar_seconds` |
| `music_wake_threshold` | The soft wake level while a song plays (default 0.25). Higher, so singing along doesn't wake it |
| `music_stall_seconds` | Stop a song that hasn't moved for this long (default 10) |
| `calendar_past_days` | How far back it looks for "When did I last see ...?" (default 365). `0` turns it off |
| `auto_reload` | Experimental, default `false`. `true` lets the page reload itself after an update. See "Reload without a tap" |
| `weather_latitude`, `weather_longitude` | Optional. Turns on local weather. A town-level location is enough |

Screen timing (`pause_rotation_after_use_seconds`) and wake word levels (`wake_threshold`,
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
| `js/reload.js` | Reloading after an update without a tap (experimental, off) |
| `js/app.js` | Start-up, taps and keys, timers. Must load last |
| `server.py` | The small web server on the tablet, plus /setup and /notes |
| `assistant.py` | Talks to Claude, Deepgram and ntfy |
| `sw.js` | Shows "Starting up" while the server isn't ready |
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

The debug page also saves its last 12 recordings, with what was heard, in `debug-audio` on the tablet,
so you can check what the microphone picked up. The normal page never saves recordings. Delete the folder
when you're done.

**When a word keeps coming out wrong,** add the wrong phrase to `name_fixes` in `config.json`. Our tablet's
microphone goes silent between words, which can clip soft sounds, so "hair appointment" was heard as "care
appointment". `"care appointment": "hair appointment"` fixed it. Pick phrases the person would never really
say: that one would also change "primary care appointment". Reload the page afterward.

**Comparing without echo cancellation:** open **localhost:8080/?debug=1&echo=off**. Echo cancellation
removes the tablet's own voice and music from the microphone. In a short test on our tablet, words came
through a little clearer without it, but "Hey Claude, stop" took three tries over a song, so the normal
page keeps it on.

### "When did I last see ...?"

The display looks back a year in the calendar, so a visit only has to be written down once. Put the doctor's
name in the title. Claude gets up to 15 past appointments, each title once with its latest date. Left out are
hair, lunch, showers, birthdays, other repeating events that aren't medical, and a family member's own
appointments (a title that starts with their name, or ends with "for" and their name). If the sheet also
gives a last visit, the more recent date is used. An appointment moves to this list when it leaves the
calendar screen, an hour after it starts. Delete visits that were canceled, or they will count as done.

### Appointments that are easy to answer from

Titles work best as who, what, then the doctor, like "Mom - Eye doctor, Dr. Lee". Put who is driving on
the first line of the event's description: the display only names a driver when one is written there.
Dates that have passed on the Schedule tab are left out of answers.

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
  about two seconds before that moment plus what follows, until about one to three seconds of
  silence (20 seconds at most), is sent to **Deepgram** to be turned into text.
- **Pause checks:** when the person pauses, the question so far is sent to **Deepgram** to tell
  whether they have finished. If they keep talking, the longer recording is sent again.
- **Soft wakes:** a weaker match is sent too, but only to check it. If Deepgram doesn't hear
  "Claude" or something close to it (like "Hey" and one other word), the recording goes no
  further: it is not sent to Claude, not saved, and
  nobody is notified. Lowering `wake_confirm_threshold` catches more real attempts but
  sends more of these short checks.
- **The question's text** (not the audio) goes to **Claude** for an answer, together with the
  family's sheet and part of the calendar, with full addresses: the next 14 days, then medical visits and the
  next one of each other event, up to about four months ahead. Up to 15 past appointments from the last year go
  too, with only their titles and dates.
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
