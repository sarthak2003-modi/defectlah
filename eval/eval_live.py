"""Run the labelled photoset through the deployed DefectLah cascade, the same way a voice log does.

For each photo: POST /api/check (Decision 1) with the issues already logged in that tab, apply the app's
thresholds (defect < 0.15 -> not an issue, usable < 0.2 -> retake, match > 0.7 -> merged), and only then
POST /api/triage (Gemini 4). Writes eval/runs/live-<time>.json, eval/results.md and eval/boxes/*.jpg.

    python3 eval/eval_live.py [--base https://defectlah-iut24lonza-as.a.run.app]
"""
import argparse
import base64
import csv
import datetime
import io
import json
import statistics
import time
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

HERE = Path(__file__).parent
UA = {"User-Agent": "DefectLahEval/1.0 (https://github.com/sarthak2003-modi/defectlah)"}


def fetch(url: str) -> Image.Image:
    for attempt in range(4):
        r = httpx.get(url, headers=UA, timeout=30)
        if r.status_code == 200:
            return Image.open(io.BytesIO(r.content)).convert("RGB")
        time.sleep(8)
    raise RuntimeError(f"{r.status_code} for {url}")


def frame_b64(im: Image.Image) -> str:
    """Match the app's captureFrame(): 768 px wide JPEG at quality 72."""
    w = 768
    h = round(im.height * w / im.width)
    buf = io.BytesIO()
    im.resize((w, h)).save(buf, "JPEG", quality=72)
    return base64.b64encode(buf.getvalue()).decode()


def crop(im: Image.Image, spec: str) -> Image.Image:
    if not spec:
        return im
    x0, y0, x1, y1 = (float(v) for v in spec.split(","))
    return im.crop((int(x0 * im.width), int(y0 * im.height), int(x1 * im.width), int(y1 * im.height)))


def draw_box(im: Image.Image, box, label: str) -> Image.Image:
    im = im.copy()
    im.thumbnail((480, 480))
    d = ImageDraw.Draw(im)
    if isinstance(box, list) and len(box) == 4:
        y0, x0, y1, x1 = (float(v) / 1000 for v in box)
        d.rectangle([x0 * im.width, y0 * im.height, x1 * im.width, y1 * im.height], outline=(61, 139, 217), width=4)
    d.rectangle([0, im.height - 22, im.width, im.height], fill=(20, 20, 20))
    d.text((6, im.height - 18), label[:70], fill=(240, 240, 240))
    return im


def pctl(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="https://defectlah-iut24lonza-as.a.run.app")
    ap.add_argument("--pause", type=float, default=1.5)
    args = ap.parse_args()
    api = httpx.Client(base_url=args.base, timeout=90)
    cfg = api.get("/api/config").json()
    if cfg.get("needsPasscode"):
        raise SystemExit("The app needs a passcode; this script only runs against an open deployment.")

    rows = list(csv.DictReader(open(HERE / "photoset.csv")))
    # Originals first, repeats last, grouped by tab, like a walk through each tab.
    rows.sort(key=lambda r: (r["kind"], r["label"] == "repeat"))
    known = {}      # kind -> [{id, description, room}]
    logged_as = {}  # photo id -> logged issue id
    images = {}
    results = []
    next_id = 1
    (HERE / "boxes").mkdir(exist_ok=True)

    for r in rows:
        src = r["url"]
        if src not in images:
            images[src] = fetch(src)
        im = crop(images[src], r["crop"])
        b64 = frame_b64(im)
        kind = r["kind"]
        k = known.setdefault(kind, [])
        res = {"id": r["id"], "kind": kind, "label": r["label"], "expected": r["expected"], "repeat_of": r["repeat_of"], "note": r["note"]}
        t0 = time.perf_counter()
        g = api.post("/api/check", json={"image": b64, "known": k, "kind": kind})
        res["check_wall_ms"] = round((time.perf_counter() - t0) * 1000)
        if g.status_code != 200:
            res.update(outcome="error", error=f"check {g.status_code} {g.text[:120]}")
            results.append(res)
            continue
        g = g.json()
        res.update(defect=g.get("defect"), usable=g.get("usable"), which=g.get("which"), which_prob=g.get("whichProb"), gate_ms=g.get("ms"))
        if g.get("defect") is not None and g["defect"] < 0.15:
            res["outcome"] = "rejected_by_gate"
        elif g.get("usable") is not None and g["usable"] < 0.2:
            res["outcome"] = "retake"
        elif g.get("which") and g["which"] != "new" and (g.get("whichProb") or 0) > 0.7:
            res["outcome"] = "merged"
            res["merged_into"] = int(g["which"][1:])
        else:
            time.sleep(args.pause)
            t1 = time.perf_counter()
            tr = api.post("/api/triage", json={"frames": [b64], "note": "this one", "room": "", "known": k, "kind": kind})
            res["triage_wall_ms"] = round((time.perf_counter() - t1) * 1000)
            if tr.status_code != 200:
                res.update(outcome="error", error=f"triage {tr.status_code} {tr.text[:120]}")
                results.append(res)
                continue
            tr = tr.json()
            res.update(g4_ms=tr.get("ms"), is_defect=tr.get("is_defect"), description=tr.get("description"), category=tr.get("trade"),
                       severity=tr.get("severity"), box_2d=tr.get("box_2d"), duplicate_of=tr.get("duplicate_of"))
            if tr.get("duplicate_of") and any(x["id"] == tr["duplicate_of"] for x in k):
                res["outcome"] = "merged"
                res["merged_into"] = tr["duplicate_of"]
            elif tr.get("is_defect") is False:
                res["outcome"] = "rejected_by_gemini4"
            else:
                res["outcome"] = "logged"
                res["issue_id"] = next_id
                k.append({"id": next_id, "description": tr.get("description", ""), "room": tr.get("room", "")})
                logged_as[r["id"]] = next_id
                next_id += 1
                draw_box(im, tr.get("box_2d"), f"{r['id']}: {tr.get('description', '')}").save(HERE / "boxes" / f"{r['id']}.jpg", quality=70)
        if res.get("outcome") == "merged" and r["repeat_of"]:
            res["merged_correctly"] = res.get("merged_into") == logged_as.get(r["repeat_of"])
        if res.get("outcome") == "logged" and res.get("category") is not None and r["expected"]:
            res["category_ok"] = res["category"] in r["expected"].split("|")
        results.append(res)
        print(f"{r['id']:22} {r['label']:9} -> {res['outcome']:20} defect={res.get('defect')} usable={res.get('usable')} cat={res.get('category')}")
        time.sleep(args.pause)

    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    (HERE / "runs").mkdir(exist_ok=True)
    out = {"base": args.base, "live_model": cfg.get("liveModel"), "time_utc": stamp, "results": results}
    (HERE / "runs" / f"live-{stamp}.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(summary(results), indent=2))


def summary(results):
    d = [r for r in results if r["label"] == "defect"]
    n = [r for r in results if r["label"] == "decoy"]
    rep = [r for r in results if r["label"] == "repeat"]
    logged = [r for r in results if r.get("outcome") == "logged"]
    cat = [r for r in logged if "category_ok" in r]
    gate = [r["gate_ms"] for r in results if r.get("gate_ms")]
    g4 = [r["g4_ms"] for r in results if r.get("g4_ms")]
    return {
        "defects_logged": f"{sum(r.get('outcome') == 'logged' for r in d)}/{len(d)}",
        "decoys_rejected": f"{sum(r.get('outcome') in ('rejected_by_gate', 'rejected_by_gemini4') for r in n)}/{len(n)}",
        "repeats_merged_correctly": f"{sum(bool(r.get('merged_correctly')) for r in rep)}/{len(rep)}",
        "category_correct": f"{sum(r['category_ok'] for r in cat)}/{len(cat)}",
        "decision1_ms_median": statistics.median(gate) if gate else None, "decision1_ms_p90": pctl(gate, 0.9),
        "gemini4_ms_median": statistics.median(g4) if g4 else None, "gemini4_ms_p90": pctl(g4, 0.9),
    }


if __name__ == "__main__":
    main()
