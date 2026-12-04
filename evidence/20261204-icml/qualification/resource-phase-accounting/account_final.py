"""Account final known Slurm allocations, merging shared-allocation phases once."""

import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import re

from account_status import account, micros, quantities, timestamp
from reconcile_allocation import slurm_timestamp


def summarize(ledger_path, specifications):
    raw = ledger_path.read_bytes()
    ledger = json.loads(raw)
    if ledger.get("top_level_allocations_only") is not True or ledger.get("timezone") != "UTC":
        raise ValueError("Explicit UTC top-level allocation ledger is required")
    ids = [row["JobIDRaw"] for row in ledger["jobs"]]
    if len(ids) != len(set(ids)) or any(not re.fullmatch(r"[0-9]+", value) for value in ids):
        raise ValueError("Duplicate or non-top-level allocation identity")
    by_job = {job: [] for job in ids}
    for job, role, path in specifications:
        if job not in by_job:
            raise ValueError("Status refers to an allocation absent from the ledger")
        by_job[job].append((role, Path(path)))

    allocations, source_reports, issues = [], [], []
    category_us = defaultdict(int)
    category_gpu_us = defaultdict(int)
    total_us = total_gpu_us = unknown_us = unknown_gpu_us = 0
    terminal_states = {"COMPLETED", "CANCELLED", "FAILED", "TIMEOUT", "PREEMPTED", "NODE_FAIL", "OUT_OF_MEMORY", "BOOT_FAIL", "DEADLINE", "REVOKED"}
    for source in ledger["jobs"]:
        job = source["JobIDRaw"]
        if source["State"] not in terminal_states:
            raise ValueError("Final ledger contains a nonterminal allocation")
        elapsed = int(source["ElapsedRaw"])
        if elapsed < 0 or source["elapsed_seconds"] != elapsed:
            raise ValueError("Invalid elapsed metadata")
        values = re.findall(r"(?:^|,)gres/gpu=([0-9]+)(?:,|$)", source["AllocTRES"])
        if len(values) > 1:
            raise ValueError("Ambiguous GPU count")
        gpu = int(values[0]) if values else 0
        if source["allocated_gpu_count"] != gpu:
            raise ValueError("GPU metadata differs from AllocTRES")
        if source["Start"] in (None, "None", "Unknown"):
            if elapsed != 0 or gpu != 0 or by_job[job]:
                raise ValueError("Unmeasurable nonempty allocation")
            begin = end = None
        else:
            begin = slurm_timestamp(source["Start"], ledger["timezone"])
            end = slurm_timestamp(source["End"], ledger["timezone"])
            if micros(end-begin) != elapsed*1_000_000:
                raise ValueError("Slurm boundary/elapsed mismatch")
        elapsed_us = elapsed*1_000_000
        if not math.isclose(source["allocated_gpu_hours_so_far"], elapsed*gpu/3600, rel_tol=0, abs_tol=1e-12):
            raise ValueError("Derived source GPU-hours disagree")
        total_us += elapsed_us
        total_gpu_us += elapsed_us*gpu
        phases, controller_windows, local_issues = [], [], []
        for role, path in by_job[job]:
            source_data = json.loads(path.read_bytes())
            if source_data.get("allocation") is not None and str(source_data["allocation"]) != job:
                raise ValueError("Status allocation identity mismatch")
            report = account(path, gpu)
            if not all(report["checks"].values()):
                local_issues.append("invalid_source_phase_partition:"+role)
            window = report["controller_window"]
            inside = begin <= timestamp(window["started_utc"]) <= timestamp(window["finished_utc"]) <= end
            if not inside:
                local_issues.append("controller_outside_allocation:"+role)
            controller_windows.append({"source_role": role, **window, "inside_allocation": inside})
            source_reports.append({"source_role": role, "allocation": job,
                "source_status_sha256": report["source_status_sha256"], "controller_checks": report["checks"],
                "recorded_attempt_count": len(report["recorded_phases"]),
                "unmeasurable_attempts": report["unmeasurable_attempts"]})
            phases.extend({"source_role": role, **row} for row in report["recorded_phases"])
        phases.sort(key=lambda phase: (timestamp(phase["started_utc"]), timestamp(phase["finished_utc"])))
        phase_keys = [(phase["source_role"], phase["label"]) for phase in phases]
        if len(phase_keys) != len(set(phase_keys)):
            local_issues.append("duplicate_phase_identity")
        cursor = begin
        gaps = []
        measured_us = 0
        for phase in phases:
            start = timestamp(phase["started_utc"])
            finish = timestamp(phase["finished_utc"])
            if not begin <= start <= finish <= end:
                local_issues.append("phase_outside_allocation:"+phase["label"])
            if start < cursor:
                local_issues.append("overlapping_shared_allocation_phases:"+phase["label"])
            elif start > cursor:
                gaps.append({"start_utc": cursor.isoformat(), "finish_utc": start.isoformat(),
                             "attribution": "unknown_unassigned", **quantities(micros(start-cursor), gpu)})
            duration = micros(finish-start)
            measured_us += duration
            category_us[phase["category"]] += duration
            category_gpu_us[phase["category"]] += duration*gpu
            cursor = max(cursor, finish)
        if begin is not None and cursor < end:
            gaps.append({"start_utc": cursor.isoformat(), "finish_utc": end.isoformat(),
                         "attribution": "unknown_unassigned", **quantities(micros(end-cursor), gpu)})
        gap_us = sum(micros(timestamp(gap["finish_utc"])-timestamp(gap["start_utc"])) for gap in gaps)
        exact = not local_issues and measured_us+gap_us == elapsed_us
        if not exact:
            local_issues.append("allocation_partition_not_valid")
        else:
            unknown_us += gap_us
            unknown_gpu_us += gap_us*gpu
        issues.extend(job+":"+issue for issue in local_issues)
        allocations.append({"slurm_job": source,
            "allocated_interval": {"started_utc": begin.isoformat() if begin else None,
                                   "finished_utc": end.isoformat() if end else None,
                                   **quantities(elapsed_us, gpu)},
            "controller_windows_reference_only": controller_windows,
            "recorded_phases_union_once": phases,
            "unassigned_intervals": gaps if exact else None,
            "unassigned_total": quantities(gap_us, gpu) if exact else None,
            "exact_microsecond_allocation_partition": exact,
            "issues": local_issues})
    valid = not issues and sum(category_us.values())+unknown_us == total_us and sum(category_gpu_us.values())+unknown_gpu_us == total_gpu_us
    ledger_total_matches = math.isclose(ledger["total_allocated_gpu_hours_so_far"], total_gpu_us/3_600_000_000, rel_tol=0, abs_tol=1e-12)
    if not ledger_total_matches:
        raise ValueError("Final ledger total differs from unique allocation sum")
    return {
        "schema_version": 1, "audit_kind": "final_known_top_level_reservation_time_accounting",
        "source_ledger_sha256": hashlib.sha256(raw).hexdigest(), "source_ledger_recorded_utc": ledger["recorded_utc"],
        "status_sources": source_reports, "allocations": allocations,
        "category_totals": {name: {"wall_seconds": value/1_000_000,
                                  "reserved_allocated_GPU_hours": category_gpu_us[name]/3_600_000_000}
                            for name, value in category_us.items()},
        "unassigned_allocation_total": {"wall_seconds": unknown_us/1_000_000,
                                        "reserved_allocated_GPU_hours": unknown_gpu_us/3_600_000_000} if valid else None,
        "known_allocation_totals": {"top_level_allocation_count": len(allocations),
            "sum_allocated_wall_seconds": total_us/1_000_000,
            "reserved_allocated_GPU_hours": total_gpu_us/3_600_000_000},
        "checks": {"all_known_jobs_terminal": True, "all_allocation_partitions_exact": not issues,
            "phase_plus_unknown_equals_unique_allocation_sum": valid,
            "matches_ledger_total": ledger_total_matches, "shared_followup_allocation_counted_once": True},
        "issues": issues,
        "limits": ["Final means the eight known campaign jobs in the supplied ledger; historical campaigns are excluded.",
            "All failed, cancelled and qualification job records are retained. Zero-duration jobs have zero reservation charge at Slurm's recorded one-second precision.",
            "Phase durations include startup, client preparation, measurement and completion; they are not GPU kernel busy times.",
            "P2 and exploratory P3 share one four-GPU allocation. Their controller windows are reference metadata, never additional allocation charges.",
            "Unknown intervals remain unassigned, including entire qualification allocations without phase status records.",
            "P0 includes shared training capture, estimator freeze, heldout capture and score. Its total and the campaign total are not the cost of one calibration estimator.",
            "No measured GPU utilization, monetary price, cost saving, estimator-specific cost advantage or quality conclusion follows."]}


def markdown(report):
    text = "# Final known allocation accounting\n\nAll eight known top-level jobs are terminal. Shared P2/P3 allocation time is charged once.\n\n"
    text += "| Allocation | State | Reserved GPUs | Wall seconds | Reserved allocated GPU-hours |\n| --- | --- | ---: | ---: | ---: |\n"
    for allocation in report["allocations"]:
        job, value = allocation["slurm_job"], allocation["allocated_interval"]
        text += f"| {job['JobIDRaw']} | {job['State']} | {job['allocated_gpu_count']} | {value['wall_seconds']:.6f} | {value['reserved_allocated_GPU_hours']:.9f} |\n"
    total = report["known_allocation_totals"]
    text += f"| Total, unique allocations | | | {total['sum_allocated_wall_seconds']:.6f} | {total['reserved_allocated_GPU_hours']:.9f} |\n\n"
    text += "| Recorded phase category | Wall seconds | Reserved allocated GPU-hours |\n| --- | ---: | ---: |\n"
    for category, value in report["category_totals"].items():
        text += f"| {category} | {value['wall_seconds']:.6f} | {value['reserved_allocated_GPU_hours']:.9f} |\n"
    unknown = report["unassigned_allocation_total"]
    if unknown:
        text += f"| Unassigned allocation intervals | {unknown['wall_seconds']:.6f} | {unknown['reserved_allocated_GPU_hours']:.9f} |\n"
    return text + "\nThese charges measure reserved allocation time, including idle or CPU work. P0 combines calibration and heldout evaluation. No estimator-specific cost or GPU utilization is inferred; unassigned intervals are not labelled by assumption.\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slurm-ledger", type=Path, required=True)
    parser.add_argument("--status", nargs=3, action="append", metavar=("JOB_ID", "ROLE", "PATH"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    if args.output.exists() or (args.markdown and args.markdown.exists()):
        raise ValueError("Refuse overwrite of resource reports")
    report = summarize(args.slurm_ledger, args.status)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(markdown(report), encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("source_ledger_sha256", "status_sources", "category_totals", "unassigned_allocation_total", "known_allocation_totals", "checks", "issues")}, indent=2))


if __name__ == "__main__":
    main()
