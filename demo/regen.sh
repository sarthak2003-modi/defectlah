#!/usr/bin/env bash
# Regenerate shots, then QA just those.  bash demo/regen.sh 010_door[,075_tap]   (log: demo/out/regen.log)
cd "$(dirname "$0")/.."
IDS="${1:?shot ids}"
nohup bash -c "python3 -u demo/make_video.py --project gdp-event-wgyqqc --only $IDS --redo --no-merge; python3 -u demo/qa_clips.py --project gdp-event-wgyqqc --ids $IDS" > demo/out/regen.log 2>&1 &
echo "regenerating $IDS; bash demo/regentail.sh"
