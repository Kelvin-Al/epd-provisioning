"""Independently recompute prospective SSE evidence from its frozen schedule.

Raw prompts, image paths, request IDs, generated text and errors are never copied
into the report. Scientific campaign acceptance is deliberately out of scope.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

from audit_evidence import audit_metrics, check, close, digest, finite, quantile, verdict, vector_digest
from cache_events import audit_cache

STATUSES = {"success", "failed", "timeout", "unfinished", "not_dispatched"}
VERSION = "1.0.4"


def json_file(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def json_lines(path):
    rows, malformed = [], 0
    with path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError
                rows.append(row)
            except (ValueError, TypeError):
                malformed += 1
    return rows, malformed


def resolved_reference(base, name, boundary):
    if not isinstance(name, str) or Path(name).is_absolute():
        raise ValueError("Input references must be relative.")
    path = (base / name).resolve()
    if not path.is_relative_to(boundary.resolve()):
        raise ValueError("Input reference leaves the declared evidence boundary.")
    return path


def digest_string(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{64}", value))


def status_counter_equal(left, right):
    return isinstance(left, dict) and all(left.get(status, 0) == right.get(status, 0) for status in STATUSES) and not set(left) - STATUSES


def latency_distribution(values):
    return {"count": len(values), "p50": quantile(values, .5), "p90": quantile(values, .9),
            "p99": quantile(values, .99), "minimum": min(values) if values else None,
            "maximum": max(values) if values else None}


def audit(run_dir, manifest_path, cache_paths=None, pool_dir=None):
    checks = []
    source_hashes = {}
    report = {"schema_version": 1, "validator_version": VERSION,
              "validator_sha256": digest(Path(__file__)), "run_label": run_dir.name,
              "validator_components_sha256": {name: digest(Path(__file__).with_name(name)) for name in ("audit_sse.py", "audit_evidence.py", "cache_events.py")},
              "checks": checks, "campaign_verdict": "INCONCLUSIVE",
              "scope": "Consistency audit, not campaign acceptance, a stationary guarantee, model-weight verification or answer-quality qualification."}
    try:
        manifest = json_file(manifest_path)
        config_path, summary_path, events_path = (run_dir / name for name in ("run-config.json", "summary.json", "events.jsonl"))
        config = json_file(config_path)
        summary = json_file(summary_path) if summary_path.is_file() else None
        schedule_path = resolved_reference(manifest_path.parent, manifest["requests_file"], manifest_path.parent)
        entities_path = resolved_reference(manifest_path.parent, manifest["entities_file"], manifest_path.parent.parent)
        scheduled, bad_schedule = json_lines(schedule_path)
        entities, bad_entities = json_lines(entities_path)
        events, bad_events = json_lines(events_path)
        source_hashes = {"manifest.json": digest(manifest_path), "requests.jsonl": digest(schedule_path),
                         "entities.jsonl": digest(entities_path), "events.jsonl": digest(events_path),
                         "run-config.json": digest(config_path)}
        if summary is not None:
            source_hashes["summary.json"] = digest(summary_path)
    except (KeyError, ValueError, TypeError, OSError):
        check(checks, "input_files", "FAIL", "Required JSON, JSONL or bounded relative input references are missing or malformed.")
        report.update(audit_verdict=verdict(checks), source_sha256=source_hashes)
        return report
    complete = summary is not None
    schema_verdict = "FAIL" if complete else "INCONCLUSIVE"
    check(checks, "jsonl_schema", schema_verdict if bad_schedule or bad_entities or bad_events else "PASS",
          "Malformed JSONL records are counted without copying raw lines.", malformed_schedule=bad_schedule, malformed_entities=bad_entities, malformed_events=bad_events)
    plan_hash = source_hashes["manifest.json"]
    manifest_checksum = manifest_path.with_name("manifest.sha256")
    checksum_ok = manifest_checksum.is_file() and manifest_checksum.read_text().strip() == plan_hash
    hash_ok = checksum_ok and manifest.get("request_schedule_sha256") == source_hashes["requests.jsonl"] and manifest.get("entities_sha256") == source_hashes["entities.jsonl"] and config.get("manifest_sha256") == plan_hash and config.get("request_schedule_sha256") == source_hashes["requests.jsonl"]
    check(checks, "frozen_input_hashes", "PASS" if hash_ok else "FAIL", "Manifest checksum, frozen schedule/entities and executed run configuration must agree byte-for-byte.")
    if summary is not None:
        check(checks, "event_digest", "PASS" if summary.get("events_sha256") == source_hashes["events.jsonl"] else "FAIL", "The summary must bind the complete append-only event journal.")
    else:
        check(checks, "completed_summary", "INCONCLUSIVE", "A missing summary indicates incomplete evidence; no complete-wave claim is made.")
    n = manifest.get("request_count")
    start, cutoff, deadline = (config.get(key) for key in ("start_mono_ns", "cutoff_mono_ns", "deadline_mono_ns"))
    primary_start, primary_end, duration = (manifest.get(key) for key in ("primary_start_s", "primary_end_s", "duration_s"))
    dimensions_ok = type(n) is int and n > 0 and len(scheduled) == n and type(manifest.get("seed")) is int and finite(manifest.get("rate_rps")) and manifest["rate_rps"] > 0 and all(type(value) is int and value > 0 for value in (start, cutoff, deadline)) and start < cutoff <= deadline and all(finite(value) for value in (primary_start, primary_end, duration)) and 0 <= primary_start < primary_end <= duration
    check(checks, "time_and_count_schema", "PASS" if dimensions_ok else "FAIL", "Frozen request count, monotonic boundaries and primary interval must be valid.")
    if not dimensions_ok:
        report.update(audit_verdict=verdict(checks), source_sha256=source_hashes)
        return report
    begin_ns, end_ns = start + round(primary_start * 1e9), start + round(primary_end * 1e9)
    span = primary_end - primary_start
    ids = [row.get("request_id") for row in scheduled]
    ids_ok = all(isinstance(value, str) and value for value in ids) and len(ids) == len(set(ids))
    scheduled_ok = ids_ok and all(isinstance(row.get("entity_id"), str) and finite(row.get("planned_offset_s")) and 0 <= row["planned_offset_s"] < duration
        and type(row.get("in_primary")) is bool and row["in_primary"] == (primary_start <= row["planned_offset_s"] < primary_end)
        and digest_string(row.get("prompt_sha256")) and digest_string(row.get("payload_sha256"))
        and isinstance(row.get("image_sha256"), list) and row["image_sha256"] and all(digest_string(value) for value in row["image_sha256"])
        for row in scheduled)
    scheduled_ok = scheduled_ok and all(a["planned_offset_s"] <= b["planned_offset_s"] for a, b in zip(scheduled, scheduled[1:]))
    check(checks, "frozen_request_schedule", "PASS" if scheduled_ok else "FAIL", "Requests need unique stable IDs, ordered bounded arrivals, typed primary membership and input/payload digests.")
    if not scheduled_ok:
        report.update(audit_verdict=verdict(checks), source_sha256=source_hashes)
        return report
    requests = {row["request_id"]: row for row in scheduled}
    entity_map = {row.get("entity_id"): row for row in entities if isinstance(row.get("entity_id"), str)}
    entity_ok = len(entity_map) == len(entities) == manifest.get("cohort_count")
    for row in scheduled:
        entity = entity_map.get(row.get("entity_id"), {})
        images = entity.get("images", [])
        entity_ok &= isinstance(images, list) and all(isinstance(image, dict) for image in images) and entity.get("prompt_sha256") == row["prompt_sha256"] and entity.get("payload_sha256") == row["payload_sha256"] and [image.get("sha256") for image in images if isinstance(image, dict)] == row["image_sha256"]
    check(checks, "entity_schedule_binding", "PASS" if entity_ok else "FAIL", "Every scheduled prompt/image/payload digest must match its frozen entity.")
    groups = defaultdict(lambda: defaultdict(list))
    unknown_ids = bad_kind = 0
    for index, event in enumerate(events):
        request_id, kind = event.get("request_id"), event.get("event")
        if not isinstance(request_id, str) or request_id not in requests:
            unknown_ids += 1
            continue
        if kind not in {"dispatch", "first_token", "result", "not_dispatched"}:
            bad_kind += 1
            continue
        groups[request_id][kind].append((index, event))
    check(checks, "event_identity_schema", "FAIL" if unknown_ids or bad_kind else "PASS", "Journal events must name scheduled requests and known lifecycle stages.", unknown_request_events=unknown_ids, unknown_event_types=bad_kind)
    terminal_rows = {}
    missing = duplicate = lifecycle_errors = hash_errors = time_errors = metric_errors = usage_unknown = 0
    after_deadline = 0
    lateness, planned_ttfts, actual_ttfts, tpots, lengths = [], [], [], [], []
    derived = {}
    identity_fields = ("entity_id", "planned_offset_s", "in_primary", "prompt_sha256", "image_sha256", "payload_sha256")
    for request_id, request in requests.items():
        stages = groups.get(request_id, {})
        finals = stages.get("result", []) + stages.get("not_dispatched", [])
        dispatches, firsts = stages.get("dispatch", []), stages.get("first_token", [])
        if not finals:
            missing += 1
            continue
        if len(finals) != 1 or len(dispatches) > 1 or len(firsts) > 1:
            duplicate += 1
            continue
        terminal_index, terminal = finals[0]
        status = terminal.get("status")
        terminal_rows[request_id] = terminal
        if status not in STATUSES or (terminal["event"] == "not_dispatched") != (status == "not_dispatched"):
            lifecycle_errors += 1
        for _, event in dispatches + finals:
            if any(event.get(key) != request.get(key) for key in identity_fields):
                hash_errors += 1
        planned = start + round(request["planned_offset_s"] * 1e9)
        if terminal.get("planned_dispatch_mono_ns") != planned:
            time_errors += 1
        actual, first, last, done = (terminal.get(key) for key in ("actual_dispatch_mono_ns", "first_token_mono_ns", "last_token_mono_ns", "done_mono_ns"))
        if dispatches:
            dispatch_index, dispatch = dispatches[0]
            if terminal_index <= dispatch_index or status == "not_dispatched":
                lifecycle_errors += 1
            if dispatch.get("executed_payload_sha256") != request["payload_sha256"]:
                hash_errors += 1
            if dispatch.get("planned_dispatch_mono_ns") != planned or dispatch.get("actual_dispatch_mono_ns") != actual or type(actual) is not int:
                time_errors += 1
            if type(actual) is int:
                lateness.append((actual - planned) / 1e6)
                after_deadline += actual > deadline
        elif status not in {"unfinished", "not_dispatched"} or actual is not None:
            lifecycle_errors += 1
        if firsts:
            first_index, first_event = firsts[0]
            if not dispatches or not dispatches[0][0] < first_index < terminal_index or first_event.get("first_token_mono_ns") != first:
                lifecycle_errors += 1
        elif first is not None:
            lifecycle_errors += 1
        time_valid = type(actual) is int and type(done) is int and actual <= done
        if actual is not None and (not time_valid or actual < start):
            time_errors += 1
        if first is not None and (not time_valid or type(first) is not int or not actual <= first <= done):
            time_errors += 1
            time_valid = False
        if last is not None and (type(last) is not int or type(first) is not int or not first <= last <= done):
            time_errors += 1
        if time_valid:
            if summary is not None and type(summary.get("end_mono_ns")) is int and done > summary["end_mono_ns"]:
                time_errors += 1
            expected_e2e = (done - actual) / 1e6
            expected_ttft = (first - actual) / 1e6 if type(first) is int else None
            input_tokens, output_tokens = terminal.get("input_tokens"), terminal.get("output_tokens")
            known = type(input_tokens) is int and input_tokens >= 0 and type(output_tokens) is int and output_tokens >= 0
            if terminal.get("usage_known") is not known:
                metric_errors += 1
            expected_tpot = (done - first) / 1e6 / (output_tokens - 1) if type(first) is int and type(output_tokens) is int and output_tokens > 1 else None
            for key, expected in (("e2e_ms", expected_e2e), ("ttft_ms", expected_ttft), ("tpot_ms", expected_tpot)):
                recorded = terminal.get(key)
                if (expected is None and recorded is not None) or (expected is not None and not close(recorded, expected)):
                    metric_errors += 1
            if status == "success" and not known:
                usage_unknown += 1
            if status == "success":
                if expected_ttft is not None:
                    actual_ttfts.append(expected_ttft)
                    planned_ttfts.append((first - planned) / 1e6)
                if expected_tpot is not None:
                    tpots.append(expected_tpot)
                if known:
                    lengths.append((input_tokens, output_tokens))
                if terminal.get("http_status") != 200 or terminal.get("sse_done_marker") is not True or terminal.get("finish_reason") not in {"stop", "length"}:
                    lifecycle_errors += 1
            derived[request_id] = {"time_valid": True, "usage_known": known, "ttft_ms": expected_ttft,
                                   "tpot_ms": expected_tpot, "planned_ttft_ms": (first - planned) / 1e6 if type(first) is int else None,
                                   "done_mono_ns": done, "output_tokens": output_tokens}
        else:
            derived[request_id] = {"time_valid": False, "usage_known": False, "ttft_ms": None, "tpot_ms": None, "planned_ttft_ms": None, "done_mono_ns": None, "output_tokens": None}
    check(checks, "terminal_coverage", "FAIL" if complete and (missing or duplicate) else "INCONCLUSIVE" if missing or duplicate else "PASS", "Every frozen request needs exactly one terminal record; terminal omissions are never silently dropped.", scheduled=n, terminals=len(terminal_rows), missing=missing, duplicate_lifecycles=duplicate)
    check(checks, "lifecycle_consistency", "FAIL" if lifecycle_errors else "PASS", "Dispatch, first-token and terminal order/status must agree.", inconsistent_records=lifecycle_errors)
    check(checks, "executed_input_binding", "FAIL" if hash_errors else "PASS", "Executed payload bytes and copied frozen input fields must match the planned request.", mismatches=hash_errors)
    check(checks, "timestamp_consistency", "FAIL" if time_errors else "PASS", "All available monotonic lifecycle times and planned dispatch timestamps are reconciled.", inconsistent_records=time_errors)
    check(checks, "authorization_dispatch_boundary", "FAIL" if after_deadline else "PASS", "No request may begin after the frozen authorization deadline.", after_deadline_dispatches=after_deadline)
    check(checks, "latency_recomputation", "FAIL" if metric_errors else "PASS", "TTFT/E2E/TPOT are recomputed from monotonic timestamps and actual usage, never character or SSE-event counts.", mismatches=metric_errors, successful_requests_with_unknown_usage=usage_unknown)
    primary_ids = [request_id for request_id, row in requests.items() if row["in_primary"]]
    check(checks, "nonempty_primary_cohort", "PASS" if primary_ids else "INCONCLUSIVE", "An empty arrival cohort cannot establish a service or latency observation.", count=len(primary_ids))
    status_counts = Counter(terminal.get("status") for terminal in terminal_rows.values() if terminal.get("status") in STATUSES)
    primary_counts = Counter(terminal_rows[request_id].get("status") for request_id in primary_ids if request_id in terminal_rows)
    reference = manifest.get("reference_slo", {})
    slo_valid = all(finite(reference.get(key)) and reference[key] > 0 for key in ("ttft_ms", "tpot_ms"))
    violations = planned_violations = 0
    for request_id in primary_ids:
        row, values = terminal_rows.get(request_id, {}), derived.get(request_id, {})
        usable = row.get("status") == "success" and values.get("time_valid") and values.get("usage_known") and values.get("ttft_ms") is not None and values.get("tpot_ms") is not None
        ok = slo_valid and usable and values["ttft_ms"] <= reference["ttft_ms"] and values["tpot_ms"] <= reference["tpot_ms"]
        planned_ok = slo_valid and usable and values["planned_ttft_ms"] <= reference["ttft_ms"] and values["tpot_ms"] <= reference["tpot_ms"]
        violations += not ok
        planned_violations += not planned_ok
    end_observed = summary.get("end_mono_ns") if summary else None
    reached = type(end_observed) is int and end_observed >= end_ns
    all_dispatched = cutoff >= end_ns and all(type(terminal_rows.get(request_id, {}).get("actual_dispatch_mono_ns")) is int for request_id in primary_ids)
    fully_observed = reached and all_dispatched
    completion_count = sum(row.get("status") == "success" and type(row.get("done_mono_ns")) is int and begin_ns <= row["done_mono_ns"] < end_ns for row in terminal_rows.values())
    arrival_success = sum(terminal_rows.get(request_id, {}).get("status") == "success" for request_id in primary_ids)
    observed = {"terminal_request_count": len(terminal_rows), "status_counts": dict(status_counts),
                "primary_arrival_count": len(primary_ids), "primary_arrival_status_counts": dict(primary_counts),
                "observation_reached_measurement_end": reached, "primary_arrivals_fully_dispatched": all_dispatched,
                "measurement_window_fully_observed": fully_observed, "completion_window_count": completion_count,
                "completion_window_throughput_rps": completion_count / span if fully_observed else None,
                "primary_arrival_completed_per_window_second": arrival_success / span,
                "primary_arrival_slo_violations": violations,
                "primary_arrival_slo_violation_fraction": violations / len(primary_ids) if primary_ids else None}
    mismatches = []
    if summary is not None:
        for key, expected in observed.items():
            actual = summary.get(key)
            equal = status_counter_equal(actual, expected) if isinstance(expected, dict) else close(actual, expected) if type(expected) in (int, float) else actual == expected
            if not equal:
                mismatches.append(key)
        if summary.get("measurement_start_mono_ns") != begin_ns or summary.get("measurement_end_mono_ns") != end_ns:
            mismatches.append("measurement_boundaries")
        check(checks, "independent_summary_reconciliation", "FAIL" if mismatches else "PASS", "Summary fields must match independently derived lifecycle accounting and the two distinct throughput denominators.", mismatched_fields=mismatches)
    check(checks, "full_primary_wave", "PASS" if fully_observed else "INCONCLUSIVE", "Reaching the end while draining does not replace dispatching the complete planned primary cohort.", observation_reached_end=reached, planned_primary_all_dispatched=all_dispatched)
    cache_report = None
    telemetry_report = None
    if pool_dir is not None:
        try:
            pool_status_path = pool_dir / "runner-status.json"
            pool_status = json_file(pool_status_path)
            source_hashes["runner-status.json"] = digest(pool_status_path)
            if pool_status.get("manifest_sha256") != plan_hash:
                check(checks, "pool_manifest_binding", "FAIL", "The service pool must name the same frozen manifest as its client.")
            else:
                check(checks, "pool_manifest_binding", "PASS", "The service pool and client name the same frozen manifest.")
            telemetry_path = pool_dir / "metrics.jsonl"
            telemetry_report = audit_metrics(telemetry_path, pool_status, begin_ns / 1e9, end_ns / 1e9, checks)
            if telemetry_path.is_file():
                source_hashes["metrics.jsonl"] = digest(telemetry_path)
            pd = telemetry_report.get("pool", {}).get("pd", {})
            if pd:
                bounded = pd["completed_delta_lower_bound"] <= completion_count <= pd["completed_delta_upper_bound"]
                check(checks, "client_worker_completion_reconciliation", "PASS" if bounded and pd["counter_endpoint_bounds_qualified"] else "INCONCLUSIVE", "Exact client counts use conservative counter bounds when scrape start/end intervals are recorded; otherwise point-timestamp estimates remain inconclusive. Abort/error series are excluded.", client_count=completion_count, counter_bounds=[pd["completed_delta_lower_bound"], pd["completed_delta_upper_bound"]])
            cleanup_ok = pool_status.get("children_reaped") is True and pool_status.get("ec_directory_removed") is True
            check(checks, "pool_cleanup", "PASS" if cleanup_ok else "INCONCLUSIVE", "The runner must retain explicit task-child and EC-directory cleanup status.", children_reaped=pool_status.get("children_reaped") is True, ec_directory_removed=pool_status.get("ec_directory_removed") is True)
            if not cache_paths:
                cache_paths = sorted(pool_dir.glob("ec-audit-*.jsonl"))
        except (ValueError, TypeError, OSError):
            check(checks, "worker_telemetry_scope", "FAIL", "Supplied service-pool status or telemetry cannot be audited.")
    else:
        check(checks, "worker_telemetry_scope", "INCONCLUSIVE", "No service-pool directory supplied; worker counters, queue telemetry and cleanup are unverified.")
    if cache_paths and type(end_observed) is int:
        try:
            cache_report = audit_cache(cache_paths, requests, terminal_rows, start, end_observed, begin_ns, end_ns)
            checks.extend(cache_report["checks"])
            source_hashes.update(cache_report["source_sha256"])
        except (ValueError, TypeError, OSError):
            check(checks, "server_cache_qualification", "FAIL", "Supplied server-cache event files cannot be read or audited.")
    else:
        check(checks, "server_cache_qualification", "INCONCLUSIVE", "Client IDs and payload hashes alone do not prove cold EC/resident caches or actual visual execution. Server-side events are required.")
    maximum_output = manifest.get("generation", {}).get("max_tokens")
    fixed_output = manifest.get("generation", {}).get("ignore_eos") is True and type(maximum_output) is int
    unequal_output = sum(output != maximum_output for _, output in lengths) if fixed_output else None
    check(checks, "fixed_output_budget", "FAIL" if fixed_output and unequal_output else "INCONCLUSIVE" if not fixed_output or usage_unknown else "PASS", "When the frozen generation contract ignores EOS, successful known-usage requests must produce the declared output budget.", known_usage_successes=len(lengths), successes_with_unknown_usage=usage_unknown, unequal_output_budget=unequal_output)
    report.update(audit_verdict=verdict(checks), source_sha256=source_hashes,
                  request_schedule_sha256=manifest.get("request_schedule_sha256"), entities_sha256=manifest.get("entities_sha256"),
                  seed=manifest.get("seed"), planned_rate_rps=manifest.get("rate_rps"), primary_window_s=span,
                  independently_recomputed=observed,
                  reference_slo_observation={"limits_ms": {key: reference.get(key) for key in ("ttft_ms", "tpot_ms")},
                    "actual_dispatch_joint_violations": violations, "planned_arrival_joint_violations": planned_violations,
                    "primary_requests": len(primary_ids), "note": "Failures, timeouts, unfinished/not-dispatched requests and unknown usage remain violations; this reference is not a scientific victory gate."},
                  timing_ms={"dispatch_lateness": latency_distribution(lateness), "completed_actual_dispatch_ttft": latency_distribution(actual_ttfts),
                             "completed_planned_arrival_ttft": latency_distribution(planned_ttfts), "completed_tpot": latency_distribution(tpots)},
                  length_observation={"known_usage_successes": len(lengths), "input_output_sequence_sha256": vector_digest(lengths),
                                      "minimum_output_tokens": min((output for _, output in lengths), default=None),
                                      "maximum_output_tokens": max((output for _, output in lengths), default=None)},
                  server_cache=cache_report, worker_telemetry=telemetry_report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache-events", type=Path, action="append", help="Actual EPD stage/time_ns scheduler/visual-forward JSONL; repeat for per-worker files.")
    parser.add_argument("--pool-dir", type=Path, help="Service-pool directory containing runner-status.json, metrics.jsonl and optional ec-audit-*.jsonl.")
    args = parser.parse_args(argv)
    report = audit(args.run_dir, args.manifest, args.cache_events, args.pool_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"audit_verdict": report["audit_verdict"], "campaign_verdict": "INCONCLUSIVE", "checks": len(report["checks"])}))
    return 1 if report["audit_verdict"] == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
