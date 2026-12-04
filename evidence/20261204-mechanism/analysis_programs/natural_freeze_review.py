"""CPU-only independent replay of the separate natural fixed-point freeze.

Reads closed calibration captures only. Never fits from validation or rewrites
frozen reports. Review PASS is structural/arithmetic, not scientific acceptance.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import random
import re

PREDICTOR_SHA = "514f3c20a3492d3a409ad0c4c2638dccdfb708edd588b8d24abf43c328ac14fb"
VALIDATOR_SHA = "bd02a5c5478acc5e2b63f0bb268c48467cb5c55319a6d0917dece34f69e6bc41"
CLIENT_SHA = "2ab947aef3df1815f0415536a8333309091b7198c430a3b35a32229dfd8df8cc"
SIF_SHA = "9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0"
RESOURCES = ("media_pool", "processor_slot", "worker_slot", "gpu")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    return json.loads(Path(path).read_bytes())


def rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def owned(root, name):
    item = Path(name)
    result = (root / item).resolve()
    if item.is_absolute() or ".." in item.parts or not result.is_relative_to(root.resolve()):
        raise ValueError("capture_path_escapes_declared_root")
    return result


def finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def same(a, b):
    return finite(a) and finite(b) and math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)


def mean(values):
    return math.fsum(values) / len(values)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique(items, reason):
    require(len(items) == 1, reason)
    return items[0]


def canonical(value, prefix):
    if not isinstance(value, str):
        return None
    match = re.fullmatch(re.escape(prefix) + r"([0-9]{6,})(?::0:[0-9a-f]{6})?(?:-[0-9a-f]{8})?",
                         value.removeprefix("chatcmpl-"))
    return prefix + f"{int(match[1]):06d}" if match else None


def duration(row):
    start, end = row.get("start_ns"), row.get("end_ns")
    require(type(start) is int and type(end) is int and 0 <= start < end, "invalid_positive_resource_interval")
    require(type(row.get("pid")) is int and type(row.get("tid", row.get("thread"))) is int, "resource_ownership_missing")
    return (end - start) / 1e6


def independent_reduce(deployment):
    """One strict-serial call per resource: endpoint subtraction, not author union."""
    serial = deployment / "profile-serial-2304"
    backlog = deployment / "profile-backlog-2304"
    run = load(serial / "run.json")
    require(run["phase"] == "serial2304" and run["concurrency"] == 1 and run["request_limit"] == 24, "not_serial24")
    prefix = run["request_id_prefix"]
    dispatch = [row for row in rows(serial / "events.jsonl") if row.get("event") == "dispatch"]
    require(len(dispatch) == 24 and len({row["request_id"] for row in dispatch}) == 24, "serial_sample_population_not24")
    hooks = [row for path in sorted((deployment / "traces").glob("*.jsonl")) for row in rows(path)]
    native = [row for path in sorted((deployment / "epd-profile").glob("*.jsonl")) for row in rows(path)]
    by_id = defaultdict(lambda: defaultdict(list))
    native_id = defaultdict(lambda: defaultdict(list))
    for row in hooks:
        for value in row.get("request_ids", [row.get("request")]):
            key = canonical(value, prefix)
            if key:
                by_id[key][row.get("event")].append(row)
    for row in native:
        for value in row.get("request_ids", [row.get("request_id")]):
            key = canonical(value, prefix)
            if key:
                native_id[key][row.get("stage")].append(row)
    samples = []
    for request in dispatch:
        rid = request["request_id"]
        events = by_id[rid]
        api = unique(events["api_span"], "serial_api_not_unique")
        worker = unique(events["worker_span"], "serial_worker_not_unique")
        media = unique(events["native_media"], "serial_media_not_unique")
        require(not events["cpu_work"] and all(row.get("status") in ("returned", "completed", "success") for row in (api, worker, media)), "serial_native_N_status_or_aux")
        physical = unique(events["physical_forward"], "modeled_serial_physical_forward_not_unique")
        token = unique(native_id[rid]["tokens"], "modeled_serial_actual_V_evidence_missing_or_duplicate")
        require(type(token.get("visual_tokens")) is int and token["visual_tokens"] == 2304,
                "modeled_serial_actual_V_not2304")
        require(physical.get("status") == "completed" and physical.get("items") == 1
                and worker.get("successful_forward_items") == worker.get("successful_forward_calls") == 1
                and worker.get("failed_forward_calls") == worker.get("auxiliary_work_calls") == 0,
                "modeled_serial_one_actual_forward_contract")
        inside = lambda row: api["start_ns"] <= row.get("start_ns", -1) <= row.get("end_ns", -1) <= api["end_ns"]
        processor = unique([row for row in native if row.get("stage") == "processor" and row.get("pid") == api["pid"] and inside(row)], "serial_processor_not_unique")
        ready = unique([row for row in native if row.get("stage") == "output_ready" and row.get("pid") == api["pid"] and inside(row)], "serial_ready_not_unique")
        require(ready["start_ns"] >= worker["end_ns"], "ready_before_worker_release")
        gpu = unique(native_id[rid]["worker"], "native_GPU_sample_not_unique")["gpu_ms"]
        demand = {"media_pool": duration(media), "processor_slot": duration(processor), "worker_slot": duration(worker), "gpu": gpu}
        require(all(finite(value) and value > 0 for value in demand.values()) and gpu <= demand["worker_slot"] + 1e-6, "invalid_resource_vector")
        samples.append({"request_id": rid, "resource_ms": demand,
                        "serial_native_ready_ms": (ready["start_ns"] - api["start_ns"]) / 1e6,
                        "api_elapsed_ms": (api["end_ns"] - api["start_ns"]) / 1e6,
                        "payload_sha256": request.get("executed_payload_sha256")})
    backlog_run = load(backlog / "run.json")
    require(backlog_run["duration_s"] == 20 and backlog_run["concurrency"] == 32 and backlog_run["phase"] == "backlog2304", "not_backlog20")
    origin = backlog_run["start_mono_ns"]
    terminals = [row for row in rows(backlog / "events.jsonl") if row.get("event") in ("result", "not_dispatched")]
    completions = sum(row.get("status") == "success" and row.get("finish_reason") in ("stop", "length")
                      and row.get("sse_done_marker") is True and type(row.get("done_mono_ns")) is int
                      and origin <= row["done_mono_ns"] < origin + 20_000_000_000 for row in terminals)
    return {"samples": samples, "resource_mean_ms": {name: mean([row["resource_ms"][name] for row in samples]) for name in RESOURCES},
            "serial_native_ready_mean_ms": mean([row["serial_native_ready_ms"] for row in samples]),
            "SSE_success_completion_count": completions, "SSE_success_completion_rps": completions / 20,
            "all_terminal_statuses": dict(Counter(row.get("status", "UNKNOWN") for row in terminals))}


def replay_methods(reduced, pool):
    means = reduced["resource_mean_ms"]
    capacities = {name: pool if name == "media_pool" else 1 for name in RESOURCES}
    normalized = {name: means[name] / capacities[name] for name in RESOURCES}
    maximum = max(normalized.values())
    # Independent rejection-sampling implementation reproduces Random.randrange
    # for24 without importing the author's predictor or point/bootstrap routine.
    rng = random.Random(10120409)
    values, binding = [], Counter()
    for _ in range(400):
        indices = []
        while len(indices) < 24:
            index = rng.getrandbits(5)
            if index < 24:
                indices.append(index)
        demand = {name: mean([reduced["samples"][i]["resource_ms"][name] for i in indices]) / capacities[name] for name in RESOURCES}
        high = max(demand.values())
        values.append(1000 / high)
        binding.update(name for name in RESOURCES if demand[name] == high)
    values.sort()
    return {"rate_bound_rps": 1000 / maximum, "resource_mean_ms": means, "declared_capacities": capacities,
            "normalized_demand_ms": normalized, "mean_binding_resources": [name for name in RESOURCES if normalized[name] == maximum],
            "bootstrap": {"draws": 400, "seed": 10120409, "rate_bound_descriptive_p025": values[9],
                          "rate_bound_descriptive_p975": values[389], "mean_binding_draw_counts": dict(binding)},
            "simple_X": 1000 / means["worker_slot"], "SSE_reference": reduced["SSE_success_completion_rps"],
            "inverse_isolated": 1000 / reduced["serial_native_ready_mean_ms"]}


def compare_numbers(actual, expected, path=""):
    if isinstance(expected, dict):
        require(isinstance(actual, dict), "missing_map:" + path)
        for name, value in expected.items():
            require(name in actual, "missing_field:" + path + "/" + name)
            compare_numbers(actual[name], value, path + "/" + name)
    elif isinstance(expected, list):
        require(actual == expected, "list_mismatch:" + path)
    elif finite(expected):
        require(same(actual, expected), "numeric_mismatch:" + path)
    else:
        require(actual == expected, "identity_mismatch:" + path)


def review(root, main_code, natural_code):
    root, main_code, natural_code = map(Path, (root, main_code, natural_code))
    observed = {}
    report = {"schema_version": 1, "kind": "independent_natural_fixedpoint_freeze_review", "audit_verdict": "INCONCLUSIVE",
              "campaign_verdict": "INCONCLUSIVE", "review_program_sha256": sha(__file__), "cells": observed,
              "validation_data_read": 0, "GPU_or_remote_calls": 0}
    try:
        require(not (root / "validation").exists(), "validation_directory_exists_before_review")
        for path, expected in ((natural_code / "predictor.py", PREDICTOR_SHA), (natural_code / "validator.py", VALIDATOR_SHA),
                               (main_code / "harness/client.py", CLIENT_SHA)):
            require(sha(path) == expected, "approved_executed_source_mismatch")
        spec = importlib.util.spec_from_file_location("_approved_natural_validator", natural_code / "validator.py")
        validator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(validator)
        freeze_path = root / "predictions/freeze.json"
        frozen = load(freeze_path)
        identity = sha(freeze_path)
        ready = load(root / "freeze-ready.json")
        require(ready.get("sha256") == identity and ready.get("file") == "predictions/freeze.json", "ready_freeze_identity_mismatch")
        require(frozen.get("audit_verdict") == "PASS" and frozen.get("kind") == "natural_fixed_point_prediction_freeze", "freeze_not_qualified")
        compare_numbers(frozen, {"campaign_verdict": "INCONCLUSIVE", "actual_visual_tokens": 2304, "placement": "N", "auxiliary_work_calls": 0,
                                 "old_V_curve_reused": False, "single_V_regression": False,
                                 "source_sha256": {"predictor": PREDICTOR_SHA, "validator": VALIDATOR_SHA}})
        refs = frozen["profile_refs"]
        predictions = frozen["predictions"]
        require(len(refs) == len(predictions) == 2 and {r["case_id"] for r in refs} == {r["case_id"] for r in predictions} == {"N1", "N4"}, "two_case_identity_missing_or_duplicate")
        admission = load(root / "admission.json")
        progress = load(root / "progress.json")
        attempts = progress.get("attempts")
        require(progress.get("execution") == "preflight_prepared" and isinstance(attempts, list)
                and len(attempts) == 2 and {(row.get("phase"), row.get("cell"), row.get("status")) for row in attempts}
                == {("calibration", "N1", "completed"), ("calibration", "N4", "completed")}, "controller_not_waiting_after_two_closed_profiles")
        require(progress.get("admission_sha256") == sha(root / "admission.json"), "controller_admission_identity_mismatch")
        require(admission["input_manifest_sha256"] == sha(root / "inputs/manifest.json"), "approved_input_manifest_mismatch")
        require((root / "container.sha256").read_text().strip() == SIF_SHA, "fresh_SIF_identity_mismatch")
        environment = load(root / "preflight/qualification/environment.json")
        expected = load(main_code / "qualification/expected-environment.json")
        for name in ("model_revision", "model_manifest", "source_manifest", "torch", "vllm", "cuda_runtime"):
            require(environment[name] == expected[name], "fresh_environment_identity_mismatch:" + name)
        require(environment["gpu_count"] == 4 and environment["cpu_affinity_count"] == 32 and all("H800" in row["name"] for row in environment["gpus"]), "fresh_allocation_hardware_mismatch")
        require(load(root / "preflight/qualification/module-resolution.json").get("all_patched_modules_verified") is True, "module_resolution_not_qualified")
        report["freeze_sha256"] = identity
        report["source_sha256"] = {"predictor": PREDICTOR_SHA, "validator": VALIDATOR_SHA, "client": CLIENT_SHA,
                                  "input_manifest": sha(root / "inputs/manifest.json"), "environment": sha(root / "preflight/qualification/environment.json"),
                                  "controller_progress": sha(root / "progress.json"), "admission": sha(root / "admission.json")}
        for cell, pool in (("N1", 1), ("N4", 4)):
            observed[cell] = {"audit_verdict": "INCONCLUSIVE", "phase_audits_reexecuted": {}}
            deployment = owned(root, "calibration/" + cell)
            profile_path = deployment / "qualification.json"
            profile = load(profile_path)
            ref = unique([row for row in refs if row["case_id"] == cell], "duplicate_profile_ref")
            require(ref.get("path") == f"calibration/{cell}/qualification.json" and ref.get("sha256") == sha(profile_path) and ref.get("profile_qualification") == "PASS", "frozen_profile_ref_mismatch")
            compare_numbers(profile, {"audit_verdict": "PASS", "profile_qualification": "PASS", "case_id": cell, "pool_workers": pool,
                                      "source_program_sha256": PREDICTOR_SHA, "validator_sha256": VALIDATOR_SHA})
            before = {}
            expected_sources = {"hook-config.json", "command-contract.jsonl", "external_input_manifest", "external_frozen_client", "ec-audit.jsonl",
                                "profile-serial-2304/run.json", "profile-serial-2304/events.jsonl",
                                "profile-backlog-2304/run.json", "profile-backlog-2304/events.jsonl"}
            expected_sources.update(path.relative_to(deployment).as_posix() for folder in ("traces", "epd-profile") for path in (deployment / folder).glob("*.jsonl"))
            require({row["path"] for row in profile["source_files"]} == expected_sources, "profile_source_inventory_incomplete")
            for row in profile["source_files"]:
                name = row["path"]
                require(name not in before, "duplicate_profile_source")
                path = root / "inputs/manifest.json" if name == "external_input_manifest" else main_code / "harness/client.py" if name == "external_frozen_client" else owned(deployment, name)
                before[name] = sha(path)
                require(before[name] == row["sha256"], "profile_raw_source_identity_mismatch:" + name)
            hooks = sorted((deployment / "traces").glob("*.jsonl"))
            native = sorted((deployment / "epd-profile").glob("*.jsonl"))
            config = load(deployment / "hook-config.json")
            config["_config_sha256"] = sha(deployment / "hook-config.json")
            audits = {}
            observed[cell]["phase_audits_reexecuted"] = audits
            for phase in ("serial", "backlog"):
                result = validator.audit(deployment / f"profile-{phase}-2304", root / "inputs/manifest.json", hooks, native, config,
                                         main_code / "harness/client.py", [deployment / "ec-audit.jsonl"])
                audits[phase] = result
                persisted_result = json.loads(json.dumps(result, allow_nan=False))
                require(result["audit_verdict"] == "PASS" and persisted_result == profile["audit_reports"][phase], "independent_phase_reaudit_mismatch:" + phase)
            reduced = independent_reduce(deployment)
            compare_numbers(profile, {name: reduced[name] for name in ("samples", "resource_mean_ms", "serial_native_ready_mean_ms")})
            compare_numbers(profile["backlog"], {name: reduced[name] for name in ("SSE_success_completion_count", "SSE_success_completion_rps", "all_terminal_statuses")})
            replay = replay_methods(reduced, pool)
            prediction = unique([row for row in predictions if row["case_id"] == cell], "duplicate_prediction")
            require(prediction["pool_workers"] == pool, "prediction_pool_mismatch")
            methods = prediction["methods"]
            for name in ("fixed_point_components", "classic_same_information_trace"):
                compare_numbers(methods[name], {key: replay[key] for key in ("rate_bound_rps", "resource_mean_ms", "declared_capacities", "normalized_demand_ms", "mean_binding_resources")})
                compare_numbers(methods[name]["conditional_request_bootstrap"], replay["bootstrap"])
                require(methods[name].get("is_point_forecast") is False, "bound_mislabelled_as_point")
            compare_numbers(methods["simple_X_partial"], {"rate_bound_rps": replay["simple_X"], "kind": "incomplete_resource_bound", "is_point_forecast": False})
            compare_numbers(methods["direct_saturation_SSE"], {"rate_forecast_rps": replay["SSE_reference"], "is_point_forecast": True, "target": "SSE successful completion clock", "calibration_seconds": 20})
            compare_numbers(methods["isolated_inverse_diagnostic"], {"inverse_elapsed_rps": replay["inverse_isolated"], "is_point_forecast": False})
            for row in profile["source_files"]:
                name = row["path"]
                path = root / "inputs/manifest.json" if name == "external_input_manifest" else main_code / "harness/client.py" if name == "external_frozen_client" else owned(deployment, name)
                require(sha(path) == before[name], "profile_capture_changed_during_review")
            observed[cell] = {"audit_verdict": "PASS", "profile_sha256": sha(profile_path), "phase_audits_reexecuted": audits,
                              "independent_reduction": reduced, "independent_method_replay": replay, "raw_source_count_checked": len(before)}
        require(sha(freeze_path) == identity, "freeze_changed_during_review")
        report.update(audit_verdict="PASS", suggested_review_token={"sha256": identity, "verdict": "PASS"})
    except (OSError, KeyError, TypeError, ValueError, ZeroDivisionError) as error:
        report.update(audit_verdict="INCONCLUSIVE" if isinstance(error, (OSError, KeyError)) else "FAIL",
                      error_type=type(error).__name__, reason=str(error) if isinstance(error, ValueError) else "required_capture_missing_or_malformed")
    report.update(reviewed_utc=datetime.now(timezone.utc).isoformat(), limits=[
        "PASS is only source, phase-audit and arithmetic consistency. Scientific acceptance and attained capacity remain INCONCLUSIVE.",
        "Reuses the pinned independent natural checker; raw resource reduction and point/bootstrap replay do not import the predictor.",
        "No validation data, new fit, numeric performance gate, favorable retry or quality inference.",
        "Resource admission/accounting remains the reviewed controller/root responsibility; this tool makes no cluster query.",
        "Driver's total300second review budget includes profile analysis. freeze-ready does not grant a fresh300seconds."])
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "main-code", "natural-code", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Refuse existing independent review output")
    result = review(args.root, args.main_code, args.natural_code)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes((json.dumps(result, indent=2, allow_nan=False) + "\n").encode())
    print(json.dumps({"audit_verdict": result["audit_verdict"], "freeze_sha256": result.get("freeze_sha256"),
                      "review_sha256": sha(args.output), "suggested_review_token": result.get("suggested_review_token")}))
    raise SystemExit(0 if result["audit_verdict"] == "PASS" else 2)


if __name__ == "__main__":
    main()
