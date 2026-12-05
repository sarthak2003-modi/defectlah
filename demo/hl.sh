#!/usr/bin/env bash
# Usage: bash demo/hl.sh PROJECT_ID   -> Gemini 4 highlights on the defect shots, then a draft merge and checks.
set -euo pipefail
P="${1:?project id}"; cd "$(dirname "$0")/.."
python3 demo/make_video.py --project "$P" --highlights
python3 demo/make_video.py --merge-only
