"""Score a DefectLah eval log (exported in replay mode) against a ground-truth CSV written BEFORE the run.

usage: python eval/score.py eval/ground_truth.csv defectlah-eval-log.json [more logs...]
Matching is by video time: an event matches a ground-truth row if its video time falls in [t_start - 2, t_end + 3] seconds.
"""
import csv
import json
import statistics
import sys


def load_truth(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def in_window(vt, row, pad_before=2.0, pad_after=3.0):
    return vt is not None and float(row["t_start_s"]) - pad_before <= vt <= float(row["t_end_s"]) + pad_after


def score(truth, log):
    events = log["events"]
    logged = [e for e in events if e.get("type") == "log" and e.get("outcome") in ("logged", "logged_no_details")]
    dupes = [e for e in events if e.get("type") == "log" and e.get("outcome") == "duplicate"]
    rejected = [e for e in events if e.get("type") == "log" and e.get("outcome") == "not_defect"]
    suggestions = [e for e in events if e.get("type") == "suggestion"]

    real = [r for r in truth if r["kind"] == "defect" and r["mentioned"] == "yes"]
    misses = [r for r in truth if r["kind"] == "defect" and r["mentioned"] == "no"]
    repeats = [r for r in truth if r["kind"].startswith("repeat_of")]
    decoys = [r for r in truth if r["kind"] == "decoy"]

    caught = sum(any(in_window(e.get("vt"), r) for e in logged) for r in real)
    decoy_false_logs = sum(any(in_window(e.get("vt"), r) for e in logged) for r in decoys)
    decoys_refused = sum(any(in_window(e.get("vt"), r) for e in rejected) for r in decoys)
    repeats_merged = sum(any(in_window(e.get("vt"), r) for e in dupes) for r in repeats)
    misses_caught = sum(any(in_window(e.get("vt"), r, 1, 8) for e in suggestions) for r in misses)
    false_suggestions = sum(not any(in_window(e.get("vt"), r, 1, 8) for r in misses) for e in suggestions)
    s = log.get("stats", {})
    return {
        "defects logged": f"{caught}/{len(real)}",
        "planted misses caught": f"{misses_caught}/{len(misses)}",
        "false 'please check' items": false_suggestions,
        "decoys wrongly logged": f"{decoy_false_logs}/{len(decoys)}",
        "decoys refused": f"{decoys_refused}/{len(decoys)}",
        "repeats merged": f"{repeats_merged}/{len(repeats)}",
        "frames checked by Decision 1": s.get("framesChecked"),
        "frames sent to Hydrogen": s.get("framesToHydrogen"),
        "median gate ms": s.get("medianGateMs"),
        "median Hydrogen ms": s.get("medianHydrogenMs"),
        "median row filled ms": s.get("medianRowFilledMs"),
    }


if __name__ == "__main__":
    truth = load_truth(sys.argv[1])
    for p in sys.argv[2:]:
        with open(p) as f:
            res = score(truth, json.load(f))
        print(f"\n== {p}")
        for k, v in res.items():
            print(f"{k:32s} {v}")
