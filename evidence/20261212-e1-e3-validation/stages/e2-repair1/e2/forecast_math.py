"""CPU-only E2 arithmetic; source qualification belongs to the outer validator.

This module does not capture traces, inspect validation outcomes, or operate
resources. Requires NumPy for stable quadratic least squares only.
"""
import math

import numpy as np


SCALE = 4096.0
SPLITS = ((1, 3), (2, 2), (3, 1))


def number(value, *, positive=False):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("finite typed number required")
    if value < 0 or (positive and value <= 0):
        raise ValueError("nonnegative/positive number required")
    return float(value)


def weighted(values, weights):
    if len(values) != len(weights) or not values:
        raise ValueError("nonempty matched values/weights required")
    clean = [number(w) for w in weights]
    total = math.fsum(clean)
    if total <= 0:
        raise ValueError("positive total weight required")
    return math.fsum(number(v) * w for v, w in zip(values, clean)) / total


def fit_quadratic(visual_tokens, demand_ms):
    """Equal anchor weights, basis [1,V/4096,(V/4096)^2]."""
    if len(visual_tokens) != len(demand_ms) or len(set(visual_tokens)) < 3:
        raise ValueError("at least three distinct matched anchors required")
    x = np.asarray([number(v, positive=True) / SCALE for v in visual_tokens])
    y = np.asarray([number(v, positive=True) for v in demand_ms])
    coeff, _, rank, _ = np.linalg.lstsq(np.column_stack((np.ones(len(x)), x, x*x)), y, rcond=None)
    if rank != 3 or not np.isfinite(coeff).all():
        raise ValueError("quadratic fit is not identifiable")
    return {"coefficients": coeff.tolist(), "scale": SCALE,
            "calibration_range": [min(visual_tokens), max(visual_tokens)]}


def expected_demand(fit, visual_tokens, weights):
    lo, hi = fit["calibration_range"]
    tokens = [number(v, positive=True) for v in visual_tokens]
    if any(v < lo or v > hi for v in tokens):
        raise ValueError("out of calibrated support; no silent extrapolation")
    a, b, c = fit["coefficients"]
    if not all(type(v) in (int, float) and math.isfinite(v) for v in (a, b, c)):
        raise ValueError("nonfinite fitted coefficients")
    # A negative point cannot be hidden inside a positive workload average.
    point = [a + b*(v/SCALE) + c*(v/SCALE)**2 for v in tokens]
    if any(not math.isfinite(v) or v <= 0 for v in point):
        raise ValueError("nonpositive lane prediction; abstain, do not clip/refit")
    return weighted(point, weights)


def encoder_reference(lane_fits, visual_tokens, weights, *, worker_only=False):
    names = ("worker_X",) if worker_only else ("media_pool", "processor", "worker_X")
    demands = {name: expected_demand(lane_fits[name], visual_tokens, weights) for name in names}
    dominant = max(names, key=lambda name: demands[name])
    return {"rps": 1000.0 / demands[dominant], "expected_normalized_ms": demands,
            "dominant_audited_lane": dominant,
            "semantic_kind": "partial_worker_reference" if worker_only else "audited_lane_resource_reference"}


def finite_single_pd_reference(successful_done_count, duration_s=20):
    if type(successful_done_count) is not int or successful_done_count < 0:
        raise ValueError("typed nonnegative completion count required")
    if duration_s != 20 or type(duration_s) not in (int, float):
        raise ValueError("predeclared fixed20s PD reference required")
    return {"rps": successful_done_count / 20.0,
            "semantic_kind": "finite_empirical_single_PD_reference",
            "physical_capacity_or_bound": False}


def kv_token_steps(input_tokens, output_tokens, chunk_tokens):
    if any(type(x) is not int for x in (input_tokens, output_tokens, chunk_tokens)):
        raise ValueError("typed integer token counts required")
    if min(input_tokens, output_tokens, chunk_tokens) <= 0:
        raise ValueError("positive token counts required")
    q = (input_tokens + chunk_tokens - 1) // chunk_tokens - 1
    return (chunk_tokens*q*(q+1)//2 + input_tokens*(1+output_tokens)
            + output_tokens*(output_tokens+1)//2)


def paper_pd_packing(kv_capacity_tokens, step_ms, chunk_tokens, lengths, weights):
    """Optional Eq16/17 arithmetic, never a source-qualification substitute."""
    if type(kv_capacity_tokens) is not int or kv_capacity_tokens <= 0 or not lengths:
        raise ValueError("actual positive typed KV capacity and lengths required")
    tau = number(step_ms, positive=True) / 1000.0
    works = [kv_token_steps(i, o, chunk_tokens) for i, o in lengths]
    largest = max(i + o for i, o in lengths)
    if kv_capacity_tokens <= largest:
        raise ValueError("Eq17 packing condition M_KV>Lmax not met")
    average_work = weighted(works, weights)
    return {"lower_rps": (kv_capacity_tokens-largest)/(tau*average_work),
            "upper_rps": kv_capacity_tokens/(tau*average_work),
            "E_W_KV": average_work, "Lmax": largest,
            "semantic_kind": "paper_packing_model_conditional_on_native_inputs"}


def joint_hybrid(encoder_rps, pd_reference_rps, tie_tolerance=1e-12):
    """All three splits, honest unknown/zero handling and fixed tie order."""
    if encoder_rps is None or pd_reference_rps is None:
        return {"status": "ABSTAIN", "reason": "unknown_E_or_PD_input", "scores": [], "recommended_split": None}
    e, p = number(encoder_rps, positive=True), number(pd_reference_rps)
    scores = [{"split": f"{ne}:{nd}", "conditional_response_reference_rps": min(ne*e, nd*p)} for ne, nd in SPLITS]
    maximum = max(q["conditional_response_reference_rps"] for q in scores)
    chosen = next(q["split"] for q in scores if maximum-q["conditional_response_reference_rps"] <= tie_tolerance)
    return {"status": "conditional_hybrid_prediction" if maximum > 0 else "ABSTAIN",
            "reason": None if maximum > 0 else "all_scores_zero_no_action",
            "semantic_kind": "conditional_hybrid_not_joint_capacity_bound",
            "scores": scores, "recommended_split": chosen if maximum > 0 else None}


def response_gap(predicted, observed, semantic_kind):
    p, y = number(predicted), number(observed)
    return {"semantic_kind": semantic_kind, "signed_rps_gap": p-y,
            "absolute_rps_gap": abs(p-y),
            "signed_relative_gap": (p-y)/y if y > 0 else None,
            "absolute_relative_gap": abs(p-y)/y if y > 0 else None,
            "zero_observed_denominator": y == 0}

