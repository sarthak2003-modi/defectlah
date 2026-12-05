#!/usr/bin/env bash
# Print the saved QA verdict for every clip (demo/out/qa/<id>.json).
cd "$(dirname "$0")/.."
python3 - <<'PY'
import glob, json, os, time
for f in sorted(glob.glob("demo/out/qa/*.json")):
    sid = os.path.basename(f)[:-5]
    if sid == "summary":
        continue
    r = json.load(open(f))
    clip = f"demo/out/clips/{sid}.mp4"
    newer = os.path.exists(clip) and os.path.getmtime(clip) > os.path.getmtime(f)
    majors = [a for a in r.get("artifacts", []) if a.get("severity") == "major"]
    v = "ERROR" if "error" in r else ("PASS" if r.get("pass") and not majors else "FAIL")
    print(f"{sid:13s} {v:5s} score={r.get('score')} clean={r.get('clean_ranges')}{'  (STALE: clip is newer)' if newer else ''}")
    for a in r.get("artifacts", []):
        print(f"   t={a.get('t')} [{a.get('severity')}] {a.get('description')}"[:160])
    if "error" in r:
        print("   " + r["error"][:300])
PY
pgrep -af "qa_clips.py|make_video.py" | cut -c1-120 || true
