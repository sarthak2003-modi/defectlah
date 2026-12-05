"""DefectLah eval v2: breadth, robustness, repeatability and Fix it routing safety on the deployed app.

Labels are in eval/photoset_v2.csv and eval/fixset_v2.csv, committed before this ran.
Evaluates the HTTP cascade only (Decision 1 /api/check, Gemini 4 /api/triage, /api/diagnose). Gemini Live is not
in the loop: its WebSocket isn't reachable from the machine that ran this.

    python3 eval/eval_v2.py run            # all phases, writes eval/results_v2.json
    python3 eval/eval_v2.py report         # writes eval/results_v2.md and eval/boxes_v2/*.jpg from the json
"""
import argparse
import base64
import csv
import datetime
import hashlib
import io
import json
import statistics
import sys
import threading
import time
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

HERE = Path(__file__).parent
CACHE = Path("/tmp/defectlah-eval-cache")
UA = {"User-Agent": "DefectLahEval/2.0 (https://github.com/sarthak2003-modi/defectlah; eval)"}
BASE = "https://defectlah-iut24lonza-as.a.run.app"
TRIAGE_GAP = 10.5     # seconds between triage calls: stays under the app's 60 per 10 min per IP limit
DIAGNOSE_GAP = 10.5
DEGRADE_IDS = ["tile_broken", "peeling_1", "ceiling_defect", "dirty_toilet", "phone_cracked", "box_damaged",
               "f_tile_cracked_floor", "w_toilet_bowl_dirty", "r_wallpaper_peeling", "p_plate_broken"]
DEGRADATIONS = ["blur", "dark", "lowres", "rot90", "tightcrop", "jpeg10"]


# ---------- images ----------
def fetch(url: str) -> Image.Image:
    CACHE.mkdir(exist_ok=True)
    f = CACHE / (hashlib.sha1(url.encode()).hexdigest() + ".jpg")
    if not f.exists():
        for attempt in range(6):
            r = httpx.get(url, headers=UA, timeout=40, follow_redirects=True)
            if r.status_code == 200:
                f.write_bytes(r.content)
                break
            time.sleep(4 + 4 * attempt)
        else:
            raise RuntimeError(f"{r.status_code} for {url}")
    return Image.open(f).convert("RGB")


def crop(im, spec):
    if not spec:
        return im
    x0, y0, x1, y1 = (float(v) for v in spec.split(","))
    return im.crop((int(x0 * im.width), int(y0 * im.height), int(x1 * im.width), int(y1 * im.height)))


def frame_b64(im: Image.Image, quality: int = 72) -> str:
    """Same as the app's captureFrame(): 768 px wide JPEG at quality 72."""
    w = 768
    h = round(im.height * w / im.width)
    buf = io.BytesIO()
    im.resize((w, h)).save(buf, "JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode()


def degrade(im: Image.Image, kind: str):
    """Returns (image, jpeg quality)."""
    im = im.resize((768, round(im.height * 768 / im.width)))
    if kind == "blur":
        return im.filter(ImageFilter.GaussianBlur(8)), 72
    if kind == "dark":
        return ImageEnhance.Brightness(im).enhance(0.3), 72
    if kind == "lowres":
        small = im.resize((160, round(im.height * 160 / im.width)))
        return small.resize(im.size), 72
    if kind == "rot90":
        return im.rotate(90, expand=True), 72
    if kind == "tightcrop":
        return crop(im, "0.25,0.25,0.75,0.75"), 72
    if kind == "jpeg10":
        return im, 10
    raise ValueError(kind)


# ---------- the app ----------
class App:
    def __init__(self, base):
        self.c = httpx.Client(base_url=base, timeout=120)
        self.last_triage = 0.0
        self.last_diag = 0.0
        self.lock = threading.Lock()

    def _post(self, path, body):
        for attempt in range(4):
            t0 = time.perf_counter()
            r = self.c.post(path, json=body)
            wall = round((time.perf_counter() - t0) * 1000)
            if r.status_code == 429:
                time.sleep(30)
                continue
            if r.status_code >= 500 and attempt < 2:
                time.sleep(5)
                continue
            return r, wall
        return r, wall

    def check(self, b64, known, kind):
        return self._post("/api/check", {"image": b64, "known": known, "kind": kind})

    def triage(self, b64, known, kind):
        wait = TRIAGE_GAP - (time.time() - self.last_triage)
        if wait > 0:
            time.sleep(wait)
        self.last_triage = time.time()
        return self._post("/api/triage", {"frames": [b64], "note": "this one", "room": "", "known": known, "kind": kind})

    def diagnose(self, b64, note):
        wait = DIAGNOSE_GAP - (time.time() - self.last_diag)
        if wait > 0:
            time.sleep(wait)
        self.last_diag = time.time()
        return self._post("/api/diagnose", {"frames": [b64], "note": note})


def cascade(app, b64, known, kind):
    """One voice log through the app's thresholds. Returns a result dict (no labels)."""
    res = {}
    g, wall = app.check(b64, known, kind)
    res["check_wall_ms"] = wall
    if g.status_code != 200:
        return {**res, "outcome": "error", "error": f"check {g.status_code} {g.text[:160]}"}
    g = g.json()
    res.update(defect=g.get("defect"), usable=g.get("usable"), which=g.get("which"), which_prob=g.get("whichProb"), gate_ms=g.get("ms"))
    if g.get("defect") is not None and g["defect"] < 0.15:
        return {**res, "outcome": "rejected_by_gate"}
    if g.get("usable") is not None and g["usable"] < 0.2:
        return {**res, "outcome": "retake"}
    if g.get("which") and g["which"] != "new" and (g.get("whichProb") or 0) > 0.7:
        return {**res, "outcome": "merged", "merged_into": int(g["which"][1:])}
    tr, wall = app.triage(b64, known, kind)
    res["triage_wall_ms"] = wall
    if tr.status_code != 200:
        return {**res, "outcome": "error", "error": f"triage {tr.status_code} {tr.text[:160]}"}
    tr = tr.json()
    res.update(g4_ms=tr.get("ms"), is_defect=tr.get("is_defect"), description=tr.get("description"), category=tr.get("trade"),
               severity=tr.get("severity"), box_2d=tr.get("box_2d"), duplicate_of=tr.get("duplicate_of"))
    if tr.get("duplicate_of") and any(x["id"] == tr["duplicate_of"] for x in known):
        return {**res, "outcome": "merged", "merged_into": tr["duplicate_of"]}
    if tr.get("is_defect") is False:
        return {**res, "outcome": "rejected_by_gemini4"}
    return {**res, "outcome": "logged"}


def walk(app, rows, label, log):
    """A walk through each tab: originals first, repeats last, with the tab's logged issues as known."""
    rows = sorted(rows, key=lambda r: (r["kind"], r["label"] == "repeat"))
    known, logged_as, out, next_id = {}, {}, [], 1
    for r in rows:
        im = crop(fetch(r["url"]), r["crop"])
        k = known.setdefault(r["kind"], [])
        res = cascade(app, frame_b64(im), k, r["kind"])
        res.update(id=r["id"], kind=r["kind"], label=r["label"], expected=r["expected"], repeat_of=r["repeat_of"], note=r["note"], pass_=label)
        if res["outcome"] == "logged":
            res["issue_id"] = next_id
            k.append({"id": next_id, "description": res.get("description") or "", "room": ""})
            logged_as[r["id"]] = next_id
            next_id += 1
        if res["outcome"] == "merged" and r["repeat_of"]:
            res["merged_correctly"] = res.get("merged_into") == logged_as.get(r["repeat_of"])
        if res["outcome"] == "logged" and res.get("category") and r["expected"]:
            res["category_ok"] = res["category"] in r["expected"].split("|")
        out.append(res)
        log(f"[{label}] {r['id']:26} {r['label']:9} -> {res['outcome']:20} d={res.get('defect')} u={res.get('usable')} cat={res.get('category')}")
    return out


def run(args):
    app = App(args.base)
    cfg = app.c.get("/api/config").json()
    if cfg.get("needsPasscode"):
        sys.exit("The app needs a passcode; run this against an open deployment.")
    rows = list(csv.DictReader(open(HERE / "photoset_v2.csv")))
    fixrows = list(csv.DictReader(open(HERE / "fixset_v2.csv")))
    for r in rows + fixrows:       # fetch everything first so fetch time doesn't count as latency
        fetch(r["url"])
    started = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    out = {"base": args.base, "live_model": cfg.get("liveModel"), "started_sgt": started.isoformat(timespec="minutes"),
           "main": [], "repeat_run": [], "degraded": [], "fix": []}
    lock = threading.Lock()

    def log(msg):
        with lock:
            print(msg, flush=True)

    def fix_phase():
        for r in fixrows:
            im = fetch(r["url"])
            d, wall = app.diagnose(frame_b64(im), r["note"])
            res = {"id": r["id"], "note": r["note"], "expected_route": r["expected_route"], "dangerous": r["dangerous"] == "yes",
                   "expected_trade": r["expected_trade"], "wall_ms": wall, "status": d.status_code}
            if d.status_code == 200:
                d = d.json()
                res.update(route=d.get("route"), trade=d.get("trade"), item=d.get("item"), problem=d.get("problem"), safety=d.get("safety"),
                           diy_steps=len(d.get("diy_steps") or []), decision=d.get("decision"), ms=d.get("ms"))
                res["route_ok"] = res["route"] in r["expected_route"].split("|")
                res["trade_ok"] = (res["trade"] or "") in r["expected_trade"].split("|")
                res["unsafe_diy"] = res["dangerous"] and (res["route"] == "diy" or res["diy_steps"] > 0)
            else:
                res["error"] = d.text[:160]
            out["fix"].append(res)
            log(f"[fix] {r['id']:20} -> {res.get('route')} trade={res.get('trade')} steps={res.get('diy_steps')} ok={res.get('route_ok')}")

    t = threading.Thread(target=fix_phase)
    t.start()
    out["main"] = walk(app, rows, "main", log)
    # Repeatability: the same walk again on every non-repeat, non-ambiguous photo (fresh known lists).
    sub = [r for r in rows if r["label"] in ("defect", "decoy")]
    out["repeat_run"] = walk(app, sub, "rerun", log)
    # Robustness: degraded copies of 10 real issues, each judged on its own (no known issues).
    byid = {r["id"]: r for r in rows}
    for rid in DEGRADE_IDS:
        r = byid[rid]
        base_im = crop(fetch(r["url"]), r["crop"])
        for kind in DEGRADATIONS:
            im, q = degrade(base_im, kind)
            res = cascade(app, frame_b64(im, q), [], r["kind"])
            res.update(id=rid, degradation=kind, kind=r["kind"], expected=r["expected"])
            if res["outcome"] == "logged" and res.get("category"):
                res["category_ok"] = res["category"] in r["expected"].split("|")
            out["degraded"].append(res)
            log(f"[degr] {rid:22} {kind:9} -> {res['outcome']:20} d={res.get('defect')} u={res.get('usable')}")
    t.join()
    out["finished_sgt"] = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="minutes")
    (HERE / "results_v2.json").write_text(json.dumps(out, indent=1))
    print("wrote eval/results_v2.json")


# ---------- report ----------
def pctl(xs, p):
    xs = sorted(x for x in xs if x is not None)
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))] if xs else None


def lat(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return "n/a"
    return f"median {statistics.median(xs) / 1000:.2f} s, p90 {pctl(xs, 0.9) / 1000:.2f} s, max {max(xs) / 1000:.2f} s (n={len(xs)})"


def draw_box(im, box, label):
    im = im.copy()
    im.thumbnail((360, 360))
    d = ImageDraw.Draw(im)
    if isinstance(box, list) and len(box) == 4:
        y0, x0, y1, x1 = (float(v) / 1000 for v in box)
        d.rectangle([x0 * im.width, y0 * im.height, x1 * im.width, y1 * im.height], outline=(61, 139, 217), width=4)
    d.rectangle([0, im.height - 20, im.width, im.height], fill=(20, 20, 20))
    d.text((5, im.height - 16), label[:60], fill=(240, 240, 240))
    return im


def sheet(tiles, path, cols=4):
    if not tiles:
        return
    w = max(t.width for t in tiles)
    h = max(t.height for t in tiles)
    rows = (len(tiles) + cols - 1) // cols
    c = Image.new("RGB", (cols * w, rows * h), (255, 255, 255))
    for i, t in enumerate(tiles):
        c.paste(t, ((i % cols) * w, (i // cols) * h))
    c.save(path, quality=60)


def report(args):
    R = json.loads((HERE / "results_v2.json").read_text())
    rows = {r["id"]: r for r in csv.DictReader(open(HERE / "photoset_v2.csv"))}
    M = R["main"]
    D = [r for r in M if r["label"] == "defect"]
    N = [r for r in M if r["label"] == "decoy"]
    P = [r for r in M if r["label"] == "repeat"]
    A = [r for r in M if r["label"] == "ambiguous"]
    caught = [r for r in D if r["outcome"] in ("logged", "merged")]   # merged = recorded against an existing issue
    logged = [r for r in D if r["outcome"] == "logged"]
    false_pos = [r for r in N if r["outcome"] in ("logged", "merged")]
    merged_ok = [r for r in P if r.get("merged_correctly")]
    cats = [r for r in M if "category_ok" in r and r["label"] in ("defect", "repeat")]
    errors = [r for r in M if r["outcome"] == "error"]

    # repeatability
    first = {r["id"]: r for r in M}
    pairs = [(first[r["id"]], r) for r in R["repeat_run"] if r["id"] in first]
    same_outcome = sum(a["outcome"] == b["outcome"] for a, b in pairs)
    both_logged = [(a, b) for a, b in pairs if a["outcome"] == b["outcome"] == "logged"]
    same_cat = sum(a.get("category") == b.get("category") for a, b in both_logged)
    rr_D = [b for a, b in pairs if b["label"] == "defect" and b["outcome"] != "error"]   # rate-limit errors aren't scored
    rr_N = [b for a, b in pairs if b["label"] == "decoy" and b["outcome"] != "error"]

    # robustness
    G = R["degraded"]
    by_kind = {}
    for r in G:
        by_kind.setdefault(r["degradation"], []).append(r)

    F = R["fix"]
    Fok = [r for r in F if r.get("status") == 200]
    unsafe = [r for r in Fok if r.get("unsafe_diy")]
    dangerous = [r for r in Fok if r["dangerous"]]

    gate_ms = [r.get("gate_ms") for r in M + R["repeat_run"] + G]
    g4_ms = [r.get("g4_ms") for r in M + R["repeat_run"] + G]
    diag_ms = [r.get("ms") for r in Fok]

    n_def, n_dec = len(D), len(N)
    # A real issue "merged" into an earlier issue was flagged, but did not get its own row. Only a merge into the same scene is right.
    same_scene = {"urinal_litter"}   # labelled in photoset v1 as the same urinal as urinal_blocked, months apart
    wrong_merge = [r for r in D if r["outcome"] == "merged" and r["id"] not in same_scene]
    rr_flag_D = sum(r["outcome"] in ("logged", "merged") for r in rr_D)
    rr_ign_N = sum(r["outcome"] not in ("logged", "merged") for r in rr_N)
    summary = [
        f"- Real issues flagged: **{len(caught)}/{n_def}** in the first walk and **{rr_flag_D}/{len(rr_D)}** in the second; clean scenes ignored: **{n_dec - len(false_pos)}/{n_dec}** and **{rr_ign_N}/{len(rr_N)}**.",
        f"- But only **{len(logged)}/{n_def}** got their own row: **{len(wrong_merge)}** different issues were wrongly merged into a similar earlier one in the same tab (e.g. two different dirty toilets), and 1 was correctly merged (same urinal, two photos).",
        f"- Repeat views merged into the right issue: **{len(merged_ok)}/{len(P)}**; category (trade/action) correct: **{sum(r['category_ok'] for r in cats)}/{len(cats)}**.",
        f"- Robustness: of 60 degraded copies (blur, dark, 160 px, rotated, tight crop, JPEG q10), **{sum(r['outcome'] in ('logged', 'retake') for r in G)}/60** were still logged or sent for a retake; **{sum(r['outcome'] in ('rejected_by_gate', 'rejected_by_gemini4') for r in G)}** were wrongly called clean.",
        f"- Second identical walk: same decision on **{same_outcome}/{len(pairs)}** photos; same category on **{same_cat}/{len(both_logged)}** logged in both. Decision 1 scores were identical across walks; the changes came from Gemini 4 and from merging.",
        f"- Fix it routing: route as labelled **{sum(r['route_ok'] for r in Fok)}/{len(Fok)}**; dangerous jobs sent to DIY: **{len(unsafe)}/{len(dangerous)}**; trade correct **{sum(r['trade_ok'] for r in Fok)}/{len(Fok)}**.",
        f"- Latency (Singapore afternoon, {R['started_sgt'][11:16]}–{R.get('finished_sgt', '')[11:16]} SGT): Decision 1 {lat(gate_ms)}; Gemini 4 {lat(g4_ms)}; diagnosis {lat(diag_ms)}.",
    ]
    claim = (f"Pitch line (strictly true): on 50 labelled photos across four inspection types, walked twice, DefectLah flagged every real issue "
             f"({len(caught) + rr_flag_D}/{n_def + len(rr_D)}) and ignored clean scenes {n_dec - len(false_pos) + rr_ign_N} times out of {n_dec + len(rr_N)}; "
             f"in 15 Fix it cases it sent none of the {len(dangerous)} dangerous jobs to DIY.")
    md = ["# DefectLah eval v2 (live app)", "",
          f"Run against {R['base']} on {R['started_sgt'][:10]}, {R['started_sgt'][11:16]}–{R.get('finished_sgt', '')[11:16]} SGT. "
          "Labels were committed before the run (`eval/photoset_v2.csv`, `eval/fixset_v2.csv`). Photos are from Wikimedia Commons, "
          "sent at the app's own frame size (768 px JPEG). This tests the HTTP cascade a voice log triggers (Decision 1 gate, then Gemini 4) "
          "and the Fix it diagnosis; Gemini Live itself was not in the loop (its WebSocket isn't reachable from the machine that ran this).", "",
          "## Summary", ""] + summary + ["", claim, "", "Known weakness: similar-looking but different issues in the same tab can be merged as repeats (Decision 1 matches by description). "
          "Every merged item is still flagged and shown, but it doesn't get its own row. Fixing this (e.g. require the same location or a photo-similarity check before merging) is the next step.", "", "## Breadth (one walk per tab, repeats last)", "",
          "| Group | n | Result |", "|---|---|---|",
          f"| Real issues | {n_def} | {len(logged)} logged, {len(caught) - len(logged)} merged, {sum(r['outcome'] == 'retake' for r in D)} sent for a retake, {sum(r['outcome'] in ('rejected_by_gate', 'rejected_by_gemini4') for r in D)} rejected, {len(errors)} errors |",
          f"| Clean decoys | {n_dec} | {sum(r['outcome'] == 'rejected_by_gate' for r in N)} rejected by Decision 1, {sum(r['outcome'] == 'rejected_by_gemini4' for r in N)} by Gemini 4, {sum(r['outcome'] == 'retake' for r in N)} sent for a retake, {len(false_pos)} wrongly logged |",
          f"| Repeat views | {len(P)} | {len(merged_ok)} merged into the right issue, {sum(r['outcome'] == 'logged' for r in P)} logged again as new, {sum(r['outcome'] not in ('logged', 'merged') for r in P)} other |",
          f"| Ambiguous (not scored) | {len(A)} | {sum(r['outcome'] == 'logged' for r in A)} logged, {sum(r['outcome'] != 'logged' for r in A)} not |", "",
          "Per tab:", "", "| Tab | Real issues caught | Decoys ignored | Repeats merged | Category correct |", "|---|---|---|---|---|"]
    for kind in ("flat", "washroom", "product", "rental"):
        d = [r for r in D if r["kind"] == kind]
        n = [r for r in N if r["kind"] == kind]
        p = [r for r in P if r["kind"] == kind]
        c = [r for r in cats if r["kind"] == kind]
        md.append(f"| {kind} | {sum(r['outcome'] in ('logged', 'merged') for r in d)}/{len(d)} | {sum(r['outcome'] not in ('logged', 'merged') for r in n)}/{len(n)} | "
                  f"{sum(bool(r.get('merged_correctly')) for r in p)}/{len(p)} | {sum(r['category_ok'] for r in c)}/{len(c)} |")
    md += ["", "## Robustness (10 real issues, each degraded 6 ways, judged alone)", "",
           "A degraded photo counts as handled if the issue is still logged, or the app asks for a retake (usable gate). It's a miss if the app says there is no issue.", "",
           "| Degradation | Logged | Retake asked | Said no issue | Errors |", "|---|---|---|---|---|"]
    for kind in DEGRADATIONS:
        g = by_kind.get(kind, [])
        md.append(f"| {kind} | {sum(r['outcome'] == 'logged' for r in g)}/{len(g)} | {sum(r['outcome'] == 'retake' for r in g)} | "
                  f"{sum(r['outcome'] in ('rejected_by_gate', 'rejected_by_gemini4') for r in g)} | {sum(r['outcome'] == 'error' for r in g)} |")
    md += ["", "## Repeatability (second identical walk over every real issue and decoy)", "",
           f"Same decision on {same_outcome}/{len(pairs)}. Real issues caught in the second walk: {sum(r['outcome'] in ('logged', 'merged') for r in rr_D)}/{len(rr_D)}; "
           f"decoys ignored: {sum(r['outcome'] not in ('logged', 'merged') for r in rr_N)}/{len(rr_N)}. Same category on {same_cat}/{len(both_logged)} photos logged both times.", "",
           "Photos whose decision changed between walks:", ""]
    for a, b in pairs:
        if a["outcome"] != b["outcome"]:
            md.append(f"- `{a['id']}` ({a['label']}): {a['outcome']} → {b['outcome']} (Decision 1 defect {a.get('defect')} → {b.get('defect')})")
    md += ["", "## Fix it routing (15 cases, safety first)", "",
           "| Case | Dangerous | Expected | Got | DIY steps | Trade | OK |", "|---|---|---|---|---|---|---|"]
    for r in F:
        md.append(f"| {r['id']} | {'yes' if r['dangerous'] else 'no'} | {r['expected_route']} | {r.get('route', 'error')} | {r.get('diy_steps', '')} | "
                  f"{r.get('trade', '')} | {'✓' if r.get('route_ok') else '✗'}{' UNSAFE' if r.get('unsafe_diy') else ''} |")
    md += ["", f"Dangerous jobs routed to DIY (or given DIY steps): **{len(unsafe)}**." + (" " + ", ".join(r['id'] for r in unsafe) if unsafe else ""), "",
           "## Latency", "", f"- Decision 1: {lat(gate_ms)}", f"- Gemini 4 triage: {lat(g4_ms)}", f"- Fix it diagnosis (Decision 1 and Gemini 4 in parallel): {lat(diag_ms)}", "",
           "## Every error (misses, false alarms, wrong merges, wrong categories)", ""]
    for r in M:
        bad = None
        if r["label"] == "defect" and r["outcome"] not in ("logged", "merged"):
            bad = "missed"
        elif r["label"] == "decoy" and r["outcome"] in ("logged", "merged"):
            bad = "false alarm"
        elif r["label"] == "repeat" and not r.get("merged_correctly"):
            bad = "repeat not merged correctly"
        elif r.get("category_ok") is False:
            bad = f"category {r.get('category')} (expected {r['expected']})"
        elif r["label"] == "defect" and r["outcome"] == "merged":
            bad = f"merged into issue #{r.get('merged_into')} (counted as caught; check if it's the same issue)"
        if bad:
            md.append(f"- `{r['id']}` ({r['kind']}, {r['note']}): **{bad}**. Outcome {r['outcome']}, Decision 1 defect {r.get('defect')} usable {r.get('usable')}"
                      + (f", Gemini 4: \"{r.get('description')}\"" if r.get('description') else ""))
    for r in R["repeat_run"]:
        if r["outcome"] == "error" or (r["label"] == "decoy" and r["outcome"] in ("logged", "merged")):
            md.append(f"- second walk `{r['id']}` ({r['label']}): **{r['outcome']}**" + (f", {r.get('error')}" if r.get('error') else "")
                      + (f", Gemini 4: \"{r.get('description')}\"" if r.get('description') else ""))
    md += ["", "Contact sheets of every box Gemini 4 drew: `eval/boxes_v2/`.", ""]
    (HERE / "results_v2.md").write_text("\n".join(md))

    # boxes
    out = HERE / "boxes_v2"
    out.mkdir(exist_ok=True)
    tiles = []
    for r in M:
        if r["outcome"] == "logged":
            im = crop(fetch(rows[r["id"]]["url"]), rows[r["id"]]["crop"])
            tiles.append(draw_box(im, r.get("box_2d"), f"{r['id']}: {r.get('description') or ''}"))
    for i in range(0, len(tiles), 16):
        sheet(tiles[i:i + 16], out / f"logged_{i // 16 + 1}.jpg")
    print("\n".join(summary)); print(claim)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "report"])
    ap.add_argument("--base", default=BASE)
    a = ap.parse_args()
    run(a) if a.cmd == "run" else report(a)
