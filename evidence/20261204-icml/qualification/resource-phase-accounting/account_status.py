"""Account recorded controller intervals, without inferring GPU utilization."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path


def timestamp(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("A resource timestamp needs an explicit timezone")
    return result.astimezone(timezone.utc)


def micros(interval):
    return interval.days*86_400_000_000 + interval.seconds*1_000_000 + interval.microseconds


def category(label):
    if label.startswith("p0-"):
        return "P0"
    if label.startswith("p1-"):
        return "P1"
    if label.startswith("p2-"):
        return "P2"
    if label.startswith("p3-"):
        return "P3_exploratory"
    return "other_explicitly_recorded_attempts"


def quantities(duration_us, reserved):
    return {"wall_seconds": duration_us/1_000_000,
            "reserved_allocated_GPU_hours": duration_us*reserved/3_600_000_000}


def account(path, reserved):
    raw = path.read_bytes()
    source = json.loads(raw)
    start, finish = timestamp(source["started_utc"]), timestamp(source["finished_utc"])
    if finish < start:
        raise ValueError("Controller window is reversed")
    if source.get("allocated_gpus") is not None and source["allocated_gpus"] != reserved:
        raise ValueError("Requested reserved GPU count differs from controller metadata")
    intervals, invalid, issues = [], [], []
    records = source.get("attempts")
    if not isinstance(records, list):
        raise ValueError("Missing actual controller attempt records")
    for index, row in enumerate(records):
        label = row.get("label", f"unknown-index-{index}")
        try:
            begin, end = timestamp(row["started_utc"]), timestamp(row["finished_utc"])
            if end < begin:
                raise ValueError("Reversed attempt interval")
            inside = start <= begin <= end <= finish
            if not inside:
                issues.append("recorded_attempt_outside_controller_window:" + label)
            intervals.append({"label": label, "category": category(label), "begin": begin, "end": end,
                              "inside_controller_window": inside})
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            invalid.append({"label": label, "reason": type(error).__name__})
    intervals.sort(key=lambda row: (row["begin"], row["end"]))
    cursor = start
    gaps, rows, totals = [], [], defaultdict(int)
    for row in intervals:
        begin, end = row["begin"], row["end"]
        if begin < cursor:
            issues.append("recorded_attempt_intervals_overlap:" + row["label"])
        elif begin > cursor:
            gaps.append({"start_utc": cursor.isoformat(), "finish_utc": begin.isoformat(),
                         **quantities(micros(begin-cursor), reserved), "attribution": "unknown_unassigned"})
        duration = micros(end-begin)
        totals[row["category"]] += duration
        rows.append({"label": row["label"], "category": row["category"],
                     "started_utc": begin.isoformat(), "finished_utc": end.isoformat(),
                     "inside_controller_window": row["inside_controller_window"], **quantities(duration, reserved)})
        cursor = max(cursor, end)
    if cursor < finish:
        gaps.append({"start_utc": cursor.isoformat(), "finish_utc": finish.isoformat(),
                     **quantities(micros(finish-cursor), reserved), "attribution": "unknown_unassigned"})
    known = sum(totals.values())
    gap_us = sum(micros(timestamp(row["finish_utc"])-timestamp(row["start_utc"])) for row in gaps)
    window = micros(finish-start)
    partition_valid = not issues and known+gap_us == window
    return {
        "audit_kind": "recorded_phase_reserved_resource_accounting", "schema_version": 1,
        "source_status_sha256": hashlib.sha256(raw).hexdigest(), "reserved_GPU_count": reserved,
        "controller_window": {"started_utc": start.isoformat(), "finished_utc": finish.isoformat(),
                              **quantities(window, reserved)},
        "recorded_phases": rows, "unmeasurable_attempts": invalid,
        "category_totals": {name: quantities(value, reserved) for name, value in totals.items()},
        "known_recorded_interval_total": quantities(known, reserved) if partition_valid else None,
        "unassigned_within_controller_window": {**quantities(gap_us, reserved), "intervals": gaps} if partition_valid else None,
        "checks": {"recorded_phases_nonoverlapping_and_inside_controller_window": not issues,
                   "exact_microsecond_partition": partition_valid,
                   "all_attempts_have_measurable_timestamps": not invalid},
        "issues": issues,
        "allocation_reconciliation": {"status": "pending_final_top_level_Slurm_accounting",
            "allocation_boundary_containment_verified": None,
            "allocation_total_reserved_GPU_hours": None,
            "unassigned_before_and_after_controller_window": None},
        "limits": [
            "All phase GPU-hours use four reserved GPUs when invoked with --reserved-gpus 4, including CPU-only freeze/score intervals.",
            "Phase timestamps cover outer controller attempts, including startup, client preparation, measurement and child completion; they are not kernel busy times.",
            "Controller gaps are unassigned. They may contain publication waits, bookkeeping or teardown; no subdivision is inferred.",
            "The status window is not the complete Slurm allocation. Bootstrap/publication before it and final teardown outside it await scheduler accounting.",
            "This does not estimate active-role utilization, per-estimator fitting cost, or an estimator-specific cost advantage.",
            "Whole campaign or P0 study cost must not be presented as the cost of one calibration algorithm."]}


def markdown(report):
    text = "# Recorded resource phases\n\nReserved allocation count: " + str(report["reserved_GPU_count"]) + " GPUs. Final Slurm allocation reconciliation is pending.\n\n"
    text += "| Recorded phase | Wall seconds | Reserved allocated GPU-hours |\n| --- | ---: | ---: |\n"
    for row in report["recorded_phases"]:
        text += f"| {row['label']} | {row['wall_seconds']:.6f} | {row['reserved_allocated_GPU_hours']:.9f} |\n"
    if report["unassigned_within_controller_window"]:
        row = report["unassigned_within_controller_window"]
        text += f"| Unassigned inside controller window | {row['wall_seconds']:.6f} | {row['reserved_allocated_GPU_hours']:.9f} |\n"
    return text + "\nThese are reservation-time charges, not measured GPU utilization or estimator-specific costs. No unassigned interval is classified by assumption.\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", type=Path, required=True)
    parser.add_argument("--reserved-gpus", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    if args.reserved_gpus <= 0:
        raise ValueError("Reserved GPU count must be positive")
    if args.output.exists() or (args.markdown and args.markdown.exists()):
        raise ValueError("Refuse to overwrite previous resource reports")
    report = account(args.status, args.reserved_gpus)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(markdown(report), encoding="utf-8")
    print(json.dumps({"recorded_phases": len(report["recorded_phases"]), "checks": report["checks"],
                      "allocation_reconciliation": "pending"}))


if __name__ == "__main__":
    main()
