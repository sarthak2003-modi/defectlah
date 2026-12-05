#!/usr/bin/env bash
# One command: pull the latest clips from demo-media, make the Gemini TTS voice-over, build both cuts, download them.
cd "$(dirname "$0")/.."
git pull -q
git fetch -q origin demo-media && git checkout origin/demo-media -- demo/screen
timeout 420 bash demo/tts.sh sg || echo "TTS skipped"
bash demo/buildnow.sh
