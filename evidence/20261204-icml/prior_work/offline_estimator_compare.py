"""Retrospective CPU comparison of frozen demand curves and matched regressors.

This program never imports an inference engine or accesses a GPU. It consumes
the historical component-frozen.json and component-validation.json formats.
New baselines are fitted only to the retained training anchors. Their selection
is retrospective; this analysis is not a prospectively frozen new experiment.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import sys

import numpy as np
from numpy.polynomial import Polynomial
import sklearn


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_modserve():
    source = Path(__file__).parent / "third_party/modserve/model.py"
    spec = importlib.util.spec_from_file_location("pinned_modserve_model", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.StageModel, source


def positive_rates(demands):
    demands = np.asarray(demands, dtype=float)
    if not np.isfinite(demands).all() or (demands <= 0).any():
        raise ValueError("A fitted demand is nonpositive or nonfinite; recalibrate rather than clip")
    return 1000 / demands


def compare(frozen_path: Path, validation_path: Path):
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    frozen_digest = digest(frozen_path)
    if validation["fit_sha256"] != frozen_digest:
        raise ValueError("Validation does not bind the supplied frozen model bytes")
    training = frozen["training"]
    heldout = validation["heldout"]
    train_v = np.asarray([row["visual_tokens"] for row in training], dtype=float)
    test_v = np.asarray([row["visual_tokens"] for row in heldout], dtype=float)
    if len(set(train_v)) != len(train_v) or set(train_v) & set(test_v):
        raise ValueError("Expected distinct training anchors and disjoint held-out anchors")
    if min(test_v) < min(train_v) or max(test_v) > max(train_v):
        raise ValueError("This historical comparison is restricted to interpolation")

    model = frozen["model"]
    parallelism = model["parallelism"]
    stage_model, rf_source = load_modserve()
    rates = {
        "frozen_components": np.asarray([row["e_rate_rps"]["components"] for row in heldout]),
    }
    coefficients = {}
    for lane in ("G", "X"):
        # Match the service-demand target and exposure budget for RF and OLS.
        # The supplied means already include the declared per-anchor capture.
        target = np.asarray([row["saturated_ms"][lane] / parallelism[lane] for row in training])
        quadratic = Polynomial.fit(train_v, target, 2).convert()
        coefficients[f"quadratic_{lane}"] = quadratic.coef.tolist()
        rates[f"quadratic_{lane}"] = positive_rates(quadratic(test_v))
        points = [
            {"parallelism": 1, "batch": 1, "load_unit": float(v), "latency_ms": float(d)}
            for v, d in zip(train_v, target, strict=True)
        ]
        rf = stage_model.fit(points, stage=lane, n_estimators=300, random_state=0)
        predicted = [rf.predict_latency(1, 1, float(v)) for v in test_v]
        rates[f"random_forest_{lane}"] = positive_rates(predicted)

    empirical = Polynomial.fit(
        train_v, [1000 / row["observed_e_rps"] for row in training], 2
    ).convert()
    coefficients["direct_saturation_demand"] = empirical.coef.tolist()
    rates["direct_saturation_demand"] = positive_rates(empirical(test_v))
    # Expose the exact fixed-dominant-lane equivalence separately from the
    # unrestricted direct-X regression. The frozen X curve uses G curvature
    # plus an affine CPU wrapper, so it need not equal quadratic_X above.
    frozen_x = Polynomial(model["saturated_ms"]["X"]) / parallelism["X"]
    rates["frozen_X_only"] = positive_rates(frozen_x(test_v))

    observed = np.asarray([row["observed_e_rps"] for row in heldout], dtype=float)
    if (observed <= 0).any():
        raise ValueError("Observed rate must be positive")
    draws = np.random.default_rng(327).integers(0, len(heldout), (10000, len(heldout)))
    reference = np.abs(rates["frozen_components"] - observed)
    metrics = {}
    for name, predicted in rates.items():
        error = predicted - observed
        absolute = np.abs(error)
        difference = (absolute[draws] - reference[draws]).mean(axis=1)
        metrics[name] = {
            "mae_rps": float(absolute.mean()),
            "rmse_rps": float(np.sqrt(np.mean(error**2))),
            "bias_rps": float(error.mean()),
            "mape_pct": float(100 * np.mean(absolute / observed)),
            "minus_component_mae_rps_bootstrap_95pct": np.quantile(difference, (0.025, 0.975)).tolist(),
        }
    rows = [
        {"visual_tokens": int(v), "observed_e_rps": float(observed[i]),
         "predicted_e_rps": {name: float(values[i]) for name, values in rates.items()}}
        for i, v in enumerate(test_v)
    ]
    return {
        "analysis_status": "retrospective_cpu_analysis",
        "acceptance_status": "INCONCLUSIVE",
        "scope": "Encoder rate interpolation across retained held-out anchors; no new serving or quality experiment",
        "inputs": {
            "frozen_model": {"name": frozen_path.name, "sha256": frozen_digest},
            "validation": {"name": validation_path.name, "sha256": digest(validation_path)},
            "modserve_model": {"name": "third_party/modserve/model.py", "sha256": digest(rf_source),
                               "revision": "c7a3e9ac116b735b14bfaeaf575ee048b4c02c23"},
        },
        "software": {"python": platform.python_version(), "numpy": np.__version__, "scikit_learn": sklearn.__version__},
        "training_anchor_count": len(training),
        "heldout_anchor_count": len(heldout),
        "rf_configuration": {"n_estimators": 300, "random_state": 0, "features": ["parallelism", "batch", "load_unit"],
                             "adaptation": "parallelism=1, batch=1, load_unit=V; normalized mean service demand as latency target"},
        "bootstrap": {"unit": "heldout_anchor", "draws": 10000, "seed": 327,
                      "effect": "baseline absolute rate error minus frozen component absolute rate error"},
        "metrics": metrics,
        "frozen_X_only_max_abs_rate_difference_from_full_components": float(np.max(np.abs(rates["frozen_X_only"] - rates["frozen_components"]))),
        "coefficients_ms": coefficients,
        "heldout": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen-model", type=Path, required=True)
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = compare(args.frozen_model, args.validation)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"analysis_status": result["analysis_status"], "metrics": result["metrics"]}, indent=2))


if __name__ == "__main__":
    main()
