# Benchmark: plain Gemini 4 vs the DefectLah cascade

Run on the live app (https://defectlah-iut24lonza-as.a.run.app) on 5 Dec 2026, cascade arm started 2026-12-05 13:43:27 +0800, plain arm right after.
A labelled 60-second walk-through at 1 frame per second ([bench_stream.csv](bench_stream.csv), labels committed in b0a3384 before any run):
60 frames from 13 Wikimedia Commons photos ([bench_sources.csv](bench_sources.csv)); 46 clean frames (empty rooms, new kitchens,
a white brick wall, white tile, a steel sink; consecutive frames are overlapping crops, like a camera panning) and 14 defect frames
showing 6 different defects (A peeling paint, B cracked plaster, C switch cover missing, D broken floor tile, E peeling bathroom
paint, F collapsed ceiling), each seen 2–3 times in a row as when you linger.

- **Plain:** every frame goes to Gemini 4 (`/api/triage`) with the running list of logged items, so it can use its own
  duplicate check. `is_defect` true and not a duplicate is a new log.
- **Cascade:** every frame goes to Decision 1 (`/api/check`); only frames with defect ≥ 0.15, usable ≥ 0.2 and no match to a
  logged item above 0.7 go on to Gemini 4. These are the app's thresholds when you say "this".
- **Cascade, scan gate:** the background "catches what you missed" scan only escalates above defect 0.85. Replayed offline
  from the cascade arm's recorded scores; approximate, no extra calls.

Script: [bench_cascade.py](bench_cascade.py) (run) and [bench_report.py](bench_report.py) (table). Raw: [bench_results.json](bench_results.json).

| | Plain: Gemini 4 on every frame | Cascade (voice-log gate ≥ 0.15) | Cascade (scan gate > 0.85, replayed) |
|---|---|---|---|
| Unique defects caught | 6 of 6 | 5 of 6 (missed E) | 2 of 6 (missed B, C, E, F) |
| Duplicate logs of the same defect | 0 | 0 | 0 |
| False logs on clean frames | 1 | 1 | 0 |
| Repeat views merged into the wrong item | 0 | 2 | 1 |
| Gemini 4 calls (of 60 frames) | 60 | 28 | 2 |
| Decision 1 calls | 0 | 60 | 60 |
| Gemini 4 tokens in / out+thinking | 94,892 / 46,769 | 44,151 / 23,884 | 3,105 / 1,421 |
| Decision 1 input tokens | 0 | 40,055 | 40,055 |
| Cost for this 60-frame walk | $0.49 | $0.25 | $0.0193 |
| Cost per 10-minute walk at 1 fps | $4.93 | $2.49 | $0.19 |
| Time per frame, median / p90 | 5.5 s / 10.0 s | 1.5 s / 9.7 s | 1.2 s / 1.5 s |
| Decision 1 server time, median | – | 418 ms | 418 ms |
| Gemini 4 server time, median / p90 | 4.8 s / 9.1 s | 5.1 s / 8.6 s | 5.1 s / 5.1 s |
| Time to a new card, median | 5.6 s | 6.8 s | 6.8 s |
| Frames per second, one request at a time | 0.18 | 0.67 | 0.87 |

Costs use the tokens each API returned and published prices: Gemini 4 Hydrogen $1.50 per 1M input and $7.50 per 1M output
including thinking ([Vertex AI pricing](https://cloud.google.com/vertex-ai/generative-ai/pricing)); Decision 1 $0.10 per 1M
input, no output charge. "Time per frame" is end to end from the test machine; "server time" is the model call measured on
Cloud Run. Waits on our own rate limiter (plain arm: 260 s) are excluded.

## Summary

1. The cascade sent 53% fewer frames to Gemini 4 (28 vs 60) and cost 49% less
   ($2.49 vs $4.93 per 10-minute walk at 1 fps).
2. It handled a frame in 1.5 s median vs 5.5 s, because most clean frames stop
   at Decision 1 (~418 ms); a new card took 6.8 s vs 5.6 s, since
   the gate adds a step before Gemini 4.
3. Plain caught all 6 defects; the cascade caught 5. Decision 1 matched both views of E (peeling bathroom paint) to the
   already-logged A (peeling paint, another wall), so E was merged instead of logged. Both arms made the same one false log on a
   clean grout joint, and neither logged a duplicate.
4. The scan gate (> 0.85) cost $0.19 per 10 minutes and logged nothing false, but caught only 2 of 6, which is
   why the app uses it only to suggest missed defects; your "this" uses the lower 0.15 gate.

**Pitch line (strictly true for this run):** on a labelled 60-second walk-through, the cascade made 53% fewer Gemini 4
calls and cost half as much as running Gemini 4 on every frame, and caught 5 of the 6 defects that plain Gemini 4 caught.

## Errors, looked at one by one

- **False log, both arms:** frame 15 (plain: frame 16), a clean white brick wall. Gemini 4 called the normal vertical grout
  joint "hairline cracking along the vertical wall panel joint" (plain: "cracked filler"). Checked by eye: the joint is intact.
  Later brick frames were merged into that item, so it was one false card, not four.
- **Missed E, cascade only:** frames 46–47. Decision 1's "which logged item is this?" picked A with p = 0.79 and 0.88. Both are
  peeling paint; the benchmark gave every frame the same empty room name, while in the app each logged item carries its room
  (living room vs bathroom), which Decision 1 sees. Not measured here; raising the match threshold to 0.9 or requiring the
  same room would have kept E.
- **Gate passes on textured or busy clean scenes:** the living room's rough walls and the kitchens scored 0.15–0.25 at Decision 1
  and went on to Gemini 4, which rejected them. That's where most of the cascade's 28 Gemini 4 calls went.

## What this does not measure

- Gemini Live (voice) is not in this benchmark: its WebSocket can't be reached from the machine that ran it.
- One run, one walk, photos rather than live camera video; numbers will move between runs (Gemini 4 latency varied
  4.1–19 s here).
