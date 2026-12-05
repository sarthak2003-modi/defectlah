#!/usr/bin/env python3
"""Generate DefectLah demo clips with Gemini Omni 1.2 Flash on Vertex AI, then merge them with
screen recordings into one video.

Generation uses the Vertex AI Interactions API (REST, location "global"):
  POST https://aiplatform.googleapis.com/v1beta1/projects/PROJECT/locations/global/interactions
  GET  .../interactions/INTERACTION_ID   (poll until status is "completed")
Each clip is written to Cloud Storage (delivery "uri") and copied down with gcloud.

Merge: every .mp4/.mov/.webm/.m4v in demo/out/clips and demo/screen is sorted by FILE NAME and
joined with hard cuts, normalised to 1920x1080, 30 fps, AAC stereo, with a title and end card.
Name your screen recordings to slot between the generated clips (see storyboard.md), e.g.
020_flat_walk.mp4 goes after 015_crack.mp4.

Usage (Cloud Shell, logged in as the account whose project pays):
  python3 demo/make_video.py --project MY_PROJECT            # generate missing clips, then merge
  python3 demo/make_video.py --project MY_PROJECT --only 010_keys
  python3 demo/make_video.py --merge-only                    # just rebuild the final video
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
CLIPS = os.path.join(OUT, "clips")
SCREEN = os.path.join(HERE, "screen")
FINAL = os.path.join(OUT, "defectlah-demo.mp4")
API = "https://aiplatform.googleapis.com/v1beta1/projects/{project}/locations/{location}/interactions"
MAX_SECONDS = 180


def sh(cmd, check=True, capture=True):
    r = subprocess.run(cmd, capture_output=capture, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])}... failed: {(r.stderr or '')[-800:]}")
    return r


def token():
    return sh(["gcloud", "auth", "print-access-token"]).stdout.strip()


def http(method, url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token()}", "Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} from {url.split('/v1beta1/')[-1]}: {e.read().decode()[:800]}")


def find_video(obj):
    """Walk the interaction and return ('uri', gs://...) or ('data', base64) for the first video."""
    if isinstance(obj, dict):
        uri = obj.get("uri")
        if isinstance(uri, str) and (uri.endswith(".mp4") or obj.get("type") == "video" or "video" in str(obj.get("mime_type", ""))):
            return ("uri", uri)
        if obj.get("data") and "video" in str(obj.get("mime_type", "")):
            return ("data", obj["data"])
        for v in obj.values():
            hit = find_video(v)
            if hit:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = find_video(v)
            if hit:
                return hit
    return None


def ensure_bucket(project, bucket):
    if sh(["gcloud", "storage", "buckets", "describe", bucket, "--project", project], check=False).returncode == 0:
        return
    print(f"Creating {bucket} ...")
    sh(["gcloud", "storage", "buckets", "create", bucket, "--project", project, "--location", "us-central1",
        "--uniform-bucket-level-access"])


def submit(project, location, model, shot, style, aspect, resolution, gcs_prefix):
    body = {
        "model": model,
        "background": True,
        "input": [{"type": "text", "text": f"{shot['prompt']} {style}"}],
        "response_format": [{
            "type": "video", "delivery": "uri", "gcs_uri": f"{gcs_prefix}/{shot['id']}/",
            "aspect_ratio": aspect, "resolution": resolution, "duration": f"{int(shot.get('duration', 6))}s",
        }],
        "generation_config": {"video_config": {"task": "text_to_video"}},
        "labels": {"app": "defectlah-demo"},
    }
    r = http("POST", API.format(project=project, location=location), body)
    iid = r.get("id") or (r.get("name") or "").split("/")[-1]
    if not iid:
        raise RuntimeError(f"no interaction id in response: {json.dumps(r)[:400]}")
    return iid, r


def generate(args, cfg):
    os.makedirs(CLIPS, exist_ok=True)
    shots = [s for s in cfg["shots"] if not args.only or s["id"] in args.only.split(",")]
    if args.redo:
        for s in shots:
            p = os.path.join(CLIPS, s["id"] + ".mp4")
            if os.path.exists(p):
                os.replace(p, p[:-4] + f".rejected-{int(time.time())}.bak")
    todo = [s for s in shots if not os.path.exists(os.path.join(CLIPS, s["id"] + ".mp4"))]
    if not todo:
        print("All clips already exist in demo/out/clips. Use --merge-only, or delete a clip to redo it.")
        return
    seconds = sum(int(s.get("duration", 6)) for s in todo)
    print(f"Generating {len(todo)} clips ({seconds} s of video) with {cfg['model']} in project {args.project}.")
    bucket = args.bucket or f"gs://{args.project}-defectlah-demo"
    if not bucket.startswith("gs://"):
        bucket = "gs://" + bucket
    ensure_bucket(args.project, bucket)
    prefix = f"{bucket}/clips-{int(time.time())}"

    jobs = {}
    for s in todo:
        try:
            iid, _ = submit(args.project, args.location, cfg["model"], s, cfg.get("style", ""), cfg.get("aspect_ratio", "16:9"),
                            cfg.get("resolution", "720p"), prefix)
            jobs[s["id"]] = {"iid": iid, "shot": s, "tries": 1}
            print(f"  submitted {s['id']} -> {iid}")
        except Exception as e:
            print(f"  could not submit {s['id']}: {e}")

    t0 = time.time()
    while jobs and time.time() - t0 < args.timeout:
        time.sleep(15)
        for sid, j in list(jobs.items()):
            try:
                r = http("GET", API.format(project=args.project, location=args.location) + "/" + j["iid"])
            except Exception as e:
                print(f"  poll {sid}: {e}")
                continue
            status = r.get("status", "")
            if status in ("completed", "succeeded", "done"):
                hit = find_video(r)
                dest = os.path.join(CLIPS, sid + ".mp4")
                if hit and hit[0] == "uri":
                    sh(["gcloud", "storage", "cp", hit[1], dest])
                elif hit and hit[0] == "data":
                    import base64
                    with open(dest, "wb") as f:
                        f.write(base64.b64decode(hit[1]))
                else:
                    print(f"  {sid}: completed but no video found: {json.dumps(r)[:600]}")
                    jobs.pop(sid)
                    continue
                print(f"  done {sid} ({int(time.time() - t0)} s)")
                jobs.pop(sid)
            elif status in ("failed", "cancelled", "incomplete"):
                print(f"  {sid} {status}: {json.dumps(r.get('error') or r)[:400]}")
                if j["tries"] < 2:  # one retry, then give up on this clip
                    try:
                        iid, _ = submit(args.project, args.location, cfg["model"], j["shot"], cfg.get("style", ""),
                                        cfg.get("aspect_ratio", "16:9"), cfg.get("resolution", "720p"), prefix)
                        jobs[sid] = {"iid": iid, "shot": j["shot"], "tries": j["tries"] + 1}
                        print(f"  retrying {sid} -> {iid}")
                    except Exception as e:
                        print(f"  retry failed for {sid}: {e}")
                        jobs.pop(sid)
                else:
                    jobs.pop(sid)
        if jobs:
            print(f"  waiting on {len(jobs)}: {', '.join(jobs)} ({int(time.time() - t0)} s)")
    if jobs:
        print(f"Timed out waiting for: {', '.join(jobs)}. Re-run later; finished clips are kept.")


# ---------- checks: specs, black/frozen frames, contact sheets you can look at ----------

def info(ff, path):
    err = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    v = re.search(r"Video: .*?, (\d{2,5})x(\d{2,5})", err)
    fps = re.search(r"([\d.]+) fps", err)
    return {"duration": round(dur, 2), "width": int(v.group(1)) if v else 0, "height": int(v.group(2)) if v else 0,
            "fps": float(fps.group(1)) if fps else 0.0, "audio": "Audio:" in err}


def problems(ff, path):
    err = subprocess.run([ff, "-hide_banner", "-i", path, "-vf", "blackdetect=d=0.5:pix_th=0.10,freezedetect=n=-60dB:d=2",
                          "-an", "-f", "null", "-"], capture_output=True, text=True).stderr
    out = []
    if "black_start" in err:
        out.append("black frames")
    if "freeze_start" in err:
        out.append("frozen frames")
    return out


def contact(ff, path, jpg, n=4):
    d = info(ff, path)["duration"] or 6
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", path, "-vf", f"fps={n}/{d},scale=480:-2,tile={n}x1",
                    "-frames:v", "1", "-q:v", "4", jpg], check=False)


def check(cfg, ids=None):
    ff = ffmpeg_bin()
    cdir = os.path.join(OUT, "contact")
    os.makedirs(cdir, exist_ok=True)
    prompts = {s["id"]: s["prompt"] for s in cfg["shots"]}
    rows, report = [], {}
    for path in sorted(glob.glob(os.path.join(CLIPS, "*.mp4"))):
        sid = os.path.basename(path)[:-4]
        if ids and sid not in ids:
            continue
        i = info(ff, path)
        i["problems"] = problems(ff, path)
        if i["duration"] < 2.5:
            i["problems"].append("too short")
        if i["width"] < i["height"]:
            i["problems"].append("not landscape")
        jpg = os.path.join(cdir, sid + ".jpg")
        contact(ff, path, jpg)
        report[sid] = i
        print(f"  {sid:14s} {i['duration']:5.1f} s  {i['width']}x{i['height']}  {i['fps']:.0f} fps  audio={i['audio']}  "
              f"{'OK' if not i['problems'] else 'CHECK: ' + ', '.join(i['problems'])}")
        rows.append(f"<h2>{sid}</h2><p>{i}</p><p><i>{prompts.get(sid, '')}</i></p><img src='{sid}.jpg' width='1920'>")
    with open(os.path.join(cdir, "report.json"), "w") as f:
        json.dump(report, f, indent=2)
    extra = "<h2>Final cuts</h2><img src='final_cuts.jpg' width='960'>" if os.path.exists(os.path.join(cdir, "final_cuts.jpg")) else ""
    with open(os.path.join(cdir, "index.html"), "w") as f:
        f.write("<html><body style='background:#222;color:#eee;font-family:sans-serif'>" + "".join(rows) + extra + "</body></html>")
    print(f"Contact sheets: {cdir}/  (python3 -m http.server 8080 -d {cdir}  then Cloud Shell Web preview, port 8080)")
    return report


# ---------- merge ----------

def ffmpeg_bin():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        sys.exit("ffmpeg not found. Run: pip install --user imageio-ffmpeg")


def probe(ff, path):
    err = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    return dur, ("Audio:" in err)


def font():
    for f in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "/System/Library/Fonts/Helvetica.ttc"]:
        if os.path.exists(f):
            return f
    return None


def card(ff, path, title, sub, seconds=3):
    f = font()
    vf = "format=yuv420p"
    if f:
        vf = (f"drawtext=fontfile={f}:text='{title}':fontcolor=0xedebe6:fontsize=110:x=(w-text_w)/2:y=(h/2)-120,"
              f"drawtext=fontfile={f}:text='{sub}':fontcolor=0xa6a49e:fontsize=48:x=(w-text_w)/2:y=(h/2)+30,"
              "drawbox=x=(iw/2)-160:y=(ih/2)-10:w=320:h=14:color=0x3d8bd9:t=fill,format=yuv420p")
    cmd = [ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=0x2a2c2e:s=1920x1080:r=30:d={seconds}",
           "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", str(seconds), "-vf", vf,
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-shortest", path]
    if subprocess.run(cmd).returncode != 0 and f:  # drawtext missing in this ffmpeg: plain card
        cmd[cmd.index("-vf") + 1] = "format=yuv420p"
        subprocess.run(cmd, check=True)


def normalise(ff, src, dst):
    dur, has_audio = probe(ff, src)
    vf = ("scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x2a2c2e,"
          "fps=30,setsar=1,format=yuv420p")
    cmd = [ff, "-y", "-loglevel", "error", "-i", src]
    if not has_audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest"]
    cmd += ["-map", "0:v:0", "-map", "0:a:0" if has_audio else "1:a:0", "-vf", vf,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "30",
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", dst]
    subprocess.run(cmd, check=True)
    return dur


def merge():
    ff = ffmpeg_bin()
    os.makedirs(CLIPS, exist_ok=True)
    os.makedirs(SCREEN, exist_ok=True)
    work = os.path.join(OUT, "norm")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    exts = (".mp4", ".mov", ".webm", ".m4v", ".mkv")
    sources = [p for d in (CLIPS, SCREEN) for p in glob.glob(os.path.join(d, "*")) if p.lower().endswith(exts) and ".rejected-" not in p]
    sources.sort(key=lambda p: os.path.basename(p).lower())
    if not sources:
        sys.exit("Nothing to merge: no clips in demo/out/clips or recordings in demo/screen.")
    parts, total = [], 0.0
    title = os.path.join(work, "000_title.mp4")
    card(ff, title, "DefectLah", "Point, say this, done.")
    parts.append(title); total += 3
    for i, src in enumerate(sources):
        dst = os.path.join(work, f"{i + 1:03d}.mp4")
        d = normalise(ff, src, dst)
        print(f"  {os.path.basename(src):40s} {d:6.1f} s")
        parts.append(dst); total += d
    end = os.path.join(work, "999_end.mp4")
    card(ff, end, "DefectLah", "Built with Gemini Live, Decision 1, Gemini 4 and Managed Agents")
    parts.append(end); total += 3
    lst = os.path.join(work, "list.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{p}'\n" for p in parts)
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    "-movflags", "+faststart", FINAL], check=True)
    dur, _ = probe(ff, FINAL)
    fi = info(ff, FINAL)
    print(f"\nFinal video: {FINAL}  ({dur:.1f} s, {fi['width']}x{fi['height']}, {fi['fps']:.0f} fps)")
    # Frames just before and after every cut, tiled into one sheet to eyeball the joins.
    cdir = os.path.join(OUT, "contact"); os.makedirs(cdir, exist_ok=True)
    tmp = os.path.join(work, "cuts"); os.makedirs(tmp, exist_ok=True)
    t, k = 0.0, 0
    for p in parts[:-1]:
        t += probe(ff, p)[0]
        for off in (-0.4, 0.4):
            k += 1
            subprocess.run([ff, "-y", "-loglevel", "error", "-ss", f"{max(0, t + off):.2f}", "-i", FINAL, "-frames:v", "1",
                            "-vf", "scale=480:-2", os.path.join(tmp, f"c{k:03d}.jpg")], check=False)
    subprocess.run([ff, "-y", "-loglevel", "error", "-framerate", "1", "-i", os.path.join(tmp, "c%03d.jpg"),
                    "-vf", f"tile=2x{max(1, k // 2)}", "-frames:v", "1", "-q:v", "4", os.path.join(cdir, "final_cuts.jpg")], check=False)
    print(f"Cut frames: {os.path.join(cdir, 'final_cuts.jpg')} (left = before each cut, right = after)")
    if dur > MAX_SECONDS:
        print(f"WARNING: {dur:.0f} s is over the 3:00 limit by {dur - MAX_SECONDS:.0f} s. Trim a screen recording and run --merge-only.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", help="Google Cloud project that pays for Vertex AI")
    ap.add_argument("--location", default="global", help="Vertex AI location for Gemini Omni (docs: global)")
    ap.add_argument("--bucket", help="gs:// bucket for the clips (default: gs://PROJECT-defectlah-demo, created if missing)")
    ap.add_argument("--only", help="comma-separated shot ids to generate")
    ap.add_argument("--merge-only", action="store_true")
    ap.add_argument("--check-only", action="store_true", help="only write specs and contact sheets for existing clips")
    ap.add_argument("--redo", action="store_true", help="with --only: move the existing clip aside and generate it again")
    ap.add_argument("--no-merge", action="store_true")
    ap.add_argument("--timeout", type=int, default=1500, help="seconds to wait for generation")
    args = ap.parse_args()
    with open(os.path.join(HERE, "shots.json")) as f:
        cfg = json.load(f)
    if args.check_only:
        check(cfg)
        return
    if not args.merge_only:
        if not args.project:
            sys.exit("--project is required to generate clips")
        generate(args, cfg)
        check(cfg, args.only.split(",") if args.only else None)
    if not args.no_merge:
        merge()
        check(cfg)


if __name__ == "__main__":
    main()
