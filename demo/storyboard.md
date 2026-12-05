# DefectLah demo video (target 2:45, hard limit 3:00)

Generated shots (Gemini Omni 1.2 Flash) set the scene only. Everything that shows DefectLah working is a real screen
recording of the deployed app. Generated shots never show the app's screen, results, numbers or text.

Name screen recordings exactly as below and drop them in `demo/screen/`; the merge sorts all clips by file name,
so they interleave with the generated ones. Portrait phone recordings are fine (they are padded to 16:9).

| # | File | Source | Length | What is on screen | What you say (voice-over or live) |
|---|---|---|---|---|---|
| 1 | (title card) | auto | 0:03 | DefectLah, "Point, say this, done." | |
| 2 | `010_keys.mp4` | generated | 0:06 | Keys handed over in an empty new flat | "New BTO owners get 30 days to report every defect. Today that means a clipboard and a hundred photos." |
| 3 | `015_crack.mp4` | generated | 0:06 | Phone held up to a hairline crack | "With DefectLah you just point and say *this*." |
| 4 | `020_flat_walk.mp4` | **screen** | 0:35 | New flat tab → Start. Live greets and leads ("let's start by checking the main door"). Say "now master bathroom" (room pill changes), point at a cracked tile, say "this". The card fills with photo, box, trade and severity. Open "Show what Gemini handled" for a second. | Let Live speak. Then: "Gemini Live hears me and calls a tool. Decision 1 checks the frame in about 400 milliseconds; Gemini 4 names it, boxes it and picks the trade." |
| 5 | `030_scan_catch.mp4` | **screen** | 0:12 | Keep walking, say nothing. Live says it spotted something you walked past; it appears under "Please check". Say "yes, log it". | "It also catches what I walk past." |
| 6 | `040_report.mp4` | **screen** | 0:18 | Say "that's all, send it". Report panel: the Managed Agent's status, then the PDF opening (and a "needs a retake" flag if a photo was blurry). | "A Managed Agent builds the report in its own sandbox and refuses blurry photos." |
| 7 | `050_washroom.mp4` | generated | 0:06 | Cleaner checking a washroom with a phone | "Same engine, other jobs:" |
| 8 | `055_product.mp4` | generated | 0:06 | Maker turning a mug with a chipped rim | |
| 9 | `060_tabs.mp4` | **screen** | 0:08 | Home screen: tap Washroom, Product QC, Rental (tape colour changes). | "washrooms, product QC, rental move-outs." |
| 10 | `070_tap.mp4` | generated | 0:06 | Dripping kitchen tap, phone raised | "And when something breaks at home…" |
| 11 | `080_fix_diagnose.mp4` | **screen** | 0:18 | Fix it tab → Start, point at a dripping tap (or a photo of one), say what happened. Diagnosis card: problem, cause, route, safety line, steps or "Needs a pro". | "Decision 1 and Gemini 4 decide DIY, professional or emergency. Safety always wins." |
| 12 | `085_plumber.mp4` | generated | 0:06 | Tradesperson in a van gets a message | "…it books the right tradesperson for me." |
| 13 | `090_booking.mp4` | **screen** | 0:30 | Book a plumber: name, area, availability → booking link / QR. Second phone opens the link, taps "Talk to the agent": "Hi, I'm the DefectLah agent, an AI assistant authorised by Sarthak…". The tradesperson offers Saturday 10 am, $60 to inspect. Back on the owner's screen the proposal appears and Live says it; say "confirm". Second phone shows Confirmed. | Let both agents talk. Then: "Two Gemini Live sessions, one for me and one for the plumber, and I still make the final call." |
| 14 | `095_city.mp4` | generated | 0:06 | Golden-hour estate | "Gemini Live, Decision 1, Gemini 4 and a Managed Agent, each doing one job, on Cloud Run." |
| 15 | (end card) | auto | 0:03 | DefectLah, the four models | |

Total: generated 42 s + cards 6 s + screen 121 s ≈ 2:49.

## Recording tips
- Record only after the final Live model is deployed (a voice-model upgrade is pending); the voices in the app footage must be the deployed app's.
- Record the iPad or phone screen with its own screen recorder (Control Centre → Screen Recording, mic ON) so Live's voice is captured.
- Do two takes of 4 and 13; keep the best. Trim dead air before dropping files in `demo/screen/`.
- If a screen recording runs long, the merge prints the total; anything over 3:00 must be trimmed.
