"""Read actual common-baseline E traces; no old calibration or heldout fitting."""
import argparse
import ast
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import fmean

VERSION = "selection-common-reducer-1.0.0"


def auditor_identity():
    path = Path(__file__).resolve().parent.parent / "validator/selection_audit_v2.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    versions = [ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in node.targets)]
    if len(versions) != 1 or not isinstance(versions[0], str):
        raise ValueError("frozen auditor version declaration unavailable")
    return versions[0], sha(path)


def load(path):
    return json.loads(path.read_bytes())


def lines(path):
    return [json.loads(x) for x in path.read_bytes().splitlines() if x.strip()]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(value, known):
    if not isinstance(value, str):
        return None
    value = value.removeprefix("chatcmpl-")
    if value in known:
        return value
    for key in known:
        if value.startswith(key) and re.fullmatch(r"(?::0:[0-9a-f]{6})?(?:-[0-9a-f]{8})?", value[len(key):]):
            return key
    return None


def union_ms(events):
    """Union within each actual instance first; then sum. No cross-instance union."""
    grouped = defaultdict(list)
    for event in events:
        grouped[(event["pid"], event.get("resource_id", "native_resource"))].append((event["start_ns"], event["end_ns"]))
    total = 0
    for intervals in grouped.values():
        end = None
        for a, b in sorted(intervals):
            if type(a) is not int or type(b) is not int or b < a:
                raise ValueError("invalid resource interval")
            total += max(0, b - max(a, end if end is not None else a))
            end = max(end if end is not None else b, b)
    return total / 1e6


def audit_binding(path, deployment, artifact_root, phase_directory, problems, sources):
    path, deployment, artifact_root, phase_directory = (p.resolve() for p in (path, deployment, artifact_root, phase_directory))
    report = load(path)
    expected_version, expected_sha = auditor_identity()
    if report.get("audit_version") != expected_version or report.get("logical_source_sha256", {}).get("audit_source") != expected_sha:
        problems.append("independent_auditor_version_or_frozen_source_mismatch")
    sources[path.relative_to(deployment).as_posix()] = sha(path)
    if report.get("qualified") is not True or report.get("capture_complete") is not True:
        problems.append("independent_client_profile_qualification_incomplete")
    required = ("actual_tokens", "physical_forward", "cold_cache", "input_identity", "source_runtime_identity", "complete_capture")
    for key in required:
        if report.get("qualification_checks", {}).get(key) is not True:
            problems.append("independent_profile_missing_" + key)
    external = set(report.get("external_source_labels", []))
    bound = set()
    for label, expected in report.get("source_sha256", {}).items():
        if label in external:
            continue
        relative = Path(label)
        if relative.is_absolute() or ".." in relative.parts or "\\" in label or ":" in label:
            problems.append("independent_profile_source_not_relative")
            continue
        target = (artifact_root / relative).resolve()
        if not target.is_relative_to(artifact_root.resolve()) or not target.is_relative_to(deployment.resolve()) or not target.is_file() or sha(target) != expected:
            problems.append("independent_profile_source_binding_differs")
        elif target.is_file():
            sources[target.relative_to(deployment).as_posix()] = sha(target)
            bound.add(target)
    if not {phase_directory.resolve() / "run.json", phase_directory.resolve() / "events.jsonl"}.issubset(bound):
        problems.append("independent_profile_current_client_capture_not_bound")
    return {"report_sha256": sha(path), "qualified": report.get("qualified"), "qualification_checks": report.get("qualification_checks", {}), "expected_audit_version": expected_version, "expected_auditor_source_sha256": expected_sha}


def phase_identity(audit_path, artifact_root, run, workload, phase, load_id, config_id, role_modes, problems):
    report = load(audit_path)
    expected = {"workload_id": workload, "block": 0, "phase": phase, "load_id": load_id}
    if any(run.get(k) != v or report.get("identity", {}).get(k) != v for k, v in expected.items()):
        problems.append("profile_phase_workload_block_load_identity_mismatch")
    qualification_path = artifact_root / "source-qualification.json"
    if not qualification_path.is_file() or report.get("source_sha256", {}).get("source-qualification.json") != sha(qualification_path):
        problems.append("profile_source_qualification_not_currently_bound")
        return
    qualification = load(qualification_path)
    counts = {"e1m1": (1, 3), "e1m4": (1, 3), "e2m1": (2, 2), "e2m4": (2, 2)}
    n_e, n_pd = counts[config_id]
    expected_roles = {("encoder", i): role_modes["encoder"] for i in range(1, n_e + 1)}
    expected_roles.update({("pd", i): role_modes["pd"] for i in range(1, n_pd + 1)})
    roles = qualification.get("roles", [])
    observed = {(r.get("role"), r.get("instance")): r.get("mode") for r in roles if type(r.get("instance")) is int}
    if qualification.get("audit_verdict") != "PASS" or qualification.get("config_id") != config_id or len(roles) != 4 or observed != expected_roles:
        problems.append("profile_actual_configuration_or_role_timing_mode_mismatch")


def normalize(args):
    root = args.campaign_root.resolve()
    deployment = args.deployment.resolve()
    if not deployment.is_relative_to(root):
        raise ValueError("deployment outside campaign root")
    serial = (args.serial_dir or deployment / "profile_serial").resolve()
    backlog = (args.backlog_dir or deployment / "profile_backlog").resolve()
    resources = (args.resource_deployment or deployment).resolve()
    if any(not p.is_relative_to(deployment) for p in (serial, backlog, resources)):
        raise ValueError("common capture source outside common deployment")
    source_files = {}
    for directory in (resources / "traces", resources / "epd-profile"):
        for p in sorted(directory.rglob("*.jsonl")):
            source_files[p.relative_to(deployment).as_posix()] = sha(p)
    for directory in (serial, backlog):
        for name in ("run.json", "events.jsonl"):
            p = directory / name
            source_files[p.relative_to(deployment).as_posix()] = sha(p)
    def encoder_files(directory):
        all_files = sorted(directory.rglob("*.jsonl"))
        scoped = [p for p in all_files if "encoder-1" in p.relative_to(directory).parts]
        return scoped or [p for p in all_files if p.parent == directory]
    hooks = [event for p in encoder_files(resources / "traces") for event in lines(p)]
    native = [event for p in encoder_files(resources / "epd-profile") for event in lines(p)]
    entities_file = args.prepared / f"entities/{args.workload}/calibration.jsonl"
    entities = {e["entity_id"]: e for e in lines(entities_file)}
    problems = []
    audits = {"serial": audit_binding(args.serial_audit, deployment, args.serial_artifact_root or resources, serial, problems, source_files), "backlog": audit_binding(args.backlog_audit, deployment, args.backlog_artifact_root or backlog.parent, backlog, problems, source_files)}
    run = load(serial / "run.json")
    phase_identity(args.serial_audit.resolve(), (args.serial_artifact_root or resources).resolve(), run, args.workload, "profile_serial", "serial", "e1m1", {"encoder": "on", "pd": "off"}, problems)
    serial_events = lines(serial / "events.jsonl")
    dispatch = {r["request_id"]: r for r in serial_events if r.get("event") == "dispatch"}
    result_rows = [r for r in serial_events if r.get("event") == "result" and r.get("actual_dispatch_mono_ns") is not None]
    results = {r["request_id"]: r for r in result_rows}
    if len(dispatch) != 24 or len(results) != 24 or len(result_rows) != 24 or set(dispatch) != set(results):
        problems.append("serial_not24_unique_dispatched_terminal_requests")
    if run.get("arrival_policy") != "serial" or run.get("status") != "completed":
        problems.append("serial_phase_incomplete_or_not_serial")
    mapped = defaultdict(list)
    native_mapped = defaultdict(list)
    for source, destination in ((hooks, mapped), (native, native_mapped)):
        for event in source:
            for value in event.get("request_ids") or [event.get("request", event.get("request_id"))]:
                key = canonical(value, dispatch)
                if key is not None:
                    destination[key].append(event)
    samples = []
    observed_v_by_entity = {}

    def exactly(values, label):
        if len(values) != 1:
            raise ValueError(label + "_not_uniquely_bound")
        return values[0]

    for rid, sent in dispatch.items():
        try:
            terminal = results[rid]
            entity = entities[sent["entity_id"]]
            if terminal.get("status") != "success" or terminal.get("sse_done_marker") is not True or terminal.get("finish_reason") not in ("stop", "length"):
                raise ValueError("serial_SSE_unsuccessful")
            if type(terminal.get("input_tokens")) is not int or terminal.get("output_tokens") != entity["generation"]["max_tokens"]:
                raise ValueError("serial_usage_or_fixed_output_unknown")
            if sent["executed_payload_sha256"] != entity["payload_sha256"] or sent["payload_sha256"] != entity["payload_sha256"]:
                raise ValueError("serial_literal_wire_differs")
            bound = mapped[rid]
            api = exactly([e for e in bound if e.get("event") == "api_span"], "API")
            worker = exactly([e for e in bound if e.get("event") == "worker_span"], "worker")
            physical = exactly([e for e in bound if e.get("event") == "physical_forward"], "physical_forward")
            if api.get("status") != "returned" or worker.get("status") != "completed" or physical.get("status") != "completed" or physical.get("items") != 1:
                raise ValueError("serial_actual_forward_or_API_not_completed")
            if (worker.get("successful_forward_calls"), worker.get("successful_forward_items"), worker.get("failed_forward_calls"), worker.get("auxiliary_work_calls")) != (1, 1, 0, 0):
                raise ValueError("serial_forward_or_aux_count_differs")
            if not (worker["start_ns"] <= physical["start_ns"] <= physical["end_ns"] <= worker["end_ns"] <= api["end_ns"]):
                raise ValueError("serial_ownership_order_invalid")
            media = [e for e in bound if e.get("event") == "native_media"]
            if not media or any(e.get("status") != "completed" or e.get("actual_pool_workers") != 1 for e in media):
                raise ValueError("serial_native_media_pool_incomplete")
            if any((e.get("role"), e.get("instance"), e.get("mode"), e.get("config_id")) != ("encoder", 1, "on", "e1m1") for e in [api, worker, physical, *media]):
                raise ValueError("serial_resource_role_mode_configuration_mismatch")
            processor = [e for e in native if e.get("stage") == "processor" and e["pid"] == api["pid"] and api["start_ns"] <= e["start_ns"] <= e["end_ns"] <= api["end_ns"]]
            exactly(processor, "serial_processor_containment")
            native_worker = exactly([e for e in native_mapped[rid] if e.get("stage") == "worker"], "native_worker")
            gpu = native_worker.get("gpu_ms")
            if type(gpu) not in (int, float) or not math.isfinite(gpu) or gpu <= 0:
                raise ValueError("serial_CUDA_demand_unknown")
            token = exactly([e for e in native_mapped[rid] if e.get("stage") == "tokens"], "actual_tokens")
            actual_v = token.get("visual_tokens")
            if type(actual_v) is not int or not 0 < actual_v <= entity["runtime_max_pixels"] // 784:
                raise ValueError("serial_actual_visual_tokens_outside_runtime_cap")
            if entity["entity_id"] in observed_v_by_entity and observed_v_by_entity[entity["entity_id"]] != actual_v:
                raise ValueError("same_calibration_entity_actual_tokens_inconsistent")
            observed_v_by_entity[entity["entity_id"]] = actual_v
            samples.append({"request_id": rid, "entity_id": entity["entity_id"], "actual_visual_tokens": actual_v,
                            "demands_ms": {"media_pool": union_ms(media), "processor_slot": union_ms(processor), "worker_slot": union_ms([worker]), "gpu": gpu},
                            "binding": "API/worker/media and CUDA request IDs; unbound processor paired only by unique serial API-pid containment"})
        except (ValueError, KeyError, TypeError) as error:
            problems.append(str(error) if isinstance(error, ValueError) else "serial_missing_required_field")
    if any(e.get("event") == "cpu_work" for e in hooks):
        problems.append("unexpected_auxiliary_work_in_native_calibration")
    if any(e.get("event") == "guard_failure" for e in hooks):
        problems.append("runtime_guard_failure_in_common_capture")
    by_entity = defaultdict(list)
    for sample in samples:
        by_entity[sample["entity_id"]].append(sample)
    if set(by_entity) != set(entities) or len(by_entity) != 16:
        problems.append("serial_does_not_cover_all16_calibration_entities")
    means = {resource: fmean(fmean(s["demands_ms"][resource] for s in group) for group in by_entity.values()) for resource in ("media_pool", "processor_slot", "worker_slot", "gpu")} if len(samples) == 24 and len(by_entity) == 16 else None
    if means is not None and any(not math.isfinite(v) or v <= 0 for v in means.values()):
        problems.append("invalid_mean_resource_demand")
    backrun = load(backlog / "run.json")
    phase_identity(args.backlog_audit.resolve(), (args.backlog_artifact_root or backlog.parent).resolve(), backrun, args.workload, "profile_backlog", "backlog", "e1m1", {"encoder": "off", "pd": "off"}, problems)
    backevents = lines(backlog / "events.jsonl")
    admitted = {r["request_id"] for r in backevents if r.get("event") == "dispatch"}
    terminals = [r for r in backevents if r.get("event") == "result" and r["request_id"] in admitted]
    if len(terminals) != len(admitted) or len({r["request_id"] for r in terminals}) != len(admitted):
        problems.append("backlog_admitted_terminal_conservation_incomplete")
    if backrun.get("arrival_policy") != "closed_loop" or backrun.get("duration_s") != 20 or backrun.get("status") != "completed":
        problems.append("backlog_not_completed20s_closed_loop")
    if any(t.get("status") != "success" or t.get("output_tokens") != entities[t["entity_id"]]["generation"]["max_tokens"] for t in terminals):
        problems.append("backlog_admitted_failure_or_output_mismatch")
    start = backrun["start_mono_ns"]
    done = sum(t.get("status") == "success" and start <= t["done_mono_ns"] < start + 20_000_000_000 for t in terminals)
    if done <= 0:
        problems.append("cold_backlog_no_positive_observed_rate")
    rate_path = args.rate_file.resolve()
    rate_doc = load(rate_path)
    if rate_doc["workloads"][args.workload]["common_cold_baseline_sse_rps"] != done / 20:
        raise ValueError("previously frozen arrival rate does not replay from final common cold backlog")
    if not rate_path.is_relative_to(deployment):
        raise ValueError("rate artifact must be inside common deployment")
    source_files[rate_path.relative_to(deployment).as_posix()] = sha(rate_path)
    pd_path = args.pd_profile.resolve()
    if not pd_path.is_relative_to(deployment):
        raise ValueError("PD profile must be inside common deployment")
    source_files[pd_path.relative_to(deployment).as_posix()] = sha(pd_path)
    result = {"schema_version": 1, "kind": "common_baseline_profile", "reducer_version": VERSION,
              "workload_id": args.workload, "baseline_config_id": "e1m1", "deployment_directory": deployment.relative_to(root).as_posix(),
              "static_input_manifest_sha256": sha(args.prepared / "input-manifest.json"), "calibration_entities_sha256": sha(entities_file),
              "source_program_sha256": sha(Path(__file__)), "source_sha256": source_files,
              "common_rate_artifact_sha256": sha(rate_path),
              "qualification": {"complete": not problems, "issues": sorted(set(problems)), "independent_profile_audits": audits},
              "E": {"serial_expected_requests": 24, "qualified_samples": len(samples), "mean_demands_ms": means, "samples": samples,
                    "aggregation": "Mean repeats within each entity, then16entities equally weighted; extra8 serial repeats do not overweight their images",
                    "observed_visual_tokens_by_calibration_entity": observed_v_by_entity,
                    "timing_mode": "E_heavy_on_PD_heavy_off", "nested_GPU_not_added_to_worker": True, "union_order": "within actual instance, then sum; never cross-instance union"},
              "common_cold_backlog": {"interval_s": [0, 20], "seconds": 20, "admitted_requests": len(admitted), "success_completion_count": done, "sse_rps": done / 20,
                                      "timing_mode": "all_heavy_off_fresh_deployment",
                                      "reference": "Finite20s client SSE fixed completion clock, not stationary physical capacity; unused reserved tail not admitted"},
              "PD_profile_file": pd_path.relative_to(deployment).as_posix(), "PD_profile_sha256": sha(pd_path),
              "validation_outcome_access": False, "old_calibration_imported": False}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as f:
        f.write(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"qualified_common_E_and_client": not problems, "samples": len(samples), "issues": sorted(set(problems)), "sha256": sha(args.output)}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("campaign-root", "deployment", "prepared", "serial-audit", "backlog-audit", "pd-profile", "rate-file", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--serial-dir", type=Path)
    parser.add_argument("--backlog-dir", type=Path)
    parser.add_argument("--resource-deployment", type=Path)
    parser.add_argument("--serial-artifact-root", type=Path)
    parser.add_argument("--backlog-artifact-root", type=Path)
    parser.add_argument("--workload", required=True, choices=("frontend_png_o8", "decoder_jpeg_o64"))
    normalize(parser.parse_args())


if __name__ == "__main__":
    main()
