#!/usr/bin/env bash
# Rebuild only Cut A with the latest clips from demo-media, then download it. Log: demo/out/go.log
cd "$(dirname "$0")/.."
L=demo/out/go.log
{ date; git pull -q; git fetch -q origin demo-media && git checkout origin/demo-media -- demo/screen
python3 -u demo/make_video.py --cuts A 2>&1 | tail -n 8; date; echo BUILD-A-DONE; } 2>&1 | tee -a $L
cloudshell download demo/out/defectlah-cutA.mp4; echo DOWNLOAD-A-STARTED | tee -a $L
