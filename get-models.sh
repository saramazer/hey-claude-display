#!/bin/sh
# Downloads the free openWakeWord model files into the models folder.
set -e
cd "$(dirname "$0")"
mkdir -p models
BASE=https://github.com/dscripka/openWakeWord/releases/download/v0.5.1
for f in melspectrogram.onnx embedding_model.onnx hey_jarvis_v0.1.onnx; do
  echo "Downloading $f"
  curl -fL -o "models/$f" "$BASE/$f"
done
echo "Done. Files in models:"
ls -l models
