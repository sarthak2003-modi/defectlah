#!/usr/bin/env bash
# Usage in Cloud Shell:  bash demo/run.sh PROJECT_ID [extra args for make_video.py]
# Generates the story clips with Gemini Omni 1.2 Flash on Vertex AI and checks them (no merge).
set -euo pipefail
P="${1:?project id}"; shift || true
cd "$(dirname "$0")/.."
gcloud config set project "$P" --quiet >/dev/null 2>&1 || true
gcloud services enable aiplatform.googleapis.com storage.googleapis.com --project "$P" --quiet
command -v ffmpeg >/dev/null || python3 -c "import imageio_ffmpeg" 2>/dev/null || pip install --user --quiet imageio-ffmpeg
python3 -c "import PIL" 2>/dev/null || pip install --user --quiet pillow
mkdir -p demo/fonts
[ -s demo/fonts/Archivo.ttf ] || curl -sfL -o demo/fonts/Archivo.ttf "https://github.com/google/fonts/raw/main/ofl/archivo/Archivo%5Bwdth,wght%5D.ttf" || true
python3 demo/make_video.py --project "$P" --no-merge "$@"
