"""Tiny deterministic NNLS by exhaustive support enumeration; CPU/NumPy only.

This is a prospective estimator, not a repair of any frozen OLS forecast.
No observations, files, workload choices or campaign thresholds enter here.
"""
from __future__ import annotations

import math

import numpy as np


VERSION = "nonnegative-coefficients-1.0.0"
MAX_COLUMNS = 3


class FitError(ValueError):
    """Public, constant numerical failure reason."""


def solve(matrix, response):
    """Minimize ||A c-y||^2 for c>=0, at most three columns.

    Positive column and response scaling preserve this objective's minimizer.
    Every linearly independent support is solved; negative free coefficients
    are rejected, never clipped. KKT checks use a fixed roundoff tolerance.
    Equal *floating-point* objectives choose fewer free columns, then the
    smaller bit mask (coefficient order a,b,c). No near-objective tie window
    discards a small improvement. A singular support is skipped; absence of
    any certified candidate is an explicit failure.
    """
    try:
        a = np.asarray(matrix, dtype=np.float64)
        y = np.asarray(response, dtype=np.float64)
    except (TypeError, ValueError, OverflowError) as error:
        raise FitError("NNLS_invalid_array") from error
    if (a.ndim != 2 or y.ndim != 1 or a.shape[0] != len(y)
            or not 1 <= a.shape[1] <= MAX_COLUMNS or len(y) == 0
            or not np.isfinite(a).all() or not np.isfinite(y).all()):
        raise FitError("NNLS_invalid_shape_or_nonfinite_input")
    # max-then-norm avoids overflow while computing a column's L2 norm.
    maxima = np.max(np.abs(a), axis=0)
    nonzero = maxima > 0
    column_scale = np.ones(a.shape[1], dtype=np.float64)
    with np.errstate(over="ignore", invalid="ignore"):
        column_scale[nonzero] = maxima[nonzero] * np.linalg.norm(
            a[:, nonzero] / maxima[nonzero], axis=0)
    if not np.isfinite(column_scale).all() or np.any(column_scale <= 0):
        raise FitError("NNLS_column_scale_nonfinite")
    maximum_response = float(np.max(np.abs(y)))
    response_scale = maximum_response if maximum_response > 0 else 1.0
    design, target = a / column_scale, y / response_scale
    tolerance = float(64 * np.finfo(np.float64).eps * max(a.shape))
    candidates, singular_supports = [], []
    for mask in range(1 << a.shape[1]):
        free = [i for i in range(a.shape[1]) if mask & (1 << i)]
        coefficients = np.zeros(a.shape[1], dtype=np.float64)
        if free:
            try:
                fitted, _, rank, _ = np.linalg.lstsq(design[:, free], target, rcond=None)
            except np.linalg.LinAlgError as error:
                raise FitError("NNLS_linear_algebra_failure") from error
            if rank != len(free):
                singular_supports.append(mask)
                continue
            if not np.isfinite(fitted).all() or np.any(fitted < 0):
                continue
            coefficients[free] = fitted
        residual = design @ coefficients - target
        gradient = design.T @ residual
        inactive = [i for i in range(a.shape[1]) if i not in free]
        if (free and np.any(np.abs(gradient[free]) > tolerance)) or (
                inactive and np.any(gradient[inactive] < -tolerance)):
            continue
        objective = float(residual @ residual)
        if not math.isfinite(objective):
            continue
        candidates.append((objective, len(free), mask, coefficients, gradient))
    if not candidates:
        raise FitError("NNLS_no_KKT_certified_candidate")
    objective, _, mask, normalized, gradient = min(candidates, key=lambda row: row[:3])
    with np.errstate(over="ignore", invalid="ignore"):
        coefficients = normalized * response_scale / column_scale
    if not np.isfinite(coefficients).all() or np.any(coefficients < 0):
        raise FitError("NNLS_nonfinite_or_negative_solution")
    return {
        "coefficients": coefficients.tolist(),
        "solver": "exhaustive_independent_support_numpy_lstsq_KKT",
        "coefficient_constraint": "all_coefficients_nonnegative",
        "column_l2_scales": column_scale.tolist(),
        "response_scale": response_scale,
        "normalized_residual_sum_squares": objective,
        "normalized_gradient": gradient.tolist(),
        "KKT_roundoff_tolerance": tolerance,
        "chosen_support_mask": mask,
        "chosen_free_columns": [i for i in range(a.shape[1]) if mask & (1 << i)],
        "enumerated_support_count": 1 << a.shape[1],
        "KKT_certified_candidate_count": len(candidates),
        "singular_support_masks": singular_supports,
        "exact_objective_tie_masks": [row[2] for row in candidates if row[0] == objective],
        "tie_rule": "exact_float_objective_then_fewest_free_columns_then_lowest_mask",
        "rcond": None,
    }
