#!/usr/bin/env bash
# Show running demo jobs, the clip files and the end of the QA log.  bash demo/qastat.sh [stop]
cd "$(dirname "$0")/.."
if [ "${1:-}" = "stop" ]; then pkill -f "demo/make_video.py" ; pkill -f "demo/qa_clips.py" ; sleep 1; fi
echo "== jobs"; pgrep -af "make_video.py|qa_clips.py" || echo "(none)"
echo "== clips"; ls -la demo/out/clips | tail -n 15
echo "== log"; tail -n 25 demo/out/qa.log 2>/dev/null
