# Changelog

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
