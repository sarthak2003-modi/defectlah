"""DefectLah server: ephemeral Live tokens, the Decisions API gate, Gemini 4 triage,
and a Managed Agent report job. Runs on Cloud Run as a single instance."""

import asyncio
import base64
import datetime
import json
import logging
import os
import secrets
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("defectlah")

API_KEY = os.environ.get("GEMINI_API_KEY", "")
PASSCODE = (os.environ.get("APP_PASSCODE") or os.environ.get("DEMO_PASSCODE") or "").strip()
LIVE_MODEL = os.environ.get("LIVE_MODEL", "gemini-4-live")
LIVE_MODELS = {"gemini-4-live", "gemini-3.8-live", "gemini-3.8-live-extended-thinking"}  # ?live= override for testing
TRIAGE_MODEL = os.environ.get("TRIAGE_MODEL", "gemini-4-hydrogen")
DECISION_MODEL = os.environ.get("DECISION_MODEL", "gemini-decision-1")
AGENT_ID = os.environ.get("AGENT_ID", "antigravity-preview-09-2026")
AGENT_MODEL = os.environ.get("AGENT_MODEL", "")  # e.g. gemini-4-argon for the final run
AGENT_MAX_TOKENS = int(os.environ.get("AGENT_MAX_TOKENS", "600000"))
API_BASE = "https://generativelanguage.googleapis.com/v1beta"
ROOT = Path(__file__).parent

client = genai.Client(api_key=API_KEY, http_options={"api_version": "v1beta"})
http = httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0))
app = FastAPI(title="DefectLah")

# In-memory report jobs. Cloud Run runs a single instance (max-instances 1), so this is fine for a demo.
JOBS: dict[str, dict] = {}

TRADES = ["tiling", "painting", "carpentry", "plumbing", "electrical", "windows and doors", "plastering", "flooring", "other"]

# One profile per kind of inspection. The gate, the triage, the Live prompt and the report all read from here.
KINDS = {
    "flat": {
        "tab": "New flat", "tape": "New flat", "title": "Inspect a new flat", "start": "Start inspection",
        "blurb": "Walk each room and say “this” at every crack, chip or stain. You get a photo report sorted by room and trade, ready for the Building Service Centre.",
        "issue": "defect", "issues": "defects", "area": "room", "category": "trade", "categories": TRADES,
        "areas_example": "kitchen, master bedroom, common toilet",
        "role": "an experienced defect inspector walking a new HDB BTO flat in Singapore with its owner",
        "checklist": "Go room by room. In each room, guide them through: walls and ceiling (cracks, patchy paint, stains), floor (chipped or cracked tiles, uneven grout, gaps at the skirting), doors (scratches, dents, hinges, the lock, the gap at the bottom), windows (scratched glass, smooth sliding, locks, sealant gaps), switches and sockets (cracked covers). In the kitchen and bathrooms also: cabinets, sink and taps, drainage, tile grout, ponding water.",
        "start_hint": "ask which room they are in, or suggest starting at the main door and the living room walls",
        "gate": "This photo was taken during a new-flat defect inspection. Does it clearly show a building defect, such as a crack, chip, scratch, dent, stain, gap, uneven or missing grout, peeling paint, rust, or a damaged fitting on a wall, floor, tile, door, window, cabinet or ceiling? Pencil marks, shadows, reflections, dust, tape and stickers are not defects.",
        "gate_true": "A real building defect is clearly visible.",
        "gate_false": "No building defect is visible; only normal surfaces, marks, shadows or objects.",
        "context": "You are inspecting a new HDB flat in Singapore for defects.",
        "not_issue": "pencil marks, shadows, reflections, dust and stickers",
        "report_title": "Defect list", "report_note": "Prepared by the owner with DefectLah for the Building Service Centre. Not an official HDB document.",
    },
    "washroom": {
        "tab": "Washroom", "tape": "Cleanliness", "title": "Check a washroom", "start": "Start washroom check",
        "blurb": "For cleaners and facility teams. Walk the washroom and say “this” at anything dirty, empty or broken. You get a list of what to clean, restock or repair, with photos.",
        "issue": "issue", "issues": "issues", "area": "area", "category": "action",
        "categories": ["clean", "restock", "repair", "report to facilities"],
        "areas_example": "entrance, cubicle 2, urinals, sinks",
        "role": "a strict but friendly washroom hygiene inspector checking a public or office washroom in Singapore with the cleaner or facility manager",
        "checklist": "Go area by area: the floor (wet patches, litter, stains), each toilet cubicle (bowl and seat stains, flush, toilet paper stocked, bin not overflowing, door lock), urinals (stains, blockage), sinks (soap stocked, taps working, water pooling, mirror smudges), paper towels or hand dryers, bins, and walls and partitions (graffiti, stains). Also note anything broken or unsafe, like a slippery floor.",
        "start_hint": "ask them to start at the entrance and pan slowly across the floor",
        "gate": "This photo was taken during a washroom cleanliness inspection. Does it clearly show a cleanliness, supply or maintenance issue, such as a wet or dirty floor, litter, stains or residue on a toilet, urinal or sink, an empty soap, toilet paper or paper towel dispenser, an overflowing bin, a blocked toilet, graffiti, or a broken fitting? A clean, dry, stocked washroom is not an issue.",
        "gate_true": "A cleanliness, supply or maintenance problem is clearly visible.",
        "gate_false": "The area looks clean, dry and stocked.",
        "context": "You are inspecting a washroom in Singapore for cleanliness, supplies and maintenance.",
        "not_issue": "normal reflections, shadows, water droplets right after use on a sink, and the natural colour of surfaces",
        "report_title": "Washroom check", "report_note": "Prepared with DefectLah. Actions: clean, restock, repair or report to facilities.",
    },
    "product": {
        "tab": "Product QC", "tape": "QC", "title": "Quality-check products", "start": "Start QC",
        "blurb": "For makers and small shops. Hold each item up to the camera and say the next unit's name when you switch. DefectLah flags scratches, dents, misprints and missing parts, and tallies your defect rate.",
        "issue": "defect", "issues": "defects", "area": "unit", "category": "category",
        "categories": ["cosmetic", "functional", "packaging", "labelling", "missing part", "other"],
        "areas_example": "unit 1, unit 2, blue mug",
        "role": "a meticulous quality-control inspector checking finished products one unit at a time with the person holding them",
        "checklist": "For each unit, have them show the front, back, sides, base and any moving parts or openings. Check for scratches, dents, chips, cracks, stains, misprints or smudged printing, uneven seams or edges, wrong colour, loose or missing parts and accessories, and damaged packaging or wrong labels. When a unit passes, say so and ask for the next one.",
        "start_hint": "ask what product they are checking today and to show the first unit, front side first",
        "gate": "This photo was taken during product quality control. Does it clearly show a product defect, such as a scratch, dent, chip, crack, stain, misprint, smudged print, uneven seam or edge, wrong colour, missing or loose part, or damaged packaging or label? A product in good condition, reflections, and the background are not defects.",
        "gate_true": "A product defect is clearly visible.",
        "gate_false": "The product looks fine, or no product is in view.",
        "context": "You are doing quality control on finished products, one unit at a time.",
        "not_issue": "reflections, glare, shadows, fingerprints that wipe off, background objects, and intended design features",
        "report_title": "QC report", "report_note": "Prepared with DefectLah. Defects grouped by unit.",
    },
    "rental": {
        "tab": "Rental", "tape": "Move in or out", "title": "Record a rental's condition", "start": "Start condition check",
        "blurb": "For tenants and landlords. Walk every room at move-in or move-out and record its condition with photos, so the deposit conversation is about evidence, not memory.",
        "issue": "issue", "issues": "issues", "area": "room", "category": "item",
        "categories": ["walls and ceiling", "floor", "furniture", "appliance", "fixture", "windows and doors", "other"],
        "areas_example": "living room, bedroom 1, kitchen",
        "role": "a fair, neutral condition inspector recording a rental unit in Singapore at move-in or move-out with the tenant or landlord",
        "checklist": "Go room by room: walls (marks, nail holes, stains, peeling paint), ceiling (water stains), floor (scratches, stains, chips), furniture (damage, stains on the sofa or mattress), appliances (fridge, washer, aircon, stove: visible damage, and ask if it works), fixtures (lights, curtains, blinds), windows and doors (locks, sliding, screens). Mention what is in good condition too, briefly.",
        "start_hint": "ask whether this is a move-in or move-out check and which room they are starting in",
        "gate": "This photo was taken while recording the condition of a rental home. Does it clearly show damage or wear, such as a stain, mark, scratch, nail hole, chip, crack, peeling paint, a torn or stained fabric, a broken fitting, or a damaged appliance? Normal surfaces in good condition, shadows and reflections are not issues.",
        "gate_true": "Damage or wear is clearly visible.",
        "gate_false": "Everything visible is in good condition.",
        "context": "You are recording the condition of a rental home in Singapore at move-in or move-out.",
        "not_issue": "shadows, reflections, dust that wipes off, and the normal texture of surfaces",
        "report_title": "Condition report", "report_note": "Prepared with DefectLah. Timestamped photo record for the tenancy.",
    },
}
PUBLIC_KIND_KEYS = ["tab", "tape", "title", "start", "blurb", "issue", "issues", "area", "category", "categories",
                    "areas_example", "role", "checklist", "start_hint", "not_issue", "report_title"]


def kind_of(body: dict) -> dict:
    return KINDS.get(body.get("kind") or "flat", KINDS["flat"])


def api_headers() -> dict:
    return {"x-goog-api-key": API_KEY, "Content-Type": "application/json"}


def check_passcode(req: Request) -> None:
    if PASSCODE and req.headers.get("x-demo-passcode", "") != PASSCODE:
        raise HTTPException(status_code=401, detail="Wrong or missing passcode")


# ---------- abuse guardrails: per-IP sliding windows plus a daily ceiling per endpoint ----------
# name: (requests per IP per window, window seconds, requests per day for everyone)
LIMITS = {
    "token": (8, 600, 400),
    "check": (240, 600, 20000),
    "triage": (60, 600, 2000),
    "diagnose": (60, 600, 1000),
    "report": (6, 600, 60),
    "booking": (10, 600, 200),
}
BUSY = "Lots of people are trying DefectLah right now. Try again in a minute."
_HITS: dict[tuple[str, str], list[float]] = {}
_DAILY: dict[str, tuple[str, int]] = {}


def client_ip(req: Request) -> str:
    fwd = req.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else "") or (req.client.host if req.client else "unknown")


def rate_limit(req: Request, name: str) -> None:
    per_ip, window, daily = LIMITS[name]
    now = time.time()
    day = time.strftime("%Y-%m-%d", time.gmtime(now + 8 * 3600))  # Singapore day
    d, n = _DAILY.get(name, (day, 0))
    if d != day:
        n = 0
    if n >= daily:
        raise HTTPException(status_code=429, detail=BUSY)
    key = (name, client_ip(req))
    hits = [h for h in _HITS.get(key, []) if now - h < window]
    if len(hits) >= per_ip:
        _HITS[key] = hits
        raise HTTPException(status_code=429, detail=BUSY)
    hits.append(now)
    _HITS[key] = hits
    _DAILY[name] = (day, n + 1)
    if len(_HITS) > 20000:  # keep memory bounded on a long-running instance
        for k in [k for k, v in _HITS.items() if not v or now - v[-1] > 3600]:
            _HITS.pop(k, None)


def ms_since(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


@app.get("/healthz")
@app.get("/api/health")  # Cloud Run's front end reserves /healthz, so use this one on the live URL.
async def healthz():
    return {"ok": True, "models": {"live": LIVE_MODEL, "triage": TRIAGE_MODEL, "decision": DECISION_MODEL, "agent": AGENT_ID}}


@app.get("/api/models")
async def models():
    """Which Live and Gemini 4 models this key can use (names only), so we can pick the newest Live model."""
    def names():
        out = []
        for mdl in client.models.list(config={"page_size": 200}):
            n = (mdl.name or "").replace("models/", "")
            if "live" in n or n.startswith("gemini-4") or "decision" in n or "omni" in n:
                out.append({"name": n, "actions": list(getattr(mdl, "supported_actions", None) or [])})
        return out
    try:
        return {"current_live": LIVE_MODEL, "models": await asyncio.to_thread(names)}
    except Exception as e:
        return JSONResponse({"error": str(e)[:300]}, status_code=502)


TTS_USES = {"day": "", "n": 0}


async def _tts_model_names():
    names = [m.name.replace("models/", "") for m in await asyncio.to_thread(lambda: list(client.models.list(config={"page_size": 200})))]
    return sorted([n for n in names if "tts" in n], reverse=True)


@app.post("/api/tts")
async def tts(req: Request):
    """Gemini text-to-speech for the demo voiceover. Small daily cap; returns 24 kHz 16-bit mono PCM as base64."""
    body = await req.json()
    text = (body.get("text") or "").strip()[:1500]
    if not text:
        raise HTTPException(400, "text required")
    today = time.strftime("%Y-%m-%d")
    if TTS_USES["day"] != today:
        TTS_USES.update(day=today, n=0)
    if TTS_USES["n"] >= 60:
        raise HTTPException(429, "TTS daily cap reached")
    TTS_USES["n"] += 1
    style = (body.get("style") or "").strip()[:300]
    voice = (body.get("voice") or "Kore")[:40]
    model = body.get("model") or os.environ.get("TTS_MODEL", "")
    if not model:
        found = await _tts_model_names()
        if not found:
            raise HTTPException(502, "no TTS model on this key")
        model = found[0]
    prompt = f"{style}\n\n{text}" if style else text
    t0 = time.perf_counter()
    try:
        resp = await client.aio.models.generate_content(
            model=model, contents=prompt,
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)))))
        part = resp.candidates[0].content.parts[0].inline_data
        return {"model": model, "mime": part.mime_type, "audio": base64.b64encode(part.data).decode(), "ms": ms_since(t0)}
    except Exception as e:
        return JSONResponse({"error": str(e)[:400], "model": model}, status_code=502)


@app.get("/api/tts/models")
async def tts_models():
    return {"models": await _tts_model_names()}


@app.get("/api/config")
async def config():
    return {"liveModel": LIVE_MODEL, "needsPasscode": bool(PASSCODE), "trades": TRADES,
            "kinds": {k: {f: v[f] for f in PUBLIC_KIND_KEYS} for k, v in KINDS.items()}}


# ---------- 1. Ephemeral token: the browser talks to Gemini Live directly ----------

@app.post("/api/token")
async def token(req: Request):
    check_passcode(req)
    rate_limit(req, "token")
    try:
        want = (await req.json()).get("model")
    except Exception:
        want = None
    model = want if want in LIVE_MODELS else LIVE_MODEL
    now = datetime.datetime.now(tz=datetime.timezone.utc)

    def create():
        return client.auth_tokens.create(
            config={
                "uses": 1,
                "expire_time": now + datetime.timedelta(minutes=30),
                "new_session_expire_time": now + datetime.timedelta(minutes=1),
                "live_connect_constraints": {"model": model},
                # Lock only the model. Without this, the token locks EVERY setting to defaults and the
                # browser's system prompt and tools are silently ignored (no tool calls at all).
                "lock_additional_fields": [],
                "http_options": {"api_version": "v1beta"},
            }
        )

    t0 = time.perf_counter()
    try:
        tok = await asyncio.to_thread(create)
    except Exception as e:  # surface the real error to the UI
        log.exception("token create failed")
        raise HTTPException(status_code=502, detail=f"Token error: {e}")
    return {"token": tok.name, "model": model, "ms": ms_since(t0)}


# ---------- 2. The gate: Gemini Decision 1 on every frame (~200 ms) ----------

@app.post("/api/check")
async def check(req: Request):
    check_passcode(req)
    rate_limit(req, "check")
    body = await req.json()
    image = body.get("image", "")
    known = body.get("known", [])[:60]
    K = kind_of(body)
    if not image:
        raise HTTPException(400, "image required")

    questions = {
        "is_defect": {
            "type": "noul",
            "instructions": K["gate"],
            "criteria": {
                "true_description": K["gate_true"],
                "false_description": K["gate_false"],
            },
        },
        "usable_photo": {
            "type": "noul",
            "instructions": "Is this photo sharp and well lit enough to see the surface clearly? Judge only focus, blur and lighting, not whether anything is wrong.",
        },
    }
    if known:
        options = {"new": f"The {K['issue']} in the photo is not any of the listed {K['issues']}, or there is none."}
        for d in known:
            key = f"d{int(d['id'])}"
            options[key] = f"{K['issue'].capitalize()} #{d['id']}: {d.get('description', '')} ({d.get('room', 'unknown ' + K['area'])})"[:300]
        questions["which_defect"] = {
            "type": "choice",
            "instructions": f"Which already-logged {K['issue']}, if any, does this photo show?",
            "criteria": options,
        }

    payload = {
        "model": DECISION_MODEL,
        "input": [{"type": "image", "data": image, "mime_type": "image/jpeg", "resolution": "low"}],
        "questions": questions,
    }
    t0 = time.perf_counter()
    r = await http.post(f"{API_BASE}/decisions", headers=api_headers(), json=payload)
    elapsed = ms_since(t0)
    if r.status_code != 200:
        log.warning("decisions error %s %s", r.status_code, r.text[:300])
        return JSONResponse({"error": r.text[:500], "ms": elapsed}, status_code=502)
    rj = r.json()
    answers = rj.get("answers", {})
    which = answers.get("which_defect", {})
    return {
        "defect": answers.get("is_defect", {}).get("noul"),
        "usable": answers.get("usable_photo", {}).get("noul"),
        "which": which.get("choice"),
        "whichProb": (which.get("probabilities") or {}).get(which.get("choice", ""), None),
        "usage": rj.get("usageMetadata") or rj.get("usage"),
        "ms": elapsed,
    }


# ---------- 3. Gemini 4 Hydrogen: name it, box it, assign the trade ----------

TRIAGE_PROMPT = """{context}
You get {n} camera frame(s) in time order (the last one is newest), what the user said, and the {issues} already logged.
Pick the frame that best shows the {issue} the user means (0-based index), then describe it.
Return ONLY JSON with these keys:
{{"frame": int, "is_defect": bool (true if a real {issue} is visible), "defect_type": str, "element": str (the part or object affected), "room": str (the {area}),
 "trade": one of {trades} (the {category}), "severity": "minor" | "moderate" | "major",
 "description": str (max 12 words, plain English), "box_2d": [ymin, xmin, ymax, xmax] (0-1000, around the {issue} in the chosen frame),
 "duplicate_of": int or null (id of an already-logged {issue} this is the same as), "say": str (one short sentence to say aloud)}}
Rules: {not_issue} are NOT {issues} (is_defect false). If unsure of the {area}, use the hint.
User said: "{note}"
{area_cap} hint: "{room}"
Already logged: {known}
"""


@app.post("/api/triage")
async def triage(req: Request):
    check_passcode(req)
    rate_limit(req, "triage")
    body = await req.json()
    frames = [f for f in body.get("frames", []) if f][-3:]
    if not frames:
        raise HTTPException(400, "frames required")
    K = kind_of(body)
    prompt = TRIAGE_PROMPT.format(
        context=K["context"], issue=K["issue"], issues=K["issues"], area=K["area"], area_cap=K["area"].capitalize(),
        category=K["category"], not_issue=K["not_issue"],
        n=len(frames),
        trades=json.dumps(K["categories"]),
        note=(body.get("note") or "")[:300].replace('"', "'"),
        room=(body.get("room") or "")[:60].replace('"', "'"),
        known=json.dumps(body.get("known", [])[:60]),
    )
    parts = [types.Part.from_bytes(data=base64.b64decode(f), mime_type="image/jpeg") for f in frames]
    parts.append(types.Part.from_text(text=prompt))
    t0 = time.perf_counter()
    try:
        resp = await client.aio.models.generate_content(
            model=TRIAGE_MODEL,
            contents=parts,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2),
        )
        data = json.loads(resp.text)
    except Exception as e:
        log.exception("triage failed")
        return JSONResponse({"error": str(e)[:500], "ms": ms_since(t0)}, status_code=502)
    data["ms"] = ms_since(t0)
    data["usage"] = {"in": getattr(getattr(resp, "usage_metadata", None), "prompt_token_count", None), "out": getattr(getattr(resp, "usage_metadata", None), "candidates_token_count", None), "thinking": getattr(getattr(resp, "usage_metadata", None), "thoughts_token_count", None)}
    try:
        data["frame"] = max(0, min(int(data.get("frame", len(frames) - 1)), len(frames) - 1))
    except (TypeError, ValueError):
        data["frame"] = len(frames) - 1
    if data.get("trade") not in K["categories"]:
        data["trade"] = K["categories"][-1]
    return data


# ---------- 4. Managed Agent: builds and checks the report in its own sandbox ----------

AGENT_TEMPLATE = """You are the DefectLah report agent. Follow the skill below exactly and finish only when validate.py passes.

Base URL for this job: {base}
Job token: {job}

1. mkdir -p /work/in/photos /work/out /work/skill && cd /work
2. Download the skill scripts:
   for f in quality.py build_report.py validate.py; do curl -sf {base}/agent/skills/bsc-report/scripts/$f -o /work/skill/$f; done
   Also read {base}/agent/skills/bsc-report/SKILL.md and {base}/agent/AGENTS.md and follow them.
3. Download the job input: curl -sf {base}/api/jobs/{job}/defects.json -o /work/in/defects.json
   Then for each defect id in defects.json: curl -sf {base}/api/jobs/{job}/photos/<id>.jpg -o /work/in/photos/<id>.jpg
4. pip install --quiet reportlab pillow
5. python /work/skill/quality.py /work/in /work/out/quality.json
6. python /work/skill/build_report.py /work/in /work/out
7. python /work/skill/validate.py /work/in /work/out   (if it fails, read the errors, fix only what you are allowed to fix, rerun; at most 2 retries)
8. Upload the results:
   curl -sf -X POST -F "files=@/work/out/report.pdf" -F "files=@/work/out/report.csv" -F "files=@/work/out/manifest.json" {base}/api/jobs/{job}/upload
9. Reply with one line: how many items are in the report and how many need a retake.
Never invent, edit or drop item fields. Photos that fail the quality check go into manifest.json needs_retake, not the report.
"""


@app.post("/api/report")
async def start_report(req: Request):
    check_passcode(req)
    rate_limit(req, "report")
    body = await req.json()
    defects = body.get("defects", [])
    if not defects:
        raise HTTPException(400, "no defects")
    job = secrets.token_urlsafe(16)
    K = kind_of(body)
    photos = {}
    clean = []
    for d in defects[:80]:
        did = int(d["id"])
        if d.get("photo"):
            photos[did] = base64.b64decode(d["photo"])
        row = {k: d.get(k) for k in ["id", "room", "element", "defect_type", "trade", "severity", "description", "box_2d", "sightings", "note"]}
        # Normalise before the agent sees it, so its validator never blocks on a field the app left empty.
        row["room"] = (row.get("room") or "").strip() or "Unspecified"
        if row.get("trade") not in K["categories"]:
            row["trade"] = K["categories"][-1]
        if not (row.get("description") or "").strip():
            row["description"] = (row.get("note") or "").strip() or f"{K['issue'].capitalize()} (no description)"
        clean.append(row)
    base = str(req.base_url).rstrip("/")
    if base.startswith("http://") and "localhost" not in base and "127.0.0.1" not in base:
        base = "https://" + base[len("http://"):]
    meta = {"kind": body.get("kind") if body.get("kind") in KINDS else "flat", "title": K["report_title"], "note": K["report_note"],
            "issues": K["issues"], "area": K["area"], "category": K["category"], "categories": K["categories"]}
    JOBS[job] = {"meta": meta, "defects": clean, "photos": photos, "files": {}, "created": time.time(), "interaction": None, "error": None}

    payload = {
        "agent": AGENT_ID,
        "input": AGENT_TEMPLATE.format(base=base, job=job),
        "environment": "remote",
        "background": True,
        "agent_config": {"type": "antigravity", "max_total_tokens": AGENT_MAX_TOKENS},
    }
    if AGENT_MODEL:
        payload["agent_config"]["model"] = AGENT_MODEL
    headers = api_headers() | {"Api-Revision": "2026-05-20"}
    r = await http.post(f"{API_BASE}/interactions", headers=headers, json=payload)
    if r.status_code not in (200, 201):
        JOBS[job]["error"] = r.text[:800]
        log.warning("agent start failed %s %s", r.status_code, r.text[:300])
        return JSONResponse({"job": job, "error": r.text[:800]}, status_code=502)
    JOBS[job]["interaction"] = r.json().get("id")
    return {"job": job, "interaction": JOBS[job]["interaction"]}


@app.get("/api/report/{job}")
async def report_status(job: str):
    j = JOBS.get(job)
    if not j:
        raise HTTPException(404, "unknown job")
    out = {"job": job, "files": sorted(j["files"].keys()), "error": j["error"], "status": None, "text": None, "tokens": None}
    if "manifest.json" in j["files"]:
        try:
            out["manifest"] = json.loads(j["files"]["manifest.json"])
        except Exception:
            out["manifest"] = None
    if j["interaction"]:
        r = await http.get(f"{API_BASE}/interactions/{j['interaction']}", headers=api_headers())
        if r.status_code == 200:
            data = r.json()
            out["status"] = data.get("status")
            out["tokens"] = (data.get("usage") or {}).get("total_tokens")
            text = data.get("output_text")
            if not text:
                for o in data.get("outputs", []) or []:
                    if isinstance(o, dict) and o.get("type") == "text":
                        text = o.get("text")
            out["text"] = (text or "")[-600:] or None
        else:
            out["status"] = f"poll error {r.status_code}"
    return out


@app.get("/api/jobs/{job}/defects.json")
async def job_defects(job: str):
    j = JOBS.get(job) or {}
    if not j:
        raise HTTPException(404)
    return {"meta": j.get("meta", {}), "defects": j["defects"]}


@app.get("/api/jobs/{job}/photos/{name}")
async def job_photo(job: str, name: str):
    j = JOBS.get(job)
    try:
        did = int(name.split(".")[0])
    except ValueError:
        raise HTTPException(404)
    if not j or did not in j["photos"]:
        raise HTTPException(404)
    return Response(j["photos"][did], media_type="image/jpeg")


@app.post("/api/jobs/{job}/upload")
async def job_upload(job: str, files: list[UploadFile] = File(...)):
    j = JOBS.get(job)
    if not j:
        raise HTTPException(404)
    for f in files:
        name = Path(f.filename or "file").name
        if name in {"report.pdf", "report.csv", "manifest.json", "quality.json"}:
            j["files"][name] = await f.read()
    return {"ok": True, "files": sorted(j["files"].keys())}


@app.get("/api/jobs/{job}/files/{name}")
async def job_file(job: str, name: str):
    j = JOBS.get(job)
    if not j or name not in j["files"]:
        raise HTTPException(404)
    media = {"pdf": "application/pdf", "csv": "text/csv", "json": "application/json"}.get(name.rsplit(".", 1)[-1], "application/octet-stream")
    return Response(j["files"][name], media_type=media, headers={"Content-Disposition": f'inline; filename="{name}"'})


# ---------- 5. Fix mode: diagnose a broken thing, then book a tradesperson ----------

DIAGNOSE_PROMPT = """You help a home owner in Singapore with something broken at home (taps, pipes, toilets, sinks, doors,
hinges, cabinets, lights, switches, appliances). You get camera frame(s) and what the owner said.
Return ONLY JSON:
{{"item": str, "problem": str (max 14 words), "likely_cause": str (max 20 words),
 "route": "diy" | "professional" | "emergency",
 "trade": one of ["plumber","electrician","handyman","aircon technician","appliance repair","locksmith","other"],
 "diy_steps": [str, ...] (3-6 short imperative steps, only if route is diy, else []),
 "tools": [str, ...], "safety": str (one sentence, always include the most important safety point),
 "urgency": "today" | "this week" | "whenever", "say": str (one or two short sentences to say aloud),
 "summary_for_pro": str (3-4 sentences a tradesperson needs: what it is and where in the home, the symptoms the owner described, the likely cause, parts or tools likely needed, and anything the owner already tried)}}
Rules: anything involving mains electricity inside walls or the DB box, gas, structural cracks, or water near electricity is never diy.
Gas smell, sparks, smoke or flooding near power is "emergency": tell them to stop, switch off at the mains if safe, and call 995 if anyone is in danger.
Owner said: "{note}"
"""


@app.post("/api/diagnose")
async def diagnose(req: Request):
    check_passcode(req)
    rate_limit(req, "diagnose")
    body = await req.json()
    frames = [f for f in body.get("frames", []) if f][-3:]
    if not frames:
        raise HTTPException(400, "frames required")
    note = (body.get("note") or "")[:300].replace('"', "'")
    t0 = time.perf_counter()

    # Decision 1 routes first: a fast, calibrated read on whether this is safe to DIY.
    route_task = http.post(f"{API_BASE}/decisions", headers=api_headers(), json={
        "model": DECISION_MODEL,
        "input": [{"type": "image", "data": frames[-1], "mime_type": "image/jpeg", "resolution": "low"},
                  {"type": "text", "text": f"Owner says: {note}"}],
        "questions": {"route": {"type": "choice", "instructions": "How should a typical home owner deal with the problem shown?",
                                "criteria": {"diy": "A simple, safe fix the owner can do with basic tools (e.g. replace a washer, tighten a hinge, unclog a trap).",
                                             "professional": "Needs a licensed or skilled tradesperson (concealed pipes, wiring, appliances internals, anything risky).",
                                             "emergency": "Immediate danger: gas smell, sparks, smoke, or water near electricity."}}},
    })
    parts = [types.Part.from_bytes(data=base64.b64decode(f), mime_type="image/jpeg") for f in frames]
    parts.append(types.Part.from_text(text=DIAGNOSE_PROMPT.format(note=note)))
    gen_task = client.aio.models.generate_content(
        model=TRIAGE_MODEL, contents=parts,
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2))
    route_r, gen = await asyncio.gather(route_task, gen_task, return_exceptions=True)
    out = {}
    if isinstance(gen, Exception):
        return JSONResponse({"error": str(gen)[:500]}, status_code=502)
    try:
        out = json.loads(gen.text)
    except Exception:
        return JSONResponse({"error": "could not parse diagnosis"}, status_code=502)
    if not isinstance(route_r, Exception) and route_r.status_code == 200:
        ans = route_r.json().get("answers", {}).get("route", {})
        out["decision"] = {"route": ans.get("choice"), "probabilities": ans.get("probabilities"), "confidence": ans.get("confidence")}
        # Safety wins: if either model says emergency or professional, never show DIY steps.
        order = {"diy": 0, "professional": 1, "emergency": 2}
        if order.get(ans.get("choice"), 0) > order.get(out.get("route"), 0) and (ans.get("confidence") or 0) > 0.6:
            out["route"] = ans.get("choice")
            out["diy_steps"] = []
    out["ms"] = ms_since(t0)
    out["usage"] = {"in": getattr(getattr(gen, "usage_metadata", None), "prompt_token_count", None), "out": getattr(getattr(gen, "usage_metadata", None), "candidates_token_count", None), "thinking": getattr(getattr(gen, "usage_metadata", None), "thoughts_token_count", None)}
    return out


BOOKINGS: dict[str, dict] = {}


@app.post("/api/bookings")
async def create_booking(req: Request):
    check_passcode(req)
    rate_limit(req, "booking")
    body = await req.json()
    bid = secrets.token_urlsafe(9)
    BOOKINGS[bid] = {
        "id": bid, "status": "waiting_for_pro", "created": time.time(),
        "owner": (body.get("owner") or "the owner")[:40],
        "area": (body.get("area") or "")[:60],
        "problem": (body.get("problem") or "")[:200],
        "summary": (body.get("summary") or "")[:500],
        "trade": (body.get("trade") or "tradesperson")[:40],
        "availability": (body.get("availability") or "")[:200],
        "urgency": (body.get("urgency") or "")[:20],
        "likely_cause": (body.get("likely_cause") or "")[:200],
        "symptoms": (body.get("symptoms") or "")[:300],
        "tools": [str(t)[:40] for t in (body.get("tools") or [])][:8],
        "safety": (body.get("safety") or "")[:200],
        "route": (body.get("route") or "")[:20],
        "diy_tried": bool(body.get("diy_tried")),
        "diy_progress": (body.get("diy_progress") or "")[:200],
        "photo": body.get("photo") or "",
        "proposal": None, "transcript": [],
    }
    base = str(req.base_url).rstrip("/")
    if base.startswith("http://") and "localhost" not in base and "127.0.0.1" not in base:
        base = "https://" + base[len("http://"):]
    return {"id": bid, "link": f"{base}/pro/{bid}"}


def public_booking(b: dict) -> dict:
    return {k: v for k, v in b.items() if k not in {"photo"}}


@app.get("/api/bookings/{bid}")
async def get_booking(bid: str):
    b = BOOKINGS.get(bid)
    if not b:
        raise HTTPException(404, "unknown booking")
    return public_booking(b)


@app.get("/api/bookings/{bid}/photo")
async def booking_photo(bid: str):
    b = BOOKINGS.get(bid)
    if not b or not b["photo"]:
        raise HTTPException(404)
    return Response(base64.b64decode(b["photo"]), media_type="image/jpeg")


@app.post("/api/bookings/{bid}/token")
async def booking_token(bid: str, req: Request):
    """The tradesperson's page gets its own single-use Live token; no passcode, but only for a real booking."""
    if bid not in BOOKINGS:
        raise HTTPException(404)
    rate_limit(req, "token")
    now = datetime.datetime.now(tz=datetime.timezone.utc)
    tok = await asyncio.to_thread(lambda: client.auth_tokens.create(config={
        "uses": 1, "expire_time": now + datetime.timedelta(minutes=15),
        "new_session_expire_time": now + datetime.timedelta(minutes=1),
        "live_connect_constraints": {"model": LIVE_MODEL},
        "lock_additional_fields": [],  # lock only the model, as in /api/token
        "http_options": {"api_version": "v1beta"}}))
    BOOKINGS[bid]["status"] = "talking"
    return {"token": tok.name, "model": LIVE_MODEL}


@app.post("/api/bookings/{bid}/ring")
async def booking_ring(bid: str, req: Request):
    """The tradesperson's page reports that the call is ringing, or that they declined it."""
    b = BOOKINGS.get(bid)
    if not b:
        raise HTTPException(404)
    state = (await req.json()).get("state")
    if state == "ringing" and b["status"] in ("waiting_for_pro", "declined_by_pro"):
        b["status"] = "ringing"
    elif state == "declined" and b["status"] in ("waiting_for_pro", "ringing"):
        b["status"] = "declined_by_pro"
        b["transcript"].append({"who": "pro", "text": "(declined the call)"})
    return {"status": b["status"]}


@app.post("/api/bookings/{bid}/proposal")
async def booking_proposal(bid: str, req: Request):
    b = BOOKINGS.get(bid)
    if not b:
        raise HTTPException(404)
    body = await req.json()
    b["proposal"] = {k: (str(body.get(k) or ""))[:200] for k in ["start_iso", "when_text", "fee", "pro_name", "pro_phone", "notes"]}
    b["status"] = "proposed"
    return {"ok": True}


@app.post("/api/bookings/{bid}/transcript")
async def booking_transcript(bid: str, req: Request):
    b = BOOKINGS.get(bid)
    if not b:
        raise HTTPException(404)
    body = await req.json()
    b["transcript"].append({"who": str(body.get("who", ""))[:10], "text": str(body.get("text", ""))[:400]})
    b["transcript"] = b["transcript"][-60:]
    return {"ok": True}


@app.post("/api/bookings/{bid}/decision")
async def booking_decision(bid: str, req: Request):
    check_passcode(req)
    b = BOOKINGS.get(bid)
    if not b:
        raise HTTPException(404)
    body = await req.json()
    b["status"] = "confirmed" if body.get("confirm") else "declined"
    return public_booking(b)


@app.get("/pro/{bid}")
async def pro_page(bid: str):
    if bid not in BOOKINGS:
        raise HTTPException(404, "This booking link has expired.")
    return FileResponse(ROOT / "static" / "pro.html")


# ---------- static ----------

app.mount("/agent", StaticFiles(directory=ROOT / "agent"), name="agent")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/")
async def index():
    return FileResponse(ROOT / "static" / "index.html")
