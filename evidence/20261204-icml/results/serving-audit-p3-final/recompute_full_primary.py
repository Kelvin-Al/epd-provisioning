"""Descriptive fixed-window counts supplement; no new scientific gate.

The primary counts must reproduce the unchanged frozen SSE audit. Full-wave
counts retain the post-planned full interval, including adverse edge cohorts.
"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from statistics import fmean, median


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def known(row):
    return all(type(row.get(key)) is int and row[key] >= 0 for key in ("input_tokens", "output_tokens"))


def valid(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def recompute(run_dir, manifest, audit_path):
    plan, config, audit = read(manifest), read(run_dir / "run-config.json"), read(audit_path)
    requests = [json.loads(line) for line in (manifest.parent / plan["requests_file"]).read_text().splitlines()]
    terminals = [row for line in (run_dir / "events.jsonl").read_text().splitlines()
                 if (row := json.loads(line)).get("event") in ("result", "not_dispatched")]
    rows = {row["request_id"]: row for row in terminals}
    assert len(rows) == len(terminals) == len(requests) == plan["request_count"]
    start, limits = config["start_mono_ns"], plan["reference_slo"]
    successes = [row for row in terminals if row["status"] == "success"]
    windows = {}
    intervals = [("full", 0, plan["duration_s"]), ("primary", plan["primary_start_s"], plan["primary_end_s"])]
    for name, begin, end in intervals:
        cohort = [row for row in requests if begin <= row["planned_offset_s"] < end]
        statuses = Counter(rows.get(row["request_id"], {}).get("status", "missing_terminal") for row in cohort)
        actual = planned = 0
        for request in cohort:
            row = rows.get(request["request_id"], {})
            usable = row.get("status") == "success" and known(row) and all(valid(row.get(k)) for k in ("ttft_ms", "tpot_ms"))
            actual += not (usable and row["ttft_ms"] <= limits["ttft_ms"] and row["tpot_ms"] <= limits["tpot_ms"])
            planned_ttft = (row["first_token_mono_ns"] - (start + round(request["planned_offset_s"] * 1e9))) / 1e6 if type(row.get("first_token_mono_ns")) is int else None
            planned += not (usable and valid(planned_ttft) and planned_ttft <= limits["ttft_ms"] and row["tpot_ms"] <= limits["tpot_ms"])
        completed = sum(start + begin * 10**9 <= row["done_mono_ns"] < start + end * 10**9 for row in successes)
        span = end - begin
        windows[name] = {"planned_interval_offsets_s": [begin, end], "fixed_duration_s": span,
            "all_planned_arrivals": len(cohort),
            "cohort_status_counts": {key: statuses.get(key, 0) for key in ("success", "failed", "timeout", "unfinished", "not_dispatched", "missing_terminal")},
            "cohort_unknown_usage": sum(not known(rows.get(row["request_id"], {})) for row in cohort),
            "joint_violations_actual_dispatch": actual, "joint_violations_planned_arrival": planned,
            "actual_joint_violation_fraction": actual / len(cohort),
            "successful_completions_by_done_timestamp": completed, "completion_time_throughput_rps": completed / span,
            "arrival_cohort_success_including_drain_per_window_second": statuses["success"] / span}
    assert windows["primary"]["successful_completions_by_done_timestamp"] == audit["independently_recomputed"]["completion_window_count"]
    assert windows["primary"]["joint_violations_actual_dispatch"] == audit["reference_slo_observation"]["actual_dispatch_joint_violations"]
    assert windows["primary"]["joint_violations_planned_arrival"] == audit["reference_slo_observation"]["planned_arrival_joint_violations"]
    inputs = [row["input_tokens"] for row in successes if known(row)]
    return {"schema_version": 1,
        "scope": "Descriptive full/primary fixed-window counts only; no new gate, paired comparison or sign test. Full interval follows the post-planned P3 plan.",
        "post_planned": True, "seed": plan["seed"], "fixed_intervals": windows,
        "all_wave_terminal_status_counts": {key: Counter(row["status"] for row in terminals).get(key, 0) for key in ("success", "failed", "timeout", "unfinished", "not_dispatched")},
        "all_wave_finish_reason_counts": dict(Counter(row.get("finish_reason") for row in terminals)),
        "all_wave_known_usage": sum(known(row) for row in terminals),
        "actual_input_tokens": {"minimum": min(inputs), "maximum": max(inputs), "mean": fmean(inputs), "median": median(inputs)},
        "actual_output_token_counts": dict(Counter(row["output_tokens"] for row in successes if known(row))),
        "primary_counts_match_frozen_audit": True,
        "full_window_note": "All [0,1200) planned arrivals are retained for SLO/outcome counts including drain. Completion-time throughput counts only done timestamps in [0,1200), with fixed denominator1200; it does not replace the predeclared primary1080 measure."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run-dir", "manifest", "audit", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = recompute(args.run_dir, args.manifest, args.audit)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
