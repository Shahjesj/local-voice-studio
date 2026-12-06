#!/usr/bin/env bash
# Build a standalone executable with PyInstaller.
# The Kokoro model (~338 MB) is NOT bundled — it downloads once on first run.
set -e
cd "$(dirname "$0")"
.venv/bin/pip install -q pyinstaller
.venv/bin/pyinstaller --noconfirm --clean --windowed \
  --name "LocalVoiceStudio" \
  --add-data "voice_studio:voice_studio" \
  run_gui.py
echo "Executable in dist/LocalVoiceStudio/"
