#!/usr/bin/env bash
# Usage: bash demo/qa.sh [PROJECT] [SHOT_IDS]
# Regenerates SHOT_IDS (default 010_door,075_tap) with Gemini Omni, then runs the strict QA on every clip
# (Gemini 4 video review + frames every 0.5 s). Serves demo/out on port 8080: Web preview, then /qa/.
set -u
P="${1:-gdp-event-wgyqqc}"; IDS="${2:-010_door,075_tap}"
cd "$(dirname "$0")/.."
pkill -f "http.server 8080" 2>/dev/null || true
mkdir -p demo/out/qa
( cd demo/out && nohup python3 -m http.server 8080 >/dev/null 2>&1 & )
if [ "$IDS" = "none" ]; then
  nohup python3 demo/qa_clips.py --project "$P" > demo/out/qa.log 2>&1 &
else
  nohup bash -c "python3 demo/make_video.py --project $P --only $IDS --redo --no-merge; python3 demo/qa_clips.py --project $P" > demo/out/qa.log 2>&1 &
fi
echo "Running in the background. Progress: tail -f demo/out/qa.log   Pages: Web preview port 8080, /qa/"
