# Architecture segment: voiceover script (60 s)

Spoken by Gemini TTS (`gemini-3.8-flash-tts`, voice Puck) in `demo/screen/100_arch_vo.wav` on the `demo-media` branch; each line starts at its beat in `demo/arch/arch_scene.py`. Numbers only from `eval/bench_results.md` and `eval/results_v2.md`.

**0:00.00–0:05.00** A frame every second. A big model on every frame? Slow and expensive.

**0:05.00–0:19.00** So we built a cascade. Gemini 4 Live talks with you and watches. Gemini Decision 1 checks every frame in about half a second. Is it a defect? Is the photo usable? Is it logged already? Only frames that pass go to Gemini 4.

**0:19.30–0:22.35** You say, this one. Live calls a tool.

**0:22.35–0:25.35** Decision 1 answers in under a second.

**0:25.35–0:28.55** Gemini 4 names it, rates it, and boxes it.

**0:28.55–0:31.00** The agent builds and checks the report.

**0:31.00–0:37.00** Against Gemini 4 on every frame: under half the calls, about half the cost.

**0:37.00–0:43.00** Fifty labelled photos, walked twice. Every real issue flagged. No dangerous job sent to DIY.

**0:43.00–0:50.50** Then the agents take over. A Managed Agent builds and checks the report, and Gemini Live talks to the plumber for you.

**0:50.50–1:00.00** Four Gemini models, each doing one job. DefectLah: point, say this, done.

## Sources

- "under half the calls, about half the cost": 28 vs 60 Gemini 4 calls, $2.49 vs $4.93 per 10-minute walk (`eval/bench_results.md`, one run, 60 labelled frames).
- "Decision 1 answers in under a second": the I/O card's call took 627 ms; median 0.41 s over eval v2.
- "Fifty labelled photos, walked twice. Every real issue flagged. No dangerous job sent to DIY": 68/68 issue checks flagged, 0 of 8 dangerous Fix it jobs routed to DIY (`eval/results_v2.md`).
- "Gemini Live talks to the plumber for you": the booking agent is a Gemini 4 Live session on the tradesperson's phone (the link opens as an in-browser call; no phone number is dialled).
