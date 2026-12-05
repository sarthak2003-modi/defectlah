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


def gcs_download(uri, dest, attempts=30):
    """Download gs://bucket/object. gsutil first (reliable in Cloud Shell), then the JSON API with Range resume."""
    for _ in range(3):
        try:
            r = subprocess.run(["gsutil", "-q", "cp", uri, dest + ".gs"], capture_output=True, text=True, timeout=180)
            if r.returncode == 0 and os.path.getsize(dest + ".gs") > 0:
                os.replace(dest + ".gs", dest)
                return
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass
    import socket
    import urllib.parse
    bucket, name = uri[5:].split("/", 1)
    url = f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{urllib.parse.quote(name, safe='')}?alt=media"
    part = dest + ".part"
    for i in range(attempts):
        have = os.path.getsize(part) if os.path.exists(part) else 0
        headers = {"Authorization": f"Bearer {token()}"}
        if have:
            headers["Range"] = f"bytes={have}-"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as r, open(part, "ab" if have else "wb") as f:
                if have and r.status != 206:
                    f.truncate(0)
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
            os.replace(part, dest)
            return
        except urllib.error.HTTPError as e:
            if e.code == 416:  # already complete
                os.replace(part, dest)
                return
            print(f"    download retry {i + 1}: HTTP {e.code}")
        except (socket.timeout, TimeoutError, ConnectionError, urllib.error.URLError) as e:
            print(f"    download stalled at {os.path.getsize(part) if os.path.exists(part) else 0} bytes, resuming ({i + 1})")
    raise RuntimeError(f"could not download {uri}")


def fetch_from(prefix):
    """Collect already-generated clips from gs://bucket/clips-XXXX/<shot id>/... without regenerating them."""
    import urllib.parse
    os.makedirs(CLIPS, exist_ok=True)
    bucket, pre = prefix[5:].split("/", 1)
    url = f"https://storage.googleapis.com/storage/v1/b/{bucket}/o?prefix={urllib.parse.quote(pre)}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token()}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        items = json.loads(r.read().decode()).get("items", [])
    for it in items:
        name = it["name"]
        if not name.endswith(".mp4"):
            continue
        sid = name[len(pre):].strip("/").split("/")[0]
        dest = os.path.join(CLIPS, sid + ".mp4")
        if os.path.exists(dest):
            print(f"  have {sid}")
            continue
        gcs_download(f"gs://{bucket}/{name}", dest)
        print(f"  fetched {sid} ({int(it.get('size', 0)) // 1024} KB)")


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
                    gcs_download(hit[1], dest)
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


# ---------- highlights: a real Gemini 4 call on a frame, drawn in the app's look ----------

HL = os.path.join(OUT, "highlight")
TRADES = ["tiling", "painting", "carpentry", "plumbing", "electrical", "windows and doors", "plastering", "flooring", "other"]
# Same prompt as /api/triage in main.py (New flat profile), for one frame.
TRIAGE = """You are inspecting a new HDB flat in Singapore for defects.
You get 1 camera frame(s) in time order (the last one is newest), what the user said, and the defects already logged.
Pick the frame that best shows the defect the user means (0-based index), then describe it.
Return ONLY JSON with these keys:
{{"frame": int, "is_defect": bool (true if a real defect is visible), "defect_type": str, "element": str (the part or object affected), "room": str (the room),
 "trade": one of {trades} (the trade), "severity": "minor" | "moderate" | "major",
 "description": str (max 12 words, plain English), "box_2d": [ymin, xmin, ymax, xmax] (0-1000, around the defect in the chosen frame),
 "duplicate_of": int or null (id of an already-logged defect this is the same as), "say": str (one short sentence to say aloud)}}
Rules: pencil marks, shadows, reflections, dust and stickers are NOT defects (is_defect false). If unsure of the room, use the hint.
User said: "{note}"
Room hint: "{room}"
Already logged: []
"""


def gemini4(project, model, jpg_path, note, room):
    import base64
    with open(jpg_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    body = {"contents": [{"role": "user", "parts": [
        {"inlineData": {"mimeType": "image/jpeg", "data": b64}},
        {"text": TRIAGE.format(trades=json.dumps(TRADES), note=note.replace('"', "'"), room=room)}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}
    urls = [f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/global/publishers/google/models/{model}:generateContent",
            f"https://us-central1-aiplatform.googleapis.com/v1/projects/{project}/locations/us-central1/publishers/google/models/{model}:generateContent"]
    last = None
    for u in urls:
        try:
            t0 = time.time()
            r = http("POST", u, body)
            text = "".join(p.get("text", "") for c in r.get("candidates", [])[:1] for p in c.get("content", {}).get("parts", []))
            out = json.loads(text)
            out["_ms"] = int((time.time() - t0) * 1000)
            out["_endpoint"] = u.split("/locations/")[1].split("/")[0]
            return out
        except Exception as e:
            last = e
    raise RuntimeError(f"Gemini 4 call failed: {last}")


def load_font(size):
    from PIL import ImageFont
    cands = [os.path.join(HERE, "fonts", "Archivo.ttf"), "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
             "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
    for c in cands:
        if os.path.exists(c):
            f = ImageFont.truetype(c, size)
            try:
                f.set_variation_by_name("Bold")
            except Exception:
                pass
            return f
    return ImageFont.load_default()


def draw_overlay(src_jpg, dst_png, res, n):
    from PIL import Image, ImageDraw, ImageEnhance
    im = Image.open(src_jpg).convert("RGB")
    W, H = im.size
    im = ImageEnhance.Brightness(im).enhance(0.8)
    d = ImageDraw.Draw(im)
    y0, x0, y1, x1 = [float(v) for v in res["box_2d"]]
    bx = [x0 / 1000 * W, y0 / 1000 * H, x1 / 1000 * W, y1 / 1000 * H]
    pad = W * 0.01
    bx = [bx[0] - pad, bx[1] - pad, bx[2] + pad, bx[3] + pad]
    lw = max(4, W // 240)
    d.rounded_rectangle(bx, radius=W // 120, outline=(14, 42, 71), width=lw + 6)
    d.rounded_rectangle(bx, radius=W // 120, outline=(61, 139, 217), width=lw)
    # Tape strip with the label, like the defect cards in the app.
    label = f"#{n}  {res.get('description', '').rstrip('.')}"
    meta = ", ".join(x for x in [res.get("element"), res.get("trade"), res.get("severity")] if x)
    f1, f2 = load_font(max(20, W // 34)), load_font(max(14, W // 60))
    tw = max(d.textlength(label, font=f1), d.textlength(meta, font=f2)) + W * 0.04
    th = f1.size + f2.size + W * 0.03
    strip = Image.new("RGBA", (int(tw), int(th)), (61, 139, 217, 255))
    sd = ImageDraw.Draw(strip)
    sd.text((W * 0.02, W * 0.008), label, font=f1, fill=(14, 42, 71))
    sd.text((W * 0.02, W * 0.012 + f1.size), meta, font=f2, fill=(14, 42, 71))
    strip = strip.rotate(2.5, expand=True, resample=Image.BICUBIC)
    sx = int(min(max(bx[0], W * 0.03), W - strip.width - W * 0.03))
    margin = H * 0.02
    if bx[1] - strip.height - margin > H * 0.03:            # room above the box
        sy = int(bx[1] - strip.height - margin)
    elif bx[3] + margin + strip.height < H * 0.86:           # room below, clear of the chip row
        sy = int(bx[3] + margin)
    else:                                                    # tall box: inside it, near the top
        sy = int(max(bx[1] + margin, H * 0.03))
        sx = int(min(max(bx[0] + W * 0.02, W * 0.03), W - strip.width - W * 0.03))
    im.paste(strip, (sx, sy), strip)
    chip = "Gemini 4 named and boxed this frame"
    f3 = load_font(max(12, W // 80))
    cw = d.textlength(chip, font=f3) + W * 0.02
    d.rounded_rectangle([W - W * 0.03 - cw, H * 0.9, W - W * 0.03, H * 0.9 + f3.size + H * 0.025], radius=8, fill=(42, 44, 46))
    d.text((W - W * 0.03 - cw + W * 0.01, H * 0.9 + H * 0.012), chip, font=f3, fill=(237, 235, 230))
    im.save(dst_png)


def highlights(args, cfg):
    ff = ffmpeg_bin()
    os.makedirs(HL, exist_ok=True)
    model = cfg.get("triage_model", "gemini-4-hydrogen")
    n = 0
    for s in cfg["shots"]:
        if not s.get("highlight"):
            continue
        clip = os.path.join(CLIPS, s["id"] + ".mp4")
        if not os.path.exists(clip):
            print(f"  {s['id']}: no clip yet")
            continue
        dur = info(ff, clip)["duration"]
        done = False
        saved = os.path.join(HL, s["id"] + ".json")
        fracs = s.get("hl_at", [0.8, 0.6, 0.92, 0.45])
        if os.path.exists(saved) and not getattr(args, "fresh", False):
            with open(saved) as f:
                prev = json.load(f)
            fracs = [prev["t"] / dur] + [x for x in fracs if abs(x * dur - prev["t"]) > 0.05]
        for frac in fracs:
            t = round(dur * frac, 2)
            jpg = os.path.join(HL, f"{s['id']}_{int(frac * 100)}.jpg")
            subprocess.run([ff, "-y", "-loglevel", "error", "-ss", str(t), "-i", clip, "-frames:v", "1", "-q:v", "2", jpg], check=True)
            try:
                if os.path.exists(saved) and not getattr(args, "fresh", False) and abs(json.load(open(saved))["t"] - t) < 0.05:
                    res = json.load(open(saved)); res.setdefault("_ms", 0); res["_endpoint"] = "saved result"
                else:
                    res = gemini4(args.project, model, jpg, s.get("hl_note", "this"), s.get("hl_room", ""))
            except Exception as e:
                print(f"  {s['id']} @ {t}s: {e}")
                break
            box = res.get("box_2d")
            ok = res.get("is_defect") is True and isinstance(box, list) and len(box) == 4
            print(f"  {s['id']} @ {t}s: Gemini 4 ({res['_ms']} ms, {res['_endpoint']}): is_defect={res.get('is_defect')} "
                  f"\"{res.get('description')}\" [{res.get('trade')}, {res.get('severity')}] box={box}")
            if not ok:
                continue
            n += 1
            png = os.path.join(HL, s["id"] + "_hl.png")
            draw_overlay(jpg, png, res, n)
            res.update({"shot": s["id"], "t": t, "frame": os.path.basename(jpg)})
            with open(os.path.join(HL, s["id"] + ".json"), "w") as f:
                json.dump(res, f, indent=2)
            enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2"]
            has_audio = info(ff, clip)["audio"]
            a_in = [] if has_audio else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            amap = ["-map", "0:v:0", "-map", "0:a:0" if has_audio else "1:a:0"]
            subprocess.run([ff, "-y", "-loglevel", "error", "-i", clip] + a_in + ["-t", str(t)] + amap + enc +
                           [os.path.join(HL, s["id"] + "_a.mp4")], check=True)
            subprocess.run([ff, "-y", "-loglevel", "error", "-ss", str(t), "-i", clip] + a_in + amap + enc + ["-shortest"] * (not has_audio) +
                           [os.path.join(HL, s["id"] + "_c.mp4")], check=True)
            subprocess.run([ff, "-y", "-loglevel", "error", "-loop", "1", "-framerate", "30", "-i", png, "-f", "lavfi", "-i",
                            "anullsrc=r=48000:cl=stereo", "-t", str(args.hold), "-vf", "fade=t=in:st=0:d=0.15,format=yuv420p"] + enc +
                           [os.path.join(HL, s["id"] + "_b.mp4")], check=True)
            done = True
            break
        if not done:
            print(f"  {s['id']}: no highlight (Gemini 4 did not confirm a defect in the frames tried)")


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
              f"drawtext=fontfile={f}:text='{sub}':fontcolor=0xa6a49e:fontsize=77:x=(w-text_w)/2:y=(h/2)+40,"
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
    expanded = []
    for p in sources:
        sid = os.path.basename(p).rsplit(".", 1)[0]
        pieces = [os.path.join(HL, f"{sid}_{k}.mp4") for k in "abc"]
        expanded += pieces if p.startswith(CLIPS) and all(os.path.exists(x) for x in pieces) else [p]
    sources = expanded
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


# ---------- cuts: Cut A (montage) and Cut B (short), with placeholders for screen recordings ----------

def _textfile(work, text):
    path = os.path.join(work, f"t{abs(hash(text)) % 10**8}.txt")
    with open(path, "w") as f:
        f.write(text)
    return path


def _font_path():
    f = os.path.join(HERE, "fonts", "Archivo.ttf")
    return f if os.path.exists(f) else font()


ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30",
       "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"]


def placeholder(ff, work, dst, text, seconds):
    fp = _font_path()
    vf = "format=yuv420p"
    if fp:
        t1 = _textfile(work, "Screen recording goes here")
        t2 = _textfile(work, text)
        t3 = _textfile(work, f"{seconds:.0f} s slot")
        vf = (f"drawbox=x=160:y=300:w=1600:h=480:color=0x45494d:t=4,"
              f"drawtext=fontfile={fp}:textfile={t1}:fontcolor=0xa6a49e:fontsize=40:x=(w-text_w)/2:y=380,"
              f"drawtext=fontfile={fp}:textfile={t2}:fontcolor=0xedebe6:fontsize=56:x=(w-text_w)/2:y=500,"
              f"drawtext=fontfile={fp}:textfile={t3}:fontcolor=0xe9a23b:fontsize=36:x=(w-text_w)/2:y=640,format=yuv420p")
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=0x34373a:s=1920x1080:r=30:d={seconds}",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", str(seconds), "-vf", vf] + ENC + ["-shortest", dst], check=True)


def add_labels(ff, work, src, dst, labels):
    """Tape-strip labels (app palette) drawn over a normalised 1920x1080 segment. Each label: text, start, end, row."""
    fp = _font_path()
    if not fp or not labels:
        shutil.copy(src, dst)
        return
    parts = []
    for lb in labels:
        tf = _textfile(work, lb["text"])
        size = int(lb.get("size", 44)); step = int(size * 2.1)
        y = 90 + step * int(lb.get("row", 0)) if lb.get("pos", "top") == "top" else 1080 - 60 - size - step * int(lb.get("row", 0))
        x = "w-text_w-110" if lb.get("align") == "right" else "110"
        st, en = float(lb.get("start", 0)), float(lb.get("end", 9999))
        parts.append(f"drawtext=fontfile={fp}:textfile={tf}:fontsize={lb.get('size', 44)}:fontcolor=0x0e2a47:"
                     f"box=1:boxcolor=0x3d8bd9:boxborderw=18:x={x}:y={y}:enable='between(t,{st},{en})'")
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", src, "-vf", ",".join(parts)] + ENC + [dst], check=True)


def screen_file(name):
    for p in sorted(glob.glob(os.path.join(SCREEN, name + ".*"))):
        if p.lower().endswith((".mp4", ".mov", ".webm", ".m4v", ".mkv")):
            return p
    return None


KIND = {}  # segment path -> "omni" | "screen" | "" (cards, placeholders)


def freeze_piece(ff, work, sid, zoom):
    """Rebuild the highlight freeze: keep the clip's ambience under it (no dead silence) and, if asked,
    slowly zoom into the box Gemini 4 drew, centred on that box."""
    png = os.path.join(HL, sid + "_hl.png"); meta = os.path.join(HL, sid + ".json"); clip = os.path.join(CLIPS, sid + ".mp4")
    old = os.path.join(HL, sid + "_b.mp4")
    if not (os.path.exists(png) and os.path.exists(meta) and os.path.exists(clip)):
        return old
    res = json.load(open(meta)); hold = probe(ff, old)[0] if os.path.exists(old) else 1.5
    hold = max(1.5, round(hold, 2)) + (0.5 if zoom else 0)
    frames = int(round(hold * 30)); t = float(res.get("t", 0))
    if zoom and isinstance(res.get("box_2d"), list) and len(res["box_2d"]) == 4:
        y0, x0, y1, x1 = [float(v) / 1000 for v in res["box_2d"]]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        z = f"min(1+0.55*on/{frames},1.55)"
        vf = (f"scale=3840:-2,zoompan=z='{z}':x='max(0,min(iw-iw/zoom,iw*{cx:.4f}-iw/zoom/2))':"
              f"y='max(0,min(ih-ih/zoom,ih*{cy:.4f}-ih/zoom/2))':d={frames}:s=1920x1080:fps=30,fade=t=in:st=0:d=0.15,format=yuv420p")
    else:
        vf = "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps=30,fade=t=in:st=0:d=0.15,format=yuv420p"
    dst = os.path.join(work, f"{sid}_freeze.mp4")
    has_audio = probe(ff, clip)[1]
    a_in = ["-ss", str(t), "-i", clip] if has_audio else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    loop = ["-loop", "1", "-framerate", "30", "-i", png] if not zoom else ["-i", png]
    subprocess.run([ff, "-y", "-loglevel", "error"] + loop + a_in + ["-map", "0:v:0", "-map", "1:a:0", "-t", str(hold), "-vf", vf] + ENC + [dst], check=True)
    return dst


def smooth_audio(ff, work, path, kind):
    """Loudness by kind (screen recordings to -16 LUFS, Omni ambience lifted to -20 LUFS) and a 0.15 s fade at both ends,
    so every cut gets a 0.3 s audio transition instead of a pop or a drop to dead silence."""
    dur = probe(ff, path)[0]
    if dur < 0.4:
        return path
    norm = {"screen": "loudnorm=I=-16:TP=-1.5:LRA=11,", "omni": "loudnorm=I=-20:TP=-2:LRA=11,"}.get(kind, "")
    af = f"{norm}aresample=48000,afade=t=in:st=0:d=0.15,afade=t=out:st={max(0, dur - 0.15):.3f}:d=0.15"
    dst = path[:-4] + "_a.mp4"
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", path, "-c:v", "copy", "-af", af,
                    "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", dst], check=True)
    return dst


def build_cut(cut_name, entries):
    ff = ffmpeg_bin()
    work = os.path.join(OUT, f"cut{cut_name}")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    segs, k = [], 0

    def nxt():
        nonlocal k
        k += 1
        return os.path.join(work, f"{k:03d}.mp4")

    for e in entries:
        made = []
        if e.get("title") or e.get("end"):
            dst = nxt()
            card(ff, dst, e.get("line1", "DefectLah"), e.get("line2", "Point, say this, done."), e.get("seconds", 3))
            made.append(dst)
        elif e.get("clip"):
            sid = e["clip"]
            pieces = [os.path.join(HL, f"{sid}_{x}.mp4") for x in "abc"]
            srcs = pieces if all(os.path.exists(x) for x in pieces) else [os.path.join(CLIPS, sid + ".mp4")]
            if srcs == pieces:
                srcs = [pieces[0], freeze_piece(ff, work, sid, e.get("zoom")), pieces[2]]
            for i, src in enumerate(srcs):
                if not os.path.exists(src):
                    print(f"  ({cut_name}) missing clip {sid}, skipped")
                    continue
                dst = nxt(); normalise(ff, src, dst)
                if len(srcs) == 3 and i == 0 and e.get("pre") and probe(ff, dst)[0] > float(e["pre"]) + 0.2:
                    cut = nxt(); subprocess.run([ff, "-y", "-loglevel", "error", "-sseof", f"-{e['pre']}", "-i", dst] + ENC + [cut], check=True); dst = cut
                if len(srcs) == 3 and i == 2 and e.get("post") and probe(ff, dst)[0] > float(e["post"]) + 0.2:
                    cut = nxt(); subprocess.run([ff, "-y", "-loglevel", "error", "-i", dst, "-t", str(e["post"])] + ENC + [cut], check=True); dst = cut
                if e.get("start") and len(srcs) == 1:  # trim the head (e.g. a pop-in in the first second)
                    cut = nxt(); subprocess.run([ff, "-y", "-loglevel", "error", "-ss", str(e["start"]), "-i", dst] + ENC + [cut], check=True); dst = cut
                if e.get("max") and probe(ff, dst)[0] > float(e["max"]) + 0.2 and len(srcs) == 1:
                    cut = nxt(); subprocess.run([ff, "-y", "-loglevel", "error", "-i", dst, "-t", str(e["max"])] + ENC + [cut], check=True); dst = cut
                made.append(dst); KIND[dst] = "omni"
        elif e.get("screen"):
            src = screen_file(e["screen"])
            if not src:
                dst = nxt(); placeholder(ff, work, dst, e.get("placeholder", e["screen"]), e.get("seconds", 10)); made.append(dst)
                jc = e.get("jumpcut")
                if jc and jc.get("label"):  # show where the label will sit
                    lab = nxt(); add_labels(ff, work, dst, lab, [{"text": jc["label"], "start": 0, "end": e.get("seconds", 10), "align": "right", "size": jc.get("size", 70)}]); made[-1] = lab
            else:
                full = nxt(); normalise(ff, src, full); KIND[full] = "screen"
                if e.get("from"):  # skip the first seconds of a long screen recording
                    cut = nxt(); subprocess.run([ff, "-y", "-loglevel", "error", "-ss", str(e["from"]), "-i", full] + ENC + [cut], check=True)
                    full = cut; KIND[full] = "screen"
                if e.get("max") and probe(ff, full)[0] > float(e["max"]) + 0.2 and not e.get("jumpcut"):
                    cut = nxt(); subprocess.run([ff, "-y", "-loglevel", "error", "-i", full, "-t", str(e["max"])] + ENC + [cut], check=True)
                    full = cut; KIND[full] = "screen"
                jc = e.get("jumpcut")
                if jc:
                    dur = probe(ff, full)[0]
                    head, tail = float(jc.get("head", 5)), float(jc.get("tail", 8))
                    if dur > head + tail + 1:
                        h = nxt(); subprocess.run([ff, "-y", "-loglevel", "error", "-i", full, "-t", str(head)] + ENC + [h], check=True); KIND[h] = "screen"
                        t = nxt(); subprocess.run([ff, "-y", "-loglevel", "error", "-ss", str(dur - tail), "-i", full] + ENC + [t], check=True)
                        tl = nxt(); KIND[tl] = "screen"; add_labels(ff, work, t, tl, [{"text": jc.get("label", "later"), "start": 0, "end": 2.5, "align": "right", "size": jc.get("size", 70)}])
                        made += [h, tl]
                    else:
                        made.append(full)
                else:
                    made.append(full)
        if e.get("vo") and made:  # replace this slot's audio with a recorded voice-over, if there is one
            vo = next((v for v in sorted(glob.glob(os.path.join(SCREEN, e["vo"] + ".*")))
                       if v.lower().endswith((".m4a", ".mp3", ".wav", ".aac", ".mp4", ".mov", ".webm"))), None)
            if vo:
                seg = made[-1]; sd, vd = probe(ff, seg)[0], probe(ff, vo)[0]
                vf = ["-vf", f"tpad=stop_mode=clone:stop_duration={vd - sd + 0.3:.2f}"] if vd > sd else []
                dst = nxt()
                subprocess.run([ff, "-y", "-loglevel", "error", "-i", seg, "-i", vo, "-map", "0:v:0", "-map", "1:a:0"] + vf +
                               ENC + ["-af", "apad", "-t", f"{max(sd, vd + 0.3):.2f}", "-c:a", "aac", "-b:a", "160k", dst], check=True)
                KIND[dst] = "screen"; made[-1] = dst
                print(f"  ({cut_name}) voice-over {os.path.basename(vo)} on {e.get('screen')}")
        if e.get("labels") and made:  # labels over the last segment of this entry
            last = made[-1]; lab = nxt(); add_labels(ff, work, last, lab, e["labels"]); KIND[lab] = KIND.get(last, ""); made[-1] = lab
        segs += made
    segs = [smooth_audio(ff, work, p, KIND.get(p, "")) for p in segs]
    lst = os.path.join(work, "list.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{p}'\n" for p in segs)
    out = os.path.join(OUT, f"defectlah-cut{cut_name}.mp4")
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-movflags", "+faststart", out], check=True)
    dur = probe(ff, out)[0]
    real = sum(1 for e in entries if e.get("screen") and screen_file(e["screen"]))
    print(f"Cut {cut_name}: {out}  {dur:.1f} s  ({real} of {sum(1 for e in entries if e.get('screen'))} screen recordings present)"
          + ("  OVER 3:00" if dur > MAX_SECONDS else ""))
    cdir = os.path.join(OUT, "contact"); os.makedirs(cdir, exist_ok=True)
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", out, "-vf", f"fps=1/{max(2, dur / 24):.2f},scale=320:-2,tile=6x4",
                    "-frames:v", "1", "-q:v", "4", os.path.join(cdir, f"cut{cut_name}.jpg")], check=False)
    return out, dur


def build_cuts(which):
    with open(os.path.join(HERE, "cuts.json")) as f:
        cuts = json.load(f)
    for name in (which or list(cuts)):
        build_cut(name, cuts[name])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", help="Google Cloud project that pays for Vertex AI")
    ap.add_argument("--location", default="global", help="Vertex AI location for Gemini Omni (docs: global)")
    ap.add_argument("--bucket", help="gs:// bucket for the clips (default: gs://PROJECT-defectlah-demo, created if missing)")
    ap.add_argument("--only", help="comma-separated shot ids to generate")
    ap.add_argument("--merge-only", action="store_true")
    ap.add_argument("--cuts", nargs="*", help="build the cuts in cuts.json (default: all), e.g. --cuts A B")
    ap.add_argument("--fetch-from", help="gs://bucket/clips-XXXX: download clips already generated there, then check them")
    ap.add_argument("--highlights", action="store_true", help="call Gemini 4 on frames of the highlight shots and build freeze-frame inserts")
    ap.add_argument("--hold", type=float, default=1.5, help="seconds to hold each highlight")
    ap.add_argument("--fresh", action="store_true", help="with --highlights: ignore saved Gemini 4 results and call again")
    ap.add_argument("--check-only", action="store_true", help="only write specs and contact sheets for existing clips")
    ap.add_argument("--redo", action="store_true", help="with --only: move the existing clip aside and generate it again")
    ap.add_argument("--no-merge", action="store_true")
    ap.add_argument("--timeout", type=int, default=1500, help="seconds to wait for generation")
    args = ap.parse_args()
    with open(os.path.join(HERE, "shots.json")) as f:
        cfg = json.load(f)
    if args.cuts is not None:
        build_cuts(args.cuts)
        return
    if args.fetch_from:
        fetch_from(args.fetch_from.rstrip("/"))
        check(cfg)
        return
    if args.highlights:
        if not args.project:
            sys.exit("--project is required for --highlights (Gemini 4 runs on Vertex AI in that project)")
        highlights(args, cfg)
        return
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
