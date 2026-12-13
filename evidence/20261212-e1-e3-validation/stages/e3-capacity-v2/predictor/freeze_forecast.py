"""Source-bound, CPU-only prospective E2/E3 forecast freeze.

Requires NumPy. Never imports serving code, loads a model, globs result trees,
or reads validation outcomes. Source integrity is not scientific PASS.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat

import numpy as np


VERSION = "prospective-forecast-freeze-1.0.0"
SCALE = 4096.0
SPLITS = ((1, 3), (2, 2), (3, 1))
TIE_TOLERANCE = 1e-12
ANCHORS = {"e2": (1, 100, 1600, 4096, 7744), "e3": (64, 256, 1024, 4096, 16384)}
LANE_DEGREES = {"media_pool": 1, "processor": 1, "worker_X": 2, "GPU": 2, "serial_API": 2}


class Invalid(ValueError):
    """Constant, non-private reason suitable for an abstention artifact."""


def require(value, reason):
    if not value:
        raise Invalid(reason)


def finite(value, positive=False):
    require(type(value) in (int, float) and math.isfinite(value), "nonfinite_or_untyped_number")
    require(value > 0 if positive else value >= 0, "nonpositive_or_negative_number")
    return float(value)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def sha_value(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None, "invalid_SHA256")
    return value


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def json_object(raw):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            require(key not in out, "duplicate_JSON_key")
            out[key] = value
        return out
    def real(text):
        value = float(text)
        require(math.isfinite(value), "nonfinite_JSON")
        return value
    value = json.loads(raw, object_pairs_hook=unique, parse_float=real,
                       parse_constant=lambda _: (_ for _ in ()).throw(Invalid("nonfinite_JSON")))
    require(isinstance(value, dict), "JSON_object_required")
    return value


def safe_label(label):
    require(isinstance(label, str) and label and "\\" not in label and ":" not in label, "unsafe_relative_path")
    path = PurePosixPath(label)
    require(not path.is_absolute() and path.as_posix() == label and all(x not in ("", ".", "..") for x in path.parts), "unsafe_relative_path")
    return path


def regular(root, label):
    parts = safe_label(label).parts
    current = root
    for part in parts:
        current = current / part
        info = current.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 0x400), "source_symlink_or_reparse")
    require(current.resolve().is_relative_to(root.resolve()) and current.is_file(), "source_not_owned_regular")
    return current


def directory(root, label):
    path = root
    for part in safe_label(label).parts:
        path = path / part
        info = path.lstat()
        require(stat.S_ISDIR(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 0x400), "unsafe_source_directory")
    require(path.resolve().is_relative_to(root.resolve()), "source_directory_escape")
    return path


class Sources:
    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)
        self.hashes = {}
        self.identities = {}

    def read(self, file, expected=None, size=None):
        file = Path(file)
        require(file.absolute().is_relative_to(self.root), "source_outside_campaign_root")
        label = file.absolute().relative_to(self.root).as_posix()
        path = regular(self.root, label)
        before = path.stat()
        raw = path.read_bytes()
        after = path.stat()
        identity = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
        require(identity == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns), "source_changed_during_read")
        observed = digest(raw)
        if expected is not None:
            require(observed == sha_value(expected), "source_SHA_mismatch")
        if size is not None:
            require(type(size) is int and size == len(raw), "source_size_mismatch")
        require(label not in self.hashes or self.hashes[label] == observed, "source_changed_between_reads")
        self.hashes[label] = observed
        self.identities[label] = identity
        return raw

    def document(self, file, expected=None):
        return json_object(self.read(file, expected))

    def final_recheck(self):
        for label, expected in list(self.hashes.items()):
            self.read(self.root / label, expected)


def fit_polynomial(tokens, values, degree):
    require(len(tokens) == len(values) and len(set(tokens)) >= degree + 1, "unidentifiable_polynomial")
    x = np.asarray([finite(v, True) / SCALE for v in tokens])
    y = np.asarray([finite(v, True) for v in values])
    matrix = np.column_stack([x**i for i in range(degree + 1)])
    coefficients, _, rank, _ = np.linalg.lstsq(matrix, y, rcond=None)
    require(rank == degree + 1 and np.isfinite(coefficients).all(), "unidentifiable_polynomial")
    scaled = list(map(float, coefficients)) + [0.0] * (2 - degree)
    raw = [scaled[i] / SCALE**i for i in range(3)]
    return {"form": "affine" if degree == 1 else "quadratic", "degree": degree, "scale": SCALE,
            "response_units": "milliseconds_per_encoded_image", "V_units": "visual_tokens",
            "scaled_coefficients_abc": scaled, "raw_coefficients_abc": raw,
            "raw_equation": "a+b*V+c*V^2", "scaled_equation": "a+b*(V/scale)+c*(V/scale)^2",
            "anchor_weighting": "equal_per_anchor", "calibration_range": [min(tokens), max(tokens)],
            "training_V": tokens, "training_demand_ms": values}


def expectation(fit, tokens):
    lo, hi = fit["calibration_range"]
    require(tokens and all(lo <= finite(v, True) <= hi for v in tokens), "target_outside_calibration_support")
    a, b, c = fit["scaled_coefficients_abc"]
    values = [a + b * (v / SCALE) + c * (v / SCALE)**2 for v in tokens]
    require(all(math.isfinite(v) and v > 0 for v in values), "nonpositive_lane_prediction_no_clip_or_refit")
    return math.fsum(values) / len(values)


def hybrid(e_reference, pd_reference):
    if e_reference is None or pd_reference is None:
        return {"status": "ABSTAIN", "reason": "unknown_E_or_PD_reference", "scores": [], "recommended_split": None}
    e, pd = finite(e_reference, True), finite(pd_reference)
    scores = [{"split": f"{ne}:{npd}", "encoders": ne, "PD": npd,
               "conditional_response_reference_rps": min(ne * e, npd * pd)} for ne, npd in SPLITS]
    best = max(row["conditional_response_reference_rps"] for row in scores)
    recommendation = next(row["split"] for row in scores if best - row["conditional_response_reference_rps"] <= TIE_TOLERANCE)
    return {"status": "conditional_hybrid_prediction" if best > 0 else "ABSTAIN", "scores": scores,
            "recommended_split": recommendation if best > 0 else None, "best_conditional_score_rps": best,
            "reason": None if best > 0 else "all_scores_zero_no_action", "tie_tolerance": TIE_TOLERANCE,
            "semantic_kind": "finite_empirical_PD_hybrid_heuristic_not_Eq17_joint_bound_or_SLO_forecast"}


def prepared_inputs(sources, prepared, token_log):
    manifest = sources.document(prepared / "prepared-manifest.json")
    files = manifest.get("files")
    require(isinstance(files, list) and files, "empty_prepared_inventory")
    seen = set()
    for row in files:
        require(isinstance(row, dict) and row.get("path") not in seen, "duplicate_prepared_inventory_path")
        seen.add(row["path"])
        sources.read(prepared / safe_label(row["path"]), row["sha256"], row["bytes"])
    require({"input-plan.json", "entities.jsonl"}.issubset(seen), "missing_prepared_metadata")
    entities = {}
    for line in sources.read(prepared / "entities.jsonl").splitlines():
        entity = json_object(line)
        entity_id = entity["entity_id"]
        require(entity_id not in entities, "duplicate_entity_ID")
        require(entity.get("image_relative_path") in seen, "entity_image_not_in_inventory")
        sources.read(prepared / safe_label(entity["image_relative_path"]), entity["image_sha256"])
        entities[entity_id] = entity
    log = sources.document(token_log)
    require(log.get("kind") == "CPU_processor_traffic_feature_log" and log.get("actual_native_V_populated") is False
            and type(log.get("GPU_calls")) is int and log["GPU_calls"] == 0, "invalid_CPU_token_log_kind")
    require(log.get("prepared_manifest_sha256") == sources.hashes[(prepared / "prepared-manifest.json").relative_to(sources.root).as_posix()]
            and log.get("entities_sha256") == sources.hashes[(prepared / "entities.jsonl").relative_to(sources.root).as_posix()], "CPU_token_log_static_input_mismatch")
    features = log.get("entities", {})
    require(set(features) == set(entities), "CPU_token_log_entity_coverage")
    for key, entity in entities.items():
        feature = features[key]
        require(feature.get("image_sha256") == entity["image_sha256"] and feature.get("payload_sha256") == entity["payload_sha256"], "CPU_token_log_payload_binding")
        require(type(feature.get("visual_tokens")) is int and feature["visual_tokens"] > 0 and feature.get("error") is None, "unknown_CPU_expected_V")
    return sources.document(prepared / "input-plan.json"), entities, features


def workload_rows(stage, plan, entities, features):
    if stage == "e2":
        targets = plan.get("heldout")
        require(isinstance(targets, list) and len(targets) == 2, "unexpected_E2_workload_matrix")
        selected = [(row["workload_id"], row["entity_ids"]) for row in targets]
    else:
        require(plan.get("heldout", {}).get("outputs") == [64, 192], "unexpected_E3_output_matrix")
        selected = []
        for output in (64, 192):
            candidates = [(key, value) for key, value in entities.items()
                          if value.get("source_split") == "heldout" and value.get("generation", {}).get("max_tokens") == output]
            names = {value["workload_id"] for _, value in candidates}
            require(len(names) == 1, "ambiguous_E3_heldout_workload")
            require(len(candidates) == plan["heldout"]["source_entities_per_output"], "E3_heldout_catalogue_count")
            selected.append((names.pop(), [key for key, _ in candidates]))
    rows = []
    for workload, ids in selected:
        require(isinstance(ids, list) and ids, "empty_target_workload")
        selected_entities = [entities[key] for key in ids]
        require(all(row.get("source_split") == "heldout" and row.get("workload_id") == workload for row in selected_entities), "target_not_frozen_heldout_entity")
        outputs = {row["generation"]["max_tokens"] for row in selected_entities}
        require(len(outputs) == 1, "mixed_output_policy")
        tokens = [features[key]["visual_tokens"] for key in ids]
        rows.append({"workload_id": workload, "output_tokens": outputs.pop(), "entity_ids": ids,
                     "expected_V": tokens, "entity_count": len(ids),
                     "unique_wire_image_SHA_count": len({row["image_sha256"] for row in selected_entities}),
                     "weighting": "uniform_per_entity_occurrence_not_SHA_deduplicated",
                     "E_V": math.fsum(tokens) / len(tokens), "E_V2": math.fsum(v*v for v in tokens) / len(tokens),
                     "expected_V_is_actual_native_evidence": False})
    require(len({row["workload_id"] for row in rows}) == len(rows), "duplicate_target_workload")
    if stage == "e3":
        reference = [(entities[key]["image_sha256"], entities[key].get("prompt_sha256"), features[key]["visual_tokens"])
                     for key in rows[0]["entity_ids"]]
        other = [(entities[key]["image_sha256"], entities[key].get("prompt_sha256"), features[key]["visual_tokens"])
                 for key in rows[1]["entity_ids"]]
        require(reference == other, "E3_outputs_do_not_share_ordered_input_catalogue")
    return rows


def source_roots(sources, index, prepared, token_log, deployment):
    mappings = index.get("source_roots", {})
    return {"deployment": deployment, "prepared": prepared,
            "code": directory(sources.root, calibration_label(mappings.get("code", "code")).as_posix()),
            "runtime_identity": directory(sources.root, calibration_label(mappings.get("runtime_identity", "qualification")).as_posix()),
            "token_identity": token_log.parent}


def rehash_inventory(sources, inventory, roots):
    require(isinstance(inventory, dict) and inventory, "empty_source_inventory")
    for label, identity in inventory.items():
        path = safe_label(label)
        require(len(path.parts) >= 2 and path.parts[0] in roots, "unmapped_source_inventory_scope")
        child = PurePosixPath(*path.parts[1:]).as_posix()
        if path.parts[0] in ("deployment", "runtime_identity"):
            calibration_label(child)
        elif path.parts[0] == "code":
            static_code_label(child)
        expected = identity["sha256"] if isinstance(identity, dict) else identity
        size = identity.get("bytes") if isinstance(identity, dict) else None
        sources.read(roots[path.parts[0]] / PurePosixPath(*path.parts[1:]), expected, size)


def profile_path(entry, phase):
    value = entry.get(f"{phase}_file")
    if isinstance(value, dict):
        return value["file"], value["sha256"]
    identity = entry.get(f"{phase}_sha256", entry.get("sha256", {}).get(phase) if isinstance(entry.get("sha256"), dict) else None)
    return value, identity


def calibration_label(label):
    path = safe_label(label)
    require(not any(part.lower() in ("heldout", "validation", "results") or part.lower().startswith("results-") for part in path.parts), "heldout_result_path_forbidden_in_calibration_index")
    return path


def static_code_label(label):
    """Frozen code may contain prepared heldout inputs, never live outcomes."""
    path = safe_label(label)
    parts = [part.lower() for part in path.parts]
    for index, part in enumerate(parts):
        if part in ("heldout", "validation", "results") or part.startswith("results-"):
            require(any(parent in ("prepared", "prepared-v1", "prepared-v2") for parent in parts[:index]),
                    "heldout_result_path_forbidden_in_code_source")
    return path


def read_profile(sources, index, entry, phase, stage, prepared, token_log, runtime_sha):
    label, expected = profile_path(entry, phase)
    require(expected is not None, "profile_outer_SHA_required")
    # Files are explicit campaign-root relative names, not deployment relative.
    report = sources.document(sources.root / calibration_label(label), expected)
    require(report.get("contract") == stage and report.get("phase") == phase and report.get("B") == entry["B"], "profile_phase_stage_or_B_mismatch")
    require(report.get("actual_anchor_V") == entry["anchor_V"] and report.get("anchor_expected_V") == entry["anchor_V"], "profile_actual_anchor_mismatch")
    hist = report.get("actual_native_V_histogram", {})
    require(set(hist) == {str(entry["anchor_V"])} and type(next(iter(hist.values()))) is int and next(iter(hist.values())) > 0, "profile_native_V_not_homogeneous")
    q = report.get("qualification", {})
    require(q.get("source_capture_protocol") == "PASS" and q.get("capture_complete") is True and q.get("calibration_fit_eligible") is True, "profile_not_source_qualified_for_fit")
    require(report.get("layout", {}).get("encoders") == 1 and report.get("layout", {}).get("pd") == 3, "calibration_layout_not_1E3PD")
    require(report.get("static_inputs_sha256") == sources.hashes[(prepared / "prepared-manifest.json").relative_to(sources.root).as_posix()]
            and report.get("token_log_sha256") == sources.hashes[token_log.relative_to(sources.root).as_posix()], "profile_input_or_token_log_mismatch")
    require(report.get("runtime_identity", {}).get("runtime_qualification_sha256") == runtime_sha, "profile_runtime_descriptor_mismatch")
    deployment = directory(sources.root, calibration_label(entry["deployment_dir"]).as_posix())
    roots = source_roots(sources, index, prepared, token_log, deployment)
    rehash_inventory(sources, report.get("source_sha256"), roots)
    require({"deployment/status.json", "deployment/deployment-config.json", "deployment/source-qualification.json"}.issubset(report["source_sha256"]), "profile_source_inventory_incomplete")
    config = sources.document(deployment / "deployment-config.json")
    source_qualification = sources.document(deployment / "source-qualification.json")
    require(config.get("calibration_only") is True and source_qualification.get("audit_verdict") == "PASS"
            and source_qualification.get("config_sha256") == report.get("runtime_identity", {}).get("deployment_config_sha256")
            == sources.hashes[(deployment / "deployment-config.json").relative_to(sources.root).as_posix()]
            and source_qualification.get("runtime_qualification_sha256") == runtime_sha, "profile_raw_config_qualification_binding")
    require(config.get("settings", {}).get("model") == report["runtime_identity"].get("model")
            and config.get("settings", {}).get("revision") == report["runtime_identity"].get("revision"), "profile_model_revision_binding")
    analysis_file = roots["code"] / safe_label(index.get("reducer_source_relative_to_code", "e2/reduce_profile.py"))
    sources.read(analysis_file, sha_value(report.get("analysis_source_sha256")))
    report["_verified_settings"] = config["settings"]
    return report


def external_code_paths(index):
    code = index.get("source_roots", {}).get("code", "code")
    defaults = {"helper": f"{code}/e3/single_pd_profile.py", "client": f"{code}/patch/harness/client_v2.py",
                "wire": f"{code}/patch/harness/wire_v2.py", "runtime_hook": f"{code}/patch/harness/runtime_hook.py"}
    defaults.update(index.get("external_source_paths", {}))
    return defaults


"""Replacement read_PD plus import ast, in the original predictor namespace."""

# ruff: noqa: F821 -- intentional function snippet; originals supply these globals.
import ast


def read_PD(sources, index, entry, runtime_sha, prepared, plan):
    report = sources.document(
        sources.root / calibration_label(entry["file"]), entry["sha256"]
    )
    require(
        report.get("kind") == "single_PD_sweep_reference_v2"
        and report.get("schema_version") == 2,
        "invalid_PD_reference_kind_or_level",
    )
    require(
        report.get("workload_id") == entry["workload_id"]
        and report.get("output_tokens") == entry["output_tokens"],
        "PD_workload_or_generation_mismatch",
    )
    require(
        report.get("runtime_qualification_sha256") == runtime_sha,
        "PD_runtime_descriptor_mismatch",
    )
    deployment = directory(
        sources.root, calibration_label(entry["deployment_dir"]).as_posix()
    )
    inventory = report.get("source_sha256")
    require(
        isinstance(inventory, dict)
        and {
            "status.json",
            "deployment-config.json",
            "source-qualification.json",
            "metrics.jsonl",
        }.issubset(inventory),
        "PD_source_inventory_incomplete",
    )
    for label, row in inventory.items():
        require(isinstance(row, dict), "PD_source_identity_record_required")
        sources.read(deployment / calibration_label(label), row["sha256"], row["bytes"])
    config = sources.document(deployment / "deployment-config.json")
    qualification = sources.document(deployment / "source-qualification.json")
    require(
        config.get("calibration_only") is True
        and report.get("PD_runtime_settings") == config.get("settings")
        and qualification.get("audit_verdict") == "PASS"
        and qualification.get("config_sha256")
        == sources.hashes[
            (deployment / "deployment-config.json").relative_to(sources.root).as_posix()
        ]
        and qualification.get("runtime_qualification_sha256") == runtime_sha,
        "PD_raw_config_qualification_binding",
    )
    external = report.get("external_source_sha256", {})
    paths = external_code_paths(index)
    require(
        set(external) == {"helper", "client", "wire", "runtime_hook"},
        "unmapped_PD_external_source",
    )
    code_root = directory(
        sources.root,
        calibration_label(index.get("source_roots", {}).get("code", "code")).as_posix(),
    )
    for label, identity in external.items():
        external_file = sources.root / safe_label(paths[label])
        require(
            external_file.is_relative_to(code_root) and external_file.suffix == ".py",
            "PD_external_source_not_frozen_code",
        )
        static_code_label(external_file.relative_to(code_root).as_posix())
        sources.read(external_file, identity)
    seeds = [
        row
        for row in plan.get("PD_seed_manifests", [])
        if row.get("workload_id") == entry["workload_id"]
    ]
    require(len(seeds) == 1, "PD_seed_manifest_not_unique_in_frozen_input_plan")
    seed_path = prepared / safe_label(seeds[0]["path"])
    seed_document = sources.document(seed_path, seeds[0]["sha256"])
    seed_ids = {
        "manifest": digest(sources.read(seed_path)),
        "entities": digest(
            sources.read(
                prepared / safe_label(seed_document["entities_file"]),
                seed_document["entities_sha256"],
            )
        ),
        "schedule": digest(
            sources.read(
                prepared / safe_label(seed_document["schedule_file"]),
                seed_document["schedule_sha256"],
            )
        ),
        "client": external["client"],
        "wire": external["wire"],
    }
    require(
        report.get("input_identities") == seed_ids,
        "PD_calibration_bank_or_wire_identity_mismatch",
    )
    require(
        report.get("output_tokens") in (64, 192)
        and paths["helper"]
        == code_root.relative_to(sources.root).as_posix()
        + "/e3/single_pd_profile_v2.py",
        "PD_v2_helper_namespace_required",
    )
    helper_raw = sources.read(
        sources.root / safe_label(paths["helper"]), external["helper"]
    )
    functions = (
        "select_reference",
        "validate_run_clock",
        "completion_intervals",
        "journal_status_checks",
        "sse_success",
    )
    tree = ast.parse(helper_raw)
    nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in functions
    ]
    require(
        len(nodes) == len(functions)
        and {node.name for node in nodes} == set(functions),
        "PD_v2_bound_function_inventory",
    )
    scope = {
        "math": math,
        "SELECTOR_POLICY": "all_six_terminal_two_steps_5percent_min_terminal_triple_v1",
        "LEVELS": (32, 64, 96, 128, 192, 256),
        "OUTPUTS": (64, 192),
        "SERVER_MAX_NUM_SEQS": 128,
    }
    exec(
        compile(
            ast.Module(body=nodes, type_ignores=[]),
            "hash_bound_PD_v2_pure_functions",
            "exec",
        ),
        scope,
    )
    levels = report.get("levels")
    require(
        isinstance(levels, list)
        and all(isinstance(row, dict) for row in levels)
        and [row.get("level") for row in levels] == [32, 64, 96, 128, 192, 256],
        "PD_v2_exact_six_ordered_levels_required",
    )
    status = sources.document(deployment / "status.json")
    require(
        status.get("execution") == "completed"
        and status.get("cleanup_deadline_reached") is False
        and all(
            status.get(key) is True
            for key in (
                "children_reaped",
                "allocated_gpus_idle",
                "ec_directory_removed",
                "metrics_collector_stopped",
            )
        ),
        "PD_v2_closed_deployment_cleanup_required",
    )
    require(
        report.get("source_sweep_qualification") == "PASS"
        and report.get("producer_source_verified") is True,
        "PD_v2_all_sources_qualified_required",
    )
    for document in (report, *levels):
        require(
            document.get("duration_seconds") == 120
            and document.get("primary_interval_seconds") == [30, 120]
            and document.get("primary_duration_seconds") == 90
            and document.get("drain_seconds") == 90
            and document.get("server_max_num_seqs") == 128,
            "PD_v2_exact_clock_policy_required",
        )
    for checks in [
        report.get("producer_source_checks"),
        *[row.get("checks") for row in levels],
        *[row.get("producer_source_checks") for row in levels],
    ]:
        require(
            isinstance(checks, dict)
            and checks
            and all(value is True for value in checks.values()),
            "PD_v2_source_checks_incomplete",
        )
    parent = None
    for level in levels:
        C = level["level"]
        labels = [
            name
            for name in inventory
            if PurePosixPath(name).parts[-2:] == ("level" + str(C), "run.json")
        ]
        require(len(labels) == 1, "PD_v2_raw_run_not_unique")
        current = PurePosixPath(labels[0]).parent
        require(
            parent is None or current.parent == parent,
            "PD_v2_levels_not_same_seed_bank",
        )
        parent = current.parent
        selected = {}
        for leaf in ("run.json", "gate.json", "events.jsonl", "drain.json"):
            label = (current / leaf).as_posix()
            require(label in inventory, "PD_v2_critical_level_source_missing")
            selected[leaf] = sources.read(
                deployment / calibration_label(label),
                inventory[label]["sha256"],
                inventory[label]["bytes"],
            )
        run, gate, drain = (
            json_object(selected[name])
            for name in ("run.json", "gate.json", "drain.json")
        )
        require(
            scope["validate_run_clock"](run, gate, C, report["output_tokens"]),
            "PD_v2_raw_run_clock_or_status_invalid",
        )
        run_sources = run.get("source_sha256", {})
        require(
            run_sources.get("gate") == digest(selected["gate.json"])
            and run_sources.get("events") == digest(selected["events.jsonl"])
            and run_sources.get("client") == external["client"]
            and run_sources.get("helper") == external["helper"]
            and run_sources.get("deployment_config") == qualification["config_sha256"],
            "PD_v2_run_source_binding",
        )
        seed_label = gate.get("seed_manifest_relative")
        require(
            seed_label in inventory
            and gate.get("seed_manifest_sha256") == inventory[seed_label]["sha256"],
            "PD_v2_seed_manifest_source_binding",
        )
        seed = sources.document(
            deployment / calibration_label(seed_label), gate["seed_manifest_sha256"]
        )
        require(
            seed.get("seeds") == gate.get("seeds")
            and seed.get("input_identities") == seed_ids
            and seed.get("external_source_sha256") == external
            and seed.get("output_tokens") == report["output_tokens"],
            "PD_v2_gate_seed_bank_binding",
        )
        events = [
            json_object(line)
            for line in selected["events.jsonl"].splitlines()
            if line.strip()
        ]
        require(
            scope["journal_status_checks"](events, run),
            "PD_v2_journal_terminal_clock_or_status_invalid",
        )
        offered = [row for row in events if row.get("event") == "offered"]
        dispatched = [row for row in events if row.get("event") == "dispatch"]
        terminal = [row for row in events if row.get("event") == "result"]
        require(
            all(
                type(run.get(key)) is int
                for key in ("offered_count", "dispatch_count", "terminal_count")
            )
            and run["offered_count"] == len(offered)
            and run["dispatch_count"] == len(dispatched)
            and run["terminal_count"] == len(terminal)
            and sorted(row.get("index", -1) for row in offered)
            == list(range(len(offered))),
            "PD_v2_raw_capture_count_invalid",
        )
        grouped = {}
        for row in events:
            grouped.setdefault(row.get("request_id"), []).append(row)
        successes = [
            row
            for row in terminal
            if scope["sse_success"](
                row,
                grouped[row["request_id"]],
                seed["seeds"][row["entity_id"]]["expected_input_tokens"],
                report["output_tokens"],
            )
        ]
        require(
            all(
                row in successes
                for row in terminal
                if row.get("status") == "success"
                or row.get("transport_success") is True
            ),
            "PD_v2_success_not_full_length_typed_DONE",
        )
        start, cutoff = run["start_mono_ns"], run["cutoff_mono_ns"]
        count = sum(
            start + 30_000_000_000 <= row["done_mono_ns"] < cutoff for row in successes
        )
        require(
            type(level.get("primary_completion_count")) is int
            and level["primary_completion_count"] == count
            and level.get("raw_primary_completion_rps")
            == level.get("qualified_reference_rps")
            == count / 90,
            "PD_v2_primary_raw_SSE_count_arithmetic",
        )
        thirds = scope["completion_intervals"](successes, start)
        require(
            all(level.get(key) == value for key, value in thirds.items())
            and sum(row["completion_count"] for row in thirds["primary_thirds"])
            == count,
            "PD_v2_third_arithmetic",
        )
        original_label = drain.get("receipt_file")
        require(original_label in inventory, "PD_v2_original_drain_source_missing")
        original_raw = sources.read(
            deployment / calibration_label(original_label), drain.get("receipt_sha256")
        )
        receipt = json_object(original_raw)
        observations = receipt.get("observations", [])
        when = observations[-1].get("time_ns") if observations else None
        require(
            receipt == drain.get("receipt")
            and receipt.get("complete") is True
            and type(when) is int
            and max(cutoff, run["end_mono_ns"])
            <= when
            <= run["drain_deadline_mono_ns"],
            "PD_v2_bounded_combined_drain_invalid",
        )
    selection = scope["select_reference"](levels)
    require(
        selection["status"] != "ABSTAIN"
        and report.get("selection") == selection
        and report.get("primary_level") == selection["primary_level"]
        and report.get("primary_reference_rps") == selection["primary_reference_rps"]
        and report.get("primary_qualification") == selection["primary_qualification"]
        and report.get("plateau_qualification") == selection["plateau_qualification"],
        "PD_v2_selection_or_fallback_arithmetic",
    )
    rate = finite(selection["primary_reference_rps"])
    return {
        "status": "source_qualified_prospective_plateau"
        if selection["plateau_qualification"] == "PASS"
        else "source_qualified_finite_fallback",
        "rps": rate,
        "primary_level": selection["primary_level"],
        "duration_seconds": 120,
        "primary_interval_seconds": [30, 120],
        "primary_duration_s": 90,
        "drain_seconds": 90,
        "PD_runtime_settings": report.get("PD_runtime_settings"),
        "source_file": entry["file"],
        "source_file_sha256": entry["sha256"],
        "levels": levels,
        "selection": selection,
        "plateau_qualification": selection["plateau_qualification"],
        "scientific_verdict": "INCONCLUSIVE",
        "semantic_kind": "prospective_PD_sweep_finite_reference_not_peak_capacity_Eq17_or_SLO_safe_rate",
    }


def direct_response_demand(backlog):
    primary = backlog.get("completion_windows", {}).get("primary", {})
    count = primary.get("SSE_success_DONE_count")
    seconds = primary.get("seconds")
    require(type(count) is int and count >= 0 and type(seconds) in (int, float) and seconds == 30
            and primary.get("interval_s") == [5, 35], "direct_calibration_response_primary_window_or_count_unknown")
    rate = finite(primary.get("SSE_success_DONE_rps"))
    require(rate == count / 30.0, "direct_calibration_response_arithmetic_mismatch")
    require(rate > 0, "zero_calibration_response_no_anchor_dropping")
    return 1000.0 / rate


def forecasts(fits, targets, pd_rows, B):
    out = []
    for target in targets:
        tokens = target["expected_V"]
        predicted = {}
        missing = {}
        for lane in LANE_DEGREES:
            try:
                require(lane in fits, "lane_fit_missing")
                predicted[lane] = expectation(fits[lane], tokens)
            except (Invalid, KeyError) as error:
                missing[lane] = str(error)
        pd = pd_rows.get((B, target["workload_id"], target["output_tokens"]), {"status": "ABSTAIN", "reason": "PD_profile_missing", "rps": None})
        core = ("media_pool", "processor", "worker_X")
        methods = {}
        for name, lanes in {"full_lane": core, "worker_only": ("worker_X",), "GPU_inverse": ("GPU",), "serial_inverse": ("serial_API",), "same_information_classic": core}.items():
            unavailable = [lane for lane in lanes if lane not in predicted]
            demand = max(predicted[lane] for lane in lanes) if not unavailable else None
            e = 1000 / demand if demand is not None else None
            methods[name] = {"encoder_status": "conditional_resource_reference" if e is not None else "ABSTAIN",
                             "encoder_reference_rps_per_E": e, "expected_max_lane_ms": demand,
                             "max_of_expected_demands_not_expected_max": True,
                             "expected_lane_ms": {lane: predicted.get(lane) for lane in lanes},
                             "missing": {lane: missing[lane] for lane in unavailable},
                             "conditional_hybrid": hybrid(e, pd.get("rps")),
                             "encoder_semantics": "audited_resource_lane_reference" if len(lanes) > 1 else "partial_or_serial_inverse_diagnostic"}
        try:
            require("direct_response" in fits, "direct_calibration_response_five_anchor_fit_unavailable")
            direct_ms = expectation(fits["direct_response"], tokens)
            direct_rate, direct_reason = 1000.0 / direct_ms, None
        except (Invalid, KeyError) as error:
            direct_ms, direct_rate, direct_reason = None, None, str(error)
        methods["direct_calibration_response_polynomial"] = {
            "status": "conditional_same_layout_response_diagnostic" if direct_rate is not None else "ABSTAIN",
            "semantic_kind": "finite_1E3PD_calibration_SSE_response_inverse_not_independent_encoder_capacity",
            "same_layout": {"split": "1:3", "response_prediction_rps": direct_rate, "expected_inverse_response_ms": direct_ms},
            "encoder_reference_rps_per_E": None, "reason": direct_reason,
            "conditional_hybrid": {"status": "ABSTAIN", "scores": [], "recommended_split": None,
                                   "reason": "end_to_end_response_not_identified_as_E_demand_no_replica_scaling"},
            "limits": ["Same five B-specific backlog captures; quadratic1000/primary SSE rate with equal anchor weights.",
                       "Only1E3PD same-layout response is predicted; no nE scaling or configuration recommendation is inferred.",
                       "Calibration output8 and synthetic image distribution may differ from a heldout workload/output; this is an explicit unvalidated transfer assumption.",
                       "A finite30s completion window does not identify stationary capacity, an E-only bound or an SLO-safe rate."]}
        full_reference = methods["full_lane"]["encoder_reference_rps_per_E"]
        classic_reference = methods["same_information_classic"]["encoder_reference_rps_per_E"]
        out.append({"B": B, "workload": target, "PD": pd, "methods": methods,
                    "same_information_classic_exact_equal": full_reference == classic_reference if full_reference is not None and classic_reference is not None else None})
    return out


def freeze(args):
    sources = Sources(args.campaign_root)
    prepared, token_log = Path(args.prepared).absolute(), Path(args.token_log).absolute()
    require(prepared.is_relative_to(sources.root) and token_log.is_relative_to(sources.root), "prepared_or_token_log_outside_campaign_root")
    index_file = Path(args.calibration_index).absolute()
    result = {"schema_version": 1, "version": VERSION, "kind": "e3_frozen_joint_rates" if args.stage == "e3" else "e2_frozen_forecast",
              "stage": args.stage, "generated_UTC": datetime.now(timezone.utc).isoformat(),
              "predictor_source_sha256": digest(Path(__file__).read_bytes()), "scientific_verdict": "INCONCLUSIVE",
              "supplied_resource_graph": {"capacity_normalized_lanes": ["media_pool", "processor", "worker_X"],
                  "automatically_discovered": False, "H_C_R_uncovered_or_nonindependent": True},
              "fit_method": "unweighted_equal_anchor_lstsq_M_P_affine_X_GPU_serial_quadratic",
              "numerical_library": {"numpy": np.__version__, "dtype": "float64", "solver": "numpy.linalg.lstsq", "rcond": None},
              "tie_order": ["1:3", "2:2", "3:1"], "tie_tolerance": TIE_TOLERANCE,
              "fit_inputs": [], "fit_models": {}, "forecasts": [], "abstentions": [], "outputs": [],
              "assumptions": ["Supplied audited resource graph; no automatic unknown graph discovery.",
                  "Backlog occupancy per encoded image transfers from calibration to heldout under the same observer/source configuration; actual E selection and native profiling remain on.",
                  "Per-E resource means transfer across replica count and heterogeneous actual batch composition.",
                  "Equal catalogue entity moments are frozen metadata, not realized arrival/completion weights.",
                  "Single-PD six-level finite90s calibration response transfers to output-specific heldout inputs and multiple PD replicas.",
                  "min(nE*Ereference,nPD*PDreference) is a conditional heuristic, not Eq17, a strict joint bound, or an SLO-safe forecast.",
                  "X-G is a non-CUDA residual; missing H/C/R is not zero and these lanes are not automatically inferred.",
                  "No clipping, refit, heldout outcome, C32 rescue, or maximum observed service-rate selection."]}
    try:
        index = sources.document(index_file)
        require(index.get("stage", args.stage) == args.stage, "calibration_index_stage_mismatch")
        script = Path(__file__).absolute()
        if script.is_relative_to(sources.root):
            sources.read(script, result["predictor_source_sha256"])
        extra_sources = index.get("source_sha256", {})
        require(isinstance(extra_sources, dict), "index_source_inventory_object_required")
        for label, identity in extra_sources.items():
            sources.read(sources.root / calibration_label(label), identity["sha256"] if isinstance(identity, dict) else identity,
                         identity.get("bytes") if isinstance(identity, dict) else None)
        descriptor = index["runtime_descriptor"]
        runtime = sources.document(sources.root / calibration_label(descriptor["file"]), descriptor["sha256"])
        require(runtime.get("audit_verdict", runtime.get("verdict")) == "PASS", "runtime_descriptor_not_qualified")
        runtime_sha = descriptor["sha256"]
        result["runtime_descriptor"] = descriptor
        plan, entities, features = prepared_inputs(sources, prepared, token_log)
        targets = workload_rows(args.stage, plan, entities, features)
        result["static_prepared_manifest_sha256"] = sources.hashes[(prepared / "prepared-manifest.json").relative_to(sources.root).as_posix()]
        result["token_log_sha256"] = sources.hashes[token_log.relative_to(sources.root).as_posix()]
        result["calibration_index_sha256"] = sources.hashes[index_file.relative_to(sources.root).as_posix()]
        Bs = ("B1", "B4") if args.stage == "e2" else ("B1",)
        profiles = index.get("profiles", [])
        require(isinstance(profiles, list), "profiles_list_required")
        require(all(isinstance(row, dict) and type(row.get("anchor_V")) is int for row in profiles), "typed_integer_anchor_V_required")
        expected = {(B, V) for B in Bs for V in ANCHORS[args.stage]}
        keys = [(row.get("B"), row.get("anchor_V")) for row in profiles]
        require(len(keys) == len(set(keys)) and set(keys) == expected, "calibration_anchor_matrix_not_exact")
        pd_rows = {}
        for entry in index.get("PD_profiles", []):
            applies = entry.get("applies_to_B", list(Bs) if entry.get("B") in (None, "shared") else [entry["B"]])
            try:
                require(args.stage != "e2" or "B" in entry or "applies_to_B" in entry, "E2_PD_B_scope_must_be_explicit")
                require(isinstance(applies, list) and applies and set(applies).issubset(Bs), "invalid_PD_B_scope")
                pd = read_PD(sources, index, entry, runtime_sha, prepared, plan)
            except (Invalid, KeyError, TypeError, ValueError, OSError) as error:
                pd = {"status": "ABSTAIN", "rps": None, "reason": str(error) if isinstance(error, Invalid) else type(error).__name__}
                result["abstentions"].append({"scope": "PD_profile", "workload_id": entry.get("workload_id"), "reason": pd["reason"]})
            for B in applies:
                key = (B, entry["workload_id"], entry["output_tokens"])
                require(key not in pd_rows, "duplicate_PD_reference_scope_no_selection")
                pd_rows[key] = pd
        for B in Bs:
            values = {lane: [] for lane in LANE_DEGREES}
            anchors = []
            failures = []
            common_settings = None
            direct_values = []
            direct_failures = []
            for entry in sorted((row for row in profiles if row["B"] == B), key=lambda row: row["anchor_V"]):
                try:
                    serial = read_profile(sources, index, entry, "serial", args.stage, prepared, token_log, runtime_sha)
                    backlog = read_profile(sources, index, entry, "backlog", args.stage, prepared, token_log, runtime_sha)
                    settings = backlog["_verified_settings"]
                    require(settings == serial["_verified_settings"] and (common_settings is None or common_settings == settings), "calibration_settings_changed_across_phases_or_anchors")
                    common_settings = settings
                    lanes = backlog["normalized_lane_ms"]
                    demand = {name: finite(lanes[name], True) for name in ("media_pool", "processor", "worker_X")}
                    demand["GPU"] = finite(backlog["CUDA_elapsed_ms_per_image"], True)
                    demand["serial_API"] = finite(serial["serial_api_mean_ms"], True)
                    anchors.append(entry["anchor_V"])
                    for lane, value in demand.items():
                        values[lane].append(value)
                    try:
                        direct_values.append(direct_response_demand(backlog))
                    except (Invalid, KeyError, TypeError, ValueError) as error:
                        direct_failures.append({"anchor_V": entry["anchor_V"], "reason": str(error) if isinstance(error, Invalid) else type(error).__name__})
                    result["fit_inputs"].append({"B": B, "anchor_V": entry["anchor_V"], "demand_ms": demand,
                        "resource_source_phase": "backlog", "serial_diagnostic_phase": "serial",
                        "serial_file": entry["serial_file"], "backlog_file": entry["backlog_file"],
                        "serial_encoder_only_interpretation": serial.get("encoder_only_interpretation"),
                        "backlog_encoder_only_interpretation": backlog.get("encoder_only_interpretation"),
                        "backlog_counts": backlog.get("counts"), "physical_batch_histograms": backlog.get("physical_forward_histograms"),
                        "backlog_primary_completion_window": backlog.get("completion_windows", {}).get("primary")})
                except (Invalid, KeyError, TypeError, ValueError, OSError) as error:
                    failures.append({"anchor_V": entry["anchor_V"], "reason": str(error) if isinstance(error, Invalid) else type(error).__name__})
            fits = {}
            if failures:
                result["abstentions"].append({"scope": B, "reason": "incomplete_qualified_five_anchor_matrix_no_partial_fit", "profiles": failures})
            else:
                for lane, degree in LANE_DEGREES.items():
                    fits[lane] = fit_polynomial(anchors, values[lane], degree)
                if not direct_failures and len(direct_values) == len(anchors):
                    fits["direct_response"] = fit_polynomial(anchors, direct_values, 2)
                else:
                    result["abstentions"].append({"scope": B, "method": "direct_calibration_response_polynomial",
                        "reason": "all_five_finite_positive_calibration_responses_required_no_anchor_dropping", "profiles": direct_failures})
            for key, pd in list(pd_rows.items()):
                if key[0] == B and pd.get("rps") is not None and pd.get("PD_runtime_settings") != common_settings:
                    pd_rows[key] = {**pd, "status": "ABSTAIN", "rps": None, "reason": "PD_and_E_calibration_settings_mismatch"}
                    result["abstentions"].append({"scope": "PD_profile", "B": B, "workload_id": key[1], "reason": "PD_and_E_calibration_settings_mismatch"})
            result["fit_models"][B] = fits
            result["forecasts"].extend(forecasts(fits, targets, pd_rows, B))
        if args.stage == "e3":
            for row in result["forecasts"]:
                choice = row["methods"]["full_lane"]["conditional_hybrid"]
                if choice["status"] == "conditional_hybrid_prediction":
                    result["outputs"].append({"output_tokens": row["workload"]["output_tokens"], "base_rate": choice["best_conditional_score_rps"]})
            result["outputs"].sort(key=lambda row: row["output_tokens"])
        result["status"] = "frozen_conditional_forecasts" if all(row["methods"]["full_lane"]["conditional_hybrid"]["status"] == "conditional_hybrid_prediction" for row in result["forecasts"]) else "ABSTAIN_or_partial"
    except (Invalid, KeyError, TypeError, ValueError, OSError) as error:
        result["status"] = "ABSTAIN"
        result["outputs"] = []
        result["abstentions"].append({"scope": "input_graph", "reason": str(error) if isinstance(error, Invalid) else type(error).__name__})
    try:
        sources.final_recheck()
    except (Invalid, OSError):
        result["status"] = "ABSTAIN"
        result["outputs"] = []
        result["forecasts"] = []
        result["abstentions"].append({"scope": "input_graph", "reason": "source_changed_before_freeze"})
    result["source_sha256"] = sources.hashes
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("e2", "e3"), required=True)
    parser.add_argument("--campaign-root", required=True)
    parser.add_argument("--calibration-index", required=True)
    parser.add_argument("--prepared", required=True)
    parser.add_argument("--token-log", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    output = Path(args.output).absolute()
    root = Path(args.campaign_root).resolve(strict=True)
    require(output.is_relative_to(root) and not output.exists(), "output_not_fresh_owned")
    for protected in (Path(args.prepared).resolve(), root / "code"):
        require(not output.is_relative_to(protected), "output_inside_read_only_input")
    require(output.parent.is_dir() and output.parent.resolve() == output.parent, "output_parent_not_existing_regular_directory")
    result = freeze(args)
    with output.open("xb") as handle:
        handle.write(encoded(result) + b"\n")
        handle.flush()
        os.fsync(handle.fileno())
    print(json.dumps({"status": result["status"], "stage": args.stage, "forecasts": len(result["forecasts"]),
                      "abstentions": len(result["abstentions"]), "output_sha256": digest(output.read_bytes())}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
