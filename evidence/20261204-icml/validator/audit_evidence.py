"""Independent, read-only audit of native EPD benchmark evidence.

This checks evidence consistency, not scientific novelty or campaign acceptance.
Inputs are never changed. Reports intentionally omit commands, paths, labels,
generated text, private identities, and raw error messages.
"""

from __future__ import annotations

import argparse
import ast
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from statistics import fmean, median
import sys

VERSION = "1.0.4"
SUCCESS_REASONS = {"stop", "length"}
COUNTERS = {
    "vllm:request_success_total", "vllm:mm_cache_queries_total",
    "vllm:mm_cache_hits_total", "vllm:num_preemptions_total",
}
GAUGES = {"vllm:num_requests_running", "vllm:num_requests_waiting"}
METRIC = re.compile(r"^([A-Za-z_:][A-Za-z0-9_:]*)(\{.*\})?\s+([^\s]+)(?:\s+\d+)?$")
LABEL = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"')


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    stream = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            stream.update(block)
    return stream.hexdigest()


def vector_digest(values):
    return sha256(json.dumps(values, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def numeric_or_none(value):
    return value if finite(value) else None


def bucket_signature(raw):
    """Retain only dimension/probability metadata, never arbitrary source text."""
    try:
        data = ast.literal_eval(raw) if isinstance(raw, str) else raw
    except (ValueError, SyntaxError):
        return None
    if not isinstance(data, dict):
        return None
    if not all(isinstance(key, tuple) and len(key) == 3 and all(type(x) is int and x > 0 for x in key)
               and finite(value) and 0 <= value <= 1 for key, value in data.items()):
        return None
    return [list(key) + [value] for key, value in sorted(data.items())]


def quantile(values, q):
    if not values:
        return None
    values = sorted(values)
    position = (len(values) - 1) * q
    left = int(position)
    return values[left] + (values[min(left + 1, len(values) - 1)] - values[left]) * (position - left)


def check(items, identifier, verdict, detail, **observed):
    items.append({"id": identifier, "verdict": verdict, "detail": detail, "observed": observed})


def verdict(items):
    if any(item["verdict"] == "FAIL" for item in items):
        return "FAIL"
    if any(item["verdict"] == "INCONCLUSIVE" for item in items):
        return "INCONCLUSIVE"
    return "PASS"


def close(left, right):
    return finite(left) and finite(right) and math.isclose(left, right, rel_tol=1e-7, abs_tol=1e-6)


def parse_metric(line):
    match = METRIC.fullmatch(line)
    if not match:
        return None
    name, raw_labels, raw_value = match.groups()
    if name not in COUNTERS | GAUGES:
        return None
    try:
        value = float(raw_value)
    except ValueError:
        return None
    labels = dict(LABEL.findall(raw_labels or ""))
    return name, tuple(sorted(labels.items())), value


def interpolate(samples, when):
    for left, right in zip(samples, samples[1:]):
        if left[0] <= when <= right[0] and left[0] < right[0]:
            fraction = (when - left[0]) / (right[0] - left[0])
            value = left[1] + fraction * (right[1] - left[1])
            return value, left[1], right[1]
    return None


def slope(samples):
    if len(samples) < 2:
        return None
    offset = samples[0][0]
    xs = [time - offset for time, _ in samples]
    ys = [value for _, value in samples]
    xm, ym = fmean(xs), fmean(ys)
    denominator = sum((x - xm) ** 2 for x in xs)
    return sum((x - xm) * (y - ym) for x, y in zip(xs, ys)) / denominator if denominator else None


def audit_metrics(path, config, begin, end, checks):
    if not path.is_file():
        check(checks, "telemetry_present", "INCONCLUSIVE", "Worker telemetry is absent.")
        return {}
    per_port = defaultdict(list)
    observation_intervals = defaultdict(list)
    host_load = []
    resets = invalid = scrape_errors = duplicates = incomplete_snapshots = 0
    series_last = {}
    series_seen = defaultdict(set)
    with path.open(encoding="utf-8-sig") as handle:
        for number, raw in enumerate(handle, 1):
            try:
                record = json.loads(raw)
                if not isinstance(record, dict):
                    raise ValueError
                if record.get("kind") == "host_load":
                    stamp, values = record.get("monotonic_ns"), record.get("load_average")
                    if not finite(stamp) or not isinstance(values, list) or len(values) != 3 or not all(finite(value) and value >= 0 for value in values):
                        raise ValueError
                    host_load.append((stamp / 1e9, values))
                    continue
                stamp, port = record["monotonic_ns"], record["port"]
                if not finite(stamp) or type(port) is not int or not isinstance(record.get("metrics"), list):
                    raise ValueError
                scrape_end = record.get("scrape_end_mono_ns")
                if scrape_end is not None and (not finite(scrape_end) or scrape_end < stamp):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                invalid += 1
                continue
            if record.get("error") or record.get("metrics_error"):
                scrape_errors += 1
            values = defaultdict(float)
            keys_in_sample = set()
            for raw_metric in record["metrics"]:
                if not isinstance(raw_metric, str):
                    invalid += 1
                    continue
                parsed = parse_metric(raw_metric)
                if parsed is None:
                    continue
                name, labels, value = parsed
                if not finite(value) or value < 0:
                    invalid += 1
                    continue
                key = (port, name, labels)
                if key in keys_in_sample:
                    duplicates += 1
                keys_in_sample.add(key)
                series_seen[port].add((name, labels))
                if name in COUNTERS and key in series_last and value < series_last[key] - 1e-9:
                    resets += 1
                if name in COUNTERS:
                    series_last[key] = value
                if name == "vllm:request_success_total":
                    if dict(labels).get("finished_reason") in SUCCESS_REASONS:
                        values["success"] += value
                elif name == "vllm:num_requests_waiting":
                    values["waiting"] += value
                elif name == "vllm:num_requests_running":
                    values["running"] += value
                else:
                    values[name] += value
            if not {"success", "waiting", "running"} <= set(values):
                incomplete_snapshots += 1
            per_port[port].append((stamp / 1e9, dict(values)))
            if "success" in values:
                observation_intervals[port].append((stamp / 1e9, scrape_end / 1e9 if scrape_end is not None else None, values["success"]))
    nonmonotone = sum(
        right[0] <= left[0]
        for records in per_port.values() for left, right in zip(records, records[1:])
    )
    check(checks, "telemetry_schema", "FAIL" if invalid or duplicates or nonmonotone or incomplete_snapshots else "PASS",
          "Required numeric series and per-worker timestamps are checked without sorting away resets.",
          invalid_records_or_values=invalid, duplicate_series=duplicates, nonmonotone_timestamps=nonmonotone, incomplete_snapshots=incomplete_snapshots)
    check(checks, "counter_resets", "FAIL" if resets else "PASS", "Every selected counter series is checked in capture order.", resets=resets)
    check(checks, "scrape_errors", "INCONCLUSIVE" if scrape_errors else "PASS", "Raw scrape error text is not copied into the report.", count=scrape_errors)
    encoders, pd = config.get("encoders"), config.get("pd")
    base_port = config.get("base_port")
    if not all(type(x) is int for x in (encoders, pd, base_port)) or min(encoders, pd) < 1:
        check(checks, "worker_roles", "INCONCLUSIVE", "Need encoders, pd and base_port to assign worker roles.")
        return {"workers_observed": len(per_port)}
    expected_ports = list(range(base_port + 1, base_port + encoders + pd + 1))
    check(checks, "worker_coverage", "PASS" if set(per_port) == set(expected_ports) else "FAIL",
          "Observed workers must match the declared role counts.", expected=encoders + pd, observed=len(per_port))
    workers = []
    deltas = {"encoder": [], "pd": []}
    coverage = True
    counter_bounds_qualified = True
    missing_series = 0
    for ordinal, port in enumerate(expected_ports):
        samples = per_port.get(port, [])
        role = "encoder" if ordinal < encoders else "pd"
        for name in ("vllm:request_success_total", "vllm:num_requests_waiting", "vllm:num_requests_running"):
            if not any(series_name == name for series_name, _ in series_seen[port]):
                missing_series += 1
        success = [(time, values["success"]) for time, values in samples if "success" in values]
        left, right = interpolate(success, begin), interpolate(success, end)
        interval_bounds = []
        for endpoint in (begin, end):
            before = [value for _, finish, value in observation_intervals[port] if finish is not None and finish <= endpoint]
            after = [value for start, finish, value in observation_intervals[port] if finish is not None and start >= endpoint]
            interval_bounds.append((max(before), min(after)) if before and after else None)
        worker_bounds_qualified = all(bound is not None for bound in interval_bounds)
        counter_bounds_qualified &= worker_bounds_qualified
        middle = [(time, values["waiting"]) for time, values in samples if begin <= time <= end and "waiting" in values]
        running = [values["running"] for time, values in samples if begin <= time <= end and "running" in values]
        gaps = [b[0] - a[0] for a, b in zip(samples, samples[1:])]
        worker = {"worker_ordinal": ordinal, "role": role, "snapshots": len(samples),
                  "scrape_gap_median_s": median(gaps) if gaps else None,
                  "scrape_gap_max_s": max(gaps) if gaps else None,
                  "queue_peak": max((value for _, value in middle), default=None),
                  "queue_slope_requests_per_s": slope(middle),
                  "queue_first": middle[0][1] if middle else None,
                  "queue_last": middle[-1][1] if middle else None,
                  "running_mean": fmean(running) if running else None,
                  "running_peak": max(running) if running else None}
        worker["counter_endpoint_bounds_qualified"] = worker_bounds_qualified
        if left is None or right is None or len(middle) < 3:
            coverage = False
            worker["interval_covered"] = False
        else:
            delta = right[0] - left[0]
            lower, upper = right[1] - left[2], right[2] - left[1]
            if worker_bounds_qualified:
                lower = max(0., interval_bounds[1][0] - interval_bounds[0][1])
                upper = interval_bounds[1][1] - interval_bounds[0][0]
            worker.update(interval_covered=True, completed_delta_interpolated=delta,
                          completed_delta_lower_bound=lower, completed_delta_upper_bound=upper,
                          completion_rate_rps=delta / (end - begin))
            deltas[role].append((delta, lower, upper))
        workers.append(worker)
    check(checks, "telemetry_series", "FAIL" if missing_series else "PASS", "Success, waiting and running series must actually be captured.", missing_required_series=missing_series)
    check(checks, "telemetry_window_coverage", "PASS" if coverage else "INCONCLUSIVE", "Counters must bracket both endpoints; queue telemetry needs at least three in-window samples.")
    check(checks, "counter_observation_intervals", "PASS" if counter_bounds_qualified else "INCONCLUSIVE", "Strict endpoint bounds require both HTTP scrape start and end; a timestamp taken before GET alone leaves observation time uncertain.")
    pool = {}
    if coverage and not resets and not invalid and not incomplete_snapshots and not missing_series:
        for role, rows in deltas.items():
            pool[role] = {
                "completion_rate_rps": sum(row[0] for row in rows) / (end - begin),
                "completed_delta_lower_bound": sum(row[1] for row in rows),
                "completed_delta_upper_bound": sum(row[2] for row in rows),
                "counter_endpoint_bounds_qualified": counter_bounds_qualified,
            }
    middle_load = [values for time, values in host_load if begin <= time <= end]
    return {"workers": workers, "pool": pool,
            "host_load": {"in_window_samples": len(middle_load), "mean_1_5_15_min": [fmean(row[i] for row in middle_load) for i in range(3)] if middle_load else None},
            "cache_note": "mm_cache counters do not establish encoder-output EC or resident-cache misses."}


def audit_request_records(path, n, requirements, checks):
    if not path.is_file():
        check(checks, "request_identity", "INCONCLUSIVE", "Native benchmark arrays lack request IDs, image digests and intended arrival offsets; index-level comparison cannot prove request identity.")
        check(checks, "cache_qualification", "INCONCLUSIVE", "No per-request EC/resident-cache and actual visual-forward evidence is available.")
        return {}
    rows = []
    malformed = 0
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError
            rows.append(row)
        except (ValueError, TypeError):
            malformed += 1
    identity_fields = ("request_id", "input_sha256", "intended_arrival_offset_s")
    complete = len(rows) == n and all(all(key in row for key in identity_fields) for row in rows)
    ids = [row.get("request_id") for row in rows]
    unique = all(isinstance(value, str) and value for value in ids) and len(ids) == len(set(ids))
    offsets = [row.get("intended_arrival_offset_s") for row in rows]
    shapes_ok = all(finite(value) and value >= 0 for value in offsets)
    digests_ok = all(isinstance(row.get("input_sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", row["input_sha256"]) for row in rows)
    identity_ok = complete and unique and shapes_ok and digests_ok and not malformed
    check(checks, "request_identity", "PASS" if identity_ok else "FAIL", "Canonical per-request records bind input bytes and intended arrivals without publishing IDs or content.", rows=len(rows), malformed_rows=malformed, distinct_request_ids=len(set(value for value in ids if isinstance(value, str))))
    cache_fields = ("visual_forwards", "visual_items", "ec_hit", "resident_hit")
    cache_complete = complete and all(all(key in row for key in cache_fields) for row in rows)
    cache_types = cache_complete and all(
        type(row["visual_forwards"]) is int and row["visual_forwards"] >= 0
        and type(row["visual_items"]) is int and row["visual_items"] >= 0
        and type(row["ec_hit"]) is bool and type(row["resident_hit"]) is bool for row in rows
    )
    result = {}
    if identity_ok:
        canonical = [[row[key] for key in identity_fields] for row in rows]
        result["identity_sequence_sha256"] = vector_digest(canonical)
    if cache_types:
        totals = {"visual_forwards": sum(row["visual_forwards"] for row in rows),
                  "visual_items": sum(row["visual_items"] for row in rows),
                  "ec_hits": sum(row["ec_hit"] for row in rows),
                  "resident_hits": sum(row["resident_hit"] for row in rows)}
        result["cache_totals"] = totals
        cold_ok = totals["ec_hits"] == totals["resident_hits"] == 0 and totals["visual_items"] > 0 and totals["visual_forwards"] > 0
        expected_cold = requirements.get("expected_cache") == "cold"
        check(checks, "cache_qualification", "PASS" if cold_ok or not expected_cold else "FAIL", "Cold qualification requires actual visual work and zero EC/resident hits; forward-call count need not equal image count when batching is enabled.", **totals, expected_cache=requirements.get("expected_cache", "unspecified"))
    else:
        check(checks, "cache_qualification", "INCONCLUSIVE", "Canonical request records do not contain complete typed cache/visual-work observations.")
    return result


def audit_wave(directory, requirements, wave_label=None):
    checks = []
    source_files = [directory / name for name in ("wave.json", "wave-window.json", "run-config.json", "wave-metrics.jsonl")]
    report = {"wave": wave_label or directory.name, "checks": checks,
              "source_sha256": {path.name: digest(path) for path in source_files if path.is_file()}}
    try:
        wave, window, config = (read_json(path) for path in source_files[:3])
        if not all(isinstance(item, dict) for item in (wave, window, config)):
            raise ValueError
    except (ValueError, OSError, TypeError):
        check(checks, "input_schema", "FAIL", "Missing or malformed native JSON inputs.")
        report["audit_verdict"] = verdict(checks)
        return report
    n, completed, failed = (wave.get(name) for name in ("num_prompts", "completed", "failed"))
    counts_ok = all(type(value) is int and value >= 0 for value in (n, completed, failed)) and n > 0 and completed + failed <= n
    check(checks, "failure_accounting", "PASS" if counts_ok else "FAIL", "Offered requests partition into completed, failed and unfinished.", offered=numeric_or_none(n), completed=numeric_or_none(completed), failed=numeric_or_none(failed), unfinished=n - completed - failed if counts_ok else None)
    required_arrays = ("input_lens", "output_lens", "ttfts", "latencies", "start_times", "errors", "itls")
    arrays_ok = counts_ok and all(isinstance(wave.get(name), list) and len(wave[name]) == n for name in required_arrays)
    check(checks, "per_request_arrays", "PASS" if arrays_ok else "FAIL", "All required request-indexed arrays must match the offered cohort.", array_lengths={name: len(wave[name]) if isinstance(wave.get(name), list) else None for name in required_arrays})
    if not arrays_ok:
        report["audit_verdict"] = verdict(checks)
        return report
    numeric_ok = all(type(value) is int and value >= 0 for name in ("input_lens", "output_lens") for value in wave[name])
    numeric_ok &= all(finite(value) and value >= 0 for name in ("ttfts", "latencies", "start_times") for value in wave[name])
    numeric_ok &= all(isinstance(row, list) and all(finite(value) and value >= 0 for value in row) for row in wave["itls"])
    errors_ok = all(isinstance(value, str) or value is None for value in wave["errors"])
    check(checks, "request_value_types", "PASS" if numeric_ok and errors_ok else "FAIL", "Lengths, timestamps and durations must be finite, typed and nonnegative.")
    if not numeric_ok or not errors_ok:
        report["audit_verdict"] = verdict(checks)
        return report
    success = [not error and output > 0 and elapsed > 0 for error, output, elapsed in zip(wave["errors"], wave["output_lens"], wave["latencies"])]
    observed_failures = sum(bool(value) for value in wave["errors"])
    inferred_completed = sum(success)
    check(checks, "request_outcome_reconciliation", "PASS" if observed_failures == failed and inferred_completed == completed else "INCONCLUSIVE",
          "Legacy arrays have no explicit success flag: nonempty output plus positive elapsed time is checked against the reported totals.", nonempty_errors=observed_failures, inferable_completed=inferred_completed, reported_completed=completed, reported_failed=failed)
    valid_times = all(not ok or (0 <= ttft <= elapsed) for ok, ttft, elapsed in zip(success, wave["ttfts"], wave["latencies"]))
    starts = wave["start_times"]
    ordered = all(left <= right for left, right in zip(starts, starts[1:]))
    begin_ns, end_ns = window.get("begin_ns"), window.get("end_ns")
    window_ok = finite(begin_ns) and finite(end_ns) and begin_ns < end_ns
    bounded = window_ok and all(begin_ns / 1e9 <= start <= end_ns / 1e9 for start in starts)
    check(checks, "request_time_consistency", "PASS" if valid_times and ordered and bounded else "FAIL", "TTFT cannot exceed E2E latency; arrivals must be ordered and lie inside the runner window.", ordered_arrivals=ordered, arrivals_in_runner_window=bounded)
    if not valid_times or not window_ok or not bounded:
        report["audit_verdict"] = verdict(checks)
        return report
    first, last = min(starts), max(starts)
    arrival_span = last - first
    check(checks, "arrival_span", "PASS" if arrival_span > 0 else "FAIL", "A rate denominator requires a positive actual arrival span.", actual_arrival_span_s=arrival_span, nominal_offered_s=numeric_or_none(window.get("offered_seconds")), runner_window_s=(end_ns - begin_ns) / 1e9)
    if arrival_span <= 0:
        report["audit_verdict"] = verdict(checks)
        return report
    min_span = requirements.get("min_arrival_span_s")
    if min_span is not None:
        check(checks, "required_arrival_span", "PASS" if arrival_span >= min_span else "FAIL", "The duration requirement is supplied by this campaign, not inferred from the observed result.", required_s=min_span, observed_s=arrival_span)
    duration = wave.get("duration")
    throughput = completed / duration if finite(duration) and duration > 0 else None
    check(checks, "reported_throughput_denominator", "PASS" if close(wave.get("request_throughput"), throughput) else "FAIL", "Native request_throughput is completed divided by the benchmark duration, including drain; it is not a steady-state capacity estimate.", reported_rps=numeric_or_none(wave.get("request_throughput")), recomputed_rps=throughput, benchmark_duration_s=numeric_or_none(duration))
    central = requirements.get("central_fraction", [0.2, 0.8])
    if not isinstance(central, list) or len(central) != 2 or not all(finite(x) for x in central) or not 0 <= central[0] < central[1] <= 1:
        check(checks, "audit_window_definition", "FAIL", "central_fraction must be a two-element increasing subinterval of [0,1].")
        report["audit_verdict"] = verdict(checks)
        return report
    audit_begin, audit_end = (first + fraction * arrival_span for fraction in central)
    endpoints = [start + elapsed for start, elapsed in zip(starts, wave["latencies"])]
    completion_bounds = all(not ok or endpoint <= end_ns / 1e9 + 1e-6 for ok, endpoint in zip(success, endpoints))
    check(checks, "completed_request_capture_bounds", "PASS" if completion_bounds else "FAIL", "A request reported completed must finish before the runner capture closes.")
    central_completed = sum(ok and audit_begin <= end < audit_end for ok, end in zip(success, endpoints))
    by_runner_end = sum(ok and end <= end_ns / 1e9 for ok, end in zip(success, endpoints))
    client_rate = central_completed / (audit_end - audit_begin)
    telemetry = audit_metrics(source_files[3], config, audit_begin, audit_end, checks)
    observed_pd = telemetry.get("pool", {}).get("pd", {})
    if observed_pd:
        counter_covered = observed_pd["completed_delta_lower_bound"] <= central_completed <= observed_pd["completed_delta_upper_bound"]
        check(checks, "client_counter_reconciliation", "PASS" if counter_covered and observed_pd["counter_endpoint_bounds_qualified"] else "INCONCLUSIVE", "Exact client counts are compared with conservative counter bounds only when HTTP scrape intervals are recorded; other bounds remain point-timestamp estimates.", client_completions=central_completed, counter_delta_bounds=[observed_pd["completed_delta_lower_bound"], observed_pd["completed_delta_upper_bound"]], difference_rps=client_rate - observed_pd["completion_rate_rps"])
    lengths = {}
    for key in ("input_lens", "output_lens"):
        values = wave[key]
        lengths[key] = {"minimum": min(values), "maximum": max(values), "mean": fmean(values), "sequence_sha256": vector_digest(values)}
    for field, array in (("total_input_tokens", "input_lens"), ("total_output_tokens", "output_lens")):
        recomputed = sum(value for ok, value in zip(success, wave[array]) if ok)
        check(checks, field, "PASS" if wave.get(field) == recomputed else "FAIL", "Reported token totals are recomputed from inferable successful requests.", reported=numeric_or_none(wave.get(field)), recomputed=recomputed)
    requested = window.get("output_len")
    ratio = window.get("range_ratio")
    if finite(requested) and finite(ratio) and 0 <= ratio < 1:
        lo, hi = math.floor(requested * (1 - ratio)), math.ceil(requested * (1 + ratio))
        within = all(not ok or lo <= value <= hi for ok, value in zip(success, wave["output_lens"]))
        check(checks, "requested_output_range", "PASS" if within else "INCONCLUSIVE", "Output lengths are checked against the declared random-length envelope; an early stop needs explicit finish-reason evidence.", requested_center=requested, declared_range=[lo, hi], observations_within_range=within)
    ttfts = [value * 1000 for ok, value in zip(success, wave["ttfts"]) if ok]
    tpots = [(elapsed - ttft) * 1000 / (tokens - 1) for ok, elapsed, ttft, tokens in zip(success, wave["latencies"], wave["ttfts"], wave["output_lens"]) if ok and tokens > 1]
    latency = {"recomputed_p90_ttft_ms": quantile(ttfts, .9), "recomputed_p99_ttft_ms": quantile(ttfts, .99), "recomputed_p90_tpot_ms": quantile(tpots, .9), "recomputed_p99_tpot_ms": quantile(tpots, .99), "tpot_inferable_requests": len(tpots)}
    check(checks, "reported_latency_quantiles", "PASS" if close(wave.get("p90_ttft_ms"), latency["recomputed_p90_ttft_ms"]) and close(wave.get("p90_tpot_ms"), latency["recomputed_p90_tpot_ms"]) else "INCONCLUSIVE", "Completed-request p90 values are independently recomputed with linear interpolation; ITL event count is not assumed to equal token count minus one.")
    slo = requirements.get("slo", {})
    if all(finite(slo.get(key)) and slo[key] > 0 for key in ("ttft_ms", "tpot_ms")):
        bad_ttft = bad_tpot = bad_joint = 0
        for ok, elapsed, ttft, tokens in zip(success, wave["latencies"], wave["ttfts"], wave["output_lens"]):
            a = not ok or ttft * 1000 > slo["ttft_ms"]
            b = not ok or tokens <= 1 or (elapsed - ttft) * 1000 / (tokens - 1) > slo["tpot_ms"]
            bad_ttft += a
            bad_tpot += b
            bad_joint += a or b
        latency["all_request_slo_observation"] = {"cohort_requests": n, "ttft_violation_count": bad_ttft, "tpot_violation_count": bad_tpot, "joint_violation_count": bad_joint, "ttft_violation_fraction": bad_ttft / n, "tpot_violation_fraction": bad_tpot / n, "joint_violation_fraction": bad_joint / n, "limits_ms": slo, "note": "Failed, unfinished and undefined TPOT requests are conservatively counted as violations. Finite-wave compliance is not a stationary guarantee."}
    else:
        check(checks, "slo_scope", "INCONCLUSIVE", "No prospectively supplied TTFT/TPOT limits; no service SLO verdict is inferred.")
    records_name = requirements.get("request_records_name", "audit-requests.jsonl")
    if not isinstance(records_name, str) or Path(records_name).name != records_name:
        check(checks, "request_records_location", "FAIL", "Canonical request records must be a basename inside the wave directory.")
        records = {}
    else:
        records_path = directory / records_name
        records = audit_request_records(records_path, n, requirements, checks)
        if records_path.is_file():
            report["source_sha256"][records_name] = digest(records_path)
    report.update(
        audit_verdict=verdict(checks), execution_status="completed" if completed + failed == n else "incomplete",
        split={"encoders": config.get("encoders"), "pd": config.get("pd")},
        protocol={"seed": numeric_or_none(window.get("seed")), "offered_rate_rps": numeric_or_none(window.get("rate")), "requested_input_len": numeric_or_none(window.get("input_len")), "requested_output_len": numeric_or_none(requested), "range_ratio": numeric_or_none(ratio), "buckets": bucket_signature(window.get("buckets")), "encoder_max_seqs": numeric_or_none(config.get("encoder_max_seqs")), "pd_kv_bytes": numeric_or_none(config.get("pd_kv_bytes")), "pd_chunk": numeric_or_none(config.get("pd_chunk"))},
        durations={"actual_arrival_span_s": arrival_span, "benchmark_duration_s": duration, "runner_window_s": (end_ns - begin_ns) / 1e9, "audit_window_s": audit_end - audit_begin, "central_fraction": central, "post_last_arrival_completion_s": max((end for ok, end in zip(success, endpoints) if ok), default=last) - last},
        throughput={"drain_inclusive_request_rps": throughput, "actual_arrival_rate_rps": (n - 1) / arrival_span, "audit_window_client_completions": central_completed, "audit_window_client_rps": client_rate, "completed_by_runner_end": by_runner_end, "total_inferable_completed": inferred_completed},
        lengths=lengths, latency=latency, telemetry=telemetry, request_records=records,
        arrival_offsets_sha256=vector_digest([start - first for start in starts]),
    )
    return report


def audit_pairs(waves, require_lengths=False):
    groups = defaultdict(list)
    for wave in waves:
        protocol = wave.get("protocol")
        if not protocol:
            continue
        key = json.dumps({name: protocol.get(name) for name in ("seed", "offered_rate_rps", "requested_input_len", "requested_output_len", "range_ratio", "buckets", "encoder_max_seqs", "pd_kv_bytes", "pd_chunk")}, sort_keys=True)
        groups[key].append(wave)
    result = []
    for rows in groups.values():
        if len(rows) < 2:
            continue
        checks = []
        length_match = all(len({row["lengths"][name]["sequence_sha256"] for row in rows}) == 1 for name in ("input_lens", "output_lens"))
        check(checks, "paired_length_sequences", "PASS" if length_match else "FAIL" if require_lengths else "INCONCLUSIVE", "Same seed and workload settings are matched by request-indexed lengths; absent request IDs still prevent a content-identity claim.", input_sequences_match=len({row["lengths"]["input_lens"]["sequence_sha256"] for row in rows}) == 1, output_sequences_match=len({row["lengths"]["output_lens"]["sequence_sha256"] for row in rows}) == 1)
        identities = [row.get("request_records", {}).get("identity_sequence_sha256") for row in rows]
        check(checks, "paired_request_identity", "PASS" if all(identities) and len(set(identities)) == 1 else "FAIL" if all(identities) else "INCONCLUSIVE", "Content/ID/intended-arrival identity requires canonical per-request records in every arm.")
        result.append({"waves": [row["wave"] for row in rows], "seed": rows[0]["protocol"]["seed"], "checks": checks, "audit_verdict": verdict(checks)})
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--plan", type=Path, help="Optional independently frozen audit_requirements and wave_overrides.")
    args = parser.parse_args(argv)
    plan = read_json(args.plan) if args.plan else {}
    requirements = plan.get("audit_requirements", {})
    overrides = plan.get("wave_overrides", {})
    roots = sorted({path.parent for path in args.input_root.rglob("wave.json")})
    waves = [audit_wave(path, requirements | overrides.get(path.relative_to(args.input_root).as_posix(), {}), path.relative_to(args.input_root).as_posix()) for path in roots]
    pairs = audit_pairs(waves, requirements.get("require_paired_lengths", False))
    flat = [item for wave in waves for item in wave["checks"]] + [item for pair in pairs for item in pair["checks"]]
    audit_verdict = verdict(flat) if waves else "FAIL"
    result = {"schema_version": 1, "validator_version": VERSION, "validator_sha256": digest(Path(__file__)),
              "source_label": args.input_root.name, "plan_sha256": digest(args.plan) if args.plan else None,
              "audit_verdict": audit_verdict, "campaign_verdict": "INCONCLUSIVE",
              "scope": "Read-only consistency audit. This does not confer campaign acceptance, prove stationarity, or independently verify model weights/runtime identity.",
              "summary": {"waves": len(waves), "paired_groups": len(pairs), "wave_verdicts": {status: sum(wave["audit_verdict"] == status for wave in waves) for status in ("PASS", "FAIL", "INCONCLUSIVE")}, "check_verdicts": {status: sum(item["verdict"] == status for item in flat) for status in ("PASS", "FAIL", "INCONCLUSIVE")}},
              "waves": waves, "paired_groups": pairs}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"audit_verdict": audit_verdict, "campaign_verdict": "INCONCLUSIVE", **result["summary"]}, sort_keys=True))
    return 1 if audit_verdict == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
