"""CPU-only arithmetic/provenance review; no frozen imports, fitting or remote calls."""
import argparse
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
from statistics import fmean


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args()
    root = args.root
    out = root / "analysis/primary-final"
    raw = root / "private/captures/primary-final/root"
    closure = root / "private/captures/closure/root"
    independent = load(out / "independent-raw12.json")
    transfer = load(out / "transfer/independent-interpretation.json")
    comparison = load(out / "comparison-v2.json")
    freezes = {f: load(raw / f"predictions/freeze-{f}.json") for f in ("A", "B")}
    maps = {f: {(p["placement"], p["pool_workers"]): p for p in d["predictions"]} for f, d in freezes.items()}
    rows = {a["arm"]: a for a in independent["arms"]}
    checks = []

    def ck(label, actual, expected, numeric=False):
        matched = math.isclose(actual, expected, rel_tol=1e-10, abs_tol=1e-8) if numeric else actual == expected
        checks.append({"check": label, "matched": matched, **({} if matched else {"actual": actual, "expected": expected})})

    ck("raw_endpoint_replay_mismatches", independent["mismatch_count"], 0)
    ck("transfer_replay_mismatches", transfer["mismatch_count"], 0)
    ck("slots", len(rows), 12)
    methods = list(next(iter(maps["A"].values()))["methods"])
    bounds = ("components", "trace_operational_same_basis", "trace_operational_unrestricted", "simple_X")
    records = []
    for arm in comparison["arms"]:
        name = arm["arm_id"]
        row = rows[name]
        primary = row["phases"]["service"]["windows"]["primary"]
        iso = row["phases"]["isolated"]["isolated_mean_ms"]
        ck(name + "/qualification", arm["eligible"], True)
        ck(name + "/E_ready", arm["primary_completion_rps"], primary["E_rps"], True)
        ck(name + "/SSE", arm["primary_sse_completion_rps"], primary["SSE_rps"], True)
        for output_key, raw_key in [("isolated_e_ingress_to_ready_ms", "native_ms"), ("isolated_encoder_api_elapsed_ms", "API_ms"), ("isolated_sse_e2e_ms", "SSE_ms")]:
            ck(name + "/" + output_key, arm[output_key], iso[raw_key], True)
        per_freeze = {}
        for freeze in ("A", "B"):
            prediction = maps[freeze][(row["placement"], row["pool_workers"])]
            per_freeze[freeze] = {}
            for method in methods:
                src = prediction["methods"][method]
                computed = arm["methods"][freeze][method]
                value = src.get("rate_bound_rps")
                ck(name + "/" + freeze + "/" + method + "/unchanged_value", computed["frozen_value_rps"], value)
                ck(name + "/" + freeze + "/" + method + "/unchanged_status", computed["frozen_status"], src["status"])
                point = freeze == "B" and method == "direct_saturation"
                ck(name + "/" + freeze + "/" + method + "/point_semantics", computed["semantics"]["point_forecast"], point)
                per_freeze[freeze][method] = {"value_rps": value, "status": src["status"], "kind": computed["semantics"]["kind"]}
                if method in bounds:
                    for endpoint, observed in [("encoder_ready", primary["E_rps"]), ("sse", primary["SSE_rps"])]:
                        gap = computed["bound_tightness"][endpoint]
                        ck(name + "/" + freeze + "/" + method + "/" + endpoint + "/signed_gap", gap["signed_gap_rps"], value - observed, True)
                        ck(name + "/" + freeze + "/" + method + "/" + endpoint + "/relative_gap", gap["signed_relative_gap"], value / observed - 1, True)
            ck(name + "/" + freeze + "/same_basis", prediction["methods"]["components"]["rate_bound_rps"], prediction["methods"]["trace_operational_same_basis"]["rate_bound_rps"])
        records.append({**row, "frozen_methods": per_freeze})

    for ref in comparison["input_files"]:
        path = raw / "predictions" / ref["file"] if ref["file"] in ("freeze-A.json", "freeze-B.json") else out / ref["file"]
        ck("comparison_input_SHA/" + ref["file"], sha(path), ref["sha256"])
    ck("comparison_frozen_values_modified", comparison["frozen_prediction_values_modified"], False)
    ck("same_basis_max", comparison["same_basis_max_absolute_difference_rps"], 0.0)

    bound_summary = []
    for freeze in ("A", "B"):
        for method in bounds:
            for endpoint, key in [("encoder_ready", "E_rps"), ("sse", "SSE_rps")]:
                pairs = [(maps[freeze][(a["placement"], a["pool_workers"])]["methods"][method]["rate_bound_rps"], a["phases"]["service"]["windows"]["primary"][key]) for a in rows.values()]
                gap = fmean(abs(p - y) / y for p, y in pairs)
                ref = next(x for x in comparison["bound_tightness_summary"] if (x["freeze"], x["method"], x["endpoint"]) == (freeze, method, endpoint))
                ck(f"summary/{freeze}/{method}/{endpoint}", gap, ref["mean_absolute_relative_gap"], True)
                bound_summary.append({"freeze": freeze, "method": method, "endpoint": endpoint, "n_deployments": 12, "mean_absolute_relative_bound_gap": gap, "is_point_forecast_MAPE": False})
    direct_errors = [(maps["B"][(a["placement"], a["pool_workers"])]["methods"]["direct_saturation"]["rate_bound_rps"] / a["phases"]["service"]["windows"]["primary"]["SSE_rps"] - 1) for a in rows.values()]
    point_summary = {"method": "B/direct_saturation", "endpoint": "SSE", "n_deployments": 12, "mean_absolute_relative_error": fmean(abs(x) for x in direct_errors), "mean_signed_relative_error": fmean(direct_errors), "interpretation": "Condition-matched short-profile empirical forecast; not evidence of baseline-only intervention transfer."}
    for ref in comparison["point_accuracy_summary"]:
        point = ref["freeze"] == "B" and ref["method"] == "direct_saturation"
        ck("point_denominator/" + ref["freeze"] + "/" + ref["method"], ref["declared_point_forecast_slots"], 12 if point else 0)
        if point:
            ck("B_directsat_MARE", ref["point_mean_absolute_relative_error"], point_summary["mean_absolute_relative_error"], True)
            ck("B_directsat_signed", ref["point_mean_signed_relative_error"], point_summary["mean_signed_relative_error"], True)
        else:
            ck("nonpoint_MAPE_null/" + ref["freeze"] + "/" + ref["method"], ref["point_mean_absolute_relative_error"], None)

    contrasts = []
    for seed in (9120401, 9120402):
        response = {}
        for placement in ("N", "P", "X"):
            low = rows[f"{seed}-{placement}1"]["phases"]["service"]["windows"]["primary"]
            high = rows[f"{seed}-{placement}4"]["phases"]["service"]["windows"]["primary"]
            e, s = high["E_rps"] - low["E_rps"], high["SSE_rps"] - low["SSE_rps"]
            response[placement] = (e, s)
            ref = next(x for x in comparison["contrasts"] if x["kind"] == "pool4_minus_pool1" and x["placement"] == placement and x["seed"] == seed)
            ck(f"contrast/{seed}/{placement}/E", ref["observed_encoder_ready_response_rps"], e, True)
            ck(f"contrast/{seed}/{placement}/SSE", ref["observed_sse_response_rps"], s, True)
            contrasts.append({"kind": "pool4_minus_pool1", "seed": seed, "placement": placement, "E_ready_difference_rps": e, "E_ready_relative_change": e / low["E_rps"], "SSE_difference_rps": s, "frozen_component_bound_differences_rps": {f: maps[f][(placement, 4)]["methods"]["components"]["rate_bound_rps"] - maps[f][(placement, 1)]["methods"]["components"]["rate_bound_rps"] for f in ("A", "B")}})
        interaction = response["P"][0] - response["X"][0]
        ref = next(x for x in comparison["contrasts"] if x["kind"] == "placement_by_pool_interaction" and x["seed"] == seed)
        ck(f"interaction/{seed}", ref["observed_encoder_ready_response_rps"], interaction, True)
        contrasts.append({"kind": "placement_by_pool_interaction", "definition": "(P4-P1)-(X4-X1)", "seed": seed, "E_ready_difference_rps": interaction})
        for pool in (1, 4):
            p = rows[f"{seed}-P{pool}"]["phases"]["isolated"]["isolated_mean_ms"]
            x = rows[f"{seed}-X{pool}"]["phases"]["isolated"]["isolated_mean_ms"]
            ref = next(z for z in comparison["contrasts"] if z["kind"] == "P_minus_X_isolated" and z["seed"] == seed and z["pool_workers"] == pool)
            differences = {key: p[key] - x[key] for key in p}
            for key, refkey in [("native_ms", "isolated_e_ingress_to_ready_ms"), ("API_ms", "isolated_encoder_api_elapsed_ms"), ("SSE_ms", "isolated_sse_e2e_ms")]:
                ck(f"P-X/{seed}/{pool}/{key}", ref[refkey], differences[key], True)
            contrasts.append({"kind": "P_minus_X_isolated", "seed": seed, "pool_workers": pool, "differences_ms": differences, "equivalence_test_or_margin": None})

    ledger = load(closure / "resource-ledger-final.json")
    release = load(closure / "main-release-record.json")
    natural = load(closure / "natural/outcome.json")
    integrity = load(closure / "post-integrity.json")
    recomputed_gpu_hours = sum(j["charged_seconds"] * j["gpu_count"] / 3600 for j in ledger["jobs"])
    ck("resource_sum", recomputed_gpu_hours, ledger["reserved_gpu_hours_total"], True)
    ck("resource_cap", recomputed_gpu_hours <= ledger["grant_reserved_gpu_hours_cap"], True)
    ck("all_jobs_terminal", ledger["all_known_allocations_terminal"], True)
    ck("all_markers_absent", ledger["all_task_allocation_markers_absent"], True)
    ck("release_after_completed_measurements", release["main_measurements_completed"] and release["completed_arms"] == 12 and release["all_deployment_children_reaped_and_gpus_idle"], True)
    progress = load(raw / "progress.json")
    ck("release_time_after_progress_finished", datetime.fromisoformat(release["action_utc"]) > datetime.fromisoformat(progress["finished_utc"]), True)
    for f in ("A", "B"):
        earliest_validation = min(datetime.fromisoformat(a["start_utc"]) for a in progress["attempts"] if a["phase"] == "validation")
        ck("freeze_before_validation/" + f, datetime.fromisoformat(freezes[f]["generated_utc"]) < earliest_validation, True)
    ck("natural_NOT_RUN", natural["scientific_measurement_status"], "NOT_RUN")
    ck("natural_no_measurements", natural["no_scientific_measurements_or_predictions"], True)
    ck("natural_no_retry", natural["no_retry"], True)
    ck("integrity_report_self_consistent", integrity["all_identical"] and all(c["sha256"] == c["expected_sha256"] and c.get("bytes") == c.get("expected_bytes") for c in integrity["checks"]), True)
    sources = {"comparison-v2.json": sha(out / "comparison-v2.json"), "independent-raw12.json": sha(out / "independent-raw12.json"), "independent_raw12.py": sha(out / "independent_raw12.py"), "transfer/independent-interpretation.json": sha(out / "transfer/independent-interpretation.json"), "explore_transfer_final12.py": sha(out / "explore_transfer_final12.py"), "assemble_independent_review.py": sha(Path(__file__))}
    sources.update({f"freeze-{f}.json": sha(raw / f"predictions/freeze-{f}.json") for f in ("A", "B")})
    sources.update({f"closure/{p}": sha(closure / p) for p in ("resource-ledger-final.json", "main-release-record.json", "natural/outcome.json", "post-integrity.json")})
    result = {"schema_version": 1, "kind": "independent_final_main12_review", "public_safe": True, "checks": checks, "check_count": len(checks), "mismatch_count": sum(not c["matched"] for c in checks), "raw_endpoint_check_count": independent["check_count"], "transfer_identity_check_count": transfer["check_count"], "all12_capture_qualified": all(a["eligible"] for a in comparison["arms"]), "service_terminal_status_totals": independent["service_terminal_status_totals"], "arms": records, "contrasts": contrasts, "bound_summary": bound_summary, "empirical_point_summary": point_summary, "same_information_classic_trace_max_absolute_difference_rps": 0.0, "transfer": {"standalone": transfer["standalone_unit"], "arm_measurements_source": "transfer/independent-interpretation.json", "cause_of_transfer_discrepancy": "unidentified; no refitting or CPU-frequency attribution"}, "closure": {"new_grant_reserved_GPU_hours": recomputed_gpu_hours, "separate_previous_grant": True, "all_allocations_terminal": True, "main_completed_arm_count": 12, "scheduler_main_CANCELLED_interpretation": "Explicit release after all scientific measurements and per-deployment cleanup, not interrupted measurement.", "natural_status": "NOT_RUN", "natural_allocation_seconds_charged": natural["allocation_elapsed_seconds"], "natural_specific_host_guard_failure": "unknown; combined predicate did not log individual condition values", "natural_no_retry": True, "post_integrity_report_leaf_count": len(integrity["checks"]), "local_integrity_verification_scope": "Verified captured report self-consistency and SHA only; no claim of a fresh remote weight/SIF rehash by this reviewer."}, "scope": ["Two complete seed blocks, fresh deployments; no request-level or time-bin replication and no p-values.", "Controlled redundant JPEG/RGB/SHA work and native no-aux controls; no production optimization or natural high-resolution performance evidence.", "Components/trace are conditional modeled necessary load constraints, simpleX partial, A directsat abstains, isolated inverse diagnostic; only B directsat has declared empirical SSE point forecasts.", "Difference of necessary bounds is not a bound on actual capacity difference; B condition-matched profiles do not validate A baseline-only transfer.", "Concurrent native-ready coverage is aggregate temporal conservation, not per-request endpoint identity.", "Full300 and primary[60,240)180s completion-clock rates retained; after-drain admission-cohort success is not fixed-window throughput.", "Classic same-information operational analysis is exactly equivalent; no novelty or superiority over tracing/operational modeling follows from this equality.", "No quality, live-controller, full-system prior-work reproduction, unconditional attainable-capacity or long-term SLO guarantee.", "Original PDF and previous PR unchanged. Subjective reviewer scoring is excluded from this artifact."], "arithmetic_and_identity_consistent": not any(not c["matched"] for c in checks), "scientific_campaign_verdict": "INCONCLUSIVE", "source_sha256": sources, "remote_operations": 0, "gpu_operations": 0}
    if result["mismatch_count"]:
        raise ValueError(json.dumps([c for c in checks if not c["matched"]]))
    with (out / "independent-final-review.json").open("x", encoding="utf-8") as f:
        f.write(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"checks": len(checks), "mismatches": result["mismatch_count"], "GPUh": recomputed_gpu_hours, "output_sha256": sha(out / "independent-final-review.json")}))


if __name__ == "__main__":
    main()
