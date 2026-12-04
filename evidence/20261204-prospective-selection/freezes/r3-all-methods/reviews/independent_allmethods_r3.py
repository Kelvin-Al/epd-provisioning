"""Offline R3 all-methods freeze review; never opens heldout outcome directories.

No campaign implementation is imported. Native/cache qualifications remain the
upstream frozen auditor's responsibility; SSE arithmetic is replayed independently.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

VERSION = "independent-allmethods-r3-1.0.0"
WORKLOADS = ("frontend_png_o8", "decoder_jpeg_o64")
CONFIGS = ("e1m1", "e1m4", "e2m1", "e2m4")
OLD_CANDIDATE = "7f1cdc2f462d158e56d625d59fcdbb902a587e685303e6af33ae2b2739da5b7a"
OLD_READY = "232a8387a6a25c2784ae7c22e05d50cc99d36389282f076fb8c32afe97942b4c"
RESUME_APPROVAL = "cd900c7b77db05fe510697820437d070e1e369047e85ca7468d3cebf2726b59e"
PRIOR_HOURS = (231 + 2004) * 4 / 3600


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def safe(root, label):
    require(isinstance(label, str) and not Path(label).is_absolute() and "\\" not in label,
            "nonrelative or nonportable capture path")
    root = Path(root).resolve()
    target = (root / label).resolve()
    require(target.is_relative_to(root) and target != root, "capture path escape")
    return target


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


class Reader:
    def __init__(self):
        self.files = {}

    def bytes(self, path):
        path = Path(path).resolve()
        data = path.read_bytes()
        value = hashlib.sha256(data).hexdigest()
        previous = self.files.setdefault(path, value)
        require(value == previous, "input changed during audit")
        return data

    def sha(self, path):
        return hashlib.sha256(self.bytes(path)).hexdigest()

    def json(self, path):
        return json.loads(self.bytes(path))

    def lines(self, path):
        return [json.loads(line) for line in self.bytes(path).splitlines() if line.strip()]

    def unchanged(self):
        require(all(digest(path) == value for path, value in self.files.items()),
                "capture changed before audit completion")


def rank_scores(rows):
    """Independent selection sort with the frozen max-relative tolerance rule."""
    remaining = {row["config_id"]: row for row in rows}
    require(len(remaining) == len(rows) and set(remaining) <= set(CONFIGS), "duplicate/unknown configuration")
    ranked = []
    while remaining:
        maximum = max(row["score_rps"] for row in remaining.values())
        require(math.isfinite(maximum) and maximum >= 0, "nonfinite/negative score")
        group = [c for c in CONFIGS if c in remaining and maximum - remaining[c]["score_rps"] <= 1e-12]
        for config in group:
            ranked.append(remaining.pop(config))
    return ranked


def expected_ranking(profiles):
    reasons = []
    rows = []
    for config in CONFIGS:
        matches = [p for p in profiles if p["config_id"] == config]
        if len(matches) != 1:
            reasons.append("configuration_profile_missing_or_duplicate")
            continue
        p = matches[0]
        if not p["qualified"]:
            reasons.append("empirical_capture_unqualified")
        windows = p["windows"]
        if len(windows) != 2 or {w["load_id"] for w in windows} != {"low", "high"}:
            reasons.append("empirical_two_loads_missing")
            continue
        if any(type(w.get("SLO_good_completion_count")) is not int or w["SLO_good_completion_count"] < 0
               or w.get("seconds") != 30 for w in windows):
            reasons.append("empirical_fixed_window_count_unknown")
            continue
        # Sum integer completion counts first, then divide by the joint60s exposure.
        score = sum(w["SLO_good_completion_count"] for w in windows) / 60
        rows.append({"config_id": config, "score_rps": score, "profile_sha256": p["profile_sha256"]})
    rows = rank_scores(rows)
    eligible = len(rows) == 4 and not reasons
    return {"status": "frozen_calibration_recommendation" if eligible else "ABSTAIN",
            "recommended_config": rows[0]["config_id"] if eligible else None,
            "ranking": rows, "reasons": sorted(set(reasons))}


def replay_window(run, journal, schedule, entities):
    """30s DONE-window arithmetic from independent wire milestone rows."""
    require(run.get("arrival_policy") == "absolute_open_loop" and run.get("phase") == "calibration_open"
            and run.get("block") == 0 and run.get("duration_s") == 30
            and run.get("primary_start_s") == 0 and run.get("primary_end_s") == 30
            and run.get("max_inflight") == 256, "not the frozen calibration-open protocol")
    start, cutoff = run["start_mono_ns"], run["admission_cutoff_mono_ns"]
    require(type(start) is int and cutoff == start + 30_000_000_000
            and run["end_mono_ns"] >= cutoff, "truncated admission window")
    require(run["slo"] == {"e2e_ms": None, "tpot_ms": 50, "ttft_clock": "planned_offer", "ttft_ms": 2000},
            "reference SLO differs")
    expected = {row["request_id"]: row for row in schedule}
    require(len(expected) == len(schedule), "duplicate schedule request")
    require(len(journal) == len({row["record_seq"] for row in journal}) and
            [row["record_seq"] for row in journal] == sorted(row["record_seq"] for row in journal),
            "journal sequence duplicate or out of order")
    grouped = defaultdict(lambda: defaultdict(list))
    for row in journal:
        require(row["request_id"] in expected, "foreign request in calibration journal")
        grouped[row["request_id"]][row["event"]].append(row)
    require(set(grouped) == set(expected), "missing planned request journal")
    statuses = Counter()
    good_count = success_count = good_drain = unknown = 0
    max_done = cutoff
    for request, planned in expected.items():
        events = grouped[request]
        require(len(events["offered"]) == len(events["result"]) == 1, "offered/terminal conservation differs")
        offered, terminal = events["offered"][0], events["result"][0]
        entity = entities.get(planned["entity_id"])
        require(entity is not None, "heldout/unknown calibration entity")
        require(terminal["entity_id"] == offered["entity_id"] == planned["entity_id"], "entity identity differs")
        for row in (offered, terminal, *events["dispatch"]):
            require(row.get("payload_sha256") == entity["payload_sha256"] and
                    row.get("planned_dispatch_mono_ns") == start + planned["offset_ns"],
                    "scheduled wire/planned clock differs")
        require(len(events["dispatch"]) <= 1, "duplicate dispatch")
        for row in events["dispatch"]:
            require(row.get("executed_payload_sha256") == entity["payload_sha256"], "executed payload differs")
        status = terminal.get("status", "unknown")
        statuses[status] += 1
        done_clock = terminal.get("done_mono_ns")
        if type(done_clock) is int:
            max_done = max(max_done, done_clock)
        if status != "success":
            continue
        require(len(events["dispatch"]) == 1, "successful request lacked dispatch")
        first, last, done = (events[k] for k in ("sse_first_content", "final_last_content", "sse_done"))
        require(len(first) == len(last) == len(done) == 1 and events["sse_usage"] and events["sse_finish"],
                "successful SSE milestones missing/duplicate")
        f, g, d = first[0]["time_ns"], last[0]["last_content_mono_ns"], done[0]["time_ns"]
        usage = events["sse_usage"][-1]
        prompt, tokens = usage.get("input_tokens"), usage.get("output_tokens")
        plan, actual = terminal["planned_dispatch_mono_ns"], terminal["actual_dispatch_mono_ns"]
        if any(type(x) is not int for x in (f, g, d, prompt, tokens, plan, actual)):
            unknown += 1
            raise ValueError("successful usage/clock unknown")
        require(plan <= actual <= f <= g <= d and prompt >= 0 and tokens == entity["generation"]["max_tokens"]
                and tokens >= 2, "successful usage/output/clocks differ")
        require(terminal.get("first_token_mono_ns") == f and terminal.get("last_token_mono_ns") == g
                and terminal.get("done_mono_ns") == d and terminal.get("input_tokens") == prompt
                and terminal.get("output_tokens") == tokens and terminal.get("sse_done_marker") is True
                and terminal.get("finish_reason") == events["sse_finish"][-1].get("finish_reason")
                and terminal["finish_reason"] in ("stop", "length"), "terminal differs from SSE milestones")
        seal = {"record_seq": last[0]["record_seq"], "sha256": hashlib.sha256(canonical(last[0])).hexdigest()}
        require(terminal.get("last_content_milestone") == seal and last[0]["sealed_at_ns"] == d
                and first[0]["record_seq"] < last[0]["record_seq"] < done[0]["record_seq"] < terminal["record_seq"],
                "last-content immutable seal differs")
        eligible = (f - plan) <= 2_000_000_000 and (g - f) <= 50_000_000 * (tokens - 1)
        require(terminal.get("SLO_goodput_eligible") is eligible, "stored SLO eligibility differs")
        if start <= d < cutoff:
            success_count += 1
            good_count += int(eligible)
        elif d >= cutoff:
            good_drain += int(eligible)
    require(run.get("planned_count") == run.get("offered_count") == run.get("terminal_count") == len(schedule)
            and run.get("dispatch_count") == sum(len(e["dispatch"]) for e in grouped.values()),
            "client summary lifecycle counts differ")
    return {"load_id": run["load_id"], "seconds": 30, "interval_s": [0, 30],
            "SLO_good_completion_count": good_count, "SSE_success_completion_count": success_count,
            "planned_count": len(schedule), "terminal_status_counts": dict(statuses),
            "good_after_cutoff_excluded": good_drain, "unknown_success_usage": unknown,
            "latest_terminal_mono_ns": max_done}


def drain_time(reader, path, roles, minimum, maximum):
    doc = reader.json(path)
    require(doc.get("complete") is True and len(doc.get("observations", [])) >= 2, "backend drain incomplete")
    for observation in doc["observations"][-2:]:
        require(observation.get("queues_zero") is True and observation.get("light", {}).get("complete") is True
                and observation.get("proxy", {}).get("complete") is True, "backend drain not empty")
        metrics = observation.get("metrics", [])
        require(len(metrics) == 4 and {(x["role"], x["instance"]) for x in metrics} == roles, "drain role coverage differs")
        for row in metrics:
            require(not row.get("error_category"), "drain scrape failed")
            for name in ("vllm:num_requests_running", "vllm:num_requests_waiting"):
                values = [float(line.split()[-1]) for line in row["metrics"]
                          if line.startswith(name + "{") or line.startswith(name + " ")]
                require(values and all(math.isfinite(v) and v == 0 for v in values), "drain queue unknown/nonzero")
    last = doc["observations"][-1]["time_ns"]
    require(minimum <= last <= maximum, "drain predates completed work or exceeds deadline")
    return last


def review_profile(reader, root, code, prepared, entry, policy):
    path = safe(root, entry["file"])
    require(reader.sha(path) == entry["sha256"], "empirical profile SHA differs")
    profile = reader.json(path)
    w, config = entry["workload_id"], entry["config_id"]
    require(profile.get("kind") == "calibration_open_goodput" and profile.get("uses_heldout_images") is False
            and profile.get("workload_id") == w and profile.get("config_id") == config
            and profile.get("timing_mode") == "all_heavy_off", "profile identity/scope differs")
    require(profile.get("static_input_manifest_sha256") == reader.sha(prepared / "input-manifest.json")
            and profile.get("source_program_sha256") == reader.sha(code / "predictor/reduce_empirical.py"), "reducer/input identity differs")
    dep = safe(root, profile["deployment_directory"])
    expected_relative = f"results/profiles/{w}/" + ("common/B" if config == "e1m1" else f"empirical/{config}")
    require(dep == safe(root, expected_relative), "not the declared calibration deployment")
    for label, sha in profile.get("source_sha256", {}).items():
        require(reader.sha(safe(dep, label)) == sha, "reducer raw source SHA differs")
    status, qualification, config_doc = (reader.json(dep / f) for f in
                                       ("status.json", "source-qualification.json", "deployment-config.json"))
    n_e = 1 if config.startswith("e1") else 2
    m = int(config[-1])
    roles = {("encoder", i) for i in range(1, n_e + 1)} | {("pd", i) for i in range(1, 5 - n_e)}
    require(status.get("execution") == "completed" and status.get("mode") == "off" and status.get("calibration_only") is True
            and status.get("encoders") == n_e and status.get("pd") == 4 - n_e and status.get("media_pool_per_encoder") == m,
            "deployment not completed at declared configuration")
    for key in ("children_reaped", "allocated_gpus_idle", "ec_directory_removed", "metrics_collector_stopped"):
        require(status.get(key) is True, "deployment cleanup unknown: " + key)
    require(status.get("cleanup_deadline_reached") is False, "deployment cleanup deadline exceeded")
    cap = 390 if config == "e1m1" else 300
    require(0 <= status["finished_mono_ns"] - status["started_mono_ns"] <= cap * 1e9, "deployment inclusive budget exceeded")
    settings = config_doc["settings"]
    require(settings == {"model": policy["resources"]["model"], "revision": policy["resources"]["model_revision"],
                        "kv_bytes": 8589934592, "chunk_tokens": 512, "max_model_len": 8192,
                        "mm_processor_kwargs": {"min_pixels": 784, "max_pixels": 1254400}}, "runtime settings differ")
    require(status.get("deployment_config_sha256") == reader.sha(dep / "deployment-config.json")
            and qualification.get("config_sha256") == reader.sha(dep / "deployment-config.json"), "deployment config binding differs")
    require(qualification.get("audit_verdict") == "PASS" and qualification.get("config_id") == config
            and qualification.get("mode") == "off", "source qualification incomplete")
    if config != "e1m1":
        require(qualification.get("runtime_qualification_sha256") == reader.sha(root / "qualification/preflight/runtime.json"),
                "new empirical deployment is not bound to this allocation's fresh qualification")
    cpu = qualification["cpu_policy"]
    allocated, client, server = (set(cpu[k]) for k in ("allocated_logical_ids", "client_logical_ids", "server_logical_ids"))
    require(len(allocated) == 32 and len(client) == 2 and len(server) == 30 and not client & server and allocated == client | server,
            "logical CPU2+30 partition differs")
    require(qualification["source_sha256"]["client"] == reader.sha(code / "harness/client_v2.py")
            and qualification["source_sha256"]["lightweight_hook"] == reader.sha(code / "harness/runtime_hook.py"), "client/hook code identity differs")
    for doc in (status, qualification, config_doc):
        require(len(doc["roles"]) == 4 and {(r["role"], r["instance"]) for r in doc["roles"]} == roles, "role coverage differs")
        for role in doc["roles"]:
            require(role["mode"] == "off" and reader.sha(safe(dep, role["config_file"])) == role["config_sha256"], "role config/mode differs")
    prior_drain = drain_time(reader, dep / "drains/warm.json", roles, status["started_mono_ns"], status["finished_mono_ns"])
    windows = []
    for label in ("low", "high"):
        phase = dep / ("open-" + label)
        run, journal = reader.json(phase / "run.json"), reader.lines(phase / "events.jsonl")
        manifest_path = prepared / f"profiles/{w}/open-{label}/manifest.json"
        manifest = reader.json(manifest_path)
        entities_path, schedule_path = (safe(prepared, manifest[k]) for k in ("entities_file", "schedule_file"))
        require(entities_path == prepared / f"entities/{w}/calibration.jsonl", "noncalibration entities")
        entities = {e["entity_id"]: e for e in reader.lines(entities_path)}
        schedule = reader.lines(schedule_path)
        require(reader.sha(entities_path) == manifest["entities_sha256"] and reader.sha(schedule_path) == manifest["schedule_sha256"], "input SHA differs")
        for key, source in (("manifest", manifest_path), ("entities", entities_path), ("schedule", schedule_path), ("client", code / "harness/client_v2.py"), ("wire", code / "harness/wire_v2.py")):
            require(run["source_sha256"][key] == reader.sha(source), "executed client input/source differs")
        require(run["workload_id"] == w and run["load_id"] == label and run["deployment_id"] == profile["deployment_directory"]
                and run["status"] == "completed" and run.get("events_sha256") == reader.sha(phase / "events.jsonl"), "client identity/status differs")
        replay = replay_window(run, journal, schedule, entities)
        audit_path = dep / f"open-{label}-audit.json"
        audit = reader.json(audit_path)
        require(audit.get("audit_version") == "selection-audit-2.0.1" and audit.get("logical_source_sha256", {}).get("audit_source") == reader.sha(code / "validator/selection_audit_v2.py"), "upstream auditor source/version differs")
        for file, sha in audit.get("source_sha256", {}).items():
            require(reader.sha(safe(dep, file)) == sha, "upstream auditor raw source changed")
        for key, source in (("manifest", manifest_path), ("entities", entities_path), ("schedule", schedule_path),
                            ("client_source", code / "harness/client_v2.py"), ("wire_source", code / "harness/wire_v2.py")):
            require(audit["external_source_sha256"][key] == reader.sha(source), "upstream external input/source differs")
        for required in (phase / "run.json", phase / "events.jsonl", dep / "source-qualification.json"):
            require(audit["source_sha256"].get(required.relative_to(dep).as_posix()) == reader.sha(required), "current raw not upstream-bound")
        require(audit.get("qualified") is True and audit.get("capture_complete") is True and audit.get("audit_verdict") == "PASS", "upstream audit unqualified")
        require(all(audit.get("qualification_checks", {}).get(key) is True for key in
                    ("actual_tokens", "cold_cache", "complete_capture", "input_identity", "physical_forward", "source_runtime_identity")),
                "upstream native/cache qualification incomplete")
        matches = [x for x in profile["windows"] if x.get("load_id") == label]
        require(len(matches) == 1, "summary load missing/duplicate")
        for key in ("seconds", "interval_s", "SLO_good_completion_count", "SSE_success_completion_count", "planned_count", "terminal_status_counts"):
            require(matches[0].get(key) == replay[key], "summary/raw count differs: " + key)
        require(audit["windows"]["primary"]["SSE_goodput_count"] == replay["SLO_good_completion_count"], "upstream goodput arithmetic differs")
        require(prior_drain <= run["start_mono_ns"] and set(run["cpu_affinity"]["effective_logical_ids"]) == client, "client starts before drain or outside reserved2CPU")
        minimum = max(run["end_mono_ns"], run["admission_cutoff_mono_ns"], replay["latest_terminal_mono_ns"])
        prior_drain = drain_time(reader, dep / f"drains/open-{label}.json", roles, minimum,
                                 min(run["drain_deadline_mono_ns"], status["finished_mono_ns"]))
        windows.append(replay)
    return {"workload_id": w, "config_id": config, "qualified": profile["qualified"],
            "profile_sha256": reader.sha(path), "windows": windows,
            "elapsed_seconds": (status["finished_mono_ns"] - status["started_mono_ns"]) / 1e9,
            "deployment_directory": profile["deployment_directory"], "roles": sorted(roles)}


def epoch(text):
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    require(value.tzinfo is not None, "timezone missing")
    return value.timestamp()


def review(args):
    root, code = args.capture_root.resolve(), args.code_root.resolve()
    prepared = root / "prepared-v2"
    for forbidden in (root / "results/validation", root / "results/diagnostics", root / "results-s2"):
        require(not forbidden.exists(), "pre-validation snapshot contains a heldout result directory; refusing access")
    r = Reader()
    manifest_path = code / "freeze-manifest.json"
    require(r.sha(manifest_path) == args.code_manifest_sha256, "frozen code manifest differs")
    manifest = r.json(manifest_path)
    for row in manifest["files"]:
        require(r.sha(safe(code, row["path"])) == row["sha256"], "frozen code leaf differs")
    policy = r.json(code / "plan/campaign-policy.json")
    candidate_path, ready_path = root / "results/candidate-freeze.json", root / "results/freezes/candidate-ready.json"
    require(r.sha(candidate_path) == OLD_CANDIDATE and r.sha(ready_path) == OLD_READY, "original candidate or ready changed")
    candidate, old_ready = r.json(candidate_path), r.json(ready_path)
    require(candidate.get("validation_outcome_access") is False and candidate.get("empirical_candidate_probe_access") is False,
            "candidate information scope differs")
    require(candidate["complete_prepared_manifest_sha256"] == r.sha(prepared / "prepared-manifest.json")
            and candidate["static_input_manifest_sha256"] == r.sha(prepared / "input-manifest.json"), "candidate prepared inventory differs")
    mpath = root / "results/resume-provenance/migration.json"
    tpath = root / "results/resume-provenance/migration-approved.json"
    m, t = r.json(mpath), r.json(tpath)
    require(r.sha(tpath) == RESUME_APPROVAL and r.sha(code / "plan/resume-migration.json") == r.sha(mpath) and
            t["resume_manifest_sha256"] == r.sha(mpath) and t["artifact_sha256"] == r.sha(candidate_path)
            and t["ready_sha256"] == r.sha(ready_path) and t["audit_verdict"] == "PASS"
            and t["original_R2_approval_issued"] is False, "migration approval graph differs")
    require(r.sha(root / "results/freezes/candidate-reviewed.json") == r.sha(tpath), "migrated candidate token differs")
    for file, row in m["import_files"].items():
        require(r.sha(safe(root, file)) == row["sha256"], "imported common/candidate bytes changed")
    state, allocation = r.json(root / "results/status.json"), r.json(root / "execution/allocation.json")
    ledger = r.json(root / "execution/prior-ledger.json")
    runtime = r.json(root / "qualification/preflight/runtime.json")
    require(runtime.get("audit_verdict") == "PASS" and runtime.get("code_manifest_sha256") == args.code_manifest_sha256
            and state["source_sha256"].get("runtime") == r.sha(root / "qualification/preflight/runtime.json")
            and allocation.get("runtime_qualification_sha256") == r.sha(root / "qualification/preflight/runtime.json")
            and runtime.get("sif_sha256") == policy["resources"]["container_sha256"], "fresh global source/runtime binding differs")
    require(state["phase"] == "awaiting_all-methods_review" and state.get("scientific_verdict") == "INCONCLUSIVE", "not the all-methods prevalidation gate")
    require(state["source_sha256"]["driver"] == r.sha(code / "harness/driver.py") == m["r3_driver_sha256"]
            and old_ready["driver_sha256"] == m["source_driver_sha256"], "old/new driver provenance differs")
    require(str(allocation["job_id"]) == str(state["allocation_id"]) == str(state["resume"]["fresh_allocation_id"])
            and str(allocation["job_id"]) not in ("849300", "849407") and allocation.get("source_qualification_passed") is True,
            "fresh allocation/source qualification differs")
    require(epoch(t["approved_utc"]) < epoch(allocation["start_utc"]) and ledger["charged_reserved_gpu_hours"] >= PRIOR_HOURS,
            "approval chronology or global prior debit differs")
    reservation_seconds = epoch(allocation["end_utc"]) - epoch(allocation["start_utc"])
    reservation_hours = reservation_seconds * 4 / 3600
    require(allocation.get("gpu_count") == 4 and allocation.get("cpu_count") == 32 and allocation.get("node_count") == 1
            and reservation_seconds > 0 and ledger["charged_reserved_gpu_hours"] + reservation_hours <= 40 + 1e-9
            and epoch(state["deadline_utc"]) <= epoch(allocation["end_utc"])
            and epoch(state["deadline_utc"]) <= epoch(policy["grant"]["GPU_hard_stop_utc"]), "allocation/class/calendar or cumulative grant exceeded")
    require(state["resume"]["manifest_sha256"] == r.sha(mpath) and state["resume"]["approval_sha256"] == r.sha(tpath)
            and state["resume"]["source_allocation_id"] == "849407" and state["resume"]["source_common_attempts_imported"] == 4
            and state["resume"]["source_costs_recharged"] is False and state["resume"]["original_R2_approval_issued"] is False
            and state["resume"]["prior_charged_gpu_hours"] == ledger["charged_reserved_gpu_hours"], "resume state history differs")
    approvals = [x for x in state.get("approved_freezes", []) if x.get("stage") == "candidate"]
    require(len(approvals) == 1 and approvals[0]["artifact_sha256"] == OLD_CANDIDATE
            and approvals[0]["ready_sha256"] == OLD_READY and approvals[0]["token_sha256"] == r.sha(tpath)
            and approvals[0].get("approval_context") == "r3_migrated_common_only", "candidate approval state differs")
    index_path, all_path = root / "results/empirical-index.json", root / "results/all-methods-freeze.json"
    index, frozen = r.json(index_path), r.json(all_path)
    if args.all_methods_sha256:
        require(r.sha(all_path) == args.all_methods_sha256, "all-methods externally supplied SHA differs")
    require(index.get("kind") == "calibration_empirical_only_index", "not empirical-only index")
    keys = [(e["workload_id"], e["config_id"]) for e in index["profiles"]]
    require(len(keys) == 8 and set(keys) == {(w, c) for w in WORKLOADS for c in CONFIGS}, "not exact8 calibration profiles")
    require(frozen.get("kind") == "all_methods_pre_validation_freeze" and frozen.get("candidate_freeze_sha256") == r.sha(candidate_path)
            and frozen.get("empirical_index_sha256") == r.sha(index_path) and frozen.get("validation_outcome_access") is False
            and frozen.get("scientific_campaign_verdict") == "INCONCLUSIVE", "all-methods freeze identity/scope differs")
    ready = r.json(root / "results/freezes/all-methods-ready.json")
    require(ready.get("stage") == "all-methods" and ready.get("artifact") == "results/all-methods-freeze.json"
            and ready.get("artifact_sha256") == r.sha(all_path) and ready.get("driver_sha256") == r.sha(code / "harness/driver.py")
            and ready.get("policy_sha256") == r.sha(code / "plan/campaign-policy.json") and ready.get("validation_started") is False,
            "new all-methods ready differs")
    errors, profiles, retained_profiles, summary_profiles = [], [], [], []
    for entry in index["profiles"]:
        try:
            summary_path = safe(root, entry["file"])
            require(r.sha(summary_path) == entry["sha256"], "summary source SHA differs")
            document = r.json(summary_path)
            require(document.get("workload_id") == entry["workload_id"] and document.get("config_id") == entry["config_id"], "summary identity differs")
            summary_profiles.append({"config_id": entry["config_id"], "workload_id": entry["workload_id"],
                                     "qualified": document["qualified"], "windows": document["windows"], "profile_sha256": entry["sha256"]})
        except (ValueError, KeyError, TypeError, OSError) as error:
            errors.append({"workload_id": entry["workload_id"], "config_id": entry["config_id"], "error": str(error)})
        try:
            reviewed = review_profile(r, root, code, prepared, entry, policy)
            profiles.append(reviewed)
            retained_profiles.append({**reviewed, "independent_replay": "PASS"})
        except (ValueError, KeyError, TypeError, OSError) as error:
            errors.append({"workload_id": entry["workload_id"], "config_id": entry["config_id"], "error": str(error)})
            retained = {"workload_id": entry["workload_id"], "config_id": entry["config_id"],
                        "independent_replay": "INCONCLUSIVE", "error": str(error)}
            try:
                document = r.json(safe(root, entry["file"]))
                retained.update(reported_qualified=document.get("qualified"), reported_windows=document.get("windows"),
                                reported_issues=document.get("issues"), reported_counts_are_not_independently_qualified=True)
            except (ValueError, KeyError, TypeError, OSError):
                retained["reported_windows"] = None
            retained_profiles.append(retained)
    replayed = []
    for w in WORKLOADS:
        calculated = expected_ranking([p for p in summary_profiles if p["workload_id"] == w])
        matching = [x for x in frozen["workloads"] if x["workload_id"] == w]
        require(len(matching) == 1, "all-methods workload missing/duplicate")
        actual = matching[0]
        equal = actual.get("status") == calculated["status"] and actual.get("recommended_config") == calculated["recommended_config"]
        equal = equal and len(actual["ranking"]) == len(calculated["ranking"])
        for a, b in zip(actual["ranking"], calculated["ranking"]):
            equal = equal and a["config_id"] == b["config_id"] and a["profile_sha256"] == b["profile_sha256"]
            equal = equal and abs(a["mean_two_load_fixed_window_SLO_goodput_rps"] - b["score_rps"]) <= 1e-12
        if not equal:
            errors.append({"workload_id": w, "error": "independent scores/ranking/ABSTAIN differ"})
        replayed.append({"workload_id": w, **calculated, "matches_frozen": equal,
                         "independent_raw_profiles_complete": len([p for p in profiles if p["workload_id"] == w]) == 4,
                         "scope": "Rule replay includes source-bound unqualified summaries to verify honest ABSTAIN; only separately PASS raw replays qualify their counts."})
    expected_attempts = [f"results/profiles/{w}/empirical/{c}" for w in WORKLOADS for c in CONFIGS if c != "e1m1"]
    attempts = state["attempts"]
    require([a["deployment"] for a in attempts] == expected_attempts and
            all(a.get("status") == "completed" and a.get("cap_seconds") == 300 and a.get("mode") == "off" for a in attempts),
            "new6 empirical attempts/order/caps differ")
    intervals = [(a["started_mono_ns"], a["finished_mono_ns"]) for a in attempts]
    require(all(0 <= end - start <= 300e9 for start, end in intervals) and
            all(left[1] <= right[0] for left, right in zip(intervals, intervals[1:])), "empirical budgets/chronology differ")
    require((intervals[-1][1] - intervals[0][0]) <= 1920e9, "R3 profile phase exceeds declared1920s")
    remaining_at_freeze = epoch(state["deadline_utc"]) - epoch(frozen["generated_utc"])
    require(remaining_at_freeze >= 30 * 900 + 60 and epoch(frozen["generated_utc"]) >= epoch(allocation["start_utc"]),
            "complete mandatory900s arms pluscleanup do not fit")
    require(epoch(state["review_deadline_utc"]) <= epoch(state["deadline_utc"]) - (30 * 900 + 60) + 0.001, "review does not reserve mandatory phases")
    r.unchanged()
    return {"audit_version": VERSION, "audit_verdict": "PASS" if not errors else "INCONCLUSIVE", "scientific_verdict": "INCONCLUSIVE",
            "scope": "Prevalidation calibration-only consistency and independent SSE arithmetic; upstream frozen native/cache qualification trusted and rebound",
            "errors": errors, "profiles": retained_profiles, "rankings": replayed, "original_candidate_sha256": r.sha(candidate_path),
            "all_methods_sha256": r.sha(all_path), "new_empirical_attempts": len(attempts), "imported_baseline_profiles": 2,
            "prior_charged_GPU_hours": ledger["charged_reserved_gpu_hours"], "mandatory_seconds_remaining_at_freeze": remaining_at_freeze,
            "allocation_reserved_GPU_hours": reservation_hours,
            "maximum_cumulative_reserved_GPU_hours_this_allocation": ledger["charged_reserved_gpu_hours"] + reservation_hours,
            "limits": ["No heldout results opened, no refitting, no observer or GPU work.",
                       "PASS is artifact/arithmetic consistency only; not a performance, answer-quality, stationary-capacity or production-SLO PASS.",
                       "The core native/cache audit is source-bound upstream evidence, not an independent second native observation stream.",
                       "The empirical baseline is a budgeted fixed-rate short-probe SLO baseline; either load may be demand-limited. It is not global saturation or stationary capacity.",
                       "Qualified zero empirical scores remain zero, with the original fixed tie order; ABSTAIN is never numerically imputed.",
                       "Profile exposure and prior charges remain visible; no independent minimum-cost or hardware-replication claim."],
            "source_files": {(('capture/' + p.relative_to(root).as_posix()) if p.is_relative_to(root)
                              else ('code/' + p.relative_to(code).as_posix())): value for p, value in sorted(r.files.items())},
            "reviewer_source_sha256": digest(__file__)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--capture-root", type=Path, required=True)
    p.add_argument("--code-root", type=Path, required=True)
    p.add_argument("--code-manifest-sha256", required=True)
    p.add_argument("--all-methods-sha256")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    try:
        report = review(args)
    except (ValueError, KeyError, TypeError, OSError) as error:
        report = {"audit_version": VERSION, "audit_verdict": "INCONCLUSIVE", "scientific_verdict": "INCONCLUSIVE", "error": str(error),
                  "reviewer_source_sha256": digest(__file__)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps({"audit_verdict": report["audit_verdict"], "report_sha256": digest(args.output)}))


if __name__ == "__main__":
    main()
