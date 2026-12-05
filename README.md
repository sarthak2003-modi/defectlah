# DefectLah

**Point, say "this", done.** Inspections by voice and camera, with Gemini.

Point a phone or iPad at what is wrong and talk. DefectLah logs each issue with a boxed photo, where it is and who should fix it, catches the ones you walk past without mentioning, and a Managed Agent builds and checks the report in the background.

| Tab | For | What you get |
| --- | --- | --- |
| **New flat** | HDB BTO owners (30 days from key collection to report defects) | Defect list by room and trade for the Building Service Centre |
| **Washroom** | Cleaners and facility teams | What to clean, restock or repair, with photos |
| **Product QC** | Makers and small shops | Defects per unit and a running defect rate |
| **Rental** | Tenants and landlords | A timestamped condition record for move-in or move-out |
| **Fix it** | Anyone with something broken at home | A diagnosis, DIY steps, or a plumber, electrician or handyman booked by the DefectLah agent |

In every inspection tab, Gemini Live leads: it walks you through a checklist for that kind of inspection, listens for "this", and nudges you on when you go quiet. Each tab has its own profile (`KINDS` in `main.py`) that drives the Live prompt, the Decision 1 gate, the Gemini 4 triage and the report.

### Fix it and the booking agent

1. Show the broken thing and say what happened. **Decision 1** routes it (DIY, professional or emergency) while **Gemini 4 Hydrogen** diagnoses it; if either says it is unsafe, there are no DIY steps.
2. DIY: Live walks you through the steps one at a time, highlighting each on screen and watching the camera.
3. Professional: Live asks your name, area (never your address) and availability, then creates a booking link to send by WhatsApp, SMS or QR.
4. The tradesperson opens the link and talks to the **DefectLah agent** (Gemini Live on their phone), which introduces itself as an AI authorised by you, agrees a slot and a quote, and sends them back.
5. Your Live session tells you the proposal; say "confirm" or tap, and you get a calendar file. The tradesperson's page shows it is confirmed.

It does not place phone calls: that needs a telephony service outside Google. The link keeps it all in Gemini Live, and the tradesperson knows from the first sentence that they are talking to an AI.

Built at JustBuildLah with Gemini 4 for Everyone (Google x 65labs, Singapore, 5 Dec 2026). Not affiliated with HDB.

## How it works: a cascade

| Step | Google service | What it does |
| --- | --- | --- |
| Voice and camera | **Gemini 4 Live** (`gemini-4-live`) | Talks with you, watches the camera at 1 fps, calls `log_defect` (non-blocking, so it keeps talking). Connects in 85–180 ms; the tool call fires about 1–1.5 s after "this" |
| Gate, every frame | **Gemini Decision 1** (`gemini-decision-1`, Decisions API) | Is this a defect? Is it one we already logged? Is the photo usable? Probabilities in 365–660 ms, typically about 400 ms |
| Describe | **Gemini 4 Hydrogen** (`gemini-4-hydrogen`) | Only for frames that pass the gate: picks the best frame, boxes the defect (`box_2d`), names it, assigns the trade. 3.6–4.8 s per issue; 5.5–12 s for a Fix it diagnosis |
| Report | **Managed Agents** (`antigravity-preview-09-2026`) | In its own sandbox: scores photo sharpness, builds PDF + CSV, runs `validate.py`, blocks blurry photos, flags near-duplicates. 41–54 s and about 40–54k tokens per report |
| Hosting | **Cloud Run** (`asia-southeast1`) + **Secret Manager** | Serves the app, mints single-use Live tokens, runs the cascade endpoints |

The browser connects to Gemini Live directly with a short-lived token, so audio never goes through the server. The Decisions API is cheap and fast enough to check every frame, so the expensive model only sees frames that matter. That is also what makes "catch what I missed" possible.

Measured on the deployed app on 5 Dec 2026 (real Gemini, photos as the camera): saying "this" fills a card in 4.2–5.4 s (Decision 1 about 0.4 s, then Gemini 4 Hydrogen 3.6–4.8 s), and "send it" returns a validated PDF in 41–54 s.

```
iPad browser ──audio + frames──▶ Gemini 4 Live   ──log_defect──▶ browser
     │                                                    │
     └──▶ Cloud Run /api/check ──▶ Decision 1 (gate) ──pass──▶ /api/triage ──▶ Gemini 4 Hydrogen
     └──▶ Cloud Run /api/report ──▶ Managed Agent (quality.py → build_report.py → validate.py) ──▶ PDF + CSV
```

## Try it

Open the deployed URL in Chrome or Safari (phone, iPad or laptop), enter the passcode, pick a tab, allow camera and microphone, and press start. Point at something and say "this". No camera handy? Use **Try a sample video**. You can add it to your home screen; it runs full screen.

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
./deploy.sh    # stores the key and an app passcode in Secret Manager, deploys to Cloud Run, prints the URL
```

To open the app to everyone (for judging), deploy without the passcode; rate limits still protect the Gemini quota (per-IP windows and a daily ceiling per endpoint, then a friendly "try again in a minute"):

```bash
OPEN=1 bash deploy.sh    # no passcode
bash deploy.sh           # passcode back on
```

The app passcode lives in Secret Manager as `demo-passcode`; every endpoint that calls Gemini checks it, except the tradesperson's booking link, which only works for bookings a passcode holder created. Optional: `AGENT_MODEL=gemini-4-argon ./deploy.sh` to choose the agent's model.

## Evaluation (how we verified it)

**Measured accuracy (live app, 24 labelled photos):** 12/13 real issues logged, 6/6 clean decoys rejected, 3/3 repeats merged, 12/12 categories correct; Decision 1 median 444 ms, Gemini 4 median 5.9 s. Details and the one miss: [eval/results.md](eval/results.md).

**Cascade vs plain Gemini 4 (live app, labelled 60-frame walk-through):** the cascade made 53% fewer Gemini 4 calls (28 vs 60) and cost half as much ($2.49 vs $4.93 per 10-minute walk), and caught 5 of 6 defects where plain Gemini 4 caught 6 (one repeat view merged into the wrong item). Both made one false log. [eval/bench_results.md](eval/bench_results.md).

1. Write `eval/ground_truth.csv` (see `eval/ground_truth_template.csv`) **before** running anything, and commit it. Rows: real defects, repeat sightings, decoys (pencil marks, shadows), and planted defects you walk past without mentioning.
2. Record a walkthrough video of the staged defects. Load it with **Try a sample video** and let it play through. Repeat 3 times.
3. Press **Export eval log** after each run, then:

```bash
python eval/score.py eval/ground_truth.csv eval/runs/*.json
```

It reports defects logged, planted misses caught, false "please check" items, decoys refused, repeats merged, how many frames reached Hydrogen, and median latencies.

## Licence

Apache-2.0
