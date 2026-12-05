# DefectLah

**Got your BTO keys? Walk, point, talk, report done.**

New HDB flat owners have 30 days from key collection to report defects, before renovation starts. DefectLah turns that walkthrough into a conversation: point an iPad at a defect, say "this", and it is logged with a boxed photo, room and trade. It also catches defects you walk past without mentioning, and a Managed Agent builds and checks the final report in the background.

Built at JustBuildLah with Gemini 4 for Everyone (Google x 65labs, Singapore, 5 Dec 2026). Not affiliated with HDB.

## How it works: a cascade

| Step | Google service | What it does |
| --- | --- | --- |
| Voice and camera | **Gemini 3.8 Live** (`gemini-3.8-live`) | Talks with you, watches the camera at 1 fps, calls `log_defect` (non-blocking, so it keeps talking) |
| Gate, every frame | **Gemini Decision 1** (`gemini-decision-1`, Decisions API) | Is this a defect? Is it one we already logged? Is the photo usable? Probabilities in ~150-250 ms |
| Describe | **Gemini 4 Hydrogen** (`gemini-4-hydrogen`) | Only for frames that pass the gate: picks the best frame, boxes the defect (`box_2d`), names it, assigns the trade |
| Report | **Managed Agents** (`antigravity-preview-09-2026`) | In its own sandbox: scores photo sharpness, builds PDF + CSV, runs `validate.py`, blocks blurry photos |
| Hosting | **Cloud Run** (`asia-southeast1`) + **Secret Manager** | Serves the app, mints single-use Live tokens, runs the cascade endpoints |

The browser connects to Gemini Live directly with a short-lived token, so audio never goes through the server. The Decisions API is cheap and fast enough to check every frame, so the expensive model only sees frames that matter. That is also what makes "catch what I missed" possible.

```
iPad browser ──audio + frames──▶ Gemini 3.8 Live ──log_defect──▶ browser
     │                                                    │
     └──▶ Cloud Run /api/check ──▶ Decision 1 (gate) ──pass──▶ /api/triage ──▶ Gemini 4 Hydrogen
     └──▶ Cloud Run /api/report ──▶ Managed Agent (quality.py → build_report.py → validate.py) ──▶ PDF + CSV
```

## Try it

Open the deployed URL in Chrome (laptop) or Safari (iPad), allow camera and microphone, press **Start inspection**, point at something and say "this". No camera handy? Use **Try a sample video**.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export GEMINI_API_KEY=...   # never commit this
uvicorn main:app --reload --port 8080
# open http://localhost:8080 (camera and mic work on localhost)
```

## Deploy

```bash
gcloud config set project YOUR_PROJECT_ID
./deploy.sh    # stores the key in Secret Manager if needed, deploys to Cloud Run, prints the URL
```

Optional environment variables: `DEMO_PASSCODE` (protects the token endpoint), `AGENT_MODEL` (e.g. `gemini-4-argon` for the agent).

## Evaluation (how we verified it)

1. Write `eval/ground_truth.csv` (see `eval/ground_truth_template.csv`) **before** running anything, and commit it. Rows: real defects, repeat sightings, decoys (pencil marks, shadows), and planted defects you walk past without mentioning.
2. Record a walkthrough video of the staged defects. Load it with **Try a sample video** and let it play through. Repeat 3 times.
3. Press **Export eval log** after each run, then:

```bash
python eval/score.py eval/ground_truth.csv eval/runs/*.json
```

It reports defects logged, planted misses caught, false "please check" items, decoys refused, repeats merged, how many frames reached Hydrogen, and median latencies.

## Licence

Apache-2.0
