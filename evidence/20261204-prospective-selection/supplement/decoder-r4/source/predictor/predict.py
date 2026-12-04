"""Frozen common-profile conditional rankings and a strong calibration baseline.

No validation discovery/import, regression fitting, SSH or GPU calls.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from statistics import fmean

VERSION = "selection-predictor-1.0.0"


def rank_with_tolerance(rows, value_key, configuration_order):
    remaining = list(rows)
    ranked = []
    while remaining:
        top = max(r[value_key] for r in remaining)
        tied = [r for r in remaining if abs(r[value_key] - top) <= 1e-12]
        tied.sort(key=lambda r: configuration_order.index(r["config_id"]))
        ranked.extend(tied)
        selected = {r["config_id"] for r in tied}
        remaining = [r for r in remaining if r["config_id"] not in selected]
    return ranked


def load(p):
    return json.loads(p.read_bytes())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as f:
        f.write(json.dumps(value, indent=2, allow_nan=False) + "\n")


def safe(root, relative):
    if not isinstance(relative, str) or "\\" in relative or ":" in relative:
        raise ValueError("unsafe source path")
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("unsafe source path")
    result = (root / path).resolve()
    if not result.is_relative_to(root.resolve()):
        raise ValueError("source outside campaign")
    return result


def common_profiles(args):
    index = load(args.index)
    if index.get("kind") != "common_baseline_only_index":
        raise ValueError("explicit common-only index required")
    profiles = []
    for entry in index["profiles"]:
        path = safe(args.campaign_root, entry["file"])
        if sha(path) != entry["sha256"]:
            raise ValueError("common profile identity differs")
        profile = load(path)
        if profile.get("kind") != "common_baseline_profile" or profile.get("baseline_config_id") != "e1m1" or profile.get("validation_outcome_access") is not False:
            raise ValueError("not a common-only profile")
        if profile["workload_id"] != entry["workload_id"]:
            raise ValueError("workload binding differs")
        deployment = safe(args.campaign_root, profile["deployment_directory"])
        for label, expected in profile["source_sha256"].items():
            if sha(safe(deployment, label)) != expected:
                raise ValueError("raw common source changed")
        profiles.append((profile, path, deployment))
    if {p[0]["workload_id"] for p in profiles} != {"frontend_png_o8", "decoder_jpeg_o64"} or len(profiles) != 2:
        raise ValueError("exactly2 workload common profiles required")
    return profiles


def pd_reference(profile, deployment, expected_runtime):
    path = safe(deployment, profile["PD_profile_file"])
    if sha(path) != profile["PD_profile_sha256"]:
        raise ValueError("PD profile identity differs")
    document = load(path)
    reasons = []
    if any(document.get("PD_runtime", {}).get(k) != v for k, v in expected_runtime.items()):
        reasons.append("PD_runtime_KV_chunk_context_unverified")
    sources = document.get("source_sha256", {})
    if not sources:
        reasons.append("PD_raw_source_inventory_missing")
    pd_source_root = safe(deployment, document.get("source_root_relative_to_common", "."))
    for label, expected in sources.items():
        if sha(safe(pd_source_root, label)) != expected:
            raise ValueError("PD raw source changed")
    if document.get("workload_id") != profile["workload_id"]:
        reasons.append("PD_workload_identity_mismatch")
    levels = [r for r in document.get("levels", []) if r.get("per_pd_concurrency") == 64]
    if len(levels) != 1:
        return None, {"qualification_complete": False, "reasons": reasons + ["fixed_C64_level_missing_or_duplicated"], "source_sha256": sha(path)}
    level = levels[0]
    qualification = level.get("qualification", {})
    required = ("capture_complete", "all3_simultaneous", "no_E_calls_during_measurement", "no_PD_physical_forward", "fixed_output_verified", "load_protocol_verified", "metrics_parseable", "backend_drain_verified", "cache_identity_verified", "role_route_verified", "window_verified")
    for key in required:
        if qualification.get(key) is not True:
            reasons.append("PD_missing_" + key)
    instances = level.get("instances", [])
    if len(instances) != 3 or {r.get("pd_instance") for r in instances} != {1, 2, 3}:
        reasons.append("PD_role_coverage_not_exact3")
    rates = []
    for instance in instances:
        for key in ("input_tokens_verified", "usage_known"):
            if instance.get(key) is not True:
                reasons.append("PD_instance_missing_" + key)
        count = instance.get("completion_count")
        if type(count) is not int or count < 0:
            reasons.append("PD_completion_count_unknown")
        else:
            rates.append(count / 20)
        preemptions = instance.get("preemptions")
        if type(preemptions) not in (int, float) or not math.isfinite(preemptions) or preemptions < 0:
            reasons.append("PD_preemption_counter_unknown")
        queries, hits = instance.get("cache_queries"), instance.get("cache_hits")
        if type(queries) is not int or type(hits) is not int or queries < 0 or queries != hits:
            reasons.append("PD_cache_isolation_unverified")
    if level.get("duration_s", document.get("duration_s")) != 20:
        reasons.append("PD_not20second_reference")
    if document.get("calibration_entities_sha256", document.get("cal_entities_sha256")) != profile["calibration_entities_sha256"]:
        reasons.append("PD_calibration_input_identity_unverified")
    mu = fmean(rates) if len(rates) == 3 and not reasons else None
    if mu is not None and (not math.isfinite(mu) or mu < 0):
        reasons.append("PD_invalid_reference")
        mu = None
    return mu, {"qualification_complete": not reasons, "reasons": sorted(set(reasons)), "source_sha256": sha(path),
                "fixed_primary_per_pd_concurrency": 64, "per_pd_observed_sse_rps": rates,
                "instance_load_observations": [{k: r.get(k) for k in ("pd_instance", "backlog_observed", "preemptions", "waiting_samples", "running_samples", "KV_samples", "inflight_distribution")} for r in instances],
                "per_pd_reference_rps": mu, "interpretation": "Finite20s fixed-C64 cached-embedding empirical reference; not physical capacity or a necessary bound. C32 retained only as sensitivity in source."}


def rate_from_backlog(args):
    run_path = args.run_dir / "run.json"
    event_path = args.run_dir / "events.jsonl"
    run = load(run_path)
    events = [json.loads(line) for line in event_path.read_bytes().splitlines() if line.strip()]
    if run.get("status") != "completed" or run.get("workload_id") != args.workload or run.get("duration_s") != 20 or run.get("arrival_policy") != "closed_loop":
        raise ValueError("completed common cold20s closed-loop phase required")
    entity_path = args.prepared / f"entities/{args.workload}/calibration.jsonl"
    entities = {e["entity_id"]: e for e in (json.loads(line) for line in entity_path.read_bytes().splitlines())}
    sent = [r for r in events if r.get("event") == "dispatch"]
    ids = {r["request_id"] for r in sent}
    terminals = [r for r in events if r.get("event") == "result" and r.get("actual_dispatch_mono_ns") is not None]
    if len(ids) != len(sent) or {r["request_id"] for r in terminals} != ids or len(terminals) != len(ids):
        raise ValueError("actual dispatched-prefix terminal capture incomplete")
    for r in sent:
        entity = entities.get(r.get("entity_id"))
        if entity is None or r.get("executed_payload_sha256") != entity["payload_sha256"] or r.get("payload_sha256") != entity["payload_sha256"]:
            raise ValueError("cold calibration wire identity differs")
    for r in terminals:
        if r.get("status") == "success" and (r.get("sse_done_marker") is not True or r.get("finish_reason") not in ("stop", "length") or type(r.get("input_tokens")) is not int or r.get("output_tokens") != entities[r["entity_id"]]["generation"]["max_tokens"]):
            raise ValueError("successful calibration SSE protocol/usage unknown")
    start = run["start_mono_ns"]
    count = sum(r.get("status") == "success" and start <= r["done_mono_ns"] < start + 20_000_000_000 for r in terminals)
    if count <= 0:
        raise ValueError("no positive rate; do not invent arrivals")
    write(args.output, {"schema_version": 1, "kind": "client_observed_common_rate_for_arrival_policy", "workloads": {args.workload: {"common_cold_baseline_sse_rps": count / 20}},
                        "fixed_seconds": 20, "success_completion_count": count, "actual_dispatch_count": len(sent),
                        "source_sha256": {"run.json": sha(run_path), "events.jsonl": sha(event_path), "calibration_entities": sha(entity_path)},
                        "source_program_sha256": sha(Path(__file__)), "scope": "Arrival policy uses only frozen common-baseline client observation. Final closed-deployment source/cache/token qualification and exact count replay remain required before candidate freeze.",
                        "validation_or_candidate_probe_access": False})


def rates(args):
    workloads = {}
    sources = {}
    for profile, path, _ in common_profiles(args):
        r = profile["common_cold_backlog"]["sse_rps"]
        if profile["qualification"]["complete"] is not True or not isinstance(r, (int, float)) or not math.isfinite(r) or r <= 0:
            raise ValueError("qualified positive common cold baseline needed; no rate fallback")
        workloads[profile["workload_id"]] = {"common_cold_baseline_sse_rps": r, "low_rps": .8 * r, "high_rps": 1.1 * r}
        sources[profile["workload_id"]] = sha(path)
    write(args.output, {"schema_version": 1, "kind": "common_only_arrival_rate_freeze", "workloads": workloads,
                        "source_sha256": sources, "source_program_sha256": sha(Path(__file__)), "rate_factors": [.8, 1.1],
                        "validation_or_candidate_probe_access": False})


def candidate(args):
    rule_path = Path(__file__).with_name("rules-v1.json")
    rule = load(rule_path)
    static_sha = sha(args.prepared / "input-manifest.json")
    for entry in load(args.prepared / "input-manifest.json")["files"]:
        if sha(safe(args.prepared, entry["path"])) != entry["sha256"]:
            raise ValueError("static prepared leaf differs")
    complete_inputs = args.prepared / "prepared-manifest.json"
    for entry in load(complete_inputs)["files"]:
        if sha(safe(args.prepared, entry["path"])) != entry["sha256"]:
            raise ValueError("prepared schedule/input leaf differs")
    workloads = []
    for profile, path, deployment in common_profiles(args):
        issues = list(profile["qualification"].get("issues", []))
        if profile["qualification"]["complete"] is not True:
            issues.append("common_profile_incomplete")
        if profile["static_input_manifest_sha256"] != static_sha:
            raise ValueError("prepared input identity differs")
        entity_path = args.prepared / f"entities/{profile['workload_id']}/calibration.jsonl"
        if sha(entity_path) != profile["calibration_entities_sha256"]:
            raise ValueError("calibration entity identity differs")
        arrival_path = args.prepared / f"arrival-freeze-{profile['workload_id']}.json"
        if load(arrival_path)["common_rate_artifact_sha256"] != profile["common_rate_artifact_sha256"]:
            raise ValueError("arrival rate and finalized common-profile rate differ")
        mu, pd = pd_reference(profile, deployment, rule["PD_fixed_each_replica"])
        issues.extend(pd["reasons"])
        demands = profile["E"].get("mean_demands_ms")
        if not isinstance(demands, dict) or any(type(demands.get(k)) not in (int, float) or not math.isfinite(demands[k]) or demands[k] <= 0 for k in rule["encoder_resources"]):
            issues.append("E_resource_means_unknown")
        methods = {}
        for method in ("components_joint", "classic_same_information_joint", "X_only_joint"):
            values = []
            if not issues:
                for config in rule["configuration_order_for_exact_ties"]:
                    action = rule["configurations"][config]
                    if method == "X_only_joint":
                        e = 1000 / demands["worker_slot"]
                    else:
                        resource = {**demands, "media_pool": demands["media_pool"] / action["media_workers_each_encoder"]}
                        e = min(1000 / v for v in resource.values()) if method == "components_joint" else 1000 / max(resource.values())
                    score = min(action["encoders"] * e, action["pd"] * mu)
                    values.append({"config_id": config, "encoder_per_replica_modeled_constraint_rps": e,
                                   "PD_per_replica_empirical_reference_rps": mu, "conditional_score_rps": score,
                                   "score_is_attainable_forecast": False})
                values = rank_with_tolerance(values, "conditional_score_rps", rule["configuration_order_for_exact_ties"])
            positive_action = bool(values) and values[0]["conditional_score_rps"] > 0
            method_issues = issues + (["all_configuration_scores_zero_no_action"] if values and not positive_action else [])
            methods[method] = {"status": "conditional_recommendation" if positive_action else "ABSTAIN", "reasons": sorted(set(method_issues)), "ranking": values,
                               "recommended_config": values[0]["config_id"] if positive_action else None,
                               "source_scope": "common baseline only; action graph metadata supplied, not inferred",
                               "semantic_kind": "conditional_bottleneck_recommendation_heuristic"}
        a = {r["config_id"]: r["conditional_score_rps"] for r in methods["components_joint"]["ranking"]}
        b = {r["config_id"]: r["conditional_score_rps"] for r in methods["classic_same_information_joint"]["ranking"]}
        workloads.append({"workload_id": profile["workload_id"], "common_profile_sha256": sha(path), "PD_reference": pd,
                          "methods": methods, "same_information_classic_max_absolute_score_difference": max((abs(a[k] - b[k]) for k in a), default=None),
                          "diagnostic_config": methods["components_joint"]["recommended_config"] or "e1m1",
                          "diagnostic_fallback_reason": None if methods["components_joint"]["recommended_config"] is not None else "fixed_e1m1_when_candidate_abstains; no fabricated recommendation"})
    result = {"schema_version": 1, "kind": "common_only_candidate_freeze", "version": VERSION,
              "source_program_sha256": sha(Path(__file__)), "rule_sha256": sha(rule_path), "static_input_manifest_sha256": static_sha,
              "complete_prepared_manifest_sha256": sha(complete_inputs),
              "common_index_sha256": sha(args.index), "workloads": workloads, "generated_utc": datetime.now(timezone.utc).isoformat(),
              "validation_outcome_access": False, "empirical_candidate_probe_access": False,
              "scope": rule["score_scope"], "assumptions": rule["assumptions"], "scientific_campaign_verdict": "INCONCLUSIVE"}
    write(args.output, result)


def empirical(args):
    prior = load(args.candidate)
    if prior.get("kind") != "common_only_candidate_freeze":
        raise ValueError("candidate must already be frozen")
    rule = load(Path(__file__).with_name("rules-v1.json"))
    index = load(args.index)
    if index.get("kind") != "calibration_empirical_only_index":
        raise ValueError("explicit calibration-only index required")
    results = []
    for workload in ("frontend_png_o8", "decoder_jpeg_o64"):
        rows = []
        reasons = []
        for config in rule["configuration_order_for_exact_ties"]:
            matches = [r for r in index["profiles"] if r["workload_id"] == workload and r["config_id"] == config]
            if len(matches) != 1:
                reasons.append("configuration_profile_missing_or_duplicate")
                continue
            entry = matches[0]
            path = safe(args.campaign_root, entry["file"])
            if sha(path) != entry["sha256"]:
                raise ValueError("calibration empirical source differs")
            document = load(path)
            if document.get("kind") != "calibration_open_goodput" or document.get("uses_heldout_images") is not False:
                raise ValueError("not a calibration-only empirical summary")
            if document.get("workload_id") != workload or document.get("config_id") != config or document.get("static_input_manifest_sha256") != prior["static_input_manifest_sha256"]:
                raise ValueError("empirical input/configuration binding differs")
            deployment = safe(args.campaign_root, document["deployment_directory"])
            for label, expected in document["source_sha256"].items():
                if sha(safe(deployment, label)) != expected:
                    raise ValueError("empirical raw source changed")
            if document.get("qualified") is not True:
                reasons.append("empirical_capture_unqualified")
            windows = document.get("windows", [])
            if {w.get("load_id") for w in windows} != {"low", "high"} or len(windows) != 2:
                reasons.append("empirical_two_loads_missing")
                continue
            if any(w.get("seconds") != 30 or type(w.get("SLO_good_completion_count")) is not int or w["SLO_good_completion_count"] < 0 for w in windows):
                reasons.append("empirical_fixed_window_count_unknown")
                continue
            score = fmean(w["SLO_good_completion_count"] / 30 for w in windows)
            rows.append({"config_id": config, "mean_two_load_fixed_window_SLO_goodput_rps": score, "profile_sha256": sha(path)})
        rows = rank_with_tolerance(rows, "mean_two_load_fixed_window_SLO_goodput_rps", rule["configuration_order_for_exact_ties"])
        qualified = len(rows) == 4 and not reasons
        results.append({"workload_id": workload, "method_id": "empirical_short_goodput", "status": "frozen_calibration_recommendation" if qualified else "ABSTAIN",
                        "recommended_config": rows[0]["config_id"] if qualified else None, "ranking": rows, "reasons": sorted(set(reasons))})
    write(args.output, {"schema_version": 1, "kind": "all_methods_pre_validation_freeze", "version": VERSION,
                        "candidate_freeze_sha256": sha(args.candidate), "empirical_index_sha256": sha(args.index),
                        "workloads": results, "validation_outcome_access": False, "generated_utc": datetime.now(timezone.utc).isoformat(),
                        "cost_scope": "Actual shared physical capture charged once globally; method consumption separately attributed, unused cap not hidden.",
                        "scientific_campaign_verdict": "INCONCLUSIVE"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    cold = sub.add_parser("rate-from-backlog")
    for key in ("run-dir", "prepared", "output"):
        cold.add_argument("--" + key, type=Path, required=True)
    cold.add_argument("--workload", required=True)
    cold.set_defaults(function=rate_from_backlog)
    for name, function in (("rates", rates), ("candidate", candidate), ("empirical", empirical)):
        command = sub.add_parser(name)
        command.add_argument("--campaign-root", type=Path, required=True)
        command.add_argument("--index", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
        if name == "candidate":
            command.add_argument("--prepared", type=Path, required=True)
        if name == "empirical":
            command.add_argument("--candidate", type=Path, required=True)
        command.set_defaults(function=function)
    args = parser.parse_args()
    args.function(args)


if __name__ == "__main__":
    main()
