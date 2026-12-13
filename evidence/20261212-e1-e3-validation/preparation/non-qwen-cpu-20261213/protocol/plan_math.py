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
TIERS = ("core_estimator_only", "recommended_one_output", "expanded_two_output")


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


def optional_extra_flip_rule(base_best_splits, candidates):
    """Additional case beyond an elected 64/128 expansion; never duplicate128."""
    first = flip_rule(base_best_splits, candidates)
    if first["status"] != "CALIBRATION_ONLY_TRIGGER":
        return first
    if first["output_tokens"] == 128:
        return {"status": "NOT_TRIGGERED", "reason": "128_flip_already_covered_by_expanded_case", "output_tokens": None}
    return {**first, "status": "CALIBRATION_ONLY_EXTRA_CASE", "reason": "first_unique_flip_after_unchanged128_not_a_duplicate"}


def stage0_proposal():
    return {"status": "NOT_GPU_READY", "execution_authorized": False,
            "scope": "Future bounded native qualification, calibration-only images/output8, E plus PD; no model fit or heldout request.",
            "conditional_GPU_count": 2, "wall_cap_seconds": 600, "allocated_GPU_hour_cap_if_2GPU": 2*600/3600,
            "four_GPU_fallback_cap_if_separately_selected": 4*600/3600,
            "two_GPU_condition": "A reviewed adapter and allocator must support one E GPU plus one PD GPU. Four GPUs are not an automatic fallback.",
            "literal_phase_caps_seconds": {"bringup": 240, "warmup": 60, "native_transfer_cache_metadata_probe": 120,
                                            "cleanup": 60, "preserved_failure_allowance": 120},
            "required_proof": ["Embedding metadata present and source-bound; no raw-image fallback",
                               "PD placeholder/native V agreement and successful strict DONE",
                               "Cache policy/counters and physical call/member conservation",
                               "Exact model/tokenizer/runtime/hook identity and resolved auto-KV"],
            "stop": "On failure preserve bytes/cost and stop; no automatic main run or unreviewed in-allocation patch."}


def budget(tier, wave_seconds=120, include_extra=False, serial_phase_cap_s=120, startup_cap_s=240):
    if tier not in TIERS or wave_seconds not in (120, 180) or (include_extra and tier != "expanded_two_output"):
        raise ValueError("unsupported_preparation_tier")
    if serial_phase_cap_s != 120 or startup_cap_s not in (240, 360):
        raise ValueError("unsupported_declared_phase_cap")
    base_cases = 0 if tier == "core_estimator_only" else 1 if tier == "recommended_one_output" else 2
    service_deployments = 0 if base_cases == 0 else 6
    deployment_count = 2 + service_deployments
    pd_reference_outputs = 4 if include_extra else 2 if tier == "expanded_two_output" else 1
    base_wave_count = base_cases * 2 * 3 * 2
    maximum_wave_count = base_wave_count + (12 if include_extra else 0)
    components = {
        "allocation_binding_and_initial_health": 120,
        "all_process_bringups": deployment_count * startup_cap_s,
        "disjoint_warmup_caps": deployment_count * 60,
        "five_calibration_serial_phase_caps": 5 * serial_phase_cap_s,
        "five_calibration_backlog_fixed_clocks": 5 * 45,
        "five_calibration_serial_drains": 5 * 15,
        "five_calibration_backlog_drains": 5 * 30,
        "two_heldout_anchor_serial_phase_caps": 2 * serial_phase_cap_s,
        "two_heldout_anchor_backlog_fixed_clocks": 2 * 45,
        "two_heldout_anchor_serial_drains": 2 * 15,
        "two_heldout_anchor_backlog_drains": 2 * 30,
        "single_PD_C64_reference_fixed_clocks": pd_reference_outputs * 45,
        "single_PD_reference_drain_caps": pd_reference_outputs * 30,
        "service_offer_fixed_clocks_maximum": maximum_wave_count * wave_seconds,
        "service_combined_drain_caps_maximum": maximum_wave_count * 60,
        "allocated_preheldout_source_audit_fit_freeze_CPU_cap": 120,
        "live_forecast_publication_ACK_cap": 180,
        "live_schedule_publication_ACK_cap": 180,
        "persistent_journal_seal_and_shutdown": 120,
    }
    phase_caps = math.fsum(components.values())
    contingency = 600
    ceiling = phase_caps + contingency
    requested_seconds = math.ceil(ceiling/900)*900
    scientific = 7*45 + pd_reference_outputs*45 + maximum_wave_count*wave_seconds
    stage0_hours = stage0_proposal()["allocated_GPU_hour_cap_if_2GPU"]
    return {"tier": tier, "wave_seconds": wave_seconds, "optional_extra_case": include_extra,
            "base_service_wave_count": base_wave_count, "maximum_service_wave_count": maximum_wave_count, "deployment_count": deployment_count,
            "single_PD_calibration_output_count": pd_reference_outputs,
            "irreducible_fixed_scientific_clock_seconds": scientific,
            "required_strict_serial_completions": 7*24,
            "serial_contract": "Each 24-request serial phase must finish within its one120s cap; otherwise INCONCLUSIVE. No per-request runtime guarantee or additional24*10s charge.",
            "literal_phase_caps_seconds": components, "literal_phase_cap_sum_seconds": phase_caps,
            "reservation_contingency_seconds": contingency, "main_reservation_ceiling_seconds": ceiling,
            "main_allocated_GPU_hour_ceiling": 4*ceiling/3600,
            "rounded_main_requested_seconds": requested_seconds, "rounded_main_requested_GPU_hours": 4*requested_seconds/3600,
            "main_allocated_GPU_count": 4,
            "separate_2GPU_stage0_cap_GPU_hours": stage0_hours,
            "combined_rounded_main_request_plus_stage0_GPU_hours": 4*requested_seconds/3600 + stage0_hours,
            "proposed_new_grant_GPU_hours_rounded": math.ceil(4*requested_seconds/3600 + stage0_hours),
            "expected_measured_runtime_seconds": None,
            "optimistic_bound": "Fixed scientific clock is a lower bound only; add unknown serial, startup, warmup, audit, drain and ACK times. No1.5-2h promise.",
            "offline_GPU_hour_charge": 0,
            "offline_scope": "Weight/model/source preflight before allocation where possible; final exact archive capture and CPU scoring after GPUs/processes released, from persistent sealed logs.",
            "budget_kind": "Literal phase-cap envelope plus separately identified reservation contingency/rounding, not measured duration or execution grant.",
            "overrun_policy": "Stop and preserve remaining work NOT_RUN; no automatic extension or rerun selection."}


def enumerate_plan(tier, wave_seconds=120, include_extra=False, startup_cap_s=240):
    values = budget(tier, wave_seconds, include_extra, startup_cap_s=startup_cap_s)
    outputs = [] if tier == "core_estimator_only" else [64] if tier == "recommended_one_output" else [64, 128]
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
            "explicit_user_settings": {"encoder_max_seqs": 1, "media_pool_workers_kM": 4,
                                       "calibration_output_tokens": 8, "primary_ColdMMMU_output_tokens": 64,
                                       "optional_alternative_output_tokens": 128, "max_model_len": 8192,
                                       "context_condition": "Verify pinned model/tokenizer metadata and every prepared prompt+V+output fits8192 before allocation",
                                       "gpu_memory_utilization": .85, "kv_cache_memory_bytes": None,
                                       "auto_KV_actual_bytes_and_tokens": None},
            "acceptance_issue": "<new_acceptance_issue>", "model_revision": "<accepted_model_revision>",
            "runtime_source_revision": "<accepted_runtime_source_revision>",
            "budget": values, "waves": waves,
            "optional_extra_case": {"enabled_for_planning": include_extra, "materialized_wave_count": 0,
                                    "maximum_additional_waves": 12 if include_extra else 0,
                                    "candidate_output_tokens": [256, 384] if include_extra else [],
                                    "selection_status": "PENDING_CALIBRATION_ONLY_RULE" if include_extra else "NOT_REQUESTED",
                                    "rule": "If128alreadyflips, it is covered by the expanded case: extraNOT_TRIGGERED. Otherwise first unique directional flip256/384. No placeholder/NOT_TRIGGERED value is a runnable wave."},
            "separate_stage0": stage0_proposal(),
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
            "overload_warning": "lambda_high=1.15*best can reach3.45times a weaker split reference on4GPUs; big queues/drain cancellation and zero-failure rejection remain possible. Missed/cancelled planned requests are not unoffered reserved tails.",
            "outcome_policy": "Report throughput/SLO Pareto relations and incomparable/tied cases, never unconditional dual-first."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tier", choices=TIERS, required=True)
    parser.add_argument("--wave-seconds", choices=(120, 180), type=int, default=120)
    parser.add_argument("--include-extra-flip-envelope", action="store_true")
    parser.add_argument("--startup-cap-seconds", choices=(240, 360), type=int, default=240)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output).absolute()
    own = Path(__file__).resolve().parent
    if not output.is_relative_to(own) or output.exists() or output.parent.resolve() != own:
        raise ValueError("fresh_protocol_local_output_required")
    value = enumerate_plan(args.tier, args.wave_seconds, args.include_extra_flip_envelope, args.startup_cap_seconds)
    with output.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, sort_keys=True, indent=2, allow_nan=False)
        handle.write("\n")
    print(json.dumps({"status": value["status"], "execution_authorized": False,
                      "materialized_service_waves": len(value["waves"]),
                      "maximum_service_waves": value["budget"]["maximum_service_wave_count"],
                      "main_GPU_hour_ceiling": value["budget"]["main_allocated_GPU_hour_ceiling"],
                      "new_grant_GPU_hours_proposed": value["budget"]["proposed_new_grant_GPU_hours_rounded"]}, sort_keys=True))


if __name__ == "__main__":
    main()
