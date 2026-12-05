#!/usr/bin/env bash
# Like rec.sh, but no installs: unpack the Chrome headless shell fetched with gsutil (the Playwright CDN is
# crawling from Cloud Shell), then record in the foreground. Log: demo/out/rec.log
cd "$(dirname "$0")/.."
mkdir -p demo/out/rec
pkill -f "bash demo/rec.sh" 2>/dev/null; pkill -f "playwright install" 2>/dev/null; sleep 1
D=$(ls -d ~/.cache/ms-playwright/chromium_headless_shell-* 2>/dev/null | head -1)
[ -z "$D" ] && D=$(python3 - <<'EOF'
import json, os, playwright
p = os.path.join(os.path.dirname(playwright.__file__), "driver", "package", "browsers.json")
b = next(x for x in json.load(open(p))["browsers"] if x["name"] == "chromium-headless-shell")
print(os.path.expanduser(f"~/.cache/ms-playwright/chromium_headless_shell-{b['revision']}"))
EOF
)
if [ ! -x "$D/chrome-headless-shell-linux64/chrome-headless-shell" ] && [ -f /tmp/chrome-headless-shell-linux64.zip ]; then
  mkdir -p "$D" && unzip -q -o /tmp/chrome-headless-shell-linux64.zip -d "$D" && touch "$D/INSTALLATION_COMPLETE" "$D/DEPENDENCIES_VALIDATED"
fi
B="$D/chrome-headless-shell-linux64/chrome-headless-shell"
ls "$B" || { echo "no headless shell in $D"; exit 1; }
if ldd "$B" | grep -q "not found"; then
  echo "installing missing libs: $(ldd "$B" | grep 'not found' | awk '{print $1}' | tr '\n' ' ')"
  sudo apt-get -qq install -y libnss3 libnspr4 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libxkbcommon0 libxcomposite1 \
    libxdamage1 libxfixes3 libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2t64 libatspi2.0-0t64 libdrm2 >/dev/null 2>&1 || true
fi
python3 demo/rec_cloud.py "$@" 2>&1 | tee demo/out/rec.log
echo REC-DONE
