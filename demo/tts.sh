#!/usr/bin/env bash
# Gemini TTS voice-over for the architecture segment. Usage: bash demo/tts.sh [sg] [in]
cd "$(dirname "$0")/.."
P="$(gcloud config get-value project 2>/dev/null)"
gcloud services enable texttospeech.googleapis.com --quiet >/dev/null 2>&1 || true
python3 demo/tts.py "$P" "$@"
