#!/usr/bin/env bash
# Download the raw voiced-take videos as they are (no re-encode). Playwright webm, no audio.
cd "$(dirname "$0")/.."
mkdir -p demo/out/voiced
pkill -f "demo/out/voiced" 2>/dev/null
for tag in 080o 080p; do
  d=$(ls -dt /tmp/rec_${tag}_* 2>/dev/null | head -1); [ -z "$d" ] && { echo "$tag: none"; continue; }
  ls -la "$d"; [ -s "$d/audio.webm" ] && ffmpeg -hide_banner -i "$d/audio.webm" -af volumedetect -f null - 2>&1 | grep -E "mean_volume|max_volume|Duration"
  v=$(ls -t "$d"/*.webm 2>/dev/null | grep -v audio.webm | head -1); [ -z "$v" ] && { echo "$tag: no video"; continue; }
  [ "$tag" = 080o ] && n=080_voiced.webm || n=080_plumber_voiced.webm
  cp "$v" demo/out/voiced/$n; ls -la demo/out/voiced/$n
  ffprobe -v error -show_entries format=duration -of csv=p=0 demo/out/voiced/$n
  cloudshell download demo/out/voiced/$n
done
echo DL080-DONE
