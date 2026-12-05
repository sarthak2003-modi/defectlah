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
LIVE_MODEL = os.environ.get("LIVE_MODEL", "gemini-3.8-live")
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


def api_headers() -> dict:
    return {"x-goog-api-key": API_KEY, "Content-Type": "application/json"}


def check_passcode(req: Request) -> None:
    if PASSCODE and req.headers.get("x-demo-passcode", "") != PASSCODE:
        raise HTTPException(status_code=401, detail="Wrong or missing passcode")


def ms_since(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


@app.get("/healthz")
async def healthz():
    return {"ok": True, "models": {"live": LIVE_MODEL, "triage": TRIAGE_MODEL, "decision": DECISION_MODEL, "agent": AGENT_ID}}


@app.get("/api/config")
async def config():
    return {"liveModel": LIVE_MODEL, "needsPasscode": bool(PASSCODE), "trades": TRADES}


# ---------- 1. Ephemeral token: the browser talks to Gemini Live directly ----------

@app.post("/api/token")
async def token(req: Request):
    check_passcode(req)
    now = datetime.datetime.now(tz=datetime.timezone.utc)

    def create():
        return client.auth_tokens.create(
            config={
                "uses": 1,
                "expire_time": now + datetime.timedelta(minutes=30),
                "new_session_expire_time": now + datetime.timedelta(minutes=1),
                "live_connect_constraints": {"model": LIVE_MODEL},
                "http_options": {"api_version": "v1beta"},
            }
        )

    t0 = time.perf_counter()
    try:
        tok = await asyncio.to_thread(create)
    except Exception as e:  # surface the real error to the UI
        log.exception("token create failed")
        raise HTTPException(status_code=502, detail=f"Token error: {e}")
    return {"token": tok.name, "model": LIVE_MODEL, "ms": ms_since(t0)}


# ---------- 2. The gate: Gemini Decision 1 on every frame (~200 ms) ----------

@app.post("/api/check")
async def check(req: Request):
    check_passcode(req)
    body = await req.json()
    image = body.get("image", "")
    known = body.get("known", [])[:60]
    if not image:
        raise HTTPException(400, "image required")

    questions = {
        "is_defect": {
            "type": "noul",
            "instructions": (
                "This photo was taken during a new-flat defect inspection. Does it clearly show a building defect, "
                "such as a crack, chip, scratch, dent, stain, gap, uneven or missing grout, peeling paint, rust, "
                "or a damaged fitting on a wall, floor, tile, door, window, cabinet or ceiling? Pencil marks, "
                "shadows, reflections, dust, tape and stickers are not defects."
            ),
            "criteria": {
                "true_description": "A real building defect is clearly visible.",
                "false_description": "No building defect is visible; only normal surfaces, marks, shadows or objects.",
            },
        },
        "usable_photo": {
            "type": "noul",
            "instructions": "Is this photo sharp, well lit and close enough to serve as evidence of a defect in a report?",
        },
    }
    if known:
        options = {"new": "The defect in the photo is not any of the listed defects, or there is no defect."}
        for d in known:
            key = f"d{int(d['id'])}"
            options[key] = f"Defect #{d['id']}: {d.get('description', '')} ({d.get('room', 'unknown room')})"[:300]
        questions["which_defect"] = {
            "type": "choice",
            "instructions": "Which already-logged defect, if any, does this photo show?",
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
    answers = r.json().get("answers", {})
    which = answers.get("which_defect", {})
    return {
        "defect": answers.get("is_defect", {}).get("noul"),
        "usable": answers.get("usable_photo", {}).get("noul"),
        "which": which.get("choice"),
        "whichProb": (which.get("probabilities") or {}).get(which.get("choice", ""), None),
        "ms": elapsed,
    }


# ---------- 3. Gemini 4 Hydrogen: name it, box it, assign the trade ----------

TRIAGE_PROMPT = """You are inspecting a new HDB flat in Singapore for defects.
You get {n} camera frame(s) in time order (the last one is newest), what the owner said, and the defects already logged.
Pick the frame that best shows the defect the owner means (0-based index), then describe it.
Return ONLY JSON with these keys:
{{"frame": int, "is_defect": bool, "defect_type": str, "element": str, "room": str,
 "trade": one of {trades}, "severity": "minor" | "moderate" | "major",
 "description": str (max 12 words, plain English), "box_2d": [ymin, xmin, ymax, xmax] (0-1000, around the defect in the chosen frame),
 "duplicate_of": int or null (id of an already-logged defect this is the same as), "say": str (one short sentence to say aloud)}}
Rules: pencil marks, shadows, reflections, dust and stickers are NOT defects (is_defect false). If unsure of the room, use the room hint.
Owner said: "{note}"
Room hint: "{room}"
Already logged: {known}
"""


@app.post("/api/triage")
async def triage(req: Request):
    check_passcode(req)
    body = await req.json()
    frames = [f for f in body.get("frames", []) if f][-3:]
    if not frames:
        raise HTTPException(400, "frames required")
    prompt = TRIAGE_PROMPT.format(
        n=len(frames),
        trades=json.dumps(TRADES),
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
    try:
        data["frame"] = max(0, min(int(data.get("frame", len(frames) - 1)), len(frames) - 1))
    except (TypeError, ValueError):
        data["frame"] = len(frames) - 1
    if data.get("trade") not in TRADES:
        data["trade"] = "other"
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
9. Reply with one line: how many defects are in the report and how many need a retake.
Never invent, edit or drop defect fields. Photos that fail the quality check go into manifest.json needs_retake, not the report.
"""


@app.post("/api/report")
async def start_report(req: Request):
    check_passcode(req)
    body = await req.json()
    defects = body.get("defects", [])
    if not defects:
        raise HTTPException(400, "no defects")
    job = secrets.token_urlsafe(16)
    photos = {}
    clean = []
    for d in defects[:80]:
        did = int(d["id"])
        if d.get("photo"):
            photos[did] = base64.b64decode(d["photo"])
        clean.append({k: d.get(k) for k in ["id", "room", "element", "defect_type", "trade", "severity", "description", "box_2d", "sightings", "note"]})
    base = str(req.base_url).rstrip("/")
    if base.startswith("http://") and "localhost" not in base and "127.0.0.1" not in base:
        base = "https://" + base[len("http://"):]
    JOBS[job] = {"defects": clean, "photos": photos, "files": {}, "created": time.time(), "interaction": None, "error": None}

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
    return {"defects": j["defects"]}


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
 "summary_for_pro": str (2 sentences a tradesperson needs: what, where, symptoms)}}
Rules: anything involving mains electricity inside walls or the DB box, gas, structural cracks, or water near electricity is never diy.
Gas smell, sparks, smoke or flooding near power is "emergency": tell them to stop, switch off at the mains if safe, and call 995 if anyone is in danger.
Owner said: "{note}"
"""


@app.post("/api/diagnose")
async def diagnose(req: Request):
    check_passcode(req)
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
    return out


BOOKINGS: dict[str, dict] = {}


@app.post("/api/bookings")
async def create_booking(req: Request):
    check_passcode(req)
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
async def booking_token(bid: str):
    """The tradesperson's page gets its own single-use Live token; no passcode, but only for a real booking."""
    if bid not in BOOKINGS:
        raise HTTPException(404)
    now = datetime.datetime.now(tz=datetime.timezone.utc)
    tok = await asyncio.to_thread(lambda: client.auth_tokens.create(config={
        "uses": 1, "expire_time": now + datetime.timedelta(minutes=15),
        "new_session_expire_time": now + datetime.timedelta(minutes=1),
        "live_connect_constraints": {"model": LIVE_MODEL}, "http_options": {"api_version": "v1beta"}}))
    BOOKINGS[bid]["status"] = "talking"
    return {"token": tok.name, "model": LIVE_MODEL}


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
