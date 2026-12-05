# DefectLah

**Point, say "this", done.** Voice-and-camera inspections, built on Gemini.

**Live app:** https://defectlah-iut24lonza-as.a.run.app (open, no sign-in) · **Code:** this repo

- Point your phone at what's wrong and talk. Gemini 4 Live leads the walk, logs each issue with a boxed photo, where it is and who fixes it, and catches the ones you walk past.
- A cascade keeps it fast and cheap: Gemini Decision 1 checks every frame in about 0.4 s, and only frames that pass go to Gemini 4. On a labelled walk-through that meant 53% fewer Gemini 4 calls at half the cost.
- A Managed Agent builds and checks the PDF report in its own sandbox; for repairs, a Gemini Live agent talks to the tradesperson in an in-browser call and books the slot.

![The DefectLah cascade: Gemini 4 Live, Decision 1 on every frame, Gemini 4 only for frames that pass](docs/cascade.png)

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

Open the deployed URL in Chrome or Safari (phone, iPad or laptop), pick a tab, allow camera and microphone, and press start. Point at something and say "this". No defects nearby? Press **Use sample photos**: real defect photos become the camera while your microphone and the whole Gemini pipeline run for real. You can add it to your home screen; it runs full screen.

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

## How we checked it

![Measured on the live app: plain Gemini 4 on every frame vs the cascade](docs/benchmark.png)

**Measured accuracy (live app, eval v2: 50 labelled photos across all four inspection tabs, walked twice, plus 60 degraded copies and 15 Fix it cases):** every real issue flagged (34/34 in both walks), clean scenes ignored 31 of 32 times (all 100 checks scored), 28/28 categories correct, 10/11 repeat views merged correctly; but only 28/34 issues got their own row, because 5 different-but-similar issues were merged into an earlier one (a known weakness). Degraded photos (blur, dark, 160 px, rotated, cropped, JPEG q10): 60/60 still logged or sent for a retake, none wrongly called clean. Fix it: 15/15 routes as labelled and none of the 8 dangerous jobs sent to DIY. Decision 1 median 0.41 s, Gemini 4 median 4.8 s (p90 7.4 s). Details, every error, and the earlier 24-photo run: [eval/results_v2.md](eval/results_v2.md), [eval/results.md](eval/results.md).

**Cascade vs plain Gemini 4 (live app, labelled 60-frame walk-through):** the cascade made 53% fewer Gemini 4 calls (28 vs 60) and cost half as much ($2.49 vs $4.93 per 10-minute walk), and caught 5 of 6 defects where plain Gemini 4 caught 6 (one repeat view merged into the wrong item). Both made one false log. [eval/bench_results.md](eval/bench_results.md).

**The bug the tests found.** Early on, Live answered "logged it" but nothing was logged. Capturing the session's setup message and testing with a single "ping" tool showed why: an ephemeral token created with `live_connect_constraints` and no `lock_additional_fields` locks every session setting to defaults, so the browser's system prompt and tools were silently dropped. `lock_additional_fields: []` (lock only the model) fixed it, and every tool (log, set room, finish, diagnose, book, propose, confirm) then fired by voice on the live app. See `main.py` `/api/token`.

**To repeat the walk-through eval with your own footage:**

1. Write `eval/ground_truth.csv` (see `eval/ground_truth_template.csv`) **before** running anything, and commit it. Rows: real defects, repeat sightings, decoys (pencil marks, shadows), and planted defects you walk past without mentioning.
2. Record a walkthrough video of the staged defects. Load it with **Try a sample video** and let it play through. Repeat 3 times.
3. Press **Export eval log** after each run, then:

```bash
python eval/score.py eval/ground_truth.csv eval/runs/*.json
```

It reports defects logged, planted misses caught, false "please check" items, decoys refused, repeats merged, how many frames reached Hydrogen, and median latencies.

## Limitations

- **No real phone dialling.** The booking agent reaches the tradesperson through a link that opens as an incoming call in the browser; placing an actual phone call or SMS needs a telephony provider (such as Twilio), which we did not add. You tap Send on a pre-filled WhatsApp message.
- **Voice testing.** Voice and tool calls were tested end to end on the live app with lines sent into the Gemini Live session; accuracy on spoken Singlish has not been measured formally.
- **Evals are small.** 24 labelled photos and one 60-frame walk-through, run once, with photos rather than a live camera. Both are reproducible from `eval/`.
- **Not affiliated with HDB.** Reports are prepared for the owner and are not official documents.

## Licence

Apache-2.0
