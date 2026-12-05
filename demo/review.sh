#!/usr/bin/env bash
# Review both cuts: info, contact sheets every 2 s, loudness per 10 s, black frames, small previews.
# Serves demo/out/review on port 8080 for Cloud Shell's Web preview.
set -u
cd "$(dirname "$0")/.."
FF=$(python3 -c 'import imageio_ffmpeg as i;print(i.get_ffmpeg_exe())' 2>/dev/null || command -v ffmpeg)
R=demo/out/review; mkdir -p "$R"; rm -f "$R"/*.png "$R"/*.txt
for c in A B; do
  f=demo/out/defectlah-cut$c.mp4
  [ -f "$f" ] || { echo "missing $f"; continue; }
  $FF -hide_banner -i "$f" 2>&1 | grep -E "Duration|Stream" > "$R/cut$c-info.txt"
  # contact sheets: one frame every 2 s, 4x4 per sheet, timestamp burned in
  $FF -hide_banner -loglevel error -i "$f" -vf "fps=1/2,scale=400:-1,drawtext=text='%{pts\:hms}':x=6:y=6:fontsize=20:fontcolor=white:box=1:boxcolor=black@0.6,tile=4x4" "$R/cut$c-sheet-%02d.png"
  # loudness per 10 s segment
  d=$($FF -hide_banner -i "$f" 2>&1 | sed -n 's/.*Duration: \([0-9:.]*\).*/\1/p' | awk -F: '{print int($1*3600+$2*60+$3)}')
  for ((s=0; s<d; s+=10)); do
    v=$($FF -hide_banner -ss $s -t 10 -i "$f" -vn -af volumedetect -f null - 2>&1 | sed -n 's/.*mean_volume: \(.*\) dB/\1/p')
    echo "cut$c ${s}-$((s+10))s mean ${v:-none} dB" >> "$R/loudness.txt"
  done
  $FF -hide_banner -i "$f" -vf blackdetect=d=0.3:pix_th=0.08 -an -f null - 2>&1 | grep black_start > "$R/cut$c-black.txt" || true
  # phone preview
  $FF -hide_banner -loglevel error -y -i "$f" -vf scale=-2:540 -c:v libx264 -preset veryfast -crf 28 -c:a aac -b:a 96k -movflags +faststart "$R/DefectLah-Cut-$c-draft-540p.mp4"
done
ls -la "$R"
( cd "$R" && { python3 -c "
import os
files=sorted(os.listdir('.'))
html='<h1>DefectLah review</h1>'+''.join(f'<p><a href=\"{f}\">{f}</a></p>'+(f'<img src=\"{f}\" style=\"max-width:100%\">' if f.endswith('.png') else '') for f in files)
open('index.html','w').write(html)"; nohup python3 -m http.server 8080 >/dev/null 2>&1 & } )
echo "Open Web preview on port 8080"
