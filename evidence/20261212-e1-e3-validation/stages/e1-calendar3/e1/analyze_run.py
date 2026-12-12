"""Read-only, endpoint-specific E1 arithmetic; not a source/native validator.

Consumes the unchanged selection-client journal and common light E API events.
Never substitutes API return for native output_ready. No network or GPU imports.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re

VERSION = "e1-arithmetic-0.1.0"
REQUEST = re.compile(r"((?:sel4|warm4|probe4)-[A-Za-z0-9_.-]+-[0-9]{6})(?::0:[0-9a-f]{6})?(?:-[0-9a-f]{8})?")


def canonical(value):
    match = REQUEST.fullmatch(value.removeprefix("chatcmpl-")) if isinstance(value, str) else None
    return match[1] if match else None


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def quantile(values, p):
    values = sorted(values)
    if not values:
        return None
    position = (len(values) - 1) * p
    lo, hi = math.floor(position), math.ceil(position)
    return values[lo] + (values[hi] - values[lo]) * (position - lo)


def distribution(values):
    return {"observed_n": len(values), "p50_ms": quantile(values, .5), "p90_ms": quantile(values, .9)}


def rows(path):
    with Path(path).open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                raise ValueError(f"blank JSONL record at line {number}")
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("JSONL object required")
            yield row


def calculate(run, events, light, native, native_mode):
    """Independent arithmetic only; retain unknowns and integrity findings."""
    problems = []
    start = run["start_mono_ns"]
    duration = run["duration_s"]
    primary = (run["primary_start_s"], run["primary_end_s"])
    if not (type(start) is int and duration == 240 and primary == (30, 210)):
        raise ValueError("E1 requires total240 and primary[30,210), not a shortened window")
    lo, hi = start + 30_000_000_000, start + 210_000_000_000
    cutoff = start + 240_000_000_000
    if run.get("admission_cutoff_mono_ns") != cutoff:
        problems.append("declared_cutoff_differs_from_full240")
    if not finite(run.get("end_mono_ns")) or run["end_mono_ns"] < cutoff:
        problems.append("clock_not_observed_to_admission_cutoff")
    if run.get("status") != "completed":
        problems.append("client_not_completed")
    if run.get("drain_s") != 30 or run.get("max_inflight") != 32:
        problems.append("expected_drain30_and_concurrency32")
    if run.get("arrival_policy") != "closed_loop":
        problems.append("expected_frozen_closed_loop_policy")
    offers, dispatches, results = {}, {}, {}
    for event in events:
        kind = event.get("event")
        if kind not in ("offered", "dispatch", "result"):
            continue
        key = event.get("request_id")
        target = {"offered": offers, "dispatch": dispatches, "result": results}[kind]
        if not isinstance(key, str) or canonical(key) != key or not key.startswith("sel4-"):
            problems.append("invalid_scientific_request_id")
        if key in target:
            problems.append("duplicate_" + kind)
        target[key] = event
    if set(dispatches) - set(offers):
        problems.append("dispatch_without_offer")
    if set(offers) - set(results):
        problems.append("offered_without_terminal")
    for key in results.keys() - offers.keys():
        if results[key].get("status") != "not_dispatched_deadline" or key in dispatches:
            problems.append("non_tail_terminal_without_offer")
    if run.get("offered_count") != len(offers) or run.get("dispatch_count") != len(dispatches):
        problems.append("journal_and_run_counts_disagree")
    cohort = {key for key, row in offers.items() if finite(row.get("planned_dispatch_mono_ns")) and lo <= row["planned_dispatch_mono_ns"] < hi}
    if any(not finite(row.get("planned_dispatch_mono_ns")) for row in offers.values()):
        problems.append("offer_missing_planned_clock")
    statuses = Counter(results.get(key, {}).get("status", "missing_terminal") for key in cohort)
    def success(row):
        return (row.get("status") == "success" and row.get("sse_done_marker") is True
                and row.get("finish_reason") in ("stop", "length")
                and type(row.get("input_tokens")) is int and row["input_tokens"] >= 0
                and type(row.get("output_tokens")) is int and row["output_tokens"] > 0
                and row.get("output_tokens") == row.get("expected_output_tokens")
                and finite(row.get("first_token_mono_ns"))
                and finite(row.get("sse_done_mono_ns")) and row.get("http_status") == 200)
    valid = {key: row for key, row in results.items() if key in offers and success(row)}
    sse_n = sum(lo <= row["sse_done_mono_ns"] < hi for row in valid.values())
    clocks = {"dispatch_to_first": [], "offer_to_first": []}
    usage_unknown, output_deviation = 0, 0
    for key in cohort:
        row = results.get(key, {})
        usage_unknown += not (type(row.get("input_tokens")) is int and type(row.get("output_tokens")) is int)
        output_deviation += type(row.get("output_tokens")) is int and row.get("output_tokens") != row.get("expected_output_tokens")
        if key not in valid:
            continue
        first = row.get("first_token_mono_ns")
        for label, base in (("dispatch_to_first", row.get("actual_dispatch_mono_ns")), ("offer_to_first", offers[key].get("planned_dispatch_mono_ns"))):
            if finite(first) and finite(base) and first >= base:
                clocks[label].append((first - base) / 1e6)
    api_start, api_finish = {}, {}
    encoder_pids = set()
    for row in light:
        if row.get("role") != "encoder":
            continue
        if type(row.get("pid")) is int:
            encoder_pids.add(row["pid"])
        kind = row.get("event")
        if kind not in ("api_started", "api_finished"):
            continue
        key = canonical(row.get("request_id"))
        if key not in offers:
            continue
        target = api_start if kind == "api_started" else api_finish
        if key in target:
            problems.append("duplicate_E_" + kind)
        target[key] = row
    api_n = sum(row.get("status") == "returned" and finite(row.get("time_ns")) and lo <= row["time_ns"] < hi for row in api_finish.values())
    if offers and not api_start:
        problems.append("missing_common_E_API_lifecycle")
    api_latencies = []
    api_cohort = [key for key, row in api_start.items() if finite(row.get("time_ns")) and lo <= row["time_ns"] < hi]
    for key in api_cohort:
        a, b = api_start[key].get("time_ns"), api_finish.get(key, {}).get("time_ns")
        if api_finish.get(key, {}).get("status") == "returned" and finite(a) and finite(b) and b >= a:
            api_latencies.append((b - a) / 1e6)
    readiness = [row for row in native if row.get("stage") == "output_ready" and row.get("pid") in encoder_pids]
    if native_mode == "off" and readiness:
        problems.append("native_ready_events_present_in_declared_native_off")
    native_n = sum(finite(row.get("end_ns")) and lo <= row["end_ns"] < hi for row in readiness)
    return {
        "schema_version": 1, "analysis_version": VERSION,
        "client_input_sha256": {key: run.get("source_sha256", {}).get(key) for key in ("manifest", "entities", "schedule", "client", "wire")},
        "run_identity": {key: run.get(key) for key in ("workload_id", "block", "phase", "load_id")},
        "arithmetic_integrity": "PASS" if not problems else "INCONCLUSIVE", "findings": sorted(set(problems)),
        "scientific_verdict": "INCONCLUSIVE", "native_mode_declared": native_mode,
        "clock": {"duration_s": 240, "primary_interval_s": [30, 210], "primary_denominator_s": 180},
        "counts": {"offered": len(offers), "dispatched": len(dispatches), "all_offered_status": dict(Counter(results.get(key, {}).get("status", "missing_terminal") for key in offers)), "reserved_unoffered_tail": len(results.keys() - offers.keys()), "primary_offered_cohort": len(cohort), "primary_cohort_status": dict(statuses), "primary_cohort_unknown_usage": usage_unknown, "primary_cohort_output_deviation": output_deviation},
        "SSE": {"primary_success_DONE_count": sse_n, "primary_success_DONE_rps": sse_n / 180, "all_offered_protocol_valid_success": len(valid)},
        "TTFT": {name: {**distribution(values), "primary_offered_cohort_n": len(cohort), "unobserved_or_ineligible_n": len(cohort)-len(values)} for name, values in clocks.items()},
        "E_API": {"primary_returned_count": api_n, "primary_returned_rps": api_n / 180, "primary_started_cohort_n": len(api_cohort), "return_latency": distribution(api_latencies), "offered_ids_without_api_start": len(offers.keys()-api_start.keys()), "api_started_without_finish": len(api_start.keys()-api_finish.keys()), "endpoint": "Common light API lifecycle; not native output_ready."},
        "native_E_ready": {"primary_aggregate_count": native_n if native_mode == "on" and readiness else None, "primary_aggregate_rps": native_n / 180 if native_mode == "on" and readiness else None, "observed_capture_events": len(readiness), "per_request_binding": False, "scope": "On-only aggregate native endpoint. Off is unobserved; no paired readiness claim."},
        "limits": ["This program independently recomputes arithmetic only. It does not validate wire/source/model/actualV/cache/mode qualification.", "No CI, significance, expected overhead, gain threshold, quality or SLO PASS.", "Native mode is a declared CLI field; external runtime qualification must prove the environment.", "Successful quantile population is explicit; failed/unknown requests are retained in separate cohort counts."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deployment", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--native-mode", choices=("on", "off"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    deployment, run_dir = args.deployment.resolve(), args.run_dir.resolve()
    if not run_dir.is_relative_to(deployment):
        raise ValueError("run directory outside deployment")
    if args.output.exists() or args.output.resolve().is_relative_to(deployment):
        raise ValueError("output must be fresh and outside sealed deployment")
    event_path, run_path = run_dir / "events.jsonl", run_dir / "run.json"
    paths = [run_path, event_path, *sorted((deployment / "traces").rglob("*.jsonl")), *sorted((deployment / "epd-profile").rglob("*.jsonl"))]
    if any(path.is_symlink() or not path.is_file() for path in paths):
        raise ValueError("regular source files required")
    before = {path.relative_to(deployment).as_posix(): sha(path) for path in paths}
    report = calculate(json.loads(run_path.read_bytes()), list(rows(event_path)),
        [row for path in paths[2:] if "traces" in path.relative_to(deployment).parts for row in rows(path)],
        [row for path in paths[2:] if "epd-profile" in path.relative_to(deployment).parts for row in rows(path)], args.native_mode)
    after = {path.relative_to(deployment).as_posix(): sha(path) for path in paths}
    if before != after:
        raise ValueError("capture changed during read-only analysis")
    report.update(source_sha256=before, analysis_source_sha256=sha(__file__), run_relative_path=run_dir.relative_to(deployment).as_posix())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps({"arithmetic_integrity": report["arithmetic_integrity"], "scientific_verdict": "INCONCLUSIVE", "output_sha256": sha(args.output)}))


if __name__ == "__main__":
    main()
