"""Benchmark: plain Gemini 4 on every frame vs DefectLah's cascade (Decision 1 gate, then Gemini 4).

Runs a labelled ~60 s walk-through (eval/bench_stream.csv, 1 frame per second) against the LIVE app's HTTP
endpoints, exactly as the app calls them. Gemini Live is not involved: it can't be reached from the machine
that ran this (WebSocket blocked by its egress proxy), so this measures the vision cascade only.

  CASCADE  every frame -> POST /api/check (Decision 1, with the running list of logged items).
           Frames with defect >= 0.15, usable >= 0.2 and no known match above 0.7 -> POST /api/triage (Gemini 4).
           These are the app's thresholds for a spoken "this". The background scan uses defect > 0.85;
           that operating point is replayed offline from the same recorded scores (no extra calls).
  PLAIN    every frame -> POST /api/triage (Gemini 4) with the same running list, so Gemini 4 can use its own
           duplicate_of check. is_defect true and not a duplicate -> a new logged item.

Usage: python eval/bench_cascade.py [--base URL] [--arms cascade,plain] [--resume]
Writes eval/bench_results.json; eval/bench_report.py turns it into eval/bench_results.md.
"""
import argparse
import base64
import csv
import io
import json
import statistics
import time
from pathlib import Path

import httpx
from PIL import Image

HERE = Path(__file__).parent
UA = {"User-Agent": "DefectLahEval/1.0 (https://github.com/sarthak2003-modi/defectlah)"}
CACHE = Path("/tmp/bench/src")
GATE_DEFECT, GATE_USABLE, GATE_MATCH, SCAN_DEFECT = 0.15, 0.2, 0.7, 0.85


def load_sources():
    return {r["source"]: r["url"] for r in csv.DictReader(open(HERE / "bench_sources.csv"))}


def fetch(name, url):
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / f"{name}.jpg"
    if p.exists():
        return Image.open(p).convert("RGB")
    for _ in range(6):
        r = httpx.get(url, headers=UA, timeout=40, follow_redirects=True)
        if r.status_code == 200:
            im = Image.open(io.BytesIO(r.content)).convert("RGB")
            im.save(p, quality=92)
            return im
        time.sleep(15)
    raise RuntimeError(f"{r.status_code} for {url}")


def frame_b64(im, crop):
    """Crop, then encode like the app's captureFrame(): 768 px wide JPEG, quality 72."""
    x0, y0, x1, y1 = (float(v) for v in crop.split(","))
    im = im.crop((int(x0 * im.width), int(y0 * im.height), int(x1 * im.width), int(y1 * im.height)))
    h = round(im.height * 768 / im.width)
    buf = io.BytesIO()
    im.resize((768, h)).save(buf, "JPEG", quality=72)
    return base64.b64encode(buf.getvalue()).decode()


class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.http = httpx.Client(timeout=90)
        self.waited_429 = 0.0

    def post(self, path, body):
        for attempt in range(60):
            t0 = time.perf_counter()
            r = self.http.post(self.base + path, json=body)
            wall = (time.perf_counter() - t0) * 1000
            if r.status_code == 429:
                self.waited_429 += 20
                time.sleep(20)
                continue
            if r.status_code >= 500 and attempt < 3:
                time.sleep(5)
                continue
            data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {"error": r.text[:200]}
            data["_status"] = r.status_code
            data["_wall_ms"] = round(wall)
            return data
        raise RuntimeError("gave up after repeated 429s")


def run_cascade(cl, frames):
    known, items, log = [], [], []
    for f in frames:
        rec = {"frame": f["frame"], "label": f["label"], "defect_id": f["defect_id"]}
        g = cl.post("/api/check", {"image": f["b64"], "known": known, "kind": "flat"})
        rec["check"] = {k: g.get(k) for k in ("defect", "usable", "which", "whichProb", "ms", "usage", "_wall_ms", "_status")}
        wall = g["_wall_ms"]
        d, u = g.get("defect"), g.get("usable")
        if g["_status"] != 200:
            rec["outcome"] = "check_error"
        elif d is not None and d < GATE_DEFECT:
            rec["outcome"] = "gate_reject"
        elif u is not None and u < GATE_USABLE:
            rec["outcome"] = "gate_retake"
        elif g.get("which") and g["which"] != "new" and (g.get("whichProb") or 0) > GATE_MATCH:
            rec["outcome"] = "gate_merge"
            rec["merged_into"] = int(g["which"][1:])
        else:
            t = cl.post("/api/triage", {"frames": [f["b64"]], "note": "(benchmark frame, no comment)", "room": "", "known": known, "kind": "flat"})
            rec["triage"] = {k: t.get(k) for k in ("is_defect", "duplicate_of", "description", "trade", "severity", "ms", "usage", "_wall_ms", "_status")}
            wall += t["_wall_ms"]
            if t["_status"] != 200:
                rec["outcome"] = "triage_error"
            elif t.get("duplicate_of") and any(i["id"] == t["duplicate_of"] for i in items):
                rec["outcome"] = "triage_merge"
                rec["merged_into"] = t["duplicate_of"]
            elif t.get("is_defect"):
                iid = len(items) + 1
                items.append({"id": iid, "frame": f["frame"], "defect_id": f["defect_id"], "label": f["label"], "description": t.get("description")})
                known.append({"id": iid, "description": t.get("description") or "", "room": ""})
                rec["outcome"] = "logged"
                rec["item"] = iid
            else:
                rec["outcome"] = "triage_reject"
        rec["frame_wall_ms"] = wall
        log.append(rec)
        print(f"[cascade] {f['frame']:2d} {f['label']:6s} {f['defect_id'] or '-':1s} defect={d} usable={u} -> {rec['outcome']} ({wall} ms)", flush=True)
    return {"frames": log, "items": items}


def run_plain(cl, frames):
    known, items, log = [], [], []
    for f in frames:
        rec = {"frame": f["frame"], "label": f["label"], "defect_id": f["defect_id"]}
        t = cl.post("/api/triage", {"frames": [f["b64"]], "note": "(benchmark frame, no comment)", "room": "", "known": known, "kind": "flat"})
        rec["triage"] = {k: t.get(k) for k in ("is_defect", "duplicate_of", "description", "trade", "severity", "ms", "usage", "_wall_ms", "_status")}
        if t["_status"] != 200:
            rec["outcome"] = "triage_error"
        elif t.get("duplicate_of") and any(i["id"] == t["duplicate_of"] for i in items):
            rec["outcome"] = "triage_merge"
            rec["merged_into"] = t["duplicate_of"]
        elif t.get("is_defect"):
            iid = len(items) + 1
            items.append({"id": iid, "frame": f["frame"], "defect_id": f["defect_id"], "label": f["label"], "description": t.get("description")})
            known.append({"id": iid, "description": t.get("description") or "", "room": ""})
            rec["outcome"] = "logged"
            rec["item"] = iid
        else:
            rec["outcome"] = "triage_reject"
        rec["frame_wall_ms"] = t["_wall_ms"]
        log.append(rec)
        print(f"[plain]   {f['frame']:2d} {f['label']:6s} {f['defect_id'] or '-':1s} -> {rec['outcome']} ({t['_wall_ms']} ms) {t.get('description', '')}", flush=True)
    return {"frames": log, "items": items}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="https://defectlah-iut24lonza-as.a.run.app")
    ap.add_argument("--arms", default="cascade,plain")
    ap.add_argument("--out", default=str(HERE / "bench_results.json"))
    a = ap.parse_args()
    src = load_sources()
    frames = []
    for r in csv.DictReader(open(HERE / "bench_stream.csv")):
        r["frame"] = int(r["frame"])
        r["b64"] = frame_b64(fetch(r["source"], src[r["source"]]), r["crop"])
        frames.append(r)
    out = json.loads(Path(a.out).read_text()) if Path(a.out).exists() else {}
    cl = Client(a.base)
    out["base"] = a.base
    out["models"] = httpx.get(a.base + "/api/models", timeout=30).json().get("current_live") if True else None
    for arm in a.arms.split(","):
        t0 = time.time()
        res = run_cascade(cl, frames) if arm == "cascade" else run_plain(cl, frames)
        res["started"] = time.strftime("%Y-%m-%d %H:%M:%S %z", time.localtime(t0))
        res["wall_s"] = round(time.time() - t0)
        res["waited_429_s"] = cl.waited_429
        out[arm] = res
        Path(a.out).write_text(json.dumps(out, indent=1))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
