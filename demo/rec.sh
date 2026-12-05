#!/usr/bin/env bash
# Record the voiced app clips (025_start, 035_log, 055_scan, 080_fix) in parallel, headless.
# Run in Cloud Shell:  cd ~/defectlah && bash demo/rec.sh [clip ...]
# Progress: tail -f demo/out/rec.log     Results: demo/screen/*.mp4, demo/out/rec/*.json
set -e
cd "$(dirname "$0")/.."
mkdir -p demo/out/rec

# TTS lines: fetch only the lines folder from the demo-media branch if it is missing locally
if ! ls demo/screen/lines/*.wav >/dev/null 2>&1; then
  if git fetch -q origin demo-media 2>/dev/null; then
    git checkout FETCH_HEAD -- demo/screen/lines 2>/dev/null || echo "no demo/screen/lines on demo-media; lines will show as bubbles only"
  fi
fi
ls demo/screen/frames/ 2>/dev/null || echo "warning: demo/screen/frames missing (camera will be grey)"

command -v ffmpeg >/dev/null || { sudo apt-get -qq update && sudo apt-get -qq install -y ffmpeg; }
python3 -c "import playwright" 2>/dev/null || python3 -m pip install --user -q playwright
python3 -m playwright install chromium >/dev/null 2>&1 || python3 -m playwright install --with-deps chromium

nohup python3 demo/rec_cloud.py "$@" > demo/out/rec.log 2>&1 &
echo "recording in background (pid $!). Follow with: tail -f demo/out/rec.log"
