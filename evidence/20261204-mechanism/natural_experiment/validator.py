"""Independent admitted-request and mechanism-trace consistency audit.

No numerical performance victory gate. Missing physical evidence is INCONCLUSIVE.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re

VERSION = "natural-1.0.0"
PARENT_VALIDATOR_SHA256 = "10cff6ad429fce194cde2fc01bf3209d1de0d0f41e97ed884c2e8d98ce25c17d"
FROZEN_CLIENT_SHA256 = "2ab947aef3df1815f0415536a8333309091b7198c430a3b35a32229dfd8df8cc"
STATUSES = ("success", "failed", "timeout", "unfinished", "not_dispatched")
HEX = re.compile(r"[0-9a-f]{64}")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def lines(path):
    rows, bad = [], 0
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError()
            rows.append(row)
        except (ValueError, TypeError):
            bad += 1
    return rows, bad


def integer(value):
    return type(value) is int and value >= 0


def finite(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def known(row):
    return integer(row.get("input_tokens")) and integer(row.get("output_tokens"))


def quantiles(values):
    values = sorted(v for v in values if finite(v))
    def q(p):
        if not values:
            return None
        position = (len(values) - 1) * p
        lo, hi = math.floor(position), math.ceil(position)
        return values[lo] + (position - lo) * (values[hi] - values[lo])
    return {"count": len(values), "p50": q(.5), "p90": q(.9), "p99": q(.99),
            "minimum": min(values) if values else None, "maximum": max(values) if values else None}


def audit(run_dir, input_manifest=None, trace_paths=(), native_paths=(), expected_hook=None, client_source=None, cache_paths=()):
    run_dir = Path(run_dir)
    checks, source = [], {}
    def check(name, verdict, **observed):
        checks.append({"id": name, "verdict": verdict, "observed": observed})
    def conclude(observations=None):
        counts = Counter(c["verdict"] for c in checks)
        return {"schema_version": 1, "validator_version": VERSION,
                "validator_sha256": digest(__file__), "parent_validator_sha256": PARENT_VALIDATOR_SHA256, "campaign_verdict": "INCONCLUSIVE",
                "audit_verdict": "FAIL" if counts["FAIL"] else "INCONCLUSIVE" if counts["INCONCLUSIVE"] else "PASS",
                "scope": "Consistency and declared-workload audit only; no capacity victory, answer quality, or stationary SLO qualification.",
                "scientific_qualification": {"serial_to_backlog_transfer": "assumption_to_test", "PD_headroom_and_predicted_resource_backlog": "requires_independent_telemetry_review", "observer_off_systematic_overhead": "unknown_unmeasured", "scope": "shared_observer_instrumented_synthetic_system"},
                "checks": checks, "check_counts": dict(counts), "source_sha256": source,
                **(observations or {})}
    try:
        run = load(run_dir / "run.json")
        events, malformed = lines(run_dir / "events.jsonl")
        source.update({"run.json": digest(run_dir / "run.json"), "events.jsonl": digest(run_dir / "events.jsonl")})
    except (OSError, ValueError, TypeError):
        check("client_files", "INCONCLUSIVE", reason="missing_or_malformed_client_files")
        return conclude()
    check("client_jsonl", "FAIL" if malformed else "PASS", malformed_records=malformed)
    phase, duration = run.get("phase"), run.get("duration_s")
    serial = phase in ("serial2304", "isolated")
    backlog = phase == "backlog2304"
    service = phase == "service"
    wanted_v = 2304
    shape = ((serial and run.get("concurrency") == 1 and run.get("request_limit") == 24 and duration == 120)
             or (backlog and run.get("concurrency") == 32 and run.get("request_limit") == 0 and duration == 20
                 and run.get("primary_start_s") == 0 and run.get("primary_end_s") == 20)
             or (service and run.get("concurrency") == 32 and run.get("request_limit") == 0 and duration == 180
                 and run.get("primary_start_s") == 30 and run.get("primary_end_s") == 150))
    shape &= run.get("drain_s") == 30 and (wanted_v is None or run.get("requested_visual_tokens") == wanted_v)
    generation = run.get("generation", {})
    shape &= type(generation.get("max_tokens")) is int and generation.get("max_tokens") == 8 and generation.get("ignore_eos") is True
    check("phase_and_load_contract", "PASS" if shape else "FAIL", phase=phase, serial=serial)
    natural_config = bool(expected_hook) and expected_hook.get("case") == "N" and expected_hook.get("pool_workers") in (1, 4) and run.get("cell") == "N" + str(expected_hook.get("pool_workers"))
    check("natural_N_pool_configuration", "PASS" if natural_config else "FAIL" if expected_hook else "INCONCLUSIVE")
    command_path = run_dir.parent / "command-contract.jsonl"
    if command_path.exists():
        commands, bad_commands = lines(command_path)
        source["natural_command_contract"] = digest(command_path)
        command_ok = not bad_commands and len(commands) == 4 and {row.get("label") for row in commands} == {"encoder", "pd-1", "pd-2", "pd-3"}
        command_ok &= all(row.get("changed_flag_only") == "--mm-processor-kwargs" and row.get("before") == {"min_pixels":784,"max_pixels":4064256}
                          and row.get("after") == {"min_pixels":1806336,"max_pixels":1806336}
                          and row.get("frozen_main_pool_sha256") == "3d320f62152d5bba952b36131b2d075f597a3f77c3810ec21febaad96a416f02"
                          and HEX.fullmatch(str(row.get("before_command_sha256", ""))) and HEX.fullmatch(str(row.get("after_command_sha256", "")))
                          and row["before_command_sha256"] != row["after_command_sha256"] for row in commands)
        check("natural_processor_command_contract", "PASS" if command_ok else "FAIL", records=len(commands), malformed=bad_commands)
    else:
        check("natural_processor_command_contract", "INCONCLUSIVE", reason="command_contract_not_captured")
    start, cutoff, deadline, end = (run.get(k) for k in ("start_mono_ns", "admission_cutoff_mono_ns", "drain_deadline_mono_ns", "end_mono_ns"))
    times_ok = all(integer(v) for v in (start, cutoff, deadline, end)) and start < cutoff < deadline and start <= end
    if times_ok:
        times_ok &= cutoff == start + round(duration * 1e9) and deadline == cutoff + round(run["drain_s"] * 1e9)
    check("run_clock_contract", "PASS" if times_ok else "FAIL")
    if not times_ok:
        return conclude()
    prefix = f"mech3-{phase}-{run.get('cell')}-{run.get('seed')}-"
    n = run.get("admitted_count")
    identities_ok = run.get("request_id_prefix") == prefix and run.get("index_start") == 0 and integer(n)
    check("admitted_identity_contract", "PASS" if identities_ok else "FAIL")
    if not identities_ok:
        return conclude()
    ids = [prefix + f"{i:06d}" for i in range(n)]
    expected_ids = set(ids)
    admitted, dispatched, terminal, firsts = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    unknown_events, foreign = 0, 0
    for row in events:
        name, key = row.get("event"), row.get("request_id")
        if name not in ("admit", "dispatch", "result", "not_dispatched", "first_token"):
            unknown_events += 1
            continue
        if key not in expected_ids:
            foreign += 1
            continue
        if name == "admit":
            admitted[key].append(row)
        elif name == "dispatch":
            dispatched[key].append(row)
        elif name == "first_token":
            firsts[key].append(row)
        else:
            terminal[key].append(row)
    # A dispatch containing an admission clock is accepted for the documented
    # single-event interface; explicit admit records are authoritative when present.
    admissions = {key: admitted[key] or dispatched[key] for key in ids}
    missing_admit = sum(not admissions[key] for key in ids)
    duplicate_admit = sum(len(admissions[key]) > 1 for key in ids)
    missing_terminal = sum(not terminal[key] for key in ids)
    duplicate_terminal = sum(len(terminal[key]) > 1 for key in ids)
    check("per_admitted_id_accounting", "FAIL" if foreign or unknown_events or missing_admit or duplicate_admit or missing_terminal or duplicate_terminal else "PASS",
          admitted_count=n, missing_admissions=missing_admit, duplicate_admissions=duplicate_admit,
          missing_terminals=missing_terminal, duplicate_terminals=duplicate_terminal, foreign_records=foreign, unknown_events=unknown_events)
    chronology, identity_errors, cutoff_errors, timing_errors = 0, 0, 0, 0
    active_changes, indexed, latency = [], {}, defaultdict(list)
    for i, key in enumerate(ids):
        admission = admissions[key][0] if admissions[key] else {}
        result = terminal[key][0] if terminal[key] else {}
        indexed[key] = result
        admitted_at, done = admission.get("admitted_mono_ns"), result.get("done_mono_ns")
        if admission.get("index") != i or result.get("index") != i:
            identity_errors += 1
        if not integer(admitted_at) or not start <= admitted_at < cutoff:
            cutoff_errors += 1
        if not integer(done) or not integer(admitted_at) or not admitted_at <= done <= end:
            chronology += 1
        if integer(admitted_at):
            active_changes.append((admitted_at, 1))
            active_changes.append((done if integer(done) else end, -1))
        if result.get("status") not in STATUSES or len(dispatched[key]) > 1 or len(firsts[key]) > 1:
            identity_errors += 1
        dispatch = dispatched[key][0] if dispatched[key] else {}
        actual = dispatch.get("actual_dispatch_mono_ns")
        if result.get("status") != "not_dispatched" and not integer(actual):
            chronology += 1
        if integer(actual) and (not integer(admitted_at) or not integer(done) or not admitted_at <= actual <= done):
            chronology += 1
        if integer(actual) and result.get("actual_dispatch_mono_ns") != actual:
            chronology += 1
        first = result.get("first_token_mono_ns")
        if firsts[key] and firsts[key][0].get("first_token_mono_ns") != first:
            chronology += 1
        if result.get("status") == "success":
            if result.get("finish_reason") not in ("stop", "length") or result.get("sse_done_marker") is not True:
                identity_errors += 1
            if not all(integer(v) for v in (actual, first, done)) or not actual <= first <= done:
                chronology += 1
            else:
                calculated = {"ttft_ms": (first - actual) / 1e6, "e2e_ms": (done - actual) / 1e6}
                if known(result) and result["output_tokens"] > 1:
                    calculated["tpot_ms"] = (done - first) / 1e6 / (result["output_tokens"] - 1)
                for field, value in calculated.items():
                    if not finite(result.get(field)) or not math.isclose(result[field], value, abs_tol=1e-5, rel_tol=1e-9):
                        timing_errors += 1
                    latency[field].append(value)
                latency["admission_ttft_ms"].append((first - admitted_at) / 1e6)
    active = peak = 0
    for stamp, delta in sorted(active_changes, key=lambda item: (item[0], item[1])):
        active += delta
        peak = max(peak, active)
    check("lifecycle_and_contiguous_indices", "FAIL" if chronology or identity_errors else "PASS", chronology_errors=chronology, identity_errors=identity_errors)
    check("admission_cutoff_and_concurrency", "FAIL" if cutoff_errors or peak > run["concurrency"] else "PASS", cutoff_errors=cutoff_errors, observed_peak_inflight=peak)
    check("latency_recomputation", "FAIL" if timing_errors else "PASS", mismatches=timing_errors)
    worker_errors = run.get("worker_exception_types")
    check("client_worker_exceptions", "PASS" if worker_errors == [] else "FAIL" if worker_errors else "INCONCLUSIVE", exception_count=len(worker_errors) if isinstance(worker_errors, list) else None)
    full = (run.get("status") == "completed" and ((serial and n == 24) or (not serial and end >= cutoff)))
    check("complete_observation", "PASS" if full else "INCONCLUSIVE", client_status=run.get("status"), end_reached_cutoff=end >= cutoff)
    policy_times = all(integer(run.get(k)) for k in ("admissions_closed_mono_ns", "drain_stop_mono_ns"))
    check("symmetric_stop_observation", "PASS" if policy_times else "INCONCLUSIVE",
          reason=None if policy_times else "actual_admission_close_and_drain_stop_not_recorded")
    input_errors = 0
    if input_manifest:
        input_manifest = Path(input_manifest)
        manifest = load(input_manifest)
        source["input_manifest"] = digest(input_manifest)
        input_errors += source["input_manifest"] != run.get("input_manifest_sha256")
        entries = {entry["path"]: entry for entry in manifest.get("entries", [])}
        hashes = {}
        for key in ids:
            row = admissions[key][0] if admissions[key] else {}
            entry = entries.get(row.get("entity_id"))
            if entry is None or entry.get("visual_tokens") != run.get("requested_visual_tokens") or (entry.get("index", -1) >= 4) != (phase in ("service", "isolated")):
                input_errors += 1
                continue
            path = (input_manifest.parent / entry["path"]).resolve()
            if not path.is_relative_to(input_manifest.parent.resolve()) or not path.is_file() or digest(path) != entry["sha256"]:
                input_errors += 1
                continue
            if entry["path"] not in hashes:
                import base64
                body = {**manifest["generation"], "messages": [{"role": "user", "content": [
                    {"type": "text", "text": manifest["prompt"]},
                    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode()}}]}]}
                hashes[entry["path"]] = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
            actual_hash = (dispatched[key][0] if dispatched[key] else {}).get("executed_payload_sha256")
            if row.get("payload_sha256") != hashes[entry["path"]] or (dispatched[key] and actual_hash != hashes[entry["path"]]):
                input_errors += 1
        check("frozen_images_and_executed_payloads", "FAIL" if input_errors else "PASS", mismatches=input_errors)
    else:
        check("frozen_images_and_executed_payloads", "INCONCLUSIVE", reason="input_manifest_not_supplied")
    if input_manifest:
        recipe_errors = []
        try:
            from PIL import Image
            frozen = load(input_manifest)
            inventory = frozen.get("entries", [])
            if len(inventory) != 8 or {row.get("index") for row in inventory} != set(range(8)) or len({row.get("path") for row in inventory}) != 8:
                recipe_errors.append("eight_unique_recipe_entries_required")
            for entry in inventory:
                image_path = (Path(input_manifest).parent / entry["path"]).resolve()
                if not image_path.is_relative_to(Path(input_manifest).parent.resolve()):
                    raise ValueError("image reference escapes input root")
                if entry.get("visual_tokens") != 2304 or entry.get("pixels") != [5600, 5600]:
                    recipe_errors.append("declared_fixed_recipe_mismatch")
                with Image.open(image_path) as image:
                    if image.format != "JPEG" or image.size != (5600, 5600):
                        recipe_errors.append("actual_JPEG_geometry_mismatch")
                    if any(lo != hi for lo, hi in image.convert("RGB").getextrema()):
                        recipe_errors.append("actual_source_pixels_not_solid_RGB")
        except (OSError, ValueError, KeyError, TypeError, ImportError):
            recipe_errors.append("recipe_evidence_missing_or_invalid")
        check("natural_fixed_source_image_recipe", "FAIL" if recipe_errors else "PASS", errors=recipe_errors,
              source_geometry=[5600,5600], actual_encoder_V_requires_native_tokens=True)
    else:
        check("natural_fixed_source_image_recipe", "INCONCLUSIVE", reason="input_manifest_missing")
    if client_source:
        source["client_source"] = digest(client_source)
        check("client_source_binding", "PASS" if source["client_source"] == run.get("source_sha256") == FROZEN_CLIENT_SHA256 else "FAIL")
    else:
        check("client_source_binding", "INCONCLUSIVE", reason="client_source_not_supplied")
    counts = Counter(row.get("status", "missing_terminal") for row in indexed.values())
    unknown = sum(row.get("status") == "success" and not known(row) for row in indexed.values())
    outputs = Counter(row.get("output_tokens") for row in indexed.values() if row.get("status") == "success" and known(row))
    check("actual_output_budget", "FAIL" if any(count != 8 for count in outputs) else "INCONCLUSIVE" if unknown else "PASS", unknown_success_usage=unknown, output_token_counts=dict(outputs))
    windows = {}
    if not serial:
        for label, lo, hi in (("full", 0, duration), ("primary", run["primary_start_s"], run["primary_end_s"])):
            begin, finish = start + round(lo * 1e9), start + round(hi * 1e9)
            cohort = [key for key in ids if admissions[key] and integer(admissions[key][0].get("admitted_mono_ns")) and begin <= admissions[key][0]["admitted_mono_ns"] < finish]
            completions = sum(row.get("status") == "success" and integer(row.get("done_mono_ns")) and begin <= row["done_mono_ns"] < finish for row in indexed.values())
            compliant = sum(indexed[key].get("status") == "success" and known(indexed[key]) and all(finite(indexed[key].get(k)) for k in ("ttft_ms", "tpot_ms")) and indexed[key]["ttft_ms"] <= 2000 and indexed[key]["tpot_ms"] <= 50 for key in cohort)
            windows[label] = {"interval_s": [lo, hi], "fixed_seconds": hi - lo, "admitted_cohort": len(cohort),
                "outcomes": {s: sum(indexed[key].get("status", "missing_terminal") == s for key in cohort) for s in (*STATUSES, "missing_terminal")},
                "unknown_usage": sum(not known(indexed[key]) for key in cohort), "joint_reference_violations": len(cohort) - compliant,
                "completion_time_count": completions, "completion_time_throughput_rps": completions / (hi - lo),
                "cohort_successes_including_drain": sum(indexed[key].get("status") == "success" for key in cohort)}
    trace_result = audit_trace(trace_paths, native_paths, expected_hook, prefix, indexed, run, source, check, cache_paths)
    return conclude({"phase": phase, "cell": run.get("cell"), "seed": run.get("seed"), "admitted_count": n,
                     "outcomes": {s: counts.get(s, 0) for s in (*STATUSES, "missing_terminal")},
                     "known_usage_successes": counts["success"] - unknown, "windows": windows,
                     "timing_ms_all_successful": {k: quantiles(v) for k, v in latency.items()}, "mechanism_trace": trace_result})


def audit_trace(paths, native_paths, config, prefix, terminal, run, source, check, cache_paths=()):
    if not paths:
        check("physical_trace_coverage", "INCONCLUSIVE", reason="mechanism_trace_not_supplied")
        return {}
    rows, native, malformed = [], [], 0
    for label, files, target in (("trace", paths, rows), ("native", native_paths, native)):
        for i, path in enumerate(files):
            parsed, bad = lines(path)
            target.extend(parsed)
            malformed += bad
            source[f"{label}-{i}"] = digest(path)
    pattern = re.compile(re.escape(prefix) + r"(\d{6,})(?::0:[0-9a-f]{6})?(?:-[0-9a-f]{8})?")
    def identify(value):
        if not isinstance(value, str):
            return None
        value = value.removeprefix("chatcmpl-")
        match = pattern.fullmatch(value)
        key = prefix + f"{int(match[1]):06d}" if match else None
        return key if key in terminal else None
    per = defaultdict(lambda: defaultdict(list))
    bad_schema, guards, foreign = malformed, 0, 0
    for row in rows:
        if row.get("schema") != "epd-mechanism-v1":
            bad_schema += 1
            continue
        if row.get("event") == "guard_failure":
            guards += 1
        names = row.get("request_ids", [row.get("request")])
        if not isinstance(names, list):
            bad_schema += 1
            continue
        mapped = [identify(value) for value in names]
        if row.get("scientific") is True and any(isinstance(value, str) and value.removeprefix("chatcmpl-").startswith(prefix) and key is None for value, key in zip(names, mapped)):
            foreign += 1
        for key in mapped:
            if key is not None:
                per[key][row.get("event")].append(row)
    check("mechanism_trace_schema_and_guards", "FAIL" if bad_schema or guards or foreign else "PASS", malformed=bad_schema, guard_failures=guards, unmapped_scientific=foreign)
    natural_aux = sum(row.get("event") == "cpu_work" for row in rows)
    worker_aux = [row.get("auxiliary_work_calls") for row in rows if row.get("event") == "worker_span"]
    worker_aux_unknown = sum(not integer(value) for value in worker_aux)
    worker_aux_nonzero = sum(integer(value) and value != 0 for value in worker_aux)
    check("natural_zero_auxiliary_work_all_admitted", "FAIL" if natural_aux or worker_aux_nonzero else "INCONCLUSIVE" if worker_aux_unknown else "PASS",
          auxiliary_calls_all_deployment_phases=natural_aux, worker_nonzero_counters=worker_aux_nonzero, worker_unknown_counters=worker_aux_unknown)
    errors, missing, work_errors = 0, 0, 0
    case = config.get("case") if config else None
    for key, outcome in terminal.items():
        events = per[key]
        if outcome.get("status") != "success":
            continue
        physical = events["physical_forward"]
        workers = events["worker_span"]
        missing += not physical or not workers or not events["api_span"] or not events["api_observed"]
        errors += len(events["api_span"]) > 1 or len(events["api_observed"]) > 1 or any(row.get("engine_input_count") != 1 for row in events["api_observed"])
        errors += len(physical) != 1 or any(row.get("status") != "completed" or row.get("items") != 1 for row in physical)
        errors += len(workers) != 1 or any(row.get("successful_forward_items") != 1 or row.get("successful_forward_calls") != 1 or row.get("failed_forward_calls") != 0 for row in workers)
        work = events["cpu_work"]
        if case == "N":
            work_errors += bool(work)
        elif case in ("P", "X"):
            work_errors += len(work) != 1
            for row in work:
                expected_placement = "front_pool" if case == "P" else "worker"
                work_errors += row.get("placement") != expected_placement or row.get("status") != "completed"
                work_errors += row.get("repeats") != config.get("repeats") or row.get("completed_repeats") != config.get("repeats")
                work_errors += row.get("rgb_digest") != config.get("fixture_rgb_sha256")
                work_errors += not all(integer(row.get(k)) for k in ("start_ns", "end_ns", "thread_cpu_ns"))
                if case == "P":
                    work_errors += not integer(row.get("submitted_ns"))
                if all(integer(row.get(k)) for k in ("start_ns", "end_ns")):
                    submitted = row.get("submitted_ns") if integer(row.get("submitted_ns")) else row["start_ns"]
                    work_errors += not submitted <= row["start_ns"] <= row["end_ns"]
                    if case == "X" and len(workers) == 1:
                        work_errors += not workers[0]["start_ns"] <= row["start_ns"] <= row["end_ns"] <= workers[0]["end_ns"]
                        work_errors += (row.get("pid"), row.get("tid")) != (workers[0].get("pid"), workers[0].get("tid"))
                        work_errors += any(row["start_ns"] < forward["end_ns"] for forward in physical)
                    if case == "P" and len(workers) == 1:
                        work_errors += row["end_ns"] > workers[0]["start_ns"]
        for row in sum(events.values(), []):
            if config:
                work_errors += row.get("case") != case or row.get("pool_workers") != config.get("pool_workers") or row.get("fixture_sha256") != config.get("fixture_sha256") or (config.get("_config_sha256") is not None and row.get("config_sha256") != config["_config_sha256"])
    media_missing = media_wrong = 0
    for key, outcome in terminal.items():
        if outcome.get("status") != "success":
            continue
        media = per[key]["native_media"]
        queued = per[key]["native_media_queued"]
        media_missing += not media or not queued
        media_wrong += len(media) > 1 or len(queued) > 1
        for row in queued:
            media_wrong += bool(config) and row.get("actual_pool_workers") != config.get("pool_workers")
            media_wrong += not integer(row.get("submitted_ns"))
        for row in media:
            media_wrong += row.get("status") not in ("completed", "returned", "success")
            media_wrong += not all(integer(row.get(k)) for k in ("start_ns", "end_ns", "thread_cpu_ns"))
    check("native_media_pool_observation", "FAIL" if media_wrong else "INCONCLUSIVE" if media_missing else "PASS", missing_successes=media_missing, mismatches=media_wrong)
    check("one_actual_forward_per_success", "FAIL" if errors else "INCONCLUSIVE" if missing else "PASS", mismatches=errors, incomplete_successes=missing)
    check("probe_work_and_ownership", "FAIL" if work_errors else "PASS" if config else "INCONCLUSIVE", mismatches=work_errors, expected_config_supplied=bool(config))
    tokens = defaultdict(list)
    gpu = defaultdict(list)
    for row in native:
        if row.get("stage") == "tokens":
            key = identify(row.get("request_id"))
            if key:
                tokens[key].append(row.get("visual_tokens"))
        if row.get("stage") == "worker":
            for name in row.get("request_ids", []):
                key = identify(name)
                if key:
                    gpu[key].append(row.get("gpu_ms"))
    token_missing = sum(not tokens[key] for key, row in terminal.items() if row.get("status") == "success")
    token_wrong = sum(len(values) > 1 or any(type(value) is not int or value != run.get("requested_visual_tokens") for value in values) for values in tokens.values())
    check("actual_visual_tokens", "FAIL" if token_wrong else "INCONCLUSIVE" if token_missing else "PASS", missing_successes=token_missing, mismatches=token_wrong, requested_is_not_actual=True)
    gpu_missing = sum(not gpu[key] or any(not finite(value) for value in gpu[key]) for key, row in terminal.items() if row.get("status") == "success")
    check("native_gpu_duration_coverage", "INCONCLUSIVE" if gpu_missing else "PASS", missing_successes=gpu_missing)
    cache = defaultdict(list)
    cache_bad = 0
    for i, path in enumerate(cache_paths):
        parsed, bad = lines(path)
        cache_bad += bad
        source[f"cache-{i}"] = digest(path)
        for row in parsed:
            key = identify(row.get("request"))
            if key and row.get("stage") in ("ec_miss", "ec_hit", "resident"):
                cache[key].append(row)
    cache_missing = cache_hits = cache_extra = 0
    for key, outcome in terminal.items():
        if outcome.get("status") != "success":
            continue
        initial = {}
        for row in sorted(cache[key], key=lambda r: r.get("time_ns", 0)):
            initial.setdefault(str(row.get("image")), row)
        cache_missing += not initial
        cache_extra += len(initial) > 1
        cache_hits += any(row["stage"] != "ec_miss" for row in initial.values())
    check("cold_cache_first_decisions", "FAIL" if cache_bad or cache_hits or cache_extra else "INCONCLUSIVE" if cache_missing or not cache_paths else "PASS",
          missing_successes=cache_missing, first_cache_hits=cache_hits, extra_images=cache_extra, malformed=cache_bad)
    return {"mapped_admitted_requests": len(per), "actual_visual_token_values": dict(Counter(value for values in tokens.values() for value in values)),
            "physical_successful_items": sum(row.get("items", 0) for row in rows if row.get("event") == "physical_forward" and row.get("status") == "completed" and any(identify(name) for name in row.get("request_ids", []))),
            "limitation": "All non-success records remain in client accounting; successful request coverage is not a claim of quality or stationary capacity. Cache/resource-demand reduction requires its own bound source events."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--input-manifest", type=Path)
    parser.add_argument("--client-source", type=Path)
    parser.add_argument("--trace", type=Path, action="append", default=[])
    parser.add_argument("--native-trace", type=Path, action="append", default=[])
    parser.add_argument("--cache-trace", type=Path, action="append", default=[])
    parser.add_argument("--expected-hook", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Refuse to overwrite an audit report")
    expected = load(args.expected_hook) if args.expected_hook else None
    if expected is not None:
        expected["_config_sha256"] = digest(args.expected_hook)
    try:
        report = audit(args.run_dir, args.input_manifest, args.trace, args.native_trace,
                       expected, args.client_source, args.cache_trace)
    except (OSError, ValueError, TypeError, KeyError) as error:
        report = {"schema_version":1,"validator_version":VERSION,"validator_sha256":digest(__file__),
                  "parent_validator_sha256":PARENT_VALIDATOR_SHA256,"audit_verdict":"INCONCLUSIVE","campaign_verdict":"INCONCLUSIVE",
                  "reason":"required_capture_missing_or_malformed","error_type":type(error).__name__,"checks":[]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"audit_verdict": report["audit_verdict"], "campaign_verdict": report["campaign_verdict"], "checks": report["check_counts"]}))


if __name__ == "__main__":
    main()
