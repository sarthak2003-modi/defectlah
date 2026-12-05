---
name: bsc-report
description: Build an inspection report (PDF + CSV) from logged defects or issues and their photos, gate it on photo quality, and validate it before finishing.
---

# Steps

1. `python quality.py /work/in /work/out/quality.json` scores every photo: sharpness (variance of the Laplacian), brightness, and an average hash to spot near-identical photos.
2. `python build_report.py /work/in /work/out` writes the report:
   - Photos below the sharpness or brightness threshold go to `needs_retake` in `manifest.json`, not into the report.
   - The rest are grouped by room, then trade, with the photo (the item boxed in red), element, description, trade and severity.
   - The title, note and labels come from `meta` in `defects.json` (new flat, washroom, product QC or rental). The JSON keys stay `room` and `trade` for every kind; `meta.area` and `meta.category` are only the labels.
3. `python validate.py /work/in /work/out` is the gate. It checks that:
   - every input defect is in the report or in `needs_retake`, never both, never missing;
   - every report row has a room, an allowed trade, a description and a photo;
   - report fields match the input exactly (nothing invented or edited);
   - the CSV row count matches `manifest.json`, and the PDF exists.
   Exit code 0 means done. Anything else: read the errors, fix the cause, rerun (max 2 retries).

Allowed values for `trade`: `meta.categories` in `defects.json`. Without `meta` (older jobs): tiling, painting, carpentry, plumbing, electrical, windows and doors, plastering, flooring, other.
