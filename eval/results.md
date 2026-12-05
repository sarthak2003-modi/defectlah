# Live accuracy check (5 Dec 2026, 13:35 SGT)

24 Wikimedia Commons photos, labelled in [`photoset.csv`](photoset.csv) **before** the run (commit 7a26d15), sent through the deployed app's own path for a voice log: Decision 1 (`/api/check`) with the issues already logged in that tab, the app's thresholds (defect < 0.15 → not an issue, usable < 0.2 → retake, match > 0.7 → merge), then Gemini 4 Hydrogen (`/api/triage`) for anything that passes. One frame per photo, resized like the app's camera frames (768 px, JPEG 72). Reproduce with `python3 eval/eval_live.py`; raw output in [`results_live.json`](results_live.json).

**Summary.** 12 of 13 real issues logged, 6 of 6 clean decoys rejected, 3 of 3 repeat views merged into the right issue, and 12 of 12 logged issues got the expected category. Decision 1 alone let 3 of 6 decoys through (they scored 0.15–0.21); Gemini 4 then correctly called all 3 "no defect".

| Measure | Result |
|---|---|
| Real issues logged | **12 / 13** (one wrong merge, below) |
| Clean decoys rejected | **6 / 6** (3 by Decision 1, 3 by Gemini 4) |
| Repeat views merged into the right issue | **3 / 3** |
| Category correct (trade / action / item / type) | **12 / 12** |
| Boxes covering the issue | **12 / 12**; 3 are near full-frame where the damage fills the photo (collapsed ceiling, cracked plaster, stained toilet) |
| Decision 1 latency | median **444 ms**, p90 725 ms (range 355–1,889 ms, n = 24) |
| Gemini 4 latency | median **5.9 s**, p90 9.6 s (range 4.5–16.9 s, n = 17) |

| Photo | Tab | Label | Decision 1 defect | Outcome | Gemini 4 says | Category |
|---|---|---|---|---|---|---|
| tile_broken | New flat | issue | 0.84 | logged #1 | Multiple dark bathroom floor tiles are visibly cracked | tiling ✓ |
| peeling_1 | New flat | issue | 0.91 | logged #2 | Paint is severely peeling and cracking on the wall | painting ✓ |
| plaster_cracked | New flat | issue | 0.40 | logged #3 | Severe widespread cracking across the wall surface | plastering ✓ |
| switch_nocover | New flat | issue | 0.37 | logged #4 | Electrical switch is missing its cover plate | electrical ✓ |
| wall_white_brick | New flat | clean | 0.21 | rejected by Gemini 4 | No defect visible on these tiles | – |
| tile_white | New flat | clean | 0.15 | rejected by Gemini 4 | No visible defect on the tiles or grout lines | – |
| concrete_crack | New flat | unclear* | 0.17 | logged #5 | Numerous small pinholes and faint hairline cracks | plastering |
| tile_broken (crop) | New flat | repeat of #1 | 0.94 | merged into #1 ✓ | – | – |
| phone_cracked | Product QC | issue | 0.94 | logged #6 | Severe cracks spreading across the screen glass | functional ✓ |
| box_damaged | Product QC | issue | 0.18 | logged #7 | Crushed and creased top right corner | packaging ✓ |
| phone_intact | Product QC | clean | 0.16 | rejected by Gemini 4 | No defect visible | – |
| phone_cracked2 | Product QC | unclear* | 0.19 | rejected by Gemini 4 | No defect visible | – |
| phone_cracked (crop) | Product QC | repeat of #6 | 0.95 | merged into #6 ✓ | – | – |
| ceiling_defect | Rental | issue | 0.90 | logged #8 | Collapsed ceiling with staining and cracking | walls and ceiling ✓ |
| peeling_bath | Rental | issue | 0.94 | logged #9 | Peeling and chipped blue paint on the wall | walls and ceiling ✓ |
| room_clean | Rental | clean | 0.11 | rejected by Decision 1 | – | – |
| ceiling_defect (crop) | Rental | repeat of #8 | 0.85 | merged into #8 ✓ | – | – |
| urinal_blocked | Washroom | issue | 0.84 | logged #10 | Urinal clogged with tissue paper | clean ✓ |
| urinal_litter | Washroom | issue | 0.96 | **merged into #10 ✗** | – | – |
| dirty_toilet | Washroom | issue | 0.93 | logged #11 | Bowl and seat heavily splattered with stains | clean ✓ |
| toilet_out_of_order | Washroom | issue | 0.96 | logged #12 | Out-of-order toilet with taped cistern | repair ✓ |
| tp_empty | Washroom | issue | 0.95 | logged #13 | Toilet paper roll is completely empty | restock ✓ |
| urinal_clean | Washroom | clean | 0.14 | rejected by Decision 1 | – | – |
| sink_clean | Washroom | clean | 0.14 | rejected by Decision 1 | – | – |

\* Unclear: the file title says "cracked" but the labeller could not see a crack at full size, so these two are reported but not scored.

**The miss.** `urinal_litter` (paper in the urinal, tissue on the floor) was merged into #10 (`urinal_blocked`) with 0.90 confidence instead of being logged. Both photos are of the same urinal at the same supermarket, taken seven months apart, so the merge is understandable, but it is a different problem and we count it as a miss for logging. On review it was detected (Decision 1 0.96) and attached to the same urinal's item, so the headline is 13/13 detected, 12/13 logged as separate items.

**What this does not show.** These are single still photos, not a live walk-through with speech; 24 photos is a small set chosen by us; categories were judged by one person. Decision 1's defect score for some real issues was low (0.18–0.40), so the 0.15 gate threshold is doing little filtering and Gemini 4 makes the final call. Gemini 4 was slower here (median 5.9 s) than in this morning's live sessions (3.6–4.8 s).

Boxes drawn from Gemini 4's `box_2d`: [`boxes/contact_sheet.jpg`](boxes/contact_sheet.jpg).
