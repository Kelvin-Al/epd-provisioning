"""Independent paired-input and accounting comparison; no scientific win gate."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

from audit_evidence import check, digest, verdict
from audit_sse import audit, json_file, json_lines, resolved_reference


VERSION = "1.0.0"


def indexed_events(run_dir):
    rows, _ = json_lines(run_dir / "events.jsonl")
    dispatched = {row["request_id"]: row for row in rows if row.get("event") == "dispatch"}
    terminals = {row["request_id"]: row for row in rows if row.get("event") in ("result", "not_dispatched")}
    return dispatched, terminals


def compare(arm_a, arm_b, manifest_a, manifest_b, pool_a=None, pool_b=None):
    checks = []
    audits = [audit(arm_a, manifest_a, pool_dir=pool_a), audit(arm_b, manifest_b, pool_dir=pool_b)]
    for index, result in enumerate(audits):
        check(checks, f"arm_{index}_independent_audit", result["audit_verdict"], "Each arm is independently validated before comparing paired observations.")
    same_manifest = digest(manifest_a) == digest(manifest_b)
    check(checks, "paired_frozen_manifest", "PASS" if same_manifest else "FAIL", "Paired arms must use byte-identical frozen manifests, including arrival schedule and generation contract.")
    inputs = []
    for path in (manifest_a, manifest_b):
        manifest = json_file(path)
        schedule, _ = json_lines(resolved_reference(path.parent, manifest["requests_file"], path.parent.parent))
        inputs.append({row["request_id"]: row for row in schedule})
    common = set(inputs[0]) & set(inputs[1])
    mismatched_schedule = sum(inputs[0][key] != inputs[1][key] for key in common)
    schedule_ok = set(inputs[0]) == set(inputs[1]) and not mismatched_schedule
    check(checks, "paired_request_schedule", "PASS" if schedule_ok else "FAIL", "Stable IDs bind the same intended arrivals, primary membership, entity and payload irrespective of concurrent execution order.", planned_requests=[len(rows) for rows in inputs], mismatched_schedule_rows=mismatched_schedule)
    executions = [indexed_events(arm_a), indexed_events(arm_b)]
    both_dispatch = set(executions[0][0]) & set(executions[1][0])
    altered_payloads = sum(executions[0][0][key].get("executed_payload_sha256") != executions[1][0][key].get("executed_payload_sha256") for key in both_dispatch)
    missing_dispatch = [len(set(rows) - set(executions[index][0])) for index, rows in enumerate(inputs)]
    check(checks, "paired_executed_payload", "FAIL" if altered_payloads else "INCONCLUSIVE" if any(missing_dispatch) else "PASS", "Executed payloads are matched by stable request ID; missing dispatch cannot silently reduce the paired cohort.", common_dispatches=len(both_dispatch), missing_dispatches=missing_dispatch, unequal_payloads=altered_payloads)
    length_pairs = []
    mismatched_input = mismatched_output = 0
    for key in sorted(common):
        first, second = (executions[index][1].get(key) for index in (0, 1))
        if first and second and all(row.get("status") == "success" and row.get("usage_known") is True for row in (first, second)):
            length_pairs.append(key)
            mismatched_input += first.get("input_tokens") != second.get("input_tokens")
            mismatched_output += first.get("output_tokens") != second.get("output_tokens")
    check(checks, "paired_actual_token_lengths", "FAIL" if mismatched_input or mismatched_output else "PASS" if length_pairs else "INCONCLUSIVE", "Input/output usage is compared for shared successful requests with known usage; failures remain in the original scheduled cohort and each arm's SLO accounting.", comparable_requests=len(length_pairs), unavailable_requests=len(common) - len(length_pairs), unequal_input_tokens=mismatched_input, unequal_output_tokens=mismatched_output)
    observations = [result.get("independently_recomputed", {}) for result in audits]
    differences = {}
    for key in ("primary_arrival_slo_violation_fraction", "completion_window_throughput_rps", "primary_arrival_completed_per_window_second"):
        values = [observation.get(key) for observation in observations]
        differences[key] = {"arm_a": values[0], "arm_b": values[1], "b_minus_a": values[1] - values[0] if all(type(value) in (int, float) for value in values) else None}
    return {"schema_version": 1, "validator_version": VERSION, "validator_sha256": digest(Path(__file__)),
            "campaign_verdict": "INCONCLUSIVE", "audit_verdict": verdict(checks), "checks": checks,
            "scope": "Input/accounting comparison only; paired seed-level inference and prospectively frozen scientific acceptance remain external.",
            "arm_a_source_sha256": audits[0].get("source_sha256", {}), "arm_b_source_sha256": audits[1].get("source_sha256", {}),
            "arm_a_validator_components_sha256": audits[0].get("validator_components_sha256", {}),
            "arm_b_validator_components_sha256": audits[1].get("validator_components_sha256", {}),
            "observed_paired_differences": differences,
            "arm_a_check_counts": dict(Counter(row["verdict"] for row in audits[0]["checks"])),
            "arm_b_check_counts": dict(Counter(row["verdict"] for row in audits[1]["checks"]))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("arm-a", "arm-b", "manifest-a", "manifest-b", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--pool-a", type=Path)
    parser.add_argument("--pool-b", type=Path)
    args = parser.parse_args(argv)
    report = compare(args.arm_a, args.arm_b, args.manifest_a, args.manifest_b, args.pool_a, args.pool_b)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"audit_verdict": report["audit_verdict"], "campaign_verdict": "INCONCLUSIVE", "checks": len(report["checks"])}))
    return 1 if report["audit_verdict"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
