#!/bin/sh
# Unzips the newest hey-claude-display zip from Downloads, copies in the newest
# hey_claude*.onnx wake word model if there is one, and starts the server.
cd "$HOME"
latest=$(ls -t "$HOME"/storage/downloads/hey-claude-display*.zip 2>/dev/null | head -1)
if [ -n "$latest" ]; then
  echo "Installing $latest"
  unzip -oq "$latest"
else
  echo "No new app zip in Downloads; keeping the installed app."
fi
model=$(ls -t "$HOME"/storage/downloads/hey_claude*.onnx 2>/dev/null | head -1)
if [ -n "$model" ]; then
  mkdir -p "$HOME/hey-claude-display/models"
  cp "$model" "$HOME/hey-claude-display/models/hey_claude.onnx"
  echo "Installed wake word model from $model"
fi
cd "$HOME/hey-claude-display" && python server.py
