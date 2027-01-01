# Changelog

## January 1, 2027 (later update)

### Changed
- The main screen shows for 30 seconds and the calendar for a minute. `home_seconds` and `calendar_seconds` replace
  `rotate_seconds`, which is no longer read.

### Fixed
- No page can be zoomed by pinching or double-tapping. Taps and scrolling work as before.
- A sound that turned out not to be "Hey Claude" no longer cuts the calendar's turn short.

## January 1, 2027

### Added
- **"When did I last see ...?"** is answered from the calendar, looking back a year (`calendar_past_days`). Claude gets
  up to 15 past appointments, titles and dates only, apart from the coming ones. Everyday events are left out.
  If the sheet and the calendar give different dates, the more recent one is used. The calendar screen is unchanged.

## December 30, 2026

### Added
- `server.log` has the date and time on every line, and records songs starting and stopping, screen changes, and
  the time from an answer arriving to the voice starting (`VOICE LAG`). It never records what was said.
- The page checks every 30 seconds that a screen is really showing, and goes back to the main screen if not.
- `music_wake_threshold` and `music_stall_seconds` in `config.json`.

### Changed
- **The voice starts sooner.** Recordings with numbers are no longer transcribed and checked before they play. On our
  tablet that check took 3.7 seconds in a typical case, against 1.2 without it. The voice can now and then get a
  number wrong, but the screen shows it as written. The check is still in `assistant.py`, for tests only.
- A short first sentence gets its own recording, so it doesn't wait for the next one.
- Singing along no longer turns the music down, and it takes a clearer "Hey Claude" to wake the display during a song.
- Check-ins to Healthchecks.io stop if no screen is showing or the clock is stuck, so the family is alerted.

### Fixed
- **Music that wouldn't stop.** Taps and the button could be ignored while a possible "Hey Claude" was being checked, or
  while a song was slow to start. Now they always stop it.
- A song that stalls is stopped, instead of leaving a black screen.

## December 27, 2026 (later update)

### Added
- `followup_seconds` in `config.json`: how long it listens for a follow-up. Now 4 seconds instead of 9.
- `server.log` shows how long each answer took: the pause, speech-to-text, Claude, and the first words spoken.
  It never records what was said.

### Changed
- **"Stop" is silent.** "Stop", "never mind", "that's enough", "quiet" and "shush" end speech or music with nothing
  said. Real questions like "Stop sign colors?" are still answered.
- Asking for the calendar shows it at once, without waiting for Claude, for 45 seconds.
- Claude gets full addresses from the calendar, and gives one only when asked where. The screen stays short.
- Weather is looked up in the background, so a slow weather service can't hold up an answer.
- Claude gets a shorter calendar: 14 days in full, then medical visits and the next one of each other event.
- Claude looks weekdays up in a list of dates instead of working them out.

### Fixed
- Talking in the room no longer takes the calendar off the screen early.
- The server could turn connections away while a page was loading.

## December 27, 2026

### Added
- The debug page saves its last 12 recordings on the tablet (`debug-audio`, never in git).
- `?debug=1&echo=off` turns echo cancellation off on the debug page, for comparing recordings.
- The page checks every minute that the screen is being kept on, and asks again if not.
- **Credit warnings:** a daily Deepgram balance check, and an estimate of what Claude costs each day.
- **"Starting up" screen** instead of Chrome's error page when the display is opened before the server is ready.
- **Backup answers:** without Claude, the display still answers the time, date and next appointment.

### Changed
- Shorter, larger text on the main screen.
- When a service is down, the screen shows a calm message instead of the error, and the phone notification
  says in plain words what to do.
- **Fewer missed wake-ups:** 2 seconds from before the wake are kept instead of 1, learned voices get a
  little more room, and a soft wake is checked once more if the person is still talking.

### Fixed
- Appointments that have passed no longer come up when asked what's next.
- A visit with a physician assistant or nurse practitioner now counts as a doctor's appointment. Before,
  the display could skip it and give a later one.
- Claude no longer guesses who is driving, corrects itself out loud, or repeats a sentence.
## December 26, 2026 (later update)

### Added
- **Local weather** from Open-Meteo, with no key or account. Off until you set
  `weather_latitude` and `weather_longitude` in `config.json`.
- **Patience with pauses.** At a pause, the display checks whether the question
  sounds finished. Unfinished ones get about 3 seconds, finished ones about 1.
  Adjust with `patience_seconds` and `answer_after_seconds`.
- **Pause checks** column in the daily audio counts on the notes page.
- **Reload without a tap** (experimental, off by default): the page can reload itself after an
  update. See the README before turning it on.

### Changed
- Answer timings (recorded, heard, answered, voice) show only with `?debug=1`.
- Split ask.html into separate files; no change in behavior.
- **Soft wake-ups keep recording** while they are being checked, so the person
  can go straight on with their question and nothing is lost.
- "Hey" plus one word, or a word that sounds like "Claude", now passes the
  soft wake check.
- Learned voices are also compared just after the person stops talking, which
  matches how they were recorded.
- Slow-changing facts, like who the president is, are answered directly.
- `?debug=1` keeps the last five messages on screen.

### Removed
- `?autostart=1`. The display is meant for Chrome, which needs a tap to start.

### Fixed
- **Spoken numbers are checked before they are played.** The voice sometimes dropped a digit
  of a room number or phone number, or read 7:53 as "seven hundred and fifty three". A
  recording with a time, code or phone number is now transcribed first and made again if it
  is wrong. This uses a little more Deepgram credit.
- **Similar numbers aren't mixed up:** a sheet answer like "1204 reminds you of your watch
  code of 2204" is no longer taken to mean they are the same number.
- Claude no longer corrects itself or explains its answer out loud.
- **Codes in questions:** when the speech-to-text splits up a code from the sheet, like
  "3 456" for 3456, it is put back together before it is shown or sent to Claude.
- **Two unanswered questions in a row:** the spoken answer could be about the
  first question. It is now always about the latest one, and text written
  before and after a family notification is combined into one answer.
- **Spoken times:** "7:26" no longer has a pause in the middle, and is never read as
  a number like "seven hundred and twenty six".
- When the speech-to-text writes "Claude" as "God" or "Todd", the name is dropped from
  the question. Saying just "Hey Claude" during a follow-up gets "Yes?"
- Saying "stop" when no music is playing no longer gets a reply about music.
- Backspace and typing work in the name box on the "learn a voice" screen.
- Spelling fixes also match words split by periods or dashes.
## December 26, 2026

### Added
- **Learn a voice.** Open `localhost:8080/?enroll=1`, type a name, and have the
  person say "Hey Claude" about 8 times. The display then also wakes on that
  voice. Add as many people as you like. Voices are saved only on the tablet,
  in `voices.json`.
- **"Sending" light.** A small indicator in the top right corner shows whenever
  audio is being recorded or sent for speech-to-text. Turn it off with
  `show_sending_indicator: false`.
- **Daily audio counts** on the notes page (`localhost:8080/notes`): how many
  times audio was sent each day, how many were false alarms, and how many came
  from the button. What was said is never saved.
- **Button-only option.** Set `wake_word: false` to turn off the wake word, so
  audio is sent only when the USB button is pressed. The on-screen instructions
  change to "Press the button to ask."
- **General questions.** Questions that aren't about the person's own life, like
  "What is AI?", now get a short answer from Claude's general knowledge.
  Anything about their own life still comes only from the family's sheet.
- README section **"What leaves the tablet."**
- **Interrupt an answer** with a tap, the button, or a strong "Hey Claude"
  ("Hey Claude, stop" or a new question).
- **Alerts** when the charger is unplugged for over a minute, or when Claude or
  the speech-to-text service keeps failing. Failed notifications are retried.
- **Healthchecks.io check-ins** (optional, link on /setup) so the family hears
  about it if the display goes silent.
- **Start on boot** script for Termux:Boot, and `start.sh` restarts the server
  if it stops.
- `?autostart=1` to skip "Tap to start" in a kiosk app that allows sound and
  the microphone.

### Changed
- **Soft wake-ups stay quiet** until the speech-to-text confirms someone said
  "Hey Claude," so ordinary talking or the TV doesn't flash "I'm listening."
- **Any new question stops the music**, instead of pausing it and starting it
  again afterward. A soft wake-up turns the music down while it checks, instead
  of pausing it.
- **Long answers** are read aloud only up to four sentences (the full answer
  stays on screen). Questions can now run up to 20 seconds.
- **At most two follow-up questions in a row** without "Hey Claude", so a TV
  can't keep a conversation going.
- **Personal details moved to `config.json`**: the person's name, family,
  care staff, names to spell correctly (`keyterms`), spelling fixes
  (`name_fixes`, which also handle misheard song titles) and pronunciations
  (`say_like`).

## December 15, 2026

First public version.

- Wake word ("Hey Claude") running on the tablet with openWakeWord, plus a USB
  button as a second way to ask.
- Soft wake-ups double-checked by the speech-to-text, so the first
  "Hey Claude" registers without letting the TV wake the display.
- Answers from a family-written Google Sheet and Google Calendar, using Claude,
  spoken with a natural voice from Deepgram.
- Phone notifications through ntfy when the display can't answer, when
  something is missing, or when there may be a health concern.
- "Ask me anything" and calendar screens that take turns, with a slow fade.
- Music from a Music tab in the sheet.
- Full-screen mode and a home-screen app icon.
- Setup page for keys and links, saved only on the tablet.
