#!/bin/sh
# Starts the display server and restarts it if it ever stops on its own.
# Press CTRL+c to stop it for good.
cd "$HOME/hey-claude-display" || exit 1
termux-wake-lock 2>/dev/null
trap 'echo "Stopped."; exit 0' INT TERM
while true; do
  python server.py
  code=$?
  [ "$code" -eq 130 ] && exit 0
  echo "$(date '+%m-%d %H:%M:%S') Server stopped (code $code). Restarting in 5 seconds. Press CTRL+c to stop."
  sleep 5
done
