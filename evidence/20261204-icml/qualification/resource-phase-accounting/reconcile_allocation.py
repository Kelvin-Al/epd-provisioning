"""Reconcile recorded phases with one completed top-level Slurm allocation."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from account_status import account, micros, quantities, timestamp


def slurm_timestamp(value, declared_timezone):
    if declared_timezone != "UTC":
        raise ValueError("Slurm ledger must explicitly declare UTC")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def reconcile(status_path, ledger_path, job_id, reserved):
    report = account(status_path, reserved)
    ledger_raw = ledger_path.read_bytes()
    ledger = json.loads(ledger_raw)
    if ledger.get("top_level_allocations_only") is not True:
        raise ValueError("Ledger must contain top-level allocations only")
    if not re.fullmatch(r"[0-9]+", job_id):
        raise ValueError("A top-level numeric Slurm job ID is required")
    matches = [row for row in ledger["jobs"] if row.get("JobIDRaw") == job_id]
    if len(matches) != 1:
        raise ValueError("Expected exactly one matching allocation")
    row = matches[0]
    if row["State"] != "COMPLETED":
        raise ValueError("This reconciliation requires a completed allocation")
    alloc_start = slurm_timestamp(row["Start"], ledger["timezone"])
    alloc_end = slurm_timestamp(row["End"], ledger["timezone"])
    allocation_us = micros(alloc_end-alloc_start)
    if allocation_us < 0 or allocation_us != int(row["ElapsedRaw"])*1_000_000:
        raise ValueError("Slurm Start/End and ElapsedRaw disagree")
    gpu_fields = re.findall(r"(?:^|,)gres/gpu=([0-9]+)(?:,|$)", row["AllocTRES"])
    if len(gpu_fields) != 1 or int(gpu_fields[0]) != reserved:
        raise ValueError("Reserved GPU count differs from Slurm AllocTRES")
    if row.get("allocated_gpu_count") != reserved:
        raise ValueError("Derived GPU metadata differs from AllocTRES")
    if row.get("elapsed_seconds") != int(row["ElapsedRaw"]):
        raise ValueError("Derived elapsed metadata differs from ElapsedRaw")

    controller = report["controller_window"]
    controller_start = timestamp(controller["started_utc"])
    controller_end = timestamp(controller["finished_utc"])
    contains_controller = alloc_start <= controller_start <= controller_end <= alloc_end
    contains_phases = all(alloc_start <= timestamp(phase["started_utc"]) <=
                          timestamp(phase["finished_utc"]) <= alloc_end
                          for phase in report["recorded_phases"])
    valid = (contains_controller and contains_phases and
             all(report["checks"].values()))
    before_after = None
    unassigned_total = None
    exact_partition = False
    if valid:
        outside = [(alloc_start, controller_start, "before_controller"),
                   (controller_end, alloc_end, "after_controller")]
        before_after = [
            {"location": location, "start_utc": begin.isoformat(),
             "finish_utc": end.isoformat(), "attribution": "unknown_unassigned",
             **quantities(micros(end-begin), reserved)}
            for begin, end, location in outside]
        recorded_us = sum(micros(timestamp(phase["finished_utc"])-timestamp(phase["started_utc"]))
                          for phase in report["recorded_phases"])
        inside_gap_us = sum(micros(timestamp(gap["finish_utc"])-timestamp(gap["start_utc"]))
                            for gap in report["unassigned_within_controller_window"]["intervals"])
        outside_us = sum(micros(end-begin) for begin, end, _ in outside)
        exact_partition = recorded_us+inside_gap_us+outside_us == allocation_us
        unassigned_total = quantities(inside_gap_us+outside_us, reserved)
    report["schema_version"] = 2
    report["allocation_reconciliation"] = {
        "status": "completed_main_allocation_reconciled" if valid and exact_partition else "INCONCLUSIVE",
        "ledger_capture_scope": "Interim ledger; only the selected completed allocation is reconciled. No final followup or campaign total is reported.",
        "source_ledger_sha256": hashlib.sha256(ledger_raw).hexdigest(),
        "source_ledger_recorded_utc": ledger["recorded_utc"],
        "slurm_job": row,
        "allocation_window": {"started_utc": alloc_start.isoformat(),
                              "finished_utc": alloc_end.isoformat(),
                              **quantities(allocation_us, reserved)},
        "allocation_boundary_containment_verified": contains_controller and contains_phases,
        "allocation_total_reserved_GPU_hours": quantities(allocation_us, reserved)["reserved_allocated_GPU_hours"],
        "unassigned_before_and_after_controller_window": before_after,
        "unassigned_allocation_total": unassigned_total,
        "exact_microsecond_allocation_partition": exact_partition,
        "campaign_total_final": False}
    report["limits"][3] = "The selected completed Slurm allocation is reconciled. All time before/after the controller remains unassigned; other allocations and campaign totals are outside this report."
    return report


def markdown(report):
    allocation = report["allocation_reconciliation"]
    text = ("# Main allocation resource phases\n\n"
            "This report reconciles one completed main allocation. The ledger snapshot is interim; followup and campaign totals remain pending.\n\n"
            "| Recorded category | Wall seconds | Reserved allocated GPU-hours |\n"
            "| --- | ---: | ---: |\n")
    for category, value in report["category_totals"].items():
        text += f"| {category} | {value['wall_seconds']:.6f} | {value['reserved_allocated_GPU_hours']:.9f} |\n"
    unknown = allocation["unassigned_allocation_total"]
    if unknown:
        text += f"| Unassigned within allocation | {unknown['wall_seconds']:.6f} | {unknown['reserved_allocated_GPU_hours']:.9f} |\n"
    total = allocation["allocation_window"]
    text += f"| Main allocation total | {total['wall_seconds']:.6f} | {total['reserved_allocated_GPU_hours']:.9f} |\n"
    text += "\nAll intervals use four reserved GPUs. P0 includes shared calibration capture, freeze, heldout capture and scoring. These reservation charges do not measure GPU utilization or one estimator's calibration cost. Unassigned time is retained without inferring its activity.\n"
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", type=Path, required=True)
    parser.add_argument("--slurm-ledger", type=Path, required=True)
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--reserved-gpus", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    if args.reserved_gpus <= 0:
        raise ValueError("Reserved GPU count must be positive")
    if args.output.exists() or (args.markdown and args.markdown.exists()):
        raise ValueError("Refuse to overwrite previous reports")
    report = reconcile(args.status, args.slurm_ledger, args.job_id, args.reserved_gpus)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(markdown(report), encoding="utf-8")
    print(json.dumps(report["allocation_reconciliation"], indent=2))


if __name__ == "__main__":
    main()
