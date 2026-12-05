# Architecture segment: voiceover script (60 s)

Read at a steady pace (about 150 words a minute). The animation in `demo/arch/arch_scene.py` (rendered to `demo/screen/100_arch.mp4`) follows these beats. `{{BENCH_LINE}}` and `{{ACCURACY_LINE}}` are filled only from `eval/bench_results.md` and `eval/results_v2.md` (or `eval/results.md`); never from memory.

## Template

**0:00–0:08 · The problem**
Here's how DefectLah stays fast and cheap. Your phone sends a camera frame every second. Sending every frame to a big model would be slow and expensive.

**0:08–0:25 · The cascade**
So we built a cascade. Gemini 4 Live talks with you and watches. Gemini Decision 1 checks every single frame in about half a second, for around ten cents per million tokens. Is it a defect? Is the photo usable? Have we logged it already? Only the frames that pass go to Gemini 4, which names the defect, boxes it and picks the trade.

**0:25–0:40 · The numbers**
{{BENCH_LINE}} {{ACCURACY_LINE}}

**0:40–0:52 · The agents**
Then the agents take over. A Managed Agent builds the PDF report in its own sandbox, and sends blurry photos back for a retake before it signs off. For repairs, a second Gemini Live agent talks to the plumber on his phone and books the slot.

**0:52–1:00 · Close**
Gemini 4 Live for the voice. Managed Agents for the report. Gemini 4 for every defect. DefectLah: point, say "this", done.

## Filled lines

- `{{ACCURACY_LINE}}` (from `eval/results.md`, 24 photos labelled before the run): "On 24 labelled photos, it caught 12 of 13 real issues, ignored all 6 clean decoys, merged every repeat, and picked the right trade every time."
- `{{BENCH_LINE}}`: pending `eval/bench_results.md`.
