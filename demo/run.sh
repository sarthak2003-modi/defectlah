#!/usr/bin/env bash
# Usage in Cloud Shell:  bash demo/run.sh PROJECT_ID [extra args for make_video.py]
# Generates the demo clips with Gemini Omni 1.2 Flash on Vertex AI, checks them, writes contact sheets.
set -euo pipefail
P="${1:?project id}"; shift || true
cd "$(dirname "$0")/.."
gcloud services enable aiplatform.googleapis.com storage.googleapis.com --project "$P" --quiet
command -v ffmpeg >/dev/null || python3 -c "import imageio_ffmpeg" 2>/dev/null || pip install --user --quiet imageio-ffmpeg
python3 demo/make_video.py --project "$P" --no-merge "$@"
