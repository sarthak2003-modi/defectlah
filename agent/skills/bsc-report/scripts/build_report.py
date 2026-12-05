"""Build report.pdf, report.csv and manifest.json from defects.json, photos and quality.json."""
import csv
import datetime
import io
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

MIN_SHARPNESS = 60.0
MIN_BRIGHTNESS = 40.0
FIELDS = ["id", "room", "element", "defect_type", "description", "trade", "severity", "sightings"]


def boxed_photo(path: Path, box) -> io.BytesIO:
    img = Image.open(path).convert("RGB")
    if isinstance(box, list) and len(box) == 4:
        y0, x0, y1, x1 = [float(v) for v in box]
        w, h = img.size
        ImageDraw.Draw(img).rectangle([x0 / 1000 * w, y0 / 1000 * h, x1 / 1000 * w, y1 / 1000 * h], outline=(229, 57, 53), width=5)
    img.thumbnail((900, 900))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    buf.seek(0)
    return buf


def main(in_dir: str, out_dir: str) -> None:
    in_p, out_p = Path(in_dir), Path(out_dir)
    data = json.loads((in_p / "defects.json").read_text())
    defects = data["defects"]
    meta = {"title": "Defect list", "note": "Prepared by the owner with DefectLah. Not an official HDB document.",
            "issues": "defects", "area": "room", "category": "trade", **(data.get("meta") or {})}
    quality = json.loads((out_p / "quality.json").read_text())
    keep, retake = [], []
    for d in defects:
        q = quality.get(str(d["id"]), {})
        if q.get("missing"):
            retake.append({"id": d["id"], "reason": "no photo"})
        elif q.get("sharpness", 0) < MIN_SHARPNESS:
            retake.append({"id": d["id"], "reason": f"blurry photo (sharpness {q.get('sharpness')} < {MIN_SHARPNESS})"})
        elif q.get("brightness", 0) < MIN_BRIGHTNESS:
            retake.append({"id": d["id"], "reason": f"too dark (brightness {q.get('brightness')} < {MIN_BRIGHTNESS})"})
        else:
            keep.append(d)

    # Near-identical photos of different defects are flagged, not silently merged.
    dupes = []
    ids = [d for d in keep if "hash" in quality.get(str(d["id"]), {})]
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            ha, hb = quality[str(a["id"])]["hash"], quality[str(b["id"])]["hash"]
            if sum(x != y for x, y in zip(ha, hb)) <= 4:
                dupes.append([a["id"], b["id"]])

    keep.sort(key=lambda d: ((d.get("room") or "Unspecified").lower(), d.get("trade") or "", d["id"]))
    with open(out_p / "report.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for d in keep:
            w.writerow([d.get(k, "") if d.get(k) is not None else "" for k in FIELDS])

    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(out_p / "report.pdf"), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm)
    story = [
        Paragraph(meta["title"], styles["Title"]),
        Paragraph(f"{len(keep)} {meta['issues']} in this report; {len(retake)} need a retake. Generated {datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))):%d %b %Y %H:%M} SGT. "
                  + meta["note"], styles["Normal"]),
        Spacer(1, 6 * mm),
    ]
    room = None
    rows = []

    def flush():
        if rows:
            t = Table([["#", "Photo", "Details"]] + rows, colWidths=[10 * mm, 72 * mm, 98 * mm])
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee"))]))
            story.extend([t, Spacer(1, 5 * mm)])
            rows.clear()

    for d in keep:
        r = d.get("room") or "Unspecified"
        if r != room:
            flush()
            room = r
            story.append(Paragraph(room.title(), styles["Heading2"]))
        photo = RLImage(boxed_photo(in_p / "photos" / f"{d['id']}.jpg", d.get("box_2d")), width=68 * mm, height=51 * mm, kind="proportional")
        details = Paragraph(
            f"<b>{d.get('description') or ''}</b><br/>Element: {d.get('element') or '-'}<br/>Type: {d.get('defect_type') or '-'}<br/>"
            f"{meta['category'].capitalize()}: {d.get('trade') or '-'}<br/>Severity: {d.get('severity') or '-'}<br/>Seen {d.get('sightings') or 1} time(s)",
            styles["Normal"])
        rows.append([str(d["id"]), photo, details])
    flush()
    if retake:
        story.append(Paragraph("Needs a retake", styles["Heading2"]))
        for r in retake:
            story.append(Paragraph(f"#{r['id']}: {r['reason']}", styles["Normal"]))
    doc.build(story)

    manifest = {"report_count": len(keep), "report_ids": [d["id"] for d in keep], "needs_retake": retake,
                "possible_duplicate_photos": dupes, "thresholds": {"sharpness": MIN_SHARPNESS, "brightness": MIN_BRIGHTNESS}}
    (out_p / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
