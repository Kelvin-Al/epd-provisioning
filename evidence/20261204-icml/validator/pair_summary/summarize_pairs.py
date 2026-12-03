"""Summarize frozen audit reports by deployment/seed pair, without a win gate.

Inputs are audit_sse 1.0.4 reports, compare_sse 1.0.0 reports, runner status
files and an index describing the already-frozen design. No request journal,
model response or GPU result is opened directly.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from math import comb, isfinite
from pathlib import Path
import re
from statistics import fmean, median

VERSION = "1.0.0"
STATUSES = ("success", "failed", "timeout", "unfinished", "not_dispatched")
CORE_CHECKS = (
    "jsonl_schema", "frozen_input_hashes", "event_digest", "time_and_count_schema",
    "frozen_request_schedule", "entity_schedule_binding", "event_identity_schema",
    "terminal_coverage", "lifecycle_consistency", "executed_input_binding",
    "timestamp_consistency", "authorization_dispatch_boundary", "latency_recomputation",
    "nonempty_primary_cohort", "independent_summary_reconciliation", "full_primary_wave",
    "pool_manifest_binding",
)
PAIR_IDENTITY_CHECKS = ("paired_frozen_manifest", "paired_request_schedule", "paired_executed_payload")


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def close(first, second):
    return finite(first) and finite(second) and abs(first - second) <= 1e-9 * max(1., abs(first), abs(second))


def sign_test(differences):
    """Exact binomial sign test, zeros excluded without a fitted tolerance."""
    if not all(finite(value) for value in differences):
        raise ValueError("Sign-test differences must be finite numeric values")
    positive = sum(value > 0 for value in differences)
    negative = sum(value < 0 for value in differences)
    n = positive + negative
    p = min(1., 2 * sum(comb(n, i) for i in range(min(positive, negative) + 1)) / 2 ** n) if n else (1. if differences else None)
    return {"method": "exact_two_sided_paired_sign_test", "paired_units": len(differences),
            "nonzero_pairs": n, "positive": positive, "negative": negative,
            "zero_differences_excluded": len(differences) - n, "p_value": p,
            "minimum_attainable_two_sided_p": min(1., 2 / 2 ** n) if n else 1.,
            "null": "Independent deployment/seed-pair signs have probability 1/2 in each direction, conditional on nonzero differences.",
            "limitation": "This is a sign test, not randomization inference. Deterministic alternating execution order is not randomized assignment. P values are unadjusted descriptive results; no acceptance threshold is applied."}


def distribution(values):
    values = [value for value in values if finite(value)]
    return {"n": len(values), "mean": fmean(values) if values else None,
            "median": median(values) if values else None,
            "minimum": min(values) if values else None, "maximum": max(values) if values else None}


def effect(reference, comparison):
    known = finite(reference) and finite(comparison)
    return {"reference": reference, "comparison": comparison,
            "comparison_minus_reference": comparison - reference if known else None,
            "comparison_over_reference": comparison / reference if known and reference != 0 else None,
            "ratio_unavailable_reason": None if known and reference != 0 else "zero_reference" if known else "missing_or_nonfinite_observation"}


def checks_by_id(report):
    rows = report.get("checks", [])
    if not isinstance(rows, list) or any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in rows):
        return {}, ["malformed_checks"]
    repeated = len({row["id"] for row in rows}) != len(rows)
    return {row["id"]: row for row in rows}, ["duplicate_check_ids"] if repeated else []


def observation(checks, identifier, key):
    observed = checks.get(identifier, {}).get("observed", {})
    return observed.get(key) if isinstance(observed, dict) else None


def read_asset(root, name, label, source_hashes):
    if not isinstance(name, str) or Path(name).is_absolute():
        return None, "missing_or_invalid_reference"
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()):
        return None, "reference_outside_index_root"
    try:
        source_hashes[label] = sha(path)
        value = json.loads(path.read_text(encoding="utf-8-sig"), parse_constant=reject_constant)
        return (value, None) if isinstance(value, dict) else (None, "nonobject_json")
    except (OSError, ValueError, TypeError):
        return None, "missing_or_malformed_json"


def reject_constant(value):
    raise ValueError("Nonfinite JSON constants are invalid evidence")


def validate_design(index):
    if not isinstance(index, dict):
        raise ValueError("Index must be a JSON object")
    design = index.get("design")
    if not isinstance(design, dict):
        raise ValueError("Index needs the frozen design")
    seeds, arms, orders = (design.get(key) for key in ("seeds", "arms", "orders"))
    if not isinstance(seeds, list) or not seeds or any(type(seed) is not int for seed in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError("Frozen seeds must be unique integers")
    if not isinstance(arms, list) or len(arms) != 2 or any(not isinstance(arm, dict) or not isinstance(arm.get("id"), str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,50}", arm["id"]) or any(type(arm.get(key)) is not int or arm[key] <= 0 for key in ("encoders", "pd")) for arm in arms):
        raise ValueError("Need exactly two typed frozen arm definitions")
    arm_ids = [arm["id"] for arm in arms]
    if len(set(arm_ids)) != 2 or not isinstance(orders, list) or len(orders) != len(seeds) or any(not isinstance(order, list) or sorted(order) != sorted(arm_ids) for order in orders):
        raise ValueError("Each seed needs its frozen execution order")
    if design.get("assignment") != "deterministic_alternating_order":
        raise ValueError("This summarizer must describe the frozen deterministic alternating order accurately")
    limits = design.get("reference_slo_ms", {})
    if not finite(design.get("primary_window_s")) or design["primary_window_s"] <= 0 or not finite(design.get("planned_rate_rps")) or design["planned_rate_rps"] <= 0 or not isinstance(limits, dict) or any(not finite(limits.get(key)) or limits[key] <= 0 for key in ("ttft_ms", "tpot_ms")):
        raise ValueError("Window, offered rate and operational reference must be copied from the frozen design")
    if not isinstance(design.get("source_plan_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", design["source_plan_sha256"]):
        raise ValueError("Bind the source frozen plan digest")
    if not isinstance(index.get("runs", []), list) or not isinstance(index.get("pair_reports", []), list):
        raise ValueError("Runs and pair_reports must be lists")
    return design


def inspect_arm(root, record, definition, design, ordinal, sources):
    report, report_error = read_asset(root, record.get("audit_report"), f"run-{ordinal}-audit", sources)
    status, status_error = read_asset(root, record.get("runner_status"), f"run-{ordinal}-runner", sources)
    reasons = []
    if report_error:
        reasons.append("audit_" + report_error)
    if status_error:
        reasons.append("runner_" + status_error)
    report, status = report or {}, status or {}
    checks, malformed = checks_by_id(report)
    reasons.extend(malformed)
    if report.get("validator_version") != "1.0.4" or report.get("schema_version") != 1:
        reasons.append("unsupported_or_missing_audit_version")
    if any(row.get("verdict") == "FAIL" for row in checks.values()):
        reasons.append("audit_contains_consistency_failure")
    for identifier in CORE_CHECKS:
        if checks.get(identifier, {}).get("verdict") != "PASS":
            reasons.append("required_audit_check_" + identifier)
    observed = report.get("independently_recomputed", {})
    observed = observed if isinstance(observed, dict) else {}
    if report.get("seed") != record.get("seed"):
        reasons.append("seed_binding")
    if status.get("encoders") != definition["encoders"] or status.get("pd") != definition["pd"]:
        reasons.append("runner_arm_binding")
    if status.get("execution") != "completed":
        reasons.append("runner_not_completed")
    if status.get("children_reaped") is not True or status.get("ec_directory_removed") is not True:
        reasons.append("runner_cleanup_unverified")
    report_sources = report.get("source_sha256", {})
    report_sources = report_sources if isinstance(report_sources, dict) else {}
    if report_sources.get("runner-status.json") != sources.get(f"run-{ordinal}-runner"):
        reasons.append("runner_status_digest_binding")
    if observed.get("measurement_window_fully_observed") is not True:
        reasons.append("primary_window_incomplete")
    span = report.get("primary_window_s")
    if not close(span, design["primary_window_s"]) or not close(report.get("planned_rate_rps"), design["planned_rate_rps"]):
        reasons.append("frozen_window_or_rate_binding")
    reference = report.get("reference_slo_observation", {})
    reference = reference if isinstance(reference, dict) else {}
    if reference.get("limits_ms") != design["reference_slo_ms"]:
        reasons.append("operational_reference_binding")
    statuses = {}
    for key in ("status_counts", "primary_arrival_status_counts"):
        values = observed.get(key)
        statuses[key] = {status: values.get(status, 0) for status in STATUSES} if isinstance(values, dict) else None
        if statuses[key] is None or any(type(count) is not int or count < 0 for count in statuses[key].values()):
            reasons.append("outcome_count_schema_" + key)
            statuses[key] = None
    denominator, violations = observed.get("primary_arrival_count"), reference.get("actual_dispatch_joint_violations")
    count_ok = type(denominator) is int and denominator > 0 and type(violations) is int and 0 <= violations <= denominator
    if not count_ok or reference.get("primary_requests") != denominator or violations != observed.get("primary_arrival_slo_violations"):
        reasons.append("primary_slo_count_binding")
    if statuses["primary_arrival_status_counts"] is not None and sum(statuses["primary_arrival_status_counts"].values()) != denominator:
        reasons.append("primary_terminal_coverage")
    if statuses["status_counts"] is not None and sum(statuses["status_counts"].values()) != observed.get("terminal_request_count"):
        reasons.append("all_terminal_count_binding")
    fraction = violations / denominator if count_ok else None
    if not close(fraction, observed.get("primary_arrival_slo_violation_fraction")):
        reasons.append("primary_slo_fraction_binding")
    metrics = {
        "completion_time_window_throughput_rps": observed.get("completion_window_throughput_rps"),
        "arrival_cohort_completed_including_drain_per_window_second": observed.get("primary_arrival_completed_per_window_second"),
        "primary_joint_violation_fraction_actual_dispatch": fraction,
        "primary_compliant_arrivals_including_drain_per_window_second": (denominator - violations) / span if count_ok and finite(span) and span > 0 else None,
    }
    primary_status = statuses["primary_arrival_status_counts"]
    if primary_status and finite(span) and span > 0 and not close(metrics["arrival_cohort_completed_including_drain_per_window_second"], primary_status["success"] / span):
        reasons.append("arrival_completion_denominator_binding")
    completed = observed.get("completion_window_count")
    if type(completed) is not int or completed < 0 or not finite(span) or span <= 0 or not close(metrics["completion_time_window_throughput_rps"], completed / span):
        reasons.append("completion_time_denominator_binding")
    if type(completed) is int and statuses["status_counts"] is not None and completed > statuses["status_counts"]["success"]:
        reasons.append("completion_count_exceeds_successes")
    timing = report.get("timing_ms", {})
    timing = timing if isinstance(timing, dict) else {}
    quantiles = {}
    for source, target in (("completed_actual_dispatch_ttft", "all_wave_successful_actual_ttft"), ("completed_planned_arrival_ttft", "all_wave_successful_planned_ttft"), ("completed_tpot", "all_wave_successful_tpot")):
        source_values = timing.get(source, {})
        source_values = source_values if isinstance(source_values, dict) else {}
        quantiles[target] = {key: source_values.get(key) for key in ("count", "p50", "p90", "p99", "minimum", "maximum")}
        for quantile in ("p50", "p90", "p99"):
            metrics[target + "_" + quantile + "_ms"] = source_values.get(quantile)
    unknown_usage = observation(checks, "latency_recomputation", "successful_requests_with_unknown_usage")
    if type(unknown_usage) is not int or unknown_usage < 0 or statuses["status_counts"] is None or unknown_usage > statuses["status_counts"]["success"]:
        reasons.append("unknown_usage_count_schema")
    return {
        "seed": record.get("seed"), "arm": definition["id"], "attempt_ordinal": ordinal,
        "runner_execution": status.get("execution"), "model": status.get("model"), "model_revision": status.get("model_revision"),
        "deployment": {key: status.get(key) for key in ("encoders", "pd", "encoder_max_seqs", "pd_kv_cache_bytes", "pd_chunk_tokens", "max_model_len", "cpu_affinity_count")},
        "runner_cleanup": {key: status.get(key) for key in ("children_reaped", "ec_directory_removed")},
        "audit_verdict": report.get("audit_verdict"), "audit_check_counts": dict(Counter(row.get("verdict") for row in checks.values())),
        "audit_inconclusive_checks": sorted(key for key, value in checks.items() if value.get("verdict") == "INCONCLUSIVE"),
        "full_primary_window": observed.get("measurement_window_fully_observed") is True,
        "primary_window_s": span, "metrics": metrics, "all_wave_successful_timing_ms": quantiles,
        "outcomes": statuses,
        "primary_slo": {"denominator_all_planned_primary_arrivals": denominator, "joint_violations_actual_dispatch": violations,
            "joint_violations_planned_arrival": reference.get("planned_arrival_joint_violations"), "limits_ms": reference.get("limits_ms"),
            "ttft_only_violations": None, "tpot_only_violations": None,
            "component_rate_unavailable_reason": "Frozen audit reports retain joint violations, not separate TTFT/TPOT component counts; quantiles cannot recover them."},
        "unknown_usage": {"all_wave_successful_requests": unknown_usage, "primary_cohort_requests": None,
            "primary_unavailable_reason": "Frozen audit reports retain a whole-wave successful unknown-usage count only."},
        "complete_for_pairing": not reasons, "pairing_exclusion_reasons": sorted(set(reasons)),
        "audit_source_sha256": report_sources, "validator_components_sha256": report.get("validator_components_sha256", {}),
    }


def inspect_pair_report(root, rows, seed, arms, sources):
    if len(rows) != 1:
        return {"identity_matched": False, "reasons": ["missing_or_duplicate_pair_report"], "orientation": None}
    report, error = read_asset(root, rows[0].get("report"), f"seed-{seed}-pair", sources)
    if error:
        return {"identity_matched": False, "reasons": ["pair_report_" + error], "orientation": None}
    checks, reasons = checks_by_id(report)
    if report.get("validator_version") != "1.0.0" or report.get("schema_version") != 1:
        reasons.append("unsupported_pair_report_version")
    if any(row.get("verdict") == "FAIL" for row in checks.values()):
        reasons.append("pair_report_contains_consistency_failure")
    for identifier in PAIR_IDENTITY_CHECKS:
        if checks.get(identifier, {}).get("verdict") != "PASS":
            reasons.append("pair_identity_check_" + identifier)
    pair_sources = [report.get("arm_a_source_sha256"), report.get("arm_b_source_sha256")]
    actual_sources = [arm["audit_source_sha256"] for arm in arms]
    orientation = "reference_then_comparison" if pair_sources == actual_sources else "comparison_then_reference" if pair_sources == actual_sources[::-1] else None
    if orientation is None or any(not source for source in pair_sources):
        reasons.append("pair_report_arm_source_binding")
    return {"identity_matched": not reasons, "reasons": sorted(set(reasons)), "orientation": orientation}


def summarize(index_path):
    index = json.loads(index_path.read_text(encoding="utf-8-sig"), parse_constant=reject_constant)
    design = validate_design(index)
    sources = {"index": sha(index_path)}
    root, arm_ids = index_path.parent, [arm["id"] for arm in design["arms"]]
    definitions = {arm["id"]: arm for arm in design["arms"]}
    runs, unexpected = [], []
    for ordinal, record in enumerate(index.get("runs", []), 1):
        if not isinstance(record, dict) or type(record.get("seed")) is not int or record.get("seed") not in design["seeds"] or record.get("arm") not in arm_ids:
            unexpected.append({"record_ordinal": ordinal, "reason": "malformed_or_unplanned_seed_arm"})
            continue
        runs.append(inspect_arm(root, record, definitions[record["arm"]], design, ordinal, sources))
    pairs = []
    for seed, order in zip(design["seeds"], design["orders"]):
        candidates = [[run for run in runs if run["seed"] == seed and run["arm"] == arm] for arm in arm_ids]
        reasons = ["missing_or_duplicate_attempt_" + arm for arm, records in zip(arm_ids, candidates) if len(records) != 1]
        single = [records[0] if len(records) == 1 else None for records in candidates]
        identity = {"identity_matched": False, "reasons": ["requires_one_attempt_per_arm"], "orientation": None}
        if all(arm is not None for arm in single):
            identity = inspect_pair_report(root, [row for row in index.get("pair_reports", []) if isinstance(row, dict) and row.get("seed") == seed], seed, single, sources)
            reasons.extend(identity["reasons"])
            for arm in single:
                if not arm["complete_for_pairing"]:
                    reasons.append("incomplete_or_inconsistent_" + arm["arm"])
            for key in ("model", "model_revision"):
                if not all(isinstance(arm[key], str) and arm[key] for arm in single) or single[0][key] != single[1][key]:
                    reasons.append("paired_" + key + "_binding")
            for key in ("encoder_max_seqs", "pd_kv_cache_bytes", "pd_chunk_tokens", "max_model_len"):
                values = [arm["deployment"].get(key) for arm in single]
                if any(type(value) is not int or value <= 0 for value in values) or values[0] != values[1]:
                    reasons.append("paired_deployment_" + key + "_binding")
        metrics = {}
        keys = sorted(set().union(*(arm["metrics"] for arm in single if arm is not None)))
        for key in keys:
            metrics[key] = effect(*(arm["metrics"].get(key) if arm is not None else None for arm in single))
        pairs.append({"seed": seed, "planned_execution_order": order, "assignment": design["assignment"],
            "attempt_counts": {arm: len(records) for arm, records in zip(arm_ids, candidates)},
            "complete_identity_matched_pair": not reasons, "pairing_exclusion_reasons": sorted(set(reasons)),
            "pair_identity": identity, "effects": metrics})
    metric_keys = sorted(set().union(*(run["metrics"] for run in runs)))
    aggregates = {}
    for key in metric_keys:
        observations = [pair["effects"][key] for pair in pairs if pair["complete_identity_matched_pair"] and key in pair["effects"] and finite(pair["effects"][key]["comparison_minus_reference"])]
        deltas = [row["comparison_minus_reference"] for row in observations]
        aggregates[key] = {"reference": distribution([row["reference"] for row in observations]),
            "comparison": distribution([row["comparison"] for row in observations]),
            "paired_delta": distribution(deltas), "paired_ratio": distribution([row["comparison_over_reference"] for row in observations]),
            "undefined_ratio_pairs": sum(row["comparison_over_reference"] is None for row in observations),
            "sign_test": sign_test(deltas)}
    return {"schema_version": 1, "summarizer_version": VERSION, "summarizer_sha256": sha(Path(__file__)),
        "campaign_verdict": "INCONCLUSIVE", "design": design, "input_source_sha256": sources,
        "all_recorded_attempts": runs, "unplanned_or_malformed_run_records": unexpected, "pairs": pairs,
        "planned_pair_count": len(design["seeds"]), "indexed_run_record_count": len(index.get("runs", [])), "recorded_attempt_count": len(runs),
        "complete_identity_matched_pair_count": sum(pair["complete_identity_matched_pair"] for pair in pairs),
        "paired_aggregates": aggregates,
        "all_recorded_arms_descriptive": {arm: {key: distribution([run["metrics"].get(key) for run in runs if run["arm"] == arm]) for key in metric_keys} for arm in arm_ids},
        "interpretation_limits": [
            "No scientific superiority or campaign acceptance gate is applied. Every planned seed is listed, and missing/duplicate/failed/incomplete attempts are retained.",
            "Inference uses complete identity-matched deployment/seed pairs. Request failures and unknown usage do not themselves exclude a fully observed pair; their violations remain in the full planned primary denominator.",
            "Nonfailing INCONCLUSIVE cache/counter/output-budget checks are retained explicitly. A sign-test result does not upgrade missing cold-cache, deployment-provenance or quality evidence.",
            "Completion-time-window throughput and arrival-cohort completion including drain have distinct numerators; both use the declared primary-window seconds.",
            "TTFT/TPOT quantiles cover all-wave successful requests having the respective measurement, not the primary-only cohort and not failures. Percentiles are never pooled or averaged into a purported request-level percentile.",
            "Separate primary TTFT/TPOT component-violation rates and primary unknown-usage counts are unavailable in the frozen reports; nulls are not zeros.",
            "All per-metric p values are unadjusted descriptive sign tests. Deterministic alternating order can remain confounded by time or deployment effects; no randomized assignment is claimed.",
            "Text hashes are absent from the frozen reports. No response-equality or semantic answer-quality claim is made.",
        ]}


def markdown(report):
    def number(value):
        return f"{value:.6g}" if finite(value) else "unavailable"
    lines = ["# Paired deployment observations", "", "Campaign verdict: INCONCLUSIVE. Order is deterministic and alternating; p values are descriptive exact sign tests, without a victory threshold.", "", "| Seed | Arm | Runner | Completion-time rps | Arrival-cohort completed / window s, including drain | Joint SLO violations / all primary arrivals | Primary failed / timeout / unfinished / not dispatched | All-wave successful TTFT p90 ms | All-wave successful TPOT p90 ms | Unknown usage, all-wave successes |", "|---|---|---|---:|---:|---|---|---:|---:|---:|"]
    by_slot = {(seed, arm["id"]): [] for seed in report["design"]["seeds"] for arm in report["design"]["arms"]}
    for run in report["all_recorded_attempts"]:
        by_slot[(run["seed"], run["arm"])].append(run)
    for (seed, arm), attempts in by_slot.items():
        if not attempts:
            lines.append(f"| {seed} | {arm} | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |")
        for run in attempts:
            metrics, slo = run["metrics"], run["primary_slo"]
            outcomes = run["outcomes"]["primary_arrival_status_counts"]
            failures = " / ".join(str(outcomes[key]) for key in ("failed", "timeout", "unfinished", "not_dispatched")) if outcomes else "unavailable"
            lines.append(f"| {seed} | {arm} | {run['runner_execution']} | {number(metrics['completion_time_window_throughput_rps'])} | {number(metrics['arrival_cohort_completed_including_drain_per_window_second'])} | {slo['joint_violations_actual_dispatch']} / {slo['denominator_all_planned_primary_arrivals']} | {failures} | {number(metrics['all_wave_successful_actual_ttft_p90_ms'])} | {number(metrics['all_wave_successful_tpot_p90_ms'])} | {run['unknown_usage']['all_wave_successful_requests']} |")
    lines += ["", f"Complete identity-matched pairs: {report['complete_identity_matched_pair_count']} / {report['planned_pair_count']}.", "", "| Metric | Paired n | Mean delta | Median delta | Nonzero signs | Exact two-sided p | Minimum attainable p |", "|---|---:|---:|---:|---:|---:|---:|"]
    for metric, result in report["paired_aggregates"].items():
        delta, test = result["paired_delta"], result["sign_test"]
        lines.append(f"| {metric} | {delta['n']} | {number(delta['mean'])} | {number(delta['median'])} | {test['nonzero_pairs']} | {number(test['p_value'])} | {number(test['minimum_attainable_two_sided_p'])} |")
    lines += ["", "All deltas are comparison minus reference. Ratios and all request outcome counts remain in the JSON report. Failed/incomplete attempts are displayed and excluded only from complete-pair inference. Timing quantiles are descriptive all-wave successful measurements; component SLO rates and primary unknown usage are unavailable.", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args(argv)
    report = summarize(args.index)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(markdown(report), encoding="utf-8")
    print(json.dumps({"complete_identity_matched_pairs": report["complete_identity_matched_pair_count"], "planned_pairs": report["planned_pair_count"], "campaign_verdict": "INCONCLUSIVE"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
