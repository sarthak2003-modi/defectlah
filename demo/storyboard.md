# DefectLah demo video (target 2:45, hard limit 3:00)

One continuous story, generated with Gemini Omni 1.2 Flash: a fictional young couple collects the keys to their new
HDB BTO flat and walks through it. Every prompt repeats the same cast, wardrobe and flat description so they stay
consistent. On three defect shots the video freezes for 1.5 s and shows the DefectLah look (a tape-blue box and a
tape-strip label). **That box and label come from a real Gemini 4 Hydrogen call on that exact frame**, using the same
prompt as the app's `/api/triage`; if Gemini 4 says there is no defect in the frame, there is no highlight.

The generated story never shows the app's screen or its numbers. Everything that shows the app working is a real
screen recording of the deployed app, slotted between story beats by file name (drop them in `demo/screen/`).
**Record them only after the final Live model (gemini-4-live) is deployed**, so every voice in the app footage is the
deployed app's.

| # | File | Source | Length | On screen | Line |
|---|---|---|---|---|---|
| 1 | title card | auto | 0:03 | DefectLah, "Point, say this, done." | |
| 2 | `010_door` | story | 0:07 | They unlock the door of their new flat | "New BTO owners get 30 days to report every defect." |
| 3 | `020_living` | story | 0:07 | Walking into the empty living room, phone up | "With DefectLah you walk, point and say *this*." |
| 4 | `025_start.mp4` | **screen** | 0:15 | New flat tab → Start. Live greets and tells you where to start. | (Live speaks) |
| 5 | `030_crack` + highlight | story | 0:09 | She points the phone at a cracked wall tile → freeze, box, "#1 Hairline crack…" | |
| 6 | `035_log.mp4` | **screen** | 0:25 | Say "now kitchen", point at a defect, "this": the card fills (photo, box, trade, severity); open "Show what Gemini handled". | "Live calls a tool, Decision 1 checks the frame in ~400 ms, Gemini 4 names and boxes it." |
| 7 | `040_cabinets` | story | 0:06 | He checks the cabinet hinges | |
| 8 | `050_bathroom` + highlight | story | 0:09 | Chipped floor tile → freeze, box, label | |
| 9 | `055_scan.mp4` | **screen** | 0:12 | Walk without speaking; Live points out a defect you passed; it lands in "Please check". | "It catches what I walk past." |
| 10 | `060_window` + highlight | story | 0:09 | Cracked window sealant → freeze, box, label | |
| 11 | `065_report.mp4` | **screen** | 0:15 | "That's all, send it": the Managed Agent builds and checks the PDF. | "A Managed Agent builds the report and refuses blurry photos." |
| 12 | `070_tabs.mp4` | **screen** | 0:08 | Home: Washroom, Product QC, Rental tabs. | "Same engine for washrooms, product QC and rentals." |
| 13 | `080_fix.mp4` | **screen** | 0:30 | Fix it: point at a dripping tap → diagnosis → book → second phone answers the DefectLah agent's call → slot → "confirm". | "And it books the right tradesperson for me." |
| 14 | `090_relax` | story | 0:07 | The couple relaxes on the floor | "Gemini Live, Decision 1, Gemini 4 and a Managed Agent, each doing one job, on Cloud Run." |
| 15 | end card | auto | 0:03 | | |

Story 48 s + highlights 4.5 s + cards 6 s + screen 105 s ≈ 2:44.
