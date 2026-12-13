"""Prospective physically constrained sensitivity variant; CPU-only.

The byte-identical original OLS predictor remains a named, independent output.
This new schema intentionally exposes no top-level materializable base rates.
Use only after a new source freeze and fresh qualified calibration captures.
No heldout outcomes or automatic data/source search are permitted.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import types

import numpy as np


VERSION = "prospective-physical-sensitivity-freeze-1.0.0"
ESTIMATOR_ID = "nonnegative_coefficients_v1"
SOURCE_NAMES = ("freeze_forecast.py", "original_ols.py", "nonnegative_lstsq.py")
SOURCE_BYTES = {"freeze_forecast.py": Path(__file__).read_bytes()}


def _sibling(name):
    """Execute the exact sibling bytes that will be checked against the lock."""
    path = Path(__file__).absolute().with_name(name)
    raw = path.read_bytes()
    SOURCE_BYTES[name] = raw
    module = types.ModuleType(f"_physical_sensitivity_{path.stem}")
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


ols = _sibling("original_ols.py")
nnls = _sibling("nonnegative_lstsq.py")


def bind_sources(sources, args):
    lock_file = Path(args.source_lock).absolute()
    ols.require(lock_file.is_relative_to(sources.root), "source_lock_outside_campaign_root")
    ols.calibration_label(lock_file.relative_to(sources.root).as_posix())
    lock = sources.document(lock_file, ols.sha_value(args.source_lock_sha256))
    ols.require(lock.get("schema_version") == 1 and lock.get("estimator_id") == ESTIMATOR_ID,
                "variant_source_lock_schema_or_estimator_mismatch")
    inventory = lock.get("files")
    ols.require(isinstance(inventory, dict) and set(inventory) == set(SOURCE_NAMES),
                "variant_source_lock_exact_inventory_required")
    for name in SOURCE_NAMES:
        path = Path(__file__).absolute().with_name(name)
        ols.require(path.is_relative_to(sources.root), "variant_source_outside_campaign_root")
        label = path.relative_to(sources.root).as_posix()
        ols.calibration_label(label)
        row = inventory[name]
        ols.require(isinstance(row, dict) and row.get("path") == label,
                    "variant_source_lock_runtime_path_mismatch")
        expected = ols.sha_value(row.get("sha256"))
        ols.require(hashlib.sha256(SOURCE_BYTES[name]).hexdigest() == expected,
                    "variant_loaded_source_SHA_mismatch")
        sources.read(path, expected)
    index_file = Path(args.calibration_index).absolute()
    ols.require(index_file.is_relative_to(sources.root), "calibration_index_outside_campaign_root")
    ols.calibration_label(index_file.relative_to(sources.root).as_posix())
    index = sources.document(index_file)
    ols.require(index.get("prospective_variant_source_lock_sha256") == args.source_lock_sha256,
                "prospective_calibration_index_source_lock_binding_required")


def fit_polynomial(tokens, values, degree):
    ols.require(type(degree) is int and degree in (1, 2), "variant_degree_must_be_affine_or_quadratic")
    # Preserve the existing typed-number, support and identifiability contract.
    fit = ols.fit_polynomial(tokens, values, degree)
    x = np.asarray([ols.finite(v, True) / ols.SCALE for v in tokens])
    matrix = np.column_stack([x**i for i in range(degree + 1)])
    solution = nnls.solve(matrix, values)
    scaled = solution.pop("coefficients") + [0.0] * (2 - degree)
    return {**fit, "scaled_coefficients_abc": scaled,
            "raw_coefficients_abc": [scaled[i] / ols.SCALE**i for i in range(3)],
            "estimator_id": ESTIMATOR_ID, "nonnegative_solver": solution}


def constrained(original, stage):
    result = {"estimator_id": ESTIMATOR_ID,
              "fit_method": "equal_anchor_nonnegative_coefficient_lstsq_M_P_affine_X_GPU_serial_quadratic",
              "scientific_verdict": "INCONCLUSIVE", "fit_models": {}, "forecasts": [],
              "outputs": [], "abstentions": [], "status": "ABSTAIN",
              "semantic_kind": "new_prospective_physically_constrained_sensitivity_not_paper_Algorithm2_validation"}
    Bs = ("B1", "B4") if stage == "e2" else ("B1",)
    # A failed input graph cannot be rescued by extracting partial fit_inputs.
    if original.get("status") == "ABSTAIN" or len(original.get("forecasts", [])) != 2 * len(Bs):
        result["abstentions"].append({"scope": "input_graph", "reason": "original_qualified_input_graph_unavailable"})
        return result
    for B in Bs:
        old_fits = original.get("fit_models", {}).get(B, {})
        fits = {}
        try:
            ols.require(set(ols.LANE_DEGREES).issubset(old_fits),
                        "incomplete_qualified_five_anchor_matrix_no_partial_fit")
            for lane, degree in ols.LANE_DEGREES.items():
                old = old_fits[lane]
                ols.require(old["training_V"] == list(ols.ANCHORS[stage]) and old["degree"] == degree,
                            "variant_exact_five_anchor_support_required")
                fits[lane] = fit_polynomial(old["training_V"], old["training_demand_ms"], degree)
        except (ols.Invalid, nnls.FitError, KeyError, TypeError, ValueError, np.linalg.LinAlgError) as error:
            fits = {}
            result["abstentions"].append({"scope": B, "reason": str(error) if isinstance(error, (ols.Invalid, nnls.FitError)) else type(error).__name__})
        # The predeclared direct-response comparator remains original OLS;
        # it is not another candidate model or a source of encoder scaling.
        if fits and "direct_response" in old_fits:
            fits["direct_response"] = old_fits["direct_response"]
        targets = [row["workload"] for row in original["forecasts"] if row["B"] == B]
        pd_rows = {(B, row["workload"]["workload_id"], row["workload"]["output_tokens"]): row["PD"]
                   for row in original["forecasts"] if row["B"] == B}
        result["fit_models"][B] = fits
        result["forecasts"].extend(ols.forecasts(fits, targets, pd_rows, B))
    if stage == "e3":
        for row in result["forecasts"]:
            choice = row["methods"]["full_lane"]["conditional_hybrid"]
            if choice["status"] == "conditional_hybrid_prediction":
                result["outputs"].append({"output_tokens": row["workload"]["output_tokens"],
                                          "base_rate": choice["best_conditional_score_rps"]})
        result["outputs"].sort(key=lambda row: row["output_tokens"])
    result["status"] = "frozen_conditional_forecasts" if all(
        row["methods"]["full_lane"]["conditional_hybrid"]["status"] == "conditional_hybrid_prediction"
        for row in result["forecasts"]) else "ABSTAIN_or_partial"
    return result


def freeze(args):
    result = {"schema_version": 1, "version": VERSION,
              "kind": "prospective_physical_constraint_sensitivity_freeze", "stage": args.stage,
              "generated_UTC": datetime.now(timezone.utc).isoformat(),
              "scientific_verdict": "INCONCLUSIVE", "status": "ABSTAIN", "outputs": [],
              "estimators": {}, "abstentions": [], "source_sha256": {},
              "source_lock_sha256": args.source_lock_sha256,
              "limits": ["New prospective sensitivity variant; does not validate the original paper Algorithm 2.",
                         "Original OLS forecasts and abstentions remain separate and unchanged.",
                         "Fresh qualified calibration after source freeze is required; file mtimes do not prove it.",
                         "No physical capacity, architecture, service/SLO or performance claim is established.",
                         "No top-level E3 materializable rates; any future adapter needs separate review and freeze."]}
    sources = ols.Sources(args.campaign_root)
    try:
        ols.require(not getattr(args, "primary_nonnegative_e2", False) or args.stage == "e2",
                    "nonnegative_primary_projection_is_E2_only")
        bind_sources(sources, args)
        original = ols.freeze(args)
        for label, expected in original["source_sha256"].items():
            sources.read(sources.root / ols.safe_label(label), expected)
        result["estimators"]["original_ols"] = original
        result["estimators"][ESTIMATOR_ID] = constrained(original, args.stage)
        sources.final_recheck()
        result["status"] = "frozen_sensitivity_estimators" if original["status"] != "ABSTAIN" else "ABSTAIN"
    except (ols.Invalid, nnls.FitError, KeyError, TypeError, ValueError, OSError, np.linalg.LinAlgError) as error:
        result["status"], result["estimators"] = "ABSTAIN", {}
        result["abstentions"].append({"scope": "input_graph", "reason": str(error) if isinstance(error, (ols.Invalid, nnls.FitError)) else type(error).__name__})
    result["source_sha256"] = sources.hashes
    if getattr(args, "primary_nonnegative_e2", False) and result["estimators"]:
        return project_nonnegative_e2(result)
    return result


def project_nonnegative_e2(sensitivity):
    """Explicit E2-only legacy-schema projection for a separately frozen run.

    Retains both full estimator outputs. It does not mutate the original OLS
    result, select a method after results, or permit E3 schedule materialization.
    """
    ols.require(sensitivity["stage"] == "e2", "nonnegative_primary_projection_is_E2_only")
    original = sensitivity["estimators"]["original_ols"]
    primary = sensitivity["estimators"][ESTIMATOR_ID]
    return {**original,
            "version": VERSION,
            "kind": "e2_frozen_forecast",
            "generated_UTC": sensitivity["generated_UTC"],
            "scientific_verdict": "INCONCLUSIVE",
            "predictor_source_sha256": hashlib.sha256(SOURCE_BYTES["freeze_forecast.py"]).hexdigest(),
            "fit_method": primary["fit_method"],
            "numerical_library": {"numpy": np.__version__, "dtype": "float64",
                                  "solver": "exhaustive_independent_support_numpy_lstsq_KKT", "rcond": None},
            "primary_estimator": ESTIMATOR_ID,
            "projection_kind": "explicit_new_E2_sensitivity_primary_not_original_Algorithm2",
            "status": primary["status"],
            "fit_models": primary["fit_models"], "forecasts": primary["forecasts"],
            "outputs": [],
            "abstentions": original["abstentions"] + primary["abstentions"],
            "source_sha256": sensitivity["source_sha256"],
            "source_lock_sha256": sensitivity["source_lock_sha256"],
            "named_estimators": sensitivity["estimators"],
            "limits": sensitivity["limits"],
            "assumptions": original["assumptions"] + [
                "All M/P/X/G/serial polynomial coefficients are nonnegative in this new prospective estimator.",
                "The direct-calibration-response comparator retains its original unconstrained OLS fit."]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("e2", "e3"), required=True)
    parser.add_argument("--primary-nonnegative-e2", action="store_true",
                        help="Explicit new E2-only NNLS primary projection; retains both named estimators.")
    for name in ("campaign-root", "calibration-index", "prepared", "token-log", "source-lock", "source-lock-sha256", "output"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args(argv)
    output = Path(args.output).absolute()
    root = Path(args.campaign_root).resolve(strict=True)
    ols.require(output.is_relative_to(root) and not output.exists(), "output_not_fresh_owned")
    for protected in (Path(args.prepared).resolve(), root / "code"):
        ols.require(not output.is_relative_to(protected), "output_inside_read_only_input")
    ols.require(output.parent.is_dir() and output.parent.resolve() == output.parent,
                "output_parent_not_existing_regular_directory")
    result = freeze(args)
    with output.open("xb") as handle:
        handle.write(ols.encoded(result) + b"\n")
        handle.flush()
        os.fsync(handle.fileno())
    print(json.dumps({"status": result["status"], "stage": args.stage,
                      "estimators": list(result.get("named_estimators", result.get("estimators", {}))),
                      "output_sha256": ols.digest(output.read_bytes())}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
