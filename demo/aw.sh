#!/usr/bin/env bash
# Wait until the voice-over (demo/screen/100_arch_vo.wav) is on demo-media, then rebuild Cut A and download it.
# Falls back to building with whatever voice-over is already here after 20 min. Log: demo/out/go.log
cd "$(dirname "$0")/.."
L=demo/out/go.log
echo "$(date) waiting for 100_arch_vo.wav on demo-media" | tee -a $L
for i in $(seq 1 60); do
  git fetch -q origin demo-media
  if git cat-file -e origin/demo-media:demo/screen/100_arch_vo.wav 2>/dev/null; then
    echo "$(date) VO on demo-media: $(git log -1 --format='%h %s' origin/demo-media -- demo/screen/100_arch_vo.wav)" | tee -a $L
    break
  fi
  [ "$i" = 60 ] && echo "$(date) VO not on demo-media after 20 min, building with the local one" | tee -a $L
  sleep 20
done
echo "arch: $(git log -1 --format='%h %s' origin/demo-media -- demo/screen/100_arch.mp4)" | tee -a $L
exec bash demo/a.sh
