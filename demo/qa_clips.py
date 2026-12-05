#!/usr/bin/env python3
"""Strict QA for the generated Omni clips: a Gemini 4 video review plus dense, readable frame sheets.

For every clip in demo/out/clips (or --ids):
  1. Gemini 4 (Vertex AI) watches the whole clip and lists generation artifacts with timestamps:
     morphing hands or extra fingers, faces or clothes changing, objects appearing or vanishing,
     walls/doors/tiles warping, impossible physics, garbled text or logos, flicker.
  2. Frames every 0.5 s at 960x540, four per sheet with the timestamp burned in, so a person can
     check what Gemini flagged and what it missed.
Results: demo/out/qa/<id>.json, demo/out/qa/<id>-sheet-NN.jpg and demo/out/qa/index.html.

Usage (Cloud Shell):  python3 demo/qa_clips.py --project gdp-event-wgyqqc [--ids 030_crack,050_bathroom]
"""
import argparse
import base64
import glob
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_video as mv  # noqa: E402

QA_DIR = os.path.join(mv.OUT, "qa")

PROMPT = """You are a strict quality reviewer for AI-generated (text-to-video) footage that will be shown to judges.
Watch the WHOLE clip carefully, frame by frame. The shot was supposed to show:
"{prompt}"
Characters and set that must stay consistent: {style}

List EVERY generation artifact you can see, with the time in seconds. Look especially for:
- hands: extra or missing fingers, fingers merging, hands melting into objects, a phone changing shape or appearing/disappearing
- faces: changing identity, warping, eyes or teeth wrong; hair or clothes changing colour/style mid-shot or versus the description
- objects or furniture appearing, vanishing or duplicating; doors, cabinets, windows or tiles warping, bending or sliding
- people sliding, floating, walking through things, limbs bending wrongly, sudden jumps or morphs between frames
- any text, letters, numbers, logos or signage (none are allowed), flicker, smearing, frozen frames
- the defect the shot needs (crack, chip, sealant) missing or appearing only partly, if the prompt asks for one
Be harsh: judges notice uncanny details. A shot passes only if a viewer watching once at full screen would not notice anything wrong.
Return ONLY JSON:
{{"pass": bool, "score": int (1-10, 10 = flawless), "matches_prompt": bool,
  "artifacts": [{{"t": number (seconds), "type": str, "severity": "minor" | "major", "description": str}}],
  "clean_ranges": [[start_s, end_s], ...] (stretches of at least 2 s with no artifacts),
  "notes": str (one sentence)}}
Any major artifact means pass=false."""


def gemini_video(project, model, path, prompt, style, tries=2, fps=2):
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    text = PROMPT.format(prompt=prompt.replace('"', "'"), style=style)
    url = f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/global/publishers/google/models/{model}:generateContent"
    errors = []
    for attempt in range(tries):
        with_fps = attempt < tries - 1
        part = {"inlineData": {"mimeType": "video/mp4", "data": b64}}
        if with_fps:
            part["videoMetadata"] = {"fps": fps}
        body = {"contents": [{"role": "user", "parts": [part, {"text": text}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}
        try:
            t0 = time.time()
            r = mv.http("POST", url, body)
            out_text = "".join(p.get("text", "") for c in r.get("candidates", [])[:1] for p in c.get("content", {}).get("parts", []))
            out = json.loads(out_text)
            out.update({"_model": model, "_ms": int((time.time() - t0) * 1000), "_fps4": with_fps})
            return out
        except Exception as e:
            msg = str(e)
            code = msg.split("HTTP ")[1][:3] if "HTTP " in msg else msg[:60]
            errors.append(f"try {attempt + 1}: {code}")
            if "429" in code:
                break  # rate limited: move on to the next model straight away
            time.sleep(3)
    raise RuntimeError(" | ".join(errors))


def sheets(ff, path, sid, step=0.5, per=4):
    dur = mv.info(ff, path)["duration"] or 7
    fdir = os.path.join(QA_DIR, "frames", sid)
    os.makedirs(fdir, exist_ok=True)
    for old in glob.glob(os.path.join(fdir, "*.jpg")) + glob.glob(os.path.join(QA_DIR, f"{sid}-sheet-*.jpg")):
        os.remove(old)
    font = mv.font()
    stamp = (f",drawtext=fontfile={font}:text='{sid} t=%{{pts\\:hms}}':x=12:y=12:fontsize=28:fontcolor=white:box=1:boxcolor=black@0.6"
             if font else "")
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", path, "-vf",
                    f"fps={1/step},scale=960:540{stamp}", "-q:v", "3", os.path.join(fdir, "f%03d.jpg")], check=False)
    frames = sorted(glob.glob(os.path.join(fdir, "f*.jpg")))
    out = []
    for i in range(0, len(frames), per):
        group = frames[i:i + per]
        while len(group) < per:
            group.append(group[-1])
        dst = os.path.join(QA_DIR, f"{sid}-sheet-{i // per + 1:02d}.jpg")
        inputs = sum((["-i", g] for g in group), [])
        subprocess.run([ff, "-y", "-loglevel", "error", *inputs, "-filter_complex",
                        "[0][1]hstack[a];[2][3]hstack[b];[a][b]vstack", "-q:v", "3", dst], check=False)
        out.append(os.path.basename(dst))
    return dur, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--model", default="gemini-4-hydrogen,gemini-4-argon,gemini-2.5-flash,gemini-2.5-pro",
                    help="comma-separated models, tried in order (QA tooling only; the app itself uses Gemini 4 and Live)")
    ap.add_argument("--ids", default="")
    ap.add_argument("--no-gemini", action="store_true", help="only make the frame sheets")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--fps", type=float, default=2)
    args = ap.parse_args()
    cfg = json.load(open(os.path.join(mv.HERE, "shots.json")))
    shots = {s["id"]: s for s in cfg["shots"]}
    want = [x for x in args.ids.split(",") if x]
    os.makedirs(QA_DIR, exist_ok=True)
    ff = mv.ffmpeg_bin()
    rows, summary = [], {}
    paths = [p for p in sorted(glob.glob(os.path.join(mv.CLIPS, "*.mp4"))) if not want or os.path.basename(p)[:-4] in want]

    def one(path):
        sid = os.path.basename(path)[:-4]
        dur, sheet_files = sheets(ff, path, sid)
        res = {}
        if not args.no_gemini:
            errs = []
            for model in [m for m in args.model.split(",") if m]:
                try:
                    res = gemini_video(args.project, model, path, shots.get(sid, {}).get("prompt", ""), cfg.get("style", ""), fps=args.fps)
                    break
                except Exception as e:
                    errs.append(f"{model}: {e}")
                    res = {"error": " || ".join(errs)[:900]}
            json.dump(res, open(os.path.join(QA_DIR, sid + ".json"), "w"), indent=2)
        return sid, dur, sheet_files, res

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(one, paths))
    for sid, dur, sheet_files, res in results:
        majors = [a for a in res.get("artifacts", []) if a.get("severity") == "major"]
        verdict = "ERROR" if "error" in res else ("PASS" if res.get("pass") and not majors else "FAIL")
        summary[sid] = {"verdict": verdict, "score": res.get("score"), "duration": dur,
                        "artifacts": res.get("artifacts", []), "clean_ranges": res.get("clean_ranges", []), "notes": res.get("notes", "")}
        print(f"{sid:14s} {verdict:5s} score={res.get('score')}  {res.get('_model', '')} {res.get('_ms', '')} ms  clean={res.get('clean_ranges', '')}")
        for a in res.get("artifacts", []):
            print(f"    t={a.get('t')}s [{a.get('severity')}] {a.get('type')}: {a.get('description')}")
        if "error" in res:
            print("    " + res["error"])
        arts = "".join(f"<li>t={a.get('t')}s <b>{a.get('severity')}</b> {a.get('type')}: {a.get('description')}</li>"
                       for a in res.get("artifacts", []))
        imgs = "".join(f"<p><img src='{s}' width='1920'></p>" for s in sheet_files)
        rows.append(f"<h2>{sid}: {verdict} (score {res.get('score')})</h2><p>{res.get('notes', '')}</p><ul>{arts}</ul>{imgs}")
    json.dump(summary, open(os.path.join(QA_DIR, "summary.json"), "w"), indent=2)
    with open(os.path.join(QA_DIR, "index.html"), "w") as f:
        f.write("<html><body style='background:#222;color:#eee;font-family:sans-serif'>" + "".join(rows) + "</body></html>")
    print(f"QA pages: {QA_DIR}/index.html")


if __name__ == "__main__":
    main()
