#!/usr/bin/env bash
# Final Cut A: keep the freshly recorded voiced clips in demo/screen (do NOT check out all of demo/screen,
# that would bring back the silent fallbacks); take only the arch video and the voice-over from demo-media.
cd "$(dirname "$0")/.."
L=demo/out/go.log
{ date; git pull -q
git fetch -q origin demo-media && git checkout origin/demo-media -- demo/screen/100_arch.mp4 demo/screen/100_arch_vo.wav
echo "arch: $(git log -1 --format='%h %s' origin/demo-media -- demo/screen/100_arch.mp4)"
echo "VO: $(git log -1 --format='%h %s' origin/demo-media -- demo/screen/100_arch_vo.wav)"
ls -la --time-style=+%H:%M demo/screen/*.mp4 demo/screen/*.wav
python3 -u demo/make_video.py --cuts A 2>&1 | tail -n 8; date; echo FINAL-A-DONE; } 2>&1 | tee -a $L
cloudshell download demo/out/defectlah-cutA.mp4; echo FINAL-A-DOWNLOAD-STARTED | tee -a $L
