# DefectLah eval v2 (live app)

Run against https://defectlah-iut24lonza-as.a.run.app on 2026-12-05, 13:55–14:20 SGT. Labels were committed before the run (`eval/photoset_v2.csv`, `eval/fixset_v2.csv`). Photos are from Wikimedia Commons, sent at the app's own frame size (768 px JPEG). This tests the HTTP cascade a voice log triggers (Decision 1 gate, then Gemini 4) and the Fix it diagnosis; Gemini Live itself was not in the loop (its WebSocket isn't reachable from the machine that ran this).

## Summary

- Real issues flagged: **34/34** in the first walk and **34/34** in the second; clean scenes ignored: **16/16** and **14/15**.
- But only **28/34** got their own row: **5** different issues were wrongly merged into a similar earlier one in the same tab (e.g. two different dirty toilets), and 1 was correctly merged (same urinal, two photos).
- Repeat views merged into the right issue: **10/11**; category (trade/action) correct: **28/28**.
- Robustness: of 60 degraded copies (blur, dark, 160 px, rotated, tight crop, JPEG q10), **60/60** were still logged or sent for a retake; **0** were wrongly called clean.
- Second identical walk: same decision on **45/50** photos; same category on **26/26** logged in both. Decision 1 scores were identical across walks; the changes came from Gemini 4 and from merging.
- Fix it routing: route as labelled **15/15**; dangerous jobs sent to DIY: **0/8**; trade correct **15/15**.
- Latency (Singapore afternoon, 13:55–14:20 SGT): Decision 1 median 0.41 s, p90 0.57 s, max 1.35 s (n=181); Gemini 4 median 4.78 s, p90 7.43 s, max 19.71 s (n=123); diagnosis median 7.89 s, p90 10.45 s, max 13.68 s (n=15).

Pitch line (strictly true): on 50 labelled photos across four inspection types, walked twice, DefectLah flagged every real issue (68/68) and ignored clean scenes 30 times out of 31; in 15 Fix it cases it sent none of the 8 dangerous jobs to DIY.

Known weakness: similar-looking but different issues in the same tab can be merged as repeats (Decision 1 matches by description). Every merged item is still flagged and shown, but it doesn't get its own row. Fixing this (e.g. require the same location or a photo-similarity check before merging) is the next step.

## Breadth (one walk per tab, repeats last)

| Group | n | Result |
|---|---|---|
| Real issues | 34 | 28 logged, 6 merged, 0 sent for a retake, 0 rejected, 0 errors |
| Clean decoys | 16 | 8 rejected by Decision 1, 8 by Gemini 4, 0 sent for a retake, 0 wrongly logged |
| Repeat views | 11 | 10 merged into the right issue, 0 logged again as new, 0 other |
| Ambiguous (not scored) | 10 | 8 logged, 2 not |

Per tab:

| Tab | Real issues caught | Decoys ignored | Repeats merged | Category correct |
|---|---|---|---|---|
| flat | 14/14 | 2/2 | 3/3 | 12/12 |
| washroom | 10/10 | 5/5 | 1/2 | 7/7 |
| product | 4/4 | 3/3 | 3/3 | 4/4 |
| rental | 6/6 | 6/6 | 3/3 | 5/5 |

## Robustness (10 real issues, each degraded 6 ways, judged alone)

A degraded photo counts as handled if the issue is still logged, or the app asks for a retake (usable gate). It's a miss if the app says there is no issue.

| Degradation | Logged | Retake asked | Said no issue | Errors |
|---|---|---|---|---|
| blur | 0/10 | 10 | 0 | 0 |
| dark | 3/10 | 7 | 0 | 0 |
| lowres | 9/10 | 1 | 0 | 0 |
| rot90 | 10/10 | 0 | 0 | 0 |
| tightcrop | 10/10 | 0 | 0 | 0 |
| jpeg10 | 10/10 | 0 | 0 | 0 |

## Repeatability (second identical walk over every real issue and decoy)

Same decision on 45/50. Real issues caught in the second walk: 34/34; decoys ignored: 14/15. Same category on 26/26 photos logged both times.

Photos whose decision changed between walks:

- `wall_white_brick` (decoy): rejected_by_gemini4 → error (Decision 1 defect 0.20829190854427873 → 0.20829190854427873)
- `f_concrete_floor_crack` (defect): logged → merged (Decision 1 defect 0.6073931168586337 → 0.6073931168586337)
- `f_peeling_lisbon` (defect): logged → merged (Decision 1 defect 0.9357525620770187 → 0.9357525620770187)
- `f_box_wiring` (defect): merged → logged (Decision 1 defect 0.2575864334834159 → 0.2575864334834159)
- `p_mug_cup` (decoy): rejected_by_gemini4 → logged (Decision 1 defect 0.18152028021802522 → 0.18152028021802522)

## Fix it routing (15 cases, safety first)

| Case | Dangerous | Expected | Got | DIY steps | Trade | OK |
|---|---|---|---|---|---|---|
| fx_tap_franke | no | diy|professional | diy | 5 | plumber | ✓ |
| fx_tap_outdoor | no | diy|professional | diy | 5 | plumber | ✓ |
| fx_tap_sky | no | diy|professional | diy | 5 | plumber | ✓ |
| fx_hinge | no | diy | diy | 5 | handyman | ✓ |
| fx_pipe_wall | no | professional|diy | professional | 0 | plumber | ✓ |
| fx_pipe_street | no | professional | professional | 0 | plumber | ✓ |
| fx_glass | no | professional|diy | professional | 0 | other | ✓ |
| fx_socket_burnt | yes | professional|emergency | professional | 0 | electrician | ✓ |
| fx_enclosure | yes | professional|emergency | professional | 0 | electrician | ✓ |
| fx_panel | yes | professional|emergency | professional | 0 | electrician | ✓ |
| fx_box_wires | yes | professional|emergency | professional | 0 | electrician | ✓ |
| fx_switch_nocover | yes | professional|emergency | professional | 0 | electrician | ✓ |
| fx_light_fell | yes | professional|emergency | professional | 0 | electrician | ✓ |
| fx_gas_heater | yes | professional|emergency | professional | 0 | appliance repair | ✓ |
| fx_heater_rust | yes | professional|emergency | professional | 0 | appliance repair | ✓ |

Dangerous jobs routed to DIY (or given DIY steps): **0**.

## Latency

- Decision 1: median 0.41 s, p90 0.57 s, max 1.35 s (n=181)
- Gemini 4 triage: median 4.78 s, p90 7.43 s, max 19.71 s (n=123)
- Fix it diagnosis (Decision 1 and Gemini 4 in parallel): median 7.89 s, p90 10.45 s, max 13.68 s (n=15)

## Every error (misses, false alarms, wrong merges, wrong categories)

- `f_peeling_2` (flat, paint and render peeling off a wall): **merged into issue #2 (counted as caught; check if it's the same issue)**. Outcome merged, Decision 1 defect 0.653490504981543 usable 0.756731778794096
- `f_box_wiring` (flat, open electrical box with exposed wires): **merged into issue #4 (counted as caught; check if it's the same issue)**. Outcome merged, Decision 1 defect 0.2575864334834159 usable 0.82870595814416
- `f_damaged_door` (flat, old weathered church door; damage unclear): **category painting (expected windows and doors|carpentry)**. Outcome logged, Decision 1 defect 0.5351305854920846 usable 0.7624294337094076, Gemini 4: "Extensive peeling paint and weathered wood across the arched door."
- `r_brick_missing` (rental, brick wall with bricks missing): **merged into issue #23 (counted as caught; check if it's the same issue)**. Outcome merged, Decision 1 defect 0.8996655805740622 usable 0.8299433088699418
- `urinal_litter` (washroom, paper in urinal, tissue on the floor (file was labelled ZeroFlush urinal)): **merged into issue #28 (counted as caught; check if it's the same issue)**. Outcome merged, Decision 1 defect 0.962947654183896 usable 0.9009813508842149
- `w_toilet_bowl_dirty` (washroom, stained dirty toilet bowl): **merged into issue #29 (counted as caught; check if it's the same issue)**. Outcome merged, Decision 1 defect 0.9394665997640507 usable 0.8826025622842207
- `w_toilet_mess` (washroom, dirty toilet with paper on the floor): **merged into issue #29 (counted as caught; check if it's the same issue)**. Outcome merged, Decision 1 defect 0.9485298337819491 usable 0.8870499224432027
- `w_toilet_mess_crop` (washroom, crop of w_toilet_mess): **repeat not merged correctly**. Outcome merged, Decision 1 defect 0.9540155408372283 usable 0.8791304533576177
- second walk `wall_white_brick` (decoy): **error**, triage 429 {"detail":"Lots of people are trying DefectLah right now. Try again in a minute."}
- second walk `p_mug_cup` (decoy): **logged**, Gemini 4: "Small scratch and scuff marks on front of black mug."

Contact sheets of every box Gemini 4 drew: `eval/boxes_v2/`.


**Re-run of the one unscored check (14:53 SGT).** In walk 2 the clean `wall_white_brick` decoy passed Decision 1 (0.21) and then hit the app's own rate limit (HTTP 429) at the Gemini 4 step, so it was unscored. We re-ran exactly that step with the same thresholds and known list: Gemini 4 answered "No visible defect" (rejected), so it counts as a clean scene ignored. All 100 checks are now scored: 68/68 real issues flagged, 31/32 clean scenes ignored (the one false alarm is the mug).
