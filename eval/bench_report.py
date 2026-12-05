"""Turn eval/bench_results.json into eval/bench_results.md (plain Gemini 4 vs the cascade)."""
import json
import statistics
from pathlib import Path

HERE = Path(__file__).parent
# Published prices, USD per 1M tokens (checked 5 Dec 2026):
#   Gemini 4 Hydrogen (Vertex AI pricing page, Standard global): input $1.50, output incl. reasoning $7.50
#   Gemini Decision 1 (launch coverage): input $0.10, output $0
P_G4_IN, P_G4_OUT, P_D1_IN = 1.50, 7.50, 0.10
WALK_FRAMES = 600  # a 10-minute walk at 1 frame per second
SCAN_DEFECT = 0.85


def pctl(xs, p):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]


def med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def g4_tokens(u):
    if not u:
        return 0, 0
    return (u.get("in") or 0), (u.get("out") or 0) + (u.get("thinking") or 0)


def d1_tokens(u):
    if not u:
        return 0
    return u.get("total_input_tokens") or u.get("total_tokens") or 0


def score(frames, items):
    """Ground truth scoring of one arm."""
    total_defects = sorted({f["defect_id"] for f in frames if f["defect_id"]})
    seen, dup, false = set(), 0, 0
    for it in items:
        if it["label"] != "defect":
            false += 1
        elif it["defect_id"] in seen:
            dup += 1
        else:
            seen.add(it["defect_id"])
    bad_merge = 0
    by_id = {it["id"]: it for it in items}
    for f in frames:
        if f.get("outcome", "").endswith("merge"):
            tgt = by_id.get(f.get("merged_into"))
            if f["label"] == "defect" and (not tgt or tgt["defect_id"] != f["defect_id"]):
                bad_merge += 1
    return {"defects_total": len(total_defects), "defects_caught": len(seen), "missed": [d for d in total_defects if d not in seen],
            "duplicate_logs": dup, "false_logs": false, "wrong_merges": bad_merge}


def costs(frames):
    d1_in = sum(d1_tokens((f.get("check") or {}).get("usage")) for f in frames)
    g4 = [g4_tokens((f.get("triage") or {}).get("usage")) for f in frames if f.get("triage")]
    g4_in = sum(a for a, _ in g4)
    g4_out = sum(b for _, b in g4)
    usd = d1_in * P_D1_IN / 1e6 + g4_in * P_G4_IN / 1e6 + g4_out * P_G4_OUT / 1e6
    return {"d1_calls": sum(1 for f in frames if f.get("check")), "g4_calls": len(g4), "d1_in_tokens": d1_in,
            "g4_in_tokens": g4_in, "g4_out_tokens": g4_out, "usd": usd, "usd_per_frame": usd / len(frames),
            "usd_per_10min": usd / len(frames) * WALK_FRAMES}


def latency(frames):
    wall = [f.get("frame_wall_ms") for f in frames]
    d1 = [(f.get("check") or {}).get("ms") for f in frames]
    g4 = [(f.get("triage") or {}).get("ms") for f in frames]
    card = [f.get("frame_wall_ms") for f in frames if f.get("outcome") == "logged"]
    m = med(wall)
    return {"frame_ms_median": m, "frame_ms_p90": pctl(wall, 0.9), "d1_ms_median": med(d1), "d1_ms_p90": pctl(d1, 0.9),
            "g4_ms_median": med(g4), "g4_ms_p90": pctl(g4, 0.9), "time_to_card_ms_median": med(card),
            "serial_fps": (1000 / m) if m else None}


def scan_replay(cascade):
    """Offline replay of the background-scan operating point (defect > 0.85) from the cascade arm's records.
    Frames at or below 0.85 are skipped without a Gemini 4 call; frames above it keep the outcome recorded in
    the cascade arm. Approximate: the running known list would differ slightly in a real run."""
    frames, kept_items = [], set()
    for f in cascade["frames"]:
        g = f.get("check") or {}
        if g.get("defect") is not None and g["defect"] <= SCAN_DEFECT:
            frames.append({**f, "triage": None, "outcome": "gate_reject", "frame_wall_ms": g.get("_wall_ms")})
        else:
            frames.append(f)
            if f.get("outcome") == "logged":
                kept_items.add(f.get("item"))
    items = [it for it in cascade["items"] if it["id"] in kept_items]
    return frames, items


def main():
    R = json.loads((HERE / "bench_results.json").read_text())
    arms = {}
    for name in ("plain", "cascade"):
        if name in R:
            arms[name] = (R[name]["frames"], R[name]["items"])
    if "cascade" in R:
        arms["cascade_scan"] = scan_replay(R["cascade"])
    rows = {k: {**score(*v), **costs(v[0]), **latency(v[0])} for k, v in arms.items()}
    (HERE / "bench_summary.json").write_text(json.dumps(rows, indent=1))

    def fmt(v, kind=""):
        if v is None:
            return "–"
        if kind == "usd":
            return f"${v:.4f}" if v < 0.1 else f"${v:.2f}"
        if kind == "ms":
            return f"{v / 1000:.1f} s" if v >= 1000 else f"{v:.0f} ms"
        if isinstance(v, float):
            return f"{v:.2f}"
        return str(v)

    names = {"plain": "Plain: Gemini 4 on every frame", "cascade": "Cascade (voice-log gate ≥ 0.15)", "cascade_scan": "Cascade (scan gate > 0.85, replayed)"}
    cols = [k for k in ("plain", "cascade", "cascade_scan") if k in rows]
    lines = ["| | " + " | ".join(names[c] for c in cols) + " |", "|---|" + "---|" * len(cols)]
    spec = [
        ("Unique defects caught", lambda r: f"{r['defects_caught']} of {r['defects_total']}" + (f" (missed {', '.join(r['missed'])})" if r["missed"] else "")),
        ("Duplicate logs of the same defect", lambda r: r["duplicate_logs"]),
        ("False logs on clean frames", lambda r: r["false_logs"]),
        ("Repeat views merged into the wrong item", lambda r: r["wrong_merges"]),
        ("Gemini 4 calls (of 60 frames)", lambda r: r["g4_calls"]),
        ("Decision 1 calls", lambda r: r["d1_calls"]),
        ("Gemini 4 tokens in / out+thinking", lambda r: f"{r['g4_in_tokens']:,} / {r['g4_out_tokens']:,}"),
        ("Decision 1 input tokens", lambda r: f"{r['d1_in_tokens']:,}"),
        ("Cost for this 60-frame walk", lambda r: fmt(r["usd"], "usd")),
        ("Cost per 10-minute walk at 1 fps", lambda r: fmt(r["usd_per_10min"], "usd")),
        ("Time per frame, median / p90", lambda r: f"{fmt(r['frame_ms_median'], 'ms')} / {fmt(r['frame_ms_p90'], 'ms')}"),
        ("Decision 1 server time, median", lambda r: fmt(r["d1_ms_median"], "ms")),
        ("Gemini 4 server time, median / p90", lambda r: f"{fmt(r['g4_ms_median'], 'ms')} / {fmt(r['g4_ms_p90'], 'ms')}"),
        ("Time to a new card, median", lambda r: fmt(r["time_to_card_ms_median"], "ms")),
        ("Frames per second, one request at a time", lambda r: fmt(r["serial_fps"])),
    ]
    for label, f in spec:
        lines.append(f"| {label} | " + " | ".join(str(f(rows[c])) for c in cols) + " |")
    table = "\n".join(lines)
    (HERE / "bench_table.md").write_text(table + "\n")
    print(table)


if __name__ == "__main__":
    main()
