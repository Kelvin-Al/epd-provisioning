"""Recompute a retrospective EPD evidence audit; no SSH, GPU, or network use."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import platform
import sys
import tarfile

import numpy as np
from numpy.polynomial import Polynomial

# Replaying a portable evidence pack must not add machine-specific .pyc files.
sys.dont_write_bytecode = True


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read(path: Path):
    return json.loads(path.read_bytes())


def contained(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Source path escapes the caller-supplied root")
    return path


def metrics(rows, target, predicted):
    observed = np.array([row[target] for row in rows], dtype=float)
    names = list(rows[0][predicted])
    values = np.array([[row[predicted][name] for name in names] for row in rows])
    errors = values - observed[:, None]
    losses = np.abs(errors)
    # Match the historical evaluator: resample six held-out anchors, after
    # averaging the two load-rung windows within each anchor.
    samples = np.random.default_rng(327).integers(0, len(rows), (10000, len(rows)))
    effects = (losses[samples, 1:] - losses[samples, :1]).mean(axis=1)
    result = {}
    for i, name in enumerate(names):
        result[name] = {
            "mae": float(losses[:, i].mean()),
            "rmse": float(np.sqrt(np.mean(errors[:, i] ** 2))),
            "bias": float(errors[:, i].mean()),
            "mape_pct": float(100 * np.mean(losses[:, i] / observed)),
        }
        if i:
            result[name]["baseline_minus_component_mae_bootstrap_95pct"] = np.quantile(
                effects[:, i - 1], (0.025, 0.975)
            ).tolist()
    return result


def assert_numeric(actual, expected):
    """Floating-point replay tolerance, not a serving acceptance threshold."""
    if isinstance(expected, dict):
        if set(actual) != set(expected):
            raise AssertionError("Numerical replay keys differ")
        for key in expected:
            assert_numeric(actual[key], expected[key])
    elif expected is None:
        if actual is not None:
            raise AssertionError("Numerical replay null differs")
    else:
        np.testing.assert_allclose(actual, expected, rtol=1e-10, atol=1e-10)


def verify_private_sources(source_root: Path | None, provenance):
    if source_root is None:
        return {"status": "not_supplied", "verified_files": 0, "archives": []}
    verified = 0
    for entry in provenance["source_files"]:
        relative = entry["source_relative_path"]
        if "::" in relative:
            archive_name, member_name = relative.split("::", 1)
            with tarfile.open(contained(source_root, archive_name)) as archive:
                member = archive.getmember(member_name)
                if not member.isfile() or ".." in PurePosixPath(member.name).parts:
                    raise ValueError("Invalid reference archive member")
                data = archive.extractfile(member).read()
        else:
            data = contained(source_root, relative).read_bytes()
        if len(data) != entry["bytes"] or sha256(data) != entry["sha256"]:
            raise AssertionError(f"Historical source identity mismatch: {entry['id']}")
        verified += 1
    archives = []
    for entry in provenance["public_archives"]:
        data = contained(source_root, entry["source_relative_path"]).read_bytes()
        blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
        if len(data) != entry["bytes"] or sha256(data) != entry["sha256"] or blob != entry["git_blob_sha1"]:
            raise AssertionError("Public artifact bytes differ from pinned Git blob")
        archives.append({"artifact": entry["source_relative_path"], "matches_pinned_git_blob": True,
                         "sha256": sha256(data), "bytes": len(data)})
    return {"status": "identities_match", "verified_files": verified, "archives": archives}


def audit(root: Path, source_root: Path | None):
    provenance = read(root / "provenance.json")
    for entry in provenance["source_files"]:
        if "pack_path" in entry:
            data = contained(root, entry["pack_path"]).read_bytes()
            if len(data) != entry["bytes"] or sha256(data) != entry["sha256"]:
                raise AssertionError(f"Pack member identity mismatch: {entry['id']}")
    for entry in provenance["public_plan_sources"]:
        data = contained(root, entry["pack_path"]).read_bytes()
        blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
        if sha256(data) != entry["sha256"] or blob != entry["git_blob_sha1"]:
            raise AssertionError("Public plan bytes differ from pinned Git blob")
    frozen_bytes = (root / "data/frozen-model.json").read_bytes()
    frozen = json.loads(frozen_bytes)
    fit_bytes = (root / "data/component-frozen.json").read_bytes()
    fit = json.loads(fit_bytes)
    validation = read(root / "data/component-validation.json")
    if validation["fit_sha256"] != sha256(fit_bytes):
        raise AssertionError("Held-out report is not bound to the exported component fit")

    plan_links = []
    for filename in ("mmmu-plan.json", "synthetic-plan.json", "cold-plan.json"):
        plan = read(root / "public_plans" / filename)
        digest = plan.get("calibration_sha256", plan.get("calibration_input_hashes", {}).get("model_sha256"))
        if digest != sha256(frozen_bytes):
            raise AssertionError("Public plan cites a different frozen model")
        plan_links.append({"plan": filename, "model_sha256": digest, "identity_matches": True})

    spec = importlib.util.spec_from_file_location("historical_epd_demand", root / "reference/epd_demand.py")
    reference = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reference)
    training = fit["training"]
    heldout = validation["heldout"]
    training_tokens = [row["visual_tokens"] for row in training]
    heldout_tokens = [row["visual_tokens"] for row in heldout]
    if len(set(training_tokens)) != len(training_tokens) or set(training_tokens) & set(heldout_tokens):
        raise AssertionError("Training/held-out anchor overlap or duplicated training anchor")
    refit = reference.fit_encoder({"anchors": training, "parallelism": fit["model"]["parallelism"]})
    for key in ("serial_ms", "saturated_ms", "parallelism", "fit_diagnostics"):
        assert_numeric(refit[key], fit["model"][key])
    direct_serial = Polynomial.fit(training_tokens, [row["serial_wall_ms"] for row in training], 2).convert()
    direct_saturation = Polynomial.fit(training_tokens, [1000 / row["observed_e_rps"] for row in training], 2).convert()
    assert_numeric(direct_serial.coef, fit["direct_serial"])
    assert_numeric(direct_saturation.coef, fit["direct_saturation"])
    for row in heldout:
        token_count = row["visual_tokens"]
        serial, active = reference.encoder_demands(refit, token_count)
        predictions = {
            "components": 1000 / max(active.values()),
            "gpu_only": 1000 / active["G"],
            "serial_components_as_demand": 1000 / serial,
            "direct_serial_total_as_demand": 1000 / float(direct_serial(token_count)),
            "direct_saturation_fit": 1000 / float(direct_saturation(token_count)),
        }
        assert_numeric(predictions, row["e_rate_rps"])
        assert_numeric(np.mean([window["observed_e_rps"] for window in row["windows"]]), row["observed_e_rps"])
        assert_numeric(np.mean([window["serial_wall_ms"] for window in row["windows"]]), row["observed_serial_ms"])

    rates = metrics(heldout, "observed_e_rps", "e_rate_rps")
    serial = metrics(heldout, "observed_serial_ms", "serial_wall_ms")
    assert_numeric(rates, validation["e_rate_errors"])
    assert_numeric(serial, validation["serial_wall_errors"])
    source_identity = verify_private_sources(source_root, provenance)
    negative = rates["direct_saturation_fit"]["baseline_minus_component_mae_bootstrap_95pct"]
    return {
        "schema_version": 1,
        "analysis_kind": "retrospective_historical_evidence_audit",
        "historical_campaign_verdict": "INCONCLUSIVE",
        "new_gpu_execution": False,
        "computational_replay_matches_stored_numbers": True,
        "frozen_model_sha256": sha256(frozen_bytes),
        "public_plan_links": plan_links,
        "archived_source_identity": source_identity,
        "runtime": {"python": platform.python_version(), "numpy": np.__version__},
        "anchor_protocol": {
            "training_visual_tokens": training_tokens, "heldout_visual_tokens": heldout_tokens,
            "training_windows_per_anchor": 1, "heldout_windows_per_anchor": [len(row["windows"]) for row in heldout],
            "saturation_wave_seconds": 14, "central_fraction": 0.6, "central_seconds": 8.4,
            "serial_requests_per_anchor_window": 24, "input_tokens": 64, "output_tokens": 8,
            "training_shape_shuffle_seed": 417, "heldout_second_load_multiplier": 1.25,
            "aggregation_unit": "held-out anchor after averaging two load-rung windows",
            "bootstrap": {"seed": 327, "replicates": 10000, "unit": "held-out token anchor", "quantiles": [0.025, 0.975]},
        },
        "baseline_definition": {
            "direct_saturation_fit": "Unweighted quadratic least squares of 1000/observed_E_rps on training token counts; invert predicted milliseconds.",
            "direct_serial_total": "Unweighted quadratic least squares of measured serial wall milliseconds on the same training token counts.",
            "components": "Archived mechanism-guided fitter: quadratic G plus affine CPU-exclusive X-G; X shares G curvature; per-lane mean demand with endpoint nonnegativity for affine fits.",
        },
        "e_rate_errors": rates, "serial_wall_errors": serial,
        "interpretation": {
            "direct_saturation_has_lower_point_estimate_mae_and_mape": rates["direct_saturation_fit"]["mae"] < rates["components"]["mae"],
            "direct_minus_components_mae_interval_contains_zero": negative[0] <= 0 <= negative[1],
            "component_superiority_over_direct_saturation_demonstrated": False,
            "limits": "Six held-out anchors with two short load windows each. This is computational replay of historical aggregates, not an independent GPU rerun, a model-quality evaluation, or a long-horizon SLO qualification.",
        },
        "retained_prior_failure": read(root / "public_plans/failed-cold-attempt.json"),
        "identity_limits": ["Model weight byte identity was not established by this retrospective audit.",
                            "Hardware/runtime are historical reported identities; no independent target qualification is implied.",
                            "The component study used two GPUs (1E+1PD), 4 GiB PD KV and 2048-token chunking; the frozen-plan serving study used four GPUs, 1 GiB PD KV and 512-token chunking.",
                            "Private raw worker captures are hashed, not republished or re-reduced by this pack."],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, help="Optional local archive root for checking original files and public tarball bytes")
    parser.add_argument("--output", type=Path, help="Write the compact audit result; default is this pack's audit.json")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    result = audit(root, args.source_root.resolve() if args.source_root else None)
    output = args.output or root / "audit.json"
    output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"computational_replay_matches_stored_numbers": True,
                      "historical_campaign_verdict": "INCONCLUSIVE",
                      "source_identity_status": result["archived_source_identity"]["status"]}))


if __name__ == "__main__":
    main()
