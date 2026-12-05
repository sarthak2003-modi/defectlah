# Architecture segment: voiceover script (60 s)

Read by Gemini TTS (`gemini-3.8-flash-tts`, voice Charon) in `demo/screen/100_arch_vo.wav` on the `demo-media` branch: a calm, neutral explainer read. Each line starts at its beat in `demo/arch/arch_scene.py`; pauses longer than 0.3 s are shortened and no line is sped up by more than 1.15x. The earlier Puck read is kept as `100_arch_vo_sg.wav`. Numbers only from `eval/bench_results.md` and `eval/results_v2.md`.

Style prompt sent with each line (the `/api/tts` endpoint puts it before the text):

```
### DIRECTOR'S NOTES
Narrate like a thoughtful maths explainer: calm, clear, curious and warm, unhurried pace, precise, with gentle emphasis on the numbers and brief pauses between ideas. Neutral accent.

### TRANSCRIPT
```

The model sometimes reads these notes aloud or repeats the line, so every take was checked with speech-to-text and redone or cut where it did.

**0:00.00–0:05.00** A frame every second. A big model on each? Slow, and costly.

**0:05.00–0:19.00** So we built a cascade. Gemini 4 Live talks with you, and watches. Gemini Decision 1 checks every frame in about half a second. Defect? Usable? New? Only frames that pass reach Gemini 4.

**0:19.05–0:22.35** You say, this one. Gemini Live calls a tool.

**0:22.35–0:25.35** Decision 1 answers in under a second.

**0:25.35–0:28.55** Gemini 4 names it, rates it, boxes it.

**0:28.55–0:31.00** The agent builds the report.

**0:31.00–0:37.00** Against Gemini 4 on every frame: under half the calls, about half the cost.

**0:37.00–0:43.00** Fifty photos, walked twice. Every real issue flagged. No dangerous job sent to DIY.

**0:43.00–0:50.50** A Managed Agent builds and checks the report. And Gemini Live talks to the plumber, for you.

**0:50.50–1:00.00** Four Gemini models, each doing one job. DefectLah: point, say this, done.

## Sources

- "under half the calls, about half the cost": 28 vs 60 Gemini 4 calls, $2.49 vs $4.93 per 10-minute walk at 1 fps (`eval/bench_results.md`, one run, 60 labelled frames).
- "in about half a second" and "under a second": Decision 1 median 0.41 s, p90 0.57 s (`eval/results_v2.md`); the I/O card's call took 627 ms.
- "Fifty photos, walked twice. Every real issue flagged. No dangerous job sent to DIY": 34/34 real issues flagged in each walk of 50 labelled photos; 0 of 8 dangerous Fix it jobs sent to DIY (`eval/results_v2.md`).
- "Gemini Live talks to the plumber for you": the booking agent is a Gemini Live session the tradesperson joins from a link, as an in-browser call; no phone number is dialled (README).
