#!/usr/bin/env bash
# Run the strict QA now on the clips already downloaded (log: demo/out/qa-now.log).
cd "$(dirname "$0")/.."
pkill -f "demo/qa_clips.py" 2>/dev/null; nohup python3 -u demo/qa_clips.py --project gdp-event-wgyqqc "$@" > demo/out/qa-now.log 2>&1 &
echo "QA started; bash demo/qanowtail.sh"
