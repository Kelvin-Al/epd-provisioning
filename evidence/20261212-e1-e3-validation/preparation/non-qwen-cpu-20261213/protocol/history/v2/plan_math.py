"""CPU-only non-Qwen preparation math and bounded matrix enumeration.

No serving imports, jobs, transport, model loading, installations or publication.
Outputs are proposals, not RunSpecs authorized for GPU execution.
"""
from __future__ import annotations

import argparse
from itertools import product
import json
import math
from pathlib import Path


SPLITS = ((1, 3), (2, 2), (3, 1))
TIERS = ("core_estimator_only", "reduced_one_output", "full_two_output")


def positive(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError("positive_finite_typed_number_required")
    return float(value)


def resource_rate(mean_normalized_lane_ms):
    """Max of expected normalized M/P/X, never a sum or E[max]."""
    if set(mean_normalized_lane_ms) != {"M", "P", "X"}:
        raise ValueError("all_three_audited_lanes_required")
    return 1000.0 / max(positive(value) for value in mean_normalized_lane_ms.values())


def split_scores(encoder_rps, pd_rps, arrival_rps=None):
    e, p = positive(encoder_rps), positive(pd_rps)
    arrival = None if arrival_rps is None else positive(arrival_rps)
    rows = []
    for encoders, pd in SPLITS:
        conditional = min(encoders * e, pd * p)
        rows.append({"split": f"{encoders}:{pd}", "conditional_reference_rps": conditional,
                     "response_reference_rps": conditional if arrival is None else min(arrival, conditional)})
    best = max(row["response_reference_rps"] for row in rows)
    return {"scores": rows, "all_exact_best_splits": [row["split"] for row in rows if row["response_reference_rps"] == best],
            "semantic_kind": "conditional_empirical_reference_not_capacity_or_SLO_proof",
            "low_load_limit": "Arrival-capped equal responses do not identify a capacity oracle."}


def kv_token_steps(input_tokens, output_tokens, chunk_tokens):
    if any(type(v) is not int or v <= 0 for v in (input_tokens, output_tokens, chunk_tokens)):
        raise ValueError("positive_integer_lengths_required")
    q = (input_tokens + chunk_tokens - 1) // chunk_tokens - 1
    return chunk_tokens*q*(q+1)//2 + input_tokens*(1+output_tokens) + output_tokens*(output_tokens+1)//2


def eq17(kv_capacity_tokens, mean_step_seconds, chunk_tokens, lengths):
    """Equal-occurrence Eq16/17 arithmetic; not hardware/source qualification."""
    if type(kv_capacity_tokens) is not int or kv_capacity_tokens <= 0 or not lengths:
        raise ValueError("positive_actual_KV_capacity_and_nonempty_lengths_required")
    tau = positive(mean_step_seconds)
    works = [kv_token_steps(i, o, chunk_tokens) for i, o in lengths]
    largest = max(i + o for i, o in lengths)
    if kv_capacity_tokens <= largest:
        raise ValueError("Eq17_requires_M_KV_greater_than_Lmax")
    mean = math.fsum(works) / len(works)
    return {"lower_rps": (kv_capacity_tokens-largest)/(tau*mean), "upper_rps": kv_capacity_tokens/(tau*mean),
            "mean_KV_token_steps": mean, "Lmax": largest,
            "relative_packing_slack_to_upper": largest / kv_capacity_tokens,
            "semantic_limit": "Packing-gap width does not diagnose compute, bandwidth or control bottlenecks."}


def flip_rule(base_best_splits, candidates):
    """Predeclare candidate order; caller supplies calibration-only references."""
    if len(base_best_splits) != 1:
        return {"status": "NOT_TRIGGERED", "reason": "base_tied_or_unknown", "output_tokens": None}
    if base_best_splits == ["1:3"]:
        return {"status": "NOT_TRIGGERED", "reason": "longer_output_cannot_guarantee_reverse_flip_from_1E3PD", "output_tokens": None}
    for output in (128, 256, 384):
        best = candidates.get(output)
        if (best is not None and len(best) == 1 and best != base_best_splits
                and int(best[0].split(":")[0]) < int(base_best_splits[0].split(":")[0])):
            return {"status": "CALIBRATION_ONLY_TRIGGER", "output_tokens": output,
                    "reason": "first_predeclared_unique_changed_conditional_split_not_observed_validation"}
    return {"status": "NOT_TRIGGERED", "reason": "no_calibration_only_unique_flip", "output_tokens": None}


def budget(tier, wave_seconds, include_flip=False, serial_request_cap_s=10, startup_cap_s=360):
    if tier not in TIERS or wave_seconds not in (120, 180) or (include_flip and tier != "full_two_output"):
        raise ValueError("unsupported_preparation_tier")
    positive(serial_request_cap_s)
    positive(startup_cap_s)
    output_cases = 0 if tier == "core_estimator_only" else 1 if tier == "reduced_one_output" else 2
    output_cases += int(include_flip)
    service_deployments = 0 if output_cases == 0 else 6
    deployment_count = 2 + service_deployments
    pd_reference_outputs = 4 if include_flip else 2 if tier == "full_two_output" else 1
    wave_count = output_cases * 2 * 3 * 2
    components = {
        "allocation_admission_and_initial_health": 600,
        "all_process_bringups": deployment_count * startup_cap_s,
        "disjoint_warmup_caps": deployment_count * 60,
        "five_calibration_anchor_serial": 5 * 24 * serial_request_cap_s,
        "five_calibration_backlogs_and_drain": 5 * (45 + 30),
        "five_calibration_serial_drains": 5 * 15,
        "two_heldout_anchor_serial": 2 * 24 * serial_request_cap_s,
        "two_heldout_anchor_backlogs_and_drains": 2 * (45 + 30 + 15),
        "single_PD_C64_references_and_drains": pd_reference_outputs * (45 + 30),
        "service_offer_windows_and_combined_drains": wave_count * (wave_seconds + 60),
        "live_forecast_schedule_publication_ACK_idle_cap": 900,
        "allocated_source_audit_fit_and_freeze_CPU_cap": 360,
        "final_capture_cleanup_and_reconciliation": 600,
        "preserved_failure_or_restart_reserve": 1200,
    }
    total = math.fsum(components.values())
    return {"tier": tier, "wave_seconds": wave_seconds, "optional_flip_case": include_flip,
            "service_wave_count": wave_count, "deployment_count": deployment_count,
            "single_PD_calibration_output_count": pd_reference_outputs,
            "component_caps_seconds": components, "total_wall_seconds": total,
            "allocated_GPU_count": 4, "allocated_GPU_hours": 4 * total / 3600,
            "budget_kind": "Conservative proposed reservation caps, not measured duration or execution grant.",
            "overrun_policy": "Stop and preserve remaining work NOT_RUN; no automatic extension or rerun selection."}


def enumerate_plan(tier, wave_seconds, include_flip=False):
    values = budget(tier, wave_seconds, include_flip)
    outputs = [] if tier == "core_estimator_only" else [64] if tier == "reduced_one_output" else [64, 128]
    if include_flip:
        outputs.append("<calibration_only_selected_256_or_384_or_NOT_TRIGGERED>")
    waves = []
    for round_id in (1, 2):
        splits = SPLITS if round_id == 1 else tuple(reversed(SPLITS))
        cases = outputs if round_id == 1 else list(reversed(outputs))
        loads = ("low", "high") if round_id == 1 else ("high", "low")
        for (encoders, pd), output, load in product(splits, cases, loads):
            waves.append({"round": round_id, "split": f"{encoders}:{pd}", "output_tokens": output,
                          "load": load, "global_across_splits_and_rounds": True,
                          "arrival_rate_formula": ("0.85" if load == "low" else "1.15") + " * frozen_best_primary_score_for_this_output_case",
                          "offer_duration_s": wave_seconds,
                          "primary_interval_s": [20, 100] if wave_seconds == 120 else [30, 150],
                          "combined_drain_cap_s": 60,
                          "arrival_sequence": "Frozen absolute open-loop schedule; no refill or response-driven admission."})
    return {"schema_version": 1, "execution_authorized": False, "status": "NOT_GPU_READY",
            "scientific_verdict": "INCONCLUSIVE", "model": "OpenGVLab/InternVL2_5-8B (proposed)",
            "primary_estimator": "tile_linear_OLS_v1",
            "named_sensitivity_estimator": "tile_linear_NNLS_v1_no_fallback_or_outcome_swap",
            "prediction_support": {"reachable_tile_counts": [1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13],
                                   "calibration_tile_counts": [1, 3, 5, 7, 10],
                                   "heldout_tile_counts": [6, 13],
                                   "T13": "User-requested predeclared extrapolation; old Qwen support policy unchanged"},
            "runtime_qualified": False,
            "acceptance_issue": "<new_acceptance_issue>", "model_revision": "<accepted_model_revision>",
            "runtime_source_revision": "<accepted_runtime_source_revision>",
            "budget": values, "waves": waves,
            "blocked_run_argv": None,
            "blockers": ["New non-Qwen execution grant; current E2/E3 grant does not authorize this campaign.",
                         "Accepted issue, frozen gates and exact selected OLS/NNLS implementation before calibration.",
                         "Reviewed non-Qwen launch/source/token/cache/physical-call adapter and executable argv.",
                         "Current InternVL parser/EC metadata path does not deliver the required embeddings; raw-image fallback and single-PD seed/clone seams need a reviewed adapter.",
                         "Weights are not cached in the inspected candidate roots; no download is authorized by CPU preparation.",
                         "Native qualification of actual V, single-PD auto-KV and output contract.",
                         "Fresh source freeze before calibration; forecast/rates/schedules ACK before ANY heldout GPU work."],
            "counterbalance_limit": "Two reversed orders do not fully balance the middle split across all temporal positions.",
            "low_load_oracle_policy": "Retain response ties; no capacity winner from lambda-capped low-load SSE.",
            "outcome_policy": "Report throughput/SLO Pareto relations and incomparable/tied cases, never unconditional dual-first."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tier", choices=TIERS, required=True)
    parser.add_argument("--wave-seconds", choices=(120, 180), type=int, required=True)
    parser.add_argument("--include-flip-case", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output).absolute()
    own = Path(__file__).resolve().parent
    if not output.is_relative_to(own) or output.exists() or output.parent.resolve() != own:
        raise ValueError("fresh_protocol_local_output_required")
    value = enumerate_plan(args.tier, args.wave_seconds, args.include_flip_case)
    with output.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, sort_keys=True, indent=2, allow_nan=False)
        handle.write("\n")
    print(json.dumps({"status": value["status"], "execution_authorized": False,
                      "service_waves": len(value["waves"]), "allocated_GPU_hours_proposed": value["budget"]["allocated_GPU_hours"]}, sort_keys=True))


if __name__ == "__main__":
    main()
