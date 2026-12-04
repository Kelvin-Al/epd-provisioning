"""Metadata-only owner accounting of separately clocked R2/R3 profiling.

Reads only the two closed/pre-heldout checkpoint metadata trees and the exact
all-methods resource-ledger snapshot. No argv is exported, no outcome is read.
"""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path, PurePosixPath


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def logical(value):
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or "\\" in value or ":" in value:
        raise ValueError("Expected only logical artifact labels")
    return value


def span(start, finish):
    if type(start) is not int or type(finish) is not int or finish < start:
        raise ValueError("Invalid within-allocation monotonic interval")
    seconds = (finish - start) / 1e9
    return {"started_mono_ns": start, "finished_mono_ns": finish, "seconds": seconds,
            "minutes": seconds / 60, "four_reserved_GPUh_equivalent": seconds * 4 / 3600}


def analyze_checkpoint(source, tag, freeze_label, expected_count, mode):
    status_path = source / "results/status.json"
    status = load(status_path)
    allocation_id = str(status["allocation_id"])
    rows = status["attempts"]
    if len(rows) != expected_count or any(r["status"] != "completed" for r in rows):
        raise ValueError("Expected complete profiling metadata only")
    clock = f"allocation-{allocation_id}-monotonic"
    costs = {r["label"]: r for r in status["cost_intervals"]}
    deployments = []
    for row in rows:
        label = logical(row["deployment"])
        if not label.startswith("results/profiles/") or ("/common/" if mode == "common" else "/empirical/") not in label:
            raise ValueError("Checkpoint contains a nonprofiling attempt")
        interval = span(row["started_mono_ns"], row["finished_mono_ns"])
        logged = costs[label.removeprefix("results/")]
        if (logged["start_mono_ns"] != interval["started_mono_ns"] or logged["end_mono_ns"] != interval["finished_mono_ns"]
                or logged["allocated_gpu_count"] != 4 or not math.isclose(logged["reserved_gpu_hours"], interval["four_reserved_GPUh_equivalent"], abs_tol=1e-12)):
            raise ValueError("Attempt/cost-interval metadata differ")
        deployment_status_path = source / label / "status.json"
        deployment_status = load(deployment_status_path)
        required = ("children_reaped", "allocated_gpus_idle", "ec_directory_removed", "metrics_collector_stopped")
        if deployment_status.get("execution") != "completed" or any(deployment_status.get(k) is not True for k in required):
            raise ValueError("Profiling deployment cleanup evidence incomplete")
        config_path = source / label / "deployment-config.json"
        config = load(config_path)
        deployments.append({"artifact_label": label, "clock_domain": clock, "workload_id": row["workload_id"], "config_id": row["config_id"],
                            "orchestration_mode_field": row["mode"], "effective_role_modes": config["role_modes"],
                            "complete_inclusive_cap_seconds": row["cap_seconds"], **interval,
                            "includes": "deployment setup,startup,warm,capture/measurement,verified drains and owned cleanup,as bounded by the actual Controller deployment interval",
                            "deployment_status_sha256": sha(deployment_status_path), "deployment_config_sha256": sha(config_path), "cleanup_complete": True})
    ordered = sorted(deployments, key=lambda r: r["started_mono_ns"])
    if any(a["finished_mono_ns"] > b["started_mono_ns"] for a, b in zip(ordered, ordered[1:])):
        raise ValueError("Profiling deployment intervals overlap unexpectedly")
    commands = []
    for path in sorted((source / "results/commands").glob("*.json")):
        raw = load(path)
        interval = span(raw["started_mono_ns"], raw["finished_mono_ns"])
        commands.append({"artifact_label": path.relative_to(source).as_posix(), "command_record_sha256": sha(path),
                         "label": raw["label"], "clock_domain": clock, **interval,
                         "deadline_mono_s": raw.get("deadline_mono_s"), "returncode": raw["returncode"],
                         "forced_interruption": raw["forced_interruption"], "client_partition": raw["client_partition"],
                         "inside_deployment": next((d["artifact_label"] for d in deployments if d["started_mono_ns"] <= interval["started_mono_ns"] and interval["finished_mono_ns"] <= d["finished_mono_ns"]), None)})
    freezes = [c for c in commands if c["label"] == freeze_label]
    if len(freezes) != 1 or any(c["returncode"] != 0 or c["forced_interruption"] for c in commands):
        raise ValueError("Exact successful freeze command metadata required")
    freeze = freezes[0]
    inclusive = span(status["started_mono_ns"], freeze["finished_mono_ns"])
    total = sum(d["seconds"] for d in deployments)
    by_workload = []
    for workload in ("frontend_png_o8", "decoder_jpeg_o64"):
        subset = [d for d in deployments if d["workload_id"] == workload]
        seconds = sum(d["seconds"] for d in subset)
        by_workload.append({"workload_id": workload, "deployment_count": len(subset), "sum_deployment_seconds": seconds,
                            "sum_deployment_minutes": seconds / 60, "four_reserved_GPUh_equivalent": seconds * 4 / 3600,
                            "deployment_artifact_labels": [d["artifact_label"] for d in subset]})
    result = {"checkpoint": tag, "allocation_id": allocation_id, "clock_domain": clock, "status_sha256": sha(status_path),
              "phase_at_capture": status["phase"], "execution_at_capture": status.get("execution"), "deployment_count": len(deployments),
              "deployments": deployments, "by_workload": by_workload, "commands": commands,
              "inclusive_controller_start_to_freeze_command_finish": {**inclusive, "freeze_label": freeze_label, "freeze_command_record_sha256": freeze["command_record_sha256"],
                  "scope": "Same-allocation controller-start through successful freeze command finish. Includes code/input checks,reduction,serialization and gaps; R3 also includes exact resume verification/import. Excludes later review waiting and external qualification/teardown."},
              "sum_deployment_seconds": total, "sum_deployment_minutes": total / 60, "sum_deployment_four_reserved_GPUh_equivalent": total * 4 / 3600,
              "inside_inclusive_span_but_outside_deployments_seconds": inclusive["seconds"] - total,
              "command_duration_accounting": "Commands annotate the enclosing physical intervals. Do not add nested command durations to deployment or inclusive spans."}
    if status.get("finished_mono_ns") is not None:
        result["controller_lifetime"] = span(status["started_mono_ns"], status["finished_mono_ns"])
        result["post_freeze_to_controller_finish"] = {**span(freeze["finished_mono_ns"], status["finished_mono_ns"]),
            "interpretation": "Contains review waiting,gate timeout and stop-record overhead; not additional scientific profiling or repeated common capture."}
    return result


def main():
    root = Path(__file__).resolve().parents[1]
    r2 = root / "private/captures/r2/candidate/root"
    r3 = root / "private/captures/r3/all-methods/root"
    common = analyze_checkpoint(r2, "R2_common_candidate", "freeze-candidate", 4, "common")
    extra = analyze_checkpoint(r3, "R3_all_methods", "freeze-empirical", 6, "empirical")
    policy_path = r3 / "code/plan/campaign-policy.json"
    policy = load(policy_path)
    if sha(policy_path) != sha(r2 / "code/plan/campaign-policy.json"):
        raise ValueError("Profiling policy changed across allocations")
    budget = policy["profiles"]
    combined_seconds = sum(c["inclusive_controller_start_to_freeze_command_finish"]["seconds"] for c in (common, extra))
    deployment_seconds = common["sum_deployment_seconds"] + extra["sum_deployment_seconds"]
    ledger_path = root / "private/resource-ledger-r3-all-methods.json"
    ledger = load(ledger_path)
    approval_path = root / "private/all-methods-reviewed-r3.json"
    approval = load(approval_path)
    if sha(ledger_path) != approval["prior_global_ledger_snapshot_sha256"]:
        raise ValueError("Exact pre-heldout ledger snapshot binding differs")
    if sorted(j["job_id"] for j in ledger["jobs"]) != [849300, 849407, 850989] or not math.isclose(sum(j["reserved_gpu_hours"] for j in ledger["jobs"]), ledger["reserved_gpu_hours_total"], abs_tol=1e-10):
        raise ValueError("Whole-grant ledger mismatch")
    common_s = common["inclusive_controller_start_to_freeze_command_finish"]["seconds"]
    extra_s = extra["inclusive_controller_start_to_freeze_command_finish"]["seconds"]
    by_workload = []
    for w in ("frontend_png_o8", "decoder_jpeg_o64"):
        a = next(x for x in common["by_workload"] if x["workload_id"] == w)
        b = next(x for x in extra["by_workload"] if x["workload_id"] == w)
        by_workload.append({"workload_id": w, "common_deployment_seconds": a["sum_deployment_seconds"], "additional_empirical_deployment_seconds": b["sum_deployment_seconds"],
                            "common_plus_extra_deployment_seconds": a["sum_deployment_seconds"] + b["sum_deployment_seconds"],
                            "protocol_common_cap_minutes": 16, "protocol_additional_three_probe_cap_minutes": 15,
                            "scope": "Observed deployment-interval sums only. Shared reduction/global serialization gaps are retained in allocation-level envelopes,not guessed per workload."})
    residual = []
    for checkpoint in (common, extra):
        job = next(j for j in ledger["jobs"] if str(j["job_id"]) == checkpoint["allocation_id"])
        envelope = checkpoint.get("controller_lifetime", checkpoint["inclusive_controller_start_to_freeze_command_finish"])
        residual.append({"job_id": job["job_id"], "ledger_state": job["state"], "ledger_charged_allocation_seconds_at_snapshot": job["charged_seconds"],
                         "compared_known_controller_envelope_seconds": envelope["seconds"],
                         "allocation_seconds_outside_compared_envelope": job["charged_seconds"] - envelope["seconds"],
                         "interpretation": "Unseparated qualification/startup,review-time snapshot lag and teardown/other allocation time. Do not infer exact phase attribution from this residual."})
    result = {"schema_version": 1, "kind": "R3_profiling_cost_metadata_owner_attribution", "generated_utc": datetime.now(timezone.utc).isoformat(),
              "role": "Owner metadata accounting for independent root review; not an independent scientific performance verdict.",
              "source_program_sha256": sha(Path(__file__)), "metadata_replay_consistent": True, "scientific_selection_or_gain_verdict": "INCONCLUSIVE",
              "no_new_heldout_or_service_result_access": True, "remote_or_GPU_calls": False,
              "clock_rule": "Only subtract monotonic endpoints within their own allocation. Across allocations add already computed durations; never subtract R2 timestamps from R3 timestamps.",
              "checkpoints": [common, extra], "per_workload_deployment_interval_attribution": by_workload,
              "profiling_only_summary": {"sum_physical_deployment_seconds": deployment_seconds, "sum_physical_deployment_minutes": deployment_seconds / 60,
                  "sum_physical_deployment_four_reserved_GPUh_equivalent": deployment_seconds * 4 / 3600,
                  "sum_separate_inclusive_controller_to_freeze_envelope_seconds": combined_seconds,
                  "sum_separate_inclusive_envelope_minutes": combined_seconds / 60, "sum_inclusive_four_reserved_GPUh_equivalent": combined_seconds * 4 / 3600,
                  "interpretation": "These are profiling-stage attribution views,not total grant GPUh. Envelopes include the deployment sums and must not be added to them."},
              "method_attribution": [{"methods": ["components_joint", "classic_same_information_joint", "X_only_joint"],
                  "input_exposure": "The same complete R2 common A+B profile captures,source/context and arrival calibration are supplied. These three methods have identical common profiling-input cost.",
                  "conservative_shared_common_protocol_seconds": common_s, "common_physical_captures_charged_globally": 1,
                  "boundary": "Joint candidate generation computes all three methods together. This is an allocated shared input/derivation envelope,not three separately measured standalone executions."},
                 {"method": "empirical_configuration_screening", "input_exposure": "Same-common-exposure accounting plus the six actual additional R3 all-off configuration probes and associated reduction/freeze envelope.",
                  "same_common_exposure_seconds": common_s, "additional_R3_controller_envelope_seconds": extra_s,
                  "conservative_protocol_attributed_seconds": common_s + extra_s,
                  "numeric_consumption": "The numerical rank consumes only the common B low/high short-goodput summaries and the six new per-config low/high short-goodput summaries. A resource demands and PD-isolation references are not required by that numerical ranking.",
                  "not_minimal_cost_claim": "Shared full-common exposure is a conservative protocol attribution. B-only numeric consumption does not establish minimal standalone empirical cost; no independent B-only/minimal-profiling execution was measured."}],
              "budget_comparison": {"policy_sha256": sha(policy_path), "declared_global_inclusive_profile_minutes_max": budget["global_inclusive_minutes_max"],
                  "declared_common_two_workload_minutes_max": 2 * budget["common_inclusive_minutes_each_workload_max"],
                  "declared_six_additional_probe_minutes_max": budget["other_empirical_configurations_total"] * budget["other_empirical_inclusive_minutes_each_max"],
                  "declared_global_serialization_finalize_minutes_max": budget["serialization_finalize_minutes_max"],
                  "observed_separate_inclusive_envelope_minutes": combined_seconds / 60,
                  "observed_envelopes_within_64minute_cap": combined_seconds <= budget["global_inclusive_minutes_max"] * 60,
                  "interpretation": "Observed profiling/reduction envelopes compared with the unchanged declared budget; no new gain or success threshold. Review waits and failed reservations remain charged in the whole-grant ledger,not free profile time."},
              "whole_grant_reserved_accounting": {"ledger_snapshot_sha256": sha(ledger_path), "approval_binding_sha256": sha(approval_path),
                  "snapshot_not_final": True, "ledger": ledger, "residual_duration_views": residual,
                  "boundary": "This pre-heldout snapshot includes all three task allocations,including the initial scientific warmup failure,qualification,review waiting,idle allocation and teardown time already elapsed. R3 was RUNNING; future/final cost is not known from this snapshot. Slurm COMPLETED on an earlier job does not imply scientific profiling success."},
              "double_counting_rules": ["Shared physical common capture is charged once globally,even though copied into R3 and reused by three methods.",
                  "Method attributions overlap by design and must never be summed as independent allocations or added to whole-grant ledger cost.",
                  "Commands overlap deployments/envelopes; their durations are timing annotations,not extra physical billing.",
                  "Deployment sums exclude nondeployment gaps; inclusive envelopes exclude later reviews/external qualification/teardown. Neither replaces the complete reserved-allocation ledger.",
                  "Cost metadata alone establishes no quality,service gain,recommendation accuracy or minimal standalone profiling advantage."]}
    destination = root / "analysis/r3-profile-cost-accounting.json"
    destination.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"file": destination.name, "sha256": sha(destination), "common_inclusive_seconds": common_s, "extra_inclusive_seconds": extra_s,
                      "combined_profile_envelope_minutes": combined_seconds / 60, "deployment_sum_minutes": deployment_seconds / 60,
                      "whole_grant_snapshot_GPUh": ledger["reserved_gpu_hours_total"]}))


if __name__ == "__main__":
    main()
