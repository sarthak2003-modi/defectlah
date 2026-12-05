#!/usr/bin/env bash
# Gemini TTS voice-over for the architecture segment. Usage: bash demo/tts.sh [sg] [in]
cd "$(dirname "$0")/.."
P="$(gcloud config get-value project 2>/dev/null)"
echo "enabling texttospeech..."; timeout 90 gcloud services enable texttospeech.googleapis.com --quiet || true
python3 demo/tts.py "$P" "$@"
