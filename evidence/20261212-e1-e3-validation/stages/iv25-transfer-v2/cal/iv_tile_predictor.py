"""Prospective IV25 equal-anchor tile-linear OLS; stdlib CPU only.

The primary estimator never changes after observing heldout data. A separately
named exact-support NNLS sensitivity uses the same qualified five anchors.
"""

import argparse
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import types


VERSION = "iv25-tile-linear-forecast-1.0.0"
ANCHORS = (1, 3, 5, 7, 10)
VALID_TILES = (1, *range(3, 14))
LANES = ("media_pool", "processor", "worker_X", "GPU", "serial_API")
SPLITS = ((1, 3), (2, 2), (3, 1))
MODEL = "OpenGVLab/InternVL2_5-8B"
REVISION = "e9e4c0dc1db56bfab10458671519b7fa3dd29463"
PRIMARY = "tile_linear_ols"
SENSITIVITY = "tile_linear_nnls_sensitivity"


class Invalid(ValueError):
    pass


def require(value, reason):
    if not value:
        raise Invalid(reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def finite(value, positive=False):
    require(
        type(value) in (int, float)
        and math.isfinite(value)
        and (value > 0 if positive else value >= 0),
        "finite_typed_demand_required",
    )
    return float(value)


def sha_value(value):
    require(
        type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None,
        "SHA256_required",
    )
    return value


def json_object(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate_JSON_key")
            result[key] = value
        return result

    result = json.loads(
        raw,
        object_pairs_hook=pairs,
        parse_constant=lambda _: (_ for _ in ()).throw(Invalid("nonfinite_JSON")),
    )
    require(isinstance(result, dict), "JSON_object_required")
    return result


def safe_label(label):
    require(
        type(label) is str and label and ":" not in label and "\\" not in label,
        "unsafe_source_label",
    )
    path = PurePosixPath(label)
    require(
        not path.is_absolute()
        and path.as_posix() == label
        and all(v not in ("", ".", "..") for v in label.split("/")),
        "unsafe_source_label",
    )
    return path


def static_code_label(label):
    path = safe_label(label)
    parts = [v.lower() for v in path.parts]
    for i, part in enumerate(parts):
        if part in ("heldout", "validation", "results") or part.startswith("results-"):
            require(
                "prepared" in parts[:i], "measurement_outcome_forbidden_in_static_code"
            )
    return path


def calibration_label(label):
    path = safe_label(label)
    if path.parts[0] == "code":
        return static_code_label(label)
    require(
        not any(
            v.lower() in ("heldout", "validation", "results")
            or v.lower().startswith("results-")
            for v in path.parts
        ),
        "heldout_measurement_forbidden_before_freeze",
    )
    require(
        not any(
            v.lower()
            in ("progress.json", "controller-final.json", "planned-execution.json")
            for v in path.parts
        ),
        "execution_state_forbidden",
    )
    return path


def regular(root, label):
    path = Path(root)
    for part in safe_label(label).parts:
        path /= part
        info = path.lstat()
        require(
            not stat.S_ISLNK(info.st_mode)
            and not (getattr(info, "st_file_attributes", 0) & 0x400),
            "aliased_source",
        )
    require(
        path.is_file() and path.resolve().is_relative_to(Path(root).resolve()),
        "nonregular_source",
    )
    return path


def directory(root, label):
    path = Path(root)
    for part in safe_label(label).parts:
        path /= part
        info = path.lstat()
        require(
            stat.S_ISDIR(info.st_mode)
            and not (getattr(info, "st_file_attributes", 0) & 0x400),
            "aliased_source_directory",
        )
    return path


class Sources:
    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)
        self.hashes = {}

    def read(self, path, expected=None, size=None):
        path = Path(path).absolute()
        require(path.is_relative_to(self.root), "source_outside_campaign")
        label = path.relative_to(self.root).as_posix()
        calibration_label(label)
        path = regular(self.root, label)
        before = path.stat()
        raw = path.read_bytes()
        after = path.stat()
        require(
            (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
            "source_changed_during_read",
        )
        value = digest(raw)
        require(expected is None or value == sha_value(expected), "source_SHA_mismatch")
        require(
            size is None or type(size) is int and size == len(raw),
            "source_size_mismatch",
        )
        require(
            label not in self.hashes or self.hashes[label] == value,
            "source_changed_between_reads",
        )
        self.hashes[label] = value
        return raw

    def document(self, path, expected=None):
        return json_object(self.read(path, expected))

    def final_recheck(self):
        for label, value in list(self.hashes.items()):
            self.read(self.root / label, value)


def fit_linear(tiles, values, nonnegative=False):
    require(
        list(tiles) == list(ANCHORS)
        and all(type(t) is int for t in tiles)
        and len(values) == 5,
        "exact_five_tile_anchors_required",
    )
    x = [Fraction(v) for v in tiles]
    y = [Fraction(finite(v, True)) for v in values]
    n = len(x)
    sx, sy, sxx, sxy = (
        sum(x),
        sum(y),
        sum(v * v for v in x),
        sum(a * b for a, b in zip(x, y)),
    )
    den = n * sxx - sx * sx
    require(den > 0, "unidentifiable_tile_line")
    b = (n * sxy - sx * sy) / den
    a = (sy - b * sx) / n

    def objective(pair):
        return sum((pair[0] + pair[1] * t - value) ** 2 for t, value in zip(x, y))

    candidates = [
        ((Fraction(0), Fraction(0)), 0),
        ((sy / n, Fraction(0)), 1),
        ((Fraction(0), sxy / sxx), 2),
    ]
    if a >= 0 and b >= 0:
        candidates.append(((a, b), 3))
    if nonnegative:
        pair, mask = min(
            candidates,
            key=lambda item: (objective(item[0]), item[1].bit_count(), item[1]),
        )
        a, b = pair
    else:
        mask = 3
    try:
        coefficients = [float(a), float(b), 0.0]
    except OverflowError:
        raise Invalid("nonfinite_fit") from None
    require(all(math.isfinite(v) for v in coefficients), "nonfinite_fit")
    sse = objective((a, b))
    mean = sy / n
    sst = sum((v - mean) ** 2 for v in y)
    return {
        "form": "affine_per_tile",
        "degree": 1,
        "scale": 1.0,
        "scaled_coefficients_abc": coefficients,
        "raw_coefficients_abc": coefficients,
        "equation": "a+b*T",
        "response_units": "milliseconds_per_original_encoded_image",
        "training_T": list(tiles),
        "training_V": [256 * t for t in tiles],
        "training_demand_ms": values,
        "anchor_weighting": "equal_per_anchor",
        "calibration_range_T": [1, 10],
        "authorized_support_T": list(VALID_TILES),
        "estimator": SENSITIVITY if nonnegative else PRIMARY,
        "support_mask": mask,
        "solver": "exact_Fraction_normal_equations_and_exact_two_column_supports"
        if nonnegative
        else "exact_Fraction_equal_anchor_normal_equations",
        "calibration_R2": float(1 - sse / sst) if sst else None,
        "R2_status": "defined" if sst else "undefined_constant_response",
    }


def expectation(fit, tiles):
    require(
        tiles and all(type(t) is int and t in VALID_TILES for t in tiles),
        "unsupported_expected_tile_count",
    )
    a, b, _ = fit["scaled_coefficients_abc"]
    values = [a + b * t for t in tiles]
    require(
        all(math.isfinite(v) and v > 0 for v in values),
        "nonpositive_prediction_no_clipping_or_refit",
    )
    return math.fsum(values) / len(values)


def hybrid(e, pd):
    if e is None or pd is None:
        return {
            "status": "ABSTAIN",
            "scores": [],
            "recommended_split": None,
            "reason": "unknown_E_or_PD_reference",
        }
    scores = [
        {
            "split": f"{ne}:{npd}",
            "encoders": ne,
            "PD": npd,
            "conditional_response_reference_rps": min(ne * e, npd * pd),
        }
        for ne, npd in SPLITS
    ]
    best = max(row["conditional_response_reference_rps"] for row in scores)
    return {
        "status": "conditional_hybrid_prediction" if best > 0 else "ABSTAIN",
        "scores": scores,
        "recommended_split": next(
            row["split"]
            for row in scores
            if row["conditional_response_reference_rps"] == best
        )
        if best > 0
        else None,
        "best_conditional_score_rps": best,
        "tie_tolerance": 0.0,
        "reason": None if best > 0 else "all_scores_zero",
        "semantic_kind": "finite_empirical_PD_hybrid_not_peak_Eq17_or_SLO_safe_rate",
    }


def forecast_row(fits, target, pd):
    predictions = {}
    missing = {}
    methods = {}
    for lane, fit in fits.items():
        try:
            predictions[lane] = expectation(fit, target["expected_T"])
        except Invalid as error:
            missing[lane] = str(error)
    for name, lanes in {
        "full_lane": ("media_pool", "processor", "worker_X"),
        "worker_only": ("worker_X",),
        "GPU_inverse": ("GPU",),
        "serial_inverse": ("serial_API",),
        "same_information_classic": ("media_pool", "processor", "worker_X"),
    }.items():
        valid = all(lane in predictions for lane in lanes)
        demand = max(predictions[lane] for lane in lanes) if valid else None
        rate = 1000 / demand if demand is not None else None
        methods[name] = {
            "encoder_reference_rps_per_E": rate,
            "expected_max_lane_ms": demand,
            "expected_lane_ms": {lane: predictions.get(lane) for lane in lanes},
            "conditional_hybrid": hybrid(rate, pd.get("rps")),
            "missing": {
                lane: missing.get(lane, "fit_unavailable")
                for lane in lanes
                if lane not in predictions
            },
        }
    direct = predictions.get("direct_response")
    methods["direct_calibration_response_polynomial"] = {
        "encoder_reference_rps_per_E": None,
        "same_layout": {
            "status": "same_layout_only" if direct is not None else "ABSTAIN",
            "response_prediction_rps": 1000 / direct if direct is not None else None,
            "expected_inverse_response_ms": direct,
            "layout": "1E3PD",
        },
        "conditional_hybrid": {
            "status": "ABSTAIN",
            "recommended_split": None,
            "scores": [],
            "reason": "same_layout_response_is_not_encoder_replica_demand",
        },
    }
    return {
        "B": "B1",
        "workload": target,
        "PD": pd,
        "methods": methods,
        "same_information_classic_exact_equal": methods["full_lane"]
        == methods["same_information_classic"],
    }


def rehash_profile_inventory(sources, inventory, roots):
    require(
        isinstance(inventory, dict) and inventory,
        "raw_profile_source_inventory_required",
    )
    for label, row in inventory.items():
        p = safe_label(label)
        require(
            len(p.parts) > 1 and p.parts[0] in roots,
            "unmapped_profile_source_namespace",
        )
        child = PurePosixPath(*p.parts[1:]).as_posix()
        if p.parts[0] == "code":
            static_code_label(child)
        elif p.parts[0] == "prepared" and p.parts[1] == "heldout":
            # The immutable source inventory binds these files before calibration.
            # Only the two static test input banks may use this path component.
            require(
                roots["prepared"] == sources.root / "code/inputs/prepared"
                and len(p.parts) == 5
                and p.parts[2] in ("T6", "T13")
                and p.parts[3] in ("warm", "serial", "backlog")
                and p.parts[4] in ("manifest.json", "schedule.jsonl")
                and (sources.root / "code/inputs/prepared" / child)
                .relative_to(sources.root).as_posix() in sources.hashes,
                "unfrozen_heldout_input",
            )
        else:
            calibration_label(child)
        sources.read(
            roots[p.parts[0]] / child,
            row["sha256"] if isinstance(row, dict) else row,
            row.get("bytes") if isinstance(row, dict) else None,
        )


def read_profile(sources, index, entry, phase, prepared, token_log, runtime_sha):
    T = entry["anchor_T"]
    V = 256 * T
    report = sources.document(
        sources.root / calibration_label(entry[phase + "_file"]),
        entry[phase + "_sha256"],
    )
    require(
        report.get("contract") == "iv25"
        and report.get("phase") == phase
        and report.get("B") == "B1"
        and report.get("actual_anchor_V") == report.get("anchor_expected_V") == V,
        "IV_profile_phase_or_native_anchor_mismatch",
    )
    q = report.get("qualification", {})
    N = report.get("counts", {}).get("encoded_images")
    require(
        q.get("source_capture_protocol") == "PASS"
        and q.get("capture_complete") is True
        and q.get("calibration_fit_eligible") is True
        and type(N) is int
        and N > 0,
        "fully_qualified_calibration_profile_required",
    )
    native = report.get("iv25_native_proof", {})
    require(
        report.get("actual_native_V_histogram") == {str(V): N}
        and native.get("qualified") is True
        and native.get("logical_image_count") == N
        and native.get("actual_tile_count_histogram") == {str(T): N}
        and native.get("actual_embedding_shape_histogram") == {str(V) + "x4096": N}
        and native.get("pixel_values_flat_rows_sum") == T * N,
        "independent_native_T_V_embedding_proof_required",
    )
    require(
        report.get("physical_forward_histograms", {}).get("full_prefix_call_size")
        == {"1": N}
        and report.get("counts", {}).get("failed_physical_calls") == 0,
        "actual_B1_physical_forward_proof_required",
    )
    require(
        report.get("runtime_identity", {}).get("runtime_qualification_sha256")
        == runtime_sha
        and report.get("static_inputs_sha256")
        == sources.hashes[
            (prepared / "prepared-manifest.json").relative_to(sources.root).as_posix()
        ]
        and report.get("token_log_sha256")
        == sources.hashes[token_log.relative_to(sources.root).as_posix()],
        "profile_runtime_or_static_binding",
    )
    dep = directory(sources.root, calibration_label(entry["deployment_dir"]).as_posix())
    mappings = {
        "code": "code/runtime",
        "runtime_identity": "qualification",
        **index.get("source_roots", {}),
    }
    roots = {
        "deployment": dep,
        "prepared": prepared,
        "token_identity": token_log.parent,
        "code": directory(sources.root, calibration_label(mappings["code"]).as_posix()),
        "runtime_identity": directory(
            sources.root, calibration_label(mappings["runtime_identity"]).as_posix()
        ),
    }
    rehash_profile_inventory(sources, report.get("source_sha256"), roots)
    require(
        {
            "deployment/status.json",
            "deployment/deployment-config.json",
            "deployment/source-qualification.json",
        }
        <= set(report["source_sha256"]),
        "profile_original_raw_source_graph_required",
    )
    run_dir = entry.get(phase + "_run_dir", "V" + str(V) + "/" + phase)
    run_label = "deployment/" + run_dir + "/run.json"
    event_label = "deployment/" + run_dir + "/events.jsonl"
    require(
        run_label in report["source_sha256"]
        and event_label in report["source_sha256"]
        and any(
            label.startswith("deployment/traces/") for label in report["source_sha256"]
        ),
        "raw_phase_journal_and_native_trace_sources_required",
    )
    raw_run = sources.document(dep / safe_label(run_dir) / "run.json")
    require(
        raw_run.get("status") == "completed"
        and not raw_run.get("worker_exception_types")
        and raw_run.get("events_sha256")
        == digest(sources.read(dep / safe_label(run_dir) / "events.jsonl")),
        "raw_phase_status_or_journal_binding_invalid",
    )
    config = sources.document(dep / "deployment-config.json")
    qualification = sources.document(dep / "source-qualification.json")
    require(
        config.get("calibration_only") is True
        and config.get("encoder_max_seqs") == 1
        and config.get("pd_max_num_seqs") == 128
        and qualification.get("audit_verdict") == "PASS"
        and qualification.get("runtime_qualification_sha256") == runtime_sha
        and qualification.get("config_sha256")
        == digest(sources.read(dep / "deployment-config.json")),
        "profile_raw_config_qualification",
    )
    settings = config.get("settings", {})
    require(
        settings.get("model") == MODEL
        and settings.get("revision") == REVISION
        and settings.get("max_model_len") == 8192
        and settings.get("mm_processor_kwargs") == {}
        and settings.get("kv_bytes") is None
        and settings.get("pd_gpu_memory_utilization") == 0.85,
        "exact_IV25_runtime_settings_required",
    )
    reducer = index["reducer_source"]
    require(
        report.get("analysis_source_sha256") == reducer["sha256"],
        "actual_reducer_source_identity_mismatch",
    )
    sources.read(sources.root / calibration_label(reducer["file"]), reducer["sha256"])
    counts = report["counts"]
    if phase == "serial":
        require(
            N == 24
            and counts.get("actual_offered") == 24
            and counts.get("strict_fixed_output_success") == 24
            and report.get("strict_serial_API_nonoverlap") is True,
            "all24_strict_serial_requests_required",
        )
    else:
        primary = report.get("completion_windows", {}).get("primary", {})
        require(
            primary.get("seconds") == 30 and primary.get("interval_s") == [15, 45],
            "full45s_backlog_primary_required",
        )
        window = report.get("window", {})
        require(
            all(
                type(window.get(key)) is int
                for key in ("start_mono_ns", "admission_cutoff_mono_ns", "end_mono_ns")
            )
            and window["admission_cutoff_mono_ns"] - window["start_mono_ns"]
            == 45_000_000_000
            and window["end_mono_ns"] >= window["admission_cutoff_mono_ns"],
            "full45s_backlog_raw_clock_required",
        )
    return report


def external_code_paths(index):
    result = {
        "helper": "code/cal/iv_pd_profile.py",
        "client": "code/runtime/harness/client_v2.py",
        "wire": "code/runtime/harness/wire_v2.py",
        "runtime_hook": "code/runtime/harness/runtime_hook.py",
        "iv_contract": "code/runtime/harness/internvl_epd_contract.py",
        "proxy": "code/runtime/source/proxy/disagg_epd_proxy.py",
    }
    result.update(index.get("external_source_paths", {}))
    return result


def bind_PD_seed_plan(sources, prepared, input_plan, pd_ids, features):
    """Adapt immutable singular metadata using only its source-bound path/SHA."""
    bank = input_plan["PD_seed_manifest"]
    bank_doc = sources.document(prepared / safe_label(bank))
    schedule = [
        json_object(line)
        for line in sources.read(
            prepared / safe_label(bank_doc["schedule_file"]),
            bank_doc["schedule_sha256"],
        ).splitlines()
    ]
    require(
        len(schedule) == 16
        and {row.get("entity_id") for row in schedule} == set(pd_ids),
        "PD_seed_schedule_must_be_exact_disjoint16_source_bank",
    )
    require(
        bank_doc.get("workload_id") == "ColdMMMU_o64",
        "PD_calibration_manifest_workload",
    )
    return {
        **input_plan,
        "PD_seed_manifests": [
            {
                "workload_id": "ColdMMMU_o64",
                "path": bank,
                "sha256": digest(sources.read(prepared / safe_label(bank))),
            }
        ],
        "PD_expected_tiles_by_entity": {
            key: features["entities"][key]["expected_tile_count"] for key in pd_ids
        },
    }


def freeze(args):
    sources = Sources(args.campaign_root)
    result = {
        "schema_version": 1,
        "version": VERSION,
        "kind": "e3_frozen_joint_rates",
        "contract": "iv25",
        "stage": "e3",
        "scientific_verdict": "INCONCLUSIVE",
        "primary_estimator": PRIMARY,
        "fit_method": "equal_anchor_tile_linear_OLS",
        "generated_UTC": datetime.now(timezone.utc).isoformat(),
        "status": "ABSTAIN",
        "fit_models": {},
        "fit_inputs": [],
        "forecasts": [],
        "outputs": [],
        "named_estimators": {},
        "abstentions": [],
        "source_sha256": {},
        "numerical_library": {
            "solver": "Python_stdlib_Fraction_exact_serialized_float64_normal_equations",
            "float_output": "binary64",
        },
        "predictor_source_sha256": digest(Path(__file__).read_bytes()),
        "supplied_resource_graph": {
            "capacity_normalized_lanes": ["media_pool", "processor", "worker_X"],
            "unknown_H_C_R_not_zero": True,
            "GPU_is_nested_diagnostic": True,
        },
        "tie_order": ["1:3", "2:2", "3:1"],
        "tie_tolerance": 0.0,
        "assumptions": [
            "Tile-linear is a new prospective model family, not original Algorithm2 validation.",
            "Expected tiles for704 catalogue occurrences are CPU metadata, not heldout native observations.",
            "T13 is authorized support extrapolation beyond calibration Tmax10; no heldout refit or model swap.",
            "Finite isolated PD sweep and replica scaling are conditional references, not peak capacity or SLO safety.",
        ],
    }
    try:
        code = sources.root / "code"
        freeze_raw = sources.read(code / "freeze.json")
        frozen = json_object(freeze_raw)
        require(
            Path(__file__).absolute() == code / "cal/iv_tile_predictor.py",
            "actual_predictor_not_frozen_entry_path",
        )
        inventory = frozen["files"]
        require(
            isinstance(inventory, list) and inventory, "frozen_code_inventory_required"
        )
        entries = {row["path"]: row for row in inventory}
        require(len(entries) == len(inventory), "duplicate_code_inventory")
        for label, row in entries.items():
            sources.read(code / static_code_label(label), row["sha256"], row["bytes"])
        require(
            "plan/probe-audit.json" in entries, "probe_audit_must_be_in_frozen_code"
        )
        probe = sources.document(
            code / "plan/probe-audit.json", entries["plan/probe-audit.json"]["sha256"]
        )
        require(probe.get("probe_verdict") == "PASS", "post_probe_PASS_required")
        result["probe_audit_sha256"] = sources.hashes["code/plan/probe-audit.json"]
        result["source_freeze_sha256"] = digest(freeze_raw)
        for module in (
            "iv_tile_predictor.py",
            "iv_pd_reader.py",
            "iv_pd_profile.py",
            "iv_pd_sweep_runner.py",
        ):
            label = "cal/" + module
            require(label in entries, "all_actual_cal_module_bytes_must_be_frozen")
        require(
            digest(Path(__file__).read_bytes())
            == entries["cal/iv_tile_predictor.py"]["sha256"],
            "actual_predictor_source_not_frozen",
        )
        index_file = Path(args.calibration_index).absolute()
        index = sources.document(index_file)
        descriptor = index["runtime_descriptor"]
        runtime = sources.document(
            sources.root / calibration_label(descriptor["file"]), descriptor["sha256"]
        )
        require(
            runtime.get("audit_verdict", runtime.get("verdict")) == "PASS",
            "runtime_descriptor_not_qualified",
        )
        prepared = Path(args.prepared).absolute()
        token_log = Path(args.token_log).absolute()
        manifest = sources.document(prepared / "prepared-manifest.json")
        for row in manifest["files"]:
            sources.read(
                prepared / safe_label(row["path"]), row["sha256"], row["bytes"]
            )
        entities = {}
        for line in sources.read(prepared / "entities.jsonl").splitlines():
            row = json_object(line)
            require(row["entity_id"] not in entities, "duplicate_entity_ID")
            entities[row["entity_id"]] = row
        features = sources.document(token_log)
        require(
            features.get("kind") == "CPU_processor_traffic_feature_log"
            and features.get("actual_native_V_populated") is False
            and type(features.get("GPU_calls")) is int
            and features["GPU_calls"] == 0
            and features.get("prepared_manifest_sha256")
            == digest(sources.read(prepared / "prepared-manifest.json"))
            and features.get("entities_sha256")
            == digest(sources.read(prepared / "entities.jsonl")),
            "CPU_feature_log_source_binding",
        )
        require(
            set(features["entities"]) == set(entities), "CPU_feature_entity_coverage"
        )
        for key, row in entities.items():
            feature = features["entities"][key]
            T = feature.get("expected_tile_count")
            require(
                type(T) is int
                and T in VALID_TILES
                and feature.get("visual_tokens") == 256 * T
                and feature.get("error") is None
                and row.get("expected_tile_count") == T
                and row.get("original_image_count") == 1
                and row.get("generation", {}).get("model") == MODEL
                and feature.get("image_sha256") == row["image_sha256"]
                and feature.get("payload_sha256") == row["payload_sha256"],
                "strict_static_tile_feature_binding",
            )
        ids = [
            key
            for key, row in entities.items()
            if row.get("source_split") == "heldout"
            and row.get("workload_id") == "ColdMMMU_o64"
            and row.get("generation", {}).get("max_tokens") == 64
        ]
        pd_ids = [
            key
            for key, row in entities.items()
            if row.get("source_split") == "PD_calibration"
        ]
        require(
            len(ids) == 704 and len(pd_ids) == 16 and not (set(ids) & set(pd_ids)),
            "exact16_PD_704_held_partition_required",
        )
        tiles = [features["entities"][key]["expected_tile_count"] for key in ids]
        target = {
            "workload_id": "ColdMMMU_o64",
            "output_tokens": 64,
            "entity_ids": ids,
            "entity_count": 704,
            "expected_T": tiles,
            "expected_V": [256 * t for t in tiles],
            "E_T": math.fsum(tiles) / 704,
            "E_T2": math.fsum(t * t for t in tiles) / 704,
            "E_V": math.fsum(256 * t for t in tiles) / 704,
            "E_V2": math.fsum((256 * t) ** 2 for t in tiles) / 704,
            "weighting": "uniform_per_catalogue_occurrence_not_SHA_deduplicated",
            "expected_V_is_actual_native_evidence": False,
            "support_extrapolation_occurrences": sum(t > 10 for t in tiles),
        }
        profiles = index["profiles"]
        require(
            len(profiles) == 5
            and {row.get("B") for row in profiles} == {"B1"}
            and all(
                type(row.get("anchor_T")) is int and type(row.get("anchor_V")) is int
                for row in profiles
            )
            and sorted(row["anchor_T"] for row in profiles) == list(ANCHORS)
            and all(row.get("anchor_V") == 256 * row["anchor_T"] for row in profiles),
            "complete_exact_five_tile_anchor_matrix_required",
        )
        values = {name: [] for name in (*LANES, "direct_response")}
        for entry in sorted(profiles, key=lambda row: row["anchor_T"]):
            serial = read_profile(
                sources,
                index,
                entry,
                "serial",
                prepared,
                token_log,
                descriptor["sha256"],
            )
            backlog = read_profile(
                sources,
                index,
                entry,
                "backlog",
                prepared,
                token_log,
                descriptor["sha256"],
            )
            demand = {
                name: finite(backlog["normalized_lane_ms"][name], True)
                for name in LANES[:3]
            }
            demand.update(
                GPU=finite(backlog["CUDA_elapsed_ms_per_image"], True),
                serial_API=finite(serial["serial_api_mean_ms"], True),
            )
            primary = backlog["completion_windows"]["primary"]
            count = primary["SSE_success_DONE_count"]
            require(
                type(count) is int
                and count > 0
                and primary["SSE_success_DONE_rps"] == count / 30,
                "direct_reference_full_primary_count_required",
            )
            demand["direct_response"] = 1000 / (count / 30)
            for name, value in demand.items():
                values[name].append(value)
            result["fit_inputs"].append(
                {
                    "B": "B1",
                    "anchor_T": entry["anchor_T"],
                    "anchor_V": entry["anchor_V"],
                    "demand_ms": demand,
                    "serial_file": entry["serial_file"],
                    "backlog_file": entry["backlog_file"],
                    "native_proof_required": True,
                }
            )
        input_plan = bind_PD_seed_plan(
            sources,
            prepared,
            sources.document(prepared / "input-plan.json"),
            pd_ids,
            features,
        )
        reader_file = code / "cal/iv_pd_reader.py"
        reader = types.ModuleType("_source_bound_iv_PD_reader")
        reader.__file__ = str(reader_file)
        exec(
            compile(
                sources.read(reader_file, entries["cal/iv_pd_reader.py"]["sha256"]),
                str(reader_file),
                "exec",
            ),
            reader.__dict__,
        )
        pd_entries = index.get("PD_profiles", [])
        require(
            len(pd_entries) == 1 and pd_entries[0].get("output_tokens") == 64,
            "exact_single_PD64_reference_required",
        )
        pd = reader.read_PD(
            sources,
            index,
            pd_entries[0],
            descriptor["sha256"],
            prepared,
            input_plan,
            api=sys.modules[__name__],
        )
        for name, nonnegative in ((PRIMARY, False), (SENSITIVITY, True)):
            fits = {
                lane: fit_linear(
                    ANCHORS, observed, nonnegative and lane != "direct_response"
                )
                for lane, observed in values.items()
            }
            row = forecast_row(fits, target, pd)
            synthetic = []
            for T in (6, 13):
                predictions = {}
                for lane, fit in fits.items():
                    try:
                        predictions[lane] = expectation(fit, [T])
                    except Invalid:
                        predictions[lane] = None
                synthetic.append(
                    {
                        "T": T,
                        "V": 256 * T,
                        "classification": "support_extrapolation"
                        if T == 13
                        else "interpolation",
                        "predicted_demand_ms": predictions,
                    }
                )
            result["named_estimators"][name] = {
                "estimator_id": name,
                "fit_models": {"B1": fits},
                "forecasts": [row],
                "synthetic_anchor_forecasts": synthetic,
                "status": "frozen_conditional_forecasts"
                if row["methods"]["full_lane"]["conditional_hybrid"]["status"]
                == "conditional_hybrid_prediction"
                else "ABSTAIN",
                "scientific_verdict": "INCONCLUSIVE",
                "outputs": [],
                "abstentions": [],
            }
        primary = result["named_estimators"][PRIMARY]
        result.update(
            fit_models=primary["fit_models"],
            forecasts=primary["forecasts"],
            synthetic_anchor_forecasts=primary["synthetic_anchor_forecasts"],
            status=primary["status"],
        )
        if result["status"] == "frozen_conditional_forecasts":
            result["outputs"] = [
                {
                    "output_tokens": 64,
                    "base_rate": result["forecasts"][0]["methods"]["full_lane"][
                        "conditional_hybrid"
                    ]["best_conditional_score_rps"],
                }
            ]
        result.update(
            runtime_descriptor=descriptor,
            calibration_index_sha256=digest(sources.read(index_file)),
            static_prepared_manifest_sha256=digest(
                sources.read(prepared / "prepared-manifest.json")
            ),
            token_log_sha256=digest(sources.read(token_log)),
        )
        sources.final_recheck()
    except (Invalid, KeyError, TypeError, ValueError, OSError) as error:
        result.update(
            status="ABSTAIN",
            outputs=[],
            forecasts=[],
            fit_models={},
            named_estimators={},
        )
        result["abstentions"].append(
            {
                "scope": "qualified_calibration_source_graph",
                "reason": str(error)
                if isinstance(error, Invalid)
                else type(error).__name__,
            }
        )
    result["source_sha256"] = sources.hashes
    return result


def synthetic_holdout_diagnostics(forecast, measurements):
    """Pure comparison to frozen fits. Never calls fit_linear or changes forecast."""
    result = {
        "scientific_verdict": "INCONCLUSIVE",
        "status": "INCONCLUSIVE",
        "no_refit": True,
        "estimators": {},
    }
    require(
        forecast.get("status") == "frozen_conditional_forecasts"
        and forecast.get("primary_estimator") == PRIMARY,
        "qualified_frozen_primary_forecast_required",
    )
    require(
        isinstance(measurements, list)
        and all(
            isinstance(row, dict) and type(row.get("T")) is int for row in measurements
        )
        and sorted(row["T"] for row in measurements) == [6, 13],
        "both_predeclared_synthetic_holdouts_required",
    )
    for name, estimate in forecast["named_estimators"].items():
        rows = []
        all_apes = {lane: [] for lane in LANES}
        for measurement in sorted(measurements, key=lambda row: row["T"]):
            require(
                measurement.get("source_qualified") is True
                and type(measurement.get("actual_native_V")) is int
                and measurement.get("actual_native_V") == 256 * measurement["T"],
                "qualified_observed_holdout_demand_required",
            )
            errors = {}
            for lane in LANES:
                actual = finite(measurement["demand_ms"][lane], True)
                try:
                    pred = expectation(
                        estimate["fit_models"]["B1"][lane], [measurement["T"]]
                    )
                    ape = 100 * abs(pred - actual) / actual
                    all_apes[lane].append(ape)
                except Invalid:
                    pred = None
                    ape = None
                errors[lane] = {
                    "predicted_ms": pred,
                    "observed_ms": actual,
                    "absolute_percentage_error": ape,
                }
            rows.append(
                {
                    "T": measurement["T"],
                    "classification": "support_extrapolation"
                    if measurement["T"] == 13
                    else "interpolation",
                    "lanes": errors,
                }
            )
        result["estimators"][name] = {
            "anchors": rows,
            "MAPE_percent": {
                lane: math.fsum(values) / 2 if len(values) == 2 else None
                for lane, values in all_apes.items()
            },
        }
    result["status"] = "descriptive_frozen_fit_comparison"
    return result


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument(
        "--stage",
        choices=("iv25", "e3"),
        default="iv25",
        help="Compatibility alias; contract remains iv25.",
    )
    for name in (
        "campaign-root",
        "calibration-index",
        "prepared",
        "token-log",
        "output",
    ):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    output = Path(args.output).absolute()
    root = Path(args.campaign_root).resolve(strict=True)
    require(
        output.is_relative_to(root)
        and not output.is_relative_to(root / "code")
        and not output.exists(),
        "fresh_owned_output_required",
    )
    require(
        output.parent.is_dir() and output.parent.resolve() == output.parent,
        "regular_existing_output_parent_required",
    )
    result = freeze(args)
    with output.open("xb") as stream:
        stream.write(encoded(result) + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(
        json.dumps(
            {
                "status": result["status"],
                "contract": "iv25",
                "forecasts": len(result["forecasts"]),
                "output_sha256": digest(output.read_bytes()),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
