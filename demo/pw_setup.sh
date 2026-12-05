#!/usr/bin/env bash
# Install Playwright + Chromium in the background (log ~/pw.log), and extract the Omni story stills now.
cd "$(dirname "$0")/.."
nohup sh -c "pip install --user -q playwright && python3 -m playwright install chromium && echo PW-INSTALLED" > ~/pw.log 2>&1 &
python3 demo/frames.py 2>&1 | tee demo/out/frames.log
