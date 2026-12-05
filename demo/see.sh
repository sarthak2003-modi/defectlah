#!/usr/bin/env bash
# Serve the contact sheets on port 8080 for Cloud Shell's Web preview.
cd "$(dirname "$0")/out/contact" && (python3 -m http.server 8080 >/dev/null 2>&1 &) && echo "Open Web preview on port 8080"
