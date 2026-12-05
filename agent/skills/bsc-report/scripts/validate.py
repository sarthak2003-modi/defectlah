"""The gate: exit 0 only if the report is complete, faithful to the input and well formed."""
import csv
import json
import sys
from pathlib import Path

TRADES = {"tiling", "painting", "carpentry", "plumbing", "electrical", "windows and doors", "plastering", "flooring", "other"}


def main(in_dir: str, out_dir: str) -> int:
    in_p, out_p = Path(in_dir), Path(out_dir)
    errors = []
    data = json.loads((in_p / "defects.json").read_text())
    meta = data.get("meta") or {}
    allowed = set(meta.get("categories") or TRADES)
    word = meta.get("issues", "defects")
    defects = {d["id"]: d for d in data["defects"]}
    for name in ["report.pdf", "report.csv", "manifest.json"]:
        if not (out_p / name).exists():
            errors.append(f"missing output {name}")
    if errors:
        print("\n".join(errors))
        return 1
    manifest = json.loads((out_p / "manifest.json").read_text())
    with open(out_p / "report.csv") as f:
        rows = list(csv.DictReader(f))
    report_ids = [int(r["id"]) for r in rows]
    retake_ids = [int(r["id"]) for r in manifest.get("needs_retake", [])]
    for did in defects:
        if did in report_ids and did in retake_ids:
            errors.append(f"#{did} is both in the report and in needs_retake")
        if did not in report_ids and did not in retake_ids:
            errors.append(f"#{did} is missing from both the report and needs_retake")
    for did in report_ids:
        if did not in defects:
            errors.append(f"#{did} in the report does not exist in the input (invented)")
    for r in rows:
        did = int(r["id"])
        src = defects.get(did, {})
        if not r.get("room"):
            errors.append(f"#{did} has no room")
        if r.get("trade") not in allowed:
            errors.append(f"#{did} has {meta.get('category', 'trade')} '{r.get('trade')}' which is not allowed")
        if not r.get("description"):
            errors.append(f"#{did} has no description")
        if not (in_p / "photos" / f"{did}.jpg").exists():
            errors.append(f"#{did} has no photo")
        for k in ["room", "description", "trade"]:
            if (src.get(k) or "") != (r.get(k) or ""):
                errors.append(f"#{did} field {k} differs from the input")
    if manifest.get("report_count") != len(rows):
        errors.append(f"manifest report_count {manifest.get('report_count')} != CSV rows {len(rows)}")
    if (out_p / "report.pdf").stat().st_size < 1000:
        errors.append("report.pdf is suspiciously small")
    if errors:
        print("BLOCKED:\n" + "\n".join(errors))
        return 1
    print(f"PASS: {len(rows)} {word} in report, {len(retake_ids)} need a retake")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
