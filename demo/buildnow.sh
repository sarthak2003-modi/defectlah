#!/usr/bin/env bash
# Build both cuts from the current clips (placeholders where recordings are missing), then download them.
cd "$(dirname "$0")/.."
python3 -u demo/make_video.py --cuts 2>&1 | tail -n 12
for c in A B; do [ -f demo/out/defectlah-cut$c.mp4 ] && cloudshell download demo/out/defectlah-cut$c.mp4; done
