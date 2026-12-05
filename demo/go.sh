#!/usr/bin/env bash
# One command: pull the latest clips from demo-media, make the Gemini TTS voice-over, build both cuts, download them.
# Progress goes to demo/out/go.log (served by the review web preview on port 8080).
cd "$(dirname "$0")/.."
mkdir -p demo/out; L=demo/out/go.log; : > $L
{
date; git pull -q; git fetch -q origin demo-media && git checkout origin/demo-media -- demo/screen && ls -la demo/screen
if [ "$1" != "notts" ]; then timeout 420 bash demo/tts.sh sg || echo "TTS skipped"; fi
ls -la demo/screen; date
python3 -u demo/make_video.py --cuts 2>&1 | tail -n 25
date; echo BUILD-DONE
} 2>&1 | tee -a $L
for c in A B; do [ -f demo/out/defectlah-cut$c.mp4 ] && cloudshell download demo/out/defectlah-cut$c.mp4; done
echo DOWNLOAD-STARTED | tee -a $L
