#!/usr/bin/env bash
# Rescue the raw voiced 080 takes (owner + plumber phones) left in /tmp by the stopped recorder,
# mux each with its recorded audio, and download them: 080_voiced.mp4 (owner), 080_plumber_voiced.mp4.
cd "$(dirname "$0")/.."
mkdir -p demo/out/voiced
for tag in 080o 080p; do
  d=$(ls -dt /tmp/rec_${tag}_* 2>/dev/null | head -1)
  [ -z "$d" ] && { echo "$tag: no temp dir"; continue; }
  v=$(ls -t "$d"/*.webm 2>/dev/null | grep -v audio.webm | head -1)
  a="$d/audio.webm"
  echo "$tag: dir=$d video=$v audio=$( [ -s "$a" ] && echo yes || echo no )"
  [ -z "$v" ] && continue
  [ "$tag" = 080o ] && out=demo/out/voiced/080_voiced.mp4 || out=demo/out/voiced/080_plumber_voiced.mp4
  if [ -s "$a" ]; then
    vd=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$v")
    ad=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$a")
    off=$(python3 -c "print(max(0.0, $vd - $ad))")
    echo "$tag: video ${vd}s audio ${ad}s offset ${off}s"
    ffmpeg -y -v error -i "$v" -itsoffset "$off" -i "$a" -map 0:v -map 1:a -c:v libx264 -preset ultrafast -crf 23 \
      -pix_fmt yuv420p -r 30 -c:a aac -b:a 128k "$out"
  else
    ffmpeg -y -v error -i "$v" -c:v libx264 -preset ultrafast -crf 23 -pix_fmt yuv420p -r 30 -an "$out"
  fi
  ls -la "$out"
done
ls demo/out/rec/065* demo/screen/065_voiced* 2>/dev/null || echo "no voiced 065 take exists"
for f in demo/out/voiced/*.mp4; do cloudshell download "$f"; done
echo SAVE080-DONE
