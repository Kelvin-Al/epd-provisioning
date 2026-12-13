"""Source-bound, CPU-only E2 raw-profile reducer.

The unique-forward/whole-worker/per-thread union arithmetic derives from the
frozen batch-analysis 5d310c88 implementation. This is a new, versioned reader;
it neither changes nor relaxes that reader or its historical results.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re

VERSION = "e2-e3-raw-reducer-1.1.1-serial-clock-proposal"
SCHEMA = "epd-selection-batching-v1"
CORE_LANES = ("media_pool", "processor", "worker_X")


def window_contract(contract, phase, expected_v=None):
    require(contract in ("e2", "e3"), "unknown_frozen_contract")
    require(phase in ("serial", "backlog", "heldout"), "unknown_phase")
    if contract == "e2":
        return {"serial": (120, 0, 120, "serial", 1),
                "backlog": (40, 5, 35, "closed_loop", 64),
                "heldout": (90, 15, 75, "closed_loop", 64)}[phase]
    if phase == "serial":
        return (240, 0, 240, "serial", 1)
    if phase == "backlog":
        require(type(expected_v) is int and expected_v in (64, 256, 1024, 4096, 16384), "E3_backlog_requires_frozen_anchor_V")
        return (40, 5, 35, "closed_loop", 64 if expected_v <= 1024 else 4)
    return (120, 20, 100, "absolute_open_loop", 128)


def validate_window(run, contract, phase, expected_v=None):
    expected = window_contract(contract, phase, expected_v)
    observed = tuple(run.get(k) for k in ("duration_s", "primary_start_s", "primary_end_s", "arrival_policy", "max_inflight"))
    require(observed == expected, "not_the_frozen_contract_clock_policy_or_concurrency")


def observation_interval(run, phase):
    """Serial24 ends at actual client closure; its configured clock is a cap.

    This does not establish serial24 completeness, success or nonoverlap.
    Existing journal/resource/source checks retain those independent gates.
    No serial throughput is inferred from this interval.
    """
    start = run["start_mono_ns"]
    if phase == "serial":
        end, drain = run.get("end_mono_ns"), run.get("drain_deadline_mono_ns")
        require(integer(start) and integer(end) and integer(drain) and start < end <= drain,
                "serial_actual_sequence_clock_missing_or_invalid")
        return start, end
    return (start + round(run["primary_start_s"]*1e9),
            start + round(run["primary_end_s"]*1e9))


def validate_settings(settings, contract, expected_sha256=None):
    require(isinstance(settings.get("model"), str) and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", settings["model"])
            and isinstance(settings.get("revision"), str) and re.fullmatch(r"[0-9a-f]{40}", settings["revision"]), "model_repository_or_revision_not_immutable")
    if expected_sha256 is not None:
        require(isinstance(expected_sha256, str) and re.fullmatch(r"[0-9a-f]{64}", expected_sha256)
                and digest(encoded(settings)) == expected_sha256, "frozen_settings_SHA_mismatch")
    if contract == "e2":
        require(settings.get("kv_bytes") == 8589934592 and settings.get("chunk_tokens") == 512
                and settings.get("max_model_len") == 16384
                and settings.get("mm_processor_kwargs") == {"min_pixels": 784, "max_pixels": 6071296}, "E2_runtime_settings_mismatch")
    else:
        require(expected_sha256 is not None, "E3_frozen_settings_SHA_required")
        require(settings.get("model") == "Qwen/Qwen3.5-9B" and "kv_bytes" in settings and settings["kv_bytes"] is None
                and settings.get("pd_gpu_memory_utilization") == .85 and settings.get("chunk_tokens") == 4096
                and settings.get("max_model_len") == 32768 and settings.get("mm_processor_kwargs") == {}, "E3_runtime_settings_mismatch")


class InvalidEvidence(ValueError):
    pass


def require(ok, label):
    if not ok:
        raise InvalidEvidence(label)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(row):
    return json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def integer(value):
    return type(value) is int


def loads(data):
    def pairs(items):
        out = {}
        for key, value in items:
            require(key not in out, "duplicate_JSON_key")
            out[key] = value
        return out
    def constant(_):
        raise InvalidEvidence("nonfinite_JSON")
    value = json.loads(data, object_pairs_hook=pairs, parse_constant=constant)
    def walk(obj):
        if isinstance(obj, dict):
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)
        elif type(obj) is float:
            require(math.isfinite(obj), "nonfinite_JSON")
    walk(value)
    return value


class Sources:
    def __init__(self, roots):
        self.roots = [(Path(p).absolute(), label) for p, label in roots]
        self.hashes = {}

    def raw(self, path):
        path = Path(path).absolute()
        require(path.is_file() and not any(p.is_symlink() or getattr(p, "is_junction", lambda: False)()
                for p in (path, *path.parents)), "unsafe_or_missing_regular_source")
        labels = [(len(str(root)), label + "/" + path.relative_to(root).as_posix())
                  for root, label in self.roots if path.is_relative_to(root)
                  and path.resolve().is_relative_to(root.resolve())
                  and ".." not in path.relative_to(root).parts]
        require(labels, "source_outside_declared_roots")
        key = max(labels)[1]
        data = path.read_bytes()
        require(self.hashes.setdefault(key, digest(data)) == digest(data), "source_changed_during_read")
        return data

    def load(self, path):
        return loads(self.raw(path))

    def lines(self, path):
        return [loads(line) for line in self.raw(path).splitlines() if line.strip()]

    def recheck(self):
        for key, wanted in list(self.hashes.items()):
            label, rel = key.split("/", 1)
            root = next(root for root, name in self.roots if name == label)
            require(digest(self.raw(root / rel)) == wanted, "source_changed_after_analysis")


def relative(root, label):
    require(isinstance(label, str) and label and ":" not in label and "\\" not in label
            and not label.startswith("/") and all(p not in ("", ".", "..") for p in label.split("/")),
            "unsafe_relative_source_label")
    path = Path(root).joinpath(*label.split("/"))
    require(path.resolve().is_relative_to(Path(root).resolve()), "source_path_escape")
    return path


def canonical(value, known):
    """Only exact manifest parents and known anchored engine suffixes map."""
    if not isinstance(value, str):
        return None
    value = value.removeprefix("chatcmpl-")
    if value in known:
        return value
    for pattern in (r":0:[0-9a-f]{6}(?:-[0-9a-f]{8})?$", r"-[0-9a-f]{8}$"):
        parent = re.sub(pattern, "", value)
        if parent != value and parent in known:
            return parent
    return None


def union_ns(intervals):
    total, end = 0, None
    for a, b in sorted(intervals):
        require(integer(a) and integer(b) and b >= a, "invalid_active_span")
        if end is None:
            total += b-a
            end = b
        elif b > end:
            total += b-max(a, end)
            end = b
    return total


def peak(intervals):
    points = [(t, delta) for a, b in intervals if b > a for t, delta in ((a, 1), (b, -1))]
    current = maximum = 0
    for _, delta in sorted(points):
        current += delta
        maximum = max(maximum, current)
    return maximum


def span(row):
    a, b = row.get("start_ns"), row.get("end_ns")
    require(integer(a) and integer(b) and b >= a, "invalid_or_missing_span_clock")
    return a, b


def distribution(values, population):
    values = sorted(values)
    def q(p):
        if not values:
            return None
        x = (len(values)-1)*p
        a = math.floor(x)
        return values[a] + (values[math.ceil(x)]-values[a])*(x-a)
    return {"n_observed": len(values), "population_n": population,
            "unobserved_n": population-len(values), "mean": math.fsum(values)/len(values) if values else None,
            "p50": q(.5), "p90": q(.9), "p99": q(.99), "max": max(values) if values else None}


def queue_summary(metrics, roles, lo, hi):
    samples = defaultdict(list)
    issues = []
    for row in metrics:
        key = (row.get("role"), row.get("instance"))
        t = row.get("end_ns", row.get("time_ns"))
        if row.get("kind") == "collector_error" and integer(t) and lo <= t < hi:
            issues.append("primary_metric_collector_error")
        if key not in roles:
            continue
        if not integer(t):
            issues.append("metric_clock_missing")
            continue
        def metric(family):
            values = []
            for text in row.get("metrics", []):
                if text.startswith(family+"{") or text.startswith(family+" "):
                    v = float(text.split()[-1])
                    require(finite(v) and v >= 0, "invalid_queue_metric")
                    values.append(v)
            require(values, "queue_metric_missing")
            return math.fsum(values)
        try:
            require(not row.get("error_category"), "metric_scrape_error")
            samples[key].append((t, metric("vllm:num_requests_waiting"), metric("vllm:num_requests_running")))
        except (ValueError, TypeError):
            if lo <= t < hi:
                issues.append("primary_metric_unparseable")
    out = {}
    for role in sorted(roles):
        all_rows = samples[role]
        central = sorted(v for v in all_rows if lo <= v[0] < hi)
        bracket = bool(all_rows and min(v[0] for v in all_rows) <= lo and max(v[0] for v in all_rows) >= hi)
        if not bracket or len(central) < 2:
            issues.append("missing_bracketed_role_metric_coverage")
        out[f"{role[0]}-{role[1]}"] = {
            "primary_samples": len(central), "brackets_primary": bracket,
            "waiting_mean": math.fsum(v[1] for v in central)/len(central) if central else None,
            "waiting_max": max((v[1] for v in central), default=None),
            "running_max": max((v[2] for v in central), default=None),
            "maximum_observed_gap_s": max(((b[0]-a[0])/1e9 for a, b in zip(central, central[1:])), default=None)}
    zero_PD = not issues and all(v["waiting_max"] == 0 for k, v in out.items() if k.startswith("pd-"))
    positive_E = not issues and all(v["waiting_mean"] > 0 for k, v in out.items() if k.startswith("encoder-"))
    return {"capture_qualification": "PASS" if not issues else "INCONCLUSIVE", "roles": out,
            "sampled_PD_waiting_zero": zero_PD if not issues else None,
            "sampled_E_waiting_positive": positive_E if not issues else None,
            "qualification": "PASS" if zero_PD and positive_E else "INCONCLUSIVE",
            "missing": sorted(set(issues)), "global_heldout_stop": False,
            "scope": "Sampled encoder-only interpretation. Nonzero PD waiting is retained, not a source failure or an automatic stop."}


def journal_account(run, events, known, expected_outputs, phase):
    offered, dispatch, terminal, milestones = {}, {}, {}, defaultdict(dict)
    sequence = {}
    for i, row in enumerate(events):
        require(row.get("record_seq") == i, "journal_record_sequence_not_contiguous")
        sequence[i] = row
        rid, event = row.get("request_id"), row.get("event")
        require(rid in known, "journal_unknown_manifest_request")
        if event in ("offered", "dispatch", "result"):
            target = {"offered": offered, "dispatch": dispatch, "result": terminal}[event]
            require(rid not in target, "duplicate_request_lifecycle_event")
            target[rid] = row
        elif event in ("sse_first_content", "sse_done", "sse_usage", "sse_finish", "final_last_content"):
            require(event not in milestones[rid], "duplicate_SSE_milestone")
            milestones[rid][event] = row
    require(set(dispatch) <= set(offered) and set(terminal) == set(known), "journal_terminal_or_dispatch_conservation")
    require(list(offered) == list(known)[:len(offered)], "offered_ids_are_not_frozen_prefix")
    require(run.get("offered_count") == len(offered) and run.get("dispatch_count") == len(dispatch)
            and run.get("terminal_count") == len(terminal), "run_journal_count_mismatch")
    require(all(terminal[r]["status"] == "not_dispatched_deadline" and r not in dispatch
                for r in set(known)-set(offered)), "unoffered_reserved_tail_misclassified")
    if phase == "serial":
        order = list(offered)
        require(all(a in terminal and b in dispatch and integer(terminal[a].get("done_mono_ns"))
                    and terminal[a]["done_mono_ns"] <= dispatch[b].get("actual_dispatch_mono_ns", -1)
                    for a, b in zip(order, order[1:])), "observed_serial_requests_overlap")
    start, cutoff, end = run["start_mono_ns"], run["admission_cutoff_mono_ns"], run["end_mono_ns"]
    lo, hi = observation_interval(run, phase)
    valid, protocol_valid, latency = {}, {}, {}
    deviations = unknown_usage = 0
    for rid, o in offered.items():
        t, m = terminal[rid], milestones[rid]
        require(t.get("status") in ("success", "failed", "timeout", "unfinished", "rejected_overflow", "not_dispatched_deadline"), "unknown_terminal_status")
        planned = o.get("planned_dispatch_mono_ns")
        require(integer(planned) and start <= planned < cutoff, "invalid_offer_clock")
        require(t.get("planned_dispatch_mono_ns") == planned, "terminal_offer_planned_clock_mismatch")
        if rid in dispatch:
            actual = dispatch[rid].get("actual_dispatch_mono_ns")
            require(integer(actual) and planned <= actual <= end and actual == t.get("actual_dispatch_mono_ns"), "dispatch_terminal_clock_mismatch")
            require(dispatch[rid].get("planned_dispatch_mono_ns") == planned, "dispatch_offer_planned_clock_mismatch")
        else:
            actual = None
        done = t.get("done_mono_ns")
        require(integer(done) and start <= done <= end, "terminal_clock_outside_capture")
        first, last, sealed = t.get("first_token_mono_ns"), t.get("last_token_mono_ns"), m.get("final_last_content")
        if first is not None:
            require(integer(first) and actual is not None and actual <= first <= done
                    and m.get("sse_first_content", {}).get("time_ns") == first, "first_content_milestone_mismatch")
        if sealed is not None:
            ref = t.get("last_content_milestone")
            require(isinstance(ref, dict) and ref.get("record_seq") == sealed["record_seq"]
                    and ref.get("sha256") == digest(encoded(sealed)), "last_content_reference_mismatch")
            require(sealed.get("last_content_mono_ns") == last and sealed.get("text_sha256") == t.get("text_sha256")
                    and sealed.get("content_chunk_count") == t.get("content_chunk_count"), "last_content_seal_mismatch")
        usage = integer(t.get("input_tokens")) and integer(t.get("output_tokens"))
        if usage:
            require(t["input_tokens"] >= 0 and t["output_tokens"] >= 0, "negative_usage")
            u = m.get("sse_usage")
            require(u is not None and (u.get("input_tokens"), u.get("output_tokens")) == (t["input_tokens"], t["output_tokens"]), "usage_milestone_mismatch")
        unknown_usage += not usage
        deviations += usage and t["output_tokens"] != expected_outputs[rid]
        if t.get("sse_done_marker") is True:
            require(m.get("sse_done", {}).get("time_ns") == t.get("sse_done_mono_ns") and sealed is not None, "DONE_milestone_mismatch")
        success = (t.get("status") == "success" and t.get("http_status") == 200 and t.get("sse_done_marker") is True
                   and t.get("finish_reason") in ("stop", "length") and usage and t["output_tokens"] == expected_outputs[rid]
                   and first is not None and t.get("sse_done_mono_ns") == done)
        if t.get("status") == "success":
            require(t.get("sse_done_marker") is True and usage and first is not None
                    and t.get("finish_reason") in ("stop", "length") and m.get("sse_finish", {}).get("finish_reason") == t.get("finish_reason"), "reported_success_protocol_contradiction")
        if success:
            valid[rid] = t
        if (t.get("status") == "success" and t.get("http_status") == 200 and t.get("sse_done_marker") is True
                and t.get("finish_reason") in ("stop", "length") and usage and t["output_tokens"] > 0 and first is not None):
            protocol_valid[rid] = t
        tpot = None
        if usage and t["output_tokens"] > 1 and first is not None and integer(last) and sealed is not None:
            require(first <= last <= done, "invalid_last_token_clock")
            tpot = (last-first)/1e6/(t["output_tokens"]-1)
        latency[rid] = {"TTFT_ms": (first-actual)/1e6 if first is not None else None,
                        "offered_TTFT_ms": (first-planned)/1e6 if first is not None else None,
                        "TPOT_ms": tpot, "dispatch_lateness_ms": (actual-planned)/1e6 if actual is not None else None,
                        "E2E_ms": (done-actual)/1e6 if actual is not None else None,
                        "offered_E2E_ms": (done-planned)/1e6}
    open_loop = run["arrival_policy"] == "absolute_open_loop"
    if open_loop:
        for rid, o in offered.items():
            require(o["planned_dispatch_mono_ns"] == start+known[rid]["offset_ns"], "open_arrival_planned_offset_mismatch")
        primary = {rid for rid, row in known.items() if lo <= start+row["offset_ns"] < hi}
    else:
        primary = {r for r, o in offered.items() if lo <= o["planned_dispatch_mono_ns"] < hi}
    windows = {}
    for label, a, b in (("full", start, hi if phase == "serial" else cutoff), ("primary", lo, hi)):
        n = sum(a <= t["sse_done_mono_ns"] < b for t in valid.values())
        raw_n = sum(a <= t["sse_done_mono_ns"] < b for t in protocol_valid.values())
        windows[label] = {"interval_s": [(a-start)/1e9, (b-start)/1e9], "seconds": (b-a)/1e9,
                          "SSE_success_DONE_count": n, "SSE_success_DONE_rps": n/((b-a)/1e9) if phase != "serial" else None,
                          "SSE_fixed_output_DONE_count": n,
                          "SSE_protocol_DONE_count": raw_n, "SSE_protocol_DONE_rps": raw_n/((b-a)/1e9) if phase != "serial" else None,
                          "serial_upper_clock_is_not_observed_throughput": phase == "serial"}
    slo = run["slo"]
    good = sum(r in valid and latency[r]["offered_TTFT_ms"] is not None and latency[r]["offered_TTFT_ms"] <= slo["ttft_ms"]
               and latency[r]["TPOT_ms"] is not None and latency[r]["TPOT_ms"] <= slo["tpot_ms"]
               and (slo.get("e2e_ms") is None or latency[r]["offered_E2E_ms"] <= slo["e2e_ms"]) for r in primary)
    cal_ok = (len(offered) == 24 if phase == "serial" else end >= cutoff) and len(valid) == len(offered)
    return {"offered": offered, "dispatch": dispatch, "terminal": terminal, "valid": valid, "protocol_valid": protocol_valid,
            "known_ids": set(known),
            "primary_ids": primary, "windows": windows, "calibration_outcome_eligible": cal_ok,
            "counts": {"planned_or_reserved": len(known), "actual_offered": len(offered), "dispatched": len(dispatch),
                       "reserved_unoffered_tail": len(known)-len(offered) if not open_loop else 0,
                       "unoffered_frozen_open_arrivals": len(known)-len(offered) if open_loop else 0,
                       "terminal_status_counts": dict(Counter(terminal[r]["status"] for r in offered)),
                       "strict_fixed_output_success": len(valid), "primary_offered_cohort": len(primary & set(offered)), "unknown_usage": unknown_usage,
                       "primary_planned_arrival_cohort": len(primary) if open_loop else None,
                       "planned_terminal_status_counts": dict(Counter(terminal[r]["status"] for r in known)) if open_loop else None,
                       "primary_terminal_status_counts": dict(Counter(terminal[r]["status"] for r in primary)),
                       "primary_actual_offered": len(primary & set(offered)), "primary_unoffered_planned": len(primary-set(offered)),
                       "protocol_success_with_typed_usage_DONE": len(protocol_valid),
                       "generation_deviation": deviations},
            "latency": {k: distribution([latency[r][k] for r in primary if r in latency and latency[r][k] is not None], len(primary))
                        for k in ("TTFT_ms", "offered_TTFT_ms", "TPOT_ms", "dispatch_lateness_ms", "E2E_ms", "offered_E2E_ms")},
            "SLO_reference": {"primary_arrival_cohort_n": len(primary), "good": good, "violation_or_unknown": len(primary)-good,
                              "violation_fraction": (len(primary)-good)/len(primary) if primary else None,
                              "cohort_definition": "all_frozen_planned_primary_arrivals" if open_loop else "actual_closedloop_primary_offers",
                              "scope": "Offer-cohort reference; not fixed completion-window throughput. All failed/missing observations violate."}}


def interval_point_conservation(windows, points):
    """Feasible aggregate match only; this does NOT invent request-bound ready IDs."""
    unused = sorted(points)
    matched = 0
    for a, b in sorted(windows, key=lambda x: x[1]):
        pick = next((i for i, p in enumerate(unused) if a <= p <= b), None)
        if pick is not None:
            unused.pop(pick)
            matched += 1
    return matched, len(unused)


def resource_account(run, journal, light, native, roles, maximum, expected_v):
    offered = set(journal["offered"])
    calls, workers, api, token_values = {}, {}, {}, defaultdict(list)
    token_roles, CPU_roles, CPU_spans = defaultdict(set), defaultdict(set), defaultdict(list)
    resources, caps, kinds = defaultdict(lambda: defaultdict(list)), {}, {}
    saves, queries, PD_queries, PD_tokens, loads_by_hash, allocations = {}, defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    misses, hits, source_issues = set(), set(), []
    raw_call_failures = 0
    def rid(row):
        return canonical(row.get("request_id") or row.get("request") or row.get("raw_request_id"), offered)
    def members(row):
        ms = row.get("members", [])
        require(isinstance(ms, list), "invalid_member_list")
        declared = [canonical(m.get("request_id") or m.get("raw_request_id"), journal["known_ids"]) for m in ms]
        require(not any(r in journal["known_ids"] and r not in offered for r in declared), "physical_execution_of_unoffered_reserved_slot")
        selected = [(canonical(m.get("request_id") or m.get("raw_request_id"), offered), m) for m in ms]
        if any(r in offered for r, _ in selected):
            require(all(r in offered for r, _ in selected), "physical_members_cross_phase")
            return selected
        return []
    def lane(row, kind, role):
        a, b = span(row)
        require(run["start_mono_ns"] <= a <= b, "resource_span_precedes_phase")
        key = (role, row.get("resource_id"))
        capacity, tid = row.get("capacity"), row.get("tid")
        require(isinstance(key[1], str) and integer(capacity) and capacity > 0 and integer(tid), "resource_capacity_thread_identity_missing")
        require(caps.setdefault(key, capacity) == capacity and kinds.setdefault(key, kind) == kind, "resource_capacity_or_lane_changes")
        resources[key][tid].append((a, b))
    for row in light:
        role = (row.get("role"), row.get("instance"))
        event, request = row.get("event"), rid(row)
        if event == "guard_failure" and run["start_mono_ns"] <= row.get("time_ns", -1) <= run["end_mono_ns"]:
            source_issues.append("runtime_guard_failure")
        if role[0] == "pd":
            if event == "physical_forward":
                selected = members(row)
                in_phase = integer(row.get("time_ns")) and run["start_mono_ns"] <= row["time_ns"] <= run["end_mono_ns"]
                if selected:
                    source_issues.append("PD_vision_forward_for_phase_request")
                elif in_phase and row.get("items") != 0:
                    source_issues.append("unbound_PD_vision_forward_during_phase")
            if event == "cache_load":
                loads_by_hash[row.get("mm_hash")].append((role, row))
            if event == "cache_query":
                PD_queries[row.get("mm_hash")].append(row.get("found"))
            if event == "pd_prompt_metadata" and request in offered:
                PD_tokens[request].append((role, row.get("visual_tokens")))
            if event == "cache_allocation" and request in offered:
                allocations[request].append((role, row))
            continue
        if role[0] != "encoder":
            continue
        if event == "physical_forward":
            ms = members(row)
            if not ms:
                if integer(row.get("time_ns")) and run["start_mono_ns"] <= row["time_ns"] <= run["end_mono_ns"] and row.get("items") != 0:
                    source_issues.append("unbound_E_vision_forward_during_phase")
                continue
            key = (role, row.get("forward_id"))
            require(isinstance(key[1], str) and key[1] and key not in calls and row.get("call_id") == key[1], "duplicate_or_missing_physical_FID")
            require(integer(row.get("items")) and row["items"] == len(ms) and len(ms) <= maximum and len({r for r, _ in ms}) == len(ms), "batch_items_or_sequence_cap_mismatch")
            for request, m in ms:
                v = m.get("actual_visual_tokens")
                require(m.get("image_index") == 0 and m.get("modality") == "image" and integer(v) and v > 0
                        and isinstance(m.get("mm_hash"), str) and m["mm_hash"], "member_actual_image_V_hash_missing")
                require(expected_v.get(request) is None or v == expected_v[request], "actual_V_differs_from_frozen_expected")
            span(row)
            calls[key] = (row, ms)
            raw_call_failures += row.get("status") != "completed"
        elif event in ("worker_span", "worker_complete"):
            ids = [canonical(x, offered) for x in row.get("request_ids", [])]
            if not any(x in offered for x in ids):
                continue
            require(all(x in offered for x in ids) and len(ids) == len(set(ids)), "worker_members_cross_phase_or_duplicate")
            key = (role, row.get("batch_id"))
            require(isinstance(key[1], str) and key not in workers, "worker_batch_identity_missing_or_duplicate")
            require(event == "worker_span" and row.get("auxiliary_work_calls") == 0, "E2_requires_native_ownership_span_and_zero_auxiliary_work")
            workers[key] = row
            lane(row, "worker_X", role)
        elif event in ("native_media", "native_processor") and request in offered:
            CPU_roles[(request, event)].add(role)
            CPU_spans[request].append(span(row))
            lane(row, "media_pool" if event == "native_media" else "processor", role)
        elif event == "api_span" and request in offered:
            require(request not in api, "request_routed_to_multiple_E_APIs")
            api[request] = (role, row)
            a, b = span(row)
            require(run["start_mono_ns"] <= a <= b <= run.get("_deployment_finished_ns", run["end_mono_ns"]), "E_API_clock_outside_owned_capture")
            if request in journal["dispatch"]:
                require(journal["dispatch"][request]["actual_dispatch_mono_ns"] <= a, "E_API_precedes_client_dispatch")
        elif event == "actual_tokens" and request in offered:
            token_values[request].append(row.get("visual_tokens"))
            token_roles[request].add(role)
        elif event == "cache_save" and members(row):
            mm = row.get("mm_hash")
            require(mm not in saves, "duplicate_phase_cache_save")
            saved_members = members(row)
            require(len(saved_members) == 1 and saved_members[0][1].get("mm_hash") == mm, "cache_save_member_hash_mismatch")
            saves[mm] = (role, row)
        elif event == "cache_query":
            queries[row.get("mm_hash")].append(row.get("found"))
        elif event == "cache_decision" and request in offered:
            if row.get("stage") == "ec_miss":
                misses.add(request)
            elif row.get("stage") in ("ec_hit", "resident"):
                hits.add(request)
    hist, primary_hist, image_keys, hash_to_request = Counter(), Counter(), [], {}
    owner_of, by_batch = {}, defaultdict(list)
    lo, hi = observation_interval(run, "serial" if run["arrival_policy"] == "serial" else "nonserial")
    for key, (row, ms) in calls.items():
        role = key[0]
        wkey = (role, row.get("batch_id"))
        require(wkey in workers, "physical_call_has_no_worker_owner")
        w = workers[wkey]
        require(w.get("resource_id") == row.get("resource_id") and w["start_ns"] <= row["start_ns"] <= row["end_ns"] <= w["end_ns"], "G_host_bracket_not_inside_X")
        require({r for r, _ in ms} <= {canonical(x, offered) for x in w["request_ids"]}, "physical_members_not_owned_by_worker")
        by_batch[wkey].append(key)
        if row.get("status") != "completed":
            continue
        hist[len(ms)] += 1
        if lo <= row["start_ns"] <= row["end_ns"] <= hi:
            primary_hist[len(ms)] += 1
        for request, m in ms:
            image_keys.append((request, m["image_index"]))
            require(m["mm_hash"] not in hash_to_request and request not in owner_of, "duplicate_actual_image_or_cold_hash")
            hash_to_request[m["mm_hash"]] = request
            owner_of[request] = (role, w)
            require(token_values[request] == [m["actual_visual_tokens"]], "native_tokens_physical_V_conservation")
            require(token_roles[request] == {role}, "token_metadata_encoder_role_mismatch")
    encoded_ids = set(owner_of)
    require(set(journal["protocol_valid"]) <= encoded_ids, "SSE_success_has_no_completed_E_forward")
    require(encoded_ids <= misses and not (encoded_ids & hits), "encoded_phase_not_cold_E_miss")
    require(encoded_ids <= set(api), "encoded_image_has_no_E_API_endpoint")
    for request in encoded_ids:
        owner = owner_of[request][0]
        require(api[request][0] == owner and all(CPU_roles[(request, event)] == {owner} for event in ("native_media", "native_processor")),
                "per_image_API_M_P_worker_role_coverage_incomplete")
        a, b = span(api[request][1])
        require(all(a <= x <= y <= b for x, y in CPU_spans[request]), "M_P_span_outside_own_E_API")
        w = owner_of[request][1]
        require(a <= w["start_ns"] <= w["end_ns"] <= b, "X_span_outside_member_E_API")
        if request in journal["protocol_valid"]:
            require(journal["protocol_valid"][request]["input_tokens"] >= token_values[request][0], "PD_usage_less_than_actual_visual_tokens")
    for key, w in workers.items():
        require(w.get("successful_forward_calls") == sum(calls[f][0].get("status") == "completed" for f in by_batch[key])
                and w.get("successful_forward_items") == sum(len(calls[f][1]) for f in by_batch[key] if calls[f][0].get("status") == "completed"), "whole_batch_counters_do_not_close")
    cache_rows = []
    for mm, request in hash_to_request.items():
        require(mm in saves and queries[mm] and all(x is False for x in queries[mm]), "E_cache_query_save_lineage_missing_or_hit")
        save = saves[mm][1]
        require(integer(save.get("embedding_bytes")) and save["embedding_bytes"] > 0
                and integer(save.get("inode")) and integer(save.get("device")), "cache_save_file_identity_missing")
        relative(Path("."), save.get("cache_file"))
        if request not in journal["protocol_valid"]:
            continue
        require(len(allocations[request]) == 1 and len(loads_by_hash[mm]) == 1, "successful_request_PD_cache_route_not_exactly_once")
        ar, alloc = allocations[request][0]
        lr, loaded = loads_by_hash[mm][0]
        require(ar == lr and alloc.get("mm_hash") == mm and alloc.get("num_encoder_token") == token_values[request][0], "PD_allocation_role_hash_V_mismatch")
        require(PD_tokens[request] == [(ar, token_values[request][0])] and PD_queries[mm] and all(v is True for v in PD_queries[mm]), "PD_actual_prompt_or_cache_query_mismatch")
        require(all(loaded.get(k) == save.get(k) for k in ("cache_file", "embedding_bytes", "inode", "device")), "E_save_PD_load_file_identity_differs")
        require(all(integer(v.get("time_ns")) for v in (save, alloc, loaded))
                and save["time_ns"] <= alloc["time_ns"] <= loaded["time_ns"], "cache_producer_consumer_clock_order")
        cache_rows.append({"request_id": request, "encoder_instance": owner_of[request][0][1], "PD_instance": ar[1], "mm_hash": mm})
    gpu, native_token_values = {}, defaultdict(list)
    for row in native:
        role = row.get("_role")
        if role is not None and role[0] == "encoder" and row.get("stage") == "tokens":
            request = canonical(row.get("request_id"), offered)
            if request in encoded_ids:
                native_token_values[request].append((role, row.get("visual_tokens")))
        if role is None or role[0] != "encoder" or row.get("stage") != "worker":
            continue
        for g in (row.get("gpu_forwards") or []):
            ms = members(g)
            if not ms:
                continue
            key = (role, g.get("forward_id"))
            require(key in calls and key not in gpu, "missing_extra_or_duplicate_CUDA_FID")
            p, pms = calls[key]
            signature = lambda values: [(r, m.get("image_index"), m.get("mm_hash"), m.get("actual_visual_tokens")) for r, m in values]
            require(g.get("call_id") == key[1] and g.get("batch_id") == p.get("batch_id")
                    and g.get("items") == len(ms) and signature(ms) == signature(pms), "CUDA_physical_membership_mismatch")
            require(finite(g.get("gpu_ms")) and g["gpu_ms"] >= 0, "CUDA_elapsed_unknown_or_nonfinite")
            gpu[key] = g["gpu_ms"]
    successful_calls = {k for k, (row, _) in calls.items() if row.get("status") == "completed"}
    require(successful_calls <= set(gpu), "CUDA_coverage_incomplete")
    require(all(native_token_values[request] == [(owner_of[request][0], token_values[request][0])] for request in encoded_ids), "native_token_trace_coverage_mismatch")
    N = len(encoded_ids)
    clean_work = raw_call_failures == 0 and all(w.get("status") == "completed" and w.get("failed_forward_calls") == 0 for w in workers.values())
    demands, lane_instances, same_role_lane = [], defaultdict(list), defaultdict(list)
    for key, threads in resources.items():
        capacity, kind = caps[key], kinds[key]
        intervals = [x for xs in threads.values() for x in xs]
        require(peak(intervals) <= capacity, "observed_slot_occupancy_exceeds_capacity")
        require(capacity == (roles[key[0]]["pool_workers"] if kind == "media_pool" else 1), "resource_capacity_differs_from_role")
        roleN = sum(owner_of[r][0] == key[0] for r in encoded_ids)
        work = sum(union_ns(xs) for xs in threads.values())
        normalized = work/1e6/capacity/roleN if roleN and clean_work else None
        demands.append({"lane": kind, "role": key[0][0], "instance": key[0][1], "resource_id": key[1], "capacity": capacity,
                        "physical_threads_observed": len(threads), "union_work_ns_sum_over_threads": work, "encoded_images": roleN,
                        "demand_ms_per_image": work/1e6/roleN if roleN and clean_work else None,
                        "normalized_demand_ms_per_image": normalized, "work_contains_failed_attempts": not clean_work})
        if normalized is not None:
            same_role_lane[(kind, key[0])].append((normalized, roleN))
    # Independent physical resources of the same lane inside one E instance
    # constrain throughput by their maximum load. Averaging them would hide a
    # busy resource. Average role-local summaries only across E replicas below.
    for (kind, _), values in same_role_lane.items():
        lane_instances[kind].append((max(v for v, _ in values), values[0][1]))
    if N and clean_work:
        require(all(kind in lane_instances for kind in CORE_LANES), "M_P_X_lane_coverage_incomplete")
    elif not N:
        require(not journal["valid"], "successful_SSE_without_encoded_image")
    means = {kind: sum(v*n for v, n in lane_instances[kind])/sum(n for _, n in lane_instances[kind]) if lane_instances[kind] else None for kind in CORE_LANES}
    # These role-local means are diagnostics with >1 E; shared host lanes are not
    # silently treated as independent replicas by this reducer.
    gsum = math.fsum(gpu.values())
    ready_windows, points = defaultdict(list), defaultdict(list)
    for request in encoded_ids:
        role, a = api[request]
        if a.get("status") == "returned":
            ready_windows[(role, a["pid"])].append((max(a["start_ns"], owner_of[request][1]["end_ns"]), a["end_ns"]))
    observation_end = max([run["end_mono_ns"], *(row["end_ns"] for _, row in api.values())])
    stages = defaultdict(list)
    for row in native:
        role = row.get("_role")
        if role is None or role[0] != "encoder":
            continue
        a, b = span(row)
        if run["start_mono_ns"] <= a <= b <= observation_end:
            stages[row.get("stage")].append(row)
            if row.get("stage") == "output_ready":
                points[(role, row["pid"])].append(b)
    expected_ready = sum(map(len, ready_windows.values()))
    matched = sum(interval_point_conservation(ws, points[key])[0] for key, ws in ready_windows.items())
    ready_raw = sum(map(len, points.values()))
    ready_complete = expected_ready == matched == ready_raw
    serial = run["arrival_policy"] == "serial"
    serial_bindings = []
    if serial:
        for request, (role, a) in api.items():
            candidates = [n for n in stages["request"] if n["_role"] == role and n["pid"] == a["pid"] and n["start_ns"] <= a["start_ns"] <= a["end_ns"] <= n["end_ns"]]
            if len(candidates) == 1:
                outer = candidates[0]
                inside = [span(n) for ns in stages.values() for n in ns if n["_role"] == role and n.get("stage") not in ("request", "worker") and outer["start_ns"] <= n["start_ns"] <= n["end_ns"] <= outer["end_ns"]]
                component = {}
                for label, stage in (("H_ingress", "ingress"), ("C_scheduler", "scheduler"), ("R_handoff", "handoff")):
                    target_pid = a["pid"] if stage == "ingress" else owner_of.get(request, (None, {}))[1].get("pid")
                    xs = [n for n in stages[stage] if n["_role"] == role and n["pid"] == target_pid
                          and outer["start_ns"] <= n["start_ns"] <= n["end_ns"] <= outer["end_ns"]]
                    component[label] = (xs[0]["end_ns"]-xs[0]["start_ns"])/1e6 if len(xs) == 1 else None
                serial_bindings.append({"request_id": request, "native_request_ms": (outer["end_ns"]-outer["start_ns"])/1e6,
                                        "covered_native_interval_union_ms": union_ns(inside)/1e6,
                                        "uncovered_including_wait_boundary_ms": (outer["end_ns"]-outer["start_ns"]-union_ns(inside))/1e6,
                                        "unique_native_component_ms": component})
    stage_view = {}
    for name in ("ingress", "media", "processor", "render", "tokens", "output_ready", "response", "request", "scheduler", "handoff", "worker"):
        selected = stages[name]
        grouped = defaultdict(list)
        for row in selected:
            grouped[(row["_role"], row["pid"], row.get("thread"))].append(span(row))
        stage_view[name] = {"observed_events": len(selected), "available": bool(selected),
                            "aggregate_thread_union_ms": sum(union_ns(xs) for xs in grouped.values())/1e6 if selected else None,
                            "per_request_ownership": "strict_serial_unique_outer_request_containment_only" if serial else "unbound_aggregate_not_paired",
                            "used_as_independent_lane": False}
    for label, a, b in (("full", run["start_mono_ns"], hi if serial else run["admission_cutoff_mono_ns"]), ("primary", lo, hi)):
        count = sum(row.get("status") == "returned" and a <= row["end_ns"] < b for _, row in api.values())
        journal["windows"][label].update(encoder_API_return_count=count, encoder_API_return_rps=count/((b-a)/1e9) if not serial else None)
    primary_ready = sum(lo <= t < hi for ps in points.values() for t in ps)
    hist_dict = lambda values: {str(k): v for k, v in sorted(values.items())}
    return {"counts": {"encoded_images": N, "successful_physical_calls": len(successful_calls), "failed_physical_calls": raw_call_failures,
                       "whole_worker_batches": len(workers), "successful_SSE_cache_chains": len(cache_rows)},
            "traffic_by_role": {"encoded_images_per_E": {str(role[1]): sum(owner_of[r][0] == role for r in encoded_ids) for role in roles if role[0] == "encoder"},
                                "successful_SSE_cache_chains_per_PD": {str(role[1]): sum(c["PD_instance"] == role[1] for c in cache_rows) for role in roles if role[0] == "pd"}},
            "actual_native_V_histogram": hist_dict(Counter(v[0] for r, v in token_values.items() if r in encoded_ids)),
            "resources": demands, "normalized_lane_ms": means, "resource_means_are_per_replica_transfer_evidence": len({r[1] for r in roles if r[0] == "encoder"}) == 1,
            "lane_sample_unit": "Source-closed per-B/per-V anchor aggregate. No batch GPU duration is fabricated as a paired individual-request sample.",
            "physical_forward_histograms": {"full_prefix_call_size": hist_dict(hist), "primary_contained_call_size": hist_dict(primary_hist),
                "primary_contained_calls": sum(primary_hist.values()), "primary_contained_images": sum(k*v for k, v in primary_hist.items()),
                "primary_contained_images_in_multirequest": sum(k*v for k, v in primary_hist.items() if k > 1),
                "actual_max_batch_size": max(hist, default=None), "B4_multirequest_demonstrated_in_primary": maximum == 4 and any(k > 1 for k in primary_hist)},
            "CUDA": {"unique_forward_count": len(gpu), "sum_ms_once": gsum if gpu else None,
                     "elapsed_ms_per_encoded_image": gsum/N if N and gpu and clean_work else None, "absolute_device_busy_time": False},
            "GPU_elapsed_ms_per_image": gsum/N if N and gpu and clean_work else None,
            "CUDA_elapsed_ms_per_image": gsum/N if N and gpu and clean_work else None,
            "X_minus_G_residual_ms_per_image": means["worker_X"]-gsum/N if N and gpu and means["worker_X"] is not None else None,
            "residual_semantics": "Non-CUDA residual under enclosing-worker/elapsed-event boundaries, not CPU thread execution time.",
            "native_stage_availability": stage_view,
            "H_C_R_availability": {"H": stage_view["ingress"], "C": stage_view["scheduler"], "R": stage_view["handoff"],
                "fitted_normalized_lanes": None, "reason": "Native presence is not paired independent-lane ownership. H/C/R missing/unbound is not zero; handoff can be nested inside X."},
            "strict_serial_native_closure": {"unique_outer_bindings": len(serial_bindings), "API_count": len(api), "per_request": serial_bindings,
                "scope": "Union closure diagnostics retain waits/boundary gaps. No zero-gap threshold and no backlog request pairing invented."},
            "serial_HCR_timing": {label: {"n_unique": sum(x["unique_native_component_ms"][label] is not None for x in serial_bindings),
                "mean_ms": math.fsum(x["unique_native_component_ms"][label] for x in serial_bindings)/len(api)
                if serial_bindings and len(serial_bindings) == len(api) and all(x["unique_native_component_ms"][label] is not None for x in serial_bindings) else None,
                "is_fitted_capacity_lane": False, "R_may_be_nested_in_X": label == "R_handoff"}
                for label in ("H_ingress", "C_scheduler", "R_handoff")},
            "native_E_ready": {"expected_completed_E_API_chains": expected_ready, "raw_points": ready_raw, "feasibly_matched_points": matched,
                "capture_coverage_complete": ready_complete, "per_request_binding": False,
                "primary_count": primary_ready if ready_complete else None, "primary_rps": primary_ready/((hi-lo)/1e9) if ready_complete and not serial else None,
                "unqualified_primary_raw_points": primary_ready, "scope": "Aggregate native output_ready conservation/feasible intervals, never API-end replacement."},
            "serial_encoder_API_elapsed_ms_per_image": math.fsum(b-a for _, row in api.values() for a, b in [span(row)])/1e6/len(api) if serial and api else None,
            "resource_integrity_issues": sorted(set(source_issues)), "clean_resource_sample": clean_work,
            "strict_serial_API_nonoverlap": peak([span(a) for _, a in api.values()]) <= 1 if serial else None}


def analyze(args):
    dep, inputs, code = (Path(getattr(args, k)).absolute() for k in ("deployment", "inputs", "code_root"))
    run_dir, manifest_path = Path(args.run_dir).absolute(), Path(args.manifest).absolute()
    require(run_dir.is_relative_to(dep) and run_dir.resolve().is_relative_to(dep.resolve())
            and manifest_path.is_relative_to(inputs) and manifest_path.resolve().is_relative_to(inputs.resolve()), "run_or_manifest_outside_declared_root")
    roots = [(dep, "deployment"), (inputs, "prepared"), (code, "code")]
    if args.runtime_qualification:
        roots.append((Path(args.runtime_qualification).absolute().parent, "runtime_identity"))
    sources = Sources(roots)
    # Preserve every byte identity already observed if a later guard fails.
    # The CLI emits labels/hashes only, never raw exception paths or payloads.
    args._reducer_sources = sources
    run, manifest = sources.load(run_dir/"run.json"), sources.load(manifest_path)
    phase = args.phase
    contract = getattr(args, "contract", "e2")
    expected_settings_sha = getattr(args, "expected_settings_sha256", None)
    expected_inputs_sha = getattr(args, "expected_inputs_sha256", None)
    for key in ("arrival_policy", "duration_s", "primary_start_s", "primary_end_s", "max_inflight", "phase", "workload_id", "block", "load_id"):
        require(run.get(key) == manifest.get(key), "run_manifest_phase_or_clock_identity_differs")
    validate_window(run, contract, phase, args.expected_v)
    require(all(integer(run.get(k)) for k in ("start_mono_ns", "admission_cutoff_mono_ns", "end_mono_ns", "drain_deadline_mono_ns"))
            and run["admission_cutoff_mono_ns"] == run["start_mono_ns"]+round(run["duration_s"]*1e9)
            and run["end_mono_ns"] >= run["start_mono_ns"], "invalid_run_clock")
    state, q, config = (sources.load(dep/name) for name in ("status.json", "source-qualification.json", "deployment-config.json"))
    require(integer(state.get("finished_mono_ns")) and state["finished_mono_ns"] >= run["end_mono_ns"], "owned_deployment_end_clock_missing_or_early")
    run["_deployment_finished_ns"] = state["finished_mono_ns"]
    settings = config.get("settings", {})
    validate_settings(settings, contract, expected_settings_sha)
    ne, npd, maximum = state.get("encoders"), state.get("pd"), state.get("encoder_max_seqs")
    require(integer(ne) and ne in (1, 2, 3) and integer(npd) and npd == 4-ne and integer(maximum) and maximum in (1, 4), "invalid_E2_layout")
    require(contract != "e3" or maximum == 1, "E3_requires_frozen_B1_policy")
    require(phase == "heldout" or ne == 1, "calibration_requires_one_encoder")
    require(state.get("execution") == "completed" and all(state.get(k) is True for k in
            ("children_reaped", "allocated_gpus_idle", "ec_directory_removed", "metrics_collector_stopped")), "deployment_not_fully_closed")
    require(q.get("audit_verdict") == "PASS" and q.get("config_sha256") == digest(sources.raw(dep/"deployment-config.json"))
            and q.get("capture_contract", {}).get("schema") == SCHEMA, "source_qualification_not_bound")
    harness = code/"patch/harness"
    client, wire, hook = [harness/name for name in ("client_v2.py", "wire_v2.py", "runtime_hook.py")]
    require(q.get("source_sha256", {}).get("client") == digest(sources.raw(client))
            and q.get("source_sha256", {}).get("lightweight_hook") == digest(sources.raw(hook)), "actual_code_source_identity_mismatch")
    for key, path in (("client", client), ("wire", wire), ("manifest", manifest_path)):
        require(run["source_sha256"].get(key) == digest(sources.raw(path)), "client_code_or_manifest_binding_mismatch")
    runtime_checked = False
    if args.runtime_qualification:
        runtime_path = Path(args.runtime_qualification).absolute()
        runtime = sources.load(runtime_path)
        require(q.get("runtime_qualification_sha256") == digest(sources.raw(runtime_path)), "runtime_qualification_binding_mismatch")
        require(runtime.get("audit_verdict") == "PASS", "runtime_capability_not_qualified")
        runtime_checked = True
    token_log_path = getattr(args, "token_log", None)
    token_log = None
    if token_log_path:
        token_log_path = Path(token_log_path).absolute()
        sources.roots.append((token_log_path.parent, "token_identity"))
        token_log = sources.load(token_log_path)
        require(token_log.get("kind") == "CPU_processor_traffic_feature_log" and token_log.get("actual_native_V_populated") is False
                and integer(token_log.get("GPU_calls")) and token_log["GPU_calls"] == 0, "token_log_not_declared_CPU_expected_metadata")
    entities_path, schedule_path = relative(inputs, manifest["entities_file"]), relative(inputs, manifest["schedule_file"])
    selected_inventory = getattr(args, "input_inventory", None) or Path("prepared-manifest.json")
    inventory_path = Path(selected_inventory).absolute() if Path(selected_inventory).is_absolute() else relative(inputs, Path(selected_inventory).as_posix())
    require(inventory_path.resolve().is_relative_to(inputs.resolve()), "input_inventory_outside_inputs")
    if contract == "e3" and phase == "heldout":
        require(inventory_path.name == "runtime-inputs-manifest.json", "E3_heldout_requires_frozen_dynamic_inventory")
    inventory = sources.load(inventory_path)
    if token_log is not None:
        require(token_log.get("prepared_manifest_sha256") == digest(sources.raw(inputs/"prepared-manifest.json")), "token_log_static_prepared_SHA_mismatch")
    if contract == "e3":
        require(isinstance(expected_inputs_sha, str) and re.fullmatch(r"[0-9a-f]{64}", expected_inputs_sha), "E3_frozen_inputs_SHA_required")
    if expected_inputs_sha is not None:
        require(digest(sources.raw(inventory_path)) == expected_inputs_sha, "frozen_inputs_inventory_SHA_mismatch")
    entries = inventory.get("files")
    require(isinstance(entries, list) and entries, "complete_input_inventory_missing")
    inventory_labels = set()
    for entry in entries:
        label = entry.get("path")
        require(label not in inventory_labels, "duplicate_input_inventory_leaf")
        inventory_labels.add(label)
        data = sources.raw(relative(inputs, label))
        require(digest(data) == entry.get("sha256") and len(data) == entry.get("bytes"), "frozen_input_inventory_leaf_mismatch")
    actual_leaves = {p.relative_to(inputs).as_posix() for p in inputs.rglob("*") if p.is_file() and p != inventory_path}
    require(actual_leaves == inventory_labels, "input_inventory_leaf_set_mismatch")
    for key, path in (("entities", entities_path), ("schedule", schedule_path)):
        require(digest(sources.raw(path)) == manifest[key+"_sha256"] == run["source_sha256"].get(key), "prepared_source_binding_mismatch")
    entity_rows, schedule = sources.lines(entities_path), sources.lines(schedule_path)
    if token_log is not None:
        require(token_log.get("entities_sha256") == digest(sources.raw(entities_path)), "token_log_entities_SHA_mismatch")
    entities = {e["entity_id"]: e for e in entity_rows}
    require(len(entities) == len(entity_rows), "duplicate_entity")
    known = {}
    last_offset = -1
    for i, row in enumerate(schedule):
        require(integer(row.get("index")) and row["index"] == i and isinstance(row.get("request_id"), str) and row["request_id"] not in known
                and row.get("entity_id") in entities, "invalid_frozen_schedule")
        offset = row.get("offset_ns", 0)
        require(integer(offset) and offset >= 0 and offset >= last_offset, "invalid_or_nonmonotonic_schedule_offset")
        require(run["arrival_policy"] != "absolute_open_loop" or offset < run["duration_s"]*1e9, "open_arrival_outside_frozen_clock")
        last_offset = offset
        known[row["request_id"]] = row
    spec = importlib.util.spec_from_file_location("e2_frozen_wire", wire)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    body_hashes = {}
    for eid in {r["entity_id"] for r in schedule}:
        entity = entities[eid]
        image = sources.raw(relative(inputs, entity["image_relative_path"]))
        require(digest(image) == entity["image_sha256"], "actual_wire_image_differs")
        body_hashes[eid] = digest(module.payload_bytes(entity, image))
    events = sources.lines(run_dir/"events.jsonl")
    require(digest(sources.raw(run_dir/"events.jsonl")) == run.get("events_sha256"), "events_SHA_mismatch")
    outputs, expected_v = {}, {}
    for rid, row in known.items():
        e = entities[row["entity_id"]]
        require(row["payload_sha256"] == body_hashes[e["entity_id"]], "schedule_body_SHA_mismatch")
        require(e["generation"].get("model") == settings["model"], "wire_model_and_declared_runtime_mismatch")
        outputs[rid] = e["generation"]["max_tokens"]
        allowed_outputs = ((64, 192) if phase == "heldout" else (8,)) if contract == "e3" else ((8, 64) if phase == "heldout" else (8,))
        require(integer(outputs[rid]) and outputs[rid] in allowed_outputs, "unexpected_contract_output_class")
        require(e["generation"].get("ignore_eos") is True and finite(e["generation"].get("temperature")) and e["generation"].get("temperature") == 0
                and e["generation"].get("stream") is True and e["generation"].get("stream_options", {}).get("include_usage") is True,
                "E2_generation_policy_mismatch")
        if contract == "e3":
            require(e["generation"].get("chat_template_kwargs", {}).get("enable_thinking") is False, "E3_thinking_policy_mismatch")
        declared_v = e.get("requested_visual_tokens")
        if declared_v is None:
            declared_v = e.get("processor_expected_visual_tokens")
        expected_v[rid] = args.expected_v if args.expected_v is not None else declared_v
        require(expected_v[rid] is None or integer(expected_v[rid]) and expected_v[rid] > 0, "expected_V_metadata_not_positive_typed")
        if token_log is not None:
            feature = token_log.get("entities", {}).get(e["entity_id"])
            require(isinstance(feature, dict) and feature.get("error") is None and integer(feature.get("visual_tokens")) and feature["visual_tokens"] > 0,
                    "token_log_entity_expected_V_missing")
            require(feature.get("image_sha256") == e["image_sha256"] and feature.get("payload_sha256") == body_hashes[e["entity_id"]],
                    "token_log_image_or_body_SHA_mismatch")
            require(expected_v[rid] is None or expected_v[rid] == feature["visual_tokens"], "CPU_expected_V_differs_from_frozen_target")
            expected_v[rid] = feature["visual_tokens"]
    for row in events:
        if row.get("event") not in ("offered", "dispatch", "result"):
            continue
        rid = row.get("request_id")
        require(rid in known and row.get("entity_id") == known[rid]["entity_id"]
                and row.get("payload_sha256") == body_hashes[row["entity_id"]], "executed_request_identity_mismatch")
        if row["event"] == "dispatch":
            require(row.get("executed_payload_sha256") == row["payload_sha256"], "executed_body_hash_mismatch")
    roles, pid_roles = {}, {}
    for role in q.get("roles", []):
        key = (role.get("role"), role.get("instance"))
        require(key not in roles and integer(key[1]) and 1 <= key[1] <= 3, "duplicate_or_untyped_qualified_role")
        cfg_path = relative(dep, role["config_file"])
        cfg = sources.load(cfg_path)
        require(digest(sources.raw(cfg_path)) == role["config_sha256"], "role_config_SHA_mismatch")
        require(cfg.get("role") == key[0] and cfg.get("instance") == key[1] and cfg.get("encoder_max_seqs") == maximum
                and cfg.get("mode") == ("on" if key[0] == "encoder" else "off") and cfg.get("auxiliary_work_calls") == 0,
                "role_mode_B_or_auxiliary_contract_mismatch")
        require(integer(cfg.get("pool_workers")) and cfg["pool_workers"] == (4 if key[0] == "encoder" else 1), "E2_media_capacity_mismatch")
        require(type(role.get("native_profile_enabled")) is bool and role["native_profile_enabled"] is (key[0] == "encoder"), "E2_native_profile_role_mismatch")
        require(cfg.get("native_profile_enabled") is role["native_profile_enabled"], "role_config_native_flag_mismatch")
        roles[key] = {**role, "pool_workers": cfg["pool_workers"]}
        for pid in role.get("observed_pids", []):
            require(integer(pid) and pid > 0 and pid not in pid_roles, "PID_role_ownership_conflict")
            pid_roles[pid] = key
    expected_roles = {("encoder", i) for i in range(1, ne+1)} | {("pd", i) for i in range(1, npd+1)}
    require(set(roles) == expected_roles and all(r.get("observed_pids") for r in roles.values()), "four_role_source_map_incomplete")
    light, native = [], []
    for path in sorted((dep/"traces").rglob("*.jsonl")):
        for row in sources.lines(path):
            key = (row.get("role"), row.get("instance"))
            require(key in roles and row.get("pid") in pid_roles and pid_roles[row["pid"]] == key
                    and row.get("schema") == SCHEMA and row.get("config_sha256") == roles[key]["config_sha256"]
                    and row.get("deployment_id") == state["deployment_id"] and row.get("mode") == ("on" if key[0] == "encoder" else "off"),
                    "light_row_source_or_role_mismatch")
            if row.get("event") == "runtime_ready":
                require(type(row.get("native_profile_enabled")) is bool and row["native_profile_enabled"] is roles[key]["native_profile_enabled"]
                        and row.get("hook_source_sha256") == digest(sources.raw(hook)), "actual_child_native_flag_or_hook_mismatch")
            light.append(row)
    require(all(any((x.get("role"), x.get("instance")) == role and x.get("event") == "runtime_ready" for x in light)
                for role in roles), "actual_child_runtime_ready_missing")
    for path in sorted((dep/"epd-profile").rglob("*.jsonl")):
        for row in sources.lines(path):
            require(row.get("pid") in pid_roles, "native_PID_not_source_qualified")
            native.append({**row, "_role": pid_roles[row["pid"]]})
    require(light and native, "light_or_native_capture_missing")
    metrics = sources.lines(dep/"metrics.jsonl")
    j = journal_account(run, events, known, outputs, phase)
    try:
        a = resource_account(run, j, light, native, roles, maximum, expected_v)
    except InvalidEvidence as e:
        # A missing GPU/ownership/cache field cannot erase otherwise validated
        # request failures or make their observed SSE response equal zero/null.
        sources.recheck()
        return {"schema_version": 1, "kind": "source-bound-reduced-raw-profile", "analysis_version": VERSION,
            "contract": contract, "phase": phase, "B": "B"+str(maximum), "workload_id": run.get("workload_id"),
            "scientific_campaign_verdict": "INCONCLUSIVE", "counts": j["counts"], "completion_windows": j["windows"],
            "latency_all_primary_offer_cohort": j["latency"], "SLO_reference": j["SLO_reference"],
            "resources": None, "normalized_lane_ms": {name: None for name in CORE_LANES},
            "GPU_elapsed_ms_per_image": None, "CUDA_elapsed_ms_per_image": None,
            "native_E_ready": {"primary_count": None, "primary_rps": None, "capture_coverage_complete": False},
            "qualification": {"source_capture_protocol": "INCONCLUSIVE", "capture_complete": False,
                "calibration_fit_eligible": False, "missing": [str(e)], "PD_waiting_is_global_execution_gate": False},
            "static_inputs_sha256": digest(sources.raw(inputs/"prepared-manifest.json")),
            "input_inventory_sha256": digest(sources.raw(inventory_path)), "manifest_sha256": digest(sources.raw(manifest_path)),
            "token_log_sha256": digest(sources.raw(token_log_path)) if token_log_path else None,
            "source_sha256": sources.hashes, "analysis_source_sha256": digest(Path(__file__).read_bytes()),
            "scope": "Validated wire/client attempt arithmetic retained; failed resource/source ownership is unknown, never zero. No qualification or oracle imputation."}
    lo, hi = observation_interval(run, phase)
    queues = queue_summary(metrics, roles, lo, hi)
    if phase == "serial":
        queues["observation_clock"] = {"start_mono_ns": lo, "end_mono_ns": hi,
            "basis": "actual_finite_sequence_client_start_to_end",
            "configured_duration_seconds_is_timeout_cap": run["duration_s"],
            "not_a_serial_throughput_denominator": True}
    issues = list(a["resource_integrity_issues"])
    if not runtime_checked:
        issues.append("external_runtime_qualification_not_rehashed")
    if not a["native_E_ready"]["capture_coverage_complete"]:
        issues.append("native_output_ready_aggregate_conservation_incomplete")
    if queues["capture_qualification"] != "PASS":
        issues += queues["missing"]
    if phase != "serial" and run["end_mono_ns"] < run["admission_cutoff_mono_ns"]:
        issues.append("full_fixed_window_not_observed")
    if phase == "serial" and (not a["strict_serial_API_nonoverlap"] or len(j["offered"]) != 24):
        issues.append("strict_serial24_contract_not_met")
    if run.get("status") != "completed" or run.get("worker_exception_types"):
        issues.append("client_execution_not_completed")
    if not j["offered"]:
        issues.append("no_actual_offers")
    if run["arrival_policy"] == "closed_loop" and phase != "serial" and len(j["offered"]) == len(known):
        issues.append("reserved_schedule_exhausted_before_independent_cutoff_proof")
    if run["arrival_policy"] == "absolute_open_loop" and len(j["offered"]) != len(known):
        issues.append("frozen_open_arrivals_not_all_offered")
    capture = not issues
    fit_eligible = (capture and j["calibration_outcome_eligible"] and a["clean_resource_sample"]
                    and all(v is not None and v > 0 for v in a["normalized_lane_ms"].values()))
    anchor_values = {expected_v[r] for r in j["offered"] if expected_v[r] is not None}
    anchor = args.expected_v if args.expected_v is not None else next(iter(anchor_values)) if len(anchor_values) == 1 else None
    actual_anchor = int(next(iter(a["actual_native_V_histogram"]))) if len(a["actual_native_V_histogram"]) == 1 else None
    if phase != "heldout" and (anchor is None or actual_anchor != anchor):
        fit_eligible = False
    sources.recheck()
    return {"schema_version": 1, "kind": "source-bound-reduced-raw-profile", "analysis_version": VERSION, "contract": contract,
            "frozen_contract_identity": {"settings_sha256": digest(encoded(settings)), "expected_settings_sha256": expected_settings_sha,
                                         "expected_inputs_sha256": expected_inputs_sha, "clock_policy_from_explicit_contract": True},
            "scientific_campaign_verdict": "INCONCLUSIVE", "B": "B"+str(maximum), "phase": phase,
            "anchor_expected_V": anchor, "workload_id": run.get("workload_id"), "run_id": manifest.get("load_id"),
            "actual_anchor_V": actual_anchor,
            "expected_V_unknown_offered_count": sum(expected_v[r] is None for r in j["offered"]),
            "expected_V_source": "CPU_processor_traffic_feature_log" if token_log is not None else "frozen_target_metadata_or_unknown",
            "token_log_sha256": digest(sources.raw(token_log_path)) if token_log_path else None,
            "static_inputs_sha256": digest(sources.raw(inputs/"prepared-manifest.json")),
            "input_inventory_sha256": digest(sources.raw(inventory_path)), "input_inventory_file": inventory_path.relative_to(inputs).as_posix(),
            "manifest_sha256": digest(sources.raw(manifest_path)),
            "layout": {"encoders": ne, "pd": npd}, "runtime_identity": {"runtime_qualification_sha256": q.get("runtime_qualification_sha256"),
                "deployment_config_sha256": q["config_sha256"], "model": config.get("settings", {}).get("model"), "revision": config.get("settings", {}).get("revision"),
                "weight_manifest_scope": "Immutable declared config plus root runtime/host qualification chain; this reader does not infer actual weight bytes from the API model name."},
            "window": {k: run[k] for k in ("start_mono_ns", "admission_cutoff_mono_ns", "end_mono_ns", "drain_deadline_mono_ns")},
            "counts": {**j["counts"], **a.pop("counts")}, "completion_windows": j["windows"],
            "serial_api_mean_ms": a["serial_encoder_API_elapsed_ms_per_image"],
            "latency_all_primary_offer_cohort": j["latency"], "SLO_reference": j["SLO_reference"],
            **a, "encoder_only_interpretation": queues,
            "qualification": {"source_capture_protocol": "PASS" if capture else "INCONCLUSIVE", "capture_complete": capture,
                "calibration_fit_eligible": fit_eligible if phase != "heldout" else False,
                "actual_batching_observed": a["physical_forward_histograms"]["actual_max_batch_size"] is not None and a["physical_forward_histograms"]["actual_max_batch_size"] > 1,
                "missing": sorted(set(issues)), "PD_waiting_is_global_execution_gate": False},
            "source_sha256": sources.hashes, "analysis_source_sha256": digest(Path(__file__).read_bytes()),
            "limits": ["New E2 reader, not a modification or reclassification of the old frozen analyzer.",
                "Resource means transfer across workloads/configurations only conditionally; multiple-E role means do not prove independent shared-host scaling.",
                "GPU elapsed is unique-forward diagnostic, not device busy union; X-G is not measured CPU execution time.",
                "H/C/R native stages can be unbound/nested; absence is null, not zero, and no six-lane automatic graph discovery is claimed.",
                "PD=0 interpretation and finite E_API/SSE measurements are separate. No performance/quality PASS or validation-informed refit."]}


def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument("command", nargs="?", choices=["analyze"], default="analyze")
    for name in ("deployment", "run-dir", "inputs", "manifest", "output"):
        p.add_argument("--"+name, type=Path, required=True)
    p.add_argument("--phase", choices=["serial", "backlog", "heldout"], required=True)
    p.add_argument("--expected-v", type=int)
    p.add_argument("--contract", choices=["e2", "e3"], default="e2")
    p.add_argument("--expected-settings-sha256")
    p.add_argument("--expected-inputs-sha256")
    p.add_argument("--input-inventory", type=Path)
    p.add_argument("--token-log", type=Path)
    p.add_argument("--code-root", type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument("--runtime-qualification", type=Path)
    args = p.parse_args()
    require(not args.output.exists(), "output_must_be_fresh")
    require(not args.output.resolve().is_relative_to(args.inputs.resolve())
            and not args.output.resolve().is_relative_to(args.code_root.resolve()), "output_must_not_modify_prepared_or_code_tree")
    try:
        result = analyze(args)
    except Exception as e:
        observed_sources = getattr(args, "_reducer_sources", None)
        result = {"schema_version": 1, "analysis_version": VERSION, "scientific_campaign_verdict": "INCONCLUSIVE",
                  "contract": args.contract,
                  "qualification": {"source_capture_protocol": "INCONCLUSIVE", "capture_complete": False,
                                    "calibration_fit_eligible": False, "missing": [str(e) if isinstance(e, InvalidEvidence) else "evidence_IO_or_malformed_capture"]},
                  "failure_type": type(e).__name__, "analysis_source_sha256": digest(Path(__file__).read_bytes()),
                  "source_sha256": dict(observed_sources.hashes) if observed_sources is not None else {}}
    result["reduced_utc"] = datetime.now(timezone.utc).isoformat()
    with args.output.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(result, out, indent=2, allow_nan=False)
        out.write("\n")
        out.flush()
        os.fsync(out.fileno())
    print(json.dumps({"source_capture_protocol": result["qualification"]["source_capture_protocol"],
                      "scientific_campaign_verdict": "INCONCLUSIVE", "output_sha256": digest(args.output.read_bytes())}))


if __name__ == "__main__":
    main()
