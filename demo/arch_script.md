# Architecture segment: voiceover script (60 s)

About 150 words, read at a steady pace. The animation in `demo/arch/arch_scene.py` (rendered to `demo/screen/100_arch.mp4`) follows these beats. Numbers come only from `eval/bench_results.md` (labelled 60-frame walk-through, one run) and `eval/results.md` (24 photos labelled before the run).

**0:00–0:08 · The problem**
Here's how DefectLah stays fast and cheap. Your phone sends a frame every second. A big model on every frame is slow and expensive.

**0:08–0:25 · The cascade**
So we built a cascade. Gemini 4 Live talks with you. Gemini Decision 1 checks every frame in about half a second: is it a defect, is the photo usable, is it already logged? Only frames that pass go to Gemini 4, which names, boxes and routes it.

**0:25–0:40 · The numbers**
Against Gemini 4 on every frame, we made 53 percent fewer Gemini 4 calls at half the cost, and caught 5 of its 6 defects. On 24 labelled photos: all 13 real issues detected, all 6 decoys ignored.

**0:40–0:52 · The agents**
A Managed Agent builds and checks the PDF report in its own sandbox. For repairs, a Gemini Live agent talks to the plumber and books the slot.

**0:52–1:00 · Close**
Gemini 4 Live for voice, Managed Agents for reports, Gemini 4 for every defect. DefectLah: point, say "this", done.

## Sources for each number

- "about half a second": Decision 1 median 418 ms (benchmark) and 444 ms (photo eval).
- "53 percent fewer Gemini 4 calls at half the cost": 28 vs 60 calls; $2.49 vs $4.93 per 10-minute walk at 1 fps (`eval/bench_results.md`).
- "caught 5 of its 6 defects": plain Gemini 4 caught 6 of 6, the cascade 5 of 6 (same file). A new card took 6.8 s vs 5.6 s; the video shows this trade-off on screen.
- "all 13 real issues detected, all 6 decoys ignored": `eval/results.md`. Decision 1 flagged all 13 (the 13th, `urinal_litter`, scored 0.96 and was merged into the earlier log of the same urinal rather than logged as a separate item, so 12 were logged as their own items).
